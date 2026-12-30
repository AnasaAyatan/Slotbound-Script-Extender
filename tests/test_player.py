"""External panel lifecycle, save comparison and packaged UI checks."""
import importlib.util
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.manager.controller import Manager
from src.runtime import panels


class PlayerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.manager = Manager(self.root / 'state')
        panels.add_starters(self.manager)

    def start(self):
        if not importlib.util.find_spec("lupa"):
            self.skipTest("Lupa unavailable")
        session = panels.Session(self.manager, panels.plan(self.manager)["approval_sha256"])
        self.addCleanup(session.stop)
        return session

    def test_repeat_starters_and_marked_files(self):
        panels.add_starters(self.manager)
        self.assertEqual(panels.plan(self.manager)["load_order"], list(panels.STARTERS))
        file = self.manager.packages.mods / "sbse.clock/main.lua"
        file.write_text("changed")
        with self.assertRaises(ValueError):
            panels.add_starters(self.manager)
        self.assertEqual(file.read_text(), "changed")

    def test_old_approval_invalid_after_edit(self):
        digest = panels.plan(self.manager)["approval_sha256"]
        self.manager.set_config("sbse.waves", "interval", "2", "default")
        with self.assertRaises(ValueError), patch.object(panels.subprocess, "Popen", side_effect=AssertionError):
            panels.Session(self.manager, digest)

    def test_focus_timing_and_custom_interval(self):
        self.manager.set_config("sbse.waves", "interval", "2", "default")
        s = self.start()
        for play in (True, False, True):
            result = s.send("tick", dt=1, playing=play, menu=not play, connected=True)
        self.assertEqual(result["panels"][0]["value"], "00:00:02")
        msg = s.send("action", id="sbse.waves", index=1)
        self.assertIn("Check upgrades", msg["panels"][1]["value"])
        self.assertEqual(msg["panels"][0]["value"], "00:00:02")
        s.send("action", id="sbse.clock", index=1)
        self.assertEqual(s.send("tick", dt=1, playing=True, menu=False, connected=True)
                         ["panels"][0]["value"], "00:00:02")
        self.assertEqual(s.stop()["plugins"], [["sbse.clock", "stopped"], ["sbse.waves", "stopped"]])
        self.assertIsNone(s.child)

    def test_bad_mod_does_not_disable_others(self):
        (self.manager.packages.mods / "sbse.clock/main.lua").write_text("error('test')")
        s = self.start()
        self.assertEqual(s.current["plugins"], [["sbse.clock", "failed"], ["sbse.waves", "active"]])
        self.assertEqual(len(s.current["panels"]), 1)

    def test_bad_callback_is_removed(self):
        (self.manager.packages.mods / "sbse.clock/main.lua").write_text(
            'return {on_load=function(a) a.panel("Bad","callback",{"Fail"}) '
            'a.subscribe("panel.action",function() error("failure") end) end}')
        s = self.start()
        after = s.send("action", id="sbse.clock", index=1)
        self.assertEqual([r["id"] for r in after["panels"]], ["sbse.waves"])

    def test_worker_hang_ends_without_game(self):
        if not importlib.util.find_spec("lupa"):
            self.skipTest("Lupa unavailable")
        (self.manager.packages.mods / "sbse.clock/main.lua").write_text("while true do end")
        with self.assertRaisesRegex(ValueError, "took too long"):
            panels.Session(self.manager, panels.plan(self.manager)["approval_sha256"], timeout=0.8)

    def test_rotated_saves_still_flagged(self):
        folder = self.root / "saves"
        folder.mkdir()
        for name, value in (("dat", "old"), ("bak", "older")):
            (folder/f"save_fallback.{name}").write_text(value)
        b = self.manager.backups
        sid = b.create(folder, confirm_closed=True)["snapshot"]
        (folder/"save_fallback.bak").write_text("old")
        (folder/"save_fallback.dat").write_text("new")
        result = b.compare(sid, folder, confirm_closed=True)
        self.assertTrue(result["backup_matches_previous_primary"])
        self.assertEqual(result["status"], "changed")
        self.assertEqual((folder/"save_fallback.dat").read_text(), "new")

    @unittest.skipUnless(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true",
                         "Windows CI interface")
    def test_click_run_and_stop(self):
        import tkinter as tk
        from src.manager.player import Player
        root = tk.Tk()
        self.addCleanup(root.destroy)
        view = Player(root, self.manager)
        self.addCleanup(view.end_session)
        with patch("tkinter.messagebox.askyesno", return_value=True), \
             patch("tkinter.messagebox.showerror", side_effect=AssertionError):
            view.start_session()
            root.update()
            self.assertEqual(len(view.last_labels), 2)
            view.action("sbse.waves", 1)
            self.assertIn("Wave 2", view.last_labels[1]["text"])
            view._action("Disable clock", lambda: self.manager.request("sbse.clock", False, "default"))
            self.assertIsNone(view.session)
