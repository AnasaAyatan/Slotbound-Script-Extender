"""Review and execute installed SBSE Lua entrypoints in a separate test process.

No game, native DLL, Steam session, game save, or actual gameplay is loaded.
Only run code you trust. This is not a security sandbox.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

from src.core.packages import _linked
from src.core.profiles import default_state_dir
from src.manager.controller import ERRORS, Manager
from src.runtime.session_plan import (PlanError, checked_file_stat, digest,
                                      open_package_file, prepare, stamp)

ROOT = Path(__file__).resolve().parents[2]
MAX_SOURCE = 256 * 1024
MAX_INPUT = 8 * 1024 * 1024
MAX_PACKAGES = 128
TIMEOUT = 20
EXAMPLES = ("sbse.example-core", "sbse.example-hello")


def plain(value, depth=0, budget=None):
    """Reject config values that Lua 5.1 cannot represent faithfully."""
    if budget is None:
        budget = [10000]
    budget[0] -= 1
    if depth > 16 or budget[0] < 0:
        raise PlanError("Configuration exceeds Lua data limits")
    if type(value) in (str, bool):
        return value
    if type(value) is int and abs(value) <= 2**53-1:
        return value
    if type(value) is float and math.isfinite(value):
        return value
    if isinstance(value, list):
        return [plain(v, depth+1, budget) for v in value]
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        return {k: plain(v, depth+1, budget) for k, v in value.items()}
    raise PlanError("Configuration contains null or a number outside the Lua data contract")


def read_source(root: Path, item: dict) -> str:
    # Entry names and hashes originated in the existing validated session plan.
    path = root / item["id"]
    parts = item["entrypoint"].split("/")
    expected = next(e for e in item["entries"] if e["path"] == item["entrypoint"])
    if expected["kind"] != "file" or not 0 < expected["bytes"] <= MAX_SOURCE:
        raise PlanError("Entrypoint must be nonempty and at most 256 KiB")
    for part in parts:
        if _linked(path):
            raise PlanError("Linked entrypoint parent")
        path = path / part
    if not path.resolve().is_relative_to(root.resolve()):
        raise PlanError("Entrypoint outside SBSE store")
    with open_package_file(path) as stream:
        before = checked_file_stat(stream, item["entrypoint"])
        raw = stream.read(MAX_SOURCE + 1)
        if stamp(checked_file_stat(stream, item["entrypoint"])) != stamp(before):
            raise PlanError("Entrypoint changed while reading")
    if len(raw) != expected["bytes"] or hashlib.sha256(raw).hexdigest() != expected["sha256"]:
        raise PlanError("Entrypoint changed since plan")
    if b"\x00" in raw or raw.startswith(b"\x1b"):
        raise PlanError("Binary Lua entrypoints are not supported")
    return raw.decode("utf-8-sig")


def review(manager: Manager, engine: str, *, scan_game: bool = False,
           manifest: Path | None = None) -> tuple[dict, dict]:
    if engine not in ("lua51", "luajit21"):
        raise PlanError("Unsupported independent Lua engine")
    plan = prepare(manager, scan_game=scan_game, manifest=manifest)
    if len(plan["packages"]) > MAX_PACKAGES or not plan["packages"]:
        raise PlanError("Select between 1 and 128 compatible packages")
    packages = []
    summaries = []
    for item in plan["packages"]:
        source = read_source(manager.packages.mods, item)
        packages.append({"id": item["id"], "requires": item["requires"],
                         "config": plain(item["config"]), "source": source})
        summaries.append({key: item[key] for key in ("id", "version", "entrypoint", "content_sha256")})
    if prepare(manager, scan_game=scan_game, manifest=manifest) != plan:
        raise PlanError("Package or profile changed during review")
    payload = {"engine": engine, "packages": packages, "plan_sha256": plan["plan_sha256"]}
    approval = digest(payload)
    encoded = json.dumps(payload, ensure_ascii=True, allow_nan=False)
    if len(encoded.encode("ascii")) > MAX_INPUT:
        raise PlanError("Entrypoint snapshot exceeds 8 MiB")
    return ({"status": "review_required", "mode": "standalone", "game_loaded": False,
             "runtime_allowed": False, "profile": plan["profile"], "load_order": plan["load_order"],
             "packages": summaries, "engine": engine, "approval_sha256": approval,
             "warning": "Only approve Lua code you trust; this is not a security sandbox."}, payload)


def create_examples(root: Path) -> Manager:
    manager = Manager(root / "state")
    for mid in EXAMPLES:
        source = ROOT / "examples" / "runtime_mods" / mid
        archive = root / (mid + ".zip")
        with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as z:
            for name in ("mod.json", "main.lua"):
                z.write(source / name, f"{mid}/{name}")
        manager.install(archive)
    manager.request(EXAMPLES[-1], True, "default")
    return manager


def execute_snapshot(payload: dict, expected: str) -> dict:
    """Execute a reviewed immutable snapshot in a child process, not the manager."""
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or digest(payload) != expected:
        raise PlanError("Approval digest does not match; review the plan again")
    raw = json.dumps(payload, ensure_ascii=True, allow_nan=False)
    if len(raw.encode("ascii")) > MAX_INPUT:
        raise PlanError("Entrypoint snapshot exceeds 8 MiB")
    try:
        with TemporaryDirectory(prefix="SBSE-runtime-test-") as work:
            result = subprocess.run(
                [sys.executable, "-I", str(ROOT / "src/runtime/package_worker.py")],
                input=raw, encoding="utf-8", capture_output=True, cwd=work,
                timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired as exc:
        raise PlanError("Independent Lua process timed out and was stopped") from exc
    if result.returncode != 0:
        raise PlanError("Independent Lua process failed; use the pinned Lupa development dependency")
    if len(result.stdout) > 4 * 1024 * 1024:
        raise PlanError("Independent Lua report exceeds output limit")
    try:
        report = json.loads(result.stdout)
    except (ValueError, UnicodeError) as exc:
        raise PlanError("Independent Lua process returned an invalid report") from exc
    expected_ids = [item["id"] for item in payload["packages"]]
    if (not isinstance(report, dict) or report.get("mode") != "standalone"
            or report.get("runtime_allowed") is not False or report.get("phase") != "stopped"
            or [p["id"] for p in report.get("plugins", [])] != expected_ids):
        raise PlanError("Independent Lua process returned an inconsistent lifecycle report")
    statuses = {p["status"] for p in report["plugins"]}
    if not statuses <= {"stopped", "failed", "blocked"}:
        raise PlanError("Unexpected plugin lifecycle status")
    return {**report, "status": "package_execution_passed" if statuses == {"stopped"}
            and not any(e["level"] == "error" for e in report["logs"]) else "package_execution_failed",
            "game_loaded": False, "approval_sha256": expected, "engine": payload["engine"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--examples", action="store_true", help="Fresh original executable example ZIPs")
    group.add_argument("--state-dir", type=Path, help="Existing dedicated SBSE store")
    group.add_argument("--default-state", action="store_true")
    parser.add_argument("--engine", choices=["lua51", "luajit21"], default="luajit21")
    parser.add_argument("--execute", action="store_true", help="Explicitly execute trusted code")
    parser.add_argument("--expect", help="Exact approval_sha256 from the review")
    args = parser.parse_args()
    if args.execute != bool(args.expect):
        parser.error("--execute and --expect must be supplied together")
    try:
        with TemporaryDirectory(prefix="SBSE-examples-") as root:
            manager = create_examples(Path(root)) if args.examples else Manager(args.state_dir or default_state_dir())
            report, payload = review(manager, args.engine)
            if args.execute:
                report = execute_snapshot(payload, args.expect)
            print(json.dumps(report, indent=2, ensure_ascii=True))
            return 0 if report["status"] in ("review_required", "package_execution_passed") else 2
    except ERRORS + (StopIteration, KeyError, TypeError) as exc:
        print(json.dumps({"status": "package_execution_refused", "runtime_allowed": False,
                          "game_loaded": False, "reason": str(exc)}, ensure_ascii=True, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
