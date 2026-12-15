import importlib.util
import json
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("evaluate_edit", Path(__file__).resolve().parents[1] / "scripts" / "evaluate_edit.py")
evaluate_edit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evaluate_edit)


def project(keeps, words=()):
    return {
        "id": "p1",
        "sources": {"A": {"duration": 100.0}},
        "draft": {"keep_ranges": [{"start": a, "end": b} for a, b in keeps],
                  "chapters": [{"source_start": 0.0}, {"source_start": 52.0}]},
        "analysis": {"transcript": {"segments": [{"words": [{"start": a, "end": b} for a, b in words]}]}},
    }


def test_scores_keep_recall_cut_leak_duration_words_and_chapters():
    reference = {"must_keep": [{"start": 10, "end": 30}], "must_cut": [{"start": 60, "end": 80}],
                 "target_duration": 40, "chapters": [0, 50]}
    report = evaluate_edit.evaluate(reference, project([(0, 20), (70, 90)], words=[(19.5, 20.5)]))
    assert report["must_keep_recall"] == 0.5
    assert report["must_cut_leak"] == 0.5
    assert report["duration_error"] == 0.0
    assert report["mid_word_cuts"] == 1 and report["cut_boundaries"] == 3
    assert report["chapter_mean_error_seconds"] == 1.0


def test_reference_contradictions_are_rejected():
    with pytest.raises(evaluate_edit.InputError):
        evaluate_edit.evaluate({"must_keep": [{"start": 0, "end": 5}], "must_cut": [{"start": 4, "end": 6}]}, project([(0, 5)]))
    with pytest.raises(evaluate_edit.InputError):
        evaluate_edit.evaluate({"must_keep": [{"start": 5, "end": 1}]}, project([(0, 5)]))


def test_suite_reports_thresholds_and_exit_code(tmp_path, capsys):
    (tmp_path / "ref.json").write_text(json.dumps({"must_keep": [{"start": 0, "end": 10}]}))
    (tmp_path / "good.json").write_text(json.dumps(project([(0, 10)])))
    (tmp_path / "bad.json").write_text(json.dumps(project([(50, 60)])))
    manifest = {"cases": [{"name": "good", "reference": "ref.json", "project": "good.json"},
                          {"name": "bad", "reference": "ref.json", "project": "bad.json"}]}
    (tmp_path / "suite.json").write_text(json.dumps(manifest))
    assert evaluate_edit.main(["--suite", str(tmp_path / "suite.json")]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["summary"] == {"cases": 2, "passed": 1, "mean_must_keep_recall": 0.5, "mean_mid_word_cut_rate": 0.0}
    assert report["results"][1]["failures"] == ["must_keep_recall=0.0 (limit 0.9)"]
    assert evaluate_edit.main(["--suite", str(tmp_path / "missing.json")]) == 2


def suite(tmp_path, reference, value, *, case=None, **settings):
    for name, data in [("reference", reference), ("project", value)]:
        (tmp_path / f"{name}.json").write_text(json.dumps(data))
    manifest = {"cases": [{"reference": "reference.json", "project": "project.json", **(case or {})}],
                **settings}
    path = tmp_path / "suite.json"
    path.write_text(json.dumps(manifest))
    return path


def test_strict_cli_and_manifest_require_evidence_for_default_and_explicit_thresholds(tmp_path, capsys):
    reference = {"must_keep": [{"start": 1, "end": 3}]}
    value = project([(0, 20)])
    path = suite(tmp_path, reference, value, thresholds={"duration_error": 0.2})
    assert evaluate_edit.run_suite(path)[1]  # Existing optional-evidence behavior.
    assert evaluate_edit.main(["--suite", str(path), "--strict"]) == 1
    report = json.loads(capsys.readouterr().out)
    row = report["results"][0]
    assert row["mid_word_cut_rate"] is None
    assert "mean_mid_word_cut_rate" not in report["summary"]
    assert set(row["failures"]) == {f"Missing evidence: {name}" for name in
                                    ["must_cut_leak", "highlight_hit_rate", "mid_word_cut_rate", "duration_error"]}
    path = suite(tmp_path, reference, value, thresholds={"duration_error": 0.2}, strict=True)
    assert evaluate_edit.run_suite(path) == (report, False)


def test_strict_positive_with_real_board_and_word_timings(tmp_path):
    value = project([(0, 30)], [(4, 5)])
    value["pre_analysis"] = {"audio": {"A": {"waveform": [
        {"start": second, "end": second + 1, "rms_dbfs": -12 if second < 30 else -48,
         "peak_dbfs": -6 if second < 30 else -42}
        for second in range(100)]}}}
    reference = {"must_keep": [{"start": 0, "end": 20}], "must_cut": [{"start": 35, "end": 60}],
                 "highlights": [{"start": 0, "end": 15}], "target_duration": 30, "chapters": [0, 52]}
    path = suite(tmp_path, reference, value, strict=True,
                 thresholds={"duration_overrun_seconds": 0, "duplicate_seconds": 0, "chapter_mean_error_seconds": 1})
    report, ok = evaluate_edit.run_suite(path)
    assert ok and report["summary"]["passed"] == 1
    assert report["results"][0]["highlight_hit_rate"] == 1
    assert report["summary"]["mean_duplicate_seconds"] == 0


@pytest.mark.parametrize("bad", ["no_words", "partial", "malformed", "labels", "word_outside", "incomplete_segment"])
def test_required_word_evidence_never_claims_zero_for_partial_or_unusable_data(tmp_path, bad):
    value = project([(0, 20)], [(4, 5)])
    rows = value["analysis"]["transcript"]["segments"]
    if bad == "no_words":
        rows.clear()
    if bad == "partial":
        rows[0]["word_timing_complete"] = False
    if bad == "malformed":
        rows[0]["words"].append({"start": "nan", "end": 7})
    if bad == "labels":
        rows[0].update(text="Look here!", words=[{"word": "Look", "start": 4, "end": 5}])
    if bad == "word_outside":
        rows[0]["words"].append({"start": 101, "end": 102})
    if bad == "incomplete_segment":
        rows.append({"start": 18, "end": 21, "text": "Missing words."})
    report, ok = evaluate_edit.run_suite(suite(tmp_path, {}, value, required_metrics=["mid_word_cut_rate"]))
    assert not ok
    assert report["results"][0]["failures"] == ["Missing evidence: mid_word_cut_rate"]


def test_missing_board_and_chapters_fail_only_where_required(tmp_path):
    reference = {"highlights": [{"start": 3, "end": 7}], "chapters": [0, 52]}
    value = project([(0, 11)])
    value["draft"]["chapters"] = [{"start": 0}]  # Output clock is ambiguous without source_start.
    path = suite(tmp_path, reference, value, case={"required_metrics": ["chapter_mean_error_seconds", "board_precision"]})
    manifest = json.loads(path.read_text())
    manifest["cases"].append({"reference": "reference.json", "project": "project.json"})
    path.write_text(json.dumps(manifest))
    report, ok = evaluate_edit.run_suite(path)
    assert not ok and report["summary"]["passed"] == 1
    assert report["results"][0]["failures"] == [
        "Missing evidence: board_precision", "Missing evidence: chapter_mean_error_seconds"]
    assert report["results"][0]["chapter_mean_error_seconds"] is None
    assert report["results"][1]["chapter_mean_error_seconds"] == 26
    assert report["results"][1]["passed"]


def test_missing_draft_or_source_is_not_evidence_for_keep_recall(tmp_path):
    ref = {"must_keep": [{"start": 1, "end": 2}]}
    for value, key in [(project([]), "draft.keep_ranges"),
                       ({**project([(0, 8)]), "sources": {}}, "sources.A.duration")]:
        report, ok = evaluate_edit.run_suite(suite(tmp_path, ref, value, required_metrics=["must_keep_recall"]))
        assert not ok and f"Missing evidence: {key}" in report["results"][0]["failures"]
        if key == "draft.keep_ranges":
            assert "mean_must_keep_recall" not in report["summary"]


def test_duplicate_seconds_preserve_multiplicity_and_are_separate_from_unique_coverage(tmp_path):
    value = project([(8, 13), (2, 10), (2, 10), (4, 6), (13, 15)])
    ref = {"target_duration": 12, "must_keep": [{"start": 0, "end": 20}]}
    path = suite(tmp_path, ref, value, thresholds={"duplicate_seconds": 0, "duration_overrun_seconds": 0.5})
    report, ok = evaluate_edit.run_suite(path)
    row = report["results"][0]
    assert not ok
    assert row["output_duration"] == 13 and row["listed_duration"] == 25
    assert row["must_keep_recall"] == 0.65
    assert row["duplicate_seconds"] == 12 and row["duplicate_rate"] == 0.48
    assert row["duration_overrun_seconds"] == 1
    assert row["cut_boundaries"] == 2
    assert "duplicate_seconds=12.0 (limit 0.0)" in row["failures"]
    assert "duration_overrun_seconds=1.0 (limit 0.5)" in row["failures"]


def test_under_budget_and_touching_intervals_do_not_trigger_overrun_or_duplicate(tmp_path):
    value = project([(1, 10), (10, 20)])
    path = suite(tmp_path, {"target_duration": 30}, value,
                 thresholds={"duration_overrun_seconds": 0, "duplicate_rate": 0})
    report, ok = evaluate_edit.run_suite(path)
    assert ok and report["results"][0]["duration_error"] == 0.3667


def test_zero_tolerance_catches_one_repeated_frame_even_when_rate_rounds_to_zero(tmp_path):
    value = project([(0, 1800.04), (1800, 3600)])
    value["sources"]["A"]["duration"] = 3600
    path = suite(tmp_path, {}, value, thresholds={"duplicate_rate": 0})
    report, ok = evaluate_edit.run_suite(path)
    assert not ok and report["results"][0]["duplicate_seconds"] == 0.04
    assert report["results"][0]["failures"][0].startswith("duplicate_rate=")


def test_highlights_remain_independent_events_despite_overlap(monkeypatch):
    monkeypatch.setattr(evaluate_edit, "_board", lambda *args: [(0, 5)])
    ref = {"highlights": [{"start": 1, "end": 8}, {"start": 7, "end": 11}]}
    assert evaluate_edit.evaluate(ref, project([(1, 20)]))["highlight_hit_rate"] == 0.5


@pytest.mark.parametrize("settings", [
    {"strict": "false"}, {"required_metrics": "mid_word_cut_rate"}, {"required_metrics": ["missing"]},
    {"thresholds": None},
    {"thresholds": {"must_kepp_recall": 1}}, {"thresholds": {"duplicate_seconds": -1}},
    {"thresholds": {"duplicate_rate": 1.2}}, {"thresholds": {"duration_error": float("nan")}},
    {"thresholds": {"duration_error": True}}, {"case": {"required_metrics": [None]}},
])
def test_invalid_checks_are_input_errors(tmp_path, capsys, settings):
    path = suite(tmp_path, {}, project([(0, 8)]), **settings)
    assert evaluate_edit.main(["--suite", str(path)]) == 2
    result = capsys.readouterr()
    assert not result.out and "evaluate_edit:" in result.err


@pytest.mark.parametrize("ref", [{"target_duration": float("inf")}, {"chapters": [float("nan")]},
                                 {"must_cut": [{"start": 95, "end": 111}]},
                                 {"must_keep": [{"start": True, "end": 5}]},
                                 {"highlights": [{"start": 5, "end": 10}], "clip_length": 90}])
def test_invalid_markings_cannot_pass_as_unavailable_scores(ref):
    with pytest.raises(evaluate_edit.InputError):
        evaluate_edit.evaluate(ref, project([(2, 7)]))


def test_mixed_language_complete_evidence_and_zero_word_split_limit(tmp_path):
    value = project([(0, 9), (19, 20)])
    value["analysis"]["transcript"]["segments"] = [
        {"start": 8, "end": 10, "text": "לא, wait!", "words": [
            {"start": 8, "end": 8.25, "word": "לא"}, {"start": 8.25, "end": 10, "word": "wait!"}]},
        {"start": 18.98, "end": 19.5, "text": "שם.", "words": [
            {"start": 18.98, "end": 19.5, "word": "שם"}]},
    ]
    path = suite(tmp_path, {}, value, required_metrics=["mid_word_cuts"], thresholds={"mid_word_cuts": 0})
    report, ok = evaluate_edit.run_suite(path)
    row = report["results"][0]
    assert not ok and row["word_timings_complete"]
    assert row["mid_word_cuts"] == 1
    assert "mid_word_cuts=1 (limit 0.0)" in row["failures"]


def test_documented_suite_examples_can_be_parsed_and_scored(tmp_path):
    guide = (Path(__file__).resolve().parents[1] / "docs" / "EDIT_EVALUATION.md").read_text(encoding="utf-8")
    example, strict, mixed = [json.loads(block.split("```")[0]) for block in guide.split("```json")[1:]]
    value = project([(0, 42), (500, 950)])
    value["sources"]["A"]["duration"] = 1000
    for manifest in (strict, mixed):
        path = tmp_path / "suite.json"
        path.write_text(json.dumps(manifest))
        for case in manifest["cases"]:
            (tmp_path / case["reference"]).write_text(json.dumps(example))
            (tmp_path / case["project"]).write_text(json.dumps(value))
        report, ok = evaluate_edit.run_suite(path)
        assert not ok and report["summary"]["cases"] == 2
