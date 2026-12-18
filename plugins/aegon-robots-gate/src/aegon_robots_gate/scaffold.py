"""Scaffold a repository for ``aegon-robots-gate``.

``init`` writes the two files a team needs before the first run: a validated
``gate.toml`` with an explicit margin, and an optional GitHub Actions workflow
that calls the real ``check`` command and preserves its CI exit code.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from aegon_robots.errors import ConfigError
from aegon_robots_gate.config import parse_config

_DEFAULT_RUBRICS = ("success",)


@dataclass(frozen=True)
class InitResult:
    """Files written by ``init``."""

    config: Path
    workflow: Path | None


def _validate_rubric(name: str) -> str:
    cleaned = name.strip()
    if not cleaned or not all(char.isalnum() or char in "_-" for char in cleaned):
        raise ConfigError(
            f"rubric name {name!r} must be non-empty and contain only letters, digits, '_' or '-'"
        )
    return cleaned


def render_config(
    rubrics: Sequence[str] = _DEFAULT_RUBRICS,
    *,
    margin: float = 0.10,
    min_scenes: int = 30,
) -> str:
    """Return a validated starter ``gate.toml``."""
    names = tuple(dict.fromkeys(_validate_rubric(name) for name in rubrics))
    if not names:
        raise ConfigError("at least one --rubric is required")
    lines = [
        "[gate]",
        f"min_scenes = {min_scenes}",
        "min_coverage = 0.95",
        'on_inconclusive = "fail"',
    ]
    for name in names:
        lines.extend(("", f"[rubrics.{name}]", f"margin = {margin}"))
    text = "\n".join(lines) + "\n"
    parse_config(text, source="gate.toml")
    return text


def render_workflow() -> str:
    """Return a GitHub Actions workflow that runs ``check`` and preserves its exit code."""
    return """name: Regression gate

on:
  pull_request:
  workflow_dispatch:

permissions:
  contents: read

jobs:
  gate:
    runs-on: ubuntu-latest
    env:
      # Replace these paths with the baseline and candidate EvalLog files
      # produced by your evaluation job.
      GATE_BASELINE: logs/baseline.json
      GATE_CANDIDATE: logs/candidate.json
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.11"
      - name: Install Aegon Gate
        run: python -m pip install "aegon-robots-gate>=0.1"
      - name: Run regression gate
        shell: bash
        run: |
          set +e
          aegon-robots-gate check "$GATE_BASELINE" "$GATE_CANDIDATE" \
            --config gate.toml --report gate-report.md
          code=$?
          if [ -f gate-report.md ]; then
            cat gate-report.md >> "$GITHUB_STEP_SUMMARY"
          fi
          exit "$code"
"""


def run_init(
    directory: Path,
    *,
    force: bool = False,
    rubrics: Sequence[str] = _DEFAULT_RUBRICS,
    margin: float = 0.10,
    min_scenes: int = 30,
    ci: str = "github",
) -> int:
    """Write starter files into ``directory`` and return a process exit code."""
    if ci not in {"github", "none"}:
        raise ConfigError(f"unsupported CI template {ci!r}; choose 'github' or 'none'")
    config_text = render_config(rubrics, margin=margin, min_scenes=min_scenes)
    root = directory.resolve()
    config_path = root / "gate.toml"
    workflow_path = root / ".github" / "workflows" / "gate.yml" if ci == "github" else None
    targets = [config_path] + ([workflow_path] if workflow_path is not None else [])
    existing = [path for path in targets if path.exists()]
    if existing and not force:
        names = ", ".join(str(path.relative_to(root)) for path in existing)
        print(f"error: refusing to overwrite {names}; pass --force to replace", file=sys.stderr)
        return 2

    root.mkdir(parents=True, exist_ok=True)
    config_path.write_text(config_text, encoding="utf-8")
    if workflow_path is not None:
        workflow_path.parent.mkdir(parents=True, exist_ok=True)
        workflow_path.write_text(render_workflow(), encoding="utf-8")

    print(f"wrote {config_path}")
    if workflow_path is not None:
        print(f"wrote {workflow_path}")
    print("\nNext:")
    print("  1. replace logs/baseline.json and logs/candidate.json with your EvalLog files")
    print(
        "  2. run: aegon-robots-gate check logs/baseline.json logs/candidate.json "
        "--config gate.toml"
    )
    return 0
