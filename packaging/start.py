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
else:
    from src.manager.player import main
    sys.exit(main())
