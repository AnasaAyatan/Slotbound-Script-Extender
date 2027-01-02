"""UI-independent manager service, backed by the existing SBSE stores."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import zipfile

from src.compatibility import check
from src.core.plugin_manifest import Manifest, mod_id, validate_setting, setting_rows, effective_config
from src.core.profiles import ProfileStore, parse_json
from src.core.recovery import RecoveryStore
from src.core.resolve_mods import PLANNING_API_VERSION, resolve
from src.core.save_backup import SaveBackups

ERRORS = (OSError, ValueError, RuntimeError, UnicodeError, zipfile.BadZipFile)
ROOT = Path(__file__).resolve().parents[2]


def manifest_details(manifest: Manifest) -> dict:
    return {
        "id": manifest.id, "name": manifest.name, "version": manifest.version_text,
        "description": manifest.description, "author": manifest.author,
        "entrypoint": manifest.entrypoint, "requires_sbse": manifest.requires_sbse.text,
        "requires": {key: constraint.text for key, constraint in sorted(manifest.requires.items())},
        "conflicts": {key: constraint.text for key, constraint in sorted(manifest.conflicts.items())},
        "load_after": list(manifest.load_after), "game_builds": list(manifest.game_builds),
        "settings": deepcopy(manifest.settings),
    }


class Manager:
    """No game execution; safely read and mutate only explicit SBSE storage."""

    def __init__(self, state: Path):
        self.backups = SaveBackups(state)  # canonicalizes and rejects live/game locations
        self.packages = RecoveryStore(self.backups.state)
        self.profiles = ProfileStore(self.backups.state)
        self.root = self.backups.state
        self.compatibility = {"status": "not_checked", "build_id": None,
                              "reason": "Run a read-only compatibility scan.",
                              "runtime_allowed": False}

    def scan(self, manifest: Path | None = None) -> dict:
        """No automatic Steam scan at startup; never enable the runtime."""
        try:
            if manifest is None:
                found = check.discover_manifests(check.registered_steam_roots())
                if len(found) != 1:
                    raise ValueError("No unique Slotbound manifest found; choose it explicitly.")
                manifest = found[0]
            result = check.inspect(manifest)
        except ERRORS as exc:
            result = {"status": "inspection_error", "build_id": None, "reason": str(exc)}
        self.compatibility = {**result, "runtime_allowed": False}
        return deepcopy(self.compatibility)

    def snapshot(self) -> dict:
        """Read independent sections separately so transaction recovery stays accessible."""
        errors = {}
        def get(section, fn, fallback):
            try:
                return fn()
            except ERRORS as exc:
                errors[section] = str(exc)
                return fallback

        profiles = get("profiles", self.profiles.snapshot, None)
        installed = get("packages", self.packages.inventory, None)
        recovery = get("transaction", self.packages.inspect, {"status": "inspection_error"})
        history = get("history", self.packages.history_list, [])
        backups = get("backups", self.backups.list, [])
        active = profiles["active_profile"] if profiles else None
        profile = profiles["profiles"][active] if profiles else {"requested": [], "config": {}}
        requested = set(profile["requested"])
        plan = {"status": "plan_blocked", "errors": ["Package or profile data unavailable."],
                "load_order": [], "auto_included": [], "runtime_allowed": False}
        if profiles is not None and installed is not None:
            # Build constraints are evaluated only with an observed numeric Steam build.
            plan = get("plan", lambda: resolve(installed, list(requested), PLANNING_API_VERSION,
                                               self.compatibility.get("build_id")), plan)
        for mid in plan["load_order"]:
            try:
                effective_config(installed[mid], profile["config"].get(mid, {}))
            except ValueError as exc:
                plan["errors"].append(str(exc))
        if plan["errors"]:
            plan = {**plan, "status": "plan_blocked", "load_order": [], "auto_included": []}
        rows = []
        # Stale profile requests remain visible and removable instead of being silently lost.
        if installed is not None:
            order = {mid: n for n, mid in enumerate(plan["load_order"], 1)}
            for mid in sorted(set(installed) | requested):
                manifest = installed.get(mid)
                status = ("Missing" if manifest is None else "Requested" if mid in requested else
                          "Dependency" if mid in plan["auto_included"] else "Disabled")
                rows.append({"id": mid, "name": manifest.name if manifest else mid,
                             "version": manifest.version_text if manifest else "",
                             "status": status, "order": order.get(mid), "installed": manifest is not None,
                             "requested": mid in requested,
                             "manifest": manifest_details(manifest) if manifest else None,
                             "config": deepcopy(profile["config"].get(mid, {})),
                             "settings": setting_rows(manifest, profile["config"].get(mid, {})) if manifest else []})
        return {"runtime_allowed": False, "state_dir": str(self.root),
                "compatibility": deepcopy(self.compatibility), "active_profile": active,
                "profiles": sorted(profiles["profiles"]) if profiles else [],
                "mods": rows, "plan": plan, "history": history, "transaction": recovery,
                "backups": backups, "errors": errors}

    def install(self, archive: Path, *, update: bool = False, expected_version: str | None = None) -> dict:
        return self.packages.install(archive, update=update, expected_version=expected_version)

    def uninstall(self, mid: str) -> dict:
        # Do not erase requests/configuration from any profile; the missing row is explicit.
        return self.packages.uninstall(mid)

    def request(self, mid: str, enabled: bool, profile: str) -> None:
        mid = mod_id(mid)
        if enabled and mid not in self.packages.inventory():
            raise ValueError("Cannot request a package that is not installed")
        self.profiles.change_requested(mid, enabled, profile)

    def create_profile(self, name: str, *, copy_from: str | None = None) -> None:
        self.profiles.create(name, copy_from)

    def select_profile(self, name: str) -> None:
        self.profiles.select(name)

    def delete_profile(self, name: str) -> None:
        self.profiles.delete(name)

    def set_config(self, mid: str, key: str, json_value: str, profile: str) -> None:
        manifest = self.packages.inventory().get(mid)
        if manifest is None:
            raise ValueError("Select an installed package before changing configuration")
        value = parse_json(json_value)
        if key in manifest.settings:
            validate_setting(manifest.settings[key], value)
        self.profiles.set_config(mid, key, value, profile)

    def set_declared(self, mid: str, key: str, wire: str, profile: str) -> None:
        manifest = self.packages.inventory().get(mid)
        if manifest is None or key not in manifest.settings:
            raise ValueError("Select a declared setting for an installed package")
        spec = manifest.settings[key]
        if spec["type"] == "choice":
            value = wire
        else:
            value = parse_json(wire)
        validate_setting(spec, value)
        self.profiles.set_config(mid, key, value, profile)

    def save_settings(self, mid: str, profile: str, *, version: str, schema: dict,
                      expected: dict, overrides: dict) -> None:
        """Validate an entire settings form before one atomic profile write."""
        manifest = self.packages.inventory().get(mid)
        if (manifest is None or manifest.version_text != version
                or manifest.settings != schema or not manifest.settings):
            raise ValueError("Package or setting schema changed; reopen the editor")
        if not isinstance(overrides, dict) or set(overrides) - set(schema):
            raise ValueError("Unexpected setting in form")
        for key, value in overrides.items():
            validate_setting(manifest.settings[key], value)
        self.profiles.replace_declared_config(mid, list(schema), overrides, expected, profile)

    def reset_declared(self, mid: str, key: str | None, profile: str) -> None:
        manifest = self.packages.inventory().get(mid)
        if manifest is None or not manifest.settings or (key is not None and key not in manifest.settings):
            raise ValueError("Select a declared setting for an installed package")
        self.profiles.reset_config_keys(mid, list(manifest.settings) if key is None else [key], profile)

    def unset_config(self, mid: str, key: str, profile: str) -> None:
        self.profiles.unset_config(mid, key, profile)

    def restore(self, snapshot: str) -> dict:
        return self.packages.restore(snapshot)

    def recover(self) -> dict:
        return self.packages.recover()

    def backup(self, source: Path, *, confirm_closed: bool = False) -> dict:
        return self.backups.create(source, confirm_closed=confirm_closed)

    def verify_backup(self, snapshot: str) -> dict:
        return self.backups.verify(snapshot)

    def export_backup(self, snapshot: str, destination: Path) -> dict:
        return self.backups.export(snapshot, destination)


def create_demo(parent: Path | None = None) -> tuple[Manager, Path]:
    """Seed a fresh isolated directory with original inert fixtures only."""
    workspace = Path(tempfile.mkdtemp(prefix="SBSE-manager-demo-", dir=parent))
    manager = Manager(workspace / "state")
    archives = workspace / "archives"
    archives.mkdir()
    for mid in ("example.core", "example.hello"):
        source = ROOT / "examples" / "mods" / mid
        with zipfile.ZipFile(archives / f"{mid}-1.0.0.zip", "x", zipfile.ZIP_DEFLATED) as archive:
            for filename in ("mod.json", "main.lua"):
                archive.write(source / filename, f"{mid}/{filename}")
        manager.install(archives / f"{mid}-1.0.0.zip")
    source = ROOT / "examples" / "mods" / "example.hello"
    manifest = json.loads((source / "mod.json").read_text(encoding="utf-8"))
    manifest["version"] = "1.1.0"
    with zipfile.ZipFile(archives / "example.hello-1.1.0.zip", "x", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("example.hello/mod.json", json.dumps(manifest))
        archive.write(source / "main.lua", "example.hello/main.lua")
    manager.request("example.hello", True, "default")
    manager.set_config("example.hello", "greeting", '"SBSE"', "default")
    fake_saves = workspace / "synthetic-saves"
    fake_saves.mkdir()
    (fake_saves / "save_fallback.dat").write_bytes(b"SBSE original synthetic save fixture\n")
    manager.backup(fake_saves, confirm_closed=True)
    return manager, workspace
