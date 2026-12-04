from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from launch_quit import request_controls
from native_controls import psp_can_open, NativeControls
from sidebar_performance import Menu


class NativeControlsTest(unittest.TestCase):
    def test_libretro_reuses_only_stdin_menu_action_and_current_session(self):
        child = Mock()
        child.poll.return_value = None
        ready = Mock(return_value=True)
        self.assertTrue(request_controls(child, "ra", ready, lambda: True, lambda: False))
        self.assertEqual([call.args[0] for call in child.stdin.write.call_args_list],
                         [b"GET_STATUS\n", b"MENU_TOGGLE\n"])
        child.stdin.reset_mock()
        self.assertFalse(request_controls(child, "ra", ready, lambda: False, lambda: False))
        child.stdin.write.assert_not_called()

    def test_psp_fails_closed_on_missing_or_repurposed_native_binding(self):
        record = {"source_system":"ppsspp", "emulator":"standalone",
                  "game_identity":"ppsspp:/roms/psp/a.iso"}
        with TemporaryDirectory() as temp:
            path = Path(temp)
            controls = path / "controls.ini"
            title = path / "ULUS12345_ppsspp.ini"
            self.assertFalse(psp_can_open(record, path))
            controls.write_text("[ControlMapping]\nPause = 10-198,10-107\n", encoding="utf-8-sig")
            self.assertTrue(psp_can_open(record, path))
            title.write_text("[Graphics]\n")
            self.assertFalse(psp_can_open(record, path))
            title.write_text("[ControlMapping]\nPause = 10-198\nCross = 10-198\n")
            self.assertFalse(psp_can_open(record, path))
            title.write_text("[ControlMapping]\nPause = 10-198\n")
            self.assertTrue(psp_can_open(record, path))
            self.assertFalse(psp_can_open({**record, "emulator":"standalone-2021"}, path))
        ready = Mock(return_value=True)
        child = Mock()
        child.poll.return_value = None
        self.assertFalse(request_controls(child, "psp", ready, lambda: True, lambda: False))
        self.assertTrue(request_controls(child, "psp", ready, lambda: True, lambda: True))
        self.assertFalse(request_controls(child, "port", ready, lambda: True, lambda: True))
        ready.assert_called_once_with(b"M")

    def test_sidebar_native_page_returns_an_explicit_handoff(self):
        menu = Menu.open(None, None, None, True, native_controls=NativeControls("psp"))
        menu.index = menu.rows().index("CONTROLS")
        self.assertIsNone(menu.handle("accept"))
        self.assertEqual(menu.rows(), ["OPEN PPSSPP", "BACK"])
        self.assertEqual(menu.handle("accept"), "native_controls")
