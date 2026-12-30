"""Find explicit extension-interface candidates in a reviewed executable.

Read-only; no launch, DLL load, disassembly, package extraction or game writes.
A literal or named export is not proof of an accepted argument or callable ABI.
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
import struct
import sys

from . import check, probe
from .pe_metadata import PEReader, MetadataError, MAX_EXPORT_NAMES

MAX_IMAGE = 16 * 1024 * 1024
MAX_MATCHES = 64
OPTIONS = (
    "--help", "--version", "--game", "--mod", "--mods", "--mod-dir",
    "--mods-dir", "--mod-path", "--mod-file", "--plugin", "--plugins",
    "--plugin-dir", "--plugin-path", "--extension", "--extension-dir",
    "--script", "--script-dir", "--lua", "--lua-script", "--offline",
    "--no-steam", "--single-player", "--singleplayer",
)
ENGINE_OPTIONS = {"--help", "--version", "--game"}
# Named export candidates only (not private symbols or addresses).
EXPORT_PATTERN = re.compile(
    r"^(?:sb(?:se)?_?)?(?:mods?|plugins?|extensions?)(?:$|_|[A-Z0-9])"
    r"|(?:^|_)(?:load|register|init|initialize|open|add|enable|get|set|unload)"
    r"_?(?:mods?|plugins?|extensions?)(?:$|_|[A-Z0-9])"
    r"|^luaopen_(?:sbse|slotbound|mods?|plugins?|extensions?)$"
)
EXPORT_EXCLUDE = re.compile(r"(?i)(?:module|modifier|modulo|mode)")


def extension_export(name: str) -> bool:
    # Insert word separators at camel-case boundaries; do not match substrings
    # in words such as modifier, model, or module.
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()
    return (bool(EXPORT_PATTERN.search(words)) and not EXPORT_EXCLUDE.search(name))


def scan_image(data: bytes) -> dict:
    if not 64 <= len(data) <= MAX_IMAGE:
        raise MetadataError("Executable exceeds bounded inspection size")
    pe = PEReader(io.BytesIO(data), len(data))
    header = pe.headers()
    if header["machine"] != "x64" or header["kind"] != "image":
        raise MetadataError("Expected the reviewed Windows x64 game image")
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    count, optional_size = (struct.unpack_from("<H", data, pe_offset+6)[0],
                            struct.unpack_from("<H", data, pe_offset+20)[0])
    sections = pe.read(pe_offset+24+optional_size, 40*count)
    candidates = set()
    scanned = 0
    for i in range(count):
        record = sections[i*40:(i+1)*40]
        _, _, size, offset = struct.unpack_from("<IIII", record, 8)
        flags = struct.unpack_from("<I", record, 36)[0]
        # Read-only initialized data, never executable or writable sections.
        if not size or flags & 0xA0000000 or flags & 0x40000040 != 0x40000040:
            continue
        scanned += 1
        region = data[offset:offset+size]
        for option in OPTIONS:
            # Only exact, null-terminated tokens; reject identifier prefixes.
            ascii_token = option.encode("ascii")
            wide_token = option.encode("utf-16-le")
            if (re.search(rb"(?<![A-Za-z0-9_-])" + re.escape(ascii_token) + rb"\x00", region)
                    or re.search(rb"(?<![A-Za-z0-9_-]\x00)" + re.escape(wide_token) + rb"\x00\x00", region)):
                candidates.add(option)
    exports = set()
    directory = pe.data_directory(0, 40)
    if directory:
        rva, _ = directory
        record = pe.at(rva, 40)
        number, names = struct.unpack_from("<I", record, 24)[0], struct.unpack_from("<I", record, 32)[0]
        if number > MAX_EXPORT_NAMES:
            raise MetadataError("Export name table exceeds bounded inspection size")
        if number:
            for (name_rva,) in struct.iter_unpack("<I", pe.at(names, number*4)):
                name = pe.name(name_rva)
                if (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", name)
                        and extension_export(name)):
                    exports.add(name)
                    if len(exports) > MAX_MATCHES:
                        raise MetadataError("Too many candidate export names; review manually")
    return {
        "read_only_data_sections_scanned": scanned,
        "engine_option_markers": sorted(candidates & ENGINE_OPTIONS),
        "extension_or_session_option_markers": sorted(candidates - ENGINE_OPTIONS),
        "extension_named_exports": sorted(exports),
    }


def inspect_entrypoints(manifest: Path, catalog: Path = check.DEFAULT_CATALOG) -> dict:
    report = {"schema_version": 1, "appid": check.APP_ID, "status": "inspection_refused",
              "runtime_allowed": False, "loader_verified": False, "game_launched": False,
              "process_modified": False, "session_isolation_verified": False}
    try:
        baseline = check.inspect(manifest, catalog)
        report.update(build_id=baseline["build_id"], build_status=baseline["status"])
        if baseline["status"] != "baseline_match":
            raise MetadataError("Reviewed build and intact fingerprints required")
        root = Path(baseline["game_directory"])
        path = probe.ordinary_file(root, "Slotbound.exe")
        before = path.stat()
        if not stat.S_ISREG(before.st_mode) or not 64 <= before.st_size <= MAX_IMAGE:
            raise MetadataError("Executable is not a bounded regular file")
        with path.open("rb") as stream:
            data = stream.read(MAX_IMAGE+1)
            after = os.fstat(stream.fileno())
        if ((before.st_size, before.st_mtime_ns, before.st_ino) !=
                (after.st_size, after.st_mtime_ns, after.st_ino)
                or len(data) != before.st_size
                or sha256(data).hexdigest() != baseline["fingerprints"]["Slotbound.exe"]):
            raise MetadataError("Executable changed or does not match the reviewed fingerprint")
        observations = scan_image(data)
        if check.inspect(manifest, catalog) != baseline:
            raise MetadataError("Installation changed during inspection; retry after Steam update")
        found = observations["extension_or_session_option_markers"] or observations["extension_named_exports"]
        report.update(
            status="candidates_observed" if found else "no_explicit_candidates_observed",
            **observations,
            reason="Candidates are not a verified loading contract; absence is not proof that no interface exists.",
        )
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, struct.error) as exc:
        report["reason"] = str(exc)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Explicit Steam appmanifest if discovery is ambiguous")
    args = parser.parse_args()
    found = [args.manifest] if args.manifest else check.discover_manifests(check.registered_steam_roots())
    if len(found) != 1:
        result = {"status": "inspection_refused", "runtime_allowed": False,
                  "reason": "Expected one Slotbound Steam manifest; specify --manifest"}
    else:
        result = inspect_entrypoints(found[0])
    print(json.dumps(result, indent=2))
    return 2 if result["status"] == "inspection_refused" else 0


if __name__ == "__main__":
    sys.exit(main())
