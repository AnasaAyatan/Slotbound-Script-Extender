"""Update impact and shareable diagnostics; synthetic fixtures only."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from src.compatibility import check, diagnostics as d

HASHES = {name: "a" * 64 for name in check.REQUIRED_FILES}
BASE = {
    "status": "baseline_match", "appid": check.APP_ID, "build_id": "100",
    "manifest": r"C:\Users\PrivateName\appmanifest.acf",
    "game_directory": r"C:\Users\PrivateName\Slotbound", "fingerprints": HASHES,
    "runtime_allowed": False,
}
CATALOG = {"100": {"sha256": HASHES}}
EVIDENCE = {
    "status": "probe_completed", "compatibility": BASE,
    "pe_metadata": {"Slotbound.exe": {"status": "read", "machine": "x64",
        "format": "PE32+", "imported_modules": ["LOVE.dll", "private.dll"], "public_api_exports": {}}},
    "visible_candidates": {"mods": "directory_present", "private.txt": "file_present"},
    "reason": "PrivateName",
}


class DiagnosticsTests(unittest.TestCase):
    def test_unchanged_known_build(self):
        report = d.update_report(EVIDENCE, CATALOG)
        self.assertFalse(report["review_required"])
        self.assertEqual(report["reviewed_build_comparisons"][0]["matching"], list(check.REQUIRED_FILES))
        self.assertFalse(report["automatic_catalog_enrollment"])

    def test_update_identifies_changed_components(self):
        changed = {**HASHES, "Slotbound.dat": "b"*64, "lua51.dll": None}
        evidence = {**EVIDENCE, "compatibility": {**BASE, "status": "unknown_build", "build_id": "101"},
                    "observed_fingerprints": changed}
        report = d.update_report(evidence, CATALOG)
        self.assertEqual(report["build_id"], "101")
        self.assertTrue(report["review_required"])
        self.assertEqual(report["closest_reviewed_builds"], ["100"])
        self.assertEqual(report["reviewed_build_comparisons"][0]["changed"], ["Slotbound.dat"])
        self.assertEqual(report["reviewed_build_comparisons"][0]["missing"], ["lua51.dll"])

    def test_unknown_build_with_identical_files_still_requires_review(self):
        evidence = {**EVIDENCE, "compatibility": {**BASE, "status": "unknown_build", "build_id": "101"},
                    "observed_fingerprints": HASHES}
        self.assertTrue(d.update_report(evidence, CATALOG)["review_required"])

    def test_missing_and_unobserved_are_distinct(self):
        report = d.fingerprint_delta({"love.dll": None, "Slotbound.exe": "A"*64}, HASHES)
        self.assertEqual(report["matching"], ["Slotbound.exe"])
        self.assertEqual(report["missing"], ["love.dll"])
        self.assertIn("Slotbound.dat", report["unobserved"])

    def test_no_closest_without_positive_evidence(self):
        report = d.update_report({**EVIDENCE, "status": "inspection_error"}, CATALOG)
        self.assertEqual(report["closest_reviewed_builds"], [])
        self.assertEqual(report["observed_fingerprints"], {})
        self.assertTrue(report["review_required"])

    def test_tied_reviewed_builds_not_arbitrarily_selected(self):
        report = d.update_report(EVIDENCE, {**CATALOG, "99": {"sha256": HASHES}})
        self.assertEqual(report["closest_reviewed_builds"], ["100", "99"])

    def test_engine_metadata_filters_unrecognized_imports(self):
        report = d.public_engine(EVIDENCE)
        self.assertEqual(report["Slotbound.exe"]["known_engine_imports"], ["love.dll"])
        self.assertNotIn("private.dll", str(report))
        self.assertEqual(report["lua51.dll"]["status"], "unavailable")

    def test_engine_failure_suppresses_partial_metadata(self):
        self.assertEqual(d.public_engine({**EVIDENCE, "status": "inspection_error"}), {})

    def test_public_live_drops_process_and_paths(self):
        result = d.public_live({"status": "live_baseline_match",
                              "process": {"path": "PrivateName", "pid": 123},
                              "modules": {"lua51.dll": {"path": "PrivateName"}, "secret.dll": {}}})
        self.assertEqual(result["modules_observed"], ["lua51.dll"])
        self.assertNotIn("PrivateName", str(result))
        self.assertNotIn("123", str(result))

    def test_collect_is_shareable_and_denies_runtime(self):
        with patch.object(check, "load_catalog", return_value=CATALOG):
            report, _ = d.collect(Path("fixture"), collect_probe=Mock(return_value=EVIDENCE))
        self.assertEqual(report["status"], "diagnostic_completed")
        self.assertEqual(report["visible_entrypoint_candidates"], {"mods": "directory_present"})
        self.assertNotIn("PrivateName", json.dumps(report))
        self.assertFalse(report["runtime_allowed"])
        self.assertEqual(report["live"]["status"], "not_requested")

    def test_live_refused_on_unknown_build(self):
        live = Mock()
        evidence = {**EVIDENCE, "compatibility": {**BASE, "status": "unknown_build"}}
        with patch.object(check, "load_catalog", return_value=CATALOG):
            report, _ = d.collect(Path("fixture"), observe_live=True,
                                  collect_probe=Mock(return_value=evidence), collect_live=live)
        live.assert_not_called()
        self.assertEqual(report["live"]["status"], "not_attempted_unreviewed_build")

    def test_live_change_during_diagnostic(self):
        with patch.object(check, "load_catalog", return_value=CATALOG):
            report, _ = d.collect(Path("fixture"), observe_live=True, collect_probe=Mock(return_value=EVIDENCE),
                                  collect_live=Mock(return_value={"compatibility": {**BASE, "build_id": "101"}}))
        self.assertEqual(report["live"]["status"], "baseline_changed")
        self.assertEqual(report["status"], "diagnostic_incomplete")

    def test_cli_capture_never_runs_on_unknown_build(self):
        report = {"status": "diagnostic_completed", "update": {"review_required": True},
                  "live": {"status": "not_requested"}, "startup": {"status": "not_requested"}}
        capture = Mock()
        out = io.StringIO()
        with patch("sys.argv", ["diagnostics", "--manifest", "fixture", "--capture-startup"]), \
             patch.object(d, "collect", return_value=(report, {"compatibility": {"status": "unknown_build"}})), \
             patch.object(d.startup_capture, "run_capture", capture), contextlib.redirect_stdout(out):
            self.assertEqual(d.main(), 2)
        capture.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())["startup"]["status"], "not_attempted_unreviewed_build")

    def test_cli_capture_failure_preserves_static_report(self):
        report = {"status": "diagnostic_completed", "update": {"review_required": False},
                  "live": {"status": "not_requested"}, "startup": {"status": "not_requested"}}
        out = io.StringIO()
        with patch("sys.argv", ["diagnostics", "--manifest", "fixture", "--capture-startup"]), \
             patch.object(d, "collect", return_value=(report, EVIDENCE)), \
             patch.object(d.startup_capture, "run_capture", side_effect=d.startup_capture.CaptureError("Fixture refusal", stage="procmon_ready", kind="timeout")), \
             contextlib.redirect_stdout(out):
            self.assertEqual(d.main(), 2)
        startup = json.loads(out.getvalue())["startup"]
        self.assertEqual(startup["reason"], "Fixture refusal")
        self.assertEqual(startup["failure_stage"], "procmon_ready")
        self.assertEqual(startup["failure_kind"], "timeout")

    def test_cli_archive_requires_capture(self):
        with patch("sys.argv", ["diagnostics", "--procmon-archive", "fixture.zip"]), \
             contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            d.main()
        self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
