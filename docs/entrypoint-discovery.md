# Slotbound startup interface discovery

The Windows audit and independent Lua ABI test establish LÖVE 11.5 r2,
LuaJIT 2.1, x64 and Steam Build 27477013. None of those identifies the
function or launch interface that actually loads an external mod in Slotbound.
The live callback observation confirms a Lua state is used but not how to
register a plugin. The user reports developer permission to mod the game and
document the work. Permission is distinct from an implementation contract.

The targeted scan is narrower than the previous startup trace: it requires
no administrator access, debugger, Process Monitor, launch or save access.

## Run once on the Windows Steam installation

Close Slotbound normally. From Windows PowerShell:

```powershell
Set-Location "$HOME\Documents\Slotbound-Script-Extender"
git pull --ff-only
if ($LASTEXITCODE -ne 0) { throw "Git pull failed." }
py -3.13 -m src.compatibility.entrypoints
```

If Steam discovery is ambiguous, pass the verified appmanifest path with
`--manifest`. Share only the JSON report. The tool reads the reviewed baseline
twice and independently verifies the exact scanned executable digest; it
refuses unknown or changed builds rather than enrolling them.

## Scope and interpretation

- Read only the named export table and exact null-terminated ASCII/UTF-16LE
  option markers in initialized, non-executable, non-writable PE sections of
  the bounded main executable. Output only the selected interface candidates,
  not raw byte strings, addresses, unrelated exports or game assets.
- Standard engine markers (`--help`, `--version`, `--game`) are separate from
  extension/session markers. A game using LÖVE may not accept an option
  present in its executable or a standard engine option. An exported function
  name does not establish argument types, callback lifetime or ownership.
- The selected names are heuristic, not an exhaustive list of interfaces.
  A missing marker can result from different naming, runtime construction,
  code in other modules or the packaged game.
- No executable or option is invoked and no DLL is loaded. No private
  symbols, protected package contents, gameplay values, saves or online
  services are inspected or modified. The package is read only for the
  existing SHA-256 baseline check.

`candidates_observed` means there is a concrete name to corroborate before
building an adapter. `no_explicit_candidates_observed` means this bounded scan
did not find one; it does not prove that modding is impossible. Both have
exit code 0 (inspection completed), never game runtime authorization.
`inspection_refused` has exit code 2 and requires baseline review.

## Actual integration acceptance criteria

A release that claims in-game operation needs a verified game-specific entry
point, callback ownership, explicit activation of a reviewed plugin profile,
an offline-only session boundary that prevents gameplay changes from affecting
online features, isolated test saves and a tested clean removal path. The
existing combined host contract is intentionally independent-only until
those requirements can be demonstrated. Do not try guessed arguments,
invoke guessed exports, or treat this discovery output as authorization.
