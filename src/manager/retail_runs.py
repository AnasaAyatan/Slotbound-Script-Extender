"""Own managed retail launches and local session history; never terminate the loader."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

from src.core.packages import _linked

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE_SHA = "7f481f984ab8ee633c90ce18220c88a2da8f93ca86b6c3e3ff70a725c05807ab"
ARCHIVE_LIMIT = 64 * 1024 * 1024
RUN_ID = re.compile(r"[0-9a-f]{32}")


def is_windows() -> bool:
    return os.name == "nt"


def checked(path: Path) -> Path:
    if any(_linked(p) for p in (path, *path.parents)):
        raise ValueError("Linked retail history path refused")
    return path


def read_json(path: Path, limit: int = 1024 * 1024) -> dict:
    with checked(path).open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Retail metadata exceeds size limit")
    result = json.loads(data.decode("utf-8-sig"))
    if not isinstance(result, dict):
        raise ValueError("Invalid retail metadata")
    return result


def archive_bytes(path: Path) -> bytes:
    with checked(path).open("rb") as stream:
        raw = stream.read(ARCHIVE_LIMIT + 1)
    if len(raw) > ARCHIVE_LIMIT or hashlib.sha256(raw).hexdigest() != ARCHIVE_SHA:
        raise ValueError("Lovely archive does not match the pinned release")
    return raw


class RetailRuns:
    def __init__(self, state: Path):
        self.root = checked(state.absolute() / "retail-runs")
        self.cache = checked(state.absolute() / "retail-cache" / "lovely-v0.10.0.zip")
        self.process = None
        self.current = None

    def path(self, run_id: str) -> Path:
        if not RUN_ID.fullmatch(run_id):
            raise ValueError("Invalid managed run ID")
        return checked(self.root / run_id)

    def cached_archive(self) -> Path | None:
        if not self.cache.exists():
            return None
        archive_bytes(self.cache)
        return self.cache

    def remember_archive(self, path: Path) -> Path:
        raw = archive_bytes(path)
        existing = self.cached_archive()
        if existing:
            return existing
        checked(self.cache.parent).mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.cache.parent, prefix=".lovely-") as folder:
            tmp = Path(folder) / "archive.zip"
            tmp.write_bytes(raw)
            try:
                os.link(tmp, self.cache)
            except FileExistsError:
                pass
        return self.cached_archive()  # verifies even if another manager published first

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def proof(self, run_id: str):
        folder=self.path(run_id)
        record=read_json(folder/"launch.json",65536)
        if record.get("run_id")!=run_id or record.get("isolated") is not True or record.get("effects_requested"):
            raise ValueError("Select a prior isolated observation session")
        from tools.prepare_retail import verify_proof
        stage=checked(folder/"stage")
        plan=verify_proof(stage)
        if (plan.get("approval_sha256")!=record.get("approval_sha256")
                or plan.get("profile_name")!=record.get("profile")
                or plan.get("build_id")!=record.get("build_id")):
            raise ValueError("Isolation proof does not match managed session")
        return stage,plan

    def start(self, review: dict, *, state: Path, isolate=False, confirm_offline=False, save_dir=None,
              lovely_zip=None, enable_effects=False, proof_id=None) -> str:
        if not is_windows():
            raise ValueError("Retail launcher requires Windows")
        if self.running():
            raise ValueError("A managed retail launch is already running")
        self.poll()
        approval = review.get("approval_sha256")
        if (review.get("mode") != "retail" or review.get("build_id") != "27477013"
                or not isinstance(approval, str) or not re.fullmatch(r"[0-9a-f]{64}", approval)):
            raise ValueError("Review the exact retail profile first")
        if state.absolute() != self.root.parent:
            raise ValueError("Manager state mismatch")
        if isolate and confirm_offline is not True:
            raise ValueError("Explicit Steam offline and network-disconnected confirmation required")
        proof_stage=None
        if enable_effects:
            if not isolate or not proof_id:
                raise ValueError("Effects require explicit isolation and a prior successful observation")
            proof_stage,_=self.proof(proof_id)
            from tools.prepare_retail import verify_effect_target
            verify_effect_target(proof_stage,save_dir,review["manifest"])
        if lovely_zip is not None:
            lovely_zip = self.remember_archive(Path(lovely_zip))
        else:
            lovely_zip = self.cached_archive()
        if isolate and (save_dir is None or lovely_zip is None):
            raise ValueError("Isolation requires an explicit stock save directory and verified cached Lovely ZIP")
        checked(self.root).mkdir(parents=True, exist_ok=True)
        run_id = uuid.uuid4().hex
        folder = self.path(run_id)
        folder.mkdir()
        stage = folder / "stage"
        stage.mkdir()
        record = {"run_id": run_id, "created_utc": datetime.now(timezone.utc).isoformat(),
                  "profile": review["profile"], "approval_sha256": approval,
                  "build_id": review["build_id"], "isolated": bool(isolate), "effects_requested": bool(enable_effects)}
        with (folder / "launch.json").open("x", encoding="utf-8") as stream:
            json.dump(record, stream)
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "RemoteSigned",
                   "-File", str(ROOT / "tools/Test-SBSERetail.ps1"), "-Launch", "-ObserveGameplay",
                   "-Managed", "-StageDirectory", str(stage), "-Profile", "-ApprovalSha256", approval,
                   "-StateDir", str(state), "-Manifest", str(review["manifest"]), "-PythonExe", sys.executable]
        if lovely_zip:
            command.extend(["-LovelyZip", str(lovely_zip)])
        if isolate:
            command.extend(["-Isolated", "-ConfirmOffline", "-SaveDir", str(save_dir)])
        if enable_effects:
            command.extend(["-EnableEffects","-IsolationProof",str(proof_stage)])
        self.current = run_id
        # An independent process, not a PIPE reader: closing the manager does
        # not kill the launcher or block it on stdout. Its own finally removes
        # the temporary DLL. Never call terminate/kill here.
        with (folder / "launcher.log").open("xb") as log:
            self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log,
                stderr=subprocess.STDOUT, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0) | getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0))
        return run_id

    def poll(self) -> None:
        if self.process is None or self.running():
            return
        code = self.process.poll()
        folder = self.path(self.current)
        try:
            with (folder / "worker-exit.json").open("x", encoding="utf-8") as stream:
                json.dump({"code": code}, stream)
        finally:
            self.process = None
        archive = folder / "stage" / "lovely.zip"
        if archive.is_file():
            self.remember_archive(archive)

    def history(self, limit=25) -> list[dict]:
        if not self.root.exists():
            return []
        checked(self.root)
        ids = sorted((p.name for p in self.root.iterdir() if RUN_ID.fullmatch(p.name)
                      and not _linked(p) and p.is_dir()),
                     key=lambda name: self.path(name).stat().st_mtime, reverse=True)
        rows = []
        for run_id in ids[:limit]:
            try:
                rows.append(self.inspect(run_id))
            except (OSError, ValueError, KeyError, TypeError):
                rows.append({"run_id": run_id, "profile": "Unreadable", "status": "Unverified history",
                             "spins": None, "waves": None})
        return rows

    def inspect(self, run_id: str) -> dict:
        folder = self.path(run_id)
        record = read_json(folder / "launch.json", 65536)
        if record.get("run_id") != run_id:
            raise ValueError("Run metadata mismatch")
        stage = checked(folder / "stage")
        receipt = None
        if (stage / "prepared.json").is_file():
            plan = read_json(stage / "prepared.json", 65536)
            if (plan.get("approval_sha256") != record.get("approval_sha256")
                    or plan.get("profile_name") != record.get("profile")
                    or bool(plan.get("isolation_requested")) != record.get("isolated")
                    or bool(plan.get("effects_allowed")) != bool(record.get("effects_requested"))
                    or plan.get("build_id") != record.get("build_id")):
                raise ValueError("Staged review mismatch")
            from tools.retail_receipt import report
            # Persisted receipt is used for the exit status and save audit;
            # during play, parse the same fixed, token-bound observation file.
            if (stage / "receipt.json").is_file():
                receipt = read_json(stage / "receipt.json")
                if (receipt.get("profile_name") != record.get("profile") or
                    receipt.get("build_id") != record.get("build_id")):
                    raise ValueError("Receipt profile mismatch")
            else:
                receipt = report(stage, gameplay=True)
        process_running = self.current == run_id and self.running()
        exit_code = None
        if (folder / "worker-exit.json").is_file():
            exit_code = read_json(folder / "worker-exit.json", 4096).get("code")
        if receipt and receipt.get("clean_shutdown") and receipt.get("loader_cleanup") == "removed":
            status = "Completed" if receipt.get("session_completed") else "Closed / review required"
        elif process_running and receipt and receipt.get("clean_shutdown"):
            status = "Finalizing / loader cleanup"
        elif process_running:
            status = ("Native Lua / mod failure" if (receipt.get("profile_activation_complete") is False or receipt.get("runtime_package_failures_observed",0)>0 or receipt.get("runtime_package_blocks_observed",0)>0)
                      else "Native Lua running") if receipt and receipt.get("in_game_execution_verified") else "Preparing / launching"
        elif exit_code is not None:
            status = "Launch ended / review log"
        else:
            status = "Unconfirmed / reopen log"
        return dict(record, status=status, active=process_running,
                    spins=receipt.get("observed_spin_completions") if receipt else None,
                    waves=receipt.get("observed_wave_starts") if receipt else None,
                    receipt=receipt, exit_code=exit_code)

    def recover_loader(self, run_id: str, *, confirmed: bool = False) -> dict:
        """Explicit recovery, under the same installation mutex as launch."""
        if not is_windows() or confirmed is not True:
            raise ValueError("Confirm Slotbound is closed before recovering an owned loader")
        if self.running():
            raise ValueError("A managed retail launch is still running")
        folder = self.path(run_id)
        record = read_json(folder / "launch.json", 65536)
        if record.get("run_id") != run_id:
            raise ValueError("Recovery history mismatch")
        stage = checked(folder / "stage")
        plan = read_json(stage / "prepared.json", 65536)
        owner = read_json(stage / "loader-owned.json", 65536)
        if (plan.get("token") != owner.get("token")
                or plan.get("approval_sha256") != record.get("approval_sha256")
                or plan.get("profile_name") != record.get("profile")
                or plan.get("build_id") != record.get("build_id")):
            raise ValueError("Recovery record does not match the managed session")
        if (stage / "receipt.json").is_file() and read_json(stage / "receipt.json").get("loader_cleanup") == "removed":
            raise ValueError("This session already removed its loader")
        if (stage / "loader-recovered.json").exists():
            raise ValueError("This recovery record was already consumed")
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "RemoteSigned", "-File", str(ROOT / "tools/Recover-SBSERetail.ps1"),
            "-StageDirectory", str(stage), "-PythonExe", sys.executable, "-RemoveOwnedLoader"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=120)
        if result.returncode != 0:
            raise ValueError((result.stderr or result.stdout or "Loader recovery refused")[-4000:])
        data = json.loads(result.stdout)
        if not isinstance(data,dict) or data.get("status") != "owned_loader_removed":
            raise ValueError("Recovery result unconfirmed; inspect the session folder")
        return data

    def log_tail(self, run_id: str, maximum: int = 16384) -> str:
        path = checked(self.path(run_id) / "launcher.log")
        if not path.is_file():
            return ""
        with path.open("rb") as stream:
            size = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, size-maximum))
            data = stream.read(maximum)
        return data.decode("utf-8-sig", errors="replace")
