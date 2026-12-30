# Native LÖVE Mods menu preview

Phase 10 introduces an original, reusable Lua menu model and LÖVE 11.5 renderer
for the unified SBSE product. It is a standalone developer preview, **not**
Slotbound integration or a distributable gameplay mod. It uses no game assets,
no game DLLs, no proprietary source, no injection, no network, and no actual
game save. It does not execute installed package scripts.

By default, the Python launcher builds a reproducible seven-file `.love` ZIP archive of
original Lua source, starts an explicitly selected independent LÖVE executable,
and services a bounded data-only request/response mailbox in a fresh temporary
workspace. The actual existing SBSE manager performs the operations against
inert samples and a synthetic backup. There is no duplicate dependency solver
or package storage implementation. The renderer can later receive an authorized
game adapter implementing the same portable view/action contract. The Python
filesystem transport is a developer harness, not the proposed in-game bridge.

## Persistent local package mode (preview.14)

The same native renderer can now operate on an explicitly selected dedicated
SBSE package/profile store. Close the desktop manager and companion before
opening this mode; use one manager at a time. It does not seed example packages,
create a game installation, launch Slotbound, execute Lua packages, or enable
game runtime. An empty library is valid. Both desktop and native managers use
the same package, profile, recovery and backup services.

```powershell
$state = Join-Path $env:LOCALAPPDATA "SBSE"
$love = (Read-Host "Full path to independent love.exe").Trim('"')
py -3.13 -m src.manager.native_preview --love-exe $love --state-dir $state
```

Use the same explicit path with `py -3.13 -m src.manager.app --state-dir $state`
for custom-named profiles, arbitrary legacy JSON configuration editing,
and interrupted-transaction recovery. The desktop manager also supports ZIP installation/update. Close
that manager before reopening the native manager. The native mode supports
request/unrequest, profile creation/switching/copying/deletion, retained removal/restoration,
verified save backup/export, library refresh and read-only Steam diagnostics.
To install or update a package directly in the native window, drag one valid
SBSE ZIP from Windows File Explorer onto the window. The UI copies up to 64 MiB
into a fixed temporary upload file using LÖVE's
[FileDropped callback](https://love2d.org/wiki/love.filedropped). It never sends
the dropped file's path to the manager service. The service validates the
archive, manifest and version, then publishes a review with package identity,
current/new version and SHA-256 token. Click Install package or Update package
to confirm, or Cancel/Escape to discard. Updates retain the previous version;
the same transactional dependency and package checks as the desktop manager
apply. Invalid ZIPs, downgrades, changed bytes and stale reviews are refused.
A rejected action displays its reason in the status line (cancel the review if
necessary). Use only trusted packages; ZIP validation is not a code-security
audit. Package Lua remains inert.

Select an installed package with declared settings and click **Configure**.
Toggle controls, click the stepped integer slider or its minus/plus buttons,
and open the choice dropdown. Each edit is validated by the service and saved
to the active profile only. Individual Reset and confirmed Reset all declared
settings remove overrides without erasing unrelated legacy keys. The list
paginates four settings at a time. Change active profile to see isolated
values. Invalid saved overrides are explicitly marked and must be corrected
or reset before the selected package can appear in a valid runtime plan.
See [manifest settings](mod-manifest.md#declarative-configuration-preview-13).
Native configuration controls are available in persistent standalone mode;
the embedded cooperative demo retains its original sample-only controls.

### Profiles, backups and diagnostics (preview.14)

The Profiles tab lists active and inactive profiles. New empty profile and Copy
active create a unique generated name (`profile-N`) and select it. Activate
selected switches the active profile; Delete selected requires explicit
confirmation and refuses the active profile. Custom profile names remain
available in the desktop manager.

The Diagnostics tab displays the observed Steam build ID, compatibility reason
and SHA-256 fingerprints of the five catalogued files after a read-only scan.
A matching build does not authorize runtime.

To enable the Create backup action, start the local manager with an explicitly
selected, existing save source that is separate from SBSE state, outside the
game installation and not a linked path. The exact path is printed at startup.
The UI requires confirmation, checks the Windows process inventory for absence
of Slotbound, and refuses the action if the check is uncertain. Keep the game
closed throughout the operation and wait for Steam Cloud to finish syncing.
This check is observational, not a process lock. The backup service copies only
the recognized save_fallback.dat and save_fallback.bak files and verifies
their checksums. These are candidate save files, not verified complete coverage
of game progression.

For a safe first test using only synthetic data, close all SBSE windows and
Slotbound, then run from the repository root with your independent LÖVE executable
in `$love`:

```powershell
$paths = @(py -3.13 -c "from src.manager.controller import create_demo; m,w=create_demo(); print(m.root); print(w / 'synthetic-saves')")
if ($LASTEXITCODE -ne 0 -or $paths.Count -ne 2) { throw "Fixture creation failed." }
$state = $paths[0]
$saveDir = $paths[1]
py -3.13 -m src.manager.native_preview --love-exe "$love" --state-dir "$state" --save-dir "$saveDir"
```

Select Save backups, Create backup, and Continue, then select a snapshot and
Verify selected. Export verified copy requires confirmation and writes a new
directory under `$state/save-exports`; exports can also be made without a
source. No action overwrites a live save. Never use a real source until its
location and contents have been verified. This synthetic test creates a fresh
library, not the user's normal SBSE library.

The embedded independent host remains demo-only. The native menu never accepts
arbitrary filesystem paths from action messages.

The native bridge allocates a fresh temporary mailbox outside the persistent
store, labels the data protocol with MODE=persistent, rejects a mismatched
client, denies all demo-only commands, refuses stale observed library/profile
state before mutations, and removes the transient workspace on normal exit.
This is a cooperative local transport, not an authenticated security boundary
against hostile local programs or races. Only use explicit trusted local
packages and state paths. A changed Steam build cannot enable gameplay.

## Windows verification

First download independent **LÖVE 11.5 Windows 64-bit zipped** from the official
site: https://love2d.org/. Extract it to a new tools directory outside the
Slotbound Steam installation. Do not copy anything into the game's directory.
The preview checks the running standalone engine version and refuses another
version. Nothing about this test verifies the actual Slotbound scripting backend.

From the existing SBSE repository, run:

```powershell
git pull --ff-only
py -3.13 -m unittest discover -s tests -v
& .\.venv\Scripts\python.exe tools/run_lua_tests.py --engine lua51
& .\.venv\Scripts\python.exe tools/run_lua_tests.py --engine luajit21
$love = (Read-Host "Enter the full path to the independently extracted love.exe").Trim('"')
py -3.13 -m src.manager.native_preview --love-exe $love
```

The launcher requires a file explicitly selected by the user and refuses an
executable located in a Slotbound installation. Only use the official
independent runtime. It will print the fresh demo directory path. The window
is resizable; F1–F4 select the tabs and Escape closes it (or cancels a
confirmation). In persistent mode F5 and F6 select Profiles and Diagnostics. The launcher exits when its child closes.

### Suggested verification

- Mods: Example Core is automatically included at order 1 and Example Hello
  is requested at order 2. Click Hello and unrequest/request it. Toggle Greeting
  changes its sample configuration in the real profile store. Copy Profile creates
  and selects a new named sample profile; Next Profile cycles existing profiles.
- Load order: observe the plan update as requests change. Steam remains
  not_checked; the desktop manager is the explicit read-only compatibility
  scanner. Game runtime is always disabled.
- Update Example Hello to 1.1.0; choose Recovery and restore retained 1.0.0.
  Try removing Example Core while Hello depends on it: the existing package
  validation should refuse it. Package scripts remain inert.
- Backups: create, verify, and export synthetic save copies. Exports get new
  directory names inside this demo workspace. No actual game source or path can
  be provided through the native menu.

The demo directory is retained for inspection. It is safe to remove only that
identified demo directory after the preview closes.

## View/action protocol v1

The Python service publishes a bounded ASCII tab-delimited snapshot, with
percent-encoded UTF-8 fields, a schema header, monotonically increasing
acknowledgment, denied runtime flag, typed records and a terminal record. The
Lua consumer accepts data only; it never evaluates a snapshot as Lua.
A request contains a sequence, command, and bounded fields. Exactly the next
sequence is accepted. Unknown actions, malformed messages, path parameters,
unrecognized samples, and snapshots outside the demo are refused. The service
never accepts executable paths or arbitrary file destinations from menu actions.

The preview uses atomic replacement for the snapshot and atomic publication
of one outstanding request. The native menu waits for acknowledgment and denies
actions on invalid snapshots, outstanding actions, or timeout. This is a
cooperating local developer protocol, **not an authentication or security
sandbox for potentially malicious local processes**. Keep its unique temporary
workspace private. Demo mode accepts only fixed original samples and synthetic saves;
persistent mode also accepts reviewed local package ZIP bytes. No live launch or adapter.

The demo UI has four tabs (persistent mode adds Profiles and Diagnostics), selectable rows, responsive virtual-coordinate hit testing,
confirmation for retained removal/restore, profile switches, and status feedback
from the real manager. The demo limits configuration and installation to bundled examples. Persistent
mode supports reviewed local ZIP installation/update, declared settings, profiles,
checksummed recovery copies and read-only diagnostics. Arbitrary legacy JSON
configuration remains in the desktop manager; save source selection is an explicit
launch argument in native mode. Neither interface authorizes runtime.

## Verified and outstanding

The desktop manager opened on native Windows and the 154-test suite passed.
The expanded 167-test Python suite, 17 earlier runtime tests, eight native menu
tests, renderer contract stubs, and a file-based Lua/Python action round trip
passed in independent development testing. The actual graphical LÖVE engine,
native Windows Lua 5.1/LuaJIT checks for the new menu, and any real in-game
integration are not yet verified. Future integration requires a documented or
otherwise appropriately permitted game-side entry point, game-version-specific
compatibility checks, and a strictly offline permitted runtime adapter.

The Windows standalone LÖVE window and both Lua interpreters have since been verified.
For the cooperative host mode, see [host overlay](host-overlay.md).
