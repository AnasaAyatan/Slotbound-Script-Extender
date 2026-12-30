"""Synthetic executable extension-interface tests; no game files."""
import hashlib
import json
import struct
import unittest
from unittest.mock import patch

from src.compatibility.entrypoints import inspect_entrypoints, scan_image, MetadataError
import test_integration_probe as fixtures
from test_integration_probe import synthetic_pe


def image(*, markers=(), exports=(), flags=0x40000040):
    data = synthetic_pe(exports=exports)
    struct.pack_into("<I", data, 0x80+24+240+36, flags)
    offset = 0x700
    for marker in markers:
        data[offset:offset+len(marker)] = marker
        offset += len(marker)+8
    return data


class EntrypointTests(unittest.TestCase):
    def test_ascii_wide_and_exact_options(self):
        result = scan_image(image(markers=(b"--help\0", b"--mod-dir\0",
                                            "--offline\0".encode("utf-16-le"),
                                            b"abc--plugin\0", b"--script-extra\0")))
        self.assertEqual(result["engine_option_markers"], ["--help"])
        self.assertEqual(result["extension_or_session_option_markers"], ["--mod-dir", "--offline"])

    def test_only_explicit_extension_names(self):
        result = scan_image(image(exports=("SbRegisterMod", "LuaOpenSomething",
                                           "luaopen_slotbound", "GetModifier",
                                           "RegisterPlugin", "PRIVATE_SENTINEL")))
        self.assertEqual(result["extension_named_exports"],
                         ["RegisterPlugin", "SbRegisterMod", "luaopen_slotbound"])

    def test_skip_executable_and_writable_sections(self):
        for flags in (0x60000040, 0xC0000040, 0):
            with self.subTest(flags=flags):
                result = scan_image(image(markers=(b"--mod-dir\0",), flags=flags))
                self.assertEqual(result["read_only_data_sections_scanned"], 0)
                self.assertEqual(result["extension_or_session_option_markers"], [])

    def test_malformed_refused(self):
        with self.assertRaises(MetadataError):
            scan_image(b"MZ")

    def test_no_proprietary_strings_or_addresses(self):
        result = scan_image(image(markers=(b"PRIVATE_SENTINEL\0", b"--mod-dir\0")))
        self.assertNotIn("PRIVATE_SENTINEL", json.dumps(result))
        self.assertNotIn("address", json.dumps(result))

    def test_reviewed_installation_and_drift(self):
        fixture = fixtures.IntegrationProbeTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        executable = fixture.game / "Slotbound.exe"
        executable.write_bytes(image(markers=(b"--mod-dir\0",)))
        catalog = json.loads(fixture.catalog.read_text(encoding="utf-8"))
        catalog["builds"]["123"]["sha256"]["Slotbound.exe"] = hashlib.sha256(executable.read_bytes()).hexdigest()
        fixture.catalog.write_text(json.dumps(catalog), encoding="utf-8")
        report = inspect_entrypoints(fixture.manifest, fixture.catalog)
        self.assertEqual(report["status"], "candidates_observed")
        self.assertFalse(report["loader_verified"])
        self.assertFalse(report["runtime_allowed"])
        self.assertFalse(report["game_launched"])
        executable.write_bytes(image())
        report = inspect_entrypoints(fixture.manifest, fixture.catalog)
        self.assertEqual(report["status"], "inspection_refused")
        self.assertNotIn("extension_named_exports", report)

    def test_recheck_discards_candidates_on_drift(self):
        fixture = fixtures.IntegrationProbeTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        from src.compatibility import check
        baseline = check.inspect(fixture.manifest, fixture.catalog)
        with patch("src.compatibility.entrypoints.check.inspect",
                   side_effect=[baseline, {**baseline, "status": "fingerprint_mismatch"}]):
            report = inspect_entrypoints(fixture.manifest, fixture.catalog)
        self.assertEqual(report["status"], "inspection_refused")
        self.assertNotIn("extension_named_exports", report)
