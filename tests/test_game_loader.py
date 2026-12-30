"""Test the two interpreter paths and the distinction from game startup."""
import importlib.util
import json
from pathlib import Path
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch

from src.runtime import game_loader_test as loader


class GameLoaderTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("lupa"), "Lua test dependency")
    def test_both_engines_exercise_exact_loader(self):
        from lupa import lua51, luajit21
        text, sha = loader.test_chunk()
        self.assertEqual(len(sha), 64)
        for engine in lua51, luajit21:
            with self.subTest(engine=engine.__name__):
                lua = engine.LuaRuntime(register_eval=False, register_builtins=False)
                lua.execute(text)

    def test_different_build_or_changed_files_never_run_an_interpreter(self):
        for status, build in (("unknown_build", "500"), ("fingerprint_mismatch", loader.BUILD),
                              ("baseline_match", "1234")):
            with patch.object(loader.abi_probe, "platform_supported", return_value=True), \
                 patch.object(loader.check, "inspect", return_value={"status":status,"build_id":build}), \
                 patch.object(loader.subprocess, "run") as start:
                result = loader.run(Path(__file__))
                self.assertEqual(result["status"], "installation_needs_review")
                self.assertIs(result["in_game_execution_verified"], False)
                start.assert_not_called()

    def test_library_replacement_during_setup_is_blocked(self):
        baseline = {"build_id":loader.BUILD,"fingerprints":{"lua51.dll":"original"}}
        with patch.object(loader.abi_probe, "preflight", return_value=(baseline,Path(__file__))), \
             patch.object(loader.ctypes, "CDLL") as load:
            with self.assertRaisesRegex(ValueError, "library changed"):
                loader.native_worker(Path(__file__))
            load.assert_not_called()

    def test_native_worker_uses_the_loader_and_rechecks_the_build(self):
        dll=Path(__file__)
        base={"build_id":loader.BUILD,"status":"baseline_match",
              "fingerprints":{"lua51.dll":loader.check.sha256_file(dll)}}
        report={"lua_version":"Lua 5.1","jit_version":"LuaJIT test","stack_balanced":True}
        with patch.object(loader.abi_probe, "preflight", return_value=(base,dll)) as check, \
             patch.object(loader.abi_probe, "execute_diagnostic",return_value=report) as run, \
             patch.object(loader.ctypes, "CDLL") as load:
            result=loader.native_worker(dll)
            self.assertEqual(check.call_count,2)
            load.assert_called_once_with(str(dll),winmode=loader.abi_probe.LOAD_LIBRARY_SEARCH_SYSTEM32)
            self.assertIn(b"Loader.start",run.call_args.args[1])
            self.assertEqual(result["steam_game_loader"],"no_verified_startup_call")
            self.assertFalse(result["in_game_execution_verified"])

    def test_native_child_cannot_claim_live_success(self):
        report=loader.result("installed_lua_independent","0"*64)
        report.update(build_id=loader.BUILD,stack_balanced=True)
        with patch.object(loader.abi_probe, "platform_supported",return_value=True), \
             patch.object(loader.check,"inspect",return_value={"status":"baseline_match","build_id":loader.BUILD}), \
             patch.object(loader.subprocess,"run") as run:
            run.return_value=CompletedProcess([],0,json.dumps(report).encode())
            self.assertEqual(loader.run(Path(__file__)),report)
            self.assertIn("-I",run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs["timeout"],90)
            for key in ("in_game_execution_verified","runtime_allowed","game_launched","game_process_attached"):
                run.return_value=CompletedProcess([],0,json.dumps({**report,key:True}).encode())
                with self.assertRaisesRegex(ValueError,"Incomplete"):
                    loader.run(Path(__file__))
            run.return_value=CompletedProcess([],1,b"")
            with self.assertRaisesRegex(ValueError,"No usable"):
                loader.run(Path(__file__))
