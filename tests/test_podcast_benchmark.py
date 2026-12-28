import pytest

from scripts import benchmark_podcast as probe


def test_score_requires_ordered_context_and_ending():
    expected = ["a", "b", "c"]
    bad = [["a", "b"], ["b", "a", "c"], ["d", *expected]]
    assert probe._score(expected, bad + [expected]) == dict(top1=False, top3=False, partial=True)
    assert probe._score(expected, [bad[0], expected]) == dict(top1=False, top3=True, partial=True)
    assert probe._score([], []) == {"withheld": True}
    assert probe._score([], bad) == {"withheld": False}


def test_invalid_timestamps_cannot_score_with_correct_ids():
    source = {"x": {"start": 2, "end": 6}}
    with pytest.raises(ValueError):
        probe._inspect({"segment_ids": ["x"], "playback_ranges": [{"start": 2, "end": 5}]}, source, 12)


def test_reference_outputs_and_negative_denominator():
    report = probe.run(lambda rows, brief: [])
    assert (report["exchanges"], report["negatives"]) == (5, 2)
    assert report["baseline"] == dict(top1=1, top3=1, partial=0, withheld=1)
    assert report["current"] == dict(top1=0, top3=0, partial=0, withheld=2)


def test_ranker_keeps_exchange_and_ending_across_languages_and_positions():
    from cutroom.podcast_windows import rank_windows

    report = probe.run(rank_windows)
    assert report["current"] == dict(top1=5, top3=5, partial=0, withheld=2)
    for case in report["cases"]:
        if case["expected_ids"]:
            first = case["top_choices"][0]
            assert first["ids"] == case["expected_ids"]
            assert "question_answer" in first["signals"]
            assert first["duration"] == case["target_seconds"]
        else:
            assert not case["top_choices"]
