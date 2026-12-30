"""Independent LÖVE manager bridge: synthetic demo or explicit persistent SBSE state."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote, unquote_to_bytes
import zipfile
import uuid

from .controller import ERRORS, Manager, ROOT, create_demo
from src.core.packages import MAX_ARCHIVE_BYTES, stage_zip
from src.core.save_backup import _guard
from src.compatibility import check, live
from src.runtime.adapter_receipt import read_receipt

MAX_STATE = 1024 * 1024
MAX_REQUEST = 4096
COMMANDS = {
    "request": 1, "unrequest": 1, "profile": 1, "copy_profile": 0,
    "install_sample": 1, "update_sample": 1, "uninstall": 1, "restore": 1,
    "toggle_greeting": 1, "backup": 0, "verify": 1, "export": 1,
    "refresh": 0, "scan": 0, "inspect_zip": 0, "apply_zip": 1, "cancel_zip": 0,
    "set_setting": 3, "reset_setting": 2, "reset_settings": 1,
    "new_profile": 0, "delete_profile": 1,
}
SAMPLES = frozenset({"example.core", "example.hello"})
ARCHIVE_FILES = {
    "main.lua": "sdk/native_preview/main.lua",
    "conf.lua": "sdk/native_preview/conf.lua",
    "menu_model.lua": "src/ui/menu_model.lua",
    "love_menu.lua": "src/ui/love_menu.lua",
    "host_overlay.lua": "src/ui/host_overlay.lua",
    "cooperative_adapter.lua": "src/runtime/cooperative_adapter.lua",
    "sbse_runtime.lua": "src/runtime/sbse_runtime.lua",
}


class BridgeError(ValueError):
    pass


def encode_record(*fields: object) -> str:
    return "\t".join(quote(str(field), safe="") for field in fields) + "\n"


def decode_request(payload: bytes) -> tuple[int, str, list[str]]:
    if not payload or len(payload) > MAX_REQUEST or not payload.endswith(b"\n") or payload.count(b"\n") != 1:
        raise BridgeError("Invalid request length or framing")
    try:
        tokens = payload[:-1].decode("ascii").split("\t")
        if any(not re.fullmatch(r"(?:[A-Za-z0-9_.~-]|%[0-9A-Fa-f]{2})*", token) for token in tokens):
            raise BridgeError("Invalid request encoding")
        fields = [unquote_to_bytes(token).decode("utf-8") for token in tokens]
    except UnicodeError as exc:
        raise BridgeError("Invalid request text") from exc
    if any("\x00" in field or len(field) > 256 for field in fields):
        raise BridgeError("Invalid request field")
    if len(fields) < 3 or fields[0] != "SBSE_ACTION" or not re.fullmatch(r"[1-9][0-9]{0,8}", fields[1]):
        raise BridgeError("Invalid action header")
    sequence, command, args = int(fields[1]), fields[2], fields[3:]
    if command not in COMMANDS or len(args) != COMMANDS[command]:
        raise BridgeError("Unsupported action or argument count")
    return sequence, command, args


def encode_state(view: dict, ack: int, message: str, *, mode: str = "demo", review: dict | None = None, save_source: Path | None = None) -> bytes:
    """Render a bounded, data-only protocol; no Lua code is generated/evaluated."""
    if mode not in {"demo", "persistent"} or view.get("runtime_allowed") is not False:
        raise BridgeError("Unsupported mode or runtime-authorizing snapshot")
    plan, compat = view["plan"], view["compatibility"]
    lines = [encode_record("SBSE_MENU", "1", ack, view["active_profile"] or "",
                           plan["status"], compat["status"], compat.get("build_id") or "",
                           "false", message)]
    if mode == "persistent":
        lines.append(encode_record("MODE", mode))
        lines.append(encode_record("SAVE_SOURCE", str(save_source) if save_source else ""))
        # Diagnostic data only; the runtime flag remains denied.
        lines.append(encode_record("COMPAT_REASON", str(compat.get("reason", ""))[:500]))
        for name in check.REQUIRED_FILES:
            if name in compat.get("fingerprints", {}):
                digest = compat["fingerprints"][name]
                if digest is None:
                    digest = ""
                if not isinstance(digest, str) or (digest and not re.fullmatch(r"[0-9a-f]{64}", digest)):
                    raise BridgeError("Malformed compatibility fingerprint")
                lines.append(encode_record("FINGERPRINT", name, digest))
    if review is not None:
        if mode != "persistent":
            raise BridgeError("ZIP review is persistent-only")
        lines.append(encode_record("IMPORT", *(review[k] for k in
                     ("id", "name", "version", "old_version", "action", "sha256"))))
    lines.extend(encode_record("PROFILE", name) for name in view["profiles"])
    for row in view["mods"]:
        manifest = row["manifest"] or {}
        config = json.dumps(row["config"], ensure_ascii=True, sort_keys=True)
        lines.append(encode_record("MOD", row["id"], row["name"], row["version"], row["status"],
                                   row["order"] or "", "true" if row["installed"] else "false",
                                   manifest.get("description", ""), config,
                                   "true" if row["requested"] else "false"))
        if mode == "persistent":
            def wire(value):
                return json.dumps(value) if type(value) is bool else str(value)
            for setting in row.get("settings", []):
                lines.append(encode_record("SETTING", row["id"], setting["key"], setting["type"],
                             setting["label"], setting["state"], wire(setting["value"]), wire(setting["default"]),
                             setting.get("min", ""), setting.get("max", ""), setting.get("step", ""),
                             *setting.get("options", [])))
    lines.extend(encode_record("PLAN", error) for error in plan["errors"])
    lines.extend(encode_record("HISTORY", entry["snapshot"], entry["id"], entry["version"])
                 for entry in view["history"])
    lines.extend(encode_record("BACKUP", entry["snapshot"], entry["created_utc"], ", ".join(entry["files"]))
                 for entry in view["backups"])
    lines.extend(encode_record("ERROR", name, error) for name, error in sorted(view["errors"].items()))
    lines.append(encode_record("END"))
    result = "".join(lines).encode("ascii")
    if len(result) > MAX_STATE:
        raise BridgeError("Preview snapshot exceeds size limit")
    return result


def build_archive(destination: Path) -> Path:
    """Reproducible archive of explicitly allowed original source files."""
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, source in sorted(ARCHIVE_FILES.items()):
            item = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            item.compress_type = zipfile.ZIP_DEFLATED
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            archive.writestr(item, (ROOT / source).read_bytes(), compress_type=zipfile.ZIP_DEFLATED,
                             compresslevel=9)
    return destination


class PreviewBridge:
    """Only fixed local demo actions on the actual manager service; no arbitrary paths."""

    def __init__(self, parent: Path | None = None):
        self.manager, self.workspace = create_demo(parent)
        self._init_mailbox("demo", "Ready. Demo packages and synthetic saves only.")

    def _init_mailbox(self, mode: str, message: str) -> None:
        self.mode = mode
        self.mailbox = self.workspace / "menu-bridge"
        self.mailbox.mkdir()
        self.state_path = self.mailbox / "state.txt"
        self.request_path = self.mailbox / "request.txt"
        self.ack = 0
        self.message = message
        self.publish()

    def publish(self) -> None:
        view = self.manager.snapshot()
        payload = encode_state(view, self.ack, self.message, mode=self.mode, review=getattr(self, "review", None),
                               save_source=getattr(self, "save_source", None))
        temporary = self.mailbox / "state.tmp"
        with temporary.open("xb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            # Windows can briefly deny replacement while LÖVE is reading the old snapshot.
            for attempt in range(10):
                try:
                    os.replace(temporary, self.state_path)
                    break
                except PermissionError:
                    if attempt == 9:
                        raise
                    time.sleep(0.025)
        finally:
            temporary.unlink(missing_ok=True)
        self._last_view = view

    def _sample(self, mid: str) -> str:
        if mid not in SAMPLES:
            raise BridgeError("Only the checked-in sample package IDs are accepted")
        return mid

    def dispatch(self, command: str, args: list[str]) -> str:
        if command not in COMMANDS or len(args) != COMMANDS[command]:
            raise BridgeError("Unsupported action")
        view = self.manager.snapshot()
        profile = view["active_profile"]
        if command in ("request", "unrequest"):
            self.manager.request(self._sample(args[0]), command == "request", profile)
            return "Profile request changed."
        if command == "profile":
            self.manager.select_profile(args[0])
            return "Profile selected."
        if command == "copy_profile":
            names = set(view["profiles"])
            name = next((f"profile-{n}" for n in range(1, 101) if f"profile-{n}" not in names), None)
            if name is None:
                raise BridgeError("No available demo profile name")
            self.manager.create_profile(name, copy_from=profile)
            self.manager.select_profile(name)
            return f"Created and selected {name}."
        if command == "install_sample":
            mid = self._sample(args[0])
            self.manager.install(self.workspace / "archives" / f"{mid}-1.0.0.zip")
            return f"Installed {mid} 1.0.0."
        if command == "update_sample":
            if args[0] != "example.hello":
                raise BridgeError("Only Example Hello has a demo update")
            self.manager.install(self.workspace / "archives/example.hello-1.1.0.zip", update=True)
            return "Updated Example Hello to 1.1.0; previous version retained."
        if command == "uninstall":
            self.manager.uninstall(self._sample(args[0]))
            return "Package removed; retained version available in Recovery."
        if command == "restore":
            if args[0] not in {h["snapshot"] for h in view["history"]}:
                raise BridgeError("Select a retained snapshot from this demo")
            self.manager.restore(args[0])
            return "Retained package restored."
        if command == "toggle_greeting":
            if args[0] != "example.hello":
                raise BridgeError("Only Example Hello has a demo setting")
            row = next((r for r in view["mods"] if r["id"] == args[0] and r["installed"]), None)
            if row is None:
                raise BridgeError("Install the sample first")
            value = "Hello from SBSE" if row["config"].get("greeting") != "Hello from SBSE" else "SBSE"
            self.manager.set_config(args[0], "greeting", json.dumps(value), profile)
            return f"Greeting set to {value}."
        if command == "backup":
            self.manager.backup(self.workspace / "synthetic-saves", confirm_closed=True)
            return "Created verified synthetic save snapshot."
        if command in ("verify", "export"):
            if args[0] not in {b["snapshot"] for b in view["backups"]}:
                raise BridgeError("Select a snapshot from this demo")
            if command == "verify":
                self.manager.verify_backup(args[0])
                return "Snapshot checksums verified."
            # Use a fresh name within this demo only; never accepts an arbitrary destination.
            destination = next((self.workspace / f"save-export-{n}" for n in range(1, 1001)
                                if not (self.workspace / f"save-export-{n}").exists()), None)
            if destination is None:
                raise BridgeError("Demo export limit reached")
            self.manager.export_backup(args[0], destination)
            return f"Exported verified synthetic save to {destination.name}."
        raise BridgeError("Unsupported action")

    def poll(self) -> bool:
        if not self.request_path.exists() and not self.request_path.is_symlink():
            return False
        info = self.request_path.lstat()
        if not stat.S_ISREG(info.st_mode) or self.request_path.is_symlink():
            raise BridgeError("Refusing non-regular action file")
        with self.request_path.open("rb") as stream:
            payload = stream.read(MAX_REQUEST + 1)
        self.request_path.unlink()
        try:
            seq, command, args = decode_request(payload)
            if seq != self.ack + 1:
                raise BridgeError("Duplicate or out-of-order action refused")
        except BridgeError as exc:
            self.message = f"Request rejected: {exc}"
            self.publish()
            return True
        self.ack = seq  # Accepted sequence, even if the requested operation is refused.
        try:
            self.message = self.dispatch(command, args)
        except ERRORS as exc:
            self.message = f"Action refused: {exc}"
        self.publish()
        return True



class PersistentBridge(PreviewBridge):
    """Real package/profile store through the native UI, never game runtime.

    Unlike the demo, this mode accepts installed package IDs. The mailbox and
    original Lua archive live in a separate temporary workspace. No command
    may accept an arbitrary file path or execute a package. Save backup reads
    only from a separately supplied launch-time source, never writes to it.
    """

    ALLOWED = frozenset({"request", "unrequest", "profile", "copy_profile",
                         "uninstall", "restore", "verify", "refresh", "scan",
                         "inspect_zip", "apply_zip", "cancel_zip", "set_setting", "reset_setting", "reset_settings",
                         "new_profile", "delete_profile", "backup", "export"})

    def __init__(self, state: Path, parent: Path | None = None, *, save_source: Path | None = None):
        self.manager = Manager(state)
        self.save_source = _guard(save_source) if save_source is not None else None
        if self.save_source is not None:
            if not self.save_source.is_dir():
                raise BridgeError("Explicit save source must be an existing directory")
            if (self.manager.root.is_relative_to(self.save_source)
                    or self.save_source.is_relative_to(self.manager.root)):
                raise BridgeError("Save source must be separate from the SBSE library")
        self.review = None
        self._temporary = tempfile.TemporaryDirectory(prefix="SBSE-native-session-", dir=parent)
        self.workspace = Path(self._temporary.name).resolve()
        try:
            if self.workspace.is_relative_to(self.manager.root) or self.manager.root.is_relative_to(self.workspace):
                raise BridgeError("The transient mailbox must be separate from persistent state")
            if self.save_source is not None and (self.workspace.is_relative_to(self.save_source)
                    or self.save_source.is_relative_to(self.workspace)):
                raise BridgeError("Save source must be separate from the temporary mailbox")
            self._init_mailbox("persistent", "Ready. Local packages only; game runtime disabled.")
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        self._temporary.cleanup()

    @staticmethod
    def _digest(path: Path) -> str:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or path.is_symlink()
                or info.st_nlink != 1 or not 0 < info.st_size <= MAX_ARCHIVE_BYTES):
            raise BridgeError("Expected a regular, unlinked ZIP of at most 64 MiB")
        digest = hashlib.sha256()
        total = 0
        with path.open("rb") as stream:
            while block := stream.read(1024 * 1024):
                total += len(block)
                if total > MAX_ARCHIVE_BYTES:
                    raise BridgeError("ZIP exceeded its size limit")
                digest.update(block)
        if total != info.st_size:
            raise BridgeError("ZIP changed during review")
        return digest.hexdigest()

    def _inspect_upload(self) -> str:
        if self.review is not None:
            raise BridgeError("Finish or cancel the current review first")
        source = self.mailbox / "upload.zip"
        reviewed = self.mailbox / "review.zip"
        if reviewed.exists() or reviewed.is_symlink():
            raise BridgeError("Unfinished ZIP review; restart the manager")
        moved = False
        try:
            digest = self._digest(source)
            os.rename(source, reviewed)
            moved = True
            with tempfile.TemporaryDirectory(prefix="inspect-", dir=self.workspace) as stage:
                _, manifest = stage_zip(reviewed, Path(stage))
            if self._digest(reviewed) != digest:
                raise BridgeError("ZIP changed during review")
            old = self.manager.packages.inventory().get(manifest.id)
            if old and manifest.version <= old.version:
                raise BridgeError("Update version must be higher than installed version")
            self.review = {"id": manifest.id, "name": manifest.name, "version": manifest.version_text,
                           "old_version": old.version_text if old else "",
                           "action": "update" if old else "install", "sha256": digest}
            return "ZIP validated. Review the package before confirming."
        finally:
            if self.review is None:
                # Remove only the fixed temporary file, never a directory or its contents.
                target = reviewed if moved else source
                if target.is_symlink() or target.is_file():
                    target.unlink(missing_ok=True)

    def _cancel_upload(self) -> str:
        for name in ("review.zip", "upload.zip"):
            target = self.mailbox / name
            if target.is_symlink() or target.is_file():
                target.unlink(missing_ok=True)
        self.review = None
        return "ZIP review cancelled. No package changed."

    def _apply_upload(self, digest: str) -> str:
        review = self.review
        if review is None or digest != review["sha256"]:
            raise BridgeError("No matching ZIP review")
        reviewed = self.mailbox / "review.zip"
        try:
            if self._digest(reviewed) != digest:
                raise BridgeError("Reviewed ZIP changed; drop it again")
            old = self.manager.packages.inventory().get(review["id"])
            if (old.version_text if old else "") != review["old_version"]:
                raise BridgeError("Installed version changed; drop the ZIP again")
            result = self.manager.install(reviewed, update=review["action"] == "update",
                                          expected_version=review["old_version"])
            return f"{result['status'].capitalize()} {result['id']} {result['version']}. No script executed."
        finally:
            self._cancel_upload()

    @staticmethod
    def _require_game_closed() -> None:
        # Reuse fixed read-only Windows process inventory. Refuse on uncertainty.
        try:
            inventory = live.windows_inventory()
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            raise BridgeError("Cannot confirm Slotbound is closed; backup refused") from exc
        if not isinstance(inventory, dict) or inventory.get("processes") != []:
            raise BridgeError("Close Slotbound before creating a save backup")

    def _backup_selected_source(self) -> str:
        if self.save_source is None:
            raise BridgeError("No save source selected; launch with --save-dir")
        self._require_game_closed()
        # Recheck launch path at action time and reject redirection.
        if _guard(self.save_source) != self.save_source:
            raise BridgeError("Save source changed since launch")
        result = self.manager.backup(self.save_source, confirm_closed=True)
        return f"Verified save backup created: {result['snapshot']}."

    def _export_snapshot(self, sid: str) -> str:
        # Persistent, separate, fresh output folder. No path accepted from Lua.
        root = _guard(self.manager.root / "save-exports", no_live_save=True)
        if self.save_source and (root.is_relative_to(self.save_source) or self.save_source.is_relative_to(root)):
            raise BridgeError("Export location overlaps save source")
        root.mkdir(parents=True, exist_ok=True)
        destination = root / f"save-{sid}-{uuid.uuid4().hex[:12]}"
        result = self.manager.export_backup(sid, destination)
        return f"Exported verified copy: {result['path']}"

    def dispatch(self, command: str, args: list[str]) -> str:
        if command not in self.ALLOWED or len(args) != COMMANDS[command]:
            raise BridgeError("Action unavailable in persistent native mode; use the desktop manager")
        if command == "inspect_zip":
            return self._inspect_upload()
        if command == "cancel_zip":
            return self._cancel_upload()
        if self.review is not None and command != "apply_zip":
            raise BridgeError("Finish or cancel the ZIP review first")
        if command == "refresh":
            return "Library refreshed."
        if command == "scan":
            report = self.manager.scan()
            return f"Steam compatibility: {report['status']}. Runtime remains disabled."

        view = self.manager.snapshot()
        # Do not apply a stale menu action to changed profiles or package data.
        # This detects observed drift, not a concurrent-write security boundary.
        if view != self._last_view:
            if command == "apply_zip":
                self._cancel_upload()
            raise BridgeError("Library changed; review the refreshed menu and retry")
        if command == "apply_zip":
            return self._apply_upload(args[0])
        profile = view["active_profile"]
        rows = {row["id"]: row for row in view["mods"]}
        if command in ("set_setting", "reset_setting", "reset_settings"):
            if not profile or args[0] not in rows or not rows[args[0]]["installed"]:
                raise BridgeError("Select an installed package and active profile")
            if command == "set_setting":
                self.manager.set_declared(args[0], args[1], args[2], profile)
                return "Setting saved for active profile. No script executed."
            self.manager.reset_declared(args[0], args[1] if command == "reset_setting" else None, profile)
            return "Declared settings reset to defaults. No script executed."
        if command in ("request", "unrequest"):
            row = rows.get(args[0])
            if not profile or row is None or (command == "request" and not row["installed"]) or (command == "unrequest" and not row["requested"]):
                raise BridgeError("Select an available package and valid profile")
            self.manager.request(args[0], command == "request", profile)
            return "Profile request changed; no script was executed."
        if command == "profile":
            if args[0] not in view["profiles"]:
                raise BridgeError("Select an existing profile")
            self.manager.select_profile(args[0])
            return "Profile selected."
        if command in ("copy_profile", "new_profile"):
            if not profile:
                raise BridgeError("No active profile")
            names = set(view["profiles"])
            name = next((f"profile-{n}" for n in range(1, 101) if f"profile-{n}" not in names), None)
            if name is None:
                raise BridgeError("No available profile name; use the desktop manager")
            self.manager.create_profile(name, copy_from=profile if command == "copy_profile" else None)
            self.manager.select_profile(name)
            return f"Created and selected {name}."
        if command == "delete_profile":
            if args[0] not in view["profiles"] or args[0] == profile:
                raise BridgeError("Select an inactive profile to delete")
            self.manager.delete_profile(args[0])
            return f"Deleted inactive profile {args[0]}."
        if command == "uninstall":
            if args[0] not in rows or not rows[args[0]]["installed"]:
                raise BridgeError("Select an installed package")
            self.manager.uninstall(args[0])
            return "Package removed; retained version available in Recovery."
        if command == "restore":
            if args[0] not in {h["snapshot"] for h in view["history"]}:
                raise BridgeError("Select a retained package snapshot")
            self.manager.restore(args[0])
            return "Retained package restored."
        if command == "backup":
            return self._backup_selected_source()
        if command in ("verify", "export"):
            if args[0] not in {b["snapshot"] for b in view["backups"]}:
                raise BridgeError("Select an existing save-backup snapshot")
            if command == "export":
                return self._export_snapshot(args[0])
            self.manager.verify_backup(args[0])
            return "Stored snapshot checksums verified."
        raise BridgeError("Unsupported action")


def independent_love(path: Path) -> Path:
    executable = path.resolve(strict=True)
    if executable.name.lower() not in ("love.exe", "love", "lovec.exe") or not executable.is_file():
        raise BridgeError("Select the independent official LÖVE executable, not the game")
    if any((parent / "Slotbound.exe").exists() or (parent / "Slotbound.dat").exists()
           for parent in executable.parents):
        raise BridgeError("Refusing to launch an executable inside a Slotbound installation")
    return executable


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--love-exe", type=Path, required=True, help="Explicit standalone official LÖVE 11.5 executable")
    parser.add_argument("--embedded", action="store_true", help="Open the cooperating host demo (F10 opens the Mods overlay)")
    parser.add_argument("--state-dir", type=Path, help="Explicit persistent SBSE storage; omit for isolated demo")
    parser.add_argument("--save-dir", type=Path, help="Explicit existing save source for native backup; persistent mode only")
    args = parser.parse_args()
    bridge = None
    try:
        if args.embedded and args.state_dir is not None:
            raise BridgeError("Embedded test host is demo-only; use standalone persistent mode")
        if args.save_dir is not None and args.state_dir is None:
            raise BridgeError("--save-dir requires --state-dir (persistent standalone mode)")
        executable = independent_love(args.love_exe)
        bridge = PersistentBridge(args.state_dir, save_source=args.save_dir) if args.state_dir is not None else PreviewBridge()
        archive = build_archive(bridge.workspace / "sbse-native-preview.love")
        print(f"Native {bridge.mode} mailbox workspace: {bridge.workspace}", flush=True)
        if bridge.mode == "persistent":
            print(f"Persistent SBSE store: {bridge.manager.root}", flush=True)
            print(f"Save source: {bridge.save_source or 'not selected'}", flush=True)
            print(f"Verified recovery exports: {bridge.manager.root / 'save-exports'}", flush=True)
        print("Starting independent LÖVE; never launching Slotbound.", flush=True)
        command = [str(executable), str(archive), str(bridge.mailbox)]
        command.extend(["embedded" if args.embedded else "standalone", bridge.mode])
        child = subprocess.Popen(command)
        try:
            while child.poll() is None:
                bridge.poll()
                time.sleep(0.08)
            if child.returncode:
                return int(child.returncode)
            if args.embedded:
                report = read_receipt(bridge.mailbox / "adapter-receipt.txt")
                print(json.dumps(report, indent=2), flush=True)
                return 0 if report["status"] == "adapter_preview_passed" else 2
            return 0
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=10)
    except ERRORS as exc:
        print(f"Native preview: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        if isinstance(bridge, PersistentBridge):
            bridge.close()


if __name__ == "__main__":
    sys.exit(main())
