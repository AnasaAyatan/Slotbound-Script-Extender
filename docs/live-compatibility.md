# Read-only live compatibility check

The Phase 12 Windows manual test confirmed a process launched from the audited
Steam installation, with its own love.dll, lua51.dll, SDL2.dll and
steam_api64.dll loaded. The LÖVE file version was 11.5 r2, SDL 2.28.5.0, and
Steam API 08.02.21.95. The Lua library had no file version resource; LuaJIT
family remains confirmed by the prior public PE export probe, not exact revision.
Steam API presence is not evidence of a connected or disconnected session.

## Run

Close any independent previews. Launch Slotbound normally via Steam, leave it
at the main menu, and run from this repository in 64-bit Windows PowerShell
with 64-bit Python 3.13:

```powershell
py -3.13 -m unittest discover -s tests -v
py -3.13 -m src.compatibility.live
```

A unique installed Steam manifest is discovered with the existing compatibility
checker. If required, provide its exact path using --manifest. The observation
uses the Windows PowerShell Get-Process module inventory, with a fixed script
and no user-controlled script arguments. Neither tool launches the game or
loads any of its libraries itself. No administrator elevation is requested.

The report checks the on-disk catalog before and after the observation,
requires a unique running process belonging to the same installation, and
validates the four expected local module paths. Only LÖVE, Lua and Steam API
are included among the existing five baseline fingerprints; SDL2 path and
file version are observations, not an SDL2 hash authorization.

A live_baseline_match means the expected process and module paths were
observed and the on-disk baseline checks agreed. It is a point-in-time
diagnostic, not a verification of the bytes mapped into memory, a loader,
a protected-process or anti-cheat detector, or evidence that online features
are inactive. All outputs keep runtime_allowed false. No code is injected,
no process memory is scanned or modified, no game or save path is written,
and no Steam or network state is changed. Unknown builds, missing paths,
ambiguous processes, and inventory errors are denied; no auto-enrollment.

The first implementation is tested against synthetic fixtures; native CLI
execution requires the user's Windows machine. Do not publish an actual
game mod or enable gameplay until a viable loading route and session
isolation are established.
