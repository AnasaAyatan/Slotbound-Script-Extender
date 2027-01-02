"""Persistent, engine-independent SBSE profiles and configuration; no game writes."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile

from .plugin_manifest import ManifestError, mod_id, read_mods, effective_config
from .resolve_mods import PLANNING_API_VERSION, resolve

STATE_FILE = "profiles.json"
LOCK_FILE = "profiles.lock"
MAX_BYTES = 1024 * 1024
MAX_PROFILES = 100
MAX_MODS = 1000


class ProfileError(ValueError):
    pass


def default_state_dir() -> Path:
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            raise ProfileError("LOCALAPPDATA is missing; supply --state-dir")
        return Path(local) / "SBSE"
    return Path.home() / ".local/share/SBSE"


def _linked(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def _strict_pairs(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProfileError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _nonfinite(value: str) -> None:
    raise ProfileError(f"Non-finite JSON number: {value}")


def parse_json(text: str) -> object:
    try:
        return json.loads(text, object_pairs_hook=_strict_pairs, parse_constant=_nonfinite)
    except (ValueError, RecursionError) as error:
        raise ProfileError(f"Invalid JSON: {error}") from error


def _config_key(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value):
        raise ProfileError("Config key must be 1-64 alphanumeric/dot/underscore/hyphen characters")
    return value


def _json_value(value: object, depth: int = 0) -> None:
    if depth > 16:
        raise ProfileError("Config JSON nesting exceeds 16 levels")
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if isinstance(value, list):
        for child in value:
            _json_value(child, depth + 1)
        return
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise ProfileError("JSON object keys must be strings")
            _json_value(child, depth + 1)
        return
    raise ProfileError("Config values must be finite JSON values")


def _empty_profile() -> dict:
    return {"requested": [], "config": {}}


def _initial_state() -> dict:
    return {"schema_version": 1, "active_profile": "default",
            "profiles": {"default": _empty_profile()}}


def validate_state(value: object) -> dict:
    if not isinstance(value, dict) or set(value) != {"schema_version", "active_profile", "profiles"}:
        raise ProfileError("Invalid profile store structure")
    if type(value["schema_version"]) is not int or value["schema_version"] != 1:
        raise ProfileError("Unsupported profile schema version")
    active = mod_id(value["active_profile"])
    profiles = value["profiles"]
    if not isinstance(profiles, dict) or not 1 <= len(profiles) <= MAX_PROFILES or active not in profiles:
        raise ProfileError("Invalid profile collection or active profile")
    for name, profile in profiles.items():
        mod_id(name)
        if not isinstance(profile, dict) or set(profile) != {"requested", "config"}:
            raise ProfileError(f"Invalid profile: {name}")
        requested = profile["requested"]
        if not isinstance(requested, list) or len(requested) > MAX_MODS:
            raise ProfileError("Invalid requested mod list")
        ids = [mod_id(mid) for mid in requested]
        if len(ids) != len(set(ids)):
            raise ProfileError("Duplicate requested mod IDs")
        config = profile["config"]
        if not isinstance(config, dict) or len(config) > MAX_MODS:
            raise ProfileError("Invalid per-mod configuration")
        for mid, values in config.items():
            mod_id(mid)
            if not isinstance(values, dict):
                raise ProfileError(f"Config for {mid} must be an object")
            for key, setting in values.items():
                _config_key(key)
                _json_value(setting)
    return value


class ProfileStore:
    """One bounded atomic JSON store with a cooperating process write lock."""

    def __init__(self, root: Path):
        self.root = root.absolute()
        self.path = self.root / STATE_FILE
        self.lock = self.root / LOCK_FILE

    def _check_root(self) -> None:
        # Never use a known Slotbound installation directory or one of its children.
        # Refuse symlink/junction state paths rather than redirect profile writes.
        for parent in (self.root, *self.root.parents):
            if _linked(parent):
                raise ProfileError(f"Linked state path is not supported: {parent}")
            if (parent / "Slotbound.exe").exists() or (parent / "Slotbound.dat").exists():
                raise ProfileError("Refusing to use a game installation as the profile store")
        if self.root == self.root.parent:
            raise ProfileError("State directory cannot be a filesystem root")
        if self.root.exists() and not self.root.is_dir():
            raise ProfileError("State path must be a dedicated directory")
        for path in (self.path, self.lock):
            if _linked(path) or (path.exists() and not path.is_file()):
                raise ProfileError(f"Unsafe profile storage path: {path.name}")

    def snapshot(self) -> dict:
        self._check_root()
        if not self.path.exists():
            return _initial_state()
        with self.path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ProfileError("Profile file exceeds 1 MiB")
        return validate_state(parse_json(raw.decode("utf-8-sig")))

    @contextmanager
    def _writer(self):
        self._check_root()
        self.root.mkdir(parents=True, exist_ok=True)
        self._check_root()
        try:
            handle = self.lock.open("xb")
        except FileExistsError as error:
            raise ProfileError("Profile store is locked by another or interrupted writer") from error
        try:
            with handle:
                handle.write(f"{os.getpid()}\n".encode("ascii"))
            state = self.snapshot()
            yield state
            self._save(state)
        finally:
            self.lock.unlink(missing_ok=True)

    def _save(self, state: dict) -> None:
        validate_state(state)
        try:
            encoded = (json.dumps(state, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
        except (ValueError, RecursionError, TypeError) as error:
            raise ProfileError(f"Cannot serialize profile store: {error}") from error
        if len(encoded) > MAX_BYTES:
            raise ProfileError("Profile store would exceed 1 MiB")
        self._check_root()
        temp: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="wb", dir=self.root, prefix=".profiles-",
                                             suffix=".tmp", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    @staticmethod
    def _get(state: dict, name: str | None) -> tuple[str, dict]:
        selected = state["active_profile"] if name is None else mod_id(name)
        if selected not in state["profiles"]:
            raise ProfileError(f"Unknown profile: {selected}")
        return selected, state["profiles"][selected]

    def create(self, name: str, copy_from: str | None = None) -> None:
        name = mod_id(name)
        with self._writer() as state:
            if name in state["profiles"]:
                raise ProfileError(f"Profile already exists: {name}")
            if len(state["profiles"]) >= MAX_PROFILES:
                raise ProfileError("Profile limit reached")
            profile = _empty_profile() if copy_from is None else deepcopy(self._get(state, copy_from)[1])
            state["profiles"][name] = profile

    def select(self, name: str) -> None:
        with self._writer() as state:
            selected, _ = self._get(state, name)
            state["active_profile"] = selected

    def delete(self, name: str) -> None:
        with self._writer() as state:
            selected, _ = self._get(state, name)
            if selected == state["active_profile"]:
                raise ProfileError("Cannot delete active profile; select another first")
            del state["profiles"][selected]

    def set_requested(self, requested: list[str], name: str | None = None) -> None:
        ids = [mod_id(mid) for mid in requested]
        if len(ids) != len(set(ids)):
            raise ProfileError("Duplicate requested mod IDs")
        with self._writer() as state:
            _, profile = self._get(state, name)
            profile["requested"] = sorted(ids)

    def change_requested(self, mid: str, enabled: bool, name: str | None = None) -> None:
        """Atomically add/remove one explicit request without replacing peer changes."""
        mid = mod_id(mid)
        if type(enabled) is not bool:
            raise ProfileError("Requested state must be boolean")
        with self._writer() as state:
            _, profile = self._get(state, name)
            requested = set(profile["requested"])
            if enabled:
                requested.add(mid)
            else:
                requested.discard(mid)
            if len(requested) > MAX_MODS:
                raise ProfileError("Requested mod limit reached")
            profile["requested"] = sorted(requested)

    def set_config(self, mid: str, key: str, value: object, name: str | None = None) -> None:
        mid, key = mod_id(mid), _config_key(key)
        _json_value(value)
        with self._writer() as state:
            _, profile = self._get(state, name)
            profile["config"].setdefault(mid, {})[key] = deepcopy(value)

    def unset_config(self, mid: str, key: str, name: str | None = None) -> None:
        mid, key = mod_id(mid), _config_key(key)
        with self._writer() as state:
            _, profile = self._get(state, name)
            settings = profile["config"].get(mid, {})
            if key not in settings:
                raise ProfileError(f"Config key not present: {mid}.{key}")
            del settings[key]
            if not settings:
                del profile["config"][mid]

    def replace_declared_config(self, mid: str, keys: list[str], overrides: dict,
                                expected: dict, name: str) -> None:
        """Commit one edit of declared keys, preserving undeclared configuration.

        Compare the declared subset inside the writer lock; a stale editor
        cannot overwrite a concurrent edit to the same settings.
        """
        mid = mod_id(mid)
        keys = {_config_key(key) for key in keys}
        if not isinstance(overrides, dict) or not isinstance(expected, dict):
            raise ProfileError("Settings must be objects")
        if set(overrides) - keys or set(expected) - keys:
            raise ProfileError("Unexpected declared setting")
        _json_value(overrides)
        _json_value(expected)
        with self._writer() as state:
            _, profile = self._get(state, name)
            current = profile["config"].get(mid, {})
            subset = {k: current[k] for k in keys if k in current}
            # JSON equality distinguishes true from 1 and 1 from 1.0.
            if json.dumps(subset, sort_keys=True) != json.dumps(expected, sort_keys=True):
                raise ProfileError("Settings changed since opening the editor; reopen it")
            result = {k: v for k, v in current.items() if k not in keys}
            result.update(deepcopy(overrides))
            if result:
                profile["config"][mid] = result
            else:
                profile["config"].pop(mid, None)

    def reset_config_keys(self, mid: str, keys: list[str], name: str | None = None) -> None:
        """Atomically remove only declared overrides; preserve unrelated legacy keys."""
        mid = mod_id(mid)
        keys = [_config_key(key) for key in keys]
        with self._writer() as state:
            _, profile = self._get(state, name)
            values = profile["config"].get(mid, {})
            for key in keys:
                values.pop(key, None)
            if not values:
                profile["config"].pop(mid, None)

    def plan(self, mods_dir: Path, name: str | None = None, api_version: str = PLANNING_API_VERSION,
             game_build: str | None = None) -> dict:
        selected, profile = self._get(self.snapshot(), name)
        installed = read_mods(mods_dir)
        result = resolve(installed, profile["requested"], api_version, game_build)
        for mid in result["load_order"]:
            try:
                effective_config(installed[mid], profile["config"].get(mid, {}))
            except ManifestError as exc:
                result["errors"].append(str(exc))
        if result["errors"]:
            result.update(status="plan_blocked", load_order=[], auto_included=[])
        result["profile"] = selected
        result["configured_mods"] = sorted(profile["config"])
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, help="Dedicated SBSE state directory (default: LOCALAPPDATA/SBSE)")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list", help="List profiles and requested mod counts")
    show = actions.add_parser("show", help="Display a profile and its configuration")
    show.add_argument("--profile")
    create = actions.add_parser("create")
    create.add_argument("name")
    create.add_argument("--copy-from")
    select = actions.add_parser("select")
    select.add_argument("name")
    delete = actions.add_parser("delete")
    delete.add_argument("name")
    requested = actions.add_parser("set-requested", help="Replace the profile's requested set; omit --mod to clear")
    requested.add_argument("--profile")
    requested.add_argument("--mod", action="append", default=[])
    config = actions.add_parser("set-config")
    config.add_argument("--profile")
    config.add_argument("--mod", required=True)
    config.add_argument("--key", required=True)
    config.add_argument("--value-json", required=True)
    unset = actions.add_parser("unset-config")
    unset.add_argument("--profile")
    unset.add_argument("--mod", required=True)
    unset.add_argument("--key", required=True)
    plan = actions.add_parser("plan")
    plan.add_argument("--profile")
    plan.add_argument("--mods-dir", required=True, type=Path)
    plan.add_argument("--api-version", default=PLANNING_API_VERSION)
    plan.add_argument("--game-build")
    args = parser.parse_args()
    try:
        store = ProfileStore(args.state_dir if args.state_dir is not None else default_state_dir())
        if args.action == "list":
            state = store.snapshot()
            result = {"status": "ok", "active_profile": state["active_profile"],
                      "profiles": {mid: len(p["requested"]) for mid, p in sorted(state["profiles"].items())}}
        elif args.action == "show":
            name, profile = store._get(store.snapshot(), args.profile)
            result = {"status": "ok", "profile": name, **profile}
        elif args.action == "plan":
            result = store.plan(args.mods_dir, args.profile, args.api_version, args.game_build)
        else:
            if args.action == "create":
                store.create(args.name, args.copy_from)
            elif args.action == "select":
                store.select(args.name)
            elif args.action == "delete":
                store.delete(args.name)
            elif args.action == "set-requested":
                store.set_requested(args.mod, args.profile)
            elif args.action == "set-config":
                store.set_config(args.mod, args.key, parse_json(args.value_json), args.profile)
            elif args.action == "unset-config":
                store.unset_config(args.mod, args.key, args.profile)
            result = {"status": "ok", "state_file": str(store.path)}
        result["runtime_allowed"] = False
        print(json.dumps(result, indent=2))
        return 0 if result["status"] in ("ok", "plan_valid") else 2
    except (OSError, ProfileError, ManifestError, RuntimeError, UnicodeError) as error:
        print(json.dumps({"status": "profile_error", "runtime_allowed": False, "errors": [str(error)]}, indent=2))
        return 2


if __name__ == "__main__":
    sys.exit(main())
