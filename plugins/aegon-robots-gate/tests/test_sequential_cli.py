"""The ``sequential`` command family: file-driven run, state, report, simulate."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aegon_robots_gate.cli import build_parser, main

CONFIG = """
[sequential]
margin = 0.10
n_max = 5
seed = 7

[rubrics.success]
"""

SAFETY = """
[sequential]
margin = 0.10
n_max = 3
seed = 1

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 1.0
"""


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "seq.toml").write_text(CONFIG, encoding="utf-8")
    (tmp_path / "scenes.json").write_text(
        json.dumps([f"scene-{index}" for index in range(5)]), encoding="utf-8"
    )
    return tmp_path


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def init_state() -> None:
    assert (
        main(
            [
                "sequential",
                "init",
                "--config",
                "seq.toml",
                "--scenes",
                "scenes.json",
                "--state",
                "out/state.json",
            ]
        )
        == 0
    )


def test_init_creates_a_deterministic_state(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    init_state()
    out = capsys.readouterr().out
    state = json.loads((workspace / "out" / "state.json").read_text(encoding="utf-8"))
    assert state["schema"] == 1
    assert state["config"]["seed"] == 7
    assert state["config"]["rules"]["success"]["margin"] == 0.1
    assert len(state["order"]) == 5
    first = state["order"][0]["scene"]
    assert "initialized 5 scene(s); seed 7" in out
    assert f"first: {first} (baseline runs first)" in out
    assert f"wrote {Path('out/state.json')}" in out
    assert "decision" in state and state["decision"] is None


def test_init_reports_parameter_and_scene_errors(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "bad.toml").write_text(
        "[sequential]\nmargin = 1.0\n[rubrics.success]\n", encoding="utf-8"
    )
    code = main(
        [
            "sequential",
            "init",
            "--config",
            "bad.toml",
            "--scenes",
            "scenes.json",
            "--state",
            "out/state.json",
        ]
    )
    assert code == 2
    captured = capsys.readouterr()
    assert captured.err.startswith("error: ")
    assert "margin" in captured.err
    (workspace / "bad.json").write_text("{}", encoding="utf-8")
    code = main(
        [
            "sequential",
            "init",
            "--config",
            "seq.toml",
            "--scenes",
            "bad.json",
            "--state",
            "out/state.json",
        ]
    )
    assert code == 2
    assert "scenes must be a JSON list" in capsys.readouterr().err


def test_record_advances_and_saves_until_inconclusive(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    init_state()
    capsys.readouterr()
    state = json.loads((workspace / "out" / "state.json").read_text(encoding="utf-8"))
    order = [entry["scene"] for entry in state["order"]]
    write_json(
        workspace / "zero.json",
        {"success": {"baseline": 1.0, "candidate": 1.0}},
    )
    for index, scene in enumerate(order):
        code = main(["sequential", "record", "out/state.json", scene, "zero.json"])
        out = capsys.readouterr().out
        if index < len(order) - 1:
            assert code == 0
            assert f"{scene}: CONTINUE ({index + 1} scene(s) run" in out
            assert f"next: {order[index + 1]}" in out
            if index == 0:
                assert "scene(s) remaining" in out
        else:
            assert code == 3
            assert f"{scene}: INCONCLUSIVE (5 scene(s) run)" in out
            assert "reason: metric 'success' exhausted the budget at 5 scene(s)" in out
            assert "next:" not in out
    saved = json.loads((workspace / "out" / "state.json").read_text(encoding="utf-8"))
    assert saved["decision"] == "INCONCLUSIVE"
    assert len(saved["records"]) == 5
    assert [entry["first"] for entry in saved["records"]] == [
        "baseline",
        "candidate",
        "baseline",
        "candidate",
        "baseline",
    ]
    assert main(["sequential", "report", "out/state.json"]) == 3
    assert "**State: INCONCLUSIVE**" in capsys.readouterr().out


def test_record_omits_the_estimate_when_none_is_available(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    init_state()
    capsys.readouterr()
    state = json.loads((workspace / "out" / "state.json").read_text(encoding="utf-8"))
    scene = state["order"][0]["scene"]
    write_json(
        workspace / "drop.json",
        {"success": {"baseline": 1.0, "candidate": 0.0}},
    )
    assert main(["sequential", "record", "out/state.json", scene, "drop.json"]) == 0
    out = capsys.readouterr().out
    assert f"{scene}: CONTINUE (1 scene(s) run)" in out
    assert "remaining" not in out
    assert f"next: {state['order'][1]['scene']}" in out


def test_a_safety_failure_blocks_and_later_scenes_are_ignored(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "seq.toml").write_text(SAFETY, encoding="utf-8")
    (workspace / "scenes.json").write_text('["a", "b", "c"]', encoding="utf-8")
    init_state()
    capsys.readouterr()
    state = json.loads((workspace / "out" / "state.json").read_text(encoding="utf-8"))
    first = state["order"][0]["scene"]
    write_json(
        workspace / "fail.json",
        {"safe": {"baseline": 1.0, "candidate": 0.0}},
    )
    assert main(["sequential", "record", "out/state.json", first, "fail.json"]) == 1
    out = capsys.readouterr().out
    assert f"{first}: REGRESSED (1 scene(s) run)" in out
    assert "reason: new safety failure" in out
    assert "next:" not in out
    assert main(["sequential", "record", "out/state.json", "anything", "fail.json"]) == 1
    out = capsys.readouterr().out
    assert "experiment already settled: REGRESSED" in out
    saved = json.loads((workspace / "out" / "state.json").read_text(encoding="utf-8"))
    assert len(saved["records"]) == 1
    assert main(["sequential", "report", "out/state.json"]) == 1
    assert "**State: REGRESSED**" in capsys.readouterr().out


def test_a_safety_only_pass_reaches_not_worse(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "seq.toml").write_text(SAFETY, encoding="utf-8")
    (workspace / "scenes.json").write_text('["a", "b", "c"]', encoding="utf-8")
    init_state()
    capsys.readouterr()
    state = json.loads((workspace / "out" / "state.json").read_text(encoding="utf-8"))
    write_json(workspace / "pass.json", {"safe": {"baseline": 1.0, "candidate": 1.0}})
    for index, entry in enumerate(state["order"]):
        code = main(["sequential", "record", "out/state.json", entry["scene"], "pass.json"])
        out = capsys.readouterr().out
        if index < 2:
            assert code == 0
            assert "scene(s) remaining" in out
        else:
            assert code == 0
            assert "NOT_WORSE (3 scene(s) run)" in out
    assert main(["sequential", "report", "out/state.json", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "NOT_WORSE"
    assert report["metrics"]["safe"]["status"] == "NOT_WORSE"


def test_record_errors_exit_two_and_leave_the_state_untouched(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    init_state()
    capsys.readouterr()
    state = json.loads((workspace / "out" / "state.json").read_text(encoding="utf-8"))
    before = (workspace / "out" / "state.json").read_bytes()
    write_json(workspace / "zero.json", {"success": {"baseline": 1.0, "candidate": 1.0}})
    other = state["order"][1]["scene"]
    assert main(["sequential", "record", "out/state.json", other, "zero.json"]) == 2
    assert "next scene is" in capsys.readouterr().err
    assert (workspace / "out" / "state.json").read_bytes() == before
    (workspace / "bad.json").write_text("[]", encoding="utf-8")
    first = state["order"][0]["scene"]
    assert main(["sequential", "record", "out/state.json", first, "bad.json"]) == 2
    assert "keyed by metric" in capsys.readouterr().err
    assert (workspace / "out" / "state.json").read_bytes() == before


def test_report_prints_json_markdown_and_writes_a_file(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    init_state()
    capsys.readouterr()
    state = json.loads((workspace / "out" / "state.json").read_text(encoding="utf-8"))
    write_json(workspace / "zero.json", {"success": {"baseline": 1.0, "candidate": 1.0}})
    assert (
        main(["sequential", "record", "out/state.json", state["order"][0]["scene"], "zero.json"])
        == 0
    )
    capsys.readouterr()
    assert main(["sequential", "report", "out/state.json"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Sequential non-inferiority test")
    assert "**State: CONTINUE**" in out
    assert "## Metrics" in out
    assert main(["sequential", "report", "out/state.json", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "CONTINUE"
    assert report["n"] == 1
    assert report["metrics"]["success"]["kind"] == "betting"
    assert main(["sequential", "report", "out/state.json", "--json", "--out", "out/report.md"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["schema"] == report["schema"]
    assert "wrote" in captured.err
    written = (workspace / "out" / "report.md").read_text(encoding="utf-8")
    assert written.startswith("# Sequential non-inferiority test")
    assert "**State: CONTINUE**" in written


def test_simulate_prints_a_table_or_json(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [
        "sequential",
        "simulate",
        "--reps",
        "10",
        "--budget",
        "40",
        "--drops",
        "0,0.25",
        "--seed",
        "7",
    ]
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "Synthetic validation" in out
    assert "| 0.00 |" in out
    assert "| 0.25 |" in out
    assert "Hard case" in out
    assert main([*args, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["parameters"]["reps"] == 10
    assert data["parameters"]["drops"] == [0.0, 0.25]
    assert len(data["rows"]) == 2
    assert data["hard_case"]["mean_difference"] == -0.1


@pytest.mark.parametrize(
    "args",
    [
        ["--drops", "abc"],
        ["--drops", "0,,1"],
        ["--drops", "1.5"],
        ["--drops", "nan"],
        ["--reps", "0"],
        ["--margin", "1.0"],
    ],
)
def test_simulate_rejects_invalid_arguments(
    workspace: Path, capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    assert main(["sequential", "simulate", "--reps", "2", "--budget", "20", *args]) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith("error: ")


def test_sequential_requires_an_action() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args(["sequential"])
