# Logging & Rerun

## The eval log

Every run produces an immutable [`EvalLog`][aegon_robots.log.EvalLog] — the canonical,
reproducible record. It mirrors Inspect AI: `version`, `status`, an `eval` spec
(task/policy/embodiment, created time, git revision, package versions), `results`
(aggregate metrics), `stats` (timing, inference latency), per-scene `samples`, and
a structured `error`.

```python
from aegon_robots import eval, read_eval_log

(log,) = eval("cubepick-reach", "scripted", "cubepick", log_dir="logs")
again = read_eval_log("logs/cubepick-reach_xxxx.json")   # always re-readable
```

Logs are written **atomically** (temp file + rename), schema-versioned, and carry
a read-back guarantee: a newer Aegon Robots always reads an older log.

## Sinks

A [`LogSink`][aegon_robots.logging.LogSink] observes the run lifecycle
(`on_eval_start` → per trial `on_trial_start`/`log_step`/`on_trial_end` →
`on_eval_end`). Builtins:

- [`JsonLogSink`][aegon_robots.logging.JsonLogSink] — the default; the canonical JSON record.
- [`RerunSink`][aegon_robots.logging.RerunSink] — optional, lazily imported.

Passing `sinks=` **replaces** the default `JsonLogSink`, it does not add to it —
so include one in the list if you still want the JSON log:

```python
from aegon_robots.logging import JsonLogSink, RerunSink

eval(task, policy, embodiment, sinks=[JsonLogSink("logs"), RerunSink("run.rrd")])
```

## Rerun visualization

`RerunSink` streams camera images, proprioception, action vectors, reward, and
termination markers to a [Rerun](https://github.com/rerun-io/rerun) recording. It
imports `rerun-sdk` lazily — if it isn't installed, the sink warns once and
no-ops, so core never depends on it. Install with `pip install "aegon-robots[rerun]"`.

## Frame side-cars

Camera frames are large. With `store_frames=True`, the rollout streams frames to
a per-run subdirectory of `<log_dir>/frames` through a
[`FrameStore`][aegon_robots.frames.FrameStore] and the `TrialRecord` keeps lightweight
[`FrameRef`][aegon_robots.frames.FrameRef] handles — so long, multi-camera episodes stay
memory-safe and remain scorable from disk. Trial ids repeat across runs, so
each eval gets its own directory; read the exact path from the log's
`stats.frames_dir` rather than globbing `<log_dir>/frames` directly.

```python
eval(task, policy, embodiment, log_dir="logs", store_frames=True)
```
