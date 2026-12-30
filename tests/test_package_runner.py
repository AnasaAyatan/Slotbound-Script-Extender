"""Real package activation tests; no game or live saves needed."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import subprocess

from src.runtime import package_runner as r


class PackageRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.manager = r.create_examples(Path(self.temp.name))

    def test_resolves_real_zip_entrypoints_and_defaults(self):
        report, payload = r.review(self.manager, "lua51")
        self.assertEqual(report["load_order"], list(r.EXAMPLES))
        self.assertEqual(payload["packages"][1]["config"], {"show_notice": True, "notice_count": 3})
        self.assertIn('api.log("info", "Hello loaded")', payload["packages"][1]["source"])
        self.assertFalse(report["runtime_allowed"])
        self.assertFalse(report["game_loaded"])
        self.assertNotIn("source", str(report["packages"]))

    def test_review_digest_stable_for_independent_original_examples(self):
        first, _ = r.review(self.manager, "lua51")
        with tempfile.TemporaryDirectory() as second:
            other, _ = r.review(r.create_examples(Path(second)), "lua51")
        self.assertEqual(first["approval_sha256"], other["approval_sha256"])

    def test_different_interpreter_changes_approval(self):
        first, _ = r.review(self.manager, "lua51")
        second, _ = r.review(self.manager, "luajit21")
        self.assertNotEqual(first["approval_sha256"], second["approval_sha256"])

    def test_config_changes_require_new_approval(self):
        first, _ = r.review(self.manager, "lua51")
        self.manager.set_config(r.EXAMPLES[-1], "notice_count", "7", "default")
        second, payload = r.review(self.manager, "lua51")
        self.assertNotEqual(first["approval_sha256"], second["approval_sha256"])
        self.assertEqual(payload["packages"][1]["config"]["notice_count"], 7)
        with patch.object(r.subprocess, "run") as run, self.assertRaisesRegex(r.PlanError, "Approval digest"):
            r.execute_snapshot(payload, first["approval_sha256"])
        run.assert_not_called()

    def test_source_changes_require_new_approval(self):
        first, _ = r.review(self.manager, "lua51")
        path = self.manager.packages.mods / r.EXAMPLES[-1] / "main.lua"
        path.write_text("return {on_load=function() end}", encoding="utf-8")
        new, _ = r.review(self.manager, "lua51")
        self.assertNotEqual(first["approval_sha256"], new["approval_sha256"])

    def test_disabled_profiles_do_not_execute(self):
        self.manager.request(r.EXAMPLES[-1], False, "default")
        with self.assertRaisesRegex(r.PlanError, "Select between"):
            r.review(self.manager, "lua51")

    def test_binary_and_oversized_entrypoints_refused(self):
        path = self.manager.packages.mods / r.EXAMPLES[-1] / "main.lua"
        for content in (b"\x1bLua", b"return {}\0", b"a" * (r.MAX_SOURCE+1)):
            path.write_bytes(content)
            with self.assertRaises(r.PlanError):
                r.review(self.manager, "lua51")

    def test_config_with_null_or_unsafe_integer_refused(self):
        for value in ("null", str(2**53)):
            self.manager.set_config(r.EXAMPLES[-1], "extra", value, "default")
            with self.assertRaises(r.PlanError):
                r.review(self.manager, "lua51")

    def test_child_timeout_is_reported(self):
        report, data = r.review(self.manager, "lua51")
        with patch.object(r.subprocess, "run", side_effect=subprocess.TimeoutExpired("worker", 20)):
            with self.assertRaisesRegex(r.PlanError, "timed out"):
                r.execute_snapshot(data, report["approval_sha256"])

    def test_invalid_child_receipt_is_rejected(self):
        report, data = r.review(self.manager, "lua51")
        with patch.object(r.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "{}", "")):
            with self.assertRaisesRegex(r.PlanError, "inconsistent"):
                r.execute_snapshot(data, report["approval_sha256"])

    @unittest.skipUnless(importlib.util.find_spec("lupa"), "Optional Lua development dependency")
    def test_actual_execution_both_interpreters(self):
        self.manager.set_config(r.EXAMPLES[-1], "notice_count", "7", "default")
        for engine in ("lua51", "luajit21"):
            with self.subTest(engine=engine):
                report, data = r.review(self.manager, engine)
                result = r.execute_snapshot(data, report["approval_sha256"])
                self.assertEqual(result["status"], "package_execution_passed", result)
                self.assertEqual([p["status"] for p in result["plugins"]], ["stopped", "stopped"])
                self.assertEqual([e["message"] for e in result["logs"]],
                                 ["Core loaded", "Hello loaded", "Core received session.started",
                                  "Wave 1: 7 notices", "test_token quantity 2",
                                  "Hello unloaded", "Core unloaded"])
                self.assertFalse(result["game_loaded"])
                self.assertFalse(result["runtime_allowed"])

    @unittest.skipUnless(importlib.util.find_spec("lupa"), "Optional Lua development dependency")
    def test_syntax_failure_blocks_dependent_before_top_level_execution(self):
        path = self.manager.packages.mods / r.EXAMPLES[0] / "main.lua"
        path.write_text("not valid Lua!", encoding="utf-8")
        path = self.manager.packages.mods / r.EXAMPLES[1] / "main.lua"
        path.write_text('error("dependent must not execute")', encoding="utf-8")
        report, data = r.review(self.manager, "luajit21")
        result = r.execute_snapshot(data, report["approval_sha256"])
        self.assertEqual(result["status"], "package_execution_failed")
        self.assertEqual([p["status"] for p in result["plugins"]], ["failed", "blocked"])
        self.assertFalse(any("dependent must not execute" in e["message"] for e in result["logs"]))

    @unittest.skipUnless(importlib.util.find_spec("lupa"), "Optional Lua development dependency")
    def test_package_environment_does_not_provide_os_game_or_python(self):
        path = self.manager.packages.mods / r.EXAMPLES[-1] / "main.lua"
        path.write_text("""
            assert(os == nil and io == nil and debug == nil and package == nil)
            assert(require == nil and love == nil and python == nil and _G == nil)
            assert(loadstring == nil and getfenv == nil and setfenv == nil)
            return {on_load=function(api) assert(api.mode == "standalone") end}
            """, encoding="utf-8")
        report, data = r.review(self.manager, "luajit21")
        result = r.execute_snapshot(data, report["approval_sha256"])
        self.assertEqual(result["status"], "package_execution_passed", result)


if __name__ == "__main__":
    unittest.main()
