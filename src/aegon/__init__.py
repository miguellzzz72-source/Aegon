"""Aegon — the Inspect AI for robotics.

An evaluation framework for VLA (vision-language-action) models. A benchmark is
defined once as a [`Task`][Aegon.task.Task] and run against any compatible
pairing of a [`Policy`][Aegon.policy.Policy] (the VLA) and an
[`Embodiment`][Aegon.embodiment.Embodiment] (a real robot or simulator).

The public API is everything exported here via ``__all__``. Anything not listed
(or prefixed with ``_``) is private and carries no stability guarantee.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("Aegon")
except PackageNotFoundError:  # pragma: no cover - only hit in a non-installed tree
    __version__ = "0.0.0+unknown"

from Aegon.embodiment import (
    Embodiment,
    EmbodimentBase,
    EmbodimentInfo,
)
from Aegon.eval import eval, eval_set
from Aegon.log import (
    EvalLog,
    EvalResults,
    EvalSpec,
    EvalStats,
    SceneResult,
    read_eval_log,
)
from Aegon.policy import Policy, PolicyBase, PolicyConfig, PolicyInfo
from Aegon.registry import embodiment, policy, registered, resolve, scorer, sink, task
from Aegon.rollout import TrialRecord
from Aegon.scene import Scene, Target
from Aegon.scorer import (
    Score,
    Scorer,
    episode_length,
    min_distance_to_goal,
    operator_scorer,
    reached_goal_state,
    success_at_end,
)
from Aegon.spaces import (
    ActionSemantics,
    Box,
    CameraSpec,
    ObservationSpace,
    StateField,
    StateSpec,
)
from Aegon.task import Epochs, Task
from Aegon.types import Action, ActionChunk, Observation, StepResult

# The public, stability-guaranteed API. Anything not listed here (or prefixed
# with ``_``) is private. Authoring a benchmark, policy, or embodiment should only
# need these names.
__all__ = [
    "Action",
    "ActionChunk",
    "ActionSemantics",
    "Box",
    "CameraSpec",
    "Embodiment",
    "EmbodimentBase",
    "EmbodimentInfo",
    "Epochs",
    "EvalLog",
    "EvalResults",
    "EvalSpec",
    "EvalStats",
    "Observation",
    "ObservationSpace",
    "Policy",
    "PolicyBase",
    "PolicyConfig",
    "PolicyInfo",
    "Scene",
    "SceneResult",
    "Score",
    "Scorer",
    "StateField",
    "StateSpec",
    "StepResult",
    "Target",
    "Task",
    "TrialRecord",
    "__version__",
    "embodiment",
    "episode_length",
    "eval",
    "eval_set",
    "min_distance_to_goal",
    "operator_scorer",
    "policy",
    "reached_goal_state",
    "read_eval_log",
    "registered",
    "resolve",
    "scorer",
    "sink",
    "success_at_end",
    "task",
]
