# Build a Slotbound companion mod

Copy the folder under examples/companion/sbse.waves and change its ID and
name. Keep the folder name equal to the ID. Zip the folder, including
mod.json and main.lua. Install that ZIP in Mods. Request it and return to
Live panels to run the selected packages. The player ZIP includes ready-made
archives as well as the editable examples.

A minimal mod.json follows.

```json
{"schema_version":1,"id":"local.tally","name":"My tally","version":"1.0.0",
 "entrypoint":"main.lua","requires_sbse":">=0.1.0 <1.0.0"}
```

Put this in main.lua.

```lua
return { on_load = function(api)
    local count = 0
    local function draw()
        api.panel("My tally", tostring(count), {"Add", "Clear"})
    end
    api.subscribe("panel.action", function(event)
        count = event.index == 1 and count + 1 or 0
        draw()
    end)
    draw()
end }
```

## Host contract

- The companion runs trusted Lua 5.1 text in a worker. The API version is
  0.1.0. Each module returns on_load(api) and an optional on_unload(api).
- api.panel(title, value, buttons) replaces the mod's own panel. The limits
  are 48 bytes for the title, 120 for the value and three buttons with
  labels up to 24 bytes. Short strings fit best. HUD shows the selected pair.
- Subscribe during on_load. panel.action delivers a one-based index only to
  the mod whose button was clicked. host.frame delivers dt in seconds,
  connected, menu and playing at about four ticks a second. dt caps at one
  second. playing means the verified game is foreground with the manager
  closed. It is also true at the title screen. host.menu_changed carries
  open. session.started and session.stopping bracket normal operation.
- api.get_state() returns the current flags. api.get_config() returns merged
  profile settings. api.log accepts info, warning or error and a message.
- The manager reviews up to 12 selected packages including dependencies and
  runs the approved snapshot. Package changes within this UI stop it. Code
  edited elsewhere requires a fresh review and restart to take effect.
- No game memory, save contents, inventory events, actual waves or gameplay
  actions are available. The standalone test runner uses simulated events.
  The player uses the external window and real manager actions instead.
- Treat mods as executable software. A failed callback disables its mod
  and dependents. Startup or a callback taking over three seconds ends the
  worker. A forced worker stop cannot guarantee unload handlers will run.
