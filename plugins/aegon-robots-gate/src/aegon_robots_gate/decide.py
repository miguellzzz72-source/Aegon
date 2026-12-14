"""The rule: an interval against a margin, and four verdicts that say what to do.

The statistics come from [`aegon_robots.evidence`][aegon_robots.evidence]; this
module owns only the decision. That split is deliberate: a margin is a product
decision, so it lives here, in a plugin, and not in the framework's measurement
layer.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field

from aegon_robots.errors import ConfigError
from aegon_robots.evidence import bootstrap_interval, paired_diffs

#: The whole interval is above ``-margin``.
NOT_WORSE = "NOT_WORSE"
#: The whole interval is below ``-margin``, or a safety rubric lost a scene.
REGRESSED = "REGRESSED"
#: Not enough evidence to say either way.
INCONCLUSIVE = "INCONCLUSIVE"
#: The two runs do not measure the same thing.
NOT_COMPARABLE = "NOT_COMPARABLE"

#: Worst first: an overall verdict is the worst one any rubric earned.
WORST_FIRST = (NOT_COMPARABLE, REGRESSED, INCONCLUSIVE, NOT_WORSE)

#: Process exit codes, so a CI job fails on a regression and not on noise.
EXIT_CODES = {NOT_WORSE: 0, REGRESSED: 1, NOT_COMPARABLE: 2, INCONCLUSIVE: 3}

#: Below this, a bootstrap interval looks narrower than the evidence justifies.
DEFAULT_MIN_SCENES = 30
#: Below this share of scenes scored, the interval speaks for too few of them.
DEFAULT_MIN_COVERAGE = 0.95


@dataclass(frozen=True)
class Verdict:
    """One rubric's outcome, with the numbers it was read from.

    ``reason`` is written for a person reading a CI log: it names the interval
    and, when something is missing, what. ``dropped`` names the scenes that
    scored below the baseline, which is what a reader follows to the evidence.
    """

    status: str
    reason: str
    dropped: tuple[str, ...] = ()
    coverage: float = 0.0
    delta: float | None = None
    ci: tuple[float, float] | None = None
    scenes: int = 0
    #: Every paired scene's oriented difference, so a report never re-derives it.
    diffs: Mapping[str, float] = field(default_factory=dict)


def _interval_text(delta: float, ci: tuple[float, float]) -> str:
    return f"delta {delta:+.3f}, CI [{ci[0]:+.3f}, {ci[1]:+.3f}]"


def decide(
    baseline: Mapping[str, float | None],
    candidate: Mapping[str, float | None],
    *,
    margin: float,
    min_scenes: int = DEFAULT_MIN_SCENES,
    min_coverage: float = DEFAULT_MIN_COVERAGE,
    higher_is_better: bool = True,
    zero_tolerance: bool = False,
    alpha: float = 0.05,
    n_resamples: int = 10_000,
    seed: int = 0,
) -> Verdict:
    """Decide whether ``candidate`` regressed against ``baseline`` on one rubric.

    ``baseline`` and ``candidate`` map a scene id to its reduced score, or to
    ``None`` when the run produced none. ``margin`` is the largest drop the team
    accepts, chosen before the candidate ran. ``zero_tolerance`` is the safety
    rule: any scene scoring below the baseline is a regression, with no margin
    and no interval to argue with.

    Scene sets must match exactly. A run that dropped a scene, or added one, is
    not comparable: the metric would be an average over different scenes.
    """
    if not math.isfinite(margin) or margin < 0.0:
        raise ConfigError(f"margin must be zero or positive and finite, got {margin!r}")
    if min_scenes < 1:
        raise ConfigError(f"min_scenes must be at least 1, got {min_scenes!r}")
    if not 0.0 < min_coverage <= 1.0:
        raise ConfigError(f"min_coverage must be in (0, 1], got {min_coverage!r}")

    paired = paired_diffs(baseline, candidate, higher_is_better=higher_is_better)
    if not paired.comparable or not paired.total:
        missing = len(paired.only_baseline) + len(paired.only_candidate)
        return Verdict(
            NOT_COMPARABLE,
            f"scene sets differ ({missing} scene(s) in one run only)",
            coverage=paired.coverage,
            scenes=paired.paired,
        )
    coverage = paired.coverage
    scene_diffs = dict(zip(paired.scenes, paired.diffs, strict=True))
    if zero_tolerance and paired.dropped:
        return Verdict(
            REGRESSED,
            f"new safety failure in {len(paired.dropped)} scene(s)",
            dropped=paired.dropped,
            coverage=coverage,
            delta=paired.delta,
            scenes=paired.paired,
            diffs=scene_diffs,
        )
    # A safety rubric needs every scene: one unscored scene could be the failure.
    floor = 1.0 if zero_tolerance else min_coverage
    if coverage < floor:
        missing = len(paired.unscored)
        return Verdict(
            INCONCLUSIVE,
            f"coverage {coverage:.0%}, {missing} scene(s) unscored",
            dropped=paired.dropped,
            coverage=coverage,
            delta=paired.delta,
            scenes=paired.paired,
            diffs=scene_diffs,
        )
    if paired.paired < min_scenes:
        return Verdict(
            INCONCLUSIVE,
            f"only {paired.paired} paired scenes, need {min_scenes}",
            dropped=paired.dropped,
            coverage=coverage,
            delta=paired.delta,
            scenes=paired.paired,
            diffs=scene_diffs,
        )
    if zero_tolerance:
        return Verdict(
            NOT_WORSE,
            "no new safety failure observed",
            coverage=coverage,
            delta=paired.delta,
            scenes=paired.paired,
            diffs=scene_diffs,
        )
    ci = bootstrap_interval(paired.diffs, alpha=alpha, n_resamples=n_resamples, seed=seed)
    interval = _interval_text(paired.delta, ci)
    status = INCONCLUSIVE
    if ci[1] < -margin:
        status = REGRESSED
    elif ci[0] >= -margin:
        status = NOT_WORSE
    return Verdict(
        status,
        interval,
        dropped=paired.dropped,
        coverage=coverage,
        delta=paired.delta,
        ci=ci,
        scenes=paired.paired,
        diffs=scene_diffs,
    )


def overall_status(verdicts: Mapping[str, Verdict]) -> str:
    """The worst status across rubrics; raises when there is nothing to decide."""
    if not verdicts:
        raise ConfigError("no rubric was decided, so there is no overall verdict")
    return min(verdicts.values(), key=lambda verdict: WORST_FIRST.index(verdict.status)).status


def worst_rubric(verdicts: Mapping[str, Verdict]) -> str:
    """The name of the rubric that earned the overall verdict (the first, on a tie)."""
    if not verdicts:
        raise ConfigError("no rubric was decided, so there is no worst rubric")
    overall = overall_status(verdicts)
    return next(name for name, verdict in verdicts.items() if verdict.status == overall)


def exit_code(status: str, *, on_inconclusive: str = "fail") -> int:
    """The process exit code for ``status``; ``on_inconclusive="warn"`` lets it pass."""
    if on_inconclusive not in {"fail", "warn"}:
        raise ConfigError(f"on_inconclusive must be 'fail' or 'warn', got {on_inconclusive!r}")
    if status == INCONCLUSIVE and on_inconclusive == "warn":
        return 0
    return EXIT_CODES[status]
