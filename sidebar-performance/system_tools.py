"""Read-only System Tools diagnostics shared by the library and overlay."""
import os
from pathlib import Path
import re
import sys
import time

KEYS = {
    "soc": "SOC TEMP",
    "cpu": "CPU CLOCK",
    "gpu": "GPU CLOCK",
    "ram": "RAM USED",
    "roms": "ROM SPACE FREE",
    "roms2": "SD2 SPACE FREE",
}
REFRESH_SECONDS = 5


class Reader:
    def __init__(self, root="/", stat=os.statvfs):
        self.root = Path(root)
        self.stat = stat

    def path(self, name):
        return self.root / name.lstrip("/")

    def read(self, name):
        try:
            return self.path(name).read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            return ""

    def names(self, pattern):
        return sorted(str(p.relative_to(self.root)) for p in self.root.glob(pattern))

    def storage(self):
        # df alone reports the root filesystem for an unmounted /roms2.
        mounts = {fields[4] for line in self.read("/proc/self/mountinfo").splitlines()
                  if len(fields := line.split()) > 5}
        for key in ("roms", "roms2"):
            if "/" + key in mounts:
                try:
                    fs = self.stat(self.path(key))
                    free = fs.f_bavail * fs.f_frsize
                    if free >= 0 and fs.f_frsize > 0:
                        yield key, f"{free / (1024 ** 3):.1f} GiB"
                except OSError:
                    pass

    def snapshot(self, library=False):
        rows = {}
        for zone in self.names("sys/class/thermal/thermal_zone*"):
            if self.read(zone + "/type").lower() in ("soc-thermal", "soc_thermal"):
                value = number(self.read(zone + "/temp"), -40000, 150000)
                if value is not None:
                    rows["soc"] = f"{value / 1000:.1f} C"
                    break
        clocks = []
        for policy in self.names("sys/devices/system/cpu/cpufreq/policy*"):
            value = number(self.read(policy + "/cpuinfo_cur_freq"), 1, 10_000_000)
            if value is None:
                value = number(self.read(policy + "/scaling_cur_freq"), 1, 10_000_000)
            if value is not None:
                clocks.append(round(value / 1000))
        if clocks:
            lo, hi = min(clocks), max(clocks)
            rows["cpu"] = f"{lo} MHz" if lo == hi else f"{lo}-{hi} MHz"
        for device in self.names("sys/class/devfreq/*"):
            name = self.read(device + "/name")
            if not re.fullmatch(r"(?:[a-f0-9]+\.)?gpu", name):
                continue
            value = number(self.read(device + "/cur_freq"), 1, 10_000_000_000)
            if value is not None:
                rows["gpu"] = f"{round(value / 1_000_000)} MHz"
                break
        meminfo = self.read("/proc/meminfo")
        match = dict(re.findall(r"(?m)^(MemTotal|MemAvailable):\s+([0-9]{1,15})\s+kB$", meminfo))
        total, available = int(match.get("MemTotal", 0)), int(match.get("MemAvailable", -1))
        if 0 <= available <= total and total:
            rows["ram"] = f"{round((total - available) / 1024)}/{round(total / 1024)} MiB"
        if library:
            rows.update(self.storage())
        return rows


def number(raw, minimum, maximum):
    if not re.fullmatch(r"-?[0-9]{1,12}", raw):
        return None
    value = int(raw)
    return value if minimum <= value <= maximum else None


class PageSampler:
    """In-process listener; an inactive page never requests a reading."""
    def __init__(self, read, clock=time.monotonic):
        self.read = read
        self.clock = clock
        self.deadline = None
        self.values = {}

    def enter(self):
        self.deadline = self.clock()
        self.tick()

    def leave(self):
        self.deadline = None
        self.values = {}

    def tick(self):
        if self.deadline is None or self.clock() < self.deadline:
            return False
        self.values = self.read()
        self.deadline = self.clock() + REFRESH_SECONDS
        return True


if __name__ == "__main__":
    if sys.argv[1:] != ["library"]:
        sys.exit(2)
    print("|".join(f"{key}={value}" for key, value in Reader().snapshot(library=True).items()))
