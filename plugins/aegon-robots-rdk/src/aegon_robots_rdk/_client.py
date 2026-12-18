"""Small gRPC client that uses server reflection instead of generated stubs.

``aegon-server`` registers the standard gRPC reflection service, so a Python
evaluation machine can discover method request/response types at runtime. This
module turns a fully qualified method name and a JSON-like dictionary into a
unary gRPC call.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import grpc
from google.protobuf import descriptor_pool, json_format, message_factory
from grpc_reflection.v1alpha import (
    proto_reflection_descriptor_database,
    reflection_pb2_grpc,
)

JsonDict = dict[str, Any]


class RdkClientError(RuntimeError):
    """Raised when a reflection lookup or a unary RPC fails."""


def _normalize_method(method: str) -> str:
    """Return ``package.Service/Method`` from either accepted spelling."""
    name = method.lstrip("/")
    if name.count("/") != 1 or not all(part.strip() for part in name.split("/")):
        raise ValueError(
            f"method must be 'package.Service/Method' or '/package.Service/Method', got {method!r}"
        )
    return name


class RdkClient:
    """Call ``aegon-server`` methods without generated Python stubs.

    Construction is network-free: the channel is created immediately but
    descriptors are fetched lazily on the first call. Pass ``pool`` and
    ``channel`` to inject fakes in tests.
    """

    def __init__(
        self,
        address: str = "localhost:8080",
        *,
        timeout: float = 10.0,
        secure: bool = False,
        pool: descriptor_pool.DescriptorPool | None = None,
        channel: grpc.Channel | None = None,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.address = address
        self.timeout = timeout
        if channel is not None:
            self._channel = channel
            self._owns_channel = False
        elif secure:
            self._channel = grpc.secure_channel(address, grpc.ssl_channel_credentials())
            self._owns_channel = True
        else:
            self._channel = grpc.insecure_channel(address)
            self._owns_channel = True

        self._db: proto_reflection_descriptor_database.ProtoReflectionDescriptorDatabase | None = (
            None
        )
        if pool is None:
            reflection_stub = reflection_pb2_grpc.ServerReflectionStub(self._channel)
            self._db = proto_reflection_descriptor_database.ProtoReflectionDescriptorDatabase(
                reflection_stub
            )
            self._pool = descriptor_pool.DescriptorPool(self._db)
        else:
            self._pool = pool

    def list_services(self) -> tuple[str, ...]:
        """Return service names advertised by reflection, or an empty tuple if injected."""
        if self._db is None:
            return ()
        return tuple(self._db.get_services())

    def call(
        self,
        method: str,
        payload: Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> JsonDict:
        """Invoke a unary-unary method and return its response as a dictionary."""
        name = _normalize_method(method)
        lookup_name = name.replace("/", ".")
        try:
            method_desc = self._pool.FindMethodByName(lookup_name)
        except KeyError as exc:
            raise RdkClientError(f"method {name!r} not found via reflection") from exc

        request_cls = message_factory.GetMessageClass(method_desc.input_type)
        response_cls = message_factory.GetMessageClass(method_desc.output_type)
        request = request_cls()
        json_format.ParseDict(dict(payload or {}), request)

        try:
            invoke = self._channel.unary_unary(
                f"/{name}",
                request_serializer=lambda message: message.SerializeToString(),
                response_deserializer=lambda data: response_cls.FromString(data),
            )
            response = invoke(request, timeout=timeout or self.timeout)
        except grpc.RpcError as exc:
            raise RdkClientError(f"RPC {name!r} failed: {exc}") from exc

        return cast(
            JsonDict,
            json_format.MessageToDict(
                response,
                preserving_proto_field_name=True,
                always_print_fields_with_no_presence=True,
            ),
        )

    def close(self) -> None:
        """Close the channel when this client owns it."""
        if self._owns_channel:
            self._channel.close()
