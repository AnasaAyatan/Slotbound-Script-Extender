"""Stock launch control and bounded startup evidence. No game required."""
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

from src.runtime import native_trial as nt, observed_trial as ot, startup_evidence as se


class StockFiles(unittest.TestCase):
    def setUp(self):
        original = tempfile.TemporaryDirectory()
        destination = tempfile.TemporaryDirectory(prefix="SBSE-NativeTrial-")
        self.addCleanup(original.cleanup)
        self.addCleanup(destination.cleanup)
        self.game = Path(original.name).resolve()
        self.trial = Path(destination.name).resolve()
        self.names = {*ot.check.REQUIRED_FILES, *nt.EXTRA, *nt.NOTICES}
        for name in self.names:
            (self.game/name).write_text("shipped " + name)
        (self.game/"omitted.txt").write_text("private")
        (self.game/"other").mkdir()
        hashes = {n: ot.check.sha256_file(self.game/n) for n in self.names if n not in nt.NOTICES}
        self.enterContext(patch.object(nt, "_reviewed_source",
                                       return_value=(Path("manifest"), {}, self.game, hashes)))
        self.enterContext(patch.object(nt, "_new_trial", return_value=self.trial))
        self.enterContext(patch.object(nt, "game_closed", return_value=True))
        self.enterContext(patch.object(ot.check, "inspect", return_value={}))
        self.enterContext(patch.object(nt, "find_vcvars", side_effect=AssertionError))
        self.enterContext(patch.object(ot.check, "load_catalog",
                                       return_value={nt.BUILD: {"sha256": hashes}}))
        self.enterContext(patch.object(nt, "EXTRA", {n: hashes[n] for n in nt.EXTRA}))

    def test_control_only_copies_shipped_files(self):
        with patch.object(subprocess, "Popen", side_effect=AssertionError):
            prepared = nt.prepare_control()
        self.assertEqual(ot.verify_stage(prepared, control=True), self.trial)
        self.assertEqual(prepared["omitted_top_level_entries"], 2)
        self.assertEqual({p.name for p in self.trial.iterdir()}, self.names)
        for name in self.names:
            self.assertEqual((self.trial/name).read_bytes(), (self.game/name).read_bytes())
        with self.assertRaises(ValueError):
            ot.verify_stage(prepared)

    def test_reject_extra_files_or_changed_lua(self):
        prepared = nt.prepare_control()
        marker = self.trial/"sbse-native-trial.marker"
        marker.touch()
        with self.assertRaises(ValueError):
            ot.verify_stage(prepared, control=True)
        marker.unlink()
        (self.trial/"lua51.dll").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            ot.verify_stage(prepared, control=True)

    def test_source_drift(self):
        (self.game/"love.dll").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "drift"):
            nt.prepare_control()

    def test_control_requires_explicit_opt_in(self):
        with patch.object(sys, "argv", ["observer", "--control"]), patch.object(ot, "run") as run, \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            ot.main()
        run.assert_not_called()

    def test_control_cli(self):
        with patch.object(sys, "argv", ["observer", "--control", "--run-offline",
                                        "--save-dir", str(self.game)]), \
                patch.object(ot, "run", return_value={"status": "control_window_observed"}) as run, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(ot.main(), 0)
            run.assert_called_once_with(self.game, control=True)


class StartupEvidence(unittest.TestCase):
    def test_only_fixed_markers_returned(self):
        raw = r"C:\Users\private\secret SteamAPI_Init() failed".encode("utf-16le")
        summary = se.StreamSummary(io.BytesIO(raw)).summary()
        self.assertEqual(summary["markers"], ["steam_init"])
        self.assertEqual(summary["bytes_read"], len(raw))
        self.assertNotIn("secret", json.dumps(summary))
        self.assertFalse(summary["truncated"])
        self.assertTrue(summary["complete"])

    def test_large_output_drains_both_streams(self):
        command = [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'x'*200000 + "
                   "b'file not found'); sys.stderr.buffer.write(b'Bad image'*20000); sys.exit(1)"]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) as child:
            out = se.StreamSummary(child.stdout)
            err = se.StreamSummary(child.stderr)
            try:
                self.assertEqual(child.wait(timeout=10), 1)
            except subprocess.TimeoutExpired:
                child.kill()  # Synthetic Python writer only.
                raise
            result = out.summary()
            self.assertTrue(result["complete"])
            self.assertTrue(result["truncated"])
            self.assertEqual(result["bytes_read"], 200014)
            self.assertEqual(result["markers"], [])
            self.assertEqual(err.summary()["markers"], ["library_load"])
            if os.name == "nt":
                self.assertIsNotNone(se.lifetime_ms(child))

    def test_silent_exit(self):
        self.assertEqual(se.StreamSummary(io.BytesIO(b"")).summary(),
                         dict(bytes_read=0, markers=[], truncated=False, complete=True))
        self.assertIsNone(se.lifetime_ms(None))

    def test_refuse_observer_without_handshake(self):
        with patch.dict(os.environ, {"SystemRoot": "fake"}), patch.object(subprocess, "Popen") as proc:
            watcher = proc.return_value.__enter__.return_value
            watcher.stdout = io.BytesIO(b"unexpected\n")
            watcher.poll.return_value = None
            with self.assertRaisesRegex(ValueError, "observer unavailable"):
                with ot.warm_sampler(Path("staged"), Path("installed")):
                    self.fail("Launcher must not proceed")
            watcher.kill.assert_called_once()
            watcher.communicate.assert_not_called()
