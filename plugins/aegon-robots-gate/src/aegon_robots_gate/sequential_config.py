"""``sequential.toml``: the parameters of a sequential non-inferiority test.

The values are fixed before the first scene runs: the margin, the two error
rates, the scene budget, the fraction of capital risked per scene, the shuffle
seed and one rule per metric. A typo or a value outside its range is an error,
not a default, because changing any of these after looking at data invalidates
the guarantee.
"""

from __future__ import annotations

import math
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aegon_robots.errors import ConfigError

SEQUENTIAL_KEYS = frozenset({"margin", "alpha", "n_max", "c", "seed"})
RULE_KEYS = frozenset({"margin", "higher_is_better", "zero_tolerance", "tolerable_failure_rate"})
TOP_LEVEL_KEYS = frozenset({"sequential", "rubrics"})


def _fail(source: str, message: str) -> ConfigError:
    return ConfigError(f"{source}: {message}")


@dataclass(frozen=True)
class SequentialRule:
    """How one metric is tested: its margin, orientation and safety switch.

    ``zero_tolerance`` marks a safety metric. It has no betting wallets: a new
    failure on a scene where the candidate scored below the baseline blocks
    immediately, and releasing it needs ``ceil(3 / tolerable_failure_rate)``
    scenes without a new failure.
    """

    margin: float
    higher_is_better: bool = True
    zero_tolerance: bool = False
    tolerable_failure_rate: float | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= self.margin < 1.0:
            raise ConfigError(f"rule margin must be in [0, 1), got {self.margin!r}")
        if self.zero_tolerance:
            rate = self.tolerable_failure_rate
            if rate is None or not 0.0 < rate <= 1.0:
                raise ConfigError(
                    f"a zero_tolerance rule needs tolerable_failure_rate in (0, 1], got {rate!r}"
                )
        elif self.tolerable_failure_rate is not None:
            raise ConfigError("tolerable_failure_rate only applies to zero_tolerance rules")

    @property
    def safety_scenes(self) -> int | None:
        """Scenes without a new failure needed to call a safety metric safe."""
        if not self.zero_tolerance or self.tolerable_failure_rate is None:
            return None
        return math.ceil(3.0 / self.tolerable_failure_rate)

    def to_dict(self) -> dict[str, Any]:
        """The rule as JSON-safe data."""
        return {
            "margin": self.margin,
            "higher_is_better": self.higher_is_better,
            "zero_tolerance": self.zero_tolerance,
            "tolerable_failure_rate": self.tolerable_failure_rate,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SequentialRule:
        """Rebuild a rule from :meth:`to_dict` output."""
        return cls(
            margin=data["margin"],
            higher_is_better=data["higher_is_better"],
            zero_tolerance=data["zero_tolerance"],
            tolerable_failure_rate=data.get("tolerable_failure_rate"),
        )


@dataclass(frozen=True)
class SequentialConfig:
    """The parameters fixed before the run, plus one rule per metric."""

    margin: float
    rules: Mapping[str, SequentialRule] = field(default_factory=dict)
    alpha: float = 0.05
    n_max: int = 120
    c: float = 0.5
    seed: int = 0

    def __post_init__(self) -> None:
        if not 0.0 <= self.margin < 1.0:
            raise ConfigError(f"sequential.margin must be in [0, 1), got {self.margin!r}")
        if not 0.0 < self.alpha < 1.0:
            raise ConfigError(f"sequential.alpha must be in (0, 1), got {self.alpha!r}")
        if self.n_max < 1:
            raise ConfigError(f"sequential.n_max must be at least 1, got {self.n_max!r}")
        if not 0.0 < self.c < 1.0:
            raise ConfigError(f"sequential.c must be in (0, 1), got {self.c!r}")
        if not self.rules:
            raise ConfigError("a sequential config needs at least one [rubrics.<name>] table")
        for name, rule in self.rules.items():
            if not name.strip():
                raise ConfigError("a rubric name must not be empty")
            needed = rule.safety_scenes
            if needed is not None and needed > self.n_max:
                raise ConfigError(
                    f"rubrics.{name} needs {needed} safety scenes, more than "
                    f"sequential.n_max={self.n_max}"
                )


def _number(value: Any, where: str, source: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _fail(source, f"{where} must be a number, got {value!r}")
    if not math.isfinite(value):
        raise _fail(source, f"{where} must be finite, got {value!r}")
    return float(value)


def _integer(value: Any, where: str, source: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail(source, f"{where} must be an integer, got {value!r}")
    return value


def _flag(value: Any, where: str, source: str) -> bool:
    if not isinstance(value, bool):
        raise _fail(source, f"{where} must be true or false, got {value!r}")
    return value


def _reject_unknown(
    table: Mapping[str, Any], allowed: frozenset[str], where: str, source: str
) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise _fail(source, f"unknown key(s) in {where}: {', '.join(unknown)}")


def parse_sequential_config(text: str, *, source: str = "sequential.toml") -> SequentialConfig:
    """Parse and validate a sequential test parameters file, naming ``source``."""
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise _fail(source, f"not valid TOML: {exc}") from exc
    _reject_unknown(document, TOP_LEVEL_KEYS, "the file", source)
    raw = document.get("sequential")
    if raw is None:
        raise _fail(source, "a sequential config needs a [sequential] table")
    if not isinstance(raw, dict):
        raise _fail(source, "[sequential] must be a table")
    _reject_unknown(raw, SEQUENTIAL_KEYS, "[sequential]", source)
    if "margin" not in raw:
        raise _fail(source, "[sequential] needs a margin (0.0 is a valid margin)")
    margin = _number(raw["margin"], "sequential.margin", source)
    if not 0.0 <= margin < 1.0:
        raise _fail(source, f"sequential.margin must be in [0, 1), got {margin!r}")
    alpha = _number(raw["alpha"], "sequential.alpha", source) if "alpha" in raw else 0.05
    n_max = _integer(raw["n_max"], "sequential.n_max", source) if "n_max" in raw else 120
    c = _number(raw["c"], "sequential.c", source) if "c" in raw else 0.5
    seed = _integer(raw["seed"], "sequential.seed", source) if "seed" in raw else 0
    raw_rules = document.get("rubrics")
    if raw_rules is None:
        raise _fail(source, "a sequential config needs at least one [rubrics.<name>] table")
    if not isinstance(raw_rules, dict):
        raise _fail(source, "[rubrics] must hold [rubrics.<name>] tables")
    if not raw_rules:
        raise _fail(source, "a sequential config needs at least one [rubrics.<name>] table")
    rules: dict[str, SequentialRule] = {}
    for name, table in raw_rules.items():
        where = f"rubrics.{name}"
        if not isinstance(table, dict):
            raise _fail(source, f"{where} must be a table")
        _reject_unknown(table, RULE_KEYS, where, source)
        rule_margin = (
            _number(table["margin"], f"{where}.margin", source) if "margin" in table else margin
        )
        higher = _flag(table.get("higher_is_better", True), f"{where}.higher_is_better", source)
        zero = _flag(table.get("zero_tolerance", False), f"{where}.zero_tolerance", source)
        rate = (
            _number(table["tolerable_failure_rate"], f"{where}.tolerable_failure_rate", source)
            if "tolerable_failure_rate" in table
            else None
        )
        try:
            rules[str(name)] = SequentialRule(
                margin=rule_margin,
                higher_is_better=higher,
                zero_tolerance=zero,
                tolerable_failure_rate=rate,
            )
        except ConfigError as exc:
            raise _fail(source, f"{where}: {exc}") from exc
    try:
        return SequentialConfig(
            margin=margin, rules=rules, alpha=alpha, n_max=n_max, c=c, seed=seed
        )
    except ConfigError as exc:
        raise _fail(source, str(exc)) from exc


def load_sequential_config(path: str | Path) -> SequentialConfig:
    """Read and validate the sequential parameters file at ``path``."""
    file = Path(path)
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read sequential config {file}: {exc}") from exc
    return parse_sequential_config(text, source=str(file))
