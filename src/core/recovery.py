"""Explicit package rollback and interrupted-transaction recovery."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile

from .packages import (ALLOWED_SUFFIXES, MAX_ENTRIES, MAX_ENTRY_BYTES,
                       MAX_UNPACKED_BYTES, PackageError, PackageStore, _linked)
from .plugin_manifest import ManifestError, mod_id, read_manifest, version
from .profiles import ProfileError, default_state_dir, parse_json

_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_STAGING = re.compile(r"\.package-stage-[a-z0-9_]{8,32}")


def snapshot_id(name: str) -> tuple[str, str]:
    parts = name.split("--")
    if len(parts) != 3 or not re.fullmatch(r"[0-9a-f]{32}", parts[2]):
        raise PackageError("Invalid retained package snapshot ID")
    mid = mod_id(parts[0])
    version(parts[1])
    return mid, parts[1]


def _relative(value: object, length: int) -> tuple[str, ...]:
    if not isinstance(value, str) or len(value) > 500:
        raise PackageError("Invalid transaction path")
    parts = tuple(value.replace(chr(92), "/").split("/"))
    if len(parts) != length or any(p in ("", ".", "..") or ":" in p or "\x00" in p for p in parts):
        raise PackageError("Invalid transaction path")
    return parts


def _ordinary_dir(path: Path) -> bool:
    if _linked(path) or (path.exists() and not path.is_dir()):
        raise PackageError(f"Linked or invalid package directory: {path}")
    return path.is_dir()


def _copy_retained(source: Path, destination: Path) -> None:
    """Copy only bounded regular package files, preserving the history snapshot."""
    if not _ordinary_dir(source):
        raise PackageError("Retained package is absent")
    destination.mkdir()
    stack = [(source, destination, (source.name,))]
    seen: set[str] = set()
    count = total = 0
    while stack:
        current, target, prefix = stack.pop()
        for entry in sorted(current.iterdir(), key=lambda p: p.name):
            parts = (*prefix, entry.name)
            relative = "/".join(parts)
            name = entry.name
            if (len(parts) > 16 or len(relative) > 240 or not re.fullmatch(r"[A-Za-z0-9_. -]+", name)
                    or name.startswith(" ") or name.endswith((" ", "."))
                    or name.split(".")[0].upper() in _RESERVED or _linked(entry)):
                raise PackageError(f"Unsafe retained file path: {relative}")
            key = relative.casefold()
            if key in seen:
                raise PackageError(f"Case collision in retained package: {relative}")
            seen.add(key)
            count += 1
            if count > MAX_ENTRIES:
                raise PackageError("Retained package entry limit exceeded")
            dst = target / name
            before = entry.stat()
            if stat.S_ISDIR(before.st_mode):
                dst.mkdir()
                stack.append((entry, dst, parts))
            elif stat.S_ISREG(before.st_mode):
                if entry.suffix.lower() not in ALLOWED_SUFFIXES or before.st_size > MAX_ENTRY_BYTES:
                    raise PackageError(f"Unsupported retained file: {relative}")
                written = 0
                with entry.open("rb") as incoming, dst.open("xb") as output:
                    while block := incoming.read(1024 * 1024):
                        written += len(block)
                        total += len(block)
                        if written > before.st_size or written > MAX_ENTRY_BYTES or total > MAX_UNPACKED_BYTES:
                            raise PackageError("Retained package size changed or exceeds limit")
                        output.write(block)
                after = entry.stat()
                if written != before.st_size or (before.st_size, before.st_mtime_ns, before.st_ino) != (
                        after.st_size, after.st_mtime_ns, after.st_ino):
                    raise PackageError(f"Retained file changed during copy: {relative}")
            else:
                raise PackageError(f"Not a regular retained file: {relative}")


class RecoveryStore(PackageStore):
    def _snapshot(self, name: str):
        mid, expected = snapshot_id(name)
        wrapper = self.history / name
        if not _ordinary_dir(wrapper):
            raise PackageError("Retained snapshot does not exist")
        package = wrapper / mid
        if not _ordinary_dir(package):
            raise PackageError("Snapshot contains no retained package")
        manifest = read_manifest(package)
        if manifest.version_text != expected:
            raise PackageError("Retained snapshot version does not match its ID")
        return package, manifest

    def history_list(self) -> list[dict]:
        self._check()
        self._check_pending()
        if not self.history.exists():
            return []
        result = []
        for wrapper in sorted(self.history.iterdir()):
            if not _ordinary_dir(wrapper):
                raise PackageError(f"Unexpected history entry: {wrapper.name}")
            mid, _ = snapshot_id(wrapper.name)
            if not (wrapper / mid).exists() and not _linked(wrapper / mid):
                continue  # empty wrapper from an aborted move
            _, manifest = self._snapshot(wrapper.name)
            result.append({"snapshot": wrapper.name, "id": mid, "version": manifest.version_text})
        return result

    def restore(self, name: str) -> dict:
        with self._writer():
            source, wanted = self._snapshot(name)
            installed = self._installed()
            old = installed.get(wanted.id)
            if old is not None and old.version == wanted.version:
                raise PackageError("Same-version restore is not supported; remove active copy first")
            for dependent in installed.values():
                constraint = dependent.requires.get(wanted.id)
                if dependent.id != wanted.id and constraint and not constraint.accepts(wanted.version):
                    raise PackageError(f"Restore would break installed dependency: {dependent.id}")
            target = self.mods / wanted.id
            if old is None and (target.exists() or _linked(target)):
                raise PackageError("Restore target is not an ordinary installed package")
            stage = Path(tempfile.mkdtemp(prefix=".package-stage-", dir=self.root))
            try:
                payload = stage / wanted.id
                _copy_retained(source, payload)
                if read_manifest(payload) != wanted:
                    raise PackageError("Retained manifest changed during copy")
                backup = None
                if old is None:
                    self._install_move(payload, target, action="restore")
                else:
                    backup = self._new_backup(old)
                    self._update_move(payload, target, backup, action="restore")
                return {"status": "restored", "id": wanted.id, "version": wanted.version_text,
                        "retained_original": name, "replaced_snapshot": backup.parent.name if backup else None,
                        "runtime_allowed": False}
            finally:
                if not self.journal.exists():
                    shutil.rmtree(stage)

    def _read_transaction(self) -> dict | None:
        self._check()
        if not self.journal.exists():
            return None
        with self.journal.open("rb") as stream:
            raw = stream.read(16385)
        if len(raw) > 16384:
            raise PackageError("Oversized transaction journal")
        record = parse_json(raw.decode("utf-8-sig"))
        if (not isinstance(record, dict) or set(record) != {"schema_version", "action", "target", "staged", "retained"}
                or type(record["schema_version"]) is not int or record["schema_version"] != 1
                or record["action"] not in ("install", "update", "uninstall", "restore")):
            raise PackageError("Invalid transaction journal")
        action = record["action"]
        target_parts = _relative(record["target"], 2)
        mid = mod_id(target_parts[1])
        if target_parts[0] != "mods":
            raise PackageError("Transaction target must be in the managed mods directory")
        stage = backup = None
        expected = None
        if record["staged"] is not None:
            parts = _relative(record["staged"], 2)
            if not _STAGING.fullmatch(parts[0]) or parts[1] != mid:
                raise PackageError("Invalid transaction staging path")
            _ordinary_dir(self.root / parts[0])
            stage = self.root.joinpath(*parts)
        if record["retained"] is not None:
            parts = _relative(record["retained"], 3)
            if parts[0] != self.history.name or parts[2] != mid:
                raise PackageError("Invalid transaction history path")
            snap_mid, expected = snapshot_id(parts[1])
            if snap_mid != mid:
                raise PackageError("Transaction snapshot ID mismatch")
            _ordinary_dir(self.history / parts[1])
            backup = self.root.joinpath(*parts)
        if ((action in ("install", "restore", "update") and stage is None)
                or (action == "install" and backup is not None)
                or (action == "update" and backup is None)
                or (action == "uninstall" and (stage is not None or backup is None))):
            raise PackageError("Invalid transaction path combination")
        return {"action": action, "id": mid, "target": self.root.joinpath(*target_parts),
                "stage": stage, "backup": backup, "old_version": expected}

    def _assess(self, tx: dict) -> str:
        def manifest_if_present(path):
            return read_manifest(path) if path is not None and _ordinary_dir(path) else None

        target = manifest_if_present(tx["target"])
        stage = manifest_if_present(tx["stage"])
        backup = manifest_if_present(tx["backup"])
        expected = tx["old_version"]
        if backup is not None and backup.version_text != expected:
            raise PackageError("Retained version does not match transaction")
        if tx["action"] == "uninstall":
            if target and not backup and target.version_text == expected:
                return "clear_aborted"
            if backup and not target:
                return "finalize_completed"
        elif tx["backup"] is None:
            if target and not stage:
                return "finalize_completed"
            if stage and not target:
                return "clear_aborted"
        else:
            if backup and not target:
                return "restore_previous"
            if target and backup and not stage:
                valid = target.version != backup.version if tx["action"] == "restore" else target.version > backup.version
                if valid:
                    return "finalize_completed"
            if target and not backup and target.version_text == expected:
                return "clear_aborted"
        raise PackageError("Ambiguous transaction state; preserve journal and files for manual inspection")

    def inspect(self) -> dict:
        tx = self._read_transaction()
        if tx is None:
            return {"status": "no_pending_transaction", "runtime_allowed": False,
                    "lock_present": self.lock.exists()}
        return {"status": "recovery_ready", "action": tx["action"], "id": tx["id"],
                "recommendation": self._assess(tx), "lock_present": self.lock.exists(),
                "runtime_allowed": False}

    def recover(self) -> dict:
        self._check()
        if not self.journal.exists():
            return self.inspect()
        with self._writer(allow_pending=True):
            tx = self._read_transaction()
            if tx is None:
                return {"status": "no_pending_transaction", "runtime_allowed": False}
            recommendation = self._assess(tx)
            if recommendation == "restore_previous":
                os.rename(tx["backup"], tx["target"])
            self._end()
            # Do not delete staged copies or snapshots during recovery.
            return {"status": "recovered", "action": tx["action"], "id": tx["id"],
                    "resolution": recommendation, "runtime_allowed": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("history")
    sub.add_parser("inspect")
    recover = sub.add_parser("recover")
    recover.add_argument("--apply", action="store_true", help="Explicitly apply the safe recovery plan")
    restore = sub.add_parser("restore")
    restore.add_argument("snapshot", help="Exact snapshot ID returned by history")
    args = parser.parse_args()
    try:
        store = RecoveryStore(args.state_dir if args.state_dir is not None else default_state_dir())
        if args.action == "history":
            result = {"status": "ok", "snapshots": store.history_list(), "runtime_allowed": False}
        elif args.action == "restore":
            result = store.restore(args.snapshot)
        elif args.action == "recover" and args.apply:
            result = store.recover()
        else:
            result = store.inspect()
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, PackageError, ManifestError, ProfileError, RuntimeError, UnicodeError) as error:
        print(json.dumps({"status": "recovery_error", "errors": [str(error)], "runtime_allowed": False}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
