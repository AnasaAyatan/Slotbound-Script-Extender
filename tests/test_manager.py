"""Exercise the manager service with real stores and synthetic files only."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from src.core.packages import PackageError
from src.core.profiles import ProfileError
from src.core.save_backup import BackupError
from src.manager.controller import Manager, create_demo


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manager = Manager(self.root / "state")

    def demo(self):
        self.manager, self.workspace = create_demo(self.root)
        return self.manager

    def rows(self):
        return {r["id"]: r for r in self.manager.snapshot()["mods"]}

    def archive(self, mid, **properties):
        path = self.root / f"{mid}.zip"
        manifest = {"schema_version": 1, "id": mid, "name": mid, "version": "1.0.0",
                    "entrypoint": "main.lua", "requires_sbse": ">=0.1.0 <1.0.0", **properties}
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(f"{mid}/mod.json", json.dumps(manifest))
            # If any path accidentally executes Lua, this fixture would fail.
            archive.writestr(f"{mid}/main.lua", 'error("must never run")')
        return path

    def test_empty_preview_is_read_only(self):
        view = self.manager.snapshot()
        self.assertFalse(self.manager.root.exists())
        self.assertEqual(view["profiles"], ["default"])
        self.assertFalse(view["runtime_allowed"])
        self.assertEqual(view["plan"]["load_order"], [])
        self.assertEqual(view["errors"], {})

    def test_demo_contains_two_inert_packages_and_backup(self):
        self.demo()
        view = self.manager.snapshot()
        self.assertEqual(view["plan"]["load_order"], ["example.core", "example.hello"])
        self.assertEqual(len(view["backups"]), 1)
        self.assertFalse(view["runtime_allowed"])
        self.assertFalse(view["plan"]["runtime_allowed"])
        self.assertEqual(self.rows()["example.core"]["status"], "Dependency")
        self.assertEqual(self.rows()["example.hello"]["config"], {"greeting": "SBSE"})

    def test_install_package_without_execution(self):
        result = self.manager.install(self.archive("new.mod"))
        self.assertEqual(result["status"], "installed")
        self.assertEqual(self.rows()["new.mod"]["status"], "Disabled")
        self.manager.request("new.mod", True, "default")
        self.assertEqual(self.rows()["new.mod"]["order"], 1)

    def test_invalid_archive_does_not_install(self):
        p = self.root / "bad.zip"
        p.write_bytes(b"not a zip")
        with self.assertRaises((PackageError, zipfile.BadZipFile)):
            self.manager.install(p)
        self.assertEqual(self.rows(), {})

    def test_unrequest_dependent_disables_auto_dependency(self):
        self.demo()
        self.manager.request("example.hello", False, "default")
        self.assertEqual(self.manager.snapshot()["plan"]["load_order"], [])
        self.assertTrue(all(r["status"] == "Disabled" for r in self.rows().values()))

    def test_explicit_dependency_request_survives_other_unrequest(self):
        self.demo()
        self.manager.request("example.core", True, "default")
        self.manager.request("example.hello", False, "default")
        self.assertEqual(self.manager.snapshot()["plan"]["load_order"], ["example.core"])
        self.assertEqual(self.rows()["example.core"]["status"], "Requested")

    def test_missing_request_rejected(self):
        with self.assertRaises(ValueError):
            self.manager.request("missing.mod", True, "default")
        self.assertFalse(self.manager.root.exists())

    def test_uninstall_preserves_missing_requests(self):
        self.demo()
        self.manager.uninstall("example.hello")
        self.assertEqual(self.rows()["example.hello"]["status"], "Missing")
        self.assertEqual(self.manager.snapshot()["plan"]["status"], "plan_blocked")
        self.manager.request("example.hello", False, "default")
        self.assertNotIn("example.hello", self.rows())
        self.assertEqual(self.manager.snapshot()["plan"]["status"], "plan_valid")

    def test_required_package_cannot_be_uninstalled(self):
        self.demo()
        with self.assertRaises(PackageError):
            self.manager.uninstall("example.core")
        self.assertIn("example.core", self.rows())

    def test_local_update_and_restore(self):
        self.demo()
        self.manager.install(self.workspace / "archives/example.hello-1.1.0.zip", update=True)
        self.assertEqual(self.rows()["example.hello"]["version"], "1.1.0")
        history = self.manager.snapshot()["history"]
        self.assertEqual(history[0]["version"], "1.0.0")
        self.manager.restore(history[0]["snapshot"])
        self.assertEqual(self.rows()["example.hello"]["version"], "1.0.0")
        self.assertEqual({h["version"] for h in self.manager.snapshot()["history"]}, {"1.0.0", "1.1.0"})

    def test_restore_uninstalled_package_keeps_profile_config(self):
        self.demo()
        self.manager.uninstall("example.hello")
        self.manager.restore(self.manager.snapshot()["history"][0]["snapshot"])
        row = self.rows()["example.hello"]
        self.assertEqual(row["status"], "Requested")
        self.assertEqual(row["config"]["greeting"], "SBSE")

    def test_profile_copy_and_isolation(self):
        self.demo()
        self.manager.create_profile("copied", copy_from="default")
        self.manager.select_profile("copied")
        self.manager.request("example.hello", False, "copied")
        self.manager.set_config("example.hello", "greeting", '"Different"', "copied")
        self.assertEqual(self.rows()["example.hello"]["config"]["greeting"], "Different")
        self.manager.select_profile("default")
        self.assertEqual(self.rows()["example.hello"]["config"]["greeting"], "SBSE")
        self.assertEqual(self.rows()["example.hello"]["status"], "Requested")
        self.manager.delete_profile("copied")
        self.assertEqual(self.manager.snapshot()["profiles"], ["default"])

    def test_atomic_request_updates_use_named_profile(self):
        self.demo()
        self.manager.create_profile("other")
        self.manager.select_profile("other")
        self.manager.request("example.core", True, "default")
        self.assertEqual(self.manager.snapshot()["plan"]["load_order"], [])
        self.manager.select_profile("default")
        self.assertTrue(self.rows()["example.core"]["requested"])
        self.assertTrue(self.rows()["example.hello"]["requested"])

    def test_config_json_validation_and_unset(self):
        self.demo()
        self.manager.set_config("example.hello", "level", '{"n": 2}', "default")
        with self.assertRaises(ProfileError):
            self.manager.set_config("example.hello", "level", '{"n": 1, "n": 3}', "default")
        self.assertEqual(self.rows()["example.hello"]["config"]["level"], {"n": 2})
        self.manager.unset_config("example.hello", "level", "default")
        self.assertNotIn("level", self.rows()["example.hello"]["config"])

    def test_settings_batch_is_atomic_and_preserves_undeclared_keys(self):
        schema={
            "count":{"type":"slider","label":"Count","default":10,"min":0,"max":20,"step":5},
            "enabled":{"type":"toggle","label":"Enabled","default":True},
            "mode":{"type":"choice","label":"Mode","default":"A","options":["A","B"]}}
        self.manager.install(self.archive("form.mod",settings=schema))
        self.manager.set_config("form.mod","legacy",'"preserve"',"default")
        self.manager.create_profile("other",copy_from="default")
        self.manager.select_profile("other")
        def save(expected, overrides, version="1.0.0", spec=schema):
            return self.manager.save_settings("form.mod","default",version=version,
                schema=spec,expected=expected,overrides=overrides)
        save({},{"count":15,"enabled":False,"mode":"B"})
        config=lambda: self.manager.profiles.snapshot()["profiles"]["default"]["config"]["form.mod"]
        self.assertEqual(config(),{"legacy":"preserve","count":15,"enabled":False,"mode":"B"})
        expected={"count":15,"enabled":False,"mode":"B"}
        with self.assertRaises(ValueError):
            save(expected,{"count":11,"enabled":True})
        self.assertEqual(config(),dict(expected,legacy="preserve"))
        with self.assertRaisesRegex(ValueError,"changed"):
            save({},{"count":20})
        with self.assertRaisesRegex(ValueError,"schema changed"):
            save(expected,{},version="0.9.0")
        self.manager.set_config("form.mod","legacy",'"peer update"',"default")
        save(expected,{})
        self.assertEqual(config(),{"legacy":"peer update"})
        self.assertEqual(self.manager.profiles.snapshot()["profiles"]["other"]["config"]["form.mod"],{"legacy":"preserve"})

    def test_settings_batch_repairs_invalid_override_and_distinguishes_bool_int(self):
        schema={"enabled":{"type":"toggle","label":"Enabled","default":True}}
        self.manager.install(self.archive("form.mod",settings=schema))
        self.manager.profiles.set_config("form.mod","enabled",1,"default")
        row=self.rows()["form.mod"]
        self.assertEqual(row["settings"][0]["state"],"invalid")
        with self.assertRaisesRegex(ValueError,"changed"):
            self.manager.save_settings("form.mod","default",version="1.0.0",schema=schema,
                expected={"enabled":True},overrides={})
        self.manager.save_settings("form.mod","default",version="1.0.0",schema=schema,
                expected={"enabled":1},overrides={})
        self.assertEqual(self.rows()["form.mod"]["settings"][0]["state"],"default")

    def test_conflict_blocks_order(self):
        self.manager.install(self.archive("first.mod", conflicts={"second.mod": ">=1.0.0"}))
        self.manager.install(self.archive("second.mod"))
        self.manager.request("first.mod", True, "default")
        self.manager.request("second.mod", True, "default")
        plan = self.manager.snapshot()["plan"]
        self.assertEqual(plan["status"], "plan_blocked")
        self.assertEqual(plan["load_order"], [])
        self.assertIn("conflicts", " ".join(plan["errors"]))

    def test_build_constraint_uses_explicit_scan(self):
        self.manager.install(self.archive("build.mod", game_builds=["123"]))
        self.manager.request("build.mod", True, "default")
        self.assertEqual(self.manager.snapshot()["plan"]["status"], "plan_blocked")
        with patch("src.manager.controller.check.inspect", return_value={
            "status": "unknown_build", "build_id": "123", "runtime_allowed": True
        }):
            self.assertFalse(self.manager.scan(Path("fake.acf"))["runtime_allowed"])
        view = self.manager.snapshot()
        self.assertEqual(view["plan"]["status"], "plan_valid")
        self.assertFalse(view["runtime_allowed"])

    def test_scan_failure_is_explicit(self):
        with patch("src.manager.controller.check.discover_manifests", return_value=[]):
            self.assertEqual(self.manager.scan()["status"], "inspection_error")
        self.assertFalse(self.manager.snapshot()["compatibility"]["runtime_allowed"])

    def test_pending_transaction_preserves_recovery_view(self):
        self.demo()
        self.manager.packages.journal.write_text("invalid JSON", encoding="utf-8")
        view = self.manager.snapshot()
        self.assertIn("packages", view["errors"])
        self.assertIn("transaction", view["errors"])
        self.assertEqual(view["plan"]["status"], "plan_blocked")
        self.assertEqual(len(view["backups"]), 1)
        self.assertTrue(self.manager.packages.journal.exists())

    def test_existing_lock_visible_no_automatic_removal(self):
        self.demo()
        self.manager.packages.lock.write_text("123", encoding="ascii")
        view = self.manager.snapshot()
        self.assertTrue(view["transaction"]["lock_present"])
        with self.assertRaises(PackageError):
            self.manager.uninstall("example.hello")
        self.assertTrue(self.manager.packages.lock.exists())

    def test_backup_verify_and_export(self):
        self.demo()
        sid = self.manager.snapshot()["backups"][0]["snapshot"]
        self.assertEqual(self.manager.verify_backup(sid)["status"], "verified")
        destination = self.workspace / "export"
        self.manager.export_backup(sid, destination)
        self.assertEqual((destination / "save_fallback.dat").read_bytes(),
                         (self.workspace / "synthetic-saves/save_fallback.dat").read_bytes())
        with self.assertRaises(BackupError):
            self.manager.export_backup(sid, destination)

    def test_backup_requires_explicit_closed_confirmation(self):
        self.demo()
        with self.assertRaises(BackupError):
            self.manager.backup(self.workspace / "synthetic-saves")
        self.assertEqual(len(self.manager.snapshot()["backups"]), 1)

    def test_refuse_game_directory_for_state(self):
        game = self.root / "game"
        game.mkdir()
        (game / "Slotbound.exe").write_bytes(b"fixture")
        with self.assertRaises(BackupError):
            Manager(game / "new-state")
        self.assertFalse((game / "new-state").exists())

    def test_separate_demo_workspaces(self):
        a, _ = create_demo(self.root)
        b, _ = create_demo(self.root)
        self.assertNotEqual(a.root, b.root)
        a.uninstall("example.hello")
        self.assertEqual(len(b.snapshot()["mods"]), 2)


if __name__ == "__main__":
    unittest.main()
