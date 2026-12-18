"""Expose an ``aegon-server`` machine as an Aegon Robots embodiment.

All transport details live in :mod:`aegon_robots_rdk._client`; this module only
maps the configured gRPC methods into ``reset``/``step`` and the framework's
action/observation spaces. The adapter is configuration-driven and connects
lazily on the first reset.
"""

from __future__ import annotations

import base64
import time
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from aegon_robots import (
    Action,
    ActionSemantics,
    Box,
    EmbodimentBase,
    EmbodimentInfo,
    Observation,
    ObservationSpace,
    Scene,
    StepResult,
)
from aegon_robots.embodiment import RESETTABLE
from aegon_robots_rdk._client import RdkClient

StateFields = Mapping[str, str] | str | None
ImageFields = Mapping[str, tuple[str, int, int, int] | str] | str | None
NumericList = str | Sequence[float] | None
JointList = str | Sequence[str]


def _as_tuple(value: str | Sequence[Any]) -> tuple[str, ...]:
    if isinstance(value, str):
        return tuple(item.strip() for item in value.split(",") if item.strip())
    return tuple(str(item).strip() for item in value if str(item).strip())


def _parse_joints(value: JointList) -> tuple[str, ...]:
    if value is None:
        raise ValueError("joints is required; pass -E joints=joint1,joint2,...")
    joints = _as_tuple(value)
    if not joints:
        raise ValueError("joints must contain at least one joint name")
    if len(set(joints)) != len(joints):
        raise ValueError("joints contains duplicate names")
    return joints


def _parse_numbers(value: NumericList, size: int, name: str) -> tuple[float, ...] | None:
    if value is None:
        return None
    raw = _as_tuple(value)
    if len(raw) != size:
        raise ValueError(f"{name} must contain {size} values, one per joint")
    try:
        return tuple(float(item) for item in raw)
    except ValueError as exc:
        raise ValueError(f"{name} must contain only numbers") from exc


def _parse_state_fields(value: StateFields) -> dict[str, str]:
    if value is None:
        return {}
    if isinstance(value, str):
        result: dict[str, str] = {}
        for entry in value.split(","):
            if not entry.strip():
                continue
            key, separator, path = entry.partition(":")
            if not separator or not key.strip() or not path.strip():
                raise ValueError(f"state_fields entry {entry!r} must be key:response.path")
            result[key.strip()] = path.strip()
        return result
    return {str(key): str(path) for key, path in value.items()}


def _parse_image_fields(value: ImageFields) -> dict[str, tuple[str, int, int, int]]:
    if value is None:
        return {}
    if isinstance(value, str):
        result: dict[str, tuple[str, int, int, int]] = {}
        for entry in value.split(","):
            if not entry.strip():
                continue
            parts = [part.strip() for part in entry.split(":")]
            if len(parts) != 5:
                raise ValueError(
                    f"image_fields entry {entry!r} must be name:path:height:width:channels"
                )
            name, path, height, width, channels = parts
            try:
                result[name] = (path, int(height), int(width), int(channels))
            except ValueError as exc:
                raise ValueError(
                    f"image_fields entry {entry!r} has non-integer dimensions"
                ) from exc
        return result
    result = {}
    for name, config in value.items():
        if isinstance(config, str):
            parts = [part.strip() for part in config.split(":")]
            if len(parts) != 4:
                raise ValueError(f"image_fields[{name!r}] must be path:height:width:channels")
            try:
                result[str(name)] = (parts[0], int(parts[1]), int(parts[2]), int(parts[3]))
            except ValueError as exc:
                raise ValueError(f"image_fields[{name!r}] has non-integer dimensions") from exc
        else:
            result[str(name)] = config
    return result


def _get_path(value: Any, path: str) -> Any:
    """Read a dotted path from a JSON-like mapping."""
    current = value
    for part in path.split("."):
        if not isinstance(current, Mapping) or part not in current:
            raise KeyError(f"response has no field {path!r}")
        current = current[part]
    return current


class RdkEmbodiment(EmbodimentBase):
    """Drive a configured resource on ``aegon-server`` through unary gRPC calls."""

    def __init__(
        self,
        *,
        address: str = "localhost:8080",
        joints: JointList,
        action_method: str,
        action_field: str = "values",
        action_low: NumericList = None,
        action_high: NumericList = None,
        control_mode: str = "joint_pos",
        observation_method: str | None = None,
        observation_payload: Mapping[str, Any] | None = None,
        state_fields: StateFields = None,
        image_fields: ImageFields = None,
        reset_method: str | None = None,
        reset_payload: Mapping[str, Any] | None = None,
        extra_payload: Mapping[str, Any] | None = None,
        terminated_field: str | None = None,
        truncated_field: str | None = None,
        reason_field: str | None = None,
        control_hz: float | None = None,
        timeout: float = 10.0,
        secure: bool = False,
        name: str = "rdk",
        morphology: str | None = None,
        docs: str | None = None,
    ) -> None:
        self.joints = _parse_joints(joints)
        if not action_method.strip():
            raise ValueError("action_method is required")
        self.action_method = action_method
        self.action_field = action_field
        self.observation_method = observation_method
        self.observation_payload = dict(observation_payload or {})
        self.state_fields = _parse_state_fields(state_fields)
        self.image_fields = _parse_image_fields(image_fields)
        self.reset_method = reset_method
        self.reset_payload = dict(reset_payload or {})
        self.extra_payload = dict(extra_payload or {})
        self.terminated_field = terminated_field
        self.truncated_field = truncated_field
        self.reason_field = reason_field
        self._client: RdkClient | None = None
        self._address = address
        self._timeout = timeout
        self._secure = secure

        low = _parse_numbers(action_low, len(self.joints), "action_low")
        high = _parse_numbers(action_high, len(self.joints), "action_high")
        self.action_space = Box(
            shape=(len(self.joints),),
            low=np.full(len(self.joints), -np.inf) if low is None else np.asarray(low),
            high=np.full(len(self.joints), np.inf) if high is None else np.asarray(high),
            semantics=ActionSemantics(
                control_mode=control_mode,  # type: ignore[arg-type]
                dim_labels=self.joints,
            ),
        )
        self.info = EmbodimentInfo(
            name=name,
            action_space=self.action_space,
            observation_space=ObservationSpace(
                state_keys=frozenset(self.state_fields),
            ),
            control_hz=control_hz,
            capabilities=frozenset({RESETTABLE}) if reset_method else frozenset(),
            docs=docs,
            morphology=morphology,
        )

    @property
    def client(self) -> RdkClient:
        """Connect on first use."""
        if self._client is None:
            self._client = RdkClient(
                self._address,
                timeout=self._timeout,
                secure=self._secure,
            )
        return self._client

    def reset(self, scene: Scene, *, seed: int | None = None) -> Observation:
        """Optionally call the configured reset method, then observe the machine."""
        del scene, seed
        if self.reset_method:
            self.client.call(self.reset_method, self.reset_payload)
        return (
            self._observation(self.client.call(self.observation_method, self.observation_payload))
            if self.observation_method
            else self._observation({})
        )

    def step(self, action: Action) -> StepResult:
        """Send one action vector and return the resulting observation."""
        values = np.asarray(action.data, dtype=float).reshape(-1)
        if values.size != len(self.joints):
            raise ValueError(f"action has {values.size} values; expected {len(self.joints)}")
        payload = {self.action_field: values.tolist(), **self.extra_payload}
        response = self.client.call(self.action_method, payload)

        if self.observation_method:
            observation = self._observation(
                self.client.call(self.observation_method, self.observation_payload)
            )
        else:
            observation = self._observation(response)

        terminated = (
            bool(_get_path(response, self.terminated_field)) if self.terminated_field else False
        )
        truncated = (
            bool(_get_path(response, self.truncated_field)) if self.truncated_field else False
        )
        reason = str(_get_path(response, self.reason_field)) if self.reason_field else None
        if action.terminal is not None:
            terminated = True
            reason = action.terminal.kind

        return StepResult(
            observation=observation,
            terminated=terminated,
            termination_reason=reason,
            truncated=truncated,
            info={"grpc_method": self.action_method},
        )

    def _observation(self, response: Mapping[str, Any]) -> Observation:
        state: dict[str, np.ndarray] = {}
        for key, path in self.state_fields.items():
            value = _get_path(response, path)
            state[key] = np.asarray(value, dtype=float)
        images: dict[str, np.ndarray] = {}
        for name, (path, height, width, channels) in self.image_fields.items():
            raw = _get_path(response, path)
            if isinstance(raw, str):
                raw = base64.b64decode(raw)
            pixels = np.frombuffer(raw, dtype=np.uint8)
            expected = height * width * channels
            if pixels.size != expected:
                raise ValueError(
                    f"image field {path!r} has {pixels.size} bytes; expected {expected}"
                )
            images[name] = pixels.reshape(height, width, channels)
        return Observation(images=images, state=state, state_time=time.time())

    def close(self) -> None:
        """Release the gRPC channel if it was opened."""
        if self._client is not None:
            self._client.close()
            self._client = None


def rdk_embodiment(**kwargs: Any) -> RdkEmbodiment:
    """Construct the registry-facing RDK embodiment from CLI or Python arguments."""
    return RdkEmbodiment(**kwargs)
