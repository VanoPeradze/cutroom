"""Choose both edges of an automatic highlight together, on the source clock.

This is a timing aid for gameplay and suggested clips only. It never changes
canonical ASR rows, approved story passages, or the user's timeline.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from typing import Any

from .story_candidates import _complete_boundary
from .story_evidence import _complete_word_spans
from .utils import merge_ranges, range_duration


def sentence_end(text: str) -> bool:
    # Directional marks can occur after punctuation in mixed RTL/LTR speech.
    return _complete_boundary(text.rstrip(" \t\n\r\u200e\u200f\u061c"))


def speech_lines(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Split display lines at verified sentence/pause boundaries only.

    The same words must occur in the same order, even when repeated. The
    transcript supplies punctuation in case the individual labels lack it.
    Never use a partial ASR word list to infer a safe pause.
    """
    lines = []
    for row in segments:
        try:
            start, end = float(row["start"]), float(row["end"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not (0 <= start < end and math.isfinite(end * 1000)):
            continue
        text = str(row.get("text") or "")
        spans = _complete_word_spans({**row, "text": text})
        if not spans:
            lines.append({"start": start, "end": end, "text": text,
                          "unknown": not row.get("words") and end - start > 12.0})
            continue
        words, left = [], 0
        for index, span in enumerate(spans):
            after = spans[index + 1] if index + 1 < len(spans) else None
            right = after["char_start"] if after else len(text)
            label = text[left:right]
            words.append({"start": span["start"], "end": span["end"], "word": label})
            left = right
            # A full stop within a number (e.g. 2.5) is not a sentence end.
            decimal = label.endswith(".") and right < len(text) and text[right].isdigit()
            stop = sentence_end(label) and not decimal
            if not after or after["start"] - span["end"] > 0.7 or stop:
                lines.append({"start": words[0]["start"], "end": words[-1]["end"],
                              "text": "".join(word["word"] for word in words).strip(),
                              "words": words})
                words = []
    lines.sort(key=lambda line: (line["start"], line["end"]))
    for previous, line in zip(lines, lines[1:]):
        if 0 <= line["start"] - previous["end"] <= 0.7 and not sentence_end(previous["text"]):
            line["partial_start"] = True
    return lines


def _ms(t: float) -> int:
    return round(t * 1000)


def excerpt(line: dict[str, Any], start: float, end: float) -> dict[str, Any]:
    """Limit a line to the audible words when reliable timings are available."""
    if line["start"] >= start - 1e-6 and line["end"] <= end + 1e-6:
        return line
    partial = {**line, "partial_start": line.get("partial_start") or line["start"] < start,
               "partial_end": line.get("partial_end") or line["end"] > end}
    if line.get("words"):
        words = [word for word in line["words"] if word["start"] < end - 1e-6 and word["end"] > start + 1e-6]
        partial.update(words=words, text="".join(word["word"] for word in words).strip())
    else:
        # There is no evidence which words survived an explicit source cut.
        # Quoting the entire line could advertise words the user removed.
        partial["text"] = ""
    return partial


class _Spans:
    """Overlapping speakers protect the union. Touching edges remain legal."""

    def __init__(self, rows: list[tuple[int, int]]):
        self.starts: list[int] = []
        self.ends: list[int] = []
        for start, end in sorted(rows):
            if self.ends and start < self.ends[-1]:
                self.ends[-1] = max(self.ends[-1], end)
            elif end > start:
                self.starts.append(start)
                self.ends.append(end)

    def edges(self, at: int) -> tuple[int, ...]:
        i = bisect_left(self.starts, at) - 1
        if i >= 0 and at < self.ends[i]:
            return self.starts[i], self.ends[i]
        return (at,)

    def overlaps(self, start: float, end: float) -> bool:
        i = bisect_right(self.ends, _ms(start))
        return i < len(self.starts) and self.starts[i] < _ms(end)

    def can_cut(self, at: float) -> bool:
        return len(self.edges(_ms(at))) == 1


class SpeechWindows:
    """Build once per analysis, then check nearby boundaries by binary search."""

    def __init__(self, lines: list[dict[str, Any]]):
        words = []
        phrases: list[tuple[int, int]] = []
        complete = False
        for line in lines:
            left, right = _ms(line["start"]), _ms(line["end"])
            words.extend((_ms(word["start"]), _ms(word["end"])) for word in line.get("words") or [line])
            # An unworded, stretched Whisper row is not proof of continuous
            # speech. Still protect it against destructive silence removal.
            if line.get("unknown"):
                continue
            if phrases and not complete and left - phrases[-1][1] <= 700:
                phrases[-1] = (phrases[-1][0], max(right, phrases[-1][1]))
            else:
                phrases.append((left, right))
            complete = sentence_end(line["text"])
        self.phrases = _Spans(phrases)
        self.words = _Spans(words)

    def fit(self, start: float, end: float, duration: float, budget: float, *,
            reach: float = 2.5, anchor: float | None = None) -> tuple[float, float] | None:
        """Keep the selected peak, prefer a complete thought, never slice a
        timed word just to reach the limit. Shift the opposite edge to make
        room for a finish when possible. Decline an impossible suggestion.
        """
        start_ms, end_ms = _ms(start), _ms(end)
        limit, stop, radius = _ms(budget), _ms(duration), _ms(reach)
        center = _ms(anchor) if anchor is not None else (start_ms + end_ms) // 2
        for spans in (self.phrases, self.words):
            starts, ends = set(spans.edges(start_ms)), set(spans.edges(end_ms))
            # If moving out would exceed the budget, try sliding the entire
            # window first. Re-check the opposite edge instead of hard-capping.
            for left in tuple(starts):
                if left + limit < end_ms:
                    ends.update(spans.edges(left + limit))
            for right in tuple(ends):
                if right - limit > start_ms:
                    starts.update(spans.edges(right - limit))
            choices = [(left, right) for left in starts for right in ends
                       if 0 <= left <= center < right <= stop and right - left <= limit
                       and abs(left - start_ms) <= radius and abs(right - end_ms) <= radius]
            if choices:
                left, right = max(choices, key=lambda pair: (
                    (start_ms == 0 and pair[0] == 0) or (end_ms == stop and pair[1] == stop),
                    pair[1] - pair[0], -abs(pair[0] - start_ms) - abs(pair[1] - end_ms), -pair[0]))
                return left / 1000, right / 1000
        return None

    def fit_ranges(self, ranges: list[dict[str, float]], duration: float, target: float,
                   *, minimum: float) -> list[dict[str, float]]:
        """Reserve the original duration of later highlights while fitting each
        edge. A little extra time for the first finish must not lose the last.
        """
        kept = []
        spare = target - range_duration(ranges)
        for row in ranges:
            length = row["end"] - row["start"]
            fit = self.fit(row["start"], row["end"], duration, length + spare)
            spare += length
            if fit and fit[1] - fit[0] >= min(minimum, length):
                kept.append(fit)
                spare -= fit[1] - fit[0]
        return merge_ranges(kept, gap=0.0)

    def suggestions(self, duration: float, length: float, step: float) -> Iterator[tuple[float, float]]:
        """Score actual playable windows, including a partial final stride."""
        tail = max(0.0, duration - length)
        seen = set()
        for index in range(math.ceil(tail / step) + 1):
            start = min(index * step, tail)
            window = self.fit(start, start + length, duration, length, reach=3.0)
            if window and window not in seen and window[1] - window[0] >= min(length, 5.0) * 0.6:
                seen.add(window)
                yield window
