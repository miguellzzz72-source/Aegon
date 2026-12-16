"""Run and persist a sequential non-inferiority test, one scene at a time.

The statistics live in [`aegon_robots.sequential`][aegon_robots.sequential]; this
module owns the protocol around them: the seeded scene order with alternating
version order, per-metric tests, safety rules, and the complete JSON state
saved after every scene. Reloading a state file and feeding the remaining scenes
gives the same decision as an uninterrupted run, because every wallet, sum,
parameter, seed and per-scene difference stays on disk for audit.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aegon_robots.errors import ConfigError
from aegon_robots.sequential import (
    CONTINUE,
    INCONCLUSIVE,
    NOT_WORSE,
    REGRESSED,
    SequentialTest,
    scene_difference,
    shuffled_order,
)
from aegon_robots_gate.sequential_config import SequentialConfig, SequentialRule

#: Bumped when the state JSON shape changes.
SCHEMA = 1


@dataclass(frozen=True)
class SceneRecord:
    """One observed scene: both versions' scores, their difference and failures."""

    scene: str
    first: str
    baseline: Mapping[str, float]
    candidate: Mapping[str, float]
    differences: Mapping[str, float]
    safety_failures: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """The record as JSON-safe data."""
        return {
            "scene": self.scene,
            "first": self.first,
            "baseline": dict(self.baseline),
            "candidate": dict(self.candidate),
            "differences": dict(self.differences),
            "safety_failures": list(self.safety_failures),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SceneRecord:
        """Rebuild a scene record from :meth:`to_dict` output."""
        return cls(
            scene=str(data["scene"]),
            first=str(data["first"]),
            baseline={str(key): float(value) for key, value in data["baseline"].items()},
            candidate={str(key): float(value) for key, value in data["candidate"].items()},
            differences={str(key): float(value) for key, value in data["differences"].items()},
            safety_failures=tuple(str(name) for name in data["safety_failures"]),
        )


def _attempts(value: object, where: str) -> tuple[float, ...]:
    """Validate a scene score or attempt list and return attempt scores in [0, 1]."""
    if isinstance(value, bool):
        raise ConfigError(f"{where} must be a number or a list of attempts, got {value!r}")
    if isinstance(value, int | float):
        raw: list[object] = [value]
    elif isinstance(value, Sequence) and not isinstance(value, str | bytes):
        if not value:
            raise ConfigError(f"{where} attempts must not be empty")
        raw = list(value)
    else:
        raise ConfigError(f"{where} must be a number or a list of attempts, got {value!r}")
    scores: list[float] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, int | float):
            raise ConfigError(f"{where} attempts must be numbers, got {item!r}")
        number = float(item)
        if not math.isfinite(number) or not 0.0 <= number <= 1.0:
            raise ConfigError(f"{where} scores must be in [0, 1], got {item!r}")
        scores.append(number)
    return tuple(scores)


@dataclass
class SequentialExperiment:
    """Multi-metric sequential test over a seeded, alternating scene order.

    Non-safety metrics each own a :class:`SequentialTest`; safety metrics track
    scenes without a new failure instead. An overall ``NOT_WORSE`` needs every
    metric to pass, any ``REGRESSED`` blocks, and an undecided experiment returns
    ``CONTINUE``.
    """

    config: SequentialConfig
    order: tuple[tuple[str, str], ...]
    tests: dict[str, SequentialTest] = field(default_factory=dict)
    safety_checked: dict[str, int] = field(default_factory=dict)
    records: list[SceneRecord] = field(default_factory=list)
    decision: str | None = None
    reason: str = ""

    @classmethod
    def start(cls, config: SequentialConfig, scenes: Sequence[str]) -> SequentialExperiment:
        """Fix the rules, shuffle the scenes and prepare every wallet."""
        try:
            ordered = shuffled_order(scenes, config.seed)
        except ValueError as exc:
            raise ConfigError(f"invalid scene set: {exc}") from exc
        if not ordered:
            raise ConfigError("a sequential experiment needs at least one scene")
        order = tuple(
            (scene, "baseline" if index % 2 == 0 else "candidate")
            for index, scene in enumerate(ordered)
        )
        wallet_metrics = [name for name, rule in config.rules.items() if not rule.zero_tolerance]
        alpha_down = config.alpha / len(wallet_metrics) if wallet_metrics else None
        tests = {
            name: SequentialTest(
                margin=rule.margin,
                alpha=config.alpha,
                alpha_down=alpha_down,
                n_max=config.n_max,
                c=config.c,
            )
            for name, rule in config.rules.items()
            if not rule.zero_tolerance
        }
        safety_checked = {name: 0 for name, rule in config.rules.items() if rule.zero_tolerance}
        return cls(
            config=config,
            order=order,
            tests=tests,
            safety_checked=safety_checked,
        )

    @property
    def status(self) -> str:
        """The terminal decision, or ``CONTINUE`` while more scenes are needed."""
        return self.decision or CONTINUE

    @property
    def next_scene(self) -> str | None:
        """The scene the seeded order expects next, or ``None`` once settled."""
        if self.decision is not None or len(self.records) >= len(self.order):
            return None
        return self.order[len(self.records)][0]

    @property
    def next_first(self) -> str | None:
        """Which version runs first on the next scene, or ``None`` once settled."""
        if self.decision is not None or len(self.records) >= len(self.order):
            return None
        return self.order[len(self.records)][1]

    def record_scene(self, scene: str, results: Mapping[str, object]) -> str:
        """Feed one scene's ``{metric: {"baseline": ..., "candidate": ...}}`` results.

        A value may be a scene score or a list of attempt scores in ``[0, 1]``;
        both versions need the same number of attempts. The scene must be the
        next one in the seeded order. Once decided, extra scenes return the
        decision unchanged and leave the state untouched.
        """
        if self.decision is not None:
            return self.decision
        index = len(self.records)
        if index >= len(self.order):
            raise ConfigError("the planned scene set is exhausted")
        expected, first = self.order[index]
        if scene != expected:
            raise ConfigError(f"next scene is {expected!r}, got {scene!r}")
        if set(results) != set(self.config.rules):
            missing = sorted(set(self.config.rules) - set(results))
            extra = sorted(set(results) - set(self.config.rules))
            details = []
            if missing:
                details.append("missing " + ", ".join(missing))
            if extra:
                details.append("unknown " + ", ".join(extra))
            raise ConfigError(
                f"scene {scene!r} results must name every metric and no others "
                f"({'; '.join(details)})"
            )
        baseline_scores: dict[str, float] = {}
        candidate_scores: dict[str, float] = {}
        differences: dict[str, float] = {}
        failures: list[str] = []
        for name, rule in self.config.rules.items():
            raw = results[name]
            if not isinstance(raw, Mapping):
                raise ConfigError(
                    f"scene {scene!r} metric {name!r} must map baseline and candidate to scores"
                )
            if set(raw) != {"baseline", "candidate"}:
                raise ConfigError(
                    f"scene {scene!r} metric {name!r} needs exactly baseline and candidate"
                )
            where = f"scene {scene!r} metric {name!r}"
            baseline_attempts = _attempts(raw["baseline"], f"{where} baseline")
            candidate_attempts = _attempts(raw["candidate"], f"{where} candidate")
            try:
                diff = scene_difference(
                    baseline_attempts,
                    candidate_attempts,
                    higher_is_better=rule.higher_is_better,
                )
            except ValueError as exc:
                raise ConfigError(f"{where}: {exc}") from exc
            if not rule.zero_tolerance and name not in self.tests:
                raise ConfigError(f"state is missing the wallet for metric {name!r}")
            baseline_scores[name] = sum(baseline_attempts) / len(baseline_attempts)
            candidate_scores[name] = sum(candidate_attempts) / len(candidate_attempts)
            differences[name] = diff
            if rule.zero_tolerance and diff < 0.0:
                failures.append(name)
        for name, rule in self.config.rules.items():
            if not rule.zero_tolerance:
                self.tests[name].update(differences[name])
        for name in self.safety_checked:
            self.safety_checked[name] += 1
        record = SceneRecord(
            scene=scene,
            first=first,
            baseline=baseline_scores,
            candidate=candidate_scores,
            differences=differences,
            safety_failures=tuple(failures),
        )
        self.records.append(record)
        self._settle(record)
        return self.status

    def _safety_met(self) -> bool:
        return all(
            self.safety_checked[name] >= (self.config.rules[name].safety_scenes or 0)
            for name in self.safety_checked
        )

    def _settle(self, record: SceneRecord) -> None:
        if record.safety_failures:
            name = record.safety_failures[0]
            self.decision = REGRESSED
            self.reason = f"new safety failure in scene {record.scene!r} for metric {name!r}"
            return
        for name, test in self.tests.items():
            if test.decision == REGRESSED:
                self.decision = REGRESSED
                self.reason = f"metric {name!r} regressed after {test.n} scene(s)"
                return
        for name, test in self.tests.items():
            if test.decision == INCONCLUSIVE:
                self.decision = INCONCLUSIVE
                if test.n >= self.config.n_max:
                    self.reason = f"metric {name!r} exhausted the budget at {test.n} scene(s)"
                else:
                    self.reason = f"metric {name!r} stopped INCONCLUSIVE after {test.n} scene(s)"
                return
        if all(test.decision == NOT_WORSE for test in self.tests.values()) and self._safety_met():
            self.decision = NOT_WORSE
            self.reason = f"all metrics reached NOT_WORSE after {len(self.records)} scene(s)"
            return
        if len(self.records) >= len(self.order):
            self.decision = INCONCLUSIVE
            unmet = [
                name
                for name in self.safety_checked
                if self.safety_checked[name] < (self.config.rules[name].safety_scenes or 0)
            ]
            if unmet:
                name = unmet[0]
                required = self.config.rules[name].safety_scenes
                self.reason = (
                    f"safety metric {name!r} needs {required} scenes without a new failure, "
                    f"only {self.safety_checked[name]} ran"
                )
            else:
                self.reason = (
                    f"no decision after {len(self.records)} scene(s); the scene set is "
                    f"exhausted before the budget of {self.config.n_max}"
                )

    def remaining_estimate(self) -> int | None:
        """Rough scenes still needed across every unfinished metric, or ``None``."""
        if self.decision is not None:
            return None
        needs: list[int] = []
        for test in self.tests.values():
            if test.decision == NOT_WORSE:
                continue
            estimate = test.remaining_estimate()
            if estimate is None:
                return None
            needs.append(estimate)
        for name in self.safety_checked:
            required = self.config.rules[name].safety_scenes or 0
            needs.append(max(0, required - self.safety_checked[name]))
        return max(1, max(needs)) if needs else None

    def to_dict(self) -> dict[str, Any]:
        """The complete experiment as JSON-safe data, including every difference."""
        return {
            "schema": SCHEMA,
            "config": {
                "margin": self.config.margin,
                "alpha": self.config.alpha,
                "n_max": self.config.n_max,
                "c": self.config.c,
                "seed": self.config.seed,
                "rules": {name: rule.to_dict() for name, rule in self.config.rules.items()},
            },
            "order": [{"scene": scene, "first": first} for scene, first in self.order],
            "tests": {name: test.to_dict() for name, test in self.tests.items()},
            "safety": {
                name: {
                    "checked": self.safety_checked[name],
                    "required": self.config.rules[name].safety_scenes,
                }
                for name in self.safety_checked
            },
            "records": [record.to_dict() for record in self.records],
            "decision": self.decision,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SequentialExperiment:
        """Rebuild an experiment from :meth:`to_dict` output."""
        schema = data.get("schema")
        if schema != SCHEMA:
            raise ConfigError(f"unsupported sequential state schema {schema!r} (expected {SCHEMA})")
        config_data = data["config"]
        if not isinstance(config_data, Mapping):
            raise ConfigError("state config must be an object")
        rule_data = config_data["rules"]
        if not isinstance(rule_data, Mapping):
            raise ConfigError("state config.rules must be an object")
        rules = {str(name): SequentialRule.from_dict(entry) for name, entry in rule_data.items()}
        config = SequentialConfig(
            margin=config_data["margin"],
            rules=rules,
            alpha=config_data["alpha"],
            n_max=config_data["n_max"],
            c=config_data["c"],
            seed=config_data["seed"],
        )
        order_raw = data["order"]
        if not isinstance(order_raw, list):
            raise ConfigError("state order must be a list")
        if not order_raw:
            raise ConfigError("state order must not be empty")
        order: list[tuple[str, str]] = []
        for entry in order_raw:
            if not isinstance(entry, Mapping):
                raise ConfigError("state order entries must be objects")
            scene = entry.get("scene")
            if not isinstance(scene, str) or not scene:
                raise ConfigError("state order scene must be a non-empty string")
            first = str(entry["first"])
            if first not in {"baseline", "candidate"}:
                raise ConfigError(f"state order first must be baseline or candidate, got {first!r}")
            order.append((scene, first))
        if len({scene for scene, _ in order}) != len(order):
            raise ConfigError("state order scene ids must be unique")
        expected_tests = {name for name, rule in rules.items() if not rule.zero_tolerance}
        tests_raw = data.get("tests", {})
        if not isinstance(tests_raw, Mapping):
            raise ConfigError("state tests must be an object")
        if set(tests_raw) != expected_tests:
            raise ConfigError("state tests do not match the configured metrics")
        tests = {str(name): SequentialTest.from_dict(entry) for name, entry in tests_raw.items()}
        expected_safety = {name for name, rule in rules.items() if rule.zero_tolerance}
        safety_raw = data.get("safety", {})
        if not isinstance(safety_raw, Mapping):
            raise ConfigError("state safety must be an object")
        if set(safety_raw) != expected_safety:
            raise ConfigError("state safety metrics do not match the configured metrics")
        safety_checked: dict[str, int] = {}
        for name, entry in safety_raw.items():
            if not isinstance(entry, Mapping):
                raise ConfigError("state safety entries must be objects")
            checked = entry.get("checked")
            if isinstance(checked, bool) or not isinstance(checked, int) or checked < 0:
                raise ConfigError(
                    f"state safety metric {str(name)!r} checked must be a non-negative integer"
                )
            if "required" in entry and entry["required"] != rules[str(name)].safety_scenes:
                raise ConfigError(
                    f"state safety metric {str(name)!r} required does not match its rule"
                )
            safety_checked[str(name)] = checked
        records_raw = data.get("records", [])
        if not isinstance(records_raw, list):
            raise ConfigError("state records must be a list")
        records = [
            SceneRecord.from_dict(entry) for entry in records_raw if isinstance(entry, Mapping)
        ]
        if len(records) != len(records_raw):
            raise ConfigError("state records must be objects")
        if len(records) > len(order):
            raise ConfigError("state has more records than planned scenes")
        for record, (scene, first) in zip(records, order, strict=False):
            if record.scene != scene or record.first != first:
                raise ConfigError("state records do not follow the saved scene order")
            if set(record.differences) != set(rules):
                raise ConfigError("state record differences do not match the configured metrics")
            if set(record.baseline) != set(rules) or set(record.candidate) != set(rules):
                raise ConfigError("state record scores do not match the configured metrics")
            if any(not -1.0 <= diff <= 1.0 for diff in record.differences.values()):
                raise ConfigError("state record differences must be in [-1, 1]")
        expected_alpha_down = config.alpha / len(expected_tests) if expected_tests else None
        for name, test in tests.items():
            rule = rules[name]
            if test.margin != rule.margin:
                raise ConfigError(f"state test {name!r} margin does not match its rule")
            if test.alpha != config.alpha:
                raise ConfigError(f"state test {name!r} alpha does not match config")
            if test.alpha_down != expected_alpha_down:
                raise ConfigError(f"state test {name!r} alpha_down does not match config")
            if test.n_max != config.n_max:
                raise ConfigError(f"state test {name!r} n_max does not match config")
            if test.c != config.c:
                raise ConfigError(f"state test {name!r} c does not match config")
            if test.n != len(records):
                raise ConfigError(f"state test {name!r} scene count does not match records")
        for name, checked in safety_checked.items():
            if checked != len(records):
                raise ConfigError(
                    f"state safety metric {name!r} scene count does not match records"
                )
        decision = data.get("decision")
        if decision is not None and decision not in {NOT_WORSE, REGRESSED, INCONCLUSIVE}:
            raise ConfigError(f"unknown sequential state decision {decision!r}")
        return cls(
            config=config,
            order=tuple(order),
            tests=tests,
            safety_checked=safety_checked,
            records=records,
            decision=decision,
            reason=str(data.get("reason", "")),
        )


def load_scene_ids(path: str | Path) -> tuple[str, ...]:
    """Read a JSON list of non-empty scene ids from ``path``."""
    file = Path(path)
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read scenes {file}: {exc}") from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{file}: not valid JSON: {exc}") from exc
    if not isinstance(document, list) or not all(
        isinstance(item, str) and item for item in document
    ):
        raise ConfigError(f"{file}: scenes must be a JSON list of non-empty strings")
    return tuple(document)


def load_scene_results(path: str | Path) -> dict[str, object]:
    """Read one scene's results JSON object from ``path``."""
    file = Path(path)
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read results {file}: {exc}") from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{file}: not valid JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise ConfigError(f"{file}: results must be a JSON object keyed by metric")
    return dict(document)


def save_state(experiment: SequentialExperiment, path: str | Path) -> Path:
    """Write the experiment state atomically to ``path``, creating its folder."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.write_text(json.dumps(experiment.to_dict(), indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)
    return target


def load_state(path: str | Path) -> SequentialExperiment:
    """Read and validate a sequential experiment state file."""
    file = Path(path)
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read sequential state {file}: {exc}") from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{file}: not valid JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise ConfigError(f"{file}: sequential state must be a JSON object")
    try:
        return SequentialExperiment.from_dict(document)
    except ConfigError as exc:
        raise ConfigError(f"{file}: {exc}") from exc
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ConfigError(f"{file}: invalid sequential state: {exc}") from exc
