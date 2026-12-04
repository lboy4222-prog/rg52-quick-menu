"""Read and edit only existing, verified, simple PortMaster gameplay bindings."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys
from tempfile import NamedTemporaryFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from portmaster_exit import portmaster_mappers
from scope_control import active_scope
from pointer_tuning import NAMES, apply_port_tuning, port_options, port_values, relevant_fields
from keyboard_picker import ALIASES, NATIVE_KEYS, action_label

MAX_BYTES = 65536
GROUPS = {
    "BUTTONS": ("a", "b", "x", "y"),
    "D-PAD": ("up", "down", "left", "right"),
    "SHOULDERS": ("l1", "r1", "l2", "r2"),
    "LEFT STICK": ("left_analog", "left_analog_up", "left_analog_down", "left_analog_left", "left_analog_right"),
    "RIGHT STICK": ("right_analog", "right_analog_up", "right_analog_down", "right_analog_left", "right_analog_right"),
}
LINE = re.compile(rb'^(\s*([a-z0-9_]+)\s*=\s*)("?)(;|[^\s"#;]+)\3([ \t]*(?:[#;][^\r\n]*)?)(\r?\n)?$')
SAFE = re.compile(r"(?:[a-z0-9]|space|shift|ctrl|tab|up|down|left|right|\[|\]|mouse_(?:left|right|middle|slow|movement(?:_(?:left|right|up|down))?|wheel_up|wheel_down))", re.ASCII)
STICK = {"left_analog", "right_analog"}
FIELD_KEYS = {x for group in GROUPS.values() for x in group}


def snapshot(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise ValueError("Not a readable native mapping")
        raw = f.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Native mapping too large")
        return raw, (info.st_dev, info.st_ino, hashlib.sha256(raw).hexdigest())


def bindings(raw):
    lines = raw.splitlines(keepends=True)
    result = {}
    seen = set()
    repeated = set()
    section = None
    for idx, line in enumerate(lines):
        if line.lstrip().startswith(b"["):
            section = line.strip().lower()
        if section not in (None, b"[controls]"):
            continue
        # Duplicates, combos, and state-specific overrides are never rewritten.
        name = line.split(b"=", 1)[0].strip().decode("ascii", errors="ignore")
        if name not in FIELD_KEYS:
            continue
        if name in seen:
            repeated.add(name)
        seen.add(name)
        m = LINE.fullmatch(line)
        if m:
            raw_value = m[4].decode("ascii", errors="ignore")
            value = ALIASES.get(raw_value, raw_value)
            if (value in NATIVE_KEYS["v2"] or SAFE.fullmatch(value)) and (name not in STICK or value == "mouse_movement"):
                result[name] = (idx, value, m)
    for name in repeated:
        result.pop(name, None)
    return lines, result


DIGITAL = set(GROUPS["BUTTONS"] + GROUPS["D-PAD"] + GROUPS["SHOULDERS"])


def editable(raw):
    lines, data = bindings(raw)
    declared = {line.split(b"=", 1)[0].strip().decode("ascii", errors="ignore")
                for line in lines if b"=" in line}
    for field in sorted(DIGITAL - declared):
        data[field] = (-1, None, None)
    return lines, data


def candidates(field, data, flavor="v1"):
    current = data[field][1]
    if field in STICK or (current and current.startswith("mouse_movement_")):
        return (current,)
    outputs = tuple(sorted(NATIVE_KEYS[flavor]))
    return tuple(dict.fromkeys(((current,) if current not in outputs else ()) + outputs))


def apply(raw, patch, original=None, flavor="v1"):
    lines, data = editable(raw)
    added = []
    if not isinstance(patch, dict) or not set(patch) <= set(data):
        raise ValueError("Unknown native binding")
    for key, value in patch.items():
        if value not in candidates(key, data, flavor):
            raise ValueError("Unsupported output for native binding")
        idx, old, m = data[key]
        if value != old:
            if m is None:
                rendered = f'{key} = "{value}"' if value == "'" and flavor == "v2" else f"{key} = {value}"
                added.append((f"{key} =;" if value == ";" else rendered).encode())
            elif value == ";":
                # inih treats a semicolon preceded by whitespace as a comment.
                lines[idx] = m[1].rstrip() + b";" + m[5] + (m[6] or b"")
            else:
                quote = b'"' if value == "'" and flavor == "v2" else m[3]
                lines[idx] = m[1] + quote + value.encode() + quote + m[5] + (m[6] or b"")
    if added:
        newline = b"\r\n" if b"\r\n" in raw else b"\n"
        insert = 0
        for idx, line in enumerate(lines):
            if line.strip().lower() == b"[controls]":
                insert = idx + 1
                if not line.endswith(b"\n"):
                    lines[idx] += newline
                break
        lines[insert:insert] = [line + newline for line in added]
    return b"".join(lines)


def game_file(rom, exe, cwd, args):
    roots = (Path("/roms/ports"), Path("/roms2/ports"))
    if args.count("-c") != 1:
        return None
    idx = args.index("-c") + 1
    if idx == len(args):
        return None
    candidate = Path(args[idx])
    if candidate.suffix.lower() not in (".gptk", ".ini"):
        return None
    if not candidate.is_absolute():
        candidate = cwd / candidate
    try:
        path = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    for root in roots:
        if (rom.parent != root or not exe.is_relative_to(root)
                or not path.is_relative_to(root)):
            continue
        game = exe.relative_to(root).parts
        mapping = path.relative_to(root).parts
        if (len(game) >= 2 and len(mapping) >= 2 and game[0] == mapping[0]
                and game[0].casefold() != "portmaster"):
            return path
    return None


def label(value):
    symbols = {"[": "LEFT BRACKET", "]": "RIGHT BRACKET",
               "mouse_movement_left": "MOUSE LEFT", "mouse_movement_right": "MOUSE RIGHT",
               "mouse_movement_up": "MOUSE UP", "mouse_movement_down": "MOUSE DOWN"}
    if value is None:
        return "UNBOUND"
    return symbols.get(value, action_label(value))


@dataclass
class PortControls:
    path: Path
    receipt: tuple
    data: dict
    current: object
    original: dict
    settings: dict
    flavor: str
    summary = "PORTMASTER KEYBOARD MOUSE"
    apply_label = "SAVE FOR NEXT START"
    apply_next_launch = True

    @property
    def groups(self):
        groups = {name: tuple(f for f in fields if f in self.data)
                  for name, fields in GROUPS.items() if any(f in self.data for f in fields)}
        if self.settings:
            groups["POINTER TUNING"] = tuple(self.settings)
        return groups

    def read(self):
        return {**{k: v[1] for k, v in self.data.items()}, **self.settings}

    def choices(self, field):
        if field in self.settings:
            return port_options(field)
        return {choice: label(choice) for choice in candidates(field, self.data, self.flavor)}

    def binding_choices(self, field):
        if field in self.settings:
            return None
        current = self.data[field][1]
        if field in STICK or (current and current.startswith("mouse_movement_")):
            return None
        return NATIVE_KEYS[self.flavor]

    def assign(self, field, value):
        if value not in (self.binding_choices(field) or ()):
            raise ValueError("Not a native keyboard or mouse binding")
        self.save({field: value})

    def save(self, data):
        if not self.current():
            raise ValueError("Port mapping changed")
        user = pwd.getpwnam("ark")
        argv = ["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()), str(self.path), self.flavor]
        try:
            subprocess.run(argv, input=json.dumps([self.receipt, data]), text=True, check=True,
                           capture_output=True, timeout=2, user=user.pw_uid,
                           group=user.pw_gid, extra_groups=[], env={"PATH": "/usr/bin:/bin"})
            raw, self.receipt = snapshot(self.path)
            _, self.data = editable(raw)
            self.settings.update({name: data[name] for name in self.settings if name in data})
        except (OSError, subprocess.SubprocessError) as error:
            raise ValueError("Port mapping save failed") from error


def discover(session, pid, valid):
    try:
        if not active_scope(session, pid):
            return None
        options = list(portmaster_mappers(session, pid))
        if len(options) != 1:
            return None
        started, mapper, args = options[0]
        if not active_scope(session, int(mapper.name)):
            return None
        exe = Path(os.readlink(f"/proc/{pid}/exe"))
        cwd = Path(os.readlink(mapper / "cwd"))
        ident = session.get("game_identity", "")
        if not ident.startswith("ports:"):
            return None
        path = game_file(Path(ident[6:]), exe, cwd, args)
        if path is None:
            return None
        raw, receipt = snapshot(path)
        _, saved = bindings(raw)
        if not saved:
            return None
        _, data = editable(raw)
        original = original_mapping(path, raw)
        _, baseline = bindings(original)
        mapper_name = Path(os.readlink(mapper / "exe")).name
        flavor = "v2" if mapper_name.startswith("gptokeyb2") else "v1"
        settings = {}
        available = relevant_fields(data, raw, flavor)
        if available:
            try:
                settings = port_values(raw, original, flavor, available)
            except ValueError:
                pass

        def current():
            return valid() and list(portmaster_mappers(session, pid)) == [(started, mapper, args)]
        return PortControls(path, receipt, data, current, baseline, settings, flavor)
    except (OSError, ValueError, IndexError):
        return None


def baseline_path(path):
    return path.with_name("." + path.name + ".rg52-original")


def original_mapping(path, raw):
    try:
        return snapshot(baseline_path(path))[0]
    except FileNotFoundError:
        return raw


def replace(path, receipt, patch, flavor="v1"):
    raw, actual = snapshot(path)
    if tuple(receipt) != actual:
        raise ValueError("Mapping changed since sidebar opened")
    original = original_mapping(path, raw)
    tuning = {key: value for key, value in patch.items() if key in NAMES}
    gameplay = {key: value for key, value in patch.items() if key not in NAMES}
    updated = apply(raw, gameplay, bindings(original)[1], flavor)
    if tuning:
        if not set(tuning) <= set(relevant_fields(bindings(raw)[1], raw, flavor)):
            raise ValueError("Native pointer tuning unavailable")
        updated = apply_port_tuning(updated, original, tuning, flavor)
    if raw == updated:
        return
    backup = baseline_path(path)
    try:
        with backup.open("xb") as saved:
            saved.write(raw)
            saved.flush()
            os.fsync(saved.fileno())
    except FileExistsError:
        snapshot(backup)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(updated)
            f.flush()
            os.fsync(f.fileno())
            if snapshot(path)[1] != actual:
                raise ValueError("Mapping changed before save")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


if __name__ == "__main__":
    account = pwd.getpwnam("ark")
    if os.getuid() != account.pw_uid or os.geteuid() != account.pw_uid:
        sys.exit("Not the game user")
    path = Path(sys.argv[1])
    receipt, patch = json.loads(sys.stdin.read(MAX_BYTES))
    replace(path, receipt, patch, sys.argv[2])
