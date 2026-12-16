"""Synthetic validation of the sequential test, matching the guide's section 6.

The simulation draws a difficulty for every scene, five Bernoulli attempts for
each version at that difficulty, and feeds candidate-minus-baseline into a
fresh :class:`SequentialTest` until it decides or exhausts the budget. It is
synthetic data, not evidence about any real policy or rig; the A/A test on
the real equipment is a separate manual step.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median
from typing import Any

from aegon_robots.errors import ConfigError
from aegon_robots.sequential import INCONCLUSIVE, NOT_WORSE, REGRESSED, SequentialTest

DEFAULT_BASE_RATE = 0.70
DEFAULT_TRIALS = 5
DEFAULT_MARGIN = 0.10
DEFAULT_ALPHA = 0.05
DEFAULT_BUDGET = 120
DEFAULT_C = 0.5
DEFAULT_REPS = 1500
DEFAULT_DROPS = (0.0, 0.05, 0.10, 0.15, 0.25)

#: Beta concentration for scene difficulty, so the mean follows ``base_rate``.
_DIFFICULTY_CONCENTRATION = 10.0


@dataclass(frozen=True)
class SimulationParameters:
    """The inputs to one synthetic validation run."""

    base_rate: float
    trials_per_scene: int
    margin: float
    alpha: float
    n_max: int
    c: float
    reps: int
    seed: int
    drops: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        """The parameters as JSON-safe data."""
        return {
            "base_rate": self.base_rate,
            "trials_per_scene": self.trials_per_scene,
            "margin": self.margin,
            "alpha": self.alpha,
            "n_max": self.n_max,
            "c": self.c,
            "reps": self.reps,
            "seed": self.seed,
            "drops": list(self.drops),
        }


@dataclass(frozen=True)
class SimulationRow:
    """One real-drop level's final states and scene counts."""

    drop: float
    not_worse: int
    regressed: int
    undecided: int
    mean_scenes: float
    median_scenes: float

    @property
    def reps(self) -> int:
        """Repetitions represented by this row."""
        return self.not_worse + self.regressed + self.undecided

    @property
    def not_worse_rate(self) -> float:
        """Share of repetitions that stopped NOT_WORSE."""
        return self.not_worse / self.reps

    @property
    def regressed_rate(self) -> float:
        """Share of repetitions that stopped REGRESSED."""
        return self.regressed / self.reps

    @property
    def undecided_rate(self) -> float:
        """Share of repetitions with no decision, including INCONCLUSIVE."""
        return self.undecided / self.reps

    def to_dict(self) -> dict[str, Any]:
        """The row as JSON-safe data with rates and counts."""
        return {
            "drop": self.drop,
            "reps": self.reps,
            "not_worse": self.not_worse_rate,
            "regressed": self.regressed_rate,
            "undecided": self.undecided_rate,
            "counts": {
                "not_worse": self.not_worse,
                "regressed": self.regressed,
                "undecided": self.undecided,
            },
            "mean_scenes": self.mean_scenes,
            "median_scenes": self.median_scenes,
        }


@dataclass(frozen=True)
class HardCaseRow:
    """The discrete {-1, 0, +1} case with mean difference exactly ``-margin``."""

    mean_difference: float
    not_worse: int
    regressed: int
    undecided: int
    mean_scenes: float
    median_scenes: float

    @property
    def reps(self) -> int:
        """Repetitions represented by this row."""
        return self.not_worse + self.regressed + self.undecided

    @property
    def not_worse_rate(self) -> float:
        """Share of repetitions that stopped NOT_WORSE."""
        return self.not_worse / self.reps

    @property
    def regressed_rate(self) -> float:
        """Share of repetitions that stopped REGRESSED."""
        return self.regressed / self.reps

    @property
    def undecided_rate(self) -> float:
        """Share of repetitions with no decision, including INCONCLUSIVE."""
        return self.undecided / self.reps

    def to_dict(self) -> dict[str, Any]:
        """The row as JSON-safe data with rates and counts."""
        return {
            "mean_difference": self.mean_difference,
            "reps": self.reps,
            "not_worse": self.not_worse_rate,
            "regressed": self.regressed_rate,
            "undecided": self.undecided_rate,
            "counts": {
                "not_worse": self.not_worse,
                "regressed": self.regressed,
                "undecided": self.undecided,
            },
            "mean_scenes": self.mean_scenes,
            "median_scenes": self.median_scenes,
        }


@dataclass(frozen=True)
class SimulationReport:
    """The whole synthetic validation run."""

    parameters: SimulationParameters
    rows: tuple[SimulationRow, ...]
    hard_case: HardCaseRow

    def to_dict(self) -> dict[str, Any]:
        """The report as JSON-safe data."""
        return {
            "parameters": self.parameters.to_dict(),
            "rows": [row.to_dict() for row in self.rows],
            "hard_case": self.hard_case.to_dict(),
        }


def _outcome(test: SequentialTest) -> str:
    return test.decision or INCONCLUSIVE


def _simulate_drop(
    drop: float, params: SimulationParameters, stream: random.Random
) -> SimulationRow:
    """Run one drop level through fresh independent wallets."""
    counts = {NOT_WORSE: 0, REGRESSED: 0, INCONCLUSIVE: 0}
    scenes: list[int] = []
    difficulty_alpha = params.base_rate * _DIFFICULTY_CONCENTRATION
    difficulty_beta = (1.0 - params.base_rate) * _DIFFICULTY_CONCENTRATION
    for _ in range(params.reps):
        test = SequentialTest(
            margin=params.margin,
            alpha=params.alpha,
            n_max=params.n_max,
            c=params.c,
        )
        while test.decision is None:
            p_base = stream.betavariate(difficulty_alpha, difficulty_beta)
            p_candidate = max(0.0, p_base - drop)
            base = (
                sum(1 for _ in range(params.trials_per_scene) if stream.random() < p_base)
                / params.trials_per_scene
            )
            candidate = (
                sum(1 for _ in range(params.trials_per_scene) if stream.random() < p_candidate)
                / params.trials_per_scene
            )
            test.update(candidate - base)
        outcome = _outcome(test)
        counts[outcome] += 1
        scenes.append(test.n)
    return SimulationRow(
        drop=drop,
        not_worse=counts[NOT_WORSE],
        regressed=counts[REGRESSED],
        undecided=counts[INCONCLUSIVE],
        mean_scenes=sum(scenes) / len(scenes),
        median_scenes=float(median(scenes)),
    )


def _hard_case_probabilities(margin: float) -> tuple[float, float, float]:
    """Probabilities of -1, +1 and 0 whose mean is exactly ``-margin``."""
    p_negative = max(0.15, margin)
    p_positive = p_negative - margin
    p_zero = 1.0 - p_negative - p_positive
    return p_negative, p_positive, p_zero


def _simulate_hard_case(params: SimulationParameters, stream: random.Random) -> HardCaseRow:
    """Run the {-1, 0, +1} hard case with the budget at the margin."""
    p_negative, p_positive, _ = _hard_case_probabilities(params.margin)
    boundary = p_negative + p_positive
    counts = {NOT_WORSE: 0, REGRESSED: 0, INCONCLUSIVE: 0}
    scenes: list[int] = []
    for _ in range(params.reps):
        test = SequentialTest(
            margin=params.margin,
            alpha=params.alpha,
            n_max=params.n_max,
            c=params.c,
        )
        while test.decision is None:
            draw = stream.random()
            if draw < p_negative:
                difference = -1.0
            elif draw < boundary:
                difference = 1.0
            else:
                difference = 0.0
            test.update(difference)
        outcome = _outcome(test)
        counts[outcome] += 1
        scenes.append(test.n)
    return HardCaseRow(
        mean_difference=-params.margin,
        not_worse=counts[NOT_WORSE],
        regressed=counts[REGRESSED],
        undecided=counts[INCONCLUSIVE],
        mean_scenes=sum(scenes) / len(scenes),
        median_scenes=float(median(scenes)),
    )


def simulate_sequential(
    *,
    base_rate: float = DEFAULT_BASE_RATE,
    trials_per_scene: int = DEFAULT_TRIALS,
    margin: float = DEFAULT_MARGIN,
    alpha: float = DEFAULT_ALPHA,
    n_max: int = DEFAULT_BUDGET,
    c: float = DEFAULT_C,
    reps: int = DEFAULT_REPS,
    seed: int = 0,
    drops: Sequence[float] = DEFAULT_DROPS,
) -> SimulationReport:
    """Repeat the guide's synthetic validation with the given numbers."""
    if not 0.0 < base_rate < 1.0:
        raise ConfigError(f"base_rate must be in (0, 1), got {base_rate!r}")
    if trials_per_scene < 1:
        raise ConfigError(f"trials_per_scene must be at least 1, got {trials_per_scene!r}")
    if not 0.0 <= margin < 1.0:
        raise ConfigError(f"margin must be in [0, 1), got {margin!r}")
    if not 0.0 < alpha < 1.0:
        raise ConfigError(f"alpha must be in (0, 1), got {alpha!r}")
    if n_max < 1:
        raise ConfigError(f"n_max must be at least 1, got {n_max!r}")
    if not 0.0 < c < 1.0:
        raise ConfigError(f"c must be in (0, 1), got {c!r}")
    if reps < 1:
        raise ConfigError(f"reps must be at least 1, got {reps!r}")
    if not drops:
        raise ConfigError("drops must name at least one real drop level")
    drop_values = tuple(float(drop) for drop in drops)
    for drop in drop_values:
        if not 0.0 <= drop < 1.0:
            raise ConfigError(f"drop must be in [0, 1), got {drop!r}")
    params = SimulationParameters(
        base_rate=base_rate,
        trials_per_scene=trials_per_scene,
        margin=margin,
        alpha=alpha,
        n_max=n_max,
        c=c,
        reps=reps,
        seed=seed,
        drops=drop_values,
    )
    rows = tuple(
        _simulate_drop(drop, params, random.Random(f"{seed}:drop:{drop:.12g}"))
        for drop in drop_values
    )
    hard_case = _simulate_hard_case(params, random.Random(f"{seed}:hard-case"))
    return SimulationReport(parameters=params, rows=rows, hard_case=hard_case)


def render_simulation(report: SimulationReport) -> str:
    """Render the simulation table and hard case as Markdown."""
    params = report.parameters
    lines = [
        "Synthetic validation (not real-hardware evidence): "
        f"base rate {params.base_rate:g}, {params.trials_per_scene} trials/scene, "
        f"margin {params.margin:g}, alpha {params.alpha:g}, "
        f"budget {params.n_max}, {params.reps} repetitions, seed {params.seed}",
        "",
        "| Real drop | NOT_WORSE | REGRESSED | Undecided | Mean scenes | Median scenes |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in report.rows:
        lines.append(
            f"| {row.drop:.2f} | {row.not_worse_rate:.1%} | "
            f"{row.regressed_rate:.1%} | {row.undecided_rate:.1%} | "
            f"{row.mean_scenes:.1f} | {row.median_scenes:.1f} |"
        )
    hard = report.hard_case
    lines.extend(
        [
            "",
            f"Hard case (differences only -1, 0, +1, mean {hard.mean_difference:g}):",
            "",
            "| NOT_WORSE | REGRESSED | Undecided | Mean scenes | Median scenes |",
            "| --- | --- | --- | --- | --- |",
            f"| {hard.not_worse_rate:.1%} | {hard.regressed_rate:.1%} | "
            f"{hard.undecided_rate:.1%} | {hard.mean_scenes:.1f} | "
            f"{hard.median_scenes:.1f} |",
            "",
        ]
    )
    return "\n".join(lines)
