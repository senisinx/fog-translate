"""One running copy (0.16, as in Fog Scout): a second start – the shortcut clicked while the program sits in the tray –
shows the window of the running copy and ends. Two copies would send every picture twice and overwrite each other's
settings. Windows only: one named event of our own; nothing is sent to any window."""
from __future__ import annotations

import functools
import sys

EVENT_NAME = "Local\\FogTranslate.Show"
ERROR_ALREADY_EXISTS = 183
ASFW_ANY = 0xFFFFFFFF                  # the copy just clicked lets the running one come to the front

_event = None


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


def claim(name: str = "", show: bool = True) -> bool:
    """True: this is the only copy (or Windows gave no answer – better two copies than none). False: another one
    runs and, with ``show``, was asked to show its window."""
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
    global _event
    if _event is not None:
        _k32().CloseHandle(_event)
        _event = None
