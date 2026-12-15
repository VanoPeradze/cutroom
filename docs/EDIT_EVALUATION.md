# Edit quality evaluation

`scripts/evaluate_edit.py` compares the Director's saved draft with notes you
make while watching the original recording. It reads JSON and prints a report
offline. It never renders, transcribes or uploads anything.

Use the same private recordings before and after a change. Include gameplay,
tutorials, quiet dialogue and speakers who switch languages. Save the draft
before rearranging clips. The tool scores `draft.keep_ranges` against source A.
It cannot assess later edits on independent tracks, the final render, subtitle
accuracy or whether the story makes sense. Review the cuts yourself as well.

> **בעברית בקצרה:** בוחרים כמה הקלטות אמיתיות, צופים בכל אחת פעם אחת ורושמים
> בקובץ JSON מה חייב להישאר, מה חייב לצאת, איפה הרגעים הכי טובים ואיפה מתחילים
> פרקים. אחרי כל שינוי בעורך מריצים את הסט ומקבלים ציון לכל הקלטה ועבר/נכשל.

## 1. Write a reference for one recording

Mark times in seconds on the **original recording** (source A). For an
exploratory run, include only the fields you want to measure. Each interval
needs a start before its end, within the recording.

```json
{
  "must_keep": [{"start": 12.0, "end": 41.5, "label": "the clutch"}],
  "must_cut": [{"start": 300.0, "end": 420.0, "label": "lobby wait"}],
  "highlights": [{"start": 610.0, "end": 640.0}],
  "chapters": [0, 185.0, 902.5],
  "target_duration": 600,
  "clip_length": 30
}
```

- Mark important moments in `must_keep` and unwanted time in `must_cut`.
  Markings in those two groups cannot overlap.
- Put each potential Short in `highlights`. Each counts separately, even if
  two overlap. A hit needs any overlap with a suggested clip.
- Give `chapters` as source seconds or objects such as `{"source_start": 185}`.
- Set `target_duration` to the requested edit length in seconds.
- Choose a `clip_length` of 15, 30, 45 or 60 seconds for the Clips board.
  Optionally set `clip_count` to a number from 1 to 24.

## 2. Score one project

Build the edit in CUTROOM as usual, then point the script at the project file
(`data/projects/<id>/project.json`):

```powershell
.venv\Scripts\python.exe scripts/evaluate_edit.py reference.json data\projects\project_123\project.json
```

| Score | Meaning | Better |
| --- | --- | --- |
| `must_keep_recall` | Share of must-keep seconds still in the edit | higher |
| `must_cut_leak` | Share of must-cut seconds that survived | lower |
| `duration_error` | Distance from `target_duration`, as a fraction | lower |
| `duration_overrun_seconds` | Seconds over the target, zero for shorter edits | lower |
| `duplicate_seconds` | Repeated source time in the draft's list of intervals | lower |
| `duplicate_rate` | Repeated seconds divided by all listed seconds | lower |
| `mid_word_cut_rate` | Share of cut edges more than 40 ms inside a word | lower |
| `highlight_hit_rate` | Your highlights found on the Clips board | higher |
| `board_precision` | Clips board moments that match one of your highlights | higher |
| `chapter_mean_error_seconds` | Average distance from your chapter starts to the draft's | lower |

For example, a draft listing seconds 0–10, 8–15 and 8–15 again has a
`listed_duration` of 24 seconds. The editor merges these intervals into 15
seconds of unique coverage, reported as `output_duration`. This gives
`duplicate_seconds` of 9 and a `duplicate_rate` of 0.375. A target of 12 seconds
gives a `duration_overrun_seconds` of 3. An intentional replay on a manual
track is outside this measurement.

## 3. Run the whole set with evidence checks

Save the following as `evaluation/suite.json`. Paths are relative to the
manifest. Here both recordings need reference markings, word timings and
a working Clips board.

```json
{
  "strict": true,
  "thresholds": {
    "must_keep_recall": 0.95,
    "duplicate_seconds": 0,
    "duration_overrun_seconds": 0.05
  },
  "cases": [
    {"name": "valorant-ranked-01", "reference": "valorant-01.reference.json", "project": "valorant-01.project.json"},
    {"name": "talking-short-03", "reference": "talk-03.reference.json", "project": "talk-03.project.json"}
  ]
}
```

```powershell
.venv\Scripts\python.exe scripts/evaluate_edit.py --suite evaluation\suite.json
```

You can also add `--strict` to the command to enable strict mode for one run.
Strict mode requires a positive `sources.A.duration`, nonempty draft ranges,
and evidence for **every threshold**, including defaults. The default checks
are `must_keep_recall ≥ 0.9`, `must_cut_leak ≤ 0.2`, `highlight_hit_rate ≥ 0.5`
and `mid_word_cut_rate ≤ 0.1`. Your thresholds override or extend them.
The numbers above are example limits for your own tests.

For a mixed set, omit `strict` and list only the scores that must have evidence.
Suite and case requirements combine. Requiring a score checks availability.
Set a threshold to enforce a particular value.

```json
{
  "required_metrics": ["must_keep_recall", "duplicate_seconds"],
  "thresholds": {"duplicate_seconds": 0, "chapter_mean_error_seconds": 4},
  "cases": [
    {
      "name": "bilingual tutorial",
      "reference": "tutorial.reference.json",
      "project": "tutorial.project.json",
      "required_metrics": ["mid_word_cut_rate", "chapter_mean_error_seconds"]
    },
    {
      "name": "gameplay without commentary",
      "reference": "game.reference.json",
      "project": "game.project.json",
      "required_metrics": ["highlight_hit_rate"]
    }
  ]
}
```

## 4. Interpret a result

Read `passed` and `failures` for each case. For example, `Missing evidence: mid_word_cut_rate`
means the required word timing data was absent, partial or inconsistent.
Check the transcript and regenerate it if needed. A Clips board score needs
highlight markings and usable clips from saved audio analysis. Chapter scores
need source timestamps from both the reference and the draft. Legacy chapter
rows with only `start` have no verified source clock. An exploratory score
can use these rows, while a required chapter check fails.

Exploratory runs keep the earlier fallback behavior. Missing draft ranges use
the full recording, unavailable scores skip their thresholds, and missing word
timings can produce a zero split rate. Check `has_draft_ranges`,
`has_source_duration` and `word_timings_complete` before relying on a score.
Any required metric enables the draft and source checks. A missing required
word score appears as `null` and is excluded from that mean.
The script checks duplicate and word split rates before rounding them to
four decimal places for display. A limit of zero can catch a single repeated
frame in a long draft even if the displayed rate rounds to zero.

| Exit code | Meaning |
| --- | --- |
| 0 | A single report was generated, or all enabled suite checks passed |
| 1 | A suite threshold failed or required evidence was missing |
| 2 | A file, command or check was invalid |

Recordings and project files are private. Keep the evaluation folder outside the
repository, or add it to `.gitignore`.
