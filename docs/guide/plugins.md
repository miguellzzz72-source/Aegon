# Plugins & the registry

Aegon Robots components register by name and resolve from strings: the mechanism the
CLI and `eval("...", "...", "...")` use. In-tree builtins register via decorators;
out-of-tree packages publish entry points, so an installed plugin appears in
`aegon-robots list` without being imported first.

## Decorators

```python
from aegon_robots.registry import embodiment, operator_input, policy, scorer, task

@policy("my-vla")
class MyVLA: ...

@embodiment("my-arm")
class MyArm: ...

@scorer("smooth")
def smooth(): ...

@task("my-bench")
def my_bench(): ...

@operator_input("push-to-talk")
def push_to_talk(): ...
```

## Resolving

```python
from aegon_robots.registry import registered, resolve

registered("policy")          # {"scripted": ..., "random": ..., "my-vla": ...}
policy = resolve("policy", "my-vla", checkpoint="...")   # constructor kwargs forwarded
```

## Shipping an out-of-tree plugin

Publish entry points from your package's `pyproject.toml`:

```toml
[project.entry-points."aegon_robots.embodiments"]
maniskill = "aegon_robots_maniskill:ManiSkillEmbodiment"

[project.entry-points."aegon_robots.policies"]
openvla = "aegon_robots_openvla:OpenVLAPolicy"
```

Groups: `aegon_robots.tasks`, `aegon_robots.policies`, `aegon_robots.embodiments`,
`aegon_robots.scorers`, `aegon_robots.sinks`, and `aegon_robots.operator_inputs`. After
`pip install aegon-robots-maniskill`, it shows up in `aegon-robots list` and resolves by name
in `eval()` and the CLI.

This is how the ecosystem stays decoupled: this repository is the framework;
specific simulators, VLA weights, and benchmarks live in their own packages.

### Turning off plugin autoloading

Discovery imports every installed entry point the first time components are
listed or resolved. To stop that, set `AEGON_ROBOTS_DISABLE_PLUGIN_AUTOLOAD`
to any non-empty value:

```bash
AEGON_ROBOTS_DISABLE_PLUGIN_AUTOLOAD=1 aegon-robots list
```

Only in-tree builtins and components registered by hand (with the decorators
above) then resolve. Any non-empty value counts, so `=0` also disables
autoloading, as with pytest's `PYTEST_DISABLE_PLUGIN_AUTOLOAD`. The variable is
read on each lookup, so clearing it later in the same process re-enables
discovery. Use it for locked-down or reproducibility-sensitive runs; it is not
a security boundary, since an installed package can still run code when
something imports it.

### Reading user defaults

Plugin CLIs can read the configuration written by `aegon-robots setup`
through `aegon_robots.defaults`. Constructor args belong to the component
named by their owner field — apply `embodiment_args` only when the owner is
the embodiment *your* plugin drives, or args recorded for another rig will
configure yours:

```python
import os

from aegon_robots.defaults import load_defaults

defaults = load_defaults(os.environ)
if defaults.embodiment_args_owner == "my_embodiment":
    args = defaults.embodiment_args
```

A plugin that ships several embodiments (or expects subclasses registered by
other packages) can resolve the owner with
`aegon_robots.registry.registered("embodiment")` and check the factory's
class instead of comparing names.

## First-party plugins

Eight plugins ship from the Aegon Robots repository as separate packages, covering policies,
embodiments, and attended operator input:

- [`aegon-robots-ros`](https://github.com/miguellzzz72-source/Aegon/tree/main/plugins/aegon-robots-ros):
  run evals on ROS 1 or ROS 2 arms through rosbridge, with no ROS installation
  on the eval machine (`--embodiment ros`).
- [`aegon-robots-rdk`](https://github.com/miguellzzz72-source/Aegon/tree/main/plugins/aegon-robots-rdk):
  drive a machine running `aegon-server` through gRPC reflection, with no
  generated Python stubs (`--embodiment rdk`).
- [`aegon-robots-isaacsim`](https://github.com/miguellzzz72-source/Aegon/tree/main/plugins/aegon-robots-isaacsim):
  run evals against an [Isaac Lab](https://isaac-sim.github.io/IsaacLab/)
  simulation (`--embodiment isaacsim`).
- [`aegon-robots-xpolicylab`](https://github.com/miguellzzz72-source/Aegon/tree/main/plugins/aegon-robots-xpolicylab):
  drive any [XPolicyLab](https://github.com/XPolicyLab/XPolicyLab)-served policy.
  One adapter puts its zoo of 40+ VLAs (π0/π0.5, GR00T, OpenVLA-OFT, RDT-1B,
  SmolVLA, ACT, …) behind `--policy xpolicylab -P url=ws://gpu-box:19000`.
- [`aegon-robots-agent`](https://github.com/miguellzzz72-source/Aegon/tree/main/plugins/aegon-robots-agent):
  let a frontier LLM (Claude, GPT, or anything behind an OpenAI-compatible API)
  drive any embodiment through tool calls as a first-class policy. The same
  `--policy agent` runs ad-hoc instructions and scores on registered tasks next
  to fine-tuned VLAs.
- [`aegon-robots-capx`](https://github.com/miguellzzz72-source/Aegon/tree/main/plugins/aegon-robots-capx):
  evaluate CaP-X-style code-as-policy agents against a joint-space embodiment.
  Model-generated Python calls separately served SAM3, Contact-GraspNet, and
  Pyroki helpers, then queues guard-checked joint targets behind `--policy
  capx`.
- [`aegon-robots-voice`](https://github.com/miguellzzz72-source/Aegon/tree/main/plugins/aegon-robots-voice):
  transcribe local microphone speech into feedback during an attended run with
  `--voice`, or narrate streamed policy notes through local Kokoro speech with
  `run --speak`. Silence filtering protects the input path. Speech synthesis and
  playback always run on a worker, while blocking speech may wait boundedly on
  that work from the control thread.

### `aegon-robots-isaacsim`: the body

Wraps an [Isaac Lab](https://isaac-sim.github.io/IsaacLab/) simulation as an
embodiment. Installing it makes `isaacsim` resolvable; only `reset()`/`step()`
need a working Isaac install (listing and compatibility checks run anywhere):

```bash
pip install aegon-robots-isaacsim
aegon-robots run --task my-task --policy my-vla --embodiment isaacsim \
    -E task_id=Isaac-Lift-Cube-Franka-v0
```

### `aegon-robots-xpolicylab`: the brain

Drives any [XPolicyLab](https://github.com/XPolicyLab/XPolicyLab)-served
policy. XPolicyLab wraps 40+ VLA / imitation-learning policies (π0/π0.5,
GR00T, OpenVLA-OFT, RDT-1B, SmolVLA, ACT, …) behind one websocket
policy-server contract; this adapter speaks that protocol directly, so the
whole zoo becomes evaluable without installing any model dependencies locally:

```bash
pip install aegon-robots-xpolicylab

# terminal 1 — serve a policy from an XPolicyLab checkout (its own env/machine)
cd XPolicyLab/policy/Pi_0 && bash setup_eval_policy_server.sh ... 19000 0.0.0.0

# terminal 2 — evaluate it
aegon-robots run --task my-task --policy xpolicylab --embodiment isaacsim \
    -P url=ws://gpu-box:19000 -P cameras=cam_head:base_rgb
```

See each plugin's linked README for its full configuration reference.
