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

    def test_bad_archive_and_traversal_refused(self):
        zipfile=self.state/"fake.zip"
        zipfile.write_bytes(b"not lovely")
        with self.assertRaisesRegex(ValueError,"pinned"):
            self.runs.remember_archive(zipfile)
        with self.assertRaises(ValueError):
            self.runs.path("../outside")
        self.assertFalse(self.runs.cache.exists())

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
