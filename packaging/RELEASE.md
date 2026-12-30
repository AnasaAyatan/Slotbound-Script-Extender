## Lua startup module and Windows test

**The regular Steam game still has no verified call to SBSE.** This preview
does not enable gameplay mods on a stock installation.

- The Windows ZIP includes the manager, export tool and PowerShell 5.1
  test for the installed Lua library on Steam build 27477013.
- Run `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\tools\Test-SBSEGameLoader.ps1`
  from the extracted folder. It needs 64-bit Python 3.13 and the py launcher.
  It uses simulated gameplay in a separate process and leaves Steam files
  and saves alone. See [test results and host setup](https://github.com/AnasaAyatan/Slotbound-Script-Extender/blob/v0.3.0-preview.2/docs/game-loader.md).
- `sbse_loader.lua` is the startup module for a cooperating developer build.
  `sbse.lua` is the optional Field provisions profile. These files require
  a Lua entry point. Do not place either file in the retail game folder.
- For the existing API v1 host or the developer F10 menu, see
  [the add-on guide](https://github.com/AnasaAyatan/Slotbound-Script-Extender/blob/v0.3.0-preview.2/docs/game-addon.md).
  Only run trusted Lua in a separate offline test profile.
