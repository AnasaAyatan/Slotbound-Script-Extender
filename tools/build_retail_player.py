"""Build a separate, reproducible retail-enabled Windows player preview."""
from __future__ import annotations
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import build_player

EXTRA = (
    "src/manager/retail_runs.py", "src/manager/steam_autoload.py", "src/runtime/native_trial.py", "src/runtime/trial_evidence.py",
    "tools/Test-SBSERetail.ps1", "tools/Recover-SBSERetail.ps1", "tools/prepare_retail.py", "tools/retail_receipt.py",
    "sdk/slotbound/retail/observer.lua", "sdk/slotbound/retail/autoload_guard.lua", "sdk/slotbound/retail/lovely.toml",
    "sdk/slotbound/retail/isolation.lua", "sdk/slotbound/retail/isolation.toml",
    "docs/retail-lovely-trial.md", "docs/gameplay-scripting.md", "docs/cheat-menu.md",
    "docs/user-guide.md",
)
VERSION = "0.3.0-rc.1"


def build(wheel=None):
    items = build_player.player_items(wheel)
    for name in EXTRA:
        items[name] = build_player.source(name)
    for mid in ("sbse.run-metrics", "sbse.quartermaster","sbse.cheats"):
        files = {f"{mid}/{name}": build_player.source(f"examples/game/{mid}/{name}")
                 for name in ("mod.json", "main.lua")}
        items.update({"examples/game/" + key: value for key, value in files.items()})
        items[f"examples/{mid}.zip"] = build_player.archive(files)
    name = f"SBSE-{VERSION}-windows-x64" + ("-native-only" if wheel is None else "")
    items["RETAIL-PACKAGE.json"] = (json.dumps({"name":name,"version":VERSION,
        "bundle_lua51":wheel is not None,"steam_build":"27477013"}, sort_keys=True)+"\n").encode()
    items["START-HERE.txt"] = build_player.source("packaging/RETAIL-START-HERE.txt")
    items["install.py"] = build_player.source("packaging/install_retail.py")
    items["Install-SBSE.cmd"] = build_player.source("packaging/Install-SBSE.cmd").replace(b"\n",b"\r\n")
    items["SHA256SUMS.txt"] = build_player.checksums(items)
    return name, build_player.archive({f"{name}/{key}":value for key,value in items.items()})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--wheel",type=Path,help="Pin the optional bundled external Lua worker to the reviewed Windows wheel")
    args=parser.parse_args()
    name,data=build(args.wheel)
    args.output.mkdir(parents=True,exist_ok=True)
    output=args.output/(name+".zip")
    output.write_bytes(data)
    checksum=f"{sha256(data).hexdigest()}  {output.name}"
    output.with_suffix(".zip.sha256").write_text(checksum+"\n",encoding="ascii")
    print(checksum)


if __name__ == "__main__":
    main()
