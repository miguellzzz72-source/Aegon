"""``init`` is the first command a new team runs, so pin what it writes."""

from __future__ import annotations

from pathlib import Path

import pytest

from aegon_robots_gate.cli import main
from aegon_robots_gate.config import parse_config


def test_init_writes_valid_config_and_github_workflow(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    assert main(["init", "--dir", str(root)]) == 0

    config = parse_config((root / "gate.toml").read_text(encoding="utf-8"))
    assert config.min_scenes == 30
    assert config.min_coverage == 0.95
    assert set(config.rubrics) == {"success"}
    assert config.rubrics["success"].margin == 0.10

    workflow = (root / ".github" / "workflows" / "gate.yml").read_text(encoding="utf-8")
    assert "aegon-robots-gate check" in workflow
    assert "GITHUB_STEP_SUMMARY" in workflow
    assert 'exit "$code"' in workflow
    assert "wrote" in capsys.readouterr().out


def test_init_honours_custom_rubrics_and_gate_settings(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    argv = [
        "init",
        "--dir",
        str(root),
        "--rubric",
        "success",
        "--rubric",
        "safety",
        "--margin",
        "0.05",
        "--min-scenes",
        "12",
        "--ci",
        "none",
    ]
    assert main(argv) == 0

    config = parse_config((root / "gate.toml").read_text(encoding="utf-8"))
    assert set(config.rubrics) == {"success", "safety"}
    assert config.rubrics["safety"].margin == 0.05
    assert config.min_scenes == 12
    assert not (root / ".github").exists()


def test_init_refuses_to_overwrite_without_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "gate.toml").write_text("original", encoding="utf-8")

    assert main(["init", "--dir", str(root)]) == 2
    assert (root / "gate.toml").read_text(encoding="utf-8") == "original"
    assert not (root / ".github").exists()
    assert "--force" in capsys.readouterr().err


def test_init_force_replaces_existing_files(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    assert main(["init", "--dir", str(root)]) == 0
    (root / "gate.toml").write_text("stale", encoding="utf-8")
    (root / ".github" / "workflows" / "gate.yml").write_text("stale", encoding="utf-8")

    assert main(["init", "--dir", str(root), "--force", "--margin", "0.2"]) == 0

    config = parse_config((root / "gate.toml").read_text(encoding="utf-8"))
    assert config.rubrics["success"].margin == 0.2
    workflow = (root / ".github" / "workflows" / "gate.yml").read_text(encoding="utf-8")
    assert "aegon-robots-gate check" in workflow


def test_init_rejects_invalid_values(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["init", "--dir", str(tmp_path), "--margin", "-0.1"]) == 2
    assert "margin" in capsys.readouterr().err
    assert main(["init", "--dir", str(tmp_path), "--rubric", "bad name"]) == 2
    assert "rubric name" in capsys.readouterr().err
