"""Reading a run: which file, which log, and whose corrections count."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from aegon_robots.annotation import annotations_path
from aegon_robots.errors import ConfigError
from aegon_robots.log import read_eval_log
from aegon_robots_gate.adapter import RunLog, resolve_log
from conftest import make_log

#: A rubric scored from a recorded judgement, which is the only kind re-scoring rebuilds.
JUDGED = [
    {"name": "success", "kind": "capability", "scorer": "operator", "rescored_by": "operator"}
]


def test_a_log_file_resolves_to_itself(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json")
    assert resolve_log(path) == path


def test_a_folder_with_one_log_resolves_to_it(tmp_path: Path) -> None:
    path = make_log(tmp_path / "logs" / "run.json")
    assert resolve_log(tmp_path / "logs") == path


def test_a_folder_with_no_log_is_an_error(tmp_path: Path) -> None:
    folder = tmp_path / "logs"
    folder.mkdir()
    with pytest.raises(ConfigError, match="holds no eval log"):
        resolve_log(folder)


def test_a_folder_with_two_logs_is_an_error(tmp_path: Path) -> None:
    folder = tmp_path / "logs"
    make_log(folder / "a.json")
    make_log(folder / "b.json")
    with pytest.raises(ConfigError, match="holds 2 eval logs"):
        resolve_log(folder)


def test_a_path_that_is_neither_file_nor_folder_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="neither a log file nor a folder"):
        resolve_log(tmp_path / "nowhere.json")


def test_a_run_exposes_its_scores_rubrics_and_benchmark(tmp_path: Path) -> None:
    path = make_log(
        tmp_path / "run.json",
        {"scene-0": 1.0, "scene-1": 0.0},
        benchmark={"name": "reach", "version": "2"},
    )
    run = RunLog.load(path)
    assert run.scores("success") == {"scene-0": 1.0, "scene-1": 0.0}
    assert run.rubrics() == ("success",)
    assert run.benchmark == {"name": "reach", "version": "2"}
    assert "demo" in run.label and "scripted" in run.label


def test_a_run_without_a_benchmark_says_so(tmp_path: Path) -> None:
    assert RunLog.load(make_log(tmp_path / "run.json")).benchmark is None


def test_a_scene_with_no_reduction_reads_as_unscored(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json", {"scene-0": 1.0, "scene-1": None})
    assert RunLog.load(path).scores("success") == {"scene-0": 1.0, "scene-1": None}


def test_human_corrections_are_applied_before_the_gate_sees_a_score(tmp_path: Path) -> None:
    """A judgement edited after the run must count on both sides of a comparison."""
    path = make_log(tmp_path / "run.json", {"scene-0": 1.0}, rubrics=JUDGED, records=True)
    corrections = [
        {
            "record_id": f"rec-scene-0-{trial}",
            "kind": "judgement",
            "value": "no",
            "author": "joao",
            "source": "editor",
            "rubric": "success",
        }
        for trial in range(5)
    ]
    annotations_path(path).write_text(
        "".join(json.dumps(item) + "\n" for item in corrections), encoding="utf-8"
    )
    run = RunLog.load(path)
    assert run.log.samples[0].reduced["success"] == 1.0
    assert run.scores("success") == {"scene-0": 0.0}
    assert len(run.annotations) == 5


def test_a_rubric_scored_from_the_trajectory_keeps_its_recorded_score(tmp_path: Path) -> None:
    """Only rubrics that read judgements are re-scored; a scorer's number stands."""
    path = make_log(tmp_path / "run.json", {"scene-0": 1.0}, records=True)
    annotations_path(path).write_text(
        json.dumps(
            {
                "record_id": "rec-scene-0-0",
                "kind": "judgement",
                "value": "no",
                "author": "joao",
                "source": "editor",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert RunLog.load(path).scores("success") == {"scene-0": 1.0}


def test_evidence_names_the_records_of_a_dropped_scene(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json", {"scene-0": 1.0, "scene-1": 0.0}, records=True)
    run = RunLog.load(path)
    evidence = run.record_evidence("scene-1")
    assert evidence["record_ids"] == [f"rec-scene-1-{trial}" for trial in range(5)]
    assert evidence["record_dirs"] == [f"records/rec-scene-1-{trial}" for trial in range(5)]
    assert evidence["files"] == []


def test_evidence_lists_the_rerun_file_when_one_sits_beside_the_log(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json", {"scene-0": 0.0})
    path.with_suffix(".rrd").write_bytes(b"RRD")
    assert RunLog.load(path).record_evidence("scene-0")["files"] == [str(path.with_suffix(".rrd"))]


def test_evidence_lists_the_frame_folder_when_frames_were_stored(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json", {"scene-0": 0.0})
    log = read_eval_log(str(path))
    frames = tmp_path / "frames" / "run"
    run = RunLog(path=path, log=replace(log, stats=replace(log.stats, frames_dir=str(frames))))
    assert run.record_evidence("scene-0")["files"] == [str(frames)]


def test_evidence_of_an_unknown_scene_is_empty(tmp_path: Path) -> None:
    run = RunLog.load(make_log(tmp_path / "run.json"))
    assert run.record_evidence("absent") == {"record_ids": [], "record_dirs": [], "files": []}
