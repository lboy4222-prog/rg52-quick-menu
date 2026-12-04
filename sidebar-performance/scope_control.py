"""Find and stop only the systemd scope for the current stock custom-port session."""
from pathlib import Path
import subprocess

from sidebar_performance import session_key

REGISTRY = Path("/run/rg52-session/session.json")
PREFIX = "rg52-custom-game-"


def scope_name(record):
    if session_key(record) is None or record.get("source_system") != "ports":
        return None
    sid = record.get("session_id")
    return PREFIX + sid + ".scope"


def member(pid, unit):
    if type(pid) is not int or pid <= 1:
        return False
    try:
        return "0::/system.slice/" + unit in Path(f"/proc/{pid}/cgroup").read_text().splitlines()
    except OSError:
        return False


def active_scope(record, game_pid):
    unit = scope_name(record)
    return unit if unit and member(game_pid, unit) else None


def session_display_process(record, pid, descendant):
    """A port can detach from its launcher without leaving the game scope."""
    frontend = record.get("frontend_pid")
    ticks = record.get("frontend_start_ticks")
    if (session_key(record) is None or type(frontend) is not int or frontend <= 1
            or type(pid) is not int or pid <= 1 or pid == frontend):
        return False
    if descendant(pid, frontend, ticks):
        return True
    # Only a still-live frontend and the exact current custom-port scope
    # can replace the ancestry proof. A generic DRM client is not enough.
    return bool(active_scope(record, pid) and descendant(frontend, frontend, ticks))


def stop_scope(record, game_pid, expected, valid):
    if not expected or not valid() or active_scope(record, game_pid) != expected:
        return False
    return subprocess.run(["/usr/bin/systemctl", "stop", "--", expected],
                          check=False, timeout=7).returncode == 0
