"""Independent source audio is an edit on an occurrence, never on the media."""
from __future__ import annotations

import copy

import pytest

from cutroom.editing import ManualEditError, apply_manual_edit
from cutroom.render import _effective_audio_slot, _render_input_fingerprint, project_caption_items
from cutroom.sequence import editor_sequence_snapshot
from cutroom.source_tracks import SourceTrackError, source_clip_audio_enabled, source_track_clips
from test_sequence_editing import edit, geometry, project
from test_source_duration_boundary import boundary_project, correct_caption


def set_audio(value, slot, enabled, index=0):
    clip = editor_sequence_snapshot(value)["source_tracks"][slot][index]
    edit(value, "clip_audio", slot=slot, clip_id=clip["id"], audio_enabled=enabled)


def set_levels(value, slot="A", index=0, **fields):
    clip = editor_sequence_snapshot(value)["source_tracks"][slot][index]
    edit(value, "clip_audio", slot=slot, clip_id=clip["id"], **fields)


def test_gain_fades_partial_updates_and_neutral_noop_do_not_change_routing():
    value = project()
    before = copy.deepcopy(value)
    set_levels(value, audio_gain=1, fade_in=0, fade_out=0)
    assert value == before
    set_levels(value, "B", audio_gain=0.25, fade_out=0.6)
    signature = _render_input_fingerprint(value)
    assert audible_slots(value, 1) == ["A"]
    set_levels(value, "B", fade_in=0.5)
    assert _render_input_fingerprint(value) != signature
    set_audio(value, "B", True)
    assert audible_slots(value, 1) == ["A", "B"]
    previous = source_track_clips(value, "B")
    assert previous[0]["audio_gain"] == 0.25 and previous[0]["fade_out"] == 0.6 and previous[0]["fade_in"] == 0.5
    set_levels(value, "B", audio_gain=1, fade_out=0, fade_in=0)
    neutral = source_track_clips(value, "B")
    assert neutral[0]["audio_enabled"] and not neutral[0].keys() & {"audio_gain", "fade_in", "fade_out"}
    apply_manual_edit(value, {"action": "undo"})
    assert source_track_clips(value, "B") == previous
    apply_manual_edit(value, {"action": "redo"})
    assert source_track_clips(value, "B") == neutral


def test_first_clip_gain_preserves_automatic_b_for_legacy_silent_a_and_undo_restores_inference():
    value = project()
    value["sources"]["A"]["has_audio"] = False
    value["manual"]["source_mixer"] = {"sync_offset": 0.5, "camera_slot": "B"}
    before = copy.deepcopy(value["manual"]["source_mixer"])
    assert _effective_audio_slot(value) == "B"
    set_levels(value, "B", audio_gain=0.5)
    assert value["manual"]["source_mixer"] == {**before, "audio_slot": "B"}
    assert audible_slots(value, 2, _effective_audio_slot(value)) == ["B"]
    apply_manual_edit(value, {"action": "undo"})
    assert value["manual"]["source_mixer"] == before and "sequence" not in value["manual"]
    assert _effective_audio_slot(value) == "B"
    apply_manual_edit(value, {"action": "redo"})
    assert _effective_audio_slot(value) == "B"
    assert source_track_clips(value, "B")[0]["audio_gain"] == 0.5


@pytest.mark.parametrize("case", ["explicit_setting", "explicit_mixer", "before", "after", "attached", "existing"])
def test_new_sequence_never_promotes_b_over_explicit_routing_silence_or_gaps(case):
    value = project()
    value["sources"]["A"]["has_audio"] = False
    if case == "explicit_setting":
        value["settings"]["audio_source"] = "A"
    elif case == "explicit_mixer":
        value["manual"]["source_mixer"] = {"audio_slot": "A"}
    elif case in {"before", "after"}:
        value["analysis"]["sync"]["offset"] = -20 if case == "before" else 20
    elif case == "attached":
        value["sources"]["A"]["generation"] = "original"
        value["sources"]["B"].update(generation="other", parallel_a_generation="original")
    elif case == "existing":
        value["manual"]["source_tracks"] = {"B": []}
    before = copy.deepcopy(value["manual"].get("source_mixer"))
    assert _effective_audio_slot(value) is None
    edit(value, "split", slot="A", time=1)
    assert _effective_audio_slot(value) is None
    assert value["manual"].get("source_mixer") == before


@pytest.mark.parametrize("bad", [
    {"audio_gain": True}, {"audio_gain": "1"}, {"audio_gain": None}, {"audio_gain": -0.01}, {"audio_gain": 2.01},
    {"audio_gain": float("nan")}, {"fade_in": float("inf")}, {"fade_out": {}}, {"fade_out": 4.1}, {"fade_in": -1},
])
def test_bad_source_clip_envelopes_fail_atomically_even_with_enable(bad):
    value = project()
    before = copy.deepcopy(value)
    with pytest.raises(ManualEditError):
        set_levels(value, "B", audio_enabled=True, **bad)
    assert value == before


@pytest.mark.parametrize("action,params", [
    ("split", {"slot": "A", "time": 1}),
    ("split_all", {"time": 1}),
    ("remove_range", {"slot": "A", "start": 1, "end": 2}),
    ("ripple_delete", {"start": 1, "end": 2}),
    ("insert", {"slot": "A", "start": 1, "source_start": 6, "source_end": 7}),
    ("crop", {"slot": "A", "start": 1, "end": 3, "x": 0.5, "y": 0.5, "zoom": 1.1}),
])
def test_source_fades_only_survive_on_original_outer_edges(action, params):
    value = project()
    set_levels(value, audio_gain=1.6, fade_in=1, fade_out=1)
    edit(value, action, **params)
    parts = [row for row in source_track_clips(value, "A") if row["source_start"] < 4]
    assert len(parts) >= 2 and all(row["audio_gain"] == 1.6 for row in parts)
    assert [i for i, row in enumerate(parts) if row.get("fade_in")] == [0]
    assert [i for i, row in enumerate(parts) if row.get("fade_out")] == [len(parts) - 1]


@pytest.mark.parametrize("action,params", [
    ("split", {"slot": "B", "time": 0.5}),
    ("split_all", {"time": 3.5}),
    ("ripple_delete", {"start": 0.5, "end": 2}),
    ("insert", {"slot": "B", "start": 3.5, "source_start": 6, "source_end": 7}),
])
def test_cut_inside_fade_refused_without_changing_other_lane_or_history(action, params):
    value = project()
    set_levels(value, "B", audio_enabled=True, fade_in=1, fade_out=1)
    before = copy.deepcopy(value)
    with pytest.raises(ManualEditError, match="Shorten the fade"):
        edit(value, action, **params)
    assert value == before
    edit(value, "move_range", slot="A", mode="overwrite", start=0.5, end=1.5, to=5)
    assert source_track_clips(value, "B") == source_track_clips(before, "B")


@pytest.mark.parametrize("edge,time,slot", [("start", 3.5, "A"), ("end", 0.5, "A"), ("start", 3.5, None), ("end", 0.5, None)])
def test_dragged_fades_follow_clip_and_fit_trimmed_duration(edge, time, slot):
    value = project()
    set_levels(value, audio_gain=2, fade_in=1, fade_out=2)
    edit(value, "trim_edge", start=0, end=4, edge=edge, time=time, **({"slot": slot} if slot else {}))
    clip = source_track_clips(value, "A")[0]
    assert clip["audio_gain"] == 2 and clip["fade_in"] == clip["fade_out"] == 0.5
    assert clip["source_start"] == (time if edge == "start" else 0)


def test_projected_camera_and_keep_seams_do_not_restart_source_fades():
    value = project()
    value["draft"]["keep_ranges"] = [{"start": 0, "end": 1}, {"start": 1, "end": 4}]
    value["draft"]["camera_plan"] = [{"start": 0, "end": 2, "camera": "A"},
                                     {"start": 2, "end": 3.5, "camera": "B"},
                                     {"start": 3.5, "end": 4, "camera": "A"}]
    value["manual"]["source_tracks"] = {"A": [{"id": "legacy", "start": 0, "end": 4, "source_start": 8,
                                               "audio_gain": 0.4, "fade_in": 1.5, "fade_out": 1}]}
    before = copy.deepcopy(value)
    view = editor_sequence_snapshot(value)
    assert value == before
    left, right = view["source_tracks"]["A"]
    assert (left["start"], left["end"], right["start"], right["end"]) == (0, 2, 2, 4)
    assert left["audio_gain"] == right["audio_gain"] == 0.4
    assert left["fade_in"] == 1.5 and "fade_out" not in left
    assert right["fade_out"] == 1 and "fade_in" not in right
    assert len(view["source_tracks"]["B"]) == len(view["sequence"]["camera_plan"]) == 4
    value["draft"]["keep_ranges"][1]["start"] = 1.2
    with pytest.raises(SourceTrackError, match="audio fade"):
        editor_sequence_snapshot(value)


def audible_slots(value, time, default="A"):
    tracks = editor_sequence_snapshot(value)["source_tracks"]
    return [slot for slot in ("A", "B") for clip in tracks[slot]
            if clip["start"] <= time < clip["end"] and source_clip_audio_enabled(clip, slot, default)]


def test_each_occurrence_follows_project_until_explicitly_enabled_or_muted():
    value = project()
    before = copy.deepcopy(value)
    assert audible_slots(value, 1) == ["A"]
    set_audio(value, "B", True)
    assert audible_slots(value, 1) == ["A", "B"]
    assert audible_slots(value, 4) == ["A"]
    assert audible_slots(value, 1, None) == ["B"]
    set_audio(value, "A", False)
    assert audible_slots(value, 1) == ["B"]
    set_audio(value, "B", False)
    for default in ("A", "B"):
        assert audible_slots(value, 1, default) == []
        assert audible_slots(value, 4, default) == [default]
    set_audio(value, "A", None)
    set_audio(value, "B", None)
    assert audible_slots(value, 1, "B") == ["B"]
    assert editor_sequence_snapshot(value)["source_tracks"] == editor_sequence_snapshot(before)["source_tracks"]
    assert value["sources"] == before["sources"]
    assert value["analysis"] == before["analysis"]
    assert "source_mixer" not in value["manual"]


def test_splits_trim_move_and_duplicate_preserve_override_without_sharing_it():
    value = project()
    set_audio(value, "A", False)
    set_audio(value, "B", True)
    edit(value, "split_all", time=2)
    assert audible_slots(value, 1) == audible_slots(value, 3) == ["B"]
    right = source_track_clips(value, "B")[1]["id"]
    edit(value, "trim", slot="B", clip_id=right, start=2.5, end=4, source_start=2.5)
    assert audible_slots(value, 2.2) == []
    assert audible_slots(value, 3) == ["B"]
    edit(value, "move", slot="B", clip_id=right, start=10)
    assert audible_slots(value, 3) == []
    assert audible_slots(value, 10.5) == ["B"]
    edit(value, "duplicate", slot="B", clip_id=right, start=11.5)
    assert geometry(value, "B")[-2:] == [(10, 11.5, 2.5), (11.5, 13, 2.5)]
    assert audible_slots(value, 12) == ["B"]
    set_audio(value, "B", False, -1)
    assert audible_slots(value, 12) == []
    assert audible_slots(value, 10.5) == ["B"]
    edit(value, "insert", slot="B", start=2.5, source_start=2.5, source_end=4)
    assert audible_slots(value, 3) == []
    assert audible_slots(value, 3, "B") == ["B"]


def test_explicit_controls_survive_project_mixer_change_and_invalidate_cached_render():
    value = project()
    set_audio(value, "A", True)
    before = _render_input_fingerprint(value)
    set_audio(value, "B", False)
    assert _render_input_fingerprint(value) != before
    apply_manual_edit(value, {"action": "set_source_mixer", "screen_slot": "A", "camera_slot": "B", "audio_slot": "B"})
    default = _effective_audio_slot(value)
    assert default == "B"
    assert audible_slots(value, 1, default) == ["A"]
    assert audible_slots(value, 5, default) == ["B"]


def test_attached_b_mic_can_be_enabled_next_to_locked_silent_a_but_undo_respects_a_new_lock():
    value = project()
    value["sources"]["A"].update(generation="original", has_audio=False)
    value["sources"]["B"].update(generation="parallel", parallel_a_generation="original")
    apply_manual_edit(value, {"action": "set_track_lock", "slot": "A", "locked": True})
    set_audio(value, "B", True)
    assert _effective_audio_slot(value) is None
    assert audible_slots(value, 1, None) == ["B"]
    assert audible_slots(value, 5, None) == []
    apply_manual_edit(value, {"action": "set_track_lock", "slot": "B", "locked": True})
    before = copy.deepcopy(value)
    with pytest.raises(ManualEditError, match="Track B is locked"):
        apply_manual_edit(value, {"action": "undo"})
    assert value == before


def test_reset_on_virtual_clip_and_repeated_edits_are_history_noops():
    value = project()
    before = copy.deepcopy(value)
    set_audio(value, "A", None)
    assert value == before
    set_audio(value, "A", False)
    set_audio(value, "B", True)
    apply_manual_edit(value, {"action": "undo"})
    before = copy.deepcopy(value)
    set_audio(value, "A", False)
    assert value == before
    apply_manual_edit(value, {"action": "redo"})
    assert audible_slots(value, 1) == ["B"]


@pytest.mark.parametrize("enabled", [True, False])
def test_silent_media_rejects_sound_edits_before_history(enabled):
    value = project()
    value["sources"]["B"]["has_audio"] = False
    before = copy.deepcopy(value)
    with pytest.raises(ManualEditError, match="Source B has no audio track"):
        set_audio(value, "B", enabled)
    assert value == before


def test_malformed_persisted_audio_flag_is_rejected_instead_of_enabling_audio():
    value = project()
    set_audio(value, "B", False)
    value["manual"]["source_tracks"]["B"][0]["audio_enabled"] = "false"
    with pytest.raises(SourceTrackError, match="audio_enabled"):
        editor_sequence_snapshot(value)


@pytest.mark.parametrize("owner,other", [("A", "B"), ("B", "A")])
def test_muting_owner_and_enabling_other_mic_preserves_local_caption_and_sync(owner, other):
    value = boundary_project()
    correct_caption(value, owner)
    set_audio(value, owner, False)
    set_audio(value, other, True)
    for action in (None, "undo", "undo", "redo", "redo"):
        if action:
            apply_manual_edit(value, {"action": action})
        assert editor_sequence_snapshot(value)["duration"] == 2.008
        assert value["manual"]["source_mixer"]["audio_slot"] == owner
        caption, = project_caption_items(value, aligned=False)
        assert (caption["text"], caption["local_text"], caption["start"], caption["end"]) == ("Saved words", True, 0.1, 0.8)
