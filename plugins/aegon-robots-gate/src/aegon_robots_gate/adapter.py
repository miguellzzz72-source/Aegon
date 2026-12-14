"""``EvalLog`` to ``{scene_id: score}``: the gate's only view of a run.

Two rules shape this module. The score is ``SceneResult.reduced``, exactly what
the run reported as its metric, so the gate can never disagree with the number
in the log. And annotations are applied first, through
[`rescore`][aegon_robots.analyzer.rescore], so a human correction counts on both
sides of a comparison instead of only on the side that was edited.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from aegon_robots.analyzer import AnnotatedLog, rescore
from aegon_robots.annotation import Annotation
from aegon_robots.errors import ConfigError
from aegon_robots.evidence import rubric_names, scores_by_scene
from aegon_robots.log import EvalLog


def resolve_log(path: str | Path) -> Path:
    """The one log ``path`` names: the file itself, or the single log in a folder.

    A folder holding two logs is ambiguous, and guessing would gate a candidate
    against a baseline nobody chose, so it is an error.
    """
    target = Path(path)
    if target.is_file():
        return target
    if not target.is_dir():
        raise ConfigError(f"{target} is neither a log file nor a folder")
    candidates = sorted(target.glob("*.json"))
    if not candidates:
        raise ConfigError(f"{target} holds no eval log (*.json)")
    if len(candidates) > 1:
        names = ", ".join(candidate.name for candidate in candidates)
        raise ConfigError(f"{target} holds {len(candidates)} eval logs ({names}); name one")
    return candidates[0]


@dataclass(frozen=True)
class RunLog:
    """A saved run: where its log is, the log, and the annotations that apply to it.

    ``log`` is the log as written; ``rescored`` is the same run with every
    annotation applied, which is what a comparison reads.
    """

    path: Path
    log: EvalLog
    annotations: tuple[Annotation, ...] = ()

    @classmethod
    def load(cls, path: str | Path) -> RunLog:
        """Read the log at ``path`` (or the single log in that folder) and its edits."""
        resolved = resolve_log(path)
        item = AnnotatedLog.load(resolved)
        return cls(path=resolved, log=item.log, annotations=tuple(item.annotations))

    @property
    def rescored(self) -> EvalLog:
        """The run with its annotations applied, so human corrections count."""
        return rescore(self.log, self.annotations)

    def scores(self, rubric: str) -> dict[str, float | None]:
        """Each scene's score for ``rubric``, after annotations; ``None`` when unscored."""
        return scores_by_scene(self.rescored, rubric)

    def rubrics(self) -> tuple[str, ...]:
        """Every rubric this run scored, in declared order."""
        return rubric_names(self.log)

    @property
    def benchmark(self) -> dict[str, str] | None:
        """The ``{"name", "version"}`` the run was part of, or ``None``."""
        return self.log.eval.benchmark

    @property
    def label(self) -> str:
        """A short name for this run in reports: task, policy and when it ran."""
        return f"{self.log.eval.task} / {self.log.eval.policy} @ {self.log.eval.created}"

    def record_evidence(self, scene_id: str) -> dict[str, list[str]]:
        """The files that explain one scene: its record ids, record folders, video."""
        evidence: dict[str, list[str]] = {"record_ids": [], "record_dirs": [], "files": []}
        for sample in self.log.samples:
            if sample.scene_id != scene_id:
                continue
            evidence["record_ids"].extend(rid for rid in sample.record_ids if rid)
            evidence["record_dirs"].extend(folder for folder in sample.record_dirs if folder)
        rerun = self.path.with_suffix(".rrd")
        if rerun.exists():
            evidence["files"].append(str(rerun))
        frames = self.log.stats.frames_dir
        if frames:
            evidence["files"].append(frames)
        return evidence
