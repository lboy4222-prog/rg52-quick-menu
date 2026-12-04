"""Read only the firmware's native battery and supply telemetry."""
import sys
from pathlib import Path

# The library invokes this installed script with Python's isolated mode.
if __name__ == "__main__" and sys.flags.isolated and "__file__" in globals():
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from system_tools import Reader, number

STATUS = {
    "charging": "CHARGING",
    "discharging": "DISCHARGING",
    "full": "FULL",
    "not charging": "NOT CHARGING",
    "unknown": "STATUS UNKNOWN",
}


class Battery:
    def __init__(self, reader=None):
        self.reader = Reader() if reader is None else reader

    def snapshot(self):
        reader = self.reader
        supplies = reader.names("sys/class/power_supply/*")
        batteries = []
        external = []
        for path in supplies:
            kind = reader.read(path + "/type").lower()
            if kind == "battery" and reader.read(path + "/present") != "0":
                batteries.append(path)
            elif kind == "mains" or kind.startswith("usb"):
                online = reader.read(path + "/online")
                if online in ("0", "1"):
                    external.append(online == "1")
        values = {}
        if external:
            values["external"] = "CONNECTED" if any(external) else "NOT CONNECTED"
        if len(batteries) != 1:
            return values

        path = batteries[0]
        get = lambda name: reader.read(path + "/" + name)
        # Match the firmware's percentage mode, but reject invalid override data.
        percent = number(reader.read("/tmp/battery.percent"), 0, 100)
        if percent is None:
            percent = number(get("capacity"), 0, 100)
        if percent is not None:
            values["percent"] = str(percent)
        status = get("status").lower()
        values["status"] = STATUS.get(status, "STATUS UNKNOWN")
        if status == "not charging" and any(external):
            values["status"] = "PLUGGED IN, NOT CHARGING"

        voltage = number(get("voltage_now"), 1_000_000, 30_000_000)
        current = number(get("current_now"), -20_000_000, 20_000_000)
        temp = number(get("temp"), -400, 1000)
        if voltage is not None:
            values["voltage"] = f"{voltage / 1_000_000:.2f} V"
            if current is not None and status in ("charging", "discharging"):
                # Battery-side watts, not wall/USB input or a runtime forecast.
                values["charge" if status == "charging" else "draw"] = f"{abs(voltage * current) / 10**12:.1f} W"
        if temp is not None:
            values["temp"] = f"{temp / 10:.1f} C"
        return values


if __name__ == "__main__":
    if sys.argv[1:] != ["library"]:
        sys.exit(2)
    print("|".join(f"{key}={value}" for key, value in Battery().snapshot().items()))
