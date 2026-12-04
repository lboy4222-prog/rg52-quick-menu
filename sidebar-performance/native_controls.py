"""Only route to native emulator menus when the active binding is known."""
from pathlib import Path
import re
import stat

PAD_PAUSE = "10-198"  # PPSSPP PAD_0 / BUTTON_11 / SDL MISC1
PPSSPP = Path("/roms/psp/ppsspp/PSP/SYSTEM")


def configured_pause(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > 256 * 1024:
        return False
    section = ""
    actions = []
    with path.open(encoding="utf-8-sig") as f:
        for raw in f:
            line = raw.strip()
            if line.startswith("["):
                section = line.casefold()
            if section != "[controlmapping]" or "=" not in line or line.startswith(("#", ";")):
                continue
            key, value = map(str.strip, line.split("=", 1))
            if PAD_PAUSE in (part.strip() for part in value.split(",")):
                actions.append(key)
    return actions == ["Pause"]


def psp_can_open(record, directory=PPSSPP):
    if (not isinstance(record, dict) or record.get("source_system") != "ppsspp" or record.get("emulator") != "standalone"
            or not record.get("game_identity", "").startswith("ppsspp:/roms/psp/")):
        return False
    try:
        # PPSSPP can replace the whole mapping when a game INI exists.
        # If any applicable configuration is ambiguous, keep the manual route.
        sources = [directory / "controls.ini"]
        for f in directory.glob("*_ppsspp.ini"):
            if len(sources) >= 64 or not re.fullmatch(r"[A-Z]{4}[0-9]{5}_ppsspp\.ini", f.name):
                return False
            sources.append(f)
        return all(configured_pause(f) for f in sources)
    except (OSError, UnicodeError):
        return False


class NativeControls:
    def __init__(self, kind):
        self.title = "RETROARCH" if kind == "ra" else "PPSSPP"
        self.summary = "QUICK MENU THEN CONTROLS" if kind == "ra" else "SETTINGS THEN CONTROLS"
