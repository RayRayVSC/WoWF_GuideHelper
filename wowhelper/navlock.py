# -*- coding: ascii -*-
"""navlock.py - OS-level Windows Named Mutex locking for live WoW control.

Replaces fragile command-line substring scanning and stale lock files for live
game-driving processes:
  - MENU_MUTEX   ("Local\\WoWF_NavMenuWalk")  : live navmenu.py walk/tidy
  - DRIVER_MUTEX ("Local\\WoWF_NavDriveLive") : live navdrive.py sending cmds
  - EXEC_MUTEX   ("Local\\WowHelperDriver")   : C# WowHelper.cs sending cmds

Offline tests (--sim, --dry-run, pytest, unit tests) never acquire these
mutexes and therefore never block or get blocked by a live walking session.
If a live process crashes or is killed, the Windows kernel marks the mutex
abandoned and immediately frees it for the next caller.
"""
import ctypes
import os
import sys

MENU_MUTEX = "Local\\WoWF_NavMenuWalk"
DRIVER_MUTEX = "Local\\WoWF_NavDriveLive"
EXEC_MUTEX = "Local\\WowHelperDriver"

_WAIT_OBJECT_0 = 0x00000000
_WAIT_ABANDONED = 0x00000080
_WAIT_TIMEOUT = 0x00000102
_MUTANT_QUERY_STATE = 0x00000001
_ERROR_FILE_NOT_FOUND = 2

_IS_WIN = sys.platform == "win32"

if _IS_WIN:
    class _MutantBasicInformation(ctypes.Structure):
        _fields_ = [("current_count", ctypes.c_int32),
                    ("owned_by_caller", ctypes.c_ubyte),
                    ("abandoned", ctypes.c_ubyte)]

    # NtQueryMutant(MutantBasicInformation = 0) observes without waiting.
    _query_mutant = getattr(ctypes.WinDLL("ntdll"), "NtQueryMutant", None)
    if _query_mutant is not None:
        _query_mutant.argtypes = [ctypes.c_void_p, ctypes.c_uint32,
                                  ctypes.POINTER(_MutantBasicInformation),
                                  ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        _query_mutant.restype = ctypes.c_int32  # NTSTATUS
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    _k32.CreateMutexW.restype = ctypes.c_void_p
    _k32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    _k32.OpenMutexW.restype = ctypes.c_void_p
    _k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    _k32.WaitForSingleObject.restype = ctypes.c_uint32
    _k32.ReleaseMutex.argtypes = [ctypes.c_void_p]
    _k32.ReleaseMutex.restype = ctypes.c_int
    _k32.CloseHandle.argtypes = [ctypes.c_void_p]
    _k32.CloseHandle.restype = ctypes.c_int
else:
    _k32 = None

# Mutex names currently held by THIS process (Windows mutexes are re-entrant
# per thread, so self-probes need to know what we already hold).
_OWNED_NAMES = set()


class NamedMutex(object):
    """Non-blocking Windows Named Mutex handle with automatic cleanup."""

    def __init__(self, name):
        self.name = name
        self._handle = None
        self.acquired = False
        self.was_abandoned = False

    def try_acquire(self, timeout_ms=0):
        """Try to acquire the mutex. Returns True if acquired, False if held by another process."""
        if self.acquired:
            return True
        if self.name in _OWNED_NAMES:
            # Already held by this same process; do not double-acquire via OS re-entrancy
            return False
        if not _IS_WIN:
            self.acquired = True
            _OWNED_NAMES.add(self.name)
            return True
        h = _k32.CreateMutexW(None, 0, self.name)
        if not h:
            return False
        rc = _k32.WaitForSingleObject(h, int(timeout_ms))
        if rc in (_WAIT_OBJECT_0, _WAIT_ABANDONED):
            self._handle = h
            self.acquired = True
            self.was_abandoned = (rc == _WAIT_ABANDONED)
            _OWNED_NAMES.add(self.name)
            return True
        _k32.CloseHandle(h)
        return False

    def release(self):
        """Release the mutex and close its OS handle."""
        if not self.acquired:
            return
        self.acquired = False
        _OWNED_NAMES.discard(self.name)
        if _IS_WIN and self._handle:
            try:
                _k32.ReleaseMutex(self._handle)
            finally:
                _k32.CloseHandle(self._handle)
                self._handle = None

    def __enter__(self):
        if not self.try_acquire(0):
            raise RuntimeError("mutex already held: %s" % self.name)
        return self

    def __exit__(self, exc_type, exc, tb):
        self.release()
        return False

    def __del__(self):
        try:
            self.release()
        except Exception:
            pass


def is_held_by_other(name):
    """True when ANOTHER live process currently holds the named Windows mutex.

    Returns False for a missing, unowned or self-held mutex. Treat an
    inaccessible or unqueryable mutex as busy. Only actual drivers wait.
    """
    if not _IS_WIN or not name:
        return False
    if name in _OWNED_NAMES:
        return False
    h = _k32.OpenMutexW(_MUTANT_QUERY_STATE, 0, name)
    if not h:
        return ctypes.get_last_error() != _ERROR_FILE_NOT_FOUND
    try:
        if _query_mutant is None:
            return True
        state = _MutantBasicInformation()
        status = _query_mutant(h, 0, ctypes.byref(state), ctypes.sizeof(state), None)
        if status < 0:
            return True
        return state.current_count <= 0 and not state.owned_by_caller
    finally:
        _k32.CloseHandle(h)


def busy_mutexes(exclude=()):
    """List human-readable labels for live control mutexes held by other processes."""
    skip = set(exclude or ())
    out = []
    checks = (
        (MENU_MUTEX, "mutex:menu"),
        (DRIVER_MUTEX, "mutex:navdrive"),
        (EXEC_MUTEX, "mutex:executor"),
    )
    for mname, label in checks:
        if mname in skip:
            continue
        if is_held_by_other(mname):
            out.append(label)
    return out


def env_skip_flag():
    """Escape hatch for isolated unit tests if explicitly requested."""
    return os.environ.get("WOWF_DISABLE_MUTEX", "").strip() in ("1", "true", "yes")
