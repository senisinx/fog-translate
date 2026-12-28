"""One running copy (0.16, as in Fog Scout): a second start – the shortcut clicked while the program sits in the tray –
shows the window of the running copy and ends. Two copies would send every picture twice and overwrite each other's
settings. One named event of our own (Windows only; nothing is sent to any window) – and a lock on a file beside the
settings: the event holds for one Windows session, the lock for everybody who writes these settings."""
from __future__ import annotations

import errno
import functools
import os
import sys

EVENT_NAME = "Local\\FogTranslate.Show"
LOCK_FILE = "settings.lock"            # empty; what counts is the lock on it, and that ends with the program, also in a crash
ERROR_ALREADY_EXISTS = 183
ASFW_ANY = 0xFFFFFFFF                  # the copy just clicked lets the running one come to the front

_event = None
_lock = None                           # the open file


@functools.lru_cache(1)
def _k32():
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateEventW.restype = wintypes.HANDLE
    k32.SetEvent.argtypes = k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    return k32


def _lock_settings() -> bool | None:
    """True: the settings are this copy's until ``release``. False: another copy has them. None: nobody can tell (the
    folder cannot be written, a drive without locks)."""
    global _lock
    if _lock is not None:
        return True
    from .config import data_dir
    fd = None
    try:
        os.makedirs(data_dir(), exist_ok=True)
        fd = os.open(os.path.join(data_dir(), LOCK_FILE), os.O_RDWR | os.O_CREAT, 0o600)
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        if fd is None:
            return None
        os.close(fd)
        return False if e.errno in (errno.EACCES, errno.EAGAIN) else None
    _lock = fd
    return True


def claim(name: str = "", show: bool = True, sure: bool = False) -> bool:
    """True: this is the only copy (or nobody can tell – better two copies than none; not with ``sure``). False: another
    one runs and, with ``show``, was asked to show its window (in the same Windows session)."""
    if not _claim_name(name, show):
        return False
    held = _lock_settings()
    if held or (held is None and not sure):
        return True
    release()
    return False


def _claim_name(name: str, show: bool) -> bool:
    global _event
    if sys.platform != "win32" or _event is not None:
        return True
    import ctypes
    k32 = _k32()
    handle = k32.CreateEventW(None, False, False, name or EVENT_NAME)         # resets itself once seen
    if not handle:
        return True
    if ctypes.get_last_error() != ERROR_ALREADY_EXISTS:
        _event = handle
        return True
    if show:
        ctypes.WinDLL("user32").AllowSetForegroundWindow(ctypes.c_uint32(ASFW_ANY))
        k32.SetEvent(handle)
    k32.CloseHandle(handle)
    return False


def asked() -> bool:
    """Another start asked for the window since the last look."""
    return _event is not None and _k32().WaitForSingleObject(_event, 0) == 0


def release() -> None:
    """This copy is ending (or starts its successor): the next start is a new first copy."""
    global _event, _lock
    if _lock is not None:
        os.close(_lock)
        _lock = None
    if _event is not None:
        _k32().CloseHandle(_event)
        _event = None
