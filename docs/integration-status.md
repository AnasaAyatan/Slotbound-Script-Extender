# Slotbound integration status

## Windows loader check on 2026-12-30

The installed LuaJIT library passed the independent loader test for build
27477013. The next step requires a game-owned startup call. See the
[Windows verification record](https://github.com/AnasaAyatan/Slotbound-Script-Extender/blob/main/docs/verification/preview-0.3.0-preview.2.md)
and the [host integration guide](game-loader.md#for-the-game-developer).

## Historical assessment from 2026-12-21

SBSE currently has original, isolated desktop and native LÖVE manager previews,
compatible with the tested development environment. The user's native Windows
screenshot confirms the LÖVE preview opened and showed Example Core as a dependency
at order 1 and Example Hello as requested at order 2. The 167-test Python suite,
Lua 5.1 and LuaJIT suites, menu tests and action round trips passed on Windows.

Actual Slotbound entrypoint, exact game-side interpreter capabilities and
a safe supported event/API surface are not confirmed. The audited Steam build
fingerprints recognize the baseline, but recognition is separate from runtime
authorization. A new or altered game build remains denied. Neither LÖVE version
matching nor successful independent Lua tests proves that a game-side adapter
is supported.

## Public source review

* Official [Steam listing](https://store.steampowered.com/app/4459590/) identifies
  Optima Arch as developer/publisher and lists single-player, achievements and
  Steam Cloud. Workshop support is not listed.
* The [official EULA](https://store.steampowered.com/eula/4459590_eula_0), dated
  2026-10-17, restricts reverse engineering and unauthorized reuse/distribution
  of protected content while acknowledging applicable-law and other exceptions.
* A player requested Workshop or mod support in the
  [official community announcement comments](https://steamcommunity.com/app/4459590/eventcomments/564799430246784671).
  This is not developer approval or an official mod API.

No documented, developer-authorized mod-loading route was located in that review.
This does not establish that one cannot exist. Avoid inferring legal permission
from single-player mode or using community repack tools as authority. Until a
supported or otherwise appropriately authorized route is established,
the integration flag remains false and no game packaging, protected-source
inspection, injection, API interception, file patching, or real save alteration
will be undertaken as part of this project. Continue independent tooling.

## Developer inquiry

Use the official community/support channels linked from the Steam store.
Suggested message (send only if the project owner chooses):

> Hello Optima Arch,
>
> I am developing SBSE, an original community mod framework and mod manager for
> Slotbound. It currently runs only in an independent sandbox with synthetic
> sample packages. I want to ensure any future integration complies with your
> policies and avoids interference with achievements, online leaderboards,
> Steam Cloud and other online services.
>
> Do you permit an offline single-player mod loader and in-game Mods menu?
> If so, is there a supported Lua entry point, an extension directory or API,
> or a way to launch an isolated modded session? Are there specific restrictions
> on runtime integration, the API surface, redistribution of original mod
> code, or publication on GitHub/Nexus Mods? I will not distribute game assets,
> packaged game files or proprietary code.
>
> I would appreciate written clarification and any technical documentation
> you can share. Thank you.

## Adapter acceptance gates

1. Document the supported integration method and permitted scope.
2. Verify actual game/backend/version and documented loading mechanism.
3. Confirm clean launch and removal with test-only offline state, and preserve
   user saves. Do not access competitive or leaderboard services.
4. Implement the narrow adapter over the existing original API, verify capability
   availability before enabling features, and test unknown game builds fail closed.
5. Verify game-specific compatibility for each reviewed build, then consider
   reviewed public packaging and versioned SDK releases. A preview version or
   successful CI result alone cannot enable the runtime.

## Read-only Windows probe results

Build 27477013 matched all five recorded fingerprints. The executable and
public runtime libraries are PE32+ x64. love.dll imports lua51.dll and exports
luaopen_love; lua51.dll exports luaJIT_setmode, luaopen_jit and standard Lua API
symbols. These confirm the LuaJIT family but do not identify the exact runtime
version or an extension entrypoint. No visible extension candidate was found.
The probe did not interpret package contents, launch the game or authorize
runtime. The 196-test Windows run had 195 passes and one skipped symlink test.

The next independent milestone is a [cooperative host overlay](host-overlay.md).
It does not locate or modify any game callback and cannot satisfy the game-side
entrypoint requirement by itself.
