"""Aegon Robots — the Inspect AI for robotics.

An evaluation framework for VLA (vision-language-action) models. A benchmark is
defined once as a [`Task`][aegon_robots.task.Task] and run against any compatible
pairing of a [`Policy`][aegon_robots.policy.Policy] (the VLA) and an
[`Embodiment`][aegon_robots.embodiment.Embodiment] (a real robot or simulator).

The public API is every name and public submodule exported here via ``__all__``.
Anything not listed (or prefixed with ``_``) is private and carries no stability
guarantee.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("aegon_robots")
except PackageNotFoundError:  # pragma: no cover - only hit in a non-installed tree
    __version__ = "0.0.0+unknown"

from aegon_robots import defaults
from aegon_robots.analyzer import Analysis, Analyzer, AnnotatedLog, rescore
from aegon_robots.annotation import Annotation, read_annotations
from aegon_robots.benchmark import Benchmark, eval_benchmark
from aegon_robots.console import ConsolePoll, EndRequest, OperatorConsole, OperatorInput
from aegon_robots.embodiment import (
    Embodiment,
    EmbodimentBase,
    EmbodimentInfo,
    HealthCheck,
    HealthReport,
    Readiness,
)
from aegon_robots.eval import eval, eval_set
from aegon_robots.evidence import (
    Comparison,
    PairedDiffs,
    compare_logs,
    paired_diffs,
    scenes_needed,
    scenes_to_reach,
    scores_by_scene,
)
from aegon_robots.grader import Grader, operator_grader, vlm_grader
from aegon_robots.log import (
    EvalLog,
    EvalResults,
    EvalSpec,
    EvalStats,
    SceneResult,
    read_eval_log,
)
from aegon_robots.policy import Policy, PolicyBase, PolicyConfig, PolicyInfo
from aegon_robots.policy_adapter import PolicyAdapter, ToolAdapter
from aegon_robots.registry import (
    embodiment,
    grader,
    operator_input,
    policy,
    registered,
    resolve,
    scorer,
    sink,
    task,
)
from aegon_robots.rollout import ChunkRecord, Record
from aegon_robots.rubric import Rubric
from aegon_robots.scene import Scene, Target
from aegon_robots.scorer import (
    Score,
    Scorer,
    episode_length,
    is_affirmative_verdict,
    min_distance_to_goal,
    operator_scorer,
    reached_goal_state,
    success_at_end,
)
from aegon_robots.sequential import SequentialTest, scene_difference, shuffled_order
from aegon_robots.session import OperatorSession
from aegon_robots.spaces import (
    ABSOLUTE_CONTROL_MODES,
    ActionSemantics,
    Box,
    CameraSpec,
    ObservationSpace,
    StateField,
    StateSpec,
)
from aegon_robots.task import Epochs, Task, TaskEnvelope
from aegon_robots.taskgen import generate_scene
from aegon_robots.tools import Tool, ToolLibrary, ToolResult
from aegon_robots.types import (
    DONE,
    GIVE_UP,
    OPERATOR_END,
    Action,
    ActionChunk,
    Observation,
    StepResult,
    Termination,
)

# The public, stability-guaranteed API. Anything not listed here (or prefixed
# with ``_``) is private. Authoring a benchmark, policy, or embodiment should only
# need these names.
__all__ = [
    "ABSOLUTE_CONTROL_MODES",
    "DONE",
    "GIVE_UP",
    "OPERATOR_END",
    "Action",
    "ActionChunk",
    "ActionSemantics",
    "Analysis",
    "Analyzer",
    "AnnotatedLog",
    "Annotation",
    "Benchmark",
    "Box",
    "CameraSpec",
    "ChunkRecord",
    "Comparison",
    "ConsolePoll",
    "Embodiment",
    "EmbodimentBase",
    "EmbodimentInfo",
    "EndRequest",
    "Epochs",
    "EvalLog",
    "EvalResults",
    "EvalSpec",
    "EvalStats",
    "Grader",
    "HealthCheck",
    "HealthReport",
    "Observation",
    "ObservationSpace",
    "OperatorConsole",
    "OperatorInput",
    "OperatorSession",
    "PairedDiffs",
    "Policy",
    "PolicyAdapter",
    "PolicyBase",
    "PolicyConfig",
    "PolicyInfo",
    "Readiness",
    "Record",
    "Rubric",
    "Scene",
    "SceneResult",
    "Score",
    "Scorer",
    "SequentialTest",
    "StateField",
    "StateSpec",
    "StepResult",
    "Target",
    "Task",
    "TaskEnvelope",
    "Termination",
    "Tool",
    "ToolAdapter",
    "ToolLibrary",
    "ToolResult",
    "__version__",
    "compare_logs",
    "defaults",
    "embodiment",
    "episode_length",
    "eval",
    "eval_benchmark",
    "eval_set",
    "generate_scene",
    "grader",
    "is_affirmative_verdict",
    "min_distance_to_goal",
    "operator_grader",
    "operator_input",
    "operator_scorer",
    "paired_diffs",
    "policy",
    "reached_goal_state",
    "read_annotations",
    "read_eval_log",
    "registered",
    "rescore",
    "resolve",
    "scene_difference",
    "scenes_needed",
    "scenes_to_reach",
    "scorer",
    "scores_by_scene",
    "shuffled_order",
    "sink",
    "success_at_end",
    "task",
    "vlm_grader",
]
