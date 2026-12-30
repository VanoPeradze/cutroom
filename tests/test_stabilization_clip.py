"""Shot copies must resolve the real source span without moving the edit."""
import copy
import shutil
import subprocess
from types import SimpleNamespace

import pytest
import server

from cutroom import stabilization, stabilization_assets
from cutroom.config import load_settings
from cutroom.sequence import editor_sequence_snapshot
from test_media_render import samples, tone_level
from test_stabilization_api import api, pending_copy, start


@pytest.mark.parametrize("offset", [True, False])
def test_real_partial_copy_preserves_early_audio_and_variable_frame_edges(tmp_path, monkeypatch, offset):
    monkeypatch.setenv("CUTROOM_DATA_DIR", str(tmp_path / "data"))
    settings = load_settings()
    if not (shutil.which(settings.ffmpeg) and shutil.which(settings.ffprobe)
            and stabilization.stabilization_capability(settings)["available"]):
        pytest.skip("Requires FFmpeg, ffprobe and libvidstab")
    source, target = tmp_path / "camera.mp4", tmp_path / "shot.mp4"
    effect = "setpts=PTS+0.3/TB" if offset else "setpts=PTS+0.04*floor(N/5)/TB"
    subprocess.run([
        settings.ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=3",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
        "-vf", effect, "-threads", "2", "-fps_mode", "passthrough", "-enc_time_base:v", "filter",
        "-c:v", "libx264", "-c:a", "aac", str(source),
    ], check=True, capture_output=True, timeout=30)
    start, length = (.155, .55) if offset else (2., 1.)
    stabilization.stabilize_video(source, target, settings, clip_range=(start, length))
    metadata = stabilization.probe_media(target, settings)
    assert metadata["audio_start_time"] == pytest.approx(0, abs=.002)
    assert metadata["audio_duration"] == pytest.approx(length, abs=.025)
    assert tone_level(samples(settings.ffmpeg, target), .01, 440) > .07
    if offset:
        assert metadata["video_start_time"] == pytest.approx(.145, abs=.002)
    else:
        assert metadata["frame_count"] < 30


@pytest.mark.parametrize("clip_id,status", [
    ("", 400), (None, 400), (True, 400), ({"start": 1}, 400), ("B:sequence:0:0", 409),
])
def test_invalid_clip_never_starts_a_full_recording_job(api, clip_id, status):
    app, client, store, pid, _ = api
    before = store.load(pid)
    assert start(client, store, pid, clip_id=clip_id).status_code == status
    assert store.load(pid) == before
    assert not app.extensions["cutroom_jobs"].active()


def test_virtual_clip_on_b_uses_saved_offset_and_revision(api):
    app, client, store, pid, _ = api
    def configure(value):
        value["sources"]["B"] = {**value["sources"]["A"], "generation": "gen-b"}
        value["manual"]["source_mixer"] = {"sync_offset": .25}
        value["draft"]["keep_ranges"] = [{"start": 0, "end": .5}, {"start": 1.25, "end": 1.75}]
    before = store.update(pid, configure)
    selected = editor_sequence_snapshot(before)["source_tracks"]["B"][-1]
    assert selected["source_start"] == 1
    args = dict(slot="B", clip_id=selected["id"])
    assert start(client, store, pid, **args, expected_revision=before["revision"]-1).status_code == 409
    response = start(client, store, pid, **args)
    assert response.status_code == 202
    app.extensions["cutroom_jobs"].shutdown(wait=True)
    asset = store.load(pid)["assets"][response.get_json()["asset_id"]]
    assert asset["_stabilization"]["clip"] == {"id": selected["id"], "start": 1, "duration": .5}
    assert "B 1.000-1.500s" in asset["name"]
    assert "_stabilization" not in response.get_json()["asset"]
    assert store.load(pid)["manual"] == before["manual"]


def test_short_shot_storage_check_uses_only_the_clip(api, monkeypatch):
    app, client, store, pid, _ = api
    store.update(pid, lambda p: p["sources"]["A"].update(duration=7200, width=3840, height=2160))
    monkeypatch.setattr(server.shutil, "disk_usage", lambda _: SimpleNamespace(free=2 * 1024**3))
    assert start(client, store, pid).status_code == 507
    assert start(client, store, pid, clip_id="A:sequence:0:0").status_code == 202
    app.extensions["cutroom_jobs"].shutdown(wait=True)


def test_retimed_clip_copies_the_picture_interval_at_1x_without_holds(api):
    _, _, store, pid, _ = api
    project = store.load(pid)
    clip = {"id": "A:first", "start": 0, "end": .5, "source_start": 0,
            "video_speed": 2, "video_source_start": .75}
    project["manual"]["source_tracks"] = {"A": [clip]}
    for offset, duration in ((.75, 1), (1.75, .25)):
        clip["video_source_start"] = offset
        shot = stabilization_assets.stabilization_clip(project, "A", "A:sequence:0:0")
        assert shot == {"id": "A:sequence:0:0", "start": offset, "duration": duration}
    clip["video_source_start"] = 2
    with pytest.raises(stabilization.StabilizationError):
        stabilization_assets.stabilization_clip(project, "A", "A:sequence:0:0")


def test_retry_uses_pinned_shot_even_after_the_edit_changes(api, monkeypatch):
    app, client, store, pid, source = api
    asset_id, _ = pending_copy(store, pid, source)
    window = {"id": "A:sequence:0:0", "start": .75, "duration": .5}
    def change(project):
        project["draft"]["keep_ranges"] = [{"start": 1.5, "end": 2}]
        project["assets"][asset_id]["_stabilization"]["clip"] = copy.copy(window)
    store.update(pid, change)
    monkeypatch.setattr(server, "prepare_stabilized_asset", stabilization_assets.prepare_stabilized_asset)
    seen = []
    def capture(*args, **kwargs):
        seen.append(kwargs["clip_range"])
        raise stabilization.StabilizationError("Synthetic stop")
    monkeypatch.setattr(stabilization_assets, "stabilize_video", capture)
    assert client.post(f"/api/projects/{pid}/assets/{asset_id}/prepare").status_code == 202
    app.extensions["cutroom_jobs"].shutdown(wait=True)
    assert seen == [(.75, .5)]
    assert store.load(pid)["assets"][asset_id]["status"] == "failed"


def test_damaged_clip_pin_cannot_fall_back_to_full_copy(api):
    app, client, store, pid, source = api
    asset_id, _ = pending_copy(store, pid, source)
    store.update(pid, lambda p: p["assets"][asset_id]["_stabilization"].update(clip=None))
    before = store.load(pid)
    assert client.post(f"/api/projects/{pid}/assets/{asset_id}/prepare").status_code == 409
    assert store.load(pid) == before
    assert not app.extensions["cutroom_jobs"].active()


def test_real_shot_contains_only_selected_picture_and_sound(api, monkeypatch):
    app, client, store, pid, source = api
    settings = app.extensions["cutroom_settings"]
    if not (shutil.which(settings.ffmpeg) and shutil.which(settings.ffprobe)
            and stabilization.stabilization_capability(settings)["available"]):
        pytest.skip("Requires FFmpeg, ffprobe and libvidstab")
    # Three distinct shots in one GOP. Seek between frames and stop exactly
    # on the next cut. Neither stabilization pass should see the blue frame.
    subprocess.run([
        settings.ffmpeg, "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
        "testsrc2=s=160x90:r=30:d=3,drawbox=x=0:y=0:w=iw:h=ih:c=red:t=fill:enable='lt(t,1)',"
        "drawbox=x=40:y=15:w=80:h=60:c=lime:t=fill:enable='between(t,1,2)',"
        "drawbox=x=0:y=0:w=iw:h=ih:c=blue:t=fill:enable='gte(t,2)'",
        "-f", "lavfi", "-i", "aevalsrc='0.3*sin(2*PI*if(between(t,1,2),440,880)*t)':s=48000:d=3",
        "-c:v", "libx264", "-threads", "2", "-g", "120", "-sc_threshold", "0", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(source),
    ], capture_output=True, check=True, timeout=30)
    def setup(value):
        value["sources"]["A"].update(server.probe_media(source, settings))
        value["draft"]["keep_ranges"] = [{"start": 0, "end": 1.011}, {"start": 1.011, "end": 2},
                                         {"start": 2, "end": 3}]
    before = store.update(pid, setup)
    original = source.read_bytes()
    monkeypatch.setattr(server, "prepare_stabilized_asset", stabilization_assets.prepare_stabilized_asset)
    result = start(client, store, pid, clip_id="A:sequence:1:0")
    assert result.status_code == 202, result.get_json()
    asset_id = result.get_json()["asset_id"]
    app.extensions["cutroom_jobs"].shutdown(wait=True)
    after = store.load(pid)
    asset = after["assets"][asset_id]
    assert asset["status"] == "ready", app.extensions["cutroom_jobs"].latest(pid, "prepare_asset", dedupe_key=asset_id).public()
    output = store.project_dir(pid) / asset["path"]
    metadata = stabilization.probe_media(output, settings)
    assert metadata["frame_count"] == 29
    assert metadata["audio_duration"] == pytest.approx(.989, abs=.003)
    assert metadata["has_audio"] and asset["waveform"]
    # A damaged penultimate frame can escape both the metadata check and
    # spot seeks. Decode every center pixel in presentation order.
    centers = subprocess.check_output([
        settings.ffmpeg, "-nostdin", "-v", "error", "-i", str(output), "-an",
        "-vf", "format=rgb24,crop=1:1:80:45", "-fps_mode", "passthrough",
        "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
    ], timeout=30)
    assert len(centers) == 29 * 3
    assert all(green > 190 for green in centers[1::3])
    signal = samples(settings.ffmpeg, output)
    assert tone_level(signal, .3, 440) > .2 and tone_level(signal, .3, 880) < .01
    assert after["draft"] == before["draft"] and after["manual"] == before["manual"]
    assert after["sources"] == before["sources"] and source.read_bytes() == original
