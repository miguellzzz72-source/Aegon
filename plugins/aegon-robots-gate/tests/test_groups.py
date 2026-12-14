"""Failure grouping: what kind of failure appeared, without asking a model."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from aegon_robots.analyzer import AnnotatedLog
from aegon_robots.errors import ConfigError
from aegon_robots.log import EvalLog, read_eval_log
from aegon_robots_gate.analyzer import FailureGroupsAnalyzer, failures_analyzer
from aegon_robots_gate.groups import (
    NO_GUARD,
    UNKNOWN,
    Failure,
    FailureReport,
    compare,
    failures,
    group,
    guard_labels,
    render_table,
)
from conftest import flat, make_log


def _log(tmp_path: Path, name: str, scores: dict[str, float], **kwargs: Any) -> EvalLog:
    return read_eval_log(str(make_log(tmp_path / name, scores, **kwargs)))


# -- reading a trial's guards -------------------------------------------------


def test_a_trial_no_guard_touched_has_no_labels() -> None:
    assert guard_labels(()) == ()
    assert guard_labels(({"kind": "step", "t": 0, "data": {}},)) == ()


def test_an_approval_that_changed_nothing_names_no_guard() -> None:
    events = ({"kind": "approval", "t": 0, "data": {"modified": False}},)
    assert guard_labels(events) == ()


def test_a_rewritten_action_names_the_guards_in_first_seen_order() -> None:
    events = (
        {"kind": "approval", "t": 0, "data": {"modified": True, "guards": [{"guard": "clamp"}]}},
        {"kind": "approval", "t": 3, "data": {"modified": True, "guards": [{"guard": "clamp"}]}},
        {
            "kind": "approval",
            "t": 4,
            "data": {"modified": True, "guards": [{"guard": "delta-limit"}]},
        },
    )
    assert guard_labels(events) == ("clamp", "delta-limit")


def test_an_event_with_no_data_payload_is_skipped() -> None:
    assert guard_labels(({"kind": "approval", "t": 0},)) == ()
    assert guard_labels(({"kind": "approval", "t": 0, "data": "junk"},)) == ()


def test_a_guard_entry_with_no_name_is_skipped() -> None:
    events = (
        {"kind": "approval", "t": 0, "data": {"modified": True, "guards": ["not-a-table", {}]}},
    )
    assert guard_labels(events) == ()


def test_a_failure_labels_itself_with_the_guards_or_none() -> None:
    plain = Failure(scene_id="s", trial=0, rubric="success", termination="timeout")
    guarded = Failure(
        scene_id="s", trial=0, rubric="success", termination="timeout", guards=("clamp",)
    )
    assert plain.guard == NO_GUARD
    assert guarded.guard == "clamp"
    assert plain.key == ("success", "timeout", NO_GUARD)


# -- finding failures ---------------------------------------------------------


def test_a_run_where_everything_succeeded_has_no_failures(tmp_path: Path) -> None:
    assert failures(_log(tmp_path, "a.json", flat(3, 1.0)), rubric="success") == ()


def test_a_scene_that_missed_the_best_score_fails_every_trial(tmp_path: Path) -> None:
    log = _log(tmp_path, "a.json", {"s0": 1.0, "s1": 0.0})
    found = failures(log, rubric="success")
    assert len(found) == 5
    assert {failure.scene_id for failure in found} == {"s1"}
    assert [failure.trial for failure in found] == [0, 1, 2, 3, 4]


def test_an_abstention_is_not_a_failure(tmp_path: Path) -> None:
    """The run has no verdict for that trial, so calling it a failure invents one."""
    log = _log(
        tmp_path,
        "a.json",
        {"s0": 1.0},
        per_trial={"s0": {"values": [1.0, None, 1.0]}},
    )
    assert failures(log, rubric="success") == ()


def test_a_lower_is_better_rubric_fails_above_its_threshold(tmp_path: Path) -> None:
    log = _log(tmp_path, "a.json", {"s0": 10.0, "s1": 20.0})
    found = failures(log, rubric="success", threshold=15.0, higher_is_better=False)
    assert {failure.scene_id for failure in found} == {"s1"}


def test_a_rubric_nobody_scored_has_no_failures(tmp_path: Path) -> None:
    assert failures(_log(tmp_path, "a.json", flat(2)), rubric="absent") == ()


def test_a_trial_with_no_recorded_reason_reads_as_unknown(tmp_path: Path) -> None:
    log = _log(tmp_path, "a.json", {"s0": 0.0})
    found = failures(log, rubric="success")
    assert found[0].termination == "success"
    truncated = Failure(scene_id="s", trial=0, rubric="success", termination=UNKNOWN)
    assert truncated.termination == UNKNOWN


# -- grouping -----------------------------------------------------------------


def test_failures_group_by_termination_and_guard(tmp_path: Path) -> None:
    log = _log(
        tmp_path,
        "a.json",
        {"s0": 0.0, "s1": 0.0},
        per_trial={
            "s0": {"values": [0.0, 0.0], "terminations": ["timeout", "timeout"]},
            "s1": {
                "values": [0.0, 0.0],
                "terminations": ["give_up", "give_up"],
                "guards": {0: ["clamp"], 1: ["clamp"]},
            },
        },
    )
    buckets = group(log, rubric="success")
    labels = sorted(member.label() for member in buckets.values())
    assert labels == ["give_up | clamp", "timeout | none"]
    by_label = {member.label(): member for member in buckets.values()}
    assert by_label["timeout | none"].trials == 2
    assert by_label["timeout | none"].scenes == ("s0",)
    assert by_label["timeout | none"].key == ("success", "timeout", "none")


def test_comparing_groups_puts_the_worst_growth_first(tmp_path: Path) -> None:
    baseline = _log(
        tmp_path,
        "base.json",
        {"s0": 1.0, "s1": 1.0},
        per_trial={
            "s0": {"values": [1.0, 0.0], "terminations": ["success", "timeout"]},
            "s1": {"values": [1.0, 1.0]},
        },
    )
    candidate = _log(
        tmp_path,
        "cand.json",
        {"s0": 0.0, "s1": 0.0},
        per_trial={
            "s0": {"values": [0.0, 0.0], "terminations": ["timeout", "timeout"]},
            "s1": {"values": [0.0, 0.0], "terminations": ["error", "error"]},
        },
    )
    deltas = compare(baseline, candidate, rubric="success")
    assert deltas[0].group.label() == "error | none"
    assert deltas[0].status == "new"
    assert deltas[0].delta == 2
    assert deltas[0].baseline == 0
    assert deltas[0].candidate == 2


def test_a_group_that_vanished_still_appears(tmp_path: Path) -> None:
    """A fix has to be as visible as a regression, or nobody can see it worked."""
    baseline = _log(
        tmp_path,
        "base.json",
        {"s0": 0.0},
        per_trial={"s0": {"values": [0.0], "terminations": ["error"]}},
    )
    candidate = _log(tmp_path, "cand.json", {"s0": 1.0})
    deltas = compare(baseline, candidate, rubric="success")
    assert [delta.status for delta in deltas] == ["gone"]
    assert deltas[0].delta == -1


def test_a_group_that_stayed_the_same_is_reported_as_such(tmp_path: Path) -> None:
    log = _log(
        tmp_path,
        "a.json",
        {"s0": 0.0},
        per_trial={"s0": {"values": [0.0], "terminations": ["timeout"]}},
    )
    deltas = compare(log, log, rubric="success")
    assert deltas[0].status == "same"
    assert deltas[0].delta == 0


def test_a_group_that_shrank_says_so(tmp_path: Path) -> None:
    baseline = _log(
        tmp_path,
        "base.json",
        {"s0": 0.0},
        per_trial={"s0": {"values": [0.0, 0.0, 0.0], "terminations": ["timeout"] * 3}},
    )
    candidate = _log(
        tmp_path,
        "cand.json",
        {"s0": 0.0},
        per_trial={"s0": {"values": [0.0], "terminations": ["timeout"]}},
    )
    deltas = compare(baseline, candidate, rubric="success")
    assert deltas[0].status == "shrank"
    assert deltas[0].delta == -2


def test_the_table_names_every_group(tmp_path: Path) -> None:
    log = _log(
        tmp_path,
        "a.json",
        {"s0": 0.0},
        per_trial={"s0": {"values": [0.0], "terminations": ["timeout"]}},
    )
    table = render_table(compare(log, log, rubric="success"))
    assert table.startswith("| Change | Group |")
    assert "`timeout | none`" in table


def test_the_table_caps_a_long_scene_list(tmp_path: Path) -> None:
    scores = {f"s{index}": 0.0 for index in range(8)}
    log = _log(tmp_path, "a.json", scores)
    table = render_table(compare(log, log, rubric="success"))
    assert "+3 more" in table


def test_an_empty_grouping_says_so() -> None:
    assert render_table(()) == "no failures in either run\n"


def test_the_report_serializes_its_groups(tmp_path: Path) -> None:
    log = _log(tmp_path, "a.json", {"s0": 0.0})
    report = FailureReport(rubric="success", deltas=compare(log, log, rubric="success"))
    data = report.to_dict()
    assert data["rubric"] == "success"
    assert data["groups"][0]["status"] == "same"
    assert data["groups"][0]["scenes"] == ["s0"]


# -- the analyzer -------------------------------------------------------------


def test_the_analyzer_reports_every_shared_rubric(tmp_path: Path) -> None:
    baseline = make_log(tmp_path / "base.json", flat(3, 1.0))
    candidate = make_log(tmp_path / "cand.json", {"s0": 1.0, "s1": 0.0, "s2": 0.0})
    analysis = FailureGroupsAnalyzer().analyze(
        [AnnotatedLog.load(baseline), AnnotatedLog.load(candidate)]
    )
    assert analysis.name == "failures"
    assert "## success" in analysis.text
    assert analysis.data["groups"]["success"][0]["status"] == "new"


def test_the_analyzer_needs_exactly_two_logs(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="exactly 2 logs"):
        FailureGroupsAnalyzer().analyze([AnnotatedLog.load(make_log(tmp_path / "a.json"))])


def test_the_analyzer_needs_a_shared_rubric(tmp_path: Path) -> None:
    baseline = make_log(tmp_path / "base.json", flat(3), rubric="success")
    candidate = make_log(tmp_path / "cand.json", flat(3), rubric="accuracy")
    with pytest.raises(ConfigError, match="share no rubric"):
        FailureGroupsAnalyzer().analyze([AnnotatedLog.load(baseline), AnnotatedLog.load(candidate)])


def test_the_entry_point_factory_returns_the_analyzer() -> None:
    assert isinstance(failures_analyzer(), FailureGroupsAnalyzer)
    assert failures_analyzer().name == "failures"


def test_a_group_that_grew_from_a_nonzero_baseline_says_grew(tmp_path: Path) -> None:
    baseline = _log(
        tmp_path,
        "base.json",
        {"s0": 0.0},
        per_trial={"s0": {"values": [0.0], "terminations": ["timeout"]}},
    )
    candidate = _log(
        tmp_path,
        "cand.json",
        {"s0": 0.0},
        per_trial={"s0": {"values": [0.0, 0.0, 0.0], "terminations": ["timeout"] * 3}},
    )
    deltas = compare(baseline, candidate, rubric="success")
    assert deltas[0].status == "grew"
    assert deltas[0].delta == 2
