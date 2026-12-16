"""The regression gate: did a policy change get worse, where, and can we trust that?

`aegon-robots compare` reports an interval. This package turns one into a
decision by comparing that interval against a margin a team fixed before the
candidate ran. Four verdicts, and only one of them means "ship it":

- ``NOT_WORSE``: the whole interval is above ``-margin``.
- ``REGRESSED``: the whole interval is below ``-margin``, or a safety rubric
  lost a scene it used to pass.
- ``INCONCLUSIVE``: the interval straddles ``-margin``, or too few scenes were
  scored, or coverage is too low.
- ``NOT_COMPARABLE``: the two runs do not measure the same thing.

The margin is the point. A p-value answers "is there any difference", which a
small experiment almost never finds, and which says nothing about size. A gate
answers "is the difference smaller than the one we agreed to accept".

The logs stay the only source of truth: every command reads them and none
rewrites them.
"""

from __future__ import annotations

from aegon_robots_gate.adapter import RunLog, resolve_log
from aegon_robots_gate.comparability import Comparability, Finding, compare_runs
from aegon_robots_gate.config import GateConfig, RubricRule, load_config, parse_config
from aegon_robots_gate.decide import (
    EXIT_CODES,
    INCONCLUSIVE,
    NOT_COMPARABLE,
    NOT_WORSE,
    REGRESSED,
    Verdict,
    decide,
    exit_code,
    overall_status,
)
from aegon_robots_gate.groups import FailureGroup, GroupDelta, failures, group
from aegon_robots_gate.groups import compare as compare_groups
from aegon_robots_gate.regressions import (
    FailureCase,
    Regressions,
    collect,
    compare_suite,
    load_regressions,
    save_regressions,
)
from aegon_robots_gate.sequential import (
    SceneRecord,
    SequentialExperiment,
    load_scene_ids,
    load_scene_results,
    load_state,
    save_state,
)
from aegon_robots_gate.sequential_config import (
    SequentialConfig,
    SequentialRule,
    load_sequential_config,
    parse_sequential_config,
)
from aegon_robots_gate.sequential_report import (
    render_sequential_report,
    sequential_report,
    write_sequential_report,
)
from aegon_robots_gate.simulation import (
    HardCaseRow,
    SimulationParameters,
    SimulationReport,
    SimulationRow,
    render_simulation,
    simulate_sequential,
)

__all__ = [
    "EXIT_CODES",
    "INCONCLUSIVE",
    "NOT_COMPARABLE",
    "NOT_WORSE",
    "REGRESSED",
    "Comparability",
    "FailureCase",
    "FailureGroup",
    "Finding",
    "GateConfig",
    "GroupDelta",
    "HardCaseRow",
    "Regressions",
    "RubricRule",
    "RunLog",
    "SceneRecord",
    "SequentialConfig",
    "SequentialExperiment",
    "SequentialRule",
    "SimulationParameters",
    "SimulationReport",
    "SimulationRow",
    "Verdict",
    "collect",
    "compare_groups",
    "compare_runs",
    "compare_suite",
    "decide",
    "exit_code",
    "failures",
    "group",
    "load_config",
    "load_regressions",
    "load_scene_ids",
    "load_scene_results",
    "load_sequential_config",
    "load_state",
    "overall_status",
    "parse_config",
    "parse_sequential_config",
    "render_sequential_report",
    "render_simulation",
    "resolve_log",
    "save_regressions",
    "save_state",
    "sequential_report",
    "simulate_sequential",
    "write_sequential_report",
]
