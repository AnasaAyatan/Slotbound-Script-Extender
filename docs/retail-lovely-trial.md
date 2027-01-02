# Retail startup trial — Steam build 27477013

> Current v0.3.0 navigation: use **Play** for built-in mods and Steam loading, **Advanced sessions** for managed or isolated launches, and **Mods** for package settings. Historical screenshots and button names below refer to earlier retail previews. See the [current user guide](user-guide.md).

Status: experimental. The title-screen menu and shutdown callback have been
observed on the reviewed retail Slotbound session. The launcher removed its
own DLL, and the operator showed three completed spins before the first battle. Wave starts,
full observation threshold, isolated identity and item effects remain unverified.
This source-only trial is separate from the released manager and developer
loader. It is not a release of gameplay editing support.

The existing [AutoBound architecture](https://github.com/acentrist/AutoBound/blob/main/docs/Architecture.md)
reports a working runtime route on Slotbound 1.0.5, build 27477013. It uses
[Lovely v0.10.0](https://github.com/ethangreen-dev/lovely-injector/releases/tag/v0.10.0)
(MIT), its Windows x64 proxy, a private mod directory and a pattern patch to
the LÖVE boot script before the main loop. SBSE uses that documented patch
interface with its own adapter and existing Lua package runtime. No AutoBound
automation code, game assets or extracted game files are distributed.

## Test on Windows

Close Slotbound and the external SBSE Companion, leave Steam running and open
PowerShell in the source checkout. It needs the same 64-bit Python 3.13 used
for the earlier independent test. No admin privileges should be necessary.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\tools\Test-SBSERetail.ps1 -Launch
```

The first run downloads the pinned upstream release archive and checks its
SHA-256 and the extracted DLL digest. It verifies the Steam build and all
five known file hashes twice. It refuses existing winmm.dll or version.dll.
It does not alter the main executable, game package or game data files.
An isolated temporary Mods directory contains only the checked-in, reviewed
Field provisions starter and the original SBSE observation adapter.

At the title screen press **F10**, verify SBSE's menu is drawn, press **Esc**
and close Slotbound normally. Do not start or overwrite a run during this
first test. The standard Steam profile remains in use and normal game
startup and shutdown may write its own data. SBSE does not claim save or
Steam Cloud isolation. The trial pauses game updates while the menu is open.

The launcher waits for the verified process to close and removes its own
temporary loader if digest and timestamps still match. It retains all
evidence and diagnostic logs in the printed temporary directory. If the
terminal is forcibly closed, close Slotbound and manually review the
temporary winmm.dll before removing it; never delete an unrelated loader.
The original archive can be supplied with -LovelyZip for offline reuse.
Omit -Launch to assemble and inspect without installing or starting anything.

The resulting JSON distinguishes loader entry, starter activation, genuine
update callbacks, F10 rendering/closure and ordinary shutdown. A complete
title test reports retail_title_trial_passed. Send the JSON for review.
A pass does not establish gameplay field semantics, save isolation or effects.

The initial January 2, 2027 local test showed the native F10 menu, its
Field provisions active state, and menu phase. The partial terminal receipt
included menu_draw, menu_close and shutdown. Its first lines were truncated
by PowerShell provider metadata serialization. The compact receipt reader
now reads the original staged text directly, without requiring a second
launch:

```powershell
py -3.13 -I -B .\tools\retail_receipt.py --stage "ACTUAL_EVIDENCE_DIRECTORY"
```

A previously recorded receipt uses cleanup=unknown; this cannot establish
whether the temporary DLL was removed. The next preflight still refuses
existing loaders. New launcher receipts record removal separately.

After a title pass, with a backup and disposable unranked game session,
repeat using -Launch -ObserveGameplay and manually complete a wave start
and three spins. No automated inputs or in-game writes are performed.
A gameplay receipt reports whether the observation threshold (one wave and
three spins) was reached. Compare the recorded counts with the actions
actually performed; a threshold alone does not validate the event mapping.
The adapter uses phase, battlefield mode/wave and reel activity observations;
the reported counts require live validation against the actual actions.
Item inventory earned inside SBSE is diagnostic in the default mode.
The player can view inventory, event counters, mod panels and package status
in F10. Up/down or mouse selects, Enter applies, Esc returns. Package
enable/disable changes apply at the title screen only and are session-local.
Dependencies are enforced on reload; persistent selection/configuration lives
in the desktop manager.

## Load an installed profile

From the source checkout, run `py -3.13 -m src.manager.player`.
Open **In-game Lua**, choose a profile under Profiles, install/request trusted
ZIP mods under Mods, then choose **Launch retail profile**. The manager
displays the exact package IDs, versions and content hash prefixes before
starting an independent managed launcher. Close the external Companion first.
The installed profile is staged as a reviewed immutable entrypoint/config
snapshot, not a live directory of editable scripts. Up to 32 packages can
be staged (including dependencies). Scripts run in the game process; the
Lua API is not a security sandbox. Only run trusted packages.

CLI alternative:

```powershell
$review = py -3.13 -I -B .\tools\prepare_retail.py --review-profile | ConvertFrom-Json
$review | ConvertTo-Json -Depth 8
# Review package IDs, versions, hashes and approval before accepting.
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\tools\Test-SBSERetail.ps1 -Launch -ObserveGameplay -Profile -ApprovalSha256 $review.approval_sha256
```

A changed profile, configuration, package content or build invalidates
approval. The normal retail mode never permits SBSE item mutations.

## Experimental disposable identity

**Read before use:** this is a new, unverified retail path. Disconnect from
online play, put Steam into Offline Mode and disconnect network access before
launching. Back up saves separately too. Only use a disposable run. This
redirects LÖVE's public filesystem identity, not arbitrary OS or Steam API
writes; no assertion is made about Steam achievements, cloud or leaderboards.
Close Slotbound first. Select the actual stock save folder containing
`save_fallback.dat`, and supply the previously downloaded pinned Lovely ZIP.
The launcher verifies a recognized-save backup and compares the same files
before and after launch; no stock save is restored or replaced by SBSE.

```powershell
$save = Join-Path $env:APPDATA 'Slotbound_full' # Verify actual location first.
$zip = 'C:\path\to\verified\lovely.zip'
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\tools\Test-SBSERetail.ps1 -Launch -ObserveGameplay -Isolated -ConfirmOffline -SaveDir $save -LovelyZip $zip
```

Open and close F10 at title, start a fresh run, observe one wave start and
three completed spins, inspect F10 again, and quit normally. A successful
isolated receipt records both identity checks, unchanged recognized stock
saves, loader removal and gameplay threshold. It does not prove the absence
of writes through other APIs. The new identity directory is retained for
inspection, and the receipt is saved in the evidence directory.

Only after that receipt succeeds, the experimental effect trial accepts
`-EnableEffects -IsolationProof 'ACTUAL_PRIOR_EVIDENCE_DIRECTORY'` in
addition to the same isolation flags. Effects initially remain off until
the user selects Mode in F10 and presses Enter. A voucher grants five spin
credits only while reels are idle; a field kit heals eligible living wounded
allies during battle. The adapter blocks writes on missing or out-of-range
state, inactive runs, lost identity or unavailable inventory. Effect-use
evidence is not a verified gameplay result: compare actual game values and
report them before considering broader support.

## Verification and remaining work

The Python tests check fingerprint refusal, staging, the manifest and
exclusive loader policy. The Lua fixture drives actual SBSE runtime
activation, wave and spin transitions, F10 rendering and restoration of
callbacks; it is not retail evidence. Windows CI parses the launcher and
runs the fixture under Lua 5.1 and LuaJIT. Live gameplay mapping, isolation and effect semantics still require Windows retail testing. Do not publish a production release until these have been verified.

### Debugging a spin-only match

A retail profile launch on build 27477013 successfully activated its mod,
rendered and closed F10, shut down and removed the loader, but an operator
reported spinning without starting a battle and the receipt recorded zero.
The earlier observer required a valid wave ID even during reel selection.
The revised observer permits a confirmed reel phase with a slot table before
the first wave has an ID; battle events still require the wave ID. A fallback
samples the actual main loop only when the normal update hook did not sample.
Effects stay blocked if a callback is replaced or active gameplay needs the
fallback; game pause is not guaranteed in that case.

The receipt now reports independent spin and wave thresholds and a bounded
`observation_trace` at shutdown. These are counts of callback samples, phase
samples, raw reel/payout/blink/pending signals, event edges, and missing hooks;
no raw save contents or gameplay input are collected. A spin-only test can
pass the spin threshold while the combined threshold remains incomplete.
The later operator screenshot showed **Completed spins 3**, **Wave starts 0**,
and the spin phase. This confirms observation of pre-battle spins in retail;
wave mapping and fallback-free isolated gameplay remain unverified. The
receipt retains its separate spin and wave thresholds.


## Managed play and session history

In the source checkout, the **In-game Lua** tab is now the retail dashboard.
Select the persistent profile, install/request the mods you want, and choose
**Launch retail profile**. After approval, the independent launcher stages it
under the manager's local storage and automatically watches for game exit and
cleans up its owned loader. Native F10 does not require the desktop companion.
The badge reflects observed in-process callbacks rather than simply claiming
a running Lua process. Managed sessions do not require an F10 checklist, a
minimum number of spins, or a battle; QA receipts retain independent thresholds.
A completed session still requires orderly startup, frame, shutdown and
loader cleanup evidence, with no observed plugin failure.

The dashboard shows session history, profile, mode, observed spins and waves;
select a session for the receipt and launcher log. **Copy receipt** copies the
current observation or finished receipt. **Open session folder** opens the
local managed run. Receipt data is not uploaded. There is no automatic export
or sharing. Keep the full run folder private: it contains staged Lua and
profile configuration. Closing the manager does not terminate the launcher;
close Slotbound normally. Reopening the manager preserves history, but
cannot independently confirm a previously detached launch remains alive.
The manager caches the exact pinned Lovely ZIP after a completed launch
and verifies it on every reuse. A changed archive is refused.

**Isolated observation** uses the same reviewed profile and requires selecting
the actual stock save folder, a verified Lovely ZIP (or cache), and explicit
offline/disconnected confirmation. This does not enable item effects.
**Isolated effects** selects a previous managed, successful effect-blocked
isolated session. It requires a matching build and guard, complete package
activation, valid strict observation milestones, unchanged recognized stock
saves, and no missing callbacks or active fallback samples. Use the same
stock save folder and Steam installation as the prior receipt. The new
launch uses a fresh disposable identity; effects are still off until the
player explicitly enables Mode in F10. The CLI enforces the same proof and
target checks. The proof is local diagnostic evidence, not an attestation
of isolation from all OS or Steam APIs.

### Mod authoring example

**Add Run metrics** installs an original read-only package from
`examples/game/sbse.run-metrics`. It displays completed spins, wave starts,
active time and optional phase, and has a Reset panel button. Reset only
changes its own counters. Field provisions and Run metrics can coexist.
The existing package manager handles ZIP install, configuration, selection,
dependency ordering and recovery. Native package toggles are session-local;
failed plugins and dependent blocks are counted in the receipt without
copying arbitrary mod logs. A synthetic three-package fixture tests
dependency disable/re-enable and both real example entrypoints.

**Add Quartermaster** installs a configurable supply pouch / spin token
example with reward bounds, resource status and ally summary. See the
[gameplay scripting contract](gameplay-scripting.md) for event schemas and
capability detection. Its experimental coin effect is not retail-validated.

The manager dashboard and the examples are source-branch features until a
later validated release. Actual event semantics, isolated identity and
effect application still require retail validation; successful fixtures are
not evidence of a real game's behavior.

## Retail preview distribution and settings

The development manager has a **Mod settings** dialog under Mods. It uses
manifest-declared toggles, stepped numeric inputs and choice lists. Each
setting can use the package default. Save commits the entire validated form
to the named profile in one atomic operation; cancel changes nothing. Changes
to the same declared settings from another writer or an incompatible package
version/schema invalidate an open form. Undeclared JSON keys are preserved.
The game receives a new approved snapshot on the next launch, not a silent
hot reload of scripts or runtime settings.

Build the retail-enabled portable package separately from the released
companion:

```powershell
py -3.13 -B .\tools\build_retail_player.py .\dist\retail
```

The native-only ZIP includes the desktop manager, game-side Lua, four
starter packages, the verified-loader launcher and recovery tools. The
external companion does not bundle its separate Lua worker dependency in
this variant. Pass `--wheel path\to\lupa-2.6-cp313-cp313-win_amd64.whl`
to include the pinned external Lua 5.1 library. The separate Windows
workflow builds both variants and exercises the extracted manager with
fixtures, not Steam. They are preview artifacts, not production releases.

Extract outside Steam, use Start-SBSE.cmd directly or Install-SBSE.cmd to
install into a new versioned folder under %LOCALAPPDATA%\SBSE-app\versions.
The installer checks the complete per-file checksum list, refuses linked
paths, and never overwrites a different installed version. It does not
install Lovely into the game; this remains the job of the reviewed temporary
launcher. Existing %LOCALAPPDATA%\SBSE profiles and backups are untouched.
Standard Windows x64 Python 3.13 with Tk remains a prerequisite.

## Interrupted loader recovery

New launches persist a fixed ownership record (session token, pinned digest,
creation and modification timestamps) after copying the loader and before
starting Steam. A caught launch failure now attempts ordinary cleanup and
emits a receipt when possible. If the launcher was interrupted, select that
session and click **Recover loader** with Slotbound closed. The separate
PowerShell recovery helper acquires the same installation mutex, verifies the
recorded stock build and loader metadata, and removes only the exact owned
DLL. A recovery record is consumed before removal to prevent automatic
retry after ambiguous failures; the old receipt is retained unchanged.

If the marker is missing, the file changed, the game is running, a launcher
owns the mutex, or the installation changed, recovery is refused. For older
sessions without a marker, manual review is still necessary. This is not
a general-purpose DLL cleaner. No game save or stock executable is changed.


## Direct Steam auto-load (retail preview 5)

With Slotbound closed, select the native mod profile, open the manager's
**Steam auto-load** tab, and choose **Enable / update Steam auto-load**.
Review the package list and approve the immutable snapshot. Then start the
game normally through Steam and press F10; SBSE need not remain open.
Lovely v0.10.0 derives the default Windows mod directory from the executable
stem and roaming data directory ([upstream implementation](https://github.com/ethangreen-dev/lovely-injector/blob/v0.10.0/crates/lovely-core/src/lib.rs#L107-L147)).
SBSE publishes its snapshot into `%APPDATA%\Slotbound\Mods\SBSE` and
the pinned archive's verified `winmm.dll` into the reviewed game directory.
No Steam configuration is modified. Lovely may create a console; optionally
add `--disable-console` in Steam's launch options. Existing `--vanilla`,
`--mod-dir` or LOVELY_MOD_DIR overrides can prevent default startup; remove
conflicting options. Other loaders or third-party Lovely mod directories are
refused at install; do not place unrelated packages into the default Mods
directory after installation.

Auto-load stores its ownership record and latest native callback evidence
under the manager state directory's `steam-autoload` folder. Use **Refresh status**
to read the last recorded startup. This is not a live process connection.
Whenever changing installed mods, profiles or settings, explicitly run
**Enable / update Steam auto-load** again to approve the new snapshot.
Profile updates replace the previous owned loader/snapshot; an interrupted
update can leave auto-load disabled and may require **Disable / recover**
before reinstalling. No profile or save files are changed. Removal verifies
the exact loader hash and file identity, and the snapshot contents; unrelated
or changed files are retained. If recovery removes the loader but refuses a
changed snapshot, the loader is disabled and the modified files remain for
manual review. Disable auto-load before managed or isolated launches.

Default direct Steam startup is effect-blocked. Retail Windows screenshots
confirmed installation, normal Steam startup, native F10 in a match and
the installed cheat controls at title in blocked mode. No effect-use result
or isolated proof was established.
At each SBSE startup, the original Lua guard checks the executable location,
Steam build and all five reviewed fingerprints using LÖVE's SHA-256 API.
If checks fail, no SBSE package code is loaded and no callbacks are installed.
The pinned Lovely DLL still loads before this guard and is not guaranteed
compatible with future game/engine versions; disable auto-load before an
update when possible. The guard reads the reviewed files at startup and can
increase launch time. The default-path setup is tested with synthetic files and native F10 was
observed in a direct retail Windows launch. Actual gameplay effects remain
unverified.


## Direct local cheats (retail preview 6)

Open the Steam auto-load page and choose **Enable local cheats**, not the
ordinary observation button. It requires the requested SBSE Cheats package,
explicit approval, an actual normal save directory containing
save_fallback.dat, and a checksum-verified backup of its recognized save
files. The owner record distinguishes this approved mode. Existing preview 5
installations can be replaced without reinstalling mods or profiles.

Launch directly through Steam in Offline Mode, disconnected, local/unranked
play only. Press F10 then Tab, select Mode and press Enter twice. The first
press displays the normal-save warning; the second confirms the operator's
offline/local use. Moving selection or closing the menu cancels incomplete
confirmation. The bounded cheat commands become available in appropriate
live phases; the expected normal save directory and callback integrity
are checked again at each mutation. Returning to title, ending the run,
losing callback integrity or a mismatched save path disarms the controls.
Inventory item effects remain isolated-only. The default auto-load button
can replace this snapshot with observation mode; Disable / recover removes
the owned loader and snapshot while retaining the backup and normal saves.
After changing mod selection or settings, reapprove with the local-cheats
button to keep local cheat access.

No Steam online-status check or isolation is asserted. The game can autosave
changed values to normal saves, and cloud, achievement or leaderboard
activity is not isolated. Do not use modified runs online or for ranking.
Retail screenshots show a successful coin increase and FREE pricing, but
exhausted Spins Left prevented the lever from starting another spin. Preview
7 distinguishes that allowance from free credits and updates both under
the existing guards. The changed effect is covered by regression fixtures;
its in-game confirmation is pending. See [cheat controls](cheat-menu.md).
