"""Fixture-only tests: no original game files, Steam or Windows required."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/compatibility"))
import check


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.steam = self.root / "steam"
        self.manifest = self.steam / "steamapps/appmanifest_4459590.acf"
        self.game = self.steam / "steamapps/common/Slotbound"
        self.game.mkdir(parents=True)
        self.write_manifest()
        expected = {}
        for name in check.REQUIRED_FILES:
            content = ("Synthetic test fixture: " + name).encode()
            (self.game / name).write_bytes(content)
            expected[name] = hashlib.sha256(content).hexdigest()
        self.catalog = self.root / "catalog.json"
        self.catalog.write_text(json.dumps({
            "schema_version": 1, "appid": check.APP_ID,
            "builds": {"1": {"sha256": expected}},
        }), encoding="utf-8")

    def write_manifest(self, build="1", appid=check.APP_ID, install="Slotbound"):
        self.manifest.write_text(
            f'"AppState"\n{{\n "appid" "{appid}"\n "buildid" "{build}"\n "installdir" "{install}"\n}}\n',
            encoding="utf-8",
        )

    def assert_status(self, status):
        result = check.inspect(self.manifest, self.catalog)
        self.assertEqual(result["status"], status, result["reason"])
        self.assertFalse(result["runtime_allowed"])
        return result

    def test_known_build_and_fingerprints(self):
        self.assert_status("baseline_match")

    def test_new_build_fails_closed(self):
        self.write_manifest(build="2")
        self.assert_status("unknown_build")

    def test_changed_file_fails_closed(self):
        (self.game / "love.dll").write_bytes(b"changed")
        self.assert_status("fingerprint_mismatch")

    def test_missing_package_fails_closed(self):
        (self.game / "Slotbound.dat").unlink()
        self.assert_status("fingerprint_mismatch")

    def test_wrong_app_id_rejected(self):
        self.write_manifest(appid="123")
        self.assert_status("inspection_error")

    def test_invalid_install_dir_rejected(self):
        self.write_manifest(install="../outside")
        self.assert_status("inspection_error")

    def test_duplicate_build_id_rejected(self):
        text = self.manifest.read_text()
        self.manifest.write_text(text + '\n"buildid" "2"\n')
        self.assert_status("inspection_error")

    def test_malformed_catalog_fails_closed(self):
        self.catalog.write_text("{}")
        self.assert_status("inspection_error")

    def test_catalog_fixture_validates_actual_schema(self):
        self.assertIn("27477013", check.load_catalog(check.DEFAULT_CATALOG))

    def test_single_manifest_discovery(self):
        self.assertEqual(check.discover_manifests([self.steam]), [self.manifest.resolve()])

    def test_additional_steam_library_discovery(self):
        other = self.root / "other-library"
        extra = other / "steamapps/appmanifest_4459590.acf"
        extra.parent.mkdir(parents=True)
        extra.write_text("fixture")
        (self.steam / "steamapps/libraryfolders.vdf").write_text(
            f'"libraryfolders"\n{{\n "1"\n {{\n "path" "{other}"\n }}\n}}'
        )
        self.assertEqual(set(check.discover_manifests([self.steam])), {self.manifest.resolve(), extra.resolve()})

    def test_absent_manifest_fails_closed(self):
        self.manifest.unlink()
        self.assert_status("inspection_error")


if __name__ == "__main__":
    unittest.main()
