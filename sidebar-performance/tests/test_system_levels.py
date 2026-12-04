import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sidebar_performance import Menu
from system_levels import ASOUND, BACKLIGHT, BRIGHTNESS, HDMI, MASTER, VOLUME, NativeLevels


class Fixture:
    def __init__(self):
        self.files = {ASOUND: """pcm.!default {
 type plug
 slave.pcm "softvol"
}
pcm.softvol {
 type softvol
 slave { pcm "ddmix" }
 control { name "Master"; card 0; }
}
""", HDMI: "disconnected\n", BACKLIGHT + "/brightness": "128",
                      BACKLIGHT + "/max_brightness": "255"}
        self.commands = []
        self.volume = 40
        self.fail_write = False
        self.executable = True
        self.native = NativeLevels(self.run, self.read, lambda _: self.executable, lambda _: True)

    def read(self, path):
        try:
            return self.files[path]
        except KeyError:
            raise FileNotFoundError(path)

    def run(self, args):
        self.commands.append(args)
        if args == MASTER:
            return '\n'.join(f"  Front {side}: Playback 102 [{self.volume}%] [-30.60dB]"
                             for side in ("Left", "Right"))
        if self.fail_write:
            raise subprocess.TimeoutExpired(args, .30)
        if args[0] == VOLUME:
            self.volume = int(args[-1].rstrip("%"))
        elif args[:len(BRIGHTNESS)] == BRIGHTNESS:
            maximum = int(self.files[BACKLIGHT + "/max_brightness"])
            self.files[BACKLIGHT + "/brightness"] = str(round(int(args[-1][:-1]) * maximum / 100))
        else:
            raise AssertionError(args)
        return ""


class TestNativeLevels(unittest.TestCase):
    def setUp(self):
        self.f = Fixture()
        self.native = self.f.native

    def test_firmware_calls_drop_overlay_privileges(self):
        with patch("system_levels.os.geteuid", return_value=0), \
             patch("system_levels.pwd.getpwnam", return_value=SimpleNamespace(
                 pw_uid=1000, pw_gid=1000, pw_name="ark")), \
             patch("system_levels.os.getgrouplist", return_value=[1000, 29, 44]), \
             patch("system_levels.subprocess.run") as run:
            NativeLevels._run(MASTER)
            self.assertEqual(run.call_args.kwargs["user"], 1000)
            self.assertEqual(run.call_args.kwargs["group"], 1000)
            self.assertEqual(run.call_args.kwargs["extra_groups"], [1000, 29, 44])

    def test_real_paths_and_readback(self):
        self.assertEqual(self.native.get("brightness"), 50)
        self.assertEqual(self.native.adjust("brightness", -1), 45)
        self.assertEqual(self.f.commands[0], (*BRIGHTNESS, "--min-value=2", "set", "45%"))
        self.assertEqual(self.native.adjust("volume", 1), 45)
        self.assertIn((VOLUME, "45%"), self.f.commands)

    def test_driver_range_and_clamping(self):
        self.f.files[BACKLIGHT + "/max_brightness"] = "99"
        self.f.files[BACKLIGHT + "/brightness"] = "90"
        self.assertEqual(self.native.get("brightness"), 91)
        self.assertEqual(self.native.set("brightness", -10), 1)
        self.assertEqual(self.native.set("volume", 120), 100)
        self.assertEqual(self.native.set("volume", -10), 0)
        self.assertIsNone(self.native.set("volume", True))

    def test_no_write_on_unsupported_routes(self):
        for state in ("connected", "unknown", ""):
            self.f.files[HDMI] = state
            self.assertIsNone(self.native.set("brightness", 40))
            self.assertIsNone(self.native.set("volume", 20))
        self.f.files[HDMI] = "disconnected"
        self.f.files[ASOUND] = 'pcm.!default { type bluealsa }'
        self.assertIsNone(self.native.adjust("volume", 1))
        self.assertEqual(self.f.commands, [])

    def test_missing_invalid_failure(self):
        self.f.files.pop(BACKLIGHT + "/brightness")
        self.assertIsNone(self.native.get("brightness"))
        self.f.fail_write = True
        self.assertIsNone(self.native.set("volume", 20))
        self.assertEqual(self.f.volume, 40)
        self.f.executable = False
        self.assertIsNone(self.native.get("volume"))

    def test_quick_menu_rows_and_existing_navigation(self):
        for route in (None, "retroarch64", "ppsspp-modern", "launch"):
            with self.subTest(route=route):
                m = Menu.open(route, lambda: {}, lambda _: None, True, common=True, system_levels=self.native)
                rows = m.rows()
                self.assertEqual(rows[-2:], ["BRIGHTNESS", "VOLUME"])
                self.assertEqual(m.sliders_by_row()[len(rows)-2], 50)
                m.index = len(rows) - 1
                self.f.volume = 40
                self.assertIsNone(m.handle("right"))
                self.assertIsNone(m.handle("accept"))
                self.assertEqual(m.sliders_by_row()[len(rows)-1], 45)
                self.assertEqual(m.handle("back"), "close")
                m.index = rows.index("PERFORMANCE")
                self.assertIsNone(m.handle("accept"))
                self.assertEqual(m.page, "performance")
                self.assertEqual(m.sliders_by_row(), {})
                self.assertIsNone(m.handle("back"))
                m.index = m.rows().index("EXIT GAME")
                self.assertEqual(m.handle("accept"), "exit")


if __name__ == "__main__":
    unittest.main()
