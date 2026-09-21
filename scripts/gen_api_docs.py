"""Generate the single-page API reference from source docstrings with Griffe."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from griffe import Attribute, Class, Function, Module, Object, load

_ROOT = Path(__file__).resolve().parents[1]
_OUTPUT = _ROOT / "docs" / "api" / "index.md"
_SEARCH_PATHS = [str(_ROOT / "src")]
_AUTOREF = re.compile(r"\[`([^`]+)`\]\[([^\]]+)\]")
_SECTIONS = (
    ("Core types & spaces", ("aegon_robots.types", "aegon_robots.spaces")),
    (
        "Policy & embodiment",
        ("aegon_robots.policy", "aegon_robots.embodiment"),
    ),
    ("User configuration", ("aegon_robots.defaults",)),
    (
        "Tasks & scenes",
        ("aegon_robots.scene", "aegon_robots.task", "aegon_robots.taskgen"),
    ),
    ("Scoring", ("aegon_robots.scorer", "aegon_robots.grader")),
    (
        "Rollout, controllers & safety",
        (
            "aegon_robots.rollout",
            "aegon_robots.controller",
            "aegon_robots.approver",
            "aegon_robots.frames",
            "aegon_robots.transcript",
        ),
    ),
    (
        "Compatibility & errors",
        ("aegon_robots.compat", "aegon_robots.errors"),
    ),
    ("Adapter conformance", ("aegon_robots.conformance",)),
    ("Evaluation & logs", ("aegon_robots.eval", "aegon_robots.log")),
    (
        "Logging sinks",
        (
            "aegon_robots.logging.sink",
            "aegon_robots.logging.json_log",
            "aegon_robots.logging.live_log",
            "aegon_robots.logging.rerun_sink",
        ),
    ),
    ("Registry & CLI", ("aegon_robots.registry", "aegon_robots.cli")),
    (
        "Mock world",
        ("aegon_robots.mock.cubepick", "aegon_robots.mock.policies"),
    ),
)
_PREAMBLE = """Generated automatically from the source docstrings. The public,
stability-guaranteed surface is everything exported by `aegon_robots.__all__`
(`eval`, `eval_set`, `read_eval_log`, `EvalLog` and the other log dataclasses);
the sections below document the full framework."""


def _load_modules() -> dict[str, Module]:
    modules: dict[str, Module] = {}
    for _section, module_names in _SECTIONS:
        for module_name in module_names:
            loaded = load(module_name, search_paths=_SEARCH_PATHS)
            if not isinstance(loaded, Module):
                raise TypeError(f"{module_name} did not resolve to a module")
            modules[module_name] = loaded
    return modules


def _public_members(module: Module) -> list[Object]:
    members = [
        member
        for name, member in module.members.items()
        if not name.startswith("_") and isinstance(member, Object) and member.parent is module
    ]
    if not members:
        raise RuntimeError(f"module {module.path} yielded zero public members")
    return members


def _signature(member: Object) -> str:
    if isinstance(member, Function):
        return f"def {member.signature()}:"
    if isinstance(member, Class):
        initializer = member.members.get("__init__")
        if isinstance(initializer, Function):
            call = str(initializer.signature()).replace("__init__", member.name, 1)
            call = call.split(" -> ", maxsplit=1)[0]
            return f"class {call}:"
        bases = ", ".join(str(base) for base in member.bases)
        return f"class {member.name}({bases}):" if bases else f"class {member.name}:"
    if isinstance(member, Attribute):
        annotation = str(member.annotation) if member.annotation is not None else ""
        value = str(member.value) if member.value is not None else ""
        declaration = member.name
        if annotation:
            declaration += f": {annotation}"
        if value:
            declaration += f" = {value}"
        return declaration
    raise TypeError(f"unsupported public member type for {member.path}: {member.kind}")


def _rewrite_autorefs(text: str, documented_targets: set[str]) -> str:
    def replace(match: re.Match[str]) -> str:
        label, target = match.groups()
        if target in documented_targets:
            return f"[`{label}`](#{target})"
        return f"`{label}`"

    return _AUTOREF.sub(replace, text)


def _docstring(object_: Object, documented_targets: set[str]) -> str:
    if object_.docstring is None:
        return ""
    return _rewrite_autorefs(object_.docstring.value.strip(), documented_targets)


def _render(modules: dict[str, Module]) -> str:
    members_by_module = {
        module_name: _public_members(module) for module_name, module in modules.items()
    }
    documented_targets = {
        str(member.path) for members in members_by_module.values() for member in members
    }
    lines = ["# API reference", "", _PREAMBLE, ""]
    for section_name, module_names in _SECTIONS:
        lines.extend((f"## {section_name}", ""))
        for module_name in module_names:
            module = modules[module_name]
            lines.extend((f"### {module_name}", ""))
            module_docstring = _docstring(module, documented_targets)
            if module_docstring:
                lines.extend((module_docstring, ""))
            for member in members_by_module[module_name]:
                lines.extend(
                    (
                        f"#### {member.name} {{#{member.path}}}",
                        "",
                        "```python",
                        _signature(member),
                        "```",
                        "",
                    )
                )
                member_docstring = _docstring(member, documented_targets)
                if member_docstring:
                    lines.extend((member_docstring, ""))
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    """Write a complete API page atomically after every listed module validates."""
    try:
        output = _render(_load_modules())
    except Exception as error:
        print(f"API documentation generation failed: {error}", file=sys.stderr)
        return 1
    _OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    _OUTPUT.write_text(output, encoding="utf-8")
    print(f"Generated {_OUTPUT.relative_to(_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
