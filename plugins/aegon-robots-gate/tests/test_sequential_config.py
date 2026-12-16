"""The sequential parameters file: fixed before the run, strict about mistakes."""

from __future__ import annotations

from pathlib import Path

import pytest

from aegon_robots.errors import ConfigError
from aegon_robots_gate.sequential_config import (
    SequentialConfig,
    SequentialRule,
    load_sequential_config,
    parse_sequential_config,
)

FULL = """
[sequential]
margin = 0.10
alpha = 0.05
n_max = 120
c = 0.5
seed = 42

[rubrics.success]
higher_is_better = true

[rubrics.latency]
margin = 0.05
higher_is_better = false

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 0.05
"""


def test_a_full_parameters_file_is_parsed() -> None:
    config = parse_sequential_config(FULL)
    assert config.margin == 0.10
    assert config.alpha == 0.05
    assert config.n_max == 120
    assert config.c == 0.5
    assert config.seed == 42
    assert set(config.rules) == {"success", "latency", "safe"}
    assert config.rules["success"].margin == 0.10
    assert config.rules["latency"].margin == 0.05
    assert config.rules["latency"].higher_is_better is False
    assert config.rules["safe"].zero_tolerance is True
    assert config.rules["safe"].safety_scenes == 60
    assert config.rules["success"].safety_scenes is None


def test_a_minimal_file_uses_the_documented_defaults() -> None:
    config = parse_sequential_config("[sequential]\nmargin = 0.10\n\n[rubrics.success]\n")
    assert config.alpha == 0.05
    assert config.n_max == 120
    assert config.c == 0.5
    assert config.seed == 0
    rule = config.rules["success"]
    assert rule.margin == 0.10
    assert rule.higher_is_better is True
    assert rule.zero_tolerance is False
    assert rule.tolerable_failure_rate is None


def test_a_rule_round_trips_through_its_dict() -> None:
    rule = SequentialRule(
        margin=0.2,
        higher_is_better=False,
        zero_tolerance=True,
        tolerable_failure_rate=0.1,
    )
    assert SequentialRule.from_dict(rule.to_dict()) == rule
    assert rule.safety_scenes == 30


def test_a_rule_without_a_rate_has_no_safety_scene_count() -> None:
    rule = SequentialRule(margin=0.1)
    assert rule.safety_scenes is None


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"margin": -0.1}, "margin must be in"),
        ({"margin": 1.0}, "margin must be in"),
        ({"margin": float("nan")}, "margin must be in"),
        ({"margin": 0.1, "zero_tolerance": True}, "needs tolerable_failure_rate"),
        (
            {"margin": 0.1, "zero_tolerance": True, "tolerable_failure_rate": 0.0},
            "tolerable_failure_rate in",
        ),
        (
            {"margin": 0.1, "zero_tolerance": True, "tolerable_failure_rate": 1.5},
            "tolerable_failure_rate in",
        ),
        (
            {"margin": 0.1, "tolerable_failure_rate": 0.05},
            "only applies to zero_tolerance",
        ),
    ],
)
def test_invalid_rule_values_are_rejected(kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        SequentialRule(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"margin": -0.1}, "sequential.margin"),
        ({"margin": 1.0}, "sequential.margin"),
        ({"margin": 0.1, "rules": {}}, "at least one \\[rubrics\\.<name>\\] table"),
        (
            {"margin": 0.1, "rules": {" ": SequentialRule(margin=0.1)}},
            "rubric name must not be empty",
        ),
        ({"margin": 0.1, "alpha": 0.0}, "sequential.alpha"),
        ({"margin": 0.1, "alpha": 1.0}, "sequential.alpha"),
        ({"margin": 0.1, "n_max": 0}, "sequential.n_max"),
        ({"margin": 0.1, "c": 0.0}, "sequential.c"),
        ({"margin": 0.1, "c": 1.0}, "sequential.c"),
        (
            {
                "margin": 0.1,
                "rules": {
                    "safe": SequentialRule(
                        margin=0.1, zero_tolerance=True, tolerable_failure_rate=0.05
                    )
                },
                "n_max": 10,
            },
            "needs 60 safety scenes",
        ),
    ],
)
def test_invalid_config_values_are_rejected(kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        SequentialConfig(**kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not = [valid", "not valid TOML"),
        (
            "other = 1\n[sequential]\nmargin = 0.1\n[rubrics.success]\n",
            "unknown key.*other",
        ),
        ("[rubrics.success]\n", "needs a \\[sequential\\] table"),
        ("sequential = 1", "\\[sequential\\] must be a table"),
        (
            "[sequential]\nmargin = 0.1\nextra = 1\n[rubrics.success]\n",
            "unknown key.*extra",
        ),
        ("[sequential]\nalpha = 0.05\n[rubrics.success]\n", "needs a margin"),
        ("[sequential]\nmargin = nan\n[rubrics.success]\n", "must be finite"),
        ("[sequential]\nmargin = true\n[rubrics.success]\n", "must be a number"),
        (
            "[sequential]\nmargin = 0.1\nalpha = 'x'\n[rubrics.success]\n",
            "sequential.alpha must be a number",
        ),
        (
            "[sequential]\nmargin = 0.1\nn_max = 1.5\n[rubrics.success]\n",
            "must be an integer",
        ),
        (
            "[sequential]\nmargin = 0.1\nseed = true\n[rubrics.success]\n",
            "must be an integer",
        ),
        (
            "[sequential]\nmargin = 0.1\nc = 1.0\n[rubrics.success]\n",
            "sequential.c must be in \\(0, 1\\)",
        ),
        (
            "[sequential]\nmargin = 0.1\nalpha = 1.0\n[rubrics.success]\n",
            "sequential.alpha must be in \\(0, 1\\)",
        ),
        (
            "[sequential]\nmargin = 0.1\nn_max = 0\n[rubrics.success]\n",
            "sequential.n_max must be at least 1",
        ),
        (
            "[sequential]\nmargin = 1.0\n[rubrics.success]\n",
            "sequential.margin must be in \\[0, 1\\)",
        ),
        ("[sequential]\nmargin = 0.1\n", "at least one \\[rubrics.<name>\\] table"),
        (
            "[sequential]\nmargin = 0.1\n[rubrics]\n",
            "at least one \\[rubrics.<name>\\] table",
        ),
        (
            "rubrics = 1\n[sequential]\nmargin = 0.1\n",
            "\\[rubrics\\] must hold",
        ),
        (
            "[sequential]\nmargin = 0.1\n[rubrics]\nsuccess = 1\n",
            "rubrics.success must be a table",
        ),
        (
            "[sequential]\nmargin = 0.1\n[rubrics.success]\nextra = 1\n",
            "unknown key.*rubrics.success",
        ),
        (
            "[sequential]\nmargin = 0.1\n[rubrics.success]\nmargin = 2.0\n",
            "rubrics.success: rule margin",
        ),
        (
            "[sequential]\nmargin = 0.1\n[rubrics.success]\nhigher_is_better = 'yes'\n",
            "higher_is_better must be true or false",
        ),
        (
            "[sequential]\nmargin = 0.1\n[rubrics.safe]\nzero_tolerance = 1\n",
            "zero_tolerance must be true or false",
        ),
        (
            "[sequential]\nmargin = 0.1\n[rubrics.safe]\nzero_tolerance = true\n",
            "zero_tolerance rule needs tolerable_failure_rate",
        ),
        (
            "[sequential]\nmargin = 0.1\n[rubrics.success]\ntolerable_failure_rate = 0.05\n",
            "only applies to zero_tolerance",
        ),
        (
            "[sequential]\nmargin = 0.1\n[rubrics.safe]\nzero_tolerance = true\n"
            "tolerable_failure_rate = 0.0\n",
            "tolerable_failure_rate in",
        ),
        (
            "[sequential]\nmargin = 0.1\n[rubrics.safe]\nzero_tolerance = true\n"
            "tolerable_failure_rate = 'x'\n",
            "must be a number",
        ),
        (
            "[sequential]\nmargin = 0.1\nn_max = 10\n[rubrics.safe]\n"
            "zero_tolerance = true\ntolerable_failure_rate = 0.05\n",
            "needs 60 safety scenes",
        ),
        (
            '[sequential]\nmargin = 0.1\n[rubrics.""]\n',
            "rubric name must not be empty",
        ),
    ],
)
def test_invalid_parameters_files_are_rejected(text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_sequential_config(text)


def test_the_error_names_the_file() -> None:
    with pytest.raises(ConfigError) as excinfo:
        parse_sequential_config("bad = [", source="ci/sequential.toml")
    assert str(excinfo.value).startswith("ci/sequential.toml: ")


def test_the_config_is_loaded_from_disk(tmp_path: Path) -> None:
    path = tmp_path / "seq.toml"
    path.write_text(FULL, encoding="utf-8")
    config = load_sequential_config(path)
    assert config.rules["safe"].safety_scenes == 60
    assert config.seed == 42


def test_a_missing_parameters_file_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read sequential config"):
        load_sequential_config(tmp_path / "absent.toml")
