"""Strict, declarative SBSE package metadata (no plugin code execution)."""
from __future__ import annotations

from dataclasses import dataclass, field
from copy import deepcopy
import json
from pathlib import Path
import re

MAX_MANIFEST_BYTES = 128 * 1024
MANIFEST_NAME = "mod.json"
ID_PATTERN = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")
VERSION_PATTERN = r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})"
_VERSION = re.compile(VERSION_PATTERN)
_COMPARATOR = re.compile(r"(>=|<=|>|<|=)?" + VERSION_PATTERN)
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
Version = tuple[int, int, int]


class ManifestError(ValueError):
    pass


def mod_id(value: object) -> str:
    if not isinstance(value, str) or len(value) > 96 or not ID_PATTERN.fullmatch(value):
        raise ManifestError(f"Invalid mod ID: {value!r}")
    if value.split(".")[0].upper() in _RESERVED:
        raise ManifestError(f"Reserved Windows mod ID: {value}")
    return value


def version(value: object) -> Version:
    if not isinstance(value, str) or not (match := _VERSION.fullmatch(value)):
        raise ManifestError(f"Invalid version: {value!r}; use MAJOR.MINOR.PATCH")
    return tuple(int(n) for n in match.groups())


@dataclass(frozen=True)
class VersionRange:
    text: str
    clauses: tuple[tuple[str, Version], ...]

    def accepts(self, candidate: Version) -> bool:
        for op, target in self.clauses:
            if not {
                "=": candidate == target, ">=": candidate >= target, "<=": candidate <= target,
                ">": candidate > target, "<": candidate < target,
            }[op]:
                return False
        return True


def version_range(value: object) -> VersionRange:
    if not isinstance(value, str) or len(value) > 256 or not value.strip():
        raise ManifestError("Version range must be a nonempty string")
    if value == "*":
        return VersionRange(value, ())
    clauses: list[tuple[str, Version]] = []
    for token in value.split():
        match = _COMPARATOR.fullmatch(token)
        if not match:
            raise ManifestError(f"Unsupported version range: {value!r}")
        op, *parts = match.groups()
        clauses.append((op or "=", tuple(int(n) for n in parts)))
    return VersionRange(value, tuple(clauses))


def _text(data: dict, key: str, limit: int, required: bool = True) -> str:
    if not required and key not in data:
        return ""
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\x00" in value:
        raise ManifestError(f"{key} must be a nonempty string of at most {limit} characters")
    return value


def _entrypoint(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 240:
        raise ManifestError("Invalid entrypoint")
    parts = value.split("/")
    if (not value.endswith(".lua") or any(
            not re.fullmatch(r"[A-Za-z0-9_.-]+", p) or p in (".", "..") or
            p.endswith(".") or p.split(".")[0].upper() in _RESERVED for p in parts)):
        raise ManifestError("Entrypoint must be a safe relative POSIX-style Lua path")
    return value


def _relations(data: dict, key: str, own_id: str) -> dict[str, VersionRange]:
    values = data.get(key, {})
    if not isinstance(values, dict):
        raise ManifestError(f"{key} must be an object mapping mod IDs to ranges")
    result = {}
    for related, relation in values.items():
        related = mod_id(related)
        if related == own_id:
            raise ManifestError(f"{key} cannot refer to the mod itself")
        result[related] = version_range(relation)
    return result


def _string_list(data: dict, key: str) -> list[str]:
    values = data.get(key, [])
    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
        raise ManifestError(f"{key} must be an array of strings")
    if len(set(values)) != len(values):
        raise ManifestError(f"{key} must not contain duplicates")
    return values


MAX_SETTINGS = 24
SETTING_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
OPTION_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,47}")


def validate_setting(spec: dict, value: object) -> None:
    kind = spec["type"]
    if kind == "toggle":
        valid = type(value) is bool
    elif kind == "slider":
        valid = (type(value) is int and spec["min"] <= value <= spec["max"]
                 and (value - spec["min"]) % spec["step"] == 0)
    else:
        valid = kind == "choice" and isinstance(value, str) and value in spec["options"]
    if not valid:
        raise ManifestError("Value does not match declared setting type, range, step or choices")


def parse_settings(data: object) -> dict:
    if not isinstance(data, dict) or len(data) > MAX_SETTINGS:
        raise ManifestError("settings must be an object with at most 24 entries")
    if any(not isinstance(key, str) for key in data):
        raise ManifestError("Invalid setting key")
    result = {}
    for key, spec in sorted(data.items()):
        if not isinstance(key, str) or not SETTING_KEY.fullmatch(key):
            raise ManifestError("Invalid setting key")
        if not isinstance(spec, dict):
            raise ManifestError(f"Invalid setting: {key}")
        kind = spec.get("type")
        required = {"type", "label", "default"}
        if kind == "slider":
            required |= {"min", "max", "step"}
        elif kind == "choice":
            required.add("options")
        elif kind != "toggle":
            raise ManifestError(f"Unsupported setting type: {key}")
        if set(spec) != required:
            raise ManifestError(f"Unexpected or missing setting fields: {key}")
        label = spec["label"]
        if not isinstance(label, str) or not label.strip() or len(label) > 64 or not label.isprintable():
            raise ManifestError(f"Invalid setting label: {key}")
        if kind == "slider":
            low, high, step = spec["min"], spec["max"], spec["step"]
            if (any(type(n) is not int for n in (low, high, step))
                    or not -100000 <= low < high <= 100000 or not 1 <= step <= high-low
                    or (high-low) % step or (high-low)//step > 1000):
                raise ManifestError(f"Invalid slider range/step: {key}")
        if kind == "choice":
            options = spec["options"]
            if (not isinstance(options, list) or not 2 <= len(options) <= 8
                    or any(not isinstance(v, str) or not OPTION_TEXT.fullmatch(v) or v != v.strip()
                           for v in options) or len(set(options)) != len(options)):
                raise ManifestError(f"Invalid choice options: {key}")
        validate_setting(spec, spec["default"])
        result[key] = deepcopy(spec)
    return result


def effective_config(manifest: "Manifest", overrides: dict) -> dict:
    """Defaults plus stored overrides; invalid declared overrides block handoff."""
    result = deepcopy(overrides)
    for key, spec in manifest.settings.items():
        value = result.get(key, spec["default"])
        try:
            validate_setting(spec, value)
        except ManifestError as exc:
            raise ManifestError(f"Invalid configuration {manifest.id}.{key}; reset or change it") from exc
        result[key] = value
    return result


def setting_rows(manifest: "Manifest", overrides: dict) -> list[dict]:
    rows = []
    for key, spec in manifest.settings.items():
        value = overrides.get(key, spec["default"])
        state = "override" if key in overrides else "default"
        try:
            validate_setting(spec, value)
        except ManifestError:
            value, state = spec["default"], "invalid"
        rows.append({"key": key, **deepcopy(spec), "value": value, "state": state})
    return rows


@dataclass(frozen=True)
class Manifest:
    id: str
    name: str
    version_text: str
    version: Version
    entrypoint: str
    requires_sbse: VersionRange
    requires: dict[str, VersionRange]
    conflicts: dict[str, VersionRange]
    load_after: tuple[str, ...]
    game_builds: tuple[str, ...]
    description: str
    author: str
    settings: dict = field(default_factory=dict)


def parse_manifest(data: object) -> Manifest:
    if not isinstance(data, dict):
        raise ManifestError("Manifest root must be an object")
    allowed = {"schema_version", "id", "name", "version", "entrypoint", "requires_sbse",
               "requires", "conflicts", "load_after", "game_builds", "description", "author", "settings"}
    extra = set(data) - allowed
    if extra:
        raise ManifestError("Unknown manifest fields: " + ", ".join(sorted(extra)))
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ManifestError("Expected manifest schema_version 1")
    own_id = mod_id(data.get("id"))
    version_text = _text(data, "version", 40)
    after = tuple(mod_id(v) for v in _string_list(data, "load_after"))
    if own_id in after:
        raise ManifestError("load_after cannot refer to the mod itself")
    builds = tuple(_string_list(data, "game_builds"))
    if any(not re.fullmatch(r"[0-9]{1,20}", b) for b in builds):
        raise ManifestError("game_builds must contain numeric Steam Build ID strings")
    return Manifest(
        id=own_id, name=_text(data, "name", 120), version_text=version_text,
        version=version(version_text), entrypoint=_entrypoint(data.get("entrypoint")),
        requires_sbse=version_range(data.get("requires_sbse")),
        requires=_relations(data, "requires", own_id),
        conflicts=_relations(data, "conflicts", own_id),
        load_after=after, game_builds=builds,
        description=_text(data, "description", 4096, required=False),
        author=_text(data, "author", 120, required=False),
        settings=parse_settings(data.get("settings", {})),
    )


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ManifestError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _linked(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def read_manifest(directory: Path) -> Manifest:
    """Read only a bounded JSON manifest and entrypoint file metadata."""
    if _linked(directory) or not directory.is_dir():
        raise ManifestError(f"Not a regular package directory: {directory}")
    path = directory / MANIFEST_NAME
    if _linked(path) or not path.is_file():
        raise ManifestError(f"Missing or linked {MANIFEST_NAME}: {directory}")
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_MANIFEST_BYTES + 1)
        if len(raw) > MAX_MANIFEST_BYTES:
            raise ManifestError("Manifest exceeds 128 KiB")
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_no_duplicate_keys)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ManifestError(f"Cannot read {path.name}: {error}") from error
    manifest = parse_manifest(data)
    if directory.name != manifest.id:
        raise ManifestError(f"Directory name must equal mod ID: {manifest.id}")
    current = directory
    for part in manifest.entrypoint.split("/"):
        current = current / part
        if _linked(current):
            raise ManifestError(f"Linked entrypoint is not supported: {manifest.entrypoint}")
    if not current.is_file() or not current.resolve().is_relative_to(directory.resolve()):
        raise ManifestError(f"Missing or outside-package entrypoint: {manifest.entrypoint}")
    return manifest


def read_mods(root: Path) -> dict[str, Manifest]:
    """One directory per ID; fail rather than silently skip a broken package."""
    if not root.is_dir() or _linked(root):
        raise ManifestError("Mods root must be an existing non-linked directory")
    installed: dict[str, Manifest] = {}
    for directory in sorted(root.iterdir(), key=lambda p: p.name):
        if not directory.is_dir() and not _linked(directory):
            continue
        manifest = read_manifest(directory)
        if manifest.id in installed:
            raise ManifestError(f"Duplicate mod ID: {manifest.id}")
        installed[manifest.id] = manifest
    return installed
