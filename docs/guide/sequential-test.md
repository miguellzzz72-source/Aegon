# Sequential non-inferiority test

When each scene is expensive, a fixed sample size forces a guess before the
run and hides the result until the end. Peeking at an ordinary interval after
every scene inflates the error rate. The sequential test in
[`aegon_robots.sequential`](../../src/aegon_robots/sequential.py) gives an
anytime-valid answer instead: after each scene it updates two evidence wallets
and stops when one crosses its threshold, with the error controlled no matter
when the run stops.

The core module owns [`SequentialTest`](../../src/aegon_robots/sequential.py),
[`scene_difference`](../../src/aegon_robots/sequential.py) and
[`shuffled_order`](../../src/aegon_robots/sequential.py). The gate plugin owns
the parameters file, the per-scene protocol with persisted state, the report,
the simulation and the CLI. The core stays NumPy-only.

## What the decision means

Let `mu` be the mean scene difference, candidate minus baseline, oriented so
positive is better, and let `m` be the margin fixed before the run.

| State | Meaning | Action | CLI exit code |
| --- | --- | --- | --- |
| `NOT_WORSE` | evidence that the real drop is smaller than the margin | release | 0 |
| `REGRESSED` | evidence that the real drop is larger than the margin | block | 1 |
| `CONTINUE` | not enough evidence yet | run the next scene | 0 |
| `INCONCLUSIVE` | budget or scene set ended without a decision | increase the budget, accept a larger margin, or decide with people | 3 |

A configuration or input error exits `2`. The test checks two hypotheses at
once: it rejects `mu <= -m` for `NOT_WORSE` and rejects `mu >= -m` for
`REGRESSED`. Each wallet starts at one unit of capital. Ville's inequality
bounds the chance that either wallet ever reaches `1 / alpha` by luck.

## Fix the parameters before the first scene

Write a `sequential.toml` before running and do not edit it after seeing data.
Changing the margin, budget, seed or rules after looking invalidates the
guarantee.

```toml
[sequential]
margin = 0.10      # largest drop you accept, in [0, 1)
alpha = 0.05       # error budget for each conclusion
n_max = 120        # maximum number of scenes
c = 0.5            # largest fraction of a wallet risked per scene
seed = 7           # shuffle seed, saved with the state

[rubrics.success]

[rubrics.latency]
margin = 0.05
higher_is_better = false

[rubrics.safe]
zero_tolerance = true
tolerable_failure_rate = 0.05
```

Every key is validated and an unknown key is an error. `margin` under
`[sequential]` is required and is the default for every rubric. Each
`[rubrics.<name>]` table enables one metric and may override `margin`,
set `higher_is_better = false` for time or error metrics, or mark a safety
metric with `zero_tolerance = true` plus `tolerable_failure_rate` in `(0, 1]`.
`tolerable_failure_rate` is rejected on a non-safety rubric. A safety rule
needs `ceil(3 / r)` scenes without a failure, and the config rejects an
`n_max` too small to fit it.

The defaults are `alpha = 0.05`, `n_max = 120`, `c = 0.5` and `seed = 0`.
The margin is the only parameter that should follow a conversation with the
team about how much regression is acceptable.

## Run one scene at a time

A scene's results may be a scalar score in `[0, 1]` or a list of attempt
scores in `[0, 1]`. A list is reduced to its mean; the baseline and candidate
need the same non-empty number of attempts. The unit is the scene, never an
individual attempt, and repeating the same scene id is not a larger sample.

Create the state file from the parameters and a JSON list of unique scene ids:

```bash
aegon-robots-gate sequential init \
  --config sequential.toml --scenes scenes.json --state state.json
```

The command shuffles the scenes with the saved seed, alternates which version
runs first (baseline on even positions, candidate on odd positions), and
records every `(scene, first)` pair in the state. Run the scene named next,
then record both versions:

```json
{
  "success": {"baseline": [1, 1, 0, 1, 0], "candidate": [1, 1, 1, 0, 0]},
  "latency": {"baseline": 0.42, "candidate": 0.31},
  "safe": {"baseline": 1.0, "candidate": 1.0}
}
```

```bash
aegon-robots-gate sequential record state.json SCENE results.json
```

`record` refuses a scene that is not next in the saved order, requires every
configured metric and no others, validates all metrics before changing any
wallet, updates the state and writes it atomically. The JSON state keeps the
parameters, seed, order, wallet sums, log wallets, recent windows, every scene
difference and the decision. Put the file somewhere durable and commit or
archive it with the report. Reloading it later and feeding the remaining
scenes gives exactly the same decision as an uninterrupted run.

After a decision, nothing changes. Recording another scene returns the same
decision and leaves the state untouched. If a scene is a new safety failure,
the experiment stops as `REGRESSED` immediately.

For each rubric, the oriented scene difference is candidate mean minus
baseline mean, inverted when `higher_is_better = false`. The value stays in
`[-1, 1]`. The update formula and state machine live in
[`SequentialTest`](../../src/aegon_robots/sequential.py).

## Report

```bash
aegon-robots-gate sequential report state.json
aegon-robots-gate sequential report state.json --json
aegon-robots-gate sequential report state.json --out sequential-report.md
```

The report includes the state, number of scenes run, margin, alpha, budget,
seed, `c`, both wallets as multiples of the initial capital, each metric's
state and remaining estimate, the scenes with a drop, the caveats, and the scope
sentence that the decision applies only to the scene set used. Markdown is the
default and `--json` prints the same content for CI. `--out` also writes the
Markdown file; the exit code matches the current state.

Two caveats belong next to any report:

- Stopping early makes a naive mean difference look stronger than it is. Use
  the wallets and the decision, not a naive effect estimate, or show a
  confidence sequence next to the naive mean.
- The remaining-scenes estimate averages recent log-wallet growth over the last
  ten scenes and reports "about N scenes". It is a heuristic without a
  guarantee and returns nothing before a scene or when neither wallet is
  growing. When it is present, the report adds a warning saying so.

## Synthetic validation

Repeat the synthetic check from the guide with the default numbers, or with
your own rates and budget:

```bash
aegon-robots-gate sequential simulate
aegon-robots-gate sequential simulate --base-rate 0.70 --trials 5 \
  --margin 0.10 --alpha 0.05 --budget 120 --reps 1500 --seed 7
aegon-robots-gate sequential simulate --drops 0,0.05,0.10,0.15,0.25 --json
```

The simulation draws a difficulty for each scene, five Bernoulli attempts per
version and scene, and passes candidate minus baseline into a fresh wallet
until it decides or exhausts the budget. The default table covers real drops
from `0.00` to `0.25`, plus a hard case with differences only `-1`, `0` and
`+1` whose mean is exactly `-margin`. The output is deterministic for a given
seed and states that it is synthetic validation, not real-hardware evidence.

The guide's table shows the expected pattern. Equal versions pass about 88% of
the time (median 72 scenes); a drop of `0.25` is blocked about 99% of the time
(median 55 scenes); a drop at the `0.10` margin is almost never decided in 120
scenes, because no method can resolve a difference sitting on the margin
without more scenes or a wider margin. With exactly zero differences, the
wallet needs 58 scenes. Peeking every five scenes with an ordinary interval at
the margin wrongly approves a worse version about 12% of the time, compared
with roughly 4% for a fixed 60-scene interval.

## Multiple metrics and safety rules

Every non-safety metric has its own pair of wallets and its own margin. A
release needs every metric to reach `NOT_WORSE`. Any metric that reaches
`REGRESSED` blocks the release. With `k` wallet metrics, the plugin sets
`alpha_down = alpha / k` for each test, so the chance of a false regression
alarm does not grow with the number of metrics. Each metric keeps `alpha` for
`NOT_WORSE`, as in the guide.

A safety metric uses a different rule. It has no wallets. On any scene where
its oriented difference is below zero, meaning the candidate scored below the
baseline, the experiment blocks as `REGRESSED` immediately. If no new failure
appears, it can be called safe only after `ceil(3 / r)` scenes, where `r` is
the tolerable failure rate. The overall release still waits for both the
safety rule and every wallet metric.

## Real-hardware A/A test (manual)

The guide's implementation step 8 is not something software can perform in
this repository. Synthetic validation is not a substitute. Before using a
sequential test for release decisions on a rig, run the same policy as both
baseline and candidate on the real equipment with the planned config and scene
list:

1. Fix `sequential.toml`, the scene list and the handling protocol before
   looking at any results.
2. Initialize the state, then run the same deployed policy for both sides in
   the saved order and with the saved first-version alternation. A second
   person can run the recording step while staying blind to the labels.
3. Record every scene. The result must not be `REGRESSED`. If it is, inspect
   the rig, drift, scene selection and result entry before trusting the test.
4. Only after the A/A run and a review of the cost at `n_max` should the test
   be used to release or block a policy change. If the rig cannot pass A/A,
   it cannot gate anything.

## Limits and pitfalls

- Fix the margin, budget, seed and rules before seeing data. Changing them
  afterwards invalidates the guarantee.
- Shuffle the scene order and save the seed. Alternating versions first
  reduces wear, lighting and temperature drift, but does not remove it.
- The scene is the unit. Do not treat attempts as independent scenes or repeat
  the same scene as if it were new data. Any excluded scene must be excluded
  by a rule written before the run.
- Scores must be normalized to `[0, 1]` and differences stay in `[-1, 1]`.
  Invert the sign for metrics where lower is better.
- The decision applies only to the kind of scene and failure mode measured.
  A strong drop on one scene type can hide behind gains on another because
  only the mean difference is tested.
- Scenes are assumed to be drawn from a larger exchangeable set and to be
  independent. A small fixed scene list has only an approximate guarantee,
  and time drift or operator effects break independence. The exact
  sampling-without-replacement version is future work.
- The method has been validated with synthetic data, not with real robot
  results. The A/A test above is a required manual check.
- The remaining-scenes estimate is a heuristic, and a naive effect estimate
  after early stopping is biased.

## Tests and definition of done

Core tests cover the reference stop rules, invalid inputs, orientation,
seeded order, state round trips and remaining-scene estimates. Gate tests
cover rejected parameter files, seeded and alternating order, equal-attempt
validation, multi-metric alpha splitting, safety blocking and release timing,
state continuation, report branches, deterministic simulation and every CLI
exit code.

The product test is the guide's order: run the synthetic simulation with your
numbers, pass the real-hardware A/A check, and only then use the test for
release decisions.
