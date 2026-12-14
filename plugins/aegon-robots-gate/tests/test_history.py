"""History rebuilt from the logs: the trend, and never a stored number to trust."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aegon_robots_gate.config import parse_config
from aegon_robots_gate.history import (
    build_history,
    find_logs,
    is_eval_log,
    render_table,
    write_jsonl,
)
from conftest import flat, make_log

CONFIG = parse_config("[gate]\nmin_scenes = 6\n[rubrics.success]\nmargin = 0.10\n")


def _benchmark_runs(tmp_path: Path) -> list[Path]:
    """Two runs of version 1 (the second worse) and one of version 2."""
    reach = {"name": "reach", "version": "1"}
    return [
        make_log(tmp_path / "v1-a.json", flat(6, 1.0), benchmark=reach, created="2026-12-01"),
        make_log(
            tmp_path / "v1-b.json",
            flat(6, 0.0),
            benchmark=reach,
            created="2026-12-02",
        ),
        make_log(
            tmp_path / "v2-a.json",
            flat(6, 1.0),
            benchmark={"name": "reach", "version": "2"},
            created="2026-12-03",
        ),
    ]


def test_a_folder_is_scanned_without_descending_into_trial_records(tmp_path: Path) -> None:
    log = make_log(tmp_path / "logs" / "run.json")
    record = tmp_path / "logs" / "records" / "rec-1" / "record.json"
    record.parent.mkdir(parents=True)
    record.write_text("{}", encoding="utf-8")
    assert find_logs(tmp_path / "logs") == [log]


def test_a_single_file_is_its_own_scan(tmp_path: Path) -> None:
    log = make_log(tmp_path / "run.json")
    assert find_logs(log) == [log]


def test_a_file_that_is_not_a_log_is_skipped(tmp_path: Path) -> None:
    assert not is_eval_log(make_log(tmp_path / "run.json").with_name("other.json"))


def test_a_non_log_file_in_the_scan_contributes_no_rows(tmp_path: Path) -> None:
    notes = tmp_path / "notes.json"
    notes.write_text(json.dumps({"hello": "world"}), encoding="utf-8")
    log = make_log(tmp_path / "a.json", flat(6), benchmark={"name": "reach", "version": "1"})
    rows = build_history([notes, log], benchmark="reach", config=CONFIG)
    assert len(rows) == 1


def test_a_later_run_with_nothing_paired_gets_no_interval(tmp_path: Path) -> None:
    reach = {"name": "reach", "version": "1"}
    paths = [
        make_log(
            tmp_path / "a.json",
            {"scene-a": 1.0, "scene-b": 1.0},
            benchmark=reach,
            created="2026-12-01",
        ),
        make_log(
            tmp_path / "b.json",
            {"scene-c": 1.0},
            benchmark=reach,
            created="2026-12-02",
        ),
    ]
    rows = build_history(paths, benchmark="reach", config=CONFIG)
    assert rows[-1].ci is None
    assert rows[-1].status == "NOT_COMPARABLE"


def test_a_json_object_without_the_log_shape_is_not_a_log(tmp_path: Path) -> None:
    path = tmp_path / "notes.json"
    path.write_text(json.dumps({"hello": "world"}), encoding="utf-8")
    assert not is_eval_log(path)


def test_a_file_that_is_not_json_is_not_a_log(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    assert not is_eval_log(path)


def test_history_is_one_row_per_run_and_rubric(tmp_path: Path) -> None:
    rows = build_history(_benchmark_runs(tmp_path), benchmark="reach", config=CONFIG)
    assert len(rows) == 3
    assert [row.status for row in rows] == ["NOT_WORSE", "REGRESSED", "NOT_WORSE"]
    assert rows[0].reason == "baseline for this version"
    assert rows[0].ci is None
    assert rows[1].ci is not None
    assert rows[1].scenes == 6
    assert rows[0].mean == pytest.approx(1.0)
    assert rows[1].mean == pytest.approx(0.0)


def test_each_version_starts_its_own_baseline(tmp_path: Path) -> None:
    rows = build_history(_benchmark_runs(tmp_path), benchmark="reach", config=CONFIG)
    assert rows[2].version == "2"
    assert rows[2].reason == "baseline for this version"


def test_runs_of_another_benchmark_are_ignored(tmp_path: Path) -> None:
    paths = [
        make_log(tmp_path / "a.json", flat(6), benchmark={"name": "other", "version": "1"}),
        make_log(tmp_path / "b.json", flat(6)),
    ]
    assert build_history(paths, benchmark="reach", config=CONFIG) == []


def test_a_rubric_the_config_does_not_gate_is_skipped(tmp_path: Path) -> None:
    path = make_log(tmp_path / "a.json", flat(6), benchmark={"name": "reach", "version": "1"})
    config = parse_config("[rubrics.accuracy]\nmargin = 0.1\n")
    assert build_history([path], benchmark="reach", config=config) == []


def test_a_rubric_with_no_scores_produces_no_row(tmp_path: Path) -> None:
    path = make_log(
        tmp_path / "a.json",
        {"scene-0": None},
        benchmark={"name": "reach", "version": "1"},
    )
    assert build_history([path], benchmark="reach", config=CONFIG) == []


def test_the_table_names_the_version_and_the_verdict(tmp_path: Path) -> None:
    rows = build_history(_benchmark_runs(tmp_path), benchmark="reach", config=CONFIG)
    table = render_table(rows)
    assert table.startswith("| Date | Version |")
    assert "| 2026-12-02 | 1 | scripted |" in table
    assert "REGRESSED" in table


def test_an_empty_history_says_so() -> None:
    assert render_table([]) == "no runs recorded for this benchmark\n"


def test_history_is_written_as_json_lines(tmp_path: Path) -> None:
    rows = build_history(_benchmark_runs(tmp_path), benchmark="reach", config=CONFIG)
    written = write_jsonl(rows, tmp_path / "out" / "history.jsonl")
    lines = written.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3
    first = json.loads(lines[0])
    assert first["benchmark"] == "reach"
    assert first["ci"] is None
    assert json.loads(lines[1])["ci"] is not None
