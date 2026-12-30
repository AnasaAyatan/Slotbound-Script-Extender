"""Read-only deterministic dependency planner for the future SBSE runtime."""
from __future__ import annotations

import argparse
import heapq
import json
from pathlib import Path
import re
import sys

from .plugin_manifest import Manifest, ManifestError, read_mods, version

PLANNING_API_VERSION = "0.1.0"


def resolve(installed: dict[str, Manifest], requested: list[str], api_version: str,
            game_build: str | None = None) -> dict:
    """Determine the dependency closure, conflicts and order without enabling mods."""
    api = version(api_version)
    if game_build is not None and not re.fullmatch(r"[0-9]{1,20}", game_build):
        raise ManifestError("Game build must be a numeric Steam Build ID")
    errors: set[str] = set()
    selected: set[str] = set()
    explicit = set(requested)
    pending = sorted(explicit, reverse=True)
    while pending:
        mod = pending.pop()
        if mod in selected:
            continue
        manifest = installed.get(mod)
        if manifest is None:
            errors.add(f"Missing mod: {mod}")
            continue
        selected.add(mod)
        if not manifest.requires_sbse.accepts(api):
            errors.add(f"{mod} requires SBSE {manifest.requires_sbse.text}; planning API is {api_version}")
        if manifest.game_builds and game_build not in manifest.game_builds:
            errors.add(f"{mod} requires one of builds {', '.join(manifest.game_builds)}; observed {game_build or 'unknown'}")
        for dep, constraint in sorted(manifest.requires.items()):
            target = installed.get(dep)
            if target is None:
                errors.add(f"{mod} requires missing dependency {dep} {constraint.text}")
            else:
                if not constraint.accepts(target.version):
                    errors.add(f"{mod} requires {dep} {constraint.text}; installed {target.version_text}")
                if dep not in selected:
                    pending.append(dep)

    edges = {mid: set() for mid in selected}
    incoming = {mid: 0 for mid in selected}
    for mid in sorted(selected):
        manifest = installed[mid]
        for other, constraint in sorted(manifest.conflicts.items()):
            if other in selected and constraint.accepts(installed[other].version):
                errors.add(f"{mid} conflicts with {other} {installed[other].version_text} ({constraint.text})")
        for before in set(manifest.requires) | set(manifest.load_after):
            if before in selected and mid not in edges[before]:
                edges[before].add(mid)
                incoming[mid] += 1

    ready = [mid for mid in selected if incoming[mid] == 0]
    heapq.heapify(ready)
    order: list[str] = []
    while ready:
        mid = heapq.heappop(ready)
        order.append(mid)
        for after in sorted(edges[mid]):
            incoming[after] -= 1
            if incoming[after] == 0:
                heapq.heappush(ready, after)
    if len(order) != len(selected):
        errors.add("Dependency/load-order cycle blocks: " + ", ".join(sorted(selected - set(order))))

    return {
        "status": "plan_blocked" if errors else "plan_valid",
        "planning_api_version": api_version,
        "game_build": game_build,
        "requested": sorted(explicit),
        "auto_included": sorted(selected - explicit),
        "load_order": [] if errors else order,
        "errors": sorted(errors),
        "runtime_allowed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mods-dir", type=Path, required=True)
    parser.add_argument("--enable", action="append", default=[], metavar="MOD_ID",
                        help="Request a mod in the proposed plan; repeat for multiple IDs")
    parser.add_argument("--all", action="store_true", help="Plan all discovered packages, without enabling them")
    parser.add_argument("--api-version", default=PLANNING_API_VERSION)
    parser.add_argument("--game-build", help="Observed Steam Build ID for package constraints")
    args = parser.parse_args()
    if args.all and args.enable:
        parser.error("Choose either --all or one or more --enable options")
    try:
        installed = read_mods(args.mods_dir)
        requested = sorted(installed) if args.all else args.enable
        result = resolve(installed, requested, args.api_version, args.game_build)
    except (OSError, ManifestError, RuntimeError) as error:
        result = {"status": "plan_blocked", "load_order": [], "runtime_allowed": False,
                  "errors": [str(error)]}
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "plan_valid" else 2


if __name__ == "__main__":
    sys.exit(main())
