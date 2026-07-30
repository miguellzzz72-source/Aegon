"""Aegon Robots error taxonomy.

The split below resolves the "fail fast vs never-crash-overnight" tension:

- [`ConfigError`][aegon_robots.errors.ConfigError] /
[`CompatibilityError`][aegon_robots.errors.CompatibilityError] are raised *before* any
  rollout — bad configuration should fail loudly and immediately.
- [`PolicyError`][aegon_robots.errors.PolicyError] is recorded as a failed trial; whether it
aborts the eval
  is governed by ``fail_on_error`` (Inspect semantics).
- [`EmbodimentFault`][aegon_robots.errors.EmbodimentFault] and
[`SafetyAbort`][aegon_robots.errors.SafetyAbort] *always* halt the eval
  regardless of ``fail_on_error`` — a faulted or unsafe robot must never
  auto-advance to the next scene unattended.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aegon_robots.rollout import TrialRecord


class _CancelledTrial(KeyboardInterrupt):
    """Ctrl-C during a trial, carrying the partial record (mirrors exc.record)."""

    def __init__(self, message: str, record: TrialRecord) -> None:
        super().__init__(message)
        self.record = record


class AegonRobotsError(Exception):
    """Base class for all Aegon Robots errors.

    When an error is raised from inside a running trial, the rollout engine
    attaches the partial [`TrialRecord`][aegon_robots.rollout.TrialRecord] — the
    steps walked and the transcript events up to the failure — as ``record``,
    so the orchestrator can preserve it in logs. ``record`` is ``None`` for
    errors raised outside a rollout (configuration, compatibility, ...).
    """

    record: TrialRecord | None = None


class ConfigError(AegonRobotsError):
    """Invalid task / policy / embodiment configuration. Fail fast."""


class CompatibilityError(AegonRobotsError):
    """A policy and embodiment are not compatible. Fail fast, before any rollout."""


class PolicyError(AegonRobotsError):
    """The policy raised during inference. Recorded as a failed trial.

    Connection-level failures carry a remediation hint in the message.
    """


class EmbodimentFault(AegonRobotsError):
    """The embodiment/robot faulted. Always halts the eval and requires a human."""


class SafetyAbort(AegonRobotsError):
    """An approver vetoed an action / e-stop. Always halts the eval."""
