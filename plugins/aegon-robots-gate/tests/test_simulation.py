"""Synthetic validation from the guide: deterministic, calibrated and explicit."""

from __future__ import annotations

import json
from typing import Any

import pytest

from aegon_robots.errors import ConfigError
from aegon_robots_gate.simulation import render_simulation, simulate_sequential


def test_simulation_is_deterministic_and_reports_its_parameters() -> None:
    first = simulate_sequential(
        base_rate=0.65,
        trials_per_scene=4,
        margin=0.10,
        alpha=0.05,
        n_max=40,
        c=0.5,
        reps=20,
        seed=7,
        drops=(0.0, 0.25),
    )
    second = simulate_sequential(
        base_rate=0.65,
        trials_per_scene=4,
        margin=0.10,
        alpha=0.05,
        n_max=40,
        c=0.5,
        reps=20,
        seed=7,
        drops=(0.0, 0.25),
    )
    other_seed = simulate_sequential(
        base_rate=0.65,
        trials_per_scene=4,
        margin=0.10,
        alpha=0.05,
        n_max=40,
        c=0.5,
        reps=20,
        seed=8,
        drops=(0.0, 0.25),
    )
    assert first == second
    assert first.to_dict() != other_seed.to_dict()
    params = first.to_dict()["parameters"]
    assert params == {
        "base_rate": 0.65,
        "trials_per_scene": 4,
        "margin": 0.10,
        "alpha": 0.05,
        "n_max": 40,
        "c": 0.5,
        "reps": 20,
        "seed": 7,
        "drops": [0.0, 0.25],
    }
    assert [row.drop for row in first.rows] == [0.0, 0.25]
    for row in first.rows:
        assert row.reps == 20
        assert row.not_worse + row.regressed + row.undecided == 20
        assert row.not_worse_rate + row.regressed_rate + row.undecided_rate == pytest.approx(1)
        assert 1 <= row.mean_scenes <= 40
        assert 1 <= row.median_scenes <= 40
        data = row.to_dict()
        assert data["reps"] == 20
        assert data["counts"] == {
            "not_worse": row.not_worse,
            "regressed": row.regressed,
            "undecided": row.undecided,
        }
        assert data["not_worse"] == row.not_worse_rate
        assert data["regressed"] == row.regressed_rate
        assert data["undecided"] == row.undecided_rate
    hard = first.hard_case
    assert hard.mean_difference == -0.10
    assert hard.reps == 20
    assert hard.not_worse + hard.regressed + hard.undecided == 20
    assert hard.not_worse_rate + hard.regressed_rate + hard.undecided_rate == pytest.approx(1)
    hard_data = hard.to_dict()
    assert hard_data["mean_difference"] == -0.10
    assert hard_data["counts"]["undecided"] == hard.undecided
    payload = json.loads(json.dumps(first.to_dict()))
    assert len(payload["rows"]) == 2
    assert payload["hard_case"]["mean_difference"] == -0.10


def test_the_guide_defaults_are_calibrated() -> None:
    report = simulate_sequential(reps=120, drops=(0.0, 0.25), seed=7)
    same, much_worse = report.rows
    assert same.not_worse_rate > 0.70
    assert same.regressed_rate <= 0.05
    assert much_worse.regressed_rate > 0.90
    assert much_worse.not_worse_rate <= 0.02
    assert report.hard_case.not_worse_rate <= 0.10
    assert report.hard_case.regressed_rate <= 0.10
    assert report.hard_case.mean_difference == -0.10


def test_the_hard_case_distribution_follows_a_larger_margin() -> None:
    report = simulate_sequential(margin=0.50, reps=5, drops=(0.0,), seed=1)
    assert report.hard_case.mean_difference == -0.50
    assert report.hard_case.reps == 5


def test_simulation_renders_the_table_and_hard_case() -> None:
    report = simulate_sequential(reps=10, drops=(0.0, 0.25), seed=7, n_max=40)
    rendered = render_simulation(report)
    assert rendered.startswith("Synthetic validation (not real-hardware evidence):")
    assert "base rate 0.7, 5 trials/scene" in rendered
    assert "margin 0.1, alpha 0.05, budget 40, 10 repetitions, seed 7" in rendered
    assert "| Real drop | NOT_WORSE | REGRESSED | Undecided |" in rendered
    assert "| 0.00 |" in rendered
    assert "| 0.25 |" in rendered
    assert "Hard case (differences only -1, 0, +1, mean -0.1):" in rendered
    assert "%" in rendered


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"base_rate": 0.0}, "base_rate must be in"),
        ({"base_rate": 1.0}, "base_rate must be in"),
        ({"base_rate": float("nan")}, "base_rate must be in"),
        ({"trials_per_scene": 0}, "trials_per_scene must be at least 1"),
        ({"margin": -0.1}, "margin must be in"),
        ({"margin": 1.0}, "margin must be in"),
        ({"margin": float("nan")}, "margin must be in"),
        ({"alpha": 0.0}, "alpha must be in"),
        ({"alpha": 1.0}, "alpha must be in"),
        ({"n_max": 0}, "n_max must be at least 1"),
        ({"c": 0.0}, "c must be in"),
        ({"c": 1.0}, "c must be in"),
        ({"reps": 0}, "reps must be at least 1"),
        ({"drops": ()}, "at least one real drop"),
        ({"drops": (-0.1,)}, "drop must be in"),
        ({"drops": (1.0,)}, "drop must be in"),
        ({"drops": (float("nan"),)}, "drop must be in"),
    ],
)
def test_invalid_simulation_parameters_are_rejected(kwargs: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        simulate_sequential(**kwargs)
