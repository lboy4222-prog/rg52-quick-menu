"""Session-scoped equivalent of PortMaster's stock forced-exit hotkey."""
import os
from pathlib import Path
import re
import signal

from sidebar_profile import descendant, proc_fields

HELPERS = {
    "gptokeyb": "-sudokill", "gptokeyb.armhf": "-sudokill",
    "gptokeyb2": "-Z", "gptokeyb2.armhf": "-Z",
}
ROOTS = {Path("/opt/system/Tools/PortMaster"), Path("/roms/ports/PortMaster"),
         Path("/roms2/ports/PortMaster")}


def mapper_target(exe, args):
    path = Path(exe)
    mode = HELPERS.get(path.name)
    if path.parent not in ROOTS or not mode or mode not in args[1:]:
        return None
    # Stock control.txt puts the quit mode before the target; accept the
    # documented target-first variation as well. Never interpret a regex.
    offset = 2 if len(args) > 1 and args[1] == mode else 1
    if len(args) <= offset:
        return None
    target = args[offset]
    return target if re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+-]{0,127}", target) else None


def portmaster_mappers(session, child):
    if session.get("source_system") != "ports" or not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        return None
    pp, ticks = session.get("frontend_pid"), session.get("frontend_start_ticks")
    if type(pp) is not int or type(ticks) is not int or child <= 1 or child == pp:
        return None
    if not descendant(child, pp, ticks):
        return None
    try:
        proc = Path(f"/proc/{child}")
        started = int(proc_fields(child)[19])
        identities = {Path(os.readlink(proc / "exe")).name,
                      (proc / "comm").read_text().rstrip("\n")}
        for item in Path("/proc").iterdir():
            if not item.name.isdigit() or int(item.name) == child:
                continue
            try:
                executable = os.readlink(item / "exe")
                if Path(executable).name not in HELPERS or not descendant(int(item.name), pp, ticks):
                    continue
                args = (item / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
                args = list(map(os.fsdecode, args))
                if mapper_target(executable, args) in identities:
                    yield started, item, args
            except (OSError, ValueError):
                continue
    except (OSError, IndexError, ValueError):
        pass
    return None


def existing_portmaster_exit(session, child):
    return next((started for started, _, _ in portmaster_mappers(session, child)), None)


def force_exit(session, child, started, valid):
    """Signal only the confirmed gameplay PID, never names or process groups."""
    if type(started) is not int or not valid():
        return False
    try:
        fd = os.pidfd_open(child)
    except OSError:
        return False
    try:
        if not valid() or existing_portmaster_exit(session, child) != started:
            return False
        signal.pidfd_send_signal(fd, signal.SIGKILL)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)
