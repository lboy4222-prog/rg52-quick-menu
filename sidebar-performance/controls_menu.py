"""Grouped Controls state; sharing a sidebar does not share mapping storage."""
from dataclasses import dataclass, field
from keyboard_picker import Picker

LABELS = {"pointer": "POINTER", "pointer_speed": "SENSITIVITY",
          "pointer_deadzone": "DEADZONE", "pointer_pacing": "MOUSE PACING", "left_analog": "LEFT STICK", "right_analog": "RIGHT STICK",
          "left_analog_up": "L STICK UP", "left_analog_down": "L STICK DOWN",
          "left_analog_left": "L STICK LEFT", "left_analog_right": "L STICK RIGHT",
          "right_analog_up": "R STICK UP", "right_analog_down": "R STICK DOWN",
          "right_analog_left": "R STICK LEFT", "right_analog_right": "R STICK RIGHT"}


@dataclass
class ControlPanel:
    backend: object
    group: str = ""
    index: int = 0
    values: dict = field(default_factory=dict)
    picker: Picker | None = None
    picker_field: str | None = None
    notice: str = ""

    def __post_init__(self):
        self.values = dict(self.backend.read())

    def rows(self):
        if self.group:
            return [LABELS.get(f, f.upper()) for f in self.backend.groups[self.group]] + ["BACK"]
        return [*self.backend.groups, self.backend.apply_label, "BACK"]

    def selections(self):
        if not self.group:
            return {}
        return {idx: self.backend.choices(f)[self.values.get(f)]
                for idx, f in enumerate(self.backend.groups[self.group])}

    def cancel_picker(self, notice=""):
        self.picker = None
        self.picker_field = None
        self.notice = notice

    def handle(self, action):
        if self.picker is not None:
            if action in ("up", "down", "left", "right"):
                self.picker.move(action)
            elif action == "back":
                self.cancel_picker()
            elif action == "accept":
                value, target = self.picker.value, self.picker_field
                if target is None:
                    self.cancel_picker()
                    return None
                try:
                    self.backend.assign(target, value)
                except (OSError, ValueError):
                    self.cancel_picker("COULD NOT SAVE")
                else:
                    self.values[target] = value
                    self.cancel_picker("APPLIES NEXT GAME START" if self.backend.apply_next_launch else "BINDING SAVED")
            return None
        rows = self.rows()
        if action in ("up", "down"):
            self.index = (self.index + (-1 if action == "up" else 1)) % len(rows)
        elif action == "back" or (action == "accept" and rows[self.index] == "BACK"):
            if self.group:
                self.index = list(self.backend.groups).index(self.group)
                self.group = ""
            else:
                return "controls_back"
        elif self.group and rows[self.index] != "BACK" and action in ("left", "right", "accept"):
            f = self.backend.groups[self.group][self.index]
            supported = getattr(self.backend, "binding_choices", lambda *_: None)(f)
            if isinstance(supported, (set, frozenset)) and supported:
                if action == "accept":
                    self.picker = Picker(supported, self.values.get(f))
                    self.picker_field = f
                    self.notice = ""
                return None
            variants = tuple(self.backend.choices(f))
            step = -1 if action == "left" else 1
            self.values[f] = variants[(variants.index(self.values.get(f)) + step) % len(variants)]
        elif not self.group and action == "accept":
            if rows[self.index] == self.backend.apply_label:
                return "controls_apply"
            self.group, self.index = rows[self.index], 0
        return None
