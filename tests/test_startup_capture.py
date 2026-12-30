"""CSV filtering and fake Process Monitor orchestration; never records real activity."""
import contextlib
import csv
import io
import os
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

from src.compatibility import check, startup_capture as c, startup_trace as t

ROOT = r"C:\Steam\steamapps\common\Slotbound"
BASE = {"status": "baseline_match", "appid": check.APP_ID, "build_id": "100",
        "game_directory": ROOT, "runtime_allowed": False,
        "fingerprints": {name: "a"*64 for name in check.REQUIRED_FILES}}


def raw_csv(*rows, encoding="utf-8-sig"):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow([*t.HEADERS, "Detail"])
    for row in rows:
        writer.writerow([*row, "private command line"])
    return out.getvalue().encode(encoding)


PACKAGE = ("Slotbound.exe", "123", "CreateFile", ROOT+r"\Slotbound.dat", "SUCCESS")
CANDIDATE = ("Slotbound.exe", "123", "QueryOpen", ROOT+r"\mods\init.lua", "NAME NOT FOUND")
OTHER = ("Other.exe", "42", "CreateFile", r"C:\Users\PrivateName\secret.txt", "SUCCESS")


class FakeCapture:
    def __init__(self):
        self.workspace = None
        self.calls = []
        self.cutoff = False

    def preflight(self):
        self.calls.append("preflight")

    def obtain(self, workspace):
        self.workspace = workspace
        self.calls.append("obtain")
        return workspace / "fake.exe"

    def capture(self, exe, pml, seconds):
        self.calls.append(("capture", seconds))
        pml.write_bytes(b"fixture")
        return self.cutoff

    def export(self, exe, pml, dest):
        self.calls.append("export")
        dest.write_bytes(raw_csv(PACKAGE, CANDIDATE, OTHER))


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / "raw.csv"

    def test_filters_sensitive_process_and_details(self):
        self.path.write_bytes(raw_csv(PACKAGE, CANDIDATE, OTHER))
        data = c.filter_csv(self.path)
        self.assertNotIn(b"PrivateName", data)
        self.assertNotIn(b"private command line", data)
        report = t.analyze_csv(data, ROOT)
        self.assertEqual(report["candidate_groups"], 1)
        self.assertEqual(report["csv_rows"], 2)

    def test_utf16_and_comma_in_path(self):
        self.path.write_bytes(raw_csv(PACKAGE, ("Slotbound.exe", "123", "QueryOpen",
                           ROOT+r"\mods\a,b.lua", "NAME NOT FOUND"), encoding="utf-16"))
        self.assertEqual(t.analyze_csv(c.filter_csv(self.path), ROOT)["candidates"][0]["path"], "mods/a,b.lua")

    def test_empty_game_selection_recognized_as_incomplete(self):
        self.path.write_bytes(raw_csv(OTHER))
        self.assertEqual(t.analyze_csv(c.filter_csv(self.path), ROOT)["status"], "trace_incomplete")

    def test_malformed_and_duplicate_header_refused(self):
        for data in (b"a,b\n1,2", b"Process Name,PID,PID,Path,Result\n", raw_csv(PACKAGE)+b"x,y\r\n", b"\xff"):
            with self.subTest(data=data):
                self.path.write_bytes(data)
                with self.assertRaises(c.CaptureError):
                    c.filter_csv(self.path)

    def test_limit_raw_file(self):
        self.path.write_bytes(raw_csv(PACKAGE))
        with patch.object(c, "MAX_RAW_CSV", 8), self.assertRaises(c.CaptureError):
            c.filter_csv(self.path)

    def test_limit_raw_rows_includes_other_processes(self):
        self.path.write_bytes(raw_csv(OTHER, OTHER, PACKAGE))
        with patch.object(c, "MAX_RAW_ROWS", 2), self.assertRaises(c.CaptureError):
            c.filter_csv(self.path)

    def test_limit_filtered_rows(self):
        self.path.write_bytes(raw_csv(PACKAGE, CANDIDATE))
        with patch.object(t, "MAX_ROWS", 1), self.assertRaises(c.CaptureError):
            c.filter_csv(self.path)

    def test_extract_only_expected_name(self):
        archive = self.root / "fixture.zip"
        nested = self.root / "nested"
        nested.mkdir()
        output = nested / "out.exe"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Procmon64.exe", b"fixture executable")
            z.writestr("../unwanted", b"do not extract")
        c.extract_executable(archive, output)
        self.assertEqual(output.read_bytes(), b"fixture executable")
        self.assertFalse((self.root / "unwanted").exists())

    def test_refuse_unexpected_archive_layout(self):
        archive = self.root / "fixture.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Procmon.exe", b"fixture")
        with self.assertRaises(c.CaptureError):
            c.extract_executable(archive, self.root / "out.exe")

    def test_refuse_oversized_executable(self):
        archive = self.root / "fixture.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Procmon64.exe", b"fixture")
        with patch.object(c, "MAX_DOWNLOAD", 2), self.assertRaises(c.CaptureError):
            c.extract_executable(archive, self.root / "out.exe")


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.driver = FakeCapture()
        self.manifest = Path("fixture")
        self.inspect = Mock(return_value=BASE)

    def run_fake(self, **kw):
        options = {"driver_factory": lambda: self.driver, "consent": lambda: True, "inspect": self.inspect, **kw}
        with contextlib.redirect_stderr(io.StringIO()):
            return c.run_capture(self.manifest, BASE, **options)

    def test_complete_and_erase_workspace(self):
        result = self.run_fake(seconds=30)
        self.assertEqual(self.driver.calls, ["preflight", "obtain", ("capture", 30), "export"])
        self.assertEqual(result["status"], "candidate_lookups_observed")
        self.assertEqual(result["trace_source"], "automatic_procmon_csv")
        self.assertTrue(result["before_after_baseline_match"])
        self.assertFalse(result["runtime_allowed"])
        self.assertFalse(self.driver.workspace.exists())
        self.assertEqual(self.inspect.call_count, 2)

    def test_refused_consent_never_downloads(self):
        result = self.run_fake(consent=lambda: False)
        self.assertEqual(result["status"], "capture_cancelled")
        self.assertEqual(self.driver.calls, ["preflight"])
        self.assertIsNone(self.driver.workspace)

    def test_baseline_changed_before_capture(self):
        self.inspect.return_value = {**BASE, "build_id": "101"}
        with self.assertRaises(c.CaptureError):
            self.run_fake()
        self.assertEqual(self.driver.calls, ["preflight", "obtain"])
        self.assertFalse(self.driver.workspace.exists())

    def test_baseline_changed_after_capture(self):
        self.inspect.side_effect = [BASE, {**BASE, "build_id": "101"}]
        with self.assertRaises(c.CaptureError):
            self.run_fake()
        self.assertFalse(self.driver.workspace.exists())

    def test_export_failure_cleans_workspace(self):
        self.driver.export = Mock(side_effect=OSError("private path"))
        with self.assertRaisesRegex(c.CaptureError, "Startup capture failed"):
            self.run_fake()
        self.assertFalse(self.driver.workspace.exists())

    def test_preflight_command_failure_reports_stage_and_no_private_data(self):
        self.driver.preflight = Mock(side_effect=subprocess.CalledProcessError(1, ["private path"]))
        with self.assertRaises(c.CaptureError) as error:
            self.run_fake()
        fields = error.exception.public_fields()
        self.assertEqual(fields["failure_stage"], "preflight")
        self.assertEqual(fields["failure_kind"], "command_failed")
        self.assertEqual(fields["native_code"], 1)
        self.assertNotIn("private path", str(fields))
        self.assertIsNone(self.driver.workspace)

    def test_obtain_specific_stage_preserved(self):
        self.driver.obtain = Mock(side_effect=c.CaptureError("Verified failure", stage="procmon_signature"))
        with self.assertRaises(c.CaptureError) as error:
            self.run_fake()
        self.assertEqual(error.exception.public_fields()["failure_stage"], "procmon_signature")
        self.assertFalse(self.driver.obtain.call_args.args[0].exists())

    def test_export_os_error_reports_stage_and_cleanup(self):
        self.driver.export = Mock(side_effect=OSError(13, "private path"))
        with self.assertRaises(c.CaptureError) as error:
            self.run_fake()
        fields = error.exception.public_fields()
        self.assertEqual(fields["failure_stage"], "export")
        self.assertEqual(fields["native_code"], 13)
        self.assertNotIn("private path", str(fields))
        self.assertFalse(self.driver.workspace.exists())

    def test_cancel_with_local_archive_never_reads_archive(self):
        self.driver.obtain = Mock()
        self.run_fake(consent=lambda: False, local_archive=Path("not real"))
        self.driver.obtain.assert_not_called()

    def test_local_archive_forwarded_only_after_consent(self):
        original = self.driver.obtain
        self.driver.obtain = Mock(side_effect=lambda workspace, local_archive: original(workspace))
        source = Path("fixture archive")
        self.run_fake(local_archive=source)
        self.assertEqual(self.driver.obtain.call_args.kwargs["local_archive"], source)

    def test_copy_local_archive_preserves_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, destination = root / "existing.zip", root / "copy.zip"
            source.write_bytes(b"fixture data")
            c.copy_archive(source, destination)
            self.assertEqual(destination.read_bytes(), source.read_bytes())
            self.assertTrue(source.is_file())

    def test_copy_local_archive_rejects_oversize(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "existing.zip"
            source.write_bytes(b"fixture")
            with patch.object(c, "MAX_DOWNLOAD", 2), self.assertRaises(c.CaptureError):
                c.copy_archive(source, root / "copy.zip")
            self.assertFalse((root / "copy.zip").exists())

    def test_cutoff_never_reports_complete_observation(self):
        self.driver.cutoff = True
        report = self.run_fake()
        self.assertEqual(report["status"], "trace_incomplete")
        self.assertTrue(report["size_cutoff_observed"])

    def test_invalid_duration_refused_before_driver(self):
        with self.assertRaises(c.CaptureError):
            self.run_fake(seconds=100)
        self.assertEqual(self.driver.calls, [])

    def test_unknown_build_refused_before_driver(self):
        with self.assertRaises(c.CaptureError):
            c.run_capture(self.manifest, {**BASE, "status": "unknown_build"},
                          driver_factory=lambda: self.driver)
        self.assertEqual(self.driver.calls, [])


class WindowsCommandContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.driver = c.WindowsCapture.__new__(c.WindowsCapture)
        self.driver.processes = Mock(return_value={"steam"})
        self.driver.call = Mock()
        self.driver.stop = Mock()
        self.driver.wait_closed = Mock()
        self.exe = self.root / "Procmon64.exe"
        self.pml = self.root / "capture.pml"
        self.pml.write_bytes(b"fixture")

    def test_preflight_does_not_allow_preexisting_processes(self):
        for names in ({"steam", "procmon64"}, {"steam", "slotbound"}, set()):
            self.driver.processes.return_value = names
            with self.subTest(names=names), self.assertRaises(c.CaptureError):
                self.driver.preflight()
        self.driver.stop.assert_not_called()

    def test_stop_called_when_startup_launch_fails(self):
        self.driver.processes.side_effect = [{"steam"}, {"steam", "procmon64"}, {"steam", "procmon64"}]
        process = Mock()
        with patch.object(c.subprocess, "Popen", return_value=process) as launch, \
             patch.object(c.os, "startfile", create=True, side_effect=OSError("fixture")):
            with self.assertRaises(c.CaptureError) as error:
                self.driver.capture(self.exe, self.pml, 20)
        self.assertEqual(error.exception.stage, "steam_launch")
        self.assertEqual(error.exception.kind, "os_error")
        self.driver.stop.assert_called_once_with(self.exe)
        self.driver.call.assert_called_once_with(self.exe, "/WaitForIdle", timeout=20)
        self.assertEqual(launch.call_args.args[0], [str(self.exe), "/AcceptEula", "/Quiet", "/Minimized",
                                                    "/NoFilter", "/BackingFile", str(self.pml)])

    def test_stop_called_on_waitforidle_failure(self):
        self.driver.call.side_effect = subprocess.TimeoutExpired("fixture", 20)
        with patch.object(c.subprocess, "Popen", return_value=Mock()), \
             patch.object(c.os, "startfile", create=True) as launch, self.assertRaises(c.CaptureError) as error:
            self.driver.capture(self.exe, self.pml, 20)
        self.assertEqual(error.exception.stage, "procmon_ready")
        self.assertEqual(error.exception.kind, "timeout")
        self.driver.stop.assert_called_once_with(self.exe)
        launch.assert_not_called()

    def test_export_uses_exact_paths_and_switches(self):
        dest = self.root / "raw.csv"
        dest.write_bytes(raw_csv(PACKAGE))
        self.driver.export(self.exe, self.pml, dest)
        self.driver.call.assert_called_once_with(self.exe, "/Quiet", "/OpenLog", str(self.pml),
                                                "/SaveAs", str(dest), timeout=90)
        self.driver.stop.assert_not_called()

    def test_export_over_limit_not_launched(self):
        with patch.object(c, "MAX_CAPTURE", 1), self.assertRaises(c.CaptureError):
            self.driver.export(self.exe, self.pml, self.root / "raw.csv")
        self.driver.call.assert_not_called()

    def test_inventory_only_allowed_names(self):
        del self.driver.processes
        self.driver.ps = Mock(return_value="steam\nprocmon64\n")
        self.assertEqual(self.driver.processes(), {"steam", "procmon64"})
        self.driver.ps.return_value = "private output"
        with self.assertRaises(c.CaptureError) as error:
            self.driver.processes()
        self.assertEqual(error.exception.stage, "process_inventory")
        self.assertNotIn("private output", str(error.exception.public_fields()))

    def test_inventory_command_failure_specific_stage(self):
        del self.driver.processes
        self.driver.ps = Mock(side_effect=subprocess.CalledProcessError(1, ["private"]))
        with self.assertRaises(c.CaptureError) as error:
            self.driver.processes()
        self.assertEqual(error.exception.public_fields()["failure_stage"], "process_inventory")

    def test_local_zip_still_requires_signature_and_never_downloads(self):
        archive = self.root / "local.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Procmon64.exe", b"fixture")
        work = self.root / "work"
        work.mkdir()
        self.driver.ps = Mock(side_effect=subprocess.CalledProcessError(1, ["private"]))
        with patch.object(c.urllib.request, "urlopen") as download, self.assertRaises(c.CaptureError) as error:
            self.driver.obtain(work, local_archive=archive)
        download.assert_not_called()
        self.assertEqual(error.exception.public_fields()["failure_stage"], "procmon_signature")
        self.assertTrue(archive.exists())

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell process inventory only")
    def test_real_powershell_inventory_with_absent_names(self):
        # No game, no Steam, no Procmon, no download or administrator required.
        del self.driver.processes
        self.driver.powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        self.assertTrue(self.driver.processes() <= c.PROC_NAMES | {"steam", "slotbound"})
        empty_command = c.PROCESS_COMMAND.replace(
            "@('steam','slotbound','procmon','procmon64','procmon64a')",
            "@('sbse-impossible-process-fixture-358447')")
        self.assertEqual(self.driver.ps(empty_command).strip(), "")

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell parser only")
    def test_powershell_wrapper_parses_without_running(self):
        path = Path(__file__).resolve().parents[1] / "tools/Invoke-SBSEDiagnostics.ps1"
        command = r"""
$tokens = $null
$errors = $null
[System.Management.Automation.Language.Parser]::ParseFile(
    $env:SBSE_SCRIPT_PATH, [ref]$tokens, [ref]$errors
) | Out-Null
if ($errors.Count -gt 0) { $errors | Out-String | Write-Output; exit 1 }
"""
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        result = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
                                capture_output=True, timeout=20, env={**os.environ, "SBSE_SCRIPT_PATH": str(path)})
        self.assertEqual(result.returncode, 0, result.stdout.decode(errors="replace"))


if __name__ == "__main__":
    unittest.main()
