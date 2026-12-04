"""Optional editing proxies: light, seek-friendly copies for smooth playback.

An editing proxy is a disposable playback cache, never a project edit. It is
stored beside the other source caches, named by the source generation, and is
not recorded in ``project.json``: building one never bumps the project
revision, changes a locked track's identity or blocks a project copy.
Export always reads the original file.

Compared with the compatibility proxy (made only when a browser cannot decode
the original), an editing proxy targets a different problem. Camera and OBS
recordings are often 1080p-4K with a keyframe only every 4-10 seconds, so every
seek or cut in the preview has to decode seconds of video first. The proxy is
scaled down and has a keyframe every half second.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from .config import Settings
from .media import run_command

DEFAULT_SHORT_SIDE = 720
# Keyframe every half second: a seek decodes at most ~0.5 s of video.
KEYFRAMES_PER_SECOND = 2
LONG_SOURCE_SECONDS = 600.0
HIGH_BITRATE_BPS = 16_000_000
_GENERATION = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def proxy_short_side(settings: Settings) -> int:
    try:
        value = int(settings.raw.get("edit_proxy_short_side", DEFAULT_SHORT_SIDE))
    except (TypeError, ValueError):
        value = DEFAULT_SHORT_SIDE
    return max(240, min(1080, value - value % 2))


def proxy_paths(project_dir: Path, slot: str, generation: str) -> tuple[Path, Path]:
    """Return (proxy, failure marker) for one source generation."""
    if slot not in {"A", "B"}:
        raise ValueError("Unknown source slot")
    if not isinstance(generation, str) or not _GENERATION.fullmatch(generation):
        raise ValueError("Invalid source generation")
    cache = project_dir / "cache"
    stem = f"edit-proxy-{slot}-{generation}"
    return cache / f"{stem}.mp4", cache / f"{stem}.failed.json"


def remove_proxies(project_dir: Path, slot: str) -> None:
    cache = project_dir / "cache"
    if not cache.is_dir() or slot not in {"A", "B"}:
        return
    for path in cache.glob(f"edit-proxy-{slot}-*"):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _number(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if number == number and number not in (float("inf"), float("-inf")) else 0.0


def recommendation(source: dict[str, Any] | None, settings: Settings) -> tuple[bool, str]:
    """Decide whether a ready source benefits from an editing proxy.

    Returns (recommended, reason). Sources the browser cannot decode already
    play from a light compatibility proxy, so they are never recommended.
    """
    if not isinstance(source, dict) or source.get("preparation") not in {None, "ready"}:
        return False, "not_ready"
    if not source.get("browser_ready"):
        return False, "compatibility_proxy"
    width, height = _number(source.get("width")), _number(source.get("height"))
    fps, duration, size = _number(source.get("fps")), _number(source.get("duration")), _number(source.get("size"))
    if width <= 0 or height <= 0:
        return False, "no_video"
    if min(width, height) > proxy_short_side(settings):
        return True, "high_resolution"
    if fps > 31:
        return True, "high_frame_rate"
    if duration > 0 and size > 0 and size * 8 / duration > HIGH_BITRATE_BPS:
        return True, "high_bitrate"
    if duration >= LONG_SOURCE_SECONDS:
        return True, "long_recording"
    return False, "light_enough"


def status(project_dir: Path, slot: str, source: dict[str, Any] | None, settings: Settings,
           *, building: bool = False, progress: float | None = None) -> dict[str, Any]:
    """Public status for one source: ready, building, failed, recommended or not_needed."""
    if not isinstance(source, dict) or not source.get("generation"):
        return {"status": "none"}
    recommended, reason = recommendation(source, settings)
    try:
        proxy, failed = proxy_paths(project_dir, slot, str(source["generation"]))
    except ValueError:
        return {"status": "none"}
    result: dict[str, Any] = {"recommended": recommended, "reason": reason, "short_side": proxy_short_side(settings)}
    if proxy.is_file():
        result.update(status="ready", token=f"{proxy.stat().st_size:x}{proxy.stat().st_mtime_ns:x}", bytes=proxy.stat().st_size)
    elif building:
        result.update(status="building")
        if progress is not None:
            result["progress"] = round(max(0.0, min(1.0, float(progress))), 3)
    elif failed.is_file():
        try:
            message = str(json.loads(failed.read_text(encoding="utf-8")).get("message") or "")[:300]
        except (OSError, ValueError):
            message = ""
        result.update(status="failed", message=message or "The editing proxy could not be created.")
    elif source.get("browser_ready") and source.get("preparation") in {None, "ready"}:
        result.update(status="available")
    else:
        result.update(status="not_needed")
    return result


def proxy_command(settings: Settings, source: Path, target: Path, fps: float,
                  encoder: tuple[str, list[str]] | None = None, progress_file: Path | None = None) -> list[str]:
    short = proxy_short_side(settings)
    gop = max(1, round((fps if fps > 0 else 30.0) / KEYFRAMES_PER_SECOND))
    name, arguments = encoder or ("libx264", ["-preset", "veryfast", "-crf", "26", "-tune", "fastdecode"])
    threads = max(1, int(settings.raw.get("ffmpeg_threads", 4)))
    scale = (f"scale='if(gte(iw,ih),-2,min({short},iw))':'if(gte(iw,ih),min({short},ih),-2)'"
             ":flags=bilinear,format=yuv420p")
    command = [
        settings.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostats", "-y", "-threads", str(threads),
        "-protocol_whitelist", "file,pipe", "-i", str(source.absolute()),
        "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1",
        "-vf", scale, "-c:v", name, *arguments,
        "-g", str(gop), "-keyint_min", str(gop), "-bf", "0",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
    ]
    if name == "libx264":
        command += ["-sc_threshold", "0"]
    if progress_file is not None:
        command += ["-progress", str(progress_file.absolute())]
    command.append(str(target))
    return command


def encoded_fraction(report: Path, duration: float) -> float | None:
    """Read FFmpeg's -progress file and return the encoded share of the source."""
    try:
        with report.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - 4096))
            tail = handle.read().decode("utf-8", "replace")
    except OSError:
        return None
    values = re.findall(r"out_time_(?:us|ms)=(\d+)", tail)
    if not values or duration <= 0:
        return None
    return max(0.0, min(1.0, int(values[-1]) / 1_000_000 / duration))


def _hardware_encoder(settings: Settings) -> tuple[str, list[str]] | None:
    if not bool(settings.render.get("prefer_hardware", True)):
        return None
    from .render import available_encoders

    encoders = available_encoders(settings)
    for name, arguments in (
        ("h264_nvenc", ["-preset", "p1", "-cq", "28"]),
        ("h264_qsv", ["-preset", "veryfast", "-global_quality", "28"]),
        ("h264_videotoolbox", ["-q:v", "55"]),
        ("h264_amf", ["-quality", "speed", "-qp_i", "26", "-qp_p", "26"]),
    ):
        if name in encoders:
            return name, arguments
    return None


def build(source_path: Path, target: Path, failed: Path, settings: Settings, *, fps: float,
          duration: float, cancel_check: Callable[[], None] | None = None,
          progress: Callable[[float, str], None] | None = None) -> dict[str, Any]:
    """Create the proxy atomically. GPU encoders are tried first, then libx264."""
    target.parent.mkdir(parents=True, exist_ok=True)
    failed.unlink(missing_ok=True)
    attempts: list[tuple[str, list[str]] | None] = []
    hardware = _hardware_encoder(settings)
    if hardware:
        attempts.append(hardware)
    attempts.append(None)
    last_error: Exception | None = None
    started = time.monotonic()
    for index, encoder in enumerate(attempts):
        temp = target.parent / f".{target.stem}-{uuid.uuid4().hex}.partial.mp4"
        report = target.parent / f".{target.stem}-{uuid.uuid4().hex}.progress.txt"
        label = encoder[0] if encoder else "libx264"
        if progress:
            progress(0.02, f"Creating editing proxy ({label})")
        last_report = [0.0]

        def check() -> None:
            if cancel_check:
                cancel_check()
            now = time.monotonic()
            if progress and duration > 0 and now - last_report[0] >= 1.0:
                last_report[0] = now
                fraction = encoded_fraction(report, duration)
                if fraction is not None:
                    progress(0.02 + 0.96 * fraction, f"Creating editing proxy ({label})")
        try:
            run_command(proxy_command(settings, source_path, temp, fps, encoder, report),
                        timeout=None, cancel_check=check)
            if cancel_check:
                cancel_check()
            if not temp.is_file() or temp.stat().st_size == 0:
                raise RuntimeError("FFmpeg produced no proxy")
            temp.replace(target)
            return {"encoder": label, "seconds": round(time.monotonic() - started, 2), "bytes": target.stat().st_size}
        except Exception as error:  # noqa: BLE001 - try the software encoder before failing
            last_error = error
            from .jobs import JobCancelled

            if isinstance(error, JobCancelled):
                raise
            if index + 1 < len(attempts):
                continue
        finally:
            temp.unlink(missing_ok=True)
            report.unlink(missing_ok=True)
    message = f"{type(last_error).__name__}: {last_error}" if last_error else "Unknown error"
    try:
        failed.write_text(json.dumps({"message": message[:300]}), encoding="utf-8")
    except OSError:
        pass
    raise RuntimeError(f"The editing proxy could not be created. {message}"[:400])
