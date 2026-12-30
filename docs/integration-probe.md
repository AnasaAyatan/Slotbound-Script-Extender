# Read-only game integration readiness probe

The native developer preview is verified independently. The next task is to
determine which **actual** interfaces are present on the local Steam build,
not to assume that an independently installed LÖVE runtime is interchangeable
with Slotbound.

From the repository root, with Slotbound closed and Steam not updating it:

```powershell
git pull --ff-only
py -3.13 -m unittest discover -s tests -v

py -3.13 -m src.compatibility.probe
```

For an unusual Steam library, pass a verified appmanifest path explicitly:

```powershell
$manifest = (Read-Host "Enter Slotbound appmanifest_4459590.acf path").Trim('"')
py -3.13 -m src.compatibility.probe --manifest $manifest
```

The probe reuses the configured Steam library discovery and checks the official
app ID. It reports:

- Steam Build ID, catalog match or mismatch, and actual SHA-256 file evidence.
  Known fingerprints are rechecked after the metadata probe. Unknown builds
  produce observed hashes for review, not automatic catalog enrollment.
- PE file architecture and format, direct import module names, and presence or
  absence of a small fixed set of public Lua/LuaJIT/LÖVE exported API names.
- Only exact visible top-level candidate names (e.g. a loose main.lua or mods
  directory). Presence is not a documented or permitted loading mechanism;
  no scripts or documents are opened, and linked candidate paths are marked.
- Partial unreadable or absent metadata, detected changes during the probe,
  and an explicit denied runtime flag. A checked LuaJIT API may identify the
  family; the exact embedded interpreter version and ABI still require
  verification.

The file reads are restricted to Windows PE loader headers and the standard
import/export name table structures, normal Steam metadata, and hashing the
required files. The SHA-256 operation reads opaque bytes without interpreting
the data package. The probe does not open the package as an archive, extract
assets, disassemble, load DLLs, execute game code, write any game file,
launch Steam/game, or inspect live saves. It does not return function addresses,
instruction bytes or private symbol names. Synthetic test fixtures contain no
game files.

A successful probe does not authorize runtime and is not a script extender
entrypoint. If a PE file is nonstandard, malformed, or too large it is separately
reported as unavailable; no unsupported inspection is attempted. An unknown
build or fingerprint mismatch remains incompatible for runtime purposes.
File/manifest changes during the probe cause refusal and should be retried
after Steam completes any update.

## External research update

A publicly indexed individual project, [Slotbound Odds Mod](https://github.com/TokioKaze/-Slotbound-OddsMod-),
describes a local installer that rewrites the protected game package and adjusts
gameplay probabilities. It is not evidence of an official mod API or permission.
It uses a direct package-modification approach inconsistent with SBSE's goal of
avoiding direct game-file modifications; its implementation and installer have
not been incorporated, run, or used as a runtime adapter.

Windows PE metadata is based on the public
[Microsoft PE format documentation](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format).
The presence of a standard public library API does not establish a safe game
integration contract. See [integration status](integration-status.md) for the
remaining compatibility and scope questions.
