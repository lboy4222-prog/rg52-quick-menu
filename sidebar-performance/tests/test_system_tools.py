from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from sidebar_performance import Menu
from system_tools import PageSampler, Reader


class Diagnostics(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.stat_calls = []
        self.reader = Reader(self.root, stat=self.stat)

    def stat(self, path):
        self.stat_calls.append(path.name)
        return SimpleNamespace(f_bavail=1024 * 1024, f_frsize=4096)

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="ascii")

    def test_named_sensor_and_separate_units(self):
        self.write("sys/class/thermal/thermal_zone0/type", "battery")
        self.write("sys/class/thermal/thermal_zone0/temp", "18800")
        self.write("sys/class/thermal/thermal_zone4/type", "soc-thermal")
        self.write("sys/class/thermal/thermal_zone4/temp", "66273")
        self.write("sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq", "2016000")
        self.write("sys/devices/system/cpu/cpufreq/policy4/cpuinfo_cur_freq", "1200000")
        self.write("sys/class/devfreq/dmc/name", "dmc")
        self.write("sys/class/devfreq/dmc/cur_freq", "798000000")
        self.write("sys/class/devfreq/ff320000.gpu/name", "ff320000.gpu")
        self.write("sys/class/devfreq/ff320000.gpu/cur_freq", "400000000")
        self.write("proc/meminfo", "MemTotal: 2012376 kB\nMemAvailable: 1577968 kB\n")
        self.assertEqual(self.reader.snapshot(), {
            "soc": "66.3 C", "cpu": "1200-2016 MHz", "gpu": "400 MHz", "ram": "424/1965 MiB",
        })

    def test_missing_and_malformed_readings_never_use_battery(self):
        self.write("sys/class/thermal/thermal_zone0/type", "battery")
        self.write("sys/class/thermal/thermal_zone0/temp", "62000")
        self.write("sys/class/thermal/thermal_zone1/type", "soc-thermal")
        self.write("sys/class/thermal/thermal_zone1/temp", "unavailable")
        self.write("sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq", "-1")
        self.write("proc/meminfo", "MemTotal: 256 kB\nMemAvailable: 512 kB\n")
        self.assertEqual(self.reader.snapshot(), {})

    def test_storage_only_in_library_and_only_mount_points(self):
        self.write("proc/self/mountinfo", "31 22 179:5 / /roms rw - exfat /dev/mmcblk1p5 rw\n")
        (self.root / "roms2").mkdir()
        self.assertEqual(self.reader.snapshot(), {})
        self.assertEqual(self.stat_calls, [])
        self.assertEqual(self.reader.snapshot(library=True), {"roms": "4.0 GiB"})
        self.assertEqual(self.stat_calls, ["roms"])


class Lifecycle(unittest.TestCase):
    def test_no_samples_outside_page_or_before_five_seconds(self):
        now = [10.0]
        calls = []
        sampler = PageSampler(lambda: calls.append(now[0]) or {"soc": "60.0 C"}, lambda: now[0])
        self.assertFalse(sampler.tick())
        sampler.enter()
        self.assertEqual(calls, [10.0])
        now[0] = 14.999
        self.assertFalse(sampler.tick())
        now[0] = 15.0
        self.assertTrue(sampler.tick())
        now[0] = 30.0
        self.assertTrue(sampler.tick())
        self.assertFalse(sampler.tick())  # no catch-up burst
        sampler.leave()
        now[0] = 100.0
        self.assertFalse(sampler.tick())
        self.assertEqual(sampler.values, {})
        sampler.enter()
        self.assertEqual(calls, [10.0, 15.0, 30.0, 100.0])

    def test_overlay_shows_all_readings_after_temperature(self):
        snapshot = {"soc": "60.7 C", "cpu": "1200-2016 MHz", "gpu": "600 MHz",
                    "ram": "474/1965 MiB"}
        menu = Menu.open(None, None, None, True, diagnostics=lambda: snapshot)
        menu.index = menu.rows().index("SYSTEM TOOLS")
        menu.handle("accept")
        self.assertEqual(menu.rows(), ["SOC TEMP", "CPU CLOCK", "GPU CLOCK", "RAM USED", "BACK"])
        self.assertEqual(menu.values_by_row(), {
            0: "60.7 C", 1: "1200-2016 MHZ", 2: "600 MHZ", 3: "474/1965 MIB",
        })
        self.assertEqual(menu.index, 4)

    def test_overlay_only_has_back_and_leaving_stops_refresh(self):
        calls = []
        menu = Menu.open(None, None, None, True, diagnostics=lambda: calls.append(1) or {"ram": "1/2 MiB"})
        self.assertFalse(menu.tick())
        self.assertEqual(calls, [])
        menu.index = menu.rows().index("SYSTEM TOOLS")
        self.assertIsNone(menu.handle("accept"))
        self.assertEqual(menu.rows(), ["RAM USED", "BACK"])
        self.assertEqual(menu.values_by_row(), {0: "1/2 MIB"})
        self.assertEqual(menu.index, 1)
        self.assertIsNone(menu.handle("up"))
        self.assertEqual(menu.index, 1)
        self.assertIsNone(menu.handle("back"))
        self.assertEqual(menu.page, "main")
        self.assertFalse(menu.tick())
        self.assertEqual(calls, [1])
        self.assertIsNone(menu.diagnostics.deadline)


if __name__ == "__main__":
    unittest.main()
