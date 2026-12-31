"""Bind a stop marker release to the file that was actually created."""
import os
import re
import stat


def identity(st):
    """Reject links, directories, unsupported file IDs and ambiguous ownership."""
    if (not st.st_ino or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
            or getattr(st, "st_file_attributes", 0) & 0x400):
        return None
    return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size


def opened_id(f):
    try:
        return identity(os.fstat(f.fileno()))
    except OSError:
        return None


def as_text(value):
    return "%d-%d-%d-%d" % value if value else ""


def remove_owned(path, expected):
    """Windows only. No name-based fallback if the file cannot be verified."""
    if (os.name != "nt" or not expected or
            not re.fullmatch(r"BARWATCH_STOP|menu_bw_[0-9a-f]{32}\.owner", os.path.basename(path))):
        raise OSError("unconfirmed monitor hold")
    _dispose(path, expected)


def remove_stop(path, original, content):
    """Only the creating caller can retire a signed or empty temporary stop."""
    name = os.path.basename(path)
    if (os.name != "nt" or original is None or not isinstance(content, bytes)
            or not ((name == "nav_stop.flag" and (not content or content.startswith(b"navmenu abort ")))
                    or (name == "STOP" and content.startswith(b"navmenu stop ")))):
        return False
    expected = as_text(identity(original))
    if not expected or original.st_size != len(content):
        return False
    return _dispose(path, expected, content)


def _dispose(path, expected, content=None):
    import ctypes
    from ctypes import wintypes
    import msvcrt
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    create = k.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    dispose = k.SetFileInformationByHandle
    dispose.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    dispose.restype = wintypes.BOOL
    close = k.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    # DELETE | FILE_READ_ATTRIBUTES, share read only, OPEN_EXISTING, don't follow links.
    access = 0x10080 if content is None else 0x80010000  # GENERIC_READ | DELETE for stops
    handle = create(os.fspath(path), access, 1, None, 3, 0x00200000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    except BaseException:
        close(handle)
        raise
    try:
        found = identity(os.fstat(fd))
        if not found or as_text(found) != expected:
            if content is not None:
                return False
            raise OSError("monitor hold changed")
        if content is not None:
            if os.read(fd, len(content) + 1) != content or as_text(identity(os.fstat(fd))) != expected:
                return False
        # FileDispositionInfo. The same open handle survives the identity check.
        delete = ctypes.c_ubyte(1)
        if not dispose(handle, 4, ctypes.byref(delete), ctypes.sizeof(delete)):
            raise ctypes.WinError(ctypes.get_last_error())
        return True
    finally:
        os.close(fd)
