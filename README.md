# Slotbound Script Extender (SBSE)

Unofficial Windows modding framework and manager for Slotbound. Install Lua mods, manage profiles and launch from Steam with a native F10 menu.

**Version 0.3.0 — stable release for the reviewed retail baseline.** Built on Retail Preview 7 and the release candidate whose native cheat controls were confirmed working in-game by the project owner. Tested Steam build: **27477013**.

## Getting started

1. Download the matching Windows ZIP from a verified release or CI artifact. Extract it outside the game folder.
2. Install standard 64-bit Python 3.13 with Tk and the Windows launcher. Double-click **Install-SBSE.cmd** (installs and opens the manager), or **Start-SBSE.cmd** for portable use.
3. On **Play**, add the built-in mods you want. Use **Mods** to enable, disable, install, update or configure packages.
4. On **Play**, select **Enable / update**, approve the profile, then launch Slotbound through Steam and press **F10**.

For optional offline/local cheats, add the cheat menu, choose **Enable offline cheats**, approve the normal save folder and backup, launch in Steam Offline Mode while disconnected, and explicitly activate Mode in F10 → Cheats. Cheats can affect normal saves; no online, ranked or cloud-isolation guarantee is made.

[Full user guide](docs/user-guide.md) · [Cheat controls](docs/cheat-menu.md) · [Recovery](docs/recovery.md)

## What SBSE includes

- Persistent, reviewed Steam auto-load and a native F10 Mods/Cheats menu.
- Local ZIP installation, profiles, dependency resolution, conflict checks and typed settings.
- Read-only game metrics, optional bounded offline cheats and verified save backups.
- Advanced managed/isolated sessions, recovery and an independent external Lua companion.

## Downloads and compatibility

Download [SBSE v0.3.0](https://github.com/AnasaAyatan/Slotbound-Script-Extender/releases/tag/v0.3.0) for the reviewed Steam build. The native-only ZIP needs no separate Lupa library for in-game Lua; the full ZIP bundles a pinned external companion Lua worker. Both currently require Python 3.13 x64. Verify the provided SHA-256 checksum before extraction. Older previews remain separate recovery options.

Disable/recover Steam auto-load before a game update or temporary launch. Unknown builds, changed loaders and unreviewed snapshots are refused; future game updates require compatibility verification. SBSE never bundles game assets.

## Mod development

- [Documentation index](docs/README.md)
- [Manifest format](docs/mod-manifest.md) and [gameplay scripting API](docs/gameplay-scripting.md)
- [Starter examples](examples/game/)
- [Build and test instructions](docs/preview-build.md)
- [Changelog](CHANGELOG.md)

From a source checkout:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-dev-lua.txt
.\.venv\Scripts\python.exe -m src.manager.player
```

Only approve Lua packages from authors you trust. This project is unofficial and does not guarantee compatibility with other loaders or mods.
