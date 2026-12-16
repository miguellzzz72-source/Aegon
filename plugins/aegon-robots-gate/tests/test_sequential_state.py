"""Saving, loading and validating sequential state and its input files."""

from __future__ import annotations

import copy
import json
import random
from pathlib import Path
from typing import Any

import pytest

from aegon_robots.errors import ConfigError
from aegon_robots_gate.sequential import (
    SceneRecord,
    SequentialExperiment,
    load_scene_ids,
    load_scene_results,
    load_state,
    save_state,
)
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


def equal() -> dict[str, object]:
    return {"success": {"baseline": 1.0, "candidate": 1.0}}


def record(experiment: SequentialExperiment, results: dict[str, object]) -> str:
    scene = experiment.next_scene
    assert scene is not None
    return experiment.record_scene(scene, results)


def results_for_diff(diff: float) -> dict[str, object]:
    if diff < 0:
        return {"success": {"baseline": 1.0, "candidate": 0.0}}
    if diff > 0:
        return {"success": {"baseline": 0.0, "candidate": 1.0}}
    return {"success": {"baseline": 1.0, "candidate": 1.0}}


def test_saving_and_continuing_gives_the_same_result(tmp_path: Path) -> None:
    rnd = random.Random(3)
    diffs = [rnd.choice([-1.0, 0.0, 0.0, 0.0, 1.0]) for _ in range(80)]
    text = SINGLE.replace("n_max = 120", "n_max = 200")
    direct = SequentialExperiment.start(config(text), scenes(80))
    saved = SequentialExperiment.start(config(text), scenes(80))
    used = 0
    for diff in diffs:
        if direct.decision is not None:
            break
        record(direct, results_for_diff(diff))
        used += 1
    prefix = min(30, used)
    for diff in diffs[:prefix]:
        record(saved, results_for_diff(diff))
    state_path = save_state(saved, tmp_path / "out" / "state.json")
    resumed = load_state(state_path)
    assert resumed.to_dict() == saved.to_dict()
    for diff in diffs[prefix:used]:
        if resumed.decision is not None:
            break
        record(resumed, results_for_diff(diff))
    assert (resumed.decision, len(resumed.records)) == (
        direct.decision,
        len(direct.records),
    )
    assert resumed.tests["success"].log_up == pytest.approx(direct.tests["success"].log_up)
    assert resumed.tests["success"].log_down == pytest.approx(direct.tests["success"].log_down)
    assert [r.differences for r in resumed.records] == [r.differences for r in direct.records]
    assert not (tmp_path / "out" / ".state.json.tmp").exists()


def sample_state() -> dict[str, Any]:
    experiment = SequentialExperiment.start(config(), scenes(5))
    for _ in range(2):
        record(experiment, equal())
    return experiment.to_dict()


def test_a_scene_record_round_trips_through_its_dict() -> None:
    record_value = SceneRecord(
        scene="a",
        first="candidate",
        baseline={"success": 0.5},
        candidate={"success": 0.25},
        differences={"success": -0.25},
        safety_failures=("safe",),
    )
    assert SceneRecord.from_dict(record_value.to_dict()) == record_value


def test_state_rejects_an_unknown_schema() -> None:
    payload = sample_state()
    payload["schema"] = 99
    with pytest.raises(ConfigError, match="unsupported sequential state schema"):
        SequentialExperiment.from_dict(payload)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda p: p.__setitem__("config", []), "config must be an object"),
        (
            lambda p: p["config"].__setitem__("rules", []),
            "config.rules must be an object",
        ),
        (lambda p: p.__setitem__("order", {}), "order must be a list"),
        (lambda p: p["order"].__setitem__(0, 1), "order entries must be objects"),
        (
            lambda p: p["order"][0].__setitem__("first", "left"),
            "first must be baseline or candidate",
        ),
        (lambda p: p.__setitem__("tests", []), "tests must be an object"),
        (
            lambda p: p["tests"].__setitem__("other", p["tests"].pop("success")),
            "tests do not match",
        ),
        (lambda p: p.__setitem__("safety", []), "safety must be an object"),
        (
            lambda p: p["safety"].__setitem__("other", {"checked": 0}),
            "safety metrics do not match",
        ),
        (lambda p: p.__setitem__("records", {}), "records must be a list"),
        (lambda p: p.__setitem__("records", [1]), "records must be objects"),
        (
            lambda p: p.__setitem__("records", p["records"] * 3),
            "more records than planned scenes",
        ),
        (
            lambda p: p["records"][0].__setitem__("scene", "wrong"),
            "records do not follow the saved scene order",
        ),
        (lambda p: p.__setitem__("decision", "MAYBE"), "unknown sequential state decision"),
    ],
)
def test_corrupt_state_is_rejected(mutate: Any, message: str) -> None:
    payload = copy.deepcopy(sample_state())
    mutate(payload)
    with pytest.raises(ConfigError, match=message):
        SequentialExperiment.from_dict(payload)


def test_state_rejects_invalid_order_entries() -> None:
    payload = sample_state()
    payload["order"] = []
    with pytest.raises(ConfigError, match="must not be empty"):
        SequentialExperiment.from_dict(payload)
    payload = sample_state()
    payload["order"][1]["scene"] = payload["order"][0]["scene"]
    with pytest.raises(ConfigError, match="unique"):
        SequentialExperiment.from_dict(payload)
    payload = sample_state()
    payload["order"][0]["scene"] = ""
    with pytest.raises(ConfigError, match="non-empty string"):
        SequentialExperiment.from_dict(payload)


def test_state_rejects_wallet_parameters_that_do_not_match_config() -> None:
    for field, value, message in (
        ("margin", 0.20, "margin does not match"),
        ("alpha", 0.10, "alpha does not match"),
        ("alpha_down", 0.10, "alpha_down does not match"),
        ("n_max", 121, "n_max does not match"),
        ("c", 0.60, "c does not match"),
    ):
        payload = sample_state()
        payload["tests"]["success"][field] = value
        with pytest.raises(ConfigError, match=message):
            SequentialExperiment.from_dict(payload)


def test_state_rejects_counts_and_record_data_that_do_not_match() -> None:
    payload = sample_state()
    payload["tests"]["success"]["n"] = 1
    with pytest.raises(ConfigError, match="scene count does not match records"):
        SequentialExperiment.from_dict(payload)
    payload = sample_state()
    payload["records"][0]["differences"]["success"] = 2.0
    with pytest.raises(ConfigError, match=r"\[-1, 1\]"):
        SequentialExperiment.from_dict(payload)
    payload = sample_state()
    payload["records"][0]["differences"] = {"other": 0.0}
    with pytest.raises(ConfigError, match="differences do not match"):
        SequentialExperiment.from_dict(payload)
    payload = sample_state()
    payload["records"][0]["baseline"].pop("success")
    with pytest.raises(ConfigError, match="scores do not match"):
        SequentialExperiment.from_dict(payload)


def test_state_rejects_inconsistent_safety_data() -> None:
    text = """
[sequential]
margin = 0.10
n_max = 10

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 1.0
"""
    experiment = SequentialExperiment.start(config(text), ("a", "b"))
    record(experiment, {"safe": {"baseline": 1.0, "candidate": 1.0}})
    payload = experiment.to_dict()
    assert payload["safety"]["safe"] == {"checked": 1, "required": 3}
    bad = copy.deepcopy(payload)
    bad["safety"]["safe"]["checked"] = 0
    with pytest.raises(ConfigError, match="scene count does not match records"):
        SequentialExperiment.from_dict(bad)
    bad = copy.deepcopy(payload)
    bad["safety"]["safe"]["required"] = 4
    with pytest.raises(ConfigError, match="required does not match its rule"):
        SequentialExperiment.from_dict(bad)
    bad = copy.deepcopy(payload)
    bad["safety"]["safe"] = 1
    with pytest.raises(ConfigError, match="entries must be objects"):
        SequentialExperiment.from_dict(bad)


def test_missing_state_keys_become_a_config_error(tmp_path: Path) -> None:
    payload = sample_state()
    del payload["config"]["margin"]
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ConfigError, match="invalid sequential state"):
        load_state(path)


def test_state_loading_reports_file_problems(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read sequential state"):
        load_state(tmp_path / "absent.json")
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid JSON"):
        load_state(bad_json)
    not_object = tmp_path / "list.json"
    not_object.write_text("[]", encoding="utf-8")
    with pytest.raises(ConfigError, match="must be a JSON object"):
        load_state(not_object)
    schema = tmp_path / "schema.json"
    schema.write_text(json.dumps({"schema": 99}), encoding="utf-8")
    with pytest.raises(ConfigError, match="unsupported sequential state schema"):
        load_state(schema)


def test_scene_ids_are_loaded_from_a_json_list(tmp_path: Path) -> None:
    path = tmp_path / "scenes.json"
    path.write_text('["a", "b"]', encoding="utf-8")
    assert load_scene_ids(path) == ("a", "b")
    for text, message in (
        ("{", "not valid JSON"),
        ("{}", "must be a JSON list"),
        ('["a", 1]', "non-empty strings"),
        ('["a", ""]', "non-empty strings"),
    ):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ConfigError, match=message):
            load_scene_ids(path)
    with pytest.raises(ConfigError, match="cannot read scenes"):
        load_scene_ids(tmp_path / "absent.json")


def test_scene_results_are_loaded_from_a_json_object(tmp_path: Path) -> None:
    path = tmp_path / "results.json"
    path.write_text('{"success": {"baseline": 1, "candidate": 1}}', encoding="utf-8")
    loaded = load_scene_results(path)
    assert loaded["success"] == {"baseline": 1, "candidate": 1}
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid JSON"):
        load_scene_results(path)
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ConfigError, match="keyed by metric"):
        load_scene_results(path)
    with pytest.raises(ConfigError, match="cannot read results"):
        load_scene_results(tmp_path / "absent.json")
