import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib
import unittest
import zipfile
from unittest.mock import patch

from tools import prepare_retail as retail


def multi_profile(root):
    from src.manager.controller import Manager
    from src.runtime.game_export import add_starter, add_metrics
    from src.runtime.package_runner import review
    manager=Manager(root/"state")
    add_starter(manager);add_metrics(manager)
    manifest={"schema_version":1,"id":"fixture.dependent","name":"Fixture dependent",
              "version":"1.0.0","entrypoint":"main.lua","requires_sbse":">=0.1.0 <1.0.0",
              "requires":{"sbse.provisions":"*"}}
    archive=root/"dependent.zip"
    with zipfile.ZipFile(archive,"x") as z:
        z.writestr("fixture.dependent/mod.json",json.dumps(manifest))
        z.writestr("fixture.dependent/main.lua",'return {on_load=function(api) api.panel("Dependent","Active") end}')
    manager.install(archive)
    manager.request("fixture.dependent",True,"default")
    summary,payload=review(manager,"luajit21")
    assert summary["load_order"][0]=="sbse.provisions"
    return summary,payload


def extended_profile(root):
    from src.manager.controller import Manager
    from src.runtime.game_export import add_quartermaster
    from src.runtime.package_runner import review
    manager=Manager(root/"state")
    add_quartermaster(manager)
    manifest={"schema_version":1,"id":"fixture.audit","name":"Fixture audit",
              "version":"1.0.0","entrypoint":"main.lua","requires_sbse":">=0.1.0 <1.0.0",
              "requires":{"sbse.quartermaster":"*"}}
    script="""
return {on_load=function(api)
    local changes,rosters,used,available,missing=0,0,0,0,0
    local caps=api.get_capabilities()
    assert(caps.contract==2 and caps.effects.grant_coins.maximum==100)
    api.subscribe("run.started",function()
        assert(api.get_resources().coins==100 and api.get_run_stats().active)
        local r=api.get_resources();r.coins=999
        assert(api.get_resources().coins==100)
    end)
    api.subscribe("resources.changed",function(event)
        for _,c in ipairs(event.changes) do
            if c.name=="coins" then assert(c.delta==-10 or c.delta==50);changes=changes+1 end
            if c.name=="essence" and c.available then available=available+1 end
            if c.name=="essence" and not c.available then missing=missing+1 end
        end
    end)
    api.subscribe("allies.changed",function(event)
        if event.available then
            local a=api.get_allies()
            assert(a.total==1 and a.living==1 and a.wounded==1)
            local hp=a.units[1].hp;a.units[1].hp=500
            assert(api.get_allies().units[1].hp==hp)
            rosters=rosters+1
        end
    end)
    api.subscribe("item.used",function(event)
        assert(event.owner=="sbse.quartermaster" and (event.amount==50 or event.amount==2))
        used=used+1
    end)
    api.subscribe("run.ended",function(event)
        assert(event.stats.spins==5 and event.stats.waves==1 and event.stats.used==used)
        assert(available==1 and missing==1 and rosters==2)
        if caps.effect_session then assert(used==2 and changes==4)
        else assert(used==0 and changes==3) end
    end)
end}
"""
    archive=root/"audit.zip"
    with zipfile.ZipFile(archive,"x") as z:
        z.writestr("fixture.audit/mod.json",json.dumps(manifest))
        z.writestr("fixture.audit/main.lua",script)
    manager.install(archive)
    manager.request("fixture.audit",True,"default")
    summary,payload=review(manager,"luajit21")
    assert summary["load_order"]==["sbse.quartermaster","fixture.audit"]
    return summary,payload


def cheat_profile(root):
    from src.manager.controller import Manager
    from src.runtime.game_export import add_cheats
    from src.runtime.package_runner import review
    manager=Manager(root/"state")
    add_cheats(manager)
    return review(manager,"luajit21")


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

    def test_profile_requires_exact_approval(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            game, stage = base/"game", base/"stage"
            game.mkdir();stage.mkdir()
            manifest = base/"manifest"
            baseline = {"status":"baseline_match", "build_id":retail.BUILD,
                        "game_directory":str(game), "reason":""}
            packages = [{"id":"example.one","version":"1.0.0"}]
            summary = {"profile":"Test", "packages":packages,"approval_sha256":"a"*64}
            payload = {"packages":[{"id":"example.one","requires":[],"config":{},
                                    "source":"return {on_load=function() end}"}]}
            with patch.object(retail.check,"inspect",return_value=baseline), \
                 patch.object(retail,"review_profile",return_value=(summary,payload)):
                with self.assertRaisesRegex(ValueError,"approval"):
                    retail.prepare(stage,manifest,profile=True,expect="wrong")
                self.assertFalse(list(stage.iterdir()))
                result = retail.prepare(stage,manifest,profile=True,expect="a"*64)
                self.assertEqual(result["profile_name"],"Test")
                self.assertEqual(result["packages"],packages)
                self.assertIn(b"example.one",(stage/"mods/SBSE/observer.lua").read_bytes())

    def test_isolation_requires_proof_for_effects(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            game, stage, save = base/"game", base/"stage", base/"stock"
            game.mkdir();stage.mkdir();save.mkdir()
            (save/"save_fallback.dat").write_bytes(b"original")
            baseline = {"status":"baseline_match", "build_id":retail.BUILD,
                        "game_directory":str(game),"reason":""}
            with patch.object(retail.check,"inspect",return_value=baseline), \
                 patch.object(retail,"game_closed",return_value=True):
                with self.assertRaisesRegex(ValueError,"proof"):
                    retail.prepare(stage,base/"manifest",enable_effects=True)
                self.assertFalse(list(stage.iterdir()))
                result = retail.prepare(stage,base/"manifest",isolate=True,confirm_offline=True,
                                        save_dir=save,state_dir=base/"state")
                self.assertTrue(result["isolation_requested"])
                self.assertFalse(result["effects_allowed"])
                self.assertEqual((save/"save_fallback.dat").read_bytes(),b"original")
                self.assertFalse(Path(result["isolated_save_dir"]).exists())
                manifest = tomllib.loads((stage/"mods/SBSE/lovely.toml").read_text())
                self.assertEqual(manifest["patches"][-1]["pattern"]["pattern"],"function love.init()")
                with self.assertRaises(OSError):
                    retail.verify_proof(stage)
                token = result["token"]
                events = ("boot","isolation_ready","ready","frame","menu_open","menu_draw","menu_close",
                          "wave","spin","spin","spin","trace_update_hook_missing","trace_draw_hook_missing",
                          "trace_fallback_active_samples","isolation_shutdown","shutdown")
                count = 0
                lines = []
                for event in events:
                    if event == "spin":
                        count += 1
                    lines.append(f"{token} {event} {count if event=='spin' else int(event=='wave')}")
                lines.insert(2,f"{token} packages_active 1")
                lines.insert(3,f"{token} packages_loaded 1")
                (stage/"evidence.txt").write_text("\n".join(lines)+"\n")
                from tools.retail_receipt import report
                receipt=report(stage,True,"removed",managed=True)
                receipt["save_audit"]={"status":"unchanged"}
                (stage/"receipt.json").write_text(json.dumps(receipt))
                retail.verify_proof(stage)
                wrong=base/"wrong";wrong.mkdir();(wrong/"save_fallback.dat").write_bytes(b"other")
                second = base/"second";second.mkdir()
                with self.assertRaisesRegex(ValueError,"same verified"):
                    retail.prepare(second,base/"manifest",isolate=True,confirm_offline=True,save_dir=wrong,
                                   state_dir=base/"state",enable_effects=True,isolation_proof=stage)
                new = retail.prepare(second,base/"manifest",isolate=True,confirm_offline=True,
                                     save_dir=save,state_dir=base/"state",enable_effects=True,
                                     isolation_proof=stage)
                self.assertTrue(new["effects_allowed"])
                self.assertNotEqual(new["identity"],result["identity"])
                receipt["save_audit"]={"status":"changed"}
                (stage/"receipt.json").write_text(json.dumps(receipt))
                with self.assertRaisesRegex(ValueError,"successful"):
                    retail.verify_proof(stage)

    def test_installed_multiple_game_mod_plan(self):
        with TemporaryDirectory() as folder:
            summary,payload=multi_profile(Path(folder))
            self.assertEqual(set(summary["load_order"]),{"sbse.provisions","sbse.run-metrics","fixture.dependent"})
            self.assertEqual(payload["packages"][0]["id"],"sbse.provisions")
            self.assertTrue(all(p["source"] for p in payload["packages"]))

    def test_extended_item_example_profile(self):
        with TemporaryDirectory() as folder:
            summary,payload=extended_profile(Path(folder))
            self.assertEqual(summary["load_order"],["sbse.quartermaster","fixture.audit"])
            self.assertIn("grant_coins",payload["packages"][0]["source"])

    def test_cheat_profile_is_explicit_and_configurable(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            summary,payload=cheat_profile(root)
            self.assertEqual(summary["load_order"],["sbse.cheats"])
            self.assertEqual(payload["packages"][0]["config"]["coin_floor"],500)
            self.assertIn("register_cheat",payload["packages"][0]["source"])
            from src.manager.controller import Manager
            m=Manager(root/"state")
            m.set_config("sbse.cheats","coin_floor","900","default")
            from src.runtime.package_runner import review
            _,changed=review(m,"luajit21")
            self.assertEqual(changed["packages"][0]["config"]["coin_floor"],900)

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
                isolated = Path(temp)/"isolated.txt"
                body = retail.build_observer("fixture",isolated,isolated=True,allow_effects=True)
                self.assertTrue(fixture(body,str(isolated),True))
                recovery = Path(temp)/"recovery.txt"
                recovery_fixture = vm.execute((retail.ROOT/"tests/lua/test_retail_recovery.lua").read_bytes())
                self.assertTrue(recovery_fixture(retail.build_observer("fixture",recovery),str(recovery)))
                multi_root=Path(temp)/"multi";multi_root.mkdir()
                summary,payload=multi_profile(multi_root)
                multi_evidence=multi_root/"receipt.txt"
                multi_body=retail.build_observer("fixture",multi_evidence,payload["packages"],
                                                profile=summary["profile"],starter=False)
                profile_fixture=vm.execute((retail.ROOT/"tests/lua/test_retail_profiles.lua").read_bytes())
                self.assertTrue(profile_fixture(multi_body,str(multi_evidence)))
                ext_root=Path(temp)/"extended";ext_root.mkdir()
                summary,payload=extended_profile(ext_root)
                ext=vm.execute((retail.ROOT/"tests/lua/test_retail_extended_api.lua").read_bytes())
                for allow in (False,True):
                    ev=ext_root/("effects.txt" if allow else "observe.txt")
                    bundle=retail.build_observer("fixture",ev,payload["packages"],profile=summary["profile"],
                                                starter=False,isolated=allow,allow_effects=allow)
                    self.assertTrue(ext(bundle,str(ev),allow))
                cheat_root=Path(temp)/"cheats";cheat_root.mkdir()
                summary,payload=cheat_profile(cheat_root)
                cheat=vm.execute((retail.ROOT/"tests/lua/test_retail_cheats.lua").read_bytes())
                for allow in (False,True):
                    ev=cheat_root/("effects.txt" if allow else "observe.txt")
                    bundle=retail.build_observer("fixture",ev,payload["packages"],profile=summary["profile"],
                                                starter=False,isolated=allow,allow_effects=allow)
                    self.assertTrue(cheat(bundle,str(ev),allow))
                direct_root=Path(temp)/"direct";direct_root.mkdir()
                from src.manager.controller import Manager
                from src.runtime.game_export import add_cheats,add_starter
                from src.runtime.package_runner import review
                manager=Manager(direct_root/"state");add_cheats(manager);add_starter(manager)
                summary,payload=review(manager,"luajit21")
                ev=direct_root/"receipt.txt";approved=direct_root/"normal-save"
                direct_bundle=retail.build_observer("fixture",ev,payload["packages"],
                    profile=summary["profile"],starter=False,direct_save_dir=approved)
                direct_fixture=vm.execute((retail.ROOT/"tests/lua/test_retail_direct_cheats.lua").read_bytes())
                self.assertTrue(direct_fixture(direct_bundle,str(ev),str(approved)))
                effects = vm.execute((retail.ROOT/"tests/lua/test_retail_effects.lua").read_bytes())
                self.assertTrue(effects((retail.SDK/"observer.lua").read_bytes(),
                                        (retail.SDK/"isolation.lua").read_bytes()))


if __name__ == "__main__":
    unittest.main()
