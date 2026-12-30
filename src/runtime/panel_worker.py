"""Private line protocol for the external Lua panel host. Only reviewed code enters."""
import json
from pathlib import Path
import sys

MAX_REQUEST = 8 * 1024 * 1024
MAX_REPLY = 1024 * 1024


def start(packages, connected):
    directory = Path(__file__).resolve().parent
    # Player archives ship the reviewed Lua 5.1 module beside the worker.
    vendor = directory.parents[1] / "vendor"
    if vendor.is_dir():
        sys.path.insert(0, str(vendor))
    from lupa.lua51 import LuaRuntime
    lua = LuaRuntime(register_eval=False, register_builtins=False, max_memory=64 * 1024 * 1024)
    lua.globals().package.loaded["sbse_runtime"] = lua.execute(
        (directory / "sbse_runtime.lua").read_text(encoding="utf-8"))
    factory = lua.execute((directory / "package_host.lua").read_text(encoding="utf-8"))
    state = {"connected": connected, "playing": False, "menu": True}
    host = factory.new(lua.table_from(dict(contract_version=1, mode="standalone",
        runtime_allowed=False, packages=packages, state=state), recursive=True))
    host.start()
    return lua, host, state


def render(host):
    panels = []
    rows = host.panels()
    for i in range(1, len(rows)+1):
        row = rows[i]
        panels.append(dict(id=row.id, title=row.title, value=row.value,
                           buttons=[row.buttons[j] for j in range(1, len(row.buttons)+1)]))
    report = host.report()
    plugins = [[report.plugins[i].id, report.plugins[i].status]
               for i in range(1, len(report.plugins)+1)]
    messages = []
    for i in range(max(1, len(report.logs)-5), len(report.logs)+1):
        item = report.logs[i]
        messages.append(f"{item.mod_id} [{item.level}] {item.message[:180]}")
    return dict(panels=panels, plugins=plugins, messages=messages, phase=report.phase)


def main():
    host = None
    while raw := sys.stdin.buffer.readline(MAX_REQUEST + 2):
        if len(raw) > MAX_REQUEST + 1 or not raw.endswith(b"\n"):
            raise ValueError("Request too large")
        msg = json.loads(raw)
        op = msg["op"]
        if host is None and op == "start":
            lua, host, state = start(msg["packages"], msg["connected"])
        elif op == "tick" and host is not None:
            changed = msg["menu"] != state["menu"]
            state.update(menu=msg["menu"], playing=msg["playing"], connected=msg["connected"])
            host.set_state(lua.table_from(state))
            if changed:
                host.emit("host.menu_changed", lua.table_from(dict(open=state["menu"])))
            host.emit("host.frame", lua.table_from(dict(dt=msg["dt"], **state)))
        elif op == "action" and host is not None:
            host.action(msg["id"], msg["index"])
        elif op == "stop" and host is not None:
            host.stop()
        else:
            raise ValueError("Invalid worker command")
        response = json.dumps(render(host), ensure_ascii=True, allow_nan=False)
        if len(response) > MAX_REPLY:
            raise ValueError("Reply too large")
        print(response, flush=True)
        if op == "stop":
            return


if __name__ == "__main__":
    main()
