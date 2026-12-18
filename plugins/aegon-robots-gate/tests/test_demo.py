"""The demo is the product's five-minute smoke test, so pin its contract."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aegon_robots_gate.cli import main


def test_demo_runs_all_expected_verdicts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "demo"
    assert main(["demo", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert printed.count("[PASS]") == 4
    for verdict in ("NOT_WORSE", "REGRESSED", "NOT_COMPARABLE", "INCONCLUSIVE"):
        assert verdict in printed
    for name in (
        "gate.toml",
        "gate-strict.toml",
        "baseline.json",
        "candidate-same.json",
        "candidate-worse.json",
        "candidate-other-task.json",
    ):
        assert (out / name).is_file()


def test_demo_json_reports_every_scenario(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "demo"
    assert main(["demo", "--out", str(out), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True
    assert [(item["verdict"], item["exit_code"]) for item in data["scenarios"]] == [
        ("NOT_WORSE", 0),
        ("REGRESSED", 1),
        ("NOT_COMPARABLE", 2),
        ("INCONCLUSIVE", 3),
    ]


def test_demo_artifacts_can_be_checked_by_hand(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "demo"
    assert main(["demo", "--out", str(out)]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "check",
                str(out / "baseline.json"),
                str(out / "candidate-worse.json"),
                "--config",
                str(out / "gate.toml"),
            ]
        )
        == 1
    )
    assert "Verdict: REGRESSED" in capsys.readouterr().out
