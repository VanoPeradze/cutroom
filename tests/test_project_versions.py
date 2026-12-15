"""Exercise recovery at the HTTP and on-disk transaction boundaries."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from cutroom import director, project_versions as versions
from cutroom import projects
from cutroom.projects import ProjectStore
from cutroom.render import _render_input_fingerprint
from test_director_rebuild_cache import semantic_project
from test_media_append import api as media_api, library_api, post, ASSET
from test_reel_proposals import api, apply, review


def url(api):
    return f"/api/projects/{api[3]}/versions"


def revision(api):
    return api[2].load(api[3])["revision"]


def save(api, name="My first version"):
    result = api[1].post(url(api), json={"expected_revision": revision(api), "name": name})
    assert result.status_code == 201, result.get_json()
    return result.get_json()["versions"][0]


def restore(api, row, **overrides):
    return api[1].post(url(api) + "/" + row["id"] + "/restore", json={
        "expected_revision": revision(api), "confirm": True, **overrides})


def test_version_restores_edit_without_rolling_back_imports_exports_or_revision(api):
    _, client, store, pid, _ = api
    old = store.load(pid)
    raw = store.state_path(pid).read_bytes()
    row = save(api, "התחלה")
    assert store.state_path(pid).read_bytes() == raw
    assert row["name"] == "התחלה" and row["kind"] == "named"
    assert row["duration"] == 18 and row["revision"] == old["revision"]
    assert set(row) == {"id", "name", "kind", "created_at", "revision", "duration"}
    assert store.versions(pid) == ProjectStore(store.settings).versions(pid)

    def replace(p):
        p["name"] = "Keep this project name"
        p["exports"].append({"name": "latest.mp4"})
        p["settings"]["aspect"] = "16:9"
        p["analysis"]["transcript"]["segments"][0]["text"] = "New words."
        p["analysis"]["cache_fingerprints"] = {"source": "stale"}
        p["manual"]["_history"] = {"undo": [{}], "redo": []}
        p["sources"]["A"]["thumbnail_names"] = ["fresh.jpg"]
        aid = "asset_" + "a"*32
        p["assets"][aid] = {"id": aid, "kind": "image", "path": f"media/assets/{aid}/added.jpg"}
    changed = store.update(pid, replace)
    assert _render_input_fingerprint(old) != _render_input_fingerprint(changed)
    response = restore(api, row)
    assert response.status_code == 200, response.get_json()
    restored = store.load(pid)
    assert response.get_json() == {"revision": changed["revision"] + 1, "project_id":pid}
    for key in ("name", "exports", "assets", "sources"):
        assert restored[key] == changed[key]
    assert restored["analysis"] == old["analysis"]
    assert restored["manual"]["history"] == {"undo_count": 0, "redo_count": 0}
    assert "_history" not in restored["manual"]
    assert restored["settings"] == old["settings"]
    assert restored["draft"] == old["draft"]
    rows = client.get(url(api)).get_json()["versions"]
    assert len(rows) == 2 and rows[0]["name"] == "Before restore" and rows[0]["kind"] == "safety"
    assert restore(api, rows[0]).status_code == 200
    recovered = store.load(pid)
    assert recovered["analysis"]["transcript"] == changed["analysis"]["transcript"]
    assert "cache_fingerprints" not in recovered["analysis"]
    assert _render_input_fingerprint(recovered) == _render_input_fingerprint(changed)


def test_bad_name_stale_requests_busy_and_confirmation_guards(api, monkeypatch):
    app, client, store, pid, _ = api
    rev = revision(api)
    for fields in ({"name":None}, {"name":" "}, {"name":"a"*65}, {"name":"a\tb"}, {"name":"Test","id":"xyz"},
                   {"name":"Test", "expected_revision":True}):
        assert client.post(url(api), json={"expected_revision":rev, **fields}).status_code == 400
    row = save(api)
    for fields in ({"confirm":False}, {"confirm":1}, {"payload":{}}, {"expected_revision":True}):
        assert restore(api, row, **fields).status_code == 400
    assert restore(api, {"id": "unknown"}).status_code == 400
    store.patch(pid, {"name":"modified"})
    original = store.state_path(pid).read_bytes()
    assert restore(api, row, expected_revision=rev).status_code == 409
    path = url(api) + "/" + row["id"]
    assert client.delete(path, json={"expected_revision":rev,"confirm":True}).status_code == 409
    assert client.delete(path, json={"expected_revision":rev+1}).status_code == 400
    assert client.post(url(api), json={"name":"version","expected_revision":rev}).status_code == 409
    with monkeypatch.context() as patch:
        patch.setattr(app.extensions["cutroom_jobs"], "active", lambda **kw: [True])
        assert restore(api, row).get_json()["error"] == "project_busy"
        assert client.delete(path, json={"expected_revision":rev+1,"confirm":True}).status_code == 409
    assert client.delete(path, json={"expected_revision":rev+1,"confirm":True}).status_code == 200
    assert restore(api, row).status_code == 404
    assert store.state_path(pid).read_bytes() == original


@pytest.mark.parametrize("problem", ["removed","replaced","generation","added_b","locked","damaged","disk"])
def test_unavailable_or_replaced_media_and_failed_safety_write_never_modify_project(api, problem, monkeypatch):
    _, _, store, pid, media = api
    row = save(api)
    if problem == "removed":
        media.unlink()
    elif problem == "replaced":
        media.write_bytes(b"different")
    elif problem == "generation":
        store.update(pid, lambda p:p["sources"]["A"].update(generation="new"))
    elif problem == "added_b":
        store.update(pid, lambda p:p["sources"].update(B=p["sources"]["A"]))
    elif problem == "locked":
        store.update(pid, lambda p:p["manual"]["track_locks"].update(A=True))
    elif problem == "damaged":
        path = store.project_dir(pid) / "versions" / (row["id"] + ".crv")
        path.write_bytes(path.read_bytes()[:-6])
    elif problem == "disk":
        def fail(*args, **kwargs):
            raise OSError("disk full")
        monkeypatch.setattr(versions.tempfile, "mkstemp", fail)
    original = store.state_path(pid).read_bytes()
    assert restore(api, row).status_code == 409
    assert store.state_path(pid).read_bytes() == original


def test_named_limit_safety_rotation_and_project_removal(api, monkeypatch):
    _, client, store, pid, _ = api
    monkeypatch.setattr(versions, "NAMED_LIMIT", 1)
    monkeypatch.setattr(versions, "AUTOMATIC_LIMIT", 2)
    row = save(api)
    assert client.post(url(api),json={"expected_revision":revision(api),"name":"overflow"}).status_code == 409
    for _ in range(4):
        assert restore(api,row).status_code == 200
    history = client.get(url(api)).get_json()
    assert len(history["versions"]) == 3 and history["versions"][-1] == row
    folder = store.project_dir(pid) / "versions"
    assert len(list(folder.iterdir())) == 3
    store.delete(pid)
    assert not folder.exists()


def test_restore_keeps_oldest_safety_point_if_commit_fails(api, monkeypatch):
    _, _, store, pid, _ = api
    monkeypatch.setattr(versions, "AUTOMATIC_LIMIT", 1)
    row = save(api)
    assert restore(api, row).status_code == 200
    first = store.versions(pid)["versions"][0]
    before = store.state_path(pid).read_bytes()
    def fail(*args, **kwargs):
        raise OSError("disk full after checkpoint")
    with monkeypatch.context() as patch:
        patch.setattr(projects, "atomic_write_json", fail)
        with pytest.raises(OSError):
            store.restore_version(pid, first["id"], revision(api))
    assert store.state_path(pid).read_bytes() == before
    assert first in store.versions(pid)["versions"]
    assert restore(api, first).status_code == 200
    assert len(store.versions(pid)["versions"]) == 2


def test_recall_preserves_clip_levels_titles_and_detached_audio_and_protects_missing_library_files(media_api):
    _, _, store, pid = media_api
    store.update(pid, lambda p: p["manual"].update(track_locks={"A":False, "B":False}))
    before = save(media_api, "Original")
    assert post(media_api, "media_add", start=2, end=4, audio_enabled=True).status_code == 200
    media = store.load(pid)["manual"]["media_clips"][0]
    assert post(media_api, "media_detach_audio", clip_id=media["id"]).status_code == 200
    assert post(media_api, "text_add", kind="title", start=1, end=2, text="A title").status_code == 200
    clip = store.load(pid)["manual"]["source_tracks"]["A"][0]
    assert post(media_api, "sequence_clip_audio", slot="A", clip_id=clip["id"],
                audio_gain=.75, fade_in=.15, fade_out=.25).status_code == 200
    saved = store.load(pid)
    ready = save(media_api, "Audio cut")
    assert restore(media_api, before).status_code == 200
    assert not store.load(pid)["manual"].get("media_clips")
    assert restore(media_api, ready).status_code == 200
    restored = store.load(pid)
    for key in ("source_tracks", "media_clips", "text_clips", "caption_corrections"):
        assert restored["manual"][key] == saved["manual"][key]
    assert _render_input_fingerprint(restored) == _render_input_fingerprint(saved)
    assert restore(media_api, before).status_code == 200
    preserved = store.state_path(pid).read_bytes()
    (store.project_dir(pid) / saved["assets"][ASSET]["path"]).unlink()
    assert restore(media_api, ready).status_code == 409
    assert store.state_path(pid).read_bytes() == preserved


def test_concurrent_restores_of_same_revision_only_commit_once(api):
    app, _, store, pid, _ = api
    row = save(api)
    rev = revision(api)
    def run(_):
        with app.test_client() as client:
            return client.post(url(api) + "/" + row["id"] + "/restore",
                               json={"expected_revision":rev, "confirm":True}).status_code
    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(run, (0,1))) == [200,409]
    assert revision(api) == rev + 1
    assert len(store.versions(pid)["versions"]) == 2


def test_applied_reel_and_director_replacements_have_recoverable_checkpoints(api, semantic_project):
    _, _, store, pid, _ = api
    original = store.load(pid)
    proposal = review(api).get_json()["proposal"]
    assert not store.versions(pid)["versions"]
    assert apply(api, proposal).status_code == 200
    row = store.versions(pid)["versions"][0]
    assert row["name"] == "Before Reel replacement"
    assert restore(api, row).status_code == 200
    assert store.load(pid)["draft"] == original["draft"]
    store, settings, pid, _, context = semantic_project
    old = store.load(pid)
    assert not store.versions(pid)["versions"]
    director.analyze_project(context(), pid, store, settings)
    snapshot = store.versions(pid)["versions"][0]
    assert snapshot["name"] == "Before AI rebuild"
    result = store.restore_version(pid, snapshot["id"], store.load(pid)["revision"])
    assert result["draft"] == old["draft"]
