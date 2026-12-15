"""PCM chunk boundaries should not cut a syllable or alter repeated speech."""
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from cutroom import transcription


def _pcm(path, duration, pauses=()):
    data = bytearray(b"\xf0\x10" * round(duration * 16000))
    for start, end in pauses:
        left, right = round(start * 16000) * 2, round(end * 16000) * 2
        data[left:right] = bytes(right - left)
    with wave.open(str(path), "wb") as target:
        target.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        target.writeframes(data)


@pytest.mark.parametrize("pauses", [[], [(0, 24)], [(23, 24)], [(23, 23.18)]])
def test_continuous_sound_silence_and_very_short_dips_keep_the_nominal_seam(tmp_path, pauses):
    target = tmp_path / "input.wav"
    _pcm(target, 24, pauses)
    original = target.read_bytes()
    assert transcription._end_at_pause(target, 24) == 24
    assert target.read_bytes() == original


def test_short_extraction_cannot_masquerade_as_a_new_seam(tmp_path):
    target = tmp_path / "input.wav"
    _pcm(target, 22, [(20.6, 21.16)])
    original = target.read_bytes()
    assert transcription._end_at_pause(target, 24) == 24
    assert target.read_bytes() == original


def test_decode_moves_to_the_nearest_pause_and_restarts_at_the_same_sample(tmp_path, monkeypatch):
    # A 24 s seam sliced "understand" in the original English reproduction.
    # Keep both chunks and the last 0.4 s of silence in the final recording.
    observed = []

    def extract(_source, target, _settings, start, length, _cancel):
        _pcm(target, length, [(20.2, 20.5), (20.6, 21.16)] if start == 0 else [(15.72, 16.12)])

    def decode(_model, target, *args):
        with wave.open(str(target), "rb") as wav:
            length = wav.getnframes() / 16000
        observed.append((args[-1], length))
        text = "תשמע listen" if len(observed) == 1 else "listen תשמע"
        return {"duration": length, "segments": [{"start": 0, "end": length, "text": text}]}

    monkeypatch.setattr(transcription, "_extract_audio_chunk", extract)
    monkeypatch.setattr(transcription, "_decode_with_quality_retry", decode)
    result = transcription._transcribe_chunked(None, Path("test.mp4"), SimpleNamespace(cache_dir=tmp_path),
                                               "base", "cpu", "int8", None, "lite", 37, 24, None, None)
    assert observed == [(0, 20.88), (20.88, 16.12)]
    assert result["text"] == "תשמע listen listen תשמע"
    assert result["coverage"]["complete"]
    assert result["coverage"]["analyzed_ranges"] == [{"start": 0, "end": 37}]
    assert not list(tmp_path.iterdir())


def test_changed_chunk_count_and_timestamps_use_actual_source_intervals(tmp_path, monkeypatch):
    def extract(_source, target, _settings, start, length, _cancel):
        _pcm(target, length, [(18.8, 19.2)] if start == 0 else [])

    def decode(_model, target, *_args):
        with wave.open(str(target), "rb") as wav:
            length = wav.getnframes() / 16000
        words = [{"start": -0.1, "end": length + 0.8, "word": "כן"},
                 {"start": length, "end": length + 0.1, "word": "ghost"}]
        return {"duration": length, "segments": [
            {"start": -0.1, "end": length + 0.8, "text": "כן", "words": words},
            {"start": length, "end": length + 0.1, "text": "ghost"},
        ], "words": words}

    monkeypatch.setattr(transcription, "_extract_audio_chunk", extract)
    monkeypatch.setattr(transcription, "_decode_with_quality_retry", decode)
    result = transcription._transcribe_chunked(None, Path("test.mp4"), SimpleNamespace(cache_dir=tmp_path),
                                               "base", "cpu", "int8", "he", "balanced", 40, 20, None, None)
    assert result["coverage"]["complete"]
    assert result["coverage"]["expected_chunks"] == result["coverage"]["completed_chunks"] == 3
    assert result["text"] == "כן כן כן"
    for rows in (result["segments"], result["words"], [w for s in result["segments"] for w in s["words"]]):
        assert [(row["start"], row["end"]) for row in rows] == [(0, 19), (19, 38), (38, 40)]
