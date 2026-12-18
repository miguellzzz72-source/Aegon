"""``aegon-robots-gate``: check a candidate against a baseline, in CI or by hand.

Exit codes are the interface: ``0`` not worse, ``1`` regressed, ``2`` not
comparable, ``3`` inconclusive. A job that fails on ``1`` and ``2`` and lets a
team decide about ``3`` is the whole point; ``gate.on_inconclusive = "warn"``
makes ``3`` exit ``0`` for a repository that is not ready to be blocked by it.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from aegon_robots.errors import ConfigError
from aegon_robots_gate.adapter import RunLog
from aegon_robots_gate.comparability import compare_runs
from aegon_robots_gate.config import GateConfig, check_rules, load_config
from aegon_robots_gate.decide import INCONCLUSIVE, Verdict, decide, exit_code
from aegon_robots_gate.demo import run_demo
from aegon_robots_gate.groups import compare as compare_groups
from aegon_robots_gate.groups import render_table as render_groups
from aegon_robots_gate.history import build_history, find_logs, render_table, write_jsonl
from aegon_robots_gate.plan import (
    RigChecklist,
    aa_test,
    episode_budget,
    estimate_sigma,
    rig_is_trusted,
)
from aegon_robots_gate.regressions import (
    collect,
    compare_suite,
    load_regressions,
    save_regressions,
    suite_warnings,
)
from aegon_robots_gate.regressions import (
    render_table as render_cases,
)
from aegon_robots_gate.report import build_report, write_markdown
from aegon_robots_gate.scaffold import run_init
from aegon_robots_gate.sequential_cli import add_sequential_parser, run_sequential


def _resolve_config(path: str | None) -> Path:
    """The config to use: the flag, or ``gate.toml``, or the ``ci/`` copy CI uses."""
    if path is not None:
        return Path(path)
    for candidate in (Path("gate.toml"), Path("ci") / "gate.toml"):
        if candidate.is_file():
            return candidate
    raise SystemExit(
        "no gate config found; pass --config PATH (a gate.toml with a [rubrics.<name>] table)"
    )


def _decide_all(baseline: RunLog, candidate: RunLog, config: GateConfig) -> dict[str, Verdict]:
    """Decide every configured rubric both runs scored, in config order."""
    verdicts: dict[str, Verdict] = {}
    known = set(baseline.rubrics()) | set(candidate.rubrics())
    for rubric in config.rubrics:
        # A rule for a rubric neither log scored is reported as a warning by
        # check_rules; deciding it would only add a second, louder complaint.
        if rubric not in known:
            continue
        rule = config.rule(rubric)
        verdicts[rubric] = decide(
            baseline.scores(rubric),
            candidate.scores(rubric),
            margin=rule.margin,
            min_scenes=config.min_scenes,
            min_coverage=config.min_coverage,
            higher_is_better=rule.higher_is_better,
            zero_tolerance=rule.zero_tolerance,
            alpha=config.alpha,
            n_resamples=config.n_resamples,
            seed=config.seed,
        )
    return verdicts


def _cmd_check(args: argparse.Namespace) -> int:
    """Compare two runs against the configured margins and report the verdict."""
    config = load_config(_resolve_config(args.config))
    baseline = RunLog.load(args.baseline)
    candidate = RunLog.load(args.candidate)
    comparability = compare_runs(baseline, candidate, overrides=config.overrides)
    warnings = check_rules(config, baseline.rubrics() + candidate.rubrics())
    if args.rig is not None:
        warnings.extend(RigChecklist.load(args.rig).problems())
    suite = load_regressions(args.regressions) if args.regressions is not None else None
    results = (
        compare_suite(suite, baseline.rescored, candidate.rescored) if suite is not None else ()
    )
    if suite is not None:
        warnings.extend(suite_warnings(suite))
    verdicts = {} if comparability.blocked else _decide_all(baseline, candidate, config)
    report = build_report(
        baseline=baseline,
        candidate=candidate,
        verdicts=verdicts,
        comparability=comparability,
        warnings=warnings,
        regressions=suite,
        regression_results=results,
    )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        sys.stdout.write(report.to_markdown())
    if args.report is not None:
        written = write_markdown(report, args.report)
        print(f"wrote {written}", file=sys.stderr)
    if report.verdict == INCONCLUSIVE and config.on_inconclusive == "warn":
        print(
            'warning: INCONCLUSIVE, which gate.on_inconclusive = "warn" lets pass',
            file=sys.stderr,
        )
    return exit_code(report.verdict, on_inconclusive=config.on_inconclusive)


def _cmd_history(args: argparse.Namespace) -> int:
    """Rebuild one benchmark's metric history from the logs on disk."""
    config = load_config(_resolve_config(args.config))
    paths = [path for root in args.logs for path in find_logs(root)]
    rows = build_history(paths, benchmark=args.benchmark, config=config)
    if args.json:
        print(json.dumps([row.to_dict() for row in rows], indent=2))
    else:
        sys.stdout.write(render_table(rows))
    if args.out is not None:
        print(f"wrote {write_jsonl(rows, args.out)}", file=sys.stderr)
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    """Size an experiment from an A/A pilot, and say whether the rig can be trusted."""
    baseline = RunLog.load(args.baseline)
    repeat = RunLog.load(args.repeat)
    rubric = args.rubric or next(iter(baseline.rubrics()), None)
    if rubric is None:
        raise SystemExit(f"{baseline.path} scored no rubric, so there is nothing to plan")
    first, second = baseline.scores(rubric), repeat.scores(rubric)
    sigma = estimate_sigma(first, second)
    budget = episode_budget(sigma, args.margin, trials_per_scene=args.trials)
    verdict = aa_test(first, second, margin=args.margin, seed=args.seed)
    data = {
        "rubric": rubric,
        "budget": budget.to_dict(),
        "aa": {
            "status": verdict.status,
            "reason": verdict.reason,
            "trusted": rig_is_trusted(verdict),
        },
    }
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(f"rubric: {rubric}")
        print(f"sigma from the pilot: {sigma:.3f}")
        print(budget.describe())
        print(f"A/A test: {verdict.status} ({verdict.reason})")
        if not rig_is_trusted(verdict):
            print("the rig reported a drop between two identical policies; fix it before gating")
    return 0 if rig_is_trusted(verdict) else 1


def _cmd_groups(args: argparse.Namespace) -> int:
    """List two runs' failure groups and say which kinds grew."""
    baseline = RunLog.load(args.baseline)
    candidate = RunLog.load(args.candidate)
    rubrics = (
        [args.rubric]
        if args.rubric
        else [name for name in baseline.rubrics() if name in candidate.rubrics()]
    )
    if not rubrics:
        raise SystemExit("the two logs share no rubric, so there is nothing to group")
    sections: dict[str, list[dict[str, object]]] = {}
    for rubric in rubrics:
        deltas = compare_groups(
            baseline.rescored,
            candidate.rescored,
            rubric=rubric,
            threshold=args.below,
            higher_is_better=not args.lower_is_better,
        )
        sections[rubric] = [delta.to_dict() for delta in deltas]
        if not args.json:
            print(f"## {rubric}\n")
            sys.stdout.write(render_groups(deltas))
    if args.json:
        print(json.dumps({"groups": sections}, indent=2))
    return 0


def _cmd_cases(args: argparse.Namespace) -> int:
    """Draft a regression suite from one run's failing scenes, for a person to confirm."""
    run = RunLog.load(args.log)
    rubric = args.rubric or next(iter(run.rubrics()), None)
    if rubric is None:
        raise SystemExit(f"{run.path} scored no rubric, so nothing failed")
    if rubric not in run.rubrics():
        known = ", ".join(run.rubrics())
        raise SystemExit(f"{run.path} scored no rubric {rubric!r}; scored: {known}")
    suite = collect(
        run.log,
        rubric=rubric,
        source=str(run.path),
        threshold=args.below,
        higher_is_better=not args.lower_is_better,
    )
    if args.out is not None:
        print(f"wrote {save_regressions(suite, args.out)}", file=sys.stderr)
    print(f"{len(suite.cases)} failing scene(s) drafted for rubric {rubric!r}")
    for case in suite.cases:
        print(f"  {case.scene_id}")
    if suite.cases:
        print(
            "\nconfirm each one is a policy failure (set confirmed_by) and record how to "
            "rebuild the scene (objects, placement, setup_photo) before publishing it"
        )
    return 0


def _cmd_regressions(args: argparse.Namespace) -> int:
    """Check a published regression suite against two runs."""
    suite = load_regressions(args.suite)
    baseline = RunLog.load(args.baseline)
    candidate = RunLog.load(args.candidate)
    results = compare_suite(suite, baseline.rescored, candidate.rescored)
    if args.json:
        print(
            json.dumps(
                {
                    "version": suite.version,
                    "cases": [result.to_dict() for result in results],
                    "warnings": suite_warnings(suite),
                },
                indent=2,
            )
        )
        return 0
    sys.stdout.write(render_cases(results, version=suite.version))
    for warning in suite_warnings(suite):
        print(f"warning: {warning}", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """The command-line parser for every subcommand."""
    parser = argparse.ArgumentParser(
        prog="aegon-robots-gate",
        description="Regression gate: did a policy change get worse, and can we trust that?",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="compare a candidate log against a baseline log")
    check.add_argument("baseline", help="baseline eval log, or a folder holding exactly one")
    check.add_argument("candidate", help="candidate eval log, or a folder holding exactly one")
    check.add_argument(
        "--config", default=None, help="path to gate.toml (default: gate.toml or ci/gate.toml)"
    )
    check.add_argument("--report", default=None, help="also write the Markdown report here")
    check.add_argument("--json", action="store_true", help="print the report as JSON")
    check.add_argument("--rig", default=None, help="rig checklist to fold into the report")
    check.add_argument(
        "--regressions",
        default=None,
        help="regression suite to check alongside the gate (reported separately)",
    )

    groups = sub.add_parser("groups", help="group two runs' failures and show which grew")
    groups.add_argument("baseline", help="baseline eval log, or a folder holding exactly one")
    groups.add_argument("candidate", help="candidate eval log, or a folder holding exactly one")
    groups.add_argument("--rubric", default=None, help="group only this rubric")
    groups.add_argument(
        "--below",
        type=float,
        default=1.0,
        help="a trial failed if it scored below this (default: 1.0, i.e. did not succeed)",
    )
    groups.add_argument(
        "--lower-is-better",
        action="store_true",
        help="the rubric's best score is its lowest",
    )
    groups.add_argument("--json", action="store_true", help="print the groups as JSON")

    cases = sub.add_parser("cases", help="draft a regression suite from a run's failures")
    cases.add_argument("log", help="eval log to draft from, or a folder holding exactly one")
    cases.add_argument("--rubric", default=None, help="rubric to draft from (default: the first)")
    cases.add_argument("--out", default=None, help="write the draft suite here")
    cases.add_argument(
        "--below",
        type=float,
        default=1.0,
        help="a scene failed if it scored below this (default: 1.0)",
    )
    cases.add_argument(
        "--lower-is-better",
        action="store_true",
        help="the rubric's best score is its lowest",
    )

    regressions = sub.add_parser("regressions", help="check a published regression suite")
    regressions.add_argument("suite", help="path to the suite TOML")
    regressions.add_argument("baseline", help="baseline eval log, or a folder holding exactly one")
    regressions.add_argument(
        "candidate", help="candidate eval log, or a folder holding exactly one"
    )
    regressions.add_argument("--json", action="store_true", help="print the results as JSON")

    history = sub.add_parser("history", help="rebuild one benchmark's metric history from logs")
    history.add_argument("logs", nargs="+", help="log files or folders to scan")
    history.add_argument("--benchmark", required=True, help="benchmark name to report on")
    history.add_argument("--config", default=None, help="path to gate.toml")
    history.add_argument("--out", default=None, help="also write history.jsonl here")
    history.add_argument("--json", action="store_true", help="print the rows as JSON")

    plan = sub.add_parser("plan", help="size an experiment from an A/A pilot")
    plan.add_argument("baseline", help="first pilot log (the policy against itself)")
    plan.add_argument("repeat", help="second pilot log, same policy and scenes")
    plan.add_argument("--margin", type=float, required=True, help="largest drop to accept")
    plan.add_argument("--trials", type=int, default=5, help="trials per scene (default: 5)")
    plan.add_argument("--rubric", default=None, help="rubric to plan for (default: the first)")
    plan.add_argument("--seed", type=int, default=0, help="bootstrap seed")
    plan.add_argument("--json", action="store_true", help="print the plan as JSON")

    init = sub.add_parser("init", help="write a starter gate.toml and GitHub workflow")
    init.add_argument("--dir", default=".", help="repository root to write into (default: .)")
    init.add_argument(
        "--rubric",
        action="append",
        default=None,
        help="rubric to gate; repeatable (default: success)",
    )
    init.add_argument("--margin", type=float, default=0.10, help="largest accepted drop")
    init.add_argument("--min-scenes", type=int, default=30, help="minimum paired scenes")
    init.add_argument(
        "--ci",
        choices=("github", "none"),
        default="github",
        help="CI template to write (default: github)",
    )
    init.add_argument("--force", action="store_true", help="overwrite existing files")

    demo = sub.add_parser("demo", help="run a self-contained regression-gate demo")
    demo.add_argument(
        "--out",
        default="gate-demo",
        help="directory for the generated configs and logs (default: gate-demo)",
    )
    demo.add_argument("--json", action="store_true", help="print the demo results as JSON")

    add_sequential_parser(sub)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments, run one subcommand, and return its exit code.

    A configuration problem (an unreadable log, a rubric the file does not
    configure) exits ``2`` with one line on stderr instead of a traceback: in CI
    the message is the whole debugging surface.
    """
    args = build_parser().parse_args(argv)
    try:
        if args.command == "check":
            return _cmd_check(args)
        if args.command == "history":
            return _cmd_history(args)
        if args.command == "groups":
            return _cmd_groups(args)
        if args.command == "cases":
            return _cmd_cases(args)
        if args.command == "regressions":
            return _cmd_regressions(args)
        if args.command == "sequential":
            return run_sequential(args)
        if args.command == "init":
            return run_init(
                Path(args.dir),
                force=args.force,
                rubrics=tuple(args.rubric or ("success",)),
                margin=args.margin,
                min_scenes=args.min_scenes,
                ci=args.ci,
            )
        if args.command == "demo":
            return run_demo(Path(args.out), as_json=args.json)
        return _cmd_plan(args)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
