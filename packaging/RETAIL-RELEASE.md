## Slotbound Script Extender v0.3.0

Stable Windows release for reviewed Slotbound Steam build **27477013**. Includes the Play-first desktop manager, reviewed Steam auto-load, native F10 Mods/Cheats menu, profiles, package management, settings, save backups and recovery.

### Choose your Windows package

- **Native-only:** recommended for native in-game mods and optional offline cheats; no external Lupa worker bundled.
- **Full:** includes the pinned Lua worker for the independent external companion.

Both require standard 64-bit Python 3.13 with Tk and the Windows py launcher. Verify the corresponding SHA-256 checksum, extract the ZIP outside the game folder, and run **Install-SBSE.cmd** (or **Start-SBSE.cmd** for portable use).

### Play

With Slotbound closed, choose your profile and add trusted built-in or ZIP mods. On **Play**, approve **Enable / update**; start Slotbound through Steam and press F10.

Optional cheats are for local, unranked play in Steam Offline Mode while disconnected. They require explicit approval, a recognized-save backup and in-game activation. They can change ordinary saves; Steam Cloud or online isolation cannot be guaranteed. See the [user guide](https://github.com/AnasaAyatan/Slotbound-Script-Extender/blob/v0.3.0/docs/user-guide.md) and [cheat controls](https://github.com/AnasaAyatan/Slotbound-Script-Extender/blob/v0.3.0/docs/cheat-menu.md).

### Compatibility and recovery

The owner reported that RC1 cheats worked in the actual game. The public build preserves that gameplay logic. Windows regression checks, Lua runtimes, extracted-manager and package checks must pass before publication. Other game builds require review; no compatibility with future updates is promised.

Use **Disable / recover** before game updates or removal, while the game is closed. Prior app versions and the shared profiles, mods and backups remain intact. Preview releases remain available as separate recovery options.

This project is unofficial; it does not bundle Slotbound game assets.
