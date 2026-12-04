from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import subprocess
import sys

import power_status
from power_status import Battery
from sidebar_performance import Menu
from system_tools import Reader


class PowerStatus(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.battery = Battery(Reader(self.root))
        self.fields("battery", type="Battery", status="Discharging", capacity="79",
                    voltage_now="3818000", current_now="-808000", temp="188",
                    time_to_full_now="855", charge_counter="1")
        self.fields("ac", type="Mains", online="0")
        self.fields("usb", type="USB", online="0")

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="ascii")

    def fields(self, supply, **kwargs):
        for key, value in kwargs.items():
            self.write("sys/class/power_supply/" + supply + "/" + key, value)

    def test_library_cli_imports_in_isolated_mode(self):
        result = subprocess.run([sys.executable, "-I", "-B", power_status.__file__, "library"],
                                capture_output=True, text=True, check=True, timeout=5)
        self.assertLessEqual(len(result.stdout.splitlines()), 1)

    def test_device_units_and_no_estimates(self):
        self.assertEqual(self.battery.snapshot(), {
            "external": "NOT CONNECTED", "percent": "79", "status": "DISCHARGING",
            "voltage": "3.82 V", "draw": "3.1 W", "temp": "18.8 C",
        })

    def test_charge_full_and_connected_not_charging(self):
        self.fields("usb", online="1")
        self.fields("battery", status="Charging", current_now="1000000")
        charging = self.battery.snapshot()
        self.assertEqual(charging["status"], "CHARGING")
        self.assertEqual(charging["external"], "CONNECTED")
        self.assertEqual(charging["charge"], "3.8 W")
        self.assertNotIn("draw", charging)
        self.fields("battery", status="Full", capacity="100")
        self.assertEqual(self.battery.snapshot()["status"], "FULL")
        self.assertEqual(self.battery.snapshot()["percent"], "100")
        self.assertNotIn("charge", self.battery.snapshot())
        self.fields("battery", status="Not charging")
        self.assertEqual(self.battery.snapshot()["status"], "PLUGGED IN, NOT CHARGING")

    def test_valid_firmware_override_and_missing_battery(self):
        self.write("tmp/battery.percent", "82")
        self.assertEqual(self.battery.snapshot()["percent"], "82")
        self.write("tmp/battery.percent", "150")
        self.assertEqual(self.battery.snapshot()["percent"], "79")
        self.fields("battery", capacity="NA", temp="error", status="invalid", current_now="--")
        no_data = self.battery.snapshot()
        self.assertEqual(no_data["status"], "STATUS UNKNOWN")
        for key in ("percent", "temp", "draw", "charge"):
            self.assertNotIn(key, no_data)
        self.fields("battery", present="0")
        self.assertEqual(self.battery.snapshot(), {"external": "NOT CONNECTED"})

    def test_temperature_refreshes_with_all_battery_fields(self):
        menu = Menu.open(None, None, None, True, battery=self.battery.snapshot)
        now = [100.0]
        menu.battery.clock = lambda: now[0]
        menu.index = menu.rows().index("POWER")
        menu.handle("accept")
        self.assertEqual(menu.battery.values["temp"], "18.8 C")
        self.assertEqual(menu.battery.values["percent"], "79")
        self.fields("battery", temp="192", capacity="80")
        now[0] = 104.999
        self.assertFalse(menu.tick())
        self.assertEqual(menu.battery.values["temp"], "18.8 C")
        now[0] = 105.0
        self.assertTrue(menu.tick())
        self.assertEqual(menu.battery.values["temp"], "19.2 C")
        self.assertEqual(menu.battery.values["percent"], "80")
        menu.handle("back")
        now[0] = 110.0
        self.assertFalse(menu.tick())
        self.assertEqual(menu.battery.values, {})

    def test_in_game_power_is_read_only_and_stops_sampling(self):
        calls = []
        m = Menu.open(None, None, None, True, diagnostics=lambda: {"soc": "50 C"},
                      battery=lambda: calls.append(True) or self.battery.snapshot())
        self.assertEqual(calls, [])
        self.assertFalse(m.tick())
        m.index = m.rows().index("POWER")
        self.assertIsNone(m.handle("accept"))
        self.assertEqual(m.rows(), ["BACK"])
        self.assertEqual(m.battery.values["percent"], "79")
        self.assertIsNone(m.handle("right"))
        self.assertIsNone(m.handle("accept"))
        self.assertEqual(m.rows()[m.index], "POWER")
        self.assertFalse(m.tick())
        self.assertEqual(calls, [True])
        self.assertIsNone(m.battery.deadline)
        self.assertIsNone(m.diagnostics.deadline)


if __name__ == "__main__":
    unittest.main()
