import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch

from tools import prepare_retail as retail


class RetailTrialTests(unittest.TestCase):
    def test_lovely_manifest(self):
        m = tomllib.loads((retail.SDK / "lovely.toml").read_text())
        self.assertEqual(m["patches"][0]["module"]["source"], "observer.lua")
        pattern = m["patches"][1]["pattern"]
        self.assertEqual(pattern["target"], '=[love "boot.lua"]')
        self.assertEqual(pattern["times"], 1)
        self.assertEqual(pattern["position"], "before")

    def test_preflight_and_stage(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            game, stage = base/"game", base/"stage"
            game.mkdir(); stage.mkdir()
            manifest = base/"appmanifest_4459590.acf"
            baseline = {"status":"baseline_match", "build_id":retail.BUILD,
                        "game_directory":str(game),"reason":""}
            with patch.object(retail.check, "inspect", return_value=baseline):
                result = retail.prepare(stage, manifest)
                self.assertFalse(result["effects_allowed"])
                self.assertFalse(result["in_game_execution_verified"])
                self.assertFalse((game/"winmm.dll").exists())
                self.assertEqual(json.loads((stage/"prepared.json").read_text()), result)
                self.assertTrue((stage/"mods/SBSE/observer.lua").is_file())
                with self.assertRaisesRegex(ValueError,"empty"):
                    retail.prepare(stage, manifest)
                (game/"winmm.dll").touch()
                fresh = base/"fresh";fresh.mkdir()
                with self.assertRaisesRegex(ValueError,"Existing"):
                    retail.prepare(fresh, manifest)
                self.assertFalse(list(fresh.iterdir()))
            with patch.object(retail.check, "inspect", return_value={**baseline,
                              "status":"fingerprint_mismatch","reason":"changed"}):
                with self.assertRaisesRegex(ValueError,"changed"):
                    retail.prepare(fresh, manifest)

    def test_fixture_on_lua51_and_luajit(self):
        if not importlib.util.find_spec("lupa"):
            self.skipTest("Install the pinned Lua test dependency")
        from lupa import lua51, luajit21
        for engine in (lua51, luajit21):
            with self.subTest(engine=engine.__name__), TemporaryDirectory() as temp:
                evidence = Path(temp)/"receipt.txt"
                body = retail.build_observer("fixture",evidence)
                vm = engine.LuaRuntime(register_eval=False,register_builtins=False)
                fixture = vm.execute((retail.ROOT/"tests/lua/test_retail_observer.lua").read_bytes())
                self.assertTrue(fixture(body,str(evidence)))


if __name__ == "__main__":
    unittest.main()
