"""Build a reviewed Windows companion archive from sources and a pinned Lua 5.1 wheel."""
import argparse
from hashlib import sha256
import io
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
NAME = "SBSE-Companion-0.2.0-windows-x64"
WHEEL_SHA = "b1335a5835b0a25ebdbc75cf0bda195e54d133e4d994877ef025e218c2e59db9"
MODULES = {
    "manager": ("__init__", "player", "app", "controller", "companion", "window_follow", "win_window"),
    "compatibility": ("check", "live", "probe", "pe_metadata"),
    "runtime": ("panels", "panel_worker", "session_plan", "package_runner"),
    "core": ("__init__", "packages", "profiles", "plugin_manifest", "recovery", "save_backup", "resolve_mods"),
}
SOURCES = ("src/compatibility/builds.json", "src/runtime/sbse_runtime.lua",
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


def build(wheel):
    raw = wheel.read_bytes()
    if sha256(raw).hexdigest() != WHEEL_SHA:
        raise ValueError("Expected official lupa 2.6 CPython 3.13 Windows x64 wheel")
    items = {name: source(name) for name in SOURCES}
    for package, names in MODULES.items():
        for module in names:
            path = f"src/{package}/{module}.py"
            items[path] = source(path)
    with ZipFile(io.BytesIO(raw)) as package:
        for file in ("__init__.py", "version.py", "lua51.cp313-win_amd64.pyd"):
            items["vendor/lupa/" + file] = package.read("lupa/" + file)
        items["vendor/Lupa-Lua-LICENSE.txt"] = package.read("lupa-2.6.dist-info/licenses/LICENSE.txt")
    for mid in STARTERS:
        files = {mid+"/"+file: source("examples/companion/"+mid+"/"+file)
                 for file in ("mod.json", "main.lua")}
        items.update({"examples/companion/" + key: data for key, data in files.items()})
        items["examples/"+mid+".zip"] = archive(files)
    items["Start-SBSE.cmd"] = source("packaging/Start-SBSE.cmd").replace(b"\n", b"\r\n")
    items["start.py"] = source("packaging/start.py")
    items["START-HERE.txt"] = source("packaging/START-HERE.txt")
    items["SHA256SUMS.txt"] = "".join(f"{sha256(v).hexdigest()}  {k}\n"
                                     for k, v in sorted(items.items())).encode()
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
