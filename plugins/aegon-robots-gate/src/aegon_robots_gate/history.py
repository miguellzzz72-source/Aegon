"""Metric history per benchmark, rebuilt from the logs on every call.

The logs stay the source of truth, so history is a view and never a store: CI
needs no write access to the repository, and a deleted index cannot disagree
with the runs it indexed. Points are only ever compared within one benchmark
version, because a version bump means the scenes or rubrics changed.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from statistics import mean
from typing import Any

from aegon_robots.evidence import bootstrap_interval, paired_diffs
from aegon_robots_gate.adapter import RunLog
from aegon_robots_gate.config import GateConfig
from aegon_robots_gate.decide import NOT_WORSE, decide


def find_logs(root: str | Path) -> list[Path]:
    """Every ``*.json`` under ``root`` that could be an eval log, in path order.

    Trial records live in ``records/<id>/record.json`` and are skipped by
    folder; the rest are checked by shape when they are read.
    """
    base = Path(root)
    if base.is_file():
        return [base]
    return [
        path
        for path in sorted(base.rglob("*.json"))
        if "records" not in path.relative_to(base).parts[:-1]
    ]


def is_eval_log(path: Path) -> bool:
    """Whether ``path`` holds an eval log rather than some other JSON file."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and {"version", "eval", "results"} <= set(data)


@dataclass(frozen=True)
class HistoryRow:
    """One run's result for one rubric, with the verdict against its version's baseline."""

    log: str
    date: str
    benchmark: str
    version: str
    policy: str
    checkpoint: str
    git_commit: str
    rubric: str
    mean: float | None
    ci: tuple[float, float] | None
    scenes: int
    status: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        """The row as JSON-safe data."""
        data = asdict(self)
        data["ci"] = list(self.ci) if self.ci else None
        return data


def _finite(scores: Mapping[str, float | None]) -> list[float]:
    return [value for value in scores.values() if value is not None]


def build_history(
    paths: Iterable[str | Path],
    *,
    benchmark: str,
    config: GateConfig,
) -> list[HistoryRow]:
    """One row per run and rubric for ``benchmark``, oldest first within each version.

    The first run of a version is that version's baseline; every later run is
    decided against it. Runs of another benchmark are ignored, and a rubric the
    config does not gate is skipped.
    """
    runs: list[RunLog] = []
    for path in paths:
        candidate = Path(path)
        if not is_eval_log(candidate):
            continue
        run = RunLog.load(candidate)
        recorded = run.benchmark
        if recorded is not None and recorded.get("name") == benchmark:
            runs.append(run)
    runs.sort(key=lambda run: (run.log.eval.created, str(run.path)))

    rows: list[HistoryRow] = []
    baselines: dict[str, RunLog] = {}
    for run in runs:
        version = str((run.benchmark or {}).get("version", ""))
        base = baselines.setdefault(version, run)
        for rubric in sorted(config.rubrics):
            rule = config.rubrics[rubric]
            scores = run.scores(rubric)
            values = _finite(scores)
            if not values:
                continue
            ci: tuple[float, float] | None = None
            if base is run:
                status, reason, scenes = NOT_WORSE, "baseline for this version", len(values)
            else:
                paired = paired_diffs(
                    base.scores(rubric), scores, higher_is_better=rule.higher_is_better
                )
                verdict = decide(
                    base.scores(rubric),
                    scores,
                    margin=rule.margin,
                    min_scenes=config.min_scenes,
                    min_coverage=config.min_coverage,
                    higher_is_better=rule.higher_is_better,
                    zero_tolerance=rule.zero_tolerance,
                    alpha=config.alpha,
                    n_resamples=config.n_resamples,
                    seed=config.seed,
                )
                status, reason, scenes = verdict.status, verdict.reason, paired.paired
                if paired.diffs:
                    ci = bootstrap_interval(
                        paired.diffs,
                        alpha=config.alpha,
                        n_resamples=config.n_resamples,
                        seed=config.seed,
                    )
            rows.append(
                HistoryRow(
                    log=str(run.path),
                    date=run.log.eval.created,
                    benchmark=benchmark,
                    version=version,
                    policy=run.log.eval.policy,
                    checkpoint=run.log.eval.policy_checkpoint or "",
                    git_commit=run.log.eval.git_commit or "",
                    rubric=rubric,
                    mean=mean(values),
                    ci=ci,
                    scenes=scenes,
                    status=status,
                    reason=reason,
                )
            )
    return rows


def render_table(rows: Sequence[HistoryRow]) -> str:
    """The history as a Markdown table, newest last so the trend reads downwards."""
    if not rows:
        return "no runs recorded for this benchmark\n"
    lines = [
        "| Date | Version | Policy | Checkpoint | Git | Rubric | Mean | CI | Scenes | Verdict |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        ci = "n/a" if row.ci is None else f"[{row.ci[0]:+.3f}, {row.ci[1]:+.3f}]"
        value = "n/a" if row.mean is None else f"{row.mean:.3f}"
        lines.append(
            f"| {row.date} | {row.version} | {row.policy} | {row.checkpoint or 'n/a'} | "
            f"{(row.git_commit or 'n/a')[:12]} | `{row.rubric}` | {value} | {ci} | "
            f"{row.scenes} | {row.status} |"
        )
    return "\n".join(lines) + "\n"


def write_jsonl(rows: Sequence[HistoryRow], path: str | Path) -> Path:
    """Write the rows as JSON Lines to ``path``, creating its folder."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = "".join(json.dumps(row.to_dict(), sort_keys=True) + "\n" for row in rows)
    target.write_text(lines, encoding="utf-8")
    return target
