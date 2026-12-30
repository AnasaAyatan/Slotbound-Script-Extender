# Package recovery and verified save snapshots

All commands remain engine-independent. They do not load Lua, launch Slotbound,
or authorize an in-game runtime. The default state location on Windows is
`%LOCALAPPDATA%\SBSE`. Use separate temporary state folders for testing.

## Package rollback

```powershell
py -3.13 -m src.core.recovery history
py -3.13 -m src.core.recovery inspect
```

History returns exact snapshot IDs. Restore a selected retained package with
`py -3.13 -m src.core.recovery restore SNAPSHOT_ID`. The source history copy
is preserved, and if an installed version is replaced, that version also goes
into history. A restore that breaks an installed dependent is refused.
Same-version replacement is deliberately refused; an inactive package can be
restored after removal. Restoration checks the manifest, regular-file types,
paths and size limits, but retained package directories do not yet have
independently recorded content hashes or signature verification.

## Interrupted transaction recovery

`inspect` reads a pending journal without modifying it. It validates the
expected ID, action and bounded relative paths against the managed storage
layout. In unambiguous states it proposes one of:

- `restore_previous`: the old package is in history and the active target is missing.
- `finalize_completed`: the intended rename already completed.
- `clear_aborted`: the previous active state is still intact, or an install never committed.

Review the recommendation, then explicitly apply it:

```powershell
py -3.13 -m src.core.recovery recover --apply
```

The operation refuses ambiguous/invalid journals, links, and existing writer
locks, and leaves files in place where possible. In particular, a lock left
after a crash must be inspected and resolved manually after ensuring there is
no writer running; it is never auto-deleted. Recovery does not automatically
delete staging copies, history or profiles. Non-cooperating processes and
hardware/power-loss failure are outside this guarantee.

## Save backup and verified export

The two recognized candidate save files are `save_fallback.dat` and
`save_fallback.bak`. Their actual location must be verified by the user.
No entire drive or unrelated save files are scanned.

After closing Slotbound, supply an explicit existing save folder:

```powershell
py -3.13 -m src.core.save_backup create --save-dir "ACTUAL_VERIFIED_SAVE_DIRECTORY" --confirm-closed
py -3.13 -m src.core.save_backup list
py -3.13 -m src.core.save_backup verify SNAPSHOT_ID
py -3.13 -m src.core.save_backup export SNAPSHOT_ID --output-dir "NEW_UNUSED_EXPORT_DIRECTORY"
```

The closure flag records the operator's confirmation, not automatic process
detection. Copies are bounded to 64 MiB per recognized file. Every snapshot
records byte counts and SHA-256 hashes, checks stable source metadata and
verifies the stored files before publishing. Snapshots contain no source path.
A changed or unexpected snapshot payload is refused. Export validates the
snapshot again and copies to a fresh directory; it refuses existing targets,
game directories, and conventional live save directory names. This is a
non-destructive restoration/export tool, **not an automatic live save restore**.
Steam Cloud state and the live save path remain to be verified before any
future in-place restore operation. Backup coverage is intentionally limited
to the two recognized files, rather than a guarantee of all game progression.

### Native manager (preview.14)

The persistent native manager supports creating verified snapshots from an
explicit launch-time `--save-dir` separate from its `--state-dir`, and exporting
an already verified snapshot to a new directory under `state/save-exports`.
The native creation action requires confirmation and a successful read-only
Windows inventory showing Slotbound is absent. This is not a guarantee against
a concurrent launch or Steam Cloud writer; the operator must keep the game
closed and wait for cloud synchronization to finish. Existing CLI behavior is
unchanged. See the [synthetic native test](native-menu-preview.md#profiles-backups-and-diagnostics-preview14).
No in-place restore is implemented.

## Isolated Windows demonstration

Run from the repository root using a new temporary folder:

```powershell
$state = Join-Path $env:TEMP ("SBSE-recovery-test-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $state | Out-Null
py -3.13 -m zipfile -c "$state\core.zip" examples/mods/example.core
py -3.13 -m src.core.packages --state-dir $state install "$state\core.zip"
py -3.13 -m src.core.packages --state-dir $state uninstall example.core
$history = py -3.13 -m src.core.recovery --state-dir $state history | ConvertFrom-Json
py -3.13 -m src.core.recovery --state-dir $state restore $history.snapshots[0].snapshot
py -3.13 -m src.core.recovery --state-dir $state inspect

$source = Join-Path $state "fixture-saves"
New-Item -ItemType Directory -Path $source | Out-Null
Set-Content -LiteralPath "$source\save_fallback.dat" -Value "SYNTHETIC SAVE" -Encoding ASCII
Set-Content -LiteralPath "$source\save_fallback.bak" -Value "SYNTHETIC FALLBACK" -Encoding ASCII
$backup = py -3.13 -m src.core.save_backup --state-dir $state create --save-dir $source --confirm-closed | ConvertFrom-Json
$backup | ConvertTo-Json -Depth 6
py -3.13 -m src.core.save_backup --state-dir $state verify $backup.snapshot
py -3.13 -m src.core.save_backup --state-dir $state export $backup.snapshot --output-dir "$state\exported-saves"
```

Expected: package `restored`, `no_pending_transaction`, save `backed_up`,
`verified`, and `exported`. Only synthetic files are used.
