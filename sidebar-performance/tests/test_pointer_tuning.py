import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from custom_controls import config, validate
from pointer_tuning import apply_port_tuning, port_values, relevant_fields
from port_controls import bindings


class PointerTuningTest(unittest.TestCase):
    def test_powder_uses_bounded_smooth_pointer_defaults_and_keeps_clicks(self):
        text = config({"pointer": "left_analog", "a": "mouse_left"})
        self.assertIn("deadzone_mode = scaled_radial\n", text)
        self.assertIn("deadzone_x = 7168\n", text)
        self.assertIn("deadzone_y = 7168\n", text)
        self.assertIn("deadzone_scale = 9\n", text)
        self.assertIn("a = mouse_left\n", text)
        self.assertIn("left_analog = mouse_movement\n", text)
        text = config({"pointer": "right_analog", "pointer_speed": "fine", "pointer_deadzone": "high"})
        self.assertIn("deadzone_scale = 5\n", text)
        self.assertIn("deadzone_x = 10240\n", text)
        for wrong in ({"pointer_speed": "1000"}, {"pointer_deadzone": "off"}):
            with self.assertRaises(ValueError):
                validate(wrong)

    def test_legacy_port_speed_divides_and_leaves_wasd_and_deadzone_intact(self):
        native = (b'left_analog_up = w\r\nright_analog_up = mouse_movement_up\r\n'
                  b'mouse_scale = 768 # native\r\ndeadzone_x = 14000\r\n')
        self.assertEqual(relevant_fields(bindings(native)[1], native, "v1"), ("pointer_speed", "pointer_pacing"))
        fine = apply_port_tuning(native, native, {"pointer_speed": "fine", "pointer_pacing": "even"}, "v1")
        self.assertIn(b"mouse_scale = 6144 # native\r\n", fine)
        self.assertIn(b"mouse_delay = 24\r\n", fine)
        self.assertIn(b"deadzone_x = 14000\r\n", fine)
        self.assertIn(b"left_analog_up = w\r\n", fine)
        self.assertEqual(port_values(fine, native, "v1"),
                         {"pointer_speed": "fine", "pointer_pacing": "even"})
        self.assertEqual(apply_port_tuning(fine, native, {"pointer_speed": None, "pointer_pacing": None}, "v1"), native)

    def test_version_two_scale_uses_the_native_config_section(self):
        native = b"[config]\nmouse_scale = 512\n[controls]\nleft_analog = mouse_movement\n"
        result = apply_port_tuning(native, native, {"pointer_speed": "fast", "pointer_pacing": "steady"}, "v2")
        self.assertEqual(result, b"[config]\nmouse_delay = 32\nmouse_scale = 15\n[controls]\nleft_analog = mouse_movement\n")
        self.assertFalse(relevant_fields({"a": (0, "w", None)}, native, "v2"))
        self.assertFalse(relevant_fields(bindings(native)[1], native.replace(b"mouse_scale = 512", b"mouse_scale = 512\ndeadzone_scale = 21"), "v2"))

    def test_native_deadzone_only_for_dedicated_mouse_sticks(self):
        mouse = b"right_analog_up = mouse_movement_up\nright_analog_left = mouse_movement_left\n"
        mixed = mouse + b"left_analog_up = w\n"
        for flavor in ("v1", "v2"):
            self.assertIn("pointer_deadzone", relevant_fields(bindings(mouse)[1], mouse, flavor))
            self.assertNotIn("pointer_deadzone", relevant_fields(bindings(mixed)[1], mixed, flavor))
            changed = apply_port_tuning(mouse, mouse, {"pointer_deadzone": "medium"}, flavor)
            self.assertIn(b"deadzone_x = 7168\n", changed)
            self.assertIn(b"deadzone_y = 7168\n", changed)
            self.assertEqual(apply_port_tuning(changed, mouse, {"pointer_deadzone": None}, flavor), mouse)
