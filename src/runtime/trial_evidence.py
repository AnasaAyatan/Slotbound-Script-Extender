"""Interpret the two independent, one-shot diagnostic files from one process."""
from pathlib import Path

from src.compatibility import probe
from src.core.profiles import parse_json

GATES = ("eligible", "invalid_arguments", "not_fresh", "stack_shape", "entry_not_function")


def _read(directory: Path, name: str, role: str, pid: int) -> dict | None:
    path = directory / name
    if not probe.linked(path) and not path.exists():
        return None
    with probe.ordinary_file(directory, name).open("rb") as stream:
        data = stream.read(4097)
    if len(data) > 4096:
        raise ValueError("Oversized receipt")
    row = parse_json(data.decode("ascii"))
    if (not isinstance(row, dict) or type(row.get("schema_version")) is not int
            or row["schema_version"] != 1 or row.get("role") != role
            or type(row.get("pid")) is not int or not 0 < row["pid"] < 2**32
            or row["pid"] != pid or row.get("runtime_allowed") is not False):
        raise ValueError("Receipt does not identify this process")
    return row


def inspect(directory: Path, role: str, pid: int) -> dict:
    """Read bounded files, only projecting recognized values into the report."""
    if role not in ("game", "selftest"):
        raise ValueError("Unexpected role")
    result = {"first_resume": "missing", "lua_result": "missing"}
    try:
        first = _read(directory, f"SBSE-resume-{role}.json", role, pid)
        if first is not None:
            if first.get("first_resume") not in GATES:
                raise ValueError("Invalid gate")
            result["first_resume"] = first["first_resume"]
    except (OSError, ValueError, RuntimeError):
        result["first_resume"] = "invalid"
    try:
        row = _read(directory, f"SBSE-lua-{role}.json", role, pid)
        if row is None:
            return result
        fields = ("stack_before", "stack_after", "protected_status", "fixed_chunk_result_expected")
        if (any(type(row.get(k)) is not int for k in fields)
                or row["fixed_chunk_result_expected"] != 137
                or not 1 <= row["stack_before"] <= 1024
                or not 0 <= row["stack_after"] <= 2048
                or not 0 <= row["protected_status"] <= 255
                or row.get("status") not in ("lua_chunk_passed", "lua_chunk_failed")
                or row.get("gameplay_modified") is not False):
            raise ValueError("Invalid result")
        passed = row["status"] == "lua_chunk_passed"
        if passed and (row["stack_before"] != row["stack_after"] or row["protected_status"]):
            raise ValueError("Inconsistent result")
        if role == "selftest":
            result["receipt"] = {k: row[k] for k in (*fields, "schema_version", "role", "pid",
                                                      "status", "runtime_allowed", "gameplay_modified")}
        result.update(lua_result="passed" if passed else "failed",
                      stack_before=row["stack_before"], stack_after=row["stack_after"],
                      protected_status=row["protected_status"])
    except (OSError, ValueError, RuntimeError):
        result["lua_result"] = "invalid"
    return result
