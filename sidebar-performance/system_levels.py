"""RG52 quick sliders: use the existing backlight and local dArkOS mixer."""
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys

LEVELS = ("brightness", "volume")
BACKLIGHT = "/sys/class/backlight/backlight"
HDMI = "/sys/class/drm/card0-HDMI-A-1/status"
ASOUND = "/home/ark/.asoundrc"
BRIGHTNESS = ("/usr/bin/brightnessctl", "--class=backlight", "--device=backlight")
MASTER = ("/usr/bin/amixer", "-D", "default", "sget", "Master")
VOLUME = "/usr/local/bin/volume.sh"
MINIMUM = {"brightness": 1, "volume": 0}
STEP = 5


class Unavailable(ValueError):
    pass


class NativeLevels:
    def __init__(self, run=None, read=None, supported=None, writable=None):
        self.run = self._run if run is None else run
        self.read = (lambda path: Path(path).read_text()) if read is None else read
        self.supported = supported if supported is not None else lambda p: os.access(p, os.X_OK)
        self.writable = writable if writable is not None else lambda p: os.access(p, os.W_OK)

    @staticmethod
    def _run(args):
        identity = {}
        if os.geteuid() == 0:
            # The DRM overlay is privileged; ALSA reads ark-owned config, so
            # firmware utilities must run with the same user as the library.
            try:
                user = pwd.getpwnam("ark")
            except KeyError as error:
                raise Unavailable("Local firmware user missing") from error
            identity = {"user": user.pw_uid, "group": user.pw_gid,
                        "extra_groups": os.getgrouplist(user.pw_name, user.pw_gid)}
        return subprocess.run(args, check=True, capture_output=True, text=True, timeout=0.30,
                              env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C",
                                   "HOME": "/home/ark"}, **identity).stdout

    def _check(self, name):
        if name not in LEVELS:
            raise Unavailable("Unknown control")
        try:
            hdmi = self.read(HDMI).strip()
        except FileNotFoundError:
            hdmi = "disconnected"
        if hdmi != "disconnected":
            raise Unavailable("HDMI or unknown output")
        if name == "brightness":
            if not self.supported(BRIGHTNESS[0]) or not self.writable(BACKLIGHT + "/brightness"):
                raise Unavailable("Backlight not writable")
            return
        conf = re.sub(r"(?m)#.*$", "", self.read(ASOUND))
        default = re.search(r'pcm\.!default\s*\{([^{}]*)\}', conf)
        if (not default or not re.search(r'\bslave\.pcm\s+"softvol"', default[1])
                or not re.search(r'\btype\s+softvol\b', conf)
                or not re.search(r'\bname\s+"Master"', conf)
                or re.search(r'\bbluealsa\b', conf, re.I)
                or not self.supported(VOLUME) or not self.supported(MASTER[0])):
            raise Unavailable("Local softvol route not active")

    def _get(self, name):
        self._check(name)
        if name == "brightness":
            raw = int(self.read(BACKLIGHT + "/brightness").strip())
            maximum = int(self.read(BACKLIGHT + "/max_brightness").strip())
            if not 0 <= raw <= maximum or maximum == 0:
                raise Unavailable("Invalid native backlight values")
            return (100 * raw + maximum // 2) // maximum
        output = self.run(MASTER)
        values = re.findall(r"(?m)^\s*(?:Front Left|Front Right|Mono):\s+Playback\s+\d+\s+\[(\d{1,3})%\]", output)
        if not values or any(int(v) > 100 for v in values) or len(set(values)) != 1:
            raise Unavailable("Missing or unbalanced playback volume")
        return int(values[0])

    def get(self, name):
        try:
            return self._get(name)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def set(self, name, value):
        if name not in LEVELS or type(value) is not int:
            return None
        target = min(100, max(MINIMUM[name], value))
        before = self.get(name)
        if before is None or before == target:
            return before
        try:
            self._check(name)
            args = (*BRIGHTNESS, "--min-value=2", "set", f"{target}%") if name == "brightness" else (VOLUME, f"{target}%")
            self.run(args)
            return self._get(name)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None

    def adjust(self, name, direction):
        before = self.get(name)
        if before is None or direction not in (-1, 1):
            return None
        return self.set(name, before + direction * STEP)


def main(args):
    native = NativeLevels()
    if len(args) == 2 and args[0] == "get" and args[1] in LEVELS:
        result = native.get(args[1])
    elif (len(args) == 3 and args[0] == "set" and args[1] in LEVELS
          and re.fullmatch(r"\d{1,3}", args[2]) and int(args[2]) <= 100):
        result = native.set(args[1], int(args[2]))
    else:
        return 2
    if result is None:
        print("NA")
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
