from __future__ import annotations

from typing import Any

import pytest
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

from aegon_robots_rdk._client import RdkClient, RdkClientError


def _pool() -> descriptor_pool.DescriptorPool:
    file_proto = descriptor_pb2.FileDescriptorProto(name="test.proto", package="test.v1")
    request = file_proto.message_type.add(name="MoveRequest")
    values = request.field.add(name="values", number=1)
    values.label = descriptor_pb2.FieldDescriptorProto.LABEL_REPEATED
    values.type = descriptor_pb2.FieldDescriptorProto.TYPE_DOUBLE

    response = file_proto.message_type.add(name="MoveResponse")
    output = response.field.add(name="values", number=1)
    output.label = descriptor_pb2.FieldDescriptorProto.LABEL_REPEATED
    output.type = descriptor_pb2.FieldDescriptorProto.TYPE_DOUBLE

    service = file_proto.service.add(name="ArmService")
    method = service.method.add(name="Move")
    method.input_type = ".test.v1.MoveRequest"
    method.output_type = ".test.v1.MoveResponse"

    pool = descriptor_pool.DescriptorPool()
    pool.Add(file_proto)
    return pool


class FakeChannel:
    def __init__(self, pool: descriptor_pool.DescriptorPool, values: list[float]) -> None:
        self.pool = pool
        self.values = values
        self.calls: list[tuple[str, bytes, float | None]] = []
        self.closed = False

    def unary_unary(self, path: str, request_serializer: Any, response_deserializer: Any) -> Any:
        def invoke(request: Any, timeout: float | None = None) -> Any:
            self.calls.append((path, request_serializer(request), timeout))
            method = self.pool.FindMethodByName("test.v1.ArmService.Move")
            response_cls = message_factory.GetMessageClass(method.output_type)
            return response_deserializer(response_cls(values=self.values).SerializeToString())

        return invoke

    def close(self) -> None:
        self.closed = True


def test_call_serializes_payload_and_returns_dict() -> None:
    pool = _pool()
    channel = FakeChannel(pool, [3.0, 4.0])
    client = RdkClient(pool=pool, channel=channel)

    result = client.call("/test.v1.ArmService/Move", {"values": [1.0, 2.0]}, timeout=2.0)

    assert result == {"values": [3.0, 4.0]}
    assert channel.calls[0][0] == "/test.v1.ArmService/Move"
    assert channel.calls[0][2] == 2.0


def test_call_uses_default_timeout_and_normalizes_method() -> None:
    pool = _pool()
    channel = FakeChannel(pool, [1.0])
    client = RdkClient(pool=pool, channel=channel, timeout=5.0)

    client.call("test.v1.ArmService/Move", {"values": [0.0]})

    assert channel.calls[0][0] == "/test.v1.ArmService/Move"
    assert channel.calls[0][2] == 5.0


def test_call_rejects_malformed_method() -> None:
    client = RdkClient(pool=_pool(), channel=FakeChannel(_pool(), []))

    with pytest.raises(ValueError, match="package.Service/Method"):
        client.call("Move")


def test_call_raises_for_unknown_method() -> None:
    client = RdkClient(pool=_pool(), channel=FakeChannel(_pool(), []))

    with pytest.raises(RdkClientError, match="not found via reflection"):
        client.call("test.v1.ArmService/Missing")


def test_list_services_is_empty_with_injected_pool() -> None:
    client = RdkClient(pool=_pool(), channel=FakeChannel(_pool(), []))

    assert client.list_services() == ()


def test_close_leaves_injected_channel_open() -> None:
    channel = FakeChannel(_pool(), [])
    client = RdkClient(pool=_pool(), channel=channel)

    client.close()

    assert channel.closed is False


def test_requires_positive_timeout() -> None:
    with pytest.raises(ValueError, match="timeout must be positive"):
        RdkClient(timeout=0, pool=_pool(), channel=FakeChannel(_pool(), []))
