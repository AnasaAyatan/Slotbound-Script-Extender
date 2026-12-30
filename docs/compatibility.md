# Phase 3: read-only compatibility gate

The current implementation recognizes the audited Windows build using its Steam
App ID, Build ID, and five SHA-256 fingerprints. The catalog is versioned
separately from the checker: later reviewed builds can be added without changing
the detection algorithm. Hashes are not certification that an installation is clean.

## Run

From the repository root (Windows PowerShell):

```powershell
py -3.13 -m unittest discover -s tests -v
py -3.13 src/compatibility/check.py
```

If there are zero or multiple discovered installations, supply the exact path:

```powershell
py -3.13 src/compatibility/check.py --manifest "C:\Program Files (x86)\Steam\steamapps\appmanifest_4459590.acf"
```

The CLI emits JSON and returns exit code 0 for a fingerprint baseline match,
or 2 for an unknown build, mismatch or inspection error. In every case,
`runtime_allowed` is false: this milestone does not contain an in-game
adapter, approved hooks, a loader, or any mod installation behavior.

- `baseline_match`: matches the audited fingerprints.
- `unknown_build`: a new/unreviewed Steam build; do not load gameplay features.
- `fingerprint_mismatch`: at least one tracked file is missing or changed.
- `inspection_error`: invalid metadata, missing install, unreadable file or malformed catalog.

The auto-discovery path reads Windows registry entries and Steam's modern
libraryfolders.vdf path entries, without scanning whole drives. For an unusual
or legacy Steam library layout, pass the explicit manifest path.

No game, save, registry or Steam files are created or changed, and there are
no network requests. The checker hashes protected data as opaque bytes; it
never unpacks or executes the data. Close Slotbound before running the check.
The bundled tests use synthetic files in temporary directories only.

Future updates must add independently reviewed fingerprints to the catalog and
validate an authorized runtime adapter before enabling any integration.
A new game build must never be automatically trusted just because a user has it
installed. No automatic catalog downloads are implemented in this milestone.
