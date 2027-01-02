"""Typed, transactional settings editor for manifest-declared options."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from copy import deepcopy

from src.core.plugin_manifest import validate_setting
from .controller import ERRORS


class SettingsDialog:
    """Edit a detached draft. Cancel has no effect on the profile."""
    def __init__(self, parent, row, profile, save, *, background):
        self.schema = deepcopy(row["manifest"]["settings"])
        self.expected = {key: deepcopy(row["config"][key]) for key in self.schema if key in row["config"]}
        self.controls = {}
        self.saved = False
        window = self.window = tk.Toplevel(parent)
        window.title("Mod settings — " + row["name"])
        window.transient(parent)
        window.geometry("700x510")
        window.minsize(520, 350)
        window.configure(background=background)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(1, weight=1)
        header = ttk.Frame(window, padding=12)
        header.grid(row=0, column=0, sticky="ew")
        ttk.Label(header, text=row["name"], style="Heading.TLabel").pack(anchor="w")
        ttk.Label(header, text=f"Profile: {profile} · Version {row['version']} · Applies on next launch",
                  style="Muted.TLabel", wraplength=470).pack(anchor="w")
        frame = ttk.Frame(window, padding=(12, 0, 12, 0))
        frame.grid(row=1, column=0, sticky="nsew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        canvas = tk.Canvas(frame, background=background, highlightthickness=0)
        canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        canvas.configure(yscrollcommand=scroll.set)
        fields = ttk.Frame(canvas, padding=(0,0,8,0))
        content = canvas.create_window((0, 0), window=fields, anchor="nw")
        fields.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(content, width=e.width))
        fields.columnconfigure(0, weight=1)
        for i, setting in enumerate(row["settings"]):
            key = setting["key"]
            box = ttk.Frame(fields, padding=(8, 6))
            box.grid(row=i, column=0, sticky="ew", pady=(0,5))
            box.columnconfigure(0, weight=1)
            ttk.Label(box, text=setting["label"], wraplength=370).grid(row=0, column=0, sticky="w")
            default = tk.BooleanVar(window, value=setting["state"] == "default")
            ttk.Checkbutton(box, text="Use default", variable=default).grid(row=0, column=1, sticky="e")
            kind = setting["type"]
            value = tk.StringVar(window, value=str(setting["value"]).lower() if kind=="toggle" else str(setting["value"]))
            if kind == "toggle":
                control = ttk.Combobox(box, textvariable=value, values=("true","false"), state="readonly")
            elif kind == "choice":
                control = ttk.Combobox(box, textvariable=value, values=setting["options"], state="readonly")
            else:
                control = ttk.Spinbox(box, textvariable=value, from_=setting["min"], to=setting["max"],
                                      increment=setting["step"], width=16)
            control.grid(row=1, column=0, sticky="ew", padx=(0,8), pady=3)
            hint = f"Default: {setting['default']}"
            if kind=="slider":
                hint += f" · {setting['min']}–{setting['max']} · step {setting['step']}"
            if setting["state"]=="invalid":
                hint += " · Invalid saved value; correct or reset"
            ttk.Label(box, text=hint, style="Muted.TLabel", wraplength=380).grid(row=2, column=0, columnspan=2, sticky="w")
            normal = "normal" if kind=="slider" else "readonly"
            def update_control(*_args, control=control, default=default, normal=normal):
                control.configure(state="disabled" if default.get() else normal)
            default.trace_add("write", update_control)
            update_control()
            self.controls[key] = (default, value)
        footer = ttk.Frame(window, padding=12)
        footer.grid(row=2, column=0, sticky="ew")
        self.error = ttk.Label(footer, text="", style="Safety.TLabel", wraplength=470)
        self.error.pack(anchor="w", pady=(0,6))
        ttk.Button(footer, text="Reset all to defaults", command=self.reset).pack(side="left")
        ttk.Button(footer, text="Cancel", command=window.destroy).pack(side="right")
        ttk.Button(footer, text="Save settings", command=lambda: self.commit(save)).pack(side="right", padx=8)
        window.bind("<Escape>", lambda _e: window.destroy())
        window.wait_visibility()
        window.grab_set()
        window.focus_set()

    def reset(self):
        for key, (default, value) in self.controls.items():
            spec = self.schema[key]
            value.set(str(spec["default"]).lower() if spec["type"] == "toggle" else str(spec["default"]))
            default.set(True)
        self.error.configure(text="")

    def draft(self):
        result = {}
        for key, (default, value) in self.controls.items():
            if default.get():
                continue
            spec = self.schema[key]
            wire = value.get()
            if spec["type"] == "slider":
                try:
                    parsed = int(wire)
                except ValueError:
                    raise ValueError(f"{spec['label']}: enter a whole number") from None
            elif spec["type"] == "toggle":
                if wire not in ("true","false"):
                    raise ValueError(f"{spec['label']}: choose true or false")
                parsed = wire == "true"
            else:
                parsed = wire
            try:
                validate_setting(spec, parsed)
            except ValueError as exc:
                raise ValueError(f"{spec['label']}: {exc}") from exc
            result[key] = parsed
        return result

    def commit(self, save):
        try:
            save(self.draft(), self.expected)
        except ERRORS as exc:
            self.error.configure(text=str(exc))
            return
        self.saved = True
        self.window.destroy()
