"""Bounded reader for public Windows PE loader metadata, never executable code.

Reads only DOS/PE headers, section mapping, and documented import/export name
tables. Does not load DLLs, disassemble instructions, inspect private symbols,
locate function bodies, derive addresses for hooking, or decrypt any data.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import struct

MAX_FILE = 256 * 1024 * 1024
MAX_READ = 128 * 1024
MAX_SECTIONS = 96
MAX_EXPORT_NAMES = 8192
MAX_IMPORTS = 256

MACHINES = {0x014C: "x86", 0x8664: "x64", 0xAA64: "arm64"}
# Public documented Lua/LuaJIT and LÖVE API names; no offsets or addresses
# are returned. Absence does not imply absence of a dynamically loaded API.
PUBLIC_EXPORTS = {
    "lua51.dll": frozenset({
        "lua_gettop", "lua_settop", "lua_pcall", "lua_getfield", "lua_pushcclosure",
        "luaL_newstate", "luaL_openlibs", "luaL_loadfile", "luaL_loadbuffer",
        "lua_close", "luaJIT_setmode", "luaopen_jit",
    }),
    "love.dll": frozenset({"luaopen_love"}),
}


class MetadataError(ValueError):
    pass


def _signature(info: os.stat_result) -> tuple[int, int, int]:
    return info.st_size, info.st_mtime_ns, info.st_ino


class PEReader:
    def __init__(self, stream, size: int):
        self.stream, self.size = stream, size
        self.sections: list[tuple[int, int, int]] = []
        self.headers_size = 0
        self.directory: list[tuple[int, int]] = []

    def read(self, position: int, length: int) -> bytes:
        if (position < 0 or length < 0 or length > MAX_READ or
                position + length > self.size):
            raise MetadataError("PE metadata range outside bounded file")
        self.stream.seek(position)
        result = self.stream.read(length)
        if len(result) != length:
            raise MetadataError("Truncated PE metadata")
        return result

    def headers(self) -> dict:
        dos = self.read(0, 64)
        if dos[:2] != b"MZ":
            raise MetadataError("Not a Windows PE file")
        pe = struct.unpack_from("<I", dos, 0x3C)[0]
        if pe < 64 or pe > MAX_READ:
            raise MetadataError("Invalid PE header location")
        coff = self.read(pe, 24)
        if coff[:4] != b"PE\0\0":
            raise MetadataError("Missing PE signature")
        machine, sections = struct.unpack_from("<HH", coff, 4)
        optional_size, characteristics = struct.unpack_from("<HH", coff, 20)
        if not 1 <= sections <= MAX_SECTIONS or not 96 <= optional_size <= 4096:
            raise MetadataError("Unsupported PE header bounds")
        optional = self.read(pe + 24, optional_size)
        magic = struct.unpack_from("<H", optional)[0]
        if magic == 0x10B:
            count_off, table_off, kind = 92, 96, "PE32"
        elif magic == 0x20B:
            count_off, table_off, kind = 108, 112, "PE32+"
        else:
            raise MetadataError("Unsupported PE optional header")
        if len(optional) < table_off:
            raise MetadataError("Truncated optional header")
        self.headers_size = struct.unpack_from("<I", optional, 60)[0]
        section_offset = pe + 24 + optional_size
        if not section_offset + sections * 40 <= self.headers_size <= self.size:
            raise MetadataError("Invalid PE headers size")
        number = struct.unpack_from("<I", optional, count_off)[0]
        if number > 16 or table_off + number * 8 > optional_size:
            raise MetadataError("Invalid PE data-directory count")
        self.directory = [struct.unpack_from("<II", optional, table_off + i*8) for i in range(number)]
        table = self.read(section_offset, sections * 40)
        for i in range(sections):
            _, virtual, raw_size, raw_pointer = struct.unpack_from("<IIII", table, i*40 + 8)
            if not raw_size:
                continue
            if virtual < self.headers_size or raw_pointer < self.headers_size or raw_pointer + raw_size > self.size:
                raise MetadataError("Section mapping outside file")
            self.sections.append((virtual, raw_size, raw_pointer))
        return {
            "machine": MACHINES.get(machine, "unknown"),
            "machine_code": f"0x{machine:04x}",
            "format": kind,
            "kind": "dll" if characteristics & 0x2000 else "image",
        }

    def map_rva(self, rva: int, length: int = 1) -> tuple[int, int]:
        if rva < 1 or length < 1 or rva + length > 0x100000000:
            raise MetadataError("Invalid metadata RVA")
        if rva < self.headers_size:
            if rva + length > self.headers_size:
                raise MetadataError("Metadata crosses PE headers")
            return rva, self.headers_size - rva
        matches = []
        for virtual, size, pointer in self.sections:
            if virtual <= rva < virtual + size:
                matches.append((pointer + rva - virtual, virtual + size - rva))
        if len(matches) != 1 or matches[0][1] < length:
            raise MetadataError("Missing or ambiguous raw metadata mapping")
        return matches[0]

    def at(self, rva: int, size: int) -> bytes:
        offset, _ = self.map_rva(rva, size)
        return self.read(offset, size)

    def name(self, rva: int) -> str:
        offset, remaining = self.map_rva(rva)
        raw = self.read(offset, min(remaining, 256))
        end = raw.find(b"\0")
        if not 0 < end < 256:
            raise MetadataError("Invalid or overlong PE name")
        try:
            value = raw[:end].decode("ascii")
        except UnicodeError as exc:
            raise MetadataError("Non-ASCII PE name") from exc
        if not re.fullmatch(r"[!-~]+", value):
            raise MetadataError("Invalid public metadata name")
        return value

    def data_directory(self, index: int, minimum: int) -> tuple[int, int] | None:
        if index >= len(self.directory):
            return None
        rva, size = self.directory[index]
        if rva == size == 0:
            return None
        if rva == 0 or size < minimum:
            raise MetadataError("Invalid PE metadata directory")
        return rva, size

    def import_names(self) -> list[str]:
        directory = self.data_directory(1, 20)
        if directory is None:
            return []
        rva, size = directory
        names = set()
        for index in range(min(size // 20, MAX_IMPORTS + 1)):
            record = self.at(rva + index*20, 20)
            if not any(record):
                return sorted(names)
            if index >= MAX_IMPORTS:
                break
            name_rva = struct.unpack_from("<I", record, 12)[0]
            name = self.name(name_rva).lower()
            # Public dependency basenames only; paths and arbitrary strings refused.
            if not re.fullmatch(r"[a-z0-9_.+-]{1,128}", name):
                raise MetadataError("Unexpected imported module name")
            names.add(name)
        raise MetadataError("Import descriptors missing terminator or exceed limit")

    def exported_public_names(self, allowed: frozenset[str]) -> dict[str, bool]:
        result = dict.fromkeys(sorted(allowed), False)
        if not allowed:
            return result
        directory = self.data_directory(0, 40)
        if directory is None:
            return result
        rva, _ = directory
        record = self.at(rva, 40)
        number, address = struct.unpack_from("<I", record, 24)[0], struct.unpack_from("<I", record, 32)[0]
        if number > MAX_EXPORT_NAMES:
            raise MetadataError("Export names exceed limit")
        if number == 0:
            return result
        pointers = self.at(address, 4*number)
        # Compare only bounded prefixes against explicitly listed public API
        # names. Do not return or parse unrelated/private export names.
        possible = {name.encode("ascii") + b"\0": name for name in allowed}
        max_length = max(map(len, possible))
        for (name_rva,) in struct.iter_unpack("<I", pointers):
            offset, remaining = self.map_rva(name_rva)
            raw = self.read(offset, min(remaining, max_length))
            end = raw.find(b"\0")
            if end >= 0:
                candidate = possible.get(raw[:end+1])
                if candidate:
                    result[candidate] = True
        return result


def inspect_pe(path: Path) -> dict:
    """Return public file-header evidence, not a game runtime permission decision."""
    if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
        raise MetadataError("Linked PE file refused")
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or not 64 <= before.st_size <= MAX_FILE:
        raise MetadataError("PE file is not a bounded regular file")
    with path.open("rb") as stream:
        if _signature(os.fstat(stream.fileno())) != _signature(before):
            raise MetadataError("PE file changed before reading")
        reader = PEReader(stream, before.st_size)
        result = reader.headers()
        result["imported_modules"] = reader.import_names()
        result["public_api_exports"] = reader.exported_public_names(PUBLIC_EXPORTS.get(path.name.lower(), frozenset()))
        if _signature(os.fstat(stream.fileno())) != _signature(before):
            raise MetadataError("PE file changed during reading")
    if _signature(path.stat()) != _signature(before):
        raise MetadataError("PE file changed during reading")
    return result
