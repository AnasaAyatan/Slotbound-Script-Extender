# Package execution and host integration

Preview.19 connects installed ZIP packages to the original Lua SDK. Unlike the
inert metadata packages and built-in diagnostic plugin, these examples contain
actual entrypoints executed using the standard manifest, dependency resolver and
active-profile settings. The original package host module accepts reviewed source
snapshots; no actual Slotbound module loading, gameplay event discovery or save
alteration is implemented yet.

## Run the working example (Windows PowerShell 5.1)

From the repository root, run the one-command test for the original example
packages. It creates a project-local virtual environment and installs the
pinned Lua development wheel if needed. It never opens Slotbound.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\tools\Invoke-SBSEPackageTest.ps1
```

To review and run the same examples manually (using the existing environment):

```powershell
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
$json = & $python -m src.runtime.package_runner --examples
if ($LASTEXITCODE -ne 0) { throw 'Package review failed.' }
$report = ($json -join "`n") | ConvertFrom-Json
$report | ConvertTo-Json -Depth 8
& $python -m src.runtime.package_runner --examples --execute --expect $report.approval_sha256
if ($LASTEXITCODE -ne 0) { throw 'Independent runtime test failed.' }
```

The examples are original checked-in source. Each run creates fresh ZIPs and
installs them into a temporary SBSE manager store, requests Hello, resolves Core
first and cleans up the temporary store on exit. The expected logs include
Core loaded, Hello loaded, session.started, Wave 1: 3 notices, test_token
quantity 2, Hello unloaded, Core unloaded. Expected final status:
`package_execution_passed`, two stopped plugins, game_loaded=false,
runtime_allowed=false. The default uses independent LuaJIT 2.1 through the
pinned Lupa development wheel; `--engine lua51` tests Lua 5.1. This is not the
game's shipped DLL.

## Test mods installed by the manager

Use the existing local SBSE state directory, not a game directory:

```powershell
& $python -m src.runtime.package_runner --default-state
```

Open the selected packages' actual Lua entrypoints in VS Code first. Only if
you trust all enabled scripts and their dependencies, rerun the command with
`--execute --expect <approval_sha256>`, using the digest returned by review.
For a different manager store, substitute `--state-dir "C:\path\to\SBSE-state"`.
There is no automatic approval, download or execution in the manager UI.
Changing package bytes, dependency order, configuration, interpreter choice or
profile invalidates the digest. The exact captured entrypoint text is passed
to a separately launched Python process, not reread by that worker. The old
inert metadata examples intentionally have no lifecycle and will fail activation;
use the new executable examples under examples/runtime_mods.

The compatibility resolver intentionally refuses packages which require a
specific game build when no game is loaded. This command does not scan Steam,
read or write game files, launch the game, or access real saves. The worker
receives only review-approved source, configuration, order and synthetic events.
A failed load or callback prevents dependent activation or disables active
dependents; unrelated plugins can finish. Any error log marks the overall
receipt failed. A child timeout terminates the worker. Standard input and
source sizes are bounded. Logs are returned as JSON, not executed.

**Only run trusted code.** Narrow Lua globals, an independent process and a
wall-clock timeout are defense in depth, not a security sandbox, cryptographic
publisher verification or complete OS/resource isolation. Do not run unknown
or unreviewed Lua; a malicious script or Lua backend vulnerability could still
cause harm. No third-party script is loaded automatically. The approval digest
identifies bytes and settings, not authorship or permission.

## SDK and final game connection

The existing Lua API remains 0.1.0. Scripts return a table with required
on_load(api) and optional on_unload(api). Register event subscriptions during
on_load. Read state/config using the defensive snapshot API, and log with
api.log(level, message). In this host, api.mode is standalone rather than mock.
The package runner emits only synthetic test events: session.started,
wave.started, host.frame, inventory.changed, wave.finished, session.stopping.

The reusable package_host.lua takes a contract-version-1 descriptor with
mode=standalone, runtime_allowed=false, a list of source strings/config/required
IDs in resolved order, and optional initial state. It compiles UTF-8 Lua text,
does not evaluate bytecode or discover the game, and registers top-level code
as part of the existing SDK's dependency-aware start lifecycle. A failed
dependency does not execute the dependent's top-level Lua. Script environments
offer selected basic math/string/table operations and no filesystem, network,
game, Python, native extension or dynamic load API. Additional assets and
multi-file module loading are not yet supported. No adapter may infer permission
from a successful independent report.

The game-specific loader must first establish a real supported startup path,
callback ownership, and isolated offline state. It must then bridge verified
game events into the SDK and connect the existing native menu and manager
service. The game runtime remains denied until that separate integration is
verified. Permission reported by the project owner is documented; no additional
general permission request is required. See the [integration checklist](integration-status.md#adapter-acceptance-gates) for the remaining work.
