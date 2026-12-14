"""``gate.toml``: the margins, written down before the candidate runs.

The file is the gate's contract with the team. It is read with ``tomllib``, so
the plugin needs no dependency for it, and every key it does not recognise is an
error: a typo in ``margin`` would otherwise silently fall back to a default and
gate at a number nobody chose.
"""

from __future__ import annotations

import math
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aegon_robots.errors import ConfigError

#: The keys ``[gate]`` accepts, so a typo is an error rather than a default.
GATE_KEYS = frozenset(
    {"min_scenes", "min_coverage", "alpha", "on_inconclusive", "seed", "n_resamples"}
)
#: The keys ``[rubrics.<name>]`` accepts.
RUBRIC_KEYS = frozenset({"margin", "zero_tolerance", "higher_is_better"})
#: A top-level table that overrides a blocked comparability finding, with a reason.
OVERRIDE_KEYS = frozenset({"embodiment", "action_space", "observation_space"})
#: The only top-level tables the file may contain.
TOP_LEVEL_KEYS = frozenset({"gate", "rubrics", "overrides"})


@dataclass(frozen=True)
class RubricRule:
    """How one rubric is judged: the largest accepted drop, and the safety switch.

    ``zero_tolerance`` is the safety rule: any scene scoring below the baseline
    regresses, whatever the margin says. ``higher_is_better=False`` orients the
    difference for a metric where smaller is better, such as episode length.
    """

    margin: float
    zero_tolerance: bool = False
    higher_is_better: bool = True


@dataclass(frozen=True)
class GateConfig:
    """A whole ``gate.toml``: the run-level settings and one rule per rubric."""

    rubrics: Mapping[str, RubricRule]
    min_scenes: int = 30
    min_coverage: float = 0.95
    alpha: float = 0.05
    on_inconclusive: str = "fail"
    seed: int = 0
    n_resamples: int = 10_000
    overrides: Mapping[str, str] = field(default_factory=dict)

    def rule(self, rubric: str) -> RubricRule:
        """The rule for ``rubric``; raises when the file does not configure it."""
        try:
            return self.rubrics[rubric]
        except KeyError:
            configured = ", ".join(sorted(self.rubrics)) or "(none)"
            raise ConfigError(
                f"gate.toml configures no rule for rubric {rubric!r}; configured: {configured}"
            ) from None


def _fail(source: str, message: str) -> ConfigError:
    return ConfigError(f"{source}: {message}")


def _reject_unknown(
    table: Mapping[str, Any], allowed: frozenset[str], where: str, src: str
) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise _fail(src, f"unknown key(s) in {where}: {', '.join(unknown)}")


def _number(value: Any, where: str, src: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise _fail(src, f"{where} must be a number, got {value!r}")
    if not math.isfinite(value):
        raise _fail(src, f"{where} must be finite, got {value!r}")
    return float(value)


def _flag(value: Any, where: str, src: str) -> bool:
    if not isinstance(value, bool):
        raise _fail(src, f"{where} must be true or false, got {value!r}")
    return value


def _integer(value: Any, where: str, src: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail(src, f"{where} must be an integer, got {value!r}")
    return value


def _parse_rules(raw: Any, src: str) -> dict[str, RubricRule]:
    if not isinstance(raw, dict) or not raw:
        raise _fail(src, "a gate needs at least one [rubrics.<name>] table")
    rules: dict[str, RubricRule] = {}
    for name, table in raw.items():
        where = f"rubrics.{name}"
        if not isinstance(table, dict):
            raise _fail(src, f"{where} must be a table")
        _reject_unknown(table, RUBRIC_KEYS, where, src)
        if "margin" not in table:
            raise _fail(src, f"{where} needs a margin (0.0 is a valid margin)")
        margin = _number(table["margin"], f"{where}.margin", src)
        if margin < 0.0:
            raise _fail(src, f"{where}.margin must be zero or positive, got {margin}")
        rules[name] = RubricRule(
            margin=margin,
            zero_tolerance=_flag(
                table.get("zero_tolerance", False), f"{where}.zero_tolerance", src
            ),
            higher_is_better=_flag(
                table.get("higher_is_better", True), f"{where}.higher_is_better", src
            ),
        )
    return rules


def _parse_gate(raw: Any, src: str) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise _fail(src, "[gate] must be a table")
    _reject_unknown(raw, GATE_KEYS, "[gate]", src)
    settings: dict[str, Any] = {}
    if "min_scenes" in raw:
        settings["min_scenes"] = _integer(raw["min_scenes"], "gate.min_scenes", src)
        if settings["min_scenes"] < 1:
            raise _fail(src, f"gate.min_scenes must be at least 1, got {settings['min_scenes']}")
    if "min_coverage" in raw:
        settings["min_coverage"] = _number(raw["min_coverage"], "gate.min_coverage", src)
        if not 0.0 < settings["min_coverage"] <= 1.0:
            raise _fail(src, f"gate.min_coverage must be in (0, 1], got {settings['min_coverage']}")
    if "alpha" in raw:
        settings["alpha"] = _number(raw["alpha"], "gate.alpha", src)
        if not 0.0 < settings["alpha"] < 1.0:
            raise _fail(src, f"gate.alpha must be between 0 and 1, got {settings['alpha']}")
    if "on_inconclusive" in raw:
        choice = raw["on_inconclusive"]
        if choice not in {"fail", "warn"}:
            raise _fail(src, f"gate.on_inconclusive must be 'fail' or 'warn', got {choice!r}")
        settings["on_inconclusive"] = choice
    if "seed" in raw:
        settings["seed"] = _integer(raw["seed"], "gate.seed", src)
    if "n_resamples" in raw:
        settings["n_resamples"] = _integer(raw["n_resamples"], "gate.n_resamples", src)
        if settings["n_resamples"] < 1:
            raise _fail(src, f"gate.n_resamples must be at least 1, got {settings['n_resamples']}")
    return settings


def _parse_overrides(raw: Any, src: str) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise _fail(src, "[overrides] must be a table")
    _reject_unknown(raw, OVERRIDE_KEYS, "[overrides]", src)
    overrides: dict[str, str] = {}
    for name, reason in raw.items():
        if not isinstance(reason, str) or not reason.strip():
            raise _fail(src, f"overrides.{name} needs a written reason, not {reason!r}")
        overrides[name] = reason.strip()
    return overrides


def parse_config(text: str, *, source: str = "gate.toml") -> GateConfig:
    """Parse and validate ``gate.toml`` from ``text``, naming ``source`` in errors."""
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise _fail(source, f"not valid TOML: {exc}") from exc
    _reject_unknown(document, TOP_LEVEL_KEYS, "the file", source)
    if "rubrics" not in document:
        raise _fail(source, "a gate needs at least one [rubrics.<name>] table")
    return GateConfig(
        rubrics=_parse_rules(document["rubrics"], source),
        overrides=_parse_overrides(document.get("overrides"), source),
        **_parse_gate(document.get("gate"), source),
    )


def load_config(path: str | Path) -> GateConfig:
    """Read and validate the ``gate.toml`` at ``path``."""
    file = Path(path)
    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read gate config {file}: {exc}") from exc
    return parse_config(text, source=str(file))


def check_rules(config: GateConfig, available: Sequence[str]) -> list[str]:
    """The configured rubrics neither log scored, as one warning each.

    A rule for a rubric that does not exist usually means a renamed rubric, and
    a gate that silently stops judging it would report ``NOT_WORSE`` forever.
    """
    known = set(available)
    return [
        f"gate.toml configures rubric {name!r}, which neither log scored; "
        "it was not judged (renamed rubric?)"
        for name in sorted(config.rubrics)
        if name not in known
    ]
