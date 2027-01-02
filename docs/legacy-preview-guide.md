# Historical preview overview

Archived from the Preview 7 branch; see the [current README](../README.md) for release-candidate instructions.

# Slotbound Script Extender and Mod Manager

## In-game Lua preview 0.3.0

[Get the manager preview and starter add-on](https://github.com/AnasaAyatan/Slotbound-Script-Extender/releases/tag/v0.3.0-preview.2)

Export a reviewed mod profile as a single Lua add-on. The **Field provisions**
example earns kits at wave start and reel vouchers from completed spins.
Use the host's native F7 menu, or the F10 menu in a cooperating LÖVE source
build. Read the [host requirements and installation guide](game-addon.md).

**Steam build 27477013 can run the external Companion. In-game Lua still
requires a startup call from the game.** The [Windows loader test](game-loader.md)
passed with the installed LuaJIT library in a separate process.
[See the Windows test record](https://github.com/AnasaAyatan/Slotbound-Script-Extender/blob/main/docs/verification/preview-0.3.0-preview.2.md).
The community API v1 release targets build 27012123.

### Experimental retail startup trial

The development source includes a Lovely-backed retail loader for build
27477013. Live testing confirms the native F10 menu, frame and shutdown
callbacks, loader cleanup, and the spin counter reaching three completed spins before the first battle.
The manager can now review, stage and launch a dependency-ordered installed
profile; the native menu exposes package toggles, mod panels and inventory.
An experimental disposable LÖVE identity and three bounded item effects are
implemented but **not yet validated on retail**. Effects are blocked by
default and require a prior isolated observation receipt. See the
[retail trial instructions](retail-lovely-trial.md).
The source-checkout manager's **In-game Lua** tab has a native launch
workflow with local session history, automatic receipts/logs, a verified
Lovely archive cache, and separate normal/isolated observation modes.
The optional isolated-effects launch checks a prior successful observation
receipt and requires explicit offline confirmation.
Normal play does not require QA milestones. The new read-only **Run metrics**
example can be installed alongside Field provisions. **Quartermaster** is
a configurable item-based example using the expanded [gameplay scripting
contract](gameplay-scripting.md), including resource snapshots, change
events, run statistics and an optional ally roster. The optional **SBSE Cheats**
package adds a dedicated F10 Cheats page with seven bounded experimental
controls in guarded offline effects sessions. See [cheat controls](cheat-menu.md).
Retail preview 5 adds an opt-in **Steam auto-load** tab: approve an installed
profile once, then launch directly from Steam and press F10 without opening
the manager. An owned persistent Lovely loader and reviewed, effect-blocked
snapshot are installed; update or remove them explicitly in the manager.
See [direct Steam auto-load](retail-lovely-trial.md#direct-steam-auto-load-retail-preview-5).
Retail preview 6 adds optional **Enable local cheats** to direct Steam
auto-load. It backs up recognized normal save files and enables the bounded
cheat controls only after in-game confirmation for offline local/unranked
play. No prior isolated receipt is needed for this local-save mode; earned
item effects remain isolated-only. Retail screenshots confirm coin increases
and FREE spin pricing. Retail preview 7 fixes the separate spin allowance:
Add free spins and Maintain free spins now update both remaining spins
and free credits. The correction is regression-tested; retail confirmation
of the paired-counter effect is pending.
The published preview.2 download is unchanged. The separate retail preview
builder creates portable/locally installable Windows artifacts with native
launch, typed mod settings and explicit owned-loader recovery. Python 3.13
x64 is still required. See the [retail preview distribution instructions](retail-lovely-trial.md#retail-preview-distribution-and-settings).

## Stable Companion 0.2.0

Manage mods and run trusted Lua 5.1 panels alongside Slotbound on Windows.
The F10 companion works with the reviewed Steam build 27477013. This version
runs separately from the game. It does not expose gameplay events, change
progress or execute scripts inside Slotbound.

[Get the Windows player ZIP](https://github.com/AnasaAyatan/Slotbound-Script-Extender/releases/tag/companion-v0.2.0)
 · [Installation](../packaging/START-HERE.txt) · [Make a mod](companion-sdk.md)

## Getting started

Install standard 64-bit Python 3.13 with Tk and the py launcher. Extract
the complete player ZIP outside the Steam directory and double-click
**Start-SBSE.cmd**. The Lua module is included in the player ZIP.

1. Choose **Add starter mods**, then **Run selected mods**. Only approve
   code you trust. Lua runs in a separate worker under your account.
2. Try **Next wave** in the manual tracker. To add another package use
   **Mods → Install ZIP → Request**. Restart selected mods after edits.
3. Start Slotbound normally through Steam. Use windowed or borderless mode
   with at least 930 × 720 client pixels. Choose **Connect F10** and focus
   the game within 12 seconds. F10 toggles the manager without pausing play.
4. Leave **Show HUD** on to see the current panels. The session clock
   counts focused game time while the manager is hidden.

Profiles, package history, settings and save snapshots live under
`%LOCALAPPDATA%\SBSE`. The manager can export verified saves to a separate
folder. The player ZIP excludes game files, experimental DLL trials and
debugging tools.

## Running from a source checkout

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-dev-lua.txt
.\.venv\Scripts\python.exe -m src.manager.player
```

## Developer tools

The project retains the Slotbound Script Extender research code, standalone
Lua host and LÖVE manager preview separately. The native in-game loader
remains experimental and is excluded from the player release.

Try the original synthetic demo (Windows PowerShell):

```powershell
py -3.13 -m src.manager.app --demo
```

## Developer preview builds

[Build and verify the source-only preview](preview-build.md). No actual game runtime is authorized; see [integration status and developer inquiry](integration-status.md).

Run the [read-only game integration readiness probe](integration-probe.md) before selecting a game-side adapter.

The [cooperative host overlay](host-overlay.md) demonstrates an embeddable Mods menu in an original synthetic LÖVE host, without loading Slotbound.

Use the [read-only live compatibility check](live-compatibility.md) with Slotbound already running to confirm its process and expected module paths. No game runtime is enabled.

The [game-attached Windows companion](game-companion.md) reuses the manager over a verified running Slotbound window. The legacy companion is UI-only. The player app adds the external Lua worker.

The [runtime session handoff](session-plan.md) prepares an exact, fingerprinted mod set from the active profile for future adapter development. It does not execute mods or enable game integration.

The [native Lua ABI diagnostic](native-abi.md) opt-in loads the verified installed Lua DLL in an independent Windows process and runs SBSE's original SDK lifecycle test. It does not launch or attach to Slotbound.

The [live Lua callback observation procedure](live-lua-trace.md) uses an optional one-shot hardware breakpoint on a public Lua API while the verified game is idle at its main menu. No gameplay values, protected source, or game files are changed.

The [persistent native manager mode](native-menu-preview.md#persistent-local-package-mode-preview14) connects the original independent LÖVE UI to an explicitly chosen SBSE package/profile store. It supports reviewed drag-and-drop ZIP installation/update, retained recovery, and developer-defined per-profile toggles, sliders and choice settings, a dedicated Profiles page, read-only Steam diagnostics, and explicit-source verified save backup/export. It does not seed demos, launch Slotbound, or execute mods.

The [cooperative adapter contract v1](cooperative-adapter.md) integrates the existing mock SDK and native overlay through explicit host callbacks, with a built-in diagnostic plugin and a machine-readable lifecycle test receipt. It runs in the independent original LÖVE host only; no Slotbound loading route is assumed.

The [actual startup file-lookup observation](startup-trace.md) analyzes a user-filtered Process Monitor CSV against the reviewed before/after Steam baseline to identify candidate external Lua or mod-directory lookups without reading package contents or modifying the game. No candidate grants runtime permission.

## Unified Windows diagnostics

Use the [one-command PowerShell diagnostic suite](diagnostic-suite.md)
to run regression tests, compare post-update game fingerprints to reviewed
builds, and obtain a shareable read-only integration report. The optional
Windows startup capture downloads a verified Microsoft Process Monitor
executable after explicit consent, launches ordinary Slotbound through Steam,
filters the temporary trace and removes it on exit. No actual game-side loader
or offline isolation is asserted.

Preview.18 adds explicit capture failure stages and a signature-checked local
Microsoft ZIP fallback in the [diagnostic suite](diagnostic-suite.md#capture-failure-recovery).

## Slotbound loading interface discovery

The [targeted executable interface scan](entrypoint-discovery.md) identifies
explicit option markers and named extension export candidates on a verified
installation. It requires no launch, administrator privileges or debugger.
Candidate names do not establish a game-side loading contract.

## Actual Lua package development

[Run installed Lua entrypoints with the independent package runner](package-runtime.md).
This implements the package-to-SDK execution path with original executable ZIP
examples, active profile settings, dependency ordering and explicit approval of
the reviewed snapshot. The existing game-attached menu remains manager-only.
The final game adapter still requires a verified entry point and offline session
isolation; neither independent execution nor a Steam fingerprint match enables it.


## Native game-side witness trial

For a staged launch that exits early, use the [stock control](native-trial.md#stock-control-preview24)
to test a fresh copy with the original Lua DLL and no bridge. The launcher
waits for the Windows observer before starting the child and reports process
lifetime, output categories and save comparison. Ordinary play still uses Steam.

[Prepare the first staged native Lua witness](native-trial.md). The
original Steam install is not changed; compilation and independent selftest
precede an explicitly offline UI-only game trial. No normal runtime is enabled.

[Observe an offline launch](native-trial.md#observed-trial-preview23)
with a fresh test copy, verified backup and an exit report. Window observations,
first Lua resume and protected execution are reported separately.

## Combined host integration boundary

[Host session contract](host-integration.md) joins the persistent local native
manager and the reviewed package execution host behind one lifecycle interface.
Manager changes unload running trusted packages before updating their plan.
The contract is tested against the actual package store and native menu transport
in independent Lua interpreters. It is an integration component, not a verified
Slotbound loader. Game runtime remains disabled.
