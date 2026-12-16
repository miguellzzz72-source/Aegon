"""The step 9 report: required fields, wallets, drops, caveats and Markdown."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from aegon_robots_gate.sequential import SCHEMA, SequentialExperiment
from aegon_robots_gate.sequential_config import SequentialConfig, parse_sequential_config
from aegon_robots_gate.sequential_report import (
    render_sequential_report,
    sequential_report,
    write_sequential_report,
)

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


def record(experiment: SequentialExperiment, results: dict[str, object]) -> str:
    scene = experiment.next_scene
    assert scene is not None
    return experiment.record_scene(scene, results)


def equal(metric: str) -> dict[str, object]:
    return {metric: {"baseline": 1.0, "candidate": 1.0}}


def test_report_of_an_unfinished_wallet_test() -> None:
    experiment = SequentialExperiment.start(config(), scenes(120))
    for _ in range(20):
        record(experiment, equal("success"))
    report = sequential_report(experiment, warnings=("Custom note.",))
    assert report["schema"] == SCHEMA
    assert report["status"] == "CONTINUE"
    assert report["n"] == 20
    assert report["margin"] == 0.10
    assert report["alpha"] == 0.05
    assert report["budget"] == 120
    assert report["seed"] == 7
    assert report["c"] == 0.5
    assert report["remaining_estimate"] == experiment.remaining_estimate()
    assert report["remaining_estimate"] is not None
    assert report["remaining_estimate"] >= 1
    test = experiment.tests["success"]
    wallets = report["wallets"]["success"]
    assert wallets["not_worse"] == math.exp(test.log_up)
    assert wallets["regressed"] == math.exp(test.log_down)
    metric = report["metrics"]["success"]
    assert metric["kind"] == "betting"
    assert metric["status"] == "CONTINUE"
    assert metric["scenes"] == 20
    assert metric["margin"] == 0.10
    assert metric["higher_is_better"] is True
    assert metric["alpha"] == 0.05
    assert metric["alpha_down"] == 0.05
    assert metric["wallet_not_worse"] == wallets["not_worse"]
    assert metric["wallet_regressed"] == wallets["regressed"]
    assert metric["remaining_estimate"] == test.remaining_estimate()
    assert report["scenes_with_drop"] == []
    assert report["warnings"][0] == "Custom note."
    assert "heuristic" in report["warnings"][1]
    assert len(report["caveats"]) == 2
    assert "Early stopping" in report["caveats"][0]
    assert "heuristic" in report["caveats"][1]
    assert "scene set used" in report["scope"]
    rendered = render_sequential_report(report)
    assert rendered.startswith("# Sequential non-inferiority test\n")
    assert "**State: CONTINUE**\n" in rendered
    assert "| Scenes run | 20 |" in rendered
    assert "| Margin | 0.1 |" in rendered
    assert "| Budget | 120 scenes |" in rendered
    assert "| Seed | 7 |" in rendered
    assert "## Metrics" in rendered
    assert "## Safety metrics" not in rendered
    assert "| `success` | CONTINUE | 20 |" in rendered
    assert "x |" in rendered
    assert "about" in rendered and "scenes" in rendered
    assert "## Scenes with a drop" in rendered
    assert "No scene scored below the baseline for any metric." in rendered
    assert "## Warnings" in rendered
    assert "- Custom note." in rendered
    assert "Early stopping can bias a naive mean difference estimate" in rendered
    assert "scene set used" in rendered


def test_report_after_not_worse_drops_the_remaining_estimate() -> None:
    experiment = SequentialExperiment.start(config(), scenes(120))
    while experiment.decision is None:
        record(experiment, equal("success"))
    report = sequential_report(experiment)
    assert report["status"] == "NOT_WORSE"
    assert report["n"] == 58
    assert report["remaining_estimate"] is None
    assert report["warnings"] == []
    assert len(report["caveats"]) == 1
    assert "Early stopping" in report["caveats"][0]
    assert report["metrics"]["success"]["status"] == "NOT_WORSE"
    assert report["metrics"]["success"]["remaining_estimate"] is None
    assert report["wallets"]["success"]["not_worse"] >= 20.0
    assert report["scenes_with_drop"] == []
    rendered = render_sequential_report(report)
    assert "**State: NOT_WORSE**: all metrics reached NOT_WORSE" in rendered
    assert "| Remaining estimate | n/a |" in rendered
    assert "## Warnings" not in rendered


def test_report_after_regression_lists_every_drop() -> None:
    experiment = SequentialExperiment.start(config(), scenes(120))
    while experiment.decision is None:
        record(experiment, {"success": {"baseline": 1.0, "candidate": 0.0}})
    report = sequential_report(experiment)
    assert report["status"] == "REGRESSED"
    assert report["remaining_estimate"] is None
    assert report["warnings"] == []
    metric = report["metrics"]["success"]
    assert metric["status"] == "REGRESSED"
    assert metric["remaining_estimate"] is None
    dropped = report["scenes_with_drop"]
    assert len(dropped) == report["n"]
    assert all(row["metric"] == "success" for row in dropped)
    assert all(row["difference"] == -1.0 for row in dropped)
    assert all(row["safety_failure"] is False for row in dropped)
    rendered = render_sequential_report(report)
    assert "**State: REGRESSED**: metric 'success' regressed" in rendered
    assert "| `success` | REGRESSED |" in rendered
    assert "| no |" in rendered
    assert "| `scene-" in rendered
    assert "-1.000" in rendered


def test_report_with_a_new_safety_failure_lists_both_metrics() -> None:
    text = """
[sequential]
margin = 0.10
n_max = 120

[rubrics.success]

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 0.05
"""
    experiment = SequentialExperiment.start(config(text), scenes(60))
    record(
        experiment,
        {
            "success": {"baseline": 1.0, "candidate": 0.0},
            "safe": {"baseline": 1.0, "candidate": 0.0},
        },
    )
    report = sequential_report(experiment)
    assert report["status"] == "REGRESSED"
    assert report["warnings"] == []
    assert report["metrics"]["success"]["status"] == "CONTINUE"
    safe = report["metrics"]["safe"]
    assert safe["kind"] == "safety"
    assert safe["status"] == "REGRESSED"
    assert safe["scenes"] == 1
    assert safe["required_scenes"] == 60
    assert safe["tolerable_failure_rate"] == 0.05
    assert safe["alpha"] is None
    assert safe["alpha_down"] is None
    assert safe["remaining_estimate"] is None
    assert report["remaining_estimate"] is None
    assert [row["safety_failure"] for row in report["scenes_with_drop"]] == [False, True]
    rendered = render_sequential_report(report)
    assert "**State: REGRESSED**: new safety failure" in rendered
    assert "## Metrics" in rendered
    assert "## Safety metrics" in rendered
    assert "| `safe` | REGRESSED | 1 | 60 | 0.05 |" in rendered
    assert "| yes |" in rendered
    assert "| no |" in rendered


def test_a_safety_metric_stopped_by_another_metric_is_inconclusive() -> None:
    text = """
[sequential]
margin = 0.10
n_max = 120

[rubrics.success]

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 0.05
"""
    experiment = SequentialExperiment.start(config(text), scenes(60))
    while experiment.decision is None:
        record(
            experiment,
            {
                "success": {"baseline": 1.0, "candidate": 0.0},
                "safe": {"baseline": 1.0, "candidate": 1.0},
            },
        )
    report = sequential_report(experiment)
    assert report["status"] == "REGRESSED"
    assert report["metrics"]["safe"]["status"] == "INCONCLUSIVE"
    assert report["metrics"]["safe"]["remaining_estimate"] is None
    assert [row["metric"] for row in report["scenes_with_drop"]] == ["success"] * report["n"]
    rendered = render_sequential_report(report)
    assert "| `safe` | INCONCLUSIVE |" in rendered
    assert "| `success` | REGRESSED |" in rendered


def test_a_safety_only_pass_has_no_metrics_table_or_drops() -> None:
    text = """
[sequential]
margin = 0.10
n_max = 10

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 1.0
"""
    experiment = SequentialExperiment.start(config(text), scenes(3))
    for _ in range(3):
        record(experiment, equal("safe"))
    report = sequential_report(experiment)
    assert report["status"] == "NOT_WORSE"
    assert report["wallets"] == {}
    assert report["metrics"]["safe"]["status"] == "NOT_WORSE"
    assert report["metrics"]["safe"]["required_scenes"] == 3
    assert report["metrics"]["safe"]["remaining_estimate"] is None
    assert report["scenes_with_drop"] == []
    assert report["warnings"] == []
    assert len(report["caveats"]) == 1
    rendered = render_sequential_report(report)
    assert "## Metrics" not in rendered
    assert "## Safety metrics" in rendered
    assert "| `safe` | NOT_WORSE | 3 | 3 | 1 |" in rendered
    assert "No scene scored below the baseline for any metric." in rendered
    assert "## Warnings" not in rendered


def test_render_covers_optional_fields_and_a_missing_rate() -> None:
    report: dict[str, Any] = {
        "status": "CONTINUE",
        "n": 0,
        "margin": 0.1,
        "alpha": 0.05,
        "budget": 10,
        "seed": 0,
        "c": 0.5,
        "remaining_estimate": None,
        "metrics": {
            "safe": {
                "kind": "safety",
                "status": "CONTINUE",
                "scenes": 0,
                "required_scenes": 3,
                "tolerable_failure_rate": None,
            }
        },
        "scenes_with_drop": [],
        "warnings": [],
    }
    rendered = render_sequential_report(report)
    assert "**State: CONTINUE**\n" in rendered
    assert "| `safe` | CONTINUE | 0 | 3 | n/a |" in rendered
    assert "This decision applies only to the scene set used" in rendered


def test_write_sequential_report_creates_its_folder(tmp_path: Path) -> None:
    experiment = SequentialExperiment.start(config(), scenes(120))
    record(experiment, equal("success"))
    report = sequential_report(experiment)
    target = write_sequential_report(report, tmp_path / "out" / "sequential.md")
    assert target == tmp_path / "out" / "sequential.md"
    assert target.read_text(encoding="utf-8") == render_sequential_report(report)
