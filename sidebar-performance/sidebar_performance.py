"""Launch-time Performance menu shared by the game's existing overlay and tests."""
from dataclasses import dataclass
import re

from controls_menu import ControlPanel
from system_levels import LEVELS
from system_tools import KEYS, PageSampler

BOOL = ((None, "INHERIT"), (False, "OFF"), (True, "ON"))
CPU = ("launch.governor", "CPU MODE", ((None, "INHERIT"), ("ondemand", "BALANCED"),
       ("performance", "PERFORMANCE")))
ROWS = {
    "retroarch64": (
        ("video.filtering", "FILTERING", BOOL),
        ("video.integer_scale", "INTEGER SCALING", BOOL),
    ),
    "ppsspp-modern": (
        ("psp.internal_scale", "RENDER SCALE", ((None, "INHERIT"), (1, "1X"), (2, "2X"))),
        ("psp.texture_filtering", "FILTERING", ((None, "INHERIT"), (1, "AUTO"),
         (2, "NEAREST"), (3, "LINEAR"), (4, "AUTO MAX"))),
    ),
}

def session_key(record):
    if record.get("schema_version") != 1 or record.get("state") != "command_running":
        return None
    sid, boot, identity = (record.get(k) for k in ("session_id", "boot_id", "game_identity"))
    if not all(isinstance(x, str) for x in (sid, boot, identity)):
        return None
    if not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", sid):
        return None
    return (boot, sid, identity, record.get("frontend_pid"), record.get("frontend_start_ticks"))


def route(record):
    """Require opt-in from the launch path, never infer capability from the game name."""
    backend = record.get("performance_profile")
    system = record.get("source_system")
    identity = record.get("game_identity")
    if (not session_key(record) or not isinstance(system, str) or not system
            or not identity.startswith(system + ":/") or len(identity) > 4096
            or any(ord(ch) < 32 for ch in identity)):
        return None
    if backend == "launch":
        return backend, system, identity
    if backend == "retroarch64" and record.get("emulator") in ("retroarch", "retroarch32"):
        return backend, system, identity
    if backend == "ppsspp-modern" and system == "ppsspp" and record.get("emulator") == "standalone":
        return backend, system, identity
    return None


@dataclass
class Menu:
    fields: tuple
    save: object
    can_exit: bool
    force: bool = False
    extra_force: bool = False
    pending_force: bool = False
    status: str = ""
    controls: object = None
    panel: object = None
    native_controls: object = None
    system_levels: object = None
    diagnostics: object = None
    battery: object = None
    page: str = "main"
    index: int = 0

    @classmethod
    def open(cls, route_id, read, save, can_exit, common=False, force=False, extra_force=False, controls=None, native_controls=None, system_levels=None, diagnostics=None, battery=None):
        fields = ((CPU,) if common and route_id else ()) + ROWS.get(route_id, ())
        menu = cls(fields, save, can_exit, force=force, extra_force=extra_force, controls=controls,
                   native_controls=native_controls, system_levels=system_levels,
                   diagnostics=PageSampler(diagnostics) if diagnostics is not None else None,
                   battery=PageSampler(battery) if battery is not None else None)
        menu.level_values = ({key: system_levels.get(key) for key in LEVELS}
                             if system_levels is not None else {})
        menu.values = {}
        if fields:
            try:
                saved = read()
                if not isinstance(saved, dict):
                    raise ValueError("invalid profile")
                for key, _, choices in fields:
                    value = saved.get(key)
                    menu.values[key] = next(i for i, (v, _) in enumerate(choices)
                                            if type(v) is type(value) and v == value)
            except (OSError, ValueError, StopIteration):
                menu.fields = ()
                menu.status = "PROFILE UNAVAILABLE"
        return menu

    def rows(self):
        if self.page == "power":
            return ["BACK"]
        if self.page == "system_tools":
            return [KEYS[key] for key in self.diagnostics.values] + ["BACK"]
        if self.page == "native_controls":
            return ["OPEN " + self.native_controls.title, "BACK"]
        if self.page == "controls":
            return self.panel.rows()
        if self.page == "confirm":
            return ["KEEP PLAYING", "EXIT GAME"]
        if self.page == "performance":
            return [label for _, label, _ in self.fields] + (["APPLY"] if self.fields else []) + ["BACK"]
        return (["BACK TO GAME", "PERFORMANCE"] + (["EXIT GAME"] if self.can_exit else [])
                + (["FORCE EXIT"] if self.extra_force else [])
                + (["CONTROLS"] if self.controls or self.native_controls else [])
                + (["SYSTEM TOOLS"] if self.diagnostics is not None else [])
                + (["POWER"] if self.battery is not None else [])
                + ([key.upper() for key in LEVELS] if self.system_levels is not None else []))

    def sliders_by_row(self):
        if self.page != "main":
            return {}
        return {i: self.level_values[label.lower()] for i, label in enumerate(self.rows())
                if label.lower() in self.level_values}

    def hint(self):
        if self.page == "system_tools":
            return "READ ONLY  5 SEC" if self.diagnostics.values else "NO DATA AVAILABLE"
        if self.page == "native_controls":
            return self.native_controls.summary
        if self.page == "controls":
            return self.panel.notice or self.status or self.controls.summary
        if self.page == "confirm":
            return "UNSAVED PROGRESS LOST" if self.force or self.pending_force else "SAVED FOR NEXT LAUNCH"
        if self.page == "performance":
            if self.status == "SAVED FOR NEXT LAUNCH" and not self.can_exit:
                return "SAVED - USE GAME EXIT"
            return self.status or ("APPLIES NEXT LAUNCH" if self.fields else "NO SUPPORTED SETTINGS")
        return self.status

    def values_by_row(self):
        if self.page == "system_tools":
            return {i: value.upper() for i, value in enumerate(self.diagnostics.values.values())}
        if self.page == "controls":
            return self.panel.selections()
        if self.page != "performance":
            return {}
        return {i: choices[self.values[key]][1] for i, (key, _, choices) in enumerate(self.fields)}

    def tick(self):
        sampler = {"system_tools": self.diagnostics, "power": self.battery}.get(self.page)
        if sampler is None or not sampler.tick():
            return False
        self.index = len(self.rows()) - 1
        return True

    def handle(self, action):
        panels = {"SYSTEM TOOLS": ("system_tools", self.diagnostics), "POWER": ("power", self.battery)}
        for label, (page, sampler) in panels.items():
            if sampler is None:
                continue
            if self.page == page:
                if action in ("back", "accept"):
                    sampler.leave()
                    self.page = "main"
                    self.index = self.rows().index(label)
                return None
            if self.page == "main" and action == "accept" and self.rows()[self.index] == label:
                self.page = page
                sampler.enter()
                self.index = len(self.rows()) - 1
                return None
        if self.page == "native_controls":
            if action in ("up", "down"):
                self.index = 1 - self.index
            elif action == "back" or (action == "accept" and self.index == 1):
                self.page = "main"
                self.index = self.rows().index("CONTROLS")
            elif action == "accept":
                return "native_controls"
            return None
        if self.page == "controls":
            result = self.panel.handle(action)
            if result == "controls_back":
                self.page = "main"
                self.index = self.rows().index("CONTROLS")
                self.panel = None
                return None
            self.index = self.panel.index
            if result == "controls_apply" and self.controls.apply_next_launch:
                try:
                    self.controls.save(self.panel.values)
                    self.status = "APPLIES NEXT GAME START"
                except (OSError, ValueError):
                    self.status = "COULD NOT SAVE"
                return None
            return result
        if self.page == "main":
            name = self.rows()[self.index].lower()
            if name in self.level_values and action in ("left", "right", "accept"):
                if action in ("left", "right"):
                    self.level_values[name] = self.system_levels.adjust(name, -1 if action == "left" else 1)
                else:
                    self.level_values[name] = self.system_levels.get(name)
                self.status = ""
                return None
        if self.page == "main" and action == "accept" and self.rows()[self.index] == "CONTROLS":
            self.status = ""
            if self.controls is None:
                self.page, self.index = "native_controls", 0
                return None
            try:
                self.panel = ControlPanel(self.controls)
            except (OSError, ValueError):
                self.status = "CONTROLS UNAVAILABLE"
                return None
            self.page, self.index = "controls", 0
            return None
        if action in ("up", "down"):
            self.index = (self.index + (-1 if action == "up" else 1)) % len(self.rows())
            return None
        if action == "back":
            if self.page == "confirm":
                return "close"
            if self.page == "performance":
                self.page, self.index = "main", 1
                return None
            return "close"
        if self.page == "performance":
            if self.index < len(self.fields) and action in ("left", "right", "accept"):
                key, _, choices = self.fields[self.index]
                self.values[key] = (self.values[key] + (-1 if action == "left" else 1)) % len(choices)
            elif action == "accept" and self.fields and self.index == len(self.fields):
                settings = {key: choices[self.values[key]][0] for key, _, choices in self.fields}
                try:
                    self.save(settings)
                except (OSError, ValueError):
                    self.status = "COULD NOT SAVE"
                    return None
                self.status = "SAVED FOR NEXT LAUNCH"
                if self.can_exit:
                    self.page, self.index = "confirm", 0
            elif action == "accept":
                self.page, self.index = "main", 1
        elif action == "accept":
            if self.page == "confirm":
                return ("force_exit" if self.pending_force else "exit") if self.index == 1 else "close"
            if self.index == 1:
                self.page, self.index = "performance", 0
            else:
                if self.index == 3 and self.extra_force:
                    self.pending_force = True
                    self.page, self.index = "confirm", 0
                    return None
                if self.index == 2 and self.force:
                    self.page, self.index = "confirm", 0
                    return None
                return "exit" if self.index == 2 else "close"
        return None
