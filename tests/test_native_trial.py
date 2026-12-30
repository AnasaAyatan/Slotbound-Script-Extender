"""Native trial export-contract and protected Lua coroutine tests."""
import ctypes as c
from pathlib import Path
import struct
import tempfile
import unittest

from src.runtime import native_trial as nt
from src.compatibility.pe_metadata import MetadataError
from test_integration_probe import synthetic_pe


def fixture(*, names=None, forwarded=False, alias=False):
    names = list(sorted(nt.REQUIRED)) if names is None else names
    raw = synthetic_pe(dll=True)
    count = len(names)
    pe = 0x80+24
    struct.pack_into("<II", raw, pe+112, 0x1000, 0x300)
    struct.pack_into("<IIIIII", raw, 0x200+16, 1, count, count, 0x1040, 0x1080, 0x10C0)
    for i, name in enumerate(names):
        struct.pack_into("<I", raw, 0x240+i*4, 0x1100 if forwarded else 0x1700+i)
        at = 0x300+i*32
        struct.pack_into("<I", raw, 0x280+i*4, 0x1000+at-0x200)
        struct.pack_into("<H", raw, 0x2C0+i*2, 0 if alias else i)
        val = name.encode("ascii")+b"\0"
        raw[at:at+len(val)] = val
    return raw


class ExportTests(unittest.TestCase):
    def examine(self, raw, **kwargs):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"lua51.dll"
            path.write_bytes(raw)
            return nt.named_exports(path, **kwargs)

    def test_exact_named_ordinals(self):
        actual = self.examine(fixture())
        expected = {name:i+1 for i,name in enumerate(sorted(nt.REQUIRED))}
        self.assertEqual(actual, expected)

    def test_refuse_alias_and_missing(self):
        for raw in (fixture(alias=True), fixture(names=list(sorted(nt.REQUIRED))[:-1])):
            with self.subTest(), self.assertRaises(MetadataError):
                self.examine(raw)

    def test_refuse_original_forwarders(self):
        with self.assertRaises(MetadataError):
            self.examine(fixture(forwarded=True))
        self.assertEqual(set(self.examine(fixture(forwarded=True), allow_forwarders=True)),
                         nt.REQUIRED)

    def test_refuse_non_lua_name(self):
        with self.assertRaises(MetadataError):
            self.examine(fixture(names=[*sorted(nt.REQUIRED), "OtherAPI"]))

    def test_only_resume_wrapped_and_ordinals_retained(self):
        exports = self.examine(fixture())
        original, bridge = nt.definitions(exports)
        self.assertIn("LIBRARY sbse_original_lua51.dll", original)
        self.assertEqual(set(original.splitlines()[2:]), {"    "+name for name in exports})
        self.assertIn(f"lua_resume=sbse_resume @{exports['lua_resume']}", bridge)
        for name, ordinal in exports.items():
            if name != "lua_resume":
                self.assertIn(f"{name}=sbse_original_lua51.{name} @{ordinal}", bridge)

    def test_invalid_export_rejected(self):
        valid = self.examine(fixture())
        for invalid in ({**valid, "lua_bad name": 200}, {**valid, "lua_new": 1},
                        {**valid, "lua_new": True}):
            with self.subTest(), self.assertRaises(MetadataError):
                nt.definitions(invalid)


class LuaJITWitnessTests(unittest.TestCase):
    def test_protected_fixed_chunk_preserves_first_resume(self):
        """Use the real LuaJIT ABI when its public symbols are available."""
        try:
            from lupa import luajit21
            dll = c.CDLL(luajit21.__file__)
            pointer = c.c_void_p
            signature = (
                ("luaL_newstate", pointer, ()),
                ("lua_newthread", pointer, (pointer,)),
                ("luaL_loadbuffer", c.c_int, (pointer,c.c_char_p,c.c_size_t,c.c_char_p)),
                ("lua_resume", c.c_int, (pointer,c.c_int)),
                ("lua_gettop", c.c_int, (pointer,)),
                ("lua_pcall", c.c_int, (pointer,c.c_int,c.c_int,c.c_int)),
                ("lua_tonumber", c.c_double, (pointer,c.c_int)),
                ("lua_close", None, (pointer,)),
            )
            for name, result, args in signature:
                function = getattr(dll, name)
                function.restype, function.argtypes = result, args
            callback_type = c.CFUNCTYPE(c.c_int, pointer)
            dll.lua_cpcall.restype = c.c_int
            dll.lua_cpcall.argtypes = (pointer, callback_type, pointer)
        except (ImportError, AttributeError, OSError):
            self.skipTest("Lupa LuaJIT public native exports unavailable")
        state = dll.luaL_newstate()
        self.assertTrue(state)
        try:
            thread = dll.lua_newthread(state)
            self.assertTrue(thread)
            source = b"return 73"
            self.assertEqual(dll.luaL_loadbuffer(thread,source,len(source),b"=host"),0)
            before = dll.lua_gettop(thread)
            values = []
            @callback_type
            def callback(L):
                fixed = b"local n = 19; return n * 7 + 4"
                values.append(dll.luaL_loadbuffer(L,fixed,len(fixed),b"=witness"))
                if values[-1] == 0:
                    values.append(dll.lua_pcall(L,0,1,0))
                    if values[-1] == 0:
                        values.append(dll.lua_tonumber(L,-1))
                return 0
            self.assertEqual(dll.lua_cpcall(thread,callback,None),0)
            self.assertEqual(values,[0,0,137.0])
            self.assertEqual(dll.lua_gettop(thread),before)
            self.assertEqual(dll.lua_resume(thread,0),0)
            self.assertEqual(dll.lua_tonumber(thread,-1),73.0)
        finally:
            dll.lua_close(state)
