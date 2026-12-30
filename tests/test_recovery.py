"""Synthetic transaction recovery and retained package rollback tests."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
import zipfile

from src.core.packages import PackageError
from src.core.plugin_manifest import read_manifest
from src.core.recovery import RecoveryStore


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.store = RecoveryStore(self.base / "SBSE")
        self.counter = 0

    def archive(self, mid="example.core", version="1.0.0", requires=None):
        self.counter += 1
        path = self.base / f"package-{self.counter}.zip"
        data = {"schema_version": 1, "id": mid, "name": mid, "version": version,
                "entrypoint": "main.lua", "requires_sbse": "*", "requires": requires or {}}
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(f"{mid}/mod.json", json.dumps(data))
            z.writestr(f"{mid}/main.lua", "return {}")
        return path

    def stage(self, new_version="2.0.0"):
        target = self.store.mods / "example.core"
        stage = Path(tempfile.mkdtemp(prefix=".package-stage-", dir=self.store.root))
        payload = stage / "example.core"
        shutil.copytree(target, payload)
        data = json.loads((payload / "mod.json").read_text())
        data["version"] = new_version
        (payload / "mod.json").write_text(json.dumps(data))
        return payload

    def pending_update(self):
        self.store.install(self.archive())
        target = self.store.mods / "example.core"
        payload = self.stage()
        backup = self.store._new_backup(read_manifest(target))
        self.store._begin("update", target, payload, backup)
        os.rename(target, backup)
        return target, payload, backup

    def test_no_pending_read_only(self):
        self.assertEqual(self.store.inspect()["status"], "no_pending_transaction")
        self.assertEqual(self.store.recover()["status"], "no_pending_transaction")
        self.assertFalse(self.store.root.exists())

    def test_restore_uninstalled_preserves_history(self):
        self.store.install(self.archive())
        removed = self.store.uninstall("example.core")
        snapshot = Path(removed["retained"]).parent.name
        self.assertEqual(self.store.history_list()[0]["snapshot"], snapshot)
        result = self.store.restore(snapshot)
        self.assertEqual(result["version"], "1.0.0")
        self.assertFalse(result["runtime_allowed"])
        self.assertTrue(Path(removed["retained"]).is_dir())
        self.assertIn("example.core", self.store.inventory())

    def test_rollback_retains_both_versions(self):
        self.store.install(self.archive())
        updated = self.store.install(self.archive(version="2.0.0"), update=True)
        snapshot = Path(updated["retained"]).parent.name
        result = self.store.restore(snapshot)
        self.assertEqual(self.store.inventory()["example.core"].version_text, "1.0.0")
        self.assertEqual(sorted(h["version"] for h in self.store.history_list()), ["1.0.0", "2.0.0"])
        self.assertIsNotNone(result["replaced_snapshot"])

    def test_rollback_dependency_guard(self):
        self.store.install(self.archive())
        updated = self.store.install(self.archive(version="2.0.0"), update=True)
        self.store.install(self.archive("example.hello", requires={"example.core": ">=2.0.0"}))
        with self.assertRaisesRegex(PackageError, "would break"):
            self.store.restore(Path(updated["retained"]).parent.name)

    def test_same_version_refused(self):
        self.store.install(self.archive())
        removed = self.store.uninstall("example.core")
        self.store.restore(Path(removed["retained"]).parent.name)
        with self.assertRaisesRegex(PackageError, "Same-version"):
            self.store.restore(Path(removed["retained"]).parent.name)

    def test_invalid_snapshot_id(self):
        with self.assertRaises((PackageError, ValueError)):
            self.store.restore("../outside")

    def test_modified_retained_manifest_refused(self):
        self.store.install(self.archive())
        removed = self.store.uninstall("example.core")
        package = Path(removed["retained"])
        data = json.loads((package / "mod.json").read_text())
        data["version"] = "2.0.0"
        (package / "mod.json").write_text(json.dumps(data))
        with self.assertRaisesRegex(PackageError, "version"):
            self.store.restore(package.parent.name)

    def test_unapproved_retained_file_refused(self):
        self.store.install(self.archive())
        removed = self.store.uninstall("example.core")
        package = Path(removed["retained"])
        (package / "fake.exe").write_text("fixture")
        with self.assertRaisesRegex(PackageError, "Unsupported"):
            self.store.restore(package.parent.name)
        self.assertEqual(self.store.inventory(), {})

    def test_interrupted_update_restores_old(self):
        target, payload, backup = self.pending_update()
        self.assertEqual(self.store.inspect()["recommendation"], "restore_previous")
        result = self.store.recover()
        self.assertEqual(result["resolution"], "restore_previous")
        self.assertEqual(read_manifest(target).version_text, "1.0.0")
        self.assertTrue(payload.exists())
        self.assertFalse(backup.exists())
        self.assertFalse(self.store.journal.exists())

    def test_completed_update_finalizes(self):
        target, payload, backup = self.pending_update()
        os.rename(payload, target)
        self.assertEqual(self.store.inspect()["recommendation"], "finalize_completed")
        self.store.recover()
        self.assertEqual(read_manifest(target).version_text, "2.0.0")
        self.assertTrue(backup.is_dir())

    def test_aborted_install_retains_staging(self):
        self.store.install(self.archive())
        target = self.store.mods / "example.core"
        payload = self.stage("1.0.0")
        self.store.uninstall("example.core")
        self.store._begin("install", target, payload, None)
        self.assertEqual(self.store.recover()["resolution"], "clear_aborted")
        self.assertTrue(payload.is_dir())
        self.assertFalse(target.exists())

    def test_completed_uninstall_finalizes(self):
        self.store.install(self.archive())
        target = self.store.mods / "example.core"
        backup = self.store._new_backup(read_manifest(target))
        self.store._begin("uninstall", target, None, backup)
        os.rename(target, backup)
        self.assertEqual(self.store.recover()["resolution"], "finalize_completed")
        self.assertTrue(backup.is_dir())
        self.assertFalse(target.exists())

    def test_ambiguous_state_preserved(self):
        self.store.install(self.archive())
        target = self.store.mods / "example.core"
        payload = self.stage()
        self.store._begin("install", target, payload, None)
        with self.assertRaisesRegex(PackageError, "Ambiguous"):
            self.store.recover()
        self.assertTrue(self.store.journal.exists())
        self.assertTrue(target.is_dir())
        self.assertTrue(payload.is_dir())

    def test_transaction_traversal_rejected(self):
        target, payload, backup = self.pending_update()
        record = json.loads(self.store.journal.read_text())
        record["target"] = "../example.core"
        self.store.journal.write_text(json.dumps(record))
        with self.assertRaisesRegex(PackageError, "Invalid transaction path"):
            self.store.recover()
        self.assertTrue(backup.is_dir())
        self.assertFalse(target.exists())

    def test_windows_journal_separators(self):
        target, payload, backup = self.pending_update()
        record = json.loads(self.store.journal.read_text())
        for key in ("target", "staged", "retained"):
            record[key] = record[key].replace("/", chr(92))
        self.store.journal.write_text(json.dumps(record))
        self.assertEqual(self.store.recover()["resolution"], "restore_previous")
        self.assertTrue(target.is_dir())

    def test_existing_lock_blocks_apply(self):
        self.pending_update()
        self.store.lock.write_text("existing")
        self.assertTrue(self.store.inspect()["lock_present"])
        with self.assertRaisesRegex(PackageError, "locked"):
            self.store.recover()
        self.assertEqual(self.store.lock.read_text(), "existing")
        self.assertTrue(self.store.journal.exists())


if __name__ == "__main__":
    unittest.main()
