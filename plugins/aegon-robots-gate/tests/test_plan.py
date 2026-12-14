"""Planning: the noise a rig has, the budget it implies, and the A/A test that clears it."""

from __future__ import annotations

from pathlib import Path

import pytest

from aegon_robots.errors import ConfigError
from aegon_robots.evidence import scenes_to_reach
from aegon_robots_gate.decide import NOT_WORSE, REGRESSED
from aegon_robots_gate.plan import (
    Budget,
    RigChecklist,
    aa_test,
    episode_budget,
    estimate_sigma,
    rig_is_trusted,
)
from conftest import flat


def test_a_perfect_rig_has_no_noise() -> None:
    assert estimate_sigma(flat(5, 1.0), flat(5, 1.0)) == 0.0


def test_sigma_is_the_spread_of_the_paired_differences() -> None:
    first = {"a": 1.0, "b": 1.0, "c": 1.0}
    repeat = {"a": 1.0, "b": 0.0, "c": 1.0}
    assert estimate_sigma(first, repeat) == pytest.approx(0.577350269, rel=1e-6)


def test_a_pilot_that_dropped_a_scene_cannot_measure_noise() -> None:
    with pytest.raises(ConfigError, match="same scenes twice"):
        estimate_sigma({"a": 1.0, "b": 1.0}, {"a": 1.0})


def test_a_pilot_needs_two_scenes_to_have_a_spread() -> None:
    with pytest.raises(ConfigError, match="at least 2 paired scenes"):
        estimate_sigma({"a": 1.0}, {"a": 1.0})


def test_a_budget_costs_scenes_times_trials() -> None:
    budget = episode_budget(0.3, 0.10, trials_per_scene=5)
    assert budget.scenes == 71
    assert budget.episodes == 355
    assert budget.floor == scenes_to_reach(0.05)
    assert "71 scenes x 5 trials = 355 episodes" in budget.describe()
    assert budget.to_dict()["sigma"] == 0.3


def test_a_budget_never_sits_below_the_exact_test_floor() -> None:
    budget = episode_budget(0.001, 1.0, trials_per_scene=1)
    assert budget.scenes == budget.floor


def test_a_budget_needs_at_least_one_trial() -> None:
    with pytest.raises(ConfigError, match="trials_per_scene"):
        episode_budget(0.3, 0.10, trials_per_scene=0)


def test_a_rig_is_trusted_when_two_identical_runs_show_no_drop() -> None:
    verdict = aa_test(flat(20, 1.0), flat(20, 1.0), margin=0.10)
    assert verdict.status == NOT_WORSE
    assert rig_is_trusted(verdict)


def test_a_rig_that_reports_a_drop_between_identical_policies_is_not_trusted() -> None:
    verdict = aa_test(flat(20, 1.0), flat(20, 0.0), margin=0.10)
    assert verdict.status == REGRESSED
    assert not rig_is_trusted(verdict)


def test_an_inconclusive_aa_test_still_clears_the_rig() -> None:
    """A noisy rig is expected to be inconclusive: that is the healthy answer."""
    verdict = aa_test(flat(3, 1.0), {"scene-0": 1.0, "scene-1": 1.0, "scene-2": 0.0}, margin=0.10)
    assert verdict.status == "INCONCLUSIVE"
    assert rig_is_trusted(verdict)


def test_the_aa_false_alarm_rate_stays_near_alpha() -> None:
    """A gate that flags noise would block every PR; check it does not.

    Each simulated pair is two draws of the same policy on 40 scenes with a
    five-point spread, so every REGRESSED is a false alarm.
    """
    import random

    rng = random.Random(20261213)
    alarms = 0
    trials = 40
    for _ in range(trials):
        scores = {f"s{index}": rng.choice([0.0, 1.0]) for index in range(40)}
        repeat = {f"s{index}": rng.choice([0.0, 1.0]) for index in range(40)}
        if aa_test(scores, repeat, margin=0.10, seed=0).status == REGRESSED:
            alarms += 1
    assert alarms / trials <= 0.10


# -- the rig checklist --------------------------------------------------------


def _checklist(**overrides: object) -> RigChecklist:
    fields: dict[str, object] = {
        "rig": "yam-a",
        "date": "2026-12-13",
        "operator": "joao",
        "cameras_unmoved": True,
        "lighting": "overhead only",
        "objects": "cube set A",
        "calibration": "2026-12-01",
    }
    fields.update(overrides)
    return RigChecklist(**fields)  # type: ignore[arg-type]


def test_a_complete_checklist_has_no_problems() -> None:
    assert _checklist().problems() == []


def test_a_moved_camera_is_a_problem() -> None:
    problems = _checklist(cameras_unmoved=False).problems()
    assert problems
    assert "cameras moved" in problems[0]


def test_what_was_not_recorded_is_a_problem() -> None:
    problems = _checklist(lighting="", objects="", calibration="").problems()
    assert len(problems) == 3
    assert "lighting not recorded" in problems[0]


def test_a_checklist_round_trips_through_toml(tmp_path: Path) -> None:
    path = _checklist().save(tmp_path / "rig.toml")
    assert RigChecklist.load(path) == _checklist()


def test_a_checklist_with_an_unknown_key_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "rig.toml"
    path.write_text(
        'rig = "a"\ndate = "d"\noperator = "o"\ncameras_unmoved = true\nweather = "rain"\n',
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="unknown key"):
        RigChecklist.load(path)


def test_a_checklist_missing_a_required_key_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "rig.toml"
    path.write_text('rig = "a"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="missing"):
        RigChecklist.load(path)


def test_a_checklist_that_is_not_toml_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "rig.toml"
    path.write_text("not toml", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid TOML"):
        RigChecklist.load(path)


def test_a_missing_checklist_is_reported_plainly(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read rig checklist"):
        RigChecklist.load(tmp_path / "absent.toml")


def test_a_budget_carries_what_it_was_computed_from() -> None:
    budget = Budget(
        sigma=0.3,
        margin=0.1,
        scenes=71,
        floor=6,
        trials_per_scene=5,
        episodes=355,
        alpha=0.05,
        power=0.8,
    )
    assert budget.to_dict()["floor"] == 6
