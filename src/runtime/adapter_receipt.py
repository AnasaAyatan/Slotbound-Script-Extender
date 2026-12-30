"""Verify the data-only receipt from the independent cooperative host test.

The receipt is observational, not authentication, attestation, or runtime
authorization. A normal close must show startup, a rendered/opened/closed
menu, frames, and shutdown in one isolated test session.
"""
from pathlib import Path
import re
import stat

MAX_BYTES = 256
LIMIT = 1_000_000_000
FIELDS = ("started", "stopped", "frames", "opens", "closes", "draws")


def parse_receipt(raw: bytes) -> dict:
    if not raw or len(raw) > MAX_BYTES or not raw.endswith(b"\n") or raw.count(b"\n") != 1:
        raise ValueError("Invalid adapter receipt length or framing")
    fields = raw[:-1].decode("ascii").split("\t")
    if (len(fields) != 11 or fields[:2] != ["SBSE_ADAPTER", "1"]
            or fields[2] not in {"stopped", "faulted"}
            or fields[3] not in {"stopped", "failed", "blocked", "registered", "active"}
            or fields[-1] != "false"):
        raise ValueError("Invalid or runtime-authorizing adapter receipt")
    if any(not re.fullmatch(r"0|[1-9][0-9]{0,9}", x) for x in fields[4:10]):
        raise ValueError("Invalid adapter counter")
    counters = dict(zip(FIELDS, map(int, fields[4:10])))
    if any(x > LIMIT for x in counters.values()):
        raise ValueError("Adapter receipt counter exceeds limit")
    if counters["started"] > 1 or counters["stopped"] > 1:
        raise ValueError("Repeated adapter lifecycle event")
    if fields[2] == "stopped":
        if (fields[3] != "stopped" or counters["started"] != 1 or counters["stopped"] != 1
                or counters["opens"] != counters["closes"]
                or (counters["draws"] and not counters["opens"])):
            raise ValueError("Inconsistent adapter lifecycle receipt")
    status = "adapter_preview_faulted" if fields[2] == "faulted" else "adapter_preview_incomplete"
    if fields[2] == "stopped" and all(counters[key] > 0 for key in ("frames", "opens", "closes", "draws")):
        status = "adapter_preview_passed"
    return {"status": status, "contract_version": 1, "mode": "independent_test",
            "phase": fields[2], "plugin_status": fields[3], **counters,
            "game_loaded": False, "runtime_allowed": False}


def read_receipt(path: Path) -> dict:
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or path.is_symlink()
            or info.st_nlink != 1 or info.st_size > MAX_BYTES):
        raise ValueError("Expected a bounded regular adapter receipt")
    with path.open("rb") as stream:
        return parse_receipt(stream.read(MAX_BYTES + 1))
