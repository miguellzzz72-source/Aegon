# Quickstart

## Install

In a fresh directory (or your existing project), create a virtual environment
and install Aegon Robots with Rerun visualization:

```bash
uv venv && uv pip install "aegon-robots[rerun]"
```

For the NumPy-only core:

```bash
uv venv && uv pip install aegon-robots
```

Any virtual environment workflow works. Activate it once (`source
.venv/bin/activate`; `.venv\Scripts\activate` on Windows) and call
`aegon-robots` directly.

:::note
Invoke the CLI as plain `aegon-robots`, not `uv run aegon-robots`. Inside a
uv project, `uv run` re-syncs to the lockfile and can uninstall what `uv pip
install` just added.
:::

## Run your first evaluation

The dependency-free `CubePick` mock world lets you exercise the whole stack with
no hardware or simulator:

```python
from aegon_robots import eval
from aegon_robots.mock import CubePickEmbodiment, ScriptedPolicy
from aegon_robots.scene import Scene
from aegon_robots.scorer import success_at_end
from aegon_robots.task import Task

task = Task(
    name="cubepick-reach",
    scenes=[Scene(id=f"layout-{i}", instruction="reach the cube", init_seed=i) for i in range(5)],
    scorer=success_at_end(),
    max_steps=80,
)

(log,) = eval(task, ScriptedPolicy(), CubePickEmbodiment())
print(log.status)                    # "success"
print(log.results.metrics)           # {"success_at_end": 1.0}
```

`eval()` returns a list of [`EvalLog`](/api/#aegon_robots.log.EvalLog) (one per task, mirroring
Inspect AI). Each log is immutable, schema-versioned, and written to `log_dir`.

## Use registry names

`task`, `policy`, and `embodiment` may also be registry names, the same
mechanism the CLI uses:

```python
from aegon_robots import eval

(log,) = eval("cubepick-reach", "scripted", "cubepick")
```

## From the command line

On a real rig, configure defaults once with the interactive wizard
(`aegon-robots setup`, covered in [the CLI guide](cli.md)). The explicit
form below needs no configuration:

```bash
aegon-robots list                                          # all registered components
aegon-robots list policies                                 # just policies
aegon-robots run --task cubepick-reach --policy scripted --embodiment cubepick
aegon-robots run --task cubepick-reach --policy scripted --embodiment cubepick -P chunk_size=6
aegon-robots inspect logs/cubepick-reach_*.json            # print a saved log
```

## Next steps

- [Concepts](concepts.md): the core abstractions.
- [Writing a benchmark](writing-a-benchmark.md): define your own `Task`.
- [Policies and embodiments](policies-and-embodiments.md): plug in a real VLA or robot/sim.
