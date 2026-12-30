"""Read-only Slotbound build recognition; never authorizes runtime integration."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

APP_ID = "4459590"
REQUIRED_FILES = (
    "Slotbound.exe", "Slotbound.dat", "love.dll", "lua51.dll", "steam_api64.dll",
)
DEFAULT_CATALOG = Path(__file__).with_name("builds.json")
MAX_METADATA_BYTES = 2 * 1024 * 1024


def read_metadata(path: Path) -> str:
    with path.open("rb") as stream:
        data = stream.read(MAX_METADATA_BYTES + 1)
    if len(data) > MAX_METADATA_BYTES:
        raise ValueError("Metadata file exceeds 2 MiB")
    return data.decode("utf-8-sig")


def vdf_value(text: str, key: str) -> str:
    values = re.findall(r'(?im)^\s*"' + re.escape(key) + r'"\s*"([^"\r\n]*)"', text)
    if len(values) != 1 or not values[0]:
        raise ValueError(f"Expected exactly one nonempty manifest field: {key}")
    return values[0]


def registered_steam_roots() -> list[Path]:
    """Read Windows Steam registry metadata and conventional fallback paths."""
    roots: list[Path] = []
    if os.name == "nt":
        import winreg
        for hive, key in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        ):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    for name in ("SteamPath", "InstallPath"):
                        try:
                            value, _ = winreg.QueryValueEx(handle, name)
                            if isinstance(value, str) and value:
                                roots.append(Path(value))
                        except OSError:
                            pass
            except OSError:
                pass
        for variable in ("ProgramFiles(x86)", "ProgramFiles"):
            if os.environ.get(variable):
                roots.append(Path(os.environ[variable]) / "Steam")
    return roots


def discover_manifests(steam_roots: list[Path]) -> list[Path]:
    """Only inspect configured library roots, never search an entire drive."""
    libraries: set[Path] = set()
    for root in steam_roots:
        if not root.is_dir():
            continue
        libraries.add(root.resolve())
        for config in (root / "steamapps/libraryfolders.vdf", root / "config/libraryfolders.vdf"):
            if not config.is_file():
                continue
            try:
                raw = read_metadata(config)
            except (OSError, ValueError, UnicodeError):
                continue
            for value in re.findall(r'(?im)^\s*"path"\s*"([^"\r\n]+)"', raw):
                library = Path(value.replace(r"\\", "\\"))
                if library.is_absolute():
                    libraries.add(library.resolve())
    manifests = {p / "steamapps" / f"appmanifest_{APP_ID}.acf" for p in libraries}
    return sorted(p for p in manifests if p.is_file())


def sha256_file(path: Path) -> str:
    before = path.stat()
    if not stat.S_ISREG(before.st_mode):
        raise ValueError(f"Not a regular file: {path.name}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (
        after.st_size, after.st_mtime_ns, after.st_ino,
    ):
        raise ValueError(f"File changed during inspection: {path.name}")
    return digest.hexdigest()


def load_catalog(path: Path) -> dict:
    catalog = json.loads(read_metadata(path))
    if not isinstance(catalog, dict) or catalog.get("schema_version") != 1 or catalog.get("appid") != APP_ID:
        raise ValueError("Unexpected build catalog schema or app ID")
    builds = catalog.get("builds")
    if not isinstance(builds, dict):
        raise ValueError("Invalid builds catalog")
    for build_id, entry in builds.items():
        if not re.fullmatch(r"[0-9]+", build_id) or not isinstance(entry, dict):
            raise ValueError("Invalid build entry")
        fingerprints = entry.get("sha256")
        if not isinstance(fingerprints, dict) or set(fingerprints) != set(REQUIRED_FILES):
            raise ValueError("Catalog must contain exactly the required filenames")
        if any(not isinstance(h, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", h) for h in fingerprints.values()):
            raise ValueError("Invalid SHA-256 fingerprint")
    return builds


def inspect(manifest: Path, catalog: Path = DEFAULT_CATALOG) -> dict:
    result = {
        "status": "inspection_error", "appid": APP_ID, "build_id": None,
        "manifest": str(manifest), "game_directory": None, "fingerprints": {},
        "runtime_allowed": False, "reason": "",
    }
    try:
        raw = read_metadata(manifest)
        if vdf_value(raw, "appid") != APP_ID:
            raise ValueError("Not a Slotbound Steam manifest")
        build_id = vdf_value(raw, "buildid")
        if not re.fullmatch(r"[0-9]+", build_id):
            raise ValueError("Invalid build ID")
        result["build_id"] = build_id
        install_dir = vdf_value(raw, "installdir")
        if install_dir in (".", "..") or any(c in install_dir for c in '\\/:\x00'):
            raise ValueError("Invalid install directory")
        common = (manifest.parent / "common").resolve()
        game = (common / install_dir).resolve(strict=True)
        if game.parent != common or not game.is_dir():
            raise ValueError("Installation directory is not a direct child of Steam common")
        result["game_directory"] = str(game)
        builds = load_catalog(catalog)
        if build_id not in builds:
            result.update(status="unknown_build", reason="Build ID not in the reviewed baseline catalog")
            return result

        expected = builds[build_id]["sha256"]
        altered: list[str] = []
        for name in REQUIRED_FILES:
            path = game / name
            if path.is_symlink() or not path.is_file() or path.resolve().parent != game:
                result["fingerprints"][name] = None
                altered.append(name)
                continue
            actual = sha256_file(path)
            result["fingerprints"][name] = actual
            if actual.lower() != expected[name].lower():
                altered.append(name)
        if read_metadata(manifest) != raw:
            raise ValueError("Steam manifest changed during inspection")
        if altered:
            result.update(status="fingerprint_mismatch", reason="Missing or changed files: " + ", ".join(altered))
        else:
            result.update(status="baseline_match", reason="All recorded fingerprints match the audited build; no runtime adapter is authorized")
    except (OSError, RuntimeError, UnicodeError, ValueError, TypeError) as error:
        result.update(status="inspection_error", reason=str(error))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Use a specific Slotbound Steam appmanifest")
    args = parser.parse_args()
    manifest = args.manifest
    if manifest is None:
        found = discover_manifests(registered_steam_roots())
        if len(found) != 1:
            print(json.dumps({
                "status": "inspection_error", "runtime_allowed": False,
                "reason": "No unique manifest found; supply --manifest",
                "candidates": [str(p) for p in found],
            }, indent=2))
            return 2
        manifest = found[0]
    result = inspect(manifest)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "baseline_match" else 2


if __name__ == "__main__":
    sys.exit(main())
