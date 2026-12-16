"""Sequential non-inferiority by betting: the reference test, state, and helpers."""

from __future__ import annotations

import json
import math
import random
from collections import deque
from typing import Any

import pytest

from aegon_robots import SequentialTest, scene_difference, shuffled_order
from aegon_robots.sequential import CONTINUE, INCONCLUSIVE, NOT_WORSE, REGRESSED


def feed(test: SequentialTest, values: list[float]) -> SequentialTest:
    """Feed ``values`` into ``test`` in order and return it."""
    for value in values:
        test.update(value)
    return test


# -- the seven tests from the guide ------------------------------------------


def test_all_zero_differences_approve_only_after_many_scenes() -> None:
    test = feed(SequentialTest(margin=0.10), [0.0] * 120)
    assert test.decision == NOT_WORSE and 50 <= test.n <= 70


def test_a_total_drop_regresses_fast() -> None:
    test = feed(SequentialTest(margin=0.10), [-1.0] * 120)
    assert test.decision == REGRESSED and test.n <= 10


def test_without_budget_the_result_is_inconclusive() -> None:
    test = feed(SequentialTest(margin=0.10, n_max=5), [0.0] * 5)
    assert test.decision == INCONCLUSIVE


def test_decision_does_not_change_after_it_is_taken() -> None:
    test = feed(SequentialTest(margin=0.10), [-1.0] * 20)
    decision, scenes = test.decision, test.n
    test.update(1.0)
    assert test.decision == decision and test.n == scenes


def test_an_invalid_value_is_rejected() -> None:
    with pytest.raises(ValueError):
        SequentialTest(margin=0.10).update(1.5)
    with pytest.raises(ValueError):
        SequentialTest(margin=1.0)


def test_saving_and_continuing_gives_the_same_result() -> None:
    rnd = random.Random(3)
    xs = [rnd.choice([-1.0, 0.0, 0.0, 0.0, 1.0]) for _ in range(80)]
    direct = feed(SequentialTest(margin=0.10, n_max=200), xs)
    first = feed(SequentialTest(margin=0.10, n_max=200), xs[:30])
    saved = json.loads(json.dumps(first.to_dict()))
    resumed = SequentialTest.from_dict(saved)
    feed(resumed, xs[30:])
    assert (resumed.decision, resumed.n) == (direct.decision, direct.n)
    assert resumed.log_up == pytest.approx(direct.log_up)
    assert resumed.log_down == pytest.approx(direct.log_down)
    assert isinstance(resumed.recent_up, deque)
    assert resumed.recent_up.maxlen == 10
    assert resumed.recent_down.maxlen == 10


def test_remaining_estimate_is_positive_while_continuing() -> None:
    test = feed(SequentialTest(margin=0.10), [0.0] * 20)
    assert test.decision is None
    estimate = test.remaining_estimate()
    assert estimate is not None and estimate >= 1


# -- stop rule and state edge cases ------------------------------------------


def test_both_wallets_passing_is_inconclusive() -> None:
    test = SequentialTest(margin=0.10, log_up=5.0, log_down=5.0)
    assert test.update(0.0) == INCONCLUSIVE
    assert test.decision == INCONCLUSIVE


def test_decided_test_returns_its_decision_before_validating_new_data() -> None:
    test = feed(SequentialTest(margin=0.10), [-1.0] * 20)
    assert test.decision == REGRESSED
    assert test.update(99.0) == REGRESSED


def test_all_zero_decision_makes_the_estimate_unavailable() -> None:
    test = feed(SequentialTest(margin=0.10), [0.0] * 120)
    assert test.decision == NOT_WORSE
    assert test.remaining_estimate() is None


def test_no_estimate_is_offered_before_any_scene() -> None:
    test = SequentialTest(margin=0.10)
    assert test.remaining_estimate() is None


def test_no_estimate_is_offered_without_positive_growth() -> None:
    test = feed(SequentialTest(margin=0.10), [-1.0])
    assert test.decision is None
    assert test.remaining_estimate() is None


def test_estimate_can_use_the_down_wallet_when_the_up_wallet_shrank() -> None:
    test = feed(SequentialTest(margin=0.10), [-1.0, -1.0, -1.0])
    assert test.decision is None
    assert exception_or_estimate(test) >= 1


def exception_or_estimate(test: SequentialTest) -> int:
    """Return the estimate, failing with a useful assertion when it is unavailable."""
    estimate = test.remaining_estimate()
    assert estimate is not None
    return estimate


def test_estimate_uses_the_best_positive_wallet() -> None:
    test = SequentialTest(margin=0.10)
    test.log_up = 1.0
    test.log_down = 0.0
    test.recent_up.append(0.5)
    test.recent_down.append(0.1)
    estimate = test.remaining_estimate()
    assert estimate == math.ceil((math.log(20.0) - 1.0) / 0.5)


def test_to_dict_copies_the_complete_state() -> None:
    test = feed(SequentialTest(margin=0.10, alpha_down=0.02, n_max=200), [0.0] * 80)
    data = test.to_dict()
    assert data["margin"] == 0.10
    assert data["alpha_down"] == 0.02
    assert isinstance(data["recent_up"], list)
    assert isinstance(data["recent_down"], list)
    assert len(data["recent_up"]) == 10
    assert len(data["recent_down"]) == 10


def test_invalid_differences_are_rejected() -> None:
    for value in (-1.5, 1.0001, float("nan")):
        with pytest.raises(ValueError):
            SequentialTest(margin=0.10).update(value)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"margin": -0.1},
        {"margin": 1.0},
        {"margin": float("nan")},
        {"c": 0.0},
        {"c": 1.0},
        {"c": float("nan")},
        {"alpha": 0.0},
        {"alpha": 1.0},
        {"alpha": float("nan")},
        {"alpha_down": 0.0},
        {"alpha_down": 1.0},
        {"alpha_down": float("nan")},
        {"n_max": 0},
    ],
)
def test_invalid_parameters_are_rejected(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        SequentialTest(**{"margin": 0.10, **kwargs})


def test_the_boundary_margin_zero_is_valid() -> None:
    test = SequentialTest(margin=0.0)
    assert test.update(0.0) == CONTINUE


# -- scene differences and orders --------------------------------------------


def test_scene_difference_averages_attempts_and_orients_the_result() -> None:
    baseline = [1.0, 0.0, 1.0, 0.0]
    candidate = [1.0, 1.0, 1.0, 0.0]
    assert scene_difference(baseline, candidate) == pytest.approx(0.25)
    assert scene_difference(baseline, candidate, higher_is_better=False) == pytest.approx(-0.25)


@pytest.mark.parametrize(
    ("baseline", "candidate"),
    [
        ([], []),
        ([1.0], [1.0, 0.0]),
        ([1.0, 0.0], [0.0, 0.0, 1.0]),
        ([1.0, 1.5], [1.0, 1.0]),
        ([1.0, 1.0], [0.0, -0.1]),
    ],
)
def test_scene_difference_rejects_impossible_attempts(
    baseline: list[float], candidate: list[float]
) -> None:
    with pytest.raises(ValueError):
        scene_difference(baseline, candidate)


def test_empty_attempt_lists_are_rejected() -> None:
    with pytest.raises(ValueError):
        scene_difference([], [])


def test_shuffled_order_is_seeded_and_does_not_mutate_its_input() -> None:
    scenes = [f"scene-{index}" for index in range(20)]
    original = list(scenes)
    first = shuffled_order(scenes, seed=7)
    assert scenes == original
    assert first == shuffled_order(scenes, seed=7)
    assert set(first) == set(scenes)
    assert first != shuffled_order(scenes, seed=8)
    assert shuffled_order([], seed=0) == ()


def test_duplicate_scene_ids_are_rejected() -> None:
    with pytest.raises(ValueError, match="unique"):
        shuffled_order(["a", "b", "a"], seed=0)
