# Runtime session handoff (schema 1)

The manager can now prepare a concrete, read-only dependency-ordered handoff
from its existing package store and active profile. This contract is intended
for the eventual game adapter. It is **not** a game loader, permission token,
signature, security sandbox, or authorization to execute a script.

## Windows PowerShell

Exit any SBSE companion before running the planner. No real saves or game files
are changed. The demo makes an isolated temporary workspace.

```powershell
py -3.13 -m src.runtime.session_plan --demo --scan-game
```

The demo resolves Example Core before Example Hello and fingerprints the
installed package contents. If the on-disk game baseline is recognized, the
report also records its build ID and five baseline fingerprints. Unknown,
changed, or unreadable builds refuse preparation when --scan-game is supplied.
Omit --scan-game to test the handoff without reading any Steam installation.
An explicit Steam manifest can be supplied with --manifest and --scan-game.

When using the persistent manager, replace --demo with --default-state or
--state-dir followed by the same dedicated SBSE state directory used in the
manager. The planner does not create an absent persistent store. An empty
active profile is a valid but empty plan, not a claim that a mod is loaded.

Use --expect followed by a previously reviewed plan_sha256 to refuse different
inputs. Use --details only locally: it includes the relative paths of package
files and per-mod configuration values, which might contain private information.
The default output summarizes package IDs, versions and content hashes without
listing paths or settings. The hash is calculated from the full descriptor,
not the redacted summary.

## Contract

The descriptor has schema_version, api_version, game (baseline status, observed
build and fingerprints), profile, requested IDs, load_order, and packages
(ID, version, entrypoint, required dependencies, configuration, content_sha256,
sorted relative file/directory entries). Each file entry has byte size and SHA-256.
The plan digest uses sorted-key compact ASCII JSON of that full descriptor,
including runtime_allowed=false, but excluding the resulting status, digest
and blocker fields. The digest changes with exact package bytes (including line
endings), profile, selected configuration, order, or recorded game evidence.
It does not depend on absolute workspace paths or file timestamps.

Preparation refuses unresolved dependencies, conflicts, locks, interrupted
transactions, linked or unsupported package files, hardlinks, path collisions,
oversized package/session inputs, and observed state changes. It verifies each file using handle-to-handle metadata checks, with independent
read-only reopening to detect path replacement. Path metadata is used for type
classification, not compared directly against handle metadata; this avoids
Windows-specific stat/fstat discrepancies. It refuses files whose open handles
do not report a usable file identity. It double-checks the state and, when
requested, the on-disk game baseline. These are cooperative
consistency checks against accidental changes, not a guarantee against hostile
concurrent filesystem changes or malicious packages.

A future loader must independently validate the descriptor, recheck the game
and package identities at activation, prove the applicable offline session
policy, obtain explicit execution trust, and refuse unverified adapters. No
loader uses this descriptor yet. Preparing a handoff cannot change the
runtime_allowed=false result. No gameplay events, assets, code, save data,
network services, or leaderboard APIs are inspected or altered.
