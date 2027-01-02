"""Entry for the Windows player archive. Requires standard CPython 3.13 x64."""
from pathlib import Path
import os
import struct
import sys

if os.name != "nt" or sys.version_info[:2] != (3, 13) or struct.calcsize("P") != 8:
    sys.exit("Use 64-bit Python 3.13 for Windows.")
root = Path(__file__).resolve().parent
if any((p / "Slotbound.exe").exists() for p in (root, *root.parents)):
    sys.exit("Extract outside the Slotbound installation.")
sys.path.insert(0, str(root))

if sys.argv[1:] == ["--self-test"]:
    from tempfile import TemporaryDirectory
    from src.manager.player import Player
    from src.manager.controller import Manager
    from src.runtime.panels import Session, add_starters, plan
    import tkinter as tk
    from unittest.mock import patch
    with TemporaryDirectory() as tmp:
        m = Manager(Path(tmp) / "state")
        add_starters(m)
        window = tk.Tk()
        view = Player(window, m)
        try:
            with patch("tkinter.messagebox.askyesno", return_value=True), \
                    patch("tkinter.messagebox.showerror", side_effect=RuntimeError):
                view.start_session()
                window.update()
                if len(view.last_labels) != 2:
                    raise RuntimeError("Missing Lua panel")
                view.action("sbse.waves", 1)
                if "Wave 2" not in view.last_labels[1]["text"]:
                    raise RuntimeError("Missing wave button action")
                view.end_session()
                view.add_field_kit()
                with patch("tkinter.filedialog.askdirectory", return_value=tmp):
                    view.export_profile()
                if not (Path(tmp) / "sbse.lua").is_file():
                    raise RuntimeError("Missing Lua profile export")
        finally:
            window.destroy()
    print("PASS: extracted manager, Lua 5.1 worker and starter controls")
elif sys.argv[1:] == ["--retail-self-test"]:
    from tempfile import TemporaryDirectory
    from src.manager.player import Player
    from src.manager.controller import Manager
    from src.manager.settings_dialog import SettingsDialog
    from src.runtime.package_runner import review
    from tools.prepare_retail import build_observer
    import tkinter as tk
    from unittest.mock import patch
    with TemporaryDirectory() as tmp:
        m=Manager(Path(tmp)/"state")
        window=tk.Tk()
        view=Player(window,m)
        try:
            if not view.retail or view.tabs.tab(view.tabs.select(),"text")!="In-game Lua":
                raise RuntimeError("Missing native dashboard")
            with patch("tkinter.messagebox.showerror",side_effect=RuntimeError), \
                    patch("tkinter.messagebox.askyesno",return_value=True):
                view.add_field_kit()
                view.add_metrics()
                view.add_quartermaster()
                view.add_cheats()
                row=next(r for r in m.snapshot()["mods"] if r["id"]=="sbse.quartermaster")
                def save(overrides,expected):
                    m.save_settings(row["id"],"default",version=row["version"],
                        schema=row["manifest"]["settings"],expected=expected,overrides=overrides)
                dialog=SettingsDialog(window,row,"default",save,background="#101722")
                default,value=dialog.controls["coin_reward"]
                default.set(False)
                # Use a valid step from the actual manifest, not UI internals.
                spec=row["manifest"]["settings"]["coin_reward"]
                reward=spec["min"]+spec["step"]
                value.set(str(reward))
                dialog.commit(save)
                if not dialog.saved:
                    raise RuntimeError("Settings form failed")
                summary,payload=review(m,"luajit21")
                quarter=next(p for p in payload["packages"] if p["id"]=="sbse.quartermaster")
                if len(payload["packages"])!=4 or quarter["config"]["coin_reward"]!=reward:
                    raise RuntimeError("Settings not included in reviewed profile")
                if b"grant_coins" not in build_observer("fixture",Path(tmp)/"evidence",payload["packages"]):
                    raise RuntimeError("Missing retail observer")
            window.update()
        finally:
            window.destroy()
    print("PASS: extracted retail dashboard, typed settings, and native profile staging")
else:
    from src.manager.player import main
    sys.exit(main())
