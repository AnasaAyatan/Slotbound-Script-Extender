"""Synthetic Process Monitor CSVs; no actual game, capture or user data."""
import csv
import io
import unittest

from src.compatibility import check
from src.compatibility.startup_trace import analyze_csv, compare_baseline, TraceError

ROOT = r"C:\Steam\steamapps\common\Slotbound"
HEADER = ["Time of Day", "Process Name", "PID", "Operation", "Path", "Result", "Detail"]
PACKAGE = ("Slotbound.exe", "123", "CreateFile", ROOT + r"\Slotbound.dat", "SUCCESS")


def sample(*rows, encoding="utf-8-sig", header=HEADER):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(header)
    for row in rows:
        writer.writerow(("time", *row, "private detail"))
    return output.getvalue().encode(encoding)


def event(path, result="NAME NOT FOUND", op="CreateFile", pid="123", name="Slotbound.exe"):
    return (name, pid, op, path, result)


class StartupTraceTests(unittest.TestCase):
    def test_clean_package_only(self):
        report = analyze_csv(sample(PACKAGE), ROOT)
        self.assertEqual(report["status"], "no_candidate_lookups_observed")
        self.assertEqual(report["package_access_success"], 1)
        self.assertFalse(report["loader_verified"])
        self.assertFalse(report["runtime_allowed"])

    def test_relative_path_case_insensitive(self):
        report = analyze_csv(sample(PACKAGE, event(ROOT.lower()+r"\Mods\init.lua")), ROOT)
        self.assertEqual(report["status"], "candidate_lookups_observed")
        self.assertEqual(report["candidates"][0]["path"], "mods/init.lua")
        self.assertEqual(report["candidates"][0]["result"], "NAME NOT FOUND")

    def test_utf16_and_extended_prefix(self):
        path = "\\\\?\\" + ROOT + r"\plugins"
        report = analyze_csv(sample(PACKAGE, event(path, "SUCCESS", "QueryDirectory"), encoding="utf-16"), ROOT)
        self.assertEqual(report["candidates"][0]["path"], "plugins")

    def test_external_paths_and_details_redacted(self):
        report = analyze_csv(sample(PACKAGE, event(r"C:\Users\PrivateName\scripts\private.lua"),
                                    event(r"C:\Users\PrivateName\documents\secret.txt")), ROOT)
        self.assertEqual(report["candidates"][0]["path"], "(redacted)")
        self.assertEqual(report["candidates"][0]["scope"], "outside_install")
        self.assertNotIn("PrivateName", str(report))
        self.assertNotIn("private detail", str(report))
        self.assertNotIn("secret.txt", str(report))

    def test_ignore_unrelated_process_and_nonlookup_operations(self):
        report = analyze_csv(sample(PACKAGE,
            event(ROOT+r"\mods\x.lua", name="Other.exe"),
            event(ROOT+r"\mods\x.lua", op="WriteFile")), ROOT)
        self.assertEqual(report["candidate_groups"], 0)
        self.assertEqual(report["slotbound_rows"], 2)

    def test_incomplete_without_successful_package_access(self):
        report = analyze_csv(sample(event(ROOT+r"\mods\x.lua")), ROOT)
        self.assertEqual(report["status"], "trace_incomplete")

    def test_multiple_processes_incomplete(self):
        report = analyze_csv(sample(PACKAGE, event(ROOT+r"\mods", pid="124")), ROOT)
        self.assertEqual(report["status"], "trace_incomplete")
        self.assertEqual(report["process_count"], 2)

    def test_single_root_boundary(self):
        report = analyze_csv(sample(PACKAGE, event(ROOT+r"-other\mods\x.lua")), ROOT)
        self.assertEqual(report["candidates"][0]["scope"], "outside_install")

    def test_unknown_result_is_bounded(self):
        report = analyze_csv(sample(PACKAGE, event(ROOT+r"\mod.lua", "sensitive custom result")), ROOT)
        self.assertEqual(report["candidates"][0]["result"], "OTHER")

    def test_malformed_csv_denied(self):
        for raw in [b"", b"Invalid,Header\r\n", sample(PACKAGE, header=HEADER[:-1]+["PID"]),
                    sample(event(ROOT+r"\x.lua", pid="invalid")), b"\xfd"]:
            with self.subTest(raw=raw), self.assertRaises((TraceError, csv.Error)):
                analyze_csv(raw, ROOT)

    def test_row_shape_denied(self):
        with self.assertRaises(TraceError):
            analyze_csv(sample(PACKAGE)+b"only,three,columns\r\n", ROOT)

    def test_altered_baseline_denied(self):
        report = {"status": "baseline_match", "appid": check.APP_ID, "build_id": "123",
                  "fingerprints": {name: "a"*64 for name in check.REQUIRED_FILES},
                  "game_directory": ROOT, "runtime_allowed": False}
        compare_baseline(report, report)
        for changed in [{"status": "unknown_build"}, {"build_id": "456"},
                        {"fingerprints": {}}, {"runtime_allowed": True},
                        {"game_directory": ROOT+"-other"}]:
            with self.subTest(changed=changed), self.assertRaises(TraceError):
                compare_baseline(report, {**report, **changed})


if __name__ == "__main__":
    unittest.main()
