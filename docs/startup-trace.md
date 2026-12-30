# Actual Slotbound startup file-lookup observation

Preview 0.1.0-preview.16 introduces a bounded, offline CSV analyzer, not a game
loader. It is the next game-side evidence milestone after the verified
cooperative adapter. A file lookup does not establish permission, execution
of Lua, or a supported extension interface. Absence of visible lookups does
not rule out internal, packaged, conditional or undocumented loading routes.

## Windows capture

Microsoft [Process Monitor](https://learn.microsoft.com/en-us/sysinternals/downloads/procmon)
is an external Windows file/process observation utility. The current official
download requires Windows 11 or newer (client). It may request administrator
privileges and first-run license acceptance. Only use the official signed
Microsoft executable. A capture can include private machine data; do not
capture unrelated applications, upload the CSV/PML, or enable boot logging.
Nothing here installs a game hook, modifies protected code, or executes mods.
Keep Slotbound at its ordinary main menu. No gameplay test is needed.

From the repository root, close Slotbound and any existing Process Monitor
session. Wait for Steam to finish updating the game.

```powershell
$traceRoot = Join-Path $env:TEMP ("SBSE-startup-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $traceRoot | Out-Null
$before = Join-Path $traceRoot "before.json"
py -3.13 src/compatibility/check.py | Set-Content -LiteralPath $before -Encoding UTF8
if ($LASTEXITCODE -ne 0) { throw "Game baseline check failed." }
if ((Get-Content -LiteralPath $before -Raw | ConvertFrom-Json).status -ne "baseline_match") {
    throw "Game baseline unrecognized."
}
$zip = Join-Path $traceRoot "ProcessMonitor.zip"
Invoke-WebRequest -UseBasicParsing -Uri "https://download.sysinternals.com/files/ProcessMonitor.zip" -OutFile $zip
Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $traceRoot "procmon")
$procmon = Join-Path $traceRoot "procmon\Procmon64.exe"
$sig = Get-AuthenticodeSignature -LiteralPath $procmon
if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "O=Microsoft Corporation(?:,|$)") {
    throw "Microsoft signature validation failed."
}
Start-Process -FilePath $procmon -Verb RunAs
$csv = Join-Path $traceRoot "slotbound-startup.csv"
Write-Host "CSV destination: $csv"
Set-Clipboard -Value $csv
```

In Process Monitor:

1. Review and accept the license yourself if prompted. Stop any active
   capture (Ctrl+E toggles capture), then clear the existing events (Ctrl+X).
2. Open Filter (Ctrl+L). Reset prior filters and add **Process Name is
   Slotbound.exe Include**. Apply the filter and enable **Filter > Drop
   Filtered Events**. Keep file-system events enabled; disable other event
   categories using the toolbar. Do not filter by a filesystem path because
   external extension-directory probes are part of the question.
3. Start capture (Ctrl+E). Launch normal, unmodified Slotbound via Steam.
   Wait for its main menu; stop capture immediately. Close Slotbound normally
   without starting a run. Do not restart it during the capture.
4. File > Save, choose **Events displayed using current filter**, select
   **CSV**, and use the printed destination (copied to the clipboard above).
   Leave the default CSV columns including Process Name, PID, Operation,
   Path and Result. Close Process Monitor.

If your Windows version or privilege policy does not support Process Monitor,
stop rather than bypassing policy. See
[Microsoft's capture guidance](https://learn.microsoft.com/troubleshoot/windows-client/shell-experience/troubleshoot-apps-start-failure-use-process-monitor).

## Analyze the local export

In the same PowerShell window:

```powershell
py -3.13 -m src.compatibility.startup_trace --csv "$csv" --before "$before"
```

The tool automatically rediscovers the same Steam installation, rechecks the
baseline, and refuses changed builds or fingerprints. On installations with
ambiguous library discovery supply the audited Steam manifest explicitly
to both the initial check and analyzer. The before/after checks are
observational; they are not cryptographic attestation of CSV provenance,
process identity or a guarantee that files were not changed and restored.
Steam may remain online for this ordinary, unmodified main-menu observation.

Only CreateFile, QueryOpen, QueryDirectory and ReadFile from the exact
Slotbound.exe process name are classified. A trace needs one named PID and
at least one successful package access in the recognized game directory
to be considered usable. This is a coverage heuristic, not proof that
every startup event was captured. Candidate groups cover .lua, .luac,
.love and selected extension directory components. The parser accepts
UTF-8 and BOM-marked UTF-16, refuses oversized input (32 MiB/100000 rows/
200 groups), and never opens any path mentioned inside the CSV.
It returns game-relative candidate names, aggregate redacted external
groups, allowlisted results, counts and build ID. It emits no personal
absolute paths, PID values, event Detail fields, or raw trace contents.
Review the JSON before sharing. The raw local trace and baseline contain
private data; keep them local and delete the disposable trace directory
when it is no longer needed.

Possible statuses:

- candidate_lookups_observed: a candidate path was queried; investigate its
  meaning with the developer. SUCCESS does not imply code executed.
- no_candidate_lookups_observed: this capture showed no classified candidate.
  Do not assume a loader is impossible.
- trace_incomplete: missing a successful recognized package access or one
  unique process; recapture briefly from application startup.
- trace_refused: malformed input, bounds violation or baseline mismatch.

All results retain runtime_allowed=false and loader_verified=false. Do not
create candidate files or directories, patch archives, attach a debugger,
inject a DLL, or bypass game integrity checks based on a speculative lookup.
The next integration step still requires a confirmed loading contract and
isolated offline session semantics.

For an automated Windows capture with no manual Process Monitor filtering, see the [unified diagnostic suite](diagnostic-suite.md). The manual workflow remains available.
