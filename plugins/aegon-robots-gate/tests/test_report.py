"""The report: the order a decision is read in, and the evidence under each drop."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from aegon_robots.errors import ConfigError
from aegon_robots.log import read_eval_log
from aegon_robots_gate.adapter import RunLog
from aegon_robots_gate.comparability import compare_runs
from aegon_robots_gate.decide import (
    INCONCLUSIVE,
    NOT_COMPARABLE,
    NOT_WORSE,
    REGRESSED,
    Verdict,
)
from aegon_robots_gate.report import SCHEMA, Report, build_report, write_markdown
from conftest import flat, make_log


def _pair(tmp_path: Path, *, records: bool = True) -> tuple[RunLog, RunLog]:
    base = make_log(tmp_path / "base.json", flat(6, 1.0), records=records)
    cand = make_log(tmp_path / "cand.json", {**flat(5, 1.0), "scene-5": 0.0}, records=records)
    return RunLog.load(base), RunLog.load(cand)


def _report(tmp_path: Path, *, records: bool = True) -> Report:
    baseline, candidate = _pair(tmp_path, records=records)
    verdict = Verdict(
        REGRESSED,
        "delta -0.167, CI [-0.500, -0.000]",
        dropped=("scene-5",),
        coverage=1.0,
        delta=-0.167,
        ci=(-0.5, 0.0),
        scenes=6,
        diffs={"scene-5": -1.0},
    )
    return build_report(
        baseline=baseline,
        candidate=candidate,
        verdicts={"success": verdict},
        comparability=compare_runs(baseline, candidate),
    )


def test_the_markdown_leads_with_the_verdict(tmp_path: Path) -> None:
    text = _report(tmp_path).to_markdown()
    assert text.startswith("# Regression gate")
    assert "**Verdict: REGRESSED** — rubric `success`" in text


def test_every_rubric_gets_a_row_with_its_interval_and_coverage(tmp_path: Path) -> None:
    text = _report(tmp_path).to_markdown()
    assert "| `success` | REGRESSED | -0.167 | [-0.500, +0.000] | 6 | 100% |" in text


def test_a_verdict_without_an_interval_still_explains_itself(tmp_path: Path) -> None:
    baseline, candidate = _pair(tmp_path)
    verdict = Verdict(INCONCLUSIVE, "only 6 paired scenes, need 30", scenes=6, coverage=1.0)
    text = build_report(
        baseline=baseline,
        candidate=candidate,
        verdicts={"success": verdict},
        comparability=compare_runs(baseline, candidate),
    ).to_markdown()
    assert "## Why" in text
    assert "only 6 paired scenes, need 30" in text
    assert "| n/a | n/a |" in text


def test_comparability_findings_are_marked_by_severity(tmp_path: Path) -> None:
    text = _report(tmp_path).to_markdown()
    assert "## Comparability" in text
    assert "- info versions:" in text
    assert "- info unrecorded:" in text


def test_a_dropped_scene_carries_a_path_to_its_evidence(tmp_path: Path) -> None:
    text = _report(tmp_path).to_markdown()
    assert "## Dropped scenes" in text
    assert "| `scene-5` | success | -1.000 | 5 |" in text
    assert "records `rec-scene-5-0`" in text
    assert "folders `records/rec-scene-5-0`" in text


def test_a_dropped_scene_without_stored_records_says_so(tmp_path: Path) -> None:
    text = _report(tmp_path, records=False).to_markdown()
    assert "no record stored" in text


def test_a_scene_dropped_in_two_rubrics_is_listed_once(tmp_path: Path) -> None:
    baseline, candidate = _pair(tmp_path)
    text = build_report(
        baseline=baseline,
        candidate=candidate,
        verdicts={
            "success": Verdict(REGRESSED, "a", dropped=("scene-5",), diffs={"scene-5": -1.0}),
            "safe": Verdict(REGRESSED, "b", dropped=("scene-5",), diffs={"scene-5": -1.0}),
        },
        comparability=compare_runs(baseline, candidate),
    ).to_markdown()
    assert text.count("| `scene-5` |") == 1


def test_evidence_names_a_rerun_file_when_one_was_saved(tmp_path: Path) -> None:
    baseline, candidate = _pair(tmp_path)
    candidate.path.with_suffix(".rrd").write_bytes(b"RRD")
    text = build_report(
        baseline=baseline,
        candidate=candidate,
        verdicts={
            "success": Verdict(REGRESSED, "a", dropped=("scene-5",), diffs={"scene-5": -1.0})
        },
        comparability=compare_runs(baseline, candidate),
    ).to_markdown()
    assert "files `" in text and ".rrd" in text


def test_both_runs_versions_close_the_report(tmp_path: Path) -> None:
    text = _report(tmp_path).to_markdown()
    assert "## Runs" in text
    assert "| version | 1.0.0 | 1.0.0 |" in text
    assert "| git | deadbeef | deadbeef |" in text


def test_a_dropped_scene_with_fewer_trials_is_labelled_a_suspect(tmp_path: Path) -> None:
    baseline, candidate = _pair(tmp_path)
    samples = tuple(
        replace(sample, epochs=sample.epochs[:1]) if sample.scene_id == "scene-5" else sample
        for sample in candidate.log.samples
    )
    trimmed = RunLog(path=candidate.path, log=replace(candidate.log, samples=samples))
    report = build_report(
        baseline=baseline,
        candidate=trimmed,
        verdicts={
            "success": Verdict(REGRESSED, "dropped", dropped=("scene-5",), diffs={"scene-5": -1.0})
        },
        comparability=compare_runs(baseline, trimmed),
    )
    text = report.to_markdown()
    assert "suspect: 1 trials, run median 5" in text


def test_a_blocked_comparison_has_no_verdict_to_report(tmp_path: Path) -> None:
    base = make_log(tmp_path / "b.json", flat(3), task="reach")
    cand = make_log(tmp_path / "c.json", flat(3), task="pick")
    baseline, candidate = RunLog.load(base), RunLog.load(cand)
    report = build_report(
        baseline=baseline,
        candidate=candidate,
        verdicts={"success": Verdict(NOT_WORSE, "fine")},
        comparability=compare_runs(baseline, candidate),
    )
    assert report.verdict == NOT_COMPARABLE
    assert report.worst is None
    assert "the runs are not comparable" in report.to_markdown()


def test_a_blocked_report_still_prints_a_row(tmp_path: Path) -> None:
    base = make_log(tmp_path / "b.json", flat(3), task="reach")
    cand = make_log(tmp_path / "c.json", flat(3), task="pick")
    baseline, candidate = RunLog.load(base), RunLog.load(cand)
    report = build_report(
        baseline=baseline,
        candidate=candidate,
        verdicts={},
        comparability=compare_runs(baseline, candidate),
    )
    assert "| (none) | NOT_COMPARABLE |" in report.to_markdown()
    assert "- **block** task:" in report.to_markdown()


def test_nothing_decided_and_nothing_blocking_is_an_error(tmp_path: Path) -> None:
    baseline, candidate = _pair(tmp_path)
    with pytest.raises(ConfigError, match="no rubric was decided"):
        build_report(
            baseline=baseline,
            candidate=candidate,
            verdicts={},
            comparability=compare_runs(baseline, candidate),
        )


def test_warnings_are_printed_at_the_end(tmp_path: Path) -> None:
    baseline, candidate = _pair(tmp_path)
    report = build_report(
        baseline=baseline,
        candidate=candidate,
        verdicts={"success": Verdict(NOT_WORSE, "fine")},
        comparability=compare_runs(baseline, candidate),
        warnings=["gate.toml configures rubric 'safe', which neither log scored"],
    )
    assert "## Warnings" in report.to_markdown()
    assert "which neither log scored" in report.to_markdown()


def test_the_json_carries_the_same_content(tmp_path: Path) -> None:
    data = _report(tmp_path).to_dict()
    assert data["schema"] == SCHEMA
    assert data["verdict"] == REGRESSED
    assert data["worst_rubric"] == "success"
    assert data["rubrics"]["success"]["status"] == REGRESSED
    assert data["rubrics"]["success"]["ci"] == [-0.5, 0.0]
    assert data["baseline"]["run"]["task"] == "demo"
    assert data["comparability"][0]["level"] == "info"
    assert data["warnings"] == []


def test_a_report_can_be_written_to_a_new_folder(tmp_path: Path) -> None:
    report = _report(tmp_path)
    written = write_markdown(report, tmp_path / "out" / "report.md")
    assert written.read_text(encoding="utf-8").startswith("# Regression gate")


def test_a_comparison_with_no_findings_omits_the_section(tmp_path: Path) -> None:
    from aegon_robots_gate.comparability import Comparability

    baseline, candidate = _pair(tmp_path)
    report = build_report(
        baseline=baseline,
        candidate=candidate,
        verdicts={"success": Verdict(NOT_WORSE, "fine")},
        comparability=Comparability(),
    )
    assert "## Comparability" not in report.to_markdown()


def test_the_log_of_each_run_is_named(tmp_path: Path) -> None:
    baseline, candidate = _pair(tmp_path)
    assert str(baseline.path) in baseline.label or "demo" in baseline.label
    text = build_report(
        baseline=baseline,
        candidate=candidate,
        verdicts={"success": Verdict(NOT_WORSE, "fine")},
        comparability=compare_runs(baseline, candidate),
    ).to_markdown()
    assert f"`{candidate.path}`" in text


def test_reading_a_trimmed_log_keeps_the_report_honest(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json", flat(2))
    log = read_eval_log(str(path))
    assert len(log.samples) == 2
