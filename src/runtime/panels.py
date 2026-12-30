"""Trusted, external Lua sessions for the F10 companion. No game data or input."""
from __future__ import annotations

import json
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import zipfile

from src.runtime.package_runner import ROOT, review
from src.runtime.panel_worker import MAX_REPLY, MAX_REQUEST
from src.runtime.session_plan import PlanError

STARTERS = ("sbse.clock", "sbse.waves")
WORKER = Path(__file__).with_name("panel_worker.py")


def add_starters(manager):
    """Never overwrite a user's own copy. Request only exact bundled samples."""
    inventory = manager.packages.inventory()
    profile = manager.profiles.snapshot()["active_profile"]
    for mid in STARTERS:
        if mid in inventory:
            for name in ("main.lua", "mod.json"):
                if ((manager.packages.mods / mid / name).read_bytes() !=
                        (ROOT / "examples/companion" / mid / name).read_bytes()):
                    raise ValueError(f"Existing {mid} differs from the starter. Review it under Mods.")
    with tempfile.TemporaryDirectory() as tmp:
        for mid in STARTERS:
            if mid not in inventory:
                archive = Path(tmp) / (mid + ".zip")
                with zipfile.ZipFile(archive, "x") as z:
                    for name in ("mod.json", "main.lua"):
                        z.write(ROOT / "examples/companion" / mid / name, mid + "/" + name)
                manager.install(archive)
            manager.request(mid, True, profile)


def plan(manager):
    return review(manager, "lua51")[0]


def _exchange(child, requests, replies):
    try:
        while True:
            raw = requests.get()
            if raw is None:
                return
            child.stdin.write(raw)
            child.stdin.flush()
            result = child.stdout.readline(MAX_REPLY + 2)
            if not result.endswith(b"\n") or len(result) > MAX_REPLY + 1:
                raise ValueError("Worker response missing or too large")
            replies.put(json.loads(result))
    except (ValueError, OSError, RecursionError):
        replies.put(None)


def _display(value, limit):
    if type(value) is not str or len(value) > limit:
        raise PlanError("Malformed panel text")
    return "".join(ch if ch.isprintable() else " " for ch in value)


def validate(message, ids, stopping):
    expected = "stopped" if stopping else "running"
    if not isinstance(message, dict) or message.get("phase") != expected:
        raise PlanError("Lua worker stopped unexpectedly. Check the Python version and mod code.")
    plugins = message["plugins"]
    allowed = {"failed", "blocked", "stopped" if stopping else "active"}
    if [entry[0] for entry in plugins] != ids or any(p[1] not in allowed for p in plugins):
        raise PlanError("Unexpected plugin lifecycle")
    active = {mid for mid, status in plugins if status == "active"}
    for row in message["panels"]:
        if row["id"] not in active or type(row["buttons"]) is not list or len(row["buttons"]) > 3:
            raise PlanError("Unknown or duplicate panel")
        active.remove(row["id"])
        row["title"] = _display(row["title"], 48)
        row["value"] = _display(row["value"], 120)
        row["buttons"] = [_display(v, 24) for v in row["buttons"]]
    message["messages"] = [_display(item, 320) for item in message["messages"][-6:]]
    return message


class Session:
    """Single immutable approval. Profile edits in the manager stop this process."""
    def __init__(self, manager, approval, *, connected=False, timeout=3):
        summary, payload = review(manager, "lua51")
        if summary["approval_sha256"] != approval:
            raise PlanError("The selected profile or its packages changed. Review them again.")
        self.ids = summary["load_order"]
        self.approval = approval
        self.timeout = timeout
        self.child = None
        self.requests, self.replies = queue.Queue(), queue.Queue()
        self.work = tempfile.TemporaryDirectory(prefix="SBSE-panels-")
        try:
            self.child = subprocess.Popen([sys.executable, "-I", "-B", str(WORKER)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                cwd=self.work.name, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.thread = threading.Thread(target=_exchange, daemon=True,
                args=(self.child, self.requests, self.replies))
            self.thread.start()
            self.current = self.send("start", packages=payload["packages"], connected=connected)
        except BaseException:
            self._close()
            raise

    def send(self, op, **fields):
        if not self.child:
            raise PlanError("Session stopped")
        try:
            raw = json.dumps(dict(op=op, **fields), ensure_ascii=True, allow_nan=False).encode("ascii")
            if len(raw) > MAX_REQUEST:
                raise PlanError("Request exceeds size limit")
            self.requests.put(raw + b"\n")
            message = self.replies.get(timeout=self.timeout)
            self.current = validate(message, self.ids, op == "stop")
            return self.current
        except queue.Empty as exc:
            self._close()
            raise PlanError("Lua took too long. The panel worker was stopped.") from exc
        except (TypeError, KeyError, IndexError, ValueError) as exc:
            self._close()
            raise PlanError(str(exc)) from exc

    def _close(self):
        if self.child:
            self.requests.put(None)
            if self.child.poll() is None:
                try:
                    self.child.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    self.child.kill()  # Only our dedicated worker process.
                    self.child.wait()
            if hasattr(self, "thread") and self.thread.is_alive():
                self.thread.join(timeout=1)
            self.child.stdin.close()
            self.child.stdout.close()
            self.child = None
        self.work.cleanup()

    def stop(self):
        if self.child:
            try:
                return self.send("stop")
            finally:
                self._close()
