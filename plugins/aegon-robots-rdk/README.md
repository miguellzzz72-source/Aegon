# aegon-robots-rdk

Drive an `aegon-server` machine from an Aegon Robots evaluation through gRPC.

The adapter discovers services with gRPC reflection, so it does not need generated Python stubs. Actions are sent as JSON dictionaries to a configured gRPC method; observations come from a second method or from the action response.

## Install

```bash
uv pip install aegon-robots-rdk
```

## Use

```python
from aegon_robots_rdk import rdk_embodiment

embodiment = rdk_embodiment(
    address="localhost:8080",
    joints=("joint1", "joint2"),
    action_low=(-3.14, -3.14),
    action_high=(3.14, 3.14),
    action_method="/aegon.component.arm.v1.ArmService/MoveToJointPositions",
    action_field="values",
    observation_method="/aegon.component.arm.v1.ArmService/JointPositions",
    state_fields={"joint_pos": "values"},
)
```

The `rdk` embodiment is registered through the `aegon_robots.embodiments` entry-point group, so the CLI can discover it once this package is installed.
