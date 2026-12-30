"""Read-only Windows process/module inventory and on-disk build recognition.

No game launch, DLL loading, memory scanning/writes, hooks or runtime permission.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

from . import check
from .probe import ordinary_file

REQUIRED_MODULES = ("love.dll", "lua51.dll", "steam_api64.dll", "SDL2.dll")
MAX_REPORT = 64 * 1024
# Fixed, data-only OS inventory. Do not interpolate user input or game paths.
INVENTORY_COMMAND = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$names = @('love.dll','lua51.dll','steam_api64.dll','SDL2.dll')
$processes = @(Get-Process -Name Slotbound -ErrorAction SilentlyContinue)
if ($processes.Count -gt 8) { throw 'Too many matching processes.' }
$rows = @()
foreach ($p in $processes) {
    $start = $p.StartTime.ToUniversalTime().Ticks.ToString()
    $path = $p.Path
    $modules = @($p.Modules | Where-Object { $_.ModuleName -in $names } |
        ForEach-Object {
            [ordered]@{
                name = $_.ModuleName
                path = $_.FileName
                version = [string]$_.FileVersionInfo.FileVersion
            }
        })
    $again = Get-Process -Id $p.Id
    if (($again.StartTime.ToUniversalTime().Ticks.ToString() -ne $start) -or
        ($again.Path -ne $path)) { throw 'Process changed during inventory.' }
    $rows += [ordered]@{ pid = $p.Id; path = $path; start_ticks = $start; modules = $modules }
}
ConvertTo-Json -InputObject ([ordered]@{ processes = $rows }) -Depth 6 -Compress
"""


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate inventory field")
        result[key] = value
    return result


def windows_inventory() -> dict:
    if os.name != "nt" or struct.calcsize("P") != 8:
        raise ValueError("Live inventory requires 64-bit Windows Python")
    root = Path(os.environ["SystemRoot"])
    if not root.is_absolute():
        raise ValueError("Invalid Windows system root")
    powershell = root / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-Command", INVENTORY_COMMAND],
        capture_output=True, timeout=20, check=True, shell=False,
    )
    if len(result.stdout) > MAX_REPORT:
        raise ValueError("Inventory response too large")
    return json.loads(result.stdout.decode("utf-8-sig"), object_pairs_hook=_unique)


def matches_path(value, expected: Path) -> bool:
    if not isinstance(value, str) or not value or len(value) > 32768:
        return False
    path = Path(value)
    return path.is_absolute() and path.resolve(strict=True) == expected.resolve(strict=True)


def validate_inventory(inventory: dict, game_directory: Path) -> dict:
    if not isinstance(inventory, dict) or not isinstance(inventory.get("processes"), list):
        raise ValueError("Malformed process inventory")
    processes = inventory["processes"]
    if not processes:
        return {"status": "not_running", "reason": "No Slotbound process found"}
    if len(processes) != 1:
        return {"status": "ambiguous_process", "reason": "Expected exactly one Slotbound process"}
    process = processes[0]
    if not isinstance(process, dict):
        raise ValueError("Malformed process row")
    pid = process.get("pid")
    start = process.get("start_ticks")
    if type(pid) is not int or not 0 < pid < 2**32 or not isinstance(start, str) or not start.isascii() or not start.isdecimal() or len(start) > 20:
        raise ValueError("Malformed process identity")
    try:
        if not matches_path(process.get("path"), ordinary_file(game_directory, "Slotbound.exe")):
            return {"status": "process_path_mismatch", "reason": "Process does not match audited installation"}
    except OSError:
        return {"status": "process_path_mismatch", "reason": "Process image path unavailable"}
    modules = process.get("modules")
    if not isinstance(modules, list) or len(modules) > len(REQUIRED_MODULES):
        raise ValueError("Malformed module list")
    observed = {}
    names = {n.casefold(): n for n in REQUIRED_MODULES}
    for module in modules:
        if not isinstance(module, dict) or not isinstance(module.get("name"), str):
            raise ValueError("Malformed module row")
        name = names.get(module["name"].casefold())
        if name is None or name in observed:
            raise ValueError("Unexpected or duplicate module")
        version = module.get("version")
        if not isinstance(version, str) or len(version) > 1024:
            raise ValueError("Malformed module file version")
        try:
            same = matches_path(module.get("path"), ordinary_file(game_directory, name))
        except (OSError, ValueError):
            same = False
        if not same:
            return {"status": "module_path_mismatch", "reason": f"{name} is not the audited local installation path"}
        observed[name] = {"path": module["path"], "file_version": version or None}
    missing = sorted(set(REQUIRED_MODULES) - observed.keys())
    return {
        "status": "modules_missing" if missing else "expected_modules_observed",
        "reason": "Missing: " + ", ".join(missing) if missing else "Expected process and module paths observed",
        "process": {"pid": pid, "path": process["path"], "start_ticks": start},
        "modules": observed,
    }


def inspect_live(manifest: Path, catalog: Path = check.DEFAULT_CATALOG, *, inventory=windows_inventory) -> dict:
    report = {
        "schema_version": 1, "appid": check.APP_ID,
        "status": "inspection_error", "runtime_allowed": False,
        "adapter_status": "unverified", "session_isolation_verified": False,
        "in_memory_code_verified": False, "game_launched": False,
        "process_modified": False, "compatibility": {}, "reason": "",
    }
    try:
        before = check.inspect(manifest, catalog)
        report["compatibility"] = before
        if before["status"] != "baseline_match":
            report.update(status="build_not_recognized", reason="Disk baseline did not match; live inventory not attempted")
            return report
        game = Path(before["game_directory"]).resolve(strict=True)
        observed = validate_inventory(inventory(), game)
        # Ensure no on-disk game update was observed between the two checks.
        after = check.inspect(manifest, catalog)
        if after != before:
            report.update(status="build_changed", reason="Installation changed during observation", compatibility=after)
            return report
        report.update(observed)
        if report["status"] == "expected_modules_observed":
            report.update(status="live_baseline_match",
                          reason="Expected running process and module paths observed; on-disk build matched; no loader or offline-session contract verified")
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        report.update(status="inspection_error", reason=str(error))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Explicit Slotbound Steam appmanifest")
    args = parser.parse_args()
    found = [args.manifest] if args.manifest else check.discover_manifests(check.registered_steam_roots())
    if len(found) != 1:
        print(json.dumps({"status": "inspection_error", "runtime_allowed": False,
                          "reason": "No unique manifest found; supply --manifest"}, indent=2))
        return 2
    report = inspect_live(found[0])
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "live_baseline_match" else 2


if __name__ == "__main__":
    sys.exit(main())
