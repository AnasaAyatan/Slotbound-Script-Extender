"""Internal independent Lua process. Reads only the reviewed code snapshot."""
from __future__ import annotations

import json
from pathlib import Path
import sys

MAX_INPUT = 8 * 1024 * 1024


def main():
    raw = sys.stdin.buffer.read(MAX_INPUT + 1)
    if len(raw) > MAX_INPUT:
        raise ValueError("Input limit")
    data = json.loads(raw)
    if data["engine"] == "lua51":
        from lupa.lua51 import LuaRuntime
    elif data["engine"] == "luajit21":
        from lupa.luajit21 import LuaRuntime
    else:
        raise ValueError("Unsupported engine")
    # Lupa objects stay in the worker. There are no Python callbacks or
    # host-provided Python objects in the package environment.
    lua = LuaRuntime(register_eval=False, register_builtins=False, encoding="utf-8")
    directory = Path(__file__).resolve().parent
    runtime = lua.execute((directory / "sbse_runtime.lua").read_text(encoding="utf-8"))
    lua.globals().package.loaded["sbse_runtime"] = runtime
    host = lua.execute((directory / "package_host.lua").read_text(encoding="utf-8"))

    def to_lua(value):
        if isinstance(value, dict):
            return lua.table_from({k: to_lua(v) for k, v in value.items()})
        if isinstance(value, list):
            return lua.table_from([to_lua(v) for v in value])
        return value

    instance = host.new(to_lua({"contract_version": 1, "mode": "standalone",
                               "runtime_allowed": False, "packages": data["packages"],
                               "state": {"wave": 0, "test": True}}))
    instance.start()
    instance.set_state(to_lua({"wave": 1, "test": True}))
    instance.emit("wave.started", to_lua({"number": 1}))
    instance.emit("host.frame", to_lua({"dt": 0.016}))
    instance.emit("inventory.changed", to_lua({"item": "test_token", "quantity": 2}))
    instance.emit("wave.finished", to_lua({"number": 1}))
    instance.stop()
    report = instance.report()
    # Preserve index order explicitly, rather than relying on Lua's pairs order.
    plugins = [{k: report.plugins[i][k] for k in ("id", "status")}
               for i in range(1, len(report.plugins)+1)]
    logs = [{k: report.logs[i][k] for k in ("mod_id", "level", "message")}
            for i in range(1, len(report.logs)+1)]
    print(json.dumps({"mode": report.mode, "phase": report.phase, "api_version": report.api_version,
                      "runtime_allowed": report.runtime_allowed, "plugins": plugins,
                      "logs": logs}, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
