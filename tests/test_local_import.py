from __future__ import annotations

import errno
import os
import shutil
from pathlib import Path

import pytest

from cutroom import local_files, upload_storage
from cutroom.config import load_settings
from server import create_app


@pytest.fixture(autouse=True)
def home_root(tmp_path, monkeypatch):
    """Make the test folder the only browsing root, as Home is on a real computer."""
    root = Path(os.path.realpath(tmp_path))
    monkeypatch.setattr(local_files, "roots", lambda: [{"label": "Home", "path": str(root)}])
    return root


def low_space(monkeypatch, free: int) -> None:
    usage = shutil.disk_usage
    monkeypatch.setattr(upload_storage.shutil, "disk_usage",
                        lambda path: usage(path)._replace(free=free))


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("CUTROOM_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CUTROOM_NO_BROWSER", "1")
    settings = load_settings()
    settings.raw["ai"]["enabled"] = False
    application = create_app(settings)
    application.config.update(TESTING=True)
    return application


def test_listing_shows_folders_and_media_only(tmp_path, home_root):
    (tmp_path / "Shoot").mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "clip.MP4").write_bytes(b"x" * 10)
    (tmp_path / "song.wav").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("no")
    data = local_files.listing(str(tmp_path))
    assert [row["name"] for row in data["folders"]] == ["Shoot"]
    assert [(row["name"], row["kind"], row["size"]) for row in data["files"]] == [("clip.MP4", "video", 10), ("song.wav", "audio", 1)]
    assert data["parent"] is None  # The root's own parent is outside the browsing roots.
    inner = local_files.listing(str(tmp_path / "Shoot"))
    assert inner["path"] == str(home_root / "Shoot") and inner["parent"] == str(home_root)


def test_paths_outside_the_roots_are_refused(tmp_path, home_root):
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    (outside / "clip.mp4").write_bytes(b"x")
    (tmp_path / "Shoot").mkdir()
    for value in (str(outside), str(tmp_path / ".." / outside.name), str(tmp_path / "Shoot" / ".." / ".." / outside.name)):
        with pytest.raises(local_files.LocalFileError):
            local_files.listing(value)
    with pytest.raises(local_files.LocalFileError):
        local_files.checked_file(str(outside / "clip.mp4"), {"video"})
    # A link inside a root cannot lead outside it either.
    try:
        (tmp_path / "escape").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are unavailable here")
    with pytest.raises(local_files.LocalFileError):
        local_files.listing(str(tmp_path / "escape"))
    with pytest.raises(local_files.LocalFileError):
        local_files.checked_file(str(tmp_path / "escape" / "clip.mp4"), {"video"})


@pytest.mark.parametrize("value", ["", "relative/path", None, 5, "/definitely/missing/folder"])
def test_listing_rejects_bad_folders(value):
    with pytest.raises(local_files.LocalFileError):
        local_files.listing(value)


def test_checked_file_requires_supported_kind(tmp_path):
    (tmp_path / "a.mov").write_bytes(b"1")
    (tmp_path / "a.txt").write_bytes(b"1")
    assert local_files.checked_file(str(tmp_path / "a.mov"), {"video"}).name == "a.mov"
    for name in ("a.txt", "missing.mp4"):
        with pytest.raises(local_files.LocalFileError):
            local_files.checked_file(str(tmp_path / name), {"video"})
    with pytest.raises(local_files.LocalFileError):
        local_files.checked_file(str(tmp_path / "a.mov"), {"audio"})


def test_browse_api_lists_roots_and_blocks_cross_site(app, tmp_path):
    client = app.test_client()
    roots = client.get("/api/local-files").get_json()["roots"]
    assert roots and roots[0]["label"] == "Home"
    assert client.get(f"/api/local-files?path={tmp_path}").status_code == 200
    assert client.get("/api/local-files?path=/no/such/folder").status_code == 404
    assert client.get(f"/api/local-files?path={tmp_path.parent}").status_code == 404
    assert client.get("/api/local-files", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.get("/api/local-files", headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
    assert client.get("/api/local-files", headers={"Origin": "http://evil.example"}).status_code == 403


def test_local_fill_links_without_copying_and_keeps_original(app, tmp_path):
    client = app.test_client()
    project = client.post("/api/projects", json={"name": "Linked"}).get_json()["project"]
    original = tmp_path / "data" / "Videos" / "song.wav"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"RIFF" + b"\0" * 2044)
    pre = client.post(f"/api/projects/{project['id']}/uploads/preflight", json={
        "purpose": "asset", "filename": "song.wav", "size_bytes": original.stat().st_size})
    assert pre.status_code == 201, pre.get_json()
    url = pre.get_json()["upload_url"]
    assert client.post(f"{url}/local", json={"path": str(tmp_path / "missing.wav")}).status_code == 404
    other = original.with_name("other.wav"); other.write_bytes(original.read_bytes())
    assert client.post(f"{url}/local", json={"path": str(other)}).status_code == 409
    filled = client.post(f"{url}/local", json={"path": str(original)})
    assert filled.status_code == 200, filled.get_json()
    body = filled.get_json()
    assert body["received_bytes"] == original.stat().st_size
    ticket = app.extensions["cutroom_upload_storage"].tickets[(project["id"], pre.get_json()["upload_token"])]
    if body["linked"]:
        assert os.path.samestat(ticket.path.stat(), original.stat())
    assert ticket.path.read_bytes() == original.read_bytes()
    # Cancelling removes only the project's link; the user's file stays.
    assert client.post(f"/api/projects/{project['id']}/uploads/{pre.get_json()['upload_token']}/cancel", json={}).status_code == 200
    assert original.is_file() and not ticket.path.exists()


def test_local_fill_copies_when_original_is_read_only(app, tmp_path):
    client = app.test_client()
    project = client.post("/api/projects", json={"name": "Copied"}).get_json()["project"]
    original = tmp_path / "data" / "ro.wav"
    original.write_bytes(b"RIFF" + b"\1" * 100)
    original.chmod(0o444)
    if os.access(original, os.W_OK):
        pytest.skip("running with permissions that ignore read-only files")
    pre = client.post(f"/api/projects/{project['id']}/uploads/preflight", json={
        "purpose": "asset", "filename": "ro.wav", "size_bytes": original.stat().st_size}).get_json()
    body = client.post(f"{pre['upload_url']}/local", json={"path": str(original)}).get_json()
    assert body["linked"] is False


def admit_local(client, project, original, *, local=True):
    return client.post(f"/api/projects/{project['id']}/uploads/preflight", json={
        "purpose": "asset", "filename": original.name, "size_bytes": original.stat().st_size,
        **({"local": True} if local else {})})


def test_local_link_on_the_same_drive_needs_no_space_for_a_copy(app, tmp_path, monkeypatch):
    client = app.test_client()
    project = client.post("/api/projects", json={"name": "Tight"}).get_json()["project"]
    original = tmp_path / "data" / "Videos" / "big.wav"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"RIFF" + b"\2" * (2 * 1024**2))
    size = original.stat().st_size
    low_space(monkeypatch, upload_storage.RESERVE_BYTES + size // 2)
    # A browser transfer still needs room for the whole file before any byte is sent.
    assert admit_local(client, project, original, local=False).status_code == 507
    pre = admit_local(client, project, original)
    assert pre.status_code == 201, pre.get_json()
    filled = client.post(f"{pre.get_json()['upload_url']}/local", json={"path": str(original)})
    if filled.status_code == 507:
        pytest.skip("this filesystem does not support hard links, so a copy was needed")
    assert filled.status_code == 200, filled.get_json()
    assert filled.get_json()["linked"] is True
    ticket = app.extensions["cutroom_upload_storage"].tickets[(project["id"], pre.get_json()["upload_token"])]
    assert os.path.samestat(ticket.path.stat(), original.stat())


def test_local_copy_checks_space_before_copying_and_keeps_the_original(app, tmp_path, monkeypatch):
    client = app.test_client()
    project = client.post("/api/projects", json={"name": "Elsewhere"}).get_json()["project"]
    before = client.get(f"/api/projects/{project['id']}").get_json()
    original = tmp_path / "data" / "Videos" / "far.wav"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"RIFF" + b"\3" * (2 * 1024**2))
    content, size = original.read_bytes(), original.stat().st_size
    real_usage = shutil.disk_usage

    def other_drive(source, target):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(upload_storage.os, "link", other_drive)
    low_space(monkeypatch, upload_storage.RESERVE_BYTES + size // 2)
    pre = admit_local(client, project, original)
    assert pre.status_code == 201, pre.get_json()
    token = pre.get_json()["upload_token"]
    storage = app.extensions["cutroom_upload_storage"]
    staging = storage.tickets[(project["id"], token)].path
    refused = client.post(f"{pre.get_json()['upload_url']}/local", json={"path": str(original)})
    assert refused.status_code == 507, refused.get_json()
    assert refused.get_json()["error"] == "insufficient_storage"
    # Nothing was copied, the reservation is released, and the original and edit are unchanged.
    assert not staging.exists() and (project["id"], token) not in storage.tickets
    assert original.read_bytes() == content
    assert client.get(f"/api/projects/{project['id']}").get_json() == before

    monkeypatch.setattr(upload_storage.shutil, "disk_usage", real_usage)
    pre = admit_local(client, project, original)
    copied = client.post(f"{pre.get_json()['upload_url']}/local", json={"path": str(original)})
    assert copied.status_code == 200, copied.get_json()
    assert copied.get_json()["linked"] is False
    ticket = storage.tickets[(project["id"], pre.get_json()["upload_token"])]
    assert ticket.path.read_bytes() == content and not os.path.samestat(ticket.path.stat(), original.stat())
    assert original.read_bytes() == content
