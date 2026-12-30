# Preview 0.1.0-preview.15: Windows verification

Source commit: 2fe1194830623c2ff417997c90950d026a6a4b2c (PR #7).

The project owner reported a successful fast-forward pull and Windows Python
suite: 332 tests, 329 passed, three skipped. Screenshots confirmed the original
independent LÖVE host started, the built-in diagnostic plugin was active,
frames were advancing, and F10 opened the native Mods menu.

The operator closed the preview normally and supplied this receipt:

```json
{
  "status": "adapter_preview_passed",
  "contract_version": 1,
  "mode": "independent_test",
  "phase": "stopped",
  "plugin_status": "stopped",
  "started": 1,
  "stopped": 1,
  "frames": 2342,
  "opens": 2,
  "closes": 2,
  "draws": 409,
  "game_loaded": false,
  "runtime_allowed": false
}
```

This is observational evidence of the independent adapter test, not a
game-side compatibility result. The diagnostic plugin started and stopped once;
the menu opened and closed twice; the draw and frame counters were positive.
The installed package Lua scripts remained inert. Hosted Windows/Linux CI,
Lua 5.1 and LuaJIT tests, and cross-platform reproducibility passed separately.
No code, game install, actual save data, or runtime authorization is changed by
this verification record.

## Next integration gate

The [integration checklist](../integration-status.md#adapter-acceptance-gates) covers startup and session isolation. The project owner reports permission to develop with
documentation, but a supported loading contract remains unknown. Current
public community examples describe direct package modification or external
process modification; neither establishes a supported entry point or safe
offline session isolation. The original adapter contract is documented in
[cooperative-adapter.md](../cooperative-adapter.md).

The next actual game-side milestone must use a confirmed loading route or an
opt-in developer test bootstrap, forwarding explicit host callbacks,
initially confined to a UI-only diagnostic. Gameplay changes remain disabled
until separate saves and prevention of achievement/leaderboard/cloud submission
including after reconnect are established. No additional synthetic UI milestone
is required as a prerequisite.
