"""Logging sinks for Aegon Robots runs.

``LogSink`` is the protocol; ``JsonLogSink`` is the canonical, always-on sink
that writes the immutable [`EvalLog`][aegon_robots.log.EvalLog] to disk.
``LiveLogSink`` maintains the transient running snapshot. The optional
``RerunSink`` is lazily imported and no-ops if ``rerun-sdk`` is absent.
"""

from __future__ import annotations

from aegon_robots.logging.json_log import JsonLogSink
from aegon_robots.logging.live_log import LiveLogSink
from aegon_robots.logging.rerun_sink import RerunSink
from aegon_robots.logging.sink import LogSink, NullSink

__all__ = ["JsonLogSink", "LiveLogSink", "LogSink", "NullSink", "RerunSink"]
