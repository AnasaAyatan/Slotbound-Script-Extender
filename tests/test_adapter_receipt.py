import tempfile
from pathlib import Path
import unittest

from src.runtime.adapter_receipt import parse_receipt, read_receipt

GOOD = b"SBSE_ADAPTER\t1\tstopped\tstopped\t1\t1\t60\t1\t1\t20\tfalse\n"


class AdapterReceiptTests(unittest.TestCase):
    def test_complete(self):
        report = parse_receipt(GOOD)
        self.assertEqual(report["status"], "adapter_preview_passed")
        self.assertEqual(report["frames"], 60)
        self.assertFalse(report["game_loaded"])
        self.assertFalse(report["runtime_allowed"])

    def test_incomplete(self):
        report = parse_receipt(GOOD.replace(b"60\t1\t1\t20", b"60\t0\t0\t0"))
        self.assertEqual(report["status"], "adapter_preview_incomplete")

    def test_faulted(self):
        report = parse_receipt(GOOD.replace(b"1\tstopped\tstopped", b"1\tfaulted\tstopped"))
        self.assertEqual(report["status"], "adapter_preview_faulted")

    def test_runtime_and_version_denied(self):
        for raw in [GOOD.replace(b"false", b"true"), GOOD.replace(b"ADAPTER\t1", b"ADAPTER\t2")]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_receipt(raw)

    def test_invalid_framing(self):
        for raw in [b"", GOOD[:-1], GOOD+GOOD, GOOD.replace(b"60", b"\xff"), b"x"*257]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_receipt(raw)

    def test_counter_bounds(self):
        for val in (b"-1", b"01", b"1e3", b"1000000001", b"99999999999"):
            with self.subTest(val=val), self.assertRaises(ValueError):
                parse_receipt(GOOD.replace(b"60", val))

    def test_inconsistent_lifecycle_denied(self):
        for raw in [GOOD.replace(b"stopped\tstopped", b"stopped\tactive"),
                    GOOD.replace(b"1\t1\t60", b"2\t1\t60"),
                    GOOD.replace(b"60\t1\t1", b"60\t1\t0"),
                    GOOD.replace(b"60\t1\t1", b"60\t0\t0")]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_receipt(raw)

    def test_read_regular_file_and_missing(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"adapter-receipt.txt"
            with self.assertRaises(FileNotFoundError):
                read_receipt(path)
            path.write_bytes(GOOD)
            self.assertEqual(read_receipt(path)["status"], "adapter_preview_passed")
            path.write_bytes(b"x"*257)
            with self.assertRaises(ValueError):
                read_receipt(path)
            with self.assertRaises(ValueError):
                read_receipt(Path(root))
