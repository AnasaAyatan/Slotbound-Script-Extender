"""First game-attached external SBSE menu; no game code or files are modified."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from src.compatibility import check, live
from .controller import ERRORS, Manager, create_demo
from .window_follow import WindowPolicy
from .win_window import WindowsWindow, enable_dpi_awareness

POLL_MS = 40


class Companion:
    def __init__(self, root, api, manager, demo, *, view=None):
        from .app import ManagerWindow
        self.root, self.api = root, api
        self.policy = WindowPolicy()
        self.game_hwnd = None
        self.stopped = False
        self.pending = None
        self.error = None
        root.withdraw()
        self.view = view or ManagerWindow(root, manager, demo,
                                  companion_return=self.return_to_game,
                                  companion_exit=self.stop)
        root.title("SBSE | Slotbound-attached Mods menu")
        root.protocol("WM_DELETE_WINDOW", self.stop)
        self.pending = root.after(POLL_MS, self.poll)

    def hide(self):
        self.root.attributes("-topmost", False)
        self.root.withdraw()

    def return_to_game(self, _event=None):
        if self.policy.visible:
            self.api.return_to_game(self.game_hwnd)
            self.policy.close()
            self.hide()
        return "break"

    def stop(self):
        if self.stopped:
            return
        self.stopped = True
        if self.pending is not None:
            self.root.after_cancel(self.pending)
        self.root.destroy()

    def poll(self):
        self.pending = None
        if self.stopped:
            return
        try:
            alive = self.api.alive()
            focus, hwnd = self.api.foreground() if alive else ("other", None)
            if focus == "game":
                self.game_hwnd = hwnd
            elif focus == "companion" and not self.api.is_companion_root(hwnd, self.root.winfo_id()):
                focus = "dialog"
            client = self.api.game_client(self.game_hwnd) if alive else None
            decision = self.policy.update(alive=alive, focus=focus, client=client,
                                          f10_down=self.api.f10_down(focus, hwnd) if focus in ("game", "companion") and client else False)
            if decision.action == "exit":
                print("Slotbound exited. SBSE companion closed.", flush=True)
                self.stop()
                return
            if decision.action in ("hide", "return"):
                if decision.action == "return":
                    self.api.return_to_game(self.game_hwnd)
                self.hide()
            elif decision.action == "show":
                # Re-check in case focus switched between the key sample and Show.
                current = self.api.foreground()
                if current != ("game", self.game_hwnd):
                    self.policy.close()
                else:
                    self.view.refresh()
                    # Refresh may involve files/dialogs. Don't show if focus changed.
                    if self.api.foreground() != ("game", self.game_hwnd) or not self.api.game_client(self.game_hwnd):
                        self.policy.close()
                    else:
                        self.root.deiconify()
                        self.root.attributes("-topmost", True)
                        self.root.update_idletasks()
                        self.api.position_own_window(self.root.winfo_id(), decision.rect)
            elif decision.action == "move":
                self.api.position_own_window(self.root.winfo_id(), decision.rect)
        except Exception as exc:
            self.error = str(exc)
            print("SBSE companion stopped safely: " + self.error, file=sys.stderr, flush=True)
            self.stop()
            return
        self.pending = self.root.after(POLL_MS, self.poll)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="Isolated inert sample packages and saves")
    mode.add_argument("--state-dir", type=Path, help="Explicit dedicated SBSE state directory")
    parser.add_argument("--manifest", type=Path, help="Explicit Slotbound Steam appmanifest")
    args = parser.parse_args()
    if os.name != "nt":
        print("The game-attached companion requires Windows.", file=sys.stderr)
        return 2
    import tkinter as tk
    api = None
    root = None
    try:
        found = [args.manifest] if args.manifest else check.discover_manifests(check.registered_steam_roots())
        if len(found) != 1:
            raise ValueError("No unique Steam manifest found; use --manifest")
        report = live.inspect_live(found[0])
        if report["status"] != "live_baseline_match" or report.get("runtime_allowed") is not False:
            raise ValueError("Live compatibility check refused attachment: " + report["reason"])
        enable_dpi_awareness()
        api = WindowsWindow(report["process"])
        manager, demo = create_demo() if args.demo else (Manager(args.state_dir), None)
        manager.compatibility = report["compatibility"]
        root = tk.Tk()
        companion = Companion(root, api, manager, demo)
        if demo:
            print(f"Isolated demo workspace: {demo}", flush=True)
        print("SBSE attached to verified Slotbound window only. Focus the game and press F10. "
              "Use Return to Slotbound or F10 to hide, Exit SBSE to quit. "
              "Gameplay execution remains disabled. Use windowed/borderless mode.", flush=True)
        root.mainloop()
        return 2 if companion.error else 0
    except (*ERRORS, tk.TclError, KeyError) as exc:
        print(f"SBSE companion: {exc}", file=sys.stderr)
        return 2
    finally:
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass
        if api is not None:
            api.close()


if __name__ == "__main__":
    sys.exit(main())
