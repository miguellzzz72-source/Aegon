"""The command line: exit codes are the CI interface, so each one is pinned here."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aegon_robots_gate.cli import build_parser, main
from conftest import flat, make_log

CONFIG = """
[gate]
min_scenes = 6
min_coverage = 0.95

[rubrics.success]
margin = 0.10
"""


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with a gate.toml, a baseline and a candidate, used as the cwd."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gate.toml").write_text(CONFIG, encoding="utf-8")
    make_log(tmp_path / "baseline.json", flat(6, 1.0))
    make_log(tmp_path / "same.json", flat(6, 1.0))
    make_log(tmp_path / "worse.json", flat(6, 0.0))
    return tmp_path


def test_a_matching_candidate_passes(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "baseline.json", "same.json"]) == 0
    assert "Verdict: NOT_WORSE" in capsys.readouterr().out


def test_a_regression_fails_the_job(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "baseline.json", "worse.json"]) == 1
    assert "Verdict: REGRESSED" in capsys.readouterr().out


def test_an_incomparable_pair_exits_two(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_log(workspace / "other.json", flat(6, 1.0), task="pick")
    assert main(["check", "baseline.json", "other.json"]) == 2
    assert "NOT_COMPARABLE" in capsys.readouterr().out


def test_too_few_scenes_exits_three(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (workspace / "gate.toml").write_text(
        CONFIG.replace("min_scenes = 6", "min_scenes = 30"), encoding="utf-8"
    )
    assert main(["check", "baseline.json", "same.json"]) == 3
    assert "INCONCLUSIVE" in capsys.readouterr().out


def test_a_warning_config_lets_an_inconclusive_pass(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "gate.toml").write_text(
        CONFIG.replace("min_scenes = 6", "min_scenes = 30").replace(
            "[gate]", '[gate]\non_inconclusive = "warn"'
        ),
        encoding="utf-8",
    )
    assert main(["check", "baseline.json", "same.json"]) == 0
    assert "on_inconclusive" in capsys.readouterr().err


def test_json_output_carries_the_verdict(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["check", "baseline.json", "worse.json", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["verdict"] == "REGRESSED"
    assert data["rubrics"]["success"]["dropped"] == [f"scene-{index}" for index in range(6)]


def test_the_report_can_be_written_for_a_step_summary(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["check", "baseline.json", "same.json", "--report", "out/report.md"])
    assert code == 0
    assert (
        (workspace / "out" / "report.md")
        .read_text(encoding="utf-8")
        .startswith("# Regression gate")
    )
    assert "wrote" in capsys.readouterr().err


def test_a_rig_checklist_is_folded_into_the_report(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "rig.toml").write_text(
        'rig = "yam-a"\ndate = "2026-12-13"\noperator = "joao"\ncameras_unmoved = false\n',
        encoding="utf-8",
    )
    main(["check", "baseline.json", "same.json", "--rig", "rig.toml"])
    out = capsys.readouterr().out
    assert "cameras moved" in out


def test_a_folder_holding_one_log_is_accepted(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "run").mkdir()
    make_log(workspace / "run" / "only.json", flat(6, 1.0))
    assert main(["check", "baseline.json", "run"]) == 0


def test_the_config_is_found_in_the_ci_folder(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "gate.toml").unlink()
    (workspace / "ci").mkdir()
    (workspace / "ci" / "gate.toml").write_text(CONFIG, encoding="utf-8")
    assert main(["check", "baseline.json", "same.json"]) == 0


def test_no_config_anywhere_is_a_clear_error(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "gate.toml").unlink()
    with pytest.raises(SystemExit, match="no gate config found"):
        main(["check", "baseline.json", "same.json"])


def test_an_explicit_config_wins(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (workspace / "other.toml").write_text(
        CONFIG.replace("min_scenes = 6", "min_scenes = 30"), encoding="utf-8"
    )
    assert main(["check", "baseline.json", "same.json", "--config", "other.toml"]) == 3


def test_a_configured_rubric_nobody_scored_is_reported(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "gate.toml").write_text(
        CONFIG + "\n[rubrics.safe]\nzero_tolerance = true\nmargin = 0.0\n", encoding="utf-8"
    )
    main(["check", "baseline.json", "same.json"])
    assert "which neither log scored" in capsys.readouterr().out


def test_history_prints_a_table(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    make_log(
        workspace / "runs" / "a.json",
        flat(6, 1.0),
        benchmark={"name": "reach", "version": "1"},
        created="2026-12-01",
    )
    assert main(["history", "runs", "--benchmark", "reach"]) == 0
    assert "| Date | Version |" in capsys.readouterr().out


def test_history_can_be_written_as_json_lines(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_log(
        workspace / "runs" / "a.json",
        flat(6, 1.0),
        benchmark={"name": "reach", "version": "1"},
    )
    assert main(["history", "runs", "--benchmark", "reach", "--out", "out/h.jsonl"]) == 0
    assert (workspace / "out" / "h.jsonl").read_text(encoding="utf-8").count("\n") == 1
    assert "wrote" in capsys.readouterr().err


def test_history_can_print_json(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    make_log(
        workspace / "runs" / "a.json",
        flat(6, 1.0),
        benchmark={"name": "reach", "version": "1"},
    )
    main(["history", "runs", "--benchmark", "reach", "--json"])
    assert json.loads(capsys.readouterr().out)[0]["benchmark"] == "reach"


def test_plan_sizes_an_experiment(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    make_log(workspace / "pilot-a.json", flat(20, 1.0))
    make_log(workspace / "pilot-b.json", {**flat(19, 1.0), "scene-19": 0.0})
    assert main(["plan", "pilot-a.json", "pilot-b.json", "--margin", "0.10"]) == 0
    out = capsys.readouterr().out
    assert "sigma from the pilot:" in out
    assert "scenes x 5 trials" in out
    assert "A/A test:" in out


def test_plan_warns_when_the_rig_reports_a_drop(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_log(workspace / "pilot-a.json", flat(20, 1.0))
    make_log(workspace / "pilot-b.json", flat(20, 0.0))
    assert main(["plan", "pilot-a.json", "pilot-b.json", "--margin", "0.10"]) == 1
    assert "fix it before gating" in capsys.readouterr().out


def test_plan_can_print_json(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    make_log(workspace / "pilot-a.json", flat(20, 1.0))
    make_log(workspace / "pilot-b.json", {**flat(19, 1.0), "scene-19": 0.0})
    main(["plan", "pilot-a.json", "pilot-b.json", "--margin", "0.1", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["rubric"] == "success"
    assert data["aa"]["trusted"] is True
    assert data["budget"]["trials_per_scene"] == 5


def test_plan_refuses_a_log_with_no_rubric(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_log(workspace / "empty.json", {}, rubrics=[])
    with pytest.raises(SystemExit, match="scored no rubric"):
        main(["plan", "empty.json", "baseline.json", "--margin", "0.1"])


def test_plan_takes_the_rubric_by_name(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    make_log(workspace / "pilot-a.json", flat(20, 1.0))
    make_log(workspace / "pilot-b.json", {**flat(19, 1.0), "scene-19": 0.0})
    main(["plan", "pilot-a.json", "pilot-b.json", "--margin", "0.1", "--rubric", "success"])
    assert "rubric: success" in capsys.readouterr().out


def test_a_missing_log_is_one_line_not_a_traceback(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["check", "baseline.json", "absent.json"]) == 2
    captured = capsys.readouterr()
    assert captured.err.startswith("error: ")
    assert "neither a log file nor a folder" in captured.err


def test_the_parser_names_the_program() -> None:
    parser = build_parser()
    assert parser.prog == "aegon-robots-gate"
    with pytest.raises(SystemExit):
        parser.parse_args([])


# -- failure groups -----------------------------------------------------------


def test_groups_lists_what_appeared(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["groups", "baseline.json", "worse.json"]) == 0
    out = capsys.readouterr().out
    assert "## success" in out
    assert "| new | `success | none` | 0 | 30 | +30 |" in out


def test_groups_can_print_json(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(["groups", "baseline.json", "worse.json", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["groups"]["success"][0]["status"] == "new"
    assert data["groups"]["success"][0]["delta"] == 30


def test_groups_needs_a_shared_rubric(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    make_log(workspace / "other.json", flat(6, 1.0), rubric="accuracy")
    with pytest.raises(SystemExit, match="share no rubric"):
        main(["groups", "baseline.json", "other.json"])


def test_groups_can_name_one_rubric(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main(["groups", "baseline.json", "worse.json", "--rubric", "success"])
    assert "## success" in capsys.readouterr().out


def test_groups_honours_a_threshold(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # At the default threshold these two runs have no failures at all; raising it
    # above their score makes every trial of both runs a failure, and the counts
    # prove the flag reached the grouping.
    main(["groups", "baseline.json", "same.json", "--below", "1.5"])
    assert "| same | `success | none` | 30 | 30 | +0 |" in capsys.readouterr().out


# -- drafting a regression suite ----------------------------------------------


def test_cases_drafts_the_failing_scenes(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["cases", "worse.json", "--out", "out/regressions.toml"]) == 0
    out = capsys.readouterr()
    assert "6 failing scene(s)" in out.out
    assert "scene-0" in out.out
    assert "confirm each one" in out.out
    assert (workspace / "out" / "regressions.toml").is_file()


def test_cases_on_a_clean_run_drafts_nothing(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["cases", "baseline.json"]) == 0
    assert "0 failing scene(s)" in capsys.readouterr().out


def test_cases_refuses_a_rubric_the_log_never_scored(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit, match="scored no rubric 'accuracy'"):
        main(["cases", "worse.json", "--rubric", "accuracy"])


def test_cases_refuses_a_log_with_no_rubric(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_log(workspace / "empty.json", {}, rubrics=[])
    with pytest.raises(SystemExit, match="scored no rubric, so nothing failed"):
        main(["cases", "empty.json"])


# -- checking a published suite -----------------------------------------------


SUITE = """
version = "1"

[[case]]
scene_id = "scene-0"
rubric = "success"
instruction = "reach the cube"
confirmed_by = "joao"
objects = "cube at 0.8, 0.8"
"""


def test_regressions_scores_a_suite(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (workspace / "regressions.toml").write_text(SUITE, encoding="utf-8")
    assert main(["regressions", "regressions.toml", "worse.json", "baseline.json"]) == 0
    out = capsys.readouterr().out
    assert "Regressions v1" in out
    assert "FIXED" in out


def test_regressions_prints_json(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (workspace / "regressions.toml").write_text(SUITE, encoding="utf-8")
    main(["regressions", "regressions.toml", "baseline.json", "worse.json", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["version"] == "1"
    assert data["cases"][0]["status"] == "STILL_FAILING"
    assert data["warnings"] == []


def test_regressions_warns_about_an_unconfirmed_case(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "draft.toml").write_text(
        'version = "1"\n[[case]]\nscene_id = "scene-0"\nrubric = "success"\n',
        encoding="utf-8",
    )
    main(["regressions", "draft.toml", "baseline.json", "worse.json"])
    captured = capsys.readouterr()
    assert "case(s) unconfirmed" in captured.err
    assert "UNCONFIRMED" in captured.out


def test_check_reports_the_suite_separately(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (workspace / "regressions.toml").write_text(SUITE, encoding="utf-8")
    main(["check", "worse.json", "baseline.json", "--regressions", "regressions.toml"])
    out = capsys.readouterr().out
    assert "## Regressions" in out
    assert "Reported separately" in out
    assert out.index("## Regressions") < out.index("## Runs")


def test_check_json_carries_the_suite(workspace: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (workspace / "regressions.toml").write_text(SUITE, encoding="utf-8")
    main(["check", "worse.json", "baseline.json", "--regressions", "regressions.toml", "--json"])
    data = json.loads(capsys.readouterr().out)
    assert data["regressions"]["version"] == "1"
    assert data["regressions"]["cases"][0]["status"] == "FIXED"


def test_check_without_a_suite_reports_no_suite(
    workspace: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["check", "baseline.json", "same.json", "--json"])
    assert json.loads(capsys.readouterr().out)["regressions"] is None
