"""Checksum-verified snapshots of explicitly selected Slotbound save files."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import uuid

from .profiles import ProfileError, default_state_dir, parse_json
from .packages import _linked

SAVE_NAMES = ("save_fallback.dat", "save_fallback.bak")
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_METADATA = 16384


class BackupError(ValueError):
    pass


def _guard(path: Path, *, no_live_save: bool = False) -> Path:
    path = path.absolute()
    if path == path.parent:
        raise BackupError("Filesystem root is not a supported directory")
    for ancestor in (path, *path.parents):
        if _linked(ancestor) or (ancestor.exists() and not ancestor.is_dir()):
            raise BackupError(f"Linked or invalid directory: {ancestor}")
        if (ancestor / "Slotbound.exe").exists() or (ancestor / "Slotbound.dat").exists():
            raise BackupError("Refusing to use a Slotbound game installation")
        if no_live_save and ancestor.name.lower() in ("slotbound", "slotbound_full"):
            raise BackupError("Choose a separate backup or export directory, not a live save location")
    return path.resolve()


def _signature(path: Path) -> tuple[int, int, int]:
    if _linked(path):
        raise BackupError(f"Linked save file is not allowed: {path.name}")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
        raise BackupError(f"Expected a regular file no larger than 64 MiB: {path.name}")
    return info.st_size, info.st_mtime_ns, info.st_ino


def _digest(path: Path, destination: Path | None = None) -> dict:
    before = _signature(path)
    hasher = hashlib.sha256()
    count = 0
    output = destination.open("xb") if destination else None
    try:
        with path.open("rb") as stream:
            while block := stream.read(1024 * 1024):
                count += len(block)
                if count > before[0] or count > MAX_FILE_BYTES:
                    raise BackupError(f"File grew during copying: {path.name}")
                hasher.update(block)
                if output:
                    output.write(block)
        if output:
            output.flush()
            os.fsync(output.fileno())
    finally:
        if output:
            output.close()
    if count != before[0] or _signature(path) != before:
        raise BackupError(f"File changed during reading: {path.name}")
    return {"bytes": count, "sha256": hasher.hexdigest()}


def _snapshot_name(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise BackupError("Invalid snapshot ID")
    return value


class SaveBackups:
    def __init__(self, state: Path):
        self.state = _guard(state, no_live_save=True)
        self.root = self.state / "save-backups"

    def _check(self):
        _guard(self.root, no_live_save=True)

    def _manifest(self, folder: Path, snapshot: str) -> dict:
        _guard(folder, no_live_save=True)
        manifest_file = folder / "snapshot.json"
        if _linked(manifest_file) or not manifest_file.is_file():
            raise BackupError("Snapshot metadata is missing or linked")
        with manifest_file.open("rb") as stream:
            raw = stream.read(MAX_METADATA + 1)
        if len(raw) > MAX_METADATA:
            raise BackupError("Snapshot metadata exceeds size limit")
        record = parse_json(raw.decode("utf-8-sig"))
        if (not isinstance(record, dict) or set(record) != {"schema_version", "id", "created_utc", "files"}
                or type(record["schema_version"]) is not int or record["schema_version"] != 1
                or record["id"] != snapshot or not isinstance(record["created_utc"], str)):
            raise BackupError("Invalid snapshot metadata")
        files = record["files"]
        if not isinstance(files, dict) or not files or not set(files).issubset(SAVE_NAMES):
            raise BackupError("Snapshot contains unexpected save names")
        for name, entry in files.items():
            if (not isinstance(entry, dict) or set(entry) != {"bytes", "sha256"}
                    or type(entry["bytes"]) is not int or not 0 <= entry["bytes"] <= MAX_FILE_BYTES
                    or not isinstance(entry["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])):
                raise BackupError(f"Invalid snapshot fingerprint: {name}")
        payload = folder / "files"
        _guard(payload, no_live_save=True)
        if not payload.is_dir() or {p.name for p in payload.iterdir()} != set(files):
            raise BackupError("Snapshot payload files do not match metadata")
        return record

    def _verify(self, folder: Path, snapshot: str) -> dict:
        record = self._manifest(folder, snapshot)
        for name, expected in record["files"].items():
            if _digest(folder / "files" / name) != expected:
                raise BackupError(f"Snapshot checksum mismatch: {name}")
        return record

    def create(self, source: Path, *, confirm_closed: bool = False) -> dict:
        if not confirm_closed:
            raise BackupError("Close Slotbound and confirm --confirm-closed before reading saves")
        self._check()
        source = _guard(source)
        if not source.is_dir():
            raise BackupError("Explicit save directory does not exist")
        if self.root.is_relative_to(source) or source.is_relative_to(self.root):
            raise BackupError("Save source and backup storage must be separate")
        files = {name: _signature(source / name) for name in SAVE_NAMES
                 if (source / name).exists() or _linked(source / name)}
        if not files:
            raise BackupError("No recognized save_fallback.dat or save_fallback.bak files found")
        self.root.mkdir(parents=True, exist_ok=True)
        self._check()
        sid = uuid.uuid4().hex
        stage = Path(tempfile.mkdtemp(prefix=".save-backup-", dir=self.root))
        try:
            payload = stage / "files"
            payload.mkdir()
            fingerprints = {name: _digest(source / name, payload / name) for name in files}
            observed = {name: _signature(source / name) for name in SAVE_NAMES
                        if (source / name).exists() or _linked(source / name)}
            if observed != files:
                raise BackupError("Save file set changed during backup")
            metadata = {"schema_version": 1, "id": sid,
                        "created_utc": datetime.now(timezone.utc).isoformat(), "files": fingerprints}
            with (stage / "snapshot.json").open("xb") as stream:
                stream.write((json.dumps(metadata, indent=2, sort_keys=True) + "\n").encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            self._verify(stage, sid)
            target = self.root / sid
            if target.exists() or _linked(target):
                raise BackupError("Snapshot ID already exists")
            os.rename(stage, target)
            return {"status": "backed_up", "snapshot": sid, "files": fingerprints,
                    "runtime_allowed": False}
        finally:
            if stage.exists():
                shutil.rmtree(stage)

    def list(self) -> list[dict]:
        self._check()
        if not self.root.exists():
            return []
        result = []
        for folder in sorted(self.root.iterdir()):
            if folder.name.startswith(".save-backup-"):
                continue  # interrupted staging, not a published snapshot
            sid = _snapshot_name(folder.name)
            record = self._manifest(folder, sid)
            result.append({"snapshot": sid, "created_utc": record["created_utc"],
                           "files": sorted(record["files"])})
        return result

    def verify(self, sid: str) -> dict:
        self._check()
        sid = _snapshot_name(sid)
        record = self._verify(self.root / sid, sid)
        return {"status": "verified", "snapshot": sid, "files": record["files"],
                "runtime_allowed": False}

    def compare(self, sid: str, source: Path, *, confirm_closed: bool = False) -> dict:
        """Compare recognized live files to a verified snapshot, without restoring."""
        if not confirm_closed:
            raise BackupError("Close Slotbound before comparing saves")
        expected = self.verify(sid)["files"]
        source = _guard(source)
        if not source.is_dir() or source.is_relative_to(self.root) or self.root.is_relative_to(source):
            raise BackupError("Expected separate save directory")
        changes = {}
        current = {}
        for name in SAVE_NAMES:
            path = source / name
            if _linked(path):
                raise BackupError("Linked save file refused")
            if path.exists():
                actual = _digest(path)
                current[name] = actual
                if name not in expected:
                    changes[name] = "added"
                elif actual != expected[name]:
                    changes[name] = "changed"
            elif name in expected:
                changes[name] = "missing"
        result = {"status": "changed" if changes else "unchanged", "changes": changes}
        if changes and "save_fallback.dat" in expected and "save_fallback.bak" in current:
            result["backup_matches_previous_primary"] = (
                current["save_fallback.bak"] == expected["save_fallback.dat"])
        return result

    def export(self, sid: str, destination: Path) -> dict:
        self._check()
        sid = _snapshot_name(sid)
        original = destination.absolute()
        destination = _guard(destination, no_live_save=True)
        if original.exists() or _linked(original) or destination.exists() or not destination.parent.is_dir():
            raise BackupError("Export requires an unused directory name under an existing parent")
        if destination.is_relative_to(self.root):
            raise BackupError("Export destination cannot be in backup storage")
        folder = self.root / sid
        record = self._verify(folder, sid)
        stage = Path(tempfile.mkdtemp(prefix=".save-export-", dir=destination.parent))
        try:
            for name, expected in record["files"].items():
                if _digest(folder / "files" / name, stage / name) != expected:
                    raise BackupError(f"Backup changed during export: {name}")
            if destination.exists() or _linked(destination):
                raise BackupError("Export destination became occupied")
            os.rename(stage, destination)
            return {"status": "exported", "snapshot": sid, "path": str(destination),
                    "files": sorted(record["files"]), "runtime_allowed": False}
        finally:
            if stage.exists():
                shutil.rmtree(stage)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("create")
    create.add_argument("--save-dir", required=True, type=Path)
    create.add_argument("--confirm-closed", action="store_true")
    sub.add_parser("list")
    verify = sub.add_parser("verify")
    verify.add_argument("snapshot")
    export = sub.add_parser("export")
    export.add_argument("snapshot")
    export.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        store = SaveBackups(args.state_dir if args.state_dir is not None else default_state_dir())
        if args.action == "create":
            result = store.create(args.save_dir, confirm_closed=args.confirm_closed)
        elif args.action == "list":
            result = {"status": "ok", "snapshots": store.list(), "runtime_allowed": False}
        elif args.action == "verify":
            result = store.verify(args.snapshot)
        else:
            result = store.export(args.snapshot, args.output_dir)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, BackupError, ProfileError, RuntimeError, UnicodeError) as error:
        print(json.dumps({"status": "backup_error", "errors": [str(error)], "runtime_allowed": False}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
