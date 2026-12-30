"""The addon is tested from its shipped text without opening a game or save."""
import hashlib
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.manager.controller import Manager
from src.runtime import game_export as export


class GameExportTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.manager = Manager(self.root / "state")
        self.destination = self.root / "sbse.lua"
        export.add_starter(self.manager)

    def test_starter_is_reproducible_and_export_is_exclusive(self):
        report, data = export.bundle(self.manager)
        self.assertEqual(report["sha256"], hashlib.sha256(data).hexdigest())
        export.add_starter(self.manager)
        self.assertEqual((report, data), export.bundle(self.manager))
        export.write(self.manager, self.destination, report["sha256"])
        self.assertEqual(self.destination.read_bytes(), data)
        with self.assertRaises(ValueError):
            export.write(self.manager, self.destination, report["sha256"])
        self.assertEqual(self.destination.read_bytes(), data)

    def test_invalidated_review_and_modified_starter(self):
        report, _ = export.bundle(self.manager)
        self.manager.set_config(export.STARTER, "interval", "4", "default")
        with self.assertRaisesRegex(ValueError, "changed"):
            export.write(self.manager, self.destination, report["sha256"])
        (self.manager.packages.mods / export.STARTER / "main.lua").write_text("return {}")
        with self.assertRaisesRegex(ValueError, "differs"):
            export.add_starter(self.manager)
        self.assertFalse(self.destination.exists())

    def test_refuses_game_saves_and_store(self):
        report, _ = export.bundle(self.manager)
        for folder in (self.root / "Slotbound_full", self.root / "install", self.manager.root):
            folder.mkdir(exist_ok=True)
            if folder.name=="install":
                (folder/"Slotbound.dat").touch()
            with self.assertRaises(ValueError):
                export.write(self.manager, folder / "sbse.lua", report["sha256"])
            self.assertFalse((folder/"sbse.lua").exists())

    def run_scenario(self, name):
        if not importlib.util.find_spec("lupa"):
            self.skipTest("Install the Lua test dependency")
        from lupa import lua51, luajit21
        _, source = export.bundle(self.manager)
        for engine in (lua51, luajit21):
            with self.subTest(engine=engine.__name__):
                vm = engine.LuaRuntime(register_eval=False, register_builtins=False)
                test = vm.execute((export.ROOT / "tests/lua/test_game_addon.lua").read_bytes())
                descriptor = vm.execute(source)
                self.assertEqual(descriptor.id, "sbse")
                self.assertEqual(descriptor.api, 1)
                self.assertTrue(test(descriptor, name))

    def test_v1_events_actions_and_hud(self):
        self.run_scenario("v1")

    def test_callback_pause_input_quit_veto_and_uninstall(self):
        self.run_scenario("install")

    def test_source_build_f10_menu_inventory_and_effects(self):
        self.run_scenario("source")

    def test_untrusted_source_is_data_until_load_and_errors_isolate(self):
        (self.manager.packages.mods / export.STARTER / "main.lua").write_text(
            '"]]} end)() error("must not be evaluated during export") --', encoding="utf-8")
        self.run_scenario("broken")

    def test_literal_round_trip(self):
        if not importlib.util.find_spec("lupa"):
            self.skipTest("Install the Lua test dependency")
        from lupa import lua51, luajit21
        value = '設定\r\n"\\003\0' + '456\x1b\x7f'
        for module in (lua51, luajit21):
            lua = module.LuaRuntime()
            self.assertEqual(lua.eval(export.literal(value)), value)
