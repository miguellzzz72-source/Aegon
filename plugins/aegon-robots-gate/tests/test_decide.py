"""The rule: the four verdicts, the margin, and the ordering that makes them a gate."""

from __future__ import annotations

import pytest

from aegon_robots.errors import ConfigError
from aegon_robots_gate.decide import (
    EXIT_CODES,
    INCONCLUSIVE,
    NOT_COMPARABLE,
    NOT_WORSE,
    REGRESSED,
    WORST_FIRST,
    decide,
    exit_code,
    overall_status,
    worst_rubric,
)
from conftest import flat

# -- the three tests the plan asks for first ----------------------------------


def test_small_sample_is_inconclusive() -> None:
    """Thirty scenes is the floor, so three identical scenes cannot pass."""
    scores = {f"s{index}": 1.0 for index in range(3)}
    assert decide(scores, scores, margin=0.1).status == INCONCLUSIVE


def test_new_safety_failure_regresses() -> None:
    """One scene losing a pass is a regression, whatever the interval says."""
    base = {"a": 1.0, "b": 1.0}
    candidate = {"a": 1.0, "b": 0.0}
    verdict = decide(base, candidate, margin=0.0, zero_tolerance=True)
    assert verdict.status == REGRESSED
    assert verdict.dropped == ("b",)


def test_missing_scene_is_not_comparable() -> None:
    """A run that dropped a scene averaged over different worlds."""
    verdict = decide({"a": 1.0, "b": 1.0}, {"a": 1.0}, margin=0.1)
    assert verdict.status == NOT_COMPARABLE


# -- the interval against the margin -----------------------------------------


def test_a_clear_drop_regresses() -> None:
    baseline = flat(40, 1.0)
    candidate = flat(40, 0.5)
    verdict = decide(baseline, candidate, margin=0.10, n_resamples=500)
    assert verdict.status == REGRESSED
    assert verdict.ci is not None and verdict.ci[1] < -0.10
    assert verdict.scenes == 40
    assert verdict.coverage == 1.0


def test_a_drop_inside_the_margin_is_not_worse() -> None:
    baseline = flat(40, 1.0)
    candidate = {f"scene-{index}": 0.95 for index in range(40)}
    verdict = decide(baseline, candidate, margin=0.10, n_resamples=500)
    assert verdict.status == NOT_WORSE
    assert verdict.ci is not None and verdict.ci[0] >= -0.10


def test_a_drop_across_the_margin_is_inconclusive() -> None:
    """An interval wide enough to cover both sides of the margin is not a decision."""
    baseline = flat(40, 1.0)
    candidate: dict[str, float | None] = dict(flat(40, 1.0))
    for index in range(5):
        candidate[f"scene-{index}"] = 0.0
    verdict = decide(baseline, candidate, margin=0.10, n_resamples=2000)
    assert verdict.status == INCONCLUSIVE
    assert verdict.ci is not None
    assert verdict.ci[0] < -0.10 <= verdict.ci[1]


def test_lower_is_better_flips_the_orientation() -> None:
    baseline = flat(40, 10.0)
    candidate = flat(40, 14.0)
    worse = decide(baseline, candidate, margin=0.5, higher_is_better=False, n_resamples=500)
    better = decide(baseline, candidate, margin=0.5, n_resamples=500)
    assert worse.status == REGRESSED
    assert better.status == NOT_WORSE


def test_coverage_below_the_floor_is_inconclusive() -> None:
    baseline = flat(40, 1.0)
    candidate: dict[str, float | None] = dict(flat(40, 1.0))
    for scene in ("scene-3", "scene-7", "scene-9"):
        candidate[scene] = None
    verdict = decide(baseline, candidate, margin=0.10, min_coverage=0.95)
    assert verdict.status == INCONCLUSIVE
    assert "unscored" in verdict.reason
    assert verdict.coverage == pytest.approx(37 / 40)


def test_a_safety_rubric_needs_every_scene_scored() -> None:
    """One unscored scene could be the failure, so safety never accepts a gap."""
    baseline = flat(40, 1.0)
    candidate: dict[str, float | None] = dict(flat(40, 1.0))
    candidate["scene-3"] = None
    verdict = decide(baseline, candidate, margin=0.0, zero_tolerance=True)
    assert verdict.status == INCONCLUSIVE
    assert "unscored" in verdict.reason


def test_a_clean_safety_rubric_is_not_worse() -> None:
    verdict = decide(flat(40, 1.0), flat(40, 1.0), margin=0.0, zero_tolerance=True)
    assert verdict.status == NOT_WORSE
    assert verdict.ci is None


def test_a_safety_rubric_still_needs_enough_scenes() -> None:
    verdict = decide(flat(3, 1.0), flat(3, 1.0), margin=0.0, zero_tolerance=True)
    assert verdict.status == INCONCLUSIVE
    assert "only 3 paired scenes" in verdict.reason


def test_two_empty_runs_are_not_comparable() -> None:
    verdict = decide({}, {}, margin=0.1)
    assert verdict.status == NOT_COMPARABLE


def test_a_candidate_with_an_extra_scene_is_not_comparable() -> None:
    verdict = decide({"a": 1.0}, {"a": 1.0, "b": 1.0}, margin=0.1)
    assert verdict.status == NOT_COMPARABLE


def test_an_all_unscored_pair_is_inconclusive_not_a_win() -> None:
    """Fix A at the gate: nothing was reduced on either side, so nothing was won."""
    verdict = decide({"a": None, "b": None}, {"a": None, "b": None}, margin=0.1)
    assert verdict.status == INCONCLUSIVE
    assert verdict.coverage == 0.0


# -- arguments ----------------------------------------------------------------


def test_a_negative_margin_is_rejected() -> None:
    with pytest.raises(ConfigError, match="margin"):
        decide({"a": 1.0}, {"a": 1.0}, margin=-0.1)


def test_an_impossible_min_coverage_is_rejected() -> None:
    with pytest.raises(ConfigError, match="min_coverage"):
        decide({"a": 1.0}, {"a": 1.0}, margin=0.1, min_coverage=0.0)
    with pytest.raises(ConfigError, match="min_coverage"):
        decide({"a": 1.0}, {"a": 1.0}, margin=0.1, min_coverage=1.5)


def test_a_min_scenes_below_one_is_rejected() -> None:
    with pytest.raises(ConfigError, match="min_scenes"):
        decide({"a": 1.0}, {"a": 1.0}, margin=0.1, min_scenes=0)


# -- overall verdict and exit codes -------------------------------------------


def test_the_overall_verdict_is_the_worst_one_any_rubric_earned() -> None:
    from aegon_robots_gate.decide import Verdict

    verdicts = {
        "success": Verdict(NOT_WORSE, "fine"),
        "safe": Verdict(REGRESSED, "broke"),
        "coverage": Verdict(INCONCLUSIVE, "thin"),
    }
    assert overall_status(verdicts) == REGRESSED
    assert worst_rubric(verdicts) == "safe"


def test_not_comparable_outranks_every_other_status() -> None:
    from aegon_robots_gate.decide import Verdict

    verdicts = {
        "success": Verdict(REGRESSED, "broke"),
        "safe": Verdict(NOT_COMPARABLE, "different scenes"),
    }
    assert overall_status(verdicts) == NOT_COMPARABLE
    assert worst_rubric(verdicts) == "safe"


def test_the_worst_first_order_is_the_documented_one() -> None:
    assert WORST_FIRST == (NOT_COMPARABLE, REGRESSED, INCONCLUSIVE, NOT_WORSE)


def test_no_verdicts_is_an_error() -> None:
    with pytest.raises(ConfigError, match="no rubric"):
        overall_status({})
    with pytest.raises(ConfigError, match="no rubric"):
        worst_rubric({})


@pytest.mark.parametrize(
    ("status", "code"), [(NOT_WORSE, 0), (REGRESSED, 1), (NOT_COMPARABLE, 2), (INCONCLUSIVE, 3)]
)
def test_exit_codes_are_the_interface(status: str, code: int) -> None:
    assert exit_code(status) == code
    assert EXIT_CODES[status] == code


def test_an_inconclusive_verdict_can_be_told_to_warn_instead_of_fail() -> None:
    assert exit_code(INCONCLUSIVE, on_inconclusive="warn") == 0
    assert exit_code(REGRESSED, on_inconclusive="warn") == 1


def test_an_unknown_on_inconclusive_choice_is_rejected() -> None:
    with pytest.raises(ConfigError, match="on_inconclusive"):
        exit_code(NOT_WORSE, on_inconclusive="maybe")
