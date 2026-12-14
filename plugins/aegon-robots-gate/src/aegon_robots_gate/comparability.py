"""Whether two runs are comparable at all, and what a reader must know if they are.

An interval is only as good as the pairing it came from. Two runs that measured
different tasks, different scenes or a different reducer produced two unrelated
numbers, and no margin can rescue that. This module turns the question into
findings: ``block`` stops the gate, ``warning`` is something the reader must see,
``info`` is provenance to print.

Two findings are overridable, and only with a written reason: an embodiment or a
space change can be a deliberate re-rig that keeps the task identical. The rest
change what is being measured, so no reason makes them comparable.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from aegon_robots_gate.adapter import RunLog

BLOCK = "block"
WARNING = "warning"
INFO = "info"

#: Findings a team may accept with a written reason, because the task survives them.
OVERRIDABLE = frozenset({"embodiment", "action_space", "observation_space"})


@dataclass(frozen=True)
class Finding:
    """One comparability check's result: how serious it is, where, and why."""

    level: str
    field: str
    message: str

    @property
    def overridable(self) -> bool:
        """Whether a written reason can downgrade this finding to a warning."""
        return self.level == BLOCK and self.field in OVERRIDABLE


@dataclass(frozen=True)
class Comparability:
    """Every finding from comparing two runs, plus the reasons a team accepted some."""

    findings: tuple[Finding, ...] = ()
    overrides: Mapping[str, str] = field(default_factory=dict)

    @property
    def blocking(self) -> tuple[Finding, ...]:
        """The findings that stop the gate."""
        return tuple(finding for finding in self.findings if finding.level == BLOCK)

    @property
    def blocked(self) -> bool:
        """Whether anything makes the two runs incomparable."""
        return bool(self.blocking)

    @property
    def warnings(self) -> tuple[Finding, ...]:
        """Warnings and provenance, in the order the report prints them."""
        return tuple(finding for finding in self.findings if finding.level != BLOCK)


def _differs(field_name: str, baseline: Any, candidate: Any) -> Finding | None:
    if baseline == candidate:
        return None
    return Finding(BLOCK, field_name, f"{field_name} differs: {baseline!r} vs {candidate!r}")


def _soft(field_name: str, baseline: Any, candidate: Any) -> Finding | None:
    if baseline == candidate:
        return None
    return Finding(WARNING, field_name, f"{field_name} differs: {baseline!r} vs {candidate!r}")


def check_task(baseline: RunLog, candidate: RunLog) -> Finding | None:
    """A different task is a different measurement."""
    return _differs("task", baseline.log.eval.task, candidate.log.eval.task)


def check_benchmark(baseline: RunLog, candidate: RunLog) -> Finding | None:
    """A benchmark's name and version must match: versions are never pooled."""
    return _differs("benchmark", baseline.benchmark, candidate.benchmark)


def check_scenes(baseline: RunLog, candidate: RunLog) -> Finding | None:
    """The same scenes, or the metric averages over different worlds."""
    left = {sample.scene_id for sample in baseline.log.samples}
    right = {sample.scene_id for sample in candidate.log.samples}
    if left == right:
        return None
    missing = ", ".join(sorted(left - right)) or "(none)"
    added = ", ".join(sorted(right - left)) or "(none)"
    return Finding(BLOCK, "scenes", f"scene sets differ: missing {missing}; added {added}")


def _kinds(log: RunLog) -> dict[str, str]:
    """Each rubric's declared kind, for logs that record rubrics."""
    return {
        str(entry["name"]): str(entry.get("kind", ""))
        for entry in log.log.eval.rubrics
        if isinstance(entry, Mapping) and entry.get("name")
    }


def check_rubrics(baseline: RunLog, candidate: RunLog) -> Finding | None:
    """The same rubrics, judged the same way, or the metric is a different question."""
    left, right = set(baseline.rubrics()), set(candidate.rubrics())
    if left != right:
        missing = ", ".join(sorted(left - right)) or "(none)"
        added = ", ".join(sorted(right - left)) or "(none)"
        return Finding(BLOCK, "rubrics", f"rubrics differ: missing {missing}; added {added}")
    left_kinds, right_kinds = _kinds(baseline), _kinds(candidate)
    changed = {
        name: (left_kinds[name], right_kinds[name])
        for name in sorted(left_kinds)
        if name in right_kinds and left_kinds[name] != right_kinds[name]
    }
    if changed:
        detail = "; ".join(f"{name}: {a!r} vs {b!r}" for name, (a, b) in changed.items())
        return Finding(BLOCK, "rubrics", f"rubric kinds differ: {detail}")
    return None


def check_reducer(baseline: RunLog, candidate: RunLog) -> Finding | None:
    """A different epoch reducer reduces the same trials to a different number."""
    return _differs("reducer", baseline.log.eval.reducer, candidate.log.eval.reducer)


def _embodiment_info(log: RunLog) -> Mapping[str, Any]:
    info = log.log.eval.embodiment_info
    return info if isinstance(info, Mapping) else {}


def check_embodiment(baseline: RunLog, candidate: RunLog) -> Finding | None:
    """A different body is a different experiment, unless a reason says otherwise."""
    left, right = baseline.log.eval.embodiment, candidate.log.eval.embodiment
    if left == right:
        return None
    return Finding(BLOCK, "embodiment", f"embodiment differs: {left!r} vs {right!r}")


def check_spaces(baseline: RunLog, candidate: RunLog) -> Finding | None:
    """Action and observation spaces, when the logs record them.

    The builtin embodiments do not record their numeric spaces, so this check
    stays silent for them; an adapter that adds ``action_space`` or
    ``observation_space`` to ``embodiment_info`` gets the comparison.
    """
    for key in ("action_space", "observation_space"):
        left = _embodiment_info(baseline).get(key)
        right = _embodiment_info(candidate).get(key)
        if left is None and right is None:
            continue
        if left != right:
            return Finding(BLOCK, key, f"{key} differs: {left!r} vs {right!r}")
    return None


def check_time_budget(baseline: RunLog, candidate: RunLog) -> Finding | None:
    """A longer horizon can raise a success rate with no policy change at all."""
    for key in ("max_steps", "max_seconds"):
        finding = _soft(key, getattr(baseline.log.eval, key), getattr(candidate.log.eval, key))
        if finding is not None:
            return finding
    return None


def check_grader(baseline: RunLog, candidate: RunLog) -> Finding | None:
    """A different judge is a different measurement, but a re-judged baseline is allowed."""
    finding = _soft("grader", baseline.log.eval.grader, candidate.log.eval.grader)
    if finding is not None:
        return finding
    return _soft(
        "grader_config",
        dict(baseline.log.eval.grader_config),
        dict(candidate.log.eval.grader_config),
    )


def check_versions(baseline: RunLog, candidate: RunLog) -> Finding:
    """Both runs' exact versions, always printed: a gate is only as good as its provenance."""
    left, right = baseline.log.eval, candidate.log.eval
    return Finding(
        INFO,
        "versions",
        f"baseline {left.aegon_robots_version} @ {left.git_commit}; "
        f"candidate {right.aegon_robots_version} @ {right.git_commit}",
    )


def check_policy(baseline: RunLog, candidate: RunLog) -> Finding:
    """The policy is expected to differ; this is the record of how, not a problem."""
    left, right = baseline.log.eval, candidate.log.eval
    return Finding(
        INFO,
        "policy",
        f"baseline {left.policy} ({left.policy_checkpoint or 'no checkpoint'}); "
        f"candidate {right.policy} ({right.policy_checkpoint or 'no checkpoint'})",
    )


def check_unrecorded(baseline: RunLog, candidate: RunLog) -> Finding:
    """State what the log schema cannot compare, so a verdict is not read as wider than it is."""
    del baseline, candidate
    return Finding(
        INFO,
        "unrecorded",
        "guards and the action manager are not recorded in the eval log, so a change to "
        "either is invisible to this comparison; review the diff instead",
    )


#: One function per row of the comparability table, run in this order.
CHECKS = (
    check_task,
    check_benchmark,
    check_scenes,
    check_rubrics,
    check_reducer,
    check_embodiment,
    check_spaces,
    check_time_budget,
    check_grader,
    check_versions,
    check_policy,
    check_unrecorded,
)


def compare_runs(
    baseline: RunLog,
    candidate: RunLog,
    *,
    overrides: Mapping[str, str] | None = None,
) -> Comparability:
    """Run every comparability check, downgrading an overridable block to a warning.

    ``overrides`` maps a finding's field to the reason a team accepted it. The
    reason is printed in the report, so an override is a decision on the record
    rather than a silenced warning.
    """
    reasons = dict(overrides or {})
    findings: list[Finding] = []
    for check in CHECKS:
        finding = check(baseline, candidate)
        if finding is None:
            continue
        if finding.overridable and finding.field in reasons:
            finding = Finding(
                WARNING,
                finding.field,
                f"{finding.message} (accepted: {reasons[finding.field]})",
            )
        findings.append(finding)
    return Comparability(findings=tuple(findings), overrides=reasons)
