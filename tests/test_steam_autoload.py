"""Persistent startup lifecycle, with synthetic game files and no Steam."""
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import json
import unittest
from unittest.mock import patch
from src.compatibility import check
from src.manager import steam_autoload as auto
from src.manager.controller import Manager
from src.runtime.game_export import add_cheats, add_starter
from src.runtime.package_runner import review

DLL = b"fixture lovely dll"


class SteamAutoloadTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.game = self.root / "steamapps/common/Slotbound"
        self.game.mkdir(parents=True)
        self.manifest = self.root / "steamapps/appmanifest_4459590.acf"
        self.manifest.write_text('"appid" "4459590"\n"buildid" "27477013"\n')
        self.base = dict(status="baseline_match", build_id="27477013", game_directory=str(self.game),
                         fingerprints={})
        for name in check.REQUIRED_FILES:
            (self.game / name).write_bytes(name.encode())
            self.base["fingerprints"][name] = sha256(name.encode()).hexdigest()
        self.manager = Manager(self.root / "state")
        add_starter(self.manager)
        self.env = patch.dict(os.environ, {"APPDATA":str(self.root/"appdata"), "LOVELY_MOD_DIR":""})
        self.env.start()
        self.addCleanup(self.env.stop)
        from tools import prepare_retail
        for p in (patch.object(auto, "is_windows", return_value=True),
                  patch.object(auto, "game_closed", return_value=True),
                  patch.object(auto, "install_lock", side_effect=lambda *a: nullcontext()),
                  patch.object(auto, "DLL_SHA", sha256(DLL).hexdigest()),
                  patch.object(auto, "_archive_dll", return_value=DLL),
                  patch.object(check, "inspect", return_value=self.base),
                  patch.object(prepare_retail, "review_profile", side_effect=self.review)):
            p.start()
            self.addCleanup(p.stop)
        self.service = auto.SteamAutoload(self.manager.root)
        self.dll = self.game / "winmm.dll"
        self.target = auto.mods_directory() / "SBSE"

    def review(self, state=None, manifest=None):
        summary, payload = review(self.manager, "luajit21")
        summary.update(mode="retail", build_id="27477013", manifest=str(self.manifest))
        return summary, payload

    def enable(self):
        return self.service.enable(self.review()[0])

    def test_enable_update_disable_and_reopen(self):
        self.assertEqual(self.service.status()["status"], "Not installed")
        result = self.enable()
        self.assertEqual(result["status"], "Installed (effect-blocked)")
        self.assertEqual(self.dll.read_bytes(), DLL)
        self.assertFalse(result["effects_allowed"])
        self.assertIn(b"guard_refused", (self.target/"observer.lua").read_bytes())
        self.assertIn(b'["allow_effects"]=false', (self.target/"observer.lua").read_bytes())
        self.assertEqual(auto.SteamAutoload(self.manager.root).status(), result)
        self.service.evidence.write_text(f'{result["token"]} guard_ok 0\n{result["token"]} frame 0\n{result["token"]} shutdown 0\n')
        self.assertIn("shutdown observed",self.service.status()["latest"])
        add_cheats(self.manager)
        second = self.enable()
        self.assertNotEqual(second["token"], result["token"])
        self.assertEqual(len(second["packages"]),2)
        self.assertEqual(second["latest"],"No startup evidence yet")
        self.service.disable()
        self.assertFalse(self.dll.exists())
        self.assertFalse(self.target.exists())
        self.assertEqual(self.service.status()["status"],"Not installed")
        self.assertEqual(len(self.review()[0]["packages"]),2)

    def test_refuses_foreign_loader_and_mods(self):
        self.dll.write_bytes(DLL)  # even identical digest without ownership
        with self.assertRaisesRegex(ValueError,"Another mod loader"):
            self.enable()
        self.assertEqual(self.dll.read_bytes(),DLL)
        self.dll.unlink()
        self.target.mkdir(parents=True)
        (self.target/"other.lua").write_text("unrelated")
        with self.assertRaisesRegex(ValueError,"other mods|unowned"):
            self.enable()
        self.assertTrue((self.target/"other.lua").exists())

    def test_changed_loader_not_removed(self):
        self.enable()
        self.dll.write_bytes(b"foreign bytes")
        with self.assertRaisesRegex(ValueError,"changed"):
            self.service.disable()
        self.assertEqual(self.dll.read_bytes(),b"foreign bytes")
        self.assertTrue(self.service.owner.exists())

    def test_disable_loader_preserves_changed_snapshot(self):
        self.enable()
        (self.target/"observer.lua").write_text("not approved")
        with self.assertRaisesRegex(ValueError,"changed"):
            self.service.disable()
        self.assertFalse(self.dll.exists())
        self.assertEqual((self.target/"observer.lua").read_text(),"not approved")
        self.assertTrue(self.service.owner.exists())

    def test_interrupted_publication_recoverable(self):
        with patch.object(auto.os, "link", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(OSError,"interrupted"):
                self.enable()
        self.assertTrue(self.service.owner.exists())
        self.assertFalse(self.dll.exists())
        self.assertTrue(self.target.exists())
        self.service.disable()
        self.assertFalse(self.target.exists())
        self.assertFalse(self.service.owner.exists())

    def test_stale_approval(self):
        old = self.review()[0]
        add_cheats(self.manager)
        with self.assertRaisesRegex(ValueError,"Profile changed"):
            self.service.enable(old)
        self.assertFalse(self.dll.exists())

    def test_running_and_build_mismatch_refused(self):
        with patch.object(auto,"game_closed",return_value=False):
            with self.assertRaisesRegex(ValueError,"Close Slotbound"):
                self.enable()
        with patch.object(check,"inspect",return_value={**self.base,"status":"unknown_build"}):
            with self.assertRaisesRegex(ValueError,"reviewed Steam build"):
                self.enable()
        self.assertFalse(self.dll.exists())

    def test_override_refused_but_can_disable(self):
        self.enable()
        with patch.dict(os.environ,{"LOVELY_MOD_DIR":str(self.root/"elsewhere")}):
            with self.assertRaisesRegex(ValueError,"LOVELY_MOD_DIR"):
                self.enable()
            self.service.disable()
        self.assertFalse(self.dll.exists())

    def test_local_cheats_require_confirmation_package_and_backup(self):
        saves=self.root/"appdata/Slotbound_full"
        saves.mkdir(parents=True)
        data=saves/"save_fallback.dat"
        data.write_bytes(b"normal save fixture")
        with self.assertRaisesRegex(ValueError,"approval"):
            self.service.enable(self.review()[0],direct_save_dir=saves)
        with self.assertRaisesRegex(ValueError,"SBSE Cheats"):
            self.service.enable(self.review()[0],direct_save_dir=saves,confirm_local=True)
        add_cheats(self.manager)
        result=self.service.enable(self.review()[0],direct_save_dir=saves,confirm_local=True)
        self.assertTrue(result["effects_allowed"])
        self.assertEqual(result["mode"],"direct-local-cheats")
        self.assertEqual(result["direct_save_dir"],str(saves.resolve()))
        self.assertIn("initially off",result["status"])
        from src.core.save_backup import SaveBackups
        verified=SaveBackups(self.manager.root).verify(result["save_backup"])
        self.assertEqual(verified["files"]["save_fallback.dat"]["sha256"],sha256(data.read_bytes()).hexdigest())
        self.assertIn(b'["direct_cheats"]=true',(self.target/"observer.lua").read_bytes())
        self.assertIn(b'["isolated"]=false',(self.target/"observer.lua").read_bytes())
        self.assertEqual(data.read_bytes(),b"normal save fixture")
        # Default button reverts to observation and retains the verified backup.
        normal=self.enable()
        self.assertFalse(normal["effects_allowed"])
        self.assertNotIn(b'["direct_cheats"]=true',(self.target/"observer.lua").read_bytes())
        SaveBackups(self.manager.root).verify(result["save_backup"])
        self.service.disable()

    def test_preview5_owner_record_is_upgradeable(self):
        self.enable()
        owner=json.loads(self.service.owner.read_text())
        owner.pop("mode",None)
        self.service.owner.write_text(json.dumps(owner))
        self.assertEqual(self.service.status()["status"],"Installed (effect-blocked)")
        add_cheats(self.manager)
        saves=self.root/"appdata/Slotbound_full";saves.mkdir(parents=True)
        (saves/"save_fallback.dat").write_bytes(b"save")
        upgraded=self.service.enable(self.review()[0],direct_save_dir=saves,confirm_local=True)
        self.assertTrue(upgraded["effects_allowed"])
        self.service.disable()

    def test_local_missing_save_refused(self):
        add_cheats(self.manager)
        with self.assertRaisesRegex(ValueError,"save_fallback.dat"):
            self.service.enable(self.review()[0],direct_save_dir=self.root/"missing",confirm_local=True)
        self.assertFalse(self.dll.exists())

    def test_guard_checks_every_reviewed_file_and_fails_closed(self):
        # Exercise the actual Lua preamble under CI's Lua 5.1 and LuaJIT.
        tested = 0
        for engine in ("lua51","luajit21"):
            try:
                lua = __import__("lupa."+engine,fromlist=["LuaRuntime"]).LuaRuntime(encoding=None)
            except ImportError:
                continue
            tested += 1
            result = self.enable()
            observer = (self.target/"observer.lua").read_bytes()
            preamble = observer.split(b"-- SBSE retail observation adapter",1)[0]
            g = lua.globals()
            g.exe = str(self.game/"Slotbound.exe").encode()
            calls = []
            def digest(alg,data):
                self.assertEqual(alg,b"sha256")
                calls.append(data)
                return sha256(data).digest()
            g.hash_fixture = digest
            lua.execute(b'love={filesystem={getExecutablePath=function() return exe end},data={hash=function(a,b) return hash_fixture(a,b) end}}')
            lua.execute(preamble)
            self.assertEqual(len(calls),len(check.REQUIRED_FILES))
            self.assertIn("guard_ok",self.service.evidence.read_text())
            (self.game/"Slotbound.dat").write_bytes(b"bad bytes")
            self.assertFalse(lua.execute(preamble))
            self.assertIn("guard_refused",self.service.evidence.read_text())
            (self.game/"Slotbound.dat").write_bytes(b"Slotbound.dat")
            self.service.disable()
        if not tested:
            self.skipTest("Lupa not installed; Windows CI runs both Lua engines")


if __name__=="__main__":
    unittest.main()
