"""Build a reviewed Windows companion archive from sources and a pinned Lua 5.1 wheel."""
import argparse
from hashlib import sha256
import io
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
NAME = "SBSE-0.3.0-preview.2-windows-x64"
WHEEL_SHA = "b1335a5835b0a25ebdbc75cf0bda195e54d133e4d994877ef025e218c2e59db9"
MODULES = {
    "manager": ("__init__", "player", "app", "controller", "settings_dialog", "companion", "window_follow", "win_window"),
    "compatibility": ("check", "live", "probe", "pe_metadata"),
    "runtime": ("abi_probe", "game_loader_test", "game_export", "panels", "panel_worker", "session_plan", "package_runner"),
    "core": ("__init__", "packages", "profiles", "plugin_manifest", "recovery", "save_backup", "resolve_mods"),
}
SOURCES = ("sdk/slotbound/sbse_loader.lua", "tests/lua/test_game_loader.lua",
           "tools/Test-SBSEGameLoader.ps1", "tools/test_loader.py", "docs/game-loader.md",
           "docs/game-addon.md", "src/runtime/game_session.lua", "src/runtime/slotbound_addon.lua",
           "src/runtime/love_game.lua", "src/ui/game_menu.lua", "src/compatibility/builds.json", "src/runtime/sbse_runtime.lua",
           "src/runtime/package_host.lua", "docs/companion-sdk.md", "docs/mod-manifest.md")
STARTERS = ("sbse.clock", "sbse.waves")


def source(filename):
    return (ROOT / filename).read_text(encoding="utf-8-sig").encode("utf-8")


def archive(items):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as bundle:
        for key, value in sorted(items.items()):
            item = ZipInfo(key)
            item.create_system = 0
            item.external_attr = 0x20
            bundle.writestr(item, value)
    return stream.getvalue()


def player_items(wheel):
    # A missing wheel is permitted only for the separate native-only retail
    # artifact. The stable companion entrypoint below still requires a wheel.
    raw = wheel.read_bytes() if wheel is not None else None
    if raw is not None and sha256(raw).hexdigest() != WHEEL_SHA:
        raise ValueError("Expected official lupa 2.6 CPython 3.13 Windows x64 wheel")
    items = {name: source(name) for name in SOURCES}
    for package, names in MODULES.items():
        for module in names:
            path = f"src/{package}/{module}.py"
            items[path] = source(path)
    if raw is not None:
        with ZipFile(io.BytesIO(raw)) as package:
            for file in ("__init__.py", "version.py", "lua51.cp313-win_amd64.pyd"):
                items["vendor/lupa/" + file] = package.read("lupa/" + file)
            items["vendor/Lupa-Lua-LICENSE.txt"] = package.read("lupa-2.6.dist-info/licenses/LICENSE.txt")
    for mid in STARTERS:
        files = {mid+"/"+file: source("examples/companion/"+mid+"/"+file)
                 for file in ("mod.json", "main.lua")}
        items.update({"examples/companion/" + key: data for key, data in files.items()})
        items["examples/"+mid+".zip"] = archive(files)
    provision = {f"sbse.provisions/{file}": source("examples/game/sbse.provisions/" + file)
                 for file in ("mod.json", "main.lua")}
    items.update({"examples/game/" + key: data for key, data in provision.items()})
    items["examples/sbse.provisions.zip"] = archive(provision)
    items["Start-SBSE.cmd"] = source("packaging/Start-SBSE.cmd").replace(b"\n", b"\r\n")
    items["start.py"] = source("packaging/start.py")
    items["START-HERE.txt"] = source("packaging/START-HERE.txt")
    return items


def checksums(items):
    return "".join(f"{sha256(v).hexdigest()}  {k}\n" for k, v in sorted(items.items())).encode()


def build(wheel):
    if wheel is None:
        raise ValueError("Stable companion archive requires a pinned Lua wheel")
    items = player_items(wheel)
    items["SHA256SUMS.txt"] = checksums(items)
    return archive({NAME+"/"+k: v for k, v in items.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = build(args.wheel)
    args.output.mkdir(exist_ok=True, parents=True)
    path = args.output / (NAME + ".zip")
    path.write_bytes(data)
    result = f"{sha256(data).hexdigest()}  {path.name}"
    path.with_suffix(".zip.sha256").write_bytes((result+"\n").encode("ascii"))
    print(result)
