"""Run only checked-in, trusted SBSE Lua tests and SDK examples; no game access."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]



def to_lua(lua, value):
    """Convert the trusted example descriptor to ordinary Lua tables."""
    if isinstance(value, dict):
        return lua.table_from({k: to_lua(lua, v) for k, v in value.items()})
    if isinstance(value, list):
        return lua.table_from([to_lua(lua, v) for v in value])
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=["lua51", "luajit21"], default="lua51")
    args = parser.parse_args()
    try:
        if args.engine == "lua51":
            from lupa.lua51 import LuaRuntime
        else:
            from lupa.luajit21 import LuaRuntime
    except ImportError:
        print("Install the optional development dependency from requirements-dev-lua.txt.", file=sys.stderr)
        return 2
    original_cwd = Path.cwd()
    try:
        os.chdir(ROOT)
        sys.path.insert(0, str(ROOT))
        from src.runtime.mock_plan import example_plan
        if args.engine == "luajit21":
            from src.runtime.abi_probe import smoke_source
            lua = LuaRuntime(register_eval=False, register_builtins=False)
            result = lua.execute(smoke_source()[0].decode("utf-8"))
            assert result[0] == "Lua 5.1" and result[-1] == "SBSE_ABI_OK"
            print("PASS: original ABI diagnostic Lua source (independent test interpreter)")

        lua = LuaRuntime(register_eval=False, register_builtins=False)
        print(f"tests/lua/test_runtime.lua: {lua.eval('_VERSION')} ({args.engine})", flush=True)
        lua.execute((ROOT / "tests/lua/test_runtime.lua").read_text(encoding="utf-8"))
        plan = example_plan(["example.hello"], {"example.hello": {"greeting": "SBSE"}})
        if plan["status"] != "plan_valid":
            raise RuntimeError(f"Mock plan blocked: {plan['errors']}")
        lua = LuaRuntime(register_eval=False, register_builtins=False)
        print("Resolved mock demonstration:", ", ".join(plan["load_order"]), flush=True)
        run = lua.execute((ROOT / "sdk/mock_examples/run.lua").read_text(encoding="utf-8"))
        run(to_lua(lua, plan))
        from tempfile import TemporaryDirectory
        from src.manager.native_preview import PreviewBridge, PersistentBridge

        lua = LuaRuntime(register_eval=False, register_builtins=False)
        print(f"tests/lua/test_native_menu.lua: {lua.eval('_VERSION')} ({args.engine})", flush=True)
        model = lua.execute((ROOT / "tests/lua/test_native_menu.lua").read_text(encoding="utf-8"))
        with TemporaryDirectory() as folder:
            bridge = PreviewBridge(Path(folder))
            client = model.new(str(bridge.mailbox))
            assert client.refresh()
            sent = client.send("unrequest", lua.table_from(["example.hello"]))
            assert sent is True, sent
            assert bridge.poll()
            assert client.refresh()
            assert client.view.ack == 1 and client.pending is None
            assert bridge.manager.snapshot()["plan"]["load_order"] == []
            print("PASS: Lua-to-Python native action round trip")

        with TemporaryDirectory() as folder:
            demo = PreviewBridge(Path(folder))
            bridge = PersistentBridge(demo.manager.root, Path(folder))
            try:
                wrong_mode = model.new(str(bridge.mailbox))
                assert not wrong_mode.refresh() and wrong_mode.disabled
                client = model.new(str(bridge.mailbox), "persistent")
                assert client.refresh() and client.view.mode == "persistent"
                assert client.send("backup", lua.table_from([])) is True
                assert bridge.poll() and client.refresh()
                assert "No save source" in client.view.message
                assert client.send("unrequest", lua.table_from(["example.hello"])) is True
                assert bridge.poll() and client.refresh()
                assert client.view.ack == 2 and client.pending is None
                assert bridge.manager.snapshot()["plan"]["load_order"] == []
                print("PASS: Persistent native action round trip and mode isolation")
                # Simulate LÖVE's DroppedFile interface using the original inert ZIP.
                # File bytes stay in Lua; the request never contains a source path.
                dropped = lua.execute("""
                    return function(path)
                        local f
                        return {
                            getFilename=function() return path end,
                            open=function() f=assert(io.open(path,"rb")); return true end,
                            getSize=function() local n=f:seek("end"); f:seek("set"); return n end,
                            read=function(_,n) local s=f:read(n) or ""; return s,#s end,
                            close=function() f:close() end
                        }
                    end
                """)
                source = demo.workspace / "archives/example.hello-1.1.0.zip"
                staged = client.stage_zip(dropped(str(source)))
                assert staged is True, staged
                assert bridge.poll() and client.refresh()
                assert client.view["import"].action == "update"
                assert bridge.manager.snapshot()["mods"][1]["version"] == "1.0.0"
                digest = client.view["import"].sha256
                assert client.send("apply_zip", lua.table_from([digest])) is True
                assert bridge.poll() and client.refresh()
                assert client.view["import"] is None
                assert bridge.manager.snapshot()["mods"][1]["version"] == "1.1.0"
                assert bridge.manager.snapshot()["history"][0]["version"] == "1.0.0"
                print("PASS: DroppedFile ZIP staging, review, confirmation and retained update round trip")
                settings = client.view.settings["example.hello"]
                assert len(settings) == 3
                for key, value in [("notice_count", "9"), ("show_notice", "false"), ("notice_style", "Compact")]:
                    assert client.send("set_setting", lua.table_from(["example.hello", key, value])) is True
                    assert bridge.poll() and client.refresh()
                config = bridge.manager.snapshot()["mods"][1]["config"]
                assert config == {"greeting": "SBSE", "notice_count": 9, "show_notice": False,
                                  "notice_style": "Compact"}
                assert client.send("reset_settings", lua.table_from(["example.hello"])) is True
                assert bridge.poll() and client.refresh()
                assert bridge.manager.snapshot()["mods"][1]["config"] == {"greeting": "SBSE"}
                print("PASS: native declared setting and reset round trip")
                assert client.send("new_profile", lua.table_from([])) is True
                assert bridge.poll() and client.refresh()
                assert client.view.profile == "profile-1"
                assert client.send("profile", lua.table_from(["default"])) is True
                assert bridge.poll() and client.refresh()
                assert client.send("delete_profile", lua.table_from(["profile-1"])) is True
                assert bridge.poll() and client.refresh()
                assert len(client.view.profiles) == 1
                snapshot = bridge.manager.snapshot()["backups"][0]["snapshot"]
                assert client.send("export", lua.table_from([snapshot])) is True
                assert bridge.poll() and client.refresh()
                assert "Exported verified copy" in client.view.message
                assert len(list((bridge.manager.root / "save-exports").iterdir())) == 1
                print("PASS: Native profile creation/deletion and verified save export round trip")
            finally:
                bridge.close()

        lua = LuaRuntime(register_eval=False, register_builtins=False)
        print(f"tests/lua/test_host_overlay.lua: {lua.eval('_VERSION')} ({args.engine})", flush=True)
        lua.execute((ROOT / "tests/lua/test_host_overlay.lua").read_text(encoding="utf-8"))
        lua = LuaRuntime(register_eval=False, register_builtins=False)
        print(f"tests/lua/test_cooperative_adapter.lua: {lua.eval('_VERSION')} ({args.engine})", flush=True)
        reference_host = lua.execute((ROOT / "tests/lua/test_cooperative_adapter.lua").read_text(encoding="utf-8"))
        from src.runtime.adapter_receipt import read_receipt
        with TemporaryDirectory() as folder:
            bridge = PreviewBridge(Path(folder))
            reference_host(str(bridge.mailbox))
            report = read_receipt(bridge.mailbox / "adapter-receipt.txt")
            assert report["status"] == "adapter_preview_passed"
            assert report["frames"] == report["opens"] == report["closes"] == report["draws"] == 1
            print("PASS: Cooperative reference host lifecycle receipt round trip")
        from src.runtime.package_runner import create_examples, review, execute_snapshot
        with TemporaryDirectory() as folder:
            manager = create_examples(Path(folder))
            manager.set_config("sbse.example-hello", "notice_count", "7", "default")
            approval, snapshot = review(manager, args.engine)
            receipt = execute_snapshot(snapshot, approval["approval_sha256"])
            assert receipt["status"] == "package_execution_passed", receipt
            assert [p["status"] for p in receipt["plugins"]] == ["stopped", "stopped"]
            assert any(e["message"] == "Wave 1: 7 notices" for e in receipt["logs"])
            assert receipt["game_loaded"] is False and receipt["runtime_allowed"] is False
            print("PASS: actual installed ZIP entrypoints, dependency lifecycle and profile configuration")
            lua = LuaRuntime(register_eval=False, register_builtins=False)
            combined = lua.execute((ROOT / "tests/lua/test_host_session.lua").read_text(encoding="utf-8"))
            bridge = PersistentBridge(manager.root, Path(folder))
            try:
                def current_approval():
                    return review(manager, args.engine)[0]["approval_sha256"]
                session, client = combined(str(bridge.mailbox), to_lua(lua, snapshot["packages"]),
                                           approval["approval_sha256"], approval["profile"], current_approval)
                assert bridge.poll() and client.refresh()
                assert bridge.manager.snapshot()["plan"]["load_order"] == []
                assert session.is_open() and session.draw() and session.shutdown()
                assert session.report().phase == "stopped"
                print("PASS: real installed packages + persistent native manager; unload before profile change")
            finally:
                bridge.close()



    finally:
        os.chdir(original_cwd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
