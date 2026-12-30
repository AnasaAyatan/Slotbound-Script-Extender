# Public runtime and gameplay integration research

Research date: 2026-12-21. This document records public references and observations, not an adapter implementation or a runtime authorization.

## Evidence levels

- Local audit: Steam build 27477013, LÖVE 11.5 r2, Windows x64, LuaJIT public exports. The exact LuaJIT revision and game entrypoint were not determined by the probe.
- Community report: [GGGLHHH/slotbound-trainer findings](https://github.com/GGGLHHH/slotbound-trainer/blob/main/docs/findings.md) identifies LuaJIT 2.1 GC64 and a custom encrypted game container. Not independently checked on the audited build.
- Engine documentation: [LÖVE callbacks](https://love2d.org/wiki/love), [load](https://love2d.org/wiki/love.load) and [run](https://love2d.org/wiki/love.run) describe initialization, frame updates, rendering and input. The independent SBSE host has verified menu rendering. Whether Slotbound provides a supported extension entrypoint into these callbacks is unresolved.

## Gameplay candidates (community observations, not stable API)

| Area | Reported identifier | Proposed SBSE capability |
|---|---|---|
| Currency | coins | economy.read |
| Essence | jungsu | economy.read |
| Spins | spinsLeft | spin.read |
| Slots | src.game.slot | spin.observe |
| Items | src.game.item | items.catalog |
| Unit modifier definitions | src.data.randomoption | modifiers.catalog |
| Awakening | src.game.awakening | progression.read |
| Battlefield | battlefield | battlefield.read |

The capability names above are original proposed SBSE names, not functions provided by Slotbound. Treat identifiers as version-specific leads; no code is imported and no protected game assets are included. Source: the public trainer findings linked above. Other event surfaces, exact function signatures, custom content registration and save serialization remain unverified.

## Loading options and restrictions

- [Slotbound Odds Mod](https://github.com/TokioKaze/-Slotbound-OddsMod-) advertises an in-game settings panel and gameplay changes and lists game version 1.0.0(9). It patches the game package and is unsuitable for SBSE's no-game-file-modification design.
- [Slotbound Trainer](https://github.com/GGGLHHH/slotbound-trainer) reports a runtime-only external tool with in-process Lua access for several features. That is a third-party proof of concept, not a supported API, verified current-build compatibility, or evidence that runtime changes are permitted. Do not integrate its injection or memory editing implementation, or assume the absence of protection.
- The [Steam store](https://store.steampowered.com/app/4459590/) lists single-player, achievements and Steam Cloud, but not Workshop support. [A community request for mod support](https://steamcommunity.com/app/4459590/eventcomments/564799430246784671?snr=1_2108_9__2107) does not establish developer approval. Public searches of Nexus Mods, Thunderstore and ModDB yielded no substantiated comprehensive framework; [ModDB lists the game](https://www.moddb.com/games/slotbound). Search coverage is not proof no such framework exists.
- The [Steam news](https://steamcommunity.com/app/4459590/allnews/) documents 1.0.5 on December 17 and online ranking behavior. The store notes internet connectivity for leaderboards. The trainer README's assertion that there are no leaderboards contradicts official information. Offline play alone does not demonstrate that scores or cloud changes cannot later synchronize. An isolated modded-session mechanism must be verified before enabling gameplay changes.

## Update-resilient binding strategy

Keep the mod-facing SBSE API independent of raw game identifiers. Validate build fingerprints, backend and supported capability contracts at startup. A future permitted adapter can report individual capabilities; unavailable features remain disabled rather than guessing implementation details. Test both known and unknown builds; require revalidation when game files change. Never treat matching a symbol name or an engine as sufficient proof of compatibility. Keep runtime authorization false until a game-side entry point, session separation and safe rollback are established. Do not promise automatic compatibility with arbitrary future game updates.

The next real integration acceptance milestone is a non-destructive, permitted loading path plus a verified read-only capability on the actual build. No game's process, package, save or online service was accessed for this public-source research.
