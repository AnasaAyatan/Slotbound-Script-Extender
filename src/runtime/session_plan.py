"""Read-only, deterministic manager-to-runtime handoff; never an authorization."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from src.core.packages import (ALLOWED_SUFFIXES, MAX_ENTRIES, MAX_ENTRY_BYTES,
                               MAX_UNPACKED_BYTES, _linked)
from src.core.plugin_manifest import effective_config
from src.core.resolve_mods import PLANNING_API_VERSION, resolve
from src.core.profiles import default_state_dir
from src.manager.controller import ERRORS, Manager, create_demo

MAX_SESSION_BYTES = 512 * 1024 * 1024
MAX_SESSION_ENTRIES = 20000
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10))}


class PlanError(ValueError):
    pass


def digest(value: object) -> str:
    raw = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                     allow_nan=False).encode("ascii")
    return hashlib.sha256(raw).hexdigest()


def stamp(s):
    return (s.st_dev, s.st_ino, s.st_mode, s.st_nlink, s.st_size, s.st_mtime_ns,
            s.st_ctime_ns)


def open_package_file(path: Path):
    # No write access. Refuse symlinks before opening, and use the OS-level
    # no-follow/nonblocking flags on systems which expose them.
    if _linked(path):
        raise PlanError("Linked package file")
    flags = (os.O_RDONLY | getattr(os, "O_BINARY", 0) |
             getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    descriptor = os.open(path, flags)
    try:
        return os.fdopen(descriptor, "rb")
    except BaseException:
        os.close(descriptor)
        raise


def checked_file_stat(stream, relative: str):
    info = os.fstat(stream.fileno())
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
            info.st_ino == 0 or info.st_size > MAX_ENTRY_BYTES):
        raise PlanError(f"Unsupported package file: {relative}")
    return info


def package_files(root: Path, budget: dict) -> list[dict]:
    """Hash bounded ordinary files, never interpret entrypoint contents."""
    result, seen = [], set()
    total = 0
    stack = [(root, (root.name,))]
    while stack:
        directory, prefix = stack.pop()
        if _linked(directory) or not directory.is_dir():
            raise PlanError("Linked or missing package directory")
        for entry in directory.iterdir():
            parts = (*prefix, entry.name)
            relative = "/".join(parts)
            name = entry.name
            if (len(parts) > 16 or len(relative) > 240 or
                    not re.fullmatch(r"[A-Za-z0-9_. -]+", name) or
                    name.startswith(" ") or name.endswith((" ", ".")) or
                    name.split(".")[0].upper() in RESERVED or _linked(entry)):
                raise PlanError(f"Unsafe package entry: {relative}")
            folded = relative.casefold()
            if folded in seen:
                raise PlanError(f"Case-colliding package entry: {relative}")
            seen.add(folded)
            budget["entries"] += 1
            if len(seen) > MAX_ENTRIES or budget["entries"] > MAX_SESSION_ENTRIES:
                raise PlanError("Package/session entry limit exceeded")
            # Path metadata is used only for enumeration/type classification.
            # Windows path stat and handle fstat can report different metadata
            # for the same file. Compare handle observations to handle
            # observations instead; keep the original open while reopening.
            info = entry.stat()
            if stat.S_ISDIR(info.st_mode):
                result.append({"path": "/".join(parts[1:]), "kind": "directory"})
                stack.append((entry, parts))
                continue
            if (not stat.S_ISREG(info.st_mode) or
                    entry.suffix.lower() not in ALLOWED_SUFFIXES):
                raise PlanError(f"Unsupported package file: {relative}")
            h = hashlib.sha256()
            count = 0
            with open_package_file(entry) as stream:
                before = checked_file_stat(stream, relative)
                total += before.st_size
                budget["bytes"] += before.st_size
                if total > MAX_UNPACKED_BYTES or budget["bytes"] > MAX_SESSION_BYTES:
                    raise PlanError("Package/session byte limit exceeded")
                while block := stream.read(1024 * 1024):
                    count += len(block)
                    if count > before.st_size:
                        raise PlanError(f"File grew during hashing: {relative}")
                    h.update(block)
                if count != before.st_size or stamp(checked_file_stat(stream, relative)) != stamp(before):
                    raise PlanError(f"File changed during hashing: {relative}")
                # Verify the name still resolves to the same ordinary file.
                # Reopen rather than compare heterogeneous stat providers.
                with open_package_file(entry) as verification:
                    if stamp(checked_file_stat(verification, relative)) != stamp(before):
                        raise PlanError(f"File changed during hashing: {relative}")
                if _linked(entry) or stamp(checked_file_stat(stream, relative)) != stamp(before):
                    raise PlanError(f"File changed during hashing: {relative}")
            result.append({"path": "/".join(parts[1:]), "kind": "file",
                           "bytes": count, "sha256": h.hexdigest()})
    return sorted(result, key=lambda item: item["path"])


def _snapshot(manager: Manager, game: dict) -> dict:
    if manager.profiles.lock.exists() or manager.packages.lock.exists():
        raise PlanError("SBSE state has an active or interrupted writer")
    profiles = manager.profiles.snapshot()
    installed = manager.packages.inventory()
    name = profiles["active_profile"]
    profile = profiles["profiles"][name]
    resolved = resolve(installed, profile["requested"], PLANNING_API_VERSION, game["build_id"])
    if resolved["errors"]:
        raise PlanError("; ".join(resolved["errors"]))
    budget = {"entries": 0, "bytes": 0}
    packages = []
    for mid in resolved["load_order"]:
        manifest = installed[mid]
        entries = package_files(manager.packages.mods / mid, budget)
        files = {item["path"] for item in entries if item["kind"] == "file"}
        if not {"mod.json", manifest.entrypoint} <= files:
            raise PlanError(f"Package changed or missing required files: {mid}")
        try:
            config = effective_config(manifest, profile["config"].get(mid, {}))
        except ValueError as exc:
            raise PlanError(str(exc)) from exc
        packages.append({"id": mid, "version": manifest.version_text,
                         "entrypoint": manifest.entrypoint,
                         "requires": sorted(manifest.requires),
                         "config": config,
                         "content_sha256": digest(entries), "entries": entries})
    if (manager.profiles.lock.exists() or manager.packages.lock.exists() or
            manager.profiles.snapshot() != profiles or manager.packages.inventory() != installed):
        raise PlanError("SBSE state changed during planning; close other manager windows and retry")
    return {"schema_version": 1, "api_version": PLANNING_API_VERSION,
            "game": game, "profile": name, "requested": resolved["requested"],
            "load_order": resolved["load_order"], "packages": packages,
            "runtime_allowed": False}


def prepare(manager: Manager, scan_game: bool = False, manifest: Path | None = None) -> dict:
    """Double observation for accidental change detection, not a security boundary."""
    def game_evidence():
        if not scan_game:
            return {"status": "not_checked", "build_id": None, "fingerprints": {}}
        report = manager.scan(manifest)
        if report["status"] != "baseline_match":
            raise PlanError("Game baseline not recognized: " + report["status"] +
                            " — " + report["reason"])
        return {key: report[key] for key in ("status", "build_id", "fingerprints")}
    game = game_evidence()
    first = _snapshot(manager, game)
    second = _snapshot(manager, game)
    if first != second or game_evidence() != game:
        raise PlanError("Game or SBSE state changed during handoff preparation")
    return {**first, "status": "prepared_not_authorized", "plan_sha256": digest(first),
            "blockers": ["No verified game-side adapter", "Offline session isolation unverified"]}


def summary(plan: dict) -> dict:
    return {**{key: value for key, value in plan.items() if key != "packages"},
            "packages": [{key: item[key] for key in ("id", "version", "content_sha256")}
                         for item in plan["packages"]]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--demo", action="store_true", help="New isolated synthetic package store")
    group.add_argument("--state-dir", type=Path, help="Existing dedicated SBSE package/profile state")
    group.add_argument("--default-state", action="store_true", help="Use the default SBSE state directory")
    parser.add_argument("--scan-game", action="store_true", help="Require a recognized on-disk game baseline")
    parser.add_argument("--manifest", type=Path, help="Explicit Steam manifest, requires --scan-game")
    parser.add_argument("--details", action="store_true", help="Include local package paths and config values; keep private")
    parser.add_argument("--expect", help="Reject a changed plan SHA-256")
    args = parser.parse_args()
    if args.manifest and not args.scan_game:
        parser.error("--manifest requires --scan-game")
    if args.expect and not re.fullmatch(r"[0-9a-f]{64}", args.expect):
        parser.error("--expect requires a lowercase 64-character SHA-256")
    try:
        manager = create_demo()[0] if args.demo else Manager(args.state_dir or default_state_dir())
        plan = prepare(manager, args.scan_game, args.manifest)
        if args.expect and args.expect != plan["plan_sha256"]:
            raise PlanError("Plan SHA-256 changed; review the current package/profile state")
        print(json.dumps(plan if args.details else summary(plan), indent=2, ensure_ascii=True))
        return 0
    except ERRORS as exc:
        print(json.dumps({"status": "plan_blocked", "runtime_allowed": False,
                          "error": str(exc)}, indent=2, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
