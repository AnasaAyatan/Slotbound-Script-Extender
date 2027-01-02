"""Read a staged retail trial receipt without launching or altering the game."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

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


def report(stage: Path, gameplay: bool = False, cleanup: str = "unknown") -> dict:
    stage = stage.resolve(strict=True)
    plan = json.loads(_read_text(stage / "prepared.json", 16384))
    token = plan.get("token")
    if (plan.get("status") != "prepared" or plan.get("build_id") != BUILD
            or plan.get("effects_allowed") is not False
            or not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{32}", token)):
        raise ValueError("Not a reviewed retail trial directory")
    # Read only fixed, local files rather than an arbitrary path supplied by the plan.
    pattern = re.compile(re.escape(token) + r" ([a-z_]+) ([0-9]{1,9})")
    events = []
    names = []
    waves = []
    spins = []
    for line in _read_text(stage / "evidence.txt", MAX_EVIDENCE_BYTES, optional=True).splitlines():
        match = pattern.fullmatch(line)
        if not match:
            continue
        name, count = match.group(1), int(match.group(2))
        events.append(f"{name} {count}")
        names.append(name)
        if name in ("wave", "spin"):
            (waves if name == "wave" else spins).append(count)
    diagnostic = _read_text(stage / "evidence.txt.error", MAX_DIAGNOSTIC_BYTES, optional=True) or None
    # Require ordered milestones, even if other observation records appear between them.
    index = 0
    for name in names:
        if index < len(MILESTONES) and name == MILESTONES[index]:
            index += 1
    errors = "adapter_error" in names or diagnostic is not None
    title_passed = index == len(MILESTONES) and not errors
    wave_count = waves[-1] if waves else 0
    spin_count = spins[-1] if spins else 0
    # These are observed counts, not validation against the player's actual actions.
    gameplay_threshold = title_passed and wave_count >= 1 and spin_count >= 3
    status = ("retail_gameplay_observation_threshold_met" if gameplay_threshold
              else "retail_gameplay_observation_incomplete") if gameplay and title_passed else (
        "retail_title_trial_passed" if title_passed else "retail_trial_incomplete")
    return {
        "status": status,
        "build_id": BUILD,
        "startup_hook": "boot" in names,
        "starter_activated": "ready" in names,
        "game_frame_observed": "frame" in names,
        "f10_render_and_close": all(n in names for n in ("menu_open", "menu_draw", "menu_close")),
        "clean_shutdown": "shutdown" in names,
        "loader_cleanup": cleanup,
        "effects_allowed": False,
        "in_game_execution_verified": "ready" in names and "frame" in names,
        "gameplay_effects_verified": False,
        "observed_wave_starts": wave_count,
        "observed_spin_completions": spin_count,
        "gameplay_observation_threshold_met": gameplay_threshold,
        "diagnostic": diagnostic,
        "evidence": events,
        "directory": str(stage),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--gameplay", action="store_true")
    parser.add_argument("--cleanup", choices=("unknown", "removed", "not_removed"), default="unknown")
    args = parser.parse_args()
    try:
        result = report(args.stage, args.gameplay, args.cleanup)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        print(json.dumps({"status": "receipt_refused", "reason": str(exc)}, indent=2))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if args.cleanup != "not_removed" and result["status"] in (
        "retail_title_trial_passed", "retail_gameplay_observation_threshold_met"
    ) else 2


if __name__ == "__main__":
    sys.exit(main())
