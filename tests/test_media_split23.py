"""A partial linear ramp keeps its level through subsequent independent edits."""
from array import array
import copy
import json
import shutil
import subprocess

import pytest

from cutroom.editing import ManualEditError, apply_manual_edit
from cutroom.media_library import MediaLibraryError, media_interval, validate_media_clip
from cutroom.media_render import append_media_graph
from cutroom.timeline_bindings import build_timeline_bindings
from test_media_library import ASSET, add, project


def edit(value, action, **fields):
    apply_manual_edit(value, {"action": action, **fields})
    return value["manual"]["media_clips"]


def test_repeat_split_round_trip_then_duplicate_and_reset_one_ramp():
    value = project()
    value["revision"] = 1
    row = add(value, start=1., end=5., fade_in=2., fade_out=1., volume_db=-6.)
    left, right = edit(value, "media_split", clip_id=row["id"], time=2.)
    before = copy.deepcopy([left, right])
    first, mid, last = edit(value, "media_split", clip_id=right["id"], time=2.5)
    assert first["fade_in_curve"] == [0., .5]
    assert mid["fade_in_curve"] == [.5, .75]
    assert last["fade_in_curve"] == [.75, 1.]
    assert all(part["volume_db"] == -6. for part in (first, mid, last))
    assert edit(value, "undo") == before
    assert edit(value, "redo") == [first, mid, last]
    value = json.loads(json.dumps(value))
    public = build_timeline_bindings(value)
    state = next(c["state"] for c in public["clips"] if c["id"] == mid["id"])
    assert state["fade_in_curve"] == mid["fade_in_curve"]
    duplicate = edit(value, "media_duplicate", clip_id=mid["id"], start=6.)[-1]
    assert duplicate["fade_in_curve"] == [.5, .75]
    assert duplicate["source_start"] == mid["source_start"]
    changed = edit(value, "media_update", clip_id=duplicate["id"], fade_in=.5, volume_db=2.)[-1]
    assert changed["fade_in_curve"] == [.5, .75]
    reset = edit(value, "media_update", clip_id=duplicate["id"], fade_in=.25)
    assert "fade_in_curve" not in reset[-1] and reset[1]["fade_in_curve"] == [.5, .75]


def test_detaching_a_cut_video_keeps_the_sound_envelope_only_on_the_new_audio():
    value = project()
    value["assets"][ASSET].update(kind="video", width=1280, height=720)
    row = add(value, start=0., end=4., source_start=1., speed=2., fade_out=2., audio_enabled=True)
    left, right = edit(value, "media_split", clip_id=row["id"], time=3.)
    assert right["source_start"] == 4. and right["video_source_start"] == 7.
    assert left["fade_out_curve"] == [1., .5]
    _, video, sound = edit(value, "media_detach_audio", clip_id=right["id"])
    assert "fade_out_curve" not in video and video["fade_out"] == 0
    assert sound["fade_out_curve"] == [.5, 0.] and sound["audio_only"]
    trimmed = edit(value, "media_trim", clip_id=sound["id"], edge="end", time=3.5)[-1]
    assert trimmed["fade_out_curve"] == [.5, .25]


@pytest.mark.parametrize("index,edge,at", [(0, "end", 2.2), (1, "start", 3.8)])
def test_partial_ramp_cannot_be_extended_through_its_nonunity_inner_edge(index, edge, at):
    value = project()
    row = add(value, start=1., end=5., fade_in=2., fade_out=2.)
    parts = edit(value, "media_split", clip_id=row["id"], time=2. if index == 0 else 4.)
    before = copy.deepcopy(value)
    with pytest.raises(ManualEditError, match="envelope"):
        edit(value, "media_trim", clip_id=parts[index]["id"], edge=edge, time=at)
    assert before == value


@pytest.mark.parametrize("curve", [None, [], [0.], [0., .2, 1.], [False, 1.], ["0", 1.],
                                   [float("nan"), 1.], [0., 1.01], [1., 0.], [.2, .2], [.1, .9]])
def test_invalid_partial_ramp_rejected_on_load_and_before_graph_generation(curve):
    value = project()
    row = add(value, start=0., end=4., fade_in=2.)
    row["fade_in_curve"] = curve
    with pytest.raises(MediaLibraryError):
        validate_media_clip(value, row, 15.)
    with pytest.raises(ValueError):
        append_media_graph(value, 160, 90, 5., "[video]", None)


def test_interval_bounds_and_preservation_across_both_ramps():
    value = project()
    row = add(value, start=1., end=5., fade_in=2., fade_out=2.)
    mid = media_interval(value, row, 2., 4., 8., 15., new_id=True)
    assert mid["id"] != row["id"]
    assert mid["fade_in_curve"] == [.5, 1.] and mid["fade_out_curve"] == [1., .5]
    assert (mid["start"], mid["end"], mid["source_start"]) == (8., 10., 1.)
    for start, end, at in [(.9, 2., 0.), (2., 5.1, 0.), (1., 1.07, 0.), (2., 4., 14.)]:
        with pytest.raises(MediaLibraryError):
            media_interval(value, row, start, end, at, 15.)


@pytest.mark.parametrize("rate,seams,tolerance", [
    (48000, (.125, .625, 1.25, 1.875), 1e-6),
    (48000, (.12228, .62435, 1.192234, 1.79031), 5e-6),
    (32000, (.12228, .62435, 1.192234, 1.79031), 5e-6),
    (44100, (.12228, .62435, 1.192234, 1.79031), 5e-6),
])
def test_real_pcm_envelope_matches_unsplit_audio_at_every_sample(rate, seams, tolerance):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg is unavailable")
    value = project()
    add(value, start=0., end=2., fade_in=1., fade_out=1., volume_db=-6.)

    def pcm():
        graph, _, audio = append_media_graph(value, 160, 90, 2., "[video]", None)
        # A constant input isolates the envelope and reveals a click at any splice.
        inputs = ["-f", "lavfi", "-i", f"aevalsrc=0.25:s={rate}:d=2"]
        count = len(value["manual"]["media_clips"]) + 1
        command = [ffmpeg, "-v", "error", *(inputs * count), "-filter_complex", ";".join(graph),
                   "-map", audio, "-ac", "1", "-f", "f32le", "pipe:1"]
        return array("f", subprocess.run(command, check=True, capture_output=True, timeout=15).stdout)

    original = pcm()
    for at in seams:
        edit(value, "media_split", clip_id=value["manual"]["media_clips"][-1]["id"], time=at)
    split = pcm()
    assert len(original) == len(split) == 96000 and max(original) > .05
    assert max(abs(a - b) for a, b in zip(split, original)) < tolerance
