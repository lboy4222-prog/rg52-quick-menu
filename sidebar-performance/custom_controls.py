"""Native PortMaster mouse/key mapping for a verified, scoped custom game."""
import hashlib
import json
import os
from pathlib import Path
import pwd
import stat
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from scope_control import active_scope, REGISTRY
from portmaster_exit import HELPERS, portmaster_mappers
from pointer_tuning import SPEED, DEADZONE, custom_directives
from keyboard_picker import NATIVE_KEYS, action_label

POWDER = "/roms/ports/The Powder Toy.sh"
DIGEST = "0b326f424a9fbe74dbfd3be2cdcceb6b15e8df59a771c48ea4604692c6ebf7a9"
IDENTITY = "ports:" + POWDER
PORTMASTER = Path("/opt/system/Tools/PortMaster")
GROUPS = {
    "BUTTONS": ("a", "b", "x", "y"),
    "D-PAD": ("up", "down", "left", "right"),
    "ANALOG STICKS": ("pointer", "pointer_speed", "pointer_deadzone"),
    "SHOULDERS": ("l1", "r1", "l2", "r2"),
}
KEYS = {key: action_label(key) for key in sorted(NATIVE_KEYS["v2"])}
STICKS = {"left_analog": "LEFT STICK", "right_analog": "RIGHT STICK"}


GENERIC_GROUPS = GROUPS


def choices(field, known=True):
    if field == "pointer_speed":
        return {None: "BALANCED", **{k: v for k, v in SPEED.items() if k != "balanced"}}
    if field == "pointer_deadzone":
        return {None: "MEDIUM", **{k: v for k, v in DEADZONE.items() if k != "medium"}}
    return {None: "UNBOUND", **(STICKS if field == "pointer" else KEYS)}


def validate(data, known=True):
    fields = {f for group in (GROUPS if known else GENERIC_GROUPS).values() for f in group}
    if (not isinstance(data, dict) or not set(data) <= fields or
            any((v is not None and (not isinstance(v, str) or v not in choices(k, known)))
                for k, v in data.items())):
        raise ValueError("Unrecognized controller binding")
    return {k: v for k, v in data.items() if v is not None}


def config(data):
    data = validate(data)
    rows = ["[config]", *[f"{name} = {value}" for name, value in custom_directives(data).items()],
            "", "[controls]", "overlay = clear"]
    for field, value in sorted(data.items()):
        if field in ("pointer_speed", "pointer_deadzone"):
            continue
        if field == "pointer":
            rows.append(f"{value} = mouse_movement")
        elif value == ";":
            rows.append(f"{field} =;")
        elif value == "'":
            rows.append(f'{field} = "{value}"')
        else:
            rows.append(f"{field} = {value}")
    return "\n".join(rows) + "\n"


def launcher(identity):
    if not isinstance(identity, str) or not identity.startswith("ports:/"):
        return None
    path = Path(identity.removeprefix("ports:"))
    if (path.parent not in (Path("/roms/ports"), Path("/roms2/ports")) or
            path.suffix.casefold() != ".sh" or len(path.name) > 255 or
            any(ord(ch) < 32 for ch in path.name)):
        return None
    return path


def known_powder(identity):
    if identity != IDENTITY:
        return False
    try:
        with open(POWDER, "rb") as f:
            return hashlib.sha256(f.read(4097)).hexdigest() == DIGEST
    except OSError:
        return False


def eligible(record, pid):
    identity = record.get("game_identity")
    path = launcher(identity)
    if path is None or not active_scope(record, pid):
        return False
    if identity == IDENTITY:
        return known_powder(identity)
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
            return False
        # Managed ports retain their own mapper even when it has no
        # editable profile. Generic mouse mode is for bare custom launchers.
        with path.open("rb") as f:
            body = f.read(65537).lower()
        return (len(body) <= 65536 and
                all(token not in body for token in (b"portmaster", b"gptokeyb", b"control.txt")))
    except OSError:
        return False


def has_stock_mapper(record, ignore=None):
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) == ignore:
            continue
        try:
            if (p / "comm").read_text().strip() in HELPERS and active_scope(record, int(p.name)):
                return True
        except (OSError, ValueError):
            continue
    return False


def offer_custom(record, pid, valid):
    if not eligible(record, pid) or next(portmaster_mappers(record, pid), None) is not None:
        return None
    if has_stock_mapper(record):
        # May be our no-target mapper. Identify only helpers whose argument
        # list is our private scratch config; all others keep priority.
        own = any_bare_mapper(record)
        if own is None or has_stock_mapper(record, own):
            return None
    return CustomControls(record, pid, valid)


def any_bare_mapper(record):
    seen = []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            if (p / "comm").read_text().strip() != "gptokeyb2" or not active_scope(record, int(p.name)):
                continue
            args = (p / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
            # Our mapper is started with no target and a private temp config.
            if (len(args) == 3 and args[1] == b"-c"
                    and args[2].startswith(b"/tmp/rg52-controls-")
                    and args[2].endswith(b"/controls.ini")):
                seen.append(int(p.name))
        except (OSError, ValueError):
            continue
    return seen[0] if len(seen) == 1 else None


def private_read(path):
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_size > 8192):
            raise ValueError("Invalid control profile")
        return validate(json.loads(f.read(8193)))


def profile_path(account, identity=IDENTITY):
    if launcher(identity) is None:
        raise ValueError("Unsupported custom game path")
    name = "powder-toy" if identity == IDENTITY else hashlib.sha256(os.fsencode(identity)).hexdigest()
    return Path(account.pw_dir) / ".config/rg52-quick-menu/controls" / (name + ".json")


def read_profile(path):
    try:
        return private_read(path)
    except FileNotFoundError:
        return {}


def save_profile(path, data):
    data = validate(data)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(json.dumps(data).encode())
            f.flush()
            os.fsync(f.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def mapper_spec(path, scratch):
    mapper = PORTMASTER / "gptokeyb2"
    lib = PORTMASTER / "libinterpose.aarch64.so"
    db = PORTMASTER / "gamecontrollerdb.txt"
    for p in (mapper, lib, db):
        if not p.is_file():
            raise ValueError("PortMaster mapper unavailable")
    # No target name, kill flag, sudo, global user config, or hotkey override.
    return [str(mapper), "-c", str(path)], {
        "HOME": str(scratch), "PATH": "/usr/bin:/bin", "LANG": "C",
        "LD_PRELOAD": str(lib), "SDL_GAMECONTROLLERCONFIG_FILE": str(db),
    }


def stop_mapper(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def run_scoped(args, env, account, record):
    """Only the native mapper is restarted; the launch command stays the same."""
    game = subprocess.Popen(args, env=env)
    mapper = None
    last = None
    identity = record["game_identity"]
    known = known_powder(identity)
    path = profile_path(account, identity)
    def terminate(*_):
        raise SystemExit(143)
    old = signal.signal(signal.SIGTERM, terminate)
    try:
        with TemporaryDirectory(prefix="rg52-controls-", dir="/tmp") as tmp:
            scratch = Path(tmp)
            conf = scratch / "controls.ini"
            while True:
                try:
                    return game.wait(timeout=0.35)
                except subprocess.TimeoutExpired:
                    pass
                try:
                    current = json.loads(REGISTRY.read_text())
                    if current.get("session_id") != record["session_id"] or not active_scope(current, os.getpid()):
                        stop_mapper(mapper)
                        return game.wait()
                    desired = validate(read_profile(path), known)
                    if desired and has_stock_mapper(current, mapper.pid if mapper else None):
                        stop_mapper(mapper)
                        mapper = None
                        last = None
                        continue
                    if desired == last:
                        continue
                    stop_mapper(mapper)
                    mapper = None
                    last = desired
                    if any(k not in ("pointer_speed", "pointer_deadzone") for k in desired):
                        conf.write_text(config(desired))
                        argv, mapper_env = mapper_spec(conf, scratch)
                        mapper = subprocess.Popen(argv, env=mapper_env, stdin=subprocess.DEVNULL)
                        print("CONTROLS MAPPER LOADED", flush=True)
                except (OSError, ValueError):
                    stop_mapper(mapper)
                    mapper = None
                    print("CONTROLS MAPPER UNAVAILABLE", flush=True)
                    return game.wait()
    finally:
        signal.signal(signal.SIGTERM, old)
        stop_mapper(mapper)


class CustomControls:
    apply_label = "SAVE AND APPLY"
    apply_next_launch = False

    def __init__(self, record, pid, valid):
        self.record, self.pid, self.valid = record, pid, valid
        self.known = known_powder(record["game_identity"])
        self.groups = GROUPS if self.known else GENERIC_GROUPS
        self.summary = "MOUSE KEYBOARD WASD" if self.known else "MOUSE KEYBOARD MODE"

    def call(self, action, data=None):
        if not self.valid() or not eligible(self.record, self.pid):
            raise ValueError("Game session changed")
        account = pwd.getpwnam("ark")
        args = ["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()),
                action, self.record["session_id"], str(self.pid)]
        if data is not None:
            validate(data, self.known)
            args.append(json.dumps(data))
        try:
            result = subprocess.run(args, capture_output=True, check=True, timeout=2,
                                    user=account.pw_uid, group=account.pw_gid, extra_groups=[],
                                    env={"HOME": account.pw_dir, "PATH": "/usr/bin:/bin"})
            return json.loads(result.stdout)
        except (subprocess.SubprocessError, ValueError) as e:
            raise ValueError("Could not load or save controls") from e

    def read(self):
        return self.call("read")

    def save(self, data):
        self.call("save", data)

    def choices(self, field):
        return choices(field, self.known)

    def binding_choices(self, field):
        return None if field.startswith("pointer") else frozenset(KEYS) | {None}

    def assign(self, field, value):
        if value not in (self.binding_choices(field) or ()):
            raise ValueError("Not a keyboard or mouse binding")
        self.call("assign", {field: value})


if __name__ == "__main__":
    account = pwd.getpwnam("ark")
    record = json.loads(REGISTRY.read_text())
    action, sid, pid = sys.argv[1:4]
    if os.getuid() != account.pw_uid or os.geteuid() != account.pw_uid:
        sys.exit("Not the game user")
    if sid != record.get("session_id") or not eligible(record, int(pid)):
        sys.exit("Wrong game session")
    known = known_powder(record["game_identity"])
    path = profile_path(account, record["game_identity"])
    if action == "save" and len(sys.argv) == 5:
        save_profile(path, validate(json.loads(sys.argv[4]), known))
    elif action == "assign" and len(sys.argv) == 5:
        change = json.loads(sys.argv[4])
        validate(change, known)
        if len(change) != 1 or any(field.startswith("pointer") for field in change):
            sys.exit("Not one keyboard or mouse binding")
        save_profile(path, {**read_profile(path), **change})
    elif action != "read" or len(sys.argv) != 4:
        sys.exit("Unknown action")
    print(json.dumps(validate(read_profile(path), known)))
