"""Keep the sidebar out of the firmware's broad python3 game-exit cleanup."""
import ctypes

NAME = b"rg52-sidebar"


def name_sidebar_process():
    # PR_SET_NAME updates Linux /proc/PID/comm, used by the installed killall.
    # Normal mode calls this in both the supervisor and each display worker.
    libc = ctypes.CDLL(None, use_errno=True)
    prctl = libc.prctl
    prctl.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
    prctl.restype = ctypes.c_int
    if prctl(15, NAME, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "cannot name RG52 sidebar process")
