"""Compile an original one-shot Lua witness for a disposable Slotbound copy.

No installed game changes, automatic game launch, network access, protected
package interpretation, or gameplay/mod execution. The exact local Lua DLL
is retained alongside the bridge. Only one public ABI entrypoint is wrapped.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

from src.compatibility import check, probe
from . import trial_evidence
from src.compatibility.pe_metadata import PEReader, MetadataError

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / "src/runtime/native"
BUILD = "27477013"
IMPORTS = ("lua_resume", "lua_gettop", "lua_settop", "lua_status", "lua_type",
           "lua_cpcall", "luaL_loadbuffer", "lua_pcall", "lua_tonumber", "lua_touserdata")
REQUIRED = frozenset((*IMPORTS, "luaL_newstate", "lua_newthread", "lua_close"))
ORIGINAL = "sbse_original_lua51.dll"
EXTRA = {
    "libEGL.dll": "12F7BA4068BCCEBB3B7AC555CB24786E8CCD9F1CD82DB7C1AB383C78EEA7C1B9",
    "libGLESv2.dll": "9742602E6CEDB6343D8F3484C0575D650D07066A8D71D001BD6B1AF7646E8CF4",
    "mpg123.dll": "895664C5B5A7F4FE8DBD9E5BA8946296D0D42C2EF31B36A35BD9431C566FB772",
    "msvcp120.dll": "2ABF0AAB5A3C5AE9424B64E9D19D9D6D4AEBC67814D7E92E4927B9798FEF2848",
    "msvcr120.dll": "AD32240BB1DE55C3F5FCAC8789F583A17057F9D14914C538C2A7A5AD346B341C",
    "OpenAL32.dll": "3963B06E319180700BE0BCC0D027336664BB3A4975876B4A5442F10746FAB5B4",
    "SDL2.dll": "986ACCCBAB7C997DA26C494868008B25EE829AF215B55CDF467487E483FBE358",
}
NOTICES = ("license.txt", "ANGLE-ELECTRON-LICENSE.txt", "ANGLE-LICENSE.txt",
           "ANGLE-PROVENANCE.md", "ANGLE-THIRD-PARTY-NOTICES.html")
MAX_DLL = 8 * 1024 * 1024


def named_exports(path: Path, *, allow_forwarders: bool = False, verify_bridge: bool = False) -> dict[str, int]:
    if probe.linked(path) or not path.is_file() or path.stat().st_size > MAX_DLL:
        raise MetadataError("Expected a bounded ordinary Lua DLL")
    raw = path.read_bytes()
    reader = PEReader(io.BytesIO(raw), len(raw))
    header = reader.headers()
    if header["machine"] != "x64" or header["kind"] != "dll":
        raise MetadataError("Expected x64 Lua DLL")
    directory = reader.data_directory(0, 40)
    if not directory:
        raise MetadataError("No exports")
    rva, size = directory
    base, funcs, count, addresses, names, ordinals = struct.unpack_from(
        "<IIIIII", reader.at(rva, 40), 16)
    if not 1 <= funcs == count <= 2048 or not 1 <= base <= 65535 - funcs + 1:
        raise MetadataError("Ordinal-only, sparse, aliased or excessive exports")
    name_rvas = list(struct.iter_unpack("<I", reader.at(names, count*4)))
    indices = list(struct.iter_unpack("<H", reader.at(ordinals, count*2)))
    entries = list(struct.iter_unpack("<I", reader.at(addresses, funcs*4)))
    if set(i[0] for i in indices) != set(range(funcs)) or any(not x[0] for x in entries):
        raise MetadataError("Sparse export table or alias refused")
    result = {}
    for (name_rva,), (index,) in zip(name_rvas, indices):
        name = reader.name(name_rva)
        if not re.fullmatch(r"lua[A-Za-z0-9_]{1,120}", name) or name in result:
            raise MetadataError("Unexpected non-Lua or duplicate export")
        address = entries[index][0]
        forwarded = rva <= address < rva+size
        if forwarded and not (allow_forwarders or verify_bridge):
            raise MetadataError("Original library unexpectedly forwards an export")
        if verify_bridge:
            if name == "lua_resume":
                if forwarded:
                    raise MetadataError("Witness export must be a direct function")
            elif not forwarded or reader.name(address) != "sbse_original_lua51."+name:
                raise MetadataError("Generated bridge has an unexpected forwarding target")
        result[name] = base+index
    if not REQUIRED <= result.keys():
        raise MetadataError("Required documented Lua API exports absent")
    return result


def definitions(exports: dict[str, int]) -> tuple[str, str]:
    if (not REQUIRED <= exports.keys() or len(exports) > 2048 or
            len(set(exports.values())) != len(exports) or
            any(not re.fullmatch(r"lua[A-Za-z0-9_]{1,120}", n) or
                type(o) is not int or not 1 <= o <= 65535 for n, o in exports.items())):
        raise MetadataError("Invalid Lua exports")
    # MSVC resolves named forwarder exports against the matching import
    # library during linking, including otherwise unreferenced symbols.
    original = "LIBRARY " + ORIGINAL + "\nEXPORTS\n" + "".join(
        "    "+n+"\n" for n in sorted(exports))
    proxy = ["LIBRARY lua51.dll", "EXPORTS"]
    for name, ordinal in sorted(exports.items(), key=lambda item: item[1]):
        target = "sbse_resume" if name == "lua_resume" else "sbse_original_lua51."+name
        proxy.append(f"    {name}={target} @{ordinal}")
    return original, "\n".join(proxy)+"\n"


def find_vcvars() -> Path:
    root = os.environ.get("ProgramFiles(x86)", "")
    if not root:
        raise ValueError("Visual Studio C++ x64 build tools not detected")
    vswhere = Path(root) / "Microsoft Visual Studio/Installer/vswhere.exe"
    if not vswhere.is_file():
        raise ValueError("Visual Studio C++ x64 build tools not detected")
    output = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                             "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                             "-find", r"VC\Auxiliary\Build\vcvars64.bat"],
                            capture_output=True, text=True, timeout=30, check=True)
    lines = [Path(line.strip()) for line in output.stdout.splitlines() if line.strip()]
    if len(lines) != 1 or not lines[0].is_file():
        raise ValueError("Visual Studio C++ x64 workload and Windows SDK required")
    return lines[0]


def compile_native(directory: Path, exports: dict[str, int], vcvars: Path) -> None:
    original, bridge = definitions(exports)
    directory.mkdir()
    for name in ("lua_witness.c", "lua_probe_host.c"):
        shutil.copyfile(NATIVE / name, directory / name)
    (directory / "original.def").write_text(original, encoding="ascii")
    (directory / "bridge.def").write_text(bridge, encoding="ascii")
    (directory / "build.cmd").write_text(
        '@echo off\ncall "%SBSE_VCVARS%" >nul\nif errorlevel 1 exit /b 1\n'
        'lib /nologo /machine:x64 /def:original.def /out:original.lib\n'
        'if errorlevel 1 exit /b 1\n'
        'cl /nologo /O2 /W4 /MT /std:c17 /LD lua_witness.c original.lib /link /DEF:bridge.def /OUT:lua51.dll\n'
        'if errorlevel 1 exit /b 1\n'
        'cl /nologo /O2 /W4 /MT /std:c17 lua_probe_host.c /Fe:SBSE-LuaProbe.exe\n'
        'exit /b %errorlevel%\n', encoding="ascii")
    result = subprocess.run([os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", "build.cmd"],
                            cwd=directory, env={**os.environ, "SBSE_VCVARS": str(vcvars)},
                            capture_output=True, text=True, timeout=180, errors="replace")
    if result.returncode:
        raise ValueError("Native compilation failed:\n"+result.stdout[-4000:]+result.stderr[-2000:])
    if named_exports(directory/"lua51.dll", verify_bridge=True) != exports:
        raise ValueError("Generated bridge export name/ordinal parity failed")


def compiler_check() -> dict:
    """CI compile/export-shape check; no game or proprietary binaries."""
    exports = {name:i+1 for i, name in enumerate(sorted(REQUIRED))}
    with tempfile.TemporaryDirectory(prefix="sbse-native-ci-") as parent:
        compile_native(Path(parent)/"build", exports, find_vcvars())
    return {"status": "native_compile_and_export_shape_passed", "game_launched": False}


def game_closed() -> bool:
    result = subprocess.run(["tasklist.exe", "/FI", "IMAGENAME eq Slotbound.exe",
                             "/FO", "CSV", "/NH"], capture_output=True, text=True,
                            errors="replace", check=True, timeout=30)
    return not any(row and row[0].lower() == "slotbound.exe"
                   for row in csv.reader(result.stdout.splitlines()))


def _reviewed_source(manifest: Path | None) -> tuple[Path, dict, Path, dict]:
    if os.name != "nt" or struct.calcsize("P") != 8:
        raise ValueError("Requires Windows x64 Python")
    if not game_closed():
        raise ValueError("Close Slotbound before preparing the trial")
    found = [manifest] if manifest else check.discover_manifests(check.registered_steam_roots())
    if len(found) != 1:
        raise ValueError("Expected exactly one Steam manifest")
    baseline = check.inspect(found[0])
    if baseline["status"] != "baseline_match" or baseline["build_id"] != BUILD:
        raise ValueError("Only the reviewed build 27477013 is supported by this witness")
    game = Path(baseline["game_directory"])
    if any(probe.linked(p) for p in (game, *game.parents)):
        raise ValueError("Linked game source refused")
    hashes = {**baseline["fingerprints"], **EXTRA}
    hashes = {n:h.lower() for n,h in hashes.items()}
    for name, expected in hashes.items():
        if check.sha256_file(probe.ordinary_file(game, name)) != expected:
            raise ValueError("Unexpected game dependency: "+name)
    return found[0], baseline, game, hashes


def _new_trial() -> Path:
    trial = Path(tempfile.mkdtemp(prefix="SBSE-NativeTrial-"))
    # Short Windows paths required by native guard; never build at game path.
    if len(str(trial)) > 180 or any(probe.linked(p) for p in (trial, *trial.parents)):
        raise ValueError("Temporary directory must be ordinary and short")
    return trial


def _copy_reviewed(game: Path, trial: Path, hashes: dict, lua_name: str) -> None:
    for name in (*hashes, *NOTICES):
        source = probe.ordinary_file(game, name)
        expected = hashes[name] if name in hashes else check.sha256_file(source)
        destination = trial / (lua_name if name == "lua51.dll" else name)
        shutil.copyfile(source, destination)
        if check.sha256_file(destination) != expected or check.sha256_file(source) != expected:
            raise ValueError("Source drift or copy mismatch: "+name)


def prepare_control(manifest: Path | None = None) -> dict:
    """Copy only the reviewed files under their shipped names. No compiler or probe."""
    manifest_path, baseline, game, hashes = _reviewed_source(manifest)
    trial = _new_trial()
    _copy_reviewed(game, trial, hashes, "lua51.dll")
    included = {name.casefold() for name in (*hashes, *NOTICES)}
    omitted = sum(p.name.casefold() not in included for p in game.iterdir())
    if check.inspect(manifest_path) != baseline or not game_closed():
        raise ValueError("Game installation or running status changed")
    return {"status": "control_prepared", "build_id": BUILD,
            "runtime_allowed": False, "game_launched": False,
            "trial_directory": str(trial), "game_executable": str(trial/"Slotbound.exe"),
            "installed_executable": str(game/"Slotbound.exe"),
            "omitted_top_level_entries": omitted}


def prepare(manifest: Path | None = None) -> dict:
    manifest_path, baseline, game, hashes = _reviewed_source(manifest)
    vcvars = find_vcvars()
    exports = named_exports(probe.ordinary_file(game, "lua51.dll"))
    trial = _new_trial()
    try:
        with tempfile.TemporaryDirectory(prefix="SBSE-NativeBuild-") as build_root:
            build = Path(build_root)/"build"
            compile_native(build, exports, vcvars)
            _copy_reviewed(game, trial, hashes, ORIGINAL)
            for name in ("lua51.dll", "SBSE-LuaProbe.exe"):
                shutil.copyfile(build/name, trial/name)
                if check.sha256_file(build/name) != check.sha256_file(trial/name):
                    raise ValueError("Native build copy mismatch")
            bridge_sha256 = check.sha256_file(build/"lua51.dll")
        (trial/"sbse-native-trial.marker").write_text("SBSE witness only; not an installer.\n",
                                                     encoding="ascii")
        if check.inspect(manifest_path) != baseline:
            raise ValueError("Steam install changed during preparation")
        host = subprocess.Popen([str(trial/"SBSE-LuaProbe.exe")], cwd=trial,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        try:
            code = host.wait(timeout=30)
        except subprocess.TimeoutExpired:
            host.kill()  # Only our own independent probe host.
            host.wait()
            raise
        evidence = trial_evidence.inspect(trial, "selftest", host.pid)
        if code or evidence["first_resume"] != "eligible" or evidence["lua_result"] != "passed":
            raise ValueError("Independent probe or first resume check failed; no game launch")
        receipt = evidence["receipt"]
        if check.inspect(manifest_path) != baseline or not game_closed():
            raise ValueError("Game installation or running status changed")
        return {"status": "native_trial_prepared", "build_id": BUILD,
                "runtime_allowed": False, "game_launched": False,
                "trial_directory": str(trial), "game_executable": str(trial/"Slotbound.exe"),
                "exports_verified": len(exports), "selftest": receipt,
                "first_resume": evidence["first_resume"], "bridge_sha256": bridge_sha256,
                "installed_executable": str(game/"Slotbound.exe"),
                "warning": "No automatic game launch. Use an offline test session and main menu only."}
    except BaseException:
        # This directory was created exclusively for this attempt; preserve
        # failed compile/copy reports by raising with visible path, never the
        # original install. Remove marker so partial trial cannot activate.
        (trial/"sbse-native-trial.marker").unlink(missing_ok=True)
        print("Trial not approved; disposable directory retained: "+str(trial), file=sys.stderr)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--compiler-check", action="store_true",
                        help="Compile original witness against synthetic export names only")
    args = parser.parse_args()
    try:
        result = compiler_check() if args.compiler_check else prepare(args.manifest)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "native_trial_blocked", "runtime_allowed": False,
                          "game_launched": False, "reason": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
