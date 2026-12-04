"""Native mouse tuning scales: v1 divides raw input, v2 multiplies normalized input."""
import re

SPEED = {"fine": "FINE", "balanced": "BALANCED", "fast": "FAST"}
DEADZONE = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH"}
PACE = {"quick": "QUICK", "even": "EVEN", "steady": "STEADY"}
V2_SCALE = {"fine": 5, "balanced": 9, "fast": 15}
V1_SCALE = {"fine": 6144, "balanced": 3640, "fast": 2184}
BUFFER = {"low": 4096, "medium": 7168, "high": 10240}
INTERVAL = {"quick": 16, "even": 24, "steady": 32}
NAMES = ("pointer_speed", "pointer_pacing", "pointer_deadzone")


def custom_directives(data):
    return {
        "deadzone_mode": "scaled_radial",
        "deadzone_x": BUFFER[data.get("pointer_deadzone", "medium")],
        "deadzone_y": BUFFER[data.get("pointer_deadzone", "medium")],
        "deadzone_scale": V2_SCALE[data.get("pointer_speed", "balanced")],
        "mouse_delay": 16,
    }


def port_options(field):
    variants = {"pointer_speed": SPEED, "pointer_pacing": PACE, "pointer_deadzone": DEADZONE}
    return {None: "ORIGINAL", **variants[field]}


def relevant_fields(data, raw, flavor):
    if not has_mouse_axes(data):
        return ()
    try:
        tuning_lines(raw, flavor)
    except ValueError:
        return ()
    return NAMES if dedicated_mouse_axes(raw, data) else NAMES[:2]


def dedicated_mouse_axes(raw, data):
    # The native thresholds are shared. Only expose them if every declared
    # analog action in this mapper is relative pointer motion.
    for line in raw.splitlines():
        key = line.lstrip().lower()
        if key.startswith(b"[controls:"):
            return False
        if b"=" not in key:
            continue
        field = key.split(b"=", 1)[0].strip().decode("ascii", errors="ignore")
        if field == "deadzone":
            return False
        if field.startswith(("left_analog", "right_analog")):
            if field not in data or not (data[field][1] or "").startswith("mouse_movement"):
                return False
    return True


def has_mouse_axes(data):
    return any(key.startswith(("left_analog", "right_analog")) and value[1]
               and value[1].startswith("mouse_movement") for key, value in data.items())


NUMERIC = re.compile(rb'^([ \t]*)(mouse_scale|deadzone_scale|mouse_delay|deadzone_x|deadzone_y)([ \t]*=[ \t]*)("?)([0-9]+)\4([ \t]*(?:[#;][^\r\n]*)?)(\r?\n)?$')


def tuning_lines(raw, flavor):
    if flavor not in ("v1", "v2"):
        raise ValueError("Unknown native mapper")
    found = {}
    lines = raw.splitlines(keepends=True)
    insert = 0
    section = None
    for i, line in enumerate(lines):
        stripped = line.strip().lower()
        if stripped.startswith(b"["):
            section = stripped
            if section == b"[config]":
                insert = i + 1
        if section not in (None, b"[config]"):
            continue
        key = stripped.split(b"=", 1)[0].strip()
        if key not in (b"mouse_scale", b"deadzone_scale", b"mouse_delay", b"deadzone_x", b"deadzone_y"):
            continue
        if flavor == "v1" and key == b"deadzone_scale":
            continue
        logical = {b"mouse_delay": "pointer_pacing", b"deadzone_x": "deadzone_x",
                   b"deadzone_y": "deadzone_y"}.get(key, "pointer_speed")
        match = NUMERIC.fullmatch(line)
        if not match or logical in found:
            raise ValueError("Ambiguous native pointer tuning")
        found[logical] = (i, match)
    if flavor == "v1" and section is not None:
        raise ValueError("Unknown legacy config layout")
    if flavor == "v2" and section is not None and not insert:
        raise ValueError("Native config section missing")
    return lines, found, insert


def numeric(found, field):
    return int(found[field][1][5]) if field in found else None


def port_values(raw, original, flavor, available=NAMES[:2]):
    _, now, _ = tuning_lines(raw, flavor)
    _, old, _ = tuning_lines(original, flavor)
    scale = V1_SCALE if flavor == "v1" else V2_SCALE
    values = {}
    for field, options in (("pointer_speed", scale), ("pointer_pacing", INTERVAL)):
        n = numeric(now, field)
        values[field] = (None if n == numeric(old, field) else
                         next((k for k, v in options.items() if v == n), None))
    if "pointer_deadzone" in available:
        x, y = numeric(now, "deadzone_x"), numeric(now, "deadzone_y")
        ox, oy = numeric(old, "deadzone_x"), numeric(old, "deadzone_y")
        values["pointer_deadzone"] = (None if (x, y) == (ox, oy) or x != y else
                                      next((k for k, v in BUFFER.items() if v == x), None))
    return {key: values[key] for key in available}


def apply_port_tuning(raw, original, changes, flavor):
    lines, found, insert = tuning_lines(raw, flavor)
    _, baseline, _ = tuning_lines(original, flavor)
    if not set(changes) <= set(NAMES):
        raise ValueError("Not a pointer setting")
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    pending = []
    numeric_changes = {}
    for field, val in changes.items():
        if val not in port_options(field):
            raise ValueError("Unknown pointer preset")
        if field == "pointer_deadzone":
            for axis in ("deadzone_x", "deadzone_y"):
                numeric_changes[axis] = (val, BUFFER, axis.encode())
        elif field == "pointer_pacing":
            numeric_changes[field] = (val, INTERVAL, b"mouse_delay")
        else:
            numeric_changes[field] = (val, V1_SCALE if flavor == "v1" else V2_SCALE,
                                      b"mouse_scale" if flavor == "v1" else b"deadzone_scale")
    for field, (val, overrides, key) in numeric_changes.items():
        # Original means restore exact original line only when undoing a
        # known sidebar preset. Leave other native values untouched.
        entry = found.get(field)
        if val is None:
            if entry and numeric(found, field) in overrides.values() and numeric(found, field) != numeric(baseline, field):
                lines[entry[0]] = (baseline[field][1][0] if field in baseline else b"")
            continue
        if entry:
            i, m = entry
            lines[i] = m[1] + m[2] + m[3] + m[4] + str(overrides[val]).encode() + m[4] + m[6] + (m[7] or b"")
        else:
            pending.append(key + b" = " + str(overrides[val]).encode() + newline)
    if pending and insert and not lines[insert - 1].endswith(b"\n"):
        lines[insert - 1] += newline
    lines[insert:insert] = pending
    return b"".join(lines)
