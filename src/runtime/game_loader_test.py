"""Exercise the host loader on an independent interpreter, never inside Steam."""
from __future__ import annotations

import argparse
import ctypes
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from src.compatibility import check
from src.manager.controller import Manager
from src.runtime import abi_probe, game_export

ROOT = Path(__file__).resolve().parents[2]
BUILD = "27477013"


def test_chunk():
    """Only run the checked-in starter. Never read the user's mod selection."""
    with TemporaryDirectory(prefix="SBSE-starter-") as tmp:
        manager = Manager(Path(tmp) / "store")
        game_export.add_starter(manager)
        review, profile = game_export.bundle(manager)
    loader = (ROOT / "sdk/slotbound/sbse_loader.lua").read_text(encoding="utf-8-sig")
    scenario = (ROOT / "tests/lua/test_game_loader.lua").read_text(encoding="utf-8-sig")
    if len(profile) > 100_000 or len(loader) + len(scenario) > 32_000:
        raise ValueError("Test material exceeded its size limit")
    digest = sha256(profile).hexdigest()
    if digest != review["sha256"] or [p["id"] for p in review["packages"]] != [game_export.STARTER]:
        raise ValueError("Unexpected starter profile")
    args = ",\n".join(game_export.literal(s) for s in (loader, profile.decode("utf-8"), digest))
    code = "local run=(function()\n" + scenario + "\nend)()\nassert(run(" + args + "))\n"
    return code.encode("utf-8"), digest


def result(mode, digest):
    return {"status": "independent_loader_passed", "mode": mode, "starter_sha256": digest,
            "simulated": {"waves": 1, "spins": 3, "items_used": 2, "menu": "F10", "unloaded": True},
            "game_launched": False, "game_process_attached": False, "runtime_allowed": False,
            "in_game_execution_verified": False}


def selftest():
    vendor = ROOT / "vendor"
    if vendor.is_dir():
        sys.path.insert(0, str(vendor))
    from lupa.lua51 import LuaRuntime
    code, digest = test_chunk()
    LuaRuntime(register_eval=False, register_builtins=False).execute(code)
    return result("fixture_lua51", digest)


def native_worker(manifest: Path):
    baseline, dll = abi_probe.preflight(manifest)
    if baseline["build_id"] != BUILD:
        raise ValueError("No loader test for this build")
    code, digest = test_chunk()
    # The native diagnostic checks the return values and stack. Only the
    # verified, locally installed Lua library is opened in this child process.
    code += b'return _VERSION, jit.version, jit.arch, jit.os, tostring(jit.version_num), "SBSE_ABI_OK"'
    if check.sha256_file(dll) != baseline["fingerprints"][abi_probe.DLL]:
        raise ValueError("Lua library changed before the test")
    lib = ctypes.CDLL(str(dll), winmode=abi_probe.LOAD_LIBRARY_SEARCH_SYSTEM32)
    report = abi_probe.execute_diagnostic(lib, code)
    after, same = abi_probe.preflight(manifest)
    if same != dll or baseline != after:
        raise ValueError("Installation changed during the test")
    return {**result("installed_lua_independent", digest),
            "build_id": BUILD, "build_status": baseline["status"],
            "lua_version": report["lua_version"], "jit_version": report["jit_version"],
            "stack_balanced": report["stack_balanced"],
            "steam_game_loader": "no_verified_startup_call",
            "next_step": "A mod-enabled game build must call the Lua loader during startup."}


def run(manifest: Path | None):
    if not abi_probe.platform_supported():
        raise ValueError("Use Windows x64 Python")
    found = [manifest] if manifest else check.discover_manifests(check.registered_steam_roots())
    if len(found) != 1:
        raise ValueError("No unique Slotbound Steam manifest. Specify -Manifest.")
    base = check.inspect(found[0])
    if base["status"] != "baseline_match" or base["build_id"] != BUILD:
        return {"status": "installation_needs_review", "build_id": base.get("build_id"),
                "build_status": base["status"], "game_launched": False, "runtime_allowed": False,
                "in_game_execution_verified": False}
    with TemporaryDirectory(prefix="SBSE-test-") as tmp:
        done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/test_loader.py"),
                               "--native-worker", str(found[0].resolve(strict=True))],
                              cwd=tmp, capture_output=True, timeout=90, check=False)
    if not done.stdout or len(done.stdout) > 32768:
        raise ValueError(f"No usable worker report (exit {done.returncode})")
    report = json.loads(done.stdout)
    if not isinstance(report, dict):
        raise ValueError("Invalid worker report")
    if done.returncode:
        raise ValueError(report.get("reason", "Lua loader test failed"))
    if not (report.get("mode") == "installed_lua_independent" and
            report.get("status") == "independent_loader_passed" and
            report.get("build_id") == BUILD and report.get("stack_balanced") is True and
            all(report.get(key) is False for key in ("game_launched", "game_process_attached",
                                                     "in_game_execution_verified", "runtime_allowed"))):
        raise ValueError("Incomplete worker evidence")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group()
    args.add_argument("--manifest", type=Path)
    args.add_argument("--self-test", action="store_true")
    args.add_argument("--native-worker", type=Path, help=argparse.SUPPRESS)
    options = parser.parse_args()
    try:
        if options.self_test:
            report = selftest()
        elif options.native_worker:
            report = native_worker(options.native_worker)
        else:
            report = run(options.manifest)
    except subprocess.TimeoutExpired:
        report = {"status": "test_failed", "reason": "Independent Lua test timed out"}
    except (ImportError, ValueError, RuntimeError, OSError, TypeError, AttributeError) as exc:
        report = {"status": "test_failed", "reason": str(exc)[:300]}
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "independent_loader_passed" else 2
