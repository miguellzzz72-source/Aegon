"""How many episodes a verdict needs, and the A/A test that says a rig is ready.

This is the practical limit of the whole idea. A gate that cannot reach its
alpha is a gate that reports ``INCONCLUSIVE`` forever, so the budget is computed
before the candidate runs, from the noise an A/A pilot measured on the same rig.

The arithmetic is the framework's
([`scenes_needed`][aegon_robots.evidence.scenes_needed]); what lives here is the
protocol around it: the pilot, the budget, the A/A acceptance test, and the rig
checklist that records what software cannot see.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from statistics import stdev
from typing import Any

from aegon_robots.errors import ConfigError
from aegon_robots.evidence import paired_diffs, scenes_needed, scenes_to_reach
from aegon_robots_gate.decide import DEFAULT_MIN_COVERAGE, REGRESSED, Verdict, decide

#: The keys a rig checklist accepts.
CHECKLIST_KEYS = frozenset(
    {"rig", "date", "operator", "cameras_unmoved", "lighting", "objects", "calibration"}
)


def estimate_sigma(
    first: Mapping[str, float | None],
    repeat: Mapping[str, float | None],
) -> float:
    """The spread of the paired differences between two runs of the *same* policy.

    This is the number the budget divides by. Measure it with an A/A pilot: run
    the baseline twice on the same scenes, and whatever spread appears is noise
    the gate will have to see through.
    """
    paired = paired_diffs(first, repeat)
    if not paired.comparable:
        raise ConfigError(
            "an A/A pilot must run the same scenes twice; these two runs differ by "
            f"{len(paired.only_baseline)} missing and {len(paired.only_candidate)} added scene(s)"
        )
    if len(paired.diffs) < 2:
        raise ConfigError(
            f"a sigma estimate needs at least 2 paired scenes, got {len(paired.diffs)}"
        )
    return stdev(paired.diffs)


@dataclass(frozen=True)
class Budget:
    """What a verdict on this rig costs, in scenes and in episodes."""

    sigma: float
    margin: float
    scenes: int
    floor: int
    trials_per_scene: int
    episodes: int
    alpha: float
    power: float

    def to_dict(self) -> dict[str, Any]:
        """The budget as JSON-safe data."""
        return {
            "sigma": self.sigma,
            "margin": self.margin,
            "scenes": self.scenes,
            "floor": self.floor,
            "trials_per_scene": self.trials_per_scene,
            "episodes": self.episodes,
            "alpha": self.alpha,
            "power": self.power,
        }

    def describe(self) -> str:
        """One line a person can act on before booking rig time."""
        return (
            f"{self.scenes} scenes x {self.trials_per_scene} trials = {self.episodes} episodes "
            f"to catch a {self.margin:.2f} drop with sigma {self.sigma:.3f} "
            f"(alpha {self.alpha}, power {self.power}); exact-test floor {self.floor} scenes"
        )


def episode_budget(
    sigma: float,
    margin: float,
    *,
    trials_per_scene: int = 5,
    alpha: float = 0.05,
    power: float = 0.8,
) -> Budget:
    """The scene and episode budget a paired test needs at this noise level."""
    if trials_per_scene < 1:
        raise ConfigError(f"trials_per_scene must be at least 1, got {trials_per_scene!r}")
    scenes = scenes_needed(sigma, margin, alpha=alpha, power=power)
    return Budget(
        sigma=sigma,
        margin=margin,
        scenes=scenes,
        floor=scenes_to_reach(alpha),
        trials_per_scene=trials_per_scene,
        episodes=scenes * trials_per_scene,
        alpha=alpha,
        power=power,
    )


def aa_test(
    first: Mapping[str, float | None],
    repeat: Mapping[str, float | None],
    *,
    margin: float,
    higher_is_better: bool = True,
    alpha: float = 0.05,
    n_resamples: int = 10_000,
    seed: int = 0,
) -> Verdict:
    """Judge two runs of the *same* policy: the rig is trusted when this is not ``REGRESSED``.

    ``min_scenes`` is 2 rather than 30 on purpose. An A/A test is a noise check,
    not a verdict: it asks whether the rig can report a drop where none exists,
    and that question is answerable on the twenty scenes a pilot can afford.
    ``INCONCLUSIVE`` is the expected and healthy answer.
    """
    return decide(
        first,
        repeat,
        margin=margin,
        min_scenes=2,
        min_coverage=DEFAULT_MIN_COVERAGE,
        higher_is_better=higher_is_better,
        alpha=alpha,
        n_resamples=n_resamples,
        seed=seed,
    )


def rig_is_trusted(verdict: Verdict) -> bool:
    """Whether an A/A result clears the rig: anything but a claimed regression."""
    return verdict.status != REGRESSED


@dataclass(frozen=True)
class RigChecklist:
    """What a session changed that no log can record: the physical setup.

    A camera that was moved, a lamp that was added, a different object set: the
    gate sees the scores move and cannot know why. The checklist is the human
    half of comparability, filled in per session and stored next to the log.
    """

    rig: str
    date: str
    operator: str
    cameras_unmoved: bool
    lighting: str = ""
    objects: str = ""
    calibration: str = ""

    @classmethod
    def load(cls, path: str | Path) -> RigChecklist:
        """Read and validate a ``rig.toml`` checklist."""
        file = Path(path)
        try:
            document = tomllib.loads(file.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ConfigError(f"cannot read rig checklist {file}: {exc}") from exc
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"{file}: not valid TOML: {exc}") from exc
        unknown = sorted(set(document) - CHECKLIST_KEYS)
        if unknown:
            raise ConfigError(f"{file}: unknown key(s) in the checklist: {', '.join(unknown)}")
        missing = sorted({"rig", "date", "operator", "cameras_unmoved"} - set(document))
        if missing:
            raise ConfigError(f"{file}: checklist is missing {', '.join(missing)}")
        return cls(
            rig=str(document["rig"]),
            date=str(document["date"]),
            operator=str(document["operator"]),
            cameras_unmoved=bool(document["cameras_unmoved"]),
            lighting=str(document.get("lighting", "")),
            objects=str(document.get("objects", "")),
            calibration=str(document.get("calibration", "")),
        )

    def save(self, path: str | Path) -> Path:
        """Write the checklist as TOML, so the next session can copy it."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        rows = [
            f"rig = {self.rig!r}",
            f"date = {self.date!r}",
            f"operator = {self.operator!r}",
            f"cameras_unmoved = {str(self.cameras_unmoved).lower()}",
            f"lighting = {self.lighting!r}",
            f"objects = {self.objects!r}",
            f"calibration = {self.calibration!r}",
        ]
        target.write_text("\n".join(rows) + "\n", encoding="utf-8")
        return target

    def problems(self) -> list[str]:
        """What in this checklist makes a comparison against another session weaker."""
        issues: list[str] = []
        if not self.cameras_unmoved:
            issues.append(
                f"rig {self.rig}: cameras moved since the reference session, so the two runs "
                "did not see the same world"
            )
        for name in ("lighting", "objects", "calibration"):
            if not getattr(self, name):
                issues.append(f"rig {self.rig}: {name} not recorded for {self.date}")
        return issues
