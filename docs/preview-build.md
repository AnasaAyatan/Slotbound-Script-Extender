# Reproducible developer preview

**SBSE 0.2.0-preview.1** identifies a development package, not an in-game mod
release. The scripting API remains pre-alpha. A unified product preview contains
the original desktop and native menu previews, core services, SDK/test examples,
documentation and tests. It does not contain Slotbound code, images, any
executable/DLL, actual saves, user logs, private mod state, bundled LÖVE or Lupa.

Build from the repository root using Windows PowerShell:

```powershell
py -3.13 -m unittest discover -s tests -v

& .\.venv\Scripts\python.exe tools/run_lua_tests.py --engine lua51
& .\.venv\Scripts\python.exe tools/run_lua_tests.py --engine luajit21

$buildRoot = Join-Path $PWD ("dist\preview-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
py -3.13 tools/build_preview.py --build (Join-Path $buildRoot "first")
py -3.13 tools/build_preview.py --build (Join-Path $buildRoot "second")
py -3.13 tools/build_preview.py --compare-dirs (Join-Path $buildRoot "first") (Join-Path $buildRoot "second")
```

Each output contains `SBSE-0.2.0-preview.1.zip` and its external
`.sha256` checksum. The ZIP contains a single versioned source folder with
a per-file checksum manifest. The verifier checks each member, the
canonical ZIP byte layout, the explicit source allowlist, the denied-runtime marker,
and the sidecar hash. Existing outputs are not overwritten; build directories
are independent of the game.

All members are normalized UTF-8/LF text, in fixed order with fixed metadata
and no compression. This avoids platform checkout line endings, filesystem
timestamps, interpreter zlib variations, OS paths, or runtime data affecting
package bytes. The package contains the builder and test suite; it can be
rebuilt from its extracted source directory (outside the game). A checksum
verifies integrity/reproducibility, not source authenticity or licensing.

## CI

The GitHub repository workflow `.github/workflows/sbse-preview.yml`
runs independently on Windows and Ubuntu. Each job runs Python tests, installs
the separately pinned binary-only Lua test dependency, runs Lua 5.1 and LuaJIT
tests, builds the preview twice, and verifies identical outputs. The final job
compares the artifacts from the two platforms. GitHub Actions versions are pinned
to verified upstream commit SHAs; hosted runners and Python 3.13 patch versions
are rolling environments, not bit-for-bit pinned VM images. This does not affect
the source-only archive's deterministic format.

Artifacts are retained for 14 days under GitHub Actions, subject to repository
access. The source preview is distinct from the player archive. The
Windows job also builds the companion with the pinned Python 3.13 x64
Lupa wheel and runs the extracted interface with test storage. The
release job is limited to the named 0.2.0 release commit on main.
