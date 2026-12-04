from __future__ import annotations

import os
from pathlib import Path

import pytest

from cutroom import local_files
from cutroom.config import load_settings
from server import create_app


@pytest.fixture()
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("CUTROOM_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CUTROOM_NO_BROWSER", "1")
    settings = load_settings()
    settings.raw["ai"]["enabled"] = False
    application = create_app(settings)
    application.config.update(TESTING=True)
    return application


def test_listing_shows_folders_and_media_only(tmp_path):
    (tmp_path / "Shoot").mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "clip.MP4").write_bytes(b"x" * 10)
    (tmp_path / "song.wav").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("no")
    data = local_files.listing(str(tmp_path))
    assert [row["name"] for row in data["folders"]] == ["Shoot"]
    assert [(row["name"], row["kind"], row["size"]) for row in data["files"]] == [("clip.MP4", "video", 10), ("song.wav", "audio", 1)]
    assert data["parent"] == str(tmp_path.parent)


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
