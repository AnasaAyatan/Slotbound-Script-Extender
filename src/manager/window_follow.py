"""Pure policy for a non-injected, foreground-scoped companion window."""
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
    left: int
    top: int
    width: int
    height: int


def fit_panel(client: Rect | None) -> Rect | None:
    # Use outer-window dimensions, with margin for the title bar and frame.
    if client is None or client.width < 930 or client.height < 720:
        return None
    width = min(1440, client.width - 24)
    height = min(920, client.height - 24)
    return Rect(client.left + (client.width - width) // 2,
                client.top + (client.height - height) // 2, width, height)


@dataclass(frozen=True)
class Decision:
    action: str = "idle"
    rect: Rect | None = None


class WindowPolicy:
    def __init__(self):
        self.visible = False
        self.armed = False
        self.panel = None

    def close(self) -> Decision:
        was_visible = self.visible
        self.visible = False
        self.armed = False
        self.panel = None
        return Decision("hide" if was_visible else "idle")

    def update(self, *, alive: bool, focus: str, client: Rect | None,
               f10_down: bool = False) -> Decision:
        if not alive:
            self.close()
            return Decision("exit")
        panel = fit_panel(client)
        if focus not in ("game", "companion", "dialog") or panel is None:
            return self.close()
        if focus in ("game", "companion"):
            pressed = f10_down and self.armed
            self.armed = not f10_down
            if pressed:
                if self.visible:
                    self.close()
                    return Decision("return" if focus == "companion" else "hide")
                if focus == "game":
                    self.visible = True
                    self.panel = panel
                    return Decision("show", panel)
        else:
            # Native dialogs and transient widgets are not hotkey targets.
            self.armed = False
        if self.visible and self.panel != panel:
            self.panel = panel
            return Decision("move", panel)
        return Decision()
