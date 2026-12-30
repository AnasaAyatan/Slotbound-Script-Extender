"""Read-only integration readiness probe of a verified Steam installation.

Reports public PE loader metadata, known filename evidence and baseline status.
Never launches the game, loads DLLs, interprets package contents, or enables runtime.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import stat
import sys

from . import check
from .pe_metadata import MetadataError, inspect_pe

PE_FILES = ("Slotbound.exe", "love.dll", "lua51.dll", "steam_api64.dll")
# Exact visible names only, not recursive code/config discovery. Presence is not
# permission: a directory may be user-created or an unrelated tool.
CANDIDATES = ("main.lua", "conf.lua", "game.love", "Slotbound.love",
              "mods", "plugins", "extensions", "sdk", "modding",
              "MODDING.md", "MODDING.txt", "README.md", "README.txt")
VALID_LOCATED = {"baseline_match", "fingerprint_mismatch", "unknown_build"}


def linked(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def ordinary_file(root: Path, name: str) -> Path:
    path = root / name
    if linked(path) or not path.is_file() or path.resolve().parent != root:
        raise MetadataError("File absent, linked, or outside Steam game directory")
    if not stat.S_ISREG(path.stat().st_mode):
        raise MetadataError("Not an ordinary file")
    return path


def signature(path: Path) -> tuple[int, int, int]:
    st = path.stat()
    return st.st_size, st.st_mtime_ns, st.st_ino


def inspect_installation(manifest: Path, catalog: Path = check.DEFAULT_CATALOG) -> dict:
    result = {
        "schema_version": 1, "appid": check.APP_ID, "status": "inspection_error",
        "runtime_allowed": False, "adapter_status": "unverified",
        "package_contents_interpreted": False, "game_launched": False,
        "compatibility": {}, "pe_metadata": {}, "visible_candidates": {},
        "observations": [], "reason": "",
    }
    try:
        # Snapshot the metadata before the standard baseline inspection.
        raw = check.read_metadata(manifest)
        compatibility = check.inspect(manifest, catalog)
        result["compatibility"] = compatibility
        if compatibility["status"] not in VALID_LOCATED or not compatibility["game_directory"]:
            raise MetadataError("Steam installation could not be identified")
        game = Path(compatibility["game_directory"]).resolve(strict=True)
        if any(linked(p) for p in (game, *game.parents)):
            raise MetadataError("Linked Steam installation path refused")
        before = {}
        for name in check.REQUIRED_FILES:
            try:
                path = ordinary_file(game, name)
                before[name] = signature(path)
            except (ValueError, OSError):
                continue
        # Unknown builds still produce file fingerprints for user review. This is
        # not automatic catalog enrollment or authorization.
        if compatibility["status"] == "unknown_build":
            result["observed_fingerprints"] = {
                name: check.sha256_file(ordinary_file(game, name)) if name in before else None
                for name in check.REQUIRED_FILES
            }
        for name in PE_FILES:
            try:
                path = ordinary_file(game, name)
                result["pe_metadata"][name] = {"status": "read", **inspect_pe(path)}
            except (ValueError, OSError, RuntimeError) as exc:
                result["pe_metadata"][name] = {"status": "unavailable", "reason": str(exc)}
        for name in CANDIDATES:
            path = game / name
            if linked(path):
                kind = "linked_refused"
            elif path.is_file():
                kind = "file_present"
            elif path.is_dir():
                kind = "directory_present"
            elif path.exists():
                kind = "other"
            else:
                continue
            result["visible_candidates"][name] = kind
        # A known-build fingerprint check ran before the PE scan. Recheck
        # those fingerprints to rule out a replacement between the two reads.
        if compatibility["status"] != "unknown_build":
            for name in check.REQUIRED_FILES:
                actual = check.sha256_file(ordinary_file(game, name)) if name in before else None
                if actual != compatibility["fingerprints"].get(name):
                    raise MetadataError(f"Installation changed between compatibility and probe: {name}")
        if check.read_metadata(manifest) != raw:
            raise MetadataError("Steam manifest changed during probe; retry after update")
        after = {}
        for name in check.REQUIRED_FILES:
            try:
                after[name] = signature(ordinary_file(game, name))
            except (ValueError, OSError):
                continue
        if before != after:
            raise MetadataError("Installation file set or metadata changed during probe")

        executable = result["pe_metadata"].get("Slotbound.exe", {})
        lua = result["pe_metadata"].get("lua51.dll", {})
        if executable.get("machine") == "x64":
            result["observations"].append("Executable PE machine is x64.")
        imports = executable.get("imported_modules", [])
        for lib in ("love.dll", "lua51.dll", "steam_api64.dll"):
            if lib in imports:
                result["observations"].append(f"Executable directly imports {lib}.")
        exports = lua.get("public_api_exports", {})
        if exports.get("luaJIT_setmode"):
            result["observations"].append("lua51.dll exports the public LuaJIT mode API; LuaJIT family evidence, not a version proof.")
        if exports.get("lua_gettop") and exports.get("lua_pcall"):
            result["observations"].append("lua51.dll exports public Lua C API names; this does not identify a supported game-side entry point.")
        if result["visible_candidates"]:
            result["observations"].append("Visible candidate names require manual verification; their presence is not a documented loader.")
        else:
            result["observations"].append("No checked loose entrypoint, mod directory or documentation basename was present.")
        result["observations"].append("No game package content was extracted or interpreted. Compatibility recognition never grants permission.")
        result["status"] = "probe_completed"
        result["reason"] = "Read-only metadata collected; a supported or otherwise appropriately authorized loading contract remains unverified."
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        result["status"] = "inspection_error"
        result["reason"] = str(exc)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Explicit Slotbound Steam appmanifest")
    args = parser.parse_args()
    found = [args.manifest] if args.manifest is not None else check.discover_manifests(check.registered_steam_roots())
    if len(found) != 1:
        print(json.dumps({"status": "inspection_error", "runtime_allowed": False,
                          "reason": "No unique manifest found; supply --manifest",
                          "candidates": [str(p) for p in found]}, indent=2))
        return 2
    result = inspect_installation(found[0])
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "probe_completed" else 2


if __name__ == "__main__":
    sys.exit(main())
