"""Native preview protocol and real service integration using synthetic data."""
import hashlib
from pathlib import Path
import tempfile
import unittest
import zipfile

from src.manager.native_preview import (ARCHIVE_FILES, BridgeError, MAX_REQUEST,
    PreviewBridge, build_archive, decode_request, encode_record, independent_love)


class NativePreviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bridge = PreviewBridge(self.root)

    def action(self, command, *args, seq=None):
        b = self.bridge
        b.request_path.write_bytes(encode_record("SBSE_ACTION", seq or b.ack+1, command, *args).encode("ascii"))
        self.assertTrue(b.poll())
        self.assertFalse(b.request_path.exists())
        return b.message

    def test_initial_snapshot_is_data_only(self):
        state = self.bridge.state_path.read_bytes()
        self.assertTrue(state.startswith(b"SBSE_MENU\t1\t0\tdefault\tplan_valid\tnot_checked\t\tfalse\t"))
        self.assertTrue(state.endswith(b"END\n"))
        self.assertIn(b"MOD\texample.core\tExample%20Core", state)
        self.assertFalse(self.bridge.manager.snapshot()["runtime_allowed"])

    def test_request_protocol_and_dependency(self):
        self.action("unrequest", "example.hello")
        self.assertEqual(self.bridge.manager.snapshot()["plan"]["load_order"], [])
        self.action("request", "example.hello")
        self.assertEqual(self.bridge.manager.snapshot()["plan"]["load_order"], ["example.core", "example.hello"])
        self.assertEqual(self.bridge.ack, 2)

    def test_real_update_restore(self):
        self.action("update_sample", "example.hello")
        view = self.bridge.manager.snapshot()
        snapshot = view["history"][0]["snapshot"]
        self.assertEqual(view["history"][0]["version"], "1.0.0")
        self.action("restore", snapshot)
        versions = {row["id"]: row["version"] for row in self.bridge.manager.snapshot()["mods"]}
        self.assertEqual(versions["example.hello"], "1.0.0")

    def test_dependency_guard_and_reinstall(self):
        self.assertIn("refused", self.action("uninstall", "example.core"))
        self.action("uninstall", "example.hello")
        self.assertEqual(self.bridge.manager.snapshot()["plan"]["status"], "plan_blocked")
        self.action("install_sample", "example.hello")
        self.assertEqual(self.bridge.manager.snapshot()["plan"]["status"], "plan_valid")

    def test_copy_profile_and_setting_isolation(self):
        self.action("copy_profile")
        self.assertEqual(self.bridge.manager.snapshot()["active_profile"], "profile-1")
        self.action("toggle_greeting", "example.hello")
        self.assertEqual(self.bridge.manager.snapshot()["mods"][1]["config"]["greeting"], "Hello from SBSE")
        self.action("profile", "default")
        self.assertEqual(self.bridge.manager.snapshot()["mods"][1]["config"]["greeting"], "SBSE")

    def test_backup_verify_and_two_new_exports(self):
        self.action("backup")
        history = self.bridge.manager.snapshot()["backups"]
        self.assertEqual(len(history), 2)
        sid = history[0]["snapshot"]
        self.assertIn("verified", self.action("verify", sid))
        self.action("export", sid)
        self.action("export", sid)
        for n in (1, 2):
            self.assertEqual((self.bridge.workspace / f"save-export-{n}/save_fallback.dat").read_bytes(),
                             (self.bridge.workspace / "synthetic-saves/save_fallback.dat").read_bytes())

    def test_malformed_and_unknown_commands_fail_closed(self):
        for payload in (b"wrong\n", b"SBSE_ACTION\t1\tlaunch\n",
                        b"SBSE_ACTION\t1\trequest\tbad%ZZ\n",
                        b"SBSE_ACTION\t1\trequest\tbad%00\n", b"x" * (MAX_REQUEST+1)):
            with self.subTest(payload=payload[:30]):
                self.bridge.request_path.write_bytes(payload)
                self.assertTrue(self.bridge.poll())
                self.assertIn("rejected", self.bridge.message)
                self.assertEqual(self.bridge.ack, 0)

    def test_duplicate_sequence_not_replayed(self):
        self.action("copy_profile")
        self.action("copy_profile", seq=1)
        self.assertIn("rejected", self.bridge.message)
        self.assertEqual(self.bridge.manager.snapshot()["profiles"], ["default", "profile-1"])

    def test_arbitrary_paths_not_accepted(self):
        self.assertIn("refused", self.action("install_sample", "../untrusted"))
        self.assertIn("refused", self.action("update_sample", "example.core"))
        self.assertIn("refused", self.action("restore", "../../other"))
        self.assertIn("refused", self.action("export", "../../other"))
        self.assertEqual(self.bridge.ack, 4)

    def test_percent_encoding_roundtrip(self):
        sequence, command, args = decode_request(encode_record("SBSE_ACTION", 9, "profile", "é test").encode())
        self.assertEqual((sequence, command, args), (9, "profile", ["é test"]))
        with self.assertRaises(BridgeError):
            decode_request(b"SBSE_ACTION\t1\tprofile\tbad%FF\n")

    def test_reproducible_original_only_archive(self):
        a = build_archive(self.root / "a.love")
        b = build_archive(self.root / "b.love")
        self.assertEqual(hashlib.sha256(a.read_bytes()).digest(), hashlib.sha256(b.read_bytes()).digest())
        with zipfile.ZipFile(a) as z:
            self.assertEqual(z.namelist(), sorted(ARCHIVE_FILES))

    def test_refuse_game_executable_path(self):
        game = self.root / "game"
        game.mkdir()
        (game / "Slotbound.dat").write_bytes(b"fake")
        exe = game / "love.exe"
        exe.write_bytes(b"fake")
        with self.assertRaises(BridgeError):
            independent_love(exe)
        with self.assertRaises(BridgeError):
            independent_love(game / "Slotbound.dat")

    def test_no_request_poll_is_read_only(self):
        old = self.bridge.state_path.read_bytes()
        self.assertFalse(self.bridge.poll())
        self.assertEqual(self.bridge.state_path.read_bytes(), old)


class PersistentNativeTests(unittest.TestCase):
    def setUp(self):
        from src.manager.native_preview import PersistentBridge
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.state = self.root / "state"
        self.bridge = PersistentBridge(self.state, self.root)
        self.addCleanup(self.bridge.close)

    def archive(self, mid, version="1.0.0", requires=None, settings=None):
        import json
        archive = self.root / f"{mid}-{version}.zip"
        manifest = {"schema_version": 1, "id": mid, "name": mid, "version": version,
                    "entrypoint": "main.lua", "requires_sbse": ">=0.1.0 <1.0.0", "requires": requires or {}}
        if settings is not None:
            manifest["settings"] = settings
        with zipfile.ZipFile(archive, "x") as z:
            z.writestr(f"{mid}/mod.json", json.dumps(manifest))
            z.writestr(f"{mid}/main.lua", 'error("Package must never execute in manager")')
        return archive

    def install(self, mid, version="1.0.0", requires=None, update=False):
        self.bridge.manager.install(self.archive(mid, version, requires), update=update)

    def upload(self, mid, version="1.0.0", requires=None):
        archive = self.archive(mid, version, requires)
        (self.bridge.mailbox / "upload.zip").write_bytes(archive.read_bytes())
        return self.action("inspect_zip")

    def action(self, command, *args):
        b = self.bridge
        b.request_path.write_bytes(encode_record("SBSE_ACTION", b.ack+1, command, *args).encode("ascii"))
        self.assertTrue(b.poll())
        return b.message

    def test_empty_store_is_not_seeded(self):
        state = self.bridge.state_path.read_bytes()
        self.assertIn(b"MODE\tpersistent\n", state)
        self.assertNotIn(b"example.", state)
        self.assertEqual(self.bridge.manager.snapshot()["mods"], [])
        self.assertFalse(self.state.exists())
        self.assertFalse(self.bridge.manager.snapshot()["runtime_allowed"])

    def test_real_ids_and_profile_persistence(self):
        self.install("community.core")
        self.install("community.extra", requires={"community.core": ">=1.0.0"})
        self.action("refresh")
        self.assertIn("changed", self.action("request", "community.extra"))
        self.assertEqual(self.bridge.manager.snapshot()["plan"]["load_order"], ["community.core", "community.extra"])
        self.action("copy_profile")
        self.action("unrequest", "community.extra")
        self.action("profile", "default")
        from src.manager.controller import Manager
        self.assertEqual(Manager(self.state).snapshot()["plan"]["load_order"], ["community.core", "community.extra"])
        self.assertIn("refused", self.action("uninstall", "community.core"))
        self.assertIn("removed", self.action("uninstall", "community.extra"))
        snapshot = self.bridge.manager.snapshot()["history"][0]["snapshot"]
        self.assertIn("restored", self.action("restore", snapshot))
        self.assertEqual(self.bridge.manager.snapshot()["plan"]["status"], "plan_valid")

    def test_demo_actions_arbitrary_paths_and_unlisted_ids_denied(self):
        for command, args in [("install_sample", ["example.hello"]), ("update_sample", ["example.hello"]),
                              ("toggle_greeting", ["example.hello"]), ("backup", []), ("export", ["anything"]),
                              ("request", ["missing.mod"]), ("uninstall", ["../outside"]),
                              ("restore", ["../outside"]), ("verify", ["../outside"])]:
            with self.subTest(command=command):
                self.assertIn("refused", self.action(command, *args))
        self.assertFalse(self.state.exists())

    def test_observed_stale_view_refuses_then_refreshes(self):
        self.install("community.extra")
        self.action("refresh")
        self.bridge.manager.create_profile("other")
        self.bridge.manager.select_profile("other")
        self.assertIn("Library changed", self.action("request", "community.extra"))
        self.assertEqual(self.bridge.manager.snapshot()["plan"]["load_order"], [])
        self.assertIn("changed", self.action("request", "community.extra"))

    def test_verify_existing_snapshot_without_live_source(self):
        source = self.root / "synthetic"
        source.mkdir()
        (source / "save_fallback.dat").write_bytes(b"original synthetic fixture")
        snapshot = self.bridge.manager.backup(source, confirm_closed=True)
        import shutil
        shutil.rmtree(source)
        self.action("refresh")
        sid = self.bridge.manager.snapshot()["backups"][0]["snapshot"]
        self.assertIn("verified", self.action("verify", sid))
        self.assertFalse(source.exists())
        self.assertEqual(len(self.bridge.manager.snapshot()["backups"]), 1)

    def test_scan_calls_only_existing_read_only_checker(self):
        from unittest.mock import patch
        with patch.object(self.bridge.manager, "scan", return_value={"status": "baseline_match"}) as scan:
            self.assertIn("baseline_match", self.action("scan"))
            scan.assert_called_once_with()
        self.assertFalse(self.bridge.manager.snapshot()["runtime_allowed"])

    def test_close_removes_only_transient_mailbox(self):
        self.install("community.extra")
        transient = self.bridge.workspace
        self.bridge.close()
        self.assertFalse(transient.exists())
        self.assertIn("community.extra", self.bridge.manager.packages.inventory())

    def test_refuses_game_directory(self):
        from src.manager.native_preview import PersistentBridge
        game = self.root / "game"
        game.mkdir()
        (game / "Slotbound.dat").write_bytes(b"fixture")
        with self.assertRaises(ValueError):
            PersistentBridge(game, self.root)
        self.assertEqual(list(game.iterdir()), [game / "Slotbound.dat"])


    def test_zip_review_install_and_update(self):
        self.assertIn("validated", self.upload("community.extra"))
        self.assertFalse(self.state.exists())
        review = self.bridge.review
        self.assertEqual(review["action"], "install")
        self.assertIn(b"IMPORT\tcommunity.extra", self.bridge.state_path.read_bytes())
        self.assertIn("Installed", self.action("apply_zip", review["sha256"]))
        self.assertIsNone(self.bridge.review)
        self.assertIn("validated", self.upload("community.extra", "1.1.0"))
        review = self.bridge.review
        self.assertEqual((review["old_version"], review["action"]), ("1.0.0", "update"))
        self.assertIn("Updated", self.action("apply_zip", review["sha256"]))
        view = self.bridge.manager.snapshot()
        self.assertEqual(view["mods"][0]["version"], "1.1.0")
        self.assertEqual(view["history"][0]["version"], "1.0.0")
        self.assertFalse(view["runtime_allowed"])

    def test_zip_cancel_never_creates_persistent_store(self):
        self.upload("community.extra")
        self.assertIn("cancelled", self.action("cancel_zip"))
        self.assertIsNone(self.bridge.review)
        self.assertFalse((self.bridge.mailbox / "review.zip").exists())
        self.assertFalse(self.state.exists())

    def test_zip_wrong_token_and_interleaved_action(self):
        self.upload("community.extra")
        self.assertIn("refused", self.action("apply_zip", "0" * 64))
        self.assertIn("refused", self.action("copy_profile"))
        self.assertIsNotNone(self.bridge.review)
        self.assertFalse(self.state.exists())

    def test_zip_tampering_is_refused(self):
        self.upload("community.extra")
        digest = self.bridge.review["sha256"]
        with (self.bridge.mailbox / "review.zip").open("ab") as stream:
            stream.write(b"changed")
        self.assertIn("changed", self.action("apply_zip", digest))
        self.assertIsNone(self.bridge.review)
        self.assertFalse(self.state.exists())

    def test_zip_invalid_path_and_bad_format_refused(self):
        target = self.bridge.mailbox / "upload.zip"
        target.write_bytes(b"invalid zip")
        self.assertIn("refused", self.action("inspect_zip"))
        self.assertFalse(target.exists())
        with zipfile.ZipFile(target, "x") as z:
            z.writestr("../outside.lua", "unsafe")
        self.assertIn("refused", self.action("inspect_zip"))
        self.assertFalse(target.exists())
        self.assertFalse(self.state.exists())

    def test_zip_size_limit_refused(self):
        from src.core.packages import MAX_ARCHIVE_BYTES
        with (self.bridge.mailbox / "upload.zip").open("wb") as stream:
            stream.truncate(MAX_ARCHIVE_BYTES + 1)
        self.assertIn("refused", self.action("inspect_zip"))
        self.assertFalse(self.state.exists())

    def test_zip_hardlink_refused_without_changing_source(self):
        import os
        archive = self.archive("community.extra")
        original = archive.read_bytes()
        try:
            os.link(archive, self.bridge.mailbox / "upload.zip")
        except OSError:
            self.skipTest("Hardlinks unavailable")
        self.assertIn("refused", self.action("inspect_zip"))
        self.assertEqual(archive.read_bytes(), original)
        self.assertFalse(self.state.exists())

    def test_zip_same_version_and_downgrade_refused(self):
        self.install("community.extra", "2.0.0")
        for version in ("2.0.0", "1.0.0"):
            archive = self.root / f"community.extra-{version}.zip"
            if not archive.exists():
                self.archive("community.extra", version)
            (self.bridge.mailbox / "upload.zip").write_bytes(archive.read_bytes())
            self.assertIn("higher", self.action("inspect_zip"))
            self.assertIsNone(self.bridge.review)

    def test_zip_stale_review_invalidated(self):
        self.upload("community.extra")
        digest = self.bridge.review["sha256"]
        self.install("community.extra", "2.0.0")
        self.assertIn("Library changed", self.action("apply_zip", digest))
        self.assertIsNone(self.bridge.review)
        self.assertEqual(self.bridge.manager.snapshot()["mods"][0]["version"], "2.0.0")

    def test_zip_update_dependency_guard(self):
        self.install("community.core")
        self.install("community.extra", requires={"community.core": "<2.0.0"})
        self.action("refresh")
        self.assertIn("validated", self.upload("community.core", "2.0.0"))
        self.assertIn("break installed dependency", self.action("apply_zip", self.bridge.review["sha256"]))
        self.assertEqual(self.bridge.manager.snapshot()["mods"][0]["version"], "1.0.0")
        self.assertEqual(self.bridge.manager.snapshot()["history"], [])


    def declared(self):
        self.bridge.manager.install(self.archive("community.settings", settings={
            "enabled": {"type": "toggle", "label": "Enabled", "default": True},
            "speed": {"type": "slider", "label": "Speed", "min": 0, "max": 10, "step": 2, "default": 4},
            "style": {"type": "choice", "label": "Style", "options": ["A", "B option"], "default": "A"},
        }))
        self.action("refresh")
        return "community.settings"

    def test_native_configuration_defaults_read_only_and_roundtrip(self):
        mid = self.declared()
        self.assertIn(b"SETTING\tcommunity.settings\tenabled\ttoggle\tEnabled\tdefault\ttrue", self.bridge.state_path.read_bytes())
        self.assertEqual(self.bridge.manager.snapshot()["mods"][0]["config"], {})
        for key, wire in [("enabled", "false"), ("speed", "8"), ("style", "B option")]:
            self.assertIn("saved", self.action("set_setting", mid, key, wire))
        view = self.bridge.manager.snapshot()
        self.assertEqual(view["mods"][0]["config"], {"enabled": False, "speed": 8, "style": "B option"})
        self.assertFalse(view["runtime_allowed"])

    def test_native_rejects_invalid_declared_values(self):
        mid = self.declared()
        for key, wire in [("enabled", "1"), ("speed", "3"), ("speed", "8.0"), ("speed", "12"),
                          ("style", "C"), ("unlisted", "true")]:
            with self.subTest(key=key, wire=wire):
                self.assertIn("refused", self.action("set_setting", mid, key, wire))
        self.assertEqual(self.bridge.manager.snapshot()["mods"][0]["config"], {})

    def test_native_reset_preserves_unlisted_legacy_configuration(self):
        mid = self.declared()
        self.bridge.manager.set_config(mid, "legacy", '"keep"', "default")
        self.action("refresh")
        self.action("set_setting", mid, "enabled", "false")
        self.action("set_setting", mid, "speed", "8")
        self.assertIn("reset", self.action("reset_setting", mid, "enabled"))
        self.assertEqual(self.bridge.manager.snapshot()["mods"][0]["config"], {"legacy": "keep", "speed": 8})
        self.assertIn("reset", self.action("reset_settings", mid))
        self.assertEqual(self.bridge.manager.snapshot()["mods"][0]["config"], {"legacy": "keep"})

    def test_native_settings_profile_copy_and_persistence(self):
        mid = self.declared()
        self.action("set_setting", mid, "speed", "8")
        self.action("copy_profile")
        self.action("set_setting", mid, "speed", "2")
        self.action("profile", "default")
        from src.manager.controller import Manager
        reopened = Manager(self.state)
        self.assertEqual(reopened.snapshot()["mods"][0]["config"], {"speed": 8})
        reopened.select_profile("profile-1")
        self.assertEqual(reopened.snapshot()["mods"][0]["config"], {"speed": 2})

    def test_native_invalid_legacy_override_blocks_plan_and_can_reset(self):
        mid = self.declared()
        self.action("request", mid)
        self.bridge.manager.profiles.set_config(mid, "speed", 7, "default")
        self.action("refresh")
        view = self.bridge.manager.snapshot()
        self.assertEqual(view["plan"]["status"], "plan_blocked")
        self.assertIn("invalid", [s["state"] for s in view["mods"][0]["settings"]])
        self.assertIn("reset", self.action("reset_setting", mid, "speed"))
        self.assertEqual(self.bridge.manager.snapshot()["plan"]["status"], "plan_valid")

    def test_native_stale_profile_refuses_setting(self):
        mid = self.declared()
        self.bridge.manager.create_profile("other")
        self.bridge.manager.select_profile("other")
        self.assertIn("Library changed", self.action("set_setting", mid, "speed", "8"))
        self.assertEqual(self.bridge.manager.snapshot()["mods"][0]["config"], {})

    def test_native_missing_and_legacy_packages_cannot_write_declared_settings(self):
        self.install("community.old")
        self.action("refresh")
        for action, args in [("set_setting", ["community.old", "enabled", "true"]),
                             ("reset_settings", ["community.old"]), ("reset_setting", ["missing.mod", "enabled"])]:
            self.assertIn("refused", self.action(action, *args))

    def _with_save_source(self):
        from src.manager.native_preview import PersistentBridge
        source = self.root / "fixture-saves"
        source.mkdir()
        (source / "save_fallback.dat").write_bytes(b"original synthetic save")
        (source / "save_fallback.bak").write_bytes(b"original synthetic fallback")
        (source / "unrecognized.txt").write_bytes(b"unrelated")
        self.bridge.close()
        self.bridge = PersistentBridge(self.state, self.root, save_source=source)
        self.addCleanup(self.bridge.close)
        return source

    def test_persistent_native_create_backup_and_repeat_export(self):
        from unittest.mock import patch
        source = self._with_save_source()
        original = {p.name: p.read_bytes() for p in source.iterdir()}
        with patch("src.manager.native_preview.live.windows_inventory", return_value={"processes": []}) as check:
            self.assertIn("backup created", self.action("backup"))
            check.assert_called_once_with()
        sid = self.bridge.manager.snapshot()["backups"][0]["snapshot"]
        self.assertIn("verified", self.action("verify", sid))
        self.assertIn("Exported", self.action("export", sid))
        self.assertIn("Exported", self.action("export", sid))
        exports = list((self.state / "save-exports").iterdir())
        self.assertEqual(len(exports), 2)
        for directory in exports:
            self.assertEqual({p.name: p.read_bytes() for p in directory.iterdir()},
                             {k: v for k, v in original.items() if k.startswith("save_fallback.")})
        self.assertEqual({p.name: p.read_bytes() for p in source.iterdir()}, original)
        self.assertFalse(self.bridge.manager.snapshot()["runtime_allowed"])

    def test_native_backup_refuses_running_or_unverified_game(self):
        from unittest.mock import patch
        source = self._with_save_source()
        for report in ({"processes": [{"pid": 1}]}, {}, {"processes": None}):
            with self.subTest(report=report), patch("src.manager.native_preview.live.windows_inventory", return_value=report):
                self.assertIn("refused", self.action("backup"))
        with patch("src.manager.native_preview.live.windows_inventory", side_effect=OSError("unavailable")):
            self.assertIn("Cannot confirm", self.action("backup"))
        self.assertFalse(self.state.exists())
        self.assertTrue((source / "save_fallback.dat").exists())

    def test_native_backup_without_source_no_process_scan(self):
        from unittest.mock import patch
        with patch("src.manager.native_preview.live.windows_inventory") as inventory:
            self.assertIn("No save source", self.action("backup"))
            inventory.assert_not_called()
        self.assertFalse(self.state.exists())

    def test_native_backup_rejects_save_source_overlapping_state_or_game(self):
        from src.manager.native_preview import PersistentBridge
        self.state.mkdir()
        game = self.root / "game"
        game.mkdir()
        (game / "Slotbound.exe").write_bytes(b"fixture")
        for source in (self.state, self.root, game):
            with self.subTest(source=source), self.assertRaises(ValueError):
                PersistentBridge(self.state, self.root, save_source=source)

    def test_native_export_without_source_and_corrupt_snapshot_refused(self):
        source = self.root / "synthetic"
        source.mkdir()
        (source / "save_fallback.dat").write_bytes(b"fixture")
        self.bridge.manager.backup(source, confirm_closed=True)
        self.action("refresh")
        sid = self.bridge.manager.snapshot()["backups"][0]["snapshot"]
        self.assertIn("Exported", self.action("export", sid))
        (self.state / "save-backups" / sid / "files/save_fallback.dat").write_bytes(b"tampered")
        self.assertIn("refused", self.action("export", sid))
        self.assertEqual(len(list((self.state / "save-exports").iterdir())), 1)

    def test_native_new_empty_profile_and_delete_only_inactive(self):
        mid = self.declared()
        self.action("set_setting", mid, "speed", "8")
        self.action("request", mid)
        self.assertIn("Created", self.action("new_profile"))
        self.assertEqual(self.bridge.manager.snapshot()["mods"][0]["config"], {})
        self.assertEqual(self.bridge.manager.snapshot()["plan"]["load_order"], [])
        self.assertIn("refused", self.action("delete_profile", "profile-1"))
        self.action("profile", "default")
        self.assertEqual(self.bridge.manager.snapshot()["mods"][0]["config"], {"speed": 8})
        self.assertIn("Deleted", self.action("delete_profile", "profile-1"))
        self.assertEqual(self.bridge.manager.snapshot()["profiles"], ["default"])
        self.assertEqual(self.bridge.manager.snapshot()["mods"][0]["config"], {"speed": 8})

    def test_native_compatibility_diagnostic_records(self):
        self.bridge.manager.compatibility = {"status": "fingerprint_mismatch", "build_id": "27477013",
            "reason": "Missing or changed files: Slotbound.dat", "runtime_allowed": False,
            "fingerprints": {"Slotbound.exe": "a" * 64, "Slotbound.dat": None}}
        self.action("refresh")
        data = self.bridge.state_path.read_bytes()
        self.assertIn(b"COMPAT_REASON\tMissing%20or%20changed%20files%3A%20Slotbound.dat", data)
        self.assertIn(b"FINGERPRINT\tSlotbound.dat\t\n", data)
        self.assertIn(b"FINGERPRINT\tSlotbound.exe\t" + b"a"*64, data)
        self.assertFalse(self.bridge.manager.snapshot()["runtime_allowed"])
