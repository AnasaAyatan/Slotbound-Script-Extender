# Combined host session contract (preview.20)

The script extender and mod manager now share a single explicit lifecycle
component, `src/runtime/host_session.lua`. This is original SBSE source for
integration into a cooperating host. It uses the real package loader, real
resolved profile and existing persistent native manager transport, not the
built-in diagnostic plugin. The game itself has not been loaded or modified.

## Required files

Use the original source modules under a host-controlled module search path:

- src/runtime/host_session.lua
- src/runtime/package_host.lua
- src/runtime/sbse_runtime.lua
- src/ui/host_overlay.lua
- src/ui/love_menu.lua
- src/ui/menu_model.lua

The unified source-only SBSE preview includes all these modules; do not
distribute game binaries, DLLs, assets, game package data or other proprietary
content. The module has no automatic game discovery, injection, package
patching, integrity-check bypass or online service access.

## Explicit integration interface

The host must create the persistent native manager client and refresh it,
review the exact active profile using the existing package runner, explicitly
approve the digest and provide the corresponding ordinary Lua source/config
tables. The host owns this review boundary; the Lua session does **not**
independently authenticate packages or compute their SHA-256.

```lua
local Session = require("host_session")
local session = Session.new(manager_client, graphics, {
    contract_version = 1,
    host_kind = "independent",
    runtime_allowed = false,
    profile = approved_profile,
    approval_sha256 = approved_digest,
    packages = approved_source_snapshot,
    current_approval = function()
        -- Return the CURRENT independently verified approval digest, not
        -- a constant or the old approved digest. Return nil on uncertainty.
        return host_current_approval()
    end,
    state = {}
})
assert(session.start())
```

This contract runs only trusted code in an independent cooperative host.
The `current_approval` callback must report the current exact package
snapshot and current profile configuration and return nil on a lost service,
unverified storage or any possible drift. It is called around host callbacks,
so a real host should maintain a correctly synchronized revision/digest rather
than hash a large installation at each render. The current implementation is
not a concurrent-writer security boundary. The Python integration test
recomputes the exact reviewed digest using the existing manager store.

Forward update(dt), draw() (after the host has presented any canvas), and
keyboard/mouse/focus callbacks from the host. Input callback return values
indicate consumption. The host must explicitly supply any supported state
snapshot via set_state and domain events via emit; no actual Slotbound gameplay
event is inferred. Only established SDK fixture events are accepted today.
Call shutdown before normal host exit. The host retains responsibility for
focus, clearing latched controls, thread ownership and lifecycle.

## Plan changes and errors

The combined session's phase is new, active, review_required, stopped or
faulted. Its package report is separate from the manager view; game runtime
authorization and game_loaded remain false.

- Startup refuses an invalid manager view, unverified digest, pending/error
  state, incompatible profile or mismatched load order.
- Real entrypoint code starts in dependency order. The existing SDK handles
  failures and reverse-order dependent cleanup.
- A changed approval, profile, selected packages, pending action or connection
  error unloads scripts and requires a new review. The manager remains usable.
- Before a manager command other than refresh is forwarded, running packages
  are stopped. A pending refresh also conservatively revokes activation.
- No automatic reload or script execution from ZIP installation occurs.
- A renderer/host fault or a runtime-authorizing manager view stops activation
  and closes the session. The host must not claim that script code is sandboxed.
- To run scripts again, review and approve the changed plan and create a
  new session. A stale approval cannot restart a session.

As with package_host, only reviewed trusted Lua belongs here. An in-process
trusted script can consume resources, and there is no security sandbox.
The separate package-runner worker remains the safer development invocation
with its own process timeout.

## Verified Windows report

The user's Windows preview.19 receipt confirmed `package_execution_passed`,
both example plugins stopped, session.started and the example wave event
were emitted, and dependent Hello unloaded before Core. The game was not
launched. The initial Lupa check failed because Windows PowerShell 5.1 removed
the nested double quotes from the Python argument; pip then correctly
reported that Lupa 2.6 was already installed. Preview.20 uses single-quoted
Python literals and validates the full wrapper on Windows CI.

## Remaining game-specific work

The audited game uses the compatible engine family and native Lua DLL, but
that is not a game-side loading contract. There is still no verified startup
route, callback ownership or offline isolation for actual Slotbound sessions.
The developer's reported permission does not supply those technical facts.
The combined host intentionally refuses other host kinds, so it must not be
described as a working in-game mod or publicly released as one. The remaining
integration work is implementing and verifying a game-specific adapter over
this explicit interface, without altering protected game-package integrity
mechanisms or interacting with online/competitive features.
