"""The guide's step 9 report for a sequential non-inferiority test.

The JSON carries the state, scene count, parameters, both wallets as multiples
of the initial capital, every metric's status and the scenes that dropped. The
Markdown renders the same facts in reading order and keeps the two caveats in
front of the reader: the remaining-scenes estimate is a heuristic, and early
stopping makes a naive mean difference look stronger than it is.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from aegon_robots.sequential import CONTINUE, INCONCLUSIVE, NOT_WORSE, REGRESSED
from aegon_robots_gate.sequential import SCHEMA, SequentialExperiment

_EARLY_STOP_CAVEAT = (
    "Early stopping can bias a naive mean difference estimate; use the wallets "
    "and the decision, not a naive effect estimate."
)
_REMAINING_CAVEAT = "The remaining-scenes estimate is a heuristic, without a guarantee."


def _number_text(value: float) -> str:
    return f"{value:g}"


def _remaining_text(value: object) -> str:
    return "n/a" if value is None else f"about {value} scenes"


def sequential_report(
    experiment: SequentialExperiment, *, warnings: Sequence[str] = ()
) -> dict[str, Any]:
    """The step 9 report as JSON-safe data."""
    metrics: dict[str, Any] = {}
    wallets: dict[str, dict[str, float]] = {}
    for name, rule in experiment.config.rules.items():
        if name in experiment.tests:
            test = experiment.tests[name]
            wallet_up = math.exp(test.log_up)
            wallet_down = math.exp(test.log_down)
            wallets[name] = {"not_worse": wallet_up, "regressed": wallet_down}
            metrics[name] = {
                "kind": "betting",
                "status": test.decision or CONTINUE,
                "scenes": test.n,
                "margin": rule.margin,
                "higher_is_better": rule.higher_is_better,
                "alpha": test.alpha,
                "alpha_down": test.alpha_down or test.alpha,
                "wallet_not_worse": wallet_up,
                "wallet_regressed": wallet_down,
                "remaining_estimate": test.remaining_estimate(),
            }
        else:
            required = rule.safety_scenes or 0
            checked = experiment.safety_checked.get(name, 0)
            failed = any(name in record.safety_failures for record in experiment.records)
            if failed:
                status = REGRESSED
            elif checked >= required:
                status = NOT_WORSE
            elif experiment.decision is not None:
                status = INCONCLUSIVE
            else:
                status = CONTINUE
            safety_remaining = (
                max(1, required - checked)
                if experiment.decision is None and checked < required
                else None
            )
            metrics[name] = {
                "kind": "safety",
                "status": status,
                "scenes": checked,
                "required_scenes": required,
                "tolerable_failure_rate": rule.tolerable_failure_rate,
                "margin": rule.margin,
                "alpha": None,
                "alpha_down": None,
                "remaining_estimate": safety_remaining,
            }
    dropped: list[dict[str, Any]] = []
    for record in experiment.records:
        for name in experiment.config.rules:
            diff = record.differences[name]
            if diff < 0.0:
                dropped.append(
                    {
                        "scene": record.scene,
                        "metric": name,
                        "difference": diff,
                        "safety_failure": name in record.safety_failures,
                    }
                )
    remaining = experiment.remaining_estimate()
    notes = list(warnings)
    caveats = [_EARLY_STOP_CAVEAT]
    if remaining is not None:
        notes.append(_REMAINING_CAVEAT)
        caveats.append(_REMAINING_CAVEAT)
    scope = (
        "This decision applies only to the scene set used, not to scene types or "
        "failure modes it did not measure."
    )
    return {
        "schema": SCHEMA,
        "status": experiment.status,
        "n": len(experiment.records),
        "margin": experiment.config.margin,
        "alpha": experiment.config.alpha,
        "budget": experiment.config.n_max,
        "seed": experiment.config.seed,
        "c": experiment.config.c,
        "wallets": wallets,
        "remaining_estimate": remaining,
        "reason": experiment.reason,
        "metrics": metrics,
        "scenes_with_drop": dropped,
        "scope": scope,
        "warnings": notes,
        "caveats": caveats,
    }


def render_sequential_report(report: Mapping[str, Any]) -> str:
    """Render a sequential report as Markdown in the order the guide lists."""
    state = report["status"]
    reason = report.get("reason") or ""
    lines = [
        "# Sequential non-inferiority test",
        "",
        f"**State: {state}**" + (f": {reason}" if reason else ""),
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| Scenes run | {report['n']} |",
        f"| Margin | {_number_text(report['margin'])} |",
        f"| Alpha | {_number_text(report['alpha'])} |",
        f"| Budget | {report['budget']} scenes |",
        f"| Seed | {report['seed']} |",
        f"| C | {_number_text(report['c'])} |",
        f"| Remaining estimate | {_remaining_text(report.get('remaining_estimate'))} |",
        "",
    ]
    metrics = report.get("metrics", {})
    betting = [(name, entry) for name, entry in metrics.items() if entry["kind"] == "betting"]
    if betting:
        lines.extend(
            [
                "## Metrics",
                "",
                "| Metric | State | Scenes | Margin | Alpha | Alpha down | "
                "Wallet NOT_WORSE | Wallet REGRESSED | Remaining |",
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for name, entry in betting:
            lines.append(
                f"| `{name}` | {entry['status']} | {entry['scenes']} | "
                f"{_number_text(entry['margin'])} | {_number_text(entry['alpha'])} | "
                f"{_number_text(entry['alpha_down'])} | "
                f"{entry['wallet_not_worse']:.3f}x | {entry['wallet_regressed']:.3f}x | "
                f"{_remaining_text(entry.get('remaining_estimate'))} |"
            )
        lines.append("")
    safety = [(name, entry) for name, entry in metrics.items() if entry["kind"] == "safety"]
    if safety:
        lines.extend(
            [
                "## Safety metrics",
                "",
                "| Metric | State | Scenes checked | Required | Tolerable failure rate |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for name, entry in safety:
            rate = entry.get("tolerable_failure_rate")
            lines.append(
                f"| `{name}` | {entry['status']} | {entry['scenes']} | "
                f"{entry['required_scenes']} | "
                f"{'n/a' if rate is None else _number_text(rate)} |"
            )
        lines.append("")
    dropped = report.get("scenes_with_drop", [])
    lines.extend(["## Scenes with a drop", ""])
    if dropped:
        lines.extend(
            [
                "| Scene | Metric | Difference | Safety failure |",
                "| --- | --- | --- | --- |",
            ]
        )
        for row in dropped:
            lines.append(
                f"| `{row['scene']}` | `{row['metric']}` | {row['difference']:+.3f} | "
                f"{'yes' if row['safety_failure'] else 'no'} |"
            )
    else:
        lines.append("No scene scored below the baseline for any metric.")
    lines.append("")
    if report.get("warnings"):
        lines.extend(["## Warnings", ""])
        lines.extend(f"- {warning}" for warning in report["warnings"])
        lines.append("")
    lines.extend(
        [
            _EARLY_STOP_CAVEAT,
            "",
            str(
                report.get(
                    "scope",
                    "This decision applies only to the scene set used, not to scene "
                    "types or failure modes it did not measure.",
                )
            ),
            "",
        ]
    )
    return "\n".join(lines)


def write_sequential_report(report: Mapping[str, Any], path: str | Path) -> Path:
    """Write the Markdown sequential report to ``path``, creating its folder."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_sequential_report(report), encoding="utf-8")
    return target
