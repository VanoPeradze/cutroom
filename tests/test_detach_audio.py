"""Separate a video's sound without cloning its media or changing its picture."""
import copy

import pytest

from cutroom.editing import ManualEditError, apply_manual_edit
from cutroom.frame_rates import project_export_fps
from cutroom.layer_tracks import protected_layer_assets, track_audio_settings, validate_layer_tracks
from cutroom.render import build_filter_graph
from cutroom.render_inventory import compile_render_inputs
from test_media_library import ASSET, add, api, project
from test_media_render import media, pixel, project as render_project, render, samples, tone_level


def edit(value, action, **fields):
    apply_manual_edit(value, {"action": action, **fields})


def video(value, **fields):
    value["assets"][ASSET].update(kind="video", width=160, height=90, status="ready", has_audio=True)
    return add(value, **fields)


@pytest.mark.parametrize("tracked", [False, True])
def test_detach_preserves_mix_and_picture_with_one_undo_and_independent_timing(tracked):
    value = project()
    clip = video(value, start=1, end=6, source_start=2, speed=2, role="effects", fade_in=.2,
                 fade_out=.5, volume_db=-7, motion="zoom_in", x=.25, w=.5)
    edit(value, "media_set_opacity", clip_id=clip["id"], opacity_percent=30)
    if tracked:
        edit(value, "layer_tracks_enable")
        lane = value["manual"]["media_clips"][0]["track_id"]
        edit(value, "layer_track_audio", track_id=lane, gain_db=-5)
    original = copy.deepcopy(value)
    edit(value, "media_detach_audio", clip_id=clip["id"])
    picture, sound = value["manual"]["media_clips"]
    assert picture == {**original["manual"]["media_clips"][0], "audio_enabled": False, "fade_in": 0, "fade_out": 0}
    assert value["assets"] == original["assets"]
    assert sound["audio_only"] and sound["id"] != clip["id"] and sound["speed"] == 1
    assert not sound.keys() & {"opacity_percent", "video_source_start"}
    assert sound["motion"] == "none" and sound["w"] == 1 and sound["x"] == 0
    for field in ("asset_id", "start", "end", "source_start", "volume_db", "muted", "audio_enabled",
                  "fade_in", "fade_out", "role"):
        assert sound[field] == clip[field]
    if tracked:
        model = validate_layer_tracks(value)
        assert next(t for t in model["tracks"] if t["id"] == sound["track_id"])["kind"] == "audio"
        assert track_audio_settings(value, sound["track_id"]) == track_audio_settings(value, lane)
    else:
        assert "track_id" not in sound
    edit(value, "undo")
    for key in ("media_clips", "layer_tracks"):
        assert value["manual"].get(key) == original["manual"].get(key)
    edit(value, "redo")
    assert value["manual"]["media_clips"] == [picture, sound]
    edit(value, "media_move", clip_id=sound["id"], start=3)
    edit(value, "media_split", clip_id=sound["id"], time=5)
    edit(value, "media_slip", clip_id=sound["id"], source_start=1)
    edit(value, "media_trim", clip_id=sound["id"], edge="start", time=3.5)
    kept, left, right = value["manual"]["media_clips"]
    assert kept == picture and left["source_start"] == 1.5 and right["source_start"] == 4
    assert all(c["audio_only"] and "video_source_start" not in c for c in (left, right))
    edit(value, "media_remove", clip_id=picture["id"])
    assert [e.media["kind"] for e in compile_render_inputs(value).inputs("library")] == ["audio", "audio"]
    assert value["assets"] == original["assets"]


@pytest.mark.parametrize("failure", ["locked", "silent", "disabled", "already_off", "wrong_kind", "stale", "ambiguous"])
def test_detach_rejection_never_changes_project_or_history(failure):
    value = project()
    clip = video(value)
    if failure == "locked":
        edit(value, "layer_tracks_enable")
        edit(value, "layer_track_lock", track_id=value["manual"]["media_clips"][0]["track_id"], locked=True)
    elif failure == "silent":
        value["assets"][ASSET]["has_audio"] = False
    elif failure == "disabled":
        clip["enabled"] = False
    elif failure == "already_off":
        clip["audio_enabled"] = False
    elif failure == "wrong_kind":
        value["assets"][ASSET]["kind"] = "audio"
    elif failure == "ambiguous":
        value["manual"]["media_clips"].append(copy.deepcopy(clip))
    before = copy.deepcopy(value)
    with pytest.raises(ManualEditError):
        edit(value, "media_detach_audio", clip_id=clip["id"] if failure != "stale" else "stale")
    assert value == before


@pytest.mark.parametrize("action,fields", [
    ("media_detach_audio", {}), ("media_transform", {"x": .25, "y": 0, "w": .5, "h": 1}),
    ("media_set_opacity", {"opacity_percent": 50}), ("media_update", {"speed": 2}),
    ("media_update", {"audio_enabled": False}), ("media_reorder", {"position": "back"}),
])
def test_detached_sound_cannot_be_reinterpreted_as_picture(action, fields):
    value = project()
    clip = video(value)
    edit(value, "media_detach_audio", clip_id=clip["id"])
    sound = value["manual"]["media_clips"][-1]
    before = copy.deepcopy(value)
    with pytest.raises(ManualEditError):
        edit(value, action, clip_id=sound["id"], **fields)
    assert before == value


def test_api_detach_checks_revision_persists_and_uses_one_original(api):
    _, client, store, pid = api
    value = store.load(pid)
    clip = video(value)
    store.save(value)
    url = f"/api/projects/{pid}/manual/edit"
    rev = store.load(pid)["revision"]
    payload = {"action": "media_detach_audio", "clip_id": clip["id"], "expected_revision": rev}
    assert client.post(url, json={**payload, "expected_revision": rev - 1}).status_code == 409
    assert client.post(url, json={**payload, "audio_only": True}).status_code == 400
    assert store.load(pid)["revision"] == rev
    response = client.post(url, json=payload)
    assert response.status_code == 200, response.get_json()
    public = response.get_json()["project"]
    picture, sound = public["manual"]["media_clips"]
    assert sound["audio_only"] and not picture["audio_enabled"]
    assert [picture, sound] == store.load(pid)["manual"]["media_clips"]
    assert list(public["assets"]) == [ASSET]
    bound = next(row for row in public["timeline_bindings"]["clips"] if row["id"] == sound["id"])
    assert bound["state"]["audio_only"] and bound["source_ref"] == f"asset:{ASSET}"
    assert client.post(url, json=payload).status_code == 409


@pytest.mark.parametrize("missing", ["path", "preview_path"])
def test_detach_refuses_unavailable_original_or_preview_before_history(api, missing):
    _, client, store, pid = api
    value = store.load(pid)
    clip = video(value)
    value["assets"][ASSET][missing] = f"media/assets/{ASSET}/missing.mp4"
    store.save(value)
    before = store.state_path(pid).read_bytes()
    response = client.post(f"/api/projects/{pid}/manual/edit", json={
        "expected_revision": store.load(pid)["revision"], "action": "media_detach_audio", "clip_id": clip["id"]})
    assert response.status_code == 409
    assert before == store.state_path(pid).read_bytes()


def test_detached_audio_tracks_keep_their_identity_in_group_and_roll_edits():
    value = project()
    clip = video(value, start=1, end=5, speed=2, muted=True)
    edit(value, "media_detach_audio", clip_id=clip["id"])
    edit(value, "layer_tracks_enable")
    picture, sound = value["manual"]["media_clips"]
    assert sound["muted"]
    fps = project_export_fps(value)
    edit(value, "layers_split", clip_ids=[sound["id"], picture["id"]], frame=3*fps)
    left, right = [row for row in value["manual"]["media_clips"] if row.get("audio_only")]
    assert right["source_start"] == 2 and "video_source_start" not in right
    edit(value, "media_roll", left_id=left["id"], right_id=right["id"], frame=4*fps)
    right = next(row for row in value["manual"]["media_clips"] if row["id"] == right["id"])
    assert right["source_start"] == 3 and "video_source_start" not in right
    edit(value, "layers_join", clip_ids=[left["id"], right["id"]])
    assert [row for row in value["manual"]["media_clips"] if row.get("audio_only")] == [sound]
    edit(value, "layers_duplicate", clip_ids=[sound["id"], picture["id"]], start=6)
    copies = [row for row in value["manual"]["media_clips"] if row["start"] == 6]
    assert len(copies) == 2 and sum(bool(row.get("audio_only")) for row in copies) == 1
    edit(value, "layer_track_lock", track_id=sound["track_id"], locked=True)
    assert ASSET in protected_layer_assets(value)
    edit(value, "media_remove", clip_id=picture["id"])
    with pytest.raises(ManualEditError):
        edit(value, "media_remove", clip_id=sound["id"])


def test_real_detached_video_sound_moves_without_video_or_doubled_tone(media, tmp_path):
    value = render_project()
    value["sources"]["A"]["has_audio"] = False
    value["assets"][ASSET] = {"id": ASSET, "path": "source.mp4", "duration": 3, "picture_end": 3}
    clip = video(value, start=0, end=1, source_start=1, volume_db=-6)
    edit(value, "layer_tracks_enable")
    edit(value, "media_detach_audio", clip_id=clip["id"])
    sound = value["manual"]["media_clips"][-1]
    edit(value, "media_move", clip_id=sound["id"], start=2)
    graph, _, has_audio = build_filter_graph(value, 160, 90)
    assert has_audio and "[2:a]" in graph and "[2:v]" not in graph and "[1:a]" not in graph
    result = render(value, media, tmp_path)
    ffmpeg = media[1]
    assert pixel(ffmpeg, result, .5)[1] > 200  # Green overlay.
    assert pixel(ffmpeg, result, 2.5)[2] > 200  # Blue background behind detached audio.
    signal = samples(ffmpeg, result)
    assert tone_level(signal, .4, 440) < .003
    assert tone_level(signal, 2.4, 440) == pytest.approx(.15, abs=.02)
