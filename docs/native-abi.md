# Native Lua ABI diagnostic

## Permission and scope

On 2026-12-21 the project owner reported that the Slotbound developer gave
permission to proceed provided the work is documented. This is user-reported
permission, not an independently authenticated developer statement. A specific
supported Lua startup hook and offline-session isolation interface have not
yet been supplied. See the [integration checklist](integration-status.md#adapter-acceptance-gates).
Keep the original project constraints: no proprietary game files in SBSE's
distribution, no direct changes to the installed game, no changes to online
or competitive services, and no gameplay modifications without an appropriately
isolated offline session.

## Run the actual DLL diagnostic

Close Slotbound and wait for Steam to finish updates. From the repository root
using Windows PowerShell:

```powershell
git pull --ff-only
py -3.13 -m unittest discover -s tests -q
py -3.13 -m src.runtime.abi_probe
```

If Steam discovery finds no unique Slotbound installation, provide the audited
Steam appmanifest path with --manifest. No administrator rights or additional
Python packages are necessary. Do not move or rename any game files.

The command is not a metadata-only scan: after verifying the baseline, the
independent Python child actually loads the installed lua51.dll and invokes its
documented Lua C API. Its fixed trusted source is SBSE's own mock SDK with one
original lifecycle diagnostic. It loads no package entrypoint, game source,
save file, or protected data. It does not launch, attach to, inject into, or
change Slotbound. Lua runs in a fresh, independent state, not the game's state.
A native DLL crash or timeout fails the child diagnostic, not the manager.

The worker requires an x64 Windows interpreter, an exact reviewed game
fingerprint baseline, x64 DLL metadata, required public exports and an unlinked
installation path. It loads the explicit Lua library with System32 dependency
search (not the game or working directory), then rechecks the baseline. The
worker runs with isolated Python import settings and a fresh temporary working
directory. Only the standard Lua base, math, table, string and jit libraries are
explicitly opened for the fixed diagnostic. This is not a sandbox to execute
untrusted Lua; the checked-in SBSE source is trusted. No Lua DLL is copied or
redistributed.

Expected success: status abi_verified_independent; Lua and JIT version strings,
x64 and Windows; an original SBSE mock lifecycle pass and balanced stack.
The game build and the DLL/source SHA-256 hashes are included in the report.
Unknown, mismatched, incompatible, missing or crashing libraries produce
abi_probe_blocked; do not enroll a changed Steam build automatically. The
report always keeps runtime_allowed false.

## What this proves and does not prove

Success provides direct evidence of the interpreter actually shipped with the
game and whether our original SDK can execute using the public C ABI in a fresh
state. It cannot establish the live game's Lua state, thread affinity, entry
point, callbacks, version-specific game services or permitted offline isolation.
No gameplay events in the actual game are enabled by this command.

Public API references:

- [Lua 5.1 C API](https://www.lua.org/manual/5.1/manual.html#3)
- [LÖVE callbacks](https://love2d.org/wiki/Tutorial:Callback_Functions)

The next integration task is to establish a loading route that invokes the
adapter on the actual game thread, preserving original game installation
hashes. Start with a UI-only diagnostic and do not change gameplay values.
