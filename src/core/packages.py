"""Local ZIP package manager. Never executes scripts or writes into the game."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import sys
import tempfile
import uuid
import zipfile
import zlib
from contextlib import contextmanager
from dataclasses import dataclass

from .plugin_manifest import Manifest, ManifestError, mod_id, read_manifest, read_mods
from .profiles import ProfileError, default_state_dir

MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_UNPACKED_BYTES = 128 * 1024 * 1024
MAX_ENTRY_BYTES = 32 * 1024 * 1024
MAX_ENTRIES = 2000
MAX_CENTRAL_BYTES = 2 * 1024 * 1024
# Schema v1 is a Lua/data package format, not a native executable installer.
ALLOWED_SUFFIXES = frozenset({
    ".lua", ".json", ".txt", ".md", ".csv", ".xml", ".ini", ".toml",
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".ogg", ".wav",
    ".mp3", ".ttf", ".otf", ".glsl", ".frag", ".vert", ".atlas",
})
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


class PackageError(ValueError):
    pass


def _linked(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


@dataclass(frozen=True)
class Entry:
    info: zipfile.ZipInfo
    parts: tuple[str, ...]
    directory: bool


def inspect_zip(archive: zipfile.ZipFile) -> tuple[str, list[Entry]]:
    """Reject invalid or ambiguous names before touching archive payload bytes."""
    infos = archive.infolist()
    if not infos or len(infos) > MAX_ENTRIES:
        raise PackageError("Archive must contain 1 to 2000 entries")
    entries = []
    roots: set[str] = set()
    # Include implicit parent dirs: Windows case collisions matter even on Linux.
    prefixes: dict[str, tuple[str, bool]] = {}
    explicit: set[str] = set()
    total = 0
    for info in infos:
        name = info.orig_filename
        if not name or name != info.filename or "\x00" in name or "\\" in name or len(name) > 240:
            raise PackageError(f"Unsafe ZIP path: {name!r}")
        directory = name.endswith("/")
        raw = name[:-1] if directory else name
        parts = tuple(raw.split("/"))
        if any(not re.fullmatch(r"[A-Za-z0-9_. -]+", p) or p in (".", "..") or
               p.startswith(" ") or p.endswith((" ", ".")) or
               p.split(".")[0].upper() in _RESERVED for p in parts):
            raise PackageError(f"Unsafe ZIP path: {name!r}")
        if len(parts) > 16 or (len(parts) < 2 and not directory):
            raise PackageError("Archive must contain one top-level package folder")
        roots.add(mod_id(parts[0]))
        if len(roots) != 1:
            raise PackageError("Archive contains multiple package roots")
        if info.flag_bits & 1:
            raise PackageError("Encrypted ZIP entries are not supported")
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise PackageError("Unsupported ZIP compression")
        if info.create_system == 3:
            file_type = stat.S_IFMT(info.external_attr >> 16)
            if file_type not in (0, stat.S_IFDIR if directory else stat.S_IFREG):
                raise PackageError("Symlink, special or inconsistent archive entry")
        if directory and info.file_size:
            raise PackageError("Directory entry contains data")
        if not directory:
            if Path(parts[-1]).suffix.lower() not in ALLOWED_SUFFIXES:
                raise PackageError(f"Unsupported package file type: {parts[-1]}")
            if info.file_size < 0 or info.file_size > MAX_ENTRY_BYTES:
                raise PackageError(f"Archive entry exceeds size limit: {name}")
            total += info.file_size
            if total > MAX_UNPACKED_BYTES:
                raise PackageError("Archive exceeds total unpacked size limit")
        key = raw.casefold()
        if key in explicit:
            raise PackageError(f"Duplicate or case-colliding ZIP entry: {name}")
        explicit.add(key)
        for i in range(1, len(parts) + 1):
            path = "/".join(parts[:i])
            is_dir = directory or i < len(parts)
            folded = path.casefold()
            if folded in prefixes and prefixes[folded] != (path, is_dir):
                raise PackageError(f"Case collision or file/directory conflict: {name}")
            prefixes[folded] = (path, is_dir)
        entries.append(Entry(info, parts, directory))
    root = next(iter(roots))
    if prefixes.get(f"{root}/mod.json") != (f"{root}/mod.json", False):
        raise PackageError("Archive requires mod.json directly inside its package folder")
    return root, entries


def _preflight_zip(stream) -> None:
    """Bound the central directory before ZipFile allocates entry metadata.

    Accept conventional single-disk, non-ZIP64 ZIPs only; no appended data.
    """
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    if size > MAX_ARCHIVE_BYTES:
        raise PackageError("Compressed archive exceeds 64 MiB")
    tail_size = min(size, 65535 + 22)
    stream.seek(size - tail_size)
    tail = stream.read(tail_size)
    marker = tail.rfind(b"PK\x05\x06")
    if marker < 0 or len(tail) - marker < 22:
        raise PackageError("ZIP end-of-central-directory record missing")
    _, disk, central_disk, disk_entries, entries, central_size, central_offset, comment = struct.unpack(
        "<4s4H2LH", tail[marker:marker + 22]
    )
    end_position = size - tail_size + marker
    if (len(tail) - marker != 22 + comment or disk or central_disk or
            disk_entries != entries or not 1 <= entries <= MAX_ENTRIES or
            central_size > MAX_CENTRAL_BYTES or central_offset + central_size != end_position):
        raise PackageError("Unsupported or oversized ZIP central directory")
    stream.seek(0)


def stage_zip(source: Path, stage: Path) -> tuple[Path, Manifest]:
    if _linked(source) or not source.is_file() or source.suffix.lower() != ".zip":
        raise PackageError("Select a regular .zip archive")
    if source.stat().st_size > MAX_ARCHIVE_BYTES:
        raise PackageError("Compressed archive exceeds 64 MiB")
    try:
        with source.open("rb") as archive_stream:
            _preflight_zip(archive_stream)
            with zipfile.ZipFile(archive_stream) as archive:
                root, entries = inspect_zip(archive)
                total = 0
                for entry in entries:
                    destination = stage.joinpath(*entry.parts)
                    if entry.directory:
                        destination.mkdir(parents=True, exist_ok=True)
                        continue
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    written = 0
                    with archive.open(entry.info, "r") as incoming, destination.open("xb") as output:
                        while block := incoming.read(1024 * 1024):
                            written += len(block)
                            total += len(block)
                            if written > entry.info.file_size or written > MAX_ENTRY_BYTES or total > MAX_UNPACKED_BYTES:
                                raise PackageError("Unpacked bytes exceed declared or configured limit")
                            output.write(block)
                    if written != entry.info.file_size:
                        raise PackageError("ZIP file size mismatch")
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, zlib.error) as error:
        raise PackageError(f"Invalid or unreadable ZIP: {error}") from error
    payload = stage / root
    return payload, read_manifest(payload)


class PackageStore:
    """Managed packages, retained prior copies, and a cooperating writer lock."""

    def __init__(self, root: Path):
        self.root = root.absolute()
        self.mods = self.root / "mods"
        self.history = self.root / "package-history"
        self.lock = self.root / "packages.lock"
        self.journal = self.root / "package-transaction.json"

    def _check(self) -> None:
        for parent in (self.root, *self.root.parents):
            if _linked(parent):
                raise PackageError(f"Linked package state path: {parent}")
            if (parent / "Slotbound.exe").exists() or (parent / "Slotbound.dat").exists():
                raise PackageError("Refusing to use a game installation as package storage")
        if self.root == self.root.parent:
            raise PackageError("Package state cannot be a filesystem root")
        for directory in (self.root, self.mods, self.history):
            if _linked(directory) or (directory.exists() and not directory.is_dir()):
                raise PackageError(f"Unsafe package directory: {directory}")
        for path in (self.lock, self.journal):
            if _linked(path) or (path.exists() and not path.is_file()):
                raise PackageError(f"Unsafe package metadata path: {path.name}")

    def _check_pending(self) -> None:
        if self.journal.exists():
            raise PackageError(f"Unfinished package transaction; inspect retained files and {self.journal}")

    def _installed(self) -> dict[str, Manifest]:
        return read_mods(self.mods) if self.mods.is_dir() else {}

    def inventory(self) -> dict:
        self._check()
        self._check_pending()
        return self._installed()

    @contextmanager
    def _writer(self, *, allow_pending: bool = False):
        self._check()
        self.root.mkdir(parents=True, exist_ok=True)
        self._check()
        try:
            lock = self.lock.open("xb")
        except FileExistsError as error:
            raise PackageError("Package store is locked by another or interrupted writer") from error
        try:
            with lock:
                lock.write(f"{os.getpid()}\n".encode("ascii"))
            if not allow_pending:
                self._check_pending()
            self.mods.mkdir(exist_ok=True)
            self.history.mkdir(exist_ok=True)
            self._check()
            yield
        finally:
            self.lock.unlink(missing_ok=True)

    def _new_backup(self, old: Manifest) -> Path:
        # Use a unique wrapper: the package inside retains its exact manifest ID.
        wrapper = self.history / f"{old.id}--{old.version_text}--{uuid.uuid4().hex}"
        wrapper.mkdir()
        return wrapper / old.id

    def _begin(self, action: str, target: Path, payload: Path | None, backup: Path | None) -> None:
        record = {"schema_version": 1, "action": action, "target": str(target.relative_to(self.root)),
                  "staged": str(payload.relative_to(self.root)) if payload else None,
                  "retained": str(backup.relative_to(self.root)) if backup else None}
        with self.journal.open("xb") as stream:
            stream.write((json.dumps(record, indent=2) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())

    def _end(self) -> None:
        self.journal.unlink()

    def _install_move(self, payload: Path, target: Path, *, action: str = "install") -> None:
        self._begin(action, target, payload, None)
        try:
            os.rename(payload, target)
        except OSError:
            # A failed rename that demonstrably left the original state unchanged
            # can be cleared; otherwise keep the journal and staging for inspection.
            if payload.is_dir() and not target.exists():
                self._end()
            raise
        self._end()

    def _update_move(self, payload: Path, target: Path, backup: Path, *, action: str = "update") -> None:
        self._begin(action, target, payload, backup)
        try:
            os.rename(target, backup)
            os.rename(payload, target)
        except OSError as failure:
            if backup.is_dir() and not target.exists():
                try:
                    os.rename(backup, target)
                except OSError as recovery_error:
                    raise PackageError(f"Update failed; old package retained at {backup}; inspect transaction: {recovery_error}") from failure
                self._end()
            elif target.is_dir() and not backup.exists() and payload.is_dir():
                self._end()
            # All other ambiguous outcomes preserve the transaction record.
            raise
        self._end()

    def install(self, archive: Path, *, update: bool = False, expected_version: str | None = None) -> dict:
        with self._writer():
            installed = self._installed()
            stage = Path(tempfile.mkdtemp(prefix=".package-stage-", dir=self.root))
            try:
                payload, manifest = stage_zip(archive, stage)
                target = self.mods / manifest.id
                old = installed.get(manifest.id)
                if expected_version is not None and (old.version_text if old else "") != expected_version:
                    raise PackageError("Installed version changed since review")
                retained = None
                if update:
                    if old is None:
                        raise PackageError(f"Cannot update uninstalled mod: {manifest.id}")
                    if manifest.version <= old.version:
                        raise PackageError("Update version must be higher than installed version")
                    for dependent in installed.values():
                        constraint = dependent.requires.get(manifest.id)
                        if dependent.id != manifest.id and constraint and not constraint.accepts(manifest.version):
                            raise PackageError(f"Update would break installed dependency: {dependent.id} requires {manifest.id} {constraint.text}")
                    retained = self._new_backup(old)
                    self._update_move(payload, target, retained)
                else:
                    if old is not None or target.exists() or _linked(target):
                        raise PackageError(f"Mod already installed: {manifest.id}; use update")
                    self._install_move(payload, target)
                return {"status": "updated" if update else "installed", "id": manifest.id,
                        "version": manifest.version_text, "retained": str(retained) if retained else None,
                        "runtime_allowed": False}
            finally:
                # Preserve staging if a transaction remains unresolved.
                if not self.journal.exists():
                    shutil.rmtree(stage)

    def uninstall(self, mid: str) -> dict:
        mid = mod_id(mid)
        with self._writer():
            installed = self._installed()
            old = installed.get(mid)
            if old is None:
                raise PackageError(f"Mod is not installed: {mid}")
            dependents = sorted(m.id for m in installed.values() if mid in m.requires)
            if dependents:
                raise PackageError("Cannot uninstall; required by installed packages: " + ", ".join(dependents))
            target = self.mods / mid
            backup = self._new_backup(old)
            self._begin("uninstall", target, None, backup)
            try:
                os.rename(target, backup)
            except OSError:
                if target.is_dir() and not backup.exists():
                    self._end()
                raise
            self._end()
            return {"status": "uninstalled", "id": mid, "version": old.version_text,
                    "retained": str(backup), "runtime_allowed": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, help="Dedicated SBSE state directory (default: LOCALAPPDATA/SBSE)")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    for name in ("install", "update"):
        action = actions.add_parser(name)
        action.add_argument("archive", type=Path)
    uninstall = actions.add_parser("uninstall")
    uninstall.add_argument("id")
    args = parser.parse_args()
    try:
        store = PackageStore(args.state_dir if args.state_dir is not None else default_state_dir())
        if args.action == "list":
            result = {"status": "ok", "mods_dir": str(store.mods), "packages": [
                {"id": m.id, "name": m.name, "version": m.version_text}
                for m in sorted(store.inventory().values(), key=lambda m: m.id)], "runtime_allowed": False}
        elif args.action == "uninstall":
            result = store.uninstall(args.id)
        else:
            result = store.install(args.archive, update=args.action == "update")
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, PackageError, ManifestError, ProfileError, RuntimeError, UnicodeError) as error:
        print(json.dumps({"status": "package_error", "errors": [str(error)], "runtime_allowed": False}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
