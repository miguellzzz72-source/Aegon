"""Paired comparison: scene pairing, the bootstrap interval, and the planning floor.

The load-bearing test here is ``test_a_failed_reduction_never_becomes_a_score``:
a run whose reducer could not reduce has no score for that rubric, and a
comparison must say so rather than fall back to the mean of the raw trials.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from aegon_robots import Scene, Score, Scorer, Target, Task, eval
from aegon_robots.cli import main
from aegon_robots.errors import ConfigError
from aegon_robots.evidence import (
    Comparison,
    PairedDiffs,
    bootstrap_interval,
    compare_logs,
    paired_diffs,
    rubric_names,
    scenes_needed,
    scenes_to_reach,
    scores_by_scene,
    sign_test,
)
from aegon_robots.log import EvalLog, EvalResults, EvalSpec, EvalStats, SceneResult, read_eval_log
from aegon_robots.rollout import Record
from aegon_robots.scorer import success_at_end
from aegon_robots.task import Epochs


def _log(
    *,
    rubric: str = "success",
    scores: dict[str, float | None] | None = None,
    rubrics: list[dict[str, Any]] | None = None,
    task: str = "demo",
) -> EvalLog:
    """A minimal log whose scenes carry ``scores`` as their reduced values."""
    resolved = {"scene-0": 1.0} if scores is None else scores
    samples = tuple(
        SceneResult(
            scene_id=scene,
            status="success",
            reduced={} if value is None else {rubric: value},
            epochs=({rubric: value},),
        )
        for scene, value in resolved.items()
    )
    return EvalLog(
        version=3,
        status="success",
        eval=EvalSpec(
            task=task,
            policy="scripted",
            embodiment="cubepick",
            created="2026-12-13T00:00:00+00:00",
            aegon_robots_version="1.0.0",
            git_commit="deadbeef",
            reducer="mean",
            rubrics=[{"name": rubric}] if rubrics is None else rubrics,
        ),
        results=EvalResults(total_scenes=len(samples), total_trials=len(samples)),
        stats=EvalStats(
            started_at="2026-12-13T00:00:00+00:00",
            completed_at="2026-12-13T00:01:00+00:00",
            duration_s=60.0,
            total_steps=0,
        ),
        samples=samples,
    )


# -- what a scene scored ------------------------------------------------------


def test_rubric_names_come_from_the_spec_in_declared_order() -> None:
    log = _log(rubrics=[{"name": "safe"}, {"name": "success"}])
    assert rubric_names(log) == ("safe", "success")


def test_rubric_names_skip_entries_a_log_cannot_describe() -> None:
    log = _log(rubrics=[{"name": "success"}, {}, cast(dict[str, Any], 5)])
    assert rubric_names(log) == ("success",)


def test_rubric_names_fall_back_to_result_keys_for_schema_one_logs() -> None:
    log = _log(rubrics=[])
    assert rubric_names(log) == ("success",)


def test_rubric_names_of_a_log_with_no_trials_is_empty() -> None:
    assert rubric_names(_log(rubrics=[], scores={})) == ()


def test_a_missing_reduction_reads_as_unscored() -> None:
    log = _log(scores={"scene-0": 1.0, "scene-1": None})
    assert scores_by_scene(log, "success") == {"scene-0": 1.0, "scene-1": None}


def test_a_rubric_the_scene_never_reported_reads_as_unscored() -> None:
    assert scores_by_scene(_log(rubric="success"), "safe") == {"scene-0": None}


def test_a_non_finite_reduction_reads_as_unscored() -> None:
    log = _log(scores={"scene-0": math.nan, "scene-1": math.inf})
    assert scores_by_scene(log, "success") == {"scene-0": None, "scene-1": None}


# -- pairing ------------------------------------------------------------------


def test_paired_diffs_orients_candidate_minus_baseline() -> None:
    paired = paired_diffs({"a": 1.0, "b": 1.0}, {"a": 0.5, "b": 1.0})
    assert paired.scenes == ("a", "b")
    assert paired.diffs == (-0.5, 0.0)
    assert paired.dropped == ("a",)
    assert paired.paired == 2
    assert paired.coverage == 1.0
    assert paired.delta == -0.25
    assert paired.comparable


def test_paired_diffs_flips_the_sign_for_a_lower_is_better_metric() -> None:
    paired = paired_diffs({"a": 4.0}, {"a": 2.0}, higher_is_better=False)
    assert paired.diffs == (2.0,)
    assert paired.dropped == ()


def test_an_unscored_scene_shrinks_coverage_instead_of_becoming_zero() -> None:
    paired = paired_diffs({"a": 1.0, "b": 1.0}, {"a": 0.0, "b": None})
    assert paired.scenes == ("a",)
    assert paired.unscored == ("b",)
    assert paired.coverage == 0.5


def test_scenes_one_run_did_not_run_are_not_comparable() -> None:
    paired = paired_diffs({"a": 1.0, "b": 1.0}, {"a": 1.0, "c": 1.0})
    assert paired.scenes == ("a",)
    assert paired.only_baseline == ("b",)
    assert paired.only_candidate == ("c",)
    assert paired.coverage == pytest.approx(1 / 3)
    assert not paired.comparable


def test_an_empty_pairing_has_zero_delta_and_coverage() -> None:
    paired = PairedDiffs(scenes=(), diffs=(), dropped=())
    assert paired.delta == 0.0
    assert paired.coverage == 0.0
    assert paired.total == 0
    assert paired.comparable


# -- the interval and the test ------------------------------------------------


def test_bootstrap_interval_brackets_the_mean_and_is_reproducible() -> None:
    diffs = [-0.2, -0.1, 0.0, 0.1, 0.2, -0.05, 0.05, -0.15]
    lo, hi = bootstrap_interval(diffs, n_resamples=2000, seed=7)
    assert lo <= sum(diffs) / len(diffs) <= hi
    assert (lo, hi) == bootstrap_interval(diffs, n_resamples=2000, seed=7)


def test_bootstrap_interval_widens_as_the_error_rate_falls() -> None:
    diffs = [-0.2, -0.1, 0.0, 0.1, 0.2, -0.05, 0.05, -0.15]
    wide = bootstrap_interval(diffs, alpha=0.01, n_resamples=2000)
    narrow = bootstrap_interval(diffs, alpha=0.20, n_resamples=2000)
    assert wide[0] <= narrow[0] and narrow[1] <= wide[1]


def test_bootstrap_interval_rejects_an_empty_pairing() -> None:
    with pytest.raises(ConfigError, match="no paired scenes"):
        bootstrap_interval([])


def test_bootstrap_interval_rejects_no_resamples() -> None:
    with pytest.raises(ConfigError, match="n_resamples"):
        bootstrap_interval([0.1], n_resamples=0)


def test_bootstrap_interval_rejects_an_impossible_alpha() -> None:
    with pytest.raises(ConfigError, match="alpha"):
        bootstrap_interval([0.1], alpha=0.0)


def test_sign_test_of_identical_runs_is_one() -> None:
    assert sign_test([0.0, 0.0, 0.0]) == 1.0


def test_sign_test_of_a_unanimous_drop_is_the_smallest_p_it_can_reach() -> None:
    assert sign_test([-0.1] * 6) == pytest.approx(2 / 64)


def test_sign_test_is_capped_at_one_when_the_split_is_even() -> None:
    assert sign_test([0.5]) == 1.0


def test_sign_test_counts_only_the_side_with_fewer_members() -> None:
    # Five of six scenes worse: the same evidence as one of six better, and no
    # more convincing than a coin.
    assert sign_test([-0.1] * 5 + [0.1]) == pytest.approx(14 / 64)


# -- planning -----------------------------------------------------------------


@pytest.mark.parametrize(("alpha", "scenes"), [(0.05, 6), (0.10, 5), (0.20, 4), (0.01, 8)])
def test_scenes_to_reach_is_the_floor_an_exact_test_can_reach(alpha: float, scenes: int) -> None:
    assert scenes_to_reach(alpha) == scenes


def test_scenes_to_reach_rejects_an_impossible_alpha() -> None:
    with pytest.raises(ConfigError, match="alpha"):
        scenes_to_reach(1.5)


@pytest.mark.parametrize(
    ("sigma", "margin", "scenes"),
    [
        (0.3, 0.10, 71),
        (0.3, 0.15, 32),
        (0.3, 0.20, 18),
        (0.4, 0.10, 126),
        (0.4, 0.15, 56),
        (0.4, 0.20, 32),
        (0.5, 0.10, 197),
        (0.5, 0.15, 88),
        (0.5, 0.20, 50),
    ],
)
def test_scenes_needed_matches_the_normal_approximation(
    sigma: float, margin: float, scenes: int
) -> None:
    assert scenes_needed(sigma, margin) == scenes


def test_scenes_needed_never_plans_below_the_exact_test_floor() -> None:
    # A tiny sigma would ask for one scene; a one-scene experiment cannot reach
    # alpha whatever the drop, so the floor wins.
    assert scenes_needed(0.01, 1.0) == scenes_to_reach(0.05)
    assert scenes_needed(0.01, 1.0, alpha=0.01) == scenes_to_reach(0.01)


def test_scenes_needed_rejects_a_meaningless_sigma() -> None:
    with pytest.raises(ConfigError, match="sigma"):
        scenes_needed(-0.1, 0.1)
    with pytest.raises(ConfigError, match="sigma"):
        scenes_needed(math.nan, 0.1)


def test_a_deterministic_pilot_plans_at_the_exact_test_floor() -> None:
    """Zero measured noise is a real answer: no averaging is needed to see a drop."""
    assert scenes_needed(0.0, 0.1) == scenes_to_reach(0.05)


def test_scenes_needed_rejects_a_meaningless_margin() -> None:
    with pytest.raises(ConfigError, match="margin"):
        scenes_needed(0.3, 0.0)
    with pytest.raises(ConfigError, match="margin"):
        scenes_needed(0.3, math.inf)


def test_scenes_needed_rejects_an_impossible_alpha() -> None:
    with pytest.raises(ConfigError, match="alpha"):
        scenes_needed(0.3, 0.1, alpha=0.0)


def test_scenes_needed_rejects_an_impossible_power() -> None:
    with pytest.raises(ConfigError, match="power"):
        scenes_needed(0.3, 0.1, power=1.0)


# -- comparing two logs -------------------------------------------------------


def test_compare_logs_reports_the_interval_and_the_identity_of_both_runs() -> None:
    baseline = _log(scores={f"s{i}": 1.0 for i in range(6)})
    candidate = _log(scores={f"s{i}": 0.5 for i in range(6)}, task="demo")
    comparison = compare_logs(baseline, candidate, rubric="success", n_resamples=500)
    assert isinstance(comparison, Comparison)
    assert comparison.delta == pytest.approx(-0.5)
    assert comparison.ci_hi < 0
    assert comparison.p_value == pytest.approx(2 / 64)
    assert not comparison.below_floor
    data = comparison.to_dict()
    assert data["ci"] == [comparison.ci_lo, comparison.ci_hi]
    assert data["scenes"] == 6
    assert data["coverage"] == 1.0
    assert data["baseline"]["git_commit"] == "deadbeef"
    assert data["candidate"]["task"] == "demo"
    assert data["dropped"] == [f"s{i}" for i in range(6)]


def test_a_comparison_below_the_floor_says_so() -> None:
    baseline = _log(scores={"s0": 1.0, "s1": 1.0})
    candidate = _log(scores={"s0": 0.0, "s1": 0.0})
    comparison = compare_logs(baseline, candidate, rubric="success", n_resamples=200)
    assert comparison.below_floor


def test_compare_logs_rejects_a_rubric_neither_run_scored() -> None:
    with pytest.raises(ConfigError, match="scored rubrics: success"):
        compare_logs(_log(), _log(), rubric="safe")


def test_compare_logs_rejects_a_pair_with_no_rubrics_at_all() -> None:
    with pytest.raises(ConfigError, match=r"scored rubrics: \(none\)"):
        compare_logs(_log(rubrics=[], scores={}), _log(rubrics=[], scores={}), rubric="safe")


def test_compare_logs_rejects_a_pair_with_nothing_paired() -> None:
    with pytest.raises(ConfigError, match="no scene scored by both runs"):
        compare_logs(
            _log(scores={"a": 1.0}),
            _log(scores={"b": 1.0}),
            rubric="success",
        )


# -- Fix A: a failed reduction is not a score ---------------------------------


@dataclass(frozen=True)
class _AbstainsOnFirstEpoch:
    """Scores like ``success_at_end``, but abstains on each scene's first trial."""

    name: str = "success_at_end"

    def __call__(self, record: Record, target: Target | None) -> Score:
        if record.epoch == 0:
            return Score(value=None)
        return success_at_end()(record, target)


def _cube_pick_task(*, epochs: int, reducer: str, scorer: Scorer) -> Task:
    return Task(
        name="cubepick-reduction",
        scenes=[
            Scene(id=f"scene-{i}", instruction="reach the cube", init_seed=i) for i in range(2)
        ],
        scorer=scorer,
        max_steps=20,
        epochs=Epochs(count=epochs, reducer=reducer),
    )


def test_a_failed_reduction_never_becomes_a_score(tmp_path: Path) -> None:
    """Fix A: pass@20 over 19 votes cannot reduce, so the scene stays unscored.

    Each scene's first trial abstains, so the reducer is asked to reduce 19
    scores and fails. The run still writes a log (a reducer failure degrades, it
    does not crash), and reading that log back must not invent a score for the
    scene out of the 19 raw trial scores it does hold. Two such runs therefore
    have nothing to compare, and no verdict can be claimed.
    """
    task = _cube_pick_task(epochs=20, reducer="pass_at_20", scorer=_AbstainsOnFirstEpoch())
    for name in ("baseline", "candidate"):
        eval(
            task,
            "scripted",
            "cubepick",
            log_dir=str(tmp_path / name),
            seed=0,
            store_records=False,
        )
    baseline_path = sorted((tmp_path / "baseline").glob("*.json"))[0]
    candidate_path = sorted((tmp_path / "candidate").glob("*.json"))[0]
    baseline = read_eval_log(str(baseline_path))
    candidate = read_eval_log(str(candidate_path))

    assert all(sample.reduced == {} for sample in baseline.samples)
    assert all(sample.status == "error" for sample in baseline.samples)
    assert scores_by_scene(baseline, "success_at_end") == {"scene-0": None, "scene-1": None}
    # The raw trials exist and would average to a number. Using it would declare
    # a winner for a metric neither run computed.
    assert all(
        epoch.get("success_at_end") is not None
        for sample in baseline.samples
        for epoch in sample.epochs[1:]
    )
    with pytest.raises(ConfigError, match="no scene scored by both runs"):
        compare_logs(baseline, candidate, rubric="success_at_end")


# -- the command --------------------------------------------------------------


def _saved(tmp_path: Path, name: str, scores: dict[str, float | None]) -> str:
    """Write a log built from ``scores`` and return its path as a string."""
    path = tmp_path / name
    path.write_text(json.dumps(_log(scores=scores).to_dict()), encoding="utf-8")
    return str(path)


def test_compare_prints_each_rubric_and_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = _saved(tmp_path, "a.json", {f"s{i}": 1.0 for i in range(6)})
    candidate = _saved(tmp_path, "b.json", {f"s{i}": 0.0 for i in range(6)})
    assert main(["compare", baseline, candidate]) == 0
    out = capsys.readouterr().out
    assert "success: delta -1.000" in out
    assert "dropped: s0, s1, s2, s3, s4, s5" in out


def test_compare_names_the_rubric_flag_and_its_orientation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = _saved(tmp_path, "a.json", {"s0": 10.0})
    candidate = _saved(tmp_path, "b.json", {"s0": 12.0})
    assert main(["compare", baseline, candidate, "--rubric", "success"]) == 0
    assert "delta +2.000" in capsys.readouterr().out
    assert main(["compare", baseline, candidate, "--lower-is-better"]) == 0
    assert "delta -2.000" in capsys.readouterr().out


def test_compare_json_is_a_list_of_comparisons(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = _saved(tmp_path, "a.json", {"s0": 1.0})
    candidate = _saved(tmp_path, "b.json", {"s0": 1.0})
    assert main(["compare", baseline, candidate, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["rubric"] == "success"
    assert data[0]["ci"] == [0.0, 0.0]


def test_compare_reports_an_unscored_scene(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = _saved(tmp_path, "a.json", {"s0": 1.0, "s1": 1.0})
    candidate = _saved(tmp_path, "b.json", {"s0": 1.0, "s1": None})
    assert main(["compare", baseline, candidate]) == 0
    assert "unscored in one run: s1" in capsys.readouterr().out


def test_compare_warns_below_the_exact_test_floor(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    baseline = _saved(tmp_path, "a.json", {"s0": 1.0, "s1": 1.0})
    candidate = _saved(tmp_path, "b.json", {"s0": 1.0, "s1": 1.0})
    assert main(["compare", baseline, candidate]) == 0
    assert "below the 6 an exact" in capsys.readouterr().out


def test_compare_names_an_unknown_rubric_and_stops(tmp_path: Path) -> None:
    baseline = _saved(tmp_path, "a.json", {"s0": 1.0})
    with pytest.raises(SystemExit, match="scored rubrics: success"):
        main(["compare", baseline, baseline, "--rubric", "nope"])


def test_compare_without_a_shared_rubric_stops(tmp_path: Path) -> None:
    baseline = _saved(tmp_path, "a.json", {"s0": 1.0})
    other = tmp_path / "b.json"
    other.write_text(json.dumps(_log(rubric="accuracy", scores={"s0": 1.0}).to_dict()), "utf-8")
    with pytest.raises(SystemExit, match="share no scored rubric"):
        main(["compare", baseline, str(other)])
