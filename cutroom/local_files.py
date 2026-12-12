"""Browse this computer's media for import without uploading through the browser.

CUTROOM's engine runs on the same computer as its window, so it can read a
file in place. The browser only ever sees names, sizes and dates; files are
then linked (or copied locally) into the project by the upload reservation.
Only listing is offered: nothing here creates, renames or deletes files.
"""
from __future__ import annotations

import os
import string
from pathlib import Path
from typing import Any

VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpg", ".mpeg", ".mts", ".m2ts", ".ts", ".wmv", ".flv"}
AUDIO = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".aif", ".aiff"}
IMAGE = {".png", ".jpg", ".jpeg", ".webp"}
MAX_ENTRIES = 2000


class LocalFileError(ValueError):
    pass


def media_kind(path: Path) -> str | None:
    suffix = path.suffix.lower()
    return "video" if suffix in VIDEO else "audio" if suffix in AUDIO else "image" if suffix in IMAGE else None


def roots() -> list[dict[str, str]]:
    """Places to start browsing: home folders and drives or volumes.

    These are also the only places that can be listed or imported from. A
    request can name any path, so every path is resolved (following links and
    ``..``) and must lie inside one of them before anything on disk is read.
    """
    home = Path.home()
    places: list[tuple[str, Path]] = [("Home", home)]
    for name in ("Videos", "Movies", "Desktop", "Downloads", "Documents", "Pictures", "Music"):
        candidate = home / name
        if candidate.is_dir():
            places.append((name, candidate))
    if os.name == "nt":
        for letter in string.ascii_uppercase:
            drive = Path(f"{letter}:\\")
            try:
                if drive.exists():
                    places.append((f"{letter}:", drive))
            except OSError:
                continue
    else:
        for base in (Path("/Volumes"), Path("/media") / home.name, Path("/media"), Path("/mnt")):
            try:
                children = sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
            except OSError:
                children = []
            for child in children[:32]:
                places.append((child.name, child))
    seen: set[str] = set()
    result = []
    for label, path in places:
        key = str(path)
        if key not in seen:
            seen.add(key)
            result.append({"label": label, "path": key})
    return result


def _allowed_bases() -> list[str]:
    bases = []
    for place in roots():
        try:
            base = os.path.realpath(place["path"])
        except (OSError, ValueError):
            continue
        if base not in bases:
            bases.append(base)
    return bases


def contained(value: Any, message: str) -> Path:
    """Resolve a requested path and require it inside a browsing root.

    The returned path is the resolved one, so a symbolic link or ``..`` cannot
    lead outside the roots after this check.
    """
    if not isinstance(value, str) or not value or "\0" in value or len(value) > 4096:
        raise LocalFileError(message)
    expanded = os.path.expanduser(value)
    if not os.path.isabs(expanded):
        raise LocalFileError(message)
    try:
        candidate = os.path.realpath(expanded)
    except (OSError, ValueError) as error:
        raise LocalFileError(message) from error
    for base in _allowed_bases():
        prefix = base if base.endswith(os.sep) else base + os.sep
        if candidate == base:
            return Path(base)
        if candidate.startswith(prefix):
            return Path(candidate)
    raise LocalFileError("CUTROOM only opens files and folders in your home folders and on your drives.")


def checked_directory(value: Any) -> Path:
    path = contained(value, "Choose a folder on this computer.")
    try:
        if not path.is_dir():
            raise LocalFileError("That folder is not available.")
    except OSError as error:
        raise LocalFileError("That folder is not available.") from error
    return path


def checked_file(value: Any, kinds: set[str]) -> Path:
    path = contained(value, "Choose a file on this computer.")
    try:
        if not path.is_file():
            raise LocalFileError("That file is not available.")
    except OSError as error:
        raise LocalFileError("That file is not available.") from error
    if media_kind(path) not in kinds:
        raise LocalFileError("Choose a supported video, audio or image file.")
    return path


def listing(value: Any) -> dict[str, Any]:
    directory = checked_directory(value)
    folders, files = [], []
    try:
        entries = list(os.scandir(directory))
    except OSError as error:
        raise LocalFileError("CUTROOM cannot open that folder.") from error
    for entry in entries[: MAX_ENTRIES * 4]:
        name = entry.name
        if name.startswith(".") or name.startswith("$") or name in {"System Volume Information", "node_modules"}:
            continue
        try:
            if entry.is_dir():
                folders.append({"name": name, "path": entry.path})
            elif entry.is_file():
                kind = media_kind(Path(name))
                if kind:
                    stat = entry.stat()
                    files.append({"name": name, "path": entry.path, "kind": kind, "size": stat.st_size,
                                  "modified": int(stat.st_mtime)})
        except OSError:
            continue
    folders.sort(key=lambda row: row["name"].lower())
    files.sort(key=lambda row: row["name"].lower())
    parent = None
    if directory.parent != directory:
        try:
            parent = contained(str(directory.parent), "")
        except LocalFileError:
            parent = None
    return {
        "path": str(directory),
        "parent": str(parent) if parent else None,
        "folders": folders[:MAX_ENTRIES],
        "files": files[:MAX_ENTRIES],
        "truncated": len(folders) > MAX_ENTRIES or len(files) > MAX_ENTRIES,
    }
