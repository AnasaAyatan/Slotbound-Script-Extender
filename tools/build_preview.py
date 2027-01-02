"""Build/verify a deterministic, source-only SBSE developer preview.

Never accesses a game installation, includes binaries, downloads content,
executes package scripts, or publishes a release.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MAX_FILE = 1024 * 1024
MAX_ARCHIVE = 16 * 1024 * 1024
MANIFEST = "sbse-preview-manifest.json"
VERSION_FILE = "packaging/preview-version.txt"
# Explicit reviewed text-only allowlist. No matching arbitrary directory contents,
# game files, audit logs, profile state, save data, third-party wheels or tools.
FILES = (
    "README.md", "CHANGELOG.md", "requirements-dev-lua.txt",
    "docs/installation-baseline.md", "docs/compatibility.md", "docs/mod-manifest.md",
    "docs/profiles.md", "docs/packages.md", "docs/recovery.md", "docs/mock-runtime-sdk.md",
    "docs/manager-preview.md", "docs/native-menu-preview.md", "docs/preview-build.md",
    "docs/integration-status.md", "docs/integration-probe.md", "docs/host-overlay.md", "docs/live-compatibility.md", "docs/session-plan.md", "docs/native-abi.md", "docs/live-lua-trace.md", "docs/game-companion.md", "docs/cooperative-adapter.md", "docs/startup-trace.md", "docs/diagnostic-suite.md", VERSION_FILE, "packaging/PREVIEW-NOTICE.md",
    "src/compatibility/builds.json", "src/compatibility/check.py",
    "src/compatibility/pe_metadata.py", "src/compatibility/probe.py", "src/compatibility/live.py", "src/compatibility/startup_trace.py",
    "src/compatibility/diagnostics.py", "src/compatibility/startup_capture.py",
    "src/core/__init__.py", "src/core/plugin_manifest.py", "src/core/resolve_mods.py",
    "src/core/profiles.py", "src/core/packages.py", "src/core/recovery.py", "src/core/save_backup.py",
    "src/manager/__init__.py", "src/manager/controller.py", "src/manager/app.py", "src/manager/settings_dialog.py",
    "src/manager/native_preview.py", "src/manager/companion.py", "src/manager/window_follow.py", "src/manager/win_window.py", "src/runtime/mock_plan.py", "src/runtime/session_plan.py", "src/runtime/abi_probe.py", "src/runtime/sbse_runtime.lua", "src/runtime/cooperative_adapter.lua", "src/runtime/adapter_receipt.py",
    "src/runtime/host_session.lua", "src/runtime/package_host.lua", "src/runtime/package_runner.py", "src/runtime/package_worker.py",
    "src/ui/menu_model.lua", "src/ui/love_menu.lua", "src/ui/host_overlay.lua",
    "examples/mods/example.core/mod.json", "examples/mods/example.core/main.lua",
    "examples/mods/example.hello/mod.json", "examples/mods/example.hello/main.lua",
    "examples/runtime_mods/sbse.example-core/mod.json", "examples/runtime_mods/sbse.example-core/main.lua",
    "examples/runtime_mods/sbse.example-hello/mod.json", "examples/runtime_mods/sbse.example-hello/main.lua",
    "sdk/mock_examples/core.lua", "sdk/mock_examples/hello.lua", "sdk/mock_examples/run.lua",
    "sdk/native_preview/conf.lua", "sdk/native_preview/main.lua",
    "tools/build_preview.py", "tools/run_lua_tests.py", "tools/Invoke-SBSEDiagnostics.ps1", "tools/Invoke-SBSEPackageTest.ps1",
    "tests/test_compatibility.py", "tests/test_manifests.py", "tests/test_profiles.py",
    "tests/test_packages.py", "tests/test_recovery.py", "tests/test_save_backup.py",
    "tests/test_mock_plan.py", "tests/test_manager.py", "tests/test_native_preview.py",
    "tests/test_preview_build.py", "tests/test_integration_probe.py", "tests/test_live_compatibility.py", "tests/test_window_companion.py", "tests/test_manager_layout.py", "tests/test_session_plan.py", "tests/test_abi_probe.py", "tests/lua/test_runtime.lua", "tests/lua/test_native_menu.lua", "tests/lua/test_host_overlay.lua", "tests/lua/test_cooperative_adapter.lua", "tests/lua/test_host_session.lua", "tests/test_adapter_receipt.py", "tests/test_startup_trace.py",
    "tests/test_diagnostics.py", "tests/test_startup_capture.py", "tests/test_package_runner.py",
    "docs/package-runtime.md", "docs/host-integration.md",
    "docs/entrypoint-discovery.md", "src/compatibility/entrypoints.py", "tests/test_entrypoints.py",
    "docs/native-trial.md", "src/runtime/native_trial.py", "src/runtime/native/lua_witness.c",
    "src/runtime/native/lua_probe_host.c", "tests/test_native_trial.py",
    "src/runtime/observed_trial.py", "src/runtime/trial_evidence.py",
    "src/runtime/startup_evidence.py", "tests/test_stock_control.py",
    "tools/Watch-SBSETrial.ps1", "tests/test_observed_trial.py",
    "src/manager/player.py", "src/runtime/panels.py", "src/runtime/panel_worker.py",
    "tests/test_player.py", "docs/companion-sdk.md", "tools/build_player.py",
    "packaging/START-HERE.txt", "packaging/start.py", "packaging/Start-SBSE.cmd",
    "docs/game-addon.md", "src/runtime/game_export.py", "src/runtime/game_session.lua",
    "src/runtime/love_game.lua", "src/runtime/slotbound_addon.lua", "src/ui/game_menu.lua",
    "examples/game/sbse.provisions/mod.json", "examples/game/sbse.provisions/main.lua",
    "tests/test_game_export.py", "tests/lua/test_game_addon.lua",
    "docs/game-loader.md", "sdk/slotbound/sbse_loader.lua", "src/runtime/game_loader_test.py",
    "tools/Test-SBSEGameLoader.ps1", "tools/test_loader.py", "tests/test_game_loader.py",
    "tests/lua/test_game_loader.lua",
    "tests/love_game/conf.lua", "tests/love_game/main.lua",
    "examples/companion/sbse.clock/mod.json", "examples/companion/sbse.clock/main.lua",
    "examples/companion/sbse.waves/mod.json", "examples/companion/sbse.waves/main.lua",
)


class BuildError(ValueError):
    pass


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def linked(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def guard(path: Path) -> Path:
    # Check before resolving to avoid following a linked child/ancestor.
    absolute = path.absolute()
    for parent in (absolute, *absolute.parents):
        if linked(parent):
            raise BuildError(f"Linked path not supported: {parent.name}")
        if parent.is_dir() and any((parent / name).exists() for name in ("Slotbound.exe", "Slotbound.dat")):
            raise BuildError("Refusing a Slotbound installation path")
    return absolute.resolve()


def read_text(root: Path, relative: str) -> bytes:
    source = guard(root / relative)
    if not source.is_relative_to(root) or not source.is_file():
        raise BuildError(f"Missing or invalid source: {relative}")
    with source.open("rb") as stream:
        raw = stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE or b"\x00" in raw:
        raise BuildError(f"Source must be bounded UTF-8 text: {relative}")
    try:
        # Git on Windows may checkout CRLF. Normalize UTF-8 BOM and every newline.
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeError as exc:
        raise BuildError(f"Non-UTF-8 source: {relative}") from exc
    return text.encode("utf-8")


def version_from(data: bytes) -> str:
    version = data.decode("utf-8").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-preview\.[1-9][0-9]*", version):
        raise BuildError("Expected a pre-alpha preview version")
    return version


def canonical_archive(version: str, items: dict[str, bytes]) -> bytes:
    prefix = f"SBSE-{version}/"
    buffer = io.BytesIO()
    # Stored (uncompressed) members avoid zlib-version-dependent archive bytes.
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, content in sorted(items.items()):
            info = zipfile.ZipInfo(prefix + name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            info.compress_type = zipfile.ZIP_STORED
            archive.writestr(info, content)
    result = buffer.getvalue()
    if len(result) > MAX_ARCHIVE:
        raise BuildError("Preview archive exceeds maximum size")
    return result


def manifest_bytes(manifest: dict) -> bytes:
    return (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("ascii")


def payload(root: Path = ROOT) -> tuple[str, bytes]:
    root = guard(root)
    if len(FILES) != len(set(FILES)):
        raise BuildError("Duplicate source path in package allowlist")
    items = {name: read_text(root, name) for name in sorted(FILES)}
    version = version_from(items[VERSION_FILE])
    manifest = {
        "schema_version": 1, "product": "SBSE", "version": version,
        "distribution": "developer_preview", "runtime_allowed": False,
        "files": {name: {"bytes": len(content), "sha256": digest(content)}
                  for name, content in items.items()},
    }
    items[MANIFEST] = manifest_bytes(manifest)
    return version, canonical_archive(version, items)


def no_duplicates(pairs):
    result = {}
    for key, val in pairs:
        if key in result:
            raise BuildError("Duplicate manifest JSON key")
        result[key] = val
    return result


def verify_bytes(raw: bytes) -> dict:
    if len(raw) > MAX_ARCHIVE:
        raise BuildError("Preview archive exceeds maximum size")
    with zipfile.ZipFile(io.BytesIO(raw), "r") as archive:
        infos = archive.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(FILES) + 1 or len(names) != len(set(names)):
            raise BuildError("Unexpected or duplicate preview archive members")
        roots = {name.split("/", 1)[0] for name in names}
        if len(roots) != 1:
            raise BuildError("Expected a single preview root")
        prefix = next(iter(roots)) + "/"
        if set(names) != {prefix + name for name in (*FILES, MANIFEST)}:
            raise BuildError("Unexpected preview member (only reviewed sources are allowed)")
        for info in infos:
            if (info.compress_type != zipfile.ZIP_STORED or info.file_size > MAX_FILE or
                    info.file_size != info.compress_size or info.flag_bits & 1 or
                    info.create_system != 3 or info.external_attr >> 16 != (stat.S_IFREG | 0o644) or
                    info.date_time != (1980, 1, 1, 0, 0, 0) or info.extra or info.comment):
                raise BuildError("Invalid preview archive member metadata")
        if archive.comment:
            raise BuildError("Unexpected archive comment")
        manifest = json.loads(archive.read(prefix + MANIFEST), object_pairs_hook=no_duplicates)
        if (not isinstance(manifest, dict) or set(manifest) != {"schema_version", "product", "version",
                "distribution", "runtime_allowed", "files"} or
                type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1 or
                manifest["product"] != "SBSE" or manifest["distribution"] != "developer_preview" or
                manifest["runtime_allowed"] is not False):
            raise BuildError("Invalid or runtime-authorizing package manifest")
        version = version_from(archive.read(prefix + VERSION_FILE))
        if manifest["version"] != version or prefix != f"SBSE-{version}/":
            raise BuildError("Preview version mismatch")
        if not isinstance(manifest["files"], dict) or set(manifest["files"]) != set(FILES):
            raise BuildError("Incomplete file checksum manifest")
        items = {}
        for name in FILES:
            content = archive.read(prefix + name)
            expected = manifest["files"][name]
            if (not isinstance(expected, dict) or set(expected) != {"bytes", "sha256"} or
                    type(expected["bytes"]) is not int or expected["bytes"] != len(content) or
                    expected["sha256"] != digest(content)):
                raise BuildError(f"Source checksum mismatch: {name}")
            if b"\x00" in content or b"\r" in content or content.startswith(b"\xef\xbb\xbf"):
                raise BuildError(f"Source is not canonical text: {name}")
            content.decode("utf-8")
            items[name] = content
        items[MANIFEST] = manifest_bytes(manifest)
    if canonical_archive(version, items) != raw:
        raise BuildError("Archive is not canonical (unexpected metadata or bytes)")
    return {"version": version, "sha256": digest(raw), "files": len(FILES),
            "runtime_allowed": False, "status": "verified_preview"}


def read_archive(path: Path) -> bytes:
    path = guard(path)
    if not path.is_file():
        raise BuildError("Preview archive not found")
    with path.open("rb") as stream:
        data = stream.read(MAX_ARCHIVE + 1)
    return data


def create_exclusive(path: Path, data: bytes) -> None:
    # Never replace existing outputs; remove only our own failed creation.
    with path.open("xb") as stream:
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            path.unlink(missing_ok=True)
            raise


def build(output: Path, root: Path = ROOT) -> tuple[Path, Path]:
    output = guard(output)
    version, content = payload(root)
    report = verify_bytes(content)
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"SBSE-{version}.zip"
    checksum = output / f"SBSE-{version}.zip.sha256"
    if archive.exists() or checksum.exists() or linked(archive) or linked(checksum):
        raise BuildError("Output already exists; choose a fresh destination")
    create_exclusive(archive, content)
    try:
        create_exclusive(checksum, f"{report['sha256']}  {archive.name}\n".encode("ascii"))
    except BaseException:
        archive.unlink(missing_ok=True)
        raise
    return archive, checksum


def verify_directory(directory: Path) -> tuple[Path, dict]:
    directory = guard(directory)
    archives = list(directory.glob("SBSE-*.zip"))
    if len(archives) != 1:
        raise BuildError("Expected exactly one SBSE preview ZIP in output directory")
    archive = archives[0]
    result = verify_bytes(read_archive(archive))
    checksum = guard(archive.with_name(archive.name + ".sha256"))
    with checksum.open("rb") as stream:
        sidecar = stream.read(1024)
    if sidecar != f"{result['sha256']}  {archive.name}\n".encode("ascii"):
        raise BuildError("External archive checksum mismatch")
    if archive.name != f"SBSE-{result['version']}.zip":
        raise BuildError("Archive filename version mismatch")
    return archive, result


def compare_dirs(first: Path, second: Path) -> dict:
    _, a = verify_directory(first)
    _, b = verify_directory(second)
    if a != b:
        raise BuildError("Preview builds differ")
    return {**a, "status": "reproducible_preview"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", metavar="OUTPUT_DIR", type=Path)
    group.add_argument("--verify-dir", metavar="OUTPUT_DIR", type=Path)
    group.add_argument("--compare-dirs", nargs=2, metavar=("FIRST", "SECOND"), type=Path)
    args = parser.parse_args()
    try:
        if args.build:
            archive, checksum = build(args.build)
            print(f"Built: {archive}\nChecksum: {checksum}")
            report = verify_directory(args.build)[1]
        elif args.verify_dir:
            report = verify_directory(args.verify_dir)[1]
        else:
            report = compare_dirs(*args.compare_dirs)
        print(json.dumps(report, indent=2))
        return 0
    except (OSError, UnicodeError, ValueError, RuntimeError, zipfile.BadZipFile, KeyError, TypeError) as exc:
        print(f"Preview build refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
