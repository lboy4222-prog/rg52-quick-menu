"""Run a stock launcher with the previously qualified native quit action.

Only the explicit R8 normal-launch candidate uses this. The transport is private
and bound to the current session. Stock wrappers still handle cleanup.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time

# -I is used by the launcher: trust only the installation directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_controls import psp_can_open

REG = Path("/run/rg52-session/session.json")
SHIM = Path("/usr/lib/rg52-quick-menu/quit_event.so")
EXPECTED = {"ra": ("retroarch64", "gba", "/usr/local/bin/retroarch"),
            "psp": ("ppsspp-modern", "ppsspp", "/usr/local/bin/ppsspp.sh"),
            "port": (None, "ports", "/roms/ports/The Powder Toy.sh")}
PORT_LAUNCHER_SHA = "0b326f424a9fbe74dbfd3be2cdcceb6b15e8df59a771c48ea4604692c6ebf7a9"
SID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")


def active_session(path, kind, rom):
    try:
        data = json.loads(path.read_text())
        backend, source, _ = EXPECTED[kind]
        sid = data.get("session_id")
        if (data.get("schema_version") == 1 and data.get("state") == "command_running"
                and (kind == "ra" or data.get("source_system") == source)
                and (data.get("performance_profile") == backend or
                     (kind in ("psp", "port") and data.get("performance_profile") == "launch"))
                and data.get("game_identity") == f"{data.get('source_system')}:{rom}"
                and isinstance(sid, str) and SID.fullmatch(sid)):
            return sid
    except (ValueError, OSError):
        pass
    return None


def request_quit(proc, kind, ready, valid, *, pause=time.sleep):
    if not valid() or proc.poll() is not None:
        return False
    if kind in ("psp", "port"):
        return ready()
    # Same RetroArch double QUIT as R6-D. Do not issue it if GET_STATUS is not ready.
    proc.stdin.write(b"GET_STATUS\n")
    proc.stdin.flush()
    if not ready() or not valid() or proc.poll() is not None:
        return False
    proc.stdin.write(b"QUIT\n")
    proc.stdin.flush()
    pause(0.27)
    if valid() and proc.poll() is None:
        proc.stdin.write(b"QUIT\n")
        proc.stdin.flush()
    return True


def request_controls(proc, kind, ready, valid, psp_allowed):
    if not valid() or proc.poll() is not None:
        return False
    if kind == "psp":
        return psp_allowed() and ready(b"M")
    if kind == "ra":
        proc.stdin.write(b"GET_STATUS\n")
        proc.stdin.flush()
        if not ready() or not valid() or proc.poll() is not None:
            return False
        proc.stdin.write(b"MENU_TOGGLE\n")
        proc.stdin.flush()
        return True
    return False


def run(kind, command):
    if os.geteuid() == 0 or kind not in EXPECTED or not command or command[0] not in ({EXPECTED[kind][2], "/usr/local/bin/retroarch32"} if kind == "ra" else {EXPECTED[kind][2]}):
        raise SystemExit("Invalid candidate launcher")
    rom = command[-1]
    sid = active_session(REG, kind, rom)
    if not sid:
        os.execv(command[0], command)
    path = REG.parent / ("exit-" + sid + ".sock")
    folder = path.parent.lstat()
    if not stat.S_ISDIR(folder.st_mode) or folder.st_uid != os.geteuid() or folder.st_mode & 0o077:
        os.execv(command[0], command)

    env = os.environ.copy()
    read_fd = write_fd = ready_rd = ready_wr = None
    if kind == "port":
        try:
            with open(command[0], "rb") as script:
                known = hashlib.sha256(script.read(4097)).hexdigest() == PORT_LAUNCHER_SHA
        except OSError:
            known = False
        if not known:
            os.execv(command[0], command)
    if kind != "ra":
        try:
            info = SHIM.lstat()
        except OSError:
            os.execv(command[0], command)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            os.execv(command[0], command)
        if env.get("LD_PRELOAD"):
            os.execv(command[0], command)
        read_fd, write_fd = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        ready_rd, ready_wr = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        env.update(LD_PRELOAD=str(SHIM), R6D_QUIT_FD=str(read_fd), R6D_READY_FD=str(ready_wr))

    os.umask(0o077)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener, tempfile.TemporaryFile() as log:
        try:
            listener.bind(str(path))
        except OSError:
            os.execv(command[0], command)
        try:
            listener.listen(1)
            listener.settimeout(0.25)
            proc = subprocess.Popen(command, env=env, stdout=log, stderr=log,
                                    stdin=subprocess.PIPE if kind == "ra" else None,
                                    pass_fds=(read_fd, ready_wr) if read_fd is not None else ())
            if read_fd is not None:
                os.close(read_fd)
                os.close(ready_wr)
            observed_ready = False

            def valid():
                return active_session(REG, kind, rom) == sid

            def ready(action=b"Q"):
                nonlocal observed_ready
                if kind != "ra":
                    if not observed_ready:
                        try:
                            observed_ready = os.read(ready_rd, 1) == b"R"
                        except BlockingIOError:
                            return False
                    if not observed_ready or not valid():
                        return False
                    os.write(write_fd, action)
                    return True
                end = time.monotonic() + 1.4
                while time.monotonic() < end and valid() and proc.poll() is None:
                    n = os.fstat(log.fileno()).st_size
                    if b"GET_STATUS PLAYING" in os.pread(log.fileno(), 262144, max(0, n-262144)):
                        return True
                    time.sleep(0.05)
                return False

            def psp_allowed():
                return psp_can_open(json.loads(REG.read_text()))

            while proc.poll() is None:
                try:
                    client, _ = listener.accept()
                except socket.timeout:
                    continue
                with client:
                    try:
                        client.settimeout(0.5)
                        _, uid, _ = struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                        if uid != 0:
                            continue
                        with client.makefile("rb", buffering=0) as request:
                            action = request.readline(80)
                        response = b"REJECTED\n"
                        if action == f"EXIT {sid}\n".encode() and request_quit(proc, kind, ready, valid):
                            response = b"QUIT_REQUESTED\n"
                        elif action == f"CONTROLS {sid}\n".encode() and request_controls(proc, kind, ready, valid, psp_allowed):
                            response = b"MENU_REQUESTED\n"
                        client.sendall(response)
                    except (OSError, ValueError):
                        pass
            log.seek(0)
            # Bound replay; this log is diagnostic only and does not alter app exit status.
            sys.stdout.buffer.write(log.read(262144))
            return proc.wait()
        finally:
            path.unlink(missing_ok=True)
            if write_fd is not None:
                os.close(write_fd)
                os.close(ready_rd)


def main(argv):
    # Stock Ports passes the launcher itself as the ROM, with no extra arg.
    if len(argv) < 2 or argv[0] not in EXPECTED or (argv[0] != "port" and len(argv) < 3):
        raise SystemExit("Usage: launch_quit.py ra|psp|port stock-wrapper [args...]")
    return run(argv[0], argv[1:])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
