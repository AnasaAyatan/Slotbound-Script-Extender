"""Isolated SBSE profile storage and planning tests."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.core.plugin_manifest import ManifestError
from src.core.profiles import MAX_BYTES, ProfileError, ProfileStore, parse_json

EXAMPLES = Path(__file__).resolve().parents[1] / "examples/mods"


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "SBSE-test"
        self.store = ProfileStore(self.root)

    def test_default_snapshot_is_read_only(self):
        state = self.store.snapshot()
        self.assertEqual(state["active_profile"], "default")
        self.assertEqual(state["profiles"]["default"]["requested"], [])
        self.assertFalse(self.root.exists())

    def test_create_and_select_persist(self):
        self.store.create("challenge")
        self.store.select("challenge")
        reopened = ProfileStore(self.root)
        self.assertEqual(reopened.snapshot()["active_profile"], "challenge")
        self.assertIn("default", reopened.snapshot()["profiles"])

    def test_create_duplicate_refused(self):
        self.store.create("challenge")
        before = self.store.path.read_bytes()
        with self.assertRaisesRegex(ProfileError, "already exists"):
            self.store.create("challenge")
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_invalid_profile_id_refused(self):
        with self.assertRaises(ManifestError):
            self.store.create("../outside")
        self.assertFalse(self.root.exists())

    def test_unknown_profile_refused(self):
        with self.assertRaisesRegex(ProfileError, "Unknown profile"):
            self.store.select("missing")
        self.assertFalse(self.store.path.exists())

    def test_requested_set_persists_and_sorts(self):
        self.store.set_requested(["example.hello", "example.core"])
        profile = ProfileStore(self.root).snapshot()["profiles"]["default"]
        self.assertEqual(profile["requested"], ["example.core", "example.hello"])

    def test_duplicate_requests_refused(self):
        with self.assertRaisesRegex(ProfileError, "Duplicate requested"):
            self.store.set_requested(["example.hello", "example.hello"])

    def test_clear_requested(self):
        self.store.set_requested(["example.hello"])
        self.store.set_requested([])
        self.assertEqual(self.store.snapshot()["profiles"]["default"]["requested"], [])

    def test_profile_isolation(self):
        self.store.set_requested(["example.hello"])
        self.store.create("vanilla")
        self.store.select("vanilla")
        state = self.store.snapshot()
        self.assertEqual(state["profiles"]["vanilla"]["requested"], [])
        self.assertEqual(state["profiles"]["default"]["requested"], ["example.hello"])

    def test_per_mod_configuration(self):
        self.store.set_config("example.hello", "toggle", True)
        self.store.set_config("example.hello", "settings", {"rate": [1, 2.5, None]})
        self.assertEqual(self.store.snapshot()["profiles"]["default"]["config"]["example.hello"],
                         {"toggle": True, "settings": {"rate": [1, 2.5, None]}})

    def test_config_clone_isolated(self):
        self.store.set_config("example.hello", "level", {"value": 1})
        self.store.set_requested(["example.hello"])
        self.store.create("copy", copy_from="default")
        self.store.set_config("example.hello", "level", {"value": 2}, "copy")
        state = self.store.snapshot()["profiles"]
        self.assertEqual(state["default"]["config"]["example.hello"]["level"], {"value": 1})
        self.assertEqual(state["copy"]["config"]["example.hello"]["level"], {"value": 2})
        self.assertEqual(state["copy"]["requested"], ["example.hello"])

    def test_unset_config(self):
        self.store.set_config("example.hello", "toggle", True)
        self.store.unset_config("example.hello", "toggle")
        self.assertEqual(self.store.snapshot()["profiles"]["default"]["config"], {})
        with self.assertRaisesRegex(ProfileError, "not present"):
            self.store.unset_config("example.hello", "toggle")

    def test_reject_nonfinite(self):
        for value in (float("inf"), float("nan"), {"x": float("inf")}):
            with self.subTest(value=value), self.assertRaises(ProfileError):
                self.store.set_config("example.hello", "number", value)

    def test_invalid_config_key(self):
        with self.assertRaisesRegex(ProfileError, "Config key"):
            self.store.set_config("example.hello", "../bad", True)

    def test_config_depth_limit(self):
        deep = 0
        for _ in range(18):
            deep = [deep]
        with self.assertRaisesRegex(ProfileError, "nesting"):
            self.store.set_config("example.hello", "deep", deep)

    def test_delete_inactive(self):
        self.store.create("remove")
        self.store.delete("remove")
        self.assertNotIn("remove", self.store.snapshot()["profiles"])

    def test_delete_active_refused(self):
        with self.assertRaisesRegex(ProfileError, "active profile"):
            self.store.delete("default")

    def test_corrupt_state_not_overwritten(self):
        self.root.mkdir()
        self.store.path.write_bytes(b"broken")
        with self.assertRaises(ProfileError):
            self.store.create("new")
        self.assertEqual(self.store.path.read_bytes(), b"broken")
        self.assertFalse(self.store.lock.exists())

    def test_duplicate_json_key_rejected(self):
        with self.assertRaisesRegex(ProfileError, "Duplicate JSON key"):
            parse_json('{"a":1,"a":2}')

    def test_invalid_json_number_rejected(self):
        with self.assertRaisesRegex(ProfileError, "Non-finite"):
            parse_json("NaN")

    def test_existing_lock_not_removed(self):
        self.root.mkdir()
        self.store.lock.write_text("existing lock")
        with self.assertRaisesRegex(ProfileError, "locked"):
            self.store.create("new")
        self.assertEqual(self.store.lock.read_text(), "existing lock")
        self.assertFalse(self.store.path.exists())

    def test_oversize_write_preserves_old_state(self):
        self.store.create("safe")
        before = self.store.path.read_bytes()
        with self.assertRaisesRegex(ProfileError, "1 MiB"):
            self.store.set_config("example.hello", "big", "x" * MAX_BYTES)
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_failed_atomic_replace_preserves_old_state(self):
        self.store.create("safe")
        before = self.store.path.read_bytes()
        with patch("src.core.profiles.os.replace", side_effect=OSError("fixture failure")):
            with self.assertRaisesRegex(OSError, "fixture failure"):
                self.store.create("not-saved")
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertFalse(self.store.lock.exists())
        self.assertEqual(list(self.root.glob(".profiles-*.tmp")), [])

    def test_reject_game_directory(self):
        game = Path(self.temp.name) / "game"
        game.mkdir()
        (game / "Slotbound.exe").write_text("synthetic fixture")
        with self.assertRaisesRegex(ProfileError, "game installation"):
            ProfileStore(game / "SBSE").create("new")
        self.assertFalse((game / "SBSE").exists())

    def test_valid_profile_plan(self):
        self.store.create("test")
        self.store.set_requested(["example.hello"], "test")
        self.store.set_config("example.hello", "toggle", True, "test")
        before = self.store.path.read_bytes()
        result = self.store.plan(EXAMPLES, "test", game_build="27477013")
        self.assertEqual(result["status"], "plan_valid")
        self.assertEqual(result["profile"], "test")
        self.assertEqual(result["auto_included"], ["example.core"])
        self.assertEqual(result["load_order"], ["example.core", "example.hello"])
        self.assertEqual(result["configured_mods"], ["example.hello"])
        self.assertFalse(result["runtime_allowed"])
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_missing_profile_mod_blocks_plan(self):
        self.store.set_requested(["unknown.mod"])
        result = self.store.plan(EXAMPLES)
        self.assertEqual(result["status"], "plan_blocked")
        self.assertEqual(result["load_order"], [])
        self.assertFalse(result["runtime_allowed"])


if __name__ == "__main__":
    unittest.main()
