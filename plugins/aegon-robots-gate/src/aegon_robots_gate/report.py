"""The report: a verdict a person can act on, and JSON a machine can read.

The Markdown is ordered the way a decision is read: the verdict, then each
rubric's interval, then anything that makes the comparison weaker than it looks,
then the scenes that dropped with a path to their evidence, then the exact
versions of both runs. Nothing is summarised away: a reader who disagrees with
the verdict must be able to find the numbers behind it without searching.

The JSON carries the same content for CI and for a later dashboard.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from statistics import median
from typing import Any

from aegon_robots.errors import ConfigError
from aegon_robots_gate.adapter import RunLog
from aegon_robots_gate.comparability import BLOCK, INFO, WARNING, Comparability
from aegon_robots_gate.decide import NOT_COMPARABLE, Verdict, overall_status, worst_rubric
from aegon_robots_gate.regressions import CaseResult, Regressions, render_table

#: Bumped when the JSON's shape changes, so a consumer can refuse an unknown one.
SCHEMA = 1


def _ci_text(verdict: Verdict) -> str:
    if verdict.ci is None:
        return "n/a"
    return f"[{verdict.ci[0]:+.3f}, {verdict.ci[1]:+.3f}]"


def _delta_text(verdict: Verdict) -> str:
    return "n/a" if verdict.delta is None else f"{verdict.delta:+.3f}"


@dataclass(frozen=True)
class Report:
    """One gate run's verdict, its per-rubric detail, and the evidence behind it."""

    verdict: str
    rubrics: Mapping[str, Verdict]
    comparability: Comparability
    baseline: RunLog
    candidate: RunLog
    warnings: tuple[str, ...] = ()
    #: The rubric that earned the overall verdict; ``None`` when nothing was decided.
    worst: str | None = None
    #: Scene id to the number of trials the candidate recorded for it.
    trials: Mapping[str, int] = field(default_factory=dict)
    #: The regression suite this run was checked against, and how each case fared.
    regressions: Regressions | None = None
    regression_results: tuple[CaseResult, ...] = ()

    @property
    def suspect_trials(self) -> int:
        """The trial count below which a dropped scene is a suspect, not a proof."""
        counts = sorted(self.trials.values())
        return int(median(counts)) if counts else 0

    def to_dict(self) -> dict[str, Any]:
        """The report as JSON-safe data, with no formatting decisions baked in."""
        return {
            "schema": SCHEMA,
            "verdict": self.verdict,
            "worst_rubric": self.worst,
            "baseline": {"log": str(self.baseline.path), "run": asdict(self.baseline.log.eval)},
            "candidate": {
                "log": str(self.candidate.path),
                "run": asdict(self.candidate.log.eval),
            },
            "rubrics": {
                name: {
                    "status": verdict.status,
                    "reason": verdict.reason,
                    "delta": verdict.delta,
                    "ci": list(verdict.ci) if verdict.ci else None,
                    "coverage": verdict.coverage,
                    "scenes": verdict.scenes,
                    "dropped": list(verdict.dropped),
                }
                for name, verdict in self.rubrics.items()
            },
            "comparability": [
                {"level": finding.level, "field": finding.field, "message": finding.message}
                for finding in self.comparability.findings
            ],
            "regressions": (
                {
                    "version": self.regressions.version,
                    "cases": [result.to_dict() for result in self.regression_results],
                }
                if self.regressions is not None
                else None
            ),
            "warnings": list(self.warnings),
        }

    def _evidence_rows(self) -> list[str]:
        rows: list[str] = []
        seen: set[str] = set()
        for name, verdict in self.rubrics.items():
            for scene in verdict.dropped:
                if scene in seen:
                    continue
                seen.add(scene)
                evidence = self.candidate.record_evidence(scene)
                counts = self.trials.get(scene, 0)
                label = (
                    f" (suspect: {counts} trials, run median {self.suspect_trials})"
                    if counts < self.suspect_trials
                    else ""
                )
                parts: list[str] = []
                if evidence["record_ids"]:
                    parts.append(
                        "records " + ", ".join(f"`{rid}`" for rid in evidence["record_ids"])
                    )
                if evidence["record_dirs"]:
                    parts.append("folders " + ", ".join(f"`{d}`" for d in evidence["record_dirs"]))
                if evidence["files"]:
                    parts.append("files " + ", ".join(f"`{f}`" for f in evidence["files"]))
                delta = verdict.diffs.get(scene)
                delta_text = "n/a" if delta is None else f"{delta:+.3f}"
                rows.append(
                    f"| `{scene}` | {name} | {delta_text} | {counts} | "
                    f"{'; '.join(parts) or 'no record stored'}{label} |"
                )
        return rows

    def to_markdown(self) -> str:
        """The report as Markdown, in the order a decision is read."""
        lines = [
            "# Regression gate",
            "",
            f"**Verdict: {self.verdict}**"
            + (f" — rubric `{self.worst}`" if self.worst else " — the runs are not comparable"),
            "",
            "| Rubric | Verdict | Delta | CI | Scenes | Coverage |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for name, verdict in self.rubrics.items():
            lines.append(
                f"| `{name}` | {verdict.status} | {_delta_text(verdict)} | {_ci_text(verdict)} | "
                f"{verdict.scenes} | {verdict.coverage:.0%} |"
            )
        if not self.rubrics:
            lines.append("| (none) | NOT_COMPARABLE | n/a | n/a | 0 | 0% |")
        lines.append("")
        lines.extend(self._reason_lines())
        lines.extend(self._comparability_lines())
        lines.extend(self._evidence_lines())
        if self.regressions is not None:
            lines.extend(
                [
                    "## Regressions",
                    "",
                    render_table(self.regression_results, version=self.regressions.version),
                ]
            )
        lines.extend(self._runs_lines())
        if self.warnings:
            lines.extend(["## Warnings", ""])
            lines.extend(f"- {warning}" for warning in self.warnings)
            lines.append("")
        return "\n".join(lines)

    def _reason_lines(self) -> list[str]:
        # A rubric with an interval already explains itself in the table; one
        # without (a safety rule, too few scenes, an incomparable pair) does not.
        detailed = [
            f"- `{name}`: {verdict.reason}"
            for name, verdict in self.rubrics.items()
            if verdict.ci is None
        ]
        if not detailed:
            return []
        return ["## Why", "", *detailed, ""]

    def _comparability_lines(self) -> list[str]:
        if not self.comparability.findings:
            return []
        lines = ["## Comparability", ""]
        for finding in self.comparability.findings:
            marker = {BLOCK: "**block**", WARNING: "warning", INFO: "info"}[finding.level]
            lines.append(f"- {marker} {finding.field}: {finding.message}")
        lines.append("")
        return lines

    def _evidence_lines(self) -> list[str]:
        rows = self._evidence_rows()
        if not rows:
            return []
        return [
            "## Dropped scenes",
            "",
            "| Scene | Rubric | Delta | Trials | Evidence |",
            "| --- | --- | --- | --- | --- |",
            *rows,
            "",
        ]

    def _runs_lines(self) -> list[str]:
        left, right = self.baseline.log.eval, self.candidate.log.eval
        left_checkpoint = left.policy_checkpoint or "n/a"
        right_checkpoint = right.policy_checkpoint or "n/a"
        return [
            "## Runs",
            "",
            "| | Baseline | Candidate |",
            "| --- | --- | --- |",
            f"| log | `{self.baseline.path}` | `{self.candidate.path}` |",
            f"| task | {left.task} | {right.task} |",
            f"| policy | {left.policy} | {right.policy} |",
            f"| checkpoint | {left_checkpoint} | {right_checkpoint} |",
            f"| embodiment | {left.embodiment} | {right.embodiment} |",
            f"| version | {left.aegon_robots_version} | {right.aegon_robots_version} |",
            f"| git | {left.git_commit or 'n/a'} | {right.git_commit or 'n/a'} |",
            f"| created | {left.created} | {right.created} |",
            "",
        ]


def build_report(
    *,
    baseline: RunLog,
    candidate: RunLog,
    verdicts: Mapping[str, Verdict],
    comparability: Comparability,
    warnings: Sequence[str] = (),
    regressions: Regressions | None = None,
    regression_results: Sequence[CaseResult] = (),
) -> Report:
    """Assemble the report, forcing ``NOT_COMPARABLE`` when a check blocked the gate.

    A blocked comparison has no verdict to report: the numbers may look fine
    because they were never measuring the same thing.
    """
    if comparability.blocked:
        verdict, worst = NOT_COMPARABLE, None
    elif verdicts:
        verdict, worst = overall_status(verdicts), worst_rubric(verdicts)
    else:
        raise ConfigError("no rubric was decided and nothing blocked the gate")
    trials = {
        sample.scene_id: len(sample.epochs) for sample in candidate.log.samples if sample.epochs
    }
    return Report(
        verdict=verdict,
        rubrics=dict(verdicts),
        comparability=comparability,
        baseline=baseline,
        candidate=candidate,
        warnings=tuple(warnings),
        worst=worst,
        trials=trials,
        regressions=regressions,
        regression_results=tuple(regression_results),
    )


def write_markdown(report: Report, path: str | Path) -> Path:
    """Write the Markdown report to ``path``, creating its folder."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(report.to_markdown(), encoding="utf-8")
    return target
