"""Exercise real source retrieval without sending a transcript to a model."""
import copy
import json
from types import SimpleNamespace

import pytest

from cutroom import intelligence as story
from tests.passage_contract_fixture import nominate


def passage(lines, language="en", *, continuous=True):
    segments = [{"id": f"s{i}", "start": i * 5., "end": (i + 1) * 5., "text": text}
                for i, text in enumerate(lines)]
    units = story.build_story_beats(segments, language, target_seconds=10., independent_asr_entries=not continuous)
    chapters = story.build_story_chapters(units)
    plan = {"slots": [{"purpose": story.SINGLE_PASSAGE_PURPOSE,
                       "chapter_ids": [row["id"] for row in chapters],
                       "required_context_chapter_ids": [], "desired_seconds": 10.}]}
    brief = {"goal": "short", "target_duration": 10., "duration_mode": "target", "language": language,
             "instruction": "Make one video." if language == "en" else "צור סרטון אחד."}
    if continuous:
        brief["source_continuity"] = "required"
    return units, segments, chapters, plan, brief


@pytest.mark.parametrize("language,lines", [
    ("en", ["Because it worked.", "The river froze.", "How did we cross the river?",
            "We borrowed a fishing boat.", "What came next?"]),
    ("he", ["כי זה הצליח.", "הנהר קפא.", "איך חצינו את הנהר?",
            "שאלנו סירה מאחד הדייגים.", "ומה קרה אחר כך?"]),
])
@pytest.mark.parametrize("continuous", [True, False])
def test_first_model_review_keeps_question_and_reply_together(monkeypatch, language, lines, continuous):
    args = passage(lines, language, continuous=continuous)
    original = copy.deepcopy(args)
    calls = []

    def model(_settings, payload, *_args):
        data = json.loads(payload["messages"][-1]["content"])
        calls.append(data)
        option, = data["passage_candidates"]
        assert option["source_text"] == " ".join(lines[2:4])
        assert option["segment_ids"] == ["s2", "s3"]
        assert payload["options"]["num_ctx"] == 12288
        assert payload["options"]["num_predict"] == 700
        return nominate(option, data)

    monkeypatch.setattr(story, "_call_ollama_story_pass", model)
    selection, _ = story._select_passage_option(SimpleNamespace(ai={}), *args, "fixture", None)
    assert args == original and len(calls) == 1
    receipt = selection["passage_option_selection"]["enumeration"]
    assert receipt["context_ranking"] == "advisory_source_boundaries_v1"
    assert not selection["semantic_mapping_verified"]
    option = selection["passage_option_selection"]["option"]
    assert option["raw_playable_seconds"] == 10.
    if continuous:
        assert option["playback_ranges"] == [{"start": 10., "end": 20.}]


@pytest.mark.parametrize("take", ["The glass cracked.", "הכוס שוב נשברה.", "The glass cracked when the air cooled."])
def test_repeated_takes_rank_later_but_remain_available(take):
    args = passage([take, take, "The next batch stayed intact."])
    options = story._passage_options(*args)["options"]
    assert [row["segment_ids"] for row in options] == [["s1", "s2"], ["s0", "s1"]]
    assert all(not row["semantic_fit_verified"] for row in options)
    args[-1]["source_candidate_segment_ids"] = ["s0", "s1"]
    requested, = story._passage_options(*args)["options"]
    assert requested["segment_ids"] == ["s0", "s1"]


@pytest.mark.parametrize("instruction", ["End with a question.", "Keep the repeated line.", "סיים בשאלה."])
def test_user_boundary_preference_disables_generic_ranking(instruction):
    args = passage(["The river froze.", "How did we cross the river?", "We borrowed a fishing boat."])
    args[-1]["instruction"] += " " + instruction
    result = story._passage_options(*args)
    assert result["receipt"]["context_ranking"] is None
    assert result["options"][0]["segment_ids"] == ["s0", "s1"]


def test_disjoint_membership_cannot_earn_question_answer_priority():
    args = passage(["What happened next?", "We made it back.", "A different subject begins."], continuous=False)
    result = story._passage_options(*args)
    assert result["options"][0]["segment_ids"] == ["s0", "s1"]
    assert any(row["segment_ids"] == ["s0", "s2"] for row in result["options"])
    assert result["receipt"]["numeric_option_count"] == 3


@pytest.mark.parametrize("language,lines", [
    ("en", ["Welcome back to the show.", "Our challenge was a broken water pump.",
            "In the end we replaced the seal."]),
    ("he", ["ברוכים הבאים לתוכנית.", "הבעיה הייתה משאבה מקולקלת.", "בסוף החלפנו את האטם."]),
])
def test_setup_and_outcome_can_outrank_an_intro_without_a_question(language, lines):
    args = passage(lines, language)
    assert story._passage_options(*args)["options"][0]["segment_ids"] == ["s1", "s2"]


def test_large_gap_does_not_get_exchange_priority():
    args = passage(["The river froze.", "We needed a boat.", "Who helped?", "A fisherman helped us."],
                   continuous=False)
    for row in (args[0][-1], args[1][-1]):
        row["start"] += 60
        row["end"] += 60
    units, _, _, _, _ = args
    from cutroom.story_passage_options import _passage_context_rank
    rank = _passage_context_rank(units, units, list(range(len(units))))
    assert rank([[0, 1]], [0, 1]) == rank([[2, 3]], [2, 3])
