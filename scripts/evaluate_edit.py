"""Score a CUTROOM edit against a human reference, offline and read-only.

One recording: ``evaluate_edit.py reference.json project.json``.
An evaluation set: ``evaluate_edit.py --suite suite.json`` where the manifest
lists reference/project pairs and optional pass thresholds. Add --strict to
require evidence for each threshold. Exit 1 means a failed check, 2 bad input.

Everything is on the source A clock (seconds), the same clock the reference
author hears when playing the original recording. Nothing is rendered,
transcribed or sent anywhere. See docs/EDIT_EVALUATION.md.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_THRESHOLDS = {
    "must_keep_recall": 0.9,     # at least 90% of must-keep seconds stay
    "must_cut_leak": 0.2,        # at most 20% of must-cut seconds survive
    "highlight_hit_rate": 0.5,   # half the human highlights appear on the Clips board
    "mid_word_cut_rate": 0.1,    # at most 10% of cut boundaries split a word
}
HIGHER_IS_BETTER = {"must_keep_recall", "highlight_hit_rate", "board_precision"}
RATES = HIGHER_IS_BETTER | {"must_cut_leak", "mid_word_cut_rate", "duplicate_rate"}
METRICS = RATES | {"duration_error", "duration_overrun_seconds", "chapter_mean_error_seconds",
                   "duplicate_seconds", "output_duration", "mid_word_cuts", "cut_boundaries",
                   "source_duration", "kept_ratio", "target_duration", "listed_duration"}


class InputError(ValueError):
    pass


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InputError(f"{path}: {error}") from error


def _number(value: Any, name: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise InputError(f"{name} needs a finite non-negative number.") from error
    if isinstance(value, bool) or not math.isfinite(number) or number < 0:
        raise InputError(f"{name} needs a finite non-negative number.")
    return number


def _ranges(rows: Any, name: str, *, merge: bool = True) -> list[tuple[float, float]]:
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise InputError(f"{name} must be an array of {{start, end}} objects.")
    clean = []
    for row in rows:
        try:
            start, end = _number(row["start"], name), _number(row["end"], name)
        except (TypeError, KeyError) as error:
            raise InputError(f"{name} entries need numeric start and end.") from error
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
            raise InputError(f"{name} entries need 0 <= start < end.")
        clean.append((start, end))
    return _merge(clean) if merge else clean


def _merge(rows: list[tuple[float, float]]) -> list[tuple[float, float]]:
    merged: list[list[float]] = []
    for start, end in sorted(rows):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(a, b) for a, b in merged]


def _total(rows: list[tuple[float, float]]) -> float:
    return sum(end - start for start, end in rows)


def _overlap(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> float:
    total, i, j = 0.0, 0, 0
    while i < len(a) and j < len(b):
        total += max(0.0, min(a[i][1], b[j][1]) - max(a[i][0], b[j][0]))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return total


def _ratio(numerator: float, denominator: float) -> float | None:
    return round(numerator / denominator, 4) if denominator > 0 else None


def _section(value: Any, name: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise InputError(f"{name} must be an object.")
    return value


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())


def _words(project: dict[str, Any], duration: float) -> tuple[list[tuple[float, float]], bool]:
    analysis = _section(project.get("analysis"), "analysis")
    transcript = analysis.get("transcript")
    segments = transcript.get("segments") if isinstance(transcript, dict) else None
    segments = segments if isinstance(segments, list) else analysis.get("segments") or []
    if not isinstance(segments, list):
        return [], False
    words, complete = [], True
    for segment in segments:
        if not isinstance(segment, dict) or not isinstance(segment.get("words"), list) or not segment["words"]:
            complete = False
            continue
        if segment.get("word_timing_complete") is False:
            complete = False
        previous = _number(segment.get("start", 0), "segment.start")
        limit = _number(segment.get("end", duration), "segment.end")
        labels = []
        for word in segment["words"]:
            try:
                start, end = _number(word["start"], "word.start"), _number(word["end"], "word.end")
            except (TypeError, KeyError, InputError):
                complete = False
                continue
            if start < previous - 0.001 or end > min(duration, limit) + 0.001 or end <= start:
                complete = False
            if end > start:
                words.append((start, end))
            previous = end
            labels.append(str(word.get("word") or ""))
        text = str(segment.get("text") or "")
        if text and _tokens(text) != _tokens(" ".join(labels)):
            complete = False
    return sorted(words), bool(words) and complete


def _mid_word_boundaries(keeps: list[tuple[float, float]], words: list[tuple[float, float]], duration: float) -> tuple[int, int]:
    """Cut boundaries strictly inside a word (more than 40 ms from either edge)."""
    boundaries = [edge for start, end in keeps for edge in (start, end) if 0.05 < edge < duration - 0.05]
    split, i = 0, 0
    for edge in boundaries:
        while i < len(words) and words[i][1] - 0.04 <= edge:
            i += 1
        if i < len(words) and words[i][0] + 0.04 < edge:
            split += 1
    return split, len(boundaries)


def _board(project: dict[str, Any], length: int, count: int) -> list[tuple[float, float]] | None:
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from cutroom.clip_board import build_clip_board
        board = build_clip_board(project, length=length, count=count)
    except Exception:  # The board is optional; a missing analysis is not an input error.
        return None
    if not board.get("available"):
        return None
    return [(float(clip["start"]), float(clip["end"])) for clip in board.get("clips") or []]


def evaluate(reference: dict[str, Any], project: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(reference, dict) or not isinstance(project, dict):
        raise InputError("The reference and the project must be JSON objects.")
    must_keep = _ranges(reference.get("must_keep"), "must_keep")
    must_cut = _ranges(reference.get("must_cut"), "must_cut")
    highlights = _ranges(reference.get("highlights"), "highlights", merge=False)
    if _overlap(must_keep, must_cut) > 0:
        raise InputError("must_keep and must_cut overlap; a second cannot be both.")
    draft = _section(project.get("draft"), "draft")
    source = _section(_section(project.get("sources"), "sources").get("A"), "sources.A")
    declared = _number(source.get("duration") or 0, "sources.A.duration")
    listed = _ranges(draft.get("keep_ranges"), "draft.keep_ranges", merge=False)
    # CUTROOM sorts and de-duplicates legacy draft ranges. Report overlap as
    # an independent defect without inflating recall or playback duration.
    keeps = _merge(listed)
    duration = declared or (keeps[-1][1] if keeps else 0)
    if declared and any(end > declared + .001 for _, end in [*listed, *must_keep, *must_cut, *highlights]):
        raise InputError("A marked interval extends past the source duration.")
    if not keeps and duration:
        keeps = [(0.0, duration)]  # Historical fallback, ineligible for strict checks.
    output = _total(keeps)
    submitted = _total(listed)
    if not math.isfinite(submitted):
        raise InputError("Total draft length is not finite.")
    duplicate = max(0.0, submitted - output)
    report: dict[str, Any] = {
        "project_id": project.get("id"),
        "has_draft_ranges": bool(listed),
        "has_source_duration": declared > 0,
        "source_duration": round(duration, 3),
        "output_duration": round(output, 3),
        "listed_duration": round(submitted, 3),
        "duplicate_seconds": round(duplicate, 3) if listed else None,
        "duplicate_rate": _ratio(duplicate, submitted),
        "kept_ratio": _ratio(output, duration),
        "must_keep_recall": _ratio(_overlap(must_keep, keeps), _total(must_keep)),
        "must_cut_leak": _ratio(_overlap(must_cut, keeps), _total(must_cut)),
    }
    target = reference.get("target_duration")
    if target is not None:
        target = _number(target, "target_duration")
        if not target or not math.isfinite(output / target):
            raise InputError("target_duration must be positive and usable.")
        report["target_duration"] = target
        report["duration_error"] = round(abs(output - target) / target, 4)
        report["duration_overrun_seconds"] = round(max(0.0, output - target), 3)
    words, complete = _words(project, duration)
    split, boundaries = _mid_word_boundaries(keeps, words, duration)
    report["word_timings_complete"] = complete
    report["cut_boundaries"] = boundaries
    report["mid_word_cuts"] = split
    report["mid_word_cut_rate"] = _ratio(split, boundaries) if boundaries else 0.0
    if highlights:
        length = _number(reference.get("clip_length", 30), "clip_length")
        count = _number(reference.get("clip_count", min(20, max(len(highlights), 5))), "clip_count")
        if length not in (15, 30, 45, 60) or not count.is_integer() or not 1 <= count <= 24:
            raise InputError("Choose clip_length 15, 30, 45 or 60 and clip_count from 1 through 24.")
        board = _board(project, int(length), int(count))
        if not board:
            report["highlight_hit_rate"] = None
            report["board_precision"] = None
            report["highlight_note"] = "The Clips board returned no usable source clips."
        else:
            hits = [any(start < b_end and end > b_start for b_start, b_end in board) for start, end in highlights]
            useful = [any(start < h_end and end > h_start for h_start, h_end in highlights) for start, end in board]
            report["highlight_hit_rate"] = _ratio(sum(hits), len(hits))
            report["board_precision"] = _ratio(sum(useful), len(useful))
    chapters = reference.get("chapters")
    found = draft.get("chapters") or []
    if chapters is not None and not isinstance(chapters, list):
        raise InputError("chapters must be an array.")
    if isinstance(chapters, list) and chapters:
        wanted = [_number(row.get("source_start") if isinstance(row, dict) else row, "chapter") for row in chapters]
        if not isinstance(found, list) or (declared and max(wanted) > declared):
            raise InputError("Chapters need an array of source times within the recording.")
        starts = [_number(row.get("source_start", row.get("start")), "draft chapter")
                  for row in found if isinstance(row, dict) and ("source_start" in row or "start" in row)]
        report["has_source_chapters"] = bool(found) and all(
            isinstance(row, dict) and "source_start" in row for row in found)
        if declared and report["has_source_chapters"] and any(start > declared for start in starts):
            raise InputError("A draft chapter extends past the source duration.")
        report["chapter_count"] = {"reference": len(wanted), "draft": len(starts)}
        report["chapter_mean_error_seconds"] = (
            round(sum(min(abs(time - other) for other in starts) for time in wanted) / len(wanted), 2) if starts else None)
    return report


def _required(value: Any) -> set[str]:
    if not isinstance(value, list) or any(not isinstance(key, str) or key not in METRICS for key in value):
        raise InputError("required_metrics must be an array of known score names.")
    return set(value)


def _passes(report: dict[str, Any], thresholds: dict[str, float], required: set[str] | None = None) -> list[str]:
    failures = []
    if required:
        if not report["has_draft_ranges"]:
            failures.append("Missing evidence: draft.keep_ranges")
            # The full-recording fallback must not improve a strict suite mean.
            for key in ("must_keep_recall", "must_cut_leak", "kept_ratio", "duration_error", "duration_overrun_seconds",
                        "output_duration", "listed_duration", "cut_boundaries", "mid_word_cuts", "mid_word_cut_rate"):
                report[key] = None
        if not report["has_source_duration"]:
            failures.append("Missing evidence: sources.A.duration")
            for key in ("source_duration", "kept_ratio", "cut_boundaries", "mid_word_cuts", "mid_word_cut_rate"):
                report[key] = None
        if not report["word_timings_complete"]:
            report["mid_word_cut_rate"] = report["mid_word_cuts"] = None
        if "chapter_mean_error_seconds" in report and not report.get("has_source_chapters"):
            report["chapter_mean_error_seconds"] = None
        for key in sorted(required):
            if report.get(key) is None:
                failures.append(f"Missing evidence: {key}")
    for key, limit in thresholds.items():
        value = report.get(key)
        if value is None:
            continue
        # Rates are printed to four decimal places. A zero-tolerance check
        # must still catch one repeated frame in an hour-long recording.
        if key == "duplicate_rate" and report.get("listed_duration", 0) > 0:
            value = report["duplicate_seconds"] / report["listed_duration"]
        elif key == "mid_word_cut_rate" and report.get("cut_boundaries"):
            value = report["mid_word_cuts"] / report["cut_boundaries"]
        if (value < limit) if key in HIGHER_IS_BETTER else (value > limit):
            failures.append(f"{key}={value} (limit {limit})")
    return failures


def run_suite(manifest_path: Path, *, strict: bool = False) -> tuple[dict[str, Any], bool]:
    manifest = _load(manifest_path)
    if not isinstance(manifest, dict) or not isinstance(manifest.get("cases"), list) or not manifest["cases"]:
        raise InputError("The suite needs a non-empty cases array.")
    if not isinstance(manifest.get("strict", False), bool):
        raise InputError("strict must be true or false.")
    if "thresholds" in manifest and not isinstance(manifest["thresholds"], dict):
        raise InputError("thresholds must be an object.")
    strict = strict or manifest.get("strict", False)
    thresholds = dict(DEFAULT_THRESHOLDS)
    for key, value in manifest.get("thresholds", {}).items():
        if key not in METRICS:
            raise InputError(f"Unknown threshold: {key}")
        limit = _number(value, f"thresholds.{key}")
        if key in RATES and limit > 1:
            raise InputError(f"{key} must be between 0 and 1.")
        thresholds[key] = limit
    required = _required(manifest.get("required_metrics", []))
    if strict:
        required.update(thresholds)
    base = manifest_path.parent
    results, ok = [], True
    for index, case in enumerate(manifest["cases"], start=1):
        if not isinstance(case, dict) or not all(isinstance(case.get(key), str) and case[key].strip()
                                                 for key in ("reference", "project")):
            raise InputError(f"Case {index} needs reference and project paths.")
        report = evaluate(_load(base / case["reference"]), _load(base / case["project"]))
        needed = required | _required(case.get("required_metrics", []))
        failures = _passes(report, thresholds, needed)
        if needed:
            report["required_metrics"] = sorted(needed)
        ok = ok and not failures
        results.append({"name": case.get("name") or f"case-{index}", **report, "passed": not failures, "failures": failures})
    summary: dict[str, Any] = {"cases": len(results), "passed": sum(row["passed"] for row in results)}
    scores = {"must_keep_recall", "must_cut_leak", "highlight_hit_rate", "board_precision",
              "mid_word_cut_rate", "duration_error"}
    for row in results:
        scores.update(row.get("required_metrics", []))
    for key in sorted(scores | thresholds.keys()):
        values = [row[key] for row in results if isinstance(row.get(key), (int, float))]
        if values:
            summary[f"mean_{key}"] = round(sum(values) / len(values), 4)
    return {"thresholds": thresholds, "summary": summary, "results": results}, ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("reference", nargs="?", type=Path)
    parser.add_argument("project", nargs="?", type=Path)
    parser.add_argument("--suite", type=Path, help="manifest of reference/project pairs")
    parser.add_argument("--strict", action="store_true", help="require evidence for all suite thresholds")
    args = parser.parse_args(argv)
    if args.strict and not args.suite:
        parser.error("--strict requires --suite")
    try:
        if args.suite:
            report, ok = run_suite(args.suite, strict=args.strict)
        elif args.reference and args.project:
            report, ok = evaluate(_load(args.reference), _load(args.project)), True
        else:
            parser.error("give reference and project, or --suite manifest.json")
    except InputError as error:
        print(f"evaluate_edit: {error}", file=sys.stderr)
        return 2
    json.dump(report, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
