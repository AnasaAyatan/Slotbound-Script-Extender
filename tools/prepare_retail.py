"""Prepare an observation-only Lovely trial for the reviewed retail build."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.compatibility import check
from src.manager.controller import Manager
from src.runtime.game_export import add_starter, literal, STARTER
from src.runtime.package_runner import review

BUILD = "27477013"
SDK = ROOT / "sdk/slotbound/retail"
MODULES = ("runtime/sbse_runtime", "runtime/package_host", "runtime/game_session", "ui/game_menu")


def build_observer(token: str, evidence: Path) -> bytes:
    with TemporaryDirectory(prefix="SBSE-retail-review-") as temp:
        manager = Manager(Path(temp) / "state")
        add_starter(manager)
        summary, plan = review(manager, "luajit21")
        if summary["load_order"] != [STARTER] or len(plan["packages"]) != 1:
            raise ValueError("Only the bundled starter is supported in this trial")
        packages = plan["packages"]
    parts = [
        "-- SBSE retail observation adapter",
        "local modules = {}",
        "local function require(name) return assert(modules[name], 'Unknown SBSE module') end",
    ]
    for module in MODULES:
        parts += [f'modules["{module.split("/")[-1]}"]=(function()',
                  (ROOT / "src" / (module + ".lua")).read_text(encoding="utf-8-sig"), "end)()"]
    parts += ["local Observer=(function()", (SDK / "observer.lua").read_text(encoding="utf-8"), "end)()",
              "local packages=" + literal(packages),
              "local evidence=" + literal(str(evidence)),
              "local token=" + literal(token),
              r"""local function emit(kind,count,detail)
    local f=assert(io.open(evidence,"ab"))
    local ok=f:write(token," ",kind," ",tostring(count or 0),"\n")
    f:close()
    assert(ok,"Could not write trial evidence")
    if detail then
        local d=io.open(evidence..".error","ab")
        if d then d:write(tostring(detail):gsub("[%c]"," "):sub(1,500),"\n");d:close() end
    end
end
return Observer.boot(love,_G,packages,modules.game_session,modules.game_menu,emit)
"""]
    return ("\n".join(parts) + "\n").encode("utf-8")


def prepare(stage: Path, manifest: Path | None = None) -> dict:
    manifests = [manifest] if manifest else check.discover_manifests(check.registered_steam_roots())
    if len(manifests) != 1:
        raise ValueError("No unique Slotbound Steam manifest; specify -Manifest")
    info = check.inspect(manifests[0])
    if info["status"] != "baseline_match" or info["build_id"] != BUILD:
        raise ValueError("Retail trial refused: " + info["reason"])
    game = Path(info["game_directory"])
    for loader in ("winmm.dll", "version.dll"):
        path = game / loader
        if path.exists() or path.is_symlink():
            raise ValueError(f"Existing {loader}; do not overwrite another mod loader")
    stage = stage.absolute()
    if not stage.is_dir() or any(stage.iterdir()) or stage.is_symlink():
        raise ValueError("Use a new empty staging directory")
    if stage.resolve().is_relative_to(game.resolve()):
        raise ValueError("Stage outside the game installation")
    target = stage / "mods" / "SBSE"
    target.mkdir(parents=True, exist_ok=False)
    token = secrets.token_hex(16)
    evidence = stage / "evidence.txt"
    observer = build_observer(token, evidence)
    (target / "observer.lua").write_bytes(observer)
    (target / "lovely.toml").write_bytes((SDK / "lovely.toml").read_bytes())
    report = {"status": "prepared", "build_id": BUILD, "game": str(game),
              "manifest": str(manifests[0]), "mods": str(target.parent), "token": token,
              "evidence": str(evidence), "observer_sha256": hashlib.sha256(observer).hexdigest(),
              "effects_allowed": False, "in_game_execution_verified": False}
    (stage / "prepared.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--stage", type=Path, required=True)
    a = p.parse_args()
    try:
        print(json.dumps(prepare(a.stage, a.manifest), indent=2))
        return 0
    except (ValueError, OSError, RuntimeError) as exc:
        print(json.dumps({"status":"refused","reason":str(exc)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
