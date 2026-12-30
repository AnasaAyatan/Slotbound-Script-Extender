"""Window policy and Win32 boundary tests using synthetic handles; no game access."""
import unittest
from unittest.mock import MagicMock, Mock, patch

from src.manager.companion import Companion
from src.manager.win_window import WindowsWindow, filetime_ticks, FILETIME_EPOCH_TICKS
from src.manager.window_follow import Rect, WindowPolicy, fit_panel


class WindowPolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = WindowPolicy()
        self.client = Rect(120, 80, 1600, 900)

    def tick(self, focus="game", down=False, alive=True, client=None):
        return self.policy.update(alive=alive, focus=focus,
                                  client=self.client if client is None else client,
                                  f10_down=down)

    def show(self):
        self.tick()
        decision = self.tick(down=True)
        self.assertEqual(decision.action, "show")
        return decision

    def test_fit_center_and_margins(self):
        self.assertEqual(fit_panel(self.client), Rect(200, 92, 1440, 876))

    def test_negative_monitor_coordinates(self):
        self.assertEqual(fit_panel(Rect(-1600, -100, 1600, 900)), Rect(-1520, -88, 1440, 876))

    def test_small_minimized_or_missing_client(self):
        self.assertIsNone(fit_panel(Rect(0, 0, 929, 720)))
        self.assertIsNone(fit_panel(Rect(0, 0, 930, 719)))
        self.assertIsNone(fit_panel(None))

    def test_initially_closed_and_ignores_held_key(self):
        self.assertEqual(self.tick(down=True).action, "idle")
        self.assertFalse(self.policy.visible)
        self.tick()
        self.assertEqual(self.tick(down=True).action, "show")

    def test_f10_toggle_no_repeat(self):
        self.show()
        self.assertEqual(self.tick(down=True).action, "idle")
        self.assertTrue(self.policy.visible)
        self.tick()
        self.assertEqual(self.tick(down=True).action, "hide")
        self.assertFalse(self.policy.visible)

    def test_unrelated_foreground_hides_without_reopening(self):
        self.show()
        self.assertEqual(self.tick(focus="other", down=True).action, "hide")
        self.assertEqual(self.tick(down=True).action, "idle")
        self.tick()
        self.assertEqual(self.tick(down=True).action, "show")

    def test_companion_dialog_foreground_keeps_panel(self):
        self.show()
        self.assertEqual(self.tick(focus="dialog").action, "idle")
        self.assertTrue(self.policy.visible)

    def test_opening_key_does_not_immediately_close_when_focus_switches(self):
        self.show()
        self.assertEqual(self.tick(focus="companion", down=True).action, "idle")
        self.assertTrue(self.policy.visible)
        self.tick(focus="companion")
        self.assertEqual(self.tick(focus="companion", down=True).action, "return")
        self.assertFalse(self.policy.visible)

    def test_explicit_close_requires_release(self):
        self.show()
        self.tick(focus="companion")
        self.assertEqual(self.policy.close().action, "hide")
        self.assertEqual(self.tick(down=True).action, "idle")
        self.assertFalse(self.policy.visible)

    def test_resize_repositions_without_toggle(self):
        self.show()
        rect = Rect(-100, 100, 1280, 800)
        self.assertEqual(self.tick(focus="companion", client=rect).action, "move")
        self.assertEqual(self.policy.panel, fit_panel(rect))

    def test_client_minimization_hides(self):
        self.show()
        self.assertEqual(self.policy.update(alive=True, focus="companion", client=None).action, "hide")
        self.assertFalse(self.policy.visible)

    def test_game_exit_stops_companion(self):
        self.show()
        self.assertEqual(self.tick(alive=False).action, "exit")
        self.assertFalse(self.policy.visible)


class WindowBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.api = WindowsWindow.__new__(WindowsWindow)
        self.api.pid = 123
        self.api.own_pid = 456
        self.api.user = MagicMock()
        self.api.kernel = MagicMock()
        self.api.handle = 1

    def test_filetime_epoch_conversion(self):
        self.assertEqual(filetime_ticks(0, 0), FILETIME_EPOCH_TICKS)
        self.assertEqual(filetime_ticks(1, 1), FILETIME_EPOCH_TICKS + 4294967297)

    def test_does_not_sample_hotkey_outside_game(self):
        self.api.foreground = Mock(return_value=("other", None))
        self.assertFalse(self.api.f10_down("game", 1))
        self.api.user.GetAsyncKeyState.assert_not_called()

    def test_key_high_bit_not_low_bit(self):
        self.api.foreground = Mock(return_value=("game", 1))
        self.api.user.GetAsyncKeyState.return_value = 1
        self.assertFalse(self.api.f10_down("game", 1))
        self.api.user.GetAsyncKeyState.return_value = -32768
        self.assertTrue(self.api.f10_down("game", 1))

    def test_own_root_is_not_any_own_dialog(self):
        self.api.user.GetAncestor.return_value = 77
        self.api.pid_of = Mock(return_value=self.api.own_pid)
        self.assertTrue(self.api.is_companion_root(77, 66))
        self.assertFalse(self.api.is_companion_root(78, 66))

    def test_never_moves_game_window(self):
        self.api.user.GetAncestor.return_value = 77
        self.api.pid_of = Mock(return_value=self.api.pid)
        with self.assertRaises(ValueError):
            self.api.position_own_window(77, Rect(1, 2, 1000, 750))
        self.api.user.SetWindowPos.assert_not_called()

    def test_moves_only_own_window(self):
        self.api.user.GetAncestor.return_value = 77
        self.api.pid_of = Mock(return_value=self.api.own_pid)
        self.api.user.SetWindowPos.return_value = True
        self.api.position_own_window(77, Rect(-90, 2, 1000, 750))
        self.assertEqual(self.api.user.SetWindowPos.call_args.args[0], 77)
        self.assertEqual(self.api.user.SetWindowPos.call_args.args[2:6], (-90, 2, 1000, 750))

    def test_return_focus_only_if_companion_foreground(self):
        self.api.foreground = Mock(return_value=("other", None))
        self.api.game_client = Mock(return_value=Rect(0, 0, 1600, 900))
        self.api.return_to_game(77)
        self.api.user.SetForegroundWindow.assert_not_called()
        self.api.foreground.return_value = ("companion", 123)
        self.api.return_to_game(77)
        self.api.user.SetForegroundWindow.assert_called_once_with(77)

    def test_handle_closed_once(self):
        self.api.close()
        self.api.close()
        self.api.kernel.CloseHandle.assert_called_once_with(1)


class CompanionControllerTests(unittest.TestCase):
    def setUp(self):
        self.c = Companion.__new__(Companion)
        self.c.root = MagicMock()
        self.c.api = MagicMock()
        self.c.view = MagicMock()
        self.c.policy = WindowPolicy()
        self.c.game_hwnd = None
        self.c.stopped = False
        self.c.pending = None
        self.c.error = None
        self.c.api.alive.return_value = True
        self.c.api.foreground.return_value = ("game", 123)
        self.c.api.game_client.return_value = Rect(0, 0, 1600, 900)
        self.c.api.f10_down.return_value = False
        self.c.root.winfo_id.return_value = 456

    def show(self):
        self.c.poll()
        self.c.api.f10_down.return_value = True
        self.c.poll()

    def test_show_only_own_root(self):
        self.show()
        self.c.root.deiconify.assert_called_once()
        self.c.api.position_own_window.assert_called_once_with(456, Rect(80, 12, 1440, 876))
        self.c.api.return_to_game.assert_not_called()

    def test_local_f10_releases_focus_and_hides(self):
        self.show()
        self.c.api.foreground.return_value = ("companion", 456)
        self.c.api.is_companion_root.return_value = True
        self.c.poll()  # held opening key, no repeat
        self.c.root.withdraw.assert_not_called()
        self.c.api.f10_down.return_value = False
        self.c.poll()
        self.c.api.f10_down.return_value = True
        self.c.poll()
        self.c.api.return_to_game.assert_called_once_with(123)
        self.c.root.withdraw.assert_called_once()

    def test_focus_loss_withdraws_topmost(self):
        self.show()
        self.c.api.foreground.return_value = ("other", None)
        self.c.api.f10_down.reset_mock()
        self.c.poll()
        self.c.root.withdraw.assert_called_once()
        self.c.root.attributes.assert_has_calls([unittest.mock.call("-topmost", True), unittest.mock.call("-topmost", False)])
        self.c.api.f10_down.assert_not_called()
        self.c.api.return_to_game.assert_not_called()

    def test_focus_switch_during_show_refuses(self):
        self.c.poll()
        self.c.api.f10_down.return_value = True
        self.c.api.foreground.side_effect = [("game", 123), ("other", None)]
        self.c.poll()
        self.c.root.deiconify.assert_not_called()
        self.assertFalse(self.c.policy.visible)

    def test_exit_game_closes_companion(self):
        self.show()
        self.c.api.alive.return_value = False
        self.c.poll()
        self.assertTrue(self.c.stopped)
        self.c.root.destroy.assert_called_once()

    def test_window_error_fails_closed(self):
        self.c.api.position_own_window.side_effect = OSError("test failure")
        self.show()
        self.assertTrue(self.c.stopped)
        self.assertEqual(self.c.error, "test failure")
        self.c.root.destroy.assert_called_once()

    def test_explicit_return_focus_and_hide(self):
        self.show()
        self.c.return_to_game()
        self.c.api.return_to_game.assert_called_once_with(123)
        self.c.root.withdraw.assert_called_once()

    def test_game_attached_backup_guard(self):
        # No real Tk window; the guard must stop before file selection.
        try:
            from src.manager.app import ManagerWindow
        except ImportError as exc:
            self.skipTest(f"Tkinter not installed: {exc}")
        window = ManagerWindow.__new__(ManagerWindow)
        window.game_attached = True
        window.root = MagicMock()
        with patch("src.manager.app.messagebox.showinfo") as info, patch("src.manager.app.filedialog.askdirectory") as choose:
            window._backup()
            info.assert_called_once()
            choose.assert_not_called()
