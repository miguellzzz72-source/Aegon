"""Comparability: what stops the gate, what a reader must see, and what is only provenance."""

from __future__ import annotations

from pathlib import Path

from aegon_robots_gate.adapter import RunLog
from aegon_robots_gate.comparability import (
    BLOCK,
    INFO,
    WARNING,
    check_benchmark,
    check_embodiment,
    check_grader,
    check_policy,
    check_reducer,
    check_rubrics,
    check_scenes,
    check_spaces,
    check_task,
    check_time_budget,
    check_unrecorded,
    check_versions,
    compare_runs,
)
from conftest import flat, make_log


def _runs(tmp_path: Path, **candidate: object) -> tuple[RunLog, RunLog]:
    """A baseline and a candidate that differ only by ``candidate``'s overrides."""
    base = make_log(tmp_path / "base.json", flat(3))
    other = make_log(tmp_path / "cand.json", flat(3), **candidate)  # type: ignore[arg-type]
    return RunLog.load(base), RunLog.load(other)


def test_identical_runs_have_nothing_to_block(tmp_path: Path) -> None:
    baseline, candidate = _runs(tmp_path)
    result = compare_runs(baseline, candidate)
    assert not result.blocked
    assert result.blocking == ()
    assert [finding.level for finding in result.warnings] == [INFO, INFO, INFO]


def test_a_different_task_blocks(tmp_path: Path) -> None:
    finding = check_task(*_runs(tmp_path, task="other"))
    assert finding is not None and finding.level == BLOCK and finding.field == "task"


def test_a_different_benchmark_version_blocks(tmp_path: Path) -> None:
    baseline, candidate = _runs(tmp_path, benchmark={"name": "reach", "version": "2"})
    finding = check_benchmark(baseline, candidate)
    assert finding is not None and finding.level == BLOCK
    assert "benchmark differs" in finding.message


def test_the_same_benchmark_version_is_comparable(tmp_path: Path) -> None:
    base = make_log(tmp_path / "b.json", flat(3), benchmark={"name": "reach", "version": "2"})
    cand = make_log(tmp_path / "c.json", flat(3), benchmark={"name": "reach", "version": "2"})
    assert check_benchmark(RunLog.load(base), RunLog.load(cand)) is None


def test_a_missing_scene_blocks_and_names_it(tmp_path: Path) -> None:
    base = make_log(tmp_path / "b.json", {"a": 1.0, "b": 1.0})
    cand = make_log(tmp_path / "c.json", {"a": 1.0, "c": 1.0})
    finding = check_scenes(RunLog.load(base), RunLog.load(cand))
    assert finding is not None and finding.level == BLOCK
    assert "missing b" in finding.message
    assert "added c" in finding.message


def test_a_missing_scene_with_nothing_added_says_none(tmp_path: Path) -> None:
    base = make_log(tmp_path / "b.json", {"a": 1.0, "b": 1.0})
    cand = make_log(tmp_path / "c.json", {"a": 1.0})
    finding = check_scenes(RunLog.load(base), RunLog.load(cand))
    assert finding is not None
    assert "(none)" in finding.message


def test_a_different_rubric_set_blocks(tmp_path: Path) -> None:
    base = make_log(tmp_path / "b.json", flat(3), rubric="success")
    cand = make_log(tmp_path / "c.json", flat(3), rubric="accuracy")
    finding = check_rubrics(RunLog.load(base), RunLog.load(cand))
    assert finding is not None and "missing success" in finding.message


def test_the_same_rubric_judged_differently_blocks(tmp_path: Path) -> None:
    base = make_log(tmp_path / "b.json", flat(3), kind="capability")
    cand = make_log(tmp_path / "c.json", flat(3), kind="safety")
    finding = check_rubrics(RunLog.load(base), RunLog.load(cand))
    assert finding is not None and "kinds differ" in finding.message


def test_a_different_reducer_blocks(tmp_path: Path) -> None:
    finding = check_reducer(*_runs(tmp_path, reducer="max"))
    assert finding is not None and finding.level == BLOCK


def test_a_different_embodiment_blocks_and_can_be_accepted_with_a_reason(tmp_path: Path) -> None:
    baseline, candidate = _runs(tmp_path, embodiment="yam-b")
    finding = check_embodiment(baseline, candidate)
    assert finding is not None and finding.overridable
    accepted = compare_runs(baseline, candidate, overrides={"embodiment": "re-rigged"})
    assert not accepted.blocked
    message = accepted.warnings[0].message
    assert "accepted: re-rigged" in message


def test_an_override_of_a_non_overridable_field_is_ignored(tmp_path: Path) -> None:
    baseline, candidate = _runs(tmp_path, task="other")
    result = compare_runs(baseline, candidate, overrides={"task": "trust me"})
    assert result.blocked


def test_recorded_spaces_are_compared(tmp_path: Path) -> None:
    baseline, candidate = _runs(
        tmp_path, embodiment_info={"control_hz": 10.0, "action_space": {"shape": [7]}}
    )
    finding = check_spaces(baseline, candidate)
    assert finding is not None and finding.field == "action_space"
    assert finding.overridable


def test_identical_recorded_spaces_pass(tmp_path: Path) -> None:
    base = make_log(tmp_path / "b.json", flat(3), embodiment_info={"action_space": {"shape": [7]}})
    cand = make_log(tmp_path / "c.json", flat(3), embodiment_info={"action_space": {"shape": [7]}})
    assert check_spaces(RunLog.load(base), RunLog.load(cand)) is None


def test_spaces_the_logs_do_not_record_are_not_invented(tmp_path: Path) -> None:
    assert check_spaces(*_runs(tmp_path)) is None


def test_a_longer_horizon_is_a_warning(tmp_path: Path) -> None:
    finding = check_time_budget(*_runs(tmp_path, max_steps=160))
    assert finding is not None and finding.level == WARNING
    assert "max_steps" in finding.message


def test_a_longer_time_budget_is_a_warning(tmp_path: Path) -> None:
    base = make_log(tmp_path / "b.json", flat(3))
    cand = make_log(tmp_path / "c.json", flat(3))
    from dataclasses import replace

    from aegon_robots.log import read_eval_log

    left = RunLog.load(base)
    right_log = read_eval_log(str(cand))
    right = RunLog(
        path=cand, log=replace(right_log, eval=replace(right_log.eval, max_seconds=90.0))
    )
    finding = check_time_budget(left, right)
    assert finding is not None and "max_seconds" in finding.message


def test_a_different_grader_is_a_warning(tmp_path: Path) -> None:
    finding = check_grader(*_runs(tmp_path, grader="vlm"))
    assert finding is not None and finding.level == WARNING


def test_a_different_grader_config_is_a_warning(tmp_path: Path) -> None:
    finding = check_grader(*_runs(tmp_path, grader_config={"model": "judge-2"}))
    assert finding is not None and "grader_config" in finding.message


def test_versions_and_policy_are_always_reported(tmp_path: Path) -> None:
    baseline, candidate = _runs(tmp_path, checkpoint="hf://org/pi0@v2", version="1.1.0")
    versions = check_versions(baseline, candidate)
    policy = check_policy(baseline, candidate)
    assert versions.level == INFO and "1.0.0" in versions.message and "1.1.0" in versions.message
    assert policy.level == INFO and "hf://org/pi0@v2" in policy.message


def test_a_run_without_a_checkpoint_says_so(tmp_path: Path) -> None:
    baseline, candidate = _runs(tmp_path)
    assert "no checkpoint" in check_policy(baseline, candidate).message


def test_what_the_schema_cannot_compare_is_stated(tmp_path: Path) -> None:
    finding = check_unrecorded(*_runs(tmp_path))
    assert finding.level == INFO
    assert "guards" in finding.message
