"""CaP-X code-as-policy integration for Aegon Robots."""

from __future__ import annotations

from importlib.metadata import version

from aegon_robots_capx.policy import CapxPolicy, CapxPolicyConfig, capx_policy

__all__ = ["CapxPolicy", "CapxPolicyConfig", "capx_policy"]

__version__ = version("aegon-robots-capx")
