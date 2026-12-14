"""Builders for saved logs, so each test states only the field it is about."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from aegon_robots.log import EvalLog, EvalResults, EvalSpec, EvalStats, SceneResult


def _approval(guards: Sequence[str]) -> tuple[dict[str, Any], ...]:
    """The transcript events of a trial where ``guards`` rewrote the proposed action."""
    return (
        {
            "kind": "approval",
            "t": 0,
            "data": {
                "modified": True,
                "detail": None,
                "guards": [{"guard": name, "before": [0.0], "after": [0.0]} for name in guards],
            },
        },
    )


def make_log(
    path: Path,
    scores: Mapping[str, float | None] | None = None,
    *,
    rubric: str = "success",
    kind: str = "capability",
    rubrics: list[dict[str, Any]] | None = None,
    task: str = "demo",
    policy: str = "scripted",
    checkpoint: str | None = None,
    embodiment: str = "cubepick",
    embodiment_info: Mapping[str, Any] | None = None,
    reducer: str = "mean",
    max_steps: int = 80,
    grader: str = "operator",
    grader_config: Mapping[str, Any] | None = None,
    benchmark: Mapping[str, str] | None = None,
    git_commit: str | None = "deadbeef",
    version: str = "1.0.0",
    created: str = "2026-12-13T00:00:00+00:00",
    trials: int = 5,
    records: bool = False,
    per_trial: Mapping[str, Mapping[str, Any]] | None = None,
) -> Path:
    """Write one eval log to ``path`` and return the path.

    ``scores`` maps a scene id to its reduced score; ``None`` means the run
    produced no score for that scene, which is what a failed reduction looks
    like in a log. ``per_trial`` overrides one scene's trials: ``values`` (the
    per-trial scores), ``terminations`` (how each trial ended) and ``guards``
    (trial index to the guards that rewrote its action).
    """
    resolved = {"scene-0": 1.0} if scores is None else dict(scores)
    described = rubrics if rubrics is not None else [{"name": rubric, "kind": kind}]
    samples = []
    for scene, value in resolved.items():
        spec = (per_trial or {}).get(scene, {})
        values: list[float | None] = list(spec.get("values", [value] * trials))
        count = len(values)
        epochs = tuple({rubric: item} for item in values)
        reasons = tuple(spec.get("terminations", ["success"] * count))
        interventions = spec.get("guards", {})
        samples.append(
            SceneResult(
                scene_id=scene,
                status="success" if value is not None else "error",
                reduced={} if value is None else {rubric: value},
                epochs=epochs,
                rubrics=tuple(described),
                record_ids=tuple(f"rec-{scene}-{n}" for n in range(count)) if records else (),
                record_dirs=(
                    tuple(f"records/rec-{scene}-{n}" for n in range(count)) if records else ()
                ),
                termination_reasons=reasons,
                events=tuple(
                    _approval(interventions[index]) if index in interventions else ()
                    for index in range(count)
                ),
            )
        )
    log = EvalLog(
        version=3,
        status="success",
        eval=EvalSpec(
            task=task,
            policy=policy,
            embodiment=embodiment,
            created=created,
            aegon_robots_version=version,
            git_commit=git_commit,
            policy_checkpoint=checkpoint,
            policy_config={"temperature": 0.0},
            embodiment_info=dict(embodiment_info or {"control_hz": 10.0}),
            reducer=reducer,
            max_steps=max_steps,
            grader=grader,
            grader_config=dict(grader_config or {}),
            benchmark=dict(benchmark) if benchmark is not None else None,
            rubrics=described,
        ),
        results=EvalResults(total_scenes=len(samples), total_trials=len(samples) * trials),
        stats=EvalStats(
            started_at=created,
            completed_at=created,
            duration_s=1.0,
            total_steps=0,
        ),
        samples=tuple(samples),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(log.to_dict(), indent=2) + "\n", encoding="utf-8")
    return path


def flat(count: int, value: float = 1.0, *, prefix: str = "scene") -> dict[str, float]:
    """``count`` scenes that all scored ``value``."""
    return {f"{prefix}-{index}": value for index in range(count)}
