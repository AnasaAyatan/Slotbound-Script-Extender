# Windows verification of the installed Lua interpreter

Recorded on 2026-12-30 for [v0.3.0-preview.2](https://github.com/AnasaAyatan/Slotbound-Script-Extender/releases/tag/v0.3.0-preview.2)
at commit `a91ca2f4926f6cb0f3dded56e8ddb4ca93da8fe5`.

**The independent loader passed on a Windows installation of Steam build
27477013. Live Slotbound integration remains unverified.** The operator ran
`tools/Test-SBSEGameLoader.ps1` in its default mode from a fresh checkout
of the release tag. PowerShell returned exit code 0.

| Reported field | Observed value |
| --- | --- |
| Status | `independent_loader_passed` |
| Mode | `installed_lua_independent` |
| Build | `27477013` · `baseline_match` |
| Interpreter | Lua 5.1 · LuaJIT 2.1.1700008891 |
| Stack balanced | Yes |
| Simulated world | 1 wave, 3 spins, 2 items used |
| Simulated input and lifecycle | F10, clean unload |
| Game launched or attached | Neither |
| In-game execution verified | No |

The generated starter SHA-256 matched the published `sbse.lua` asset.

```text
88c383f3c1ef1e6045b424a26380841093a0b0a8c3b44971a93fadf73e3dd665
```

The [test scenario](../../tests/lua/test_game_loader.lua) used a separate
Lua state, simulated LÖVE services and a sample battle. It checked healing,
spin credits, refusal of duplicate use, loss of isolation and callback
restoration. The [release workflow](https://github.com/AnasaAyatan/Slotbound-Script-Extender/actions/runs/52812110628)
separately exercised the native LÖVE menu with fixture data.

## What the result can establish

The interpreter accepted the startup module and starter code. The test
never started Slotbound. The value `no_verified_startup_call` is a fixed
description in the [runner](../../src/runtime/game_loader_test.py).
It records a gap in current support. It does not establish whether the
game has an undocumented add-on interface. Repeating this check with the
game open would still use a separate process.

## First live check

The next input is a supported Lua startup callback or an opt-in build that
can call [the loader](../../sdk/slotbound/sbse_loader.lua). See the
[developer integration guide](../game-loader.md#for-the-game-developer).
Record the actual game build and confirm an isolated save and service
configuration. A build with a different ID needs a compatibility review.

Start with the read-only event check. Verify that F10 opens and closes
inside the game with the external Companion closed. Observe one real wave
and three real spins. Record the event totals from the host and confirm
normal shutdown before testing any item effects. No retail compatibility
claim follows from this interpreter report.
