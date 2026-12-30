"""Test the audited Lua DLL in an independent Windows process, not in Slotbound."""
from __future__ import annotations

import argparse
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

from src.compatibility import check
from src.compatibility.pe_metadata import inspect_pe
from src.compatibility.probe import linked, ordinary_file

ROOT = Path(__file__).resolve().parents[2]
MAX_SOURCE = 128 * 1024
MAX_REPORT = 32 * 1024
TIMEOUT = 120
DLL = "lua51.dll"
# Fully qualified DLL path; resolve dependencies only from System32 or already
# loaded modules, not the game directory, working directory or user PATH.
LOAD_LIBRARY_SEARCH_SYSTEM32 = 0x00000800

LIBRARIES = ("luaopen_base", "luaopen_table", "luaopen_string", "luaopen_math", "luaopen_jit")
SMOKE = r"""
local Runtime = (function()
-- SBSE_RUNTIME_SOURCE
end)()
local count = 0
local host = Runtime.new({mode = "mock", state = {wave = 0}})
host.register({id = "abi.diagnostic", module = {
    on_load = function(api)
        assert(api.version == "0.1.0")
        api.subscribe("wave.started", function(payload)
            assert(payload.number == 1)
            count = count + 1
        end)
    end,
    on_unload = function(api) count = count + 1 end
}})
host.start()
host.set_state({wave = 1})
host.emit("wave.started", {number = 1})
host.stop()
local report = host.report()
assert(count == 2 and report.phase == "stopped")
assert(report.runtime_allowed == false and report.plugins[1].status == "stopped")
assert(#report.logs == 0)
assert(_VERSION == "Lua 5.1" and type(jit) == "table")
return _VERSION, jit.version, jit.arch, jit.os, tostring(jit.version_num), "SBSE_ABI_OK"
"""


class ProbeError(ValueError):
    pass


def platform_supported() -> bool:
    return os.name == "nt" and c.sizeof(c.c_void_p) == 8 and platform.machine().lower() in ("amd64", "x86_64")


def preflight(manifest: Path) -> tuple[dict, Path]:
    if not platform_supported():
        raise ProbeError("Requires native Windows x64 Python")
    baseline = check.inspect(manifest)
    if baseline.get("status") != "baseline_match":
        raise ProbeError(f"Unrecognized game baseline: {baseline.get('status')}")
    directory = Path(baseline["game_directory"])
    if any(linked(p) for p in (directory, *directory.parents)):
        raise ProbeError("Linked installation path refused")
    dll = ordinary_file(directory, DLL)
    metadata = inspect_pe(dll)
    if (metadata.get("machine"), metadata.get("format"), metadata.get("kind")) != ("x64", "PE32+", "dll"):
        raise ProbeError("Expected a Windows x64 Lua DLL")
    api = metadata.get("public_api_exports", {})
    if not all(api.get(name) for name in ("luaL_newstate", "luaL_loadbuffer", "lua_pcall",
                                         "lua_gettop", "lua_settop", "lua_close",
                                         "lua_pushcclosure", "luaopen_jit")):
        raise ProbeError("Missing required public Lua C API exports")
    imports = metadata.get("imported_modules", [])
    if {"love.dll", "steam_api64.dll", "slotbound.exe"} & {name.lower() for name in imports}:
        raise ProbeError("Lua DLL directly depends on the game or Steam")
    if check.sha256_file(dll) != baseline["fingerprints"][DLL]:
        raise ProbeError("Lua DLL changed after baseline inspection")
    return baseline, dll


def binding(lib, name, result_type, *args):
    fn = getattr(lib, name)
    fn.restype = result_type
    fn.argtypes = list(args)
    return fn


def smoke_source() -> tuple[bytes, str]:
    source_path = ROOT / "src/runtime/sbse_runtime.lua"
    with source_path.open("rb") as stream:
        source = stream.read(MAX_SOURCE + 1)
    if len(source) > MAX_SOURCE:
        raise ProbeError("SDK source exceeds diagnostic limit")
    text = source.decode("utf-8-sig")
    return SMOKE.replace("-- SBSE_RUNTIME_SOURCE", text).encode("utf-8"), hashlib.sha256(source).hexdigest()


def execute_diagnostic(lib, source: bytes) -> dict:
    """Own one fresh Lua state; do not evaluate package entrypoints or game code."""
    state_t = c.c_void_p
    int_t = c.c_int
    newstate = binding(lib, "luaL_newstate", state_t)
    close = binding(lib, "lua_close", None, state_t)
    top = binding(lib, "lua_gettop", int_t, state_t)
    settop = binding(lib, "lua_settop", None, state_t, int_t)
    push = binding(lib, "lua_pushcclosure", None, state_t, c.c_void_p, int_t)
    load = binding(lib, "luaL_loadbuffer", int_t, state_t, c.c_char_p, c.c_size_t, c.c_char_p)
    call = binding(lib, "lua_pcall", int_t, state_t, int_t, int_t, int_t)
    typ = binding(lib, "lua_type", int_t, state_t, int_t)
    tostr = binding(lib, "lua_tolstring", c.c_void_p, state_t, int_t, c.POINTER(c.c_size_t))
    libraries = [c.cast(binding(lib, name, int_t, state_t), c.c_void_p) for name in LIBRARIES]

    state = newstate()
    if not state:
        raise ProbeError("Lua state allocation failed")
    def text_at(index):
        if typ(state, index) != 4:  # LUA_TSTRING
            raise ProbeError("Diagnostic result is not a string")
        length = c.c_size_t()
        ptr = tostr(state, index, c.byref(length))
        if not ptr or length.value > 2048:
            raise ProbeError("Invalid or oversized diagnostic string")
        return c.string_at(ptr, length.value).decode("utf-8", errors="replace")
    try:
        if top(state) != 0:
            raise ProbeError("Unexpected initial Lua stack")
        # Open only the required standard libraries, through protected calls.
        # No package loader, file I/O, OS, debug or FFI library is opened here.
        for opener in libraries:
            push(state, opener, 0)
            if call(state, 0, 0, 0) != 0 or top(state) != 0:
                raise ProbeError("Lua standard library initialization failed")
        if load(state, source, len(source), b"=sbse-fixed-abi-diagnostic") != 0:
            raise ProbeError("Original diagnostic failed to compile")
        if call(state, 0, 6, 0) != 0:
            reason = text_at(-1) if typ(state, -1) == 4 else "non-string error"
            raise ProbeError(f"Original diagnostic failed: {reason}")
        if top(state) != 6:
            raise ProbeError("Unexpected diagnostic stack result count")
        version, jit, arch, operating, number, marker = [text_at(i) for i in range(1, 7)]
        if (version != "Lua 5.1" or not re.fullmatch(r"LuaJIT [0-9A-Za-z.+_ -]{1,100}", jit) or
                arch != "x64" or operating != "Windows" or not number.isdecimal() or marker != "SBSE_ABI_OK"):
            raise ProbeError("Unexpected interpreter identity or SDK result")
        settop(state, 0)
        if top(state) != 0:
            raise ProbeError("Lua stack cleanup failed")
        return {"lua_version": version, "jit_version": jit, "jit_version_num": int(number),
                "jit_arch": arch, "jit_os": operating, "sdk_lifecycle": "passed",
                "stack_balanced": True}
    finally:
        close(state)


def denied(reason: str) -> dict:
    return {"status": "abi_probe_blocked", "runtime_allowed": False,
            "game_launched": False, "game_process_attached": False, "reason": reason}


def worker(manifest: Path) -> dict:
    baseline, dll = preflight(manifest)
    source, sdk_hash = smoke_source()
    # Load the verified library only after checks, using a separate process.
    lib = c.CDLL(str(dll), winmode=LOAD_LIBRARY_SEARCH_SYSTEM32)
    evidence = execute_diagnostic(lib, source)
    after, _ = preflight(manifest)
    if (baseline["build_id"], baseline["fingerprints"]) != (after["build_id"], after["fingerprints"]):
        raise ProbeError("Game baseline changed during independent diagnostic")
    return {"status": "abi_verified_independent", "schema_version": 1,
            "mode": "independent_dll", "appid": check.APP_ID,
            "build_id": baseline["build_id"], "lua_dll_sha256": baseline["fingerprints"][DLL],
            "sdk_source_sha256": sdk_hash, **evidence,
            "runtime_allowed": False, "game_launched": False, "game_process_attached": False,
            "blockers": ["No live game-side entry point verified", "Offline session isolation unverified"]}


def worker_main(manifest: str) -> int:
    try:
        report = worker(Path(manifest))
    except (OSError, ValueError, RuntimeError, AttributeError, TypeError) as exc:
        report = denied(str(exc))
    print(json.dumps(report, ensure_ascii=True))
    return 0 if report["status"] == "abi_verified_independent" else 2


def run(manifest: Path) -> dict:
    if not platform_supported():
        return denied("Requires native Windows x64 Python")
    # Run the fixed worker with isolated Python import settings and a temporary
    # working directory. Native errors/timeouts cannot crash the manager.
    code = ("import sys; sys.path.insert(0, sys.argv.pop(1)); "
            "from src.runtime.abi_probe import worker_main; "
            "raise SystemExit(worker_main(sys.argv[1]))")
    try:
        with tempfile.TemporaryDirectory(prefix="SBSE-abi-") as directory:
            result = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT),
                                     str(manifest.resolve(strict=True))],
                                    cwd=directory, capture_output=True, timeout=TIMEOUT, check=False)
        if len(result.stdout) > MAX_REPORT or len(result.stderr) > MAX_REPORT:
            return denied("Oversized diagnostic output")
        try:
            report = json.loads(result.stdout)
        except (ValueError, UnicodeError):
            return denied(f"Native diagnostic did not return valid JSON (exit code {result.returncode})")
        if not isinstance(report, dict) or report.get("runtime_allowed") is not False:
            return denied("Invalid native diagnostic report")
        if result.returncode != 0 or report.get("status") != "abi_verified_independent":
            return denied(str(report.get("reason", f"Native diagnostic failed (exit code {result.returncode})")))
        if (report.get("mode") != "independent_dll" or report.get("game_launched") is not False or
                report.get("game_process_attached") is not False or report.get("sdk_lifecycle") != "passed" or
                report.get("stack_balanced") is not True):
            return denied("Incomplete native diagnostic report")
        return report
    except subprocess.TimeoutExpired:
        return denied("Native diagnostic timed out; worker terminated")
    except (OSError, ValueError) as exc:
        return denied(str(exc))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Explicit Steam appmanifest")
    args = parser.parse_args()
    found = [args.manifest] if args.manifest else check.discover_manifests(check.registered_steam_roots())
    result = run(found[0]) if len(found) == 1 else denied("No unique Steam manifest found; use --manifest")
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "abi_verified_independent" else 2


if __name__ == "__main__":
    raise SystemExit(main())
