# Package format result and game-side integration decision

Date: 2026-12-22. Steam build 27477013. Source checkout e02006b.

## Verified local evidence

The project owner ran the bounded Python zipfile.is_zipfile check on the
two original files after a verified baseline check:

| File | Size (bytes) | Recognizable ZIP |
| --- | ---: | --- |
| Slotbound.dat | 135243144 | false |
| Slotbound.exe | 625152 | false |

This does not identify the underlying container or prove encryption.
It excludes the ordinary directly recognized ZIP/fused ZIP path for those
files. No package contents were extracted or modified.

The preceding [live Lua observation](live-lua-callback-2026-12-22.md) established
that the actual game calls the public Lua resume API. It did not establish a
script loader. The earlier installation probe found no checked loose
entrypoint or known mod-folder candidate.

## Public ecosystem review

The [Steam listing](https://store.steampowered.com/app/4459590/) lists
single-player, Steam achievements and Steam Cloud, but no Workshop feature.
A public [individual odds mod](https://github.com/TokioKaze/-Slotbound-OddsMod-)
describes rewriting the game's package. A public
[trainer project](https://github.com/GGGLHHH/slotbound-trainer) describes
a trainer-style external overlay and process modification. Neither is a
developer-supported, version-stable mod SDK or verified isolated gameplay
environment. No code, assets or techniques from those projects were
incorporated or executed. Neither replaces SBSE's stated no-direct-game-file
modification and offline gameplay constraints.

The [ModDB game listing](https://www.moddb.com/games/slotbound) exists.
The [SteamDB mod overview](https://steamdb.info/app/4459590/mods/)
currently reports no Nexus uploads; this is secondary evidence, not a
complete catalog. No dedicated comprehensive supported extender/manager
was established in this search. Results can change.

## Concrete integration handoff

The project owner previously reported broad permission from the developer,
with documentation required. Do not ask for that same permission again;
the remaining question is technical. Request the existing supported loading
route (if any), not protected source or package keys.

Suggested question to the developer:

> Slotbound's native LuaJIT ABI and lua_resume invocation are now verified.
> SBSE already has a Lua 5.1-compatible lifecycle API and a LÖVE 11.5 menu.
> Is there an external Lua startup entrypoint, extension directory, command
> line option or other supported plugin-loading mechanism in the current
> Steam build? If there isn't one, could we have a small opt-in modding
> bootstrap in a developer/test build which loads a separate user-owned
> Lua module and forwards update, screen draw, input and shutdown events?
> Please also let us know how we can identify a truly isolated modded
> session that cannot submit achievement or leaderboard progress or sync
> modded saves. We don't need access to proprietary source or package keys.

The existing original UI module is src/ui/host_overlay.lua with
src/ui/love_menu.lua and src/ui/menu_model.lua. The cooperating host calls
Overlay.new(client, graphics, {mode="cooperative_preview"}), forwards update
and input events, draws the overlay after its own screen presentation and
owns pause/focus behavior. See [the documented host contract](../host-overlay.md).
This interface currently accepts only the preview service and explicitly
denies game runtime activation. It is not an installed Slotbound mod;
the current game does not automatically load it.

The first real adapter milestone is a UI-only main-menu test through a
confirmed loading route; it must not load arbitrary mod scripts, touch saves,
or alter game logic. Then define a versioned capability handshake with
reviewed build detection, explicit session isolation and a stable API.
New game releases must remain fail-closed until compatible adapters are verified.
Use the existing [session handoff](../session-plan.md) to plan package loading
only after the adapter and session contract are established.

No new installation audit or debugger trace is required on build 27477013.
No runtime permission or distribution version was changed by this evidence.
