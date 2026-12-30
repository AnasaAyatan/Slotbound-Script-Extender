"""Offline trial evidence and launch diagnostics using synthetic files and processes."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from src.runtime import observed_trial as ot, trial_evidence as ev
from src.core.save_backup import BackupError, SaveBackups

FIRST = {"schema_version": 1, "role": "game", "pid": 88, "runtime_allowed": False,
         "first_resume": "eligible"}
RESULT = {"schema_version": 1, "role": "game", "pid": 88, "runtime_allowed": False,
          "gameplay_modified": False, "fixed_chunk_result_expected": 137,
          "stack_before": 1, "stack_after": 1, "protected_status": 0,
          "status": "lua_chunk_passed"}


def observation(**kwargs):
    return {**dict.fromkeys(ot.OBSERVATIONS, False), "samples": 1,
            "other_slotbound_images": [], "staged_modules": [], **kwargs}


class TrackedTrial(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="SBSE-NativeTrial-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.first = self.root / "SBSE-resume-game.json"
        self.result = self.root / "SBSE-lua-game.json"
        self.first.write_text(json.dumps(FIRST))
        self.result.write_text(json.dumps(RESULT))

    def inspect(self):
        return ev.inspect(self.root, "game", 88)

    def test_good_game_result(self):
        self.assertEqual(self.inspect(), dict(first_resume="eligible", lua_result="passed",
                         stack_before=1, stack_after=1, protected_status=0))

    def test_wrong_process_role_and_inconsistent_status(self):
        for change in [dict(pid=89), dict(role="selftest"), dict(runtime_allowed=True),
                       dict(stack_after=2), dict(protected_status=1), dict(stack_before=True),
                       dict(fixed_chunk_result_expected=138), dict(gameplay_modified=True),
                       dict(status="pass"), dict(pid=88.0)]:
            with self.subTest(change=change):
                self.result.write_text(json.dumps({**RESULT, **change}))
                self.assertEqual(self.inspect()["lua_result"], "invalid")

    def test_failed_chunk(self):
        self.result.write_text(json.dumps(dict(RESULT, status="lua_chunk_failed", protected_status=1)))
        self.assertEqual(self.inspect()["lua_result"], "failed")

    def test_malformed_duplicate_or_large(self):
        for value in ("{", " " * 4097, json.dumps(RESULT)[:-1] + ',"pid":88}', "[]"):
            self.result.write_text(value)
            self.assertEqual(self.inspect()["lua_result"], "invalid")

    def test_first_resume_separate_from_test(self):
        self.result.unlink()
        for gate in ev.GATES:
            self.first.write_text(json.dumps(dict(FIRST, first_resume=gate)))
            self.assertEqual(self.inspect(), {"first_resume": gate, "lua_result": "missing"})
        self.first.write_text(json.dumps(dict(FIRST, role="selftest")))
        self.assertEqual(self.inspect()["first_resume"], "invalid")
        self.first.unlink()
        self.assertEqual(self.inspect(), {"first_resume": "missing", "lua_result": "missing"})

    def test_selftest_files_excluded(self):
        for file, row in ((self.first, FIRST), (self.result, RESULT)):
            file.rename(file.with_name(file.name.replace("game", "selftest")))
            file.with_name(file.name.replace("game", "selftest")).write_text(json.dumps(dict(row, role="selftest")))
        self.assertEqual(self.inspect()["lua_result"], "missing")
        self.assertEqual(ev.inspect(self.root, "selftest", 88)["receipt"]["pid"], 88)

    def test_verify_stage_rejects_old_or_changed_files(self):
        self.first.unlink()
        self.result.unlink()
        for name in (*ot.nt.NOTICES, *ot.nt.EXTRA, *ot.check.REQUIRED_FILES, ot.nt.ORIGINAL,
                     "sbse-native-trial.marker", "SBSE-LuaProbe.exe"):
            (self.root / name).write_bytes(b"fixture")
        for kind, row in [("lua", RESULT), ("resume", FIRST)]:
            (self.root / f"SBSE-{kind}-selftest.json").write_text(json.dumps(dict(row, role="selftest")))
        value = ot.check.sha256_file(self.root / "lua51.dll")
        catalog = {ot.nt.BUILD: {"sha256": dict.fromkeys(ot.check.REQUIRED_FILES, value)}}
        prepared = dict(trial_directory=str(self.root), game_executable=str(self.root/"Slotbound.exe"),
                        installed_executable=str(self.root.parent/"Slotbound.exe"),
                        status="native_trial_prepared", build_id=ot.nt.BUILD, game_launched=False,
                        runtime_allowed=False, selftest={"pid": 88}, bridge_sha256=value)
        with patch.object(ot.check, "load_catalog", return_value=catalog), \
                patch.object(ot.nt, "EXTRA", dict.fromkeys(ot.nt.EXTRA, value)):
            self.assertEqual(ot.verify_stage(prepared), self.root)
            self.result.write_text(json.dumps(RESULT))
            with self.assertRaises(ValueError):
                ot.verify_stage(prepared)
            self.result.unlink()
            (self.root/"lua51.dll").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                ot.verify_stage(prepared)

    def test_sampler_only_returns_recognized_values(self):
        for row in (observation(), observation(staged_modules=["private"]),
                    observation(staged_window_seen="yes"), observation(path="secret")):
            data = json.dumps(row).encode()
            if row == observation():
                self.assertEqual(ot.parse_sample(data), row)
            else:
                with self.assertRaises(ValueError):
                    ot.parse_sample(data)

    def trial(self, sample, code=0, error=None, control=False):
        with patch.object(ot.nt, "game_closed", return_value=True), \
             patch.object(subprocess, "Popen", side_effect=error) as popen, \
             patch.object(SaveBackups, "compare", return_value={"status": "unchanged"}), \
             contextlib.redirect_stderr(io.StringIO()):
            popen.return_value.pid = 88
            popen.return_value.poll.return_value = code
            popen.return_value.stdout = io.BytesIO(b"")
            popen.return_value.stderr = io.BytesIO(b"")
            result = ot.observe(self.root, self.root, SaveBackups(self.root), "fixture",
                                lambda pid: sample, control=control)
            popen.assert_called_once()
            self.assertEqual(popen.call_args.args[0], [str(self.root/"Slotbound.exe")])
            self.assertEqual(popen.call_args.kwargs["cwd"], self.root)
            popen.return_value.kill.assert_not_called()
            self.assertFalse(result["runtime_allowed"])
            self.assertFalse(result["session_isolation_verified"])
            self.assertNotIn(str(self.root), json.dumps(result))
            return result

    def test_stock_control_ignores_receipts(self):
        report = self.trial(observation(staged_image_seen=True, staged_window_seen=True), control=True)
        self.assertEqual(report["mode"], "stock_control")
        self.assertEqual(report["status"], "control_window_observed")
        self.assertEqual(report["lua_result"], "not_applicable")
        self.assertEqual(report["first_resume"], "not_applicable")

    def test_stock_control_early_exit(self):
        report = self.trial(observation(), code=1, control=True)
        self.assertEqual(report["exit_hex"], "0x00000001")
        self.assertEqual(report["status"], "nonzero_exit")
        self.assertEqual(self.trial(observation(), control=True)["status"], "control_exit_without_window")

    def test_stock_control_another_window(self):
        report = self.trial(observation(other_slotbound_images=["installed"],
                                        other_window_seen=True), control=True)
        self.assertEqual(report["status"], "another_slotbound_observed")

    def test_success_and_later_eligible_call(self):
        self.first.write_text(json.dumps(dict(FIRST, first_resume="not_fresh")))
        self.assertEqual(self.trial(observation())["status"], "game_lua_observed")

    def test_unconfirmed_and_early_exit(self):
        self.result.unlink()
        self.assertEqual(self.trial(observation())["status"], "resume_seen_no_result")
        self.first.unlink()
        self.assertEqual(self.trial(observation())["status"], "exit_without_observed_window")
        self.assertEqual(self.trial(observation(staged_window_seen=True))["status"], "window_seen_no_receipt")
        self.assertEqual(self.trial(observation(staged_image_seen=True))["status"], "process_seen_no_receipt")

    def test_second_process_and_path_change(self):
        self.assertEqual(self.trial(observation(other_slotbound_images=["installed"]))["status"],
                         "another_slotbound_observed")
        self.assertEqual(self.trial(observation(module_path_mismatch=True))["status"], "path_mismatch")

    def test_launch_error(self):
        report = self.trial(observation(), error=OSError("fixture"))
        self.assertFalse(report["game_launched"])
        self.assertEqual(report["status"], "launch_failed")

    def test_timeout_and_exit_code(self):
        result = self.trial(observation(), code=None)
        self.assertEqual(result["status"], "close_game_and_review")
        self.assertEqual(result["saves"]["status"], "not_checked")
        result = self.trial(observation(), code=-1073741819)
        self.assertEqual(result["exit_hex"], "0xC0000005")
        self.assertEqual(result["status"], "nonzero_exit")

    def test_no_implicit_launch(self):
        with patch.object(sys, "argv", ["observer"]), patch.object(ot, "run") as run, \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ot.main()
        run.assert_not_called()

    def test_changed_save_refuses_launch(self):
        with patch.object(ot.nt, "game_closed", return_value=True), \
             patch.object(subprocess, "Popen") as popen, \
             patch.object(SaveBackups, "compare", return_value={"status": "changed"}):
            with self.assertRaises(ValueError):
                ot.observe(self.root, self.root, SaveBackups(self.root), "fixture", None)
            popen.assert_not_called()

    def test_compare_recognized_saves(self):
        store = SaveBackups(self.root/"state")
        source = self.root/"saves"
        source.mkdir()
        dat = source/"save_fallback.dat"
        dat.write_bytes(b"before")
        sid = store.create(source, confirm_closed=True)["snapshot"]
        with self.assertRaises(BackupError):
            store.compare(sid, source)
        self.assertEqual(store.compare(sid, source, confirm_closed=True)["status"], "unchanged")
        dat.write_bytes(b"after!")
        (source/"save_fallback.bak").write_bytes(b"fresh")
        self.assertEqual(store.compare(sid, source, confirm_closed=True)["changes"],
                         {"save_fallback.dat": "changed", "save_fallback.bak": "added"})
        dat.unlink()
        self.assertEqual(store.compare(sid, source, confirm_closed=True)["changes"][dat.name], "missing")
        self.assertFalse(dat.exists())


@unittest.skipUnless(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true",
                     "Windows CI observer smoke test")
class ObserverSmokeTest(unittest.TestCase):
    def test_windows_powershell_real_child(self):
        # Build a fixture that waits for one byte, so the observer samples a
        # stable PID and real modules. There is no game or Lua interpreter.
        with tempfile.TemporaryDirectory(prefix="sbse watch ") as folder:
            image = Path(folder)/"Slotbound.exe"
            (Path(folder)/"wait.c").write_text(
                "#include <stdio.h>\nint main(void) { (void)getchar(); return 0; }\n",
                encoding="ascii")
            (Path(folder)/"build.cmd").write_text(
                '@echo off\ncall "%SBSE_VCVARS%" >nul\nif errorlevel 1 exit /b 1\n'
                'cl /nologo /MT wait.c /Fe:Slotbound.exe\nexit /b %errorlevel%\n',
                encoding="ascii")
            subprocess.run([os.environ["COMSPEC"], "/d", "/c", "build.cmd"], check=True,
                           cwd=folder, env={**os.environ, "SBSE_VCVARS": str(ot.nt.find_vcvars())},
                           timeout=90)
            with ot.warm_sampler(image, image.parent.parent/image.name, 1) as collect, \
                    subprocess.Popen([str(image)], stdin=subprocess.PIPE) as child:
                try:
                    sample = collect(child.pid)
                    self.assertTrue(sample["staged_image_seen"])
                    self.assertTrue(sample["module_inventory_read"])
                    self.assertEqual(sample["other_slotbound_images"], [])
                    self.assertEqual(sample["staged_modules"], [])
                finally:
                    child.communicate(b"x\r\n", timeout=10)
                self.assertGreater(ot.lifetime_ms(child), 0)
