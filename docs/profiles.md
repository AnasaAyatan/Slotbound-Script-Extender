# Profile and per-mod configuration storage

SBSE stores requested mod selections and JSON configuration in a standalone
profile store. The Windows default is `%LOCALAPPDATA%\SBSE\profiles.json`.
The CLI also accepts a dedicated explicit state directory for development or
testing. Keep it separate from the game, saves, and source repository.

Profiles contain only explicit requested IDs and user configuration. Dependencies
are calculated again every time a plan is requested; automatic dependencies are
not silently added to the persisted requested set. Configuration can remain
present for an unselected or uninstalled mod, allowing later re-enabling.
Mod-specific config schemas and runtime consumption are not implemented.

The store supports listing, displaying, creating, cloning, switching, deleting
inactive profiles, replacing requested mod sets, and setting/removing JSON
configuration keys. The default profile is initially empty and is not written
until the first mutation. Selecting a profile selects metadata, not a game
session or a live mod load. No action loads Lua, changes game or save data,
downloads mods, or authorizes a runtime adapter.

## Isolated test on Windows

Run from the repository root. Use a fresh temporary directory so this test does
not touch the default SBSE store:

```powershell
$state = Join-Path $env:TEMP ("SBSE-profile-test-" + [guid]::NewGuid().ToString("N"))
py -3.13 -m src.core.profiles --state-dir $state create demo
py -3.13 -m src.core.profiles --state-dir $state select demo
py -3.13 -m src.core.profiles --state-dir $state set-requested --mod example.hello
py -3.13 -m src.core.profiles --state-dir $state set-config --mod example.hello --key enabled --value-json true
py -3.13 -m src.core.profiles --state-dir $state plan --mods-dir examples/mods --game-build 27477013
py -3.13 -m src.core.profiles --state-dir $state show
```

The expected plan is `plan_valid`, profile `demo`, with `example.core` included
automatically before `example.hello`. The configured-mod ID is `example.hello`.
The visible configuration in `show` is `enabled: true`. All responses retain
`runtime_allowed: false`.

Other examples:

```powershell
py -3.13 -m src.core.profiles --state-dir $state list
py -3.13 -m src.core.profiles --state-dir $state create copy --copy-from demo
py -3.13 -m src.core.profiles --state-dir $state unset-config --profile copy --mod example.hello --key enabled
py -3.13 -m src.core.profiles --state-dir $state delete copy
```

## Storage protections and limits

- Strict schema version 1; 1 MiB maximum serialized JSON, 100 profiles and
  1,000 requested/configured mod IDs per profile.
- Reject malformed JSON, duplicate keys, invalid IDs, non-finite configuration
  numbers and excessive nesting. Corrupt existing profile data is not
  automatically overwritten.
- A short-lived exclusive lock coordinates cooperating processes. Changes write
  and flush a temporary file in the same directory before atomic replacement.
  Failed replacement preserves the previous state; this is not a full power-loss
  or backup guarantee. Concurrent non-cooperating programs are unsupported.
- If an interrupted process left a lock, the CLI reports the issue and stops.
  Inspect the lock/PID and ensure no SBSE writer is running before removing it
  manually. Do not automatically discard locks or corrupt profile files.
- The state store rejects linked directories, linked state files, filesystem
  roots and recognizable Slotbound installation directories. Explicit state
  directories must still be chosen outside the game and any saves.
- Configuration is unencrypted JSON; never store passwords, tokens or other
  secrets. A profile plan returns configured IDs, not configuration values.
- User-supplied build metadata is a planning hint. The runtime remains blocked
  regardless of the plan status pending approved integration and verification.
