import pathlib
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from custom_controls import config, validate, save_profile, read_profile
from port_controls import apply, bindings, replace, snapshot, PortControls
from sidebar_performance import Menu


class ControlsTest(unittest.TestCase):
    def test_known_custom_actions_and_reserved_keys(self):
        sample = {"pointer": "right_analog", "a": "mouse_left", "up": "w"}
        rendered = config(sample)
        for row in ("right_analog = mouse_movement", "a = mouse_left", "up = w", "overlay = clear"):
            self.assertIn(row, rendered)
        for inval in ({"home": "a"}, {"start": "w"}, {"a": "a\nstart=enter"}, {"pointer": "w"}):
            with self.assertRaises(ValueError):
                validate(inval)
        with TemporaryDirectory() as work:
            f = pathlib.Path(work) / "profile.json"
            self.assertEqual(read_profile(f), {})
            save_profile(f, sample)
            self.assertEqual(read_profile(f), sample)
            save_profile(f, {})
            self.assertEqual(read_profile(f), {})

    def test_portmaster_uses_existing_outputs_and_keeps_native_config(self):
        raw = b'a = space\r\nb = e # interact\r\nl1 = [\r\nstart = enter\r\nmouse_scale = 768\r\n'
        self.assertEqual(apply(raw, {"a": "e", "b": "["}),
                         b'a = e\r\nb = [ # interact\r\nl1 = [\r\nstart = enter\r\nmouse_scale = 768\r\n')
        self.assertIn(b"up = e\r\n", apply(raw, {"up": "e"}))
        with self.assertRaises(ValueError):
            apply(raw, {"start": "["})
        self.assertIn(b"a = k\r\n", apply(raw, {"a": "k"}))
        self.assertIn(b"a = enter\r\n", apply(raw, {"a": "enter"}))
        with self.assertRaises(ValueError):
            apply(raw, {"a": "not-a-key"})
        raw = b'[controls]\na = "w"\nb = "d"\nx = hold_state special\n[controls:special]\na = z\n'
        self.assertEqual(apply(raw, {"a": "d"}), raw.replace(b'a = "w"', b'a = "d"'))
        self.assertNotIn("a", bindings(b"a = a\na = b\n")[1])

    def test_refuses_stale_portmaster_write(self):
        with TemporaryDirectory() as work:
            f = pathlib.Path(work) / "controls.gptk"
            f.write_bytes(b"a = w\nb = d\n")
            receipt = snapshot(f)[1]
            replace(f, receipt, {"a": "d"})
            with self.assertRaises(ValueError):
                replace(f, receipt, {"a": "w"})
            replace(f, snapshot(f)[1], {"a": "w"})
            self.assertEqual(f.read_bytes(), b"a = w\nb = d\n")

    def test_grouped_menu_live_and_next_start(self):
        back = Mock()
        back.summary = "MOUSE KEYBOARD WASD"
        back.groups = {"BUTTONS": ("a",), "D-PAD": ("up",)}
        back.read.return_value = {}
        back.choices.return_value = {None: "UNBOUND", "w": "W"}
        back.apply_label = "SAVE AND APPLY"
        back.apply_next_launch = False
        menu = Menu.open(None, None, None, True, controls=back)
        menu.index = menu.rows().index("CONTROLS")
        menu.handle("accept")
        self.assertEqual(menu.rows(), ["BUTTONS", "D-PAD", "SAVE AND APPLY", "BACK"])
        menu.handle("accept")
        menu.handle("right")
        self.assertEqual(menu.values_by_row(), {0: "W"})
        menu.handle("down")
        self.assertIsNone(menu.handle("right"))
        self.assertIsNone(menu.handle("left"))
        self.assertEqual(menu.rows()[menu.index], "BACK")
        menu.handle("back")
        menu.handle("down")
        menu.handle("down")
        self.assertEqual(menu.handle("accept"), "controls_apply")
        back.save.assert_not_called()
        back.apply_next_launch = True
        self.assertIsNone(menu.handle("accept"))
        back.save.assert_called_once_with({"a": "w"})
        self.assertEqual(menu.hint(), "APPLIES NEXT GAME START")
