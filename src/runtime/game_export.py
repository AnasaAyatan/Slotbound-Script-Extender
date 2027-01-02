"""Export a reviewed manager profile as a self-contained SBSE Lua add-on."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

from src.core.packages import _linked
from src.core.profiles import default_state_dir
from src.manager.controller import ERRORS, Manager
from src.runtime.package_runner import ROOT, review
from src.runtime.session_plan import PlanError

MODULES = ("runtime/sbse_runtime", "runtime/package_host", "runtime/game_session",
           "ui/game_menu", "runtime/love_game", "runtime/slotbound_addon")
STARTER = "sbse.provisions"
METRICS = "sbse.run-metrics"
QUARTERMASTER = "sbse.quartermaster"
CHEATS = "sbse.cheats"


def add_example(manager: Manager, mid: str) -> None:
    if mid not in (STARTER, METRICS, QUARTERMASTER, CHEATS):
        raise PlanError("Unknown in-game example")
    source = ROOT / "examples" / "game" / mid
    if mid in manager.packages.inventory():
        for name in ("mod.json", "main.lua"):
            existing = manager.packages.mods / mid / name
            if _linked(existing) or existing.read_bytes() != (source / name).read_bytes():
                raise PlanError(f"Existing {mid} differs from the example. Review it under Mods.")
    else:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / (mid + ".zip")
            with zipfile.ZipFile(path, "x") as z:
                for name in ("mod.json", "main.lua"):
                    z.write(source / name, mid + "/" + name)
            manager.install(path)
    manager.request(mid, True, manager.profiles.snapshot()["active_profile"])


def add_starter(manager: Manager) -> None:
    add_example(manager, STARTER)


def add_metrics(manager: Manager) -> None:
    add_example(manager, METRICS)


def add_quartermaster(manager: Manager) -> None:
    add_example(manager, QUARTERMASTER)


def add_cheats(manager: Manager) -> None:
    add_example(manager, CHEATS)


def literal(value):
    """Serialize data as Lua 5.1 literals. Only the package host compiles entrypoints."""
    if type(value) is str:
        def escape(match):
            return "\\" + str(ord(match.group())).zfill(3)
        return '"' + re.sub(r'["\\\x00-\x1f\x7f]', escape, value) + '"'
    if type(value) in (bool, int, float):
        return json.dumps(value, allow_nan=False)
    if type(value) is list:
        return "{" + ",".join(map(literal, value)) + "}"
    if type(value) is dict:
        return "{" + ",".join("[" + literal(k) + "]=" + literal(value[k]) for k in sorted(value)) + "}"
    raise PlanError("Unsupported Lua value")


def bundle(manager: Manager):
    summary, payload = review(manager, "luajit21")
    if len(payload["packages"]) > 32:
        raise PlanError("Select at most 32 packages including dependencies")
    for p, row in zip(payload["packages"], summary["packages"], strict=True):
        p["version"] = row["version"]
        p["setting"] = "mod_" + hashlib.sha256(p["id"].encode()).hexdigest()[:24]
    lines = [
        "-- SBSE 0.3.0-preview.2 / trusted in-game profile",
        "local modules = {}",
        "local function require(name) return assert(modules[name], 'Unknown SBSE module') end",
    ]
    for name in MODULES:
        source = (ROOT / "src" / (name + ".lua")).read_text(encoding="utf-8-sig")
        lines.extend([f'modules["{name.split("/")[-1]}"] = (function()', source, 'end)()'])
    lines.extend(["return modules.slotbound_addon(" + literal(summary["profile"]) + ",",
                  literal(payload["packages"]) + ",", literal(payload["plan_sha256"]) + ")", ""])
    body = "\n".join(lines).encode("utf-8")
    if len(body) > 8 * 1024 * 1024:
        raise PlanError("Export exceeds 8 MiB")
    return {"target": "slotbound_lua_addon_v1", "profile": summary["profile"],
            "packages": summary["packages"], "sha256": hashlib.sha256(body).hexdigest(),
            "warning": "Contains executable Lua and profile settings. Keep private and use trusted mods only."}, body


def write(manager: Manager, output: Path, expected: str) -> dict:
    report, body = bundle(manager)
    if expected != report["sha256"]:
        raise PlanError("Profile, packages or exporter changed. Review the new export.")
    if output.name != "sbse.lua":
        raise PlanError("Choose a folder for sbse.lua")
    if ".." in output.parts:
        raise PlanError("Select a direct path without parent traversal")
    for folder in output.absolute().parents:
        if (_linked(folder) or folder.name.lower() in ("slotbound_full", "slotbound_mods", "sbse_dev") or
                (folder / "Slotbound.exe").exists() or
                (folder / "Slotbound.dat").exists() or (folder / "save_fallback.dat").exists()
                or (folder / "mod.json").is_file()):
            raise PlanError("Export outside game, save and package folders")
    if output.resolve().is_relative_to(manager.root.resolve()):
        raise PlanError("Export outside the SBSE store")
    # Never clobber another profile or publish a partially written Lua entrypoint.
    if output.exists() or _linked(output):
        raise PlanError("sbse.lua exists. Choose a new folder.")
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".sbse-") as tmp:
        staged = Path(tmp) / "profile.tmp"
        staged.write_bytes(body)
        os.link(staged, output)
    return dict(report, output=str(output), status="exported")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--starter", action="store_true", help="Field provisions in a temporary profile")
    choice.add_argument("--profile", action="store_true", help="Active manager profile")
    parser.add_argument("--output", type=Path, help="New sbse.lua file in an existing folder")
    parser.add_argument("--expect", help="Reviewed export SHA-256 for --profile")
    args = parser.parse_args()
    if args.profile and bool(args.output) != bool(args.expect):
        parser.error("Review --profile first, then supply both --output and --expect")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            manager = Manager(Path(tmp) / "state" if args.starter else default_state_dir())
            if args.starter:
                add_starter(manager)
            report, _ = bundle(manager)
            if args.output:
                report = write(manager, args.output, args.expect or report["sha256"])
            print(json.dumps(report, indent=2))
            return 0
    except ERRORS as exc:
        print("Export refused. " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
