"""Local clip selection on bilingual transcripts with no model calls."""
import pytest

from cutroom.podcast_windows import rank_windows


def picks(*lines, seconds=12, pause_at=None):
    rows = []
    for i, text in enumerate(lines):
        start = i * 4 + (2.2 if pause_at is not None and i >= pause_at else 0)
        rows.append(dict(id=str(i), start=start, end=start + 4, text=text))
    brief = dict(goal="short", edit_style="talking_clips", language="auto", duration_mode="style",
                 target_duration=seconds, aspect="9:16", fps=30)
    return [row["segment_ids"] for row in rank_windows(rows, brief)]


@pytest.mark.parametrize("lines", [
    ("I was in charge of an empty dance hall.", "Then I heard a neighbor ask, can I borrow the stage?",
     "We started a weekly class together.", "I was reading the paper later."),
    ("נעלתי את המאפייה לראשונה לבד.", "שמעתי מישהו שואל ליד החלון, נשאר לכם לחם?",
     "פתחתי וחילקתי את הכיכרות שנשארו.", "אחר כך הלכתי לקנות עיתון."),
])
def test_quoted_question_keeps_premise(lines):
    assert picks(*lines)[0] == ["0", "1", "2"]


def test_speech_verb_in_direct_question_does_not_attach_unrelated_preamble():
    assert picks("I was reading the paper later.", "Who asked for a refund, Tim or Alex?",
                 "The neighbors who lost their deposits.", "We gave them their money back in full.")[0] == ["1", "2", "3"]


@pytest.mark.parametrize("lines", [
    ("We cleared the field together.", "It took us approximately", "three hours this morning."),
    ("ניקינו את החצר ליד הבית.", "זה לקח לנו בערך", "שלוש שעות של עבודה."),
])
def test_pause_inside_estimate_is_not_a_seam(lines):
    assert picks(*lines, seconds=8, pause_at=2) == [["0"]]
    assert picks(*lines, seconds=16, pause_at=2)[0] == ["0", "1", "2"]


def test_short_reply_can_stand():
    assert picks("Will the band make a comeback?", "Maybe.") == [["0", "1"]]


def test_new_question_after_interrupted_estimate_can_stand():
    assert picks("The train was delayed by almost", "Where did you leave the keys?",
                 "We gave them to the desk attendant.", pause_at=1) == [["1", "2"]]


@pytest.mark.parametrize("lines", [
    ("This segment is sponsored by Sunset.", "Get your lunch delivered directly to you.", "Enter code SAVE20 today."),
    ("Use code 'monday' to save at checkout.",),
    ("הפודקאסט הזה מוגש בחסות אבן.", "המסעדה הכי טובה בתל אביב מחכה לכם.", "הזינו את קוד הקופון עכשיו."),
])
def test_ad_copy_between_credit_and_coupon_is_not_a_story(lines):
    assert picks(*lines) == []


@pytest.mark.parametrize("intro,pause_at", [("", 1), ("Next topic, ", None)])
def test_interview_between_ads_survives_chapter_break(intro, pause_at):
    assert picks("This segment is sponsored by Sunset.", intro + "Why was the landing late?",
                 "An ice storm forced a detour.", "Enter code SAVE20 today.", pause_at=pause_at) == [["1", "2"]]


def test_coding_tutorial_is_not_a_discount():
    assert picks("Do you use code to automate testing?", "We use code snippets for weekly deployments.") == [["0", "1"]]


def test_production_question_is_available_but_not_preferred():
    assert picks("Are we recording?", "Yes, I just turned it on.", "What caused the leak?",
                 "The brass pipe burst in the cold.", seconds=8) == [["2", "3"], ["0", "1"]]
