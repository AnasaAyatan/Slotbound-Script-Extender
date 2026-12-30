"""Build a mock-session descriptor from existing manifest planning, never execute mods."""
from __future__ import annotations

from pathlib import Path

from src.core.plugin_manifest import read_mods, effective_config
from src.core.resolve_mods import PLANNING_API_VERSION, resolve

ROOT = Path(__file__).resolve().parents[2]
# Only original checked-in fixtures can be used by the developer harness.
TRUSTED_IDS = frozenset({"example.core", "example.hello"})


def example_plan(requested: list[str], config: dict | None = None) -> dict:
    installed = read_mods(ROOT / "examples" / "mods")
    result = resolve(installed, requested, PLANNING_API_VERSION)
    unknown = set(result["load_order"]) - TRUSTED_IDS
    if unknown:
        result["errors"].append("No trusted mock module for: " + ", ".join(sorted(unknown)))
    if result["errors"]:
        return {**result, "status": "plan_blocked", "load_order": [], "plugins": []}
    settings = config or {}
    try:
        plugins = [
            {"id": mid, "requires": sorted(installed[mid].requires),
             "config": effective_config(installed[mid], settings.get(mid, {}))}
            for mid in result["load_order"]
        ]
    except ValueError as exc:
        return {**result, "status": "plan_blocked", "errors": [str(exc)], "load_order": [], "plugins": []}
    return {**result, "plugins": plugins}
