# User guide — SBSE v0.3.0 RC1

## Install or update

Use the matching verified Windows x64 package for your reviewed game build. Install standard Python 3.13 x64 with Tk and the py launcher. Extract the entire ZIP outside the game directory. Double-click **Install-SBSE.cmd** to verify, install and open the manager, or **Start-SBSE.cmd** to run portably. No administrator access should be necessary if the game and app directories are writable.

The installer keeps each version under `%LOCALAPPDATA%\SBSE-app\versions`; profiles and backups remain in `%LOCALAPPDATA%\SBSE`. Existing versions are not overwritten.

## Play

1. Close Slotbound. Choose a profile in the toolbar.
2. On **Play**, add the desired built-in mods.
3. On **Mods**, install ZIP packages, select entries, enable/disable them, and change typed settings. Dependencies are resolved automatically. Resolve warnings under **Compatibility**.
4. Return to **Play**, click **Enable / update**, and review and approve the snapshot. Repeat after changing mods, profiles or settings.
5. Launch Slotbound through Steam and press F10. The manager can stay closed.

Ordinary Steam auto-load is observation-only. The optional external Companion is separate from native F10. **Advanced sessions** retains managed, isolated and export workflows.

## F10

Open/close with F10 or Escape. Tab switches between Mods and Cheats; the two tabs can also be clicked. Use arrows, mouse or wheel to select; Page Up/Down and Home/End navigate long lists. Enter applies the selected command. Status rows are read-only.

For offline local/unranked cheats, add the cheat menu, choose **Enable offline cheats** on Play and approve the profile and recognized normal-save backup. Launch in Steam Offline Mode while disconnected. In F10 → Cheats, select Mode and press Enter twice; start a run before applying cheats. Use **Add free spins** or **Maintain free spins** to modify both allowance and free credits. Core redraws are separate. Effects start off each launch and reset at run end. The project cannot verify online state or guarantee Steam Cloud, achievement, leaderboard or third-party script isolation. See [cheat controls](cheat-menu.md).

## Recover or remove

Close Slotbound first. On Play choose **Disable / recover** to remove the owned auto-load files. Managed sessions have separate loader recovery under Advanced sessions. Do not manually delete unfamiliar loaders or overwrite game files. Disable before updating the game.

After recovery succeeds, close the manager. Delete only unused SBSE app version folders (or the portable extraction). Leave `%LOCALAPPDATA%\SBSE` intact to keep mods, profiles, settings and backups. See [retail trial troubleshooting](retail-lovely-trial.md) for ownership/refusal cases.

Backups and package recovery are available through the corresponding manager tabs. Save exports never overwrite live saves.
