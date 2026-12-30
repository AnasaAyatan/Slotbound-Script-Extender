## Lua host integration preview

**Requires a compatible Lua host for in-game features.** The ordinary Steam
build 27477013 still supports the external manager only. No game-side launch
has been verified on that build. The published v1 host targets 27012123.

- The Windows manager adds **In-game Lua** and exports selected packages,
  dependencies and settings into one file.
- The separate **sbse.lua** asset is an example profile with Field provisions.
  Earn kits from waves and vouchers from spins. Open the host's F7 menu to
  spend them. A cooperating LÖVE developer build can use the F10 interface.
- The add-on includes no launcher, DLLs or game files. Use a separate offline
  test profile. Effects are opt-in and can autosave.

Extract the Windows ZIP outside Steam and run **Start-SBSE.cmd** with standard
64-bit Python 3.13, Tk and the py launcher installed. Read **docs/game-addon.md**
for prerequisites, tests and removal. Exported Lua runs inside the host with
no process timeout. Install trusted packages only.
