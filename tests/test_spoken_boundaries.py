"""Checks at transcript seams, independent of live models and user projects."""
import json

import pytest

from cutroom.podcast_windows import rank_windows, review_request


def rows(*texts):
    return [dict(id=str(i), start=i * 4, end=(i + 1) * 4, text=t) for i, t in enumerate(texts)]


def brief(target=16, instruction=""):
    return dict(goal="short", edit_style="talking_clips", language="auto", duration_mode="target",
                target_duration=target, instruction=instruction, aspect="9:16", fps=30)


@pytest.mark.parametrize("question,answer,topic", [
    ("What finally fixed the noise?", "We replaced the damaged wire.", "Moving on to the new camera."),
    ("איך פתרתם את התקלה?", "החלפנו את הכבל והצליל חזר.", "השאלה הבאה היא על המצלמה."),
    ("למה החלפתם את המיקרופון?", "The signal kept dropping.", "Next topic, the recording studio."),
])
def test_keep_exchange_without_next_chapter(question, answer, topic):
    clips = rank_windows(rows(question, answer, topic, "We chose a very small camera."), brief())
    assert clips[0]["segment_ids"] == ["0", "1"]
    assert clips[0]["playback_ranges"] == [{"start": 0, "end": 8}]
    assert all("1" not in c["segment_ids"] or "2" not in c["segment_ids"] for c in clips)


@pytest.mark.parametrize("a,b", [
    ("He saved enough money to buy", "the bike because it was on sale."),
    ("הוא חיכה שלוש שנים כדי לקנות", "את האופניים שרצה."),
    ("We both thought that’s", "exactly what the project needed."),
    ("They wanted a flight plus", "a hotel for the conference."),
    ("We finally released the Atlas", "XR edition for travel."),
    ("She paid extra for a new Ultra.", "HD camera to capture wildlife."),
])
def test_soft_target_does_not_force_a_broken_ending(a, b):
    items = rows("We started with an empty studio.", a, b)
    clips = rank_windows(items, brief(8))
    assert clips
    assert all(("1" in c["segment_ids"]) == ("2" in c["segment_ids"]) for c in clips)


def test_direct_question_keeps_its_result_instead_of_the_previous_topic():
    items = rows("The studio walls were painted on Tuesday.", "Why did you replace the microphone?",
                 "It picked up every truck in the street.", "The new one only picks up my voice.")
    assert rank_windows(items, brief(12))[0]["segment_ids"] == ["1", "2", "3"]


def test_ad_only_excerpt_cannot_be_reassembled_around_a_sponsor_cue():
    items = rows("This show is sponsored by Sample.", "Visit our sponsor online today.",
                 "The offer expires tomorrow at noon.")
    assert rank_windows(items, brief()) == []


def test_detect_ad_and_duplicate_takes():
    text = "We finally fixed the audio."
    clips = rank_windows(rows("This episode is sponsored by Acme.", text, text, text), brief())
    assert len(clips) == 1
    assert clips[0]["segment_ids"] == ["3"]


def test_exact_duration_cannot_be_replaced_by_a_shorter_clip():
    items = rows("What caused the noise?", "A loose wire was vibrating.")
    assert rank_windows(items, brief(12, "Make it exactly 12 seconds.")) == []
    assert rank_windows(items, brief(8, "Make it exactly 8 seconds."))[0]["segment_ids"] == ["0", "1"]


def test_neighboring_context_is_bounded_and_separate_from_playback():
    items = rows("a"*180, "A complete story belongs here.", "b"*180)
    row = {"segment_ids": ["1"]}
    def payload():
        return json.loads(review_request(items, [row], "local")["messages"][-1]["content"])[0]
    assert payload() == dict(id="0", quote=items[1]["text"], before="a"*110, after="b"*110)
    items[2]["start"] = 11.5
    assert "after" not in payload()
    items[1]["text"] = "c"*4200
    assert payload() == dict(id="0", quote="c"*4200)
    items[1]["text"] += "d"
    assert review_request(items, [row], "local") is None


def test_cancel_during_edge_analysis():
    calls = []
    def cancel():
        calls.append(True)
        if len(calls) == 3:
            raise InterruptedError()
    with pytest.raises(InterruptedError):
        rank_windows(rows(*["The signal is clean."]*100), brief(), cancel)
