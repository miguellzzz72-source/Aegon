"""A regression suite: the failures we wrote down, and whether the fix held."""

from __future__ import annotations

from pathlib import Path

import pytest

from aegon_robots.errors import ConfigError
from aegon_robots.log import read_eval_log
from aegon_robots_gate.regressions import (
    FIXED,
    IMPROVED,
    NOT_RUN,
    STILL_FAILING,
    UNCONFIRMED,
    CaseResult,
    FailureCase,
    Regressions,
    cases_by_rubric,
    collect,
    compare_suite,
    load_regressions,
    parse_regressions,
    render_table,
    save_regressions,
    suite_warnings,
)
from conftest import flat, make_log

CONFIRMED = FailureCase(
    scene_id="scene-3",
    rubric="success",
    instruction="reach the cube",
    category="grasp",
    confirmed_by="joao",
    objects="cube 40mm at 0.8, 0.8",
)


# -- a case has to be complete and confirmed ----------------------------------


def test_a_confirmed_case_with_a_recipe_is_rerunnable() -> None:
    assert CONFIRMED.confirmed
    assert CONFIRMED.rerunnable


def test_an_unconfirmed_case_says_so() -> None:
    assert not FailureCase(scene_id="s", rubric="success", confirmed_by="  ").confirmed


@pytest.mark.parametrize(
    "case",
    [
        FailureCase(scene_id="s", rubric="success", instruction="reach"),
        FailureCase(scene_id="s", rubric="success", objects="cube"),
        FailureCase(scene_id="", rubric="success", instruction="reach", objects="cube"),
    ],
)
def test_a_case_without_a_recipe_is_not_rerunnable(case: FailureCase) -> None:
    """Someone who never saw the failure must be able to rebuild the scene."""
    assert not case.rerunnable


def test_any_one_piece_of_the_recipe_is_enough() -> None:
    for field in ("objects", "placement", "setup_photo"):
        recipe = {"objects": "", "placement": "", "setup_photo": ""}
        recipe[field] = "x"
        case = FailureCase(
            scene_id="s",
            rubric="success",
            instruction="reach",
            objects=recipe["objects"],
            placement=recipe["placement"],
            setup_photo=recipe["setup_photo"],
        )
        assert case.rerunnable, field


# -- the suite ----------------------------------------------------------------


def test_a_suite_needs_a_version() -> None:
    with pytest.raises(ConfigError, match="non-empty version"):
        Regressions(version="  ")


def test_a_suite_lists_each_scene_once_per_rubric() -> None:
    with pytest.raises(ConfigError, match="twice"):
        Regressions(version="1", cases=(CONFIRMED, CONFIRMED))


def test_the_same_scene_may_appear_for_two_rubrics() -> None:
    other = FailureCase(scene_id="scene-3", rubric="safe", confirmed_by="joao")
    assert len(Regressions(version="1", cases=(CONFIRMED, other)).cases) == 2


def test_the_problems_name_what_is_missing() -> None:
    suite = Regressions(
        version="1",
        cases=(CONFIRMED, FailureCase(scene_id="scene-9", rubric="success")),
    )
    problems = suite.problems()
    assert len(problems) == 2
    assert "nobody confirmed" in problems[0]
    assert "recipe is incomplete" in problems[1]


def test_a_complete_suite_has_no_problems() -> None:
    assert Regressions(version="1", cases=(CONFIRMED,)).problems() == []


def test_the_suite_serializes_its_cases() -> None:
    data = Regressions(version="2", cases=(CONFIRMED,)).to_dict()
    assert data["version"] == "2"
    assert data["cases"][0]["confirmed"] is True
    assert data["cases"][0]["record_ids"] == []


def test_cases_can_be_read_back_grouped_by_rubric() -> None:
    other = FailureCase(scene_id="scene-4", rubric="safe", confirmed_by="joao")
    grouped = cases_by_rubric(Regressions(version="1", cases=(CONFIRMED, other)))
    assert list(grouped) == ["success", "safe"]


# -- reading and writing ------------------------------------------------------


TOML = """
version = "1"

[[case]]
scene_id = "scene-3"
rubric = "success"
instruction = "reach the cube"
category = "grasp"
confirmed_by = "joao"
source = "logs/run.json"
record_ids = ["rec-3-0", "rec-3-1"]
objects = "cube 40mm at 0.8, 0.8"
placement = "cube centred, arm at home"
setup_photo = "photos/scene-3.jpg"
"""


def test_a_suite_parses_from_toml() -> None:
    suite = parse_regressions(TOML)
    assert suite.version == "1"
    case = suite.cases[0]
    assert case.record_ids == ("rec-3-0", "rec-3-1")
    assert case.objects.startswith("cube 40mm")
    assert case.confirmed


def test_a_suite_round_trips_through_toml(tmp_path: Path) -> None:
    suite = Regressions(version="1", cases=(CONFIRMED,))
    path = save_regressions(suite, tmp_path / "out" / "regressions.toml")
    assert load_regressions(path) == suite


def test_a_suite_written_by_hand_with_quotes_round_trips(tmp_path: Path) -> None:
    case = FailureCase(
        scene_id='scene-"quoted"',
        rubric="success",
        instruction='put the "red" cube back',
        confirmed_by="joao",
        objects="cube",
    )
    path = save_regressions(Regressions(version="1", cases=(case,)), tmp_path / "r.toml")
    assert load_regressions(path).cases[0] == case


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("version = 1\n", "not valid TOML|needs a non-empty version"),
        ('version = "1"\nextra = 2\n', "unknown key"),
        ("[[case]]\nscene_id = 's'\nrubric = 'r'\n", "needs a non-empty version"),
        ('version = "1"\ncase = "nope"\n', "array of tables"),
        ('version = "1"\ncase = ["not a table"]\n', "must be a table"),
        ('version = "1"\n[[case]]\nrubric = "r"\n', "non-empty scene_id"),
        ('version = "1"\n[[case]]\nscene_id = "s"\n', "non-empty rubric"),
        ('version = "1"\n[[case]]\nscene_id = "s"\nrubric = "r"\nmystery = 1\n', "unknown key"),
        (
            'version = "1"\n[[case]]\nscene_id = "s"\nrubric = "r"\nrecord_ids = [1]\n',
            "list of strings",
        ),
        (
            'version = "1"\n[[case]]\nscene_id = "s"\nrubric = "r"\nrecord_ids = "x"\n',
            "list of strings",
        ),
    ],
)
def test_a_malformed_suite_is_rejected(text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_regressions(text)


def test_a_missing_suite_file_is_reported_plainly(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read regression suite"):
        load_regressions(tmp_path / "absent.toml")


# -- collecting a draft -------------------------------------------------------


def test_collecting_drafts_the_scenes_that_failed(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json", {"s0": 1.0, "s1": 0.0}, records=True)
    log = read_eval_log(str(path))
    suite = collect(log, rubric="success", source=str(path))
    assert [case.scene_id for case in suite.cases] == ["s1"]
    case = suite.cases[0]
    assert case.record_ids == ("rec-s1-0", "rec-s1-1", "rec-s1-2", "rec-s1-3", "rec-s1-4")
    assert case.source == str(path)
    assert not case.confirmed
    assert not case.rerunnable


def test_a_draft_says_what_a_person_still_has_to_supply(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json", {"s0": 0.0})
    suite = collect(read_eval_log(str(path)), rubric="success")
    problems = suite.problems()
    assert any("nobody confirmed" in problem for problem in problems)
    assert any("recipe is incomplete" in problem for problem in problems)


def test_collecting_from_a_clean_run_drafts_nothing(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json", flat(3, 1.0))
    assert collect(read_eval_log(str(path)), rubric="success").cases == ()


def test_collecting_honours_a_threshold(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json", {"s0": 1.0, "s1": 0.6})
    suite = collect(read_eval_log(str(path)), rubric="success", threshold=0.8)
    assert [case.scene_id for case in suite.cases] == ["s1"]


def test_collecting_skips_a_scene_with_no_score(tmp_path: Path) -> None:
    path = make_log(tmp_path / "run.json", {"s0": 1.0, "s1": None})
    assert collect(read_eval_log(str(path)), rubric="success").cases == ()


# -- checking a suite against two runs ---------------------------------------


def _suite(*cases: FailureCase) -> Regressions:
    return Regressions(version="1", cases=cases)


def _run(tmp_path: Path, name: str, scores: dict[str, float]) -> object:
    return read_eval_log(str(make_log(tmp_path / name, scores)))


def test_a_case_that_now_passes_is_fixed(tmp_path: Path) -> None:
    suite = _suite(CONFIRMED)
    results = compare_suite(
        suite,
        _run(tmp_path, "base.json", {"scene-3": 0.0}),  # type: ignore[arg-type]
        _run(tmp_path, "cand.json", {"scene-3": 1.0}),  # type: ignore[arg-type]
    )
    assert results[0].status == FIXED


def test_a_case_that_improved_without_passing_says_improved(tmp_path: Path) -> None:
    suite = _suite(CONFIRMED)
    results = compare_suite(
        suite,
        _run(tmp_path, "base.json", {"scene-3": 0.0}),  # type: ignore[arg-type]
        _run(tmp_path, "cand.json", {"scene-3": 0.5}),  # type: ignore[arg-type]
    )
    assert results[0].status == IMPROVED


def test_a_case_that_still_fails_says_so(tmp_path: Path) -> None:
    suite = _suite(CONFIRMED)
    results = compare_suite(
        suite,
        _run(tmp_path, "base.json", {"scene-3": 0.0}),  # type: ignore[arg-type]
        _run(tmp_path, "cand.json", {"scene-3": 0.0}),  # type: ignore[arg-type]
    )
    assert results[0].status == STILL_FAILING


def test_a_scene_the_candidate_never_ran_is_not_a_fix(tmp_path: Path) -> None:
    """A scene that quietly left the benchmark looks like a fix and is the opposite."""
    suite = _suite(CONFIRMED)
    results = compare_suite(
        suite,
        _run(tmp_path, "base.json", {"scene-3": 0.0}),  # type: ignore[arg-type]
        _run(tmp_path, "cand.json", {"scene-4": 1.0}),  # type: ignore[arg-type]
    )
    assert results[0].status == NOT_RUN
    assert results[0].candidate is None


def test_an_unconfirmed_case_is_never_counted_as_fixed(tmp_path: Path) -> None:
    suite = _suite(FailureCase(scene_id="scene-3", rubric="success", instruction="reach"))
    results = compare_suite(
        suite,
        _run(tmp_path, "base.json", {"scene-3": 0.0}),  # type: ignore[arg-type]
        _run(tmp_path, "cand.json", {"scene-3": 1.0}),  # type: ignore[arg-type]
    )
    assert results[0].status == UNCONFIRMED


def test_a_lower_is_better_case_is_fixed_when_it_falls_below_the_threshold(
    tmp_path: Path,
) -> None:
    case = FailureCase(scene_id="scene-3", rubric="success", confirmed_by="joao", objects="cube")
    results = compare_suite(
        _suite(case),
        _run(tmp_path, "base.json", {"scene-3": 40.0}),  # type: ignore[arg-type]
        _run(tmp_path, "cand.json", {"scene-3": 10.0}),  # type: ignore[arg-type]
        threshold=20.0,
        higher_is_better=False,
    )
    assert results[0].status == FIXED


def test_a_case_the_baseline_never_scored_is_not_a_fix(tmp_path: Path) -> None:
    suite = _suite(CONFIRMED)
    results = compare_suite(
        suite,
        _run(tmp_path, "base.json", {"scene-4": 0.0}),  # type: ignore[arg-type]
        _run(tmp_path, "cand.json", {"scene-3": 0.0}),  # type: ignore[arg-type]
    )
    assert results[0].status == STILL_FAILING
    assert results[0].baseline is None


def test_the_result_serializes_its_status(tmp_path: Path) -> None:
    result = CaseResult(case=CONFIRMED, baseline=0.0, candidate=1.0)
    assert result.to_dict()["status"] == FIXED


# -- reporting ----------------------------------------------------------------


def test_the_table_says_the_suite_is_reported_separately() -> None:
    text = render_table((CaseResult(case=CONFIRMED, baseline=0.0, candidate=1.0),), version="3")
    assert "Regressions v3" in text
    assert "Reported separately" in text
    assert "| `scene-3` / `success` | 0.000 | 1.000 | FIXED |" in text


def test_an_empty_suite_renders_a_heading_only() -> None:
    text = render_table((), version="1")
    assert "no cases" in text


def test_a_missing_score_prints_as_not_available() -> None:
    text = render_table((CaseResult(case=CONFIRMED, baseline=None, candidate=None),), version="1")
    assert "| n/a | n/a |" in text


def test_the_warnings_count_the_problems_instead_of_repeating_them() -> None:
    suite = Regressions(
        version="4",
        cases=(
            FailureCase(scene_id="s1", rubric="r"),
            FailureCase(scene_id="s2", rubric="r"),
        ),
    )
    warnings = suite_warnings(suite)
    assert len(warnings) == 2
    assert warnings[0].startswith("regressions v4: 2 of 2 case(s) unconfirmed")
    assert "'s1'" in warnings[0]
    assert "incomplete recipe" in warnings[1]


def test_a_confirmed_suite_with_a_recipe_has_no_warnings() -> None:
    assert suite_warnings(Regressions(version="1", cases=(CONFIRMED,))) == []


def test_text_that_is_not_toml_at_all_is_rejected() -> None:
    with pytest.raises(ConfigError, match="not valid TOML"):
        parse_regressions("this is not toml", source="suite.toml")
