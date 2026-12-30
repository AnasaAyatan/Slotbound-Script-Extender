# SBSE Mod Manager preview

This is a desktop preview and functional local manager, built over SBSE's
existing manifest, package, profile, dependency, rollback, and save-backup
services. The eventual in-game interface can reuse the same model. This is
not a second product or an installed Slotbound modification.

## Run on Windows

From the repository root, with Slotbound closed:

```powershell
py -3.13 -m unittest discover -s tests -v
py -3.13 -m src.manager.app --demo
```

The preview uses Python's standard-library Tkinter (included in normal Windows
Python installers with Tcl/Tk support). No new Python package is required.
If Tkinter is missing, verify with `py -3.13 -m tkinter` and add Tcl/Tk support
through the official Python installer. The GUI is not required for the core
service tests. `--snapshot` prints a read-only view of the selected manager
store instead of creating a window; `--demo --snapshot` first seeds a fresh
demo workspace.

The demo creates a **new, isolated temporary directory** on every invocation.
It prints its path to the console and in the window. It contains:

- inert original example packages `example.core` and `example.hello`;
- a default profile requesting the latter, with the former automatically included;
- example ZIPs for both packages, plus a 1.1.0 update of Example Hello;
- a synthetic save file and verified snapshot (not Slotbound data).

Demo directories are retained on closing for manual inspection. They are
independent of real game saves, your repository, and normal SBSE storage.
Remove only the clearly identified demo directory when finished.

## Suggested demo verification

1. On **Mods**, Example Core should be a dependency at order 1, and Example
   Hello requested at order 2. Unrequest Hello; both should become disabled.
   Request Hello again; dependency order should return.
2. Select Example Hello and set configuration key `greeting` to JSON string
   `"Hello from SBSE"`. The value should appear in its details.
3. Create a copied profile, select it, and make a different request or
   configuration. Switch back to default to confirm profile isolation.
4. Choose **Update ZIP**, select `example.hello-1.1.0.zip` inside the demo's
   archives folder. The installed version becomes 1.1.0. In **Package
   recovery**, restore the retained 1.0.0 version. Both prior versions remain
   retained. Removing a package preserves any profile request and displays
   a missing-package warning until reinstalled or unrequested.
5. Under **Save backups**, select the seeded synthetic snapshot and verify
   it. Export into a new directory under the demo workspace. A second
   export to the same location must be refused.
6. Under **Compatibility & load order**, click Scan Steam installation only
   if you want to perform the separate read-only Steam fingerprint scan.
   A matching baseline does not authorize game runtime integration.

## Explicit local storage

For non-demo SBSE package metadata and configuration, specify a dedicated
folder explicitly. This mode uses the same underlying format as the command
line tools:

```powershell
$state = Join-Path $env:LOCALAPPDATA "SBSE"
py -3.13 -m src.manager.app --state-dir $state
```

Choose a distinct directory when experimenting. Never point SBSE storage at
the game, an actual save directory, or a package payload. The desktop
preview does not launch the game, inject code, execute installed Lua scripts,
download mods, touch Steam's cloud or competitive services, or write to
the game's installation. In-game menu integration, network repositories,
download verification, and a real runtime adapter remain future work.

Save backups are opt-in, require explicit source selection and confirmation
that the game is closed, and copy only recognized files. The export button
requires a previously unused directory; there is no direct live-save restore.

## Limitations

The UI is a pre-alpha desktop interface, not an in-game UI. The dependency plan
is a proposed plan only, not an authorization decision; the manager always
reports game runtime disallowed. The compatibility scan must be refreshed after
a game update, and operations are synchronous (large backups/scans may take a
moment). Install/uninstall and profile edits use separate transactions: a removed
package can leave stale requests in multiple profiles by design. No automatic
enabling or execution occurs. The existing core refuses unsafe paths and package
transactions and preserves unresolved journal/lock information. Do not delete
a lock simply because it is visible.

Automated tests exercise the model and actual core services using synthetic
fixtures. The desktop screen itself still requires a visual/manual Windows
test because the build environment has no working graphical display.
