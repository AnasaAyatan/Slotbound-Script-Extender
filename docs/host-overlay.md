# Cooperative host overlay

The unified SBSE menu can now be displayed over an original, cooperating LÖVE
11.5 test scene. This is an independent developer harness, not Slotbound, and
does not use game graphics, game files, proprietary scripts or live saves.

Run after pulling the repository, with independent official LÖVE 11.5 x64:

```powershell
$love = (Read-Host "Full path to independent love.exe").Trim('"')
py -3.13 -m src.manager.native_preview --love-exe $love --embedded
```

Press Space to increment the host input counter. F10 opens the menu; the
test scene's own timer pauses and Space no longer increments the counter.
Select and request/unrequest sample mods. Escape dismisses a confirmation or
closes the menu; F10 also closes it. Verify the host timer and input resume.
Escape again from the host closes the preview. Focus loss closes the overlay.

## Contract 0.1.0

A cooperating host explicitly constructs Overlay.new(client, graphics,
{mode="cooperative_preview"}) from src/ui/host_overlay.lua. The contract
requires a bounded, preview-only service which explicitly denies game runtime.
The host forwards update(dt), draw(), keypressed(key,isrepeat),
keyreleased(key), mousepressed(x,y,button), mousereleased(button), wheelmoved(),
mousemoved(), textinput() and focus_lost() as appropriate. Input methods return
true if consumed; only unconsumed events should reach host controls. The host
owns pause behavior and frame ordering.

Draw after presenting host canvases to the screen. The overlay refuses active
offscreen targets, uses the documented graphics-state stack, and draws an
opaque modal without clearing the host target. Render exceptions disable the
overlay for that session. The host must handle its own focus/input state, such
as releasing game controls when modal focus changes. This initial contract does
not route joystick, touch, or polled keyboard state. It does not install hooks,
replace callbacks, or evaluate third-party content.

The exact game integration contract is still unknown. No actual Slotbound
loader, tested gameplay event binding or in-game Mods menu is supplied.

Preview.15 now routes the original test host through the [cooperative adapter contract v1](cooperative-adapter.md). Follow its updated lifecycle test and inspect the JSON receipt on normal exit. The underlying rendering/input contract still applies.
