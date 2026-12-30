# Unified Windows diagnostics (preview.18)

Use this command after an ordinary Steam update or to investigate the currently
installed game. The diagnostic reports only evidence; it does not load mods,
install SBSE into Slotbound, alter game files, or enable gameplay modifications.

## Read-only checks without administrator rights

Open Windows PowerShell 5.1, with Python 3.13 installed:

```powershell
Set-Location "$HOME\Documents\Slotbound-Script-Extender"
git pull --ff-only
if ($LASTEXITCODE -ne 0) { throw "Git pull failed." }
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\tools\Invoke-SBSEDiagnostics.ps1
```

The script runs the Python test suite by default and then collects a shareable
JSON report. Use `-SkipTests` after a successful test run if repeating the same
diagnostic. Use `-Live` while Slotbound is already running for a read-only process
and module inventory; the unmodified game may be online. No debugger is needed.
Use `-Manifest "full path to appmanifest_4459590.acf"` only if Steam library
discovery cannot identify a unique installation.

After a Steam update, the report compares the five required SHA-256 fingerprints
with each reviewed baseline. Matching, changed, missing and unobserved files are
distinct. All ties for the closest baseline are reported; even a byte-identical
but new Steam build is not automatically approved. This is a compatibility
triage tool, not an automatic adapter port or catalog enrollment.

## Automated real startup observation

Requirements: x64 Windows 11 or later, Python 3.13 x64, Steam already open
normally, no running Slotbound or Process Monitor. Close private or unrelated
applications first. Do not run another Process Monitor session concurrently.

1. Open Windows PowerShell as Administrator.
2. Run:

```powershell
Set-Location "$HOME\Documents\Slotbound-Script-Extender"
git pull --ff-only
if ($LASTEXITCODE -ne 0) { throw "Git pull failed." }
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\tools\Invoke-SBSEDiagnostics.ps1 -CaptureStartup
```

3. Review the [Sysinternals license terms](https://learn.microsoft.com/en-us/sysinternals/license-terms)
   and the capture notice, then type `ACCEPT` if you agree. The tool downloads
   Process Monitor from Microsoft, extracts only the x64 executable and checks
   its valid Microsoft Authenticode signature before running it. The license
   switch is used only after explicit consent. No third-party executable is
   bundled in SBSE.
4. Steam receives the normal Slotbound launch URI. Stay at the main menu;
   do not enter a run. The requested startup window defaults to 20 seconds
   (use `-CaptureSeconds 30` if startup takes longer). A polling threshold
   stops capture early at approximately 128 MiB. This is not a strict kernel
   log quota; oversized PML/CSV files are refused before deeper processing.
5. The trace is terminated, exported to CSV, filtered to Slotbound, and analyzed
   against the before/after fingerprint baseline. A live read-only inventory
   follows if capture returned an observation. Close the game normally.
   The ordinary game startup itself can perform its normal Steam/save activity;
   SBSE does not alter those systems.

The capture uses the documented Microsoft
[command-line capture procedure](https://learn.microsoft.com/troubleshoot/windows-client/shell-experience/troubleshoot-apps-start-failure-use-process-monitor)
and the Process Monitor help's export switches. An exact real capture
on the user's Windows machine is still required; CI does not execute Procmon,
launch a game, or download Microsoft binaries. Process Monitor can leave its
own capture settings and license acceptance in the local Windows profile;
`/NoFilter` resets prior filters. It uses a normal system diagnostic driver.

The brief system-wide recording can include sensitive unrelated activity,
paths and process details. Raw PML, CSV, and downloaded executable reside in
a fresh temporary workspace and are removed on normal success/failure;
if cleanup cannot finish (for example a still-open Process Monitor handle),
the tool reports the exact local directory on stderr. Close Procmon and delete
that directory manually. Do not upload it, or commit raw logs. Forcefully
terminating the PowerShell/Python process or shutting down can also leave a
temporary directory. Use Task Manager or the Process Monitor UI to stop a stuck
capture; do not force-close the game.

Only the sanitized JSON between the opening and closing braces should be shared.
It contains reviewed filenames and hashes, selected public PE engine evidence,
known candidate labels, module names, trace counts and blockers. It excludes
absolute paths, PIDs, command lines, arbitrary import names and raw exception
details. Game-relative candidate paths are shown; outside-install paths are
redacted. Review the summary before sharing.

## Reading the results

- `diagnostic_completed`: a read-only static probe completed. This does not
  establish runtime support. `update.review_required` is independently checked.
- `candidate_lookups_observed`: a single process accessed the expected package
  and also made a candidate Lua/LÖVE or extension directory lookup. This is
  not proof of a loader or a supported entry point.
- `no_candidate_lookups_observed`: package access observed with no candidate
  lookup in the captured window, not proof that no loader exists.
- `trace_incomplete`: no package coverage, more than one process, or an early
  size cutoff; repeat a clean short capture.
- `capture_cancelled`, `capture_refused`, `not_attempted_unreviewed_build`:
  no usable capture evidence; review the accompanying status.
- Exit 0: requested observations completed on a recognized baseline. Exit 2:
  review required (including unknown builds, incomplete observations and
  cancelled capture). The JSON is still useful.

Every report denies runtime authorization. A build update may require a new
reviewed baseline and adapter changes. Neither this diagnostic nor an online
main-menu test proves offline gameplay isolation.

## Capture failure recovery

Preview.17 reported a generic capture failure on the user's machine even
though the static probe matched all five reviewed fingerprints. The exact
failed operation was not identifiable from that report. Preview.18 uses a
single Windows process inventory that tolerates absent process names and
reports a stage, failure kind, and optional numeric OS/command result without
exposing command lines, paths or raw exceptions.

If startup is refused, read `startup.failure_stage`:

| Stage | Meaning / response |
| --- | --- |
| `preflight`, `process_inventory` | Check administrator rights, Steam running normally, game and Procmon closed. A missing process name is not itself an inventory failure. |
| `procmon_download`, `procmon_local_archive` | Verify the Microsoft download or supply an existing official ZIP. |
| `procmon_extract`, `procmon_signature` | The archive/executable did not pass the required checks. Do not run it or bypass verification. |
| `procmon_start`, `procmon_ready` | Procmon could not start or open the trace. Close Procmon and retry. |
| `steam_launch`, `capture_poll`, `procmon_stop`, `procmon_export` | Review the normal game launch, capture, stop or conversion. Close Procmon normally if needed. |
| `baseline_before`, `baseline_after`, `csv_filter`, `trace_analysis` | Evidence could not be validated; no runtime authorization. |
| `cleanup` | Close Procmon and remove the private temporary directory named on local stderr. |

If downloading fails, reuse an official Process Monitor ZIP already downloaded
from Microsoft (not an arbitrary executable). Pass its full path using:

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\tools\Invoke-SBSEDiagnostics.ps1 -CaptureStartup -ProcmonArchive "C:\path\to\ProcessMonitor.zip"
```

The tool copies a bounded ordinary ZIP into its private workspace, extracts
only the expected x64 executable, verifies the Microsoft signature again,
and deletes only its own copy. The original ZIP remains unchanged. Explicit
consent is still required. This fallback does not weaken any capture gate.

## Existing local CSV

For a manually exported Process Monitor CSV, use the existing
[startup trace procedure](startup-trace.md) or the unified redacted report:

```powershell
py -3.13 -m src.compatibility.diagnostics --trace-csv "$SBSETraceCsv" --before "$SBSETraceBefore"
```

This streams UTF-8 or BOM-marked UTF-16 CSV, rejects malformed or oversized
records, and keeps only the five necessary columns and exact Slotbound process
name. It does not delete a manually supplied trace file.

## Verification

The automated suite tests update classification, unknown-build refusal,
privacy projection, CSV encoding and size limits, exact archive extraction,
consent, before/after baseline checks and cleanup with synthetic data and a
fake capture driver, mocked Process Monitor command contracts and Windows PowerShell syntax. A Windows CI smoke test also executes the real PowerShell process inventory,
including an intentionally absent process name, without starting Steam, the game
or Procmon. The real capture is still pending verification.
