"""Original desktop preview of the SBSE manager; no game hooks or script execution."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, font, messagebox, simpledialog, ttk

from .controller import ERRORS, Manager, create_demo

BG, PANEL, FG, MUTED, ACCENT = "#101722", "#1b2635", "#edf3f8", "#b4c3d3", "#53d5bc"


def pretty(value) -> str:
    return json.dumps(value, indent=2, ensure_ascii=True, sort_keys=True)


class ManagerWindow:
    def __init__(self, root: tk.Tk, manager: Manager, demo: Path | None = None, *,
                 companion_return=None, companion_exit=None):
        self.root, self.manager, self.demo = root, manager, demo
        self.data = {}
        self.game_attached = companion_return is not None
        root.title("SBSE | Slotbound Mod Manager")
        root.geometry("1160x790")
        root.minsize(870, 640)
        root.configure(background=BG)
        self._theme()
        root.columnconfigure(0, weight=1)
        root.rowconfigure(4, weight=1)  # only notebook grows; controls/status retain space

        header = ttk.Frame(root, padding=(16, 10))
        header.grid(row=0, column=0, sticky="ew")
        ttk.Label(header, text="SBSE", style="Brand.TLabel").pack(side="left")
        ttk.Label(header, text="  Slotbound Mod Manager", style="Heading.TLabel").pack(side="left")
        self.badge = ttk.Label(header, text="GAME RUNTIME DISABLED", style="Safety.TLabel")
        self.badge.pack(side="right")
        toolbar = ttk.Frame(root, padding=(16, 0, 16, 6))
        toolbar.grid(row=1, column=0, sticky="ew")
        ttk.Label(toolbar, text="Active profile").pack(side="left")
        self.profile = ttk.Combobox(toolbar, state="readonly", width=18)
        self.profile.pack(side="left", padx=(8, 12))
        self.profile.bind("<<ComboboxSelected>>", self._switch)
        ttk.Button(toolbar, text="New", command=self._new_profile).pack(side="left")
        ttk.Button(toolbar, text="Duplicate", command=lambda: self._new_profile(copy=True)).pack(side="left", padx=6)
        ttk.Button(toolbar, text="Delete", command=self._delete_profile).pack(side="left")
        ttk.Button(toolbar, text="Refresh", command=self.refresh).pack(side="right")

        location = "Demo workspace" if demo else "SBSE storage"
        self.location_label = ttk.Label(root, text=f"{location}: {demo or manager.root}", style="Muted.TLabel",
                                       wraplength=820, padding=(16, 0, 16, 6))
        self.location_label.grid(row=2, column=0, sticky="ew")
        if self.game_attached:
            controls = ttk.Frame(root, padding=(16, 0, 16, 6))
            controls.grid(row=3, column=0, sticky="ew")
            ttk.Label(controls, text="External companion · F10 returns to the game", style="Muted.TLabel").pack(side="left")
            ttk.Button(controls, text="Exit SBSE", command=companion_exit).pack(side="right")
            ttk.Button(controls, text="Return to Slotbound", command=companion_return).pack(side="right", padx=6)
        self.tabs = ttk.Notebook(root)
        self.tabs.grid(row=4, column=0, sticky="nsew", padx=16, pady=(0, 4))
        self._mods_page()
        self._plan_page()
        self._recovery_page()
        self._backup_page()
        self.message = tk.StringVar(value="Ready · Local packages only")
        self.status_label = ttk.Label(root, textvariable=self.message, style="Muted.TLabel",
                                     padding=(16, 4, 16, 6), wraplength=820)
        self.status_label.grid(row=5, column=0, sticky="ew")
        root.bind("<Configure>", self._resize_labels, add="+")
        self.refresh()

    def _resize_labels(self, event):
        if event.widget is self.root and event.width > 100:
            width = max(100, event.width - 36)
            self.location_label.configure(wraplength=width)
            self.status_label.configure(wraplength=width)

    def _theme(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=FG, font=("Segoe UI", 10))
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("Heading.TLabel", font=("Segoe UI", 15, "bold"))
        style.configure("Brand.TLabel", foreground=ACCENT, font=("Segoe UI", 24, "bold"))
        style.configure("Safety.TLabel", foreground="#ffcc83", font=("Segoe UI", 10, "bold"))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("TButton", padding=(9, 4), background=PANEL, foreground=FG, borderwidth=1)
        style.map("TButton", background=[("active", "#344c60"), ("disabled", BG)],
                  foreground=[("disabled", MUTED)])
        style.configure("Primary.TButton", background="#22695e", foreground=FG, font=("Segoe UI", 10, "bold"))
        style.map("Primary.TButton", background=[("active", "#2e8375"), ("disabled", PANEL)])
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(10, 8), background=PANEL)
        style.map("TNotebook.Tab", background=[("selected", "#304558")],
                  foreground=[("selected", ACCENT)])
        line_height = font.Font(root=self.root, family="Segoe UI", size=10).metrics("linespace")
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG,
                        rowheight=max(26, line_height + 8), borderwidth=0)
        style.map("Treeview", background=[("selected", "#2c5d61")],
                  foreground=[("selected", FG)])
        style.configure("Treeview.Heading", background="#26384a", foreground=FG,
                        padding=5, font=("Segoe UI", 10, "bold"))
        style.configure("TCombobox", fieldbackground=PANEL, foreground=FG, arrowcolor=FG)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL)],
                  foreground=[("readonly", FG)], selectbackground=[("readonly", PANEL)],
                  selectforeground=[("readonly", FG)])

    def _page(self, name: str):
        page = ttk.Frame(self.tabs, padding=10)
        page.columnconfigure(0, weight=1)
        self.tabs.add(page, text=name)
        return page

    @staticmethod
    def _buttons(parent, items, *, row):
        bar = ttk.Frame(parent)
        bar.grid(row=row, column=0, sticky="ew", pady=(0, 6))
        for title, action in items:
            ttk.Button(bar, text=title, command=action).pack(side="left", padx=(0, 7))
        return bar

    @staticmethod
    def _tree(parent, columns, *, row, height=4, weight=3):
        frame = ttk.Frame(parent)
        parent.rowconfigure(row, weight=weight, minsize=70)
        frame.grid(row=row, column=0, sticky="nsew", pady=(0, 6))
        tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings",
                            selectmode="browse", height=height)
        ys = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        xs = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        for key, title, width in columns:
            tree.heading(key, text=title)
            tree.column(key, width=width, minwidth=45)
        return tree

    @staticmethod
    def _text(parent, *, row, height=3, weight=2):
        frame = ttk.Frame(parent)
        parent.rowconfigure(row, weight=weight, minsize=60)
        frame.grid(row=row, column=0, sticky="nsew")
        widget = tk.Text(frame, height=height, wrap="word", bg=PANEL, fg=FG,
                         insertbackground=ACCENT, font=("Consolas", 10),
                         relief="flat", padx=10, pady=8, state="disabled")
        scroll = ttk.Scrollbar(frame, command=widget.yview)
        widget.configure(yscrollcommand=scroll.set)
        widget.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        return widget

    @staticmethod
    def _write(widget, value):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")

    @staticmethod
    def _fill(tree, rows):
        selected = tree.selection()
        tree.delete(*tree.get_children())
        for ident, values in rows:
            tree.insert("", "end", iid=ident, values=values)
        if selected and tree.exists(selected[0]):
            tree.selection_set(selected[0])
        elif tree.get_children():
            tree.selection_set(tree.get_children()[0])

    def _mods_page(self):
        page = self._page("Mods")
        self._buttons(page, [("Install ZIP", lambda: self._install(False)),
                             ("Update ZIP", lambda: self._install(True)),
                             ("Uninstall", self._uninstall),
                             ("Enable", lambda: self._request(True)),
                             ("Disable", lambda: self._request(False))], row=0)
        ttk.Label(page, text="Enable mods for this profile. Required dependencies are included automatically.",
                  style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(0, 6))
        self.mods = self._tree(page, [("order", "Order", 70), ("name", "Mod", 250),
                                     ("version", "Version", 100), ("state", "Profile status", 150),
                                     ("id", "Package ID", 260)], row=2)
        self.mods.bind("<<TreeviewSelect>>", lambda _event: self._details())
        self._buttons(page, [("Settings", self._edit_settings), ("Edit JSON (advanced)", self._set_config),
                             ("Remove key", self._unset_config)], row=3)
        self.details = self._text(page, row=4)

    def _plan_page(self):
        page = self._page("Compatibility")
        self._buttons(page, [("Scan Steam installation", self._scan),
                             ("Choose Steam manifest", self._choose_manifest)], row=0)
        ttk.Label(page, text="A matching build is not runtime authorization.", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(0, 6))
        self.plan_text = self._text(page, row=2, height=4, weight=1)

    def _recovery_page(self):
        page = self._page("Recovery")
        self._buttons(page, [("Restore selected version", self._restore),
                             ("Recover interrupted transaction", self._recover)], row=0)
        ttk.Label(page, text="Updates and removals retain previous package copies.",
                  style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(0, 6))
        self.history = self._tree(page, [("id", "Package ID", 250), ("version", "Version", 110),
                                        ("snapshot", "Retained snapshot", 510)], row=2)
        self.recovery_text = self._text(page, row=3)

    def _backup_page(self):
        page = self._page("Backups")
        buttons = self._buttons(page, [("Create backup", self._backup), ("Verify snapshot", self._verify),
                             ("Export to new folder", self._export)], row=0)
        if self.game_attached:
            buttons.winfo_children()[0].configure(state="disabled")
        backup_hint = ("Close Slotbound and use the standalone manager to create backups; verified exports remain available."
                       if self.game_attached else
                       "Backups require an explicit save location and a closed game. Export never overwrites live saves.")
        ttk.Label(page, text=backup_hint,
                  wraplength=800, style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(0, 6))
        self.backups = self._tree(page, [("created", "Created (UTC)", 245), ("files", "Files", 280),
                                        ("snapshot", "Snapshot ID", 285)], row=2)
        self.backup_text = self._text(page, row=3)

    def refresh(self):
        try:
            self.data = self.manager.snapshot()
        except ERRORS as exc:
            messagebox.showerror("Refresh failed", str(exc), parent=self.root)
            return
        d = self.data
        self.profile["values"] = d["profiles"]
        self.profile.set(d["active_profile"] or "")
        self._fill(self.mods, [(m["id"], (m["order"] or "—", m["name"], m["version"],
                                        {"Requested": "Enabled (requested)", "Dependency": "Required dependency"}.get(m["status"], m["status"]), m["id"])) for m in d["mods"]])
        self._details()
        plan, compat = d["plan"], d["compatibility"]
        order = "\n".join(f"{n:02d}  {mid}" for n, mid in enumerate(plan["load_order"], 1)) or "(none)"
        errors = "\n".join(plan["errors"]) or "(none)"
        sections = "\n".join(f"{k}: {v}" for k, v in d["errors"].items()) or "(none)"
        self._write(self.plan_text,
                    f"STEAM COMPATIBILITY\n{compat['status']} | Build {compat.get('build_id') or 'not verified'}\n"
                    f"{compat.get('reason', '')}\n\n"
                    f"PROFILE PLAN — {plan['status']}\n{order}\n\n"
                    f"Dependency and conflict warnings\n{errors}\n\n"
                    f"Storage warnings\n{sections}\n\nGame runtime allowed: false")
        self._fill(self.history, [(h["snapshot"], (h["id"], h["version"], h["snapshot"]))
                                  for h in d["history"]])
        self._write(self.recovery_text, pretty(d["transaction"]) + "\n" +
                    "\n".join(f"{k}: {d['errors'][k]}" for k in ("transaction", "history") if k in d["errors"]))
        self._fill(self.backups, [(b["snapshot"], (b["created_utc"], ", ".join(b["files"]), b["snapshot"]))
                                  for b in d["backups"]])
        self._write(self.backup_text, "Select a snapshot to verify or export. No live restore.\n" +
                    d["errors"].get("backups", ""))

    def _action(self, label, fn):
        self.message.set(label + "…")
        self.root.update_idletasks()
        try:
            result = fn()
        except ERRORS as exc:
            self.message.set(label + " failed")
            messagebox.showerror(label, str(exc), parent=self.root)
            self.refresh()
            return None
        self.refresh()
        self.message.set(label + " complete" + (f" · {result.get('status')}" if isinstance(result, dict) else ""))
        return result

    def _selected(self, tree):
        selected = tree.selection()
        if not selected:
            messagebox.showinfo("Selection required", "Select an entry first.", parent=self.root)
            return None
        return selected[0]

    def _row(self):
        selected = self.mods.selection()
        return next((m for m in self.data.get("mods", []) if selected and m["id"] == selected[0]), None)

    def _details(self):
        row = self._row()
        if row is None:
            self._write(self.details, self.data.get("errors", {}).get("packages", "No packages selected."))
            return
        if not row["installed"]:
            self._write(self.details, f"{row['id']}\nMissing package. Disable it or reinstall its ZIP.")
            return
        manifest = row["manifest"]
        requires = ", ".join(f"{key} {value}" for key, value in manifest["requires"].items()) or "None"
        self._write(self.details, f"{row['name']}  ·  v{row['version']}\n"
                    f"{manifest['description']}\n\n"
                    f"Author: {manifest['author']}\nPackage: {row['id']}\n"
                    f"Dependencies: {requires}\n"
                    f"Settings overrides: {pretty(row['config'])}\n\n"
                    f"Technical manifest:\n{pretty(manifest)}")

    def _active(self):
        return self.data.get("active_profile")

    def _switch(self, _event):
        name = self.profile.get()
        if name and name != self._active():
            self._action("Switch profile", lambda: self.manager.select_profile(name))

    def _new_profile(self, copy=False):
        name = simpledialog.askstring("Profile", "New profile ID (lowercase, no spaces):", parent=self.root)
        if name:
            source = self._active() if copy else None
            self._action("Create profile", lambda: self.manager.create_profile(name, copy_from=source))

    def _delete_profile(self):
        name = simpledialog.askstring("Delete profile", "Enter an inactive profile ID:", parent=self.root)
        if name and messagebox.askyesno("Delete profile", f"Delete profile {name!r} and its settings?", parent=self.root):
            self._action("Delete profile", lambda: self.manager.delete_profile(name))

    def _install(self, update):
        archive = filedialog.askopenfilename(parent=self.root, title="Choose a local SBSE ZIP package",
                                             initialdir=self.demo / "archives" if self.demo else None,
                                             filetypes=[("ZIP packages", "*.zip")])
        if archive:
            self._action("Update package" if update else "Install package",
                         lambda: self.manager.install(Path(archive), update=update))

    def _uninstall(self):
        row = self._row()
        if row and row["installed"] and messagebox.askyesno(
                "Uninstall package", f"Retain and remove {row['id']}? Existing profile requests will be kept.",
                parent=self.root):
            self._action("Uninstall package", lambda: self.manager.uninstall(row["id"]))

    def _request(self, enabled):
        row, active = self._row(), self._active()
        if row and active:
            self._action("Request package" if enabled else "Unrequest package",
                         lambda: self.manager.request(row["id"], enabled, active))

    def _edit_settings(self):
        row, active = self._row(), self._active()
        if not row or not row["installed"] or not active:
            return
        if not row["settings"]:
            messagebox.showinfo("Mod settings", "This mod declares no settings. Raw JSON remains available.", parent=self.root)
            return
        from .settings_dialog import SettingsDialog
        dialog = SettingsDialog(self.root, row, active,
            lambda overrides, expected: self.manager.save_settings(row["id"], active,
                version=row["version"], schema=row["manifest"]["settings"],
                expected=expected, overrides=overrides),
            background=BG)
        self.root.wait_window(dialog.window)
        if dialog.saved:
            self.settings_saved()

    def settings_saved(self):
        self.refresh()
        self.message.set("Settings saved · Applies on next launch")

    def _set_config(self):
        row, active = self._row(), self._active()
        if row and row["installed"] and active:
            key = simpledialog.askstring("Configuration key", "Enter a configuration key:", parent=self.root)
            if not key:
                return
            initial = pretty(row["config"][key]) if key in row["config"] else '"value"'
            value = simpledialog.askstring("JSON value", "Enter a JSON value (strings need quotes):",
                                           initialvalue=initial, parent=self.root)
            if value is not None:
                self._action("Set configuration", lambda: self.manager.set_config(row["id"], key, value, active))

    def _unset_config(self):
        row, active = self._row(), self._active()
        if row and active:
            key = simpledialog.askstring("Remove setting", "Enter the configuration key to remove:", parent=self.root)
            if key:
                self._action("Remove configuration", lambda: self.manager.unset_config(row["id"], key, active))

    def _scan(self):
        self._action("Compatibility scan", self.manager.scan)

    def _choose_manifest(self):
        path = filedialog.askopenfilename(parent=self.root, title="Select Slotbound Steam appmanifest",
                                           filetypes=[("Steam manifest", "*.acf")])
        if path:
            self._action("Compatibility scan", lambda: self.manager.scan(Path(path)))

    def _restore(self):
        sid = self._selected(self.history)
        if sid and messagebox.askyesno("Restore version", "Restore the selected retained package version? "
                                       "The existing version, if any, will be retained.", parent=self.root):
            self._action("Restore package", lambda: self.manager.restore(sid))

    def _recover(self):
        if messagebox.askyesno("Recover transaction", "Apply the assessed recovery procedure? "
                               "An ambiguous transaction or existing lock will be refused.", parent=self.root):
            self._action("Transaction recovery", self.manager.recover)

    def _backup(self):
        if self.game_attached:
            messagebox.showinfo("Game running", "Close Slotbound and use the standalone manager for backups.", parent=self.root)
            return
        path = filedialog.askdirectory(parent=self.root, title="Choose save source",
                                       initialdir=self.demo / "synthetic-saves" if self.demo else None)
        if path and messagebox.askyesno("Confirm game closed", "Confirm Slotbound is closed and the selected "
                                        "directory is the intended save source. Create a verified copy?",
                                        parent=self.root):
            self._action("Create save backup", lambda: self.manager.backup(Path(path), confirm_closed=True))

    def _verify(self):
        sid = self._selected(self.backups)
        if sid:
            result = self._action("Verify snapshot", lambda: self.manager.verify_backup(sid))
            if result:
                self._write(self.backup_text, pretty(result))

    def _export(self):
        sid = self._selected(self.backups)
        if not sid:
            return
        parent = filedialog.askdirectory(parent=self.root, title="Choose parent of NEW export folder",
                                          initialdir=self.demo if self.demo else None)
        if not parent:
            return
        name = simpledialog.askstring("New export folder", "Unused folder name:", initialvalue="save-export",
                                      parent=self.root)
        if not name:
            return
        # Never accept a path or traversal when a folder name is requested.
        if name in (".", "..") or not name.strip() or any(c in name for c in '/\\:\x00'):
            messagebox.showerror("Invalid name", "Enter a single folder name.", parent=self.root)
            return
        result = self._action("Export verified snapshot", lambda: self.manager.export_backup(sid, Path(parent) / name))
        if result:
            self._write(self.backup_text, pretty(result))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="Create a fresh temporary synthetic workspace")
    mode.add_argument("--state-dir", type=Path, help="Explicit dedicated SBSE storage directory")
    parser.add_argument("--snapshot", action="store_true", help="Print the model without opening a window")
    args = parser.parse_args()
    try:
        manager, demo = create_demo() if args.demo else (Manager(args.state_dir), None)
        if demo:
            print(f"Isolated demo workspace: {demo}", file=sys.stderr)
        if args.snapshot:
            print(pretty(manager.snapshot()))
            return 0
        root = tk.Tk()
        ManagerWindow(root, manager, demo)
        root.mainloop()
        return 0
    except (*ERRORS, tk.TclError) as exc:
        print(f"SBSE manager: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
