# 0090: Regression gate, paired comparison, and the episode budget

Implements Steps 0 to 5 of the regression gate work order. It builds on the
schema-3 log from plan 0088 (`SceneResult.reduced`, `record_ids`, `record_dirs`,
`EvalSpec.reducer` and `EvalSpec.benchmark`) and on the annotation layer from
plan 0080.

## Problem

A policy change produced a number, and nothing turned that number into a
decision. Two saved logs could not be compared at all, and the question that
matters after a change, "did it get worse by more than we accept", had no
answer that a pull request could block on.

A p-value is not that answer. A small experiment almost never finds a
significant difference, so a significance gate passes everything and catches
nothing.

## Scope

### Core: `aegon_robots/evidence.py`

- `scores_by_scene(log, rubric)` reads `SceneResult.reduced` exactly as the run
  recorded it. A missing key and an explicit `None` both read as unscored.
- `paired_diffs(baseline, candidate)` orients `candidate - baseline` scene by
  scene, reports dropped, unscored and one-sided scenes, and computes coverage
  over every scene either run mentions.
- `bootstrap_interval` is seeded, so a log pair always yields the same interval.
- `sign_test` is the exact two-sided sign test: no distributional assumption, no
  resampling, and `1.0` for all-zero differences.
- `scenes_to_reach(alpha)` is the floor: the fewest scenes an exact paired test
  can reach alpha with, six at alpha 0.05.
- `scenes_needed(sigma, margin)` is the normal approximation at 95% confidence
  and 80% power, clamped to that floor.
- `compare_logs` assembles a `Comparison` with the interval, the p-value and the
  provenance of both runs. It returns no verdict.
- `aegon-robots compare BASELINE CANDIDATE [--json]`.

Two findings from the earlier comparison work are fixed here by construction:

**Fix A.** A scene whose reduction failed stays unscored. The earlier design
fell back to the mean of the raw trials, which let a comparison declare a winner
for a metric neither run computed. `test_a_failed_reduction_never_becomes_a_score`
runs a `pass_at_20` task whose first trial abstains, saves the log, reads it
back and asserts there is nothing to compare.

**Fix B.** `scenes_needed` never returns less than `scenes_to_reach(alpha)`.
The earlier planner could ask for two scenes at alpha 0.05, an experiment that
cannot reach significance however large the drop.

### Plugin: `plugins/aegon-robots-gate`

`decide.py` owns the rule and nothing else: the interval against the margin,
the safety rule (`zero_tolerance`), the coverage and scene-count floors, the
worst-first ordering, and the exit codes. `config.py` reads `gate.toml` with
`tomllib` and rejects every unknown key. `adapter.py` reads a log, applies its
annotations through `rescore` so a human correction counts on both sides, and
resolves a folder that holds exactly one log. `comparability.py` runs one
function per row of the comparability table. `report.py` prints the verdict,
each rubric's interval, the comparability findings, the dropped scenes with
their evidence, and both runs' versions. `history.py` rebuilds a benchmark's
metric history from the logs. `plan.py` measures sigma from an A/A pilot, sizes
the budget, and judges whether the rig is trusted.

### CI

`ci/gate.toml`, `ci/baseline.json` (30 CubePick scenes, fixed seeds),
`ci/run_eval.sh`, and `.github/workflows/policy-regression-gate.yml`, whose
`self-test` job requires the gate to reject a policy that fails every scene.

### Step 6: failures become tests

`regressions.py` keeps a versioned suite of confirmed failures. `cases` drafts
it from a run's failing scenes with the instruction and record ids; a person
fills in the recipe (`objects`, `placement`, `setup_photo`) and `confirmed_by`.
`compare_suite` reports `FIXED`, `IMPROVED`, `STILL_FAILING`, `NOT_RUN` or
`UNCONFIRMED` per case, and `check --regressions` prints it as its own block.
The suite never contributes to the gate's verdict, because scenes picked for
having failed flatter every later version.

### Step 7: failure grouping

`groups.py` buckets every failed trial by rubric, termination reason and the
guards that rewrote its action, then matches two runs' buckets and orders them
by growth. No classifier is involved. It ships both as
`aegon-robots-gate groups` and as the `failures` analyzer, so
`aegon-robots analyze failures A.json B.json` composes with the rest of the
analysis surface.

The failure threshold is explicit (`--below`, default `1.0`) rather than the
run's observed best. The observed best calls a run that failed every scene a run
with no failures, which is exactly the case a gate exists for.

## Decisions

- **Plugin, not core.** The margin rule is a product decision, so it ships as a
  plugin. Only the statistics live in the core, where a future consumer can
  reuse them.
- **No verdict from `compare`.** Keeping the margin out of the core means the
  framework never asserts what a team should accept.
- **Exact z-sum, not the 2.8 shorthand.** `scenes_needed` uses
  `NormalDist().inv_cdf` rather than the rounded 2.802 constant, so a sigma of
  0.5 at margin 0.10 asks for 197 scenes where the work order's table says 196.
  The table's numbers come from the shorthand; the function's are exact.
- **A deterministic pilot measures sigma 0.0.** `scenes_needed` accepts it and
  returns the floor, because zero noise is a real measurement and any drop is
  then visible without averaging.
- **Guards and the action manager are not comparable.** The log schema does not
  record them, so every report says so instead of implying a check that cannot
  happen.
- **Overrides are scoped and written.** Only the embodiment and the recorded
  spaces can be overridden, and only with a reason that the report prints.

## Out of scope

Phases A to E of the work order (experiment tracking, extended failure
intelligence, observability, the engineering workspace, production reliability).
Each has a start condition the work order defines, and none of them is true yet.

Failure grouping (Step 7) ships in the gate plugin rather than in a separate
`failures` package as the work order's module table suggested. It reuses the
gate's log adapter, its config and its report, and splitting it out would have
duplicated all three for one command.

## Follow-ups that need repository settings

- Make `policy-regression-gate` a required status check in branch protection.
  It is a separate workflow from `ci.yml`, so it cannot join `ci-ok`, and until
  it is required it reports without blocking a merge.
- Add a `publish-gate` job to `release.yml` and a `pypi-gate` trusted-publisher
  environment before the plugin is expected on PyPI. It is deliberately absent
  here: a release job naming an environment that does not exist fails the
  release. The plugin is installed from the workspace in the meantime
  (`pip install -e ./plugins/aegon-robots-gate`), which is what the gate
  workflow does.
- `ci/baseline.json` was produced on Windows with a dirty tree, so its
  `git_commit` reads `...-dirty`. Regenerate it on the merge commit through its
  own reviewed pull request, which is the rule the baseline lives under anyway.

