# Podcast source selection

In 2.2 Beta, a seam between transcript rows is checked against the speech on both sides. The ranker considers questions, unfinished phrases, pauses, repeated takes and topic changes. English and Hebrew cue lists are heuristics. Other languages still use timing and punctuation. A complete exchange may finish before a target duration. Explicit duration requirements remain binding.

When available, one local model comparison can see up to 110 characters on either side of a quote within the existing 4,200-character text budget. This extra context stays outside the clip. Check what is actually audible with **Jump to start** and **Last 4 seconds**.

Run from the project root with the application dependencies installed.

```shell
python -m scripts.benchmark_podcast
python -m pytest tests/test_podcast_benchmark.py tests/test_spoken_boundaries.py
```

The first command prints a local JSON report. The benchmark uses original
synthetic transcripts and makes no model or network calls.

Five episodes each contain one question, answer and outcome among routine
production notes. The examples cover English, Hebrew, a language switch,
early and late exchanges, and a 59:56 transcript. Each episode uses a
12-second cap. Two controls contain no speech or an unfinished answer.
Only transcript rows and the edit settings go to the ranker.

| Count | How to read it |
| --- | --- |
| `top1`, `top3` | Out of five episodes, how many include the exact reference exchange in the first choice or first three choices? |
| `partial` | How many include only part of the exchange in at least one of those choices? Lower is better. |
| `withheld` | For how many controls did the ranker return no suggestion? |

Every reported interval must cover the listed source rows in order, start
and end on their boundaries, and fit the duration cap. Review the individual
cases for source times and ranking signals. `rank_ms` measures only the
ranking call on the current machine.

The baseline stores the first three choices recorded on commit `7d01bab`
with a simulated `precision_no_fit` and the same inputs. It found one exchange
and withheld one control. Recompute it on that revision if you change fixtures.
These examples are intentionally small. They cannot establish transcription
accuracy, real editing quality, export timing or time saved. Use the
[edit evaluation guide](EDIT_EVALUATION.md) to compare real recordings with
editor notes.
