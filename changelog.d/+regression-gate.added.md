**Core:** `aegon-robots compare BASELINE CANDIDATE` pairs two saved logs
scene by scene and reports, per rubric, the mean difference, its bootstrap
interval and the exact sign test's p-value, as text or with `--json`. It
returns no verdict. A scene whose reduction is missing or `None` stays
unscored rather than being reconstructed from its raw trials, and
`scenes_needed` never plans below the floor an exact paired test can reach
([plan 0090](plans/0090-regression-gate.md)).

**New plugin:** `aegon-robots-gate` turns a comparison into one of four
verdicts (`NOT_WORSE`, `REGRESSED`, `NOT_COMPARABLE`, `INCONCLUSIVE`) by
comparing the interval against a margin fixed in `gate.toml`, with exit codes
`0`/`1`/`2`/`3`. It checks the two runs are comparable first, reports each
dropped scene with its record ids and folders, rebuilds a benchmark's metric
history from the logs, and sizes an experiment from an A/A pilot. A
`policy-regression-gate` workflow runs it on every pull request in simulation,
and its `self-test` job requires the gate to reject a policy that fails every
scene ([plan 0090](plans/0090-regression-gate.md)).

**New plugin, failure analysis:** `aegon-robots-gate groups` buckets every
failed trial by rubric, termination reason and the guards that rewrote its
action, then shows which kinds of failure grew between two runs. The same
grouping is registered as the `failures` analyzer, so
`aegon-robots analyze failures A.json B.json` composes with the other analyzers.
`aegon-robots-gate cases` drafts a versioned regression suite from a run's
failing scenes, `regressions` checks it against a candidate, and
`check --regressions` reports it separately from the benchmark
([plan 0090](plans/0090-regression-gate.md)).

