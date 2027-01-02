import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from src.manager import retail_runs
from tools.retail_receipt import report


class ManagedRetailTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)/"state"
        self.state.mkdir()
        self.runs = retail_runs.RetailRuns(self.state)
        self.review = {"mode":"retail","build_id":"27477013","profile":"default",
                       "approval_sha256":"a"*64,"manifest":str(self.state/"manifest.acf")}

    def start(self):
        process = MagicMock()
        process.poll.return_value = None
        with patch.object(retail_runs,"is_windows",return_value=True), \
             patch.object(retail_runs.subprocess,"Popen",return_value=process) as popen:
            run_id = self.runs.start(self.review,state=self.state)
            argv = popen.call_args.args[0]
            self.assertIn("-Managed",argv)
            self.assertIn("-StageDirectory",argv)
            self.assertNotIn("-EnableEffects",argv)
            self.assertEqual(argv[argv.index("-ApprovalSha256")+1],"a"*64)
            self.assertEqual(popen.call_args.kwargs["stdin"],retail_runs.subprocess.DEVNULL)
            with self.assertRaisesRegex(ValueError,"already running"):
                self.runs.start(self.review,state=self.state)
        return run_id,process

    def test_managed_lifecycle_without_forced_gameplay(self):
        run_id, process = self.start()
        folder = self.runs.path(run_id)
        stage = folder/"stage"
        self.assertFalse(list(stage.iterdir()))
        self.assertEqual(self.runs.inspect(run_id)["status"],"Preparing / launching")
        token="b"*32
        (stage/"prepared.json").write_text(json.dumps({
            "status":"prepared","build_id":"27477013","token":token,"effects_allowed":False,
            "isolation_requested":False,"approval_sha256":"a"*64,"profile_name":"default"}))
        evidence=stage/"evidence.txt"
        evidence.write_text("\n".join(f"{token} {n}" for n in ["boot 0","packages_active 2",
                            "packages_loaded 2","ready 0","frame 0"])+"\n")
        self.assertEqual(self.runs.inspect(run_id)["status"],"Native Lua running")
        with evidence.open("a") as stream:
            stream.write(f"{token} shutdown 0\n")
        result=report(stage,True,"removed",managed=True)
        self.assertTrue(result["session_completed"])
        self.assertEqual(result["status"],"retail_session_completed")
        self.assertFalse(result["gameplay_observation_threshold_met"])
        (stage/"receipt.json").write_text(json.dumps(result))
        process.poll.return_value=0
        self.runs.poll()
        self.assertEqual(self.runs.history()[0]["status"],"Completed")
        self.assertEqual(self.runs.inspect(run_id)["exit_code"],0)
        restarted=retail_runs.RetailRuns(self.state)
        self.assertEqual(restarted.history()[0]["status"],"Completed")
        process.terminate.assert_not_called()
        process.kill.assert_not_called()

    def test_preflight_failure_visible(self):
        run_id, process=self.start()
        folder=self.runs.path(run_id)
        (folder/"launcher.log").write_text("Refused preflight")
        process.poll.return_value=2
        self.runs.poll()
        self.assertEqual(self.runs.inspect(run_id)["status"],"Launch ended / review log")
        self.assertIn("Refused",self.runs.log_tail(run_id))

    def test_managed_effects_require_verified_prior_session(self):
        import hashlib
        from tools.prepare_retail import guard_digest
        run_id="c"*32
        folder=self.runs.path(run_id)
        stage=folder/"stage"
        stage.mkdir(parents=True)
        save=self.state/"stock";save.mkdir()
        (save/"save_fallback.dat").write_bytes(b"original")
        plan={"status":"prepared","build_id":"27477013","token":"b"*32,
              "effects_allowed":False,"isolation_requested":True,"offline_confirmed":True,
              "profile_name":"default","approval_sha256":"a"*64,"guard_sha256":guard_digest(),
              "save_dir":str(save),"manifest":self.review["manifest"]}
        record={"run_id":run_id,"profile":"default","build_id":"27477013",
                "approval_sha256":"a"*64,"isolated":True,"effects_requested":False}
        (folder/"launch.json").write_text(json.dumps(record))
        (stage/"prepared.json").write_text(json.dumps(plan))
        events=["boot 0","isolation_ready 0","packages_active 1","packages_loaded 1","ready 0","frame 0",
                "menu_open 0","menu_draw 0","menu_close 0","spin 1","spin 2","spin 3","wave 1",
                "trace_update_hook_missing 0","trace_draw_hook_missing 0","trace_fallback_active_samples 0",
                "isolation_shutdown 0","shutdown 0"]
        (stage/"evidence.txt").write_text("\n".join(plan["token"]+" "+e for e in events)+"\n")
        receipt=report(stage,True,"removed",managed=True)
        receipt["save_audit"]={"status":"unchanged"}
        (stage/"receipt.json").write_text(json.dumps(receipt))
        archive=self.state/"lovely.zip";archive.write_bytes(b"fixture")
        process=MagicMock();process.poll.return_value=None
        with patch.object(retail_runs,"is_windows",return_value=True), \
             patch.object(retail_runs,"ARCHIVE_SHA",hashlib.sha256(b"fixture").hexdigest()), \
             patch.object(retail_runs.subprocess,"Popen",return_value=process) as popen:
            self.runs.remember_archive(archive)
            with self.assertRaisesRegex(ValueError,"prior successful"):
                self.runs.start(self.review,state=self.state,enable_effects=True)
            with self.assertRaisesRegex(ValueError,"offline"):
                self.runs.start(self.review,state=self.state,isolate=True,enable_effects=True,proof_id=run_id)
            wrong=self.state/"wrong";wrong.mkdir()
            with self.assertRaisesRegex(ValueError,"same verified"):
                self.runs.start(self.review,state=self.state,isolate=True,confirm_offline=True,
                                enable_effects=True,proof_id=run_id,save_dir=wrong)
            record["profile"]="different"
            (folder/"launch.json").write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError,"does not match"):
                self.runs.proof(run_id)
            record["profile"]="default"
            (folder/"launch.json").write_text(json.dumps(record))
            self.assertFalse(popen.called)
            launched=self.runs.start(self.review,state=self.state,isolate=True,confirm_offline=True,
                                    enable_effects=True,proof_id=run_id,save_dir=save)
            args=popen.call_args.args[0]
            self.assertIn("-EnableEffects",args)
            self.assertEqual(args[args.index("-IsolationProof")+1],str(stage))
            self.assertTrue(retail_runs.read_json(self.runs.path(launched)/"launch.json")["effects_requested"])
            self.assertNotEqual(launched,run_id)

    def test_bad_archive_and_traversal_refused(self):
        zipfile=self.state/"fake.zip"
        zipfile.write_bytes(b"not lovely")
        with self.assertRaisesRegex(ValueError,"pinned"):
            self.runs.remember_archive(zipfile)
        with self.assertRaises(ValueError):
            self.runs.path("../outside")
        self.assertFalse(self.runs.cache.exists())

    def test_recovery_only_submits_matching_owned_session(self):
        run_id="d"*32
        stage=self.runs.path(run_id)/"stage"; stage.mkdir(parents=True)
        record={"run_id":run_id,"profile":"default","build_id":"27477013","approval_sha256":"a"*64}
        (stage.parent/"launch.json").write_text(json.dumps(record))
        plan={"token":"b"*32,"profile_name":"default","build_id":"27477013","approval_sha256":"a"*64}
        (stage/"prepared.json").write_text(json.dumps(plan))
        (stage/"loader-owned.json").write_text(json.dumps({"token":"c"*32}))
        result=MagicMock(returncode=0,stdout='{"status":"owned_loader_removed"}')
        with patch.object(retail_runs,"is_windows",return_value=True), \
             patch.object(retail_runs.subprocess,"run",return_value=result) as run:
            with self.assertRaisesRegex(ValueError,"Confirm"):
                self.runs.recover_loader(run_id)
            with self.assertRaisesRegex(ValueError,"match"):
                self.runs.recover_loader(run_id,confirmed=True)
            (stage/"loader-owned.json").write_text(json.dumps({"token":"b"*32}))
            (stage/"receipt.json").write_text(json.dumps({"loader_cleanup":"removed"}))
            with self.assertRaisesRegex(ValueError,"already removed"):
                self.runs.recover_loader(run_id,confirmed=True)
            (stage/"receipt.json").unlink()
            self.assertFalse(run.called)
            self.assertEqual(self.runs.recover_loader(run_id,confirmed=True)["status"],"owned_loader_removed")
            argv=run.call_args.args[0]
            self.assertIn("-RemoveOwnedLoader",argv)
            self.assertEqual(argv[argv.index("-StageDirectory")+1],str(stage))
            (stage/"loader-recovered.json").write_text("{}")
            with self.assertRaisesRegex(ValueError,"consumed"):
                self.runs.recover_loader(run_id,confirmed=True)
            self.assertEqual(run.call_count,1)

    def test_archive_cache_reuse_with_verified_bytes(self):
        import hashlib
        raw=b"synthetic archive"
        source=self.state/"fixture.zip"
        source.write_bytes(raw)
        with patch.object(retail_runs,"ARCHIVE_SHA",hashlib.sha256(raw).hexdigest()):
            self.assertEqual(self.runs.remember_archive(source),self.runs.cache)
            self.assertEqual(self.runs.cached_archive().read_bytes(),raw)
            self.runs.cache.write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                self.runs.cached_archive()


if __name__ == "__main__":
    unittest.main()
