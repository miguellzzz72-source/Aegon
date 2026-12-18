"""Self-contained demo for ``aegon-robots-gate``.

The demo writes a small gate configuration, a baseline log and four candidate
logs, then runs the real ``check`` command against each pair. It is a smoke
test for the product's public contract: the verdict and the CI exit code.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aegon_robots.log import EvalLog, EvalResults, EvalSpec, EvalStats, SceneResult

_CONFIG = """[gate]
min_scenes = 6
min_coverage = 0.95

[rubrics.success]
margin = 0.10
"""

_STRICT_CONFIG = _CONFIG.replace("min_scenes = 6", "min_scenes = 30")


@dataclass(frozen=True)
class Scenario:
    """One expected verdict from the demo."""

    name: str
    verdict: str
    exit_code: int
    baseline: str
    candidate: str
    config: str


_SCENARIOS = (
    Scenario("same policy", "NOT_WORSE", 0, "baseline.json", "candidate-same.json", "gate.toml"),
    Scenario(
        "regressed policy",
        "REGRESSED",
        1,
        "baseline.json",
        "candidate-worse.json",
        "gate.toml",
    ),
    Scenario(
        "different task",
        "NOT_COMPARABLE",
        2,
        "baseline.json",
        "candidate-other-task.json",
        "gate.toml",
    ),
    Scenario(
        "too few scenes",
        "INCONCLUSIVE",
        3,
        "baseline.json",
        "candidate-same.json",
        "gate-strict.toml",
    ),
)


def _write_log(
    path: Path,
    scores: dict[str, float],
    *,
    task: str = "pick",
    trials: int = 5,
) -> None:
    """Write one minimal schema-v3 eval log, matching the gate test builders."""
    rubric = {"name": "success", "kind": "capability"}
    samples = []
    for scene_id, value in scores.items():
        epochs: tuple[dict[str, float | None], ...] = tuple(
            {"success": value} for _ in range(trials)
        )
        samples.append(
            SceneResult(
                scene_id=scene_id,
                status="success",
                reduced={"success": value},
                epochs=epochs,
                rubrics=(rubric,),
                record_ids=tuple(f"rec-{scene_id}-{n}" for n in range(trials)),
                record_dirs=tuple(f"records/rec-{scene_id}-{n}" for n in range(trials)),
                termination_reasons=tuple("success" for _ in range(trials)),
            )
        )
    log = EvalLog(
        version=3,
        status="success",
        eval=EvalSpec(
            task=task,
            policy="demo-policy",
            embodiment="cubepick",
            created="2026-12-18T00:00:00+00:00",
            aegon_robots_version="0.6.0",
            git_commit="demo",
            policy_config={"temperature": 0.0},
            embodiment_info={"control_hz": 10.0},
            reducer="mean",
            max_steps=80,
            grader="operator",
            grader_config={},
            benchmark=None,
            rubrics=[rubric],
        ),
        results=EvalResults(total_scenes=len(samples), total_trials=len(samples) * trials),
        stats=EvalStats(
            started_at="2026-12-18T00:00:00+00:00",
            completed_at="2026-12-18T00:00:00+00:00",
            duration_s=1.0,
            total_steps=0,
        ),
        samples=tuple(samples),
    )
    path.write_text(json.dumps(log.to_dict(), indent=2) + "\n", encoding="utf-8")


def _prepare(out: Path) -> None:
    """Write the demo configs and logs into ``out``."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "gate.toml").write_text(_CONFIG, encoding="utf-8")
    (out / "gate-strict.toml").write_text(_STRICT_CONFIG, encoding="utf-8")
    baseline = {f"scene-{index}": 1.0 for index in range(8)}
    _write_log(out / "baseline.json", baseline)
    _write_log(out / "candidate-same.json", baseline)
    _write_log(out / "candidate-worse.json", {f"scene-{index}": 0.0 for index in range(8)})
    _write_log(out / "candidate-other-task.json", baseline, task="stack")


def _run_check(out: Path, scenario: Scenario) -> tuple[int, str]:
    """Run the real CLI in-process and return its exit code and stdout."""
    from aegon_robots_gate.cli import main

    stdout = io.StringIO()
    stderr = io.StringIO()
    argv = [
        "check",
        str(out / scenario.baseline),
        str(out / scenario.candidate),
        "--config",
        str(out / scenario.config),
    ]
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue()


def run_demo(out: Path, *, as_json: bool = False) -> int:
    """Run every scenario, print a summary, and return 0 only if all match."""
    _prepare(out)
    results: list[dict[str, Any]] = []
    for scenario in _SCENARIOS:
        code, report = _run_check(out, scenario)
        match = re.search(r"Verdict: (\w+)", report)
        verdict = match.group(1) if match else "UNKNOWN"
        results.append(
            {
                "name": scenario.name,
                "expected_verdict": scenario.verdict,
                "expected_exit": scenario.exit_code,
                "verdict": verdict,
                "exit_code": code,
                "ok": verdict == scenario.verdict and code == scenario.exit_code,
            }
        )

    ok = all(item["ok"] for item in results)
    if as_json:
        print(json.dumps({"out": str(out), "ok": ok, "scenarios": results}, indent=2))
    else:
        print(f"Aegon Gate demo — artifacts in {out}")
        for item in results:
            status = "PASS" if item["ok"] else "FAIL"
            print(f"  [{status}] {item['name']}: {item['verdict']} (exit {item['exit_code']})")
        print("\nTry it by hand:")
        print(f"  cd {out}")
        print("  aegon-robots-gate check baseline.json candidate-same.json")
    return 0 if ok else 1
