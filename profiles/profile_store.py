"""R7: typed profile storage and dry-run resolution; never writes emulator configs."""
from argparse import ArgumentParser
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile


class ProfileError(ValueError):
    pass


@dataclass(frozen=True)
class Setting:
    kind: type
    backends: frozenset
    choices: tuple = ()

    def accepts(self, value):
        return type(value) is self.kind and (not self.choices or value in self.choices)


RA = frozenset({"retroarch64"})
PSP = frozenset({"ppsspp-modern"})
# R8 adapter qualification is separate. This catalog permits intent and preview only.
SETTINGS = {
    "launch.governor": Setting(str, RA | PSP | frozenset({"launch"}), ("ondemand", "performance")),
    "video.vsync": Setting(bool, RA),
    "video.filtering": Setting(bool, RA),
    "video.integer_scale": Setting(bool, RA),
    "psp.internal_scale": Setting(int, PSP, (1, 2)),
    "psp.texture_filtering": Setting(int, PSP, (1, 2, 3, 4)),
}
SCOPES = {"global": 0, "backend": 1, "system": 2, "game": 3}
KNOWN_BACKENDS = RA | PSP | frozenset({"launch"})
MAX_BYTES = 1024 * 1024


def _identity(value):
    return (isinstance(value, str) and 0 < len(value) <= 4096
            and not any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value))


def scope_key(scope, *parts):
    if scope not in SCOPES or len(parts) != SCOPES[scope] or not all(map(_identity, parts)):
        raise ProfileError("invalid scope or identity")
    # An upstream volume-qualified game identity is opaque; never split it on ":" or use a title.
    if parts and parts[0] not in KNOWN_BACKENDS:
        raise ProfileError("unsupported backend")
    return json.dumps([scope, *parts], ensure_ascii=True, separators=(",", ":"))


@dataclass
class Profiles:
    layers: dict
    warning: str | None = None

    def preview(self, backend, system, game, *, defaults=None, session=None):
        keys = [scope_key("global"), scope_key("backend", backend),
                scope_key("system", backend, system), scope_key("game", backend, system, game)]
        values = {}
        for source, layer in [("backend_default", _validate_values(defaults if defaults is not None else {}, backend)),
                              *[(scope, self.layers.get(key, {})) for scope, key in zip(SCOPES, keys)],
                              ("session", _validate_values(session if session is not None else {}, backend))]:
            for name, value in layer.items():
                if backend in SETTINGS[name].backends:
                    values[name] = {"value": value, "source": source, "applies": "next_launch"}
        return {"mode": "preview_only", "values": values, "warning": self.warning}


def _validate_values(data, backend=None):
    if not isinstance(data, dict):
        raise ProfileError("expected an object of settings")
    for key, value in data.items():
        setting = SETTINGS.get(key)
        if setting is None or not setting.accepts(value):
            raise ProfileError(f"unsupported setting or invalid value: {key}")
        if backend and backend not in setting.backends:
            raise ProfileError(f"{key} is not supported by {backend}")
    return data


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProfileError("duplicate JSON key")
        result[key] = value
    return result


def _parse(text):
    try:
        return json.loads(text, object_pairs_hook=_unique)
    except (ValueError, RecursionError) as error:
        raise ProfileError("invalid JSON") from error


def _decode(data):
    obj = _parse(data)
    if not isinstance(obj, dict) or type(obj.get("version")) is not int:
        raise ProfileError("invalid profile schema")
    if obj["version"] != 1:
        raise _UnsupportedVersion("unsupported profile schema version")
    if set(obj) != {"version", "layers"} or not isinstance(obj["layers"], dict):
        raise ProfileError("invalid profile schema")
    for key, layer in obj["layers"].items():
        parts = _parse(key)
        if (not isinstance(parts, list) or not parts or not isinstance(parts[0], str)
                or scope_key(parts[0], *parts[1:]) != key):
            raise ProfileError("invalid profile scope key")
        _validate_values(layer, parts[1] if len(parts) > 1 else None)
    return obj["layers"]


class _UnsupportedVersion(ProfileError):
    pass


class Store:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.primary = self.directory / "profiles.json"
        self.backup = self.directory / "profiles.last-good.json"

    def _check_directory(self):
        info = self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ProfileError("store directory must be private and owned by the current user")

    def _load_path(self, path):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ProfileError("profile files must be private regular files")
            data = file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ProfileError("profile file is too large")
        try:
            return _decode(data.decode("utf-8"))
        except UnicodeError as error:
            raise ProfileError("invalid profile encoding") from error

    def read(self):
        try:
            self._check_directory()
        except FileNotFoundError:
            return Profiles({})
        try:
            return Profiles(self._load_path(self.primary))
        except _UnsupportedVersion:
            # Never downgrade data written by a newer version.
            raise
        except (ProfileError, OSError) as first:
            try:
                return Profiles(self._load_path(self.backup), "Using last good profile; primary unavailable")
            except FileNotFoundError:
                if isinstance(first, FileNotFoundError):
                    return Profiles({})
                raise ProfileError("Primary invalid and no recovery copy; no changes made") from first
            except (ProfileError, OSError) as error:
                raise ProfileError("Profile and recovery copy are unavailable; no changes made") from error

    @contextmanager
    def _lock(self):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._check_directory()
        flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(self.directory / ".lock", flags, 0o600), "r+b") as lock:
            info = os.fstat(lock.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ProfileError("invalid lock file")
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    @staticmethod
    def _encode(layers):
        encoded = (json.dumps({"version": 1, "layers": layers}, sort_keys=True, indent=2) + "\n").encode("utf-8")
        if len(encoded) > MAX_BYTES:
            raise ProfileError("profile file is too large")
        return encoded

    def _atomic_write(self, path, payload):
        fd, temp = tempfile.mkstemp(prefix=".profiles-", dir=self.directory)
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(payload)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, path)
            dfd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        finally:
            try:
                os.unlink(temp)
            except FileNotFoundError:
                pass

    def edit(self, scope, parts, name, value=None, *, remove=False):
        key = scope_key(scope, *parts)
        backend = parts[0] if parts else None
        if remove:
            setting = SETTINGS.get(name)
            if setting is None or (backend and backend not in setting.backends):
                raise ProfileError("unsupported setting")
        else:
            _validate_values({name: value}, backend)
        self._change(key, {name: None if remove else value})

    def _change(self, key, changes):
        return self._change_layers({key: changes})

    def _change_layers(self, patches):
        with self._lock():
            profiles = self.read()
            previous = self._encode(profiles.layers)
            for key, changes in patches.items():
                layer = profiles.layers.setdefault(key, {})
                for name, value in changes.items():
                    if value is None:
                        layer.pop(name, None)
                    else:
                        layer[name] = value
                if not layer:
                    profiles.layers.pop(key)
            updated = self._encode(profiles.layers)
            if updated != previous or profiles.warning:
                self._atomic_write(self.backup, previous)
                self._atomic_write(self.primary, updated)
                profiles.warning = None
            return profiles

    @staticmethod
    def _game_view(profiles, backend, system, game):
        key = scope_key("game", backend, system, game)
        saved = dict(profiles.layers.get(key, {}))
        preview = profiles.preview(backend, system, game)
        if backend != "launch":
            shared_key = scope_key("game", "launch", system, game)
            shared = profiles.layers.get(shared_key, {})
            saved.update(shared)
            preview["values"].update(profiles.preview("launch", system, game)["values"])
        return {"saved": saved, "next_launch": preview}

    def read_game(self, backend, system, game):
        scope_key("game", backend, system, game)
        return self._game_view(self.read(), backend, system, game)

    def apply_game(self, backend, system, game, changes):
        """Apply one form submission atomically; null inherits, absent is unchanged."""
        key = scope_key("game", backend, system, game)
        if not isinstance(changes, dict) or not changes:
            raise ProfileError("expected at least one game setting")
        for name, value in changes.items():
            setting = SETTINGS.get(name)
            if setting is None or backend not in setting.backends:
                raise ProfileError("unsupported game setting")
            if value is not None:
                _validate_values({name: value}, backend)
        backend_patch = {k: v for k, v in changes.items() if k != "launch.governor"}
        patches = {key: backend_patch} if backend_patch else {}
        if "launch.governor" in changes:
            patches[scope_key("game", "launch", system, game)] = {"launch.governor": changes["launch.governor"]}
        return self._game_view(self._change_layers(patches), backend, system, game)


def _default_directory():
    config = os.getenv("XDG_CONFIG_HOME")
    root = Path(config) if config and Path(config).is_absolute() else Path.home() / ".config"
    return root / "rg52-quick-menu"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, default=_default_directory())
    commands = parser.add_subparsers(dest="command", required=True)
    preview = commands.add_parser("preview")
    preview.add_argument("backend")
    preview.add_argument("system")
    preview.add_argument("game")
    preview.add_argument("--session", default="{}")
    preview.add_argument("--defaults", default="{}")
    for cmd in ("read-game", "apply-game"):
        game_form = commands.add_parser(cmd)
        game_form.add_argument("backend")
        game_form.add_argument("system")
        game_form.add_argument("game")
        if cmd == "apply-game":
            game_form.add_argument("changes")
    for cmd in ("set", "inherit"):
        edit = commands.add_parser(cmd)
        edit.add_argument("scope", choices=SCOPES)
        edit.add_argument("setting", choices=SETTINGS)
        if cmd == "set":
            edit.add_argument("value")
        edit.add_argument("--backend")
        edit.add_argument("--system")
        edit.add_argument("--game")
    args = parser.parse_args()
    store = Store(args.store)
    try:
        if args.command == "preview":
            print(json.dumps(store.read().preview(args.backend, args.system, args.game,
                                                 defaults=_parse(args.defaults), session=_parse(args.session)),
                             indent=2, sort_keys=True))
        elif args.command in ("read-game", "apply-game"):
            identity = (args.backend, args.system, args.game)
            result = (store.read_game(*identity) if args.command == "read-game"
                      else store.apply_game(*identity, _parse(args.changes)))
            print(json.dumps(result, indent=2, sort_keys=True))
        else:
            identities = (args.backend, args.system, args.game)
            count = SCOPES[args.scope]
            if any(p is None for p in identities[:count]) or any(p is not None for p in identities[count:]):
                raise ProfileError("scope requires exactly the matching identity arguments")
            remove = args.command == "inherit"
            store.edit(args.scope, identities[:count], args.setting,
                       None if remove else _parse(args.value), remove=remove)
    except (OSError, ProfileError) as error:
        parser.exit(2, f"profile: {error}\n")


if __name__ == "__main__":
    main()
