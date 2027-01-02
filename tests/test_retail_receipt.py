import json
from pathlib import Path
import tempfile
import unittest

from tools import retail_receipt


class RetailReceiptTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.stage = Path(directory.name)
        self.token = "a" * 32
        self.plan = {"status": "prepared", "build_id": "27477013",
                     "token": self.token, "effects_allowed": False,
                     "evidence": "/not-used"}
        (self.stage / "prepared.json").write_text(json.dumps(self.plan))

    def write(self, events):
        (self.stage / "evidence.txt").write_text("\n".join(
            f"{self.token} {entry}" for entry in events) + "\n")

    def test_compact_title_receipt(self):
        self.write([name + " 0" for name in retail_receipt.MILESTONES])
        result = retail_receipt.report(self.stage, cleanup="removed")
        self.assertEqual(result["status"], "retail_title_trial_passed")
        self.assertEqual(result["evidence"][-1], "shutdown 0")
        self.assertEqual(result["loader_cleanup"], "removed")
        self.assertTrue(result["in_game_execution_verified"])
        self.assertFalse(result["gameplay_effects_verified"])
        self.assertLess(len(json.dumps(result)), 2048)

    def test_gameplay_requires_both_thresholds(self):
        entries = [name + " 0" for name in retail_receipt.MILESTONES]
        self.write(entries[:-1] + ["wave 1", "spin 1", "spin 2"] + entries[-1:])
        self.assertEqual(retail_receipt.report(self.stage, gameplay=True)["status"],
                         "retail_gameplay_observation_incomplete")
        self.write(entries[:-1] + ["wave 1", "spin 1", "spin 2", "spin 3"] + entries[-1:])
        result = retail_receipt.report(self.stage, gameplay=True)
        self.assertEqual(result["status"], "retail_gameplay_observation_threshold_met")
        self.assertEqual(result["observed_spin_completions"], 3)
        self.assertFalse(result["effects_allowed"])

    def test_error_and_wrong_order_no_pass(self):
        entries = [name + " 0" for name in retail_receipt.MILESTONES]
        self.write(list(reversed(entries)))
        self.assertEqual(retail_receipt.report(self.stage)["status"], "retail_trial_incomplete")
        self.write(entries[:-1] + ["adapter_error 0"] + entries[-1:])
        self.assertEqual(retail_receipt.report(self.stage)["status"], "retail_trial_incomplete")

    def test_foreign_and_bad_records_ignored(self):
        self.write([name + " 0" for name in retail_receipt.MILESTONES[:-1]])
        with (self.stage / "evidence.txt").open("a") as stream:
            stream.write("b" * 32 + " shutdown 0\n" + self.token + " spin 9999999999\n")
        result = retail_receipt.report(self.stage)
        self.assertFalse(result["clean_shutdown"])
        self.assertEqual(result["observed_spin_completions"], 0)

    def test_trace_separates_reel_and_wave_observation(self):
        entries = [name + " 0" for name in retail_receipt.MILESTONES]
        self.write(entries[:-1] + ["spin 1", "spin 2", "spin 3", "trace_reel_phase 40",
                    "trace_reel_without_wave 40", "trace_raw_spin_rises 3",
                    "trace_raw_spin_falls 3", "trace_eligible_spin_falls 3",
                    "trace_fallback_samples 8", "trace_update_hook_missing 8"] + entries[-1:])
        result = retail_receipt.report(self.stage, gameplay=True)
        self.assertTrue(result["spin_observation_threshold_met"])
        self.assertFalse(result["wave_observation_threshold_met"])
        self.assertFalse(result["gameplay_observation_threshold_met"])
        self.assertIn("reel_phase_observed_before_wave_identity",result["observation_findings"])
        self.assertIn("game_update_callback_replaced",result["observation_findings"])
        self.assertEqual(result["observation_trace"]["raw_spin_rises"],3)

    def test_managed_session_detects_mod_failure_even_after_reload(self):
        self.write(["boot 0","packages_active 2","packages_failed 0","packages_blocked 0",
                    "packages_loaded 2","ready 0","frame 0","packages_failed 1",
                    "packages_blocked 1","packages_active 0","packages_failed 0",
                    "packages_blocked 0","packages_active 2","shutdown 0"])
        result=retail_receipt.report(self.stage, True, "removed", managed=True)
        self.assertFalse(result["session_completed"])
        self.assertEqual(result["runtime_package_failures_observed"],1)
        self.assertEqual(result["runtime_package_blocks_observed"],1)

    def test_cheat_evidence_is_separate_and_blocked_receipt_cannot_pass(self):
        events=[name+" 0" for name in retail_receipt.MILESTONES]
        self.write(events[:-1]+["cheat_grant_coins 1","cheat_floor_coins 1","cheat_floor_coins 1"]+events[-1:])
        result=retail_receipt.report(self.stage,cleanup="removed")
        self.assertTrue(result["unexpected_effect_evidence"])
        self.assertEqual(result["status"],"retail_trial_incomplete")
        self.assertEqual(result["observed_cheat_uses"]["floor_coins"],2)
        self.assertEqual(result["observed_effect_uses"]["grant_coins"],0)
        self.assertFalse(result["gameplay_effects_verified"])

    def test_absent_evidence(self):
        result = retail_receipt.report(self.stage)
        self.assertEqual(result["status"], "retail_trial_incomplete")


if __name__ == "__main__":
    unittest.main()
