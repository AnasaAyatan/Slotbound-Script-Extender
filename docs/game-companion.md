# Game-attached Windows Mods menu

Phase 13 is the first **external** UI attached to the actual Slotbound
window. It shares the existing manager's package, profile, dependency,
recovery and verified-export services; it is not a second product.
There is no game-side loader, injected code, memory editing, network
interaction, game-file changes, or package script execution.

## First Windows test

Launch Slotbound normally and stay at the main menu. Use the game's
windowed or borderless mode and a client area of at least 930 × 720
Windows coordinate units. Exclusive fullscreen is not supported. The panel is centered within the game client area and capped at 1440 × 920.
From 64-bit Windows PowerShell with 64-bit Python 3.13:

```powershell
git pull --ff-only
py -3.13 -m unittest discover -s tests -v
py -3.13 -m src.manager.companion --demo
```

The command verifies the running process using the existing live compatibility
checker, then opens a query/synchronize-only handle and revalidates the image
path and process creation timestamp. No game is started or stopped by SBSE.
The demo creates a temporary, isolated manager workspace, seeded with the
two inert example packages and synthetic save snapshot. It prints the path
and instructions; it starts hidden.

1. Return focus to the actual Slotbound window. Press F10 (hold briefly if
   a very quick tap is missed). SBSE should appear centered over the game.
2. Check the two sample packages and their load order; request/unrequest
   Example Hello. The plan only changes local demo state.
3. Press F10 again or click Return to Slotbound. SBSE should hide.
4. Reopen with F10, then Alt+Tab to another application. The companion should
   hide rather than remain topmost. Focus Slotbound, then press F10 again.
5. Resize/move the game window and reopen; check the panel stays within it.
6. Close Slotbound normally. The companion should exit. Exit SBSE or the
   companion window close button also terminates only SBSE.

Do not run a real gameplay-mod test. No runtime is authorized.

## Persistent packages

After the demo is verified, a dedicated local state directory can be used:

```powershell
$state = Join-Path $env:LOCALAPPDATA "SBSE"
py -3.13 -m src.manager.companion --state-dir $state
```

Use only an SBSE storage directory, not the game or live saves. ZIP packages
and requests remain inert. Creating a save backup is disabled in companion
mode because the game is running; use the existing standalone manager with
Slotbound closed for that operation.

## Implementation and limits

The Windows companion is a separate process and a separate window rendered
over Slotbound, using public Win32 process identity and window geometry
queries. The process handle requests only query-limited-information and
synchronization access. It never reads or writes game memory. A 40-ms UI timer
samples the high bit of GetAsyncKeyState for F10 only while the verified
game or SBSE's own main window is foreground: no system-wide registered
hotkey, input blocking, global hook, or input synthesis. The game may also
receive F10. A key held across focus transitions is not interpreted as a
repeat; switching to an unrelated application hides the menu. Tk and native
dialog focus are handled separately from the primary window. The only window
SBSE repositions is its own; returning focus is explicitly user-initiated.

If the game exits, its window is minimized or too small, focus is unrelated,
or the window becomes unavailable, the companion hides or exits. A game update
or fingerprint mismatch prevents a new attachment; this is point-in-time
verification, not a live gameplay authorization mechanism. The game may not
pause while a separate window is visible. Multi-monitor/DPI, native dialogs,
and exclusive/fullscreen behavior depend on Windows and need manual checks.
No runtime adapter or in-process graphical integration has been implemented.

The companion's policy, window ownership boundary and synthetic controller
are tested without accessing a real game. Actual graphical behavior on the
user's Windows machine remains a verification requirement.

## Compact layout revalidation

The first native Windows screenshot (preview.5) showed the companion window
over Slotbound, but the bottom configuration controls were clipped. Preview.6
reserves control/footer rows in the root and tab layout, makes the table and
details panels flexible, and adjusts label wrapping to actual window width.
No game-side integration changed. Confirm all four tabs and their lower
controls remain visible, including Set config value and Remove config value.

An optional real Tk geometry sanity test opens ordinary standalone SBSE
windows using synthetic data, without a game. Close the companion first:

```powershell
$env:SBSE_RUN_LAYOUT_GUI = "1"
py -3.13 -m unittest discover -s tests -p test_manager_layout.py -v
Remove-Item Env:SBSE_RUN_LAYOUT_GUI
```

Headless CI/core tests exercise the layout contract; the visible geometry
test needs a display and remains opt-in. Actual companion rendering,
DPI behavior, focus loss and game-exit behavior still need user verification.
