"""Synthetic PE loader metadata and Steam fixture tests; no game files."""
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from src.compatibility import check, probe
from src.compatibility.pe_metadata import MetadataError, inspect_pe, MAX_EXPORT_NAMES


def synthetic_pe(*, machine=0x8664, pe32=False, dll=False, imports=(), exports=()) -> bytearray:
    """Minimal synthetic PE with name tables, no executable instructions."""
    data = bytearray(0xA00)
    pe = 0x80
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, pe)
    data[pe:pe+4] = b"PE\0\0"
    optional_size = 224 if pe32 else 240
    struct.pack_into("<HHIIIHH", data, pe+4, machine, 1, 0, 0, 0, optional_size, 0x2000 if dll else 0x2)
    optional = pe+24
    struct.pack_into("<H", data, optional, 0x10B if pe32 else 0x20B)
    struct.pack_into("<I", data, optional+60, 0x200)
    count_off, table_off = (92, 96) if pe32 else (108, 112)
    struct.pack_into("<I", data, optional+count_off, 16)
    section = optional+optional_size
    data[section:section+8] = b".rdata\0\0"
    struct.pack_into("<IIII", data, section+8, 0x800, 0x1000, 0x800, 0x200)
    def put_name(offset, value):
        raw = value.encode("ascii") + b"\0"
        data[offset:offset+len(raw)] = raw
        return 0x1000 + offset - 0x200
    if imports:
        struct.pack_into("<II", data, optional+table_off+8, 0x1000, (len(imports)+1)*20)
        for i, name in enumerate(imports):
            rva = put_name(0x280+i*32, name)
            struct.pack_into("<IIIII", data, 0x200+i*20, 0, 0, 0, rva, 0)
    if exports:
        struct.pack_into("<II", data, optional+table_off, 0x1300, 40)
        struct.pack_into("<I", data, 0x500+24, len(exports))
        struct.pack_into("<I", data, 0x500+32, 0x1340)
        for i, name in enumerate(exports):
            struct.pack_into("<I", data, 0x540+i*4, put_name(0x580+i*32, name))
    return data


class PEMetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def pe(self, data, name="lua51.dll"):
        path = self.root / name
        path.write_bytes(data)
        return inspect_pe(path)

    def test_public_imports_and_export_presence_only(self):
        result = self.pe(synthetic_pe(dll=True, imports=("LOVE.dll", "KERNEL32.dll"),
                                      exports=("lua_gettop", "luaJIT_setmode", "privateSymbol")))
        self.assertEqual(result["machine"], "x64")
        self.assertEqual(result["format"], "PE32+")
        self.assertEqual(result["kind"], "dll")
        self.assertEqual(result["imported_modules"], ["kernel32.dll", "love.dll"])
        self.assertTrue(result["public_api_exports"]["lua_gettop"])
        self.assertTrue(result["public_api_exports"]["luaJIT_setmode"])
        self.assertFalse(result["public_api_exports"]["lua_pcall"])
        self.assertNotIn("privateSymbol", json.dumps(result))
        self.assertNotIn("address", json.dumps(result))

    def test_x86_and_arm64_headers(self):
        self.assertEqual(self.pe(synthetic_pe(machine=0x14C, pe32=True))["format"], "PE32")
        self.assertEqual(self.pe(synthetic_pe(machine=0xAA64))["machine"], "arm64")

    def test_no_export_name_table_for_unknown_module(self):
        result = self.pe(synthetic_pe(exports=("privateSymbol",)), "Slotbound.exe")
        self.assertEqual(result["public_api_exports"], {})

    def test_unrecognized_or_truncated_file(self):
        for raw in (b"bad", b"X"*80, synthetic_pe()[:0x150]):
            with self.subTest(size=len(raw)), self.assertRaises(MetadataError):
                self.pe(raw)

    def test_invalid_mapping_and_bounded_export_count(self):
        data = synthetic_pe(exports=("lua_gettop",))
        struct.pack_into("<I", data, 0x500+24, MAX_EXPORT_NAMES+1)
        with self.assertRaises(MetadataError):
            self.pe(data)
        data = synthetic_pe(imports=("love.dll",))
        struct.pack_into("<I", data, 0x200+12, 0xFFFFFFFF)
        with self.assertRaises(MetadataError):
            self.pe(data)

    def test_unterminated_import_table_refused(self):
        data = synthetic_pe(imports=("love.dll",))
        # Declare a single nonzero descriptor, excluding the null terminator.
        struct.pack_into("<I", data, 0x80+24+112+8+4, 20)
        with self.assertRaises(MetadataError):
            self.pe(data)

    def test_invalid_import_path_refused(self):
        with self.assertRaises(MetadataError):
            self.pe(synthetic_pe(imports=("../thing.dll",)))

    def test_unrelated_malformed_export_name_is_not_reported(self):
        data = synthetic_pe(exports=("lua_gettop",))
        data[0x580] = 0xFF
        self.assertFalse(self.pe(data)["public_api_exports"]["lua_gettop"])


class IntegrationProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        steamapps = self.root / "steamapps"
        self.game = steamapps / "common" / "Slotbound"
        self.game.mkdir(parents=True)
        self.manifest = steamapps / "appmanifest_4459590.acf"
        self.write_manifest("4459590", "123")
        (self.game / "Slotbound.exe").write_bytes(synthetic_pe(imports=("love.dll", "lua51.dll", "steam_api64.dll")))
        (self.game / "love.dll").write_bytes(synthetic_pe(dll=True, exports=("luaopen_love",)))
        (self.game / "lua51.dll").write_bytes(synthetic_pe(dll=True, exports=("lua_gettop", "lua_pcall", "luaJIT_setmode")))
        (self.game / "steam_api64.dll").write_bytes(synthetic_pe(dll=True))
        (self.game / "Slotbound.dat").write_bytes(b"opaque synthetic data, not executable")
        self.catalog = self.root / "builds.json"
        self.catalog.write_text(json.dumps({"schema_version": 1, "appid": check.APP_ID, "builds": {
            "123": {"sha256": {n: hashlib.sha256((self.game/n).read_bytes()).hexdigest()
                               for n in check.REQUIRED_FILES}}
        }}), encoding="utf-8")

    def write_manifest(self, appid, build):
        self.manifest.write_text(f'"AppState"\n{{\n"appid" "{appid}"\n"buildid" "{build}"\n"installdir" "Slotbound"\n}}\n',
                                 encoding="utf-8")

    def run_probe(self):
        return probe.inspect_installation(self.manifest, self.catalog)

    def test_known_baseline_reports_public_evidence_without_authorization(self):
        report = self.run_probe()
        self.assertEqual(report["status"], "probe_completed")
        self.assertEqual(report["compatibility"]["status"], "baseline_match")
        self.assertFalse(report["runtime_allowed"])
        self.assertFalse(report["package_contents_interpreted"])
        self.assertFalse(report["game_launched"])
        self.assertTrue(any("LuaJIT family" in item for item in report["observations"]))
        self.assertEqual(report["adapter_status"], "unverified")

    def test_unknown_build_fingerprints_observed_not_enrolled(self):
        before_catalog = self.catalog.read_bytes()
        self.write_manifest("4459590", "456")
        report = self.run_probe()
        self.assertEqual(report["compatibility"]["status"], "unknown_build")
        self.assertEqual(set(report["observed_fingerprints"]), set(check.REQUIRED_FILES))
        self.assertFalse(report["runtime_allowed"])
        self.assertEqual(self.catalog.read_bytes(), before_catalog)

    def test_changed_known_binary_stays_denied(self):
        (self.game / "lua51.dll").write_bytes(synthetic_pe(dll=True, exports=("lua_gettop",)))
        report = self.run_probe()
        self.assertEqual(report["compatibility"]["status"], "fingerprint_mismatch")
        self.assertFalse(report["runtime_allowed"])

    def test_visible_candidate_detection_no_source_reading(self):
        (self.game / "mods").mkdir()
        (self.game / "main.lua").write_text("PROPRIETARY_TEST_SENTINEL", encoding="utf-8")
        report = self.run_probe()
        self.assertEqual(report["visible_candidates"]["mods"], "directory_present")
        self.assertEqual(report["visible_candidates"]["main.lua"], "file_present")
        self.assertNotIn("PROPRIETARY_TEST_SENTINEL", json.dumps(report))
        self.assertFalse(report["runtime_allowed"])

    def test_missing_or_invalid_pe_is_partial_evidence(self):
        (self.game / "love.dll").unlink()
        (self.game / "steam_api64.dll").write_bytes(b"invalid")
        report = self.run_probe()
        self.assertEqual(report["status"], "probe_completed")
        self.assertEqual(report["pe_metadata"]["love.dll"]["status"], "unavailable")
        self.assertEqual(report["pe_metadata"]["steam_api64.dll"]["status"], "unavailable")
        self.assertFalse(report["runtime_allowed"])

    def test_wrong_appid_refused_without_probe(self):
        self.write_manifest("1234", "123")
        report = self.run_probe()
        self.assertEqual(report["status"], "inspection_error")
        self.assertEqual(report["pe_metadata"], {})

    def test_no_files_written(self):
        before = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.run_probe()
        after = {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_changes_during_probe_fail_closed(self):
        original = probe.inspect_pe
        def change_after_read(path):
            result = original(path)
            if path.name == "Slotbound.exe":
                self.write_manifest("4459590", "777")
            return result
        with patch.object(probe, "inspect_pe", side_effect=change_after_read):
            report = self.run_probe()
        self.assertEqual(report["status"], "inspection_error")
        self.assertFalse(report["runtime_allowed"])
        self.assertIn("changed", report["reason"])


    def test_change_between_baseline_and_probe_refused(self):
        original = check.inspect
        def change_after_baseline(manifest, catalog):
            result = original(manifest, catalog)
            (self.game / "lua51.dll").write_bytes(synthetic_pe(dll=True))
            return result
        with patch.object(check, "inspect", side_effect=change_after_baseline):
            report = self.run_probe()
        self.assertEqual(report["status"], "inspection_error")
        self.assertFalse(report["runtime_allowed"])
        self.assertIn("changed", report["reason"])
