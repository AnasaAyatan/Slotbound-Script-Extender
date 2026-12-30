"""Manager-to-runtime handoff tests: synthetic packages, no real game calls."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import os
from types import SimpleNamespace

from src.manager.controller import Manager, create_demo
from src.runtime import session_plan as p


class SessionPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager, self.workspace = create_demo(self.root)
        self.hello = self.manager.packages.mods / "example.hello"

    def prepare(self):
        return p.prepare(self.manager)

    def test_dependency_order_and_no_authorization(self):
        plan = self.prepare()
        self.assertEqual(plan["load_order"], ["example.core", "example.hello"])
        self.assertEqual(plan["packages"][1]["requires"], ["example.core"])
        self.assertEqual(plan["packages"][1]["config"], {"greeting": "SBSE", "show_notice": True,
                                                       "notice_count": 3, "notice_style": "Classic"})
        self.assertEqual(plan["status"], "prepared_not_authorized")
        self.assertIs(plan["runtime_allowed"], False)

    def test_deterministic_across_workspace_paths(self):
        other, _ = create_demo(self.root)
        self.assertEqual(self.prepare(), p.prepare(other))

    def test_active_profile_changes_plan(self):
        first = self.prepare()
        self.manager.create_profile("different", copy_from="default")
        self.manager.select_profile("different")
        self.assertNotEqual(first["plan_sha256"], self.prepare()["plan_sha256"])

    def test_config_changes_plan(self):
        first = self.prepare()
        self.manager.set_config("example.hello", "greeting", '"Changed"', "default")
        second = self.prepare()
        self.assertNotEqual(first["plan_sha256"], second["plan_sha256"])
        self.assertEqual(first["packages"][1]["content_sha256"], second["packages"][1]["content_sha256"])

    def test_invalid_declared_override_blocks_handoff_and_reset_repairs(self):
        self.manager.profiles.set_config("example.hello", "notice_count", 99, "default")
        with self.assertRaisesRegex(p.PlanError, "notice_count"):
            self.prepare()
        self.manager.reset_declared("example.hello", "notice_count", "default")
        self.assertEqual(self.prepare()["packages"][1]["config"]["notice_count"], 3)

    def test_declared_override_changes_handoff(self):
        first = self.prepare()
        self.manager.set_declared("example.hello", "notice_style", "Compact", "default")
        second = self.prepare()
        self.assertNotEqual(first["plan_sha256"], second["plan_sha256"])
        self.assertEqual(second["packages"][1]["config"]["notice_style"], "Compact")

    def test_entrypoint_change_detected_without_execution(self):
        first = self.prepare()
        (self.hello / "main.lua").write_text('error("not executed")', encoding="ascii")
        second = self.prepare()
        self.assertNotEqual(first["packages"][1]["content_sha256"], second["packages"][1]["content_sha256"])
        self.assertNotEqual(first["plan_sha256"], second["plan_sha256"])

    def test_asset_change_detected(self):
        first = self.prepare()
        (self.hello / "extra.txt").write_text("original fixture", encoding="ascii")
        self.assertNotEqual(first["plan_sha256"], self.prepare()["plan_sha256"])

    def test_package_update_changes_plan(self):
        first = self.prepare()
        self.manager.install(self.workspace / "archives" / "example.hello-1.1.0.zip", update=True)
        second = self.prepare()
        self.assertEqual(second["packages"][1]["version"], "1.1.0")
        self.assertNotEqual(first["plan_sha256"], second["plan_sha256"])

    def test_missing_requested_package_blocks(self):
        self.manager.uninstall("example.hello")
        with self.assertRaisesRegex(p.PlanError, "Missing mod"):
            self.prepare()

    def test_existing_package_lock_blocks(self):
        self.manager.packages.lock.write_text("fixture", encoding="ascii")
        with self.assertRaisesRegex(p.PlanError, "writer"):
            self.prepare()

    def test_profile_lock_blocks(self):
        self.manager.profiles.lock.write_text("fixture", encoding="ascii")
        with self.assertRaisesRegex(p.PlanError, "writer"):
            self.prepare()

    def test_pending_transaction_blocks(self):
        self.manager.packages.journal.write_text("{}", encoding="ascii")
        with self.assertRaisesRegex(ValueError, "Unfinished package transaction"):
            self.prepare()

    def test_invalid_file_type_blocks(self):
        (self.hello / "extra.exe").write_bytes(b"fixture")
        with self.assertRaisesRegex(p.PlanError, "Unsupported package file"):
            self.prepare()

    def test_hardlinked_file_blocks(self):
        outside = self.root / "outside.txt"
        outside.write_text("fixture", encoding="ascii")
        try:
            os.link(outside, self.hello / "extra.txt")
        except OSError:
            self.skipTest("Hardlink creation not available")
        with self.assertRaisesRegex(p.PlanError, "Unsupported package file"):
            self.prepare()

    def test_linked_file_blocks(self):
        outside = self.root / "outside.txt"
        outside.write_text("fixture", encoding="ascii")
        try:
            (self.hello / "extra.txt").symlink_to(outside)
        except OSError:
            self.skipTest("Symlink creation not available")
        with self.assertRaisesRegex(p.PlanError, "Unsafe package entry"):
            self.prepare()

    def test_path_and_handle_stats_can_differ(self):
        # Emulate Windows reporting different metadata through path stat
        # and fstat. File contents and actual open handle are unchanged.
        real_stat = Path.stat
        expected = self.prepare()
        def different_path_stat(path, *args, **kwargs):
            info = real_stat(path, *args, **kwargs)
            if path.name == "main.lua" and kwargs.get("follow_symlinks", True):
                return SimpleNamespace(
                    **{k: getattr(info, k) for k in (
                        "st_mode", "st_size", "st_mtime_ns", "st_dev", "st_nlink")},
                    st_ino=info.st_ino + 1, st_ctime_ns=info.st_ctime_ns + 100)
            return info
        with patch.object(Path, "stat", different_path_stat):
            self.assertEqual(self.prepare(), expected)

    def test_reopened_handle_identity_mismatch_blocks(self):
        # Keep both calls real, then emulate path replacement by changing
        # the reported identity of the independently opened verification file.
        real = p.checked_file_stat
        calls = 0
        def changed_handle(stream, relative):
            nonlocal calls
            info = real(stream, relative)
            calls += 1
            if calls == 3:
                return SimpleNamespace(**{key: getattr(info, key) for key in (
                    "st_dev", "st_mode", "st_nlink", "st_size", "st_mtime_ns",
                    "st_ctime_ns")}, st_ino=info.st_ino + 1)
            return info
        with patch.object(p, "checked_file_stat", side_effect=changed_handle):
            with self.assertRaisesRegex(p.PlanError, "File changed during hashing"):
                self.prepare()

    def test_same_handle_metadata_change_blocks(self):
        real = p.checked_file_stat
        calls = 0
        def changed_handle(stream, relative):
            nonlocal calls
            info = real(stream, relative)
            calls += 1
            if calls == 2:
                return SimpleNamespace(**{key: getattr(info, key) for key in (
                    "st_dev", "st_ino", "st_mode", "st_nlink", "st_size",
                    "st_ctime_ns")}, st_mtime_ns=info.st_mtime_ns + 100)
            return info
        with patch.object(p, "checked_file_stat", side_effect=changed_handle):
            with self.assertRaisesRegex(p.PlanError, "File changed during hashing"):
                self.prepare()

    def test_session_budget_blocks(self):
        with patch.object(p, "MAX_SESSION_BYTES", 1):
            with self.assertRaisesRegex(p.PlanError, "byte limit"):
                self.prepare()

    def test_state_change_between_observations_blocks(self):
        real = p._snapshot
        calls = 0
        def change(manager, game):
            nonlocal calls
            calls += 1
            if calls == 2:
                (self.hello / "extra.txt").write_text("fixture", encoding="ascii")
            return real(manager, game)
        with patch.object(p, "_snapshot", side_effect=change):
            with self.assertRaisesRegex(p.PlanError, "changed"):
                self.prepare()

    def test_unknown_game_blocks(self):
        with patch.object(self.manager, "scan", return_value={
            "status": "unknown_build", "reason": "new game build", "build_id": "987"}):
            with self.assertRaisesRegex(p.PlanError, "unknown_build"):
                p.prepare(self.manager, scan_game=True)

    def test_game_change_blocks(self):
        game = {"status": "baseline_match", "build_id": "1", "fingerprints": {"fake": "a"}}
        with patch.object(self.manager, "scan", side_effect=[game, {**game, "build_id": "2"}]):
            with self.assertRaisesRegex(p.PlanError, "changed"):
                p.prepare(self.manager, scan_game=True)

    def test_recognized_build_still_denied(self):
        game = {"status": "baseline_match", "build_id": "1", "fingerprints": {"fake": "a"},
                "runtime_allowed": True}
        with patch.object(self.manager, "scan", return_value=game):
            plan = p.prepare(self.manager, scan_game=True)
        self.assertFalse(plan["runtime_allowed"])
        self.assertEqual(plan["game"]["build_id"], "1")
        self.assertNotIn("runtime_allowed", plan["game"])

    def test_summary_omits_configuration_values_and_file_paths(self):
        report = p.summary(self.prepare())
        self.assertNotIn("config", report["packages"][1])
        self.assertNotIn("entries", report["packages"][1])
        self.assertNotIn("entrypoint", report["packages"][1])

    def test_read_only_empty_store(self):
        absent = self.root / "absent"
        plan = p.prepare(Manager(absent))
        self.assertEqual(plan["packages"], [])
        self.assertFalse(absent.exists())

    def test_preparation_does_not_modify_state(self):
        def snapshot():
            return {str(f.relative_to(self.manager.root)): f.read_bytes()
                    for f in self.manager.root.rglob("*") if f.is_file()}
        before = snapshot()
        self.prepare()
        self.assertEqual(before, snapshot())


if __name__ == "__main__":
    unittest.main()
