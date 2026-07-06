# Command-line interface

The `aegon_robots` CLI wraps the registry and [`eval`][aegon_robots.eval.eval].

## `aegon-robots list`

Show registered components (builtins + installed plugins):

```bash
aegon-robots list                 # all kinds
aegon-robots list policies        # just one kind
aegon-robots list embodiments
```

## `aegon-robots run`

Resolve a task/policy/embodiment from the registry and run an eval. Pass
constructor arguments with `-T` (task), `-P` (policy), and `-E` (embodiment) as
`key=value` (parsed as bool/int/float/None/str):

```bash
aegon-robots run --task cubepick-reach --policy scripted --embodiment cubepick
aegon-robots run --task cubepick-reach -T num_scenes=10 --policy scripted -P chunk_size=8 \
             --embodiment cubepick --log-dir logs --seed 0
```

`--epochs N` overrides the task's epoch count, `--fail-on-error X` halts on
`PolicyError`s (`1` = first error, `0<X<1` = proportion, `X>1` = count), and
`--store-frames` streams camera frames to `<log-dir>/frames`. When the run
finishes, the path of the written log is printed.

The exit code is `0` on a successful eval, `1` otherwise.

## `aegon-robots inspect`

Print a summary of a saved [`EvalLog`][aegon_robots.log.EvalLog]:

```bash
aegon-robots inspect logs/cubepick-reach_xxxx.json
```

```text
task:        cubepick-reach
policy:      scripted
embodiment:  cubepick
status:      success
scenes:      5   trials: 5
metrics:
  success_at_end: 1
scenes:
  [success] scene-0: success_at_end=1
  ...
```

## `aegon-robots --version`

```bash
aegon-robots --version
```
