"""Fixture-only tests; never query a running process or Steam."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from src.compatibility import check, live


class LiveCompatibilityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.manifest = self.root / "steamapps/appmanifest_4459590.acf"
        self.game = self.manifest.parent / "common/Slotbound"
        self.game.mkdir(parents=True)
        self.manifest.write_text('"appid" "4459590"\n"buildid" "1"\n"installdir" "Slotbound"\n')
        fingerprints = {}
        for name in (*check.REQUIRED_FILES, "SDL2.dll"):
            data = name.encode("ascii")
            (self.game / name).write_bytes(data)
            if name in check.REQUIRED_FILES:
                fingerprints[name] = hashlib.sha256(data).hexdigest()
        self.catalog = self.root / "catalog.json"
        self.catalog.write_text(json.dumps({"schema_version": 1, "appid": check.APP_ID,
                                          "builds": {"1": {"sha256": fingerprints}}}))
        self.data = {"processes": [{
            "pid": 123, "start_ticks": "638000000000000000",
            "path": str(self.game / "Slotbound.exe"),
            "modules": [{"name": n, "path": str(self.game / n), "version": ""} for n in live.REQUIRED_MODULES],
        }]}

    def inspect(self, expected, source=None):
        r = live.inspect_live(self.manifest, self.catalog,
                              inventory=source if source is not None else lambda: copy.deepcopy(self.data))
        self.assertEqual(r["status"], expected, r["reason"])
        self.assertIs(r["runtime_allowed"], False)
        self.assertIs(r["session_isolation_verified"], False)
        self.assertIs(r["in_memory_code_verified"], False)
        return r

    def test_expected_live_baseline_remains_disabled(self):
        r = self.inspect("live_baseline_match")
        self.assertEqual(set(r["modules"]), set(live.REQUIRED_MODULES))
        self.assertIsNone(r["modules"]["lua51.dll"]["file_version"])

    def test_not_running(self):
        self.data["processes"] = []
        self.inspect("not_running")

    def test_multiple_processes(self):
        self.data["processes"] *= 2
        self.inspect("ambiguous_process")

    def test_unrecognized_build_never_queries_process(self):
        self.manifest.write_text(self.manifest.read_text().replace('"1"', '"2"'))
        self.inspect("build_not_recognized", lambda: self.fail("Inventory must not be called"))

    def test_modified_build_never_queries_process(self):
        (self.game / "love.dll").write_bytes(b"changed")
        self.inspect("build_not_recognized", lambda: self.fail("Inventory must not be called"))

    def test_executable_outside_installation(self):
        other = self.root / "Slotbound.exe"
        other.write_bytes(b"other")
        self.data["processes"][0]["path"] = str(other)
        self.inspect("process_path_mismatch")

    def test_module_outside_installation(self):
        other = self.root / "lua51.dll"
        other.write_bytes(b"other")
        self.data["processes"][0]["modules"][1]["path"] = str(other)
        self.inspect("module_path_mismatch")

    def test_missing_module(self):
        self.data["processes"][0]["modules"].pop()
        self.inspect("modules_missing")

    def test_duplicate_module(self):
        self.data["processes"][0]["modules"][1] = self.data["processes"][0]["modules"][0]
        self.inspect("inspection_error")

    def test_malformed_process_identity(self):
        self.data["processes"][0]["pid"] = True
        self.inspect("inspection_error")

    def test_inventory_denied(self):
        def denied():
            raise PermissionError("not accessible")
        self.inspect("inspection_error", denied)

    def test_disk_modified_during_inventory(self):
        def changed():
            (self.game / "love.dll").write_bytes(b"changed")
            return self.data
        self.inspect("build_changed", changed)

    def test_module_names_case_insensitive(self):
        self.data["processes"][0]["modules"][0]["name"] = "LOVE.DLL"
        self.inspect("live_baseline_match")

    def test_nonwindows_transport_refused(self):
        from unittest.mock import patch
        with patch.object(live.os, "name", "posix"):
            with self.assertRaises(ValueError):
                live.windows_inventory()
