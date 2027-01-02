"""Prepare a reviewed SBSE profile for the retail Lovely loader."""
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
from src.manager.controller import Manager, ERRORS
from src.core.profiles import default_state_dir
from src.core.save_backup import SaveBackups
from src.runtime.native_trial import game_closed
from src.runtime.game_export import add_starter, literal, STARTER
from src.runtime.package_runner import review

BUILD = "27477013"
SDK = ROOT / "sdk/slotbound/retail"
MODULES = ("runtime/sbse_runtime", "runtime/package_host", "runtime/game_session", "ui/game_menu")


def build_observer(token: str, evidence: Path, packages=None, *, profile="Retail observation",
                   starter=True, isolated=False, allow_effects=False, direct_save_dir=None) -> bytes:
    if direct_save_dir is not None and (isolated or allow_effects):
        raise ValueError("Direct local cheats and isolated effects are separate modes")
    if packages is None:
        with TemporaryDirectory(prefix="SBSE-retail-review-") as temp:
            manager = Manager(Path(temp) / "state")
            add_starter(manager)
            summary, plan = review(manager, "luajit21")
            if summary["load_order"] != [STARTER]:
                raise ValueError("Unexpected bundled starter")
            packages = plan["packages"]
    if not 1 <= len(packages) <= 32:
        raise ValueError("Retail adapter supports 1–32 packages")
    parts = [
        "-- SBSE retail observation adapter",
        'local isolation_guard=package.loaded["sbse_retail_isolation"]',
        "local modules = {}",
        "local function require(name) return assert(modules[name], 'Unknown SBSE module') end",
    ]
    for module in MODULES:
        parts += [f'modules["{module.split("/")[-1]}"]=(function()',
                  (ROOT / "src" / (module + ".lua")).read_text(encoding="utf-8-sig"), "end)()"]
    options = dict(profile=profile, starter=starter, isolated=isolated, allow_effects=allow_effects)
    if direct_save_dir is not None:
        options.update(direct_cheats=True, direct_save_dir=str(direct_save_dir))
    parts += ["local Observer=(function()", (SDK / "observer.lua").read_text(encoding="utf-8"), "end)()",
              "local packages=" + literal(packages),
              "local evidence=" + literal(str(evidence)),
              "local token=" + literal(token),
              "local options=" + literal(options),
              "options.guard=isolation_guard",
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
return Observer.boot(love,_G,packages,modules.game_session,modules.game_menu,emit,options)
"""]
    raw = ("\n".join(parts) + "\n").encode("utf-8")
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError("Retail bundle exceeds 8 MiB")
    return raw


def find_manifest(manifest=None):
    manifests = [manifest] if manifest else check.discover_manifests(check.registered_steam_roots())
    if len(manifests) != 1:
        raise ValueError("No unique Slotbound Steam manifest; specify -Manifest")
    return manifests[0]


def review_profile(state_dir=None, manifest=None):
    manifest = find_manifest(manifest)
    info = check.inspect(manifest)
    if info["status"] != "baseline_match" or info["build_id"] != BUILD:
        raise ValueError("Retail profile requires the reviewed build")
    summary, payload = review(Manager(state_dir or default_state_dir()), "luajit21",
                              scan_game=True, manifest=manifest)
    if len(payload["packages"]) > 32:
        raise ValueError("Retail adapter supports up to 32 packages")
    summary.update(mode="retail", build_id=BUILD, manifest=str(manifest))
    return summary, payload


def guard_digest():
    return hashlib.sha256((SDK / "isolation.lua").read_bytes() +
                          (SDK / "isolation.toml").read_bytes()).hexdigest()


def verify_proof(stage):
    from tools.retail_receipt import report, _read_text
    stage = stage.resolve(strict=True)
    previous = json.loads(_read_text(stage / "prepared.json", 65536))
    receipt = json.loads(_read_text(stage / "receipt.json", 1024 * 1024))
    if not isinstance(previous,dict) or not isinstance(receipt,dict) or not isinstance(receipt.get("save_audit"),dict):
        raise ValueError("Invalid isolation proof metadata")
    raw = report(stage, True, receipt.get("loader_cleanup", "unknown"))
    trace=raw.get("observation_trace",{})
    if not (previous.get("isolation_requested") is True and previous.get("offline_confirmed") is True
            and previous.get("effects_allowed") is False and previous.get("guard_sha256") == guard_digest()
            and raw["isolation_ready"] and raw["isolation_shutdown"]
            and raw["gameplay_observation_threshold_met"] and raw["loader_cleanup"] == "removed"
            and raw["profile_activation_complete"] is True
            and (raw["packages_loaded"] or 0)>0 and raw["packages_loaded"]==raw["packages_active"]
            and raw["runtime_package_failures_observed"] == 0 and raw["runtime_package_blocks_observed"] == 0
            and trace.get("update_hook_missing")==0 and trace.get("draw_hook_missing")==0
            and trace.get("fallback_active_samples")==0
            and receipt.get("save_audit", {}).get("status") == "unchanged"):
        raise ValueError("A successful effect-blocked isolated gameplay receipt is required")
    if (receipt.get("build_id")!=BUILD or receipt.get("profile_name")!=previous.get("profile_name")
            or receipt.get("isolation_requested") is not True
            or receipt.get("effects_allowed") is not False
            or receipt.get("isolation_ready") is not True or receipt.get("isolation_shutdown") is not True):
        raise ValueError("Isolation receipt does not match the completed trial")
    return previous


def verify_effect_target(proof, save_dir, manifest):
    previous=verify_proof(proof)
    if (save_dir is None or not isinstance(previous.get("save_dir"),str) or not isinstance(previous.get("manifest"),str)
            or Path(previous["save_dir"]).resolve(strict=True)!=Path(save_dir).resolve(strict=True)
            or Path(previous["manifest"]).resolve()!=Path(manifest).resolve()):
        raise ValueError("Use the same verified stock save folder and installation as the isolation proof")
    return previous


def prepare(stage: Path, manifest: Path | None = None, *, profile=False, expect=None,
            state_dir=None, isolate=False, confirm_offline=False, save_dir=None,
            enable_effects=False, isolation_proof=None) -> dict:
    manifest = find_manifest(manifest)
    info = check.inspect(manifest)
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
    packages, summary = None, None
    if profile:
        summary, payload = review_profile(state_dir, manifest)
        if not expect or summary["approval_sha256"] != expect:
            raise ValueError("Profile approval missing or stale; review again")
        versions = {p["id"]: p["version"] for p in summary["packages"]}
        packages = [dict(p, version=versions[p["id"]]) for p in payload["packages"]]
    if enable_effects:
        if not isolate or isolation_proof is None:
            raise ValueError("Effects require an isolated session and prior successful isolation proof")
        verify_effect_target(isolation_proof, save_dir, manifest)
    isolation = {}
    token = secrets.token_hex(16)
    if isolate:
        if not confirm_offline or save_dir is None or not game_closed():
            raise ValueError("Close the game, confirm Steam offline/disconnected, and specify stock save directory")
        save_dir = save_dir.absolute()
        if not (save_dir / "save_fallback.dat").is_file():
            raise ValueError("Select the actual stock save directory containing save_fallback.dat")
        backup = SaveBackups(state_dir or default_state_dir())
        saved = backup.create(save_dir, confirm_closed=True)
        backup.verify(saved["snapshot"])
        identity = "sbse_retail_" + token
        expected = save_dir.resolve().parent / identity
        if expected.exists() or expected.is_symlink():
            raise ValueError("Disposable identity already exists")
        isolation = dict(isolation_requested=True, offline_confirmed=True, identity=identity,
                         isolated_save_dir=str(expected), save_dir=str(save_dir), backup_state=str(backup.state),
                         backup_snapshot=saved["snapshot"], guard_sha256=guard_digest(),
                         isolation_proof=str(isolation_proof.resolve()) if isolation_proof else None)
    target = stage / "mods" / "SBSE"
    target.mkdir(parents=True, exist_ok=False)
    evidence = stage / "evidence.txt"
    observer = build_observer(token, evidence, packages,
                              profile=summary["profile"] if summary else "Retail observation",
                              starter=not profile, isolated=isolate, allow_effects=enable_effects)
    (target / "observer.lua").write_bytes(observer)
    manifest_bytes = (SDK / "lovely.toml").read_bytes()
    if isolate:
        manifest_bytes += b"\n" + (SDK / "isolation.toml").read_bytes()
        guard = "local Guard=(function()\n" + (SDK / "isolation.lua").read_text(encoding="utf-8") + "\nend)()\n"
        guard += "return Guard.install(love," + literal(identity) + "," + literal(str(expected)) + ")\n"
        (target / "isolation.lua").write_text(guard, encoding="utf-8")
    (target / "lovely.toml").write_bytes(manifest_bytes)
    report = {"status": "prepared", "build_id": BUILD, "game": str(game),
              "manifest": str(manifest), "mods": str(target.parent), "token": token,
              "evidence": str(evidence), "observer_sha256": hashlib.sha256(observer).hexdigest(),
              "effects_allowed": enable_effects, "in_game_execution_verified": False,
              "isolation_requested": isolate, "profile_name": summary["profile"] if summary else "Retail observation",
              "packages": summary["packages"] if summary else [{"id": STARTER}],
              "approval_sha256": expect if profile else None, **isolation}
    (stage / "prepared.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path)
    p.add_argument("--stage", type=Path)
    p.add_argument("--review-profile", action="store_true")
    p.add_argument("--profile", action="store_true")
    p.add_argument("--state-dir", type=Path)
    p.add_argument("--expect")
    p.add_argument("--isolate", action="store_true")
    p.add_argument("--confirm-offline", action="store_true")
    p.add_argument("--save-dir", type=Path)
    p.add_argument("--enable-effects", action="store_true")
    p.add_argument("--isolation-proof", type=Path)
    a = p.parse_args()
    try:
        if a.review_profile:
            result, _ = review_profile(a.state_dir, a.manifest)
        else:
            if not a.stage:
                raise ValueError("--stage is required")
            result = prepare(a.stage, a.manifest, profile=a.profile, expect=a.expect,
                             state_dir=a.state_dir, isolate=a.isolate, confirm_offline=a.confirm_offline,
                             save_dir=a.save_dir, enable_effects=a.enable_effects,
                             isolation_proof=a.isolation_proof)
        print(json.dumps(result, indent=2))
        return 0
    except ERRORS as exc:
        print(json.dumps({"status":"refused","reason":str(exc)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
