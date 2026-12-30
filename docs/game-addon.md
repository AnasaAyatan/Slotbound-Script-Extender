# SBSE in-game Lua preview

The manager exports one file, `sbse.lua`. It contains the SBSE runtime,
the resolved package entrypoints and the active profile settings. Review it
like any executable. It runs inside the host and has no process timeout.
Keep personal profiles private. Remove older exports from the host before
replacing them. The desktop worker remains available independently.

## Check the host first

| Environment | What runs |
| --- | --- |
| Ordinary Steam build 27477013 | External Companion only. There is no verified game startup path for this build. Keep game and save folders untouched. |
| Existing Slotbound Mod API v1 host with a separate modded profile | The add-on appears as SBSE in the host's F7 menu. The upstream release documents build 27012123. |
| Cooperating LÖVE source build | Load the same module from the application entry point and use the F10 menu below. |

This preview ships no game files or launcher. No game version is inferred
from an add-on API version. The [v1 Lua contract](https://github.com/arcanite24/Slotbound-Mod-API/blob/d980eb8f550e37da84e96d6d90fbb202fe2aca50/API.md)
describes the event and action interface. Its host is a separate community
project. SBSE uses its Lua interface only. No third-party launcher or
runtime source is included. Check the host's supported build before use.
Use a disposable offline profile with achievements, cloud writes and
leaderboards disabled by the host. A separate save name alone cannot
verify those conditions. Effects can autosave. Back up saves before testing.

## Player instructions

1. With a compatible host already working, use the release's starter
   `sbse.lua`, or create a new profile in the Windows manager. Select
   **In-game Lua → Add Field provisions**. Install other trusted SBSE ZIPs
   in **Mods** and request those you want. Check the resolved order.
2. Choose **Export sbse.lua**, review the list and choose an empty folder.
   Exporting never launches the game. Rerun export after changing packages
   or profile settings. Existing output files are preserved.
3. For a configured v1 host, close the game and place only that file in
   the host's existing modded profile under `slotbound_mods/mods`.
   On Windows the parent is normally `%APPDATA%`. Never put it into
   `Slotbound_full` or Steam's game folder. Do not create a host directory
   if none exists. The ordinary Steam executable will ignore the add-on.
4. Start the compatible host. Open **F7 → SBSE** and choose **Show profile
   and mod status**. Turn on **Show SBSE inventory**. Mod switches apply
   next launch. Disabling a dependency also omits its dependents.
5. In a test run, start a battle and check that one kit appears. Complete
   three spins to earn a voucher. Enable **Allow item effects** only when
   ready, then choose the item in the menu. Effects start disabled on a
   fresh profile. The v1 host saves switches for later sessions.
6. Check **Show profile and mod status** in F7 or reopen F10. After one
   wave start, three completed spins and both successful effects, the
   session totals should show **Waves 1   Spins 3   Items used 2**.
   These counts span runs until the host exits. Rejected effects do not
   count. The session also logs the totals on shutdown.
7. To remove it, close the host and move `sbse.lua` outside its mods folder.
   Modded saves remain separate and may already contain the effects.
   Reverting the add-on does not roll back existing saves.

A field kit heals living, wounded allies. A reel voucher adds five spin
credits. The maximums are two kits and one voucher. The items live in
SBSE's run inventory, outside the game's shop and save schema. Unspent
items expire on return to the menu or session shutdown. A refused action
does not spend a charge. The host reports interrupted waves as ended too.
The example awards on wave start and never treats an exit as a win.

## Export from source

Run these commands in the new checkout. Only the Python standard library
is needed for export. The starter creates an isolated temporary manager
profile and leaves the user's selection alone.

```powershell
$folder = Join-Path $HOME ("Downloads\SBSE-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $folder | Out-Null
py -3.13 -m src.runtime.game_export --starter --output (Join-Path $folder "sbse.lua")
if ($LASTEXITCODE -ne 0) { throw "Starter export failed" }
```

For the active manager selection use `py -3.13 -m src.runtime.game_export --profile`.
Review the packages. Repeat with `--expect` followed by the displayed SHA-256
and `--output` followed by a new path ending in `sbse.lua`. The digest binds
the full export, including runtime code, settings and entrypoints.
The target must support hard links for exclusive file creation. Up to
32 resolved packages and 8 MiB of exported text are supported. Packages
with Steam build constraints remain blocked without matching build evidence.

## Integrate with a developer build

For the startup loader, read [the host integration steps](game-loader.md).
For someone with the game's editable Lua entry point, use a dedicated
test build. Set the LÖVE identity to `sbse_dev` before any save access.
Provide a real session isolation check owned by that build. Put the exported
module on the build's normal Lua module path and opt in once after defining
the game callbacks. The function below receives the game's state table and
its isolation check as arguments.

```lua
local function startMods(gameState, isIsolatedSession)
    return require("sbse").install({
        world = gameState,
        isolated = isIsolatedSession
    })
end
```

The default binding reads `phase`, `battlefield.wave.id`, `battlefield.wave.active`,
`battlefield.allies`, `slot.spin.active` and `freeSpinCredits` from that table.
It treats a new battlefield table as a run change. For other layouts, omit
`world` and supply three functions. `state()` returns a fresh plain table
with phase, active, ended, wave, stage, battling and spinning. `run_id()`
returns a stable run identifier. `apply(effect)` performs one supported
effect and returns true on success or false plus an explanation. The host
must keep simulation, input polling and any custom render passes coordinated.

F10 opens the in-frame menu and pauses the normal update callback. Use
Up, Down and Enter, or click a row. Esc returns to play. Toggle packages at
the main menu only. Toggles last for this session. The permanent selection
comes from the exported profile. Closing the game unloads plugins unless
the game vetoes quit. `ui.uninstall()` restores callbacks still owned by SBSE.
For a custom loop, `require("sbse").attach(options)` instead returns the
same UI without installing callbacks. Call update after simulation, draw
after presenting your canvas, and route input through the corresponding
UI functions first. Call shutdown on exit. Avoid running the external F10
companion at the same time.

## Write a gameplay mod

Start from `examples/game/sbse.provisions`. Each approved module returns
`on_load(api)` and optionally `on_unload(api)`. No game globals are exposed
through the package environment. The host supplies a copied state through
`api.get_state()` and resolved settings through `api.get_config()`.

| During on_load | Purpose |
| --- | --- |
| `api.register_item(key, label, limit, effect)` | Define a package-local item with a limit of 1–99 and either `heal_allies` or `free_spins`. |
| `api.subscribe(event, fn)` | Receive a private copy of each event payload. |
| `api.panel(title, value, buttons)` | Publish a HUD line and optional actions. Define initial button labels before the v1 menu is built. |

Call `api.give_item(key)` during a live run to award one charge. It returns
false when full or during inventory notification. `api.item_count(key)`
returns the remaining count. No action can spend another mod's inventory
from package Lua. The user spends charges from the native menu.

| Event | Payload fields |
| --- | --- |
| run.started, run.ended | stage when available on start |
| phase.changed | phase, previous |
| wave.started, wave.finished | number, stage on start, seconds on finish |
| spin.started, spin.finished | number |
| inventory.changed | owner, item, quantity, delta |
| host.frame | dt, playing, connected, menu |
| panel.action | one-based index, delivered to the owning package |

The v1 menu owns input and can pause updates. It supplies no open-state event,
so menu visibility callbacks apply only to the direct LÖVE integration.
Phase changes and wave IDs describe observed state. A transition entirely
within one update can be missed. Unspent charges are session data and may
reset on reload. Profile export is a snapshot. Re-export to propagate edits.

## Verification

The Python suite executes the actual exported file with Lua 5.1 and LuaJIT.
The LÖVE smoke test uses an original fixture, draws the native menu, dispatches
input, checks a heal, resumes and removes the callbacks. Run it in a disposable
checkout by copying `sdk/slotbound/sbse_loader.lua` into
`tests/love_game`, exporting the starter to `tests/love_game/sbse.lua` and starting
`love tests/love_game`. A live Slotbound test still requires the exact game
build and a compatible host. Record the build, host version, profile, menu
result, wave and spin counters, items consumed and normal shutdown. Verify
the original saves separately before publishing a build compatibility claim.
