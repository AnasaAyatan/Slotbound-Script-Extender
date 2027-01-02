"""Test the compact manager layout contract without touching any game.

Real Tk geometry is optional, because core tests must also run headless.
"""
import os
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, Mock, patch

try:
    import tkinter as tk
    from src.manager.app import ManagerWindow
except ImportError:
    tk = None
    ManagerWindow = None
from src.manager.controller import create_demo


@unittest.skipIf(ManagerWindow is None, "Tkinter not installed")
class LayoutContractTests(unittest.TestCase):
    def test_mod_tab_reserves_config_controls_and_details_row(self):
        manager = ManagerWindow.__new__(ManagerWindow)
        page = MagicMock()
        manager._page = Mock(return_value=page)
        manager._buttons = Mock()
        manager._tree = Mock(return_value=MagicMock())
        manager._text = Mock(return_value=MagicMock())
        with patch("src.manager.app.ttk.Label"):
            manager._mods_page()
        self.assertEqual([c.kwargs["row"] for c in manager._buttons.call_args_list], [0, 3])
        self.assertEqual(manager._tree.call_args.kwargs["row"], 2)
        self.assertEqual(manager._text.call_args.kwargs["row"], 4)

    def test_table_can_shrink_under_fixed_control_rows(self):
        parent = MagicMock()
        frame = MagicMock()
        with patch("src.manager.app.ttk.Frame", return_value=frame), \
                patch("src.manager.app.ttk.Treeview") as tree, \
                patch("src.manager.app.ttk.Scrollbar"):
            ManagerWindow._tree(parent, [("id", "ID", 80)], row=2)
        parent.rowconfigure.assert_called_once_with(2, weight=3, minsize=70)
        frame.grid.assert_called_once_with(row=2, column=0, sticky="nsew", pady=(0, 6))
        self.assertEqual(tree.call_args.kwargs["height"], 4)
        frame.pack.assert_not_called()

    def test_details_can_shrink_under_fixed_control_rows(self):
        parent = MagicMock()
        frame = MagicMock()
        with patch("src.manager.app.ttk.Frame", return_value=frame), \
                patch("src.manager.app.tk.Text") as widget, \
                patch("src.manager.app.ttk.Scrollbar"):
            ManagerWindow._text(parent, row=4)
        parent.rowconfigure.assert_called_once_with(4, weight=2, minsize=60)
        frame.grid.assert_called_once_with(row=4, column=0, sticky="nsew")
        self.assertEqual(widget.call_args.kwargs["height"], 3)
        frame.pack.assert_not_called()

    def test_path_and_status_wrap_to_actual_window_width(self):
        view = ManagerWindow.__new__(ManagerWindow)
        view.root = MagicMock()
        view.location_label = MagicMock()
        view.status_label = MagicMock()
        view._resize_labels(SimpleNamespace(widget=view.root, width=870))
        view.location_label.configure.assert_called_once_with(wraplength=834)
        view.status_label.configure.assert_called_once_with(wraplength=834)
        view._resize_labels(SimpleNamespace(widget=object(), width=400))
        view.location_label.configure.assert_called_once()


@unittest.skipIf(ManagerWindow is None, "Tkinter not installed")
@unittest.skipUnless(os.environ.get("SBSE_RUN_LAYOUT_GUI") == "1",
                     "Optional visible Tk layout test; set SBSE_RUN_LAYOUT_GUI=1")
class RealLayoutTests(unittest.TestCase):
    def test_all_tabs_fit_at_minimum_and_default_window_sizes(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"No usable graphical display: {exc}")
        self.addCleanup(root.destroy)
        with TemporaryDirectory() as tmp:
            manager, demo = create_demo(Path(tmp))
            view = ManagerWindow(root, manager, demo,
                                 companion_return=lambda: None, companion_exit=lambda: None)
            def visible_within(widget):
                self.assertTrue(widget.winfo_ismapped(), str(widget))
                self.assertGreaterEqual(widget.winfo_height(), 18, str(widget))
                self.assertGreaterEqual(widget.winfo_width(), 24, str(widget))
                self.assertLessEqual(widget.winfo_rooty() + widget.winfo_height(),
                                     root.winfo_rooty() + root.winfo_height() + 2, str(widget))
                self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(),
                                     root.winfo_rootx() + root.winfo_width() + 2, str(widget))
            for size in ("870x640", "1160x790"):
                root.geometry(size)
                for tab, widgets in enumerate(((view.mods, view.details),
                                               (view.plan_text,),
                                               (view.history, view.recovery_text),
                                               (view.backups, view.backup_text))):
                    with self.subTest(size=size, tab=tab):
                        view.tabs.select(tab)
                        root.update_idletasks()
                        root.update()
                        visible_within(view.status_label)
                        for widget in widgets:
                            visible_within(widget)
                        if tab == 0:
                            page = view.mods.master.master
                            for bar in page.grid_slaves(row=3, column=0):
                                for button in bar.winfo_children():
                                    visible_within(button)

    def test_retail_default_play_tabs_fit(self):
        from src.manager.player import Player
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"No usable graphical display: {exc}")
        self.addCleanup(root.destroy)
        with TemporaryDirectory() as tmp:
            manager, _ = create_demo(Path(tmp))
            view = Player(root, manager)
            if not view.retail:
                self.skipTest("Retail sources unavailable")
            self.assertEqual(view.tabs.tab(view.tabs.select(), "text"), "Play")
            self.assertEqual([view.tabs.tab(tab, "text") for tab in view.tabs.tabs()],
                ["Play", "Mods", "Advanced sessions", "Companion", "Compatibility", "Recovery", "Backups"])
            for size in ("870x640", "1160x790"):
                root.geometry(size)
                root.update_idletasks()
                # Windows delivers initial notebook/window map events through
                # Tk's event loop, not only idle geometry processing.
                root.update()
                for widget in (view.auto_status, view.auto_detail, view.status_label):
                    context = f"{size}: {widget} ({widget.winfo_class()})"
                    self.assertTrue(widget.winfo_ismapped(), context)
                    self.assertGreater(widget.winfo_height(), 18, context)
                    self.assertLessEqual(widget.winfo_rooty()+widget.winfo_height(),
                        root.winfo_rooty()+root.winfo_height()+2, context)
                for row in (3,5):
                    for bar in view.play_page.grid_slaves(row=row, column=0):
                        for button in bar.winfo_children():
                            context = f"{size}: {button.cget('text')}"
                            self.assertTrue(button.winfo_ismapped(), context)
                            self.assertLessEqual(button.winfo_rootx()+button.winfo_width(),
                                root.winfo_rootx()+root.winfo_width()+2, context)
