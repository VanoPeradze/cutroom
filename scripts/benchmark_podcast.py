"""Offline regression probe for local podcast source suggestions. See docs/PODCAST_BENCHMARK.md."""
from __future__ import annotations

import json
from time import perf_counter


def fixtures():
    """One authored exchange per show, with four seconds between topics."""
    english = ("We recorded the introduction on Monday morning.",
               "The list of tracks is in a folder on the desk.",
               "These notes will be in the archive after the show.")
    hebrew = ("הקלטנו את הפתיח ביום שני בבוקר.",
              "רשימת הרצועות נמצאת בתיקייה על השולחן.",
              "אחרי השידור נעביר את ההערות לארכיון.")
    cases = [
        ("en-first", "en", 0, 6, english,
         ("Why did the team stop doing live demos?",
          "The last one crashed in front of our first customer.",
          "We switched to a recording and signed the deal.")),
        ("he-middle", "he", 2, 7, hebrew,
         ("איך הצלחת להקליט את הריאיון בזמן הסערה?",
          "הרוח כיסתה את הקול, אז נכנסנו למכונית.",
          "בסוף שמענו את האורחת כל כך ברור שהשתמשנו בטייק הראשון.")),
        ("mixed", "he", 1, 5, hebrew,
         ("למה עברתם ל־proxy באמצע העריכה?",
          "The laptop dropped frames whenever we switched cameras.",
          "אחרי ההמרה הצלחנו לנגן את שתי המצלמות ביחד.")),
        ("en-last", "en", 5, 6, english,
         ("How did you find the missing footage?",
          "The camera stored a second copy on the other card.",
          "We restored the entire interview before lunch.")),
        ("late-hour", "en", 215, 225, english,
         ("What changed when the orchestra played outside?",
          "We lost the quiet notes, so we moved closer.",
          "That gave us the cleanest take of the whole tour.")),
    ]
    for name, language, position, count, neutral, exchange in cases:
        topics = [neutral] * count
        topics[position] = exchange
        yield name, language, _segments(topics), [f"s{position*3+i}" for i in range(3)]
    yield "no-speech", "en", [], []
    yield "cut-off", "en", _segments([("Why did the band cancel?",
                                      "The reason we had to cancel was...")]), []


def _segments(topics):
    return [{"id": f"s{i*3+j}", "text": text, "start": 16*i+4*j, "end": 16*i+4*j+4}
            for i, topic in enumerate(topics) for j, text in enumerate(topic)]


def _brief(language):
    return {"goal": "short", "edit_style": "talking_clips", "language": language,
            "duration_mode": "style", "target_duration": 12, "aspect": "9:16", "fps": 30}


# Top three proposals observed in 7d01bab on these exact fixtures. Each value is
# the first row number of a three-row topic, except for the truncated exchange.
_PREVIOUS = {"en-first": [15, 12, 9], "he-middle": [18, 15, 12], "mixed": [12, 9, 6],
             "en-last": [15, 12, 9], "late-hour": [672, 669, 666], "no-speech": [], "cut-off": [0]}


def _score(expected, suggestions):
    if not expected:
        return {"withheld": not suggestions}
    return {"top1": expected in suggestions[:1], "top3": expected in suggestions[:3],
            "partial": any(bool(set(ids) & set(expected)) and not set(expected) <= set(ids)
                           for ids in suggestions[:3])}


def _inspect(row, source, target):
    ids, spans = row["segment_ids"], row["playback_ranges"]
    if not ids or len(spans) != 1 or not all(key in source for key in ids):
        raise ValueError("Expected one contiguous source interval using only known IDs")
    a, b = spans[0]["start"], spans[0]["end"]
    covered = [key for key, s in source.items() if s["end"] > a and s["start"] < b]
    if (covered != ids or a != source[ids[0]]["start"] or b != source[ids[-1]]["end"]
            or not 0 < b-a <= target):
        raise ValueError("Proposal is outside the source transcript or duration contract")
    return {"ids": ids, "start": a, "end": b, "duration": b-a, "signals": row["signals"]}


def run(ranker):
    report = []
    for name, lang, segments, expected in fixtures():
        source = {s["id"]: s.copy() for s in segments}
        previous = [[s["id"] for s in segments[i:i+3]] for i in _PREVIOUS[name]]
        brief = _brief(lang)
        start = perf_counter()
        windows = ranker(segments, brief)
        elapsed = perf_counter() - start
        choices = [_inspect(row, source, brief["target_duration"]) for row in windows[:3]]
        report.append({"case": name, "source_seconds": segments[-1]["end"] if segments else 0,
                       "target_seconds": brief["target_duration"], "expected_ids": expected,
                       "rank_ms": round(elapsed*1000, 3), "top_choices": choices,
                       "baseline": _score(expected, previous),
                       "current": _score(expected, [row["ids"] for row in choices])})
    totals = {key: {metric: sum(bool(case[key].get(metric)) for case in report)
                    for metric in ("top1", "top3", "partial", "withheld")}
              for key in ("baseline", "current")}
    positives = sum(bool(row["expected_ids"]) for row in report)
    return {"exchanges": positives, "negatives": len(report)-positives, **totals, "cases": report}


if __name__ == "__main__":
    from cutroom.podcast_windows import rank_windows

    print(json.dumps(run(rank_windows), indent=2))
