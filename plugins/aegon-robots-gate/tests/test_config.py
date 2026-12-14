"""``gate.toml``: the margins a team wrote down, and every way a typo must fail."""

from __future__ import annotations

from pathlib import Path

import pytest

from aegon_robots.errors import ConfigError
from aegon_robots_gate.config import GateConfig, check_rules, load_config, parse_config

VALID = """
[gate]
min_scenes = 30
min_coverage = 0.95
alpha = 0.05
on_inconclusive = "fail"
seed = 0

[rubrics.success]
margin = 0.10

[rubrics.safe]
zero_tolerance = true
margin = 0.0
"""


def test_the_plan_s_example_config_parses() -> None:
    config = parse_config(VALID)
    assert set(config.rubrics) == {"success", "safe"}
    assert config.rubrics["success"].margin == 0.10
    assert not config.rubrics["success"].zero_tolerance
    assert config.rubrics["safe"].zero_tolerance
    assert config.min_scenes == 30
    assert config.min_coverage == 0.95
    assert config.alpha == 0.05
    assert config.on_inconclusive == "fail"
    assert config.n_resamples == 10_000


def test_defaults_apply_when_gate_is_absent() -> None:
    config = parse_config("[rubrics.success]\nmargin = 0.1\n")
    assert config.min_scenes == 30
    assert config.on_inconclusive == "fail"


def test_every_gate_setting_can_be_overridden() -> None:
    config = parse_config(
        "[gate]\n"
        "min_scenes = 6\n"
        "min_coverage = 1.0\n"
        "alpha = 0.01\n"
        'on_inconclusive = "warn"\n'
        "seed = 7\n"
        "n_resamples = 500\n"
        "[rubrics.success]\n"
        "margin = 0.2\n"
        "higher_is_better = false\n"
    )
    assert config.min_scenes == 6
    assert config.min_coverage == 1.0
    assert config.alpha == 0.01
    assert config.on_inconclusive == "warn"
    assert config.seed == 7
    assert config.n_resamples == 500
    assert not config.rubrics["success"].higher_is_better


@pytest.mark.parametrize(
    "text",
    [
        "[gate]\nmin_scenez = 30\n[rubrics.success]\nmargin = 0.1\n",
        "[rubrics.success]\nmargin = 0.1\nmargin_bottom = 0.2\n",
        "[rubric.success]\nmargin = 0.1\n",
        "[rubrics.success]\nmargin = 0.1\n[extra]\n",
    ],
)
def test_an_unknown_key_is_an_error_not_a_default(text: str) -> None:
    with pytest.raises(ConfigError, match="unknown key"):
        parse_config(text)


def test_a_rubric_without_a_margin_is_rejected() -> None:
    with pytest.raises(ConfigError, match="needs a margin"):
        parse_config("[rubrics.success]\nzero_tolerance = true\n")


def test_a_negative_margin_is_rejected() -> None:
    with pytest.raises(ConfigError, match="zero or positive"):
        parse_config("[rubrics.success]\nmargin = -0.1\n")


def test_a_non_numeric_margin_is_rejected() -> None:
    with pytest.raises(ConfigError, match="must be a number"):
        parse_config('[rubrics.success]\nmargin = "0.1"\n')


def test_a_boolean_margin_is_not_a_number() -> None:
    with pytest.raises(ConfigError, match="must be a number"):
        parse_config("[rubrics.success]\nmargin = true\n")


def test_a_non_finite_margin_is_rejected() -> None:
    with pytest.raises(ConfigError, match="must be finite"):
        parse_config("[rubrics.success]\nmargin = inf\n")


@pytest.mark.parametrize("field", ["zero_tolerance", "higher_is_better"])
def test_a_non_boolean_flag_is_rejected(field: str) -> None:
    with pytest.raises(ConfigError, match=f"{field} must be true or false"):
        parse_config(f'[rubrics.success]\nmargin = 0.1\n{field} = "yes"\n')


def test_a_config_without_rubrics_is_rejected() -> None:
    with pytest.raises(ConfigError, match=r"at least one \[rubrics"):
        parse_config("[gate]\nmin_scenes = 30\n")


def test_an_empty_rubrics_table_is_rejected() -> None:
    with pytest.raises(ConfigError, match=r"at least one \[rubrics"):
        parse_config("[rubrics]\n")


def test_a_rubric_that_is_not_a_table_is_rejected() -> None:
    with pytest.raises(ConfigError, match="must be a table"):
        parse_config('[rubrics]\nsuccess = "margin 0.1"\n')


def test_invalid_toml_names_the_source() -> None:
    with pytest.raises(ConfigError, match="not valid TOML"):
        parse_config("this is not toml", source="ci/gate.toml")


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("min_scenes = 0", "min_scenes must be at least 1"),
        ('min_scenes = "30"', "min_scenes must be an integer"),
        ("min_scenes = 1.5", "min_scenes must be an integer"),
        ("min_coverage = 0.0", "min_coverage must be in"),
        ("min_coverage = 2.0", "min_coverage must be in"),
        ("alpha = 0.0", "alpha must be between"),
        ("alpha = 1.0", "alpha must be between"),
        ('on_inconclusive = "maybe"', "on_inconclusive must be"),
        ("n_resamples = 0", "n_resamples must be at least 1"),
        ("n_resamples = 1.5", "n_resamples must be an integer"),
    ],
)
def test_a_meaningless_gate_setting_is_rejected(body: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_config(f"[gate]\n{body}\n[rubrics.success]\nmargin = 0.1\n")


def test_a_gate_that_is_not_a_table_is_rejected() -> None:
    with pytest.raises(ConfigError, match=r"\[gate\] must be a table"):
        parse_config('gate = "fast"\n[rubrics.success]\nmargin = 0.1\n')


def test_an_overrides_entry_that_is_not_a_table_is_rejected() -> None:
    with pytest.raises(ConfigError, match=r"\[overrides\] must be a table"):
        parse_config('overrides = "trust me"\n[rubrics.success]\nmargin = 0.1\n')


def test_an_override_carries_its_written_reason() -> None:
    config = parse_config(
        '[overrides]\nembodiment = "re-rigged the same cell on 2026-12-01"\n'
        "[rubrics.success]\nmargin = 0.1\n"
    )
    assert config.overrides == {"embodiment": "re-rigged the same cell on 2026-12-01"}


def test_an_override_without_a_reason_is_rejected() -> None:
    with pytest.raises(ConfigError, match="written reason"):
        parse_config('[overrides]\nembodiment = "  "\n[rubrics.success]\nmargin = 0.1\n')


def test_an_override_of_an_unknown_field_is_rejected() -> None:
    with pytest.raises(ConfigError, match="unknown key"):
        parse_config('[overrides]\nscenes = "trust me"\n[rubrics.success]\nmargin = 0.1\n')


def test_a_missing_config_file_is_reported_plainly(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read gate config"):
        load_config(tmp_path / "absent.toml")


def test_a_config_file_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "gate.toml"
    path.write_text(VALID, encoding="utf-8")
    config = load_config(path)
    assert config.rubrics["safe"].zero_tolerance


def test_asking_for_an_unconfigured_rubric_names_what_is_configured() -> None:
    config = parse_config(VALID)
    with pytest.raises(ConfigError, match="configured: safe, success"):
        config.rule("accuracy")


def test_asking_for_a_rubric_in_an_empty_config_says_none() -> None:
    config = GateConfig(rubrics={})
    with pytest.raises(ConfigError, match=r"configured: \(none\)"):
        config.rule("accuracy")


def test_a_configured_rubric_neither_log_scored_is_a_warning() -> None:
    config = parse_config(VALID)
    warnings = check_rules(config, ["success", "latency"])
    assert len(warnings) == 1
    assert "'safe'" in warnings[0]
    assert "renamed rubric?" in warnings[0]


def test_every_configured_rubric_scored_is_no_warning() -> None:
    assert check_rules(parse_config(VALID), ["success", "safe"]) == []
