"""The ``sequential`` command family: init, record, report and simulate."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from aegon_robots.errors import ConfigError
from aegon_robots.sequential import CONTINUE
from aegon_robots_gate.decide import exit_code
from aegon_robots_gate.sequential import (
    SequentialExperiment,
    load_scene_ids,
    load_scene_results,
    load_state,
    save_state,
)
from aegon_robots_gate.sequential_config import load_sequential_config
from aegon_robots_gate.sequential_report import (
    render_sequential_report,
    sequential_report,
    write_sequential_report,
)
from aegon_robots_gate.simulation import (
    DEFAULT_ALPHA,
    DEFAULT_BASE_RATE,
    DEFAULT_BUDGET,
    DEFAULT_C,
    DEFAULT_DROPS,
    DEFAULT_MARGIN,
    DEFAULT_REPS,
    DEFAULT_TRIALS,
    render_simulation,
    simulate_sequential,
)


def add_sequential_parser(sub: Any) -> None:
    """Register the ``sequential`` subcommand and its actions on ``sub``."""
    sequential = sub.add_parser(
        "sequential", help="run a sequential non-inferiority test, one scene at a time"
    )
    seq = sequential.add_subparsers(dest="sequential_action", required=True)

    seq_init = seq.add_parser("init", help="create a state file from a config and scene list")
    seq_init.add_argument("--config", required=True, help="path to sequential.toml")
    seq_init.add_argument("--scenes", required=True, help="JSON list of unique scene ids")
    seq_init.add_argument("--state", required=True, help="state JSON file to create")

    seq_record = seq.add_parser("record", help="record one scene and save the updated state")
    seq_record.add_argument("state", help="state JSON file")
    seq_record.add_argument("scene", help="scene id, which must be next in the seeded order")
    seq_record.add_argument(
        "results", help="JSON object mapping each metric to {baseline, candidate}"
    )

    seq_report = seq.add_parser("report", help="print the step 9 report for a state file")
    seq_report.add_argument("state", help="state JSON file")
    seq_report.add_argument("--out", default=None, help="also write the Markdown report here")
    seq_report.add_argument("--json", action="store_true", help="print the report as JSON")

    seq_sim = seq.add_parser("simulate", help="repeat the synthetic validation from the guide")
    seq_sim.add_argument("--base-rate", type=float, default=DEFAULT_BASE_RATE)
    seq_sim.add_argument("--trials", type=int, default=DEFAULT_TRIALS)
    seq_sim.add_argument("--margin", type=float, default=DEFAULT_MARGIN)
    seq_sim.add_argument("--alpha", type=float, default=DEFAULT_ALPHA)
    seq_sim.add_argument("--budget", type=int, default=DEFAULT_BUDGET)
    seq_sim.add_argument("--c", type=float, default=DEFAULT_C)
    seq_sim.add_argument("--reps", type=int, default=DEFAULT_REPS)
    seq_sim.add_argument("--seed", type=int, default=0)
    seq_sim.add_argument(
        "--drops",
        default=None,
        help="comma-separated real drops (default: 0,0.05,0.10,0.15,0.25)",
    )
    seq_sim.add_argument("--json", action="store_true", help="print the simulation as JSON")


def _sequential_exit(status: str) -> int:
    """Exit code for a sequential state: CONTINUE is still running, so it passes."""
    return 0 if status == CONTINUE else exit_code(status)


def _cmd_init(args: argparse.Namespace) -> int:
    """Create a state file from the parameters and the scene list."""
    config = load_sequential_config(args.config)
    scenes = load_scene_ids(args.scenes)
    experiment = SequentialExperiment.start(config, scenes)
    written = save_state(experiment, args.state)
    print(f"initialized {len(experiment.order)} scene(s); seed {config.seed}")
    print(f"first: {experiment.next_scene} ({experiment.next_first} runs first)")
    print(f"wrote {written}")
    return 0


def _cmd_record(args: argparse.Namespace) -> int:
    """Record one scene's results, update every wallet, and save the state."""
    experiment = load_state(args.state)
    already = experiment.decision is not None
    results = load_scene_results(args.results)
    status = experiment.record_scene(args.scene, results)
    save_state(experiment, args.state)
    if already:
        print(f"experiment already settled: {status} ({experiment.reason})")
        return _sequential_exit(status)
    remaining = experiment.remaining_estimate()
    suffix = f"; about {remaining} scene(s) remaining" if remaining is not None else ""
    print(f"{args.scene}: {status} ({len(experiment.records)} scene(s) run{suffix})")
    if experiment.reason:
        print(f"reason: {experiment.reason}")
    if experiment.next_scene is not None:
        print(f"next: {experiment.next_scene} ({experiment.next_first} runs first)")
    return _sequential_exit(status)


def _cmd_report(args: argparse.Namespace) -> int:
    """Print the step 9 report for a saved state, as Markdown or JSON."""
    experiment = load_state(args.state)
    report = sequential_report(experiment)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        sys.stdout.write(render_sequential_report(report))
    if args.out is not None:
        written = write_sequential_report(report, args.out)
        print(f"wrote {written}", file=sys.stderr)
    return _sequential_exit(report["status"])


def _parse_drops(value: str) -> tuple[float, ...]:
    """Parse a comma-separated list of real drop levels."""
    drops: list[float] = []
    for item in value.split(","):
        text = item.strip()
        if not text:
            raise ConfigError(f"drops must be comma-separated numbers, got {value!r}")
        try:
            drops.append(float(text))
        except ValueError as exc:
            raise ConfigError(f"drops must be comma-separated numbers, got {value!r}") from exc
    return tuple(drops)


def _cmd_simulate(args: argparse.Namespace) -> int:
    """Repeat the guide's synthetic validation with configured numbers."""
    drops = DEFAULT_DROPS if args.drops is None else _parse_drops(args.drops)
    report = simulate_sequential(
        base_rate=args.base_rate,
        trials_per_scene=args.trials,
        margin=args.margin,
        alpha=args.alpha,
        n_max=args.budget,
        c=args.c,
        reps=args.reps,
        seed=args.seed,
        drops=drops,
    )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        sys.stdout.write(render_simulation(report))
    return 0


def run_sequential(args: argparse.Namespace) -> int:
    """Dispatch one ``sequential`` action."""
    if args.sequential_action == "init":
        return _cmd_init(args)
    if args.sequential_action == "record":
        return _cmd_record(args)
    if args.sequential_action == "report":
        return _cmd_report(args)
    return _cmd_simulate(args)
