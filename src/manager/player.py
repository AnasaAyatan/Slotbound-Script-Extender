"""SBSE Companion. User-approved Lua panels in an external process."""
from __future__ import annotations

import sys
import os
import json
import time
import subprocess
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
        self.retail = None
        self.autoload = None
        self.retail_rows = {}
        self.retail_last_refresh = 0
        self.page_index = 0
        self.last_cards = None
        self.last_labels = []
        super().__init__(root, manager)
        root.title("SBSE  |  Slotbound Mod Manager")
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
        self.native_page = game
        source_launcher = (Path(__file__).resolve().parents[2] / "tools/Test-SBSERetail.ps1").is_file()
        if source_launcher:
            from .retail_runs import RetailRuns
            self.retail = RetailRuns(self.manager.root)
            from .steam_autoload import SteamAutoload
            self.autoload = SteamAutoload(self.manager.root)
            self.tabs.tab(self.home,text="Companion")
            self.tabs.tab(game, text="Advanced sessions")
            self.connection.configure(text="Native mods: launch from Steam and press F10.")
            self.link.configure(text="Connect external F10")
            ttk.Label(game, text="Managed & isolated sessions", style="Heading.TLabel").grid(
                row=0, column=0, sticky="w", pady=(2, 6))
            ttk.Label(game, text="Optional troubleshooting and isolated testing. Disable Steam auto-load first. "
                "Normal sessions block effects; isolated effects require an approved offline disposable profile.",
                style="Muted.TLabel", wraplength=780, justify="left").grid(row=1, column=0, sticky="w", pady=(0,8))
            self._buttons(game, [("Managed launch", self.launch_retail),
                                 ("Isolated observation", lambda: self.launch_retail(isolate=True)),
                                 ("Isolated effects", lambda: self.launch_retail(isolate=True,effects=True)),
                                 ("Export sbse.lua", self.export_profile)], row=2)
            self._buttons(game, [("Refresh history", self.refresh_retail)], row=3)
            self.retail_status = ttk.Label(game, text="No managed retail session", style="Muted.TLabel", wraplength=780)
            self.retail_status.grid(row=4, column=0, sticky="w", pady=(4,6))
            self.retail_tree = self._tree(game, [("date","Started (local)",150),("profile","Profile",125),
                ("mode","Mode",105),("status","Session",200),("spins","Spins",65),("waves","Waves",65)], row=5, height=4)
            self.retail_tree.bind("<<TreeviewSelect>>", lambda event: self.show_retail())
            self._buttons(game, [("Copy receipt", self.copy_retail_receipt),
                                 ("Open session folder", self.open_retail_folder),
                                 ("Recover loader", self.recover_retail_loader)], row=6)
            self.retail_details = self._text(game, row=7, height=5)
            self.refresh_retail()
            auto = self._page("Play")
            self.play_page = auto
            ttk.Label(auto, text="Play Slotbound", style="Heading.TLabel").grid(
                row=0, column=0, sticky="w", pady=(2, 4))
            ttk.Label(auto, text="1. Choose your profile and mods.  2. Enable Steam loading.  3. Launch in Steam and press F10.",
                style="Muted.TLabel", wraplength=780, justify="left").grid(row=1,column=0,sticky="w",pady=(0,10))
            ttk.Label(auto, text="Built-in mods", style="Heading.TLabel").grid(row=2,column=0,sticky="w")
            self._buttons(auto, [("Field provisions", self.add_field_kit), ("Run metrics", self.add_metrics),
                ("Quartermaster", self.add_quartermaster), ("Add cheat menu", self.add_cheats)], row=3)
            ttk.Label(auto, text="Steam auto-load", style="Heading.TLabel").grid(row=4,column=0,sticky="w",pady=(8,2))
            controls = self._buttons(auto, [("Enable / update", self.enable_autoload),
                ("Enable offline cheats", lambda: self.enable_autoload(direct=True)),
                ("Disable / recover", self.disable_autoload), ("Refresh", self.refresh_autoload)], row=5)
            controls.winfo_children()[0].configure(style="Primary.TButton")
            self.auto_status = ttk.Label(auto,text="",style="Heading.TLabel",wraplength=780)
            self.auto_status.grid(row=6,column=0,sticky="w",pady=(5,4))
            self.auto_detail = self._text(auto,row=7,height=5)
            ttk.Label(auto,text="Offline cheats modify normal saves. Use Steam Offline Mode, disconnected, local/unranked only. "
                "SBSE cannot verify online status. Close Slotbound before updating or disabling the loader.",
                style="Safety.TLabel",wraplength=780,justify="left").grid(row=8,column=0,sticky="w",pady=(6,0))
            self.refresh_autoload()
            # Put routine actions first; diagnostic and recovery screens stay available.
            self.tabs.insert(0, auto)
            self.tabs.insert(1, self.mods.master.master)
            self.tabs.insert(2, game)
            self.tabs.insert(3, self.home)
            self.tabs.select(auto)
        else:
            ttk.Label(game, text="Export a game profile", style="Heading.TLabel").grid(
                row=0, column=0, sticky="w", pady=(12, 8))
            ttk.Label(game, text="Requires a compatible Slotbound Lua add-on host or an integrated developer build. "
                "Select trusted packages and export the reviewed profile.", wraplength=740, justify="left"
                ).grid(row=1, column=0, sticky="w", pady=12)
            self._buttons(game, [("Add Field provisions", self.add_field_kit),
                                 ("Export sbse.lua", self.export_profile)], row=2)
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
        if self.retail and self.retail.running():
            current = self.retail_rows.get(self.retail.current, {})
            verified = current.get("status") == "Native Lua running"
            self.badge.configure(text="RETAIL / " + ("LUA ON" if verified else "STARTING"),
                                 foreground=ACCENT if verified else MUTED)
            self.link.configure(state="disabled")
            return
        if not self.companion:
            self.link.configure(state="normal")
        self.badge.configure(text=("F10 CONNECTED" if self.companion else "DESKTOP") +
                             ("  /  LUA ON" if self.session else "  /  LUA OFF"),
                             foreground=ACCENT if self.session else MUTED)

    def settings_saved(self):
        if self.session:
            self.end_session()
        super().settings_saved()

    def _action(self, label, fn):
        if self.session:
            self.end_session()
        return super()._action(label, fn)

    def starters(self):
        self._action("Add starter mods", lambda: panels.add_starters(self.manager))

    def add_field_kit(self):
        self._action("Add Field provisions", lambda: game_export.add_starter(self.manager))

    def add_metrics(self):
        self._action("Add Run metrics", lambda: game_export.add_metrics(self.manager))

    def add_quartermaster(self):
        self._action("Add Quartermaster", lambda: game_export.add_quartermaster(self.manager))

    def add_cheats(self):
        if messagebox.askyesno("Add optional cheat menu?",
                "This adds the SBSE Cheats mod to the active profile. In normal retail play "
                "its controls are blocked. Use Play / Enable offline cheats for normal offline saves, "
                "or an approved isolated effects session; activate explicitly in F10. Continue?",
                parent=self.root, default="no"):
            self._action("Add Cheat menu", lambda: game_export.add_cheats(self.manager))

    def refresh(self):
        super().refresh()
        if self.autoload and hasattr(self, "auto_status"):
            self.refresh_autoload()

    def refresh_autoload(self):
        try:
            result = self.autoload.status()
            active = self.data.get("active_profile") or "(none)"
            selected = len(self.data.get("plan", {}).get("load_order", []))
            self.auto_status.configure(text=result["status"])
            prefix = f"Current profile: {active}  |  Planned mods: {selected}\n"
            if "profile" in result:
                packages = "\n".join(f"{p['id']}  {p['version']}" for p in result.get("packages", []))
                detail = (f"Approved profile: {result['profile']}\nBuild: {result['build_id']}\n"
                          f"{result.get('latest', '')}\n\n{packages}\n\n"
                          f"Mods folder: {result['target']}\nGame: {result['game']}")
                if active != result["profile"]:
                    detail = "Profile differs from the approved Steam snapshot. Enable / update before playing.\n\n" + detail
                if result.get("effects_allowed"):
                    detail += (f"\nNormal saves: {result['direct_save_dir']}\n"
                               f"Verified backup: {result['save_backup']}\n"
                               "In F10 / Cheats, select Mode and press Enter twice to confirm offline/local play.")
            else:
                detail = "Add built-in mods here or install ZIPs under Mods. Then enable Steam loading."
            self._write(self.auto_detail, prefix + "\n" + detail)
        except (*ERRORS, tk.TclError) as exc:
            self.auto_status.configure(text="Auto-load status unavailable")
            self._write(self.auto_detail, str(exc))

    def enable_autoload(self, direct=False):
        try:
            if not self.autoload or os.name != "nt":
                raise ValueError("Steam auto-load requires Windows")
            if self.retail.running() or self.companion:
                raise ValueError("Close managed retail sessions and disconnect external F10 first")
            from tools.prepare_retail import review_profile
            chosen = self.manager.compatibility.get("manifest")
            report, _ = review_profile(self.manager.root, Path(chosen).absolute() if chosen else None)
            mods = "\n".join(f"{p['id']}  {p['version']}  {p['content_sha256'][:12]}" for p in report["packages"])
            save_dir = None
            if direct:
                if "sbse.cheats" not in [p["id"] for p in report["packages"]]:
                    raise ValueError("Add the cheat menu on Play and enable it in Mods first")
                appdata = Path(os.environ["APPDATA"]) if os.environ.get("APPDATA") else None
                candidates = [base / name for base in (appdata, appdata / "LOVE")
                              for name in ("Slotbound_full","Slotbound")
                              if (base / name / "save_fallback.dat").is_file()] if appdata else []
                if len(candidates)==1:
                    save_dir = str(candidates[0])
                else:
                    save_dir = filedialog.askdirectory(title="Select normal Slotbound save folder containing save_fallback.dat",
                        initialdir=str(appdata) if appdata else None,parent=self.root,mustexist=True)
                    if not save_dir:
                        return
                warning = (f"Normal save folder: {save_dir}\n\n"
                           "This experimental mode writes to your normal run and may autosave. "
                           "A checksum-verified backup of recognized save files will be created now. "
                           "Use Steam Offline Mode, disconnected, local/unranked play only. SBSE cannot verify offline status "
                           "or guarantee Steam Cloud, achievements, or leaderboard isolation. "
                           "No item effects; cheats start OFF each launch and require explicit F10 confirmation.")
            else:
                warning = "Effects remain blocked. Disable here to remove the exact owned DLL and snapshot."
            if not messagebox.askyesno("Enable direct local cheats?" if direct else "Enable persistent Steam loader?",
                    f"Approve profile: {report['profile']}\n\n{mods}\n\n"
                    "Close Slotbound and keep it closed during setup. This installs the pinned Lovely DLL "
                    "and a reviewed profile into Lovely's default mod folder. It will load this snapshot "
                    "on future Steam launches, even with SBSE closed. Only trust the listed scripts. "
                    + warning, parent=self.root,default="no"):
                return
            if self.session:
                self.end_session()
            self.message.set("Installing reviewed Steam auto-load snapshot…")
            self.root.update_idletasks()
            self.autoload.enable(report,direct_save_dir=save_dir,confirm_local=direct)
            self.message.set("Local cheats installed. Launch through Steam Offline Mode; use F10 / Cheats."
                             if direct else "Steam auto-load installed. Launch Slotbound normally and press F10.")
        except (*ERRORS, subprocess.SubprocessError, tk.TclError) as exc:
            messagebox.showerror("Steam auto-load not installed",str(exc),parent=self.root)
        finally:
            if self.autoload:
                self.refresh_autoload()

    def disable_autoload(self):
        if not messagebox.askyesno("Disable Steam auto-load?",
                "Close Slotbound. Remove only SBSE's owned loader and approved snapshot? "
                "Your installed mods, profiles, saves and other loaders are not deleted.",
                parent=self.root,default="no"):
            return
        try:
            self.autoload.disable()
            self.message.set("Steam auto-load disabled. Temporary launches are available again.")
        except (*ERRORS, subprocess.SubprocessError, tk.TclError) as exc:
            messagebox.showerror("Disable / recovery needs attention",str(exc),parent=self.root)
        finally:
            self.refresh_autoload()

    def launch_retail(self, isolate=False, effects=False):
        try:
            if not self.retail or os.name != "nt":
                raise ValueError("Retail launcher requires the Windows retail-enabled manager")
            if self.retail.running():
                raise ValueError("A managed retail session is already running")
            if self.autoload.status()["status"] != "Not installed":
                raise ValueError("Disable Steam auto-load first to use a temporary or isolated launch")
            if self.companion:
                raise ValueError("Disconnect the external F10 companion before launching the native menu")
            from tools.prepare_retail import review_profile
            # The explicit manifest chosen in Compatibility & load order is
            # respected; otherwise discover the unique reviewed installation.
            chosen = self.manager.compatibility.get("manifest")
            report, _ = review_profile(self.manager.root, Path(chosen) if chosen else None)
            mods = "\n".join(f"{p['id']}  {p['version']}  {p['content_sha256'][:12]}"
                             for p in report["packages"])
            save_dir = lovely_zip = proof_id = None
            initial_save=os.environ.get("APPDATA")
            if effects:
                selected=self.selected_retail()
                if not selected:
                    raise ValueError("Select a completed isolated observation in session history first")
                proof_id=selected["run_id"]
                _,proof=self.retail.proof(proof_id)
                initial_save=proof["save_dir"]
            if isolate:
                save_dir = filedialog.askdirectory(title="Select actual stock save folder containing save_fallback.dat",
                    initialdir=initial_save, parent=self.root, mustexist=True)
                if not save_dir:
                    return
                if not (Path(save_dir) / "save_fallback.dat").is_file():
                    raise ValueError("Select the stock directory containing save_fallback.dat")
                if not self.retail.cached_archive():
                    lovely_zip = filedialog.askopenfilename(title="Select the pinned Lovely v0.10.0 ZIP from a previous launch",
                        filetypes=[("ZIP archive","*.zip")], parent=self.root)
                    if not lovely_zip:
                        return
            warning = ("Confirm Steam is already in Offline Mode and network access is disconnected. "
                       "This creates an experimental fresh LÖVE save identity and backs up recognized saves. "
                       "It does not isolate direct OS or Steam API writes. No effects."
                       if isolate else "Normal Steam saves are used; back them up and use a disposable unranked run. "
                       "Effects are blocked.")
            if effects:
                warning=warning.replace("No effects.","Experimental item effects may be enabled inside F10 only; "
                    "the selected prior observation proof must match the same stock save and installation.")
            if not messagebox.askyesno("Launch reviewed retail profile?",
                    f"Profile: {report['profile']}\n\n{mods}\n\nOnly run trusted Lua; not a security sandbox. "
                    + warning + " Close Slotbound first. The launcher keeps running if this manager closes; quit the game normally.",
                    parent=self.root, default="no"):
                return
            if self.session:
                self.end_session()
            run_id = self.retail.start(report, state=self.manager.root, isolate=isolate,
                              confirm_offline=isolate, save_dir=save_dir, lovely_zip=lovely_zip,
                              enable_effects=effects, proof_id=proof_id)
            self.message.set("Retail launcher started. See native F10 and session history.")
            self.refresh_retail()
            if run_id in self.retail_rows:
                self.retail_tree.selection_set(run_id)
                self.show_retail()
            self.set_badge()
        except (*ERRORS, tk.TclError) as exc:
            messagebox.showerror("Cannot launch retail profile", str(exc), parent=self.root)

    def refresh_retail(self):
        if not self.retail:
            return
        from datetime import datetime
        try:
            self.retail.poll()
            rows = self.retail.history()
            selected = self.retail_tree.selection()
            wanted = selected[0] if selected else (self.retail.current or (rows[0]["run_id"] if rows else None))
            self.retail_rows = {row["run_id"]: row for row in rows}
            existing = set(self.retail_tree.get_children())
            for row in rows:
                mid = row["run_id"]
                stamp = row.get("created_utc", "")
                try:
                    stamp = datetime.fromisoformat(stamp).astimezone().strftime("%b %d %H:%M")
                except ValueError:
                    pass
                values = (stamp, row["profile"], "Effects trial" if row.get("effects_requested") else "Isolated" if row.get("isolated") else "Observation",
                          row["status"], row["spins"] if row["spins"] is not None else "—",
                          row["waves"] if row["waves"] is not None else "—")
                if mid in existing:
                    self.retail_tree.item(mid, values=values)
                    existing.remove(mid)
                else:
                    self.retail_tree.insert("", "end", iid=mid, values=values)
                self.retail_tree.move(mid,"","end")
            for mid in existing:
                self.retail_tree.delete(mid)
            if wanted in self.retail_rows:
                self.retail_tree.selection_set(wanted)
            current = self.retail_rows.get(self.retail.current, {})
            self.retail_status.configure(text=(f"Current: {current['status']} · {current['profile']}"
                if current else "Choose a profile, then launch. Session receipts are retained locally."))
            self.show_retail()
            self.set_badge()
        except (*ERRORS, tk.TclError) as exc:
            self.retail_status.configure(text="History: " + str(exc))

    def selected_retail(self):
        selection = self.retail_tree.selection()
        return self.retail_rows.get(selection[0]) if selection else None

    def show_retail(self):
        selected = self.selected_retail()
        if not selected:
            self._write(self.retail_details, "No session selected.")
            self._retail_detail_text = None
            return
        try:
            receipt = selected.get("receipt")
            text = (json.dumps(receipt, indent=2, ensure_ascii=False) if receipt else
                    "No receipt yet. Launcher log follows.")
            log = self.retail.log_tail(selected["run_id"])
            detail = text + ("\n\n--- Launcher log ---\n" + log if log else "")
            if detail != getattr(self, "_retail_detail_text", None):
                self._write(self.retail_details, detail)
                self._retail_detail_text = detail
        except ERRORS as exc:
            self._write(self.retail_details, str(exc))

    def copy_retail_receipt(self):
        selected = self.selected_retail()
        if selected and selected.get("receipt"):
            self.root.clipboard_clear()
            self.root.clipboard_append(json.dumps(selected["receipt"], indent=2, ensure_ascii=False))
            self.message.set("Copied session receipt.")
        else:
            self.message.set("No receipt available yet.")

    def open_retail_folder(self):
        selected = self.selected_retail()
        if selected and os.name == "nt":
            try:
                os.startfile(str(self.retail.path(selected["run_id"])))
            except ERRORS as exc:
                self.message.set(str(exc))

    def recover_retail_loader(self):
        row = self.selected_retail()
        if not row:
            self.message.set("Select an interrupted session with an ownership record.")
            return
        if not messagebox.askyesno("Recover interrupted launch?",
                "Close Slotbound first. SBSE will verify the selected session, game build, "
                "loader hash and timestamps under the launch mutex. Only the matching temporary "
                "loader can be removed; other files and saves remain untouched. Continue?",
                parent=self.root, default="no"):
            return
        try:
            self.message.set("Checking owned loader…")
            self.root.update_idletasks()
            self.retail.recover_loader(row["run_id"], confirmed=True)
            self.message.set("Interrupted session's temporary loader removed. Original receipt retained.")
            self.refresh_retail()
        except (*ERRORS, subprocess.SubprocessError) as exc:
            self.message.set("Loader recovery refused / unconfirmed")
            messagebox.showerror("Loader recovery", str(exc), parent=self.root)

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
            if self.retail and self.retail.running():
                raise ValueError("Native retail Lua is already running; do not start the external companion")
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
        if self.retail and self.retail.running():
            self.message.set("Native retail F10 is already managed by SBSE.")
            return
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
            # Also refuse an already-running native/modded game after the
            # desktop manager was closed/reopened during a managed launch.
            game = Path(report["compatibility"]["game_directory"])
            if any((game / name).exists() or (game / name).is_symlink()
                   for name in ("winmm.dll","version.dll")):
                raise ValueError("A game loader is present. Use native F10 instead of the external companion.")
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
        if self.retail and time.monotonic() - self.retail_last_refresh >= 1.5:
            self.retail_last_refresh = time.monotonic()
            if self.retail.process is not None or self.tabs.select() == str(self.native_page):
                self.refresh_retail()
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
