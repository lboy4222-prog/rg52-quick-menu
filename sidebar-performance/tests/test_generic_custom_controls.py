from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_controls import CustomControls, IDENTITY, config, eligible, launcher, profile_path, validate


class GenericCustomControlsTest(unittest.TestCase):
    def test_future_titles_have_separate_profiles_and_powder_profile_is_retained(self):
        aaa = "ports:/roms/ports/Future custom game.sh"
        bbb = "ports:/roms/ports/Another Game.sh"
        account = SimpleNamespace(pw_dir="/home/ark")
        self.assertNotEqual(profile_path(account, aaa), profile_path(account, bbb))
        self.assertEqual(profile_path(account, IDENTITY).name, "powder-toy.json")
        self.assertIsNone(launcher("ports:/tmp/not-a-port.sh"))
        self.assertIsNone(launcher("nes:/roms/ports/not-a-port.sh"))
        self.assertIsNone(launcher("ports:/roms/ports/a/../../x.sh"))

    def test_unidentified_game_offers_keyboard_and_mouse_without_guessing_game_bindings(self):
        c = CustomControls({"game_identity": "ports:/roms/ports/Future title.sh"}, 98, lambda: True)
        self.assertEqual(c.summary, "MOUSE KEYBOARD MODE")
        self.assertIn("pointer_deadzone", c.groups["ANALOG STICKS"])
        self.assertIn("mouse_left", c.choices("a"))
        self.assertIn("w", c.choices("a"))
        self.assertIn("enter", c.choices("a"))
        with self.assertRaises(ValueError):
            validate({"a": "not-a-key"}, known=False)
        profile = validate({"pointer": "right_analog", "a": "mouse_left", "pointer_speed": "fine"}, known=False)
        self.assertIn("deadzone_scale = 5\n", config(profile))

    def test_generic_route_never_takes_over_a_known_portmaster_launcher(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "Future.sh"
            rec = {"game_identity": "ports:/roms/ports/Future.sh"}
            with patch("custom_controls.launcher", return_value=p), patch("custom_controls.active_scope", return_value="unit"):
                p.write_text("#!/bin/sh\nexec ./new-game\n")
                self.assertTrue(eligible(rec, 98))
                p.write_text("#!/bin/sh\n. /opt/system/Tools/PortMaster/control.txt\nexec ./new-game\n")
                self.assertFalse(eligible(rec, 98))
