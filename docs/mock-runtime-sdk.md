# SBSE SDK 0.1.0 — mock runtime

This is a pre-alpha developer contract, **not** an integration with Slotbound. The
independent mock Lua host is original code, uses Lua 5.1-compatible language constructs,
and cannot authorize game execution. The actual game engine integration, runtime
version, events, save formats, and adapter remain unverified. The public API may
change before a stable release. No game files, DLLs, live saves, network services
or leaderboards are accessed.

## Run the developer checks (Windows PowerShell)

From the repository root, using Python 3.13:

```powershell
py -3.13 -m unittest discover -s tests -v
py -3.13 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-dev-lua.txt
& .\.venv\Scripts\python.exe tools/run_lua_tests.py --engine lua51
& .\.venv\Scripts\python.exe tools/run_lua_tests.py --engine luajit21
```

The optional development dependency is pinned to Lupa 2.6; its published releases
include a CPython 3.13 Windows x64 binary wheel. See https://pypi.org/project/lupa/2.6/.
The first command is standard-library-only. The next commands install the test
dependency into the project's ignored virtual environment, not the game. Missing
interpreters cause the runner to fail rather than silently substituting another
version. Native Windows Lua 5.1 and LuaJIT 2.1 each passed all 17 runtime tests;
independent Lua 5.4 tests also passed. Neither LuaJIT nor Lua 5.1 test success would establish compatibility with
the real game.

## Lifecycle and SDK calls

A trusted example returns a table with required `on_load(api)` and optional
`on_unload(api)`. The host registers each trusted module in dependency order.
The existing manifest resolver builds the demo descriptor, including dependencies
and per-mod configuration. Only two checked-in fixture IDs are mapped to trusted
original demo scripts; installed ZIP packages and manifest entrypoints are not executed.
The example package scripts under `examples/mods` remain inert.
For actual package entrypoint execution in a separate trusted-code development
host, see [package runtime](package-runtime.md).

| API member | Contract |
| --- | --- |
| `api.version` | Pre-alpha SDK version, `0.1.0`. |
| `api.mode` | `mock` for this reference host; `standalone` for the independent package runner. |
| `api.get_state()` | Defensive copy of host-supplied mock state. |
| `api.get_config()` | Defensive copy of the current plugin settings. |
| `api.log(level, message)` | Plugin-scoped, bounded in-memory log; info, warning, error. |
| `api.subscribe(event, callback)` | During on_load only; callback receives its own payload copy. |

Dot syntax is required. Data is bounded, plain Lua tables with finite scalar values
and string or positive integer keys. Cycles, metatables, and excessive nesting are
rejected. A missing value is nil; JSON null and a full JSON-to-Lua type contract
are not yet supported.

The following event names are **invented test fixtures**, not discovered Slotbound
events:

| Event | Example payload |
| --- | --- |
| session.started | Empty table; host emitted after loading. |
| session.stopping | Empty table; host emitted before unloading. |
| wave.started | `{number = 1}` |
| wave.finished | Host-defined synthetic summary. |
| inventory.changed | `{item = "mock_token", quantity = 2}` |
| host.frame | `{dt = 0.016}` — synthetic cooperative host frame. |
| host.menu_changed | `{open = true}` — synthetic host menu visibility. |

The host owns emission, state updates, start, stop, and reporting; plugins are
not given those functions. The host supplies events in deterministic registration
order. An ordinary Lua exception during load triggers attempted cleanup and blocks
dependents. A callback exception disables the failed plugin and its transitive
active dependents, unloading dependents first; unrelated plugins continue. Cleanup
exceptions are recorded and do not stop other cleanup. This is exception isolation,
**not a security sandbox**: trusted Lua code can still access interpreter libraries,
consume resources or interfere with shared globals, and a fatal failure may terminate
the process. Do not run untrusted code through this host.

## Update-resilient design

The intended boundary is between the versioned SDK and a future authorized
game-specific adapter. New Steam builds continue to be denied by the existing
compatibility gate unless appropriate verification and adapter authorization exist.
A valid dependency plan or mock test does not enable the game runtime. An adapter
must eventually be tested on each supported game build; no automatic compatibility
guarantee is made.

The mock report always contains `runtime_allowed: false`. In-game menus,
real gameplay callbacks, persistence, and installation remain future milestones.
