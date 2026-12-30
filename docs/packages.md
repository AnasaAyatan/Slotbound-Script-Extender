# Managed local ZIP packages (schema v1)

This milestone adds an engine-independent package manager. It installs, upgrades,
lists and removes local packages in the dedicated SBSE state directory.
It does not download from Nexus Mods, touch game or save files, launch the game,
or run package code. Every result has `runtime_allowed: false`.

Windows default: `%LOCALAPPDATA%\SBSE`. A package is installed into
`mods/<mod-id>/`; prior versions and removed packages are retained under
`package-history/<mod-id>--<version>--<unique-id>/<mod-id>/`. Profiles remain
separate and are not silently changed when packages are removed.

## Archive format

A conventional single-disk ZIP (stored or deflated, no ZIP64 or encrypted
entries) must contain exactly one lowercase mod-ID directory, with `mod.json`
at its root and a valid relative Lua entrypoint. Lua/data/image/audio/font/shader
extensions are allowlisted; executables, DLLs, shell scripts, and arbitrary
archive entries are rejected. Portable ASCII file names are used in v1.
Use only original or authorized mod content; validation is not copyright,
malware, or code-safety certification.

Limits: 64 MiB compressed, 128 MiB unpacked, 32 MiB per entry, 2,000 entries,
2 MiB central directory, 16 path components and 240 relative path characters.
Archives with path traversal, absolute/drive paths, symlinks, inconsistent
file types, duplicate or case-colliding paths, reserved Windows names, multiple
roots, and invalid manifests are rejected before installation. Extraction is
bounded and staged in a generated directory; never uses extract-all.

## Isolated Windows demonstration

Run from the repository root after pulling the latest commit:

```powershell
$state = Join-Path $env:TEMP ("SBSE-package-test-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $state | Out-Null
py -3.13 -m zipfile -c "$state\core.zip" examples/mods/example.core
py -3.13 -m zipfile -c "$state\hello.zip" examples/mods/example.hello
py -3.13 -m src.core.packages --state-dir $state install "$state\core.zip"
py -3.13 -m src.core.packages --state-dir $state install "$state\hello.zip"
py -3.13 -m src.core.packages --state-dir $state list
py -3.13 -m src.core.resolve_mods --mods-dir "$state\mods" --enable example.hello --game-build 27477013
py -3.13 -m src.core.packages --state-dir $state uninstall example.hello
py -3.13 -m src.core.packages --state-dir $state uninstall example.core
py -3.13 -m src.core.packages --state-dir $state list
```

Expected: two installed packages, a valid proposed order core then hello, two
uninstalled packages with retained paths, then an empty active inventory.
Temporary test data and retained copies stay in the displayed temporary folder.

## Updates and failure handling

Use `update <archive.zip>` for an installed ID. The version must strictly
increase. Update will refuse to break an installed dependent's manifest version
constraint; uninstall refuses to remove a required dependency while its
dependent is installed. These are conservative checks regardless of which
profile is selected. Other conflicts and missing dependencies are evaluated
during profile planning; installing is not enabling.

A cooperating-process lock prevents concurrent writes. A journal records an
intended directory rename before it occurs. Installation moves a validated
staging directory into place; update retains the old copy and moves in the
validated new copy. If the second rename fails, the prior copy is restored
when possible. Removal moves the package into history rather than deleting it.
The journal is retained and further package operations are blocked if the
outcome is uncertain. Staged and retained copies are left for recovery.

The update uses two directory renames; it is not one atomic filesystem operation.
The journal and retained copies are recovery aids, not a guarantee against all
power-loss or non-cooperating-process races. Do not delete locks or transaction
records without resolving the recorded state. See [package rollback and recovery](recovery.md) for explicit interrupted-transaction
recovery, previous-version restoration and save snapshots. History is intentionally
retained without automatic deletion; live save restoration remains out of scope.

Configuration and profile selection are not runtime activation. If a requested
mod has been removed, its profile plan blocks until the package is installed
again or the selection is changed.
