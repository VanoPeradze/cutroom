from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from cutroom import edit_proxy
from cutroom.config import load_settings
from server import create_app

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
needs_ffmpeg = pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="FFmpeg is required")


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("CUTROOM_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CUTROOM_NO_BROWSER", "1")
    value = load_settings()
    value.raw["ai"]["enabled"] = False
    value.raw["render"]["prefer_hardware"] = False
    return value


def _long_gop_video(path: Path, *, size: str = "1280x960", rate: int = 50, seconds: int = 4) -> Path:
    subprocess.run([
        FFMPEG, "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}:duration={seconds}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
        "-c:v", "libx264", "-preset", "ultrafast", "-g", str(rate * 10), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(path),
    ], check=True)
    return path


def _probe(path: Path) -> dict:
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,start_time,duration",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return {row["codec_type"]: row for row in json.loads(out)["streams"]}


def _keyframes(path: Path) -> list[float]:
    out = subprocess.run([FFPROBE, "-v", "error", "-select_streams", "v", "-skip_frame", "nokey",
                          "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return [float(value.strip(",")) for value in out.split()]


def _source(**overrides):
    base = {"generation": "g1", "browser_ready": True, "preparation": "ready", "width": 1920, "height": 1080,
            "fps": 30.0, "duration": 120.0, "size": 60_000_000}
    base.update(overrides)
    return base


@pytest.mark.parametrize(("overrides", "expected"), [
    ({}, (True, "high_resolution")),
    ({"width": 1080, "height": 1920}, (True, "high_resolution")),
    ({"width": 1280, "height": 720, "fps": 60.0}, (True, "high_frame_rate")),
    ({"width": 1280, "height": 720, "size": 400_000_000}, (True, "high_bitrate")),
    ({"width": 1280, "height": 720, "duration": 900.0, "size": 900_000_000}, (True, "long_recording")),
    ({"width": 1280, "height": 720}, (False, "light_enough")),
    ({"browser_ready": False}, (False, "compatibility_proxy")),
    ({"preparation": "running"}, (False, "not_ready")),
])
def test_recommendation(settings, overrides, expected):
    assert edit_proxy.recommendation(_source(**overrides), settings) == expected


def test_proxy_paths_reject_unsafe_names(tmp_path):
    assert edit_proxy.proxy_paths(tmp_path, "A", "abc_123")[0].name == "edit-proxy-A-abc_123.mp4"
    for slot, generation in (("C", "g"), ("A", "../x"), ("A", ""), ("A", "a/b")):
        with pytest.raises(ValueError):
            edit_proxy.proxy_paths(tmp_path, slot, generation)


def test_playback_command_keeps_timing_and_adds_short_gop(settings, tmp_path):
    command = edit_proxy.proxy_command(settings, tmp_path / "in.mp4", tmp_path / "out.mp4", 59.94)
    assert command[command.index("-g") + 1] == "30"
    assert "-r" not in command and "fps=" not in " ".join(command)
    assert command[command.index("-map") + 1] == "0:v:0"


@needs_ffmpeg
def test_build_creates_seekable_light_copy_with_same_timing(settings, tmp_path):
    source = _long_gop_video(tmp_path / "camera.mp4")
    proxy, failed = edit_proxy.proxy_paths(tmp_path, "A", "g1")
    seen = []
    result = edit_proxy.build(source, proxy, failed, settings, fps=50, duration=4, progress=lambda value, _m: seen.append(value))
    assert result["encoder"] == "libx264" and proxy.is_file() and not failed.exists()
    original, light = _probe(source), _probe(proxy)
    assert (int(light["video"]["width"]), int(light["video"]["height"])) == (960, 720)
    assert light["video"]["r_frame_rate"] == original["video"]["r_frame_rate"]
    assert abs(float(light["video"]["start_time"]) - float(original["video"]["start_time"])) < 0.001
    assert abs(float(light["video"]["duration"]) - float(original["video"]["duration"])) < 0.05
    assert "audio" in light
    frames = _keyframes(proxy)
    assert max(b - a for a, b in zip(frames, frames[1:])) <= 0.51
    assert not list(tmp_path.glob("cache/.*"))


@needs_ffmpeg
def test_build_failure_leaves_a_marker_and_no_partial_file(settings, tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    proxy, failed = edit_proxy.proxy_paths(tmp_path, "A", "g1")
    with pytest.raises(RuntimeError):
        edit_proxy.build(broken, proxy, failed, settings, fps=30, duration=2)
    assert failed.is_file() and not proxy.exists()
    assert edit_proxy.status(tmp_path, "A", _source(), settings)["status"] == "failed"


@needs_ffmpeg
def test_api_builds_proxy_without_touching_project_revision(settings):
    app = create_app(settings)
    app.config.update(TESTING=True)
    client = app.test_client()
    project = client.post("/api/projects", json={"name": "Proxy"}).get_json()["project"]
    store = app.extensions["cutroom_store"]
    media = store.project_dir(project["id"]) / "media"
    media.mkdir(parents=True, exist_ok=True)
    _long_gop_video(media / "a.mp4")

    def attach(state):
        state.setdefault("sources", {})["A"] = {
            "name": "a.mp4", "relative_path": "media/a.mp4", "generation": "gen1", "browser_ready": True,
            "preparation": "ready", "width": 1280, "height": 960, "fps": 50.0, "duration": 4.0, "size": 1000,
        }
    store.update(project["id"], attach)
    revision = store.load(project["id"])["revision"]
    url = f"/api/projects/{project['id']}/edit-proxies"
    first = client.get(url).get_json()["sources"]
    assert first["A"]["status"] == "available" and first["A"]["recommended"] is True
    assert client.post(f"{url}/A", json={"generation": "stale"}).status_code == 409
    assert client.post(f"{url}/A", json={"generation": "gen1"}).status_code in {200, 202}
    deadline = time.monotonic() + 60
    status = {}
    while time.monotonic() < deadline:
        status = client.get(url).get_json()["sources"]["A"]
        if status["status"] in {"ready", "failed"}:
            break
        time.sleep(0.1)
    assert status["status"] == "ready", status
    assert store.load(project["id"])["revision"] == revision
    proxied = client.get(f"/api/projects/{project['id']}/media/A?playback=proxy")
    original = client.get(f"/api/projects/{project['id']}/media/A")
    assert proxied.status_code == 200 and original.status_code == 200
    assert proxied.data != original.data
    proxied.close(); original.close()
    # Removing the source deletes its proxy; deleting the project still works.
    assert client.delete(f"/api/projects/{project['id']}/sources/A").status_code == 200
    assert not list((store.project_dir(project["id"]) / "cache").glob("edit-proxy-*"))
    assert client.delete(f"/api/projects/{project['id']}").status_code == 200
