from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controls_menu import ControlPanel
from custom_controls import config
from keyboard_picker import KEYS, NATIVE_KEYS, Picker
from port_controls import apply, bindings


class KeyboardPickerTest(unittest.TestCase):
    def test_geometry_and_catalog(self):
        shown = {key.token for key in KEYS}
        self.assertTrue(NATIVE_KEYS["v2"] <= shown)
        self.assertTrue(all(0 <= k.x < k.x+k.w <= 1280 and 0 <= k.y < k.y+k.h <= 720 for k in KEYS))
        self.assertIn("enter", NATIVE_KEYS["v1"])
        self.assertIn("mouse_middle", NATIVE_KEYS["v2"])
        self.assertNotIn("mouse_middle", NATIVE_KEYS["v1"])
        self.assertEqual(Picker(NATIVE_KEYS["v2"], None).value, "enter")

    def test_keyboard_picker_saves_and_returns_to_same_row(self):
        b = Mock()
        b.read.return_value = {"a": "space", "b": "mouse_right"}
        b.groups = {"BUTTONS": ("a", "b")}
        b.binding_choices.return_value = NATIVE_KEYS["v2"]
        b.choices.return_value = {"space": "SPACE", "enter": "ENTER", "mouse_right": "RIGHT CLICK"}
        b.apply_label = "SAVE AND APPLY"
        b.apply_next_launch = True
        ui = ControlPanel(b)
        ui.handle("accept")
        ui.handle("right")
        self.assertEqual(ui.values["a"], "space")
        ui.handle("accept")
        self.assertEqual(ui.picker.value, "space")
        ui.handle("back")
        b.assign.assert_not_called()
        ui.handle("accept")
        ui.picker = Picker(NATIVE_KEYS["v2"], "enter")
        ui.handle("accept")
        b.assign.assert_called_once_with("a", "enter")
        self.assertIsNone(ui.picker)
        self.assertEqual(ui.index, 0)
        self.assertEqual(ui.group, "BUTTONS")
        self.assertEqual(ui.values, {"a": "enter", "b": "mouse_right"})
        self.assertEqual(ui.notice, "APPLIES NEXT GAME START")

    def test_spatial_navigation_skips_disabled_keys(self):
        p = Picker(NATIVE_KEYS["v1"], "f10")
        for d in ("right", "down", "left", "down", "right", "up"):
            p.move(d)
            self.assertIn(p.value, NATIVE_KEYS["v1"])

    def test_port_and_powder_emit_real_native_key_tokens(self):
        raw = b"a = w # keep note\nb = mouse_right\n"
        out = apply(raw, {"a": "enter"})
        self.assertEqual(out, b"a = enter # keep note\nb = mouse_right\n")
        out = apply(out, {"a": ";"})
        self.assertEqual(out, b"a =; # keep note\nb = mouse_right\n")
        self.assertEqual(bindings(out)[1]["a"][1], ";")
        self.assertIn("a = enter\n", config({"a": "enter"}))
        self.assertIn("a =;\n", config({"a": ";"}))
        self.assertIn(b"a = \"'\"", apply(raw, {"a": "'"}, flavor="v2"))
        self.assertIn("a = \"'\"\n", config({"a": "'"}))
        with self.assertRaises(ValueError):
            apply(raw, {"a": "numpadenter"}, flavor="v1")
        self.assertIn(b"a = numpadenter", apply(raw, {"a": "numpadenter"}, flavor="v2"))
