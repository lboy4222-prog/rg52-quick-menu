"""Adapter from the root-owned display worker to the unprivileged profile CLI."""
import json
import os
from pathlib import Path
import pwd
import stat
import subprocess

from sidebar_performance import route

HELPER = Path("/usr/lib/rg52-quick-menu/profile_store.py")


def private_file(path, uid):
    info = path.lstat()
    return stat.S_ISREG(info.st_mode) and info.st_uid == uid and not info.st_mode & 0o077


def proc_fields(pid):
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()


def descendant(pid, ancestor, ticks):
    try:
        for _ in range(24):
            fields = proc_fields(pid)
            if pid == ancestor:
                return int(fields[19]) == ticks
            pid = int(fields[1])
            if pid <= 1:
                break
    except (OSError, ValueError, IndexError):
        pass
    return False


class Profile:
    def __init__(self, target, account, store, guard):
        self.backend, self.system, self.identity = target
        self.account, self.store, self.guard = account, store, guard

    def request(self, action, patch=None):
        try:
            if not self.guard():
                raise ValueError("session changed")
            argv = ["/usr/bin/python3", "-I", "-B", str(HELPER)]
            if self.store:
                argv.extend(["--store", self.store])
            argv.extend([action, self.backend, self.system, self.identity])
            if patch is not None:
                argv.append(json.dumps(patch))
            result = subprocess.run(argv, check=True, capture_output=True, timeout=2,
                                    user=self.account.pw_uid, group=self.account.pw_gid, extra_groups=[],
                                    env={"HOME": self.account.pw_dir, "PATH": "/usr/bin:/bin"})
            view = json.loads(result.stdout)
            return view["saved"]
        except (subprocess.SubprocessError, KeyError, TypeError) as error:
            raise ValueError("profile helper failed") from error

    def read(self):
        return self.request("read-game")

    def save(self, patch):
        self.request("apply-game", patch)


def load_profile(record, registry, guard):
    target = route(record)
    if target is None:
        return None
    try:
        ark = pwd.getpwnam("ark")
        if not private_file(registry, ark.pw_uid):
            return None
        for path, predicate in ((HELPER.parent, stat.S_ISDIR), (HELPER, stat.S_ISREG)):
            info = path.lstat()
            if info.st_uid or info.st_mode & 0o022 or not predicate(info.st_mode):
                return None
        pid = record["frontend_pid"]
        if type(pid) is not int or pid <= 1 or not descendant(pid, pid, record["frontend_start_ticks"]):
            return None
        proc = Path(f"/proc/{pid}")
        if proc.stat().st_uid != ark.pw_uid or Path(os.readlink(proc / "exe")) != Path("/usr/bin/emulationstation/emulationstation"):
            return None
        env = dict(part.split(b"=", 1) for part in (proc / "environ").read_bytes().split(b"\0") if b"=" in part)
        if env.get(b"RG52_SAVED_PROFILES") != b"1":
            return None
        store = os.fsdecode(env.get(b"RG52_SAVED_PROFILE_STORE", b""))
        if not store:
            # Match the Profile Store default and never inherit the display worker's home.
            xdg = os.fsdecode(env.get(b"XDG_CONFIG_HOME", b""))
            if xdg:
                store = str(Path(xdg) / "rg52-quick-menu")
        if store and not os.path.isabs(store):
            return None
        return Profile(target, ark, store, guard)
    except (OSError, KeyError, ValueError):
        return None
