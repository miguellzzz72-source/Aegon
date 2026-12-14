"""The ``failures`` analyzer: failure grouping through the framework's analyzer path.

`aegon-robots analyze failures BASELINE.json CANDIDATE.json` runs this. It exists
so the grouping composes with the rest of the analysis surface (and with a
plugin's own analyzers) instead of living only behind the gate's command. The
gate's own `groups` subcommand is the richer view; this is the composable one.
"""

from __future__ import annotations

from collections.abc import Sequence

from aegon_robots.analyzer import Analysis, AnnotatedLog
from aegon_robots.errors import ConfigError
from aegon_robots.evidence import rubric_names
from aegon_robots_gate.groups import compare, render_table


class FailureGroupsAnalyzer:
    """Two runs' failure groups, matched up, for every rubric they share."""

    name = "failures"

    def analyze(self, logs: Sequence[AnnotatedLog]) -> Analysis:
        """Group both runs' failures and report which kinds grew.

        Exactly two logs are required: grouping is a comparison, and one run on
        its own has nothing to grow against.
        """
        if len(logs) != 2:
            raise ConfigError(
                f"the failures analyzer compares exactly 2 logs (baseline, candidate), "
                f"got {len(logs)}"
            )
        baseline, candidate = logs
        shared = [
            name for name in rubric_names(baseline.log) if name in rubric_names(candidate.log)
        ]
        sections: list[str] = []
        data: dict[str, object] = {}
        for rubric in shared:
            deltas = compare(baseline.log, candidate.log, rubric=rubric)
            sections.append(f"## {rubric}\n\n{render_table(deltas)}")
            data[rubric] = [delta.to_dict() for delta in deltas]
        if not sections:
            raise ConfigError("the two logs share no rubric, so there is nothing to group")
        return Analysis(
            name=self.name,
            text="\n".join(sections),
            data={"groups": data},
        )


def failures_analyzer() -> FailureGroupsAnalyzer:
    """Factory for the ``aegon_robots.analyzers`` entry point."""
    return FailureGroupsAnalyzer()
