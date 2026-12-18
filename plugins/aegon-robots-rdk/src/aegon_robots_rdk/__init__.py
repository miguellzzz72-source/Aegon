"""Run Aegon Robots evaluations against a machine running ``aegon-server``.

The ``rdk`` embodiment is discovered through the
``aegon_robots.embodiments`` entry-point group. Construction and ``.info``
are network-free; the gRPC channel is created on the first reset.
"""

from __future__ import annotations

from aegon_robots_rdk._client import RdkClient, RdkClientError
from aegon_robots_rdk.embodiment import RdkEmbodiment, rdk_embodiment

__all__ = ["RdkClient", "RdkClientError", "RdkEmbodiment", "rdk_embodiment"]

__version__ = "0.1.0"
