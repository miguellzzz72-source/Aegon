"""Guard the public API surface against accidental growth/shrinkage.

If you intend to change the public API, update ``EXPECTED`` here and add a changelog
fragment in ``changelog.d/``. Everything not in ``aegon_robots.__all__`` (or prefixed ``_``) is
private and carries no stability guarantee.
"""

from __future__ import annotations

import aegon_robots

EXPECTED = {
    # evaluation + logs
    "eval",
    "eval_set",
    "generate_scene",
    "read_eval_log",
    "EvalLog",
    "EvalResults",
    "EvalSpec",
    "EvalStats",
    "SceneResult",
    "Record",
    "ChunkRecord",
    # record editors and analyzers
    "Annotation",
    "read_annotations",
    "AnnotatedLog",
    "Analysis",
    "Analyzer",
    "rescore",
    # benchmarks
    "Benchmark",
    "eval_benchmark",
    # paired comparison of two runs (plans 0090)
    "Comparison",
    "PairedDiffs",
    "compare_logs",
    "paired_diffs",
    "scores_by_scene",
    "scenes_needed",
    "scenes_to_reach",
    # sequential non-inferiority by betting
    "SequentialTest",
    "scene_difference",
    "shuffled_order",
    # policy adapters and tool libraries
    "PolicyAdapter",
    "ToolAdapter",
    "Tool",
    "ToolLibrary",
    "ToolResult",
    # tasks, scenes, scoring
    "Task",
    "TaskEnvelope",
    "Epochs",
    "Scene",
    "Rubric",
    "Target",
    "Scorer",
    "Score",
    "success_at_end",
    "episode_length",
    "min_distance_to_goal",
    "reached_goal_state",
    "operator_scorer",
    "operator_input",
    "is_affirmative_verdict",
    # judgement capture (plans 0049 and 0069)
    "Grader",
    "operator_grader",
    "vlm_grader",
    # the two swappable inputs
    "Policy",
    "PolicyBase",
    "PolicyInfo",
    "PolicyConfig",
    "Embodiment",
    "EmbodimentBase",
    "EmbodimentInfo",
    "HealthCheck",
    "HealthReport",
    "Readiness",
    # attended operator input
    "OperatorInput",
    "OperatorConsole",
    "OperatorSession",
    "ConsolePoll",
    "EndRequest",
    # types & spaces
    "ABSOLUTE_CONTROL_MODES",
    "Observation",
    "Action",
    "ActionChunk",
    "Termination",
    "DONE",
    "GIVE_UP",
    "OPERATOR_END",
    "StepResult",
    "Box",
    "ActionSemantics",
    "ObservationSpace",
    "CameraSpec",
    "StateField",
    "StateSpec",
    # registry decorators + resolution
    "task",
    "policy",
    "embodiment",
    "scorer",
    "grader",
    "sink",
    "registered",
    "resolve",
    # public submodules
    "defaults",
    # meta
    "__version__",
}


def test_public_api_snapshot() -> None:
    assert set(aegon_robots.__all__) == EXPECTED
    # __all__ must have no duplicates.
    assert len(aegon_robots.__all__) == len(set(aegon_robots.__all__))


def test_public_names_are_importable() -> None:
    for name in aegon_robots.__all__:
        assert hasattr(aegon_robots, name), f"{name} declared in __all__ but missing"
