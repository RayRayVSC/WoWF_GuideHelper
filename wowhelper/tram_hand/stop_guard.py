"""Small ownership receipts shared by the menu tram wrapper and its child."""
import os
from pathlib import Path
import re
import stat
import sys

def path_for(wh,kind):
    if kind=="bw":
        return wh/"BARWATCH_STOP"
    if kind=="rec":
        return wh.parent/"logs/nav2/nav_stop.flag"
    raise ValueError(kind)

def stamp(s):
    if (not s.st_ino or not stat.S_ISREG(s.st_mode) or s.st_nlink!=1
            or getattr(s,"st_file_attributes",0)&0x400):
        raise ValueError("unverified file")
    return "%d.%d.%d.%d"%(s.st_dev,s.st_ino,s.st_mtime_ns,s.st_size)

def claim(wh,kind):
    path=path_for(wh,kind)
    token="tram-"+os.urandom(16).hex()
    try:
        stream=path.open("xb")
    except FileExistsError:
        if kind=="bw" and stamp(path.lstat()):
            return "external"
        raise
    with stream:
        stream.write((token+"\n").encode("ascii"))
        stream.flush()
        created=os.fstat(stream.fileno())
    current=path.lstat()
    if stamp(created)!=stamp(current):
        raise ValueError("marker changed during creation")
    return token+":"+stamp(created)

def _dispose(path,token,identity):
    """Recheck the exact marker on the same handle used for disposition.

    Standalone for python -S tram_hand/stop_guard.py. No pathname unlink fallback.
    """
    if os.name!="nt":
        return "busy"
    import ctypes
    from ctypes import wintypes
    import msvcrt
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    create=k.CreateFileW
    create.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,
                     wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    create.restype=wintypes.HANDLE
    dispose=k.SetFileInformationByHandle
    dispose.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
    dispose.restype=wintypes.BOOL
    close=k.CloseHandle
    close.argtypes=[wintypes.HANDLE]
    close.restype=wintypes.BOOL
    # GENERIC_READ | DELETE; share read only; OPEN_EXISTING; OPEN_REPARSE_POINT.
    handle=create(os.fspath(path),0x80010000,1,None,3,0x00200000,None)
    if handle==wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd=msvcrt.open_osfhandle(handle,os.O_RDONLY|os.O_BINARY|os.O_NOINHERIT)
    except BaseException:
        close(handle)
        raise
    try:
        if stamp(os.fstat(fd))!=identity or os.read(fd,40)!=(token+"\n").encode("ascii"):
            return "changed"
        if stamp(os.fstat(fd))!=identity:
            return "changed"
        delete=ctypes.c_ubyte(1)
        if not dispose(handle,4,ctypes.byref(delete),ctypes.sizeof(delete)):
            raise ctypes.WinError(ctypes.get_last_error())
        return "released"
    finally:
        os.close(fd)

def release(wh,kind,receipt):
    path=path_for(wh,kind)
    if receipt=="external":
        return "preserved"
    token,_,identity=receipt.partition(":")
    if not re.fullmatch("tram-[0-9a-f]{32}",token) or not identity:
        return "unknown"
    try:
        if stamp(path.lstat())!=identity:
            return "changed"
        return _dispose(path,token,identity)
    except FileNotFoundError:
        return "absent"
    except ValueError:
        return "changed"
    except OSError:
        return "busy"

def main(wh,args):
    if len(args)==2 and args[0]=="claim":
        print(claim(wh,args[1]))
        return 0
    if len(args)==3 and args[0]=="release":
        status=release(wh,args[1],args[2])
        print("tram hold %s: %s"%(args[1],status))
        return 0 if status in ("released","preserved") else 1
    return 2
if __name__=="__main__":
    try:
        sys.exit(main(Path(__file__).resolve().parents[1],sys.argv[1:]))
    except (OSError,ValueError) as exc:
        print("tram hold unavailable: %s"%exc,file=sys.stderr)
        sys.exit(1)
