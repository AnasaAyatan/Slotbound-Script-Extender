# Live Lua callback verification (2026-12-22)

Source under test: preview.10, commit
366d1cb.
Evidence: project owner's Windows PowerShell transcript and WinDbg 1.2612.1001.0
trace. Build 27477013 matched the reviewed on-disk fingerprints immediately
before debugger attachment. The owner entered the offline/main-menu
confirmation; network/Steam session isolation was not independently verified.

## Result

- The expected local lua51.dll was observed and WinDbg resolved its public
  lua_resume export.
- The one-shot execution breakpoint produced SBSE_LUA_RESUME_HIT.
- The call stack showed lua51!lua_resume called by Slotbound executable
  frames, then Windows thread startup frames. The selected debugger thread
  index was 0. This is evidence of a live Lua resume call, not proof of a
  stable frame callback or safe reentrant API execution.
- The one-shot breakpoint was marked disabled/clear. Automatic qd was
  rejected by the debugger client/server session; use the explicit Detach
  command (.detach) after clearing breakpoints, not an automatic quit or a
  forced debugger termination. The subsequent log contains debugger visualizer
  unload events, but successful game resumption was not independently verified.
- WinDbg could not verify the executable and graphics library checksums.
  This is a limitation of the debugging evidence; it is neither proof of a
  changed file nor proof of in-memory code integrity.

No third-party Lua script was executed in the game, no loader was installed,
and the observed game-side Lua state was not manipulated. The diagnostic
did temporarily interrupt execution. Raw addresses, proprietary symbols,
full debug logs and game files are deliberately excluded.

## Next integration decision

The native ABI and in-process use of the public Lua API have both been
demonstrated. Do not repeat the breakpoint test or treat its hit as a loading
contract. A verified, authorized game-side loading mechanism, lifecycle
contract and isolated test-session behavior still need to be established.
A bounded read-only standard archive format check of the original package
may help distinguish ordinary LÖVE packaging from an unsupported container.
It must not extract, decrypt, rebuild or distribute game content. If no
supported route is available, request a cooperative opt-in Lua entrypoint
from the developer instead of guessing offsets or altering game files.

The compatibility gate remains runtime_allowed=false. Internet-connected
development and non-mutating compatibility/manager tests can proceed;
gameplay changes must remain isolated from online services.
