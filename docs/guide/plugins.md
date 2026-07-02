# Plugins & the registry

Aegon Robots components register by name and resolve from strings — the mechanism the
CLI and `eval("...", "...", "...")` use. In-tree builtins register via decorators;
out-of-tree packages publish **entry points**, so an installed plugin appears in
`aegon-robots list` without being imported first.

## Decorators

```python
from aegon_robots.registry import embodiment, policy, scorer, task

@policy("my-vla")
class MyVLA: ...

@embodiment("my-arm")
class MyArm: ...

@scorer("smooth")
def smooth(): ...

@task("my-bench")
def my_bench(): ...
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
`aegon_robots.scorers`, `aegon_robots.sinks`. After `pip install aegon-robots-maniskill`, it
shows up in `aegon-robots list` and resolves by name in `eval()` and the CLI.

This is how the ecosystem stays decoupled: this repository is the **framework**;
specific simulators, VLA weights, and benchmarks live in their own packages.
