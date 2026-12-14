"""Turning a real failure into a test someone else can rerun.

A scene picked because one version failed is biased: a new version will tend to
look better on it by chance. So a regression suite is reported **separately**
from the main benchmark and never folded into its verdict. What it answers is a
different, narrower question: did the failure we wrote down actually get fixed,
and did it stay fixed.

A case is only worth publishing when someone who never saw the failure could set
the scene up again from what the case says. That is what
[`FailureCase.rerunnable`][aegon_robots_gate.regressions.FailureCase.rerunnable]
checks, and why a case nobody confirmed is reported as unconfirmed rather than
counted as a pass.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aegon_robots.errors import ConfigError
from aegon_robots.evidence import scores_by_scene
from aegon_robots.log import EvalLog
from aegon_robots_gate.groups import DEFAULT_THRESHOLD

#: The keys a case accepts.
CASE_KEYS = frozenset(
    {
        "scene_id",
        "rubric",
        "instruction",
        "category",
        "confirmed_by",
        "source",
        "record_ids",
        "objects",
        "placement",
        "setup_photo",
    }
)
#: The only top-level keys the file may contain.
SUITE_KEYS = frozenset({"version", "case"})

FIXED = "FIXED"
IMPROVED = "IMPROVED"
STILL_FAILING = "STILL_FAILING"
NOT_RUN = "NOT_RUN"
UNCONFIRMED = "UNCONFIRMED"


@dataclass(frozen=True)
class FailureCase:
    """One failure worth keeping: what it was, how to rebuild the scene, who confirmed it.

    ``instruction``, ``objects``, ``placement`` and ``setup_photo`` are the
    recipe. ``confirmed_by`` records the person who decided this was a policy
    failure and not a broken rig or a grader mistake; an empty value means
    nobody has looked yet.
    """

    scene_id: str
    rubric: str
    instruction: str = ""
    category: str = ""
    confirmed_by: str = ""
    source: str = ""
    record_ids: tuple[str, ...] = ()
    objects: str = ""
    placement: str = ""
    setup_photo: str = ""

    @property
    def confirmed(self) -> bool:
        """Whether a person confirmed this is a policy failure."""
        return bool(self.confirmed_by.strip())

    @property
    def rerunnable(self) -> bool:
        """Whether the recipe is complete enough for someone else to rebuild the scene."""
        return bool(
            self.scene_id.strip()
            and self.instruction.strip()
            and (self.objects.strip() or self.placement.strip() or self.setup_photo.strip())
        )

    def to_dict(self) -> dict[str, Any]:
        """The case as JSON-safe data, with its two derived flags."""
        return {
            "scene_id": self.scene_id,
            "rubric": self.rubric,
            "instruction": self.instruction,
            "category": self.category,
            "confirmed_by": self.confirmed_by,
            "source": self.source,
            "record_ids": list(self.record_ids),
            "objects": self.objects,
            "placement": self.placement,
            "setup_photo": self.setup_photo,
            "confirmed": self.confirmed,
            "rerunnable": self.rerunnable,
        }


@dataclass(frozen=True)
class Regressions:
    """A versioned suite of confirmed failures.

    Bump ``version`` whenever a case is added or changed, so a suite result is
    never read against a suite it did not run.
    """

    version: str
    cases: tuple[FailureCase, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not self.version.strip():
            raise ConfigError("a regression suite needs a non-empty version")
        seen: set[tuple[str, str]] = set()
        for case in self.cases:
            key = (case.scene_id, case.rubric)
            if key in seen:
                raise ConfigError(
                    f"regression suite lists {case.scene_id!r} for rubric {case.rubric!r} twice"
                )
            seen.add(key)

    def problems(self) -> list[str]:
        """What stops this suite from being trustworthy, one line per problem."""
        issues: list[str] = []
        for case in self.cases:
            where = f"{case.scene_id}/{case.rubric}"
            if not case.confirmed:
                issues.append(f"{where}: nobody confirmed this is a policy failure")
            if not case.rerunnable:
                issues.append(
                    f"{where}: the recipe is incomplete (needs an instruction and at "
                    "least one of objects, placement or setup_photo)"
                )
        return issues

    def to_dict(self) -> dict[str, Any]:
        """The suite as JSON-safe data."""
        return {"version": self.version, "cases": [case.to_dict() for case in self.cases]}


def _parse_case(raw: Any, index: int, source: str) -> FailureCase:
    where = f"case #{index + 1}"
    if not isinstance(raw, dict):
        raise ConfigError(f"{source}: {where} must be a table")
    unknown = sorted(set(raw) - CASE_KEYS)
    if unknown:
        raise ConfigError(f"{source}: unknown key(s) in {where}: {', '.join(unknown)}")
    for required in ("scene_id", "rubric"):
        if not isinstance(raw.get(required), str) or not raw[required].strip():
            raise ConfigError(f"{source}: {where} needs a non-empty {required}")
    record_ids = raw.get("record_ids", [])
    if not isinstance(record_ids, list) or not all(isinstance(item, str) for item in record_ids):
        raise ConfigError(f"{source}: {where}.record_ids must be a list of strings")
    return FailureCase(
        scene_id=str(raw["scene_id"]),
        rubric=str(raw["rubric"]),
        instruction=str(raw.get("instruction", "")),
        category=str(raw.get("category", "")),
        confirmed_by=str(raw.get("confirmed_by", "")),
        source=str(raw.get("source", "")),
        record_ids=tuple(record_ids),
        objects=str(raw.get("objects", "")),
        placement=str(raw.get("placement", "")),
        setup_photo=str(raw.get("setup_photo", "")),
    )


def parse_regressions(text: str, *, source: str = "regressions.toml") -> Regressions:
    """Parse and validate a suite from ``text``, naming ``source`` in errors."""
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{source}: not valid TOML: {exc}") from exc
    unknown = sorted(set(document) - SUITE_KEYS)
    if unknown:
        raise ConfigError(f"{source}: unknown key(s): {', '.join(unknown)}")
    version = document.get("version")
    if not isinstance(version, str) or not version.strip():
        raise ConfigError(f"{source}: needs a non-empty version")
    cases = document.get("case", [])
    if not isinstance(cases, list):
        raise ConfigError(f"{source}: [[case]] must be an array of tables")
    return Regressions(
        version=version,
        cases=tuple(_parse_case(raw, index, source) for index, raw in enumerate(cases)),
    )


def load_regressions(path: str | Path) -> Regressions:
    """Read and validate the suite at ``path``."""
    file = Path(path)
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read regression suite {file}: {exc}") from exc
    return parse_regressions(text, source=str(file))


def _toml_string(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def save_regressions(suite: Regressions, path: str | Path) -> Path:
    """Write ``suite`` as TOML, so a person can fill in the recipe and confirm it."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"version = {_toml_string(suite.version)}", ""]
    for case in suite.cases:
        lines.append("[[case]]")
        for name in ("scene_id", "rubric", "instruction", "category", "confirmed_by", "source"):
            lines.append(f"{name} = {_toml_string(getattr(case, name))}")
        for name in ("objects", "placement", "setup_photo"):
            lines.append(f"{name} = {_toml_string(getattr(case, name))}")
        ids = ", ".join(_toml_string(item) for item in case.record_ids)
        lines.append(f"record_ids = [{ids}]")
        lines.append("")
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


def collect(
    log: EvalLog,
    *,
    rubric: str,
    source: str = "",
    threshold: float = DEFAULT_THRESHOLD,
    higher_is_better: bool = True,
) -> Regressions:
    """Draft a suite from ``log``'s failing scenes, for a person to confirm and complete.

    Every scene that missed ``threshold`` for ``rubric`` becomes a case with its
    instruction, record ids and source. ``confirmed_by`` and the recipe are left
    empty on purpose: those are the two things a person has to supply, and a
    draft that filled them in would be a suite that lies about being checked.
    """
    scores = scores_by_scene(log, rubric)
    cases: list[FailureCase] = []
    for sample in log.samples:
        value = scores.get(sample.scene_id)
        if value is None:
            continue
        missed = value < threshold if higher_is_better else value > threshold
        if not missed:
            continue
        cases.append(
            FailureCase(
                scene_id=sample.scene_id,
                rubric=rubric,
                instruction=sample.instruction or "",
                source=source,
                record_ids=tuple(rid for rid in sample.record_ids if rid),
            )
        )
    return Regressions(version="1", cases=tuple(cases))


@dataclass(frozen=True)
class CaseResult:
    """One case's score in each run, and what that means for the fix.

    ``threshold`` is the score a trial had to reach, so ``FIXED`` means the case
    now passes rather than merely improving on a failure.
    """

    case: FailureCase
    baseline: float | None
    candidate: float | None
    threshold: float = DEFAULT_THRESHOLD
    higher_is_better: bool = True

    @property
    def status(self) -> str:
        """``FIXED``, ``IMPROVED``, ``STILL_FAILING``, ``NOT_RUN`` or ``UNCONFIRMED``."""
        if not self.case.confirmed:
            return UNCONFIRMED
        if self.candidate is None:
            return NOT_RUN
        if self._reached(self.candidate):
            return FIXED
        if self.baseline is None:
            return STILL_FAILING
        better = (
            self.candidate > self.baseline
            if self.higher_is_better
            else self.candidate < self.baseline
        )
        return IMPROVED if better else STILL_FAILING

    def _reached(self, value: float) -> bool:
        return value >= self.threshold if self.higher_is_better else value <= self.threshold

    def to_dict(self) -> dict[str, Any]:
        """The result as JSON-safe data."""
        return {
            "scene_id": self.case.scene_id,
            "rubric": self.case.rubric,
            "baseline": self.baseline,
            "candidate": self.candidate,
            "status": self.status,
        }


def compare_suite(
    suite: Regressions,
    baseline: EvalLog,
    candidate: EvalLog,
    *,
    threshold: float = DEFAULT_THRESHOLD,
    higher_is_better: bool = True,
) -> tuple[CaseResult, ...]:
    """Score every case in both runs and say whether the fix held.

    A case the candidate never ran is ``NOT_RUN``, not ``FIXED``: a scene that
    quietly left the benchmark looks like a fix and is the opposite.
    """
    results: list[CaseResult] = []
    for case in suite.cases:
        results.append(
            CaseResult(
                case=case,
                baseline=scores_by_scene(baseline, case.rubric).get(case.scene_id),
                candidate=scores_by_scene(candidate, case.rubric).get(case.scene_id),
                threshold=threshold,
                higher_is_better=higher_is_better,
            )
        )
    return tuple(results)


def render_table(results: Sequence[CaseResult], *, version: str) -> str:
    """The suite's results as Markdown, under a heading that says it is separate."""
    lines = [
        f"### Regressions v{version}",
        "",
        "Reported separately from the benchmark above: these scenes were picked "
        "because a version failed them, so they flatter every later version.",
        "",
    ]
    if not results:
        lines.append("no cases\n")
        return "\n".join(lines)
    lines.extend(
        [
            "| Case | Baseline | Candidate | Status |",
            "| --- | --- | --- | --- |",
        ]
    )
    for result in results:
        baseline = "n/a" if result.baseline is None else f"{result.baseline:.3f}"
        candidate = "n/a" if result.candidate is None else f"{result.candidate:.3f}"
        lines.append(
            f"| `{result.case.scene_id}` / `{result.case.rubric}` | {baseline} | "
            f"{candidate} | {result.status} |"
        )
    return "\n".join(lines) + "\n"


def suite_warnings(suite: Regressions) -> list[str]:
    """The suite's problems as one line per kind, so a 30-case draft stays readable.

    [`Regressions.problems`][aegon_robots_gate.regressions.Regressions.problems]
    names every case; a report cannot print sixty lines of the same sentence and
    stay useful, so this counts them and names the first.
    """
    unconfirmed = [case for case in suite.cases if not case.confirmed]
    incomplete = [case for case in suite.cases if not case.rerunnable]
    warnings: list[str] = []
    if unconfirmed:
        warnings.append(
            f"regressions v{suite.version}: {len(unconfirmed)} of {len(suite.cases)} "
            f"case(s) unconfirmed, starting with {unconfirmed[0].scene_id!r}; they cannot "
            "count as fixed until a person says they were policy failures"
        )
    if incomplete:
        warnings.append(
            f"regressions v{suite.version}: {len(incomplete)} of {len(suite.cases)} "
            f"case(s) have an incomplete recipe, starting with {incomplete[0].scene_id!r}; "
            "someone who never saw the failure cannot rebuild the scene"
        )
    return warnings


def cases_by_rubric(suite: Regressions) -> Mapping[str, tuple[FailureCase, ...]]:
    """The cases grouped by rubric, in file order."""
    grouped: dict[str, list[FailureCase]] = {}
    for case in suite.cases:
        grouped.setdefault(case.rubric, []).append(case)
    return {rubric: tuple(cases) for rubric, cases in grouped.items()}
