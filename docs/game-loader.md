# SBSE startup loader and Windows test

**Standard Steam installs cannot start this module on their own.** Build
27477013 passed the [independent loader check on Windows](https://github.com/AnasaAyatan/Slotbound-Script-Extender/blob/main/docs/verification/preview-0.3.0-preview.2.md). The game has no verified call to this loader. A successful interpreter
test does not make F10 available inside a normal Steam session.

An experimental alternative is the [Lovely retail startup trial](retail-lovely-trial.md).
It is independent of this cooperative loader and awaits live Windows verification.

## On a Windows PC with the regular Steam game

Extract the entire Windows ZIP outside Steam. Use 64-bit Python 3.13 and the
Windows py launcher. Open PowerShell in the extracted folder and run

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\tools\Test-SBSEGameLoader.ps1
```

The default check discovers the Steam manifest, verifies the build and the
five reviewed file hashes, checks the Lua library's public interface and
loads that exact library into a separate Python child process. The test
constructs a temporary profile with Field provisions. The Lua state runs
the loader, selected example, simulated game events, input and shutdown.
The test checks the Lua stack and installation again. The native child
has a 90-second timeout. The procedure never starts or attaches to the
game, reads user mods, changes Steam files or accesses game saves. No
administrator rights or network are needed for the test.

| Result | Meaning |
| --- | --- |
| `independent_loader_passed` with `installed_lua_independent` | The installed interpreter ran the loader and example independently with a simulated world. |
| `independent_loader_passed` with `fixture_lua51` | The optional self-test used the bundled interpreter. It never checks a Steam installation. |
| `installation_needs_review` | The manifest, build or hashes did not match. No game library was loaded. |
| `test_failed` | Read the reason. If discovery is ambiguous, pass `-Manifest` with the path to `appmanifest_4459590.acf`. |

Exit 0 means the selected independent test passed. Exit 2 means the
test failed or could not run. Neither mode can return in-game success.
The JSON distinguishes simulated counts from observations inside a game.
For a machine without Slotbound, add `-SelfTest` to use the packaged Lua
5.1 module. From source, that optional mode needs the pinned Lupa wheel.

## For the game developer

The missing step is a Lua startup call in an opt-in mod build. This module
checks for build ID 27477013 and LÖVE 11.5. The actual state layout of
this build remains unverified. The host supplies its actual
application and build IDs. A new build requires review. The IDs are
compatibility inputs and cannot establish trust on their own.

1. Include `sdk/slotbound/sbse_loader.lua` in the trusted source tree.
   Load it from the game's own source before accepting user content.
2. Before opening saves, select the separate `sbse_dev` LÖVE identity
   for the modded session. Keep regular saves, Steam achievements, cloud
   synchronization and leaderboard writes isolated. The game owns these
   controls. The loader only checks identity and the host predicate.
3. Make the reviewed manager export available as `sbse.lua` at the root
   of the LÖVE filesystem for that session. Provide an approval callback
   comparing its SHA-256 against an independently approved export hash.
   A checksum only identifies bytes. Run trusted profiles only.
4. After game state, update and draw are initialized, call this function
   from the game's startup path. Pass the live state table, game metadata,
   isolation check and trusted digest. Keep the returned UI for diagnostics.

```lua
local loader = require("sbse_loader")
local function startMods(world, appId, buildId, isIsolated, approvedDigest)
    return loader.start({
        world = world,
        appid = tostring(appId),
        build_id = tostring(buildId),
        isolated = isIsolated,
        approve = function(digest) return digest == approvedDigest end
    })
end
```

The return values are the UI on success or `nil, reason` on failure.
If state is private, use `state`, `apply` and `run_id` callbacks in place
of `world` as described in [the Lua interface](game-addon.md). Missing
or rejected profiles, wrong identities, mismatched builds and duplicate
startup attempts are refused. An initialization failure in a package
unloads the profile and restores callbacks. In-process Lua cannot safely
stop arbitrary malicious code. Disabling the runtime cannot undo side
effects that have already occurred.

Call `loader.stop()` before changing sessions or replacing game callbacks.
On normal quit the installed integration restores its callbacks. A lost
isolation check stops dispatch. Use `ui.report().runtime.observed` to read
actual counts in that session. Test F10 pause and resume, new wave, three
completed spins, both items, a quit veto and a normal exit. Verify the
unmodded save files separately. Record the actual build and observed
results before advertising support. The LÖVE and Windows tests in this
repository use fixtures and cannot replace that final game test.

## First live check with item effects blocked

For this check the developer supplies two read-only callbacks. The
`readState` callback returns a fresh plain table with phase, stage, wave,
active, ended, battling and spinning. The `readRunId` callback returns a
stable identifier that changes when a new run begins. The example omits
the writable world table and rejects all item effects, even if someone
enables the item switch in the menu. It still runs the approved Lua
profile in the host process. Use the reviewed starter only.

```lua
local loader = require("sbse_loader")
local function startObserver(appId, buildId, isIsolated, readState, readRunId)
    local starter = "REPLACE_WITH_REVIEWED_STARTER_SHA256"
    return loader.start({
        appid = tostring(appId),
        build_id = tostring(buildId),
        isolated = isIsolated,
        approve = function(digest) return digest == starter end,
        state = readState,
        run_id = readRunId,
        apply = function() return false, "Observation only" end
    })
end
```

Replace the placeholder with the exact SHA-256 printed by the reviewed export. Use this function instead of `startMods` in the test build. Close the
external Companion first. Call `startObserver` once after the host has
initialized its callbacks and check the returned UI or failure reason.
Compare `ui.report().runtime.observed` before and after a real wave start
and three complete spins. The expected changes are one wave, three spins
and zero items used. Check that F10 pauses and resumes the host and that
an attempted use leaves the charge intact. Call `loader.stop()` on exit.
