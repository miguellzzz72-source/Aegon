"""Which kinds of failure grew: grouping a candidate's failures against the baseline's.

A single verdict says a run got worse. It does not say how. Grouping answers
that without a model: every failed trial falls into one bucket, named by the
rubric it missed, the reason it ended, and the guard that intervened. Comparing
the buckets of two runs then shows which kind of failure appeared and which
went away.

No classifier is involved, and none is needed for the question "what got worse".
A model may later suggest causes; that is a different claim, and it has to earn
its place by agreeing with people first.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from aegon_robots.log import EvalLog, SceneResult

#: The bucket a trial falls in when nothing about it is known.
UNKNOWN = "unknown"
#: The guard label for a trial no guard changed.
NO_GUARD = "none"
#: A trial failed unless it reached this score. A 0/1 rubric means "did not succeed".
DEFAULT_THRESHOLD = 1.0


def _parallel(values: tuple[Any, ...], index: int) -> Any:
    return values[index] if index < len(values) else None


def guard_labels(events: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    """The guards that changed this trial's action, in first-seen order.

    An approval event with ``modified`` set lists the guards that rewrote the
    proposal; a trial no guard touched has none. Reading the transcript is the
    only way to see a guard from a log, because the run configuration that names
    the configured guards is not part of the saved log.
    """
    labels: dict[str, None] = {}
    for event in events:
        if event.get("kind") != "approval":
            continue
        data = event.get("data")
        if not isinstance(data, Mapping) or not data.get("modified"):
            continue
        for entry in data.get("guards") or ():
            if isinstance(entry, Mapping):
                name = entry.get("guard")
                if isinstance(name, str) and name:
                    labels.setdefault(name, None)
    return tuple(labels)


@dataclass(frozen=True)
class Failure:
    """One trial that missed a rubric, with the three things that name its kind."""

    scene_id: str
    trial: int
    rubric: str
    termination: str
    guards: tuple[str, ...] = ()

    @property
    def guard(self) -> str:
        """The guard label for grouping: the guards joined, or ``none``."""
        return "+".join(self.guards) if self.guards else NO_GUARD

    @property
    def key(self) -> tuple[str, str, str]:
        """What makes two failures the same kind: rubric, ending and guard."""
        return (self.rubric, self.termination, self.guard)


def _missed(value: float, threshold: float, *, higher_is_better: bool) -> bool:
    return value < threshold if higher_is_better else value > threshold


def failures(
    log: EvalLog,
    *,
    rubric: str,
    threshold: float = DEFAULT_THRESHOLD,
    higher_is_better: bool = True,
) -> tuple[Failure, ...]:
    """Every trial of ``log`` that missed ``threshold`` on ``rubric``.

    ``threshold`` is the score a trial had to reach. It is explicit because the
    log does not say what a rubric's best possible score is: a 0/1 success
    rubric's threshold is 1.0, but an episode-length rubric's is a number only
    the team knows. Taking the run's own best instead would call a run that
    failed every scene a run with no failures, which is exactly backwards.

    An abstention is not a failure: the run has no verdict for that trial, and
    counting it as one would invent a failure the scorer never claimed.
    """
    found: list[Failure] = []
    for sample in log.samples:
        for index, epoch in enumerate(sample.epochs):
            value = epoch.get(rubric)
            if value is None or not _missed(value, threshold, higher_is_better=higher_is_better):
                continue
            events = _parallel(sample.events, index) or ()
            found.append(
                Failure(
                    scene_id=sample.scene_id,
                    trial=index,
                    rubric=rubric,
                    termination=_termination(sample, index),
                    guards=guard_labels(events),
                )
            )
    return tuple(found)


def _termination(sample: SceneResult, index: int) -> str:
    reason = _parallel(sample.termination_reasons, index)
    return reason if isinstance(reason, str) and reason else UNKNOWN


@dataclass(frozen=True)
class FailureGroup:
    """Every failure of one kind, with the scenes they came from."""

    rubric: str
    termination: str
    guard: str
    trials: int
    scenes: tuple[str, ...]

    @property
    def key(self) -> tuple[str, str, str]:
        """The grouping key, so two runs' groups can be matched up."""
        return (self.rubric, self.termination, self.guard)

    def label(self) -> str:
        """A one-line name for the group, in the order the key reads."""
        return f"{self.termination} | {self.guard}"


def group(
    log: EvalLog,
    *,
    rubric: str,
    threshold: float = DEFAULT_THRESHOLD,
    higher_is_better: bool = True,
) -> dict[tuple[str, str, str], FailureGroup]:
    """Bucket ``log``'s failures by rubric, termination reason and guard."""
    buckets: dict[tuple[str, str, str], tuple[list[str], int]] = {}
    for failure in failures(
        log, rubric=rubric, threshold=threshold, higher_is_better=higher_is_better
    ):
        scenes, trials = buckets.setdefault(failure.key, ([], 0))
        if failure.scene_id not in scenes:
            scenes.append(failure.scene_id)
        buckets[failure.key] = (scenes, trials + 1)
    return {
        key: FailureGroup(
            rubric=key[0],
            termination=key[1],
            guard=key[2],
            trials=trials,
            scenes=tuple(sorted(scenes)),
        )
        for key, (scenes, trials) in buckets.items()
    }


@dataclass(frozen=True)
class GroupDelta:
    """One group's count in each run, and whether it grew, shrank or appeared."""

    group: FailureGroup
    baseline: int
    candidate: int

    @property
    def delta(self) -> int:
        """How many more trials of this kind the candidate failed."""
        return self.candidate - self.baseline

    @property
    def status(self) -> str:
        """``grew``, ``shrank``, ``new``, ``gone`` or ``same``."""
        if self.baseline == 0:
            return "new"
        if self.candidate == 0:
            return "gone"
        if self.delta > 0:
            return "grew"
        return "shrank" if self.delta < 0 else "same"

    def to_dict(self) -> dict[str, Any]:
        """The delta as JSON-safe data."""
        return {
            "rubric": self.group.rubric,
            "termination": self.group.termination,
            "guard": self.group.guard,
            "baseline": self.baseline,
            "candidate": self.candidate,
            "delta": self.delta,
            "status": self.status,
            "scenes": list(self.group.scenes),
        }


def compare(
    baseline: EvalLog,
    candidate: EvalLog,
    *,
    rubric: str,
    threshold: float = DEFAULT_THRESHOLD,
    higher_is_better: bool = True,
) -> tuple[GroupDelta, ...]:
    """Match two runs' failure groups up, worst growth first.

    Groups that only one run has still appear: a kind of failure that vanished
    is as much news as one that appeared, and hiding it would make a fix
    invisible.
    """
    left = group(baseline, rubric=rubric, threshold=threshold, higher_is_better=higher_is_better)
    right = group(candidate, rubric=rubric, threshold=threshold, higher_is_better=higher_is_better)
    deltas: list[GroupDelta] = []
    for key, member in right.items():
        deltas.append(
            GroupDelta(
                group=member,
                baseline=left[key].trials if key in left else 0,
                candidate=member.trials,
            )
        )
    for key, member in left.items():
        if key not in right:
            deltas.append(GroupDelta(group=member, baseline=member.trials, candidate=0))
    return tuple(sorted(deltas, key=lambda delta: (-delta.delta, delta.group.label())))


def render_table(deltas: Sequence[GroupDelta]) -> str:
    """The groups as a Markdown table, largest growth first."""
    if not deltas:
        return "no failures in either run\n"
    lines = [
        "| Change | Group | Baseline | Candidate | Delta | Scenes |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for delta in deltas:
        scenes = ", ".join(delta.group.scenes[:5]) or "(none)"
        if len(delta.group.scenes) > 5:
            scenes += f", +{len(delta.group.scenes) - 5} more"
        lines.append(
            f"| {delta.status} | `{delta.group.label()}` | {delta.baseline} | "
            f"{delta.candidate} | {delta.delta:+d} | {scenes} |"
        )
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class FailureReport:
    """The grouping for one rubric, ready to print or serialize."""

    rubric: str
    deltas: tuple[GroupDelta, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        """The grouping as JSON-safe data."""
        return {"rubric": self.rubric, "groups": [delta.to_dict() for delta in self.deltas]}
