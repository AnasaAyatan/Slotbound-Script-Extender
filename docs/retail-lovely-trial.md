# Retail startup trial — Steam build 27477013

Status: experimental. The title-screen menu and shutdown callback have been
observed on the reviewed retail Slotbound session; gameplay mapping and the
complete cleanup receipt remain pending.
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
Item inventory earned inside SBSE is diagnostic only; applying a kit or
voucher to the game is explicitly blocked. The player can view inventory and
event counters in F10. Arbitrary installed user mods are not loaded by this
trial. They continue to work in the existing external manager.

## Verification and remaining work

The Python tests check fingerprint refusal, staging, the manifest and
exclusive loader policy. The Lua fixture drives actual SBSE runtime
activation, wave and spin transitions, F10 rendering and restoration of
callbacks; it is not retail evidence. Windows CI parses the launcher and
runs the fixture under Lua 5.1 and LuaJIT. Live gameplay testing is still needed to validate the observations. Do not enable gameplay
mutations or publish a production release until a separately isolated
session and the exact state adapters have been verified.
