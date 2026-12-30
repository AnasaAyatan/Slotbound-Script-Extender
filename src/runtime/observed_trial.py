"""Opt-in, offline main-menu diagnostic using one fresh native trial directory."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading

from src.compatibility import check, probe
from src.core.profiles import default_state_dir, parse_json
from src.core.save_backup import SaveBackups
from . import native_trial as nt, trial_evidence
from .startup_evidence import StreamSummary, lifetime_ms

WATCH = nt.ROOT / "tools/Watch-SBSETrial.ps1"
OBSERVATIONS = ("staged_image_seen", "child_image_mismatch", "staged_window_seen",
                "other_window_seen", "module_inventory_read", "path_read_error",
                "module_path_mismatch")
ALLOWED = {"other_slotbound_images": {"installed", "staged", "other", "unknown"},
           "staged_modules": {"lua51.dll", "sbse_original_lua51.dll", "love.dll"}}
ERRORS = (ValueError, OSError, RuntimeError, KeyError, subprocess.SubprocessError)


@contextmanager
def warm_sampler(staged: Path, installed: Path, seconds: int = 90):
    """Start PowerShell first. If readiness fails, do not launch a game."""
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
               "-File", str(WATCH), "-ChildId", "0", "-StagedImage", str(staged),
               "-InstalledImage", str(installed), "-Seconds", str(seconds)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as watcher:
        ready = queue.Queue(maxsize=1)

        def read_ready():
            try:
                ready.put(watcher.stdout.readline(64))
            except (OSError, ValueError):
                ready.put(b"")

        def collect(pid: int) -> dict:
            output, _ = watcher.communicate(f"{pid}\n".encode("ascii"), timeout=seconds + 12)
            if watcher.returncode:
                raise ValueError("Windows observer failed")
            return parse_sample(output)

        try:
            threading.Thread(target=read_ready, daemon=True).start()
            try:
                marker = ready.get(timeout=20)
            except queue.Empty:
                raise ValueError("Windows observer startup timed out") from None
            if marker.strip() != b"SBSE_READY" or watcher.poll() is not None:
                raise ValueError("Windows observer unavailable. Close Slotbound and check PowerShell.")
            yield collect
        finally:
            if watcher.poll() is None:
                watcher.kill()  # Only our PowerShell observer, never the game.


def parse_sample(output: bytes) -> dict:
    if len(output) > 4096:
        raise ValueError("Unexpected observer output")
    row = parse_json(output.decode("utf-8-sig"))
    if (not isinstance(row, dict) or set(row) != {*OBSERVATIONS, *ALLOWED, "samples"}
            or not all(type(row[k]) is bool for k in OBSERVATIONS)
            or type(row["samples"]) is not int or row["samples"] < 1):
        raise ValueError("Invalid observer report")
    for key, allowed in ALLOWED.items():
        if (not isinstance(row[key], list) or len(row[key]) > len(allowed)
                or any(type(item) is not str or item not in allowed for item in row[key])):
            raise ValueError("Invalid observer list")
    return row


def verify_stage(prepared: dict, *, control: bool = False) -> Path:
    """Accept only the just-built copy, without any pre-existing game receipt."""
    root = Path(prepared["trial_directory"])
    required = "control_prepared" if control else "native_trial_prepared"
    if (prepared["status"] != required or prepared["build_id"] != nt.BUILD
            or prepared["game_launched"] is not False or prepared["runtime_allowed"] is not False
            or not root.name.startswith("SBSE-NativeTrial-")
            or any(probe.linked(p) for p in (root, *root.parents))
            or root.parent.resolve() != Path(tempfile.gettempdir()).resolve()
            or root / "Slotbound.exe" != Path(prepared["game_executable"])
            or root.resolve() == Path(prepared["installed_executable"]).parent.resolve()):
        raise ValueError("Refusing unexpected trial directory")
    expected = {**check.load_catalog(check.DEFAULT_CATALOG)[nt.BUILD]["sha256"], **nt.EXTRA}
    names = {*expected, *nt.NOTICES}
    if not control:
        expected[nt.ORIGINAL] = expected.pop("lua51.dll")
        expected["lua51.dll"] = prepared["bridge_sha256"]
        names.update((nt.ORIGINAL, "SBSE-LuaProbe.exe", "sbse-native-trial.marker",
                      "SBSE-resume-selftest.json", "SBSE-lua-selftest.json"))
    if {p.name for p in root.iterdir()} != names:
        raise ValueError("Unexpected files or previous run in trial directory")
    for name in names:
        path = probe.ordinary_file(root, name)
        if name in expected and check.sha256_file(path) != expected[name].lower():
            raise ValueError("Staged file changed: " + name)
    if control:
        return root
    evidence = trial_evidence.inspect(root, "selftest", prepared["selftest"]["pid"])
    if evidence["first_resume"] != "eligible" or evidence["lua_result"] != "passed":
        raise ValueError("Could not reverify independent probe")
    return root


def classify(report: dict) -> str:
    if report["game_closed"] is not True:
        return "close_game_and_review"
    if report["saves"]["status"] != "unchanged":
        return "review_saves"
    observation = report["observation"]
    if observation is None:
        return "observer_unavailable"
    if observation["child_image_mismatch"] or observation["module_path_mismatch"]:
        return "path_mismatch"
    if observation["other_slotbound_images"]:
        return "another_slotbound_observed"
    if report["exit_code"] != 0:
        return "nonzero_exit"
    if report.get("mode") == "stock_control":
        return ("control_window_observed" if observation["staged_window_seen"]
                else "control_exit_without_window")
    if "invalid" in (report["first_resume"], report["lua_result"]):
        return "invalid_evidence"
    if report["lua_result"] == "failed":
        return "lua_test_failed"
    if report["lua_result"] == "passed":
        return "game_lua_observed" if report["first_resume"] != "missing" else "incomplete_evidence"
    if report["first_resume"] != "missing":
        return "resume_seen_no_result"
    if observation["staged_window_seen"]:
        return "window_seen_no_receipt"
    if observation["staged_image_seen"]:
        return "process_seen_no_receipt"
    return "exit_without_observed_window"


def observe(root: Path, source: Path, backups: SaveBackups, sid: str,
            collect, *, control: bool = False) -> dict:
    staged = root / "Slotbound.exe"
    if not nt.game_closed() or backups.compare(sid, source, confirm_closed=True)["status"] != "unchanged":
        raise ValueError("Game running or saves changed before launch")
    print("Launching the staged copy. Stay at the menu for 10 seconds, then close normally. "
          "Observation ends after 90 seconds. No game will be stopped.", file=sys.stderr, flush=True)
    report = {"schema_version": 1, "build_id": nt.BUILD, "game_launched": False,
              "mode": "stock_control" if control else "native_trial",
              "runtime_allowed": False, "session_isolation_verified": False,
              "backup_verified": True, "observation": None, "game_closed": None,
              "saves": {"status": "not_checked"}}
    try:
        game = subprocess.Popen([str(staged)], cwd=root, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
    except OSError as error:
        report.update(status="launch_failed", windows_error=getattr(error, "winerror", None),
                      error=type(error).__name__)
        return report
    report["game_launched"] = True
    streams = {key: StreamSummary(getattr(game, key)) for key in ("stdout", "stderr")}
    try:
        report["observation"] = collect(game.pid)
    except ERRORS as exc:
        report["observer_error"] = type(exc).__name__
    # Keep the original child handle even if the child exited before the first
    # sample. Never terminate it on timeout or assume a second PID is ours.
    code = game.poll()
    report["exit_code"] = code
    report["exit_hex"] = None if code is None else f"0x{code & 0xffffffff:08X}"
    report["lifetime_ms"] = lifetime_ms(game)
    report["startup_output"] = {key: stream.summary() for key, stream in streams.items()}
    if control:
        report.update(first_resume="not_applicable", lua_result="not_applicable")
    else:
        report.update(trial_evidence.inspect(root, "game", game.pid))
    try:
        report["game_closed"] = code is not None and nt.game_closed()
        if report["game_closed"]:
            report["saves"] = backups.compare(sid, source, confirm_closed=True)
            if not nt.game_closed():
                report.update(game_closed=False, saves={"status": "not_checked"})
    except ERRORS:
        report["saves"] = {"status": "verification_error"}
    report["status"] = classify(report)
    return report


def run(source: Path, *, control: bool = False) -> dict:
    if os.name != "nt":
        raise ValueError("Requires 64-bit Windows Python")
    if not nt.game_closed():
        raise ValueError("Close Slotbound first")
    if not (source / "save_fallback.dat").is_file():
        raise ValueError("Active save_fallback.dat missing. Check the save directory.")
    backups = SaveBackups(default_state_dir())
    print("Backing up recognized saves...", file=sys.stderr, flush=True)
    sid = backups.create(source, confirm_closed=True)["snapshot"]
    backups.verify(sid)
    print("Verified backup:", sid, file=sys.stderr, flush=True)
    if control:
        print("Preparing a control copy using the original game files...", file=sys.stderr, flush=True)
        prepared = nt.prepare_control()
    else:
        print("Building a fresh copy and running the independent probe...", file=sys.stderr, flush=True)
        prepared = nt.prepare()
    root = Path(prepared["trial_directory"])
    print("Local trial directory:", root, file=sys.stderr, flush=True)
    installed = Path(prepared["installed_executable"])
    with warm_sampler(root / "Slotbound.exe", installed) as collect:
        verify_stage(prepared, control=control)
        report = observe(root, source, backups, sid, collect, control=control)
    if control:
        report["omitted_top_level_entries"] = prepared["omitted_top_level_entries"]
    if report["game_launched"] and report["game_closed"] is not True:
        print("Check for open Slotbound windows and close normally before reconnecting.",
              file=sys.stderr)
    try:
        with (root / "SBSE-trial-summary.json").open("x", encoding="ascii") as stream:
            json.dump(report, stream, indent=2)
    except OSError:
        print("Could not save the local summary. Use the JSON below.", file=sys.stderr)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-offline", required=True, action="store_true",
                        help="Confirm Steam Offline Mode and disconnected networking; launch one copy")
    parser.add_argument("--control", action="store_true",
                        help="Use a fresh copy with only original files and no SBSE bridge")
    parser.add_argument("--save-dir", type=Path, help="Active save folder (default: APPDATA/Slotbound_full)")
    args = parser.parse_args()
    try:
        report = run(args.save_dir or (Path(os.environ["APPDATA"]) / "Slotbound_full"), control=args.control)
    except ERRORS as exc:
        print("Trial could not complete:", exc, file=sys.stderr)
        print("Check that Slotbound is closed before reconnecting.", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["status"] in ("game_lua_observed", "control_window_observed") else 2


if __name__ == "__main__":
    sys.exit(main())
