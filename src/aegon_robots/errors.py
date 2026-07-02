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


class AegonRobotsError(Exception):
    """Base class for all Aegon Robots errors."""


class ConfigError(AegonRobotsError):
    """Invalid task / policy / embodiment configuration. Fail fast."""


class CompatibilityError(AegonRobotsError):
    """A policy and embodiment are not compatible. Fail fast, before any rollout."""


class PolicyError(AegonRobotsError):
    """The policy raised during inference. Recorded as a failed trial."""


class EmbodimentFault(AegonRobotsError):
    """The embodiment/robot faulted. Always halts the eval and requires a human."""


class SafetyAbort(AegonRobotsError):
    """An approver vetoed an action / e-stop. Always halts the eval."""
