# Cooperative adapter contract v1 (preview.15)

This is a host-side integration candidate, not a Slotbound loader. It replaces
the direct calls to the existing overlay in the original independent LÖVE
test host with an explicit, versioned adapter lifecycle. The verified game ABI
and on-disk baseline do not establish a game-side loading route. The actual
game and arbitrary installed package execution remain disabled.

## Windows verification

Close any previous manager window. From the repository root, use the independent
official LÖVE 11.5 executable (not Slotbound.exe and not a DLL from the game):

```powershell
py -3.13 -m unittest discover -s tests -q
py -3.13 -m src.manager.native_preview --love-exe "$loveExe" --embedded
```

The launcher creates a fresh synthetic library and save fixture. No game,
Steam session, or real save is loaded. In the window:

1. Wait for the frame counter to increase and the diagnostic plugin to show active.
2. Press Space; the original host input counter increases.
3. Press F10; the Mods menu appears. Wait for it to render. Space should
   not change the host input counter while the menu is open.
4. Press Escape to close the menu; the host counter and input resume.
5. Press Escape again to exit normally, or use the window Close button.

The launcher reads the fixed data-only adapter-receipt.txt in its fresh demo
mailbox and prints JSON. A successful result has
`status: adapter_preview_passed`, `phase: stopped`, `plugin_status: stopped`,
one startup and one shutdown, positive frame/open/close/draw counters, and
`runtime_allowed: false`. Closing without opening and drawing the menu is
incomplete, not a pass. Missing, malformed, inconsistent or faulted receipts
fail the test. A forcibly terminated process is not a successful shutdown.
The receipt is observational, not a signature or proof of any game session.
The menu displays inert packages only; the built-in trusted diagnostic plugin
is original SBSE code, not the Lua from the installed example ZIPs.

## Host-side integration boundary

The following original Lua source modules can be colocated under a cooperating
host's permitted module search path: cooperative_adapter.lua, sbse_runtime.lua,
host_overlay.lua, love_menu.lua, menu_model.lua. The independent preview's
sdk/native_preview/main.lua is the complete reference integration with explicit
callback forwarding. It does not install hooks or replace callbacks in a
running game. The adapter itself never performs filesystem I/O or opens Lua
package entrypoints. The reference launcher provides a separate, demo-only
manager service and the reference host writes the fixed receipt after shutdown.

```lua
local Adapter = require("cooperative_adapter")
local instance = Adapter.new(preview_client, love.graphics, {
    contract_version = 1,
    host_kind = "independent_test",
    engine = "love-11.5",
    runtime_allowed = false,
})
assert(instance.start())
-- Host forwards its own update, draw and input callbacks.
-- Call instance.shutdown() before normal host exit.
local report = instance.report()
```

Only the independent_test host kind, LÖVE 11.5 contract and demo view with
runtime_allowed=false are accepted. These fields express a cooperative
contract, not independent proof of environment isolation. The reference
host verifies its engine through love.getVersion. Unsupported host types or
runtime-authorizing views are refused. The adapter owns the diagnostic plugin
lifecycle: session.started, synthetic host.frame and host.menu_changed events,
then session.stopping. It emits no actual game events and never provides a
gameplay API. The diagnostic plugin is a fixed checked-in trusted module
registered once with the existing mock SDK.

Forward update(dt) and draw() after the host's screen presentation, as well
as keypressed(key,isrepeat), keyreleased(key), mousepressed(x,y,button),
mousereleased(button), mousemoved(), wheelmoved(), textinput() and focus_lost().
Input callbacks return whether the UI consumed the event. The host retains
ownership of pause, focus, other input sources and native graphics state.
On a fault, the adapter hides the overlay, stops the diagnostic plugin and
refuses further operations. The host is responsible for clearing controls
latched before a fault or focus loss; it must not infer permission to route
competitive gameplay events. Follow the existing host-overlay contract for
canvas restrictions. New instances are required for another session.
Report returns a copy of counters and never authorizes game runtime.

## What is still needed for Slotbound

The next actual game integration test requires a supported game-side startup
entrypoint (or a developer-provided opt-in test bootstrap), plus documented
offline-session isolation. The developer can review the narrow interface above
without receiving any proprietary code or game assets. The reference adapter
deliberately refuses a Slotbound host kind until an actual loading route and
host-specific verification are established. Its tests cannot establish
game compatibility, callback thread affinity, or a genuine in-game plugin.
Do not rename DLLs, inject this module, replace game files, or modify online
services to force the test into the Steam game.

See [integration status](integration-status.md) and
[host overlay](host-overlay.md) for existing evidence and constraints.
