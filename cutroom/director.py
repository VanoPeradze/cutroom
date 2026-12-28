from __future__ import annotations

import copy
import math
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Callable

from .ai_draft_proposals import record_ai_draft_proposal, record_isolated_ai_draft
from .cache_keys import build_analysis_cache_fingerprints, cache_fingerprints_match, stable_fingerprint
from .composition import default_reels_stack, select_embedded_candidate
from .config import Settings
from .understanding import VIDEO_MAP_VERSION, build_video_map, decode_mono, story_context
from .edit_styles import enrich_brief_with_style, required_story_roles_from_policy, required_story_role_orders_from_policy
from .frame_rates import project_export_fps
from .caption_items import apply_corrections, corrections as caption_corrections
from .editing import SOURCE_MIXER_DEFAULT_LAYOUTS, apply_camera_overrides, apply_timeline_overrides
from .audio import analyze_audio, audio_policy, build_audio_actions, constrain_gain_ranges_to_speech, protect_silence_ranges_from_speech
from .intelligence import (
    CRITIC_REVIEW_CONTRACT, EXTRACTIVE_ROUGH_CUT_AUTHORITY, EXTRACTIVE_ROUGH_CUT_ENGINE,
    PACE_LIMITS, StoryAIUnavailableError, StoryPlanningError, _source_selection_target_interval,
    build_story_beats, language_from_text, plan_edit,
)
from .jobs import JobCancelled, JobContext
from .media import detect_scenes
from .media_library import validate_media_bounds
from .text_clips import validate_text_bounds
from .projects import ProjectStore, apply_draft_name
from .source_tracks import has_sequence, source_sync_offset
from .speech_windows import SpeechWindows, excerpt, speech_lines
from .story_budget import (
    BUDGET_TOLERANCE_SECONDS, POLICY_VERSION, StoryBudgetError, compact_story_pauses_to_target,
    framed_story_duration, segment_speech_ranges, story_duration_cost,
)
from .story_evidence import EVIDENCE_POLICY_VERSION, validate_story_evidence
from .story_spans import (
    SOURCE_SPAN_POLICY_VERSION, SOURCE_SPAN_SUMMARY_SOURCE, validate_source_span_constraints,
    whole_utterance_story_summary,
)
from .track_locks import require_tracks_unlocked
from .instruction_contract import (
    assert_instruction_contract, effective_duration_bounds, evaluate_instruction_contract,
    explicit_source_continuity_requested,
)
from .source_continuity import validate_explicit_source_continuity, continuous_source_playback
from .story_search_identity import story_search_source_context
from .review_candidates import media_identity as source_review_media_identity, publish_failed_review
from .sync import MIN_AUTOMATIC_SYNC_CONFIDENCE, synchronize_sources
from .transcription import cuda_available, transcribe, transcript_quality_report
from .cloud_ai import CloudAIError, enabled as cloud_enabled
from .vision import VISION_ANALYSIS_VERSION, analyze_faces_and_embedded_camera, normalized_vision_sample_count
from .visual_moments import (
    DEAD_SCREENS,
    VISUAL_MOMENTS_VERSION,
    VisualTimeline,
    accelerated_inference_available,
    analyze_visual_moments,
    apply_visual_overrides,
    gameplay_profile,
    resolve_visual_pass,
    summary as visual_summary,
)
from .utils import atomic_write_json, clamp, invert_ranges, merge_ranges, normalize_text, range_duration


def _finite_number(value: Any, fallback: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return number if math.isfinite(number) else fallback


def _segment_speech_ranges(segment: dict[str, Any]) -> list[dict[str, float]]:
    """Compatibility wrapper around the shared speech-protection policy."""
    return segment_speech_ranges(segment)


def _prepared_vision_is_reusable(
    profile: Any,
    source_generation: str,
    required_samples: int,
) -> bool:
    """Accept upload-time vision only when it represents this source and profile."""

    if (
        not isinstance(profile, dict)
        or profile.get("available") is not True
        or not source_generation
        or profile.get("version") != VISION_ANALYSIS_VERSION
        or str(profile.get("source_generation") or "") != source_generation
    ):
        return False
    try:
        sample_count = int(profile.get("sample_count") or 0)
    except (TypeError, ValueError, OverflowError):
        return False
    return sample_count >= required_samples


def _segment_confidence(segment: dict[str, Any]) -> float | None:
    probabilities = [float(word["probability"]) for word in segment.get("words") or [] if "probability" in word]
    if probabilities:
        return sum(probabilities) / len(probabilities)
    logprob = segment.get("avg_logprob")
    return math.exp(float(logprob)) if logprob is not None else None


def _drop_isolated_blips(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove one or two low-confidence words floating alone in silence.

    Whisper sometimes "hears" a single word at the start of a recording or in
    long music/game passages (for example "Unbound." at 0.0 s). Such a blip has
    no editorial value, yet it became a story beat, the opening of a Short and
    a caption. Only short, isolated, low-confidence segments are removed;
    segments without confidence data are kept.
    """
    kept: list[dict[str, Any]] = []
    for index, segment in enumerate(segments):
        start, end = float(segment["start"]), float(segment["end"])
        previous_end = float(segments[index - 1]["end"]) if index else None
        next_start = float(segments[index + 1]["start"]) if index + 1 < len(segments) else None
        isolated = (
            (previous_end is None or start - previous_end >= 5.0)
            and (next_start is None or next_start - end >= 5.0)
        )
        confidence = _segment_confidence(segment)
        if (
            isolated
            and end - start <= 0.8
            and len(re.findall(r"\w+", str(segment.get("text") or ""))) <= 2
            and confidence is not None
            and confidence < 0.65
        ):
            continue
        kept.append(segment)
    return kept


def _drop_isolated_micro_keeps(cuts: list[dict[str, Any]], duration: float, minimum: float = 1.0,
                               *, protected_ranges: list[dict[str, float]] | None = None) -> tuple[list[dict[str, float]], int]:
    """A kept piece shorter than a second, far from any other kept footage, reads
    as a glitch in a Short. Remove it unless it is the only footage left."""
    keeps = (_exact_story_complement(cuts, duration) if protected_ranges else invert_ranges(cuts, duration))
    remaining = []
    for index, keep in enumerate(keeps):
        previous_gap = keep["start"] - keeps[index - 1]["end"] if index else math.inf
        next_gap = keeps[index + 1]["start"] - keep["end"] if index + 1 < len(keeps) else math.inf
        spoken = any(row["start"] < keep["end"] and row["end"] > keep["start"]
                     for row in protected_ranges or [])
        if keep["end"] - keep["start"] < minimum and previous_gap > 1.0 and next_gap > 1.0 and not spoken:
            continue
        remaining.append(keep)
    if not remaining or len(remaining) == len(keeps):
        return cuts, 0
    return (_exact_story_complement(remaining, duration) if protected_ranges else invert_ranges(remaining, duration)), len(keeps) - len(remaining)


def _normalize_transcript(
    value: Any,
    requested_language: str | None,
    duration: float,
) -> tuple[dict[str, Any], bool]:
    """Return a bounded transcript shape that downstream editing can trust.

    Whisper normally returns this exact shape, but model wrappers, old plugins and
    interrupted workers can return ``None`` or partially malformed timestamps. A
    bad optional field must not bring down the whole Director or leak NaN into the
    render graph.
    """

    changed = not isinstance(value, dict)
    raw = value if isinstance(value, dict) else {}
    source_duration = max(0.0, _finite_number(duration))
    explicit_language = str(requested_language or "auto").strip().lower()
    raw_language = str(raw.get("language") or "unknown").strip().lower()
    detected_language = str(raw.get("detected_language") or raw_language or "unknown").strip().lower()
    language = explicit_language if explicit_language not in {"", "auto", "unknown"} else raw_language
    if not language:
        language = "unknown"

    segments: list[dict[str, Any]] = []
    identifiers: set[str] = set()
    raw_segments = raw.get("segments")
    if not isinstance(raw_segments, list):
        raw_segments = []
        changed = True
    for raw_segment in raw_segments:
        if not isinstance(raw_segment, dict):
            changed = True
            continue
        start = max(0.0, _finite_number(raw_segment.get("start")))
        end = max(0.0, _finite_number(raw_segment.get("end")))
        if source_duration > 0.0:
            start, end = min(source_duration, start), min(source_duration, end)
        text = str(raw_segment.get("text") or "").strip()
        if not text or end - start < 0.01:
            changed = True
            continue
        identifier = str(raw_segment.get("id") or "").strip()
        if not identifier or identifier in identifiers:
            identifier = f"s{len(segments) + 1:04d}"
            changed = True
        identifiers.add(identifier)
        words: list[dict[str, Any]] = []
        raw_words = raw_segment.get("words")
        word_timing_complete = raw_segment.get("word_timing_complete") is not False
        if raw_words is not None and not isinstance(raw_words, list):
            changed = True
            raw_words = []
            word_timing_complete = False
        for raw_word in raw_words or []:
            if not isinstance(raw_word, dict):
                changed = True
                word_timing_complete = False
                continue
            raw_start = _finite_number(raw_word.get("start"), math.nan)
            raw_end = _finite_number(raw_word.get("end"), math.nan)
            if (not math.isfinite(raw_start) or not math.isfinite(raw_end)
                    or raw_start < start - .001 or raw_end > end + .001 or raw_end <= raw_start):
                word_timing_complete = False
            word_start = max(start, _finite_number(raw_word.get("start"), start))
            word_end = min(end, _finite_number(raw_word.get("end"), word_start))
            word_text = str(raw_word.get("word") or "").strip()
            if not word_text or word_end - word_start < 0.005:
                changed = True
                word_timing_complete = False
                continue
            word = {
                "start": round(word_start, 3),
                "end": round(word_end, 3),
                "word": word_text,
            }
            probability = raw_word.get("probability")
            if probability is not None:
                probability_value = _finite_number(probability, -1.0)
                if 0.0 <= probability_value <= 1.0:
                    word["probability"] = round(probability_value, 4)
            words.append(word)
        segment = {
            "id": identifier,
            "start": round(start, 3),
            "end": round(end, 3),
            "text": text,
            "normalized": str(raw_segment.get("normalized") or text).strip(),
            "words": words,
        }
        if not word_timing_complete:
            # A normalized partial word list must never prove that its missing
            # middle contains no speech, including after cache reuse/corrections.
            segment["word_timing_complete"] = False
        for key in ("avg_logprob", "no_speech_prob"):
            if raw_segment.get(key) is not None:
                number = _finite_number(raw_segment.get(key), math.nan)
                if math.isfinite(number):
                    segment[key] = round(number, 4)
                else:
                    changed = True
        segments.append(segment)
    segments.sort(key=lambda item: (float(item["start"]), float(item["end"])))
    without_blips = _drop_isolated_blips(segments)
    if len(without_blips) != len(segments):
        segments = without_blips
        changed = True

    words = [dict(word) for segment in segments for word in segment.get("words", [])]
    language_probability = max(0.0, min(1.0, _finite_number(raw.get("language_probability"), 0.0)))
    detected_language_probability = max(0.0, min(
        1.0,
        _finite_number(raw.get("detected_language_probability"), language_probability),
    ))
    detection = copy.deepcopy(raw.get("language_detection")) if isinstance(raw.get("language_detection"), dict) else {}
    detection.setdefault(
        "source",
        "explicit" if explicit_language not in {"", "auto", "unknown"} else ("whisper" if segments else "none"),
    )
    detection.setdefault(
        "requested_language",
        explicit_language if explicit_language not in {"", "auto", "unknown"} else "auto",
    )
    detection.setdefault("ambiguous", detected_language == "unknown" or detected_language_probability < 0.62)
    normalized = {
        **raw,
        "language": language,
        "language_probability": language_probability,
        "detected_language": detected_language,
        "detected_language_probability": detected_language_probability,
        "language_detection": detection,
        "duration": round(source_duration, 3),
        "segments": segments,
        "words": words,
        "text": " ".join(str(segment["text"]) for segment in segments),
    }
    if normalized["segments"] != raw.get("segments") or normalized["text"] != str(raw.get("text") or "").strip():
        changed = True
    return normalized, changed


def _shift_range_to_timeline(item: dict[str, Any], offset: float, duration: float) -> dict[str, Any] | None:
    start = max(0.0, _finite_number(item.get("start")) + offset)
    end = min(duration, _finite_number(item.get("end")) + offset)
    if end - start < 0.005:
        return None
    shifted = dict(item)
    shifted.update({"start": round(start, 3), "end": round(end, 3)})
    if "duration" in shifted:
        shifted["duration"] = round(end - start, 3)
    return shifted


def _map_transcript_to_timeline(transcript: dict[str, Any], offset: float, duration: float) -> dict[str, Any]:
    """Map source-B-local speech timestamps onto source A's edit timeline."""

    mapped = copy.deepcopy(transcript)
    segments: list[dict[str, Any]] = []
    for segment in transcript.get("segments") or []:
        shifted = _shift_range_to_timeline(segment, offset, duration)
        if shifted is None:
            continue
        shifted_words = []
        for word in segment.get("words") or []:
            shifted_word = _shift_range_to_timeline(word, offset, duration)
            if shifted_word is not None:
                shifted_words.append(shifted_word)
        shifted["words"] = shifted_words
        segments.append(shifted)
    mapped["duration"] = round(max(0.0, duration), 3)
    mapped["segments"] = segments
    mapped["words"] = [dict(word) for segment in segments for word in segment.get("words", [])]
    mapped["text"] = " ".join(str(segment.get("text") or "").strip() for segment in segments).strip()
    mapped["timeline_offset"] = round(offset, 3)
    if isinstance(mapped.get("coverage"), dict):
        # Processing/VAD evidence stays in B-local time. Do not reinterpret a
        # shorter camera recording as a failed transcription of the whole A file.
        mapped["coverage"].update({"timeline_offset": round(offset, 3), "timeline_duration": duration})
    return mapped


def _map_audio_profile_to_timeline(profile: dict[str, Any], offset: float, duration: float) -> dict[str, Any]:
    """Map measured B audio evidence to A without labelling uncovered gaps silent."""

    mapped = copy.deepcopy(profile)
    mapped["duration"] = round(max(0.0, duration), 3)
    mapped["timeline_offset"] = round(offset, 3)
    ranges: dict[str, list[dict[str, Any]]] = {}
    for kind, items in (profile.get("ranges") or {}).items():
        ranges[kind] = [
            shifted
            for item in (items if isinstance(items, list) else [])
            if isinstance(item, dict)
            for shifted in [_shift_range_to_timeline(item, offset, duration)]
            if shifted is not None
        ]
    mapped["ranges"] = ranges
    waveform = []
    for item in profile.get("waveform") or []:
        if not isinstance(item, dict):
            continue
        shifted = _shift_range_to_timeline(item, offset, duration)
        if shifted is not None:
            waveform.append(shifted)
    mapped["waveform"] = waveform
    return mapped


def _analysis_audio_slot(project: dict[str, Any]) -> str:
    """Resolve the real audio source with the same fallback contract as export."""

    sources = project.get("sources") or {}
    raw = (project.get("manual", {}).get("source_mixer") or {}).get("audio_slot")
    requested = str(raw or project.get("settings", {}).get("audio_source") or "A").upper()
    if requested in {"A", "B"} and (sources.get(requested) or {}).get("has_audio"):
        return requested
    if (sources.get("A") or {}).get("has_audio"):
        return "A"
    if (sources.get("B") or {}).get("has_audio"):
        return "B"
    return "A"


def _analysis_screen_slot(project: dict[str, Any]) -> str:
    """Use the same semantic screen/camera pair as the renderer."""
    mixer = (project.get("manual") or {}).get("source_mixer") or {}
    screen = str(mixer.get("screen_slot") or "A").upper()
    camera = str(mixer.get("camera_slot") or ("B" if screen == "A" else "A")).upper()
    if {screen, camera} != {"A", "B"}:
        screen = "A"
    return "B" if screen == "B" and (project.get("sources") or {}).get("B") else "A"


def _transcription_duration(source: dict[str, Any], container_duration: float) -> float:
    """Coverage concerns the selected audio stream, not a longer video tail.

    Imported sources retain FFprobe's first audio-stream duration. Missing or
    invalid metadata stays conservative: the decoder must cover the container.
    Never substitute the last spoken word or an incomplete decoder's duration.
    """
    audio_duration = _finite_number(source.get("audio_duration"))
    return audio_duration if source.get("has_audio") and audio_duration > 0 else container_duration


def _transcription_attempt(transcript: dict[str, Any], warning: str | None) -> dict[str, Any]:
    return {
        "warning": warning,
        "failure": copy.deepcopy(transcript.get("failure")),
        "model": transcript.get("model"),
        "device": transcript.get("device"),
        "execution": copy.deepcopy(transcript.get("execution")),
        "quality": transcript_quality_report(transcript),
    }


def _manual_sync_offset(project: dict[str, Any]) -> float | None:
    value = (project.get("manual", {}).get("source_mixer") or {}).get("sync_offset")
    if value is None:
        return None
    number = _finite_number(value, math.nan)
    return number if math.isfinite(number) and abs(number) <= 600.0 else None


def _safe_automatic_sync(value: dict[str, Any] | None) -> dict[str, Any] | None:
    """Preserve explicit rejection and neutralize unsafe cached automatic matches."""

    if not isinstance(value, dict):
        return value
    result = copy.deepcopy(value)
    if str(result.get("method") or "") == "manual":
        return result
    confidence = _finite_number(result.get("confidence"), 0.0)
    offset = _finite_number(result.get("offset"), math.nan)
    explicitly_unconfirmed = (
        ("reliable" in result and result["reliable"] is not True)
        or result.get("status") == "unconfirmed"
    )
    valid_offset = math.isfinite(offset) and abs(offset) <= 600.0
    if confidence >= MIN_AUTOMATIC_SYNC_CONFIDENCE and valid_offset and not explicitly_unconfirmed:
        result["reliable"] = True
        return result
    measured_offset = _finite_number(result.get("measured_offset"), _finite_number(result.get("offset"), 0.0))
    result["measured_offset"] = round(measured_offset, 3)
    result["offset"] = 0.0
    result["reliable"] = False
    result["status"] = "unconfirmed"
    result.setdefault("warning", "Automatic sync is unconfirmed; check source placement before using source B.")
    return result



def _transcribe_safely(
    source: Path,
    settings: Settings,
    language: str | None,
    progress: Callable[[float, str], None] | None = None,
    performance_mode: str = "auto",
    duration: float = 0.0,
    cancel_check: Callable[[], None] | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Transcribe when possible and return explicit evidence when it fails.

    Audio-only workflows such as YouTube dead-air cleanup and non-verbal Stream
    Highlights may continue without a transcript. Semantic workflows either retry
    with a genuinely stronger profile or return an explicitly labelled evidence-
    based fallback; they never pretend that a fallback understood missing words.
    """
    try:
        try:
            result = transcribe(
                source, settings, language=language, progress=progress,
                performance_mode=performance_mode, duration=duration,
                cancel_check=cancel_check,
            )
        except TypeError as exc:
            # Keep compatibility with older test hooks/extensions that implement
            # the pre-v5.1 transcription signature.
            if not any(name in str(exc) for name in ("performance_mode", "duration", "cancel_check")):
                raise
            result = transcribe(source, settings, language=language, progress=progress)
        normalized, changed = _normalize_transcript(result, language, duration)
        warning = "Transcription returned incomplete data and was safely normalized." if changed else None
        return normalized, warning
    except (JobCancelled, CloudAIError):
        raise
    except Exception as exc:  # Director must remain usable without transcription.
        fallback, _ = _normalize_transcript({}, language, duration)
        fallback.update({
            "model": "unavailable",
            "device": "none",
            "compute_type": "none",
            "failure": {"type": type(exc).__name__, "message": str(exc),
                        "worker": copy.deepcopy(getattr(exc, "diagnostics", None))},
        })
        if isinstance(getattr(exc, "coverage", None), dict):
            fallback["coverage"] = copy.deepcopy(exc.coverage)
        return fallback, f"{type(exc).__name__}: {exc}"


def _transcription_range_hint(quality: dict[str, Any], *, incomplete: bool) -> str:
    """Point review at the selected audio file's clock, including for source B."""
    coverage = quality.get("coverage")
    if not isinstance(coverage, dict):
        return ""
    duration = _finite_number(coverage.get("source_duration"))
    rows = coverage.get("analyzed_ranges" if incomplete else "vad_mismatch_chunks")
    if duration <= 0 or not isinstance(rows, list):
        return ""
    ranges = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        start = _finite_number(row.get("start"), -1)
        end = _finite_number(row.get("end"), -1)
        if 0 <= start < end <= duration + 0.001:
            ranges.append({"start": start, "end": min(end, duration)})
    if rows and not ranges:
        return ""
    if incomplete:
        ranges = invert_ranges(ranges, duration)
    else:
        ranges = merge_ranges(ranges, gap=0)
    if not ranges:
        return ""

    def clock(value: float, *, end: bool = False) -> str:
        seconds = math.ceil(value) if end else math.floor(value)
        if seconds >= 3600:
            return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    spans = ", ".join(f"{clock(row['start'])}-{clock(row['end'], end=True)}" for row in ranges[:3])
    more = f" (+{len(ranges) - 3} more)" if len(ranges) > 3 else ""
    label = "Unverified audio" if incomplete else "Audio to review"
    return f" {label} in the selected audio file: {spans}{more}. These are source-audio times, before synchronization."


def _assert_transcript_complete(quality: dict[str, Any]) -> None:
    reasons = set(quality.get("reasons") or [])
    if "incomplete_transcription" in reasons:
        raise StoryPlanningError(
            "Transcription did not finish processing all of the audio. No story was built from partial speech. "
            "Your original footage is safe. Retry transcription with the exact spoken language; "
            "Quality mode keeps the requested model even when it needs to run on CPU."
            + _transcription_range_hint(quality, incomplete=True),
            {"outcome": "technical_error", "reason": "incomplete_transcription", "applied_to_timeline": False},
        )
    if "uncovered_detected_speech" in reasons:
        raise StoryPlanningError(
            "Speech was detected in sections that produced very little transcript. "
            "Choose the exact spoken language and Quality mode, then retry before building the story. "
            "The speech detector is an estimate; background voices or game audio can also need review."
            + _transcription_range_hint(quality, incomplete=False),
            {"outcome": "technical_error", "reason": "uncovered_detected_speech", "applied_to_timeline": False},
        )


def _planned_story_anchors(
    segments: list[dict[str, Any]], decision: dict[str, Any],
    semantic: list[dict[str, float]],
) -> list[dict[str, Any]]:
    """Find explicit planned endpoints inside the model's selected passages."""
    anchor_ids = {str(decision.get(key)) for key in ("opening_id", "closing_id")
                  if decision.get(key)}
    return [row for row in segments if str(row.get("id")) in anchor_ids and any(
        passage["start"] <= float(row["start"]) + 0.0005
        and passage["end"] >= float(row["end"]) - 0.0005 for passage in semantic
    )]


def _edit_quality_review(
    quality: dict[str, Any], hierarchy: dict[str, Any] | None,
    segments: list[dict[str, Any]], keep_ranges: list[dict[str, float]], duration: float,
    *, decision: dict[str, Any] | None = None,
    selection_policy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Expose evidence limitations, never equate a completed job with a good edit."""
    warnings: list[dict[str, str]] = []
    if "unverified_transcript_coverage" in (quality.get("warnings") or []):
        warnings.append({"type": "transcript_coverage", "message":
            "This older transcript has no complete processing record and covers a limited part of the source. "
            "Review the missing sections or run transcription again."})
    if "minor_uncovered_speech" in (quality.get("warnings") or []):
        warnings.append({"type": "transcript_gap", "message":
            "A short stretch where speech was detected produced almost no transcript, so captions and choices "
            "there may miss what was said." + _transcription_range_hint(quality, incomplete=False)})
    if hierarchy:
        recovery = hierarchy.get("summary_recovery") or {}
        critic = hierarchy.get("critic") or {}
        if recovery.get("extractive_chapter_ids"):
            warnings.append({"type": "story_review", "message":
                "Some chapter summaries used transcript excerpts after a model response failed. Review context and the ending."})
        if critic.get("verdict") != "pass":
            warnings.append({"type": "story_review", "message":
                "The automatic continuity check did not give this edit a clear pass. Review it before exporting."})
        if critic.get("unapplied_actions"):
            warnings.append({"type": "story_review", "message":
                "Some continuity-check changes were not applied to the final selection. "
                "Review the draft; those requests were not treated as completed repairs."})

    semantic = merge_ranges((decision or {}).get("story_ranges") or [], gap=0.75)
    anchors = _planned_story_anchors(segments, decision or {}, semantic)
    kept = merge_ranges(keep_ranges, gap=0.0)
    selection_review: dict[str, Any] = {
        "status": "not_reviewed", "added_segment_ids": [],
        "removed_segment_ids": [], "partial_segment_ids": [],
    }
    if hierarchy and semantic:
        # The critic saw the planner's speech, before top-up and cleanup. A pass
        # cannot cover newly added words or omitted context. Removing only pauses
        # leaves the reviewed speech intact and does not require another review.
        reviewed = merge_ranges((decision or {}).get("story_ranges") or [], gap=0.0)
        for segment in segments:
            start, end = float(segment["start"]), float(segment["end"])
            speech = _segment_speech_ranges(segment)
            expected = merge_ranges([
                {"start": max(span["start"], row["start"]), "end": min(span["end"], row["end"])}
                for span in speech for row in reviewed
                if row["end"] > span["start"] and row["start"] < span["end"]
            ], gap=0.0)
            actual = merge_ranges([
                {"start": max(span["start"], row["start"]), "end": min(span["end"], row["end"])}
                for span in speech for row in kept
                if row["end"] > span["start"] and row["start"] < span["end"]
            ], gap=0.0)
            expected_seconds, actual_seconds = range_duration(expected), range_duration(actual)
            common = sum(max(0.0, min(a["end"], b["end"]) - max(a["start"], b["start"]))
                         for a in expected for b in actual)
            identifier = str(segment.get("id", ""))
            if expected_seconds <= .05 < actual_seconds:
                selection_review["added_segment_ids"].append(identifier)
            elif actual_seconds <= .05 < expected_seconds:
                selection_review["removed_segment_ids"].append(identifier)
            elif expected_seconds - common > .05 or actual_seconds - common > .05:
                selection_review["partial_segment_ids"].append(identifier)
        changed = any(selection_review[key] for key in (
            "added_segment_ids", "removed_segment_ids", "partial_segment_ids"))
        selection_review["status"] = ("changed" if changed else
                                      "unchanged" if (hierarchy.get("critic") or {}).get("verdict") == "pass"
                                      else "not_reviewed")
    missing_anchor = any(any(sum(
        max(0.0, min(span["end"], passage["end"]) - max(span["start"], passage["start"]))
        for passage in kept
    ) < span["end"] - span["start"] - 0.001 for span in _segment_speech_ranges(anchor))
        for anchor in anchors)
    if missing_anchor:
        warnings.append({"type": "story_anchor_missing", "message":
            "The final draft does not fully include the planned beginning or ending. "
            "Review context and the ending before exporting."})
    elif selection_review["status"] == "changed":
        warnings.append({"type": "story_selection_changed", "message":
            "The final spoken selection changed after the story review. "
            "Added passages or removed speech need a new context and continuity review."})
    else:
        moment_limit = (selection_policy or {}).get("max_moments")
        anchor_passages = [passage for passage in semantic if any(
            passage["start"] <= float(anchor["start"]) + 0.0005
            and passage["end"] >= float(anchor["end"]) - 0.0005 for anchor in anchors
        )]
        if moment_limit and len(anchor_passages) > int(moment_limit) and len(merge_ranges(kept, gap=0.75)) > int(moment_limit):
            warnings.append({"type": "style_moment_constraint", "message":
                "The planned beginning and ending use separate source passages. They were kept to preserve the story; "
                "review whether this is one complete moment for the selected style."})

    def bins(ranges):
        if duration <= 0:
            return []
        return [index for index in range(10) if any(
            float(row.get("end", 0)) > duration * index / 10
            and float(row.get("start", 0)) < duration * (index + 1) / 10 for row in ranges
        )]

    recognized, selected = bins(segments), bins(keep_ranges)
    if duration >= 180 and len(recognized) >= 5 and 0 < len(selected) <= 2:
        warnings.append({"type": "selection_coverage", "message":
            "The selected moments come from a small part of the recording. This can suit one complete story; "
            "review the rest of the source if you wanted a broader summary."})
    raw_title_review = (decision or {}).get("title_review")
    title_review = copy.deepcopy(raw_title_review) if isinstance(raw_title_review, dict) else {}
    if selection_review["status"] == "changed" and ((decision or {}).get("title") or title_review):
        title_review.update(status="unverified", reason="final_selection_changed")
    if (title_review.get("status") == "unverified" and title_review.get("reason") == "model_suggestion"
            and (decision or {}).get("title") not in {None, "", "CUTROOM story"}):
        warnings.append({"type": "title_review", "message":
            "The suggested title has not been checked against the selected footage. "
            "Review it before sharing."})
    return {"needs_review": bool(warnings), "warnings": warnings,
            "selection_review": selection_review,
            **({"title_review": title_review} if title_review else {}),
            "recognized_source_sections": recognized, "selected_source_sections": selected,
            "section_count": 10, "source_duration": duration,
            "transcription_coverage": quality.get("coverage_status", "unverified")}


def _transcript_upgrade_request(
    performance_mode: str,
    spoken_language: str,
    transcript: dict[str, Any],
    quality: dict[str, Any],
) -> tuple[str | None, str]:
    """Choose one real ASR upgrade without trusting a weak auto-language guess."""

    requested_mode = str(performance_mode or "auto")
    upgrade_mode = {
        "auto": "quality",      # Auto on CUDA already resolved to Balanced.
        "lite": "balanced",
        "balanced": "quality",
        "quality": None,
    }.get(requested_mode, "quality")
    explicit_language = str(spoken_language or "auto")
    if explicit_language not in {"", "auto", "unknown"}:
        return upgrade_mode, explicit_language
    detected_language = str(transcript.get("language") or "auto")
    language_probability = quality.get("language_probability")
    trusted_detection = (
        detected_language not in {"", "auto", "unknown"}
        and language_probability is not None
        and float(language_probability) >= 0.80
        and "too_little_speech" not in set(quality.get("reasons") or [])
    )
    return upgrade_mode, detected_language if trusted_detection else "auto"


def _clearly_sparse_transcript(quality: dict[str, Any]) -> bool:
    """Identify a long recording where ASR found effectively no speech."""

    return bool(
        "too_little_speech" in set(quality.get("reasons") or [])
        and (
            int(quality.get("segment_count") or 0) == 0
            or float(quality.get("speech_ratio") or 0.0) < 0.01
        )
    )


def _source_path(store: ProjectStore, project: dict[str, Any], slot: str) -> Path:
    source = project.get("sources", {}).get(slot)
    if not source:
        raise ValueError(f"Source {slot} is missing")
    path = store.project_dir(project["id"]) / source["relative_path"]
    if not path.exists():
        raise FileNotFoundError(path)
    return path


MID_FILLER_MIN_GAP = 0.08
# Only pure hesitation sounds are removed mid-sentence. Words such as "like",
# "so" or "אז" can carry meaning, so they stay unless the segment-level rules
# above already decided otherwise.
_HESITATION = re.compile(r"^(?:u+m+|u+h+|e+r+m+|h+m+|e+h+|e+m+|e+u+h+|א+מ+|א+ה+|א+ממ+|ה+מ+|ا+م+|آه+|э+м*)$")


def _is_hesitation(value: Any) -> bool:
    return bool(_HESITATION.match(str(value or "").strip().strip(",.!?…؟;:-").lower()))


def _cut_candidates(
    segments: list[dict[str, Any]],
    decision: dict[str, Any],
    silences_or_pace: list[dict[str, float]] | str,
    pace: str | None = None,
) -> list[dict[str, Any]]:
    """Build semantic candidates only from transcript evidence.

    Acoustic silence cuts are produced separately by the audio policy engine.
    This prevents the language model from inventing sound-based cuts.
    """
    legacy_silences = silences_or_pace if isinstance(silences_or_pace, list) else []
    pace = str(pace or silences_or_pace or "balanced")
    by_id = {segment["id"]: segment for segment in segments}
    candidates: list[dict[str, Any]] = []
    for segment_id in decision.get("remove_ids", []):
        segment = by_id.get(segment_id)
        if not segment:
            continue
        filler_ratio = float(segment.get("filler_ratio", 0.0))
        repeat_score = float(segment.get("repeat_score", 0.0))
        false_start = bool(segment.get("false_start"))
        if false_start:
            reason, priority = "retake", 1.10
        elif repeat_score >= 0.70:
            reason, priority = "repetition", 0.95 + repeat_score * 0.25
        elif filler_ratio >= (0.22 if pace != "gentle" else 0.32):
            reason, priority = "filler", 0.82 + filler_ratio * 0.20
        else:
            # Pure semantic low-value cuts are only advisory and low-priority.
            reason, priority = "low_value", 0.30 + (1.0 - float(segment.get("editorial_score", 0.5))) * 0.35
        candidates.append({
            "start": segment["start"], "end": segment["end"], "reason": reason,
            "priority": priority, "segment_ids": [segment_id],
            "evidence": {
                "source": "transcript", "segment_id": segment_id,
                "repeat_score": round(repeat_score, 3),
                "filler_ratio": round(filler_ratio, 3),
                "false_start": false_start,
            },
        })
    if pace in {"balanced", "dynamic"}:
        for segment in segments:
            words = segment.get("words") or []
            if len(words) < 2:
                continue
            first = words[0]
            fillers = {item.strip().lower() for item in segment.get("fillers", [])}
            if first.get("word", "").strip().lower() in fillers:
                next_start = float(words[1]["start"])
                end = min(next_start - 0.03, float(first["end"]) + 0.10)
                if end - float(first["start"]) >= 0.12:
                    candidates.append({
                        "start": first["start"], "end": end, "reason": "filler", "priority": 0.78,
                        "segment_ids": [segment["id"]],
                        "evidence": {"source": "word_timing", "segment_id": segment["id"], "word": first.get("word")},
                    })
            # A filler inside a sentence is cut only when it stands alone: a
            # measured pause on both sides proves it is not part of a word.
            for index in range(1, len(words) - 1):
                word = words[index]
                if not _is_hesitation(word.get("word")):
                    continue
                previous_end = float(words[index - 1]["end"])
                next_start = float(words[index + 1]["start"])
                word_start, word_end = float(word["start"]), float(word["end"])
                if word_start - previous_end < MID_FILLER_MIN_GAP or next_start - word_end < MID_FILLER_MIN_GAP:
                    continue
                start = max(previous_end + 0.03, word_start - 0.02)
                end = min(next_start - 0.03, word_end + 0.08)
                if end - start >= 0.12:
                    candidates.append({
                        "start": round(start, 3), "end": round(end, 3), "reason": "filler", "priority": 0.74,
                        "segment_ids": [segment["id"]],
                        "evidence": {"source": "word_timing", "segment_id": segment["id"], "word": word.get("word"),
                                     "isolated_by_pause": True},
                    })
    # Backward-compatible helper behavior for older tests/extensions. The v5.1
    # Director itself supplies acoustic cuts from build_audio_actions().
    for silence in legacy_silences:
        start, end = float(silence.get("start", 0)), float(silence.get("end", 0))
        pad = float(PACE_LIMITS.get(pace, PACE_LIMITS["balanced"])["silence_pad"])
        if end - start > pad * 2 + 0.16:
            candidates.append({"start": start + pad, "end": end - pad, "reason": "silence", "priority": 0.9, "segment_ids": [], "evidence": {"source": "legacy_audio"}})
    return candidates


def _bounded_cuts(
    candidates: list[dict[str, Any]],
    duration: float,
    pace: str,
    goal: str,
    target_duration: float,
    manual_cuts: list[dict[str, Any]],
) -> tuple[list[dict[str, float]], dict[str, int]]:
    max_remove_ratio = float(PACE_LIMITS.get(pace, PACE_LIMITS["balanced"])["max_remove"])
    if goal == "short" and duration > target_duration:
        required = 1.0 - target_duration / max(duration, 0.001)
        max_remove_ratio = min(0.985, max(max_remove_ratio, required + 0.005))
    budget = max(0.0, duration * max_remove_ratio)
    selected: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for cut in sorted(candidates, key=lambda item: (float(item.get("priority", 0)), float(item["end"]) - float(item["start"])), reverse=True):
        bounded = {**cut, "start": clamp(float(cut["start"]), 0.0, duration), "end": clamp(float(cut["end"]), 0.0, duration)}
        if bounded["end"] <= bounded["start"]:
            continue
        # The first detected silence is not exempt from the safety budget.
        # Measure the actual union, including merged gaps, rather than counting
        # overlapping candidates twice. Explicit manual cuts remain authoritative.
        proposed = merge_ranges([*selected, bounded], gap=0.12)
        if range_duration(proposed) > budget + 0.001:
            continue
        selected.append(bounded)
        reason = str(cut.get("reason", "other"))
        counts[reason] = counts.get(reason, 0) + 1
    for manual in manual_cuts:
        selected.append({"start": manual.get("start", 0), "end": manual.get("end", 0), "reason": "manual"})
        counts["manual"] = counts.get("manual", 0) + 1
    merged = merge_ranges(selected, gap=0.12)
    return merged, counts


def _short_cleanup_cuts_with_floor(
    story_cuts: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
    manual_cuts: list[dict[str, Any]],
    duration: float,
    target_duration: float,
    *, preserve_fragments: bool = False, duration_bounds: dict[str, Any] | None = None,
) -> tuple[list[dict[str, float]], dict[str, int]]:
    """Apply cleanup inside a selected Short without making it needlessly short.

    Story selection decides *what* belongs in the Short. Audio/retake cleanup then
    improves those passages, but it is not allowed to eat far below the requested
    duration merely because many repetitive/filler candidates exist. Manual cuts
    remain mandatory because they express an explicit user choice.
    """
    target = max(8.0, min(float(duration), float(target_duration)))
    floor_ratio = 0.92 if target <= 90.0 else 0.94 if target <= 210.0 else 0.95
    target_floor = target * floor_ratio
    if duration_bounds and duration_bounds.get("explicit") is True:
        target_floor = float(duration_bounds["minimum_seconds"])
    selected: list[dict[str, Any]] = [*story_cuts]
    counts: dict[str, int] = {}
    for manual in manual_cuts:
        selected.append({
            "start": manual.get("start", 0),
            "end": manual.get("end", 0),
            "reason": "manual",
        })
        counts["manual"] = counts.get("manual", 0) + 1
    gap = 0.0 if preserve_fragments else 0.10
    complement = _exact_story_complement if preserve_fragments else invert_ranges
    merged = merge_ranges(selected, gap=gap)
    output = range_duration(complement(merged, duration))

    ranked = sorted(
        candidates,
        key=lambda item: (
            float(item.get("priority", 0)),
            float(item.get("end", 0)) - float(item.get("start", 0)),
        ),
        reverse=True,
    )
    for cut in ranked:
        candidate = merge_ranges([*merged, cut], gap=gap)
        new_output = range_duration(complement(candidate, duration))
        if new_output >= output - 0.02:
            continue
        # If explicit manual edits already pushed the result below the floor, do
        # not make it shorter still. Otherwise keep enough room for a near-target
        # result and let _enforce_short_target do the final semantic trim.
        if output >= target_floor and new_output < target_floor:
            continue
        if output < target_floor:
            break
        merged = candidate
        output = new_output
        reason = str(cut.get("reason", "other"))
        counts[reason] = counts.get(reason, 0) + 1
    return merged, counts


def _enforce_short_target(
    cuts: list[dict[str, float]],
    segments: list[dict[str, Any]],
    decision: dict[str, Any],
    duration: float,
    target_duration: float,
) -> tuple[list[dict[str, float]], int]:
    """Make the requested Short duration a real upper bound.

    Semantic/audio cuts are tried first. If the draft is still too long, remove the
    least valuable remaining transcript segments at real Whisper boundaries. The
    fallback always samples the whole recording; it never satisfies a target by
    truncating the source at the first N seconds.
    """
    target = max(8.0, min(float(duration), float(target_duration)))
    if decision.get("story_requirements") or decision.get("extractive_requirements"):
        # Required beats cannot be discarded by a later scoring heuristic. The
        # shared fitter and the final guard own their safe duration contract.
        return merge_ranges(cuts, gap=0.0), 0
    merged = merge_ranges(cuts, gap=0.10)
    output = range_duration(invert_ranges(merged, duration))
    if output <= target + 0.05:
        return merged, 0

    protected = {str(decision.get("opening_id") or ""), str(decision.get("closing_id") or "")}
    protected.discard("")
    protected.update(str(item) for item in (decision.get("highlight_ids") or [])[:2])
    keep_ids = {str(item) for item in (decision.get("keep_ids") or [])}

    # Allocate every non-speech gap to its two neighboring transcript segments.
    # If a segment is rejected for the duration budget, removing its half of each
    # adjacent gap prevents the inverted-looking result where CUTROOM cuts the
    # spoken line but keeps a standalone island of dead/game audio around it.
    ordered_segments = sorted(
        (item for item in segments if float(item.get("end", 0.0)) > float(item.get("start", 0.0))),
        key=lambda item: (float(item.get("start", 0.0)), float(item.get("end", 0.0))),
    )
    removal_bounds: dict[str, tuple[float, float]] = {}
    for index, segment in enumerate(ordered_segments):
        start, end = float(segment.get("start", 0.0)), float(segment.get("end", 0.0))
        expanded_start, expanded_end = start, end
        if index > 0:
            previous_end = float(ordered_segments[index - 1].get("end", start))
            if previous_end < start:
                expanded_start = (previous_end + start) / 2.0
        else:
            expanded_start = 0.0
        if index + 1 < len(ordered_segments):
            next_start = float(ordered_segments[index + 1].get("start", end))
            if next_start > end:
                expanded_end = (end + next_start) / 2.0
        else:
            expanded_end = duration
        removal_bounds[str(segment.get("id") or index)] = (
            max(0.0, expanded_start),
            min(float(duration), expanded_end),
        )

    def already_removed(segment: dict[str, Any]) -> bool:
        start, end = float(segment.get("start", 0)), float(segment.get("end", 0))
        if end <= start:
            return True
        covered = sum(max(0.0, min(end, float(cut["end"])) - max(start, float(cut["start"]))) for cut in merged)
        return covered >= (end - start) * 0.80

    candidates: list[tuple[float, dict[str, Any]]] = []
    for segment in segments:
        if already_removed(segment):
            continue
        score = float(segment.get("editorial_score", 0.5))
        filler = float(segment.get("filler_ratio", 0.0))
        repeat = float(segment.get("repeat_score", 0.0))
        removal_value = (1.0 - score) + filler * 0.45 + repeat * 0.35
        if segment.get("id") not in keep_ids:
            removal_value += 0.35
        if segment.get("false_start"):
            removal_value += 0.45
        if str(segment.get("id")) in protected:
            removal_value -= 1.20
        candidates.append((removal_value, segment))

    removed_for_target = 0
    # First pass preserves the hook/top highlights. A second pass may use them only
    # if there is no other way to honor the user's explicit duration request.
    for allow_protected in (False, True):
        for _, segment in sorted(candidates, key=lambda item: item[0], reverse=True):
            if output <= target + 0.05:
                break
            identifier = str(segment.get("id"))
            if not allow_protected and identifier in protected:
                continue
            start, end = removal_bounds.get(
                str(segment.get("id") or ""),
                (float(segment.get("start", 0)), float(segment.get("end", 0))),
            )
            if end - start < 0.10:
                continue
            candidate = merge_ranges([*merged, {"start": start, "end": end}], gap=0.10)
            new_output = range_duration(invert_ranges(candidate, duration))
            if new_output >= output - 0.03:
                continue
            merged = candidate
            output = new_output
            removed_for_target += 1
        if output <= target + 0.05:
            break

    # Never satisfy a Short target by truncating the tail. If transcript-level
    # pruning still leaves too much material, keep distributed windows from the
    # whole recording so the result remains a trailer/summary rather than the first
    # N seconds of the upload.
    if output > target + 0.05:
        distributed_keep = _fallback_short_story_ranges(duration, target, [])
        distributed_cuts = invert_ranges(distributed_keep, duration)
        merged = merge_ranges([*merged, *distributed_cuts], gap=0.10)
        removed_for_target += len(distributed_cuts)
        output = range_duration(invert_ranges(merged, duration))
        # The distributed windows are close to target but may retain tiny gaps.
        if output > target + 0.05:
            keep = invert_ranges(merged, duration)
            # Drop the shortest/least useful complete keep windows first; do not
            # crop the final passage merely because it happens to be last.
            for item in sorted(keep, key=lambda value: float(value["end"]) - float(value["start"])):
                if output <= target + 0.05:
                    break
                merged = merge_ranges([*merged, item], gap=0.10)
                output = range_duration(invert_ranges(merged, duration))
                removed_for_target += 1
    return merged, removed_for_target


def _short_segment_value(segment: dict[str, Any], decision: dict[str, Any]) -> float:
    identifier = str(segment.get("id") or "")
    score = float(segment.get("editorial_score", 0.5))
    score -= float(segment.get("filler_ratio", 0.0)) * 0.45
    score -= float(segment.get("repeat_score", 0.0)) * 0.38
    if segment.get("false_start"):
        score -= 0.55
    if identifier == str(decision.get("opening_id") or ""):
        score += 1.10
    if identifier == str(decision.get("closing_id") or ""):
        score += 0.48
    if identifier in {str(item) for item in decision.get("highlight_ids", [])}:
        score += 0.82
    if identifier in {str(item) for item in decision.get("keep_ids", [])}:
        score += 0.25
    # Gameplay vision evidence, present only when that pass ran: visible action
    # earns a place; menus, maps and loading screens are dead time.
    score += _finite_number(segment.get("visual_action")) * 0.45
    score -= _finite_number(segment.get("visual_dead")) * 0.55
    return score


SELECTION_STRATEGY_VERSION = "approved-speech-pause-fit-v8"


def _selection_unit(selection_seed: Any, *parts: Any) -> float:
    """Return a stable pseudo-random unit value without global RNG state.

    Selection should vary only when the user explicitly asks for another cut.
    Hash-based tie breaking makes a saved Draft reproducible across reloads and
    platforms while still allowing a new variant to choose different near-ties.
    """

    digest = stable_fingerprint(
        "director-selection-choice",
        {"seed": selection_seed if selection_seed is not None else "base", "parts": parts},
    )
    return int(digest[:13], 16) / float(0xFFFFFFFFFFFFF)


def _highlight_clip_count(target: float) -> int:
    preferred = 6 if target <= 75.0 else 9 if target <= 210.0 else 12
    # Very short targets still need complete, watchable moments rather than six
    # one-second flashes.
    return max(1, min(preferred, int(max(1.0, target) // 4.0)))


def _varied_highlight_lengths(
    centers: list[float],
    target: float,
    selection_seed: Any,
) -> list[float]:
    """Allocate the target across clips with bounded, deterministic cadence."""

    if not centers:
        return []
    if len(centers) == 1:
        return [target]
    # A 0.65..1.35 weight range is noticeable enough to avoid a robotic cadence,
    # yet bounded enough that every selected event still has useful screen time.
    weights = [
        0.65 + 0.70 * _selection_unit(selection_seed, "length", round(center, 3), index)
        for index, center in enumerate(centers)
    ]
    scale = target / max(0.001, sum(weights))
    lengths = [max(3.0, weight * scale) for weight in weights]
    # The minimum can add a small amount on very short targets. Renormalize, then
    # put floating-point residue on the final clip so the contract stays exact.
    normalizer = target / max(0.001, sum(lengths))
    lengths = [max(0.25, length * normalizer) for length in lengths]
    lengths[-1] += target - sum(lengths)
    return lengths


def _fallback_short_story_ranges(
    duration: float,
    target_duration: float,
    scene_points: list[float] | None = None,
    *,
    selection_seed: Any = None,
) -> list[dict[str, float]]:
    """Spread a no-transcript Short across the whole source instead of truncating the head."""
    target = min(float(duration), max(8.0, float(target_duration)))
    if duration <= target + 0.05:
        return [{"start": 0.0, "end": round(duration, 3)}]
    preferred_count = 4 if target <= 75 else 7 if target <= 210 else 10
    clip_count = max(1, min(preferred_count, int(max(1.0, target) // 4.0)))
    raw_budget = min(duration, target * (1.12 if target <= 90 else 1.07))
    scenes = sorted(float(point) for point in (scene_points or []) if 0 < float(point) < duration)
    centers: list[float] = []
    for index in range(clip_count):
        bucket_start = duration * index / clip_count
        bucket_end = duration * (index + 1) / clip_count
        # Move within the middle half of the bucket. This preserves whole-source
        # coverage while producing a genuinely different fallback variant.
        position = 0.25 + 0.50 * _selection_unit(selection_seed, "fallback-center", index)
        center = bucket_start + (bucket_end - bucket_start) * position
        if scenes:
            nearby = min(scenes, key=lambda point: abs(point - center))
            if abs(nearby - center) <= duration / (clip_count * 2.0):
                center = nearby
        centers.append(center)
    lengths = _varied_highlight_lengths(centers, raw_budget, selection_seed)
    ranges: list[dict[str, float]] = []
    for center, clip_length in zip(centers, lengths):
        start = max(0.0, min(duration - clip_length, center - clip_length / 2))
        end = min(duration, start + clip_length)
        ranges.append({"start": round(start, 3), "end": round(end, 3)})
    return merge_ranges(ranges, gap=0.40)


class _HighlightPool:
    """Spread equally credible moments using only footage accepted into the cut."""

    def __init__(self, candidates: list[dict[str, float]], selection_seed: Any, *, spread_budget: float):
        ranked = sorted(candidates, key=lambda row: (
            -row["score"],
            -_selection_unit(selection_seed, "highlight", row["start"], row["end"]) if selection_seed is not None else 0,
            row["start"],
        ))
        # A seeded first pick near the middle can leave one end unrepresented
        # when only two clips fit. Among exact ties, start with a moment that
        # can pair with the opposite end of the evidence, in seeded order.
        if spread_budget and len(ranked) > 2:
            tied = [row for row in ranked if row["score"] == ranked[0]["score"]]
            left = min(tied, key=lambda row: row["end"])
            right = max(tied, key=lambda row: row["start"])
            minimum_gap = (right["start"] - left["end"]) * 2 / 3
            for index, row in enumerate(tied):
                before, after = row["start"] - left["end"], right["start"] - row["end"]
                if minimum_gap <= 0 or max(before, after) < minimum_gap:
                    continue
                other = left if before > after else right
                if row["end"] - row["start"] + other["end"] - other["start"] <= spread_budget + 0.05:
                    ranked.insert(0, ranked.pop(index))
                    break
        self._pending = [(row, math.inf) for row in ranked]

    def __iter__(self) -> Iterator[dict[str, float]]:
        while self._pending:
            # Start with the strongest event. Distance can only promote a moment
            # within 5% of the best remaining evidence, regardless of source length.
            floor = self._pending[0][0]["score"] * 0.95
            index = 0
            for i, (row, gap) in enumerate(self._pending):
                if row["score"] < floor:
                    break
                if gap > self._pending[index][1]:
                    index = i
            yield self._pending.pop(index)[0]

    def keep(self, start: float, end: float) -> None:
        # Update each nearest gap once per accepted clip. Rejected candidates
        # must not push their usable neighbours down the list.
        self._pending = [
            (row, min(gap, max(0.0, row["start"] - end, start - row["end"])))
            for row, gap in self._pending
        ]


def _select_audio_highlight_ranges(
    profile: dict[str, Any],
    duration: float,
    target_duration: float,
    scene_points: list[float] | None = None,
    *,
    selection_seed: Any = None,
    pace: str = "balanced",
    selection_policy: dict[str, Any] | None = None,
    visual: VisualTimeline | None = None,
) -> list[dict[str, float]]:
    """Build a real non-verbal highlight reel from measured audio activity.

    Stream recordings do not always contain commentary. In that case Whisper is
    correct to return no speech, but a Highlights edit can still use real evidence:
    sustained RMS energy, short peaks and timeline diversity. This deliberately
    avoids claiming that Story AI understood words that were never present.
    When the gameplay vision pass ran, what is on screen is blended in: visible
    action raises a moment, and menus or loading screens are pushed down.
    """
    target = min(float(duration), max(8.0, float(target_duration)))
    target_mode = (selection_policy or {}).get("duration_mode") == "target"
    if duration <= target + 0.05 and not target_mode:
        return [{"start": 0.0, "end": round(duration, 3)}]
    waveform = [
        item for item in (profile.get("waveform") or [])
        if isinstance(item, dict) and float(item.get("end", 0.0)) > float(item.get("start", 0.0))
    ]
    waveform.sort(key=lambda item: (float(item.get("start", 0.0)), float(item.get("end", 0.0))))
    if not waveform and target_mode:
        return []  # No measured evidence: never substitute arbitrary source windows.
    if not waveform:
        return _fallback_short_story_ranges(
            duration, target, scene_points, selection_seed=selection_seed,
        )

    rms_values = sorted(float(item.get("rms_dbfs", -120.0)) for item in waveform)
    peak_values = sorted(float(item.get("peak_dbfs", -120.0)) for item in waveform)

    def percentile(values: list[float], ratio: float) -> float:
        index = min(len(values) - 1, max(0, int(round((len(values) - 1) * ratio))))
        return values[index]

    rms_floor, rms_high = percentile(rms_values, 0.25), percentile(rms_values, 0.90)
    peak_floor, peak_high = percentile(peak_values, 0.25), percentile(peak_values, 0.92)
    rms_span, peak_span = max(6.0, rms_high - rms_floor), max(6.0, peak_high - peak_floor)

    visual_energy: dict[int, tuple[float, float]] = {}
    if visual:
        for item in waveform:
            evidence = visual.evidence(float(item["start"]), float(item["end"]))
            if evidence:
                visual_energy[id(item)] = (float(evidence["action"]), float(evidence["dead"]))

    def frame_energy(item: dict[str, Any]) -> float:
        rms = clamp((float(item.get("rms_dbfs", -120.0)) - rms_floor) / rms_span, 0.0, 1.35)
        peak = clamp((float(item.get("peak_dbfs", -120.0)) - peak_floor) / peak_span, 0.0, 1.35)
        energy = rms * 0.72 + peak * 0.28
        seen = visual_energy.get(id(item))
        if seen is None:
            return energy
        action, dead = seen
        return (energy * 0.55 + action * 1.35 * 0.45) * (1.0 - 0.75 * dead)

    style_limit = (selection_policy or {}).get("max_moments")
    if style_limit or target_mode or (selection_policy or {}).get("preferred_max_moments"):
        before = max(0.0, _finite_number(selection_policy.get("pre_roll_seconds")))
        after = max(0.0, _finite_number(selection_policy.get("post_roll_seconds")))
        threshold = max(0.35, max(frame_energy(row) for row in waveform) * 0.55)
        active = [row for row in waveform if frame_energy(row) >= threshold]
        events = merge_ranges(active, gap=min(2.0, before))
        event_candidates: list[dict[str, float]] = []
        for event in events:
            frames = [row for row in active if row["start"] < event["end"] and row["end"] > event["start"]]
            start, end = max(0.0, event["start"] - before), min(duration, event["end"] + after)
            if end - start > target:
                # Long sustained activity can exceed the user's duration. This
                # is a measured activity window, not a detected complete fight.
                peak = max(frames, key=frame_energy)
                center = (peak["start"] + peak["end"]) / 2.0
                start = max(start, min(end - target, center - target / 2.0))
                end = start + target
            energies = [frame_energy(row) for row in frames]
            score = max(energies) * 0.4 + sum(energies) / len(energies) * 0.6
            # A three-second transient must not outrank a sustained engagement
            # merely by being louder. Reward measured active time, never quiet
            # padding; keep the explicit moment-count/chronology constraints.
            if (selection_policy or {}).get("protect_action_span"):
                active_seconds = sum(max(0.0, min(end, row["end"]) - max(start, row["start"])) for row in frames)
                score *= 0.35 + 0.65 * min(1.0, active_seconds / target)
            peak = max(frames, key=frame_energy)
            event_candidates.append({"start": start, "end": end, "score": score,
                                     "active_start": event["start"], "active_end": event["end"],
                                     "center": (peak["start"] + peak["end"]) / 2})
        event_keep: list[dict[str, float]] = []
        deferred: list[dict[str, float]] = []
        pool = _HighlightPool(event_candidates, selection_seed,
                              spread_budget=0 if not target_mode and style_limit == 1 else target)
        for event in pool:
            candidate = merge_ranges([*event_keep, event], gap=0.0)
            seconds = range_duration(candidate)
            if seconds > target + 0.05:
                deferred.append(event)
                continue
            event_keep = candidate
            pool.keep(event["start"], event["end"])
            if seconds >= target:
                break
            if not target_mode and style_limit and len(event_keep) >= max(1, int(style_limit)):
                break
        if target_mode:
            # Fit a remaining audio-backed window only within an unused event.
            # Unlike speech passages, these are measured activity windows, not
            # assertions that a whole fight/story has been identified.
            for event in deferred:
                remaining = target - range_duration(event_keep)
                if remaining < 8.0:
                    break
                for free in invert_ranges(event_keep, duration):
                    left, right = max(free["start"], event["start"]), min(free["end"], event["end"])
                    if right - left < remaining or right <= event["active_start"] or left >= event["active_end"]:
                        continue
                    start = max(left, min(right - remaining, event["center"] - remaining / 2))
                    end = start + remaining
                    if end <= event["active_start"] or start >= event["active_end"]:
                        continue
                    event_keep = merge_ranges([*event_keep, {"start": start, "end": end}], gap=0.0)
                    break
            return event_keep
        if event_keep:
            return event_keep
        if (selection_policy or {}).get("preferred_max_moments"):
            return []  # No measured event authorizes filler merely to satisfy a preset.

    clip_count = _highlight_clip_count(target)
    if pace == "dynamic":
        clip_count = min(max(1, int(target // 4.0)), clip_count + 2)
    elif pace == "gentle":
        clip_count = max(1, clip_count - 2)
    if style_limit:
        # Without reliable speech these are audio-backed windows, not identified
        # fights or punchlines. Still honor a style's preference for continuity.
        clip_count = min(clip_count, max(1, int(style_limit)))
    clip_length = target / clip_count
    scored: list[dict[str, float]] = []
    # The waveform is already capped at 900 bins. Scanning all of it avoids the
    # rigid every-Nth-bin lattice that used to create repeated 17.2-second gaps on
    # long recordings.
    for item in waveform:
        center = (float(item["start"]) + float(item["end"])) / 2.0
        left, right = center - clip_length / 2.0, center + clip_length / 2.0
        nearby_frames = [
            frame for frame in waveform
            if float(frame["end"]) > left and float(frame["start"]) < right
        ]
        if not nearby_frames:
            continue
        nearby = [frame_energy(frame) for frame in nearby_frames]
        strongest = sorted(nearby, reverse=True)[:max(1, len(nearby) // 3)]
        sustained = sum(strongest) / len(strongest)
        score = sustained * 0.78 + max(nearby) * 0.22
        strongest_frame = max(nearby_frames, key=frame_energy)
        evidence_center = (float(strongest_frame["start"]) + float(strongest_frame["end"])) / 2.0
        scored.append({"center": evidence_center, "score": score})

    if not scored:
        return _fallback_short_story_ranges(
            duration, target, scene_points, selection_seed=selection_seed,
        )

    score_values = sorted(float(item["score"]) for item in scored)
    best_score = score_values[-1]
    # Diversity is allowed only among credible events. It may not promote a quiet
    # baseline merely to fill an empty part of the timeline.
    quality_floor = max(percentile(score_values, 0.55), best_score - 0.38)
    quality_pool = [item for item in scored if float(item["score"]) >= quality_floor]
    if len(quality_pool) < clip_count:
        quality_floor = max(percentile(score_values, 0.40), best_score - 0.55)
        quality_pool = [item for item in scored if float(item["score"]) >= quality_floor]

    selected: list[dict[str, float]] = []
    represented_buckets: set[int] = set()
    bucket_counts: dict[int, int] = {}
    hard_gap = max(clip_length * 1.25, min(60.0, duration / max(1.0, clip_count * 14.0)))
    preferred_gap = max(clip_length * 2.2, min(120.0, duration / max(1.0, clip_count * 8.0)))
    available_buckets = {
        min(clip_count - 1, int(float(item["center"]) / max(duration, 0.001) * clip_count))
        for item in quality_pool
    }
    coverage_goal = min(len(available_buckets), clip_count, max(1, math.ceil(clip_count * 0.70)))
    bucket_cap = 2 if len(available_buckets) >= max(2, math.ceil(clip_count * 0.55)) else clip_count
    remaining = list(quality_pool)
    while remaining and len(selected) < clip_count:
        coverage_pass = len(represented_buckets) < coverage_goal
        eligible: list[tuple[float, dict[str, float], int]] = []
        for candidate in remaining:
            center = max(clip_length / 2.0, min(duration - clip_length / 2.0, float(candidate["center"])))
            if any(abs(center - float(row["center"])) < hard_gap for row in selected):
                continue
            bucket = min(clip_count - 1, int(center / max(duration, 0.001) * clip_count))
            if bucket_counts.get(bucket, 0) >= bucket_cap:
                continue
            if coverage_pass and bucket in represented_buckets:
                continue
            nearest = (
                min(abs(center - float(row["center"])) for row in selected)
                if selected else preferred_gap
            )
            new_bucket_bonus = 0.26 if bucket not in represented_buckets else 0.0
            distance_bonus = 0.12 * clamp(nearest / max(preferred_gap, 0.001), 0.0, 1.0)
            proximity_penalty = (
                0.46 * (1.0 - nearest / preferred_gap)
                if selected and nearest < preferred_gap else 0.0
            )
            repeat_penalty = 0.30 * bucket_counts.get(bucket, 0)
            # Seeded jitter is deliberately small: it resolves near-ties but never
            # outweighs the evidence-based quality floor.
            tie_break = (_selection_unit(selection_seed, "candidate", round(center, 3)) - 0.5) * 0.10
            dynamic_score = (
                float(candidate["score"])
                + new_bucket_bonus
                + distance_bonus
                - proximity_penalty
                - repeat_penalty
                + tie_break
            )
            eligible.append((dynamic_score, {**candidate, "center": center}, bucket))
        if not eligible:
            # If a strict first coverage pass is impossible because adjacent
            # buckets share one event, keep the quality floor and relax only the
            # one-per-bucket rule.
            if coverage_pass:
                coverage_goal = len(represented_buckets)
                continue
            break
        _, chosen, bucket = max(eligible, key=lambda row: row[0])
        selected.append(chosen)
        represented_buckets.add(bucket)
        bucket_counts[bucket] = bucket_counts.get(bucket, 0) + 1
        remaining = [
            item for item in remaining
            if abs(float(item["center"]) - float(chosen["center"])) >= hard_gap
        ]

    if not selected:
        return _fallback_short_story_ranges(
            duration, target, scene_points, selection_seed=selection_seed,
        )

    selected.sort(key=lambda item: float(item["center"]))
    centers = [float(item["center"]) for item in selected]
    # Sparse events must not expand into a target-length stretch of mostly quiet
    # footage. Give each event a bounded amount of context and its own timeline
    # cell, so adjacent expanded clips cannot overlap and silently lose duration.
    cells = [
        (
            0.0 if index == 0 else (centers[index - 1] + center) / 2.0 + 0.18,
            duration if index == len(centers) - 1 else (center + centers[index + 1]) / 2.0 - 0.18,
        )
        for index, center in enumerate(centers)
    ]
    capacities = [min(right - left, clip_length * 1.5) for left, right in cells]
    budget = min(target, sum(capacities))
    lengths = [
        min(length, capacity)
        for length, capacity in zip(_varied_highlight_lengths(centers, budget, selection_seed), capacities)
    ]
    # Redistribute only into other evidence-backed windows with room remaining.
    for _ in centers:
        remaining_budget = budget - sum(lengths)
        available = [index for index, length in enumerate(lengths) if capacities[index] - length > 0.00001]
        if remaining_budget <= 0.00001 or not available:
            break
        share = remaining_budget / len(available)
        for index in available:
            lengths[index] += min(share, capacities[index] - lengths[index])
    ranges: list[dict[str, float]] = []
    for center, length, (left, right) in zip(centers, lengths, cells):
        start = max(left, min(right - length, center - length / 2.0))
        end = min(right, start + length)
        ranges.append({"start": round(start, 3), "end": round(end, 3)})
    ranges = merge_ranges(ranges, gap=0.35)
    return ranges or _fallback_short_story_ranges(
        duration, target, scene_points, selection_seed=selection_seed,
    )


# On a game recording most speech is usually the game's own characters: cutscenes,
# mission radio and companions. Building a Short "story" from it retells the
# game's plot instead of showing what happened. These styles explicitly ask for
# a narrative recap, so they keep the Story planner.
GAMEPLAY_STORY_STYLES = frozenset({"stream_story", "chill_story"})
# Length of one moment's core (before pre/post roll), per pace.
GAMEPLAY_MOMENT_SECONDS = {
    "dynamic": (6.0, 22.0),
    "balanced": (8.0, 30.0),
    "gentle": (12.0, 45.0),
}
# How much each screen type can contribute. Cutscenes are loud but are not the
# player's moment; menus, maps and loading screens are dead time.
GAMEPLAY_SCREEN_FACTOR = {
    "gameplay": 1.0,
    "webcam_only": 0.60,
    "other": 0.70,
    "cutscene": 0.30,
    "menu_or_map": 0.10,
    "loading_or_black": 0.10,
}


def _gameplay_moments_route(
    brief: dict[str, Any],
    goal: str,
    visual_moments: dict[str, Any] | None,
    nonverbal: bool,
) -> dict[str, Any] | None:
    """Return the gameplay profile when this Short should be built from moments."""
    if goal != "short" or nonverbal or not visual_moments:
        return None
    if str(brief.get("edit_style") or "smart") in GAMEPLAY_STORY_STYLES:
        return None
    profile = gameplay_profile(visual_moments)
    return profile if profile["is_gameplay"] else None


def _snap_moment_to_speech(start: float, end: float, segments: list[dict[str, Any]], duration: float,
                           reach: float = 2.5, *, speech: SpeechWindows | None = None,
                           peak: float | None = None) -> tuple[float, float] | None:
    """A game moment may use nearby setup and reaction time before budgeting."""
    bounds = speech or SpeechWindows(speech_lines(segments))
    return bounds.fit(start, end, duration, duration, reach=reach, anchor=peak)


def _select_gameplay_moments(
    profile: dict[str, Any],
    duration: float,
    target_duration: float,
    visual: VisualTimeline,
    segments: list[dict[str, Any]] | None = None,
    *,
    pace: str = "balanced",
    selection_policy: dict[str, Any] | None = None,
    selection_seed: Any = None,
) -> list[dict[str, float]]:
    """Pick the strongest gameplay moments: visible action plus excitement in the sound.

    Every waveform bin gets a value from its loudness relative to the whole
    recording and from the nearest analyzed vision window. Visible action counts
    most; cutscenes, menus and loading screens are pushed down whatever their
    volume. Peaks grow into moments while the activity lasts, get a little
    context before and after, and are snapped to whole spoken lines. The best
    moments fill the target in chronological order; weak filler is not added.
    """
    policy = selection_policy or {}
    target = min(float(duration), max(8.0, float(target_duration)))
    if duration <= target + 0.05:
        return [{"start": 0.0, "end": round(duration, 3)}]
    waveform = sorted(
        (item for item in (profile.get("waveform") or [])
         if isinstance(item, dict) and _finite_number(item.get("end")) > _finite_number(item.get("start"))),
        key=lambda item: _finite_number(item.get("start")),
    )
    if not waveform or not visual:
        return []
    rms_values = sorted(_finite_number(item.get("rms_dbfs"), -120.0) for item in waveform)
    peak_values = sorted(_finite_number(item.get("peak_dbfs"), -120.0) for item in waveform)

    def percentile(values: list[float], ratio: float) -> float:
        return values[min(len(values) - 1, max(0, int(round((len(values) - 1) * ratio))))]

    rms_floor, rms_high = percentile(rms_values, 0.25), percentile(rms_values, 0.90)
    peak_floor, peak_high = percentile(peak_values, 0.25), percentile(peak_values, 0.92)
    rms_span, peak_span = max(6.0, rms_high - rms_floor), max(6.0, peak_high - peak_floor)
    first = visual.windows[0]
    reach = max(4.0, _finite_number(first.get("end")) - _finite_number(first.get("start")))

    values: list[float] = []
    playable: list[bool] = []
    for item in waveform:
        rms = clamp((_finite_number(item.get("rms_dbfs"), -120.0) - rms_floor) / rms_span, 0.0, 1.35)
        peak = clamp((_finite_number(item.get("peak_dbfs"), -120.0) - peak_floor) / peak_span, 0.0, 1.35)
        sound = rms * 0.72 + peak * 0.28
        center = (_finite_number(item.get("start")) + _finite_number(item.get("end"))) / 2.0
        seen = visual.nearest(center, reach)
        if seen is None:
            # Not observed: the sound alone cannot prove gameplay action.
            values.append(sound * 0.45)
            playable.append(False)
            continue
        window, covered = seen
        screen = str(window.get("screen") or "other")
        playable.append(screen == "gameplay")
        action = _finite_number(window.get("score")) * (1.0 if covered else 0.7)
        values.append((sound * 0.40 + action * 0.80) * GAMEPLAY_SCREEN_FACTOR.get(screen, 0.70))
    last = len(values) - 1
    smoothed = [
        values[index] * 0.5 + values[max(0, index - 1)] * 0.25 + values[min(last, index + 1)] * 0.25
        for index in range(len(values))
    ]
    best = max(smoothed)
    if best <= 0.05:
        return []

    shortest, longest = GAMEPLAY_MOMENT_SECONDS.get(pace, GAMEPLAY_MOMENT_SECONDS["balanced"])
    typical = (shortest + longest) / 2.0
    style_limit = int(_finite_number(policy.get("max_moments")))
    if style_limit == 1 or policy.get("preferred_max_moments") == 1:
        # One complete engagement or reaction may fill the whole Short.
        longest = max(longest, target)
    before = max(0.0, _finite_number(policy.get("pre_roll_seconds"), 2.0))
    after = max(0.0, _finite_number(policy.get("post_roll_seconds"), 2.0))
    target_mode = policy.get("duration_mode") == "target"

    def span(left: int, right: int) -> float:
        return _finite_number(waveform[right].get("end")) - _finite_number(waveform[left].get("start"))

    used = [False] * len(waveform)
    moments: list[dict[str, float]] = []
    speech = SpeechWindows(speech_lines(segments or []))
    for index in sorted(range(len(smoothed)), key=lambda value: (-smoothed[value], value)):
        if smoothed[index] < best * (0.25 if target_mode else 0.45):
            break
        if used[index]:
            continue
        left = right = index
        edge = smoothed[index] * 0.55
        while True:
            grow_left = left > 0 and not used[left - 1] and smoothed[left - 1] >= edge and span(left - 1, right) <= longest
            grow_right = (right < last and not used[right + 1] and smoothed[right + 1] >= edge
                          and span(left, right + 1) <= longest)
            if not grow_left and not grow_right:
                break
            # Keep the peak near the middle: grow toward the stronger neighbour.
            if grow_left and (not grow_right or smoothed[left - 1] >= smoothed[right + 1]):
                left -= 1
            else:
                right += 1
        for position in range(max(0, left - 1), min(len(used), right + 2)):
            used[position] = True
        start = _finite_number(waveform[left].get("start"))
        end = _finite_number(waveform[right].get("end"))
        if end - start < shortest:
            missing = shortest - (end - start)
            start, end = max(0.0, start - missing / 2.0), min(duration, end + missing / 2.0)
        core = values[left:right + 1]
        if sum(playable[left:right + 1]) < len(core) * 0.5:
            # Mostly cutscene, menu or unobserved footage: not a gameplay moment.
            continue
        score = (sum(core) / len(core)) * 0.6 + smoothed[index] * 0.4
        peak_time = (_finite_number(waveform[index].get("start")) + _finite_number(waveform[index].get("end"))) / 2.0
        snapped = _snap_moment_to_speech(max(0.0, start - before), min(duration, end + after),
                                          segments or [], duration, speech=speech, peak=peak_time)
        if snapped and snapped[1] - snapped[0] >= 2.0:
            start, end = snapped
            moments.append({"start": start, "end": end, "score": score, "peak": peak_time})
    if not moments:
        return []

    natural = max(1, int(round(target / (typical + before + after))))
    if style_limit and target <= 75.0:
        cap = style_limit
    else:
        cap = max(style_limit, natural)
    floor = max(moment["score"] for moment in moments) * (0.25 if target_mode else 0.35)
    qualified = [moment for moment in moments if moment["score"] >= floor]
    chosen: list[dict[str, float]] = []
    total = 0.0
    pool = _HighlightPool(qualified, selection_seed, spread_budget=target if cap > 1 else 0)
    for moment in pool:
        if len(chosen) >= cap:
            break
        remaining = target - total
        if remaining < min(shortest, target) * 0.75:
            break
        start, end = moment["start"], moment["end"]
        if end - start > remaining:
            # Keep the peak: centre the shortened moment on it.
            start = max(start, min(end - remaining, moment["peak"] - remaining / 2.0))
            fitted = speech.fit(start, start + remaining, duration, remaining, anchor=moment["peak"])
            if not fitted or fitted[1] - fitted[0] < min(shortest, remaining) * 0.75:
                continue
            start, end = fitted
        if any(start < row["end"] + 1.0 and end > row["start"] - 1.0 for row in chosen):
            continue
        chosen.append({"start": round(start, 3), "end": round(end, 3)})
        pool.keep(start, end)
        total += end - start
    return merge_ranges(sorted(chosen, key=lambda row: row["start"]), gap=0.5)


def _gameplay_moment_review(ranges: list[dict[str, float]], visual: VisualTimeline) -> list[dict[str, Any]]:
    """Each kept gameplay moment with its evidence, so the user can correct it.

    A moment is uncertain when no analyzed window covers it, its dominant screen
    is not gameplay, or its action evidence is weak.
    """
    review = []
    for keep in ranges:
        evidence = visual.evidence(keep["start"], keep["end"])
        action = float((evidence or {}).get("action") or 0.0)
        screen = (evidence or {}).get("screen")
        review.append({
            "start": round(float(keep["start"]), 3), "end": round(float(keep["end"]), 3),
            "screen": screen, "action": round(action, 3), "event": (evidence or {}).get("event") or "",
            "uncertain": evidence is None or screen != "gameplay" or action < 0.25,
        })
    return review


def _gameplay_moment_notes(ranges: list[dict[str, float]], visual: VisualTimeline) -> list[str]:
    """The strongest on-screen event inside each kept moment, for the draft summary."""
    notes: list[str] = []
    for keep in ranges:
        rows = [row for row in visual.windows
                if row.get("screen") == "gameplay" and min(keep["end"], row["end"]) - max(keep["start"], row["start"]) > 0.5]
        if rows:
            event = str(max(rows, key=lambda row: row["score"]).get("event") or "").strip().rstrip(".")
            if event and event not in notes:
                notes.append(event)
    return notes


def _gameplay_summary(count: int, notes: list[str], language: str | None, *, cutscenes: bool = True) -> str:
    """Say how a gameplay Short was built, so the choice is not a mystery."""
    if language == "he":
        left_out = ("קטעי וידאו של המשחק, תפריטים ומסכי טעינה הושמטו, ודיאלוג של דמויות המשחק לא שימש כסיפור של הסרטון."
                    if cutscenes else "תפריטים ומסכי טעינה הושמטו.")
        return f"נבחרו {count} רגעי משחק לפי האקשן על המסך והסאונד. {left_out}"
    moments = "moment" if count == 1 else "moments"
    shown = f": {'; '.join(notes[:4])}" if notes else ""
    left_out = ("Cutscenes, menus and loading screens were left out, and the game characters' dialogue was not used as the story."
                if cutscenes else "Menus and loading screens were left out.")
    return f"{count} gameplay {moments} chosen by on-screen action and sound{shown}. {left_out}"


def _rejected_story_ranges(decision: dict[str, Any], segments: list[dict[str, Any]],
                           duration: float) -> list[dict[str, float]]:
    rejected_ids = {str(value) for value in decision.get("rejected_segment_ids") or []}
    rows = [*(decision.get("rejected_story_ranges") or []), *[
        {"start": row["start"], "end": row["end"]}
        for row in segments if str(row.get("id")) in rejected_ids
    ]]
    ranges = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        start = max(0.0, _finite_number(row.get("start")))
        end = min(duration, _finite_number(row.get("end")))
        if end > start:
            ranges.append({"start": start, "end": end})
    return merge_ranges(ranges, gap=0.0)


def _exclude_rejected_story_ranges(ranges: list[dict[str, float]], decision: dict[str, Any],
                                  segments: list[dict[str, Any]], duration: float) -> list[dict[str, float]]:
    rejected = _rejected_story_ranges(decision, segments, duration)
    if not rejected:
        return ranges
    # Selection shortcuts and context bridging obey the same explicit exclusions
    # as top-up. User restores are applied separately, after AI selection.
    complement = _exact_story_complement if decision.get("story_requirements") else invert_ranges
    cuts = merge_ranges([*complement(ranges, duration), *rejected], gap=0.0)
    return complement(cuts, duration)


def _compact_story_pauses_to_target(
    ranges: list[dict[str, float]], segments: list[dict[str, Any]],
    duration: float, target: float, *, fps: int | None = None,
) -> list[dict[str, float]] | None:
    """Compatibility wrapper around the shared approved-pause fitter."""
    return compact_story_pauses_to_target(ranges, segments, duration, target, fps=fps)


def _semantic_mapping_is_verified(decision: dict[str, Any]) -> bool:
    """Old keep lists cannot stand in for verified primary/context evidence."""
    if decision.get("editorial_authority") == EXTRACTIVE_ROUGH_CUT_AUTHORITY or decision.get("extractive_requirements"):
        return False
    requirements = decision.get("story_requirements") or {}
    slots = requirements.get("slot_map")
    required = {str(value) for value in requirements.get("required_beat_ids") or []}
    revision = requirements.get("semantic_revision") or {}
    if (requirements.get("semantic_mapping_verified") is not True
            or requirements.get("semantic_review_status") != "model_reviewed" or not required
            or not isinstance(slots, list) or not slots
            or not isinstance(revision, dict) or not isinstance(revision.get("cost"), dict)
            or not isinstance(revision.get("attempts"), int) or isinstance(revision.get("attempts"), bool)
            or revision["attempts"] not in {0, 1} or revision.get("verdict") != "fit"
            or revision.get("policy_version") != POLICY_VERSION
            or revision["cost"].get("policy_version") != POLICY_VERSION):
        return False
    indexes, mapped = set(), set()
    for row in slots:
        if not isinstance(row, dict):
            return False
        index = row.get("slot_index")
        primary = {str(value) for value in row.get("primary_beat_ids") or []}
        context = {str(value) for value in row.get("context_beat_ids") or []}
        if (not isinstance(index, int) or isinstance(index, bool) or index < 0 or index in indexes
                or not primary or not isinstance(row.get("role_evidence"), str) or not row["role_evidence"].strip()
                or not (primary | context) <= required
                or set(str(value) for value in row.get("beat_ids") or []) != primary | context):
            return False
        indexes.add(index)
        mapped.update(primary | context)
    sticky = {str(value) for value in requirements.get("critic_requested_beat_ids") or []}
    return required == mapped | sticky


def _is_experimental_window_result(editorial: Any, engine: str) -> bool:
    """A preview cannot become a decision by adding old draft/approval fields."""
    return (str(engine).startswith("source_window_") or isinstance(editorial, dict) and any(
        key in editorial for key in ("ranked_compositions", "semantic_evaluation", "canonical_ownership",
                                    "canonical_evidence_fingerprint", "source_descriptor")))


def validate_experimental_plan_result(
    context: JobContext, editorial: Any, engine: str, *,
    transcript_segments: list[dict[str, Any]] | None = None,
    settings: Settings | None = None, brief: dict[str, Any] | None = None,
    request: Any = None, read_current: Callable[[], Any] | None = None, fps: int = 30,
) -> None:
    """Director's read-only experimental boundary. ALL previews remain blocked.

    Optional trusted context rederives the automatic composition through the
    actual non-model planner, for mechanical qualification only. There is no
    positive approval receipt in this protocol; flags from a model/dict cannot
    authorize application. Ordinary editing retains its existing validators.
    """
    context.check_cancelled()
    if request is None and not _is_experimental_window_result(editorial, engine):
        return
    diagnostic = {"kind": "experimental_window_boundary", "outcome": "unapproved_experimental_plan",
                  "reason": "experimental_preview_has_no_apply_authority", "applied_to_timeline": False,
                  "completed_edit": False, "mechanical_mapping_validated": False,
                  "semantic_approval": False, "validation_scope": "read_only_no_project_write"}
    if isinstance(editorial, dict):
        evaluation = editorial.get("semantic_evaluation")
        assessments = evaluation.get("assessments") if isinstance(evaluation, dict) else None
        diagnostic["assessment_statuses"] = [
            a.get("status", "malformed") if isinstance(a, dict) else "malformed"
            for a in assessments[:2]] if isinstance(assessments, list) else ["no_valid_semantic_envelope"]
    if request is not None:
        from . import intelligence
        from .window_semantics import WindowSemanticRequest
        from .window_composition import WindowCompositionRequest
        from .edit_windows import EditWindowError
        import json
        composition = request.composition if isinstance(request, WindowSemanticRequest) else request
        if isinstance(composition,WindowCompositionRequest) and composition.search is not None:
            diagnostic.update(reason="resumable_discovery_has_no_director_validation_or_apply_authority",
                              qualification="not_reexecuted_no_search_resume_or_ACK")
            raise StoryBudgetError("Resumable discovery cannot be applied; the existing edit was kept.",diagnostic)
        try:
            if (not isinstance(composition, WindowCompositionRequest) or transcript_segments is None
                    or settings is None or not isinstance(brief, dict) or not callable(read_current)
                    or not isinstance(editorial, dict)):
                raise EditWindowError("Trusted source/request/current-state context is required")
            # Always the automatic non-model path; never repeat semantic calls.
            expected, expected_engine = intelligence.plan_edit(
                transcript_segments, settings, brief, cancel_check=context.check_cancelled,
                source_window_request=composition, source_window_state=read_current)
            if expected_engine != "source_window_composition_preview":
                raise EditWindowError("Unexpected mechanical planner result")
            keys = ("source_fingerprint", "source_descriptor", "project_source_state",
                    "canonical_evidence_fingerprint", "canonical_ownership", "canonical_evidence",
                    "views", "original_request", "instruction_contract", "composition",
                    "ranked_compositions", "candidate_index", "cache_key", "selection", "selected_evidence")
            # JSON preserves bool vs number and survives detached tuple/list serialization.
            def exact(value):
                return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
            if any(key not in editorial or exact(editorial[key]) != exact(expected[key]) for key in keys):
                raise EditWindowError("Experimental result differs from current canonical source/evidence/request/mapping")
            bounds = expected["composition"]["bounds"]
            mapped = []
            for proposal in expected["ranked_compositions"]:
                ranges = [{"start": c["source_start"], "end": c["source_end"]} for c in proposal["clip_map"]]
                seconds = framed_story_duration(ranges, fps)
                if (seconds < bounds["minimum_seconds"] - BUDGET_TOLERANCE_SECONDS - 1e-9
                        or seconds > bounds["maximum_seconds"] + BUDGET_TOLERANCE_SECONDS + 1e-9):
                    raise EditWindowError("Frame-mapped duration violates the authoritative request")
                mapped.append({"candidate_id": proposal["candidate_id"], "clip_map": copy.deepcopy(proposal["clip_map"]),
                               "exact_evidence_ids": list(proposal["candidate_evidence_ids"]),
                               "raw_seconds": proposal["raw_seconds"], "framed_seconds": seconds})
            from .window_evidence import check_source_state
            check_source_state(composition.state, read_current, context.check_cancelled)
            diagnostic.update(mechanical_mapping_validated=bool(mapped), canonical_source_validated=True,
                              canonical_source=composition.source.fingerprint,
                              project_revision=composition.state.revision, mapped_proposals=mapped,
                              qualification="source_geometry_only_not_editorial_approval")
        except (ValueError, TypeError, KeyError) as exc:
            diagnostic.update(outcome="invalid_experimental_plan", reason="invalid_or_stale_experimental_source_mapping",
                              validation_error=str(exc))
    context.check_cancelled()
    raise StoryBudgetError("The experimental plan has no approved editing authority; the existing edit was kept.", diagnostic)


def _exact_story_complement(ranges: list[dict[str, Any]], duration: float) -> list[dict[str, float]]:
    """Complement semantic intervals without discarding brief source words."""
    cursor = 0.0
    result = []
    for row in merge_ranges(ranges, gap=0.0):
        start, end = max(0.0, row["start"]), min(duration, row["end"])
        if start > cursor:
            result.append({"start": cursor, "end": start})
        cursor = max(cursor, end)
    if cursor < duration:
        result.append({"start": cursor, "end": duration})
    return result


def _apply_story_timeline_overrides(cuts: list[dict[str, Any]], manual: dict[str, Any] | None) -> list[dict[str, float]]:
    """Apply the same explicit restores/deletes without generic fragment pruning."""
    manual = manual or {}
    result = merge_ranges(cuts, gap=0.0)
    for keep in merge_ranges(manual.get("keeps") or [], gap=0.0):
        remaining = []
        for row in result:
            if row["end"] <= keep["start"] or row["start"] >= keep["end"]:
                remaining.append(row)
                continue
            if row["start"] < keep["start"]:
                remaining.append({"start": row["start"], "end": keep["start"]})
            if row["end"] > keep["end"]:
                remaining.append({"start": keep["end"], "end": row["end"]})
        result = remaining
    return merge_ranges([*result, *(manual.get("cuts") or [])], gap=0.0)


def _source_story_candidates(
    decision: dict[str, Any], source_segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Rebuild source ownership from approved ranges and canonical ASR only."""
    candidates, seen = [], set()
    for passage in decision.get("story_ranges") or []:
        if not isinstance(passage, dict):
            raise ValueError("A selected story passage is invalid.")
        identifier = str(passage.get("beat_id") or passage.get("id") or "")
        start = _finite_number(passage.get("start"), math.nan)
        end = _finite_number(passage.get("end"), math.nan)
        if not identifier or identifier in seen or not math.isfinite(start) or not math.isfinite(end) or end <= start:
            raise ValueError("Selected story source units must be unique and bounded.")
        rows = []
        for segment in source_segments:
            left, right = float(segment["start"]), float(segment["end"])
            if min(end, right) - max(start, left) <= .001:
                continue
            if left < start - .001 or right > end + .001:
                raise ValueError("A story passage clips a canonical source segment.")
            rows.append(segment)
        rows.sort(key=lambda row: (float(row["start"]), float(row["end"]), str(row["id"])))
        if not rows or abs(float(rows[0]["start"]) - start) > .001 or abs(float(rows[-1]["end"]) - end) > .001:
            raise ValueError("A story passage does not match complete canonical source segments.")
        candidates.append({"id": identifier, "start": start, "end": end,
                           "segment_ids": [str(row["id"]) for row in rows],
                           "text": " ".join(str(row.get("text") or "") for row in rows),
                           **({key:passage[key] for key in ("entry_policy","entry_owner_id")}
                              if passage.get("entry_owner_id") else {})})
        seen.add(identifier)
    return sorted(candidates, key=lambda row: (row["start"], row["end"], row["id"]))


def _verified_source_story_evidence(
    decision: dict[str, Any], source_segments: list[dict[str, Any]], selection_policy: dict[str, Any],
    *, keep_ranges: list[dict[str, float]] | None = None,
) -> dict[str, Any]:
    requirements = decision.get("story_requirements") or {}
    proof = requirements.get("evidence_proof")
    if (requirements.get("evidence_policy_version") != EVIDENCE_POLICY_VERSION
            or not isinstance(proof, dict) or proof.get("policy_version") != EVIDENCE_POLICY_VERSION):
        raise ValueError("The story has no current canonical source-evidence proof.")
    candidates = _source_story_candidates(decision, source_segments)
    derived = validate_story_evidence(
        requirements.get("slot_map"), candidates, source_segments,
        selected_beat_ids=[row["id"] for row in candidates],
        required_roles=required_story_roles_from_policy(selection_policy) or None,
        required_role_orders=required_story_role_orders_from_policy(selection_policy),
        rejected_beat_ids=decision.get("rejected_beat_ids") or [], keep_ranges=keep_ranges,
    )
    if derived != proof or derived["slot_map"] != requirements.get("slot_map"):
        raise ValueError("The story evidence proof does not match its current canonical source and role mapping.")
    return derived


def _cached_source_story_evidence_is_verified(
    decision: dict[str, Any], source_segments: list[dict[str, Any]], selection_policy: dict[str, Any],
) -> bool:
    try:
        _verified_source_story_evidence(decision, source_segments, selection_policy)
        _verified_source_span_constraints(decision, source_segments)
        _verified_continuous_source_playback(decision, source_segments, selection_policy)
    except (ValueError, TypeError, KeyError):
        return False
    return True


def _verified_continuous_source_playback(decision, source_segments, selection_policy):
    """Rebuild optional continuous playback from current canonical ownership."""
    binding = (decision.get("story_requirements") or {}).get("continuous_source_playback")
    if binding is None:
        return None
    if not selection_policy.get("preserve_source_continuity"):
        raise ValueError("Continuous source playback needs an explicit current continuity request.")
    candidates = _source_story_candidates(decision, source_segments)
    actual = continuous_source_playback(candidates, source_segments, [r["id"] for r in candidates])
    if binding != actual:
        raise ValueError("Continuous source playback no longer matches the exact selected source.")
    return actual


def _verified_source_span_constraints(
    decision: dict[str, Any], source_segments: list[dict[str, Any]], *,
    keep_ranges: list[dict[str, float]] | None = None, extractive: bool = False,
) -> dict[str, Any]:
    requirements = decision.get("extractive_requirements" if extractive else "story_requirements") or {}
    if requirements.get("source_span_policy_version") != SOURCE_SPAN_POLICY_VERSION:
        raise ValueError("The selection has no current whole-utterance source constraints.")
    candidates = _source_story_candidates(decision, source_segments)
    rejected = decision.get("rejected_beat_ids") or []
    rejected_candidates = _source_story_candidates({"story_ranges": decision.get("rejected_story_ranges") or []}, source_segments)
    if (not isinstance(rejected, list) or any(not isinstance(value, str) for value in rejected)
            or len(rejected) != len(set(rejected)) or set(rejected) != {row["id"] for row in rejected_candidates}):
        raise ValueError("Rejected source IDs must match their complete canonical source ranges.")
    proof = validate_source_span_constraints(
        requirements.get("source_span_constraints"), [*candidates, *rejected_candidates], source_segments,
        selected_beat_ids=[row["id"] for row in candidates], rejected_beat_ids=rejected, keep_ranges=keep_ranges)
    if (decision.get("summary_source") != SOURCE_SPAN_SUMMARY_SOURCE
            or decision.get("summary") != whole_utterance_story_summary(proof)):
        raise ValueError("The displayed summary must preserve every retained ASR utterance verbatim.")
    return proof


def _selection_duration_bounds(
    policy: dict[str, Any], target: float, duration: float, *, duration_mode: str = "target",
) -> dict[str, Any]:
    """Read caller-owned bounds, never a planner's decision or requirements."""
    bounds = policy.get("duration_bounds")
    if bounds is None:
        return effective_duration_bounds(
            {"target_duration": target, "duration_mode": duration_mode}, duration,
        )
    if (not isinstance(bounds, dict) or type(bounds.get("explicit")) is not bool
            or bounds.get("origin") not in {"explicit_user_range", "explicit_user_exact", "derived_target",
                                          "configured_max", "configured_style"}
            or any(type(bounds.get(key)) not in (int, float)
                   or not math.isfinite(bounds[key]) or bounds[key] < 0
                   for key in ("minimum_seconds", "maximum_seconds"))):
        raise StoryBudgetError("The authoritative duration bounds are invalid; the existing edit was kept.",
                               {"kind": "story_budget", "reason": "invalid_duration_bounds",
                                "outcome": "constraint_conflict", "applied_to_timeline": False})
    return copy.deepcopy(bounds)


def _validate_extractive_selection(
    decision: dict[str, Any], source_segments: list[dict[str, Any]], duration: float, target: float, *,
    selection_policy: dict[str, Any] | None = None, keep_ranges: list[dict[str, float]] | None = None,
    fps: int | None = None,
) -> dict[str, Any]:
    """Validate a labelled rough cut without granting generative story authority."""
    policy = selection_policy or {}
    requirements = decision.get("extractive_requirements") or {}
    duration_mode = policy.get("duration_mode") or requirements.get("duration_mode") or "target"
    bounds = _selection_duration_bounds(policy, target, duration, duration_mode=str(duration_mode))
    target = float(bounds["maximum_seconds"])
    reasons, source_error = [], None
    if (decision.get("editorial_authority") != EXTRACTIVE_ROUGH_CUT_AUTHORITY or decision.get("story_requirements")
            or decision.get("semantic_review_status") != "not_model_reviewed"
            or decision.get("generative_approved") is not False or decision.get("review_required") is not True
            or requirements.get("semantic_review_status") != "not_model_reviewed" or requirements.get("review_required") is not True):
        reasons.append("invalid_extractive_authority")
    approved = decision.get("story_ranges") or []
    fixed = requirements.get("fixed_beat_ids")
    try:
        candidates = _source_story_candidates(decision, source_segments)
        actual_ids = [row["id"] for row in candidates]
        if (not isinstance(fixed, list) or not fixed or any(not isinstance(value, str) for value in fixed)
                or fixed != actual_ids or decision.get("story_beat_ids") != fixed):
            raise ValueError("The rough cut must retain its complete fixed source set in chronology.")
        proof = _verified_source_span_constraints(decision, source_segments, keep_ranges=keep_ranges, extractive=True)
        for key, retained in (("required_context_beat_ids", set(fixed)),
                              ("critic_requested_beat_ids", set(fixed)),
                              ("required_context_segment_ids", set(proof["segment_ids"]))):
            values = requirements.get(key, [])
            if (not isinstance(values, list) or any(not isinstance(value, str) for value in values)
                    or len(values) != len(set(values)) or not set(values) <= retained):
                raise ValueError("The rough cut lost mandatory source context.")
    except (ValueError, TypeError, KeyError) as exc:
        source_error = str(exc)
        reasons.append("invalid_source_span_constraints")
        proof = {}
    cost = story_duration_cost(approved, source_segments, duration, target=target,
                              protect_action_span=bool(policy.get("protect_action_span") or policy.get("preserve_source_continuity")), fps=fps)
    minimum_target = float(bounds["minimum_seconds"])
    if not cost["fits_target"]:
        reasons.append("insufficient_safe_pause_budget")
    if cost["approved_seconds"] + .05 + 1e-9 < minimum_target:
        reasons.append("allowed_source_below_target_minimum")
    if keep_ranges is not None and proof:
        admissible = proof["approved_ranges"]
        if any(sum(max(0.0, min(row["end"], span["end"]) - max(row["start"], span["start"])) for span in admissible)
               < row["end"] - row["start"] - .0011 for row in keep_ranges):
            reasons.append("unapproved_extractive_source_included")
        rejected = decision.get("rejected_story_ranges") or []
        if any(min(row["end"], span["end"]) - max(row["start"], span["start"]) > .001
               for row in keep_ranges for span in rejected):
            reasons.append("rejected_extractive_source_included")
        if policy.get("protect_action_span") and any(
            sum(max(0.0, min(span["end"], row["end"]) - max(span["start"], row["start"])) for row in keep_ranges)
                < span["end"] - span["start"] - .0011 for span in admissible):
            reasons.append("required_action_span_omitted")
        selected = range_duration(keep_ranges)
        if selected > target + BUDGET_TOLERANCE_SECONDS + 1e-9:
            reasons.append("selected_material_over_target")
        if selected + .05 + 1e-9 < minimum_target:
            reasons.append("selected_material_under_target")
        if fps is not None:
            try:
                framed = framed_story_duration(keep_ranges, fps)
                if framed > target + BUDGET_TOLERANCE_SECONDS + 1e-9:
                    reasons.append("frame_grid_over_target")
                if bounds["explicit"] and framed + BUDGET_TOLERANCE_SECONDS + 1e-9 < minimum_target:
                    reasons.append("frame_grid_under_target")
            except ValueError:
                reasons.append("unencodable_frame_fragment")
    diagnostic = {"kind": "story_budget", "scope": "current_fixed_source_selection", "reasons": reasons,
        "editorial_authority": EXTRACTIVE_ROUGH_CUT_AUTHORITY, "semantic_review_status": "not_model_reviewed",
        "cost": cost, "required_policy_minimum_seconds": cost["minimum_safe_seconds"],
        "target_seconds": target, "minimum_target_seconds": round(minimum_target, 3), "duration_bounds": bounds, "fps": fps,
        "current_source_target_interval": _source_selection_target_interval(cost, duration, str(duration_mode)),
        "source_span_error": source_error, "applied_to_timeline": False}
    if reasons:
        budget_only = set(reasons) <= {
            "allowed_source_below_target_minimum", "selected_material_over_target",
            "selected_material_under_target", "frame_grid_over_target", "frame_grid_under_target", "insufficient_safe_pause_budget",
        }
        diagnostic.update(outcome="constraint_conflict" if budget_only else "invalid_model_output",
                          reason="fixed_source_budget_conflict" if budget_only else "invalid_extractive_selection")
        raise StoryBudgetError("An extractive rough cut could not preserve the fixed source safely. "
                               + ", ".join(reasons) + ". No new draft was applied; the existing edit was kept.", diagnostic)
    return diagnostic


def _validate_required_story_selection(
    decision: dict[str, Any], segments: list[dict[str, Any]], duration: float, target: float,
    *, selection_policy: dict[str, Any] | None = None,
    keep_ranges: list[dict[str, float]] | None = None,
    hierarchy: dict[str, Any] | None = None, fps: int | None = None,
    restored_ranges: list[dict[str, Any]] | None = None,
    source_segments: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Fail before saving if any approved story evidence was lost downstream."""
    requirements = decision.get("story_requirements") or {}
    if not requirements:
        return None
    policy = selection_policy or {}
    bounds = _selection_duration_bounds(policy, target, duration, duration_mode=str(policy.get("duration_mode") or "target"))
    target = float(bounds["maximum_seconds"])
    minimum_target = float(bounds["minimum_seconds"])
    canonical_segments = source_segments if source_segments is not None else segments
    approved = decision.get("story_ranges") or []
    required = {str(value) for value in requirements.get("required_beat_ids") or []}
    passages = {str(row.get("beat_id") or row.get("id") or ""): row
                for row in approved if isinstance(row, dict)}
    continuous_error = None
    continuous = None
    try:
        continuous = _verified_continuous_source_playback(decision, canonical_segments, policy)
        if continuous is not None:
            approved = continuous["playback_ranges"]
    except (ValueError, TypeError, KeyError) as exc:
        continuous_error = str(exc)
    cost = story_duration_cost(approved, canonical_segments, duration, target=target,
                               protect_action_span=bool(policy.get("protect_action_span") or policy.get("preserve_source_continuity")), fps=fps)
    missing = required - passages.keys()
    reasons = []
    if continuous_error:
        reasons.append("invalid_continuous_source_playback")
    if not _semantic_mapping_is_verified(decision):
        reasons.append("unverified_semantic_mapping")
    mapped = {str(identifier) for row in requirements.get("slot_map") or [] if isinstance(row, dict)
              for identifier in [*(row.get("primary_beat_ids") or []), *(row.get("context_beat_ids") or [])]}
    sticky = {str(identifier) for identifier in requirements.get("critic_requested_beat_ids") or []}
    if set(passages) != required or required != mapped | sticky:
        reasons.append("inconsistent_story_selection")
    required_roles = required_story_roles_from_policy(policy)
    mapped_roles = {row.get("purpose") for row in requirements.get("slot_map") or []
                    if isinstance(row, dict) and isinstance(row.get("purpose"), str)}
    missing_roles = [purpose for purpose in required_roles if purpose not in mapped_roles]
    if missing_roles:
        # Chapters may contain several narrative roles. Each configured role
        # still needs its own explicit source mapping, even on a short source.
        reasons.append("missing_required_story_roles")
    evidence_error = None
    try:
        _verified_source_story_evidence(decision, canonical_segments, policy, keep_ranges=keep_ranges)
    except (ValueError, TypeError, KeyError) as exc:
        evidence_error = str(exc)
        reasons.append("invalid_story_evidence")
    try:
        span_proof = _verified_source_span_constraints(decision, canonical_segments, keep_ranges=keep_ranges)
        for key, retained in (("required_context_beat_ids", set(passages)),
                              ("required_context_segment_ids", set(span_proof["segment_ids"]))):
            values = requirements.get(key, [])
            if (not isinstance(values, list) or any(not isinstance(value, str) for value in values)
                    or len(values) != len(set(values)) or not set(values) <= retained):
                raise ValueError("Mandatory source prerequisite context is not retained.")
    except (ValueError, TypeError, KeyError) as exc:
        evidence_error = str(exc)
        reasons.append("invalid_source_span_constraints")
    critic = (hierarchy or {}).get("critic") or {}
    if critic.get("verdict") == "revise" or critic.get("issues"):
        reasons.append("unresolved_critic_review")
    unresolved = sorted(set(requirements.get("unresolved_slot_indexes") or [])
                        | set(critic.get("unresolved_slot_indexes") or []))
    unapplied = max(int(_finite_number(requirements.get("unapplied_critic_actions"))),
                    len(critic.get("unapplied_actions") or []))
    if unresolved:
        reasons.append("unresolved_story_slots")
    if unapplied:
        reasons.append("unapplied_critic_actions")
    if not cost["fits_target"]:
        reasons.append("insufficient_safe_pause_budget")
    if bounds["explicit"] and cost["approved_seconds"] + BUDGET_TOLERANCE_SECONDS + 1e-9 < minimum_target:
        reasons.append("allowed_source_below_target_minimum")
    rejected_overlap = []
    unapproved_ranges = []
    framed_seconds = None
    if keep_ranges is not None:
        if continuous is not None and keep_ranges != continuous["playback_ranges"]:
            reasons.append("continuous_source_playback_changed")
        previous_end = -math.inf
        for row in keep_ranges:
            start, end = _finite_number(row.get("start"), math.nan), _finite_number(row.get("end"), math.nan)
            if (not math.isfinite(start) or not math.isfinite(end) or end <= start
                    or start < previous_end - .001):
                reasons.append("invalid_story_playback_order")
                break
            previous_end = end
        kept = merge_ranges(keep_ranges, gap=0.0)
        policy_minimum_ranges = compact_story_pauses_to_target(
            approved, canonical_segments, duration, cost["minimum_safe_seconds"],
            protect_action_span=bool(policy.get("protect_action_span") or policy.get("preserve_source_continuity")),
        ) or approved
        restored = merge_ranges(restored_ranges or [], gap=0.0)
        admissible = merge_ranges([*approved, *restored], gap=0.0)
        unapproved_ranges = [row for row in kept
                             if sum(max(0.0, min(row["end"], passage["end"]) - max(row["start"], passage["start"]))
                                    for passage in admissible) < row["end"] - row["start"] - .0011]
        if unapproved_ranges:
            reasons.append("unapproved_story_material_included")
        for passage in approved:
            start, end = float(passage["start"]), float(passage["end"])
            # Enforce the shared policy's endpoints and speech handles as well
            # as its words. Only verified internal pauses may disappear.
            expected = [{"start": max(start, span["start"]), "end": min(end, span["end"])}
                        for span in policy_minimum_ranges if span["start"] < end and span["end"] > start]
            if any(sum(max(0.0, min(span["end"], row["end"]) - max(span["start"], row["start"]))
                       for row in kept) < span["end"] - span["start"] - .0011 for span in expected):
                missing.add(str(passage.get("beat_id") or "unmapped_approved_passage"))
        rejected_overlap = [row for row in _rejected_story_ranges(decision, canonical_segments, duration)
                            if any((end := min(row["end"], keep["end"])) - (start := max(row["start"], keep["start"])) > .001
                                   and sum(max(0.0, min(end, restore["end"]) - max(start, restore["start"]))
                                           for restore in restored) < end - start - .0011
                                   for keep in kept)]
        if rejected_overlap:
            reasons.append("rejected_story_material_included")
        if range_duration(kept) > target + BUDGET_TOLERANCE_SECONDS + 1e-9:
            reasons.append("selected_material_over_target")
        if bounds["explicit"] and range_duration(kept) + BUDGET_TOLERANCE_SECONDS + 1e-9 < minimum_target:
            reasons.append("selected_material_under_target")
        if fps is not None:
            try:
                framed_seconds = framed_story_duration(kept, fps)
            except ValueError:
                reasons.append("unencodable_frame_fragment")
            else:
                if framed_seconds > target + BUDGET_TOLERANCE_SECONDS + 1e-9:
                    reasons.append("frame_grid_over_target")
                if bounds["explicit"] and framed_seconds + BUDGET_TOLERANCE_SECONDS + 1e-9 < minimum_target:
                    reasons.append("frame_grid_under_target")
    if missing:
        reasons.append("required_story_material_omitted")
    diagnostic = {
        "kind": "story_budget", "scope": "current_required_selection",
        "policy_version": cost["policy_version"], "cost": cost,
        "required_policy_minimum_seconds": cost["minimum_safe_seconds"],
        "required_framed_minimum_seconds": cost.get("minimum_framed_seconds"),
        "target_seconds": target, "minimum_target_seconds": minimum_target, "duration_bounds": bounds,
        "selected_seconds": range_duration(keep_ranges) if keep_ranges is not None else None,
        "selected_framed_seconds": framed_seconds, "fps": fps,
        "continuous_source_playback_error": continuous_error,
        "required_beat_ids": sorted(required), "missing_required_beat_ids": sorted(missing),
        "approved_beat_ids": sorted(passages), "mapped_beat_ids": sorted(mapped),
        "required_story_roles": required_roles, "mapped_story_roles": sorted(mapped_roles),
        "missing_required_story_roles": missing_roles,
        "evidence_policy_version": requirements.get("evidence_policy_version"),
        "semantic_review_status": requirements.get("semantic_review_status"),
        "source_evidence_error": evidence_error,
        "critic_verdict": critic.get("verdict"), "critic_issue_count": len(critic.get("issues") or []),
        "unresolved_slot_indexes": unresolved, "unapplied_critic_actions": unapplied,
        "rejected_overlap": rejected_overlap, "reasons": reasons,
        "unapproved_ranges": unapproved_ranges,
        "semantic_revision": copy.deepcopy(requirements.get("semantic_revision") or {}),
        "applied_to_timeline": False,
    }
    if reasons:
        budget_only = set(reasons) <= {"insufficient_safe_pause_budget", "selected_material_over_target", "frame_grid_over_target",
                                      "allowed_source_below_target_minimum", "selected_material_under_target", "frame_grid_under_target"}
        diagnostic.update(outcome="constraint_conflict" if budget_only else "invalid_model_output",
                          reason="required_story_budget_conflict" if budget_only else "invalid_required_story_selection")
        minimum = max(cost["minimum_safe_seconds"], cost.get("minimum_framed_seconds") or 0.0)
        detail = (f"The current required story needs at least {minimum:.2f}s under the safe speech policy "
                  f"for a {target:.2f}s target. " if not cost["fits_target"] else "")
        raise StoryBudgetError(detail + "A complete verified story could not be preserved; the existing edit was kept. "
                               + ", ".join(reasons) + ".", diagnostic)
    return diagnostic


def _style_beat_candidates(
    segments: list[dict[str, Any]],
    decision: dict[str, Any],
    duration: float,
    target: float,
    selection_policy: dict[str, Any],
    story_beats: list[dict[str, Any]] | None,
) -> list[dict[str, float]]:
    """Complete story beats with their style context and a relevance score."""
    ordered = sorted(segments, key=lambda row: (float(row["start"]), float(row["end"])))
    if not ordered:
        return []
    beats = story_beats or build_story_beats(
        ordered, language_from_text(" ".join(str(row.get("text", "")) for row in ordered), "en"),
    )
    beats = sorted(beats, key=lambda row: float(row["start"]))
    before = max(0.0, _finite_number(selection_policy.get("pre_roll_seconds")))
    after = max(0.0, _finite_number(selection_policy.get("post_roll_seconds")))
    rejected_ranges = _rejected_story_ranges(decision, ordered, duration)
    candidates: list[dict[str, float]] = []
    for index, beat in enumerate(beats):
        start, end = float(beat["start"]), float(beat["end"])
        # For an explanation or anecdote, include the neighboring question and
        # answer when the cue evidence fits in the same local passage. Stop at a
        # new hook or a prior ending instead of wandering into another story.
        if selection_policy.get("moment_unit") in {"complete_thought", "complete_anecdote"}:
            left, right = index, index
            for previous in (range(index - 1, -1, -1) if beat.get("role_hint") != "hook" else []):
                row = beats[previous]
                gap = float(beats[previous + 1]["start"]) - float(row["end"])
                if gap > max(6.0, before + after) or end - float(row["start"]) > target - before - after or row.get("role_hint") in {"result", "conclusion"}:
                    break
                if row.get("role_hint") == "hook":
                    left = previous
                    break
            for following in (range(index + 1, len(beats)) if beat.get("role_hint") not in {"result", "conclusion"} else []):
                row = beats[following]
                gap = float(row["start"]) - float(beats[following - 1]["end"])
                if gap > max(6.0, before + after) or float(row["end"]) - float(beats[left]["start"]) > target - before - after or row.get("role_hint") == "hook":
                    break
                if row.get("role_hint") in {"result", "conclusion"}:
                    right = following
                    break
            start, end = float(beats[left]["start"]), float(beats[right]["end"])
        start, end = max(0.0, start - before), min(duration, end + after)
        # Context padding may touch another sentence. Keep the whole sentence or
        # reject this candidate; padding must not create a mid-word cut.
        overlapping = [row for row in ordered if float(row["end"]) > start and float(row["start"]) < end]
        if not overlapping:
            continue
        start = min(start, float(overlapping[0]["start"]))
        end = max(end, float(overlapping[-1]["end"]))
        if end - start > target + 0.05:
            # Padding is optional; the complete source beat is not.
            start, end = float(beat["start"]), float(beat["end"])
            overlapping = [row for row in ordered if float(row["end"]) > start and float(row["start"]) < end]
        if not overlapping or end - start > target + 0.05 or end <= start:
            continue
        if any(float(row["end"]) > start and float(row["start"]) < end for row in rejected_ranges):
            # A new duration request cannot silently re-add speech the critic
            # explicitly rejected, including through neighboring context padding.
            continue
        values = [_short_segment_value(row, decision) for row in overlapping]
        score = max(values) * 0.65 + sum(values) / len(values) * 0.35
        if beat.get("role_hint") in {"result", "conclusion"}:
            score += 0.15
        candidates.append({"start": start, "end": end, "score": score})

    return candidates


def _top_up_to_target(
    selected: list[dict[str, float]],
    candidates: list[dict[str, float]],
    target: float,
    decision: dict[str, Any],
) -> list[dict[str, float]]:
    """In "aim for this length" mode, add the strongest remaining complete beats.

    Only beats at or above the median relevance of all candidates qualify; they
    never overlap a selected passage and never push the edit past the target, so
    nothing is repeated and no filler is added. The step is recorded for review.
    """
    planned = range_duration(selected)
    trace = [{"stage": "planner_passages", "seconds": round(planned, 3), "passages": len(selected)}]
    decision["_selection_trace"] = trace
    if decision.get("story_requirements"):
        # The model/critic now identifies the admissible story material. A
        # relevance score alone cannot authorize another unreviewed source beat.
        return selected
    if planned >= target * 0.9 or not candidates:
        return selected
    scores = sorted(row["score"] for row in candidates)
    floor = scores[len(scores) // 2]
    taken = [dict(row) for row in selected]
    total, added = planned, []
    for candidate in sorted(candidates, key=lambda row: (-round(row["score"], 4), row["start"])):
        if candidate["score"] < floor:
            break
        length = candidate["end"] - candidate["start"]
        # A margin keeps a new beat from touching the context of another one.
        if any(candidate["start"] < row["end"] + 1.0 and candidate["end"] > row["start"] - 1.0 for row in taken):
            continue
        if total + length > target + 0.05:
            continue
        taken.append({"start": candidate["start"], "end": candidate["end"]})
        added.append(candidate)
        total += length
        if total >= target * 0.95:
            break
    if added:
        trace.append({"stage": "relevant_top_up", "seconds": round(total, 3), "passages": len(added)})
    return merge_ranges(sorted(taken, key=lambda row: row["start"]), gap=0.0)


def _select_style_story_ranges(
    segments: list[dict[str, Any]],
    decision: dict[str, Any],
    duration: float,
    target: float,
    selection_policy: dict[str, Any],
    story_beats: list[dict[str, Any]] | None = None,
    *,
    selection_seed: Any = None,
) -> list[dict[str, float]] | None:
    """Keep complete local passages instead of filling a style with isolated lines.

    Semantic selections remain authoritative. The deterministic path uses actual
    speech boundaries and existing cue hints as bounded context evidence; it does
    not claim to identify a kill, joke or causal relationship from audio energy.
    """
    target_mode = selection_policy.get("duration_mode") == "target"
    moment_limit = (max(1, len(segments), len(decision.get("story_ranges") or []))
                    if target_mode or selection_policy.get("preferred_max_moments") else selection_policy.get("max_moments"))
    if not moment_limit:
        return None
    moment_limit = max(1, int(moment_limit))
    semantic = merge_ranges(decision.get("story_ranges") or [], gap=0.75)
    semantic = _exclude_rejected_story_ranges(semantic, decision, segments, duration)
    if semantic:
        if moment_limit == 1 and semantic[-1]["end"] - semantic[0]["start"] <= target + 0.05:
            # Preserve the pauses and action between setup and payoff when one
            # continuous story fits. Never bridge distant chapters blindly.
            return _exclude_rejected_story_ranges(
                [{"start": semantic[0]["start"], "end": semantic[-1]["end"]}], decision, segments, duration)
        model_beat_ids = {str(value) for value in decision.get("story_beat_ids") or []}
        model_passages = merge_ranges([
            row for row in decision.get("story_ranges") or []
            if row.get("beat_id") and str(row["beat_id"]) in model_beat_ids
        ], gap=0.75)
        anchors = _planned_story_anchors(segments, decision, model_passages)
        anchor_passages = [passage for passage in semantic if any(
            passage["start"] <= float(anchor["start"]) + 0.0005
            and passage["end"] >= float(anchor["end"]) - 0.0005 for anchor in anchors
        )]
        if moment_limit == 1 and len(anchor_passages) > 1 and range_duration(semantic) <= target + 0.05:
            # A single story can use source passages separated by material the
            # planner omitted. Do not erase its explicit ending to satisfy a
            # range-count limit. Final review exposes the style constraint.
            return semantic
        if len(semantic) <= moment_limit and range_duration(semantic) <= target + 0.05:
            if target_mode:
                return _top_up_to_target(semantic, _style_beat_candidates(
                    segments, decision, duration, target, selection_policy, story_beats), target, decision)
            return semantic
        # A valid model selection can still exceed the preset's moment count.
        # Rank its existing complete passages; never fill the unused budget with
        # another story or split a setup/payoff just to hit the requested length.
        def passage_score(passage: dict[str, float]) -> float:
            values = [_short_segment_value(row, decision) for row in segments
                      if float(row["start"]) < passage["end"] and float(row["end"]) > passage["start"]]
            return max(values) * 0.65 + sum(values) / len(values) * 0.35 if values else 0.0

        selected_semantic: list[dict[str, float]] = []
        for passage in sorted(semantic, key=lambda row: (-round(passage_score(row), 4), row["start"])):
            if range_duration(selected_semantic) + passage["end"] - passage["start"] > target + 0.05:
                continue
            selected_semantic.append(passage)
            if len(selected_semantic) >= moment_limit:
                break
        if selected_semantic:
            return sorted(selected_semantic, key=lambda row: row["start"])
        # A single over-budget passage still needs the existing speech-boundary
        # budget handling. Do not invent a shorter complete moment here.
        return None

    candidates = _style_beat_candidates(segments, decision, duration, target, selection_policy, story_beats)
    if not candidates:
        return None

    selected: list[dict[str, float]] = []
    for candidate in sorted(candidates, key=lambda row: (
        -round(row["score"], 4),
        -_selection_unit(selection_seed, "style-moment", row["start"], row["end"]),
        row["start"],
    )):
        # Overlapping context is the same moment, not another highlight.
        if any(candidate["start"] < row["end"] and candidate["end"] > row["start"] for row in selected):
            continue
        if range_duration(selected) + candidate["end"] - candidate["start"] > target + 0.05:
            continue
        selected.append({"start": candidate["start"], "end": candidate["end"]})
        if len(selected) >= moment_limit:
            break
    # Do not fill a shorter, complete passage with unrelated low-value lines.
    return merge_ranges(selected, gap=0.0) if selected else None


def _style_cleanup_candidates(
    candidates: list[dict[str, Any]],
    keep_ranges: list[dict[str, float]],
    selection_policy: dict[str, Any],
) -> list[dict[str, Any]]:
    """Keep automatic cleanup from breaking the selected action or story setup."""
    # Presentation preferences may protect a selected passage from destructive
    # cleanup, but they never add required narrative roles to source validation.
    if not (required_story_roles_from_policy(selection_policy)
            or selection_policy.get("preferred_structure")
            or selection_policy.get("story_structure")
            or selection_policy.get("protect_action_span")):
        return candidates
    protect_action = bool(selection_policy.get("protect_action_span"))
    return [
        candidate for candidate in candidates
        if not (
            (protect_action or candidate.get("reason") == "low_value")
            and any(float(candidate["start"]) < row["end"] and float(candidate["end"]) > row["start"] for row in keep_ranges)
        )
    ]


def _select_short_story_ranges(
    segments: list[dict[str, Any]],
    decision: dict[str, Any],
    duration: float,
    target_duration: float,
    scene_points: list[float] | None = None,
    *,
    selection_seed: Any = None,
    force_variation: bool = False,
    selection_policy: dict[str, Any] | None = None,
    story_beats: list[dict[str, Any]] | None = None,
    fps: int | None = None,
) -> list[dict[str, float]]:
    """Select coherent passages from the whole recording for a Short.

    60 s behaves like a trailer/quick explanation: fewer, stronger passages with
    minimal context. A 3 minute target keeps broader local context and more timeline
    coverage. Selection is performed on transcript boundaries and never falls back
    to simply keeping the first N seconds.
    """
    target = min(float(duration), max(8.0, float(target_duration)))

    def finish(ranges: list[dict[str, float]]) -> list[dict[str, float]]:
        return _exclude_rejected_story_ranges(ranges, decision, segments, duration)

    continuous = _verified_continuous_source_playback(decision, segments, selection_policy or {})
    if continuous is not None:
        # Keep source-unit ranges for attribution, but play their one exact
        # envelope. No concatenation, pause trimming or source expansion occurs.
        return copy.deepcopy(continuous["playback_ranges"])

    if decision.get("editorial_authority") == EXTRACTIVE_ROUGH_CUT_AUTHORITY:
        approved = merge_ranges(decision.get("story_ranges") or [], gap=0.0)
        if not ((selection_policy or {}).get("protect_action_span") or (selection_policy or {}).get("preserve_source_continuity")):
            fitted = _compact_story_pauses_to_target(approved, segments, duration, target, fps=fps)
            if fitted is not None:
                return fitted
        return approved

    if duration <= target + 0.05:
        if decision.get("story_requirements") and decision.get("story_ranges"):
            return finish(merge_ranges(decision["story_ranges"], gap=0.0))
        return finish([{"start": 0.0, "end": round(duration, 3)}])
    if not segments:
        return finish(_fallback_short_story_ranges(
            duration, target, scene_points, selection_seed=selection_seed,
        ))
    approved = finish(merge_ranges(decision.get("story_ranges") or [], gap=0.0))
    frame_fit_needed = False
    if approved and fps is not None:
        try:
            frame_fit_needed = framed_story_duration(approved, fps) > target + BUDGET_TOLERANCE_SECONDS + 1e-9
        except ValueError:
            frame_fit_needed = True
    if (((selection_policy or {}).get("duration_mode") == "target" or decision.get("story_requirements")) and approved
            and (range_duration(approved) > target + .05 or frame_fit_needed)
            and not ((selection_policy or {}).get("protect_action_span") or (selection_policy or {}).get("preserve_source_continuity"))):
        fitted = _compact_story_pauses_to_target(approved, segments, duration, target, fps=fps)
        decision["_target_fit_review"] = {
            "fitted": fitted is not None,
            "reason": "speech_pauses_shortened" if fitted is not None else "insufficient_safe_pause_budget",
            "approved_seconds": round(range_duration(approved), 3),
        }
        if fitted is not None:
            decision["_selection_trace"] = [
                {"stage": "planner_passages", "seconds": round(range_duration(approved), 3),
                 "passages": len(approved)},
                {"stage": "speech_pause_fit", "seconds": round(range_duration(fitted), 3),
                 "passages": len(fitted)},
            ]
            return finish(fitted)
    if decision.get("story_requirements"):
        # A required selection may only lose verified word-free pauses. The
        # final guard reports an infeasible budget instead of pruning its beats.
        return approved
    if selection_policy:
        style_ranges = _select_style_story_ranges(
            segments, decision, duration, target, selection_policy, story_beats,
            selection_seed=selection_seed,
        )
        if style_ranges:
            return finish(style_ranges)

    # v5.5 plans long footage at the STORY-BEAT level. When the semantic planner
    # selected coherent beat ranges, honor those ideas first instead of rebuilding
    # the short from isolated high-scoring transcript lines. Audio cleanup and the
    # target enforcer still operate on real Whisper boundaries afterwards.
    semantic_story = merge_ranges(decision.get("story_ranges") or [], gap=0.75)
    if semantic_story:
        # A new seed can vary evidence-equivalent candidates, but cannot discard
        # the semantic planner's selected ideas or the user's story instruction.
        # Until the planner supplies approved alternate beats, preserve these
        # ranges even when an alternate cut was requested.
        semantic_duration = range_duration(semantic_story)
        semantic_ceiling = target * (1.16 if target <= 90.0 else 1.10 if target <= 210.0 else 1.07)
        if target * 0.52 <= semantic_duration <= semantic_ceiling + 0.05:
            return finish(semantic_story)

    ordered = sorted(segments, key=lambda item: (float(item.get("start", 0)), float(item.get("end", 0))))
    id_to_index = {str(item.get("id")): index for index, item in enumerate(ordered)}
    # Add a little headroom because dead-air/filler cleanup is applied inside the
    # selected passages afterwards.
    raw_budget = min(duration, target * (1.16 if target <= 90 else 1.10 if target <= 210 else 1.07))
    context_radius = 1 if target <= 90 else 2 if target <= 210 else 3
    bucket_count = 5 if target <= 90 else 8 if target <= 210 else 12

    anchors: list[tuple[int, float, str]] = []
    seen: set[int] = set()

    def add_anchor(identifier: Any, bonus: float, kind: str) -> None:
        index = id_to_index.get(str(identifier or ""))
        if index is None or index in seen:
            return
        seen.add(index)
        anchors.append((index, _short_segment_value(ordered[index], decision) + bonus, kind))

    add_anchor(decision.get("opening_id"), 1.15, "opening")
    for identifier in (decision.get("highlight_ids") or [])[:10]:
        add_anchor(identifier, 0.80, "highlight")
    add_anchor(decision.get("closing_id"), 0.35, "closing")

    # Ensure coverage of the whole source even if the language model only selected
    # a few nearby highlights. The strongest segment in each timeline bucket is a
    # candidate, not an automatic keep.
    for bucket in range(bucket_count):
        start_t = duration * bucket / bucket_count
        end_t = duration * (bucket + 1) / bucket_count
        candidates = [
            (index, item) for index, item in enumerate(ordered)
            if start_t <= (float(item.get("start", 0)) + float(item.get("end", 0))) / 2 < end_t
        ]
        if not candidates:
            continue
        index, item = max(
            candidates,
            key=lambda pair: (
                _short_segment_value(pair[1], decision)
                + (_selection_unit(selection_seed, "coverage", bucket, pair[0]) - 0.5) * 0.05
            ),
        )
        if index not in seen:
            seen.add(index)
            anchors.append((index, _short_segment_value(item, decision) + 0.18, "coverage"))

    # Add globally strong segments as a final source of candidate passages.
    for index in sorted(
        range(len(ordered)),
        key=lambda i: (
            _short_segment_value(ordered[i], decision)
            + (_selection_unit(selection_seed, "strong", i) - 0.5) * 0.05
        ),
        reverse=True,
    )[:max(8, bucket_count * 2)]:
        if index not in seen:
            seen.add(index)
            anchors.append((index, _short_segment_value(ordered[index], decision), "strong"))

    passages: list[dict[str, Any]] = []
    for anchor_index, anchor_score, kind in anchors:
        left = max(0, anchor_index - context_radius)
        right = min(len(ordered) - 1, anchor_index + context_radius)
        included: list[dict[str, Any]] = []
        for index in range(left, right + 1):
            item = ordered[index]
            # Keep context, but don't deliberately pull a clear retake into a
            # passage merely because it sits beside a highlight.
            if index != anchor_index and (item.get("false_start") or float(item.get("repeat_score", 0)) >= 0.90):
                continue
            included.append(item)
        if not included:
            included = [ordered[anchor_index]]
        start = min(float(item["start"]) for item in included)
        end = max(float(item["end"]) for item in included)
        if end - start < 0.25:
            continue
        center = (start + end) / 2
        bucket = min(bucket_count - 1, int((center / max(duration, 0.001)) * bucket_count))
        passages.append({
            "start": start, "end": end, "score": anchor_score,
            "bucket": bucket, "kind": kind, "anchor": anchor_index,
        })

    selected: list[dict[str, Any]] = []
    represented: set[int] = set()
    total = 0.0
    opening = next((item for item in passages if item["kind"] == "opening"), None)
    if opening:
        selected.append(opening)
        represented.add(int(opening["bucket"]))
        total = range_duration(merge_ranges(selected, gap=0.65))

    remaining = [item for item in passages if item is not opening]
    while remaining and total < raw_budget * 0.96:
        def dynamic_score(item: dict[str, Any]) -> float:
            new_bucket = 0.34 if int(item["bucket"]) not in represented else 0.0
            distance_bonus = 0.0
            if selected:
                distance = min(abs((item["start"] + item["end"]) / 2 - (other["start"] + other["end"]) / 2) for other in selected)
                distance_bonus = min(0.28, distance / max(duration, 1.0) * 1.5)
            tie_break = (
                _selection_unit(selection_seed, "passage", int(item["anchor"]), round(float(item["start"]), 3))
                - 0.5
            ) * 0.08
            return float(item["score"]) + new_bucket + distance_bonus + tie_break
        item = max(remaining, key=dynamic_score)
        remaining.remove(item)
        candidate = merge_ranges([*selected, item], gap=0.65)
        candidate_total = range_duration(candidate)
        if selected and candidate_total > raw_budget * 1.08:
            continue
        selected.append(item)
        represented.add(int(item["bucket"]))
        total = candidate_total

    # If sparse transcript anchors did not fill enough of the requested duration,
    # add strong individual segments across unrepresented parts of the recording.
    if total < raw_budget * 0.82:
        selected_indices = {int(item["anchor"]) for item in selected}
        extras = sorted(
            (index for index in range(len(ordered)) if index not in selected_indices),
            key=lambda i: (
                _short_segment_value(ordered[i], decision)
                + (_selection_unit(selection_seed, "extra", i) - 0.5) * 0.05,
                -abs((float(ordered[i]["start"]) / max(duration, 1.0)) - 0.5),
            ),
            reverse=True,
        )
        for index in extras:
            item = ordered[index]
            candidate_item = {"start": float(item["start"]), "end": float(item["end"])}
            candidate = merge_ranges([*selected, candidate_item], gap=0.65)
            candidate_total = range_duration(candidate)
            if candidate_total > raw_budget * 1.08:
                continue
            selected.append({**candidate_item, "anchor": index, "bucket": 0, "score": _short_segment_value(item, decision), "kind": "fill"})
            total = candidate_total
            if total >= raw_budget * 0.92:
                break

    ranges = merge_ranges(selected, gap=0.65)
    return finish(ranges or _fallback_short_story_ranges(
        duration, target, scene_points, selection_seed=selection_seed,
    ))

def _camera_plan(keep_ranges: list[dict[str, float]], has_b: bool, layout: str, pace: str, scene_points: list[float]) -> list[dict[str, Any]]:
    if not keep_ranges:
        return []
    if not has_b:
        return [{**item, "camera": "A"} for item in keep_ranges]
    if layout and layout != "auto":
        return [{**item, "camera": layout} for item in keep_ranges]
    minimum_shot = {"gentle": 7.5, "balanced": 5.0, "dynamic": 3.5}.get(pace, 6.5)
    max_switches = {"gentle": 8, "balanced": 14, "dynamic": 22}.get(pace, 14)
    output: list[dict[str, Any]] = []
    # Automatic decisions are semantic, not tied to upload order. A later role
    # correction therefore updates both the current preview and final render.
    camera = "screen"
    last_switch = -999.0
    scene_points = sorted(set(round(float(point), 3) for point in scene_points if float(point) >= 0))
    for keep in keep_ranges:
        start, end = float(keep["start"]), float(keep["end"])
        boundaries = [start]
        last_boundary = start
        for point in scene_points:
            if point - last_boundary >= minimum_shot and end - point >= minimum_shot:
                boundaries.append(point)
                last_boundary = point
        if len(boundaries) - 1 > max_switches:
            candidates = boundaries[1:]
            step = len(candidates) / max_switches
            boundaries = [start] + [candidates[min(len(candidates) - 1, int(index * step))] for index in range(max_switches)]
            boundaries = sorted(set(boundaries))
        boundaries.append(end)
        cursor = boundaries[0]
        for boundary in boundaries[1:]:
            if boundary - cursor < 0.25:
                continue
            output.append({"start": round(cursor, 3), "end": round(boundary, 3), "camera": camera})
            if boundary - last_switch >= minimum_shot:
                camera = "camera" if camera == "screen" else "screen"
                last_switch = boundary
            cursor = boundary
    return output


def _camera_plan_for_layout(
    keep_ranges: list[dict[str, float]],
    has_b: bool,
    requested_layout: str,
    pace: str,
    scene_points: list[float],
    embedded_candidate: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], bool]:
    """Resolve a camera plan without silently duplicating a single source.

    Embedded Screen + Facecam is deliberately opt-in. Vision may suggest a
    candidate, but only an explicit ``embedded_stack`` layout confirms that the
    source may be split into two panels.
    """
    if requested_layout == "embedded_stack":
        if embedded_candidate:
            return ([{**item, "camera": "embedded_stack"} for item in keep_ranges], True)
        return ([{**item, "camera": "A"} for item in keep_ranges], False)
    return (_camera_plan(keep_ranges, has_b, requested_layout, pace, scene_points), False)


def _effective_embedded_candidate(
    project: dict[str, Any],
    vision: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Resolve the trusted facecam crop, preferring the user's rectangle."""

    manual = project.get("manual") if isinstance(project.get("manual"), dict) else {}
    return select_embedded_candidate(
        manual.get("embedded_camera") if isinstance(manual, dict) else None,
        vision,
        vision_version=str((vision or {}).get("version") or "") or None,
    )


# Spoken reactions that mark a moment worth clipping in gameplay and streams.
_REACTION_CUE = re.compile(
    r"\b(let'?s go|no way|oh my god|omg|what was that|what the|holy|wow|yo+|come on|nice|insane|clutch|"
    r"damn|shit|fuck\w*|haha\w*|lol|yes+|no+o)\b|יאללה|וואו|וואלה|אחי|חח+|מה זה|איזה",
    re.IGNORECASE,
)


def _energy_levels(waveform: list[dict[str, Any]]) -> dict[str, float] | None:
    rms = sorted(_finite_number(row.get("rms_dbfs"), -120.0) for row in waveform)
    peak = sorted(_finite_number(row.get("peak_dbfs"), -120.0) for row in waveform)
    if not rms:
        return None

    def percentile(values: list[float], ratio: float) -> float:
        return values[min(len(values) - 1, max(0, int(round((len(values) - 1) * ratio))))]

    return {
        "rms_floor": percentile(rms, 0.25), "rms_span": max(6.0, percentile(rms, 0.90) - percentile(rms, 0.25)),
        "peak_floor": percentile(peak, 0.25), "peak_span": max(6.0, percentile(peak, 0.92) - percentile(peak, 0.25)),
    }


def _moment_signals(
    start: float,
    end: float,
    waveform: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    levels: dict[str, float] | None,
    visual: VisualTimeline | None = None,
) -> dict[str, Any]:
    """How intense a source window is: sustained loudness relative to the whole
    recording, how much of it is active, and spoken reactions per minute. With
    gameplay vision, visible action counts too and dead screens count against.

    The 0-100 score ranks Reel options; it is a measured signal, not a
    prediction of views.
    """
    energies: list[float] = []
    if levels:
        for row in waveform:
            if _finite_number(row.get("end")) <= start or _finite_number(row.get("start")) >= end:
                continue
            rms = clamp((_finite_number(row.get("rms_dbfs"), -120.0) - levels["rms_floor"]) / levels["rms_span"], 0.0, 1.0)
            peak = clamp((_finite_number(row.get("peak_dbfs"), -120.0) - levels["peak_floor"]) / levels["peak_span"], 0.0, 1.0)
            energies.append(rms * 0.72 + peak * 0.28)
    energies.sort(reverse=True)
    loudest = energies[:max(1, len(energies) // 3)]
    intensity = sum(loudest) / len(loudest) if energies else 0.0
    active = sum(1 for value in energies if value >= 0.55) / len(energies) if energies else 0.0
    reactions = 0
    for item in segments:
        if _finite_number(item.get("end")) <= start or _finite_number(item.get("start")) >= end:
            continue
        text = str(excerpt(item, start, end).get("text") or "")
        if "!" in text or _REACTION_CUE.search(text):
            reactions += 1
    minutes = max(0.25, (end - start) / 60.0)
    reaction_rate = reactions / minutes
    reaction = min(1.0, reaction_rate / 6.0)
    seen = visual.evidence(start, end) if visual else None
    if seen:
        score = 100.0 * (0.36 * intensity + 0.16 * reaction + 0.13 * active + 0.35 * float(seen["action"]))
        score *= 1.0 - 0.7 * float(seen["dead"])
    else:
        score = 100.0 * (0.55 * intensity + 0.25 * reaction + 0.20 * active)
    signals: dict[str, Any] = {
        "score": int(round(clamp(score, 0.0, 100.0))),
        "energy": "high" if intensity >= 0.62 else "medium" if intensity >= 0.38 else "low",
        "reactions": reactions,
    }
    if seen:
        signals["visual"] = {
            "action": int(round(float(seen["action"]) * 100)),
            "screen": seen["screen"],
            "event": seen["event"],
        }
    return signals


def _ranges_signals(
    ranges: list[dict[str, Any]],
    waveform: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    levels: dict[str, float] | None,
    visual: VisualTimeline | None = None,
) -> dict[str, Any]:
    rows = [(row, _moment_signals(_finite_number(row.get("start")), _finite_number(row.get("end")), waveform, segments, levels, visual)) for row in ranges]
    total = sum(max(0.0, _finite_number(row.get("end")) - _finite_number(row.get("start"))) for row, _ in rows)
    if not rows or total <= 0:
        return {"score": 0, "energy": "low", "reactions": 0}
    score = sum(signals["score"] * (_finite_number(row.get("end")) - _finite_number(row.get("start"))) for row, signals in rows) / total
    order = {"low": 0, "medium": 1, "high": 2}
    weighted = sum(order[signals["energy"]] * (_finite_number(row.get("end")) - _finite_number(row.get("start"))) for row, signals in rows) / total
    output: dict[str, Any] = {
        "score": int(round(score)),
        "energy": "high" if weighted >= 1.5 else "medium" if weighted >= 0.5 else "low",
        "reactions": sum(signals["reactions"] for _, signals in rows),
    }
    seen = [(row, signals["visual"]) for row, signals in rows if signals.get("visual")]
    if seen:
        seen_total = sum(max(0.0, _finite_number(row.get("end")) - _finite_number(row.get("start"))) for row, _ in seen) or 1.0
        strongest = max(seen, key=lambda pair: pair[1]["action"])[1]
        output["visual"] = {
            "action": int(round(sum(
                item["action"] * max(0.0, _finite_number(row.get("end")) - _finite_number(row.get("start")))
                for row, item in seen
            ) / seen_total)),
            "screen": strongest["screen"],
            "event": strongest["event"],
        }
    return output


def _window_signals(
    duration: float,
    target: float,
    waveform: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    levels: dict[str, float] | None,
    visual: VisualTimeline | None = None,
    *,
    speech: SpeechWindows,
) -> list[tuple[float, float, dict[str, Any]]]:
    """Score the actual clip, excluding any reaction lost when its edges move."""
    if not levels or duration <= target:
        return []
    step = max(2.0, target / 6.0)
    return [(start, end, _moment_signals(start, end, waveform, segments, levels, visual))
            for start, end in speech.suggestions(duration, target, step)]


def _relative_energy(signals: dict[str, Any], window_scores: list[int]) -> dict[str, Any]:
    """Label a moment against this recording: gameplay is loud almost all the
    time, so an absolute loudness threshold would call everything "high"."""
    if not window_scores:
        return signals
    below = sum(1 for score in window_scores if score < signals["score"])
    ties = sum(1 for score in window_scores if score == signals["score"])
    share = (below + ties / 2) / len(window_scores)  # mid-rank, so equal quiet windows do not inflate it
    return {**signals, "energy": "high" if share >= 0.75 else "medium" if share >= 0.35 else "low"}


def _most_intense_window(
    windows: list[tuple[float, float, dict[str, Any]]],
) -> tuple[float, float, dict[str, Any]] | None:
    """The continuous window with the strongest measured action and reactions."""
    return max(windows, key=lambda row: (row[2]["score"], -row[0]), default=None)


def _best_action_window(
    windows: list[tuple[float, float, dict[str, Any]]],
) -> tuple[float, float, dict[str, Any]] | None:
    """The window where the gameplay vision pass saw the most action."""
    seen = [row for row in windows if (row[2].get("visual") or {}).get("action", 0) >= 50]
    return max(seen, key=lambda row: (row[2]["visual"]["action"], row[2]["score"], -row[0]), default=None)


def _reel_candidate_window(
    anchor: dict[str, Any],
    speech: SpeechWindows,
    duration: float,
    target_duration: float,
) -> tuple[float, float] | None:
    """Build one speech-boundary-aware source window around a strong story beat."""

    target = min(duration, max(8.0, target_duration))
    anchor_start = clamp(_finite_number(anchor.get("start")), 0.0, duration)
    anchor_end = clamp(_finite_number(anchor.get("end"), anchor_start), anchor_start, duration)
    anchor_center = (anchor_start + anchor_end) / 2.0
    role = str(anchor.get("role_hint") or "")
    # Hooks benefit from a little more runway after the beat; conclusions need
    # more setup before them. This only moves a bounded window and never reorders.
    before_ratio = 0.34 if role == "hook" else 0.62 if role == "conclusion" else 0.46
    start = max(0.0, min(duration - target, anchor_center - target * before_ratio))
    end = min(duration, start + target)

    return speech.fit(start, end, duration, target, reach=3.0, anchor=anchor_center)


def _build_reel_candidates(
    project: dict[str, Any],
    draft: dict[str, Any],
    segments: list[dict[str, Any]],
    story_beats: list[dict[str, Any]],
    scene_points: list[float],
    embedded_candidate: dict[str, Any] | None,
    audio_profile: dict[str, Any] | None = None,
    visual: VisualTimeline | None = None,
) -> list[dict[str, Any]]:
    """Create ranked, directly-applicable Reel alternatives from cached analysis.

    This deliberately performs no transcription, model call, frame analysis or
    render. Alternatives are diverse source windows around already-scored story
    beats, with obvious retakes removed and all existing manual cuts respected.
    Cached gameplay vision evidence, when present, adds a best-action option.
    """

    if str(draft.get("goal") or "") != "short":
        return []
    duration = max(0.0, _finite_number(draft.get("source_duration")))
    target = min(duration, max(8.0, _finite_number(draft.get("target_duration"), 60.0)))
    if duration <= target + 1.0:
        return []

    waveform = [row for row in (audio_profile or {}).get("waveform") or [] if isinstance(row, dict)]
    levels = _energy_levels(waveform) if waveform else None
    lines = speech_lines(segments)
    speech = SpeechWindows(lines)
    windows = _window_signals(duration, target, waveform, lines, levels, visual, speech=speech)
    window_scores = [signals["score"] for _, _, signals in windows]
    primary_ranges = copy.deepcopy(draft.get("keep_ranges") or [])
    primary_signals = _relative_energy(_ranges_signals(primary_ranges, waveform, lines, levels, visual), window_scores)
    primary = {
        "id": "director_pick",
        "kind": "director_pick",
        "rank": 1,
        "score": primary_signals["score"],
        "signals": primary_signals,
        "output_duration": round(_finite_number(draft.get("output_duration")), 3),
        "keep_ranges": primary_ranges,
        "cuts": copy.deepcopy(draft.get("cuts") or []),
        "ai_camera_plan": copy.deepcopy(draft.get("ai_camera_plan") or draft.get("camera_plan") or []),
        "camera_plan": copy.deepcopy(draft.get("camera_plan") or []),
        "preview": str(draft.get("summary") or "")[:220],
    }
    candidates: list[dict[str, Any]] = [primary]
    signatures = {
        tuple((round(_finite_number(item.get("start")), 2), round(_finite_number(item.get("end")), 2)) for item in primary["keep_ranges"])
    }
    has_b = bool((project.get("sources") or {}).get("B"))
    requested_layout = str(draft.get("layout") or "auto")
    pace = str(draft.get("pace") or "balanced")
    overrides = (project.get("manual") or {}).get("camera_overrides") or []
    chosen_centers: list[float] = []

    def add_candidate(start: float, end: float, kind: str, protected: tuple[float, float] | None = None) -> bool:
        center = (start + end) / 2.0
        if any(abs(center - other) < target * 0.42 for other in chosen_centers):
            return False
        outside = []
        if start > 0.0:
            outside.append({"start": 0.0, "end": start})
        if end < duration:
            outside.append({"start": end, "end": duration})
        cleanup: list[dict[str, float]] = []
        for item in segments:
            item_start = _finite_number(item.get("start"))
            item_end = _finite_number(item.get("end"))
            if item_end <= start or item_start >= end:
                continue
            if protected and item_start < protected[1] and item_end > protected[0]:
                continue
            obvious_retry = bool(item.get("false_start")) or _finite_number(item.get("repeat_score")) >= 0.88
            empty_filler = _finite_number(item.get("filler_ratio")) >= 0.72 and _finite_number(item.get("editorial_score"), 1.0) < 0.34
            if obvious_retry or empty_filler:
                # Do not remove half of a sentence continued by another ASR row.
                if speech.phrases.can_cut(item_start) and speech.phrases.can_cut(item_end):
                    cleanup.append({"start": max(start, item_start), "end": min(end, item_end)})
        cuts = apply_timeline_overrides(
            merge_ranges([*outside, *cleanup], gap=0.05), project.get("manual"),
        )
        keep_ranges = invert_ranges(cuts, duration)
        output_duration = range_duration(keep_ranges)
        if output_duration < min(8.0, target * 0.55):
            cuts = apply_timeline_overrides(outside, project.get("manual"))
            keep_ranges = invert_ranges(cuts, duration)
            output_duration = range_duration(keep_ranges)
        signature = tuple((round(float(item["start"]), 2), round(float(item["end"]), 2)) for item in keep_ranges)
        if not signature or signature in signatures:
            return False
        if protected and not any(row["start"] < protected[1] and row["end"] > protected[0] for row in keep_ranges):
            # A manual deletion can remove the very beat this option promised.
            return False
        ai_plan, _ = _camera_plan_for_layout(
            keep_ranges,
            has_b,
            requested_layout,
            pace,
            scene_points,
            embedded_candidate,
        )
        camera_plan = apply_camera_overrides(
            ai_plan,
            keep_ranges,
            overrides if isinstance(overrides, list) else [],
            has_b=has_b,
        )
        signals = _relative_energy(_ranges_signals(keep_ranges, waveform, lines, levels, visual), window_scores)
        # Describe the result *after* retake cleanup and manual overrides. A
        # restored intro or deleted reaction must not leave a stale quote here.
        spoken = " ".join(excerpt(line, row["start"], row["end"])["text"]
                          for row in keep_ranges for line in lines
                          if line["start"] < row["end"] and line["end"] > row["start"])
        event = str((signals.get("visual") or {}).get("event") or "").strip().rstrip(".!? ")
        preview = f"{event}. {spoken}".strip() if event else spoken
        candidates.append({
            "id": f"reel_{len(candidates) + 1}",
            "kind": kind,
            "rank": len(candidates) + 1,
            "score": signals["score"],
            "signals": signals,
            "output_duration": round(output_duration, 3),
            "keep_ranges": keep_ranges,
            "cuts": cuts,
            "ai_camera_plan": ai_plan,
            "camera_plan": camera_plan,
            "preview": preview[:220],
        })
        signatures.add(signature)
        chosen_centers.append(center)
        return True

    # Gameplay and streams: the strongest continuous stretch of action and
    # reactions, which a transcript-led story can miss entirely.
    intense = _most_intense_window(windows)
    if intense:
        add_candidate(intense[0], intense[1], "intense_moment")
    # With gameplay vision, also offer where the most visible action is. It can
    # differ from the loudest stretch (a quiet sniper fight, a loud cutscene).
    action = _best_action_window(windows)
    if action:
        add_candidate(action[0], action[1], "action_moment")

    candidate_limit = 4 if any(item["kind"] == "action_moment" for item in candidates) else 3
    anchors = [item for item in story_beats if isinstance(item, dict)]
    if not anchors:
        anchors = [item for item in segments if isinstance(item, dict)]
    anchors = sorted(
        anchors,
        key=lambda item: (
            _finite_number(item.get("editorial_score"), 0.5)
            + (0.22 if item.get("role_hint") in {"hook", "conclusion"} else 0.0)
            + _finite_number(item.get("novelty")) * 0.08,
            _finite_number(item.get("end")) - _finite_number(item.get("start")),
        ),
        reverse=True,
    )
    for anchor in anchors:
        if len(candidates) >= candidate_limit:
            break
        window = _reel_candidate_window(anchor, speech, duration, target)
        if not window:
            continue
        start, end = window
        kind = "focused_moment" if not any(item["kind"] == "focused_moment" for item in candidates) else "alternate_highlight"
        add_candidate(start, end, kind, (_finite_number(anchor.get("start")), _finite_number(anchor.get("end"))))
    return candidates if len(candidates) > 1 else []


def _aggregate_decisions(counts: dict[str, int], before: float, after: float, has_b: bool, sync: dict[str, Any] | None) -> list[dict[str, Any]]:
    labels = {
        "silence": "dead_air",
        "retake": "retakes",
        "repetition": "repetitions",
        "filler": "fillers",
        "low_value": "low_value",
        "manual": "manual",
        "quiet_audio": "quiet_audio",
        "loud_audio": "loud_audio",
        "clipping": "clipping",
        "target_trim": "target_trim",
        "story_selection": "story_selection",
    }
    decisions = [
        {"type": labels.get(reason, reason), "count": count}
        for reason, count in sorted(counts.items(), key=lambda item: item[1], reverse=True)
        if count
    ][:6]
    decisions.insert(0, {"type": "duration", "before": round(before, 1), "after": round(after, 1)})
    if has_b and sync:
        decisions.append({"type": "sync", "offset": sync.get("offset", 0), "confidence": sync.get("confidence", 0)})
    return decisions[:8]


def _explicit_source_layout(project: dict[str, Any]) -> str | None:
    """Return the user's persisted semantic Source Mixer layout.

    A missing key is deliberately different from an explicit ``auto`` choice:
    only the former allows a goal or style preset to choose the initial layout.
    """

    mixer = (project.get("manual") or {}).get("source_mixer")
    if not isinstance(mixer, dict) or "default_layout" not in mixer:
        return None
    layout = str(mixer.get("default_layout") or "").strip().lower()
    if layout not in SOURCE_MIXER_DEFAULT_LAYOUTS:
        return None
    sources = project.get("sources") or {}
    if layout in {"screen", "camera", "stacked", "side_by_side", "pip"} and not sources.get("B"):
        return "A"
    # Keep single-source choices semantic inside the Draft. Preview and render
    # resolve them against the latest role mapping, so swapping A/B cannot turn a
    # saved "screen" decision into a camera shot (or vice versa).
    return layout


def _kept_seconds(cuts: list[dict[str, Any]], duration: float) -> float:
    return range_duration(invert_ranges(cuts, duration))


def _duration_review(brief: dict[str, Any], source_duration: float, output_duration: float,
                     *, nonverbal: bool = False, chain: list[dict[str, Any]] | None = None,
                     decision: dict[str, Any] | None = None, hierarchy: dict[str, Any] | None = None,
                     segments: list[dict[str, Any]] | None = None,
                     keep_ranges: list[dict[str, float]] | None = None) -> dict[str, Any] | None:
    """Explain a Short's real budget without claiming all footage was assessed."""
    if brief.get("goal", "short") != "short":
        return None
    requested = max(8.0, _finite_number(brief.get("target_duration"), 60.0))
    bounds = effective_duration_bounds(brief, source_duration)
    effective = min(float(bounds["maximum_seconds"]), source_duration)
    minimum = float(bounds["minimum_seconds"])
    limit = ((brief.get("style_profile") or {}).get("selection_policy") or {}).get("max_moments")
    # Keep the historical ceiling/style advisory, while explicit requests and
    # target intent use the same numeric contract as planning and validation.
    shortfall_floor = minimum if bounds["explicit"] or brief.get("duration_mode") == "target" else effective * .9
    shortfall = output_duration + BUDGET_TOLERANCE_SECONDS < shortfall_floor
    exceeds_target = output_duration > effective + .05
    required_source = minimum if bounds["explicit"] else requested
    reason = ("over_target" if exceeds_target else
              "style_moment_limit" if shortfall and limit else
              "limited_selection" if shortfall else
              "source_shorter" if source_duration + .05 < required_source else "near_target")
    extractive = (decision or {}).get("editorial_authority") == EXTRACTIVE_ROUGH_CUT_AUTHORITY
    requirements = (decision or {}).get("extractive_requirements" if extractive else "story_requirements") or {}
    critic = {} if extractive else (hierarchy or {}).get("critic") or {}
    unresolved = sorted({int(value) for value in [
        *(requirements.get("unresolved_slot_indexes") or []),
        *(critic.get("unresolved_slot_indexes") or []),
    ] if isinstance(value, int) and not isinstance(value, bool) and value >= 0})
    unapplied = max(max(0, int(_finite_number(requirements.get("unapplied_critic_actions")))),
                    len(critic.get("unapplied_actions") or []))
    missing_required: set[str] = set()
    if segments is not None and keep_ranges is not None:
        required = {str(value) for value in requirements.get("fixed_beat_ids" if extractive else "required_beat_ids") or []}
        passages = (decision or {}).get("story_ranges") or []
        missing_required = required - {str(row.get("beat_id")) for row in passages}
        for passage in passages:
            identifier = str(passage.get("beat_id"))
            if identifier not in required:
                continue
            speech = [span for row in segments
                      if float(row["start"]) < float(passage["end"]) and float(row["end"]) > float(passage["start"])
                      for span in _segment_speech_ranges(row)]
            expected = merge_ranges([
                {"start": max(span["start"], float(passage["start"])),
                 "end": min(span["end"], float(passage["end"]))}
                for span in speech
                if span["start"] < float(passage["end"]) and span["end"] > float(passage["start"])
            ] or [{"start": float(passage["start"]), "end": float(passage["end"])}], gap=0.0)
            if any(sum(max(0.0, min(span["end"], kept["end"]) - max(span["start"], kept["start"]))
                       for kept in keep_ranges) < span["end"] - span["start"] - .025 for span in expected):
                missing_required.add(identifier)
        missing_additions = missing_required & {str(value) for value in requirements.get("critic_requested_beat_ids") or []}
        unapplied = max(unapplied, len(missing_additions))
    reasons = []
    if (brief.get("duration_mode") == "target" or bounds["explicit"]) and shortfall:
        reasons.append("selected_material_under_target")
    if (brief.get("duration_mode") == "target" or bounds["explicit"]) and source_duration + .05 < required_source:
        reasons.append("source_shorter_than_requested")
    if exceeds_target:
        reasons.append("selected_material_over_target")
    if unresolved:
        reasons.append("unresolved_story_slots")
    if unapplied:
        reasons.append("unapplied_critic_actions")
    if missing_required:
        reasons.append("required_story_material_omitted")
    fit_review = (decision or {}).get("_target_fit_review") or {}
    if reasons and fit_review.get("fitted") is False:
        reasons.append(str(fit_review.get("reason") or "insufficient_safe_pause_budget"))
    feasibility = {
        "status": "limited" if reasons else "met", "scope": "current_fixed_source_selection" if extractive else "current_selection",
        "supported_seconds": round(output_duration, 3), "reasons": reasons,
        "unresolved_slot_indexes": unresolved, "unapplied_critic_actions": unapplied,
        "missing_required_beat_ids": sorted(missing_required),
    }
    return {"requested_seconds": round(requested, 3), "available_source_seconds": round(source_duration, 3),
            "editorial_authority": EXTRACTIVE_ROUGH_CUT_AUTHORITY if extractive else (decision or {}).get("editorial_authority"),
            "generative_review_status": "failed" if extractive else None,
            "effective_target_seconds": round(effective, 3), "selected_seconds": round(output_duration, 3),
            "minimum_target_seconds": minimum, "maximum_target_seconds": float(bounds["maximum_seconds"]), "duration_bounds": bounds,
            "duration_is_ceiling": brief.get("duration_mode") != "target" and not bounds["explicit"], "duration_mode": brief.get("duration_mode", "style"),
            "shortfall": shortfall, "exceeds_target": exceeds_target, "reason": reason,
            "style_moment_limit": int(limit) if limit else None,
            "nonverbal": nonverbal, "can_try_more_moments": bool(shortfall and limit),
            "target_feasibility": feasibility,
            # Each step that changed the length, so a short result names its cause.
            "chain": chain or []}


def _target_completion_message(review: dict[str, Any] | None) -> str | None:
    if not review or (review.get("target_feasibility") or {}).get("status") != "limited":
        return None
    selected, requested = float(review["selected_seconds"]), float(review["requested_seconds"])
    if ((review.get("duration_mode") == "target" or (review.get("duration_bounds") or {}).get("explicit"))
            and (review.get("shortfall") or "source_shorter_than_requested" in
                 (review.get("target_feasibility") or {}).get("reasons", []))):
        return (f"Draft needs review: the current selection supports {selected:.1f}s of the requested {requested:.1f}s. "
                "Review the story selection or change the requested duration.")
    if review.get("exceeds_target"):
        return f"Draft needs review: the selected {selected:.1f}s exceeds the requested {requested:.1f}s."
    return "Draft needs review: required story material is not resolved."


def _effective_brief(project: dict[str, Any], *, local_story: bool = True) -> dict[str, Any]:
    settings = copy.deepcopy(project.get("settings", {}))
    if not local_story:
        # The new source note is local-only. Do not widen cloud Story consent.
        settings.pop("source_context", None)
    brief = enrich_brief_with_style(settings)
    # Frame rate is an encoder preference, not a story instruction. Changing it
    # must not invalidate expensive speech/story caches or an in-flight draft.
    brief.pop("fps", None)
    goal = str(brief.get("goal", "short"))
    # Product intent supplies safe defaults. An explicit Source Mixer choice is
    # applied last, so changing an edit style can never erase the user's framing.
    if goal == "short":
        brief.setdefault("aspect", "9:16")
    elif goal == "youtube":
        brief["aspect"] = "16:9"
        brief["layout"] = "A"
    # A manual embedded-camera rectangle is an explicit single-source layout
    # choice and must survive YouTube's ordinary source-A default. Merely having
    # a detector suggestion is not enough; only the persisted manual candidate
    # plus the explicit setting activates this path.
    manual_embedded = _effective_embedded_candidate(project, None)
    if (
        manual_embedded is not None
        and not (project.get("sources") or {}).get("B")
        and str((project.get("settings") or {}).get("layout") or "") == "embedded_stack"
    ):
        brief["layout"] = "embedded_stack"
    explicit_layout = _explicit_source_layout(project)
    if explicit_layout is not None:
        brief["layout"] = explicit_layout
    elif default_reels_stack(project):
        brief["layout"] = "stacked"
    elif (project.get("sources") or {}).get("B"):
        # Streamer presets historically carried physical ``A`` defaults, which
        # silently hid a valid second source. Resolve those defaults through the
        # style's two-source policy and keep the result semantic so role swaps
        # remain meaningful.
        current_layout = str(brief.get("layout") or "auto")
        framing_policy = ((brief.get("style_profile") or {}).get("framing_policy") or {})
        if current_layout in {"A", "B"}:
            current_layout = str(framing_policy.get("second_source_layout") or "auto")
        if current_layout == "A":
            current_layout = "screen"
        elif current_layout == "B":
            current_layout = "camera"
        if current_layout not in SOURCE_MIXER_DEFAULT_LAYOUTS:
            current_layout = "auto"
        brief["layout"] = current_layout
    return brief


def _find_spoken_clips(context, project_id, store, settings, project, brief, transcript, first_pass):
    """Review only. Never authorize a draft or regenerate an existing edit."""
    from .podcast_windows import rank_windows, review_request, order_review
    from .story_candidates import source_identity_rows
    from .intelligence import _call_ollama_story_pass, _select_editor_model, _story_payload_fits_cap

    if first_pass is None or cloud_enabled(settings):
        raise ValueError("The project or AI connection changed. Check your source and try again.")
    segments = transcript.get("segments") or []
    if not segments:
        failure = (transcript.get("failure") or {}).get("message", "").lower()
        if any(token in failure for token in ("out of memory", "failed to allocate", "memoryerror", "bad_alloc")):
            raise ValueError("Speech recognition ran out of memory. Close other apps or select Lite mode and try again.")
        raise ValueError("No usable speech transcript. Check your audio, spoken language and local speech model.")
    request = {**brief, "fps": project_export_fps(project)}
    context.update(.78, "Finding complete exchanges in the transcript")
    rows = rank_windows(segments, request, context.check_cancelled)
    if not rows:
        raise ValueError("No complete speech section fits. Check the transcript or try a longer duration.")
    if len(rows) > 1 and brief.get("performance_mode") != "lite" and settings.ai.get("enabled", True):
        context.update(.89, "Comparing original sections with local Story AI")
        try:
            payload = review_request(segments, rows, _select_editor_model(settings, brief))
            if payload and _story_payload_fits_cap(payload, "lite"):
                result = _call_ollama_story_pass(settings, payload, 35, context.check_cancelled)
                rows = order_review(rows, result)
        except (StoryPlanningError, StoryAIUnavailableError):
            # A missing model or a malformed response cannot invalidate the original spans.
            pass
    context.checkpoint()
    options = {"source_segments": source_identity_rows(segments), "review_candidates": rows}
    saved = publish_failed_review(store, project_id, request, options, project["sources"]["A"].get("generation"),
                                  first_pass=first_pass, cancel_check=context.check_cancelled, commit=context.commit)
    items = saved["analysis"]["review_candidates"]["items"]
    return {"project_id": project_id, "review_only": True, "applied_to_timeline": False,
            "candidate_count": len(items), "revision": saved["revision"]}


def analyze_project(
    context: JobContext,
    project_id: str,
    store: ProjectStore,
    settings: Settings,
    brief_patch: dict[str, Any] | None = None,
    *,
    selection_variant: int = 0,
    source_mixer_patch: dict[str, Any] | None = None,
    experimental_plan_validation: dict[str, Any] | None = None,
    expected_project_revision: int | None = None,
    preserve_current_edit: bool = False,
    find_clips: bool = False,
) -> dict[str, Any]:
    context.checkpoint()
    project = store.load(project_id)
    if expected_project_revision is not None:
        if type(expected_project_revision) is not int or expected_project_revision < 1:
            raise ValueError("Reviewed project revision must be a positive integer.")
        if project.get("revision") != expected_project_revision:
            raise StoryBudgetError(
                "The project changed after request review. Review again; the current edit was kept.",
                {"kind": "instruction_review", "reason": "request_review_stale", "outcome": "stale_project",
                 "phase": "before_analysis", "applied_to_timeline": False, "completed_edit": False},
            )
    if experimental_plan_validation is not None:
        # Explicit internal validation-only entry, before settings, preprocessing
        # or cache commits. There is no UI/server caller or apply permission.
        if brief_patch or source_mixer_patch or selection_variant != 0:
            raise StoryBudgetError("Validation cannot be combined with editing changes; the existing edit was kept.",
                {"kind": "experimental_window_boundary", "outcome": "invalid_experimental_plan",
                 "reason": "mixed_validation_and_edit_request", "applied_to_timeline": False, "completed_edit": False})
        from .window_semantics import WindowSemanticRequest
        from .window_composition import WindowCompositionRequest
        from .window_evidence import WindowSourceState
        from .edit_windows import build_canonical_source
        payload = experimental_plan_validation
        if not isinstance(payload, dict) or set(payload) != {"editorial", "engine", "request", "brief"}:
            raise StoryBudgetError("Malformed experimental validation request; the existing edit was kept.",
                {"kind": "experimental_window_boundary", "outcome": "invalid_experimental_plan",
                 "reason": "malformed_validation_request", "applied_to_timeline": False, "completed_edit": False})
        request = payload["request"]
        composition = request.composition if isinstance(request, WindowSemanticRequest) else request
        if not isinstance(composition, WindowCompositionRequest):
            raise StoryBudgetError("Missing canonical validation context; the existing edit was kept.",
                {"kind": "experimental_window_boundary", "outcome": "invalid_experimental_plan",
                 "reason": "missing_canonical_validation_context", "applied_to_timeline": False, "completed_edit": False})
        expected = composition.state
        def current_window_state():
            context.check_cancelled()
            current = store.load(project_id)
            source = (current.get("sources") or {}).get("A") or {}
            analysis = current.get("analysis") or {}
            transcript = (analysis.get("transcript") or {}).get("segments")
            audio_offset = analysis.get("audio_timeline_offset")
            descriptor = expected.descriptor
            if (current.get("id") != expected.project_id or current.get("revision") != expected.revision
                    or descriptor.asset_id != "primary:A" or descriptor.asr_origin_seconds != 0.
                    or source.get("generation") != descriptor.asset_version
                    or source.get("duration") != descriptor.asset_duration or not isinstance(transcript, list)
                    or analysis.get("audio_source") != "A" or type(audio_offset) not in (int, float)
                    or not math.isfinite(audio_offset) or audio_offset != 0.
                    or build_canonical_source(transcript, descriptor).fingerprint != composition.source.fingerprint):
                raise ValueError("Current primary source/project/transcript differs from experimental snapshot")
            return WindowSourceState(current["id"], current["revision"], descriptor)
        # A live, unchanged cached transcript is mandatory; no ASR/media probe to
        # make this validation pass. Unsupported origins/assets remain blocked.
        current_rows = (((project.get("analysis") or {}).get("transcript") or {}).get("segments"))
        validate_experimental_plan_result(context, payload["editorial"], payload["engine"],
            transcript_segments=current_rows, settings=settings, brief=payload["brief"], request=request,
            read_current=current_window_state, fps=project_export_fps(project))
    prior_analysis = project.get("analysis")
    if isinstance(prior_analysis, dict):
        prior_engine = str(prior_analysis.get("engine") or "")
        validate_experimental_plan_result(context, prior_analysis, prior_engine)
        validate_experimental_plan_result(context, prior_analysis.get("editorial_cache"), prior_engine)
    require_tracks_unlocked(project)
    # Commit the requested settings together with the completed draft. A failed
    # refinement must not change the settings used by the existing edit/export.
    staged_brief = copy.deepcopy(brief_patch) if brief_patch else None
    original_settings = copy.deepcopy(project.get("settings") or {})
    if brief_patch:
        context.checkpoint()
        project.setdefault("settings", {}).update(staged_brief)
    manual_input_fingerprint = stable_fingerprint("director-manual-input", project.get("manual") or {})
    initial_source_generations = {slot:(project.get("sources", {}).get(slot) or {}).get("generation")
                                  for slot in ("A", "B")}
    if source_mixer_patch:
        project.setdefault("manual", {}).setdefault("source_mixer", {}).update(source_mixer_patch)

    def proposed_inputs(latest: dict[str, Any]) -> dict[str, Any]:
        if not staged_brief and not source_mixer_patch:
            return latest
        current_settings = latest.get("settings") or {}
        if any(current_settings.get(key) != original_settings.get(key) for key in staged_brief or {}):
            raise RuntimeError("project_changed_during_analysis")
        candidate = copy.deepcopy(latest)
        candidate.setdefault("settings", {}).update(staged_brief or {})
        if source_mixer_patch:
            candidate.setdefault("manual", {}).setdefault("source_mixer", {}).update(source_mixer_patch)
        return candidate
    source_a = _source_path(store, project, "A")
    source_b = _source_path(store, project, "B") if project.get("sources", {}).get("B") else None
    duration = float(project["sources"]["A"]["duration"])
    analysis_audio_slot = _analysis_audio_slot(project)
    analysis_screen_slot = _analysis_screen_slot(project)
    analysis_source = source_b if analysis_audio_slot == "B" and source_b is not None else source_a
    analysis_source_info = project.get("sources", {}).get(analysis_audio_slot) or project["sources"]["A"]
    analysis_source_duration = max(0.0, _finite_number(analysis_source_info.get("duration"), duration))
    transcription_duration = _transcription_duration(analysis_source_info, analysis_source_duration)
    local_story = not cloud_enabled(settings)
    brief = _effective_brief(project, local_story=local_story)
    # Pin the original and the starting revision before analysis. An interrupted
    # review must not rebind to later footage, settings, or a retained edit.
    first_pass_review = None
    if brief.get("goal", "short") == "short" and source_b is None and project.get("draft") is None:
        try:
            first_pass_review = (project["revision"], source_review_media_identity(project, store.project_dir(project_id)))
        except (KeyError, ValueError, OSError):
            pass

    if find_clips:
        from .review_candidates import require_supported
        from .transcription_adapter import engine as speech_engine
        require_supported(project)
        if (not first_pass_review or not local_story or speech_engine(settings) not in {"local", "legacy"}
                or brief.get("edit_style", "smart") not in ("smart", "talking_clips", "podcast_interview")
                or brief.get("output_count", 1) != 1 or brief.get("instruction") or brief.get("source_context")
                or preserve_current_edit or selection_variant or source_mixer_patch or analysis_audio_slot != "A"):
            raise ValueError("Find clips requires local speech and a new single-source Short without custom instructions.")
    # Reject only provable request conflicts before ASR/vision/model work. The
    # request stays verbatim, and an unsuccessful refinement does not alter the
    # settings or edit that the user already has.
    instruction_contract = assert_instruction_contract(brief)
    preserve_source_continuity = explicit_source_continuity_requested(brief)
    explicit_source_layout = _explicit_source_layout(project)
    pace = str(brief.get("pace", "balanced"))
    goal = str(brief.get("goal", "short"))
    target_duration = clamp(float(brief.get("target_duration", 60)), 8.0, max(8.0, duration))
    duration_bounds = effective_duration_bounds(brief, duration) if goal == "short" else None
    if duration_bounds:
        upper = float(duration_bounds["maximum_seconds"])
        target_duration = min(upper, duration) if duration_bounds["explicit"] else clamp(upper, 8.0, max(8.0, duration))

    performance_mode = str(brief.get("performance_mode") or settings.ai.get("performance_mode", "auto"))
    spoken_language = str(brief.get("spoken_language") or project.get("language") or "auto")
    policy = audio_policy(brief.get("audio_cleanup"))
    if goal == "youtube" and brief.get("edit_style") != "clean_vod":
        # YouTube adjusts pause timing, but audio_policy already defaults to
        # Shorten and must keep an explicit Keep or Remove selection.
        # Per-range gain automation is disabled without speech evidence; final
        # normalization remains safe and lightweight.
        policy.update({
            "silence_min_seconds": min(float(policy.get("silence_min_seconds", 0.75)), 0.65),
            "silence_keep_seconds": min(float(policy.get("silence_keep_seconds", 0.30)), 0.24),
            "max_remove_ratio": max(float(policy.get("max_remove_ratio", 0.28)), 0.92),
            "quiet_action": "keep",
            "loud_action": "keep",
            "normalize": True,
        })
    # The explainer style is defined by transcript cleanup (fillers, false
    # starts, repeated takes), so it always needs speech evidence.
    youtube_cleanup_only = bool(
        goal == "youtube"
        and not str(brief.get("instruction") or "").strip()
        and str(brief.get("edit_style") or "") != "youtube_explainer"
    )
    youtube_needs_transcript = bool(brief.get("captions") or brief.get("burn_captions"))
    auto_reframe_enabled = project.get("settings", {}).get("auto_reframe", True) is not False
    need_vision = bool(
        goal == "short"
        and str(brief.get("aspect", "9:16")) in {"9:16", "1:1", "4:5"}
        # With one source, vision is also advisory embedded-camera discovery.
        # It must not disappear merely because a streamer style disables crop
        # auto-reframing. Two-source projects still respect that performance flag.
        and (auto_reframe_enabled or not source_b)
    ) or str(brief.get("layout", "auto")) == "embedded_stack"
    sample_map = settings.raw.get("vision_samples", {}) if isinstance(settings.raw.get("vision_samples", {}), dict) else {}
    vision_mode = performance_mode if performance_mode in {"lite", "balanced", "quality"} else "lite"
    vision_samples = normalized_vision_sample_count(
        sample_map.get(vision_mode),
        8 if vision_mode == "lite" else 14,
    )
    prepared_vision = (((project.get("pre_analysis") or {}).get("vision") or {}).get("A"))
    source_generation = str((project.get("sources", {}).get("A") or {}).get("generation") or "")
    prepared_vision_is_current = _prepared_vision_is_reusable(
        prepared_vision,
        source_generation,
        vision_samples,
    )
    # Selecting the embedded layout accepts the displayed preparation crop. A
    # higher-sample Director pass may refine detection, but must not erase that
    # choice. Only current-source geometry from the trusted detector qualifies.
    accepted_prepared_embedded = (
        select_embedded_candidate(None, prepared_vision)
        if not source_b
        and str(brief.get("layout")) == "embedded_stack"
        and _prepared_vision_is_reusable(prepared_vision, source_generation, 0)
        else None
    )

    def resolve_source_vision() -> dict[str, Any]:
        if prepared_vision_is_current:
            context.checkpoint("Reusing embedded-camera detection")
            return copy.deepcopy(prepared_vision)
        context.update(max(0.50, float(context.job.progress)), "Finding the speaker and framing")
        result = analyze_faces_and_embedded_camera(
            source_a,
            duration,
            progress=lambda value, message: context.update(0.50 + value * 0.07, message),
            samples=vision_samples,
            cancel_check=context.check_cancelled,
        )
        context.checkpoint()
        return {**result, "sample_count": vision_samples, "profile": vision_mode}

    cached_analysis = project.get("analysis") if isinstance(project.get("analysis"), dict) else None
    context.checkpoint()
    cache_brief = copy.deepcopy(brief)
    cache_fingerprints = build_analysis_cache_fingerprints(
        project,
        settings,
        cache_brief,
        {"A": source_a, "B": source_b},
    )
    try:
        normalized_selection_variant = max(0, int(selection_variant))
    except (TypeError, ValueError, OverflowError):
        normalized_selection_variant = 0
    selection_seed = stable_fingerprint(
        "director-selection",
        {
            "strategy": SELECTION_STRATEGY_VERSION,
            "source": cache_fingerprints.get("source"),
            "story": cache_fingerprints.get("story"),
            "variant": normalized_selection_variant,
        },
    )
    cached_fingerprints = cached_analysis.get("cache_fingerprints") if cached_analysis else None
    source_cache_matches = bool(
        cached_analysis
        and cache_fingerprints_match(cached_fingerprints, cache_fingerprints, ("pipeline", "source"))
    )
    sync: dict[str, Any] | None = None
    scenes_b: list[float] = []
    source_b_warning: str | None = None
    manual_sync_offset = _manual_sync_offset(project)
    source_tracks = (project.get("manual") or {}).get("source_tracks")
    if source_b and isinstance(source_tracks, dict) and "B" in source_tracks:
        # Independently edited B clips already have explicit local media times.
        # Re-measuring sync would silently change Restore's default mapping and
        # caption analysis coordinates. Freeze that base until the track resets.
        sync = {"offset": source_sync_offset(project), "confidence": 1.0, "method": "source_tracks"}
    elif source_b and manual_sync_offset is not None:
        sync = {"offset": round(manual_sync_offset, 3), "confidence": 1.0, "method": "manual"}
    elif (
        source_b
        and source_cache_matches
        and isinstance((cached_analysis or {}).get("sync"), dict)
        # Resetting a manual offset to Auto must actually measure again; carrying
        # forward a cached manual value would make the reset button ineffective.
        and str(((cached_analysis or {}).get("sync") or {}).get("method") or "") not in {"manual", "source_tracks"}
    ):
        sync = copy.deepcopy(cached_analysis.get("sync"))
    elif source_b and (analysis_audio_slot == "B" or analysis_screen_slot == "B"):
        if project["sources"]["A"].get("has_audio") and (project["sources"].get("B") or {}).get("has_audio"):
            context.update(0.01, "Synchronizing the selected audio and screen sources")
            try:
                sync = synchronize_sources(
                    source_a,
                    source_b,
                    settings,
                    progress=lambda value, message: context.update(0.01 + value * 0.02, message),
                    cancel_check=context.check_cancelled,
                )
            except JobCancelled:
                raise
            except Exception as exc:
                source_b_warning = f"Could not auto-sync source B audio: {type(exc).__name__}: {exc}"
        if not sync:
            sync = {"offset": 0.0, "confidence": 0.0, "method": "fallback"}
    sync = _safe_automatic_sync(sync)
    analysis_timeline_offset = _finite_number((sync or {}).get("offset"), 0.0) if analysis_audio_slot == "B" else 0.0
    reusable_context = bool(
        cached_analysis
        and str(cached_analysis.get("audio_source") or "A").upper() == analysis_audio_slot
        and abs(_finite_number(cached_analysis.get("audio_timeline_offset"), 0.0) - analysis_timeline_offset) < 0.0005
        and cached_analysis.get("transcript") is not None
        and cached_analysis.get("scenes") is not None
        and cache_fingerprints_match(
            cached_fingerprints,
            cache_fingerprints,
            ("pipeline", "source", "transcript", "scenes"),
        )
    )
    reusable_vision = bool(
        reusable_context
        and cached_analysis
        and isinstance(cached_analysis.get("vision"), dict)
        and cached_analysis.get("vision", {}).get("available") is True
        and cached_analysis.get("vision", {}).get("version") == VISION_ANALYSIS_VERSION
        and cache_fingerprints_match(cached_fingerprints, cache_fingerprints, ("vision",))
    )
    reusable_story = bool(
        reusable_context
        and cached_analysis
        and cached_analysis.get("story_hierarchy")
        and cache_fingerprints_match(cached_fingerprints, cache_fingerprints, ("story",))
    )
    transcription_warning: str | None = None
    requested_threshold = policy.get("silence_threshold_dbfs")
    if reusable_context:
        context.update(0.05, "Reusing transcript and visual context")
        if source_b_warning is None:
            source_b_warning = next(
                (
                    str(item.get("message"))
                    for item in cached_analysis.get("warnings") or []
                    if isinstance(item, dict) and item.get("type") == "source_b" and item.get("message")
                ),
                None,
            )
        transcript, cached_transcript_changed = _normalize_transcript(
            copy.deepcopy(cached_analysis.get("transcript") or {}),
            spoken_language,
            duration,
        )
        if cached_transcript_changed:
            transcription_warning = "Cached transcription contained incomplete data and was safely normalized."
        scenes_a = list((cached_analysis.get("scenes") or {}).get("A") or [])
        vision = copy.deepcopy(cached_analysis.get("vision") or {})
        if not need_vision:
            vision = {}
        cached_audio = copy.deepcopy(cached_analysis.get("audio") or {"available": False, "ranges": {}, "summary": {}})
        cached_threshold = (cached_audio.get("summary") or {}).get("silence_threshold_dbfs")
        threshold_changed = requested_threshold is not None and (
            cached_threshold is None or abs(float(cached_threshold) - float(requested_threshold)) > 0.15
        )
        if threshold_changed and analysis_source_info.get("has_audio"):
            context.update(0.08, "Applying your silence threshold")
            try:
                threshold_transcript_segments = transcript.get("segments", [])
                if analysis_audio_slot == "B":
                    threshold_transcript_segments = _map_transcript_to_timeline(
                        transcript,
                        -analysis_timeline_offset,
                        analysis_source_duration,
                    ).get("segments", [])
                sound_profile = analyze_audio(
                    analysis_source, settings, analysis_source_duration,
                    progress=lambda value, message: context.update(0.08 + value * 0.13, message),
                    transcript_segments=threshold_transcript_segments,
                    silence_threshold_dbfs=float(requested_threshold),
                    cancel_check=context.check_cancelled,
                )
                if analysis_audio_slot == "B":
                    sound_profile = _map_audio_profile_to_timeline(sound_profile, analysis_timeline_offset, duration)
            except JobCancelled:
                raise
            except Exception as exc:
                sound_profile = cached_audio
                sound_profile["warning"] = f"{type(exc).__name__}: {exc}"
        else:
            sound_profile = cached_audio
    else:
        context.update(0.03, "Measuring sound")
        try:
            sound_profile = analyze_audio(
                analysis_source, settings, analysis_source_duration,
                progress=lambda value, message: context.update(0.03 + value * 0.16, message),
                silence_threshold_dbfs=float(requested_threshold) if requested_threshold is not None else None,
                cancel_check=context.check_cancelled,
            ) if analysis_source_info.get("has_audio") else {"available": False, "ranges": {}, "summary": {}}
            if analysis_audio_slot == "B":
                sound_profile = _map_audio_profile_to_timeline(sound_profile, analysis_timeline_offset, duration)
        except JobCancelled:
            raise
        except Exception as exc:
            sound_profile = {"available": False, "ranges": {}, "summary": {}, "warning": f"{type(exc).__name__}: {exc}"}

        if youtube_cleanup_only and not youtube_needs_transcript:
            # A normal YouTube cleanup does not need a language model at all.
            # Audio evidence is enough to remove dead air while preserving content.
            context.update(0.28, "Keeping the original YouTube structure")
            transcript = {"language": spoken_language if spoken_language != "auto" else "unknown", "segments": [], "words": [], "text": ""}
            scenes_a = []
            vision = resolve_source_vision() if need_vision else {}
        else:
            context.update(0.20, "Understanding speech" if not youtube_cleanup_only else "Transcribing captions without changing the story")
            transcript, transcription_warning = _transcribe_safely(
                analysis_source,
                settings,
                language=spoken_language,
                progress=lambda value, message: context.update(0.20 + value * 0.24, message),
                performance_mode=performance_mode,
                duration=transcription_duration,
                cancel_check=context.check_cancelled,
            )
            if analysis_audio_slot == "B":
                transcript = _map_transcript_to_timeline(transcript, analysis_timeline_offset, duration)
            context.checkpoint()
            sound_profile = protect_silence_ranges_from_speech(sound_profile, transcript.get("segments", []))
            sound_profile = constrain_gain_ranges_to_speech(sound_profile, transcript.get("segments", []))
            need_scenes = bool(source_b) and goal != "youtube"
            context.update(0.45, "Checking visual structure")
            scenes_a = detect_scenes(source_a, settings, cancel_check=context.check_cancelled) if need_scenes else []
            context.checkpoint()
            if need_vision:
                vision = resolve_source_vision()
            else:
                vision = {}

    # Vision semantics are versioned independently from transcript/audio caches.
    # Refresh only this cheap sampled analysis for legacy or failed profiles.
    # A detector failure must not survive a repaired runtime through the cache.
    if reusable_context and need_vision and not reusable_vision:
        context.update(max(0.45, float(context.job.progress)), "Refreshing speaker and framing detection")
        vision = resolve_source_vision()
    if accepted_prepared_embedded is not None:
        vision = {**vision, "embedded_camera": accepted_prepared_embedded}
    camera_warning = (
        "Automatic camera detection could not run. Review the camera layout manually; "
        "check the source video and detector before retrying."
        if need_vision and vision.get("available") is not True else None
    )

    transcript_quality = transcript_quality_report(transcript)
    transcription_attempts = [_transcription_attempt(transcript, transcription_warning)]
    edit_style = str(brief.get("edit_style") or "smart")
    semantic_transcript_required = goal in {"short", "podcast"} or (goal == "youtube" and not youtube_cleanup_only)
    transcript_upgraded = False
    transcript_fallback: dict[str, Any] | None = None
    nonverbal_highlights = False
    audio_cleanup_fallback = False
    can_degrade_without_semantics = goal in {"short", "youtube", "clean"}
    skip_upgrade_for_sparse_source = can_degrade_without_semantics and _clearly_sparse_transcript(transcript_quality)
    if semantic_transcript_required and not transcript_quality["usable_for_story"] and not skip_upgrade_for_sparse_source:
        upgrade_warning: str | None = None
        upgrade_mode, retry_language = _transcript_upgrade_request(
            performance_mode, spoken_language, transcript, transcript_quality,
        )
        from .transcription_adapter import engine as transcription_engine
        speech_engine = transcription_engine(settings)
        local_speech = speech_engine == "local" or (speech_engine == "legacy" and not cloud_enabled(settings))
        if local_speech and cuda_available(settings) and upgrade_mode:
            retry_start = max(0.20 if reusable_context else 0.44, float(context.job.progress))
            retry_span = max(0.005, 0.575 - retry_start)
            context.update(retry_start, "Improving a low-confidence transcript on GPU")
            upgraded, upgrade_warning = _transcribe_safely(
                analysis_source,
                settings,
                language=retry_language,
                progress=lambda value, message: context.update(retry_start + value * retry_span, message),
                performance_mode=upgrade_mode,
                duration=transcription_duration,
                cancel_check=context.check_cancelled,
            )
            if analysis_audio_slot == "B":
                upgraded = _map_transcript_to_timeline(upgraded, analysis_timeline_offset, duration)
            upgraded_quality = transcript_quality_report(upgraded)
            transcription_attempts.append(_transcription_attempt(upgraded, upgrade_warning))
            if upgraded_quality["usable_for_story"]:
                transcript = upgraded
                transcript_quality = upgraded_quality
                transcript_upgraded = True
                transcription_warning = upgrade_warning or transcription_warning
                sound_profile = protect_silence_ranges_from_speech(sound_profile, transcript.get("segments", []))
                sound_profile = constrain_gain_ranges_to_speech(sound_profile, transcript.get("segments", []))

    try:
        _assert_transcript_complete(transcript_quality)
    except StoryPlanningError as exc:
        # Retain the cause before the gate aborts analysis. Keep this separate
        # from reusable analysis/drafts so failed speech can never enter a story
        # and a concurrent manual edit is not overwritten. No speech text/keys.
        context.check_cancelled()
        diagnostic_id = re.sub(r"[^a-zA-Z0-9_-]", "_", str(context.job.id))
        diagnostic_path = store.project_dir(project_id) / "analysis-diagnostics" / f"transcription-{diagnostic_id}.json"
        try:
            atomic_write_json(diagnostic_path, {
                "version": 1, "job_id": context.job.id, "stage": "transcription_gate",
                "audio_source": analysis_audio_slot,
                "source_duration": analysis_source_duration,
                "audio_duration": transcription_duration,
                "requested_language": spoken_language,
                "requested_performance_mode": performance_mode,
                "quality": transcript_quality, "attempts": transcription_attempts,
            })
        except OSError as diagnostic_error:
            exc.add_note(f"Could not retain local transcription diagnostics: {diagnostic_error}")
        raise
    if not transcript_quality["usable_for_story"] and not (goal == "youtube" and youtube_cleanup_only):
        reasons = list(transcript_quality.get("reasons") or ["unusable_transcript"])
        if goal == "short":
            # A Short can still be selected honestly from measured RMS/peaks and
            # scene changes. This is a usable draft, not a fabricated Storyline.
            nonverbal_highlights = True
            fallback_kind = "audio_visual_highlights"
        elif goal in {"youtube", "clean"}:
            # Preserve chronology and use only defensible audio cleanup when the
            # requested story or cleanup transcript is not trustworthy.
            audio_cleanup_fallback = True
            youtube_cleanup_only = goal == "youtube"
            fallback_kind = "audio_cleanup"
        else:
            detail = f" ({', '.join(reasons)})"
            raise StoryPlanningError(
                "This edit style needs reliable speech before CUTROOM can select a conversation without guessing"
                f"{detail}. Choose the exact spoken language and Quality mode, then retry.",
                {"outcome": "technical_error", "reason": "unreliable_transcription", "applied_to_timeline": False},
            )

        detected_language = str(transcript.get("detected_language") or transcript.get("language") or "unknown")
        explicit_language = str(spoken_language or "auto")
        fallback_language = (
            explicit_language
            if explicit_language not in {"", "auto", "unknown"}
            else language_from_text(
                f"{project.get('name') or ''} {brief.get('instruction') or ''}",
                "en",
            )
        )
        transcript_fallback = {
            "type": "transcript_fallback",
            "message": (
                "No reliable speech was found. CUTROOM used measured audio and visual evidence without "
                "claiming a Storyline or burning untrusted captions."
            ),
            "reasons": reasons,
            "fallback": fallback_kind,
            "detected_language": detected_language,
            "speech_ratio": transcript_quality.get("speech_ratio"),
            "edit_style": edit_style,
        }
        # Do not let hallucinated words affect cuts, language, captions or exports.
        transcript = {
            **transcript,
            "detected_language": detected_language,
            "language": fallback_language,
            "language_probability": 0.0,
            "segments": [],
            "words": [],
            "text": "",
            "discarded_quality": copy.deepcopy(transcript_quality),
        }

    if nonverbal_highlights and not scenes_a:
        context.update(max(0.55, float(context.job.progress)), "Finding visual cuts for non-verbal highlights")
        try:
            scenes_a = detect_scenes(source_a, settings, cancel_check=context.check_cancelled)
        except JobCancelled:
            raise
        except Exception:
            scenes_a = []
        context.checkpoint()

    language = transcript.get("language")
    if not language or language == "unknown":
        language = language_from_text(transcript.get("text", ""), "en")
    brief["language"] = language
    if (
        vision.get("focus_safe") is True
        and vision.get("focus")
        and project.get("settings", {}).get("auto_reframe", True)
        and _effective_embedded_candidate(project, vision) is None
    ):
        project.setdefault("manual", {}).setdefault("crop", {}).setdefault("A", {}).update(vision["focus"])

    # Gameplay vision: sampled windows rated by the local Story model's image
    # support. Reused while the source and model are unchanged; it changes the
    # Story input, so cached story decisions are reused only with equal evidence.
    visual_source = source_b if analysis_screen_slot == "B" else source_a
    visual_duration = max(0.0, _finite_number(project["sources"][analysis_screen_slot].get("duration"), duration))
    visual_offset = _finite_number((sync or {}).get("offset")) if analysis_screen_slot == "B" else 0.0
    # Sound is already in A's edit clock; sampling B needs B-local times.
    visual_sound = (_map_audio_profile_to_timeline(sound_profile, -visual_offset, visual_duration)
                    if analysis_screen_slot == "B" else sound_profile)
    if find_clips:
        visual_moments, visual_plan, visual_computed, visual_warning = {}, {}, False, None
    else:
        visual_moments, visual_plan, visual_computed, visual_warning = _resolve_visual_moments(
            context, settings, brief, cached_analysis, cache_fingerprints.get("source"),
            visual_source, visual_duration, visual_sound,
            source_slot=analysis_screen_slot, timeline_offset=visual_offset, timeline_duration=duration,
        )
    # The user's screen corrections (for example a camera feed the model read as a
    # fight) win over the model; the cached model answers stay untouched.
    visual_timeline = VisualTimeline(apply_visual_overrides(
        visual_moments, (project.get("manual") or {}).get("visual_overrides")))
    gameplay_route = _gameplay_moments_route(
        brief, goal, visual_moments if visual_timeline else None, nonverbal_highlights,
    )
    visual_key = visual_moments.get("cache_key") if visual_timeline else None
    if visual_key:
        cache_fingerprints["visual_moments"] = visual_key
    visual_inputs_match = (cached_fingerprints or {}).get("visual_moments") == visual_key
    reusable_story = reusable_story and visual_inputs_match

    # A measured "video map" (speaker turns, sound events, topics, shot rhythm)
    # gives Story advisory structure. It is cached with the transcript.
    video_map = None
    if not find_clips and not (goal == "youtube" and youtube_cleanup_only):
        video_map = _resolve_video_map(
            context, settings, cached_analysis, cache_fingerprints,
            segments=(transcript or {}).get("segments", []) if isinstance(transcript, dict) else [],
            duration=duration, audio_path=analysis_source, audio_slot=analysis_audio_slot,
            audio_offset=analysis_timeline_offset, scenes=scenes_a, vision=vision,
        )
        if _attach_video_map_to_local_story(brief, video_map, local_story=local_story):
            # A new map changes local Story advice, including same-time text
            # corrections. Do not borrow a hierarchy built without that map.
            previous_map = (cached_analysis or {}).get("video_map")
            reusable_story = bool(reusable_story and isinstance(previous_map, dict)
                                  and previous_map.get("cache_key") == video_map.get("cache_key"))

    # Persist the expensive reusable context before Story AI starts. If a local
    # model fails or CUTROOM closes during a later pass, retrying can reuse the
    # transcript/audio/vision instead of processing a long recording again.
    if (
        not reusable_context
        or (need_vision and not reusable_vision)
        or transcript_upgraded
        or visual_computed
    ) and not project.get("draft"):
        context_snapshot = {
            "cache_fingerprints": cache_fingerprints,
            "audio_source": analysis_audio_slot,
            "audio_timeline_offset": round(analysis_timeline_offset, 3),
            "transcript": copy.deepcopy(transcript),
            "transcript_quality": copy.deepcopy(transcript_quality),
            "segments": copy.deepcopy(transcript.get("segments", [])),
            "story_beats": [],
            "story_hierarchy": None,
            "audio": copy.deepcopy(sound_profile),
            "silences": copy.deepcopy(sound_profile.get("ranges", {}).get("silence", [])),
            "scenes": {"A": copy.deepcopy(scenes_a), "B": []},
            "sync": copy.deepcopy(sync),
            "vision": copy.deepcopy(vision),
            "visual_moments": copy.deepcopy(visual_moments) if visual_timeline else None,
            "thumbnails": {"A": []},
            "waveform": None,
            "engine": "context_cache",
            "status": "context_ready",
            "warnings": (
                ([{"type": "transcription", "message": transcription_warning}] if transcription_warning else [])
                + ([{"type": "camera_detection", "message": camera_warning}] if camera_warning else [])
                + ([copy.deepcopy(transcript_fallback)] if transcript_fallback else [])
                + ([{
                    "type": "nonverbal_highlights",
                    "message": "No clear speech was detected; highlights use measured audio activity and visual cuts.",
                }] if nonverbal_highlights and not transcript_fallback else [])
                + ([{"type": "source_b", "message": source_b_warning}] if source_b_warning else [])
            ),
        }

        def commit_context(latest: dict[str, Any]) -> None:
            if latest.get("draft"):
                return
            proposed = proposed_inputs(latest)
            if stable_fingerprint("director-manual-input", latest.get("manual") or {}) != manual_input_fingerprint:
                raise RuntimeError("project_changed_during_analysis")
            latest_brief = _effective_brief(proposed, local_story=local_story)
            latest_paths: dict[str, Path | None] = {}
            for slot in ("A", "B"):
                latest_source = proposed.get("sources", {}).get(slot)
                latest_paths[slot] = (
                    store.project_dir(project_id) / latest_source["relative_path"]
                    if latest_source and latest_source.get("relative_path")
                    else None
                )
            latest_fingerprints = build_analysis_cache_fingerprints(proposed, settings, latest_brief, latest_paths)
            if not cache_fingerprints_match(
                latest_fingerprints,
                cache_fingerprints,
                ("pipeline", "source", "transcript", "scenes", "vision"),
            ):
                raise RuntimeError("project_changed_during_analysis")
            latest["analysis"] = copy.deepcopy(context_snapshot)

        context.checkpoint()
        saved_context = store.update(project_id, commit_context)
        if first_pass_review is not None:
            old_revision, identity = first_pass_review
            revision = saved_context["revision"]
            first_pass_review = (revision, identity) if revision == old_revision + 1 else None

    if find_clips:
        return _find_spoken_clips(context, project_id, store, settings, project, brief, transcript, first_pass_review)

    story_start = max(0.58, float(context.job.progress))
    context.update(story_start, "Understanding the story")
    story_beats: list[dict[str, Any]] = []
    story_hierarchy: dict[str, Any] | None = None
    model_selection: dict[str, Any] | None = None
    planner_warnings: list[dict[str, str]] = []
    # The user's caption corrections fix what was said; editorial decisions read
    # the corrected words while the stored transcription stays as transcribed.
    editorial_source, _ = apply_corrections(transcript, caption_corrections(project))
    normalized_editorial_transcript, _ = _normalize_transcript(editorial_source, spoken_language, duration)
    editorial_transcript_fingerprint = stable_fingerprint(
        "director-editorial-transcript", normalized_editorial_transcript["segments"],
    )
    cached_editorial = (cached_analysis or {}).get("editorial_cache")
    # A full decision cache also reuses its critic. Old reviews must be checked
    # again on an explicit rebuild, without invalidating ASR/chapter context.
    reusable_editorial = bool(
        reusable_context
        and not transcript_upgraded
        and isinstance(cached_editorial, dict)
        and isinstance(cached_editorial.get("decision"), dict)
        and cached_editorial["decision"].get("editorial_authority") != EXTRACTIVE_ROUGH_CUT_AUTHORITY
        and not cached_editorial["decision"].get("extractive_requirements")
        and isinstance((cached_analysis or {}).get("segments"), list)
        and (
            goal != "short" or not (cached_editorial["decision"].get("story_requirements")
                 or str((cached_analysis or {}).get("engine") or "").endswith("_hierarchical_story"))
            or (_semantic_mapping_is_verified(cached_editorial["decision"])
                and _cached_source_story_evidence_is_verified(
                    cached_editorial["decision"], normalized_editorial_transcript["segments"],
                    ((brief.get("style_profile") or {}).get("selection_policy") or {})))
        )
        and (
            cached_editorial.get("review_contract") == CRITIC_REVIEW_CONTRACT
            or (
                not (cached_analysis or {}).get("story_hierarchy")
                and not str((cached_analysis or {}).get("engine") or "").endswith("_hierarchical_story")
            )
        )
        and cached_editorial.get("transcript_fingerprint") == editorial_transcript_fingerprint
        and cache_fingerprints_match(cached_fingerprints, cache_fingerprints, ("story",))
        and visual_inputs_match
    )
    if goal in {"short", "podcast"} and not transcript.get("segments") and not nonverbal_highlights:
        detail = f" ({transcription_warning})" if transcription_warning else ""
        raise StoryPlanningError("Story AI needs a usable transcript before it can understand and edit the recording." + detail,
                                 {"outcome": "technical_error", "reason": "unusable_transcription", "applied_to_timeline": False})
    if nonverbal_highlights:
        segments = []
        decision = {
            "keep_ids": [],
            "remove_ids": [],
            "highlight_ids": [],
            "title": "היילייטים מהסטרים" if language == "he" else "Stream highlights",
            "summary": (
                "העריכה נבנתה מרגעי האודיו והמעברים החזקים ביותר, ללא המצאת תמלול."
                if language == "he"
                else "Built from the strongest measured audio moments and visual transitions, without inventing a transcript."
            ),
            "opening_id": None,
            "closing_id": None,
        }
        engine = "audio_visual_highlights"
    elif gameplay_route:
        # A game recording: the Short is built from what happens on screen. The
        # transcript stays for captions and phrase-safe boundaries, but the
        # game's dialogue is not treated as the creator's story.
        segments = copy.deepcopy(normalized_editorial_transcript["segments"])
        decision = {
            "keep_ids": [],
            "remove_ids": [],
            "highlight_ids": [],
            "title": "רגעים מהמשחק" if language == "he" else "Gameplay highlights",
            "summary": None,
            "opening_id": None,
            "closing_id": None,
        }
        engine = "gameplay_moments"
    elif audio_cleanup_fallback or (goal == "youtube" and youtube_cleanup_only):
        segments = list(transcript.get("segments", []))
        decision = {
            "keep_ids": [item.get("id") for item in segments if item.get("id")],
            "remove_ids": [],
            "highlight_ids": [],
            "title": project.get("name") or "YouTube cleanup",
            "summary": (
                (
                    "לא נמצא דיבור אמין, לכן CUTROOM שמרה על הסדר וניקתה רק שקט שנמדד — ללא Storyline או כתוביות מומצאות."
                    if language == "he"
                    else "No reliable speech was found, so CUTROOM preserved chronology and removed only measured dead air without inventing a Storyline or captions."
                )
                if audio_cleanup_fallback
                else "Kept the original structure and removed only measured dead air."
            ),
            "opening_id": segments[0].get("id") if segments else None,
            "closing_id": segments[-1].get("id") if segments else None,
        }
        engine = "audio_cleanup"
    elif reusable_editorial:
        # A chapter cache only saves summarization: invoking the planner still
        # runs several model passes. An unchanged edit/variation can reuse the
        # complete decision too, provided the brief and corrected transcript
        # both match. Manual timeline choices are applied below to this base.
        context.checkpoint("Reusing the existing story decisions")
        segments = copy.deepcopy(cached_analysis["segments"])
        decision = copy.deepcopy(cached_editorial["decision"])
        story_beats = copy.deepcopy(cached_analysis.get("story_beats") or [])
        story_hierarchy = copy.deepcopy(cached_analysis.get("story_hierarchy"))
        model_selection = copy.deepcopy(cached_analysis.get("model_selection") or (story_hierarchy or {}).get("model_selection"))
        planner_warnings = copy.deepcopy(cached_analysis.get("planner_warnings") or [])
        engine = str(cached_analysis.get("engine") or "deterministic")
    else:
        source_search_binding = {
            "fingerprints": {key: cache_fingerprints.get(key) for key in ("pipeline", "source", "transcript", "scenes", "vision")},
            "generations": {slot: (project.get("sources", {}).get(slot) or {}).get("generation") for slot in ("A", "B")},
        }
        try:
            with story_search_source_context(source_search_binding):
                editorial, engine = _plan_edit_with_cancel(
                    context,
                    normalized_editorial_transcript["segments"],
                    settings,
                    brief,
                    progress=lambda value, message: context.update(story_start + value * max(0.005, 0.76 - story_start), message),
                    story_cache=(cached_analysis.get("story_hierarchy") if reusable_story and cached_analysis else None),
                    visual_moments=visual_moments if visual_timeline else None,
                )
        except (StoryPlanningError, StoryAIUnavailableError) as error:
            options = error.diagnostic.get("passage_options") or {}
            if isinstance(options, dict) and options.get("review_candidates"):
                context.checkpoint()
                try:
                    review_only = error.diagnostic.get("source_review_only") is True
                    if review_only and first_pass_review is None:
                        raise ValueError("No unchanged first-pass project is available for source review.")
                    prepared = publish_failed_review(
                        store, project_id,
                        {**brief, "fps": project_export_fps(project)} if review_only else brief,
                        options, source_search_binding["generations"]["A"],
                        first_pass=first_pass_review if review_only else None,
                        cancel_check=context.check_cancelled if review_only else None,
                    )
                    error.diagnostic["review_candidate_count"] = len(prepared["analysis"]["review_candidates"]["items"])
                    error.diagnostic["review_available"] = True
                except JobCancelled:
                    raise
                except (ValueError, KeyError, TypeError, OSError, RuntimeError):
                    # Preparation cannot modify the timeline, accept the
                    # selection, or change the original Story failure.
                    error.diagnostic["review_available"] = False
            raise
        # Also guard legacy/plugin hooks that replace the cancellable wrapper.
        validate_experimental_plan_result(context, editorial, engine)
        model_selection = copy.deepcopy(editorial.get("model_selection") or (editorial.get("story_hierarchy") or {}).get("model_selection"))
        planner_warnings = copy.deepcopy(editorial.get("warnings") or [])
        segments = editorial["segments"]
        decision = editorial["decision"]
        story_beats = editorial.get("story_beats", [])
        story_hierarchy = editorial.get("story_hierarchy")

    selection_policy = {**((brief.get("style_profile") or {}).get("selection_policy") or {}),
                        **({"duration_bounds": copy.deepcopy(duration_bounds)} if duration_bounds else {})}
    required_story = goal == "short" and bool(decision.get("story_requirements"))
    required_extractive = goal == "short" and decision.get("editorial_authority") == EXTRACTIVE_ROUGH_CUT_AUTHORITY
    protected_selection = required_story or required_extractive
    if (decision.get("extractive_requirements") and not required_extractive
            or required_extractive and (engine != EXTRACTIVE_ROUGH_CUT_ENGINE or brief.get("allow_extractive_rough_cut") is not True)):
        raise StoryBudgetError("The rough-cut authority is inconsistent; the existing edit was kept.", {
            "outcome": "invalid_model_output", "reason": "invalid_extractive_authority",
            "kind": "story_budget", "scope": "current_fixed_source_selection", "reasons": ["invalid_extractive_authority"],
            "applied_to_timeline": False})
    if (goal == "short" and engine.endswith("_hierarchical_story") and not required_story):
        raise StoryBudgetError("Story AI did not verify the required primary and context passages; the existing edit was kept.", {
            "outcome": "invalid_model_output", "reason": "unverified_semantic_mapping",
            "kind": "story_budget", "scope": "current_required_selection", "target_seconds": target_duration,
            "reasons": ["unverified_semantic_mapping"], "applied_to_timeline": False,
        })
    if required_story:
        _validate_required_story_selection(
            decision, segments, duration, target_duration, selection_policy=selection_policy,
            hierarchy=story_hierarchy, fps=project_export_fps(project),
            source_segments=normalized_editorial_transcript["segments"],
        )
    if required_extractive:
        _validate_extractive_selection(
            decision, normalized_editorial_transcript["segments"], duration, target_duration,
            selection_policy={**selection_policy, "duration_mode": brief.get("duration_mode")}, fps=project_export_fps(project))
        planner_warnings.append({"type": "extractive_rough_cut", "message":
            "Extractive rough cut: original utterances retained in chronology. Story meaning, cross-gap references and custom instruction coverage remain unverified; review before export."})

    if source_b:
        if reusable_context and cached_analysis:
            cached_sync = cached_analysis.get("sync") if isinstance(cached_analysis.get("sync"), dict) else None
            if sync is None and cached_sync and not (
                manual_sync_offset is None and str(cached_sync.get("method") or "") in {"manual", "source_tracks"}
            ):
                sync = copy.deepcopy(cached_sync)
            scenes_b = list((cached_analysis.get("scenes") or {}).get("B") or [])
        if not sync:
            context.update(0.77, "Synchronizing both cameras")
            try:
                sync = synchronize_sources(
                    source_a,
                    source_b,
                    settings,
                    progress=lambda value, message: context.update(0.77 + value * 0.08, message),
                    cancel_check=context.check_cancelled,
                )
            except JobCancelled:
                raise
            except Exception as exc:  # fallback remains editable
                sync = {"offset": 0.0, "confidence": 0.0, "method": "fallback", "warning": str(exc)}
                source_b_warning = source_b_warning or f"Could not auto-sync source B: {type(exc).__name__}: {exc}"
            context.checkpoint()
        if not scenes_b:
            try:
                scenes_b = detect_scenes(source_b, settings, cancel_check=context.check_cancelled)
            except JobCancelled:
                raise
            except Exception as exc:
                scenes_b = []
                source_b_warning = source_b_warning or f"Could not analyze source B scenes: {type(exc).__name__}: {exc}"
            context.checkpoint()

    sync = _safe_automatic_sync(sync)

    context.update(0.86, "Building one coherent draft")
    audio_candidates, audio_gain_plan, audio_counts = build_audio_actions(sound_profile, policy, duration)
    if audio_cleanup_fallback or (goal == "youtube" and youtube_cleanup_only):
        candidates = list(audio_candidates)
    else:
        candidates = [*audio_candidates, *_cut_candidates(segments, decision, pace)]
        if goal != "short":
            candidates = [item for item in candidates if item.get("reason") != "low_value"]

    # Shorts are selections from the entire recording, not "the first N seconds".
    # Build a story-shaped set of source passages first, then apply measured audio
    # cleanup and defensible transcript cleanup inside those passages.
    duration_chain: list[dict[str, Any]] = [{"stage": "requested", "seconds": round(float(target_duration), 3)}]
    gameplay_review: list[dict[str, Any]] = []
    longform = None
    if goal == "youtube" and str(brief.get("edit_style") or "") == "gameplay_youtube" and duration > target_duration:
        from .longform import condense_longform  # local import: longform reuses director helpers

        longform = condense_longform(
            duration=duration, target_duration=target_duration, sound_profile=sound_profile,
            segments=segments, visual=visual_timeline, pace=pace, audio_candidates=audio_candidates,
        )
    if longform is not None:
        cuts, counts = longform["cuts"], dict(longform["counts"])
        decision["summary"] = longform["summary"]
        engine = "gameplay_longform"
        duration_chain.append({"stage": "gameplay_longform", "seconds": longform["seconds"], "passages": longform["stretches"]})
    elif goal == "short" and (duration > target_duration or brief.get("duration_mode") == "target" or protected_selection):
        selection_policy = {**((brief.get("style_profile") or {}).get("selection_policy") or {}),
                            **({"duration_bounds": copy.deepcopy(duration_bounds)} if duration_bounds else {})}
        selection_segments = _with_visual_evidence(
            normalized_editorial_transcript["segments"] if protected_selection else segments, visual_timeline,
        )
        if required_extractive or not (gameplay_route or nonverbal_highlights):
            story_keep = _select_short_story_ranges(
                selection_segments,
                decision,
                duration,
                target_duration,
                scenes_a,
                selection_seed=selection_seed,
                force_variation=normalized_selection_variant > 0,
                selection_policy=selection_policy,
                story_beats=story_beats,
                fps=project_export_fps(project),
            )
        else:
            story_keep = []
            if gameplay_route:
                story_keep = _select_gameplay_moments(
                    sound_profile, duration, target_duration, visual_timeline, segments,
                    pace=pace, selection_seed=selection_seed,
                    selection_policy={**selection_policy, "duration_mode": brief.get("duration_mode")},
                )
            if not story_keep:
                story_keep = _select_audio_highlight_ranges(
                    sound_profile, duration, target_duration, scenes_a,
                    selection_seed=selection_seed, pace=pace,
                    selection_policy=selection_policy, visual=visual_timeline,
                )
                if gameplay_route and segments:
                    # Even a fallback based on audio peaks must protect dialogue.
                    speech = SpeechWindows(speech_lines(segments))
                    story_keep = speech.fit_ranges(story_keep, duration, target_duration, minimum=2.0)
        if gameplay_route and not required_extractive:
            gameplay_review = _gameplay_moment_review(story_keep, visual_timeline)
            notes = _gameplay_moment_notes(story_keep, visual_timeline)
            decision["summary"] = _gameplay_summary(
                len(story_keep), notes, language,
                cutscenes=gameplay_route["share"].get("cutscene", 0.0) >= 0.05,
            )
        story_cuts = (_exact_story_complement(story_keep, duration) if protected_selection or preserve_source_continuity
                      else invert_ranges(story_keep, duration))
        duration_chain.extend(decision.pop("_selection_trace", None) or [])
        duration_chain.append({"stage": "extractive_rough_cut" if required_extractive else "gameplay_moments" if gameplay_route else
                               "audio_highlights" if nonverbal_highlights else "story_selection",
                               "seconds": range_duration(story_keep), "passages": len(story_keep)})
        if not story_keep and brief.get("duration_mode") == "target":
            raise ValueError("No reliable highlight passages were found. Select a manual range or review the footage; no arbitrary filler was added.")
        cuts, counts = (story_cuts, {}) if required_extractive or preserve_source_continuity else _short_cleanup_cuts_with_floor(
            story_cuts,
            # Gameplay moments are continuous action: trimming a pause inside a
            # fight only adds a jump cut. Dead screens are still removed below.
            [] if gameplay_route else _style_cleanup_candidates(candidates, story_keep, selection_policy),
            project.get("manual", {}).get("cuts", []),
            duration,
            target_duration,
            preserve_fragments=protected_selection,
            **({"duration_bounds": duration_bounds} if duration_bounds else {}),
        )
        counts["extractive_rough_cut" if required_extractive else "gameplay_moments" if gameplay_route else "story_selection"] = len(story_keep)
        duration_chain.append({"stage": "pause_cleanup", "seconds": _kept_seconds(cuts, duration)})
        cuts, dead_screen_count = (cuts, 0) if required_extractive or preserve_source_continuity else _cut_dead_screens(cuts, visual_timeline, segments, duration)
        if dead_screen_count:
            counts["dead_screen"] = dead_screen_count
            duration_chain.append({"stage": "dead_screens", "seconds": _kept_seconds(cuts, duration), "count": dead_screen_count})
        cuts, target_trim_count = ((cuts, 0) if preserve_source_continuity else
                                   _enforce_short_target(cuts, selection_segments, decision, duration, target_duration))
        if target_trim_count:
            counts["target_trim"] = target_trim_count
            duration_chain.append({"stage": "target_trim", "seconds": _kept_seconds(cuts, duration), "count": target_trim_count})
        cuts, micro_count = (cuts, 0) if required_extractive or preserve_source_continuity else _drop_isolated_micro_keeps(
            cuts, duration,
            protected_ranges=([span for row in (normalized_editorial_transcript["segments"] if protected_selection else segments)
                               for span in _segment_speech_ranges(row)]
                              if protected_selection or (decision.get("_target_fit_review") or {}).get("fitted") else None),
        )
        if micro_count:
            counts["micro_fragments"] = micro_count
            duration_chain.append({"stage": "micro_fragments", "seconds": _kept_seconds(cuts, duration), "count": micro_count})
    else:
        cuts, counts = _bounded_cuts(
            candidates,
            duration,
            pace,
            goal,
            target_duration,
            project.get("manual", {}).get("cuts", []),
        )

    # Explicit restores/deletes are the final authority, including after the
    # target-duration pass. Rebuilding must not silently undo a user's restore.
    cuts = (_apply_story_timeline_overrides(cuts, project.get("manual")) if protected_selection or preserve_source_continuity
            else apply_timeline_overrides(cuts, project.get("manual")))
    for reason in ("quiet_audio", "loud_audio", "clipping"):
        count = int(audio_counts.get(reason, 0))
        if count:
            counts[reason] = counts.get(reason, 0) + count
    keep_ranges = (_exact_story_complement(cuts, duration) if protected_selection or preserve_source_continuity
                   else invert_ranges(cuts, duration))
    if protected_selection:
        try:
            frame_over = framed_story_duration(keep_ranges, project_export_fps(project)) > target_duration + BUDGET_TOLERANCE_SECONDS + 1e-9
        except ValueError:
            frame_over = True
        if frame_over and not (selection_policy.get("protect_action_span") or preserve_source_continuity):
            fitted = _compact_story_pauses_to_target(
                keep_ranges, normalized_editorial_transcript["segments"], duration, target_duration,
                fps=project_export_fps(project),
            )
            if fitted is not None:
                keep_ranges = fitted
                cuts = _exact_story_complement(fitted, duration)
                duration_chain.append({"stage": "frame_grid_pause_fit", "seconds": range_duration(fitted)})
    if required_story:
        _validate_required_story_selection(
            decision, segments, duration, target_duration, selection_policy=selection_policy,
            keep_ranges=keep_ranges, hierarchy=story_hierarchy, fps=project_export_fps(project),
            restored_ranges=(project.get("manual") or {}).get("keeps"),
            source_segments=normalized_editorial_transcript["segments"],
        )
    if required_extractive:
        _validate_extractive_selection(
            decision, normalized_editorial_transcript["segments"], duration, target_duration,
            selection_policy={**selection_policy, "duration_mode": brief.get("duration_mode")},
            keep_ranges=keep_ranges, fps=project_export_fps(project))
    if not keep_ranges:
        if goal == "short":
            raise StoryPlanningError(
                "No usable passages remain within the requested length. "
                "Choose a longer duration or a manual range; the existing edit was kept.",
                {"outcome": "editorial_no_fit", "reason": "no_usable_passages", "applied_to_timeline": False},
            )
        keep_ranges = [{"start": 0.0, "end": duration}]
        cuts = []
    requested_layout = str(brief.get("layout", "auto"))
    embedded_candidate = _effective_embedded_candidate(project, vision)
    embedded_layout_confirmed = False
    editorial_boundaries = [float(item["start"]) for item in segments[1:]]
    camera_plan, embedded_layout_confirmed = _camera_plan_for_layout(
        keep_ranges,
        bool(source_b),
        requested_layout,
        pace,
        scenes_a + editorial_boundaries,
        embedded_candidate,
    )
    ai_camera_plan = copy.deepcopy(camera_plan)
    manual_camera_overrides = project.get("manual", {}).get("camera_overrides") or []
    if isinstance(manual_camera_overrides, list):
        camera_plan = apply_camera_overrides(
            ai_camera_plan,
            keep_ranges,
            manual_camera_overrides,
            has_b=bool(source_b),
        )
    output_duration = range_duration(keep_ranges)
    if len(duration_chain) > 1:
        duration_chain.append({"stage": "final", "seconds": output_duration})
    duration_review = _duration_review(brief, duration, output_duration, nonverbal=nonverbal_highlights,
                                       chain=duration_chain if len(duration_chain) > 1 else None,
                                       decision=decision, hierarchy=story_hierarchy,
                                       segments=segments, keep_ranges=keep_ranges)
    quality_review = _edit_quality_review(
        transcript_quality, story_hierarchy, segments, keep_ranges, duration,
        decision=decision,
        selection_policy=((brief.get("style_profile") or {}).get("selection_policy") or {}),
    )
    if gameplay_route:
        # A few strong fights from one stretch are a good gameplay Short, not a
        # summary that missed most of the recording.
        quality_review["warnings"] = [row for row in quality_review["warnings"] if row.get("type") != "selection_coverage"]
        quality_review["needs_review"] = bool(quality_review["warnings"])
    if planner_warnings:
        quality_review["warnings"].extend(planner_warnings)
        quality_review["needs_review"] = True
    target_completion_message = _target_completion_message(duration_review)
    if target_completion_message:
        quality_review["warnings"].append({"type": "target_feasibility", "message": target_completion_message})
        quality_review["needs_review"] = True
    old_keep_ranges = (project.get("draft") or {}).get("keep_ranges") or []
    variation_changed = keep_ranges != old_keep_ranges
    decisions = _aggregate_decisions(counts, duration, output_duration, bool(source_b), sync)
    if visual_timeline:
        decisions.insert(0, {"type": "visual_ai", "count": len(visual_timeline.windows)})
    if any(str(item.get("camera")) == "embedded_stack" for item in camera_plan):
        decisions.append({"type": "smart_layout", "count": 1})
    continuity_proof = validate_explicit_source_continuity(brief, keep_ranges, duration)
    instruction_contract = evaluate_instruction_contract(
        instruction_contract, segments, decision,
        semantic_verified=required_story,
        output_duration=output_duration,
        source_ranges=keep_ranges,
    )
    instruction_contract["verification_scope"] = "proposed_director_draft"
    instruction_contract["source_continuity_proof"] = continuity_proof
    instruction_warnings = []
    if instruction_contract.get("requirements") and any(
        item.get("status") != "fulfilled" for item in instruction_contract["requirements"]
    ):
        instruction_warnings.append({
            "type": "instruction_coverage",
            "message": "Custom instruction coverage is not fully verified. Review the request checklist before exporting.",
        })
        quality_review["warnings"].extend(instruction_warnings)
        quality_review["needs_review"] = True
    draft = {
        "engine": engine,
        "editorial_authority": decision.get("editorial_authority"),
        "semantic_review_status": "not_model_reviewed" if required_extractive else
                                  (decision.get("story_requirements") or {}).get("semantic_review_status"),
        "review_required": required_extractive or bool(quality_review["needs_review"]),
        "generative_approved": bool(required_story),
        "created_at": project.get("updated_at"),
        "language": language,
        "title": ("CUTROOM story" if (quality_review.get("title_review") or {}).get("reason") == "final_selection_changed"
                  else decision.get("title") or project.get("name")),
        "summary": decision.get("summary"),
        "pace": pace,
        "goal": goal,
        "aspect": brief.get("aspect", "9:16"),
        "layout": requested_layout,
        "embedded_layout_confirmed": embedded_layout_confirmed,
        "target_duration": target_duration,
        "duration_review": duration_review,
        **({"gameplay_moments": gameplay_review} if gameplay_review else {}),
        **({"chapters": longform["chapters"]} if longform and longform.get("chapters") else {}),
        **({"punch_ins": longform["punch_ins"]} if longform and longform.get("punch_ins") else {}),
        **({"cold_open": longform["cold_open"]} if longform and longform.get("cold_open") else {}),
        "source_duration": duration,
        "output_duration": output_duration,
        "removed_duration": round(max(0.0, duration - output_duration), 3),
        "cuts": cuts,
        "keep_ranges": keep_ranges,
        "ai_camera_plan": ai_camera_plan,
        "camera_plan": camera_plan,
        "highlight_ids": decision.get("highlight_ids", []),
        "decisions": decisions[:9],
        "audio_plan": audio_gain_plan,
        "audio_policy": policy,
        "audio_source": analysis_audio_slot,
        "audio_profile": sound_profile.get("summary", {}),
        "model_selection": model_selection,
        "status": "requires_review" if required_extractive or instruction_warnings else "ready",
        "partial_ai": bool(transcription_warning or nonverbal_highlights or transcript_fallback or quality_review["needs_review"]),
        "quality_review": quality_review,
        "edit_style": brief.get("edit_style", "smart"),
        "selection_strategy": SELECTION_STRATEGY_VERSION,
        "selection_variant": normalized_selection_variant,
        "selection_seed": selection_seed,
        "visual_ai": visual_summary(visual_moments, visual_plan),
        "instruction_contract": copy.deepcopy(instruction_contract),
    }
    reel_candidates = _build_reel_candidates(
        project,
        draft,
        segments,
        story_beats,
        scenes_a + [_finite_number(item.get("start")) for item in segments[1:]],
        embedded_candidate,
        sound_profile,
        visual_timeline,
    )
    if reel_candidates:
        draft["reel_candidates"] = reel_candidates
        draft["active_reel_candidate"] = "director_pick"
    # Heavy preview assets are no longer generated inside the Director. They are
    # optional presentation data and must never delay the actual edit.
    thumbnails: list[str] = []
    waveform = None
    context.update(0.95, "Saving the edit")
    analysis = {
        "instruction_contract": copy.deepcopy(instruction_contract),
        "cache_fingerprints": cache_fingerprints,
        "audio_source": analysis_audio_slot,
        "audio_timeline_offset": round(analysis_timeline_offset, 3),
        "transcript": transcript,
        "transcript_quality": transcript_quality,
        "segments": segments,
        "story_beats": story_beats,
        "story_hierarchy": story_hierarchy,
        "model_selection": model_selection,
        "planner_warnings": planner_warnings,
        "editorial_cache": {
            "review_contract": CRITIC_REVIEW_CONTRACT,
            "editorial_authority": decision.get("editorial_authority"),
            "transcript_fingerprint": editorial_transcript_fingerprint,
            "decision": copy.deepcopy(decision),
        },
        "audio": sound_profile,
        "silences": sound_profile.get("ranges", {}).get("silence", []),
        "scenes": {"A": scenes_a, "B": scenes_b},
        "sync": sync,
        "vision": vision,
        "visual_moments": visual_moments if visual_timeline else None,
        "video_map": video_map,
        "thumbnails": {"A": thumbnails},
        "waveform": waveform,
        "engine": engine,
        "warnings": (
            ([{"type": "transcription", "message": transcription_warning}] if transcription_warning else [])
            + ([{"type": "camera_detection", "message": camera_warning}] if camera_warning else [])
            + ([{"type": "visual_ai", "message": visual_warning}] if visual_warning else [])
            + ([copy.deepcopy(transcript_fallback)] if transcript_fallback else [])
            + ([{
                "type": "nonverbal_highlights",
                "message": "No clear speech was detected; highlights use measured audio activity and visual cuts.",
            }] if nonverbal_highlights and not transcript_fallback else [])
            + ([{"type": "audio", "message": sound_profile.get("warning")}] if sound_profile.get("warning") else [])
            + ([{
                "type": "limited_highlight_evidence",
                "message": (
                    f"Selected {output_duration:.1f}s for a {target_duration:.0f}s requested length. "
                    + (f"This style keeps at most {duration_review['style_moment_limit']} complete moment(s). "
                       "Choose a multi-moment style or a manual range to include other footage."
                       if duration_review and duration_review.get("style_moment_limit") else
                       "The selected evidence supports a shorter draft. Review the selection or choose a manual range; "
                       "CUTROOM did not add quiet footage just to fill the duration.")
                ),
            }] if nonverbal_highlights and output_duration < target_duration * 0.80 else [])
            + ([{"type": "source_b", "message": source_b_warning}] if source_b_warning else [])
            + quality_review["warnings"]
        ),
    }
    # Source preparation is intentionally concurrent with the Director. Reload the
    # latest project before committing the draft so a finished proxy/preparation
    # update cannot be overwritten by the older project snapshot used for analysis.
    context.checkpoint()

    def commit_analysis(latest: dict[str, Any]) -> None:
        recovery = (decision.get("extractive_requirements") or {}).get("recovery") or {}
        if recovery.get("mode") == "automatic_ranked_source_recovery" and {
            slot:(latest.get("sources", {}).get(slot) or {}).get("generation") for slot in ("A", "B")
        } != initial_source_generations:
            raise RuntimeError("project_changed_during_analysis")
        proposed = proposed_inputs(latest)
        latest_brief = _effective_brief(proposed, local_story=local_story)
        latest_paths: dict[str, Path | None] = {}
        for slot in ("A", "B"):
            latest_source = latest.get("sources", {}).get(slot)
            latest_paths[slot] = (
                store.project_dir(project_id) / latest_source["relative_path"]
                if latest_source and latest_source.get("relative_path")
                else None
            )
        latest_fingerprints = build_analysis_cache_fingerprints(
            proposed,
            settings,
            latest_brief,
            latest_paths,
        )
        manual_changed = stable_fingerprint("director-manual-input", latest.get("manual") or {}) != manual_input_fingerprint
        if manual_changed or not cache_fingerprints_match(
            latest_fingerprints,
            cache_fingerprints,
            ("pipeline", "source", "transcript", "scenes", "vision", "story"),
        ):
            raise RuntimeError("project_changed_during_analysis")
        unchanged_variation = normalized_selection_variant > 0 and not variation_changed
        latest_selection_policy = {**((latest_brief.get("style_profile") or {}).get("selection_policy") or {}),
                                   **({"duration_bounds": effective_duration_bounds(latest_brief, duration)}
                                      if goal == "short" else {})}
        if required_story:
            _validate_required_story_selection(
                decision, segments, duration, target_duration, selection_policy=latest_selection_policy,
                keep_ranges=keep_ranges, hierarchy=story_hierarchy, fps=project_export_fps(proposed),
                restored_ranges=(proposed.get("manual") or {}).get("keeps"),
                source_segments=normalized_editorial_transcript["segments"],
            )
        if required_extractive:
            _validate_extractive_selection(
                decision, normalized_editorial_transcript["segments"], duration, target_duration,
                selection_policy={**latest_selection_policy, "duration_mode": latest_brief.get("duration_mode")},
                keep_ranges=keep_ranges, fps=project_export_fps(proposed))
        if not unchanged_variation:
            validate_media_bounds({**proposed, "draft": draft})
            validate_text_bounds({**proposed, "draft": draft})
        validate_explicit_source_continuity(latest_brief, keep_ranges, duration)
        context.commit()
        if has_sequence(latest) or preserve_current_edit and isinstance(latest.get("draft"), dict):
            if not unchanged_variation:
                candidate = copy.deepcopy(proposed)
                candidate["draft"] = draft
                candidate["analysis"] = analysis
                record_isolated_ai_draft(latest, candidate)
            return
        latest.setdefault("settings", {}).update(staged_brief or {})
        if source_mixer_patch:
            latest.setdefault("manual", {}).setdefault("source_mixer", {}).update(source_mixer_patch)
        latest.setdefault("settings", {})["aspect"] = brief.get("aspect", latest.get("settings", {}).get("aspect", "9:16"))
        if goal == "youtube" and explicit_source_layout is None and not embedded_layout_confirmed:
            latest["settings"]["layout"] = "A"
        latest["analysis"] = analysis
        if unchanged_variation:
            # Keep the user's timeline, export state and Undo history when an
            # alternate request yields exactly the same source selection.
            return
        latest["draft"] = draft
        record_ai_draft_proposal(latest)
        apply_draft_name(latest, draft.get("title"))
        # A new Draft cannot replace an active manual sequence implicitly. Its
        # current timeline and Undo history still belong to the user's edit; the
        # explicit sequence_reset action applies the new Draft and is undoable.
        # Legacy draft-clock histories are incompatible with a replaced Draft.
        latest_manual = latest.setdefault("manual", {})
        if not has_sequence(latest):
            latest_manual.pop("_history", None)
            latest_manual["history"] = {"undo_count": 0, "redo_count": 0}
        if (
            vision.get("focus_safe") is True
            and vision.get("focus")
            and latest.get("settings", {}).get("auto_reframe", True)
            and _effective_embedded_candidate(latest, vision) is None
        ):
            latest.setdefault("manual", {}).setdefault("crop", {}).setdefault("A", {}).update(vision["focus"])
        # The detected language is stored on transcript/draft. Keep the user's
        # requested "auto" input stable, otherwise this write invalidates the
        # transcript/story fingerprints we just saved on the next rebuild.

    # After this boundary a late cancellation must not hide a Draft that was
    # successfully saved. The UI will receive a completed authoritative job.
    # A separate suggestion is already non-destructive. Only a direct change
    # to an existing draft needs a checkpoint before publishing its replacement.
    replace_draft = (project.get("draft") and not preserve_current_edit and not has_sequence(project)
                     and not (normalized_selection_variant > 0 and not variation_changed))
    if replace_draft:
        saved_project = store.update(project_id, commit_analysis, safety_version="Before AI rebuild")
    else:
        saved_project = store.update(project_id, commit_analysis)
    timeline_preserved = has_sequence(saved_project) or bool(preserve_current_edit and isinstance(project.get("draft"), dict))
    message = "Your first edit is ready"
    if normalized_selection_variant > 0 and not variation_changed:
        message = "No different cut found; your edit was kept"
    elif timeline_preserved:
        message = "New draft ready; your manual timeline was kept. Reset to AI draft to use this edit."
    elif required_extractive:
        message = "Extractive rough cut ready. Original utterances retained; review before export."
    elif planner_warnings:
        message = "Basic cleanup draft ready; Story AI did not produce a valid edit. Review the warning before exporting."
    if required_extractive and (timeline_preserved or normalized_selection_variant > 0 and not variation_changed):
        message = "Extractive rough cut ready. Original utterances retained; review before export. " + message
    if target_completion_message:
        message = (message + " " + target_completion_message
                   if required_extractive or timeline_preserved or normalized_selection_variant > 0 and not variation_changed
                   else target_completion_message)
    if instruction_warnings:
        message += " Custom instruction coverage remains unverified; review the request checklist."
    context.update(1.0, message)
    result_draft = ((saved_project.get("_ai_draft_proposal") or {}).get("candidate") or {}).get("draft") if timeline_preserved else None
    result_draft = result_draft or saved_project["draft"]
    result = {"project_id": project_id, "draft": result_draft, "proposal_only": timeline_preserved, "engine": engine,
              "editorial_authority": decision.get("editorial_authority"),
              "applied_to_timeline": not timeline_preserved, "timeline_preserved": timeline_preserved,
              "message": message, "model_selection": result_draft.get("model_selection"),
              "instruction_contract": copy.deepcopy(instruction_contract),
              "warnings": [*planner_warnings, *instruction_warnings]}
    # Bind completion feedback only to the candidate committed by this job.
    # An unchanged variation may retain an older proposal, but did not create it.
    marker = saved_project.get("_ai_draft_proposal") or {}
    if (timeline_preserved and marker.get("version") == 2
            and not (normalized_selection_variant > 0 and not variation_changed)
            and (marker.get("candidate") or {}).get("draft") == draft):
        result["proposal_origin_id"] = marker["id"]
    if normalized_selection_variant > 0:
        result["variation_changed"] = variation_changed
    return result


def _resolve_visual_moments(
    context: JobContext,
    settings: Settings,
    brief: dict[str, Any],
    cached_analysis: dict[str, Any] | None,
    source_fingerprint: str | None,
    source_path: Path,
    duration: float,
    sound_profile: dict[str, Any],
    *,
    source_slot: str = "A",
    timeline_offset: float = 0.0,
    timeline_duration: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any], bool, str | None]:
    """Run or reuse the gameplay vision pass: (result, plan, computed, warning).

    The pass is advisory evidence. An unavailable engine, a model without image
    support or a failed request leaves the edit to speech and sound, as before.
    """
    from .intelligence import story_ai_status

    try:
        plan = resolve_visual_pass(
            settings,
            brief,
            cloud=cloud_enabled(settings),
            accelerated=accelerated_inference_available(settings),
            story_status=lambda: story_ai_status(settings, brief),
        )
    except Exception:
        return {}, {"mode": "auto", "run": False, "reason": "status_failed"}, False, None
    if not plan.get("run"):
        return {}, plan, False, None
    timeline_duration = duration if timeline_duration is None else timeline_duration
    plan["source_slot"] = source_slot
    key = stable_fingerprint("visual-moments", {
        "version": VISUAL_MOMENTS_VERSION,
        "source": source_fingerprint,
        "source_slot": source_slot,
        "source_duration": duration,
        "timeline_offset": timeline_offset,
        "timeline_duration": timeline_duration,
        "model": plan["model"],
        "budget": plan["budget"],
    })
    cached = (cached_analysis or {}).get("visual_moments")
    if isinstance(cached, dict) and cached.get("cache_key") == key and cached.get("available") is True:
        context.checkpoint("Reusing what was seen in the gameplay")
        return copy.deepcopy(cached), plan, False, None
    start = max(0.57, float(context.job.progress))
    span = max(0.005, 0.62 - start)
    context.update(start, "Watching the gameplay")
    try:
        result = analyze_visual_moments(
            source_path,
            duration,
            settings,
            str(plan["model"]),
            budget=int(plan["budget"]),
            waveform=[row for row in (sound_profile or {}).get("waveform") or [] if isinstance(row, dict)],
            progress=lambda value, message: context.update(start + value * span, message),
            cancel_check=context.check_cancelled,
        )
    except JobCancelled:
        raise
    except Exception as exc:
        return {}, plan, False, f"Gameplay vision was skipped ({type(exc).__name__}); this draft uses speech and sound."
    context.checkpoint()
    # Story beats and cuts use A's timeline. Keep original coordinates for
    # diagnostics, and never spread B evidence beyond its actual overlap.
    mapped_windows = []
    for row in result.get("windows") or []:
        shifted = _shift_range_to_timeline(row, timeline_offset, timeline_duration)
        if shifted is not None:
            shifted.update(source_start=row["start"], source_end=row["end"])
            mapped_windows.append(shifted)
    result.update(windows=mapped_windows, source_slot=source_slot, source_duration=duration,
                  timeline_offset=timeline_offset, timeline_duration=timeline_duration,
                  timestamp_frame="timeline", cache_key=key)
    warning = None
    if result.get("available") is not True and result.get("reason") in {"model_failed", "time_limit", "insufficient_results"}:
        warning = "Gameplay vision did not finish; this draft uses speech and sound. Rebuild to try again."
    return result, plan, True, warning


def _cut_dead_screens(
    cuts: list[dict[str, Any]],
    visual: VisualTimeline,
    segments: list[dict[str, Any]],
    duration: float,
) -> tuple[list[dict[str, float]], int]:
    """Remove kept menus, maps and loading screens that nobody talks over.

    Like measured silence, these are dead time in a Short. Only windows the
    vision pass actually analyzed count (never the gaps between samples), each
    keeps a half-second margin, and any overlapping speech keeps the window.
    """
    if not visual:
        return cuts, 0
    keep = invert_ranges(cuts, duration)
    spoken = [(_finite_number(item.get("start")), _finite_number(item.get("end"))) for item in segments]
    added: list[dict[str, float]] = []
    for row in visual.windows:
        if row.get("screen") not in DEAD_SCREENS:
            continue
        start, end = float(row["start"]) + 0.5, float(row["end"]) - 0.5
        if end - start < 3.0 or any(left < end + 0.3 and right > start - 0.3 for left, right in spoken):
            continue
        if any(item["start"] < end and item["end"] > start for item in keep):
            added.append({"start": round(start, 3), "end": round(end, 3)})
    if not added:
        return cuts, 0
    return merge_ranges([*cuts, *added], gap=0.0), len(added)


def _with_visual_evidence(segments: list[dict[str, Any]], visual: VisualTimeline) -> list[dict[str, Any]]:
    """Copies of transcript segments carrying the on-screen evidence for selection."""
    if not visual:
        return segments
    output = []
    for item in segments:
        evidence = visual.evidence(_finite_number(item.get("start")), _finite_number(item.get("end")))
        if evidence is None:
            output.append(item)
            continue
        output.append({**item, "visual_action": evidence["action"], "visual_dead": evidence["dead"]})
    return output


def _attach_video_map_to_local_story(
    brief: dict[str, Any], video_map: dict[str, Any] | None, *, local_story: bool
) -> bool:
    if not local_story or not isinstance(brief.get("style_profile"), dict):
        return False
    advice = story_context(video_map)
    if advice is None:
        return False
    brief["style_profile"]["video_map"] = advice
    return True


def _resolve_video_map(
    context: JobContext,
    settings: Settings,
    cached_analysis: dict[str, Any] | None,
    cache_fingerprints: dict[str, Any],
    *,
    segments: list[dict[str, Any]],
    duration: float,
    audio_path: Path | None,
    audio_slot: str,
    audio_offset: float,
    scenes: list[Any] | None,
    vision: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Build or reuse the measured video map; never fail the edit over it."""
    rows = [row for row in segments or [] if isinstance(row, dict) and str(row.get("text") or "").strip()]
    if not rows or not math.isfinite(duration) or duration <= 0:
        return None
    context.check_cancelled()
    slot = str(audio_slot or "A").upper()
    offset = _finite_number(audio_offset)
    key = stable_fingerprint("video-map", {
        "version": VIDEO_MAP_VERSION,
        "source": cache_fingerprints.get("source"),
        "transcript": cache_fingerprints.get("transcript"),
        "scenes": cache_fingerprints.get("scenes"),
        "vision": cache_fingerprints.get("vision"),
        "duration": duration,
        "audio_route": (slot, offset, audio_path is not None),
        "segments": [(row.get("id"), _finite_number(row.get("start")),
                      _finite_number(row.get("end")), str(row.get("text") or "")) for row in rows],
    })
    cached = (cached_analysis or {}).get("video_map") if cached_analysis else None
    if isinstance(cached, dict) and cached.get("cache_key") == key:
        return copy.deepcopy(cached)
    samples, audio_reason = None, None
    if audio_path is None:
        audio_reason = "no_audio_source"
    elif slot != "A" or abs(offset) > 1e-6:
        # The transcript sits on the timeline clock; offset audio would put
        # voices and laughs at the wrong moments, so audio parts are skipped.
        audio_reason = "offset_audio_source"
    else:
        try:
            context.update(max(0.56, float(context.job.progress)), "Mapping speakers and sound events")
            samples = decode_mono(audio_path, settings, duration, cancel_check=context.check_cancelled)
        except JobCancelled:
            raise
        except Exception:  # noqa: BLE001 - optional evidence
            samples = None
        if samples is None:
            audio_reason = "audio_decode_unavailable"
    try:
        video_map = build_video_map(segments=rows, duration=duration, samples=samples, scenes=scenes,
                                    vision=vision, audio_reason=audio_reason)
    except JobCancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - optional evidence
        return {"version": VIDEO_MAP_VERSION, "available": False, "reason": f"{type(exc).__name__}", "cache_key": key}
    context.check_cancelled()
    video_map["cache_key"] = key
    return video_map


def _plan_edit_with_cancel(
    context: JobContext,
    transcript_segments: list[dict[str, Any]],
    settings: Settings,
    brief: dict[str, Any],
    progress: Callable[[float, str], None],
    story_cache: dict[str, Any] | None,
    visual_moments: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    """Pass cancellation into current planners without breaking older hooks."""

    extra = {"visual_moments": visual_moments} if visual_moments else {}
    try:
        result = plan_edit(
            transcript_segments,
            settings,
            brief,
            progress=progress,
            story_cache=story_cache,
            cancel_check=context.check_cancelled,
            **extra,
        )
    except TypeError as exc:
        if "cancel_check" not in str(exc):
            raise
        result = plan_edit(
            transcript_segments,
            settings,
            brief,
            progress=progress,
            story_cache=story_cache,
        )
    validate_experimental_plan_result(context, result[0], result[1])
    return result


def refine_project(context: JobContext, project_id: str, store: ProjectStore, settings: Settings, command: str, *, preserve_current_edit: bool = False, expected_project_revision: int | None = None) -> dict[str, Any]:
    context.checkpoint()
    project = store.load(project_id)
    require_tracks_unlocked(project)
    current = project.get("settings", {})
    patch: dict[str, Any] = {}
    selection_variant = 0
    staged_mixer: dict[str, Any] | None = None
    if command == "shorter":
        patch["target_duration"] = max(8, round(float(current.get("target_duration", 60)) * 0.78))
        patch["pace"] = "dynamic"
    elif command == "keep_more":
        patch["target_duration"] = min(float(project["sources"]["A"]["duration"]), round(float(current.get("target_duration", 60)) * 1.25))
        patch["pace"] = "gentle"
    elif command == "more_energy":
        patch["pace"] = "dynamic"
    elif command == "fewer_switches":
        patch["pace"] = "gentle"
    elif command == "focus_speaker":
        sources = project.get("sources") or {}
        if sources.get("B"):
            # Framing and settings commit with the validated draft. An early
            # write followed by rollback still changes the project revision.
            staged_mixer = {"default_layout": "camera"}
        else:
            patch["layout"] = "A"
    elif command == "new_variation":
        previous_variant = (project.get("draft") or {}).get("selection_variant", 0)
        try:
            selection_variant = max(0, int(previous_variant)) + 1
        except (TypeError, ValueError, OverflowError):
            selection_variant = 1
    else:
        raise ValueError("Unknown refinement command")
    options = {}
    if preserve_current_edit:
        options["preserve_current_edit"] = True
    if expected_project_revision is not None:
        options["expected_project_revision"] = expected_project_revision
    if command == "new_variation":
        return analyze_project(context, project_id, store, settings, patch, selection_variant=selection_variant, **options)
    if staged_mixer:
        return analyze_project(context, project_id, store, settings, patch, source_mixer_patch=staged_mixer, **options)
    return analyze_project(context, project_id, store, settings, patch, **options)
