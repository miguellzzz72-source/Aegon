from __future__ import annotations

import base64
from collections.abc import Mapping
from typing import Any

import numpy as np
import pytest

from aegon_robots import Action, Termination
from aegon_robots_rdk import embodiment as rdk_embodiment_module
from aegon_robots_rdk.embodiment import RdkEmbodiment, rdk_embodiment


class FakeClient:
    def __init__(self, responses: Mapping[str, list[dict[str, Any]]]) -> None:
        self.responses = {method: list(values) for method, values in responses.items()}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.closed = False

    def call(
        self,
        method: str,
        payload: Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        del timeout
        self.calls.append((method, dict(payload or {})))
        values = self.responses[method]
        return values.pop(0) if len(values) > 1 else values[0]

    def close(self) -> None:
        self.closed = True


def _embodiment(**overrides: Any) -> RdkEmbodiment:
    kwargs: dict[str, Any] = {
        "joints": "j1,j2",
        "action_low": "-1,-1",
        "action_high": "1,1",
        "action_method": "/test.v1.ArmService/Move",
        "action_field": "values",
        "observation_method": "/test.v1.ArmService/State",
        "state_fields": {"joint_pos": "values"},
        "reset_method": "/test.v1.ArmService/Home",
    }
    kwargs.update(overrides)
    return rdk_embodiment(**kwargs)


def _fake_client(monkeypatch: pytest.MonkeyPatch, responses: Mapping[str, list[dict[str, Any]]]) -> FakeClient:
    client = FakeClient(responses)
    monkeypatch.setattr(rdk_embodiment_module, "RdkClient", lambda *args, **kwargs: client)
    return client


def test_construction_is_network_free_and_builds_spaces(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("client must not be constructed eagerly")

    monkeypatch.setattr(rdk_embodiment_module, "RdkClient", fail)
    embodiment = _embodiment()

    assert embodiment._client is None
    assert embodiment.info.action_space.shape == (2,)
    assert embodiment.info.observation_space.state_keys == frozenset({"joint_pos"})
    assert "resettable" in embodiment.info.capabilities


def test_reset_calls_home_then_observes(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _fake_client(
        monkeypatch,
        {
            "/test.v1.ArmService/Home": [{"ok": True}],
            "/test.v1.ArmService/State": [{"values": [0.5, -0.5]}],
        },
    )
    embodiment = _embodiment()

    observation = embodiment.reset(None)  # type: ignore[arg-type]

    np.testing.assert_allclose(observation.state["joint_pos"], [0.5, -0.5])
    assert [method for method, _ in client.calls] == [
        "/test.v1.ArmService/Home",
        "/test.v1.ArmService/State",
    ]


def test_step_sends_action_and_reads_observation(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _fake_client(
        monkeypatch,
        {
            "/test.v1.ArmService/Move": [{"ok": True}],
            "/test.v1.ArmService/State": [{"values": [1.0, 2.0]}],
        },
    )
    embodiment = _embodiment()

    result = embodiment.step(Action(np.array([0.25, -0.75])))

    np.testing.assert_allclose(result.observation.state["joint_pos"], [1.0, 2.0])
    assert result.info["grpc_method"] == "/test.v1.ArmService/Move"
    assert client.calls[0][1] == {"values": [0.25, -0.75]}
    assert result.terminated is False


def test_step_uses_action_response_when_no_observation_method(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _fake_client(
        monkeypatch,
        {"/test.v1.ArmService/Move": [{"values": [9.0, 8.0]}]},
    )
    embodiment = _embodiment(observation_method=None)

    result = embodiment.step(Action(np.array([0.0, 0.0])))

    np.testing.assert_allclose(result.observation.state["joint_pos"], [9.0, 8.0])
    assert len(client.calls) == 1


def test_terminal_action_ends_trial(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_client(
        monkeypatch,
        {
            "/test.v1.ArmService/Move": [{"values": [0.0, 0.0]}],
            "/test.v1.ArmService/State": [{"values": [0.0, 0.0]}],
        },
    )
    embodiment = _embodiment()

    result = embodiment.step(Action(np.array([0.0, 0.0]), terminal=Termination("done", "test")))

    assert result.terminated is True
    assert result.termination_reason == "done"


def test_step_rejects_wrong_action_size(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_client(monkeypatch, {})
    embodiment = _embodiment()

    with pytest.raises(ValueError, match="expected 2"):
        embodiment.step(Action(np.array([1.0])))


def test_image_fields_decode_raw_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = bytes(range(4))
    encoded = base64.b64encode(raw).decode("ascii")
    _fake_client(
        monkeypatch,
        {
            "/test.v1.ArmService/Move": [{"values": [0.0, 0.0]}],
            "/test.v1.ArmService/State": [
                {"values": [0.0, 0.0], "image": encoded},
            ],
        },
    )
    embodiment = _embodiment(
        state_fields="joint_pos:values",
        image_fields="wrist:image:2:2:1",
    )

    result = embodiment.step(Action(np.array([0.0, 0.0])))

    expected = np.frombuffer(raw, dtype=np.uint8).reshape(2, 2, 1)
    np.testing.assert_array_equal(result.observation.images["wrist"], expected)


def test_close_releases_client(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _fake_client(monkeypatch, {})
    embodiment = _embodiment()
    _ = embodiment.client

    embodiment.close()

    assert client.closed is True
    assert embodiment._client is None


def test_invalid_state_fields_and_image_fields_are_rejected() -> None:
    with pytest.raises(ValueError, match="key:response.path"):
        _embodiment(state_fields="broken")

    with pytest.raises(ValueError, match="height:width:channels"):
        _embodiment(image_fields={"wrist": "image:2"})
