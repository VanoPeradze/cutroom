"""Automatic highlights must respect dialogue without changing manual choices."""
from __future__ import annotations

import copy

import pytest

from cutroom import director
from cutroom.clip_board import _content_scores, build_clip_board
from cutroom.director import _build_reel_candidates, _select_gameplay_moments
from cutroom.longform import condense_longform
from cutroom.speech_windows import SpeechWindows, speech_lines
from cutroom.utils import invert_ranges, range_duration
from test_clip_board import _edited, _project
from test_longform import _waveform
from test_visual_moments import _gameplay_fixture, streamer_project


def _row(start, end, text):
    return {"start": start, "end": end, "text": text}


def _word(start, end, word):
    return {"start": start, "end": end, "word": word}


def test_mixed_punctuation_and_pause_are_taken_from_original_text_without_changing_it():
    rows = [{**_row(8, 31, 'ראיתם את זה?”\u200f No way! Wait... רגע.'),
             "words": [_word(8, 9, "ראיתם"), _word(9, 9.5, "את"), _word(9.5, 10, "זה"),
                       _word(10.1, 10.5, "No"), _word(10.5, 11, "way"),
                       _word(30, 30.5, "Wait"), _word(30.5, 31, "רגע")]}]
    before = copy.deepcopy(rows)
    lines = speech_lines(rows)
    assert [line["text"] for line in lines] == ['ראיתם את זה?”\u200f', "No way!", "Wait... רגע."]
    assert SpeechWindows(lines).fit(10.2, 25.2, 40, 15) == (10.1, 25.1)
    assert SpeechWindows(lines).fit(12, 27, 40, 15) == (12, 27)
    assert rows == before


def test_adjacent_asr_rows_form_one_sentence_even_when_the_speaker_switches_language():
    rows = [_row(8, 10, "זה בדיוק"), _row(10.1, 11, "what I meant!")]
    windows = SpeechWindows(speech_lines(rows))
    assert windows.fit(10.1, 25.1, 40, 15) == (8, 23)
    assert windows.fit(0, 10.1, 40, 12) == (0, 11)
    assert _content_scores(10.1, 25.1, speech_lines(rows))["complete"]["note"] == "starts mid-sentence"


@pytest.mark.parametrize("bad", [
    {"word_timing_complete": False, "words": [_word(8, 9, "this"), _word(10.5, 11, "works")]},
    {"words": [_word(8, 9, "missing"), _word(10.5, 11, "works")]},
    {"words": [_word(8, 9, "this"), _word(10.5, float("nan"), "works")]},
    {"words": [_word(8, 10, "this"), _word(9.9, 11, "works")]},
    {"words": [None]},
])
def test_partial_untrusted_timings_do_not_create_a_fake_pause(bad):
    rows = [{**_row(8, 11, "this works."), **bad}]
    assert SpeechWindows(speech_lines(rows)).fit(9.5, 24.5, 40, 15) == (8, 23)


def test_long_uninterrupted_sentence_falls_back_to_word_edges_and_retains_the_peak():
    words = [_word(i, i + 1, "go") for i in range(40)]
    rows = [{**_row(0, 40, " ".join(["go"] * len(words))), "words": words}]
    result = SpeechWindows(speech_lines(rows)).fit(6.25, 21.25, 40, 15, anchor=21.1)
    assert result == (7, 22)


def test_overlapping_speakers_are_protected_and_unfit_proposal_is_skipped():
    rows = [_row(8, 10, "היום."), _row(9, 12, "Wait!")]
    windows = SpeechWindows(speech_lines(rows))
    assert windows.fit(10.5, 25.5, 40, 15, anchor=11) == (8, 23)
    assert windows.fit(10.5, 25.5, 40, 15, anchor=11, reach=1.0) is None


def test_gameplay_peak_can_slide_to_fit_the_whole_reaction_in_eight_seconds():
    profile, visual = _gameplay_fixture([(400, 424)])
    spoken = [_row(406, 408, "Did you see את זה?")]
    kept = _select_gameplay_moments(profile, 900, 8, visual, spoken)
    assert kept == [{"start": 400.0, "end": 408.0}]
    assert range_duration(kept) == 8


def test_gameplay_audio_fallback_uses_dialogue_boundaries_even_if_vision_has_no_choice(streamer_project, monkeypatch):
    store, settings, project_id, _, context = streamer_project
    monkeypatch.setattr(director, "_select_gameplay_moments", lambda *args, **kwargs: [])
    monkeypatch.setattr(director, "_select_audio_highlight_ranges", lambda *args, **kwargs: [
        {"start": 199.0, "end": 245.0}])
    result = director.analyze_project(context(), project_id, store, settings, {"edit_style": "stream_highlights"})
    assert result["draft"]["keep_ranges"] == [{"start": 199.0, "end": 246.0}]


def test_clips_score_and_quote_only_the_playable_window_even_when_both_edges_have_speech():
    rows = [_row(98, 102, "חכו!"), _row(128, 132, "How?")]
    project = _project(duration=200, loud=[(100, 130)], segments=rows)
    before = copy.deepcopy(project)
    board = build_clip_board(project, length=30)
    assert project == before
    top = board["clips"][0]
    assert top["excerpt"] == "חכו!"
    assert top["duration"] == 30
    assert all(clip["duration"] <= 30 for clip in board["clips"])
    assert all(not row["start"] < clip[edge] < row["end"]
               for row in rows for clip in board["clips"] for edge in ("start", "end"))


def test_edit_scope_never_attributes_words_removed_by_a_manual_trim_to_the_hook():
    rows = [{**_row(99, 101, "left out באמת?"), "words": [
        _word(99, 99.5, "left"), _word(99.5, 100, "out"), _word(100, 101, "באמת")]}]
    project = _edited(_project(segments=rows))
    before = copy.deepcopy(project)
    top = build_clip_board(project, length=15, count=1, scope="edit")["clips"][0]
    assert top["hook"] == "באמת?"
    assert top["content"]["complete"]["note"] == "starts mid-sentence"
    assert project == before


def test_clips_cover_the_final_stride_of_the_recording():
    project = _project(duration=17, loud=[(16, 17)])
    top = build_clip_board(project, length=15, count=1)["clips"][0]
    assert top["end"] == 17
    assert top["peak"] == 16.5


def test_reel_alternatives_respect_manual_cuts_and_restore_even_when_restore_exceeds_target():
    rows = [_row(98, 102, "חכו!"), _row(113, 114, "Removed."), _row(128, 132, "How?")]
    project = _project(duration=200, loud=[(100, 130)], segments=rows)
    draft = {"goal": "short", "source_duration": 200, "target_duration": 30, "output_duration": 30,
             "keep_ranges": [{"start": 0, "end": 30}], "layout": "A"}
    project["manual"].update(keeps=[{"start": 5, "end": 9}], cuts=[{"start": 113, "end": 114}])
    before = copy.deepcopy((project, draft))
    choices = _build_reel_candidates(project, draft, rows, [], [], None, project["pre_analysis"]["audio"]["A"])
    alternative = next(row for row in choices if row["kind"] == "intense_moment")
    assert alternative["keep_ranges"] == [{"start": 5, "end": 9}, {"start": 98, "end": 113},
                                            {"start": 114, "end": 128}]
    assert alternative["preview"] == "חכו!"
    assert (project, draft) == before


@pytest.mark.parametrize("pace", ["gentle", "balanced", "dynamic"])
def test_custom_youtube_duration_is_not_silently_increased_to_a_minute(pace):
    result = condense_longform(duration=400, target_duration=30, sound_profile=_waveform(400, [(100, 180)]),
                               segments=[], visual=None, pace=pace)
    assert 23 <= result["seconds"] <= 30
    assert "seconds" in result["summary"]


def test_longform_reserves_future_stretches_and_rejects_acoustic_silence_over_quiet_dialogue():
    loud = [(20, 40), (100, 120), (180, 200), (260, 280), (340, 360)]
    rows = [_row(edge - 2, edge + 2, "מה קרה here?") for span in loud for edge in span]
    rows.append(_row(29, 31, "Quiet speech."))
    result = condense_longform(duration=400, target_duration=70, sound_profile=_waveform(400, loud),
                               segments=rows, visual=None,
                               audio_candidates=[{"start": 28, "end": 31.5, "reason": "silence"}])
    keep = invert_ranges(result["cuts"], 400)
    assert 60 <= result["seconds"] <= 70
    assert any(item["start"] <= 29 and item["end"] >= 31 for item in keep)
    assert not result["counts"].get("silence")
    assert all(not row["start"] < item[edge] < row["end"]
               for row in rows for item in keep for edge in ("start", "end"))
