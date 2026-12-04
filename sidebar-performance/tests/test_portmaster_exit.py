from pathlib import Path
import signal
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from portmaster_exit import mapper_target, force_exit
from sidebar_performance import Menu

BASE = "/opt/system/Tools/PortMaster/"


class PortMasterExitTests(unittest.TestCase):
    def test_stock_modes_resolve_new_titles_without_an_allowlist(self):
        for helper, flag in (("gptokeyb", "-sudokill"), ("gptokeyb2", "-Z"),
                             ("gptokeyb2.armhf", "-Z")):
            exe = BASE + helper
            for title in ("brand-new-port", "other_game.bin"):
                self.assertEqual(mapper_target(exe, [exe, flag, title, "-c", "map"]), title)
                self.assertEqual(mapper_target(exe, [exe, title, flag]), title)
                self.assertIsNone(mapper_target(exe, [exe, title]))
        self.assertIsNone(mapper_target("/tmp/gptokeyb", ["gptokeyb", "-sudokill", "game"]))
        self.assertIsNone(mapper_target(BASE + "gptokeyb", ["gptokeyb", "-sudokill", ".*"]))

    def test_force_exit_requires_explicit_confirmation(self):
        menu = Menu.open(None, None, None, True, force=True)
        menu.handle("up")
        self.assertIsNone(menu.handle("accept"))
        self.assertEqual(menu.hint(), "UNSAVED PROGRESS LOST")
        self.assertEqual(menu.handle("accept"), "close")
        menu.handle("down")
        self.assertEqual(menu.handle("accept"), "exit")

    def test_only_the_current_pidfd_is_signaled(self):
        with patch("portmaster_exit.os.pidfd_open", return_value=9) as open_pid, \
             patch("portmaster_exit.os.close") as close, \
             patch("portmaster_exit.signal.pidfd_send_signal") as send, \
             patch("portmaster_exit.existing_portmaster_exit", return_value=123) as target:
            self.assertFalse(force_exit({}, 321, 123, lambda: False))
            self.assertFalse(force_exit({}, 321, 124, lambda: True))
            send.assert_not_called()
            self.assertTrue(force_exit({}, 321, 123, lambda: True))
            open_pid.assert_called_with(321)
            target.assert_called_with({}, 321)
            send.assert_called_once_with(9, signal.SIGKILL)
            close.assert_called_with(9)
