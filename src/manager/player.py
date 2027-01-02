"""SBSE Companion. User-approved Lua panels in an external process."""
from __future__ import annotations

import sys
import os
import subprocess
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from src.compatibility import check, live
from src.core.profiles import default_state_dir
from src.runtime import panels, game_export
from .app import ManagerWindow, ACCENT, FG, MUTED, PANEL
from .companion import Companion
from .controller import Manager, ERRORS
from .win_window import WindowsWindow, enable_dpi_awareness
from .window_follow import fit_panel


class Player(ManagerWindow):
    def __init__(self, root, manager):
        self.session = self.companion = self.api = self.hud = None
        self.page_index = 0
        self.last_cards = None
        self.last_labels = []
        super().__init__(root, manager)
        root.title("SBSE Companion  |  Slotbound Mod Manager")
        self.badge.configure(text="DESKTOP  /  LUA OFF")
        self.location_label.grid_remove()
        row = ttk.Frame(root, padding=(16, 0, 16, 6))
        row.grid(row=2, column=0, sticky="ew")
        self.connection = ttk.Label(row, text="Open Slotbound through Steam in windowed or borderless mode.",
                                    style="Muted.TLabel")
        self.connection.pack(side="left")
        self.link = ttk.Button(row, text="Connect F10", command=self.connect)
        self.link.pack(side="right")
        self.home = self._page("Live panels")
        self.tabs.insert(0, self.home)
        self.tabs.select(self.home)
        controls = self._buttons(self.home, [("Add starter mods", self.starters),
            ("Run selected mods", self.start_session), ("Stop Lua", self.end_session)], row=0)
        ttk.Style().configure("TCheckbutton", foreground=FG, background="#101722")
        self.show_hud = tk.BooleanVar(value=True)
        ttk.Checkbutton(controls, text="Show HUD", variable=self.show_hud).pack(side="right")
        self.guide = ttk.Label(self.home, style="Muted.TLabel", wraplength=765)
        self.guide.grid(row=1, column=0, sticky="w", pady=(0, 10))
        self.cards = tk.Frame(self.home, bg=PANEL)
        self.cards.grid(row=2, column=0, sticky="nsew")
        for col in (0, 1):
            self.cards.columnconfigure(col, weight=1, uniform="card")
        self.cards.rowconfigure(0, weight=1)
        self.home.rowconfigure(2, weight=2, minsize=134)
        nav = self._buttons(self.home, [("Previous", lambda: self.turn(-1)),
                                        ("Next", lambda: self.turn(1))], row=3)
        self.page_info = ttk.Label(nav, style="Muted.TLabel")
        self.page_info.pack(side="left", padx=8)
        self.log = self._text(self.home, row=4, height=3, weight=1)
        game = self._page("In-game Lua")
        ttk.Label(game, text="Export a game profile", style="Heading.TLabel").grid(
            row=0, column=0, sticky="w", pady=(12, 8))
        ttk.Label(game, text=(
            "Requires a compatible Slotbound Lua add-on host or an integrated developer build. "
            "The experimental retail launcher supports reviewed Steam build 27477013; gameplay effects are blocked by default.\n\n"
            "1. Start with an empty profile and add Field provisions, or request trusted mods under Mods.\n"
            "2. Export the profile into a new folder. Review the full list before accepting.\n"
            "3. Launch retail from a source checkout, or use sbse.lua with your cooperating host."
            ), wraplength=740, justify="left").grid(row=1, column=0, sticky="w", pady=12)
        actions = [("Add Field provisions", self.add_field_kit),
                   ("Export sbse.lua", self.export_profile)]
        if (Path(__file__).resolve().parents[2] / "tools/Test-SBSERetail.ps1").is_file():
            actions.append(("Launch retail profile", self.launch_retail))
        self._buttons(game, actions, row=2)
        ttk.Label(game, text="Only share exports without private settings. Host effects may autosave.",
                  style="Safety.TLabel").grid(row=3, column=0, sticky="w", pady=12)
        self.idle()
        root.after(200, self.pulse)

    def idle(self):
        self._log = None
        self.guide.configure(text="Add starter mods or install ZIPs under Mods. Request the ones you want, then run them.")
        self.draw([])
        self._write(self.log, "Only run Lua from authors you trust. Scripts run outside Slotbound.\n"
                    "Changes to packages and profiles stop the current session.")
        self.set_badge()

    def set_badge(self):
        self.badge.configure(text=("F10 CONNECTED" if self.companion else "DESKTOP") +
                             ("  /  LUA ON" if self.session else "  /  LUA OFF"),
                             foreground=ACCENT if self.session else MUTED)

    def _action(self, label, fn):
        if self.session:
            self.end_session()
        return super()._action(label, fn)

    def starters(self):
        self._action("Add starter mods", lambda: panels.add_starters(self.manager))

    def add_field_kit(self):
        self._action("Add Field provisions", lambda: game_export.add_starter(self.manager))

    def launch_retail(self):
        try:
            if os.name != "nt":
                raise ValueError("Retail launcher requires Windows")
            if self.companion:
                raise ValueError("Disconnect the external F10 companion before launching the native menu")
            from tools.prepare_retail import review_profile
            report, _ = review_profile(self.manager.root)
            mods = "\n".join(f"{p['id']}  {p['version']}  {p['content_sha256'][:12]}"
                             for p in report["packages"])
            if not messagebox.askyesno("Launch reviewed retail profile?",
                    f"Profile: {report['profile']}\n\n{mods}\n\n"
                    "Only run trusted Lua; this is not a security sandbox. "
                    "Normal Steam saves are used; back them up and use a disposable unranked run. "
                    "Effects are blocked. Close Slotbound first. A separate PowerShell window "
                    "will manage the loader and display the receipt.",
                    parent=self.root, default="no"):
                return
            if self.session:
                self.end_session()
            launcher = Path(__file__).resolve().parents[2] / "tools/Test-SBSERetail.ps1"
            subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "RemoteSigned",
                              "-File", str(launcher), "-Launch", "-ObserveGameplay", "-Profile",
                              "-ApprovalSha256", report["approval_sha256"], "-StateDir", str(self.manager.root),
                              "-Manifest", report["manifest"], "-PythonExe", sys.executable],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        except ERRORS as exc:
            messagebox.showerror("Cannot launch retail profile", str(exc), parent=self.root)

    def export_profile(self):
        try:
            report, _ = game_export.bundle(self.manager)
            lines = [f"{p['id']}   {p['version']}   /   {p['content_sha256'][:12]}" for p in report["packages"]]
            if not messagebox.askyesno("Export trusted game scripts?",
                    f"Profile  {report['profile']}\n\n" + "\n".join(lines) +
                    "\n\nExported scripts run in the host process on every modded launch. "
                    "Only export trusted code. The file includes local settings.",
                    parent=self.root, default="no"):
                return
            folder = filedialog.askdirectory(title="Choose a new export folder", parent=self.root,
                                             mustexist=True)
            if not folder:
                return
            result = game_export.write(self.manager, Path(folder) / "sbse.lua", report["sha256"])
            self.message.set("Exported " + result["output"])
        except ERRORS as exc:
            messagebox.showerror("Could not export", str(exc), parent=self.root)

    def start_session(self):
        try:
            review = panels.plan(self.manager)
            mods = "\n".join(f"{p['id']}  {p['version']}   /   {p['content_sha256'][:12]}"
                             for p in review["packages"])
            if len(review["packages"]) > 12:
                raise ValueError("Select up to 12 companion mods including dependencies.")
            if not messagebox.askyesno("Run trusted Lua mods?", f"Profile  {review['profile']}\n\n{mods}\n\n"
                    "These scripts run in a separate process on your computer. It is not a security sandbox. "
                    "Only continue if you trust every listed mod and dependency.", parent=self.root, default="no"):
                return
            self.end_session()
            self.session = panels.Session(self.manager, review["approval_sha256"], connected=bool(self.api))
            self.last_time = time.monotonic()
            self.page_index = 0
            self.set_badge()
            self.update_result(self.session.current)
            self.message.set("Lua running in the companion. F10 opens the manager after connection.")
        except ERRORS as exc:
            messagebox.showerror("Could not start mods", str(exc), parent=self.root)

    def end_session(self):
        if self.session:
            session, self.session = self.session, None
            try:
                session.stop()
            except ERRORS as exc:
                self.message.set(str(exc))
            else:
                self.message.set("Lua stopped.")
        if self.hud:
            self.hud.withdraw()
        self.idle()

    def update_result(self, result):
        self.draw(result["panels"])
        status = "    ".join(f"{mid}   {state}" for mid, state in result["plugins"])
        log = "\n".join([status, *result["messages"]])
        if log != getattr(self, "_log", None):
            self._write(self.log, log)
            self._log = log
        self.guide.configure(text="Use the buttons below to update your companion panels. The game keeps running.")

    def turn(self, delta):
        if self.session:
            rows = self.session.current["panels"]
            self.page_index = (self.page_index + delta) % max(1, (len(rows)+1)//2)
            self.draw(rows)

    def draw(self, rows):
        pages = max(1, (len(rows)+1)//2)
        self.page_index %= pages
        self.page_info.configure(text=f"Page {self.page_index + 1} of {pages}" if rows else "No active panels")
        visible = rows[2*self.page_index:2*self.page_index+2]
        layout = [(r["id"], r["title"], r["buttons"]) for r in visible]
        if self.last_cards != layout:
            for widget in self.cards.winfo_children():
                widget.destroy()
            self.last_cards, self.last_labels = layout, []
            if not visible:
                tk.Label(self.cards, text="Your Lua panels will appear here", font=("Segoe UI", 15),
                         fg=MUTED, bg=PANEL).grid(row=0, column=0, columnspan=2)
            for col, row in enumerate(visible):
                card = tk.Frame(self.cards, bg=PANEL, padx=12, pady=8)
                card.grid(row=0, column=col, sticky="nsew")
                tk.Label(card, text=row["title"][:36], fg=ACCENT, bg=PANEL,
                         font=("Segoe UI", 12, "bold")).pack(anchor="w")
                actions = tk.Frame(card, bg=PANEL)
                actions.pack(side="bottom", fill="x")
                value = tk.Label(card, fg=FG, bg=PANEL, font=("Segoe UI", 15), anchor="w",
                                 justify="left", wraplength=350)
                value.pack(anchor="w", fill="both", expand=True)
                self.last_labels.append(value)
                for i, label in enumerate(row["buttons"], 1):
                    ttk.Button(actions, text=label, width=min(13, max(6, len(label)+1)),
                        command=lambda mid=row["id"], index=i: self.action(mid, index)).pack(side="left", padx=(0, 4))
        for label, row in zip(self.last_labels, visible):
            label.configure(text=row["value"])

    def action(self, mid, index):
        if self.session:
            try:
                self.update_result(self.session.send("action", id=mid, index=index))
            except ERRORS as exc:
                self.end_session()
                self.message.set(str(exc))

    def connect(self):
        if self.companion:
            self.companion.return_to_game()
            return
        try:
            found = check.discover_manifests(check.registered_steam_roots())
            if len(found) != 1:
                raise ValueError("Expected one Steam installation of Slotbound.")
            report = live.inspect_live(found[0])
            if report["status"] != "live_baseline_match" or report["runtime_allowed"] is not False:
                raise ValueError("Open the supported game through Steam first.\n" + report["reason"])
            api = WindowsWindow(report["process"])
            if not messagebox.askokcancel("Connect to Slotbound",
                    "Focus Slotbound and press F10 to show or hide the manager. Use windowed or borderless mode "
                    "with a game area of at least 930 x 720. Closing the game also closes SBSE.", parent=self.root):
                api.close()
                return
            self.api = api
            if self.api.foreground()[0] == "game":
                _, hwnd = api.foreground()
                if hwnd and not fit_panel(api.game_client(hwnd)):
                    self.api.close()
                    self.api = None
                    raise ValueError("Enlarge the game window to at least 930 x 720 before connecting.")
            self.manager.compatibility = report["compatibility"]
            self.game_attached = True
            self.connection.configure(text="F10 toggles this window. Closing Slotbound ends your session.")
            self.link.configure(text="Return to Slotbound")
            self.companion = Companion(self.root, api, self.manager, None, view=self)
            self.root.after(12000, self._check_connection)
            self.set_badge()
        except ERRORS as exc:
            messagebox.showerror("Connection unavailable", str(exc), parent=self.root)

    def _check_connection(self):
        # Avoid leaving a hidden manager if the player cannot show it.
        if self.companion and not fit_panel(self.api.game_client(self.companion.game_hwnd)):
            self.root.after_cancel(self.companion.pending)
            self.api.close()
            self.companion = self.api = None
            self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)
            self.root.deiconify()
            self.root.attributes("-topmost", False)
            self.link.configure(text="Connect F10")
            self.game_attached = False
            self.connection.configure(text="Focus a 930 x 720 or larger game window within 12 seconds of connecting.")
            self.set_badge()

    def overlay(self, client, rows):
        if not client or not self.show_hud.get() or not rows:
            if self.hud:
                self.hud.withdraw()
            return
        if not self.hud:
            self.hud = tk.Toplevel(self.root)
            self.hud.withdraw()
            self.hud.overrideredirect(True)
            self.hud.attributes("-disabled", True, "-topmost", True, "-alpha", 0.90)
            self.hud_text = tk.Label(self.hud, fg=ACCENT, bg=PANEL, padx=12, pady=6,
                font=("Segoe UI", 10, "bold"), anchor="w", justify="left")
            self.hud_text.pack()
        visible = rows[2*self.page_index:2*self.page_index+2]
        self.hud_text.configure(text="\n".join(r["title"][:22]+"   "+r["value"][:32] for r in visible))
        self.hud.update_idletasks()
        x = client.left + client.width - self.hud.winfo_reqwidth() - 14
        self.hud.geometry(f"+{x}+{client.top+12}")
        if not self.hud.winfo_viewable():
            self.hud.deiconify()

    def pulse(self):
        if self.session:
            try:
                now = time.monotonic()
                elapsed, self.last_time = min(1.0, now - self.last_time), now
                client = None
                if self.api and self.api.alive():
                    focus, handle = self.api.foreground()
                    if focus == "game" and not self.companion.policy.visible:
                        client = self.api.game_client(handle)
                if not fit_panel(client):
                    client = None
                menu = not self.companion or self.companion.policy.visible
                result = self.session.send("tick", dt=elapsed, menu=menu, connected=bool(self.api),
                                           playing=bool(client))
                self.update_result(result)
                self.overlay(client, result["panels"])
            except (*ERRORS, tk.TclError) as exc:
                self.end_session()
                self.message.set(str(exc))
        self.root.after(250, self.pulse)


def main():
    enable_dpi_awareness()
    root = tk.Tk()
    view = None
    try:
        view = Player(root, Manager(default_state_dir()))
        root.mainloop()
    except (*ERRORS, tk.TclError) as exc:
        messagebox.showerror("SBSE", str(exc))
        return 2
    finally:
        if view and view.api:
            view.api.close()
        if view and view.session:
            view.session.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
