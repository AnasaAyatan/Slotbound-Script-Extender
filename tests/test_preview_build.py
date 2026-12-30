"""Reproducibility and source-only package verification tests."""
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
import zipfile

from tools import build_preview as b


class PreviewBuildTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_canonical_archive_verifies_and_denies_runtime(self):
        version, data = b.payload()
        report = b.verify_bytes(data)
        self.assertEqual(report["version"], version)
        self.assertFalse(report["runtime_allowed"])
        self.assertEqual(report["files"], len(b.FILES))
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            expected = {f"SBSE-{version}/{name}" for name in (*b.FILES, b.MANIFEST)}
            self.assertEqual(set(z.namelist()), expected)
            self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED for i in z.infolist()))

    def test_rebuild_and_sidecar_compare(self):
        first, second = self.root / "one", self.root / "two"
        a, _ = b.build(first)
        c, _ = b.build(second)
        self.assertEqual(a.read_bytes(), c.read_bytes())
        self.assertEqual(b.compare_dirs(first, second)["status"], "reproducible_preview")

    def test_source_line_endings_and_mtime_do_not_change_archive(self):
        copy = self.root / "source"
        for name in b.FILES:
            dest = copy / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"\xef\xbb\xbf" + b.read_text(b.ROOT, name).replace(b"\n", b"\r\n"))
        self.assertEqual(b.payload(copy), b.payload())

    def test_no_proprietary_or_untracked_data_packaged(self):
        copy = self.root / "source"
        for name in b.FILES:
            dest = copy / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(b.ROOT / name, dest)
        (copy / "secrets.env").write_text("FAKE_TOKEN=synthetic")
        (copy / "local-save.dat").write_bytes(b"synthetic")
        self.assertEqual(b.payload(copy), b.payload())

    def test_missing_source_rejected(self):
        with self.assertRaises(b.BuildError):
            b.payload(self.root)

    def test_refuse_game_output_path(self):
        game = self.root / "game"
        game.mkdir()
        (game / "Slotbound.dat").write_bytes(b"synthetic fixture")
        with self.assertRaises(b.BuildError):
            b.build(game / "out")
        self.assertFalse((game / "out").exists())

    def test_existing_artifact_preserved(self):
        archive, checksum = b.build(self.root)
        original = archive.read_bytes(), checksum.read_bytes()
        with self.assertRaises(b.BuildError):
            b.build(self.root)
        self.assertEqual((archive.read_bytes(), checksum.read_bytes()), original)

    def test_tampered_sidecar_rejected(self):
        _, checksum = b.build(self.root)
        checksum.write_text("wrong", encoding="ascii")
        with self.assertRaises(b.BuildError):
            b.verify_directory(self.root)

    def test_checksum_manifest_detects_changed_member(self):
        version, data = b.payload()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            items = {name.split("/", 1)[1]: z.read(name) for name in z.namelist()}
        items["README.md"] += b"changed\n"
        with self.assertRaises(b.BuildError):
            b.verify_bytes(b.canonical_archive(version, items))

    def test_runtime_authorization_cannot_be_packaged(self):
        version, data = b.payload()
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            items = {name.split("/", 1)[1]: z.read(name) for name in z.namelist()}
        manifest = json.loads(items[b.MANIFEST])
        manifest["runtime_allowed"] = True
        items[b.MANIFEST] = b.manifest_bytes(manifest)
        with self.assertRaises(b.BuildError):
            b.verify_bytes(b.canonical_archive(version, items))

    def test_unreviewed_and_appended_archive_bytes_rejected(self):
        version, data = b.payload()
        with self.assertRaises(b.BuildError):
            b.verify_bytes(data + b"unreviewed")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            items = {name.split("/", 1)[1]: z.read(name) for name in z.namelist()}
        items["Slotbound.dat"] = b"fake"
        with self.assertRaises(b.BuildError):
            b.verify_bytes(b.canonical_archive(version, items))

    def test_source_link_rejected_when_supported(self):
        source = self.root / "source"
        source.mkdir()
        original = self.root / "outside.txt"
        original.write_text("fixture")
        try:
            (source / "README.md").symlink_to(original)
        except OSError:
            self.skipTest("Creating symlinks is not permitted in this environment")
        with self.assertRaises(b.BuildError):
            b.read_text(source, "README.md")
