"""Boundary and C stack contract tests; never load a proprietary DLL in CI."""
import ctypes as c
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch, Mock

from src.runtime import abi_probe as p


class FakeLua:
    """Small callable fixture implementing exactly the diagnostic C API contract."""
    def __init__(self):
        self.stack = []
        self.closed = False
        self.fail_exec = False
        self.values = ["Lua 5.1", "LuaJIT 2.1.0-beta3", "x64", "Windows", "20100", "SBSE_ABI_OK"]
        self.buffers = []
        types = {
            "luaL_newstate": lambda: 123,
            "lua_close": self.close,
            "lua_gettop": lambda _: len(self.stack),
            "lua_settop": self.settop,
            "lua_pushcclosure": lambda *a: self.stack.append("closure"),
            "luaL_loadbuffer": self.load,
            "lua_pcall": self.call,
            "lua_type": lambda *a: 4,
            "lua_tolstring": self.tostr,
        }
        for name, fn in types.items():
            setattr(self, name, Mock(side_effect=fn))
        for name in p.LIBRARIES:
            setattr(self, name, c.CFUNCTYPE(c.c_int, c.c_void_p)(lambda _: 0))

    def close(self, _):
        self.closed = True

    def settop(self, _, n):
        self.stack = self.stack[:n]

    def load(self, *_):
        self.stack.append("diagnostic")
        return 0

    def call(self, _, nargs, results, errfunc):
        assert nargs == 0 and errfunc == 0
        self.stack.pop()
        if results:
            if self.fail_exec:
                self.stack.append("fixture failure")
                return 1
            self.stack.extend(self.values)
        return 0

    def tostr(self, _, index, size):
        value = self.stack[index - 1 if index > 0 else index].encode()
        buf = c.create_string_buffer(value)
        self.buffers.append(buf)
        c.cast(size, c.POINTER(c.c_size_t))[0] = len(value)
        return c.addressof(buf)


class AbiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve(strict=True)
        self.manifest = self.root / "appmanifest_4459590.acf"
        self.manifest.write_text("fixture")
        self.dll = self.root / "lua51.dll"
        self.dll.write_bytes(b"fixture")
        self.baseline = {"status": "baseline_match", "build_id": "123",
                         "game_directory": str(self.root),
                         "fingerprints": {"lua51.dll": "fixture_hash"}}
        self.report = {"status":"abi_verified_independent", "mode":"independent_dll",
                       "runtime_allowed":False,"game_launched":False,"game_process_attached":False,
                       "sdk_lifecycle":"passed","stack_balanced":True}

    def test_fixed_sdk_source_contains_lifecycle(self):
        source, sha = p.smoke_source()
        self.assertIn(b"host.emit", source)
        self.assertIn(b"SBSE_ABI_OK", source)
        self.assertEqual(len(sha), 64)

    def test_c_api_contract_balanced_and_closed(self):
        lib = FakeLua()
        result = p.execute_diagnostic(lib, b"original fixture")
        self.assertEqual(result["sdk_lifecycle"], "passed")
        self.assertTrue(result["stack_balanced"])
        self.assertTrue(lib.closed)
        self.assertEqual(lib.stack, [])

    def test_error_closes_state(self):
        lib = FakeLua()
        lib.fail_exec = True
        with self.assertRaisesRegex(p.ProbeError, "fixture failure"):
            p.execute_diagnostic(lib, b"fixture")
        self.assertTrue(lib.closed)

    def test_unexpected_interpreter_refused(self):
        lib = FakeLua()
        lib.values[0] = "Lua 5.4"
        with self.assertRaisesRegex(p.ProbeError, "Unexpected interpreter"):
            p.execute_diagnostic(lib, b"fixture")
        self.assertTrue(lib.closed)

    def test_nonwindows_refuses_worker(self):
        with patch.object(p, "platform_supported", return_value=False), patch.object(p.subprocess, "run") as run:
            self.assertEqual(p.run(self.manifest)["status"], "abi_probe_blocked")
            run.assert_not_called()

    def test_unknown_build_refuses_before_dll_load(self):
        with patch.object(p, "platform_supported", return_value=True), patch.object(p.check, "inspect", return_value={"status":"unknown_build"}), patch.object(p.c, "CDLL") as loader:
            with self.assertRaisesRegex(p.ProbeError, "Unrecognized"):
                p.worker(self.manifest)
            loader.assert_not_called()

    def test_wrong_architecture_refuses(self):
        with patch.object(p, "platform_supported", return_value=True), patch.object(p.check, "inspect", return_value=self.baseline), patch.object(p, "linked", return_value=False), patch.object(p, "inspect_pe", return_value={"machine":"x86"}):
            with self.assertRaisesRegex(p.ProbeError, "x64 Lua DLL"):
                p.preflight(self.manifest)

    def test_worker_only_loads_verified_dll_and_rechecks(self):
        fake = FakeLua()
        with patch.object(p, "preflight", return_value=(self.baseline, self.dll)) as verify, patch.object(p.c, "CDLL", return_value=fake) as loader:
            result = p.worker(self.manifest)
        self.assertEqual(verify.call_count, 2)
        loader.assert_called_once_with(str(self.dll), winmode=p.LOAD_LIBRARY_SEARCH_SYSTEM32)
        self.assertEqual(result["status"], "abi_verified_independent")
        self.assertIs(result["runtime_allowed"], False)

    def test_changed_baseline_refused(self):
        other = {**self.baseline, "build_id":"124"}
        with patch.object(p, "preflight", side_effect=[(self.baseline, self.dll),(other, self.dll)]), patch.object(p.c, "CDLL", return_value=FakeLua()):
            with self.assertRaisesRegex(p.ProbeError, "baseline changed"):
                p.worker(self.manifest)

    def run_fixture(self, result):
        with patch.object(p, "platform_supported", return_value=True), patch.object(p.subprocess, "run", return_value=result) as call:
            report = p.run(self.manifest)
            self.assertEqual(call.call_args.args[0][1:3], ["-I", "-c"])
            self.assertNotEqual(Path(call.call_args.kwargs["cwd"]), self.root)
        return report

    def test_bounded_worker_success(self):
        result = subprocess.CompletedProcess([], 0, json.dumps(self.report).encode(), b"")
        self.assertEqual(self.run_fixture(result), self.report)

    def test_native_crash_returns_blocked(self):
        result = subprocess.CompletedProcess([], 3221225477, b"", b"")
        self.assertEqual(self.run_fixture(result)["status"], "abi_probe_blocked")

    def test_worker_never_authorizes_runtime(self):
        result = subprocess.CompletedProcess([], 0, json.dumps({**self.report,"runtime_allowed":True}).encode(), b"")
        self.assertFalse(self.run_fixture(result)["runtime_allowed"])
        self.assertEqual(self.run_fixture(result)["status"], "abi_probe_blocked")

    def test_oversized_worker_output_refused(self):
        result = subprocess.CompletedProcess([], 0, b"x" * (p.MAX_REPORT + 1), b"")
        self.assertEqual(self.run_fixture(result)["status"], "abi_probe_blocked")

    def test_worker_timeout_blocks(self):
        with patch.object(p, "platform_supported", return_value=True), patch.object(p.subprocess, "run", side_effect=subprocess.TimeoutExpired("fixture", 1)):
            self.assertIn("timed out", p.run(self.manifest)["reason"])


if __name__ == "__main__":
    unittest.main()
