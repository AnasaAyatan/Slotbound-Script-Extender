"""Read a staged retail trial receipt without launching or altering the game."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import subprocess

BUILD = "27477013"
MAX_EVIDENCE_BYTES = 1024 * 1024
MAX_DIAGNOSTIC_BYTES = 16 * 1024
MILESTONES = ("boot", "ready", "frame", "menu_open", "menu_draw", "menu_close", "shutdown")


def _read_text(path: Path, maximum: int, *, optional: bool = False) -> str:
    if path.is_symlink():
        raise ValueError(f"Linked receipt file: {path.name}")
    if optional and not path.exists():
        return ""
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError(f"Receipt file exceeds size limit: {path.name}")
    return data.decode("utf-8-sig", errors="replace")


def report(stage: Path, gameplay: bool = False, cleanup: str = "unknown", *, managed: bool = False) -> dict:
    stage = stage.resolve(strict=True)
    plan = json.loads(_read_text(stage / "prepared.json", 65536))
    token = plan.get("token")
    if (plan.get("status") != "prepared" or plan.get("build_id") != BUILD
            or type(plan.get("effects_allowed")) is not bool
            or (plan["effects_allowed"] and not (plan.get("isolation_requested") and
                                                  plan.get("offline_confirmed") and plan.get("isolation_proof")))
            or not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{32}", token)):
        raise ValueError("Not a reviewed retail trial directory")
    # Read only fixed, local files rather than an arbitrary path supplied by the plan.
    pattern = re.compile(re.escape(token) + r" ([a-z_]+) ([0-9]{1,9})")
    events = []
    names = []
    waves = []
    spins = []
    observation_trace = {}
    for line in _read_text(stage / "evidence.txt", MAX_EVIDENCE_BYTES, optional=True).splitlines():
        match = pattern.fullmatch(line)
        if not match:
            continue
        name, count = match.group(1), int(match.group(2))
        events.append(f"{name} {count}")
        names.append(name)
        if name in ("wave", "spin"):
            (waves if name == "wave" else spins).append(count)
        elif name.startswith("trace_"):
            observation_trace[name.removeprefix("trace_")] = count
    diagnostic = _read_text(stage / "evidence.txt.error", MAX_DIAGNOSTIC_BYTES, optional=True) or None
    # Require ordered milestones, even if other observation records appear between them.
    index = 0
    for name in names:
        if index < len(MILESTONES) and name == MILESTONES[index]:
            index += 1
    reported_write = any(name.startswith(("effect_", "cheat_")) for name in names)
    unexpected_write = reported_write and not (plan["effects_allowed"] and "isolation_ready" in names)
    errors = "adapter_error" in names or "isolation_lost" in names or diagnostic is not None or unexpected_write
    title_passed = index == len(MILESTONES) and not errors
    wave_count = waves[-1] if waves else 0
    spin_count = spins[-1] if spins else 0
    # These are observed counts, not validation against the player's actual actions.
    gameplay_threshold = title_passed and wave_count >= 1 and spin_count >= 3
    status = ("retail_gameplay_observation_threshold_met" if gameplay_threshold
              else "retail_gameplay_observation_incomplete") if gameplay and title_passed else (
        "retail_title_trial_passed" if title_passed else "retail_trial_incomplete")
    loaded = next((int(e.split()[1]) for e in events if e.startswith("packages_loaded ")), None)
    active = next((int(e.split()[1]) for e in events if e.startswith("packages_active ")), None)
    activation_complete = None if loaded is None or active is None else loaded == active
    failed = max((int(e.split()[1]) for e in events if e.startswith("packages_failed ")),default=0)
    blocked = max((int(e.split()[1]) for e in events if e.startswith("packages_blocked ")),default=0)
    if activation_complete is False:
        status = "retail_profile_activation_incomplete"
    isolated = plan.get("isolation_requested") is True
    isolation_ready = "isolation_ready" in names
    isolation_shutdown = "isolation_shutdown" in names
    findings = []
    if observation_trace:
        if observation_trace.get("fallback_samples", 0):
            findings.append("main_loop_fallback_sampled_game")
        if observation_trace.get("update_hook_missing", 0):
            findings.append("game_update_callback_replaced")
        if observation_trace.get("draw_hook_missing", 0):
            findings.append("game_draw_callback_replaced")
        if observation_trace.get("reel_without_wave", 0):
            findings.append("reel_phase_observed_before_wave_identity")
        if not observation_trace.get("reel_phase", 0):
            findings.append("no_reel_phase_observed")
        elif not observation_trace.get("raw_spin_rises", 0):
            findings.append("reel_phase_without_observed_spin_edge")
        elif observation_trace.get("raw_spin_falls", 0) > observation_trace.get("eligible_spin_falls", 0):
            findings.append("raw_reel_completion_without_eligible_event")
    # A normal manager launch is not a QA trial. It may finish cleanly
    # without opening F10 or playing any particular number of waves/spins.
    # Preserve independent trial thresholds for the effects proof.
    session_steps=("boot","ready","frame","shutdown")
    session_index=0
    for name in names:
        if session_index<len(session_steps) and name==session_steps[session_index]:
            session_index+=1
    session_completed = (session_index==len(session_steps)
                         and not errors and activation_complete is True and loaded>0 and failed==0 and blocked==0
                         and cleanup == "removed"
                         and (not isolated or (isolation_ready and isolation_shutdown)))
    if managed:
        status = "retail_session_completed" if session_completed else "retail_session_incomplete"
    if isolated and not (isolation_ready and isolation_shutdown):
        status = "retail_isolation_incomplete"
    return {
        "status": status,
        **({"managed_session": True,"session_completed": session_completed} if managed else {}),
        "build_id": BUILD,
        "startup_hook": "boot" in names,
        "starter_activated": "ready" in names,
        "game_frame_observed": "frame" in names,
        "f10_render_and_close": all(n in names for n in ("menu_open", "menu_draw", "menu_close")),
        "clean_shutdown": "shutdown" in names,
        "loader_cleanup": cleanup,
        "effects_allowed": plan["effects_allowed"] and isolation_ready,
        "isolation_requested": isolated,
        "isolation_ready": isolation_ready,
        "isolation_shutdown": isolation_shutdown,
        "profile_name": plan.get("profile_name", "Retail observation"),
        "profile_activation_complete": activation_complete,
        "runtime_package_failures_observed": failed,
        "runtime_package_blocks_observed": blocked,
        "packages_active": next((int(e.split()[1]) for e in reversed(events) if e.startswith("packages_active ")), None),
        "packages_loaded": next((int(e.split()[1]) for e in reversed(events) if e.startswith("packages_loaded ")), None),
        "observed_effect_uses": {kind: names.count("effect_" + kind)
                                 for kind in ("free_spins", "heal_allies", "grant_coins")},
        "observed_cheat_uses": {kind: names.count("cheat_" + kind) for kind in
                               ("grant_coins","free_spins","heal_allies","grant_essence","grant_rerolls",
                                "floor_coins","floor_credits")},
        "in_game_execution_verified": "ready" in names and "frame" in names,
        "gameplay_effects_verified": False,
        "unexpected_effect_evidence": unexpected_write,
        "observed_wave_starts": wave_count,
        "observed_spin_completions": spin_count,
        "gameplay_observation_threshold_met": gameplay_threshold,
        "spin_observation_threshold_met": title_passed and spin_count >= 3,
        "wave_observation_threshold_met": title_passed and wave_count >= 1,
        **({"observation_trace": observation_trace, "observation_findings": findings}
           if observation_trace else {}),
        "diagnostic": diagnostic,
        "evidence": events,
        "directory": str(stage),
    }


def audit_saves(stage: Path) -> dict:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.core.save_backup import SaveBackups
    from src.runtime.native_trial import game_closed
    plan = json.loads(_read_text(stage / "prepared.json", 65536))
    if not plan.get("isolation_requested"):
        return {"status": "not_checked"}
    if not game_closed():
        raise ValueError("Slotbound still running")
    return SaveBackups(Path(plan["backup_state"])).compare(
        plan["backup_snapshot"], Path(plan["save_dir"]), confirm_closed=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--gameplay", action="store_true")
    parser.add_argument("--managed", action="store_true")
    parser.add_argument("--cleanup", choices=("unknown", "removed", "not_removed"), default="unknown")
    parser.add_argument("--finalize", action="store_true")
    parser.add_argument("--check-backup", action="store_true")
    args = parser.parse_args()
    try:
        saved = None
        if not args.finalize and (args.stage / "receipt.json").is_file():
            saved = json.loads(_read_text(args.stage / "receipt.json", MAX_EVIDENCE_BYTES))
        cleanup = saved.get("loader_cleanup","unknown") if saved and args.cleanup == "unknown" else args.cleanup
        result = report(args.stage, args.gameplay, cleanup, managed=args.managed)
        if args.check_backup:
            audit = audit_saves(args.stage)
            print(json.dumps(audit, indent=2))
            return 0 if audit["status"] == "unchanged" else 2
        if args.finalize:
            try:
                result["save_audit"] = audit_saves(args.stage)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                result["save_audit"] = {"status":"error","reason":str(exc)}
            if result["isolation_requested"] and result["save_audit"]["status"] != "unchanged":
                result["status"] = "retail_isolation_incomplete"
                if args.managed: result["session_completed"] = False
            with (args.stage / "receipt.json").open("x", encoding="utf-8") as stream:
                json.dump(result, stream, indent=2)
        elif saved is not None:
            result["save_audit"] = saved.get("save_audit", {"status": "not_checked"})
            if result["isolation_requested"] and result["save_audit"]["status"] != "unchanged":
                result["status"] = "retail_isolation_incomplete"
                if args.managed: result["session_completed"] = False
            if args.cleanup == "unknown":
                result["loader_cleanup"] = saved.get("loader_cleanup", "unknown")
    except (OSError, ValueError, TypeError, AttributeError, KeyError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "receipt_refused", "reason": str(exc)}, indent=2))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["loader_cleanup"] != "not_removed" and result["status"] in (
        "retail_title_trial_passed", "retail_gameplay_observation_threshold_met", "retail_session_completed"
    ) else 2


if __name__ == "__main__":
    sys.exit(main())
