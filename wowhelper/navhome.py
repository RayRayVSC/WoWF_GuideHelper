"""navhome.py - what differs from one computer or player to the next, in one place for the python programs
(navhome.sh: the same for the .sh files). It starts no program, sends nothing and writes nothing.

  char_number()       the character's number, "navchar:<number>" in prefix_steps of data/nav/config.json
  program(name)       that program's file name when it is here, else the "exe" of data/nav/config.json
  client_dir()        the game's own folder (it holds Wow.exe, Interface and WTF), "" when nobody knows it
  install_dir()       the folder above it (it holds .build.info and Data), "" when nobody knows it

The game's folder comes from the setting "game_dir" in data/nav/config.json, else from the environment variable
WOW_DIR, else from the running game. Either of the two folders may be given: ...\\_forever_ or the one above it.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = "data/nav/config.json"
CLIENT = "_forever_"
NO_GAME = 'set "game_dir" in wowhelper/data/nav/config.json or the environment variable WOW_DIR'


class NotSet(ValueError):
    """What is missing in the settings, as one plain sentence."""


def settings(folder=None):
    """data/nav/config.json of a wowhelper folder (default: this file's own)."""
    path = os.path.join(folder or HERE, *CONFIG.split("/"))
    try:
        with open(path, encoding="utf-8-sig") as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        raise NotSet("%s cannot be read: %s" % (CONFIG, e))
    if not isinstance(cfg, dict):
        raise NotSet("%s holds no settings" % CONFIG)
    return cfg


def char_number(folder=None, cfg=None):
    """The character's number as text, out of the settings cfg when the caller has read them already. NotSet when there
    is none, or more than one."""
    steps = (settings(folder) if cfg is None else cfg).get("prefix_steps")
    if not isinstance(steps, list):
        raise NotSet("%s has no single list prefix_steps" % CONFIG)
    named = [s for s in steps if isinstance(s, str) and "navchar:" in s]
    if len(named) != 1:
        raise NotSet('prefix_steps of %s names %s character: it needs one "navchar:<number>"' % (
            CONFIG, "more than one" if named else "no"))
    m = re.match(r"navchar:([1-9][0-9]{0,9})\Z", named[0])
    if not m or int(m.group(1)) > 2147483647:
        raise NotSet('the character in prefix_steps of %s is not set: put its number behind "navchar:"' % CONFIG)
    return m.group(1)


def program(name, folder=None, say=None):
    """name when that file is in the wowhelper folder, else the "exe" of the settings when that one is there: then
    say, a function for one line of text (print, a log), is told."""
    folder = folder or HERE
    if os.path.isfile(os.path.join(folder, name)):
        return name
    own = settings(folder).get("exe")
    if not isinstance(own, str) or not own or "/" in own or "\\" in own:
        raise NotSet('%s is not here, and "exe" of %s is not one plain file name' % (name, CONFIG))
    if not os.path.isfile(os.path.join(folder, own)):
        raise NotSet('neither %s nor %s ("exe" of %s) is in %s: python build_nav.py makes the second' % (
            name, own, CONFIG, folder))
    if say:
        say('navhome: %s is not here, %s ("exe" of %s) is used' % (name, own, CONFIG))
    return own


def running_client():
    """The folder of the running game's Wow.exe, "" when it does not run. Asks Windows for the names of the running
    programs and for that one program's path; nothing else is looked at."""
    if os.name != "nt":
        return ""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_void_p), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("base", ctypes.c_long), ("flags", wintypes.DWORD),
                    ("name", ctypes.c_wchar * 260)]
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = k.OpenProcess.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    k.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                             ctypes.POINTER(wintypes.DWORD))
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    snap = k.CreateToolhelp32Snapshot(2, 0)
    if snap in (None, ctypes.c_void_p(-1).value):
        return ""
    try:
        e = Entry(dwSize=ctypes.sizeof(Entry))
        more = k.Process32FirstW(snap, ctypes.byref(e))
        while more:
            if e.name.lower() in ("wow.exe", "wowclassic.exe"):
                h = k.OpenProcess(0x1000, False, e.pid)
                if h:
                    text, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
                    ok = k.QueryFullProcessImageNameW(h, 0, text, ctypes.byref(n))
                    k.CloseHandle(h)
                    if ok:
                        return os.path.dirname(text.value)
            more = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return ""


def client_dir(given="", folder=None):
    """The game's own folder; given (an option of the caller) wins over the three places named above."""
    if not given:
        try:
            given = settings(folder).get("game_dir")
        except NotSet:
            given = ""
    given = str(given or os.environ.get("WOW_DIR") or "").strip()
    if not given:
        try:
            return running_client()
        except (OSError, AttributeError, ValueError):
            return ""
    given = os.path.normpath(given)
    return given if re.match("_.+_$", os.path.basename(given)) else os.path.join(given, CLIENT)


def install_dir(given="", folder=None):
    """The folder above client_dir()."""
    client = client_dir(given, folder)
    return os.path.dirname(client) if client else ""
