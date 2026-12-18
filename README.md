<div align="center">
  <img src="docs/assets/aegon-mark.png" alt="Aegon" width="120" />
  <h1>Aegon Robots</h1>
  <p><strong>The evaluation infrastructure for Physical AI.</strong></p>
  <p>
    Define a benchmark once. Evaluate any compatible policy against any compatible
    embodiment. Record every execution, explain every failure, and measure whether
    the next version is actually better.
  </p>
  <p>
    <a href="docs/README.md"><strong>Documentation</strong></a> ·
    <a href="docs/guide/quickstart.md">Quickstart</a> ·
    <a href="docs/guide/regression-gate.md">Regression gate</a> ·
    <a href="CONTRIBUTING.md">Contributing</a>
  </p>
  <p>
    <img src="https://img.shields.io/badge/status-stable-brightgreen" alt="Status" />
    <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue" alt="Python" />
    <img src="https://img.shields.io/badge/license-MIT-green" alt="License" />
    <img src="https://img.shields.io/badge/mypy-strict-blue" alt="Strict typing" />
    <img src="https://img.shields.io/badge/coverage-100%25-brightgreen" alt="Coverage" />
  </p>
  <p>
    <a href="https://github.com/miguellzzz72-source/Aegon/actions/workflows/ci.yml">
      <img src="https://github.com/miguellzzz72-source/Aegon/actions/workflows/ci.yml/badge.svg" alt="CI" />
    </a>
  </p>
</div>

---

Intelligent machines are moving out of the browser and into the physical world.
Vision-language-action models, robot policies, and autonomous systems can now
act on real objects. Measuring that behavior is a different problem from
building it: a benchmark has to survive a change of robot, a change of model,
and a change of scene, while keeping the evidence that explains what happened.

Aegon Robots is an open-source evaluation framework built for that problem. If
you know [Inspect AI](https://inspect.aisi.org.uk/), this is the same idea for
robotics: a small set of composable primitives, an immutable record of every
run, and tooling that reads those records instead of rewriting them.

## Aegon Gate: CI/CD for Physical AI

The evaluation harness produces the evidence. **Aegon Gate** turns it into a
merge or deploy decision: did the policy get worse, where, and can we trust
that answer?

- [`check`](plugins/aegon-robots-gate/) compares a candidate log with a
  baseline, applies the margin the team fixed before the run, and exits `0`
  (`NOT_WORSE`), `1` (`REGRESSED`), `2` (`NOT_COMPARABLE`) or `3`
  (`INCONCLUSIVE`).
- [`plan`](plugins/aegon-robots-gate/) sizes the experiment from an A/A pilot
  and refuses to gate on a rig that cannot tell a policy from itself.
- [`cases` and `regressions`](plugins/aegon-robots-gate/) turn real failures
  into a versioned regression suite that runs on every change.
- [`sequential`](plugins/aegon-robots-gate/) stops as soon as the evidence
  settles when scenes are expensive.

Try the end-to-end demo:

```bash
uv run aegon-robots-gate demo
```

It writes real schema-v3 logs, runs the gate against four scenarios, and
proves all four verdicts and CI exit codes end to end. To start a repository
with a validated `gate.toml` and a GitHub Actions workflow, run
`uv run aegon-robots-gate init --dir .`. See the
[regression gate guide](docs/guide/regression-gate.md) for the full workflow.

## Built for the entire evaluation lifecycle

- **Evaluate any compatible policy:** LLMs, vision-language-action models, and custom controllers behind one policy
  interface. A policy change does not require a benchmark change.

- **Across different embodiments:** The task describes what to do; the embodiment decides how actions reach the
  world. Move between arms, humanoids, and simulators without rewriting scenes.

- **Reproducible evaluations:** Scenes, epochs, seeds, scores, and configuration go into one versioned log. A
  number published today can be re-derived months later.

- **Understand every execution:** Inspect logs, follow runs live in Rerun, replay recorded trials, and annotate a
  verdict after the fact without touching the original record.

- **Compare changes honestly:** Paired scene-by-scene comparison, explicit margins, comparability checks, and
  a CI gate that blocks the merge when a policy gets worse.

- **Extensible by design:** Policies, embodiments, tasks, scorers, guards, analyzers, and benchmarks are
  registered components. Concrete robots and models live in separate plugin
  packages, so the core stays independent of any one stack.

## How it works

Aegon Robots separates the intelligence being evaluated from the physical
system executing it.

```mermaid
flowchart TB
    T["Task<br/>scenes, rubrics, horizon"] --> E["Evaluation engine"]
    P["Policy<br/>LLM, VLA, custom controller"] --> E
    B["Embodiment<br/>robot or simulator"] --> E

    E --> L["Immutable EvalLog<br/>scores, records, provenance"]

    L --> V["Rerun and HTML viewer"]
    L --> A["Analyzers and re-scoring"]
    L --> C["Paired comparison and regression gate"]
```

| Primitive | Responsibility |
| --- | --- |
| `Policy` | The intelligence making decisions |
| `Embodiment` | The robot or simulator executing actions |
| `Task` | What to evaluate: scenes, rubrics, budget |
| `Scene` | One initial condition of the world |
| `Scorer` | Measures a recorded trial against a rubric |
| `EvalLog` | The reproducible record of a run |
| `Analyzer` | Reads records and reports without changing them |

The rule underneath all of it: **the benchmark must not depend on the model or
robot being evaluated**. That is what makes results reusable across stacks and
comparable across versions.

## See what your robot actually does

A score is only useful when you can inspect the execution behind it. Aegon
Robots records camera frames, actions, events, and per-trial verdicts, and
streams them to [Rerun](https://github.com/rerun-io/rerun) while a run is live.

- Live observation and action streams
- Recorded execution streams with synchronized cameras and state
- Structured trial records and full policy transcripts
- Post-run annotations with provenance, and re-scoring from those annotations
- HTML reports for browsing an accumulated set of logs

## From runs to engineering workflows

Available today:

- **Experiment tracking** through versioned benchmarks, per-run provenance, and
  metric history rebuilt from the logs themselves.
- **Regression testing** through paired scene-by-scene comparison, explicit
  margins, safety rubrics with zero tolerance, and a CI gate with exit codes
  `0`/`1`/`2`/`3` for not worse, regressed, not comparable, and inconclusive.
- **Failure intelligence** through grouping failed trials by rubric, termination
  reason, and guard intervention, plus versioned regression suites that keep a
  fixed failure as its own test.
- **Continuous evaluation** through a pull-request workflow that evaluates a
  candidate in simulation and a self-test job that proves the gate still
  rejects a deliberately worse policy.

On the roadmap:

- Experiment comparison across arbitrary selected runs, not only against a
  version's baseline.
- Synchronized multi-camera timelines and telemetry joined to evaluation
  records.
- Model-assisted grouping of failure causes. These suggestions would be
  evaluated against human agreement before they are trusted.

## Aegon

<img src="docs/assets/aegon-clouds.jpg" alt="The Aegon mark above a field of clouds" width="100%" />

---

## Install

In a fresh directory (or your existing project), create a virtual environment
and install:

```bash
uv venv && uv pip install "aegon-robots[rerun]"
```

The `rerun` extra powers the live run viewer. For the numpy-only core:

```bash
uv venv && uv pip install aegon-robots
```

Any venv workflow works. Activate it once (`source .venv/bin/activate`;
`.venv\Scripts\activate` on Windows) and call `aegon-robots` directly. Inside
an existing uv project, avoid `uv run aegon-robots`, which re-syncs to the
lockfile and silently uninstalls what `uv pip install` just added.

Native Windows is supported on a best-effort basis for work that needs no
robot: simulation, API-model evals, logs and reports. Real robot control
(ROS, V4L2 cameras, CAN) is Linux-only.

## Quickstart

Install the plugin for your rig and set your defaults once:

```bash
source .venv/bin/activate
uv pip install aegon-robots-yam   # provides the molmoact2 policy + yam_arms rig
aegon-robots setup
```

The wizard picks your defaults, finds your cameras, and asks about behavior
toggles and numeric settings declared by the embodiment plugin, such as yam's
`auto_start`, then writes `~/.config/aegon-robots/config.ini`. On a different
rig, install its plugin instead and type its component names at the prompts; to
write the config file by hand, see
[the CLI guide](https://github.com/miguellzzz72-source/Aegon/blob/main/docs/guide/cli.md).

The `molmoact2` policy is only a client: nothing moves until the MolmoAct2
server is listening, and the server does not start itself or survive a
reboot (full setup in the
[yam plugin README](https://github.com/miguellzzz72-source/aegon-robots-yam#install-on-the-robotgpu-machine)):

```bash
# On the GPU machine, from the MolmoAct2 repo. Leave it running, e.g. in tmux:
python examples/yam/host_server_yam.py --host 0.0.0.0 --port 8202
curl http://127.0.0.1:8202/act      # 200 means the server is ready
```

On a different rig, start whatever serves your policy instead; in-process
policies (such as `agent` or the mock `scripted`) need no server.

Then tell the robot what to do:

```bash
aegon-robots "place the fork on the plate"
```

Every run opens a live Rerun viewer streaming the cameras, proprioception,
and actions straight from the eval pipeline, so you watch exactly what the
policy sees while the robot moves, and saves that stream as a replayable `.rrd`
beside the eval log. CLI flags override any default (`--no-rerun-save`,
`--no-rerun`, `--no-store-frames`, `--max-steps 300`, ...).

### Drive the robot with an LLM

The policy slot is not limited to VLAs. With the
[aegon-robots-agent](plugins/aegon-robots-agent/) plugin, a frontier LLM
drives the same rig through tool calls, one guard-checked motion chunk
per call.

Put a `.env` with your API key in the working directory (the CLI loads it
automatically; [.env.example](.env.example) is a template):

```ini
ANTHROPIC_API_KEY=sk-ant-...
```

Install the add-on:

```bash
uv pip install aegon-robots-agent
```

Run the LLM on the robot:

```bash
aegon-robots "place the fork on the plate" --policy agent \
    -P model=anthropic/claude-fable-5 -P effort=low
```

Read the recorded agent conversation with
`aegon-robots inspect LOG.json --transcript`, or open the HTML report with
`aegon-robots view LOG.json`. For `--store-frames` runs it includes the
camera frames the model saw. Once a few runs have accumulated,
`aegon-robots view logs/` renders them all and builds a browsable index.

### Fast Opus 5 streamed to a remote Rerun viewer

The same agent policy can run Claude Opus 5 in
[fast mode](plugins/aegon-robots-agent/README.md#fast-mode-on-claude) at
high thinking effort, streaming the rollout live to a Rerun viewer on your
laptop (`rerun` locally, then `ssh -R 9876:localhost:9876 <robot>` for the
tunnel). The explicit `run --instruction` form keeps the instruction on the
last line, so the operator only ever edits the end of the command:

```bash
aegon-robots run --policy agent --rerun-connect \
    -P model=anthropic/claude-opus-5 -P wire=messages -P speed=fast \
    -P effort=high \
    --instruction "place the fork on the plate"
```

### Talk to the policy while it runs

With the [voice plugin](plugins/aegon-robots-voice/) installed, `--voice`
keeps the microphone open for the whole run and delivers each spoken remark to
the policy at its next inference, transcribed locally (no keys, no network).
Silence sends nothing, and voice is feedback-only: ending an episode and
recording verdicts stay on the keyboard.

```bash
pip install aegon-robots-voice
aegon-robots run --policy agent -P model=anthropic/claude-opus-5 \
    --voice \
    --instruction "place the fork on the plate"
```

Typed console feedback keeps working alongside; both land in the transcript
and the eval log with their source recorded.

### Retry with learning

Summarize a failed log into a learnings file, then pass those notes to the
next agent run:

```bash
aegon-robots summarize logs/failed-run.json
aegon-robots "place the fork on the plate" --policy agent \
    -P prior_learnings=logs/learnings/failed-run.md
```

The `summarize` command produces the markdown file. The policy reads it once
and records its resolved path and content hash in the eval configuration.

### Generate robot policy code with CaP-X

The [aegon-robots-capx](plugins/aegon-robots-capx/) plugin evaluates a
code-as-policy agent in the same policy slot. The LLM writes Python against
SAM3 segmentation, Contact-GraspNet planning, Pyroki IK, and speed-limited
joint-motion helpers.

```bash
uv pip install aegon-robots-capx

aegon-robots "place the fork on the plate" --policy capx \
    --embodiment <joint-space-embodiment> \
    -P model=anthropic/claude-fable-5 -P sam3_url=http://gpu-box:8114
```

See the [plugin README](plugins/aegon-robots-capx/) for embodiment
requirements, model-server bringup, and the model-code trust boundary.

### Run in simulation

The same instruction runs on your configured simulator instead of the
real robot:

```bash
aegon-robots "place the fork on the plate" --sim
```

### Browse your runs

Every run writes an eval log; pass the whole directory to `view` and each log
is rendered into `logs/html/` behind a filterable `index.html` — when,
instruction, policy/model, status, metrics, termination, and error for each
run, newest first, with rows linking to the per-log HTML reports:

```bash
aegon-robots view logs/
```

Re-runs are incremental (only new or changed logs are re-rendered; `--force`
re-renders everything, e.g. after changing `--no-frames` or
`--frames-budget`). Open the statically rendered index directly with `--open`.

To render, serve, and open the index locally, leave this running:

```bash
aegon-robots view logs/ --serve --open
```

New runs appear automatically while the index is served. On a headless robot
host, bind to the network and open the printed URL from your laptop:

```bash
aegon-robots view logs/ --serve --host 0.0.0.0
```

`--host 0.0.0.0` exposes the viewer to anyone who can reach the machine; they
can view the logs, including embedded camera frames. The served index
auto-refreshes as new runs arrive.

Agent runs update their HTML report turn by turn while the run is active.
Scores appear when the canonical final log replaces the running snapshot.

### More CLI commands

The full command line resolves any registered task/policy/embodiment
(builtins + installed plugins). List what is registered:

```bash
aegon-robots list
```

Run a registered task with explicit components:

```bash
aegon-robots run --task cubepick-reach --policy scripted --embodiment cubepick
```

Pretty-print a saved eval log:

```bash
aegon-robots inspect logs/cubepick-reach_*.json
```

Distill a saved log into a markdown learnings file:

```bash
aegon-robots summarize logs/cubepick-reach_*.json
aegon-robots summarize logs/cubepick-reach_*.json --model claude-sonnet-4-5
```

Without `--model`, the command writes a deterministic offline digest. With a
model, it sends the digest and bounded transcript tails to an OpenAI-compatible
chat endpoint. Output defaults to `logs/learnings/<log-stem>.md`; use `-o FILE`
to choose a path or `-o -` for stdout.

Render a saved eval log as a self-contained HTML report, or a whole logs
directory as a browsable index (see [Browse your runs](#browse-your-runs)):

```bash
aegon-robots view logs/cubepick-reach_*.json
aegon-robots view logs/
```

Render a `--store-frames` run's camera frames to MP4 videos (needs the
`ffmpeg` binary on PATH):

```bash
aegon-robots video logs/cubepick-reach_*.json
```

### Python API

Everything is a Python API. No hardware or simulator needed: the
dependency-free `CubePick` mock world exercises the whole stack:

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

# The two swappable inputs: a policy (VLA) and an embodiment (robot/sim).
(log,) = eval(task, ScriptedPolicy(), CubePickEmbodiment())
print(log.status, log.results.metrics)   # success {'success_at_end': 1.0}
```

## Supported embodiments

An embodiment is registered through an entry point, so installing its package is
all it takes to make it appear in `aegon-robots list` and resolve under
`--embodiment`. Each rig package ships both halves of the eval: the embodiment
and the policy clients that speak the same action contract, so the pair passes
the compatibility check without extra configuration.

### Real robots

| Robot | `--embodiment` | Package | Action contract | Policies in the same package |
|---|---|---|---|---|
| [I2RT YAM](https://i2rt.com/products/yam-6-dof-arm) bimanual arms | `yam_arms` | [aegon-robots-yam](https://github.com/miguellzzz72-source/aegon-robots-yam) | 14-D `joint_pos` (2 × [6 joints + gripper]) | `molmoact2`, `gr00t` |
| [Franka](https://franka.de/) FR3 and Panda | `franka` | [aegon-robots-franka](https://github.com/miguellzzz72-source/aegon-robots-franka) | 8-D `joint_pos` (7 joints + gripper) | `openpi` |
| [AgiBot](https://www.agibot.com/) A2 Ultra dual arms | `a2_arms` | [aegon-robots-agibot-a2](https://github.com/miguellzzz72-source/aegon-robots-agibot-a2) | 16-D `joint_pos` (2 × [7 joints + gripper]) | `go1`, `openpi` |
| [Unitree G1](https://www.unitree.com/g1) arms, standing | `g1_arms` | [aegon-robots-unitree-g1](https://github.com/miguellzzz72-source/aegon-robots-unitree-g1) | 16-D `joint_pos` (2 × [7 joints + gripper]) | `gr00t` |
| [SO-ARM](https://github.com/TheRobotStudio/SO-ARM100) followers (SO-100 / SO-101) | `so_arm` | [aegon-robots-so101](https://github.com/miguellzzz72-source/aegon-robots-so101) | 6-D `joint_pos` | `lerobot` |
| WidowX 250S | `widowx` | [aegon-robots-widowx](https://github.com/miguellzzz72-source/aegon-robots-widowx) | 7-D `eef_delta_pose` | `openvla`, `openpi` |
| Seeed [reBot Arm B601-RS](https://github.com/Seeed-Projects/reBot-DevArm) | `b601` | [aegon-robots-b601](https://github.com/kyeshmz/aegon-robots-b601) | 7-D `joint_pos` (6 joints + gripper) | — |
| Any ROS 1 or ROS 2 arm through rosbridge | `ros` | [aegon-robots-ros](plugins/aegon-robots-ros/) | `joint_pos`, width set by the joints you list | — |
| Any machine running `aegon-server` | `rdk` | [aegon-robots-rdk](plugins/aegon-robots-rdk/) | `joint_pos`, width set by the joints you list | — |

Trossen discontinued the WidowX 250S in July 2025. That adapter supports
existing 250S rigs; the successor WidowX AI uses a different stack.

New robot integrations are welcome. If your rig is not listed,
[Authoring an embodiment adapter](https://github.com/miguellzzz72-source/Aegon/blob/main/docs/guide/adapters.md)
walks through both halves of the pair, and opening an issue with the robot and
its SDK is a good first step.

### Simulation and mock

| World | `--embodiment` | Package | Action contract |
|---|---|---|---|
| [Isaac Lab](https://isaac-sim.github.io/IsaacLab/) | `isaacsim` | [aegon-robots-isaacsim](plugins/aegon-robots-isaacsim/) | `joint_pos`, arm joints of the loaded task plus a gripper |
| `CubePick`, no hardware or GPU | `cubepick` | built into `aegon-robots` | 2-D `eef_delta_pos` |

The `ros` embodiment is the general escape hatch: any arm that publishes
standard joint and compressed-image topics works without a dedicated package.
The rig packages exist for robots whose SDKs are not ROS, or where the safety
envelope, camera wiring, and reset behavior are worth encoding once.

Policies are swappable independently of all of this. `agent` (a frontier LLM)
and `xpolicylab` (40+ served VLAs) adapt to whichever embodiment they are paired
with; `capx` (code-as-policy) needs a joint-space one. A mismatch is caught by
the compatibility check before anything moves, not mid-rollout.

## Why Aegon Robots

- **Real-world first.** Interfaces assume real-robot reality: human-in-the-loop
  reset, no privileged success oracle, wall-clock control rate. Simulators just
  offer more (seeding, privileged success, rendering) via opt-in capabilities.
- **Compatibility checked up front.** Before any rollout, the
  `(policy, embodiment)` pair is validated (action/observation spaces,
  semantics, control rate, scene realizability) and fails fast if not.
- **Auditable.** Every run yields an immutable, schema-versioned `EvalLog`
  with the resolved config, git revision, and package versions. It is re-readable
  across releases and re-scorable offline.
- **Records you can review.** Each trial gets a record with a unique id, its
  resolved configuration, and every action chunk the policy produced.
  Reviewers correct verdicts and add notes as annotations beside the log,
  results re-score from them, and analyzers summarize many logs
  ([guide](docs/guide/editing-and-analysis.md)).
- **Benchmarks with identity.** A benchmark is a named, versioned sequence of
  tasks, and every log records which benchmark and version produced it
  ([guide](docs/guide/writing-a-benchmark.md#benchmarks-a-versioned-set-of-tasks)).
- **Light core.** Depends only on NumPy. Rerun and simulator/VLA backends are
  optional extras and separately installable plugins.
- **Safe unattended.** An explicit error taxonomy separates "record and continue"
  from "halt and require a human", so a faulted robot never auto-advances overnight.
  Embodiments can check their health before each trial and park after it, and
  every guard that changes an action is named in the record
  ([evaluation interface](docs/guide/policies-and-embodiments.md#the-evaluation-interface)).
- **Language models as policies.** A policy adapter turns an embodiment's
  declarations into control and termination tools, so any multimodal model
  drives any embodiment the same way, and ends a trial with `done` or
  `give_up` and a stated reason.
- **Rerun visualization.** Stream camera images, 3D poses, joint/action
  time-series, and success markers to a `.rrd` recording. Logging is non-blocking:
  a slow viewer connection drops camera frames first (whole steps only under
  sustained stall) instead of delaying the robot control loop, and camera
  streams are JPEG-compressed by default.
- **Pluggable.** Backends ship as separate packages: the first-party plugins
  below, and rig plugins like `aegon-robots-yam`. Entry points make them
  appear in `aegon-robots list` automatically.
- **VLA-native.** Action chunking, open-loop execution, and ACT/ALOHA temporal
  ensembling are built in, with action *semantics* (control mode, rotation
  representation, gripper, frame) that make compatibility and ensembling correct.

## First-party plugins

Policies, embodiments, and attended operator input have ready-made plugins
shipped from this repo as separate packages:

- **[aegon-robots-ros](plugins/aegon-robots-ros/)**: run evals on ROS 1 or
  ROS 2 arms through rosbridge, with no ROS installation on the eval machine
  (`--embodiment ros`).
- **[aegon-robots-rdk](plugins/aegon-robots-rdk/)**: drive a machine running
  `aegon-server` through gRPC reflection, with no generated Python stubs
  (`--embodiment rdk`).
- **[aegon-robots-isaacsim](plugins/aegon-robots-isaacsim/)**: run evals
  against an [Isaac Lab](https://isaac-sim.github.io/IsaacLab/) simulation
  (`--embodiment isaacsim`).
- **[aegon-robots-xpolicylab](plugins/aegon-robots-xpolicylab/)**: drive
  any [XPolicyLab](https://github.com/XPolicyLab/XPolicyLab)-served policy.
  One adapter puts its zoo of 40+ VLAs (π0/π0.5, GR00T, OpenVLA-OFT, RDT-1B,
  SmolVLA, ACT, …) behind `--policy xpolicylab -P url=ws://gpu-box:19000`.
- **[aegon-robots-agent](plugins/aegon-robots-agent/)**: let a frontier
  LLM (Claude, GPT, anything behind an OpenAI-compatible API) drive any
  embodiment through tool calls, as a first-class policy. The same
  `--policy agent` runs ad-hoc instructions and scores on registered tasks
  next to fine-tuned VLAs. A programmatic motion pre-check hook can return
  correctable rejection reasons before absolute action chunks are emitted.
- **[aegon-robots-capx](plugins/aegon-robots-capx/)**: evaluate CaP-X-style
  code-as-policy agents against a joint-space embodiment. Model-generated
  Python calls separately served SAM3, Contact-GraspNet, and Pyroki helpers,
  then queues guard-checked joint targets behind `--policy capx`.
- **[aegon-robots-voice](plugins/aegon-robots-voice/)**: transcribe local
  microphone speech into operator feedback during attended runs with
  `--voice`, or narrate streamed policy notes and terminal summaries with
  `run --speak`. Spoken input is feedback-only, so trial end and verdicts stay
  on the keyboard.
- **[aegon-robots-gate](plugins/aegon-robots-gate/)**: answer "did it get
  worse" after a policy changes. `aegon-robots-gate check` pairs two saved logs
  scene by scene and compares the interval against a margin fixed in
  `gate.toml`, returning `NOT_WORSE`, `REGRESSED`, `NOT_COMPARABLE` or
  `INCONCLUSIVE` with exit codes `0`/`1`/`2`/`3` for CI. It also sizes the
  experiment from an A/A pilot, so a team knows what a verdict costs before
  booking rig time. See [Regression gate](docs/guide/regression-gate.md).

```bash
# Isaac Lab world + a π0 checkpoint served by XPolicyLab, evaluated end to end:
aegon-robots run --task my-task --embodiment isaacsim \
    --policy xpolicylab -P url=ws://gpu-box:19000 -P cameras=cam_head:base_rgb

# Claude driving the mock world, no hardware or GPU required:
export ANTHROPIC_API_KEY=sk-ant-...
aegon-robots "pick up the cube" --policy agent \
    -P model=anthropic/claude-fable-5 -P effort=low --embodiment cubepick
```

### Real robots via ROS

The ROS embodiment connects to any ROS 1 or ROS 2 arm that exposes standard
joint, compressed-image, and optional pose topics through `rosbridge_server`.
It publishes joint-position commands at a configured control rate and works
with every compatible policy, including `agent` and XPolicyLab-served VLAs.

```bash
uv pip install aegon-robots-ros

aegon-robots run --task my-task --policy agent --embodiment ros \
    -E url=ws://robot:9090 \
    -E joints=joint1,joint2,joint3,joint4,joint5,joint6 \
    -E command_topic=/joint_trajectory_controller/joint_trajectory \
    -E action_low=-3.1,-2.2,-2.9,-3.1,-2.9,-3.1 \
    -E action_high=3.1,2.2,2.9,3.1,2.9,3.1
```

Swap `--policy agent` for `--policy xpolicylab -P url=ws://gpu-box:19000` to
evaluate any XPolicyLab-served VLA on the same arm; the `-E` robot arguments
stay unchanged. Robot bringup, controller mappings, safety requirements,
camera configuration, and reset behavior are documented in the
[ROS plugin README](plugins/aegon-robots-ros/).

Safety guardrails (a bounds clamp plus a per-step delta limit derived from
the embodiment's action space, followed by any specialized guardrails the
embodiment contributes) are wired into every CLI run by default, for every
policy. Turning them off requires an explicit `--disable-guardrails`.
Persist your usual setup once with `aegon-robots config set embodiment NAME`
and `aegon-robots config set policy NAME`, then a bare
`aegon-robots "wipe the table"` does the rest.

## How it maps to Inspect AI

If you know [Inspect AI](https://inspect.aisi.org.uk/), you already know Aegon Robots.

| Inspect AI | Aegon Robots |
|---|---|
| `Model` | `Policy` (VLA) **+** `Embodiment` *(two inputs)* |
| `Task = dataset + solver + scorer` | `Task = scenes + action manager + scorer` |
| `Sample` | `Scene` |
| `Solver` chain | `ActionManager` middleware (chunking, ensembling, smoothing) |
| `eval()` → `EvalLog` | `eval()` → `EvalLog` |
| `@task` / `@solver` / `@scorer` + registry | `@task` / `@policy` / `@embodiment` / `@scorer` + entry points |

This repository is the framework. Concrete benchmarks live in
[WorldEvals](https://github.com/miguellzzz72-source/worldevals), the benchmark catalog,
and backend adapters live in separate plugin packages.

## Documentation

Full guides live in **[`docs/`](https://github.com/miguellzzz72-source/Aegon/tree/main/docs)** as plain Markdown, starting with
the [Quickstart](https://github.com/miguellzzz72-source/Aegon/blob/main/docs/guide/quickstart.md). The API reference is the
source docstrings; each guide links symbols to the module that defines them.

## Development

> **Dependency changes:** after editing dependencies in `pyproject.toml`, run
> `uv lock` and commit the updated lockfile. CI installs with
> `uv sync --locked` and fails with "the lockfile needs to be updated" if you
> forget. Day-to-day conventions (PR-only `main`, the required `ci-ok` check,
> one-click releases) are documented in [`AGENTS.md`](AGENTS.md).

```bash
uv venv && uv pip install -e ".[dev]"
uv run pre-commit install          # ruff + mypy on commit, 100% coverage on push
uv run pytest --cov                 # 100% coverage required
uv run ruff check . && uv run mypy
```

Pre-commit hooks and a blocking CI coverage gate keep `main` green. See
[`CONTRIBUTING.md`](CONTRIBUTING.md) and the design docs in [`plans/`](plans/).

## Citation

If you use Aegon Robots in your research, please cite it:

```bibtex
@software{aegon-robots,
  author  = {Aegon},
  title   = {Aegon Robots: The open-source evaluation framework for physical AI},
  year    = {2026},
  url     = {https://github.com/miguellzzz72-source/Aegon},
  license = {MIT}
}
```

## License

[MIT](LICENSE)
