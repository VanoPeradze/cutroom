from types import SimpleNamespace

import pytest

from cutroom import intelligence as ai
from cutroom.story_budget import aligned_source_frames, framed_story_duration


@pytest.mark.parametrize("fps", [24, 25, 30, 50, 60])
def test_real_gameplay_clock(fps):
    ranges = [dict(start=a, end=b) for a, b in [
        (0,9.56),(10.36,13.93),(14.85,48.52),(50.28,52.52),(53.46,60.12),
        (61.14,69.72),(70.56,74.32),(74.88,89.32),(90.48,95.12),(96.8,112.92),
        (114.13,125.92),(126.88,153.972)]]
    total = frames = 0
    for row, (a,b) in zip(ranges, aligned_source_frames(ranges, fps)):
        total += row["end"] - row["start"]
        frames += b-a
        assert abs(total*fps - frames) <= 1.1
    assert framed_story_duration(ranges, fps) == pytest.approx(frames/fps)


@pytest.mark.parametrize("reason", ["planner_no_fit", "precision_no_fit", "invalid_story_retrieval",
                                    "story_response_output_limit", "invalid_precision_assignment"])
def test_review_never_invents_words_or_applies_without_opt_in(reason):
    segments = [dict(id=f"s{i}", text="Hello there.", start=i*5., end=i*5.+4.) for i in range(10)]
    brief = dict(goal="short", target_duration=15, duration_mode="style")
    failure = ai.StoryPlanningError("test", {"reason":reason, "outcome":"technical_error"})
    assert ai._local_review_windows(segments, brief, failure)
    assert ai._early_extractive_rough_cut(segments, brief, failure, local_windows=True) is None
    rows = failure.diagnostic["passage_options"]["review_candidates"]
    assert len(rows) >= 2
    ids = [k for r in rows for k in r["segment_ids"]]
    assert len(ids) == len(set(ids))
    assert set(ids) <= {s["id"] for s in segments}
    assert failure.diagnostic["source_review_only"]


def test_no_window_for_custom_instructions():
    error = ai.StoryPlanningError("test", {"reason":"precision_no_fit"})
    assert not ai._local_review_windows([{}], {"goal":"short","instruction":"Only the ending"}, error)


def test_invalid_required_domain_retry_checks_page_ids(monkeypatch):
    payload = {"format":{"properties":{"candidate_beat_ids":{"items":{"enum":["here"]}}}},
               "options":{}, "messages":[{"content":"choose"}]}
    answers = iter([["foreign"], ["here"]])
    monkeypatch.setattr(ai, "_call_ollama_story_pass", lambda *args: {"candidate_beat_ids":next(answers)})
    assert ai._retrieve_page_ids(SimpleNamespace(ai={}), payload, 1, None, required=True) == ["here"]
    assert payload["options"] == {}
