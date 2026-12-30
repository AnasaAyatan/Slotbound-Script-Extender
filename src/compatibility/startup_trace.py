"""Summarize a user-exported Process Monitor CSV; no process interaction.

Only recognized file-lookup operations from Slotbound.exe are considered.
A path lookup is evidence of access, not a supported Lua loader.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import io
import json
from pathlib import Path, PureWindowsPath
import re
import stat
import sys

from . import check

MAX_BYTES = 32 * 1024 * 1024
MAX_ROWS = 100_000
MAX_CANDIDATES = 200
HEADERS = ("Process Name", "PID", "Operation", "Path", "Result")
OPERATIONS = {"CreateFile", "QueryOpen", "QueryDirectory", "ReadFile"}
EXTENSIONS = {".lua", ".luac", ".love"}
DIRECTORIES = {"mod", "mods", "modding", "modloader", "plugins", "extensions",
               "addons", "scripts"}
RESULTS = {"SUCCESS", "NAME NOT FOUND", "PATH NOT FOUND", "NO SUCH FILE",
           "NO MORE FILES", "ACCESS DENIED", "REPARSE", "BUFFER OVERFLOW"}


class TraceError(ValueError):
    pass


def windows_path(value: str) -> PureWindowsPath | None:
    if not value or len(value) > 32768 or any(ord(c) < 32 for c in value):
        return None
    # Normalize Win32 extended-length path spelling for comparison only.
    if value.lower().startswith("\\\\?\\unc\\"):
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    value = PureWindowsPath(value)
    if not value.is_absolute() or ".." in value.parts:
        return None
    return value


def relative_path(path: PureWindowsPath, root: PureWindowsPath) -> str | None:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return None


def candidate_kind(path: PureWindowsPath, relative: str | None) -> str | None:
    if path.suffix.casefold() in EXTENSIONS:
        return "lua_or_love_file"
    # Exclude the game root's parent names from directory classification.
    parts = PureWindowsPath(relative).parts if relative is not None else path.parts[1:]
    if any(part.casefold() in DIRECTORIES for part in parts):
        return "extension_directory_lookup"
    return None


def analyze_csv(raw: bytes, game_directory: str) -> dict:
    if not raw or len(raw) > MAX_BYTES:
        raise TraceError("CSV must be nonempty and at most 32 MiB")
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        decoded = raw.decode(encoding)
    except UnicodeError as exc:
        raise TraceError("Export CSV in UTF-8 or BOM-marked UTF-16") from exc
    root = windows_path(game_directory)
    if root is None:
        raise TraceError("Expected an absolute Windows installation path")
    reader = csv.DictReader(io.StringIO(decoded, newline=""), strict=True)
    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)) or any(
            name not in reader.fieldnames for name in HEADERS):
        raise TraceError("Missing or duplicate required Process Monitor columns")
    counts = Counter()
    pids = set()
    candidates = Counter()
    for row in reader:
        counts["csv_rows"] += 1
        if counts["csv_rows"] > MAX_ROWS:
            raise TraceError("CSV exceeds 100000 events; capture a shorter trace")
        if None in row or any(row.get(name) is None for name in HEADERS):
            raise TraceError("Malformed CSV row")
        if row["Process Name"].casefold() != "slotbound.exe":
            continue
        counts["slotbound_rows"] += 1
        if not re.fullmatch(r"[1-9][0-9]{0,9}", row["PID"]) or int(row["PID"]) > 0xFFFFFFFF:
            raise TraceError("Invalid Slotbound process ID")
        pids.add(row["PID"])
        op = row["Operation"]
        if op not in OPERATIONS:
            continue
        counts["file_lookup_rows"] += 1
        path = windows_path(row["Path"])
        if path is None:
            counts["unclassified_paths"] += 1
            continue
        relative = relative_path(path, root)
        result = row["Result"] if row["Result"] in RESULTS else "OTHER"
        if relative is not None and relative.casefold() == "slotbound.dat" and result == "SUCCESS":
            if op in {"CreateFile", "ReadFile"}:
                counts["package_access_success"] += 1
        kind = candidate_kind(path, relative)
        if kind:
            # Never return external absolute paths, usernames, PID values,
            # timestamps, Detail cells or unrelated filenames.
            scope = "game_install" if relative is not None else "outside_install"
            label = relative.casefold() if relative is not None else "(redacted)"
            key = (scope, label, kind, op, result)
            candidates[key] += 1
            if len(candidates) > MAX_CANDIDATES:
                raise TraceError("Too many candidate groups; use a shorter trace")
    observed = [{"scope": k[0], "path": k[1], "kind": k[2], "operation": k[3],
                 "result": k[4], "events": count}
                for k, count in sorted(candidates.items())]
    complete = len(pids) == 1 and counts["package_access_success"] > 0
    status = ("trace_incomplete" if not complete else
              "candidate_lookups_observed" if observed else "no_candidate_lookups_observed")
    return {"schema_version": 1, "status": status, "appid": check.APP_ID,
            "runtime_allowed": False, "loader_verified": False,
            "trace_source": "operator_exported_procmon_csv", "process_count": len(pids),
            "csv_rows": counts["csv_rows"], "slotbound_rows": counts["slotbound_rows"],
            "file_lookup_rows": counts["file_lookup_rows"],
            "package_access_success": counts["package_access_success"],
            "unclassified_paths": counts["unclassified_paths"],
            "candidate_groups": len(observed), "candidates": observed,
            "note": "Path lookup evidence only; absence is not proof of no loader."}


def read_bounded(path: Path, limit: int) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or path.is_symlink() or info.st_size > limit:
        raise TraceError("Expected a bounded ordinary input file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise TraceError("Input exceeds size limit")
    return data


def compare_baseline(before: dict, after: dict) -> None:
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise TraceError("Invalid baseline report")
    if any(item.get("status") != "baseline_match" or item.get("runtime_allowed") is not False
           or item.get("appid") != check.APP_ID for item in (before, after)):
        raise TraceError("Both before/after checks must match the reviewed baseline")
    if any(before.get(k) != after.get(k) for k in ("appid", "build_id", "fingerprints", "game_directory")):
        raise TraceError("Game build, fingerprints or path changed since the baseline check")
    if not isinstance(after.get("fingerprints"), dict) or set(after["fingerprints"]) != set(check.REQUIRED_FILES):
        raise TraceError("Incomplete baseline fingerprints")
    if not all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v)
               for v in after["fingerprints"].values()):
        raise TraceError("Malformed baseline fingerprints")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, required=True, help="Local Process Monitor CSV export")
    parser.add_argument("--before", type=Path, required=True, help="Pre-capture SBSE baseline JSON")
    parser.add_argument("--manifest", type=Path, help="Explicit Steam manifest, if discovery is ambiguous")
    args = parser.parse_args()
    try:
        before = json.loads(read_bounded(args.before, check.MAX_METADATA_BYTES).decode("utf-8-sig"))
        manifests = [args.manifest] if args.manifest else check.discover_manifests(check.registered_steam_roots())
        if len(manifests) != 1:
            raise TraceError("No unique manifest found; supply --manifest")
        after = check.inspect(manifests[0])
        compare_baseline(before, after)
        report = analyze_csv(read_bounded(args.csv, MAX_BYTES), after["game_directory"])
        report.update(build_id=after["build_id"], before_after_baseline_match=True)
        print(json.dumps(report, indent=2, ensure_ascii=True))
        return 0 if report["status"] != "trace_incomplete" else 2
    except TraceError as exc:
        # TraceError messages are fixed, never include private source data.
        reason = str(exc)
    except (OSError, ValueError, UnicodeError, csv.Error, TypeError):
        reason = "Check CSV format, input limits and before/after baseline."
    print(json.dumps({"status": "trace_refused", "runtime_allowed": False,
                      "loader_verified": False, "reason": reason}, indent=2))
    return 2


if __name__ == "__main__":
    sys.exit(main())
