"""Opt-in stock Ports launch boundary. No game-specific configuration."""
import json
import os
from pathlib import Path
import pwd
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scope_control import REGISTRY, scope_name
from custom_controls import eligible, launcher, run_scoped

PYTHON = "/usr/bin/python3"
HELPER = "/usr/lib/rg52-quick-menu/scope_launch.py"
MAX_ENV = 256 * 1024


def permitted_command(args):
    # Stock EmulationStation launches absolute shell scripts. Preserve the one
    # already supported nested native quit helper for Powder Toy.
    if len(args) == 1:
        return args[0]
    if len(args) == 6 and args[:5] == [PYTHON, "-I", "-B",
            "/usr/lib/rg52-quick-menu/launch_quit.py", "port"]:
        return args[-1]
    return None


def launch(args):
    account = pwd.getpwnam("ark")
    if os.getuid() != account.pw_uid or os.geteuid() != account.pw_uid or not args:
        raise SystemExit("Port scope launcher must run as the normal game user")
    rom = permitted_command(args)
    try:
        record = json.loads(REGISTRY.read_text())
        unit = scope_name(record)
    except (OSError, ValueError):
        unit = None
    if (not unit or not rom or not os.path.isabs(rom) or
            record.get("game_identity") != "ports:" + rom or not rom.lower().endswith(".sh")):
        os.execv(args[0], args)
    # Transport the original environment through stdin, not privileged env or
    # command-line arguments. The child restores it *after* dropping privileges.
    payload = json.dumps({"args": args, "env": dict(os.environ)}).encode()
    if len(payload) > MAX_ENV:
        os.execv(args[0], args)
    argv = ["/usr/bin/sudo", "-n", "/usr/bin/systemd-run", "--quiet", "--scope",
            "--unit=" + unit, "--property=KillMode=control-group",
            "--property=TimeoutStopSec=2s", "/usr/bin/setpriv",
            "--reuid=" + str(account.pw_uid), "--regid=" + str(account.pw_gid),
            "--init-groups", PYTHON, "-I", "-B", HELPER, "--child"]
    if subprocess.run(["/usr/bin/sudo", "-n", "-l", "--", *argv[2:]],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode:
        os.execv(args[0], args)
    # Never retry outside the scope after systemd-run is attempted: a nonzero
    # result may be the game's own exit, including a confirmed Force Exit.
    return subprocess.run(argv, input=payload, check=False).returncode


def child():
    account = pwd.getpwnam("ark")
    if os.geteuid() != account.pw_uid or os.getuid() != account.pw_uid:
        raise SystemExit("Refusing to run the port as a privileged user")
    data = sys.stdin.buffer.read(MAX_ENV + 1)
    if not data or len(data) > MAX_ENV:
        raise SystemExit("Invalid scope launch packet")
    packet = json.loads(data)
    args, env = packet["args"], packet["env"]
    if not permitted_command(args) or not os.path.isabs(args[0]):
        raise SystemExit("Unrecognized stock port command")
    fd = os.open("/dev/null", os.O_RDONLY)
    if fd != 0:
        os.dup2(fd, 0)
        os.close(fd)
    try:
        record = json.loads(REGISTRY.read_text())
    except (OSError, ValueError):
        record = {}
    if launcher(record.get("game_identity")) == Path(permitted_command(args)) and eligible(record, os.getpid()):
        return run_scoped(args, env, account, record)
    os.execve(args[0], args, env)


if __name__ == "__main__":
    if sys.argv[1:] == ["--child"]:
        raise SystemExit(child())
    else:
        raise SystemExit(launch(sys.argv[1:]))
