"""Local, short, explicitly consented Process Monitor capture; no game code changes.

The raw trace may contain unrelated system activity. Never return or publish it.
Only the filtered, redacted startup_trace summary leaves the temporary workspace.
"""
from __future__ import annotations

import csv
from contextlib import contextmanager
import io
import os
import platform
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

from . import check, startup_trace

DOWNLOAD = "https://download.sysinternals.com/files/ProcessMonitor.zip"
LICENSE = "https://learn.microsoft.com/en-us/sysinternals/license-terms"
MAX_DOWNLOAD = 32 * 1024 * 1024
MAX_CAPTURE = 128 * 1024 * 1024  # soft polling cutoff, checked again before conversion
MAX_RAW_CSV = 512 * 1024 * 1024
MAX_RAW_ROWS = 2_000_000
PROC_NAMES = {"procmon", "procmon64", "procmon64a"}
PROCESS_COMMAND = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
# Enumerate once: named Get-Process emits errors for expected absent names.
$wanted = @('steam','slotbound','procmon','procmon64','procmon64a')
Get-Process | Where-Object { $_.ProcessName -in $wanted } |
    ForEach-Object { $_.ProcessName.ToLowerInvariant() }
exit 0
"""
SIGNATURE_COMMAND = r"""
$ErrorActionPreference = 'Stop'
$s = Get-AuthenticodeSignature -LiteralPath $env:SBSE_PROC_EXE
if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch '(?:^|,\s*)O=Microsoft Corporation(?:,|$)') {
    exit 1
}
exit 0
"""


class CaptureError(ValueError):
    """Fixed, non-sensitive diagnostic failure; never include command/path text."""

    def __init__(self, message: str, *, stage: str | None = None,
                 kind: str = "refused", native_code: int | None = None):
        super().__init__(message)
        self.stage = stage
        self.kind = kind
        self.native_code = native_code

    def public_fields(self) -> dict:
        result = {"reason": str(self), "failure_stage": self.stage or "unspecified",
                  "failure_kind": self.kind}
        if self.native_code is not None:
            result["native_code"] = self.native_code
        return result


@contextmanager
def capture_stage(name: str):
    """Preserve the most specific stage and only share safe numeric OS diagnostics."""
    try:
        yield
    except CaptureError as exc:
        if exc.stage is None:
            exc.stage = name
        raise
    except subprocess.TimeoutExpired as exc:
        raise CaptureError(f"Startup capture failed during {name}: operation timed out",
                           stage=name, kind="timeout") from exc
    except subprocess.CalledProcessError as exc:
        raise CaptureError(f"Startup capture failed during {name}: command returned an error",
                           stage=name, kind="command_failed", native_code=exc.returncode) from exc
    except OSError as exc:
        code = getattr(exc, "winerror", None) or exc.errno
        raise CaptureError(f"Startup capture failed during {name}: operating system or network error",
                           stage=name, kind="os_error", native_code=code if type(code) is int else None) from exc
    except (RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise CaptureError(f"Startup capture failed during {name}: invalid or incomplete observation",
                           stage=name, kind="invalid_observation") from exc


def copy_archive(source: Path, destination: Path) -> None:
    """Copy only a bounded, ordinary local ZIP into our private workspace."""
    info = source.lstat()
    if (source.is_symlink() or not stat.S_ISREG(info.st_mode) or
            not 0 < info.st_size <= MAX_DOWNLOAD):
        raise CaptureError("Expected a bounded ordinary Process Monitor ZIP")
    with source.open("rb") as stream:
        data = stream.read(MAX_DOWNLOAD + 1)
    after = source.lstat()
    if (len(data) != info.st_size or len(data) > MAX_DOWNLOAD or
            (info.st_size, info.st_mtime_ns, info.st_ino) !=
            (after.st_size, after.st_mtime_ns, after.st_ino)):
        raise CaptureError("Local Process Monitor ZIP changed while reading")
    with destination.open("xb") as stream:
        stream.write(data)


def filter_csv(path: Path) -> bytes:
    """Stream a bounded CSV; retain only Slotbound rows and required columns."""
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or path.is_symlink() or
            not 0 < info.st_size <= MAX_RAW_CSV):
        raise CaptureError("Expected a bounded ordinary raw CSV")
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=startup_trace.HEADERS)
    writer.writeheader()
    rows = 0
    try:
        with path.open("rb") as raw:
            prefix = raw.read(4)
            raw.seek(0)
            encoding = "utf-16" if prefix.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
            with io.TextIOWrapper(raw, encoding=encoding, newline="") as stream:
                reader = csv.DictReader(stream, strict=True)
                headers = reader.fieldnames
                if (not headers or len(headers) != len(set(headers)) or
                        not set(startup_trace.HEADERS) <= set(headers)):
                    raise CaptureError("Missing or duplicate Process Monitor CSV columns")
                for index, row in enumerate(reader, 1):
                    if index > MAX_RAW_ROWS:
                        raise CaptureError("Raw CSV event limit exceeded")
                    if None in row or any(row.get(name) is None for name in startup_trace.HEADERS):
                        raise CaptureError("Malformed CSV event")
                    if row["Process Name"].casefold() != "slotbound.exe":
                        continue
                    rows += 1
                    if rows > startup_trace.MAX_ROWS:
                        raise CaptureError("Slotbound CSV event limit exceeded")
                    writer.writerow({name: row[name] for name in startup_trace.HEADERS})
                    # Character length is a cheap intermediate bound; UTF-8 checked below.
                    if output.tell() > startup_trace.MAX_BYTES:
                        raise CaptureError("Slotbound CSV size limit exceeded")
        after = path.lstat()
        if (info.st_size, info.st_mtime_ns, info.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino):
            raise CaptureError("Raw CSV changed while reading")
        data = output.getvalue().encode("utf-8")
        if len(data) > startup_trace.MAX_BYTES:
            raise CaptureError("Slotbound CSV size limit exceeded")
        return data
    except (csv.Error, UnicodeError) as exc:
        raise CaptureError("CSV must be valid UTF-8 or BOM-marked UTF-16") from exc


def extract_executable(archive: Path, destination: Path) -> None:
    """Extract exactly the x64 executable, never any ZIP-supplied path."""
    try:
        with zipfile.ZipFile(archive) as source:
            matches = [item for item in source.infolist() if item.filename == "Procmon64.exe"]
            if len(matches) != 1 or not 0 < matches[0].file_size <= MAX_DOWNLOAD:
                raise CaptureError("Unexpected Microsoft Process Monitor archive layout")
            with source.open(matches[0]) as member, destination.open("xb") as out:
                data = member.read(MAX_DOWNLOAD + 1)
                if len(data) != matches[0].file_size or len(data) > MAX_DOWNLOAD:
                    raise CaptureError("Invalid Process Monitor executable size")
                out.write(data)
    except (zipfile.BadZipFile, RuntimeError) as exc:
        raise CaptureError("Invalid Process Monitor download") from exc


class WindowsCapture:
    """Windows-only operations; unit tests use a fake driver, never real Procmon."""

    def __init__(self):
        if (os.name != "nt" or struct.calcsize("P") != 8 or
                platform.machine().casefold() not in {"amd64", "x86_64"}):
            raise CaptureError("Capture requires x64 Windows Python")
        import ctypes
        if not ctypes.windll.shell32.IsUserAnAdmin():
            raise CaptureError("Open Windows PowerShell as Administrator for capture")
        if sys.getwindowsversion().build < 22000:
            raise CaptureError("Current Microsoft Process Monitor requires Windows 11 or later")
        self.powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"

    def ps(self, command: str, env: dict | None = None) -> str:
        result = subprocess.run([str(self.powershell), "-NoProfile", "-NonInteractive",
                                 "-Command", command], capture_output=True, check=True,
                                timeout=20, env=env)
        return result.stdout.decode("utf-8-sig")

    def processes(self) -> set[str]:
        with capture_stage("process_inventory"):
            names = set(self.ps(PROCESS_COMMAND).split())
            if names - (PROC_NAMES | {"steam", "slotbound"}):
                raise CaptureError("Unexpected process inventory output")
            return names

    def preflight(self):
        names = self.processes()
        if "slotbound" in names or names & PROC_NAMES:
            raise CaptureError("Close Slotbound and all Process Monitor instances first")
        if "steam" not in names:
            raise CaptureError("Start Steam normally before running this diagnostic")

    def obtain(self, workspace: Path, *, local_archive: Path | None = None) -> Path:
        archive = workspace / "ProcessMonitor.zip"
        executable = workspace / "Procmon64.exe"
        if local_archive is not None:
            with capture_stage("procmon_local_archive"):
                copy_archive(local_archive, archive)
        else:
            with capture_stage("procmon_download"):
                deadline = time.monotonic() + 90
                size = 0
                with urllib.request.urlopen(DOWNLOAD, timeout=15) as response, archive.open("xb") as out:
                    if response.geturl() != DOWNLOAD:
                        raise CaptureError("Unexpected Process Monitor download destination")
                    while block := response.read(128 * 1024):
                        size += len(block)
                        if size > MAX_DOWNLOAD or time.monotonic() > deadline:
                            raise CaptureError("Process Monitor download limit exceeded")
                        out.write(block)
        with capture_stage("procmon_extract"):
            extract_executable(archive, executable)
        with capture_stage("procmon_signature"):
            self.ps(SIGNATURE_COMMAND, {**os.environ, "SBSE_PROC_EXE": str(executable)})
        return executable

    def call(self, executable: Path, *arguments: str, timeout: int = 30):
        subprocess.run([str(executable), *arguments], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, timeout=timeout)

    def wait_closed(self):
        deadline = time.monotonic() + 20
        while self.processes() & PROC_NAMES:
            if time.monotonic() >= deadline:
                raise CaptureError("Process Monitor did not close; stop it manually")
            time.sleep(0.5)

    def stop(self, executable: Path):
        with capture_stage("procmon_stop"):
            self.call(executable, "/Terminate", "/Quiet")
            self.wait_closed()

    def capture(self, executable: Path, pml: Path, seconds: int) -> bool:
        # Repeat preflight right before launch; never stop a previously running instance.
        self.preflight()
        with capture_stage("procmon_start"):
            started = subprocess.Popen([str(executable), "/AcceptEula", "/Quiet", "/Minimized",
                                        "/NoFilter", "/BackingFile", str(pml)],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cutoff = False
        try:
            with capture_stage("procmon_ready"):
                self.call(executable, "/WaitForIdle", timeout=20)
                # Allow the backing file a brief grace period after WaitForIdle.
                deadline = time.monotonic() + 5
                while not pml.is_file() and time.monotonic() < deadline:
                    time.sleep(0.2)
                if not self.processes() & PROC_NAMES or not pml.is_file():
                    raise CaptureError("Process Monitor did not begin recording")
                if "slotbound" in self.processes():
                    raise CaptureError("Slotbound started during preflight; retry")
            with capture_stage("steam_launch"):
                # Steam is already running; request ordinary startup via its URI.
                os.startfile("steam://rungameid/" + check.APP_ID)
            with capture_stage("capture_poll"):
                deadline = time.monotonic() + seconds
                while time.monotonic() < deadline:
                    if pml.stat().st_size >= MAX_CAPTURE:
                        cutoff = True
                        break
                    time.sleep(0.5)
        finally:
            try:
                self.stop(executable)
            finally:
                try:
                    started.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    # No forced process termination; keep game untouched.
                    pass
        return cutoff

    def export(self, executable: Path, pml: Path, destination: Path):
        if not pml.is_file() or not 0 < pml.stat().st_size <= MAX_CAPTURE:
            raise CaptureError("Capture missing or larger than the conversion limit")
        try:
            with capture_stage("procmon_export"):
                self.call(executable, "/Quiet", "/OpenLog", str(pml), "/SaveAs", str(destination),
                          timeout=90)
                self.wait_closed()
        finally:
            # If conversion is interrupted, close our Procmon instance if still present.
            if self.processes() & PROC_NAMES:
                self.stop(executable)
        if not destination.is_file() or not 0 < destination.stat().st_size <= MAX_RAW_CSV:
            raise CaptureError("Missing or oversized Process Monitor CSV")


def ask_consent() -> bool:
    print("Read the Sysinternals license: " + LICENSE, file=sys.stderr)
    print("Capture briefly records system-wide activity locally and resets Procmon filters. "
          "Close unrelated/private applications. Do not start other Procmon sessions. "
          "Keep Slotbound at the main menu. Raw files will be deleted on exit.", file=sys.stderr)
    try:
        print("Type ACCEPT to agree to the license and capture: ", end="", file=sys.stderr, flush=True)
        return input() == "ACCEPT"
    except EOFError:
        return False


def run_capture(manifest: Path, before: dict, *, seconds: int = 20,
                driver_factory=WindowsCapture, consent=ask_consent,
                inspect=check.inspect, local_archive: Path | None = None) -> dict:
    if type(seconds) is not int or not 10 <= seconds <= 60:
        raise CaptureError("Capture window must be 10-60 seconds")
    if before.get("status") != "baseline_match" or before.get("runtime_allowed") is not False:
        raise CaptureError("Startup capture requires reviewed baseline")
    workspace = None
    try:
        with capture_stage("preflight"):
            driver = driver_factory()
            driver.preflight()
        with capture_stage("consent"):
            if not consent():
                return {"status": "capture_cancelled", "runtime_allowed": False, "loader_verified": False}
        with capture_stage("workspace"):
            workspace = Path(tempfile.mkdtemp(prefix="SBSE-startup-"))
        with capture_stage("procmon_obtain"):
            executable = (driver.obtain(workspace) if local_archive is None else
                          driver.obtain(workspace, local_archive=local_archive))
        with capture_stage("baseline_before"):
            startup_trace.compare_baseline(before, inspect(manifest))
        pml, raw = workspace / "capture.pml", workspace / "raw.csv"
        print("Recording ordinary Slotbound startup...", file=sys.stderr)
        with capture_stage("recording"):
            cutoff = driver.capture(executable, pml, seconds)
        with capture_stage("export"):
            driver.export(executable, pml, raw)
        with capture_stage("csv_filter"):
            filtered = filter_csv(raw)
        with capture_stage("baseline_after"):
            startup_trace.compare_baseline(before, inspect(manifest))
        with capture_stage("trace_analysis"):
            report = startup_trace.analyze_csv(filtered, before["game_directory"])
        if cutoff:
            report["status"] = "trace_incomplete"
            report["note"] = "Capture reached size cutoff; repeat a shorter capture."
        report.update(trace_source="automatic_procmon_csv", build_id=before["build_id"],
                      before_after_baseline_match=True, capture_seconds_requested=seconds,
                      size_cutoff_observed=cutoff, ordinary_game_launch_requested=True)
        print("Close Slotbound normally when ready.", file=sys.stderr)
        return report
    finally:
        if workspace is not None:
            try:
                shutil.rmtree(workspace)
            except OSError as exc:
                # Local stderr only; explicitly disclose cleanup failure, never silently retain a raw trace.
                print(f"WARNING: private capture workspace could not be removed: {workspace}. "
                      "Close Process Monitor and delete that directory manually.", file=sys.stderr)
                raise CaptureError("Temporary capture cleanup incomplete; see local warning",
                                   stage="cleanup", kind="os_error") from exc
