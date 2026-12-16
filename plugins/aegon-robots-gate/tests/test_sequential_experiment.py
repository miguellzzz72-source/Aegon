"""The sequential experiment: seeded order, per-scene updates, decisions, state."""

from __future__ import annotations

import json

import pytest

from aegon_robots.errors import ConfigError
from aegon_robots.sequential import CONTINUE, INCONCLUSIVE, NOT_WORSE, REGRESSED
from aegon_robots_gate.sequential import SequentialExperiment
from aegon_robots_gate.sequential_config import SequentialConfig, parse_sequential_config

SINGLE = """
[sequential]
margin = 0.10
n_max = 120
seed = 7

[rubrics.success]
"""


def config(text: str = SINGLE) -> SequentialConfig:
    return parse_sequential_config(text)


def scenes(count: int) -> tuple[str, ...]:
    return tuple(f"scene-{index}" for index in range(count))


def equal(value: float = 1.0, metric: str = "success") -> dict[str, object]:
    return {metric: {"baseline": value, "candidate": value}}


def drop_to_zero(metric: str = "success") -> dict[str, object]:
    return {metric: {"baseline": 1.0, "candidate": 0.0}}


def results_for_diff(diff: float) -> dict[str, object]:
    if diff < 0:
        return {"success": {"baseline": 1.0, "candidate": 0.0}}
    if diff > 0:
        return {"success": {"baseline": 0.0, "candidate": 1.0}}
    return {"success": {"baseline": 1.0, "candidate": 1.0}}


def record(experiment: SequentialExperiment, results: dict[str, object]) -> str:
    scene = experiment.next_scene
    assert scene is not None
    return experiment.record_scene(scene, results)


def next_scene(experiment: SequentialExperiment) -> str:
    scene = experiment.next_scene
    assert scene is not None
    return scene


def feed_zeros(experiment: SequentialExperiment, count: int) -> None:
    for _ in range(count):
        record(experiment, equal())


# -- start: seeded order, alternating versions, wallets ----------------------


def test_start_shuffles_with_the_saved_seed_and_alternates_first_version() -> None:
    experiment = SequentialExperiment.start(config(), scenes(20))
    saved_seed = json.loads(json.dumps(experiment.to_dict()))["config"]["seed"]
    assert saved_seed == 7
    order = [scene for scene, _ in experiment.order]
    again = [scene for scene, _ in SequentialExperiment.start(config(), scenes(20)).order]
    assert sorted(order) == sorted(scenes(20))
    assert order == again
    assert [first for _, first in experiment.order] == [
        "baseline" if index % 2 == 0 else "candidate" for index in range(20)
    ]
    assert experiment.status == CONTINUE
    assert experiment.next_scene == order[0]
    assert experiment.next_first == "baseline"


def test_start_changes_order_with_the_seed() -> None:
    other = SINGLE.replace("seed = 7", "seed = 99")
    first = [scene for scene, _ in SequentialExperiment.start(config(), scenes(20)).order]
    second = [scene for scene, _ in SequentialExperiment.start(config(other), scenes(20)).order]
    assert first != second


def test_start_rejects_empty_and_duplicate_scenes() -> None:
    with pytest.raises(ConfigError, match="at least one scene"):
        SequentialExperiment.start(config(), ())
    with pytest.raises(ConfigError, match="unique"):
        SequentialExperiment.start(config(), ("a", "b", "a"))


def test_multiple_wallet_metrics_split_the_down_alpha() -> None:
    text = """
[sequential]
margin = 0.10
alpha = 0.10
seed = 1

[rubrics.first]

[rubrics.second]
margin = 0.20

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 0.05
"""
    experiment = SequentialExperiment.start(config(text), scenes(4))
    assert set(experiment.tests) == {"first", "second"}
    assert experiment.tests["first"].alpha == 0.10
    assert experiment.tests["first"].alpha_down == pytest.approx(0.05)
    assert experiment.tests["second"].alpha_down == pytest.approx(0.05)
    assert experiment.safety_checked == {"safe": 0}


def test_a_safety_only_experiment_has_no_wallet_and_no_alpha_down() -> None:
    text = """
[sequential]
margin = 0.10
seed = 1

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 1.0
"""
    experiment = SequentialExperiment.start(config(text), scenes(4))
    assert experiment.tests == {}
    assert experiment.safety_checked == {"safe": 0}


# -- recording scenes ---------------------------------------------------------


def test_record_scene_stores_means_and_uses_the_oriented_difference() -> None:
    experiment = SequentialExperiment.start(config(), scenes(2))
    scene = next_scene(experiment)
    status = experiment.record_scene(
        scene,
        {"success": {"baseline": [1.0, 0.0, 1.0, 0.0], "candidate": [1.0, 1.0, 1.0, 0.0]}},
    )
    assert status == CONTINUE
    assert experiment.next_scene == experiment.order[1][0]
    assert experiment.next_first == "candidate"
    saved = experiment.records[0]
    assert saved.scene == scene
    assert saved.first == "baseline"
    assert saved.baseline["success"] == pytest.approx(0.5)
    assert saved.candidate["success"] == pytest.approx(0.75)
    assert saved.differences["success"] == pytest.approx(0.25)
    assert experiment.tests["success"].n == 1


def test_lower_is_better_inverts_the_scene_difference() -> None:
    text = """
[sequential]
margin = 0.10
seed = 0

[rubrics.latency]
higher_is_better = false
"""
    experiment = SequentialExperiment.start(config(text), ("a",))
    experiment.record_scene("a", {"latency": {"baseline": [0.2, 0.2], "candidate": [0.1, 0.1]}})
    assert experiment.records[0].differences["latency"] == pytest.approx(0.1)


def test_record_scene_rejects_an_unexpected_scene_without_changing_state() -> None:
    experiment = SequentialExperiment.start(config(), scenes(3))
    first = next_scene(experiment)
    with pytest.raises(ConfigError, match="next scene is"):
        experiment.record_scene("scene-unknown", equal())
    assert experiment.records == []
    assert experiment.tests["success"].n == 0
    experiment.record_scene(first, equal())
    assert len(experiment.records) == 1


def test_record_scene_requires_every_metric_and_no_others() -> None:
    experiment = SequentialExperiment.start(config(), scenes(2))
    scene = next_scene(experiment)
    with pytest.raises(ConfigError, match="missing success"):
        experiment.record_scene(scene, {"other": {"baseline": 1.0, "candidate": 1.0}})
    with pytest.raises(ConfigError, match="unknown other"):
        experiment.record_scene(
            scene,
            {
                "success": {"baseline": 1.0, "candidate": 1.0},
                "other": {"baseline": 1.0, "candidate": 1.0},
            },
        )
    assert experiment.records == []


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (1.0, "must map baseline and candidate"),
        ({"baseline": 1.0}, "needs exactly baseline and candidate"),
        (
            {"baseline": 1.0, "candidate": 1.0, "extra": 1.0},
            "needs exactly baseline and candidate",
        ),
    ],
)
def test_record_scene_validates_the_metric_entry(raw: object, message: str) -> None:
    experiment = SequentialExperiment.start(config(), scenes(2))
    with pytest.raises(ConfigError, match=message):
        experiment.record_scene(next_scene(experiment), {"success": raw})


@pytest.mark.parametrize(
    ("value", "message"),
    [
        (True, "must be a number or a list of attempts"),
        ("1.0", "must be a number or a list of attempts"),
        ([], "attempts must not be empty"),
        (["1.0"], "attempts must be numbers"),
        ([True], "attempts must be numbers"),
        ([-0.1], "scores must be in"),
        ([1.5], "scores must be in"),
        (float("nan"), "scores must be in"),
    ],
)
def test_record_scene_validates_scores(value: object, message: str) -> None:
    experiment = SequentialExperiment.start(config(), scenes(2))
    scene = next_scene(experiment)
    with pytest.raises(ConfigError, match=message):
        experiment.record_scene(scene, {"success": {"baseline": value, "candidate": 1.0}})


def test_mismatched_attempt_counts_are_rejected() -> None:
    experiment = SequentialExperiment.start(config(), scenes(2))
    scene = next_scene(experiment)
    with pytest.raises(ConfigError, match="same number of attempts"):
        experiment.record_scene(scene, {"success": {"baseline": [1.0], "candidate": [1.0, 0.0]}})


def test_a_missing_wallet_in_a_hand_built_state_is_reported() -> None:
    experiment = SequentialExperiment.start(config(), scenes(2))
    del experiment.tests["success"]
    with pytest.raises(ConfigError, match="missing the wallet"):
        experiment.record_scene(next_scene(experiment), equal())


def test_a_bad_later_metric_leaves_earlier_wallets_untouched() -> None:
    text = """
[sequential]
margin = 0.10
seed = 1

[rubrics.first]

[rubrics.second]
"""
    experiment = SequentialExperiment.start(config(text), scenes(2))
    scene = next_scene(experiment)
    results: dict[str, object] = {
        "first": {"baseline": 1.0, "candidate": 1.0},
        "second": {"baseline": 1.0, "candidate": 2.0},
    }
    with pytest.raises(ConfigError, match="scores must be in"):
        experiment.record_scene(scene, results)
    assert experiment.records == []
    assert experiment.tests["first"].n == 0
    assert experiment.tests["second"].n == 0


# -- decisions ---------------------------------------------------------------


def test_layer_metric_reaches_not_worse_and_ignores_extra_scenes() -> None:
    experiment = SequentialExperiment.start(config(), scenes(120))
    while experiment.decision is None:
        record(experiment, equal())
    assert experiment.decision == NOT_WORSE
    assert experiment.tests["success"].n == 58
    assert "all metrics reached NOT_WORSE" in experiment.reason
    assert experiment.next_scene is None
    assert experiment.next_first is None
    assert experiment.remaining_estimate() is None
    before = experiment.to_dict()
    assert experiment.record_scene("anything", drop_to_zero()) == NOT_WORSE
    assert experiment.to_dict() == before


def test_a_large_drop_regresses_and_blocks() -> None:
    experiment = SequentialExperiment.start(config(), scenes(120))
    while experiment.decision is None:
        record(experiment, drop_to_zero())
    assert experiment.decision == REGRESSED
    assert experiment.tests["success"].n <= 10
    assert "regressed after" in experiment.reason


def test_the_budget_ends_an_undecided_experiment_as_inconclusive() -> None:
    text = SINGLE.replace("n_max = 120", "n_max = 5")
    experiment = SequentialExperiment.start(config(text), scenes(5))
    feed_zeros(experiment, 5)
    assert experiment.decision == INCONCLUSIVE
    assert "exhausted the budget at 5" in experiment.reason


def test_both_wallets_crossing_at_once_is_inconclusive() -> None:
    experiment = SequentialExperiment.start(config(), scenes(5))
    experiment.tests["success"].log_up = 5.0
    experiment.tests["success"].log_down = 5.0
    record(experiment, equal())
    assert experiment.decision == INCONCLUSIVE
    assert "stopped INCONCLUSIVE after 1 scene" in experiment.reason


def test_running_out_of_scenes_before_the_budget_is_inconclusive() -> None:
    experiment = SequentialExperiment.start(config(), scenes(3))
    feed_zeros(experiment, 3)
    assert experiment.decision == INCONCLUSIVE
    assert "the scene set is exhausted before the budget of 120" in experiment.reason


def test_a_new_safety_failure_blocks_immediately() -> None:
    text = """
[sequential]
margin = 0.10
n_max = 120

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 0.05
"""
    experiment = SequentialExperiment.start(config(text), scenes(60))
    record(experiment, drop_to_zero("safe"))
    assert experiment.decision == REGRESSED
    assert "new safety failure" in experiment.reason
    assert experiment.records[0].safety_failures == ("safe",)


def test_a_safety_metric_needs_three_over_rate_clean_scenes() -> None:
    text = """
[sequential]
margin = 0.10
n_max = 10

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 1.0
"""
    experiment = SequentialExperiment.start(config(text), scenes(3))
    record(experiment, equal(metric="safe"))
    assert experiment.status == CONTINUE
    assert experiment.remaining_estimate() == 2
    record(experiment, equal(metric="safe"))
    assert experiment.remaining_estimate() == 1
    record(experiment, equal(metric="safe"))
    assert experiment.decision == NOT_WORSE
    assert "all metrics reached NOT_WORSE after 3 scene(s)" in experiment.reason


def test_too_few_scenes_for_the_safety_rule_is_inconclusive() -> None:
    text = """
[sequential]
margin = 0.10
n_max = 120

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 0.1
"""
    experiment = SequentialExperiment.start(config(text), scenes(3))
    for _ in range(3):
        record(experiment, equal(metric="safe"))
    assert experiment.decision == INCONCLUSIVE
    assert "needs 30 scenes without a new failure, only 3 ran" in experiment.reason


def test_wallets_wait_for_the_safety_rule_before_releasing() -> None:
    text = """
[sequential]
margin = 0.10
n_max = 120

[rubrics.success]

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 0.046875
"""
    experiment = SequentialExperiment.start(config(text), scenes(120))
    for _ in range(58):
        record(
            experiment,
            {
                "success": {"baseline": 1.0, "candidate": 1.0},
                "safe": {"baseline": 1.0, "candidate": 1.0},
            },
        )
    assert experiment.tests["success"].decision == NOT_WORSE
    assert experiment.status == CONTINUE
    assert experiment.remaining_estimate() == 6
    for _ in range(5):
        record(
            experiment,
            {
                "success": {"baseline": 1.0, "candidate": 1.0},
                "safe": {"baseline": 1.0, "candidate": 1.0},
            },
        )
    assert experiment.status == CONTINUE
    record(
        experiment,
        {
            "success": {"baseline": 1.0, "candidate": 1.0},
            "safe": {"baseline": 1.0, "candidate": 1.0},
        },
    )
    assert experiment.decision == NOT_WORSE


def test_remaining_estimate_is_unavailable_without_positive_growth() -> None:
    experiment = SequentialExperiment.start(config(), scenes(10))
    record(experiment, drop_to_zero())
    assert experiment.status == CONTINUE
    assert experiment.remaining_estimate() is None
