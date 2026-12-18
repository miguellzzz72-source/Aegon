# Regression gate

After a policy changes, one question matters: did it get worse, where, and can
we trust that answer? This page covers the comparison in the core, the gate
plugin that turns it into a verdict, and the CI wiring that makes the verdict
block a merge.

Everything here reads logs. Nothing rewrites them.

## End-to-end demo

```bash
uv run aegon-robots-gate demo
```

The demo writes `gate.toml` and real schema-v3 logs into `gate-demo/`, then
runs `check` against four pairs. It prints one line per verdict and returns `0`
only when all four match:

| Scenario | Verdict | Exit code |
| --- | --- | --- |
| same policy | `NOT_WORSE` | 0 |
| regressed policy | `REGRESSED` | 1 |
| different task | `NOT_COMPARABLE` | 2 |
| too few scenes | `INCONCLUSIVE` | 3 |

Use `--out DIR` to choose where the artifacts go and `--json` for a
machine-readable summary.

## Start a repository

```bash
uv run aegon-robots-gate init --dir .
```

This writes `gate.toml` and `.github/workflows/gate.yml`. The workflow runs
`check`, writes the report to the job summary, and exits with the gate's own
code. `--rubric` is repeatable; `--margin`, `--min-scenes`, `--ci none`, and
`--force` cover the common setup cases.

## Why a margin, not a p-value

"No significant difference" does not mean "no regression". A small experiment
almost never finds a significant difference, so a p-value gate passes
everything and catches nothing. A gate instead compares the size of the change
against a margin the team fixed before the candidate ran: the largest drop they
are willing to accept.

Let `delta` be candidate minus baseline, paired by scene, oriented so that
positive is better, with a confidence interval `[lo, hi]` and a margin `m`.

| Verdict | Rule | Exit code |
| --- | --- | --- |
| `NOT_WORSE` | `lo >= -m` | 0 |
| `REGRESSED` | `hi < -m`, or a safety rubric lost a scene | 1 |
| `NOT_COMPARABLE` | different task, benchmark, scenes, rubrics, reducer or embodiment | 2 |
| `INCONCLUSIVE` | anything else, too few scenes, or low coverage | 3 |

The overall verdict is the worst one any rubric earned, checked in the order
`NOT_COMPARABLE`, `REGRESSED`, `INCONCLUSIVE`, `NOT_WORSE`.

## Comparing two logs

[`compare_logs`](../../src/aegon_robots/evidence.py) pairs two runs scene by
scene and returns a [`Comparison`](../../src/aegon_robots/evidence.py): the
mean difference, its bootstrap interval, the exact sign test's p-value, and the
provenance of both runs. [`scores_by_scene`](../../src/aegon_robots/evidence.py)
is the adapter underneath it, and it reads `SceneResult.reduced` exactly as the
run recorded it.

```bash
aegon-robots compare logs/baseline.json logs/candidate.json
```

A scene whose reduction is missing or `None` stays **unavailable**: the run
could not reduce it, so the comparison says so and coverage drops. It is never
replaced by the mean of the raw trials. Substituting one is how a gate declares
a winner for a metric neither run computed, which is the failure mode a
`pass_at_20` reducer over nineteen votes produces.

## The gate

The gate is a plugin, `plugins/aegon-robots-gate`, with its own command. It adds
the margin rule, the report and the exit codes; the statistics stay in the core.

```bash
aegon-robots-gate check logs/baseline.json logs/candidate.json --config gate.toml
```

### Configuration

```toml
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
```

Every key is validated and an unrecognised one is an error, because a typo in
`margin` would otherwise fall back to a default and gate at a number nobody
chose. `n_resamples` is also accepted under `[gate]`.

A rubric with `zero_tolerance = true` is judged by the safety rule: any scene
that scores below the baseline is `REGRESSED`, with no margin and no interval to
argue with. It also needs every scene scored, because the one unscored scene
could be the failure.

`higher_is_better = false` orients the difference for a metric where smaller is
better, such as episode length.

### Comparability

An interval is only as good as the pairing it came from. Before deciding, the
gate compares what the two logs recorded:

| Field | If it differs |
| --- | --- |
| task, benchmark name and version, scene ids, rubrics and their kinds, reducer | `NOT_COMPARABLE` |
| embodiment, recorded action or observation space | `NOT_COMPARABLE`, overridable with a written reason |
| time budget (`max_steps`, `max_seconds`), grader and its config | warning |
| package versions, git revision | listed in the report |
| policy config and checkpoint | expected to differ, listed in the report |

An override is a decision on the record, not a silenced warning:

```toml
[overrides]
embodiment = "re-rigged the same cell on 2026-12-01, same cameras and object set"
```

Guards and the action manager are not recorded in the eval log, so the gate
cannot compare them and says so in every report. Review the diff for those.

### The report

`check` prints Markdown in the order a decision is read: the verdict, one row
per rubric with its interval and coverage, the comparability findings, the
dropped scenes with their record ids and folders, and the exact versions of
both runs. A dropped scene with fewer trials than the run's median is labelled a
suspect, not a proven regression.

`--json` prints the same content for a script, and `--report PATH` also writes
the Markdown, which is how the CI job fills its step summary.

## How many episodes

This is the practical limit of the whole idea. A gate that cannot reach its
alpha reports `INCONCLUSIVE` forever, so size the experiment before the
candidate runs.

Run the same policy twice on the same scenes, then:

```bash
aegon-robots-gate plan pilot-a.json pilot-b.json --margin 0.10
```

That measures the noise (`sigma`, the standard deviation of the paired
differences), computes the scenes a verdict needs, and reports whether the A/A
test found a drop where there cannot be one. A rig that fails its A/A test
cannot gate anything.

[`scenes_needed`](../../src/aegon_robots/evidence.py) uses the normal
approximation at 95% confidence and 80% power. With `sigma` the spread of the
paired differences:

| sigma | margin 0.10 | margin 0.15 | margin 0.20 |
| --- | --- | --- | --- |
| 0.3 | 71 scenes | 32 | 18 |
| 0.4 | 126 | 56 | 32 |
| 0.5 | 197 | 88 | 50 |

Thirty scenes with five trials is 150 episodes per policy. On real robots the
gate is therefore realistic for large regressions; small margins are mostly for
simulation.

[`scenes_to_reach`](../../src/aegon_robots/evidence.py) is the floor: the
fewest scenes an exact paired test can reach alpha with at all. At alpha 0.05
that is six, and planning below it plans an experiment that cannot pass however
large the drop. [`scenes_needed`](../../src/aegon_robots/evidence.py) never
returns less than the floor.

### Real-robot protocol

1. Fix margins and scene count before running.
2. Use the same scenes for baseline and candidate.
3. Alternate the two policies scene by scene, and randomize which goes first, so
   lighting, temperature and wear affect both.
4. Keep the operator blind to which policy is running, where possible.
5. Run an A/A test (the same policy twice) on each rig before trusting it.
6. Do not stop early. The gate's interval is not valid when checked repeatedly.

When scenes are expensive enough that you want to look after every scene,
use the [sequential non-inferiority test](sequential-test.md) instead. Its
wallets stay valid under repeated looks, but it needs its own fixed parameters,
persisted state and real-hardware A/A check.

A session checklist records what software cannot see. Save it beside the log and
pass it to the gate with `--rig`:

```toml
rig = "yam-a"
date = "2026-12-13"
operator = "joao"
cameras_unmoved = true
lighting = "overhead only"
objects = "cube set A"
calibration = "2026-12-01"
```

## History

```bash
aegon-robots-gate history logs/ --benchmark reach-suite --out out/history.jsonl
```

Rebuilt from the logs on every call, so CI needs no write access to the
repository and a deleted index cannot disagree with the runs it indexed. Points
are compared only within one benchmark version, and the first run of a version
is that version's baseline. Only logs whose `EvalSpec.benchmark` names the
requested benchmark appear, so run the benchmark (`--benchmark NAME`) rather
than a bare task when you want a history.

## Which failures grew

A verdict says a run got worse. Grouping says how, with no model involved:
every failed trial falls into one bucket, named by the rubric it missed, the
reason it ended, and the guard that rewrote its action.

```bash
aegon-robots-gate groups logs/baseline.json logs/candidate.json
aegon-robots groups failures logs/baseline.json logs/candidate.json
```

The table is ordered by growth, and a group that vanished still appears: a fix
has to be as visible as a regression, or nobody can see it worked.

A trial counts as failed when it scored below `--below`, which defaults to
`1.0`. The threshold is explicit because the log does not record what a rubric's
best possible score is: for a 0/1 success rubric it is 1.0, but for an
episode-length rubric it is a number only the team knows. Taking each run's own
best instead would call a run that failed every scene a run with no failures.

An abstention is never a failure: the run has no verdict for that trial, and
counting it as one would invent a failure the scorer never claimed.

## Regressions

A scene picked because one version failed is biased: a later version will tend
to look better on it by chance. So a regression suite is reported **separately**
from the benchmark, never folded into its verdict. It answers a narrower
question: did the failure we wrote down actually get fixed, and did it stay
fixed.

```bash
# 1. Draft the failing scenes from a run.
aegon-robots-gate cases logs/run.json --rubric success --out regressions.toml

# 2. A person confirms each case and records how to rebuild the scene.
# 3. Check the suite against a candidate.
aegon-robots-gate regressions regressions.toml logs/baseline.json logs/candidate.json
```

A case carries the scene, the rubric, the instruction, the recipe (`objects`,
`placement`, `setup_photo`), the record ids, and who confirmed it is a policy
failure rather than a broken rig or a grader mistake.

Two rules keep the suite honest:

- An unconfirmed case is reported `UNCONFIRMED` and never counts as a fix.
- A case the candidate never ran is `NOT_RUN`, not `FIXED`. A scene that quietly
  left the benchmark looks like a fix and is the opposite.

`FIXED` means the case now reaches the threshold. `IMPROVED` means it moved in
the right direction without passing. Bump `version` whenever a case is added or
changed, so a result is never read against a suite it did not run.

Pass `--regressions` to `check` to print the suite in the gate report, after the
dropped scenes and before the run table.

## In CI

`ci/gate.toml` holds the margins, `ci/baseline.json` the committed baseline, and
`ci/run_eval.sh` wraps the evaluation command. The `policy-regression-gate`
workflow has two jobs:

- `gate` evaluates the candidate in simulation on every pull request and runs
  the gate on it.
- `self-test` evaluates a deliberately worse policy and requires the gate to
  return `REGRESSED`. Without it the first job only proves the plumbing: it
  evaluates the same policy every time and can never regress. If the rule ever
  stops catching a real drop, `self-test` fails on the pull request that broke
  it instead of on the day a team trusts a green gate.

Rules that matter:

- The baseline changes only through a reviewed pull request, never automatically.
- Change a margin in its own pull request, never in the same one as the policy
  change it would judge.
- Pull requests from forks never reach real robots or API secrets. The job uses
  `pull_request`, not `pull_request_target`.
- Logs can hold camera frames and transcripts. Check before uploading them from
  a public repository.
- Real-robot runs are scheduled or manual. CI only analyzes their logs.

The workflow is a separate file from `ci.yml`, so it does not join the `ci-ok`
aggregate check. Make it a required status check in branch protection, or it
will report without blocking a merge.

## Tests and definition of done

Unit tests cover every verdict: empty scene sets, all abstentions, identical
results, lower-is-better scorers and a single new safety failure. A saved-log
round trip with the CubePick mock and a deliberately degraded policy proves the
gate catches a real drop, and an A/A simulation tracks the false alarm rate.

The product test: within 60 days of release, three teams outside the company try
the gate, or it catches one real regression. If neither happens, stop expanding.
