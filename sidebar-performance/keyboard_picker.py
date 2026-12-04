"""Native keyboard vocabulary and screen-space navigation for the bind picker."""
from dataclasses import dataclass
import string

FKEYS = tuple(f"f{i}" for i in range(1, 13))
PUNCT = ("\x60", "-", "=", "[", "]", "\\", ";", "'", ",", ".", "/")
NAV = ("insert", "home", "pageup", "delete", "end", "pagedown", "up", "down", "left", "right")
MODS = ("leftshift", "rightshift", "leftctrl", "rightctrl", "leftalt", "rightalt")
STANDARD = ("esc", "backspace", "tab", "capslock", "enter", "space", "menu", "pause")
NUMPAD = tuple("numpad" + x for x in "0123456789/*-+.") + ("numpadenter",)
COMMON = frozenset(tuple(string.ascii_lowercase + string.digits) + FKEYS[:10] + PUNCT +
                   NAV + MODS + STANDARD + ("mouse_left", "mouse_right"))
NATIVE_KEYS = {
    "v1": COMMON,
    "v2": COMMON | frozenset(FKEYS[10:] + NUMPAD + ("mouse_middle", "mouse_back",
                                  "mouse_forward", "mouse_wheel_up", "mouse_wheel_down")),
}
ALIASES = {"shift": "leftshift", "alt": "leftalt", "ctrl": "leftctrl",
           "left_shift": "leftshift", "right_shift": "rightshift", "left_ctrl": "leftctrl",
           "right_ctrl": "rightctrl", "left_alt": "leftalt", "right_alt": "rightalt",
           "page_up": "pageup", "page_down": "pagedown"}
LABELS = {
    "esc": "ESC", "backspace": "BACKSPACE", "capslock": "CAPS LOCK",
    "leftshift": "LEFT SHIFT", "rightshift": "RIGHT SHIFT",
    "leftctrl": "LEFT CTRL", "rightctrl": "RIGHT CTRL", "leftalt": "LEFT ALT", "rightalt": "RIGHT ALT",
    "pageup": "PAGE UP", "pagedown": "PAGE DOWN",
    "mouse_left": "LEFT CLICK", "mouse_middle": "MIDDLE CLICK", "mouse_right": "RIGHT CLICK",
    "mouse_back": "MOUSE BACK", "mouse_forward": "MOUSE FORWARD",
    "mouse_wheel_up": "WHEEL UP", "mouse_wheel_down": "WHEEL DOWN",
    "\x60": "GRAVE", "=": "EQUALS", "[": "LEFT BRACKET", "]": "RIGHT BRACKET",
    "\\": "BACKSLASH", ";": "SEMICOLON", "'": "APOSTROPHE", ",": "COMMA",
    ".": "PERIOD", "/": "SLASH", "-": "MINUS",
}


def action_label(value):
    if value is None:
        return "UNBOUND"
    if value.startswith("numpad"):
        return "NUM " + value.removeprefix("numpad").upper()
    return LABELS.get(value, value.upper().replace("_", " "))


@dataclass(frozen=True)
class Key:
    token: str | None
    caption: str
    x: int
    y: int
    w: int
    h: int

    @property
    def centre(self):
        return (self.x + self.w / 2, self.y + self.h / 2)


def layout():
    out = []

    def place(t, label, x, y, w, h=54):
        out.append(Key(t, label, x, y, w, h))

    def row(y, entries, x=32, unit=56):
        for token, caption, count in entries:
            w = round(unit * count)
            place(token, caption, x, y, w - 5)
            x += w

    def chars(value):
        return [(key, key.upper(), 1) for key in value]

    row(112, [("esc", "ESC", 1), *[(k, k.upper(), 1) for k in FKEYS]], unit=63)
    row(180, [*chars("\x601234567890-="), ("backspace", "BACKSPACE", 2)])
    row(241, [("tab", "TAB", 1.5), *chars("qwertyuiop[]"), ("\\", "\\", 1.5)])
    row(302, [("capslock", "CAPS", 1.75), *chars("asdfghjkl;'"), ("enter", "ENTER", 2.25)])
    row(363, [("leftshift", "SHIFT", 2.25), *chars("zxcvbnm,./"), ("rightshift", "SHIFT", 2.75)])
    row(424, [("leftctrl", "CTRL", 1.6), ("super-l", "SUPER", 1.4), ("leftalt", "ALT", 1.5),
              ("space", "SPACE", 5.2), ("rightalt", "ALT", 1.4), ("super-r", "SUPER", 1.4),
              ("menu", "MENU", 1.1), ("rightctrl", "CTRL", 1.4)])
    row(112, [("print", "PRTSC", 1), ("scrolllock", "SCROLL", 1), ("pause", "PAUSE", 1)], 881, 57)
    row(180, [("insert", "INS", 1), ("home", "HOME", 1), ("pageup", "PG UP", 1)], 881, 57)
    row(241, [("delete", "DEL", 1), ("end", "END", 1), ("pagedown", "PG DN", 1)], 881, 57)
    place("up", "UP", 938, 363, 52)
    row(424, [("left", "LEFT", 1), ("down", "DOWN", 1), ("right", "RIGHT", 1)], 881, 57)
    for k, section in enumerate((("numlock", "numpad/", "numpad*", "numpad-"),
                                 ("numpad7", "numpad8", "numpad9", "numpad+"),
                                 ("numpad4", "numpad5", "numpad6"),
                                 ("numpad1", "numpad2", "numpad3", "numpadenter"),
                                 ("numpad0", "numpad."))):
        for j,t in enumerate(section):
            caption = "NUM" if t == "numlock" else "ENT" if t == "numpadenter" else t[-1]
            x, y = 1063+j*45, 180+k*61
            if k == 4:
                x = 1063 if j == 0 else 1153
            place(t, caption, x, y, 85 if k == 4 and j == 0 else 40,
                  115 if t in ("numpad+", "numpadenter") else 54)
    for j, (t, label) in enumerate((("mouse_left", "LEFT CLICK"), ("mouse_middle", "MIDDLE"),
                                ("mouse_right", "RIGHT CLICK"), ("mouse_wheel_up", "WHEEL UP"),
                                ("mouse_wheel_down", "WHEEL DOWN"), ("mouse_back", "BACK"),
                                ("mouse_forward", "FORWARD"), (None, "UNBIND"))):
        place(t, label, 32+j*151, 550, 144)
    return tuple(out)


KEYS = layout()


class Picker:
    def __init__(self, available, current):
        self.available = frozenset(available)
        enabled = [i for i, key in enumerate(KEYS) if key.token in self.available]
        if not enabled:
            raise ValueError("No supported keys")
        self.index = next((i for i in enabled if KEYS[i].token == current and current is not None),
                          next((i for i in enabled if KEYS[i].token == "enter"), enabled[0]))

    @property
    def value(self):
        return KEYS[self.index].token

    def move(self, direction):
        dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[direction]
        x, y = KEYS[self.index].centre
        candidates = []
        for i, key in enumerate(KEYS):
            if key.token not in self.available:
                continue
            xx, yy = key.centre
            away = (xx-x)*dx + (yy-y)*dy
            across = abs((xx-x)*dy + (yy-y)*dx)
            if away > 8:
                candidates.append((away + 2.0*across, across, away, i))
        if candidates:
            self.index = min(candidates)[-1]
