# First native game-side Lua witness

Preview.21 found no explicit startup extension or command-line markers.
The earlier Windows debugger observation confirmed the game invokes the
public Lua 5.1 ABI function lua_resume. The user's reported permission
allows a documented modding investigation. This experiment uses a
disposable local installation copy only. It is not a production loader
and does not authorize gameplay mods.

## What the trial actually does

The tool verifies Steam build 27477013 and all audited runtime library
fingerprints. It reads the real Lua DLL's named export metadata and refuses
unreviewed structures, missing public functions, non-Lua exports, sparse
ordinals and aliases. It compiles original SBSE C source, retaining the exact
original Lua DLL beside the trial bridge. It checks named exports, ordinals
and forwarding targets. The bridge forwards the original library's exports
except the single documented lua_resume function, which forwards after the
one-shot witness. There is no launch-time process injection, original install
replacement, package extraction, patched executable, proprietary source
redistribution, Steam API alteration or protection bypass.

Before the first eligible resume of a fresh coroutine, it invokes a protected
call on that actual Lua state. The fixed SBSE-owned chunk returns 137 without
accessing game globals, gameplay, Lua libraries, user scripts or network.
It checks balanced stack depth and calls the original resume with the
original arguments, preserving the return value. A separate local selftest
first creates a coroutine in the actual copied interpreter and checks that
the original coroutine returns 73. The preparation command never launches the game.
A user-observed receipt from the Slotbound process is needed to establish
in-game execution. A controlled first resume may never occur in a particular
game build; success is not assumed. Native ABI failures can crash a process.

The bridge only attempts the fixed witness when the executable and bridge
are colocated in a named SBSE-NativeTrial directory with its marker, and the
executable is Slotbound.exe or the original test host. It does not provide a
general plugin loader, attach to a running game, read arbitrary Lua scripts
or make network calls. Do not copy the bridge into Steam. A game that requires
Steam authorization or rejects the changed copy is a stop condition, not a
reason to change authentication, protections or integrity mechanisms.

## Prepare and build on Windows

Close Slotbound. A Visual Studio installation with the C++ x64 tools and
Windows SDK must be available; the tool discovers it through vswhere.
No game binaries are sent to GitHub or included in the preview.

```powershell
Set-Location "$HOME\Documents\Slotbound-Script-Extender"
git pull --ff-only
if ($LASTEXITCODE -ne 0) { throw "Git pull failed." }

py -3.13 -m src.runtime.native_trial
```

This creates a new local temporary directory, compiles the original bridge,
copies only the audited game files, verifies the exact export parity and
runs the independent selftest with the actual copied DLL. A failure leaves
runtime denied and removes the trial marker; no game is started. Do not
reuse a failed directory. The files are private local copies and must not
be uploaded or committed. Remove the entire disposable directory after
closing any process from it. The original Steam installation is unchanged.

## Stock control (preview.24)

On build 27477013 the preview.23 process exited with code 1. All 23 samples
missed the staged image, its window and its module inventory. The observer
reported no other Slotbound instance. Neither game receipt appeared. The
verified snapshot matched both saves after exit. The exit code and missing
receipts do not establish why the process ended.

For ordinary play, launch Slotbound from the Steam library. For the next
diagnostic close Slotbound, put Steam in Offline Mode, disconnect networking
and run this from the repository root in normal Windows PowerShell. Confirm
that the active save folder is `%APPDATA%\Slotbound_full` or pass its actual
path with `--save-dir`. No administrator privileges or compiler are needed.

```powershell
py -3.13 -m src.runtime.observed_trial --run-offline --control
```

Remain at the main menu for ten seconds if it appears and quit normally.
Close any redirected instance or error dialog and report what you saw.
Stay disconnected until every Slotbound instance is closed. The copy uses
your Windows profile and the same verified save backup procedure as the
observed trial below. SBSE cannot independently verify isolation.

This runs one fresh copy containing the 12 reviewed game files under
their original names plus five notices. The original Lua DLL stays in
place. There is no bridge, marker, probe or Lua test in this folder.
`omitted_top_level_entries` counts other entries in the installed directory
without recording their names. This is a comparison of staged launches.
The working directory and launch context still differ from a Steam launch.

- `mode` is `stock_control`. Both Lua fields are `not_applicable`.
- `control_window_observed` means the staged window was seen, the process
  exited with code zero and the recognized saves matched. A dialog also
  counts as a window. Record whether the menu actually appeared.
- `control_exit_without_window` means a clean exit with no observed window.
- If the control also exits with code 1, that outcome can occur without the
  bridge. Identical exit codes can still have different causes.
- If the control reaches the menu, investigate differences between the two
  trials. Timing, output capture, and the local environment can also vary.
- Neither outcome enables mods or proves the game ran SBSE code.

### Launch details for both modes

PowerShell signals readiness before the launcher creates the process.
A missing readiness response stops the trial before game launch. The
observer can still miss very short events. `lifetime_ms` uses the child's
Windows creation and exit timestamps where available, excluding time
spent waiting for the observer. A null value means unavailable.

`startup_output` summarizes stdout and stderr separately. Readers drain
both pipes and check only the first 64 KiB of each for fixed error phrases.
Reports contain byte counts, completion and truncation flags, and category
names. Raw text is neither saved by SBSE nor printed. A marker is a clue.
A silent process or an empty list cannot exclude any cause. A descendant
that holds a pipe open can leave a stream incomplete. Neither observer
timeout nor incomplete output causes the launcher to stop a game.

## Observed trial (preview.23)

On build 27477013 the first Windows trial verified 148 exports, the independent
probe and both save checksums. The game receipt was absent. The previous
launcher waited for exit without recording the exit code or any window. The
Windows Application query returned no matching crash events. This leaves the
launch outcome unknown.

The native trial is separate from the control. It builds its own copy and ignores
all old trial folders. Close Slotbound. Confirm the active save folder is
`%APPDATA%\Slotbound_full` or specify another confirmed location with
`--save-dir`. Put Steam in Offline Mode and disconnect networking before
running this command from the repository root in normal Windows PowerShell.

```powershell
py -3.13 -m src.runtime.observed_trial --run-offline
```

The switch confirms that the user is offline and requests one launch. SBSE
does not change network settings, verify isolation or control Steam.
The copy can access the same Windows profile as the installed game. A fresh
verified snapshot covers only save_fallback.dat and save_fallback.bak if
present. The .dat file must exist. This test never restores or edits a save.
Close any running copy if Steam redirects, the game reports an integrity or
authorization error, or unexpected behavior occurs. Stay at the main menu
for about ten seconds if it appears and quit normally. Avoid gameplay and
remain disconnected until every Slotbound window is closed.

The launcher checks the reviewed build and dependencies, compiles and tests
the bridge, verifies the new directory and compares saves to the snapshot
again before starting its own copy. It retains the process handle for the
exit code even when a quick exit precedes the first PowerShell sample.
The Windows observer uses 25 ms waits in the first second and 200 ms
waits thereafter for up to 90 seconds,
including up to five seconds after all observed Slotbound instances disappear.
It does not take screenshots, read game state, send input or close windows.
It may miss brief events. A window
handle cannot identify a scene. Another image classified as installed
indicates a separate process from the expected Steam path. It does not
establish which process started it.

The first eligible or skipped resume writes SBSE-resume-game.json once.
It records the first gate only. A skipped first call leaves later eligible
calls available. The fixed test result is still SBSE-lua-game.json. The
independent host has its own pair of files. Both roles must match their
launch PID and the gate file alone gives no proof of Lua chunk execution.
The admission checks are unchanged. No additional Lua code runs.

The printed JSON is also saved as SBSE-trial-summary.json in the new local
trial directory if writable. Share only this summary. It omits paths, PIDs,
window titles, raw save hashes and raw application messages. The backup ID
and directory are printed separately for local use. A status requiring review
returns exit code 2. A successful observation returns 0. These are separate
from the child exit code shown in the JSON.

| Evidence | Interpretation |
|---|---|
| launch_failed or nonzero_exit | Check the OS error or child exit code. An exit code alone cannot identify the cause. |
| close_game_and_review | A process may still be running. Close it normally. Save comparison may be pending. |
| review_saves | Keep the backup. Inspect added, changed or missing recognized files before further testing. |
| another_slotbound_observed | Check other_slotbound_images and other_window_seen for a possible relaunch. |
| window_seen_no_receipt | The staged image had a window. The callback and calculation were not confirmed. |
| resume_seen_no_result | Check first_resume for the initial gate. A missing result does not prove all later resumes were skipped. |
| game_lua_observed | The fixed calculation passed in that staged process with a balanced stack, a clean exit and unchanged recognized saves. It supplies no authorization for gameplay mods. |

## Manual game test, after successful preparation

The user can perform the trial on their existing PC instead of Windows
Sandbox, but a copied executable does not isolate the Windows user profile.
Back up the real save location, ensure Steam is in Offline Mode, disconnect
networking and use the idle main menu only. If the save location or backup
cannot be confirmed, stop before launching the trial. Do not run a game,
change any gameplay state, connect online, or use achievements/leaderboards.
Do not reconnect until the game copy is closed. If the game is redirected to
the original install, shows an integrity or authorization warning, or fails to
run normally, stop.

Once a verified backup and offline main-menu test are established, invoke
the copied executable using its full reported path and working directory,
not Steam's game launch command. Close the copied game normally. Read
SBSE-lua-game.json from the trial directory if present. The distinct 'game'
role and protected result with equal before/after stack depth are the evidence
sought. The selftest receipt alone is not a live game receipt. A missing or
failed receipt is not a successful integration. Do not attempt a different
hook or disable any integrity checks.

Even a successful fixed witness does not discover gameplay callbacks or
prove offline gameplay isolation, persistent mod loading, or an integrated
menu. The next engineering task after that success is a verified cooperative
Lua lifecycle bridge on the game thread. runtime_allowed stays false.

## References

- Windows process timestamps https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getprocesstimes

- Lua 5.1 public C API: https://www.lua.org/manual/5.1/manual.html#3
- LuaJIT ABI compatibility: https://luajit.org/extensions.html
- Windows named/ordinal exports: https://learn.microsoft.com/en-us/cpp/build/exporting-from-a-dll
