from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np
import pytest

from cutroom.audio import (
    analyze_audio, audio_policy, build_audio_actions, constrain_gain_ranges_to_speech,
    protect_silence_ranges_from_speech,
)
from cutroom.config import load_settings
from cutroom.utils import invert_ranges


def _write_test_wav(path: Path, rate: int = 8000) -> None:
    parts = []
    parts.append(np.zeros(rate, dtype=np.float32))
    t = np.arange(rate, dtype=np.float32) / rate
    parts.append(0.03 * np.sin(2 * math.pi * 220 * t))
    parts.append(0.55 * np.sin(2 * math.pi * 220 * t))
    parts.append(np.zeros(rate, dtype=np.float32))
    audio = np.concatenate(parts)
    pcm = np.clip(audio * 32767, -32768, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def test_audio_profile_detects_relative_silence_and_levels(tmp_path: Path):
    source = tmp_path / "levels.wav"
    _write_test_wav(source)
    settings = load_settings()
    profile = analyze_audio(source, settings, 4.0)
    assert profile["available"] is True
    assert len(profile["ranges"]["silence"]) >= 2
    assert profile["summary"]["noise_floor_dbfs"] < profile["summary"]["speech_reference_dbfs"]
    assert profile["summary"]["peak_dbfs"] > -8.0


def test_audio_policy_is_bounded():
    policy = audio_policy({"preset": "tight", "max_remove_ratio": 99, "quiet_gain_db": 99, "loud_gain_db": -99})
    assert policy["max_remove_ratio"] == 0.70
    assert policy["quiet_gain_db"] == 10.0
    assert policy["loud_gain_db"] == -10.0


def test_audio_actions_follow_user_policy():
    profile = {
        "summary": {"silence_threshold_dbfs": -48.0},
        "ranges": {
            "silence": [{"start": 1.0, "end": 3.0, "duration": 2.0}],
            "quiet_speech": [{"start": 4.0, "end": 5.0, "duration": 1.0}],
            "loud_speech": [{"start": 6.0, "end": 7.0, "duration": 1.0}],
            "clipping": [],
        },
    }
    cuts, gains, counts = build_audio_actions(profile, {
        "preset": "clean", "silence_min_seconds": .8, "silence_keep_seconds": .4,
        "quiet_gain_db": 4, "loud_gain_db": -3,
    }, 10.0)
    assert cuts and cuts[0]["reason"] == "silence"
    assert any(item["gain_db"] == 4 for item in gains)
    assert any(item["gain_db"] == -3 for item in gains)
    assert counts["quiet_audio"] == 1 and counts["loud_audio"] == 1


def test_gain_ranges_are_constrained_to_transcript_speech():
    profile = {"ranges": {"silence": [], "quiet_speech": [{"start": 1, "end": 2}, {"start": 5, "end": 6}], "loud_speech": [{"start": 7, "end": 8}], "clipping": []}}
    transcript = [{"start": 1.2, "end": 2.3}, {"start": 7.2, "end": 7.8}]
    filtered = constrain_gain_ranges_to_speech(profile, transcript)
    assert len(filtered["ranges"]["quiet_speech"]) == 1
    assert len(filtered["ranges"]["loud_speech"]) == 1


def test_audio_profile_exposes_compact_real_waveform(tmp_path: Path):
    source = tmp_path / "waveform.wav"
    _write_test_wav(source)
    profile = analyze_audio(source, load_settings(), 4.0)
    assert profile["waveform"]
    assert len(profile["waveform"]) <= 900
    assert all("rms_dbfs" in item and "peak_dbfs" in item for item in profile["waveform"])
    assert max(float(item["peak_dbfs"]) for item in profile["waveform"]) > -8.0


def test_manual_db_threshold_changes_detected_silence(tmp_path: Path):
    source = tmp_path / "manual-threshold.wav"
    _write_test_wav(source)
    settings = load_settings()
    strict = analyze_audio(source, settings, 4.0, silence_threshold_dbfs=-50.0)
    aggressive = analyze_audio(source, settings, 4.0, silence_threshold_dbfs=-25.0)
    strict_silence = sum(float(item["duration"]) for item in strict["ranges"]["silence"])
    aggressive_silence = sum(float(item["duration"]) for item in aggressive["ranges"]["silence"])
    assert strict["summary"]["silence_threshold_dbfs"] == -50.0
    assert aggressive["summary"]["silence_threshold_dbfs"] == -25.0
    assert aggressive_silence > strict_silence + 0.5
    assert aggressive["summary"]["recommended_silence_threshold_dbfs"] != -25.0


def test_confirmed_speech_is_protected_from_aggressive_db_cut():
    profile = {
        "ranges": {
            "silence": [{"start": 1.0, "end": 4.0, "duration": 3.0}],
            "quiet_speech": [], "loud_speech": [], "clipping": [],
        },
        "summary": {"silence_threshold_dbfs": -25.0},
    }
    transcript = [{"start": 2.0, "end": 3.0, "text": "quiet but real speech"}]
    protected = protect_silence_ranges_from_speech(profile, transcript, padding=0.1)
    silence = protected["ranges"]["silence"]
    assert len(silence) == 2
    assert silence[0]["end"] <= 1.9 + 1e-6
    assert silence[1]["start"] >= 3.1 - 1e-6


@pytest.mark.parametrize("action, retained", [("shorten", 0.24), ("remove", 0.12)])
def test_edge_silence_keeps_one_contiguous_shot_between_the_original_pads(action, retained):
    # Reproduces the 36.875–36.995 silent sliver after the last spoken sentence.
    profile = {"ranges": {"silence": [{"start": 0, "end": 1}, {"start": 36.1, "end": 36.995}]}}
    policy = {"silence_action": action, "silence_keep_seconds": 0.24}
    cuts, _, counts = build_audio_actions(profile, policy, 36.995)
    assert counts["silence"] == 2
    assert invert_ranges(cuts, 36.995) == [
        {"start": round(1 - retained, 3), "end": round(36.1 + retained, 3)}
    ]


def test_silence_cleanup_preserves_a_short_audible_ending_and_a_shifted_start():
    # A second source may only cover a subsection of the primary timeline.
    profile = {"ranges": {"silence": [{"start": 0.05, "end": 1.0}, {"start": 8.0, "end": 9.99}]}}
    cuts, _, _ = build_audio_actions(profile, {"silence_keep_seconds": 0.24}, 10.0)
    assert invert_ranges(cuts, 10.0) == [
        {"start": 0.0, "end": 0.17}, {"start": 0.88, "end": 8.12}, {"start": 9.87, "end": 10.0}
    ]


def test_speech_and_explicit_restores_at_the_end_survive_silence_cleanup():
    from cutroom.editing import apply_timeline_overrides

    raw = {"ranges": {"silence": [{"start": 8.0, "end": 10.0}]}}
    protected = protect_silence_ranges_from_speech(raw, [{"start": 9.92, "end": 10.0, "text": "כן"}])
    policy = {"silence_keep_seconds": 0.24}
    cuts, _, _ = build_audio_actions(protected, policy, 10.0)
    assert cuts[0]["end"] == 9.72

    cuts, _, _ = build_audio_actions(raw, policy, 10.0)
    restored = apply_timeline_overrides(cuts, {"keeps": [{"start": 9.7, "end": 10.0}]})
    assert invert_ranges(restored, 10.0)[-1] == {"start": 9.7, "end": 10.0}
    assert build_audio_actions(raw, {"silence_action": "keep"}, 10.0)[0] == []
