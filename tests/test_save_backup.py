"""Save snapshot tests use only invented fixture bytes in temporary folders."""
import json
from pathlib import Path
import tempfile
import unittest

from src.core.save_backup import BackupError, SaveBackups


class SaveBackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.state = self.base / "SBSE"
        self.source = self.base / "fixture-saves"
        self.source.mkdir()
        (self.source / "save_fallback.dat").write_bytes(b"synthetic save")
        (self.source / "save_fallback.bak").write_bytes(b"synthetic fallback")
        self.store = SaveBackups(self.state)

    def create(self):
        return self.store.create(self.source, confirm_closed=True)["snapshot"]

    def test_empty_list_read_only(self):
        self.assertEqual(self.store.list(), [])
        self.assertFalse(self.state.exists())

    def test_create_and_verify(self):
        sid = self.create()
        result = self.store.verify(sid)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(set(result["files"]), {"save_fallback.dat", "save_fallback.bak"})
        self.assertFalse(result["runtime_allowed"])
        self.assertEqual(self.store.list()[0]["snapshot"], sid)
        self.assertEqual((self.source / "save_fallback.dat").read_bytes(), b"synthetic save")

    def test_non_save_file_not_copied(self):
        (self.source / "private.txt").write_text("fixture")
        sid = self.create()
        self.assertNotIn("private.txt", self.store.verify(sid)["files"])

    def test_explicit_closed_confirmation(self):
        with self.assertRaisesRegex(BackupError, "confirm-closed"):
            self.store.create(self.source)
        self.assertFalse(self.state.exists())

    def test_missing_recognized_file(self):
        for path in self.source.iterdir():
            path.unlink()
        with self.assertRaisesRegex(BackupError, "No recognized"):
            self.create()

    def test_checksum_change_detected(self):
        sid = self.create()
        (self.store.root / sid / "files/save_fallback.dat").write_bytes(b"modified")
        with self.assertRaisesRegex(BackupError, "checksum mismatch"):
            self.store.verify(sid)
        output = self.base / "export"
        with self.assertRaises(BackupError):
            self.store.export(sid, output)
        self.assertFalse(output.exists())

    def test_export_fresh_directory(self):
        sid = self.create()
        output = self.base / "export"
        result = self.store.export(sid, output)
        self.assertEqual(result["status"], "exported")
        self.assertEqual((output / "save_fallback.dat").read_bytes(), b"synthetic save")
        self.assertEqual((output / "save_fallback.bak").read_bytes(), b"synthetic fallback")
        self.assertEqual(self.store.verify(sid)["status"], "verified")

    def test_existing_output_not_overwritten(self):
        sid = self.create()
        output = self.base / "export"
        output.mkdir()
        (output / "save_fallback.dat").write_bytes(b"current")
        with self.assertRaisesRegex(BackupError, "unused"):
            self.store.export(sid, output)
        self.assertEqual((output / "save_fallback.dat").read_bytes(), b"current")

    def test_live_save_name_rejected(self):
        sid = self.create()
        with self.assertRaisesRegex(BackupError, "live save"):
            self.store.export(sid, self.base / "slotbound_full")

    def test_invalid_snapshot_id(self):
        with self.assertRaisesRegex(BackupError, "Invalid snapshot"):
            self.store.verify("../outside")

    def test_payload_extra_file_rejected(self):
        sid = self.create()
        (self.store.root / sid / "files/extra.txt").write_text("fixture")
        with self.assertRaisesRegex(BackupError, "do not match"):
            self.store.verify(sid)

    def test_metadata_traversal_rejected(self):
        sid = self.create()
        metadata = self.store.root / sid / "snapshot.json"
        record = json.loads(metadata.read_text())
        record["files"]["../escape"] = record["files"].pop("save_fallback.dat")
        metadata.write_text(json.dumps(record))
        with self.assertRaisesRegex(BackupError, "unexpected save names"):
            self.store.verify(sid)

    def test_backup_source_cannot_contain_backup_store(self):
        with self.assertRaisesRegex(BackupError, "separate"):
            SaveBackups(self.source / "nested").create(self.source, confirm_closed=True)

    def test_game_installation_refused(self):
        game = self.base / "game"
        game.mkdir()
        (game / "Slotbound.exe").write_text("fixture")
        with self.assertRaisesRegex(BackupError, "game installation"):
            SaveBackups(game / "SBSE")


if __name__ == "__main__":
    unittest.main()
