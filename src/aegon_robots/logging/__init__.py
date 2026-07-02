"""Logging sinks for Aegon Robots runs.

``LogSink`` is the protocol; ``JsonLogSink`` is the canonical, always-on sink
that writes the immutable [`EvalLog`][aegon_robots.log.EvalLog] to disk. The optional
``RerunSink`` (added later) is lazily imported and no-ops if ``rerun-sdk`` is
absent.
"""

from __future__ import annotations

from aegon_robots.logging.json_log import JsonLogSink
from aegon_robots.logging.rerun_sink import RerunSink
from aegon_robots.logging.sink import LogSink, NullSink

__all__ = ["JsonLogSink", "LogSink", "NullSink", "RerunSink"]
