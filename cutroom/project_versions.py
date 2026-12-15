"""Bounded, local edit checkpoints, independent of Undo and the media library.

Each immutable file contains a short JSON header and a compressed edit. A
damaged checkpoint cannot break the list, another restore, or project load.
Callers hold the ProjectStore lock throughout a read or publication.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
import zlib

from .cache_keys import source_identity
from .grading import lut_path, normalize_color
from .layer_tracks import require_layer_tracks_unlocked, validate_layer_tracks
from .media_library import safe_asset_path, validate_media_clip
from .native_paths import native_io_path
from .sequence import editor_keep_ranges, editor_sequence_snapshot
from .source_tracks import has_sequence
from .text_clips import validated_text_clips
from .track_locks import require_tracks_unlocked
from .utils import now_iso


NAMED_LIMIT = 12
AUTOMATIC_LIMIT = 8
RESTORE_CHECKPOINT = "Before restore"
MAX_BYTES = 64 * 1024 ** 2
VERSION_ID = re.compile(r"[0-9]{20}-[0-9a-f]{32}")
# Source records, library files, pre-analysis, project identity, timestamps and
# previous exports always come from the live project. Never swap project.json.
EDIT_KEYS = frozenset({
    "settings", "language", "manual", "draft", "analysis", "caption_alternatives",
    "review_markers", "manual_clips", "_ai_draft_proposal",
})
UNAVAILABLE = "This version is damaged or incompatible. Your current edit is unchanged."
MISSING = "Original media changed or is unavailable. Restore the original files before using this version."


class VersionError(RuntimeError):
    def __init__(self, message, status=409):
        self.status = status
        super().__init__(message)


def _folder(root, *, create=False):
    path = native_io_path(root / "versions")
    if create:
        path.mkdir(exist_ok=True)
    if path.exists() or path.is_symlink():
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise VersionError("Version storage must be a local project folder.")
    return path


def _path(root, version):
    if not isinstance(version, str) or not VERSION_ID.fullmatch(version):
        raise VersionError("Choose a version from this project.", 400)
    path = _folder(root) / (version + ".crv")
    try:
        info = path.lstat()
    except FileNotFoundError as exc:
        raise VersionError("That version is no longer available. Reopen Version history.", 404) from exc
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise VersionError(UNAVAILABLE)
    return path


def _media_signature(root, project):
    """Lightweight generation, metadata, file stat and boundary-sample checks.

    Include disabled occurrences and backgrounds. Additional unused library
    imports and regenerated preview files must not invalidate older versions.
    """
    manual = project["manual"]
    refs = {}
    def original(key, media, path):
        if not path.is_file() or path.resolve() != path:
            raise VersionError(MISSING)
        entry = source_identity(media, native_io_path(path))
        if not entry or not entry["file"]["exists"]:
            raise VersionError(MISSING)
        refs[key] = [media.get("generation"), media.get("kind"), media.get("path"), entry]

    sources = project["sources"]
    if not sources.get("A"):
        raise VersionError(MISSING)
    for slot in ("A", "B"):
        if source := sources.get(slot):
            path = root / source["relative_path"]
            if not path.resolve().is_relative_to(root / "media"):
                raise VersionError(MISSING)
            original(slot, source, path)
    assets = {row["asset_id"] for row in manual.get("media_clips", [])}
    for target, effect in (manual.get("chroma_key") or {}).items():
        if target not in ("A", "B"):
            assets.add(target)
        if effect.get("background_asset_id"):
            assets.add(effect["background_asset_id"])
    for key in assets:
        asset = project["assets"][key]
        if asset.get("status", "ready") != "ready":
            raise VersionError(MISSING)
        original(key, asset, safe_asset_path(root, asset["path"]))
    color = normalize_color(manual.get("color"))
    if color.get("lut_id"):
        path = lut_path(root, color)
        if not path:
            raise VersionError(MISSING)
        original("lut", color, path)
    return hashlib.sha256(_encode(refs)).hexdigest()


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                      sort_keys=True, allow_nan=False).encode("utf-8")


def _checked_state(root, project):
    if not isinstance(project.get("draft"), dict):
        raise VersionError("Open an edit before using version history.")
    try:
        signature = _media_signature(root, project)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise VersionError(MISSING) from exc
    try:
        # Never accept a version we cannot turn back into an editable timeline.
        validate_layer_tracks(project)
        duration = editor_sequence_snapshot(project)["duration"]
        for row in project["manual"].get("media_clips", []):
            validate_media_clip(project, row, duration)
        validated_text_clips(project)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        raise VersionError(UNAVAILABLE) from exc
    return signature, duration


def before_replacement(root, project, label):
    """Legacy raw drafts can be rebuilt even if they cannot be versioned.

    Early imports may be metadata only, or their old kept ranges may now be
    wholly outside the media duration. This exception never permits restoring
    an unverified version or skipping a safety write for a normal live edit.
    """
    if label == RESTORE_CHECKPOINT:
        # A restore must never skip its safety write, including on old media.
        return checkpoint(root, project, label)
    if not project.get("draft"):
        return
    if not has_sequence(project):
        source = project.get("sources", {}).get("A") or {}
        if not source.get("generation") and not (root / (source.get("relative_path") or "")).is_file():
            return
        if any(not (project.get("assets", {}).get(row.get("asset_id")) or {}).get("path")
               for row in project["manual"].get("media_clips", [])):
            return
        if not editor_keep_ranges(project):
            return
    return checkpoint(root, project, label)


def _read(root, project, version, *, full=False):
    path = _path(root, version)
    try:
        with path.open("rb") as f:
            line = f.readline(2048)
            header = json.loads(line)
            if (not line.endswith(b"\n") or header["format"] != 1 or header["project"] != project["id"]
                    or header["stamp"] != version[:20] or header["kind"] not in {"named", "safety"}
                    or type(header["revision"]) is not int or not isinstance(header["name"], str)
                    or not isinstance(header["created_at"], str)
                    or not isinstance(header["duration"], (int, float))
                    or not 0 <= header["duration"] <= 86400
                    or hashlib.sha256(line).hexdigest()[:32] != version[21:]):
                raise VersionError(UNAVAILABLE)
            if not full:
                return {"id": version, **{key: header[key] for key in
                        ("kind", "revision", "created_at", "name", "duration")}}
            payload = f.read(MAX_BYTES + 1)
        if len(payload) > MAX_BYTES or hashlib.sha256(payload).hexdigest() != header["digest"]:
            raise VersionError(UNAVAILABLE)
        decoder = zlib.decompressobj()
        raw = decoder.decompress(payload, MAX_BYTES + 1)
        if not decoder.eof or decoder.unused_data or len(raw) > MAX_BYTES:
            raise VersionError(UNAVAILABLE)
        edit = json.loads(raw)
        if (not isinstance(edit, dict) or set(edit) - EDIT_KEYS
                or not all(isinstance(edit.get(k), dict) for k in ("manual", "draft", "settings"))
                or header["schema"] != project.get("version")):
            raise VersionError(UNAVAILABLE)
        return edit, header["media"]
    except (OSError, ValueError, TypeError, KeyError, zlib.error, RecursionError) as exc:
        raise VersionError(UNAVAILABLE) from exc


def history(root, project):
    versions = []
    unreadable = 0
    folder = _folder(root)
    if folder.exists():
        for path in sorted(folder.glob("*.crv"), reverse=True):
            try:
                versions.append(_read(root, project, path.stem))
            except (VersionError, OSError):
                unreadable += 1
    return {"project_id": project["id"], "revision": project["revision"], "versions": versions,
            "unreadable": unreadable, "named_limit": NAMED_LIMIT, "automatic_limit": AUTOMATIC_LIMIT}


def checkpoint(root: Path, project, name, *, automatic=True):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64 or any(ord(c) < 32 for c in name):
        raise VersionError("Use a version name of 1–64 characters.", 400)
    kind = "safety" if automatic else "named"
    try:
        versions = history(root, project)["versions"]
        same = [item for item in versions if item["kind"] == kind]
        if not automatic and len(same) >= NAMED_LIMIT:
            raise VersionError("Delete an older named version before saving another.")
        edit = {key: project[key] for key in EDIT_KEYS if key in project}
        manual = edit["manual"] = dict(edit["manual"])
        manual.pop("_history", None)
        manual["history"] = {"undo_count": 0, "redo_count": 0}
        if isinstance(edit.get("analysis"), dict):
            edit["analysis"] = {k: v for k, v in edit["analysis"].items()
                                if k not in {"cache_fingerprints", "editorial_cache"}}
        signature, duration = _checked_state(root, {**project, **edit})
        raw = _encode(edit)
        if len(raw) > MAX_BYTES:
            raise VersionError("This edit exceeds the 64 MiB version limit. Save a project copy instead.")
        payload = zlib.compress(raw, 3)
        if len(payload) > MAX_BYTES:
            raise VersionError("Version storage limit reached. Save a project copy instead.")
        stamp = str(max(time.time_ns(), int(versions[0]["id"][:20]) + 1 if versions else 0)).zfill(20)
        line = _encode({"format": 1, "project": project["id"], "schema": project.get("version"),
                        "revision": project["revision"], "stamp": stamp, "name": name.strip(), "kind": kind,
                        "created_at": now_iso(), "duration": duration, "media": signature,
                        "digest": hashlib.sha256(payload).hexdigest()}) + b"\n"
        version = stamp + "-" + hashlib.sha256(line).hexdigest()[:32]
        folder = _folder(root, create=True)
        fd, temporary = tempfile.mkstemp(dir=folder, suffix=".partial")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(line)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, folder / (version + ".crv"))
        finally:
            Path(temporary).unlink(missing_ok=True)
        if automatic:
            return [old["id"] for old in same[AUTOMATIC_LIMIT - 1:]]
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        raise VersionError("Could not save a local version. Check available disk space and project access.") from exc


def delete_version(root, project, version):
    _read(root, project, version)
    try:
        _path(root, version).unlink()
    except OSError as exc:
        raise VersionError("Could not delete this version. Check project folder access.") from exc


def rotate(root, expired):
    # Defer rotation until the project file has been committed. If the edit
    # fails, even its oldest safety version is still available.
    for version in expired or ():
        try:
            _path(root, version).unlink()
        except (OSError, VersionError):
            pass  # Retry retention next time. Never roll back a published file.


def restore(root, project, version):
    require_tracks_unlocked(project)
    require_layer_tracks_unlocked(project)
    edit, signature = _read(root, project, version, full=True)
    candidate = {k: v for k, v in project.items() if k not in EDIT_KEYS}
    candidate.update(edit)
    if _checked_state(root, candidate)[0] != signature:
        raise VersionError(MISSING)
    return candidate
