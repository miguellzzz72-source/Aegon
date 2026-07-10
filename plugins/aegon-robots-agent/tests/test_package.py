from __future__ import annotations


def test_package_imports_and_exports() -> None:
    import aegon_robots_agent

    assert aegon_robots_agent.__version__
    assert callable(aegon_robots_agent.agent_policy)
