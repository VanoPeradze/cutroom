"""Together moves opt in per layer track and commit with the source edit."""
import copy

import pytest

from cutroom.layer_tracks import layer_tracks_render_identity
from test_layer_tracks import tracked, unlocked, library_api, post


def manual(api):
    return api[2].load(api[3])["manual"]


def follow(api, key="text_clips", index=0):
    track = manual(api)[key][index]["track_id"]
    response = post(api, "layer_track_follow", track_id=track, follow_moves=True)
    assert response.status_code == 200, response.get_json()
    return track


def move(api, start=0, end=2, to=6, **opts):
    return post(api, "sequence_move_range", mode="ripple", start=start, end=end, to=to, **opts)


@pytest.mark.parametrize("key", ["media_clips", "text_clips"])
def test_together_move_and_reverse_preserve_other_tracks_and_history(tracked, key):
    _, _, store, pid = tracked
    before = store.load(pid)
    track = follow(tracked, key)
    assert layer_tracks_render_identity(before) == layer_tracks_render_identity(store.load(pid))
    original = manual(tracked)
    result = move(tracked)
    assert result.status_code == 200, result.get_json()
    expected = copy.deepcopy(original[key])
    for row in expected:
        if row["track_id"] == track and row["start"] < 8:
            shift = 6 if row["start"] == 0 else -2
            row.update(start=row["start"] + shift, end=row["end"] + shift)
    assert expected != original[key]
    for field in ("text_clips", "media_clips"):
        assert manual(tracked)[field] == (expected if field == key else original[field])
    assert post(tracked, "undo").status_code == 200
    assert manual(tracked)[key] == original[key]
    assert post(tracked, "redo").status_code == 200
    assert manual(tracked)[key] == expected
    assert move(tracked, 6, 8, 0).status_code == 200
    assert manual(tracked)[key] == original[key]


def test_follow_protects_crossing_and_locked_clips_and_leaves_solo_edits_independent(tracked):
    track = follow(tracked)
    for enabled in [1, None, "true"]:
        assert post(tracked, "layer_track_follow", track_id=track, follow_moves=enabled).status_code == 400
    before = manual(tracked)
    rejected = move(tracked, end=.5)
    assert rejected.status_code == 400 and "0.500s" in rejected.get_data(as_text=True)
    assert manual(tracked) == before
    assert post(tracked, "layer_track_lock", track_id=track, locked=True).status_code == 200
    before = manual(tracked)
    assert move(tracked).status_code == 400
    assert manual(tracked) == before
    assert move(tracked, slot="A").status_code == 200
    assert manual(tracked)["text_clips"] == before["text_clips"]


def test_follow_audio_and_opt_out(tracked):
    track = follow(tracked, "media_clips", 2)
    assert move(tracked, 3, 7, 0).status_code == 200
    row = manual(tracked)["media_clips"][2]
    assert row["start"] == 0 and row["end"] == 4 and row["source_start"] == 2
    assert post(tracked, "layer_track_follow", track_id=track, follow_moves=False).status_code == 200
    assert all("follow_moves" not in t for t in manual(tracked)["layer_tracks"]["tracks"])
    assert move(tracked, 0, 4, 3).status_code == 200
    assert manual(tracked)["media_clips"][2] == row
