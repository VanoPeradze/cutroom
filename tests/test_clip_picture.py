"""Source color and motion follow the edited occurrence on the A/B clock."""
from __future__ import annotations

import copy
import shutil
import subprocess

import pytest

from cutroom import render
from cutroom.editing import ManualEditError, apply_manual_edit
from cutroom.ffmpeg_compat import export_capabilities
from cutroom.interchange import left_out
from cutroom.manual_clips import WindowReader
from cutroom.range_export import ExportRange
from cutroom.sequence import editor_sequence_snapshot
from test_sequence_editing import edit, project
from test_source_tracks_render import project as render_project
from test_timeline_bindings_api import bindings_api, get_project, post_edit


def clips(value, slot="A"):
    return editor_sequence_snapshot(value)["source_tracks"][slot]


def adjust(value, patch, slot="A", index=0):
    edit(value, "clip_picture", slot=slot, clip_id=clips(value, slot)[index]["id"], picture=patch)


def test_clip_grade_and_reset_preserve_other_shots_framing_sound_and_history():
    value = project()
    edit(value, "crop", slot="B", start=0, end=4, x=.4, y=.6, zoom=1.4)
    clip_id = clips(value, "B")[0]["id"]
    edit(value, "clip_audio", slot="B", clip_id=clip_id, audio_enabled=True, audio_gain=.25)
    edit(value, "speed", slot="B", clip_id=clip_id, speed=2)
    before = copy.deepcopy(value)
    adjust(value, {"look": "none", "motion": "still"}, "B")
    assert value == before
    adjust(value, {"look": "mono", "motion": "push_in"}, "B")
    assert render._render_input_fingerprint(value) != render._render_input_fingerprint(before)
    assert "source clip color and motion" in left_out(value)
    original = clips(value, "B")
    changed = copy.deepcopy(original)
    picture = changed[0].pop("picture")
    assert picture["look"] == "mono" and picture["amount"] == .12
    assert changed == clips(before, "B")
    assert clips(value) == clips(before)
    assert value["analysis"] == before["analysis"]
    apply_manual_edit(value, {"action": "undo"})
    assert clips(value, "B") == changed
    apply_manual_edit(value, {"action": "redo"})
    assert clips(value, "B") == original
    adjust(value, {}, "B")
    assert clips(value, "B") == changed
    assert "source clip color and motion" not in left_out(value)


@pytest.mark.parametrize("bad", [
    None, [], False, "warm", {"look": []}, {"look": 0}, {"motion": {}}, {"motion": ["pan_left"]},
    {"look": "none,negate"}, {"motion": "rotate"}, {"lut_id": "0" * 16}, {"from": .1}, {"to": .9},
    {"exposure": True}, {"contrast": float("nan")}, {"temperature": 1.1}, {"saturation": "0.5"},
    {"amount": .009}, {"amount": .5001}, {"amount": float("inf")}, {"amount": 10**400},
])
def test_invalid_picture_never_spends_undo_or_mutates_the_edit(bad):
    value = project()
    adjust(value, {"look": "warm"})
    prior = copy.deepcopy(value)
    with pytest.raises(ManualEditError):
        adjust(value, bad)
    assert value == prior


def test_locked_and_stale_clips_cannot_retarget_nearby_picture():
    value = project()
    apply_manual_edit(value, {"action": "set_track_lock", "slot": "A", "locked": True})
    adjust(value, {"look": "warm"}, "B")
    previous = copy.deepcopy(value)
    with pytest.raises(ManualEditError, match="locked"):
        adjust(value, {"look": "mono"})
    with pytest.raises(ManualEditError, match="clip changed"):
        edit(value, "clip_picture", slot="B", clip_id="gone", picture={"look": "cool"})
    assert value == previous


def test_picture_uses_the_displayed_revision_and_round_trips_in_public_clip_state(bindings_api):
    _, value = get_project(bindings_api)
    clip_id = value["editor_sequence"]["source_tracks"]["A"][0]["id"]
    payload = dict(action="sequence_clip_picture", slot="A", clip_id=clip_id, picture={"look": "mono"})
    assert post_edit(bindings_api, payload).status_code == 400
    payload["expected_revision"] = value["revision"]
    assert post_edit(bindings_api, {**payload, "picture": {"motion": []}}).status_code == 400
    assert post_edit(bindings_api, payload).status_code == 200
    assert post_edit(bindings_api, {**payload, "picture": {}}).status_code == 409
    _, saved = get_project(bindings_api)
    picture = saved["editor_sequence"]["source_tracks"]["A"][0]["picture"]
    binding = next(c for c in saved["timeline_bindings"]["clips"] if c["id"] == clip_id)
    assert picture["look"] == "mono" and binding["state"]["picture"] == picture


def test_motion_stays_on_the_same_frames_as_a_shot_is_split_moved_and_regraded():
    value = project()
    adjust(value, {"motion": "pan_left", "amount": .25})
    fingerprint = WindowReader(value).fingerprint(.25, 3.75)
    edit(value, "split", slot="A", time=1)
    assert WindowReader(value).fingerprint(.25, 3.75) == fingerprint
    assert clips(value)[0]["picture"]["to"] == .25
    adjust(value, {"temperature": .6, "motion": "pan_left"}, index=1)
    assert WindowReader(value).fingerprint(.25, 3.75) != fingerprint
    piece = clips(value)[1]
    assert piece["picture"]["from"] == .25 and piece["picture"]["to"] == 1
    edit(value, "duplicate", slot="A", clip_id=piece["id"], start=10)
    duplicate = clips(value)[-1]
    assert duplicate["picture"] == piece["picture"] and duplicate["id"] != piece["id"]
    adjust(value, {"motion": "pull_out"}, index=-1)
    assert "from" not in clips(value)[-1]["picture"]
    edit(value, "move", slot="A", clip_id=piece["id"], start=15)
    assert clips(value)[-1]["picture"] == piece["picture"]


@pytest.mark.parametrize("fade", [0, .1])
def test_trim_uses_the_visible_part_of_the_original_motion_and_can_reveal_it_again(fade):
    value = project()
    adjust(value, {"motion": "push_in"})
    identity = clips(value)[0]["id"]
    edit(value, "clip_audio", slot="A", clip_id=identity, fade_in=fade)
    edit(value, "trim_edge", slot="A", start=0, end=4, edge="start", time=1)
    assert clips(value)[0]["picture"]["from"] == .25
    edit(value, "trim", slot="A", clip_id=clips(value)[0]["id"], start=1, end=3, source_start=1)
    assert clips(value)[0]["picture"]["to"] == .75
    edit(value, "trim_edge", slot="A", start=1, end=3, edge="end", time=4)
    edit(value, "trim_edge", slot="A", start=1, end=4, edge="start", time=0)
    assert not clips(value)[0]["picture"].keys() & {"from", "to"}


def visual_edit(layout="A"):
    value = render_project(layout)
    value["manual"].pop("source_tracks")
    for source in value["sources"].values():
        source["has_audio"] = False
    return value


PIXELS = 160 * 100 * 3


def decode(value, tmp_path, scope=None):
    """Probe the complete composition without introducing losses from a codec."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg unavailable")
    graph, maps, _ = render.build_filter_graph(value, 160, 100)
    fps = value["settings"]["fps"]
    count = 4 * fps
    if scope:
        graph, maps = scope.mapped_graph(graph, maps, trim_audio=True)
        count = scope.end_frame - scope.start_frame
    script = tmp_path / "shot.ff"
    script.write_text(graph, encoding="utf-8")
    args = [ffmpeg, "-v", "error", "-filter_complex_threads", "2", "-f", "lavfi", "-i",
            "color=c=red:s=160x100:r=30:d=4,drawbox=x=44:y=45:w=8:h=10:color=white:t=fill"]
    if "[1:v]" in graph:
        args += ["-f", "lavfi", "-i", "color=c=blue:s=160x100:r=30:d=4"]
    result = subprocess.run([*args, *export_capabilities(ffmpeg).graph_file_args(script), *maps,
                             "-r", str(fps), "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                            capture_output=True, timeout=20, check=True)
    assert len(result.stdout) == PIXELS * count
    return result.stdout


def marker(video, frame):
    """Horizontal position of a white registration mark against red."""
    row = PIXELS * frame + 50 * 160 * 3
    columns = [x for x in range(160) if video[row + 3*x + 1] > 160]
    return (columns[0] + columns[-1] + 1) / 2


@pytest.mark.parametrize("motion, positions", [
    ("push_in", [44, 40, 36]), ("pull_out", [36, 40, 44]),
    ("pan_right", [52, 32, 12]), ("pan_left", [12, 32, 52]),
])
def test_motion_across_a_real_rendered_cut_matches_the_unsplit_shot(tmp_path, motion, positions):
    value = visual_edit()
    adjust(value, {"motion": motion, "amount": .5})
    before = decode(value, tmp_path)
    assert [marker(before, f) for f in (30, 60, 90)] == pytest.approx(positions, abs=1.1)
    edit(value, "split", slot="A", time=2)
    assert decode(value, tmp_path) == before


def test_real_stack_only_changes_selected_shot_and_pane(tmp_path):
    value = visual_edit("stacked")
    edit(value, "split", slot="B", time=2)
    before = decode(value, tmp_path)
    adjust(value, {"look": "mono", "motion": "push_in"}, slot="B", index=1)
    after = decode(value, tmp_path)
    assert before[:60 * PIXELS] == after[:60 * PIXELS]
    for i in range(60, 120):
        start, bottom, end = i * PIXELS, i * PIXELS + 30 * 160 * 3, (i+1) * PIXELS
        assert before[start+2] > 220 and max(after[start:start+3]) - min(after[start:start+3]) < 3
        assert before[bottom:end] == after[bottom:end]


def test_one_frame_source_and_camera_cuts_do_not_erase_the_first_picture(tmp_path):
    value = visual_edit()
    adjust(value, {"motion": "push_in", "amount": .5})
    before = decode(value, tmp_path)
    edit(value, "split", slot="A", time=1/30)
    assert decode(value, tmp_path) == before
    edit(value, "layout", start=0, end=1/30, layout="B")
    after = decode(value, tmp_path)
    assert after[2] > 220 and after[0] < 10
    assert after[PIXELS:] == before[PIXELS:]


def test_global_zoom_keeps_the_chosen_anchor_as_scale_changes(tmp_path):
    value = visual_edit()
    value["manual"]["keyframes"] = [{"time": 0, "zoom": 1}, {"time": 2, "zoom": 1.5}]
    video = decode(value, tmp_path)
    assert [marker(video, f) for f in (0, 30, 60, 90)] == pytest.approx([48, 40, 32, 32], abs=1.1)


def test_marked_export_keeps_the_original_60fps_motion_phase(tmp_path):
    value = visual_edit()
    value["settings"]["fps"] = 60
    adjust(value, {"look": "mono", "motion": "pan_right", "amount": .25})
    whole = decode(value, tmp_path)
    selection = decode(value, tmp_path, ExportRange(60, 180, 60))
    assert selection == whole[60 * PIXELS:180 * PIXELS]
