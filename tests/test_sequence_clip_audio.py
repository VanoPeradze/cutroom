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
