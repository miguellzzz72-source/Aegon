"""Paired comparison of two saved logs: the numbers a regression verdict rests on.

Two runs are comparable only scene by scene, so a comparison is a sequence of
paired differences: ``candidate - baseline`` for every scene both runs scored,
oriented so that positive is better. This module turns two
[`EvalLog`][aegon_robots.log.EvalLog] values into that sequence, the bootstrap
confidence interval a margin rule needs, the exact sign test's p-value, and the
planning arithmetic for how many scenes a verdict needs.

It deliberately returns no verdict. A margin is a team's decision, not a
statistic, so the gate plugin applies one to these numbers.

A scene whose reduction is missing or ``None`` (the reducer abstained, or
failed) stays **unavailable**. It is never reconstructed from the mean of its
raw trials: a score neither run computed must not decide a comparison, and
substituting one is how a gate declares a winner for a metric that does not
exist.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import NormalDist
from typing import Any

import numpy as np

from aegon_robots.errors import ConfigError
from aegon_robots.log import EvalLog

#: Two-sided error rate of the interval and of the sign test.
DEFAULT_ALPHA = 0.05
#: Probability of catching a drop exactly at the margin, for planning only.
DEFAULT_POWER = 0.8
#: Bootstrap resamples: enough for a 95% interval's ends to be stable to ~0.005.
DEFAULT_RESAMPLES = 10_000


def rubric_names(log: EvalLog) -> tuple[str, ...]:
    """Every rubric the log scored, in declared order.

    Schema-1 logs predate rubrics and key their results by scorer name, so for
    those the keys are read from the recorded trials instead.
    """
    declared = tuple(
        str(entry["name"])
        for entry in log.eval.rubrics
        if isinstance(entry, Mapping) and entry.get("name")
    )
    if declared:
        return declared
    keys: dict[str, None] = {}
    for sample in log.samples:
        for epoch in sample.epochs:
            keys.update(dict.fromkeys(epoch))
    return tuple(keys)


def scores_by_scene(log: EvalLog, rubric: str) -> dict[str, float | None]:
    """Each scene's reduced score for ``rubric``; ``None`` when the scene has none.

    The value is ``SceneResult.reduced`` exactly as the run recorded it, which is
    what the run reported as its metric. A missing key and an explicit ``None``
    (the reducer abstained, or failed) both read as ``None``.
    """
    scores: dict[str, float | None] = {}
    for sample in log.samples:
        value = sample.reduced.get(rubric)
        scores[sample.scene_id] = value if value is not None and math.isfinite(value) else None
    return scores


@dataclass(frozen=True)
class PairedDiffs:
    """Two runs' shared scenes, their oriented differences, and what is missing.

    ``scenes`` and ``diffs`` are parallel and sorted by scene id. ``dropped``
    names the scenes whose difference is negative: a candidate that did worse.
    ``unscored`` names scenes both runs list but at least one left without a
    reduced score; ``only_baseline`` and ``only_candidate`` name scenes one run
    ran and the other did not, which makes the two runs incomparable rather
    than merely incomplete.
    """

    scenes: tuple[str, ...]
    diffs: tuple[float, ...]
    dropped: tuple[str, ...]
    unscored: tuple[str, ...] = ()
    only_baseline: tuple[str, ...] = ()
    only_candidate: tuple[str, ...] = ()

    @property
    def paired(self) -> int:
        """How many scenes both runs scored."""
        return len(self.scenes)

    @property
    def total(self) -> int:
        """How many distinct scenes the two runs mention."""
        return self.paired + len(self.unscored) + len(self.only_baseline) + len(self.only_candidate)

    @property
    def coverage(self) -> float:
        """The fraction of the scenes mentioned that both runs scored."""
        return self.paired / self.total if self.total else 0.0

    @property
    def delta(self) -> float:
        """The mean paired difference; ``0.0`` when nothing is paired."""
        return sum(self.diffs) / len(self.diffs) if self.diffs else 0.0

    @property
    def comparable(self) -> bool:
        """Whether both runs ran exactly the same scenes."""
        return not self.only_baseline and not self.only_candidate


def paired_diffs(
    baseline: Mapping[str, float | None],
    candidate: Mapping[str, float | None],
    *,
    higher_is_better: bool = True,
) -> PairedDiffs:
    """Pair two ``{scene_id: score}`` maps into oriented differences.

    A scene enters ``diffs`` only when both runs scored it with a finite value,
    so an unscored scene shrinks ``coverage`` instead of silently becoming a
    zero difference.
    """
    shared = set(baseline) & set(candidate)
    scenes: list[str] = []
    diffs: list[float] = []
    unscored: list[str] = []
    sign = 1.0 if higher_is_better else -1.0
    for scene in sorted(shared):
        left, right = baseline[scene], candidate[scene]
        if left is None or right is None or not math.isfinite(left) or not math.isfinite(right):
            unscored.append(scene)
            continue
        scenes.append(scene)
        diffs.append(sign * (right - left))
    return PairedDiffs(
        scenes=tuple(scenes),
        diffs=tuple(diffs),
        dropped=tuple(scene for scene, diff in zip(scenes, diffs, strict=True) if diff < 0),
        unscored=tuple(unscored),
        only_baseline=tuple(sorted(set(baseline) - shared)),
        only_candidate=tuple(sorted(set(candidate) - shared)),
    )


def _check_alpha(alpha: float) -> None:
    if not 0.0 < alpha < 1.0:
        raise ConfigError(f"alpha must be between 0 and 1, got {alpha!r}")


def bootstrap_interval(
    diffs: Sequence[float],
    *,
    alpha: float = DEFAULT_ALPHA,
    n_resamples: int = DEFAULT_RESAMPLES,
    seed: int = 0,
) -> tuple[float, float]:
    """The percentile bootstrap interval for the mean paired difference.

    Seeded, so the same log pair always yields the same interval. The interval
    is only meaningful at or above
    [`scenes_to_reach`][aegon_robots.evidence.scenes_to_reach] scenes; below
    that it looks narrower than the evidence justifies.
    """
    if not diffs:
        raise ConfigError("cannot bootstrap an interval from no paired scenes")
    if n_resamples < 1:
        raise ConfigError(f"n_resamples must be at least 1, got {n_resamples!r}")
    _check_alpha(alpha)
    values = np.asarray(diffs, dtype=np.float64)
    rng = np.random.default_rng(seed)
    index = rng.integers(0, values.size, size=(n_resamples, values.size))
    means = values[index].mean(axis=1)
    lo, hi = np.quantile(means, [alpha / 2.0, 1.0 - alpha / 2.0])
    return float(lo), float(hi)


def sign_test(diffs: Sequence[float]) -> float:
    """The two-sided exact sign test's p-value over the non-zero differences.

    No distributional assumption and no resampling: it asks how often a coin
    would put this many of the non-zero differences on one side. All-zero
    differences give ``1.0``, the honest answer for a candidate that matched the
    baseline exactly.
    """
    nonzero = [diff for diff in diffs if diff != 0.0]
    if not nonzero:
        return 1.0
    positives = sum(1 for diff in nonzero if diff > 0)
    total = len(nonzero)
    tail = sum(math.comb(total, k) for k in range(min(positives, total - positives) + 1))
    return min(1.0, 2.0 * tail / 2.0**total)


def scenes_to_reach(alpha: float = DEFAULT_ALPHA) -> int:
    """The fewest scenes an exact paired test can reach ``alpha`` with at all.

    Every scene must land on the same side for the sign test to be as
    significant as it can be, so ``2 ** (1 - n)`` is the smallest p-value ``n``
    scenes can produce. Planning below this number is planning an experiment
    that cannot pass, however large the drop.
    """
    _check_alpha(alpha)
    scenes = 1
    while 2.0 ** (1 - scenes) > alpha:
        scenes += 1
    return scenes


def scenes_needed(
    sigma: float,
    margin: float,
    *,
    alpha: float = DEFAULT_ALPHA,
    power: float = DEFAULT_POWER,
) -> int:
    """How many scenes a paired test needs to catch a ``margin``-sized drop.

    Normal approximation: ``n = ((z(1-alpha/2) + z(power)) * sigma / margin)^2``,
    rounded up, and never below
    [`scenes_to_reach`][aegon_robots.evidence.scenes_to_reach] — a budget that
    cannot reach ``alpha`` is not a budget. ``sigma`` is the standard deviation
    of the paired differences, which an A/A pilot measures. A deterministic
    policy measures ``0.0``, which is a real answer: the budget is then just the
    floor, because any drop is visible without averaging noise away.
    """
    if not math.isfinite(sigma) or sigma < 0.0:
        raise ConfigError(f"sigma must be zero or positive and finite, got {sigma!r}")
    if not math.isfinite(margin) or margin <= 0.0:
        raise ConfigError(f"margin must be positive and finite, got {margin!r}")
    _check_alpha(alpha)
    if not 0.0 < power < 1.0:
        raise ConfigError(f"power must be between 0 and 1, got {power!r}")
    normal = NormalDist()
    z = normal.inv_cdf(1.0 - alpha / 2.0) + normal.inv_cdf(power)
    return max(math.ceil((z * sigma / margin) ** 2), scenes_to_reach(alpha))


def _identity(log: EvalLog) -> dict[str, Any]:
    """The provenance a comparison must cite for one run."""
    return {
        "task": log.eval.task,
        "benchmark": log.eval.benchmark,
        "policy": log.eval.policy,
        "policy_checkpoint": log.eval.policy_checkpoint,
        "embodiment": log.eval.embodiment,
        "git_commit": log.eval.git_commit,
        "aegon_robots_version": log.eval.aegon_robots_version,
        "reducer": log.eval.reducer,
        "created": log.eval.created,
        "status": log.status,
    }


@dataclass(frozen=True)
class Comparison:
    """One rubric's paired comparison of two runs, with its interval and test."""

    rubric: str
    paired: PairedDiffs
    delta: float
    ci_lo: float
    ci_hi: float
    p_value: float
    alpha: float
    baseline: Mapping[str, Any]
    candidate: Mapping[str, Any]

    @property
    def below_floor(self) -> bool:
        """Whether too few scenes were paired for the interval to mean anything."""
        return self.paired.paired < scenes_to_reach(self.alpha)

    def to_dict(self) -> dict[str, Any]:
        """The comparison as JSON-safe data, in the order a report reads it."""
        return {
            "rubric": self.rubric,
            "delta": self.delta,
            "ci": [self.ci_lo, self.ci_hi],
            "p_value": self.p_value,
            "alpha": self.alpha,
            "scenes": self.paired.paired,
            "coverage": self.paired.coverage,
            "below_floor": self.below_floor,
            "dropped": list(self.paired.dropped),
            "unscored": list(self.paired.unscored),
            "only_baseline": list(self.paired.only_baseline),
            "only_candidate": list(self.paired.only_candidate),
            "baseline": dict(self.baseline),
            "candidate": dict(self.candidate),
        }


def compare_logs(
    baseline: EvalLog,
    candidate: EvalLog,
    *,
    rubric: str,
    higher_is_better: bool = True,
    alpha: float = DEFAULT_ALPHA,
    n_resamples: int = DEFAULT_RESAMPLES,
    seed: int = 0,
) -> Comparison:
    """Compare ``candidate`` against ``baseline`` on one rubric, scene by scene.

    Raises ``ConfigError`` when neither run scored ``rubric`` or when no scene is
    paired, because there is then nothing to compare rather than a weak
    comparison.
    """
    available = list(rubric_names(baseline))
    available.extend(name for name in rubric_names(candidate) if name not in available)
    if rubric not in available:
        known = ", ".join(available) or "(none)"
        raise ConfigError(f"neither log scored rubric {rubric!r}; scored rubrics: {known}")
    paired = paired_diffs(
        scores_by_scene(baseline, rubric),
        scores_by_scene(candidate, rubric),
        higher_is_better=higher_is_better,
    )
    if not paired.diffs:
        raise ConfigError(
            f"rubric {rubric!r} has no scene scored by both runs "
            f"({len(paired.unscored)} unscored, {len(paired.only_baseline)} only in the "
            f"baseline, {len(paired.only_candidate)} only in the candidate)"
        )
    lo, hi = bootstrap_interval(paired.diffs, alpha=alpha, n_resamples=n_resamples, seed=seed)
    return Comparison(
        rubric=rubric,
        paired=paired,
        delta=paired.delta,
        ci_lo=lo,
        ci_hi=hi,
        p_value=sign_test(paired.diffs),
        alpha=alpha,
        baseline=_identity(baseline),
        candidate=_identity(candidate),
    )
