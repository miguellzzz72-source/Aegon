"""Sequential non-inferiority by betting: two wallets, one scene at a time.

A fixed-sample interval has to be read once, at the end: checking it after every
scene and stopping when it looks good inflates the error rate. This module
implements the anytime-valid alternative from the step-by-step guide. After
each scene it updates two evidence wallets, one proving the candidate did not
get worse by more than the margin and one proving it did. Ville's inequality
bounds the chance of either wallet reaching ``1 / alpha`` by luck, no matter
when the run stops.

The unit is the scene, not the trial. A scene's score is the mean of its
attempts, oriented so that positive is better, and the difference between the
candidate and the baseline must lie in ``[-1, 1]``. The class returns the four
states from the guide (``NOT_WORSE``, ``REGRESSED``, ``CONTINUE`` and
``INCONCLUSIVE``) and owns no policy about which scenes to run; the gate plugin
turns its state into a report and CLI.
"""

from __future__ import annotations

import math
import random
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

#: More evidence is needed; run the next scene.
CONTINUE = "CONTINUE"
#: Enough evidence that the drop is smaller than the margin.
NOT_WORSE = "NOT_WORSE"
#: Enough evidence that the drop is larger than the margin.
REGRESSED = "REGRESSED"
#: The budget ran out, both wallets passed, or no scenes remain.
INCONCLUSIVE = "INCONCLUSIVE"

#: How many recent log-wallet increments the remaining-scenes estimate averages.
_RECENT_WINDOW = 10


@dataclass
class SequentialTest:
    """Two betting wallets that decide non-inferiority one scene at a time.

    ``margin`` is the largest drop the team accepts, on the original ``[0, 1]``
    score scale. ``alpha`` bounds the chance of wrongly declaring ``NOT_WORSE``
    and ``alpha_down`` bounds the chance of wrongly declaring ``REGRESSED``
    (defaulting to ``alpha``). ``n_max`` is the scene budget and ``c`` is the
    largest fraction of each wallet risked in one scene. Once ``decision`` is
    set, further calls to :meth:`update` return it unchanged and do not alter
    the state.

    The adaptive bet size uses only previous scenes: the prior mean and second
    moment are smoothed by a half observation at ``0.5`` and a quarter
    observation at ``0.25`` so the first scene never divides by zero.
    """

    margin: float
    alpha: float = 0.05
    alpha_down: float | None = None
    n_max: int = 120
    c: float = 0.5
    n: int = 0
    sum_x: float = 0.0
    sum_dev: float = 0.0
    log_up: float = 0.0
    log_down: float = 0.0
    decision: str | None = None
    recent_up: deque[float] = field(default_factory=lambda: deque(maxlen=_RECENT_WINDOW))
    recent_down: deque[float] = field(default_factory=lambda: deque(maxlen=_RECENT_WINDOW))

    def __post_init__(self) -> None:
        if not 0.0 <= self.margin < 1.0:
            raise ValueError(f"margin must be in [0, 1), got {self.margin!r}")
        if not 0.0 < self.c < 1.0:
            raise ValueError(f"c must be in (0, 1), got {self.c!r}")
        if not 0.0 < self.alpha < 1.0:
            raise ValueError(f"alpha must be in (0, 1), got {self.alpha!r}")
        if self.alpha_down is not None and not 0.0 < self.alpha_down < 1.0:
            raise ValueError(f"alpha_down must be in (0, 1), got {self.alpha_down!r}")
        if self.n_max < 1:
            raise ValueError(f"n_max must be at least 1, got {self.n_max!r}")

    def update(self, d: float) -> str:
        """Feed one scene's candidate-minus-baseline difference and return the state.

        ``d`` must be in ``[-1, 1]``. The returned string is ``CONTINUE`` while
        more scenes are needed, or the terminal decision once one is reached.
        """
        if self.decision is not None:
            return self.decision
        if not -1.0 <= d <= 1.0:
            raise ValueError(f"d must be in [-1, 1], got {d!r}")
        x = (d + 1.0) / 2.0
        m0 = (1.0 - self.margin) / 2.0
        mu = (0.5 + self.sum_x) / (self.n + 1)
        var = (0.25 + self.sum_dev) / (self.n + 1)
        gap_up = mu - m0
        gap_down = m0 - mu
        lam_up = min(max(gap_up / (var + gap_up**2), 0.0), self.c / m0)
        lam_down = min(max(gap_down / (var + gap_down**2), 0.0), self.c / (1.0 - m0))
        g_up = math.log1p(lam_up * (x - m0))
        g_down = math.log1p(-lam_down * (x - m0))
        self.log_up += g_up
        self.log_down += g_down
        self.recent_up.append(g_up)
        self.recent_down.append(g_down)
        self.sum_dev += (x - mu) ** 2
        self.sum_x += x
        self.n += 1
        self.decision = self._check()
        return self.decision or CONTINUE

    def _check(self) -> str | None:
        """Apply the stop rule to the current wallets and scene count."""
        up = self.log_up >= math.log(1.0 / self.alpha)
        down = self.log_down >= math.log(1.0 / (self.alpha_down or self.alpha))
        if up and down:
            return INCONCLUSIVE
        if up:
            return NOT_WORSE
        if down:
            return REGRESSED
        if self.n >= self.n_max:
            return INCONCLUSIVE
        return None

    def remaining_estimate(self) -> int | None:
        """A rough, unguaranteed estimate of scenes until a wallet crosses.

        Averages each wallet's log increments over the last ten scenes, takes
        the best positive projection across both wallets, and rounds up. Returns
        ``None`` once decided, before any scene, or when neither wallet grew.
        """
        if self.decision is not None or not self.recent_up:
            return None
        best: float | None = None
        for log_wallet, recent, alpha in (
            (self.log_up, self.recent_up, self.alpha),
            (self.log_down, self.recent_down, self.alpha_down or self.alpha),
        ):
            growth = sum(recent) / len(recent)
            if growth > 0.0:
                needed = (math.log(1.0 / alpha) - log_wallet) / growth
                best = needed if best is None else min(best, needed)
        return None if best is None else max(1, math.ceil(best))

    def to_dict(self) -> dict[str, Any]:
        """The complete state as JSON-safe data, deques converted to lists."""
        out = asdict(self)
        out["recent_up"] = list(self.recent_up)
        out["recent_down"] = list(self.recent_down)
        return out

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SequentialTest:
        """Rebuild a test from :meth:`to_dict` output, restoring recent windows."""
        values = dict(data)
        values["recent_up"] = deque(values["recent_up"], maxlen=_RECENT_WINDOW)
        values["recent_down"] = deque(values["recent_down"], maxlen=_RECENT_WINDOW)
        return cls(**values)


def _mean_attempts(attempts: Sequence[float], *, label: str) -> float:
    """Validate one scene's attempt scores and return their mean."""
    total = 0.0
    for value in attempts:
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"{label} attempt scores must be in [0, 1], got {value!r}")
        total += float(value)
    return total / len(attempts)


def scene_difference(
    baseline_attempts: Sequence[float],
    candidate_attempts: Sequence[float],
    *,
    higher_is_better: bool = True,
) -> float:
    """One scene's oriented difference: candidate mean minus baseline mean.

    Both sequences are the attempt scores for the same scene, each in ``[0, 1]``
    and with the same non-zero length. When lower is better (time, error) the
    sign is inverted so a positive difference always means the candidate is
    better. The result lies in ``[-1, 1]``.
    """
    if len(baseline_attempts) != len(candidate_attempts):
        raise ValueError(
            "baseline and candidate need the same number of attempts, got "
            f"{len(baseline_attempts)} and {len(candidate_attempts)}"
        )
    if not baseline_attempts:
        raise ValueError("a scene difference needs at least one attempt per version")
    baseline = _mean_attempts(baseline_attempts, label="baseline")
    candidate = _mean_attempts(candidate_attempts, label="candidate")
    diff = candidate - baseline
    return diff if higher_is_better else -diff


def shuffled_order(scene_ids: Sequence[str], seed: int) -> tuple[str, ...]:
    """A seeded shuffle of ``scene_ids``, leaving the input untouched.

    Scene ids must be unique: running the same scene twice as if it were two
    scenes is not a larger sample, so it is rejected rather than hidden by the
    shuffle.
    """
    scenes = list(scene_ids)
    if len(set(scenes)) != len(scenes):
        raise ValueError("scene ids must be unique")
    random.Random(seed).shuffle(scenes)
    return tuple(scenes)
