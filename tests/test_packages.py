"""ZIP security and transactional package tests using synthetic files only."""
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

from src.core.packages import PackageError, PackageStore
from src.core.plugin_manifest import ManifestError, read_manifest
from src.core.profiles import ProfileStore


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "SBSE"
        self.store = PackageStore(self.root)
        self.counter = 0

    def archive(self, mid="example.core", version="1.0.0", requires=None, *,
                extras=(), manifest_overrides=None, main=True):
        self.counter += 1
        path = self.base / f"fixture-{self.counter}.zip"
        manifest = {"schema_version": 1, "id": mid, "name": mid, "version": version,
                    "entrypoint": "main.lua", "requires_sbse": "*", "requires": requires or {}}
        manifest.update(manifest_overrides or {})
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(f"{mid}/mod.json", json.dumps(manifest))
            if main:
                archive.writestr(f"{mid}/main.lua", "return {}")
            for entry, data in extras:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr(entry, data)
        return path

    def test_inventory_empty_read_only(self):
        self.assertEqual(self.store.inventory(), {})
        self.assertFalse(self.root.exists())

    def test_install_success(self):
        result = self.store.install(self.archive())
        self.assertEqual(result["status"], "installed")
        self.assertFalse(result["runtime_allowed"])
        self.assertEqual(self.store.inventory()["example.core"].version_text, "1.0.0")
        self.assertFalse(self.store.lock.exists())
        self.assertFalse(self.store.journal.exists())

    def test_duplicate_install_rejected(self):
        self.store.install(self.archive())
        with self.assertRaisesRegex(PackageError, "already installed"):
            self.store.install(self.archive(version="2.0.0"))
        self.assertEqual(self.store.inventory()["example.core"].version_text, "1.0.0")

    def test_update_retains_old(self):
        self.store.install(self.archive())
        result = self.store.install(self.archive(version="1.1.0"), update=True)
        self.assertEqual(result["status"], "updated")
        self.assertEqual(self.store.inventory()["example.core"].version_text, "1.1.0")
        self.assertEqual(read_manifest(Path(result["retained"])).version_text, "1.0.0")

    def test_update_requires_higher_version(self):
        self.store.install(self.archive(version="2.0.0"))
        for version in ("1.0.0", "2.0.0"):
            with self.subTest(version=version), self.assertRaisesRegex(PackageError, "higher"):
                self.store.install(self.archive(version=version), update=True)

    def test_update_uninstalled(self):
        with self.assertRaisesRegex(PackageError, "uninstalled"):
            self.store.install(self.archive(), update=True)

    def test_update_incoming_dependency_conflict(self):
        self.store.install(self.archive())
        self.store.install(self.archive("example.hello", requires={"example.core": "<2.0.0"}))
        with self.assertRaisesRegex(PackageError, "would break"):
            self.store.install(self.archive(version="2.0.0"), update=True)
        self.assertEqual(self.store.inventory()["example.core"].version_text, "1.0.0")

    def test_uninstall_retains_package(self):
        self.store.install(self.archive())
        result = self.store.uninstall("example.core")
        self.assertEqual(result["status"], "uninstalled")
        self.assertEqual(self.store.inventory(), {})
        self.assertTrue((Path(result["retained"]) / "main.lua").is_file())

    def test_uninstall_dependency_guard(self):
        self.store.install(self.archive())
        self.store.install(self.archive("example.hello", requires={"example.core": "*"}))
        with self.assertRaisesRegex(PackageError, "required"):
            self.store.uninstall("example.core")
        self.store.uninstall("example.hello")
        self.store.uninstall("example.core")
        self.assertEqual(self.store.inventory(), {})

    def test_profiles_unchanged_after_uninstall(self):
        profiles = ProfileStore(self.root)
        profiles.set_requested(["example.core"])
        before = profiles.path.read_bytes()
        self.store.install(self.archive())
        self.store.uninstall("example.core")
        self.assertEqual(profiles.path.read_bytes(), before)
        self.assertEqual(profiles.plan(self.store.mods)["status"], "plan_blocked")

    def test_path_traversal_rejected(self):
        names = ("example.core/../../escape.lua", "/escape.lua", "C:/escape.lua",
                 "example.core/dir/../bad.lua", "example.core/con.txt",
                 "example.core/file.txt:stream", "example.core/dir. /x.lua")
        for index, name in enumerate(names):
            with self.subTest(name=name):
                # An unexpectedly accepted package must not contaminate later cases.
                store = PackageStore(self.base / f"case-{index}")
                with self.assertRaises((PackageError, ManifestError)):
                    store.install(self.archive(extras=[(name, "bad")]))
                self.assertEqual(store.inventory(), {})
        self.assertFalse((self.base / "escape.lua").exists())

    def test_raw_backslash_zip_name_rejected(self):
        # zipfile normalizes os.sep when writing names. Construct a well-formed
        # archive first, then replace just the two equal-length filename fields
        # (local and central headers), preserving offsets and payload CRCs.
        portable = b"example.core/evil.lua"
        raw_name = portable.replace(b"/", bytes([92]))
        archive = self.archive(extras=[(portable.decode("ascii"), "fixture")])
        data = archive.read_bytes()
        self.assertEqual(len(portable), len(raw_name))
        self.assertEqual(data.count(portable), 2)
        archive.write_bytes(data.replace(portable, raw_name))
        with zipfile.ZipFile(archive) as reader:
            self.assertIn(raw_name.decode("ascii"), [info.orig_filename for info in reader.infolist()])
        with self.assertRaisesRegex(PackageError, "Unsafe ZIP path"):
            self.store.install(archive)
        self.assertEqual(self.store.inventory(), {})
        self.assertFalse(self.store.journal.exists())
        self.assertFalse(self.store.lock.exists())

    def test_case_collision_rejected(self):
        with self.assertRaisesRegex(PackageError, "Case collision"):
            self.store.install(self.archive(extras=[("example.core/Assets/a.png", "a"),
                                                    ("example.core/assets/b.png", "b")]))

    def test_duplicate_zip_entry_rejected(self):
        with self.assertRaisesRegex(PackageError, "Duplicate"):
            self.store.install(self.archive(extras=[("example.core/main.lua", "duplicate")]))

    def test_file_directory_collision_rejected(self):
        with self.assertRaisesRegex(PackageError, "conflict"):
            self.store.install(self.archive(extras=[("example.core/a.txt", "a"),
                                                    ("example.core/a.txt/b.txt", "b")]))

    def test_multiple_roots_rejected(self):
        with self.assertRaisesRegex(PackageError, "multiple package roots"):
            self.store.install(self.archive(extras=[("other.mod/main.lua", "bad")]))

    def test_executable_rejected(self):
        with self.assertRaisesRegex(PackageError, "Unsupported package file type"):
            self.store.install(self.archive(extras=[("example.core/installer.exe", "fake")]))

    def test_zip_symlink_rejected(self):
        info = zipfile.ZipInfo("example.core/link.lua")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaisesRegex(PackageError, "Symlink"):
            self.store.install(self.archive(extras=[(info, "main.lua")]))

    def test_invalid_manifest_rejected(self):
        with self.assertRaisesRegex(ManifestError, "Directory name"):
            self.store.install(self.archive(manifest_overrides={"id": "wrong.mod"}))

    def test_missing_entrypoint_rejected(self):
        with self.assertRaisesRegex(ManifestError, "Missing"):
            self.store.install(self.archive(main=False))

    def test_entry_size_limit_rejected(self):
        archive = self.archive()
        with patch("src.core.packages.MAX_ENTRY_BYTES", 8):
            with self.assertRaisesRegex(PackageError, "size limit"):
                self.store.install(archive)

    def test_entry_count_preflight(self):
        archive = self.archive()
        with patch("src.core.packages.MAX_ENTRIES", 1):
            with self.assertRaisesRegex(PackageError, "central directory"):
                self.store.install(archive)

    def test_total_size_limit(self):
        archive = self.archive()
        with patch("src.core.packages.MAX_UNPACKED_BYTES", 8):
            with self.assertRaisesRegex(PackageError, "total unpacked"):
                self.store.install(archive)

    def test_appended_archive_bytes_rejected(self):
        archive = self.archive()
        with archive.open("ab") as stream:
            stream.write(b"unexpected")
        with self.assertRaisesRegex(PackageError, "central directory"):
            self.store.install(archive)

    def test_bad_zip_rejected(self):
        path = self.base / "bad.zip"
        path.write_bytes(b"not ZIP")
        with self.assertRaisesRegex(PackageError, "directory record"):
            self.store.install(path)

    def test_failed_update_restores_previous_version(self):
        self.store.install(self.archive())
        updated = self.archive(version="2.0.0")
        original = os.rename
        calls = 0

        def fail_second(source, target):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("fixture update failure")
            return original(source, target)

        with patch("src.core.packages.os.rename", side_effect=fail_second):
            with self.assertRaisesRegex(OSError, "fixture update failure"):
                self.store.install(updated, update=True)
        self.assertEqual(self.store.inventory()["example.core"].version_text, "1.0.0")
        self.assertFalse(self.store.journal.exists())

    def test_failed_recovery_preserves_journal_and_backup(self):
        self.store.install(self.archive())
        updated = self.archive(version="2.0.0")
        original = os.rename
        calls = 0

        def fail_after_first(source, target):
            nonlocal calls
            calls += 1
            if calls > 1:
                raise OSError("fixture rename failure")
            return original(source, target)

        with patch("src.core.packages.os.rename", side_effect=fail_after_first):
            with self.assertRaisesRegex(PackageError, "old package retained"):
                self.store.install(updated, update=True)
        journal = json.loads(self.store.journal.read_text())
        self.assertEqual(read_manifest(self.root / journal["retained"]).version_text, "1.0.0")
        self.assertTrue((self.root / journal["staged"]).is_dir())
        self.assertFalse(self.store.lock.exists())
        with self.assertRaisesRegex(PackageError, "Unfinished"):
            self.store.inventory()
        with self.assertRaisesRegex(PackageError, "Unfinished"):
            self.store.install(self.archive("other.mod"))

    def test_preexisting_writer_lock(self):
        self.root.mkdir()
        self.store.lock.write_text("existing")
        with self.assertRaisesRegex(PackageError, "locked"):
            self.store.install(self.archive())
        self.assertEqual(self.store.lock.read_text(), "existing")

    def test_game_directory_guard(self):
        game = self.base / "game"
        game.mkdir()
        (game / "Slotbound.exe").write_text("synthetic fixture")
        with self.assertRaisesRegex(PackageError, "game installation"):
            PackageStore(game / "SBSE").install(self.archive())
        self.assertFalse((game / "SBSE").exists())


if __name__ == "__main__":
    unittest.main()
