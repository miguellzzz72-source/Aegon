# aegon-robots-gate

A regression gate for [Aegon Robots](https://github.com/miguellzzz72-source/Aegon):
after a policy changes, answer one question. Did it get worse, where, and can
we trust that answer?

```bash
aegon-robots-gate check baseline.json candidate.json --config gate.toml
```

## End-to-end demo

```bash
aegon-robots-gate demo
```

The demo writes `gate.toml` and four synthetic eval logs into `gate-demo/`,
then runs the real `check` command against them. It proves the public contract
end to end: `NOT_WORSE` exits `0`, `REGRESSED` exits `1`, `NOT_COMPARABLE`
exits `2`, and `INCONCLUSIVE` exits `3`. Every generated log is a real
schema-v3 `EvalLog`, so you can inspect the report or rerun `check` by hand
afterward.

## Start a repository

```bash
aegon-robots-gate init --dir .
```

`init` writes a validated `gate.toml` and a GitHub Actions workflow that runs
`check`, appends the Markdown report to `$GITHUB_STEP_SUMMARY`, and preserves
the exit code so a regression fails the job. Use `--rubric` (repeatable),
`--margin`, and `--min-scenes` to set the contract; `--ci none` writes only the
config. Existing files are never overwritten unless you pass `--force`.

## Why a margin and not a p-value

"No significant difference" does not mean "no regression". A small experiment
almost never finds a significant difference, so a p-value gate passes
everything and catches nothing. A gate compares the *size* of the change against
a margin the team fixed before the candidate ran: the largest drop they are
willing to accept.

## Verdicts

| Verdict | Rule | Exit code |
| --- | --- | --- |
| `NOT_WORSE` | the whole interval is at or above `-margin` | 0 |
| `REGRESSED` | the whole interval is below `-margin`, or a safety rubric lost a scene | 1 |
| `NOT_COMPARABLE` | different task, benchmark, scenes, rubrics, reducer or embodiment | 2 |
| `INCONCLUSIVE` | the interval straddles `-margin`, too few scenes, or low coverage | 3 |

The overall verdict is the worst one any rubric earned, checked in that order.
`gate.on_inconclusive = "warn"` makes `INCONCLUSIVE` exit `0`.

## Configuration

```toml
[gate]
min_scenes = 30
min_coverage = 0.95
alpha = 0.05
on_inconclusive = "fail"   # "fail" or "warn"
seed = 0

[rubrics.success]
margin = 0.10

[rubrics.safe]
zero_tolerance = true
margin = 0.0
```

A safety rubric uses the stricter rule: any scene that scores below the
baseline is `REGRESSED`, whatever the interval says. It also needs every scene
scored, because the one unscored scene could be the failure.

## The report

`check` prints Markdown: the verdict, each rubric's interval and coverage,
comparability findings, the dropped scenes with their record ids and folders,
and the exact versions of both runs. `--json` prints the same content for CI,
and `--report PATH` also writes the Markdown (for `$GITHUB_STEP_SUMMARY`).

## Sizing the experiment

```bash
aegon-robots-gate plan pilot-a.json pilot-b.json --margin 0.10
```

Run the same policy twice on the same scenes, and this measures the noise
(`sigma`), computes the scenes a verdict needs, and reports whether the A/A test
found a drop where there cannot be one. A rig that fails its A/A test cannot
gate anything.

## Which failures grew

```bash
aegon-robots-gate groups baseline.json candidate.json
```

Every failed trial falls into one bucket, named by the rubric it missed, the
reason it ended and the guard that rewrote its action. The table is ordered by
growth, and a group that vanished still appears. A trial failed if it scored
below `--below` (default `1.0`): the threshold is explicit because the log does
not record a rubric's best possible score. It is also registered as the
`failures` analyzer, so `aegon-robots analyze failures A.json B.json` works.

## Regressions

```bash
aegon-robots-gate cases logs/run.json --rubric success --out regressions.toml
aegon-robots-gate regressions regressions.toml baseline.json candidate.json
```

A scene picked because one version failed is biased, so the suite is reported
separately from the benchmark. A case is `FIXED` when it reaches the threshold,
`IMPROVED` when it moved without passing, `NOT_RUN` when the candidate never ran
it, and `UNCONFIRMED` until a person says it was a policy failure. `check
--regressions PATH` prints the suite inside the gate report.

## History

```bash
aegon-robots-gate history logs/ --benchmark reach-suite
```

Rebuilt from the logs on every call, so CI needs no write access to the
repository. Points are compared only within one benchmark version.

## Sequential non-inferiority

Fixed-sample gates have to wait for the end. When scenes are expensive and you
want to stop as soon as the evidence settles, the plugin also runs the
sequential test by betting from the [Aegon Robots sequential guide](https://github.com/miguellzzz72-source/Aegon/blob/main/docs/guide/sequential-test.md):

```bash
aegon-robots-gate sequential init --config sequential.toml --scenes scenes.json --state state.json
aegon-robots-gate sequential record state.json SCENE results.json
aegon-robots-gate sequential report state.json --out sequential-report.md
aegon-robots-gate sequential simulate
```

`init` shuffles the scenes with the saved seed, alternates which version runs
first, and writes a JSON state file. `record` checks one scene's scores,
updates every wallet and saves the state atomically. Each non-safety metric
has two wallets; release needs all of them `NOT_WORSE`, any `REGRESSED` blocks,
and `alpha_down = alpha / k` across `k` wallet metrics. A safety metric blocks
on any new failure and needs `ceil(3 / r)` clean scenes to pass. The report
keeps the early-stop, remaining-estimate and scope caveats. The parameters
file is validated and fixed before the first scene. Real-hardware A/A remains
a manual check before release decisions; the synthetic simulation is not a
substitute.

## Licence

MIT, like the framework it gates.
