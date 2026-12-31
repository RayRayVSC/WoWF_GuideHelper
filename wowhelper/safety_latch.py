"""Modern structured safety latch replacing the legacy HUMAN_NEEDED.txt file gate.

Design principles:
  1. Never persist on disk what live HUD can verify in 50 ms (live_only stops:
     dead, combat, on_taxi, chatfocus, minimized, mapchange, wrongchar, hudlost, driverlock).
     They terminate the current run (exit 3) and append to hard_stops.tsv, never blocking later runs.
  2. Position-bound stops (level_unknown, off_graph, off_graph_start, off_graph_no_seen_way,
     obstacle_field, portal_lost) write a structured JSON latch in logs/nav2/safety_latch.json
     with automatic clear when the character moves >= 5.0 yd, changes map, restarts WoW, or
     after TTL (15 min).
  3. True control/capture failures (blindgap / nav_blind.flag, key_stuck, driver_crash, keylost)
     write a hard_latch (and recognize frozen executor nav_blind.flag transparently).
  4. Every hard stop is recorded in append-only logs/nav2/hard_stops.tsv (pure audit, never blocks).
"""
import argparse
import ctypes
import datetime
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
DEFAULT_NAV_ROOT = HERE / "data" / "nav"
DEFAULT_LOGS_DIR = PROJECT_ROOT / "logs" / "nav2"

LATCH_FILE = "safety_latch.json"
AUDIT_FILE = "hard_stops.tsv"
BLIND_FLAG_FILE = "nav_blind.flag"
ENV_LATCH_DIR = "WOWF_SAFETY_LATCH_DIR"

POLICY_LIVE_ONLY = "live_only"
POLICY_POSITION = "position_latch"
POLICY_HARD = "hard_latch"

LIVE_ONLY_CODES = frozenset((
    "mmcovered",
    "dead",
    "ghost",
    "combat",
    "on_taxi",
    "chatfocus",
    "minimized",
    "mapchange",
    "wrongchar",
    "charchange",
    "notexpected",
    "hudlost",
    "driverlock",
))

POSITION_LATCH_CODES = frozenset((
    "level_unknown",
    "off_graph",
    "off_graph_start",
    "off_graph_no_seen_way",
    "obstacle_field",
    "portal_lost",
))

HARD_LATCH_CODES = frozenset((
    "blindgap",
    "key_stuck",
    "driver_crash",
    "keylost",
))

DEFAULT_POSITION_TTL_S = 900.0
DEFAULT_POSITION_CLEAR_YD = 5.0
DEFAULT_HARD_TTL_S = 1800.0
DEFAULT_SCALE = (17.374999, 11.583333)
AUDIT_HEADER = ("t", "code", "policy", "map_id", "pos", "source", "message")
WOW_PROC_NAMES = ("wow.exe", "wowclassic.exe")


def _stamp(now=None):
    ts = time.time() if now is None else float(now)
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def _parse_pos(pos):
    if pos is None:
        return None
    if isinstance(pos, str):
        parts = [p.strip() for p in pos.split(",")]
        if len(parts) >= 2:
            try:
                return (float(parts[0]), float(parts[1]))
            except ValueError:
                return None
        return None
    if isinstance(pos, (list, tuple)) and len(pos) >= 2:
        try:
            return (float(pos[0]), float(pos[1]))
        except (TypeError, ValueError):
            return None
    return None


def _is_under(path, parent):
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
        return True
    except (ValueError, OSError):
        return False


def resolve_logs_dir(logs_dir=None, mapdir=None):
    """Resolve ephemeral runtime directory for safety_latch.json and hard_stops.tsv.

    Live map dirs under wowhelper/data/nav/ map to <project>/logs/nav2/.
    Isolated synthetic/test mapdirs outside wowhelper/data/nav/ store state inside mapdir
    so offline tests never pollute live logs/nav2/.
    """
    if logs_dir:
        return Path(logs_dir)
    env_dir = os.environ.get(ENV_LATCH_DIR, "").strip()
    if env_dir:
        return Path(env_dir)
    if mapdir:
        mp = Path(mapdir)
        if _is_under(mp, DEFAULT_NAV_ROOT):
            return DEFAULT_LOGS_DIR
        return mp
    return DEFAULT_LOGS_DIR


def latch_path(logs_dir=None, mapdir=None):
    return resolve_logs_dir(logs_dir, mapdir) / LATCH_FILE


def audit_path(logs_dir=None, mapdir=None):
    return resolve_logs_dir(logs_dir, mapdir) / AUDIT_FILE


def blind_flag_path(logs_dir=None, mapdir=None):
    return resolve_logs_dir(logs_dir, mapdir) / BLIND_FLAG_FILE


def _enum_process_pids():
    """Return process entries, or None when the process snapshot is unavailable."""
    if os.name != "nt":
        return None
    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class _PE32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", ctypes.c_uint32),
            ("cntUsage", ctypes.c_uint32),
            ("th32ProcessID", ctypes.c_uint32),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", ctypes.c_uint32),
            ("cntThreads", ctypes.c_uint32),
            ("th32ParentProcessID", ctypes.c_uint32),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", ctypes.c_uint32),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return None
    out = []
    try:
        pe = _PE32W()
        pe.dwSize = ctypes.sizeof(_PE32W)
        ok = k32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(pe))
        if not ok:
            return None
        while ok:
            if not pe.szExeFile:
                return None
            out.append((int(pe.th32ProcessID), pe.szExeFile.lower()))
            ok = k32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(pe))
        if k32.GetLastError() != 18:  # ERROR_NO_MORE_FILES is the normal end of a snapshot.
            return None
    finally:
        k32.CloseHandle(ctypes.c_void_p(snap))
    return out


def complete_process_snapshot():
    """PID and image name for each entry, or None if enumeration ended prematurely."""
    return _enum_process_pids()


def process_image_running(names):
    """True or False on a complete name snapshot, None when it could not be read."""
    procs = _enum_process_pids()
    return None if procs is None else any(name in names for pid, name in procs)


def current_wow_pid():
    procs = _enum_process_pids()
    if procs is None:
        return None
    for pid, name in procs:
        if name in WOW_PROC_NAMES:
            return pid
    return None


def pid_alive(pid):
    if pid is None:
        return False
    try:
        target = int(pid)
    except (TypeError, ValueError):
        return False
    if target <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(target, 0)
            return True
        except OSError:
            return False
    procs = _enum_process_pids()
    if procs is None:
        return None
    return any(p == target for p, _name in procs)


def classify_stop(code, has_pos=True):
    norm = str(code or "").strip().lower()
    if norm in LIVE_ONLY_CODES:
        return POLICY_LIVE_ONLY
    if norm in POSITION_LATCH_CODES:
        return POLICY_POSITION
    if norm in HARD_LATCH_CODES:
        return POLICY_HARD
    return POLICY_HARD


def _clean_cell(val):
    return str(val or "").replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()


def append_audit(code, policy, message, map_id="", pos=None, source="", logs_dir=None, mapdir=None, now=None):
    ap = audit_path(logs_dir, mapdir)
    ap.parent.mkdir(parents=True, exist_ok=True)
    need_hdr = not ap.exists() or ap.stat().st_size == 0
    xy = _parse_pos(pos)
    pos_txt = "%.4f,%.4f" % xy if xy is not None else "-"
    row = [
        _stamp(now),
        _clean_cell(code),
        _clean_cell(policy),
        _clean_cell(map_id),
        pos_txt,
        _clean_cell(source),
        _clean_cell(message)[:400],
    ]
    with ap.open("a", encoding="utf-8", newline="\n") as fp:
        if need_hdr:
            fp.write("\t".join(AUDIT_HEADER) + "\n")
        fp.write("\t".join(row) + "\n")
    return ap


def _atomic_write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".latch_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fp:
            json.dump(data, fp, indent=2, sort_keys=True)
            fp.write("\n")
        os.replace(tmp_name, str(path))
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def record_hard_stop(code, message, map_id=1453, pos=None, source="navdrive",
                     logs_dir=None, mapdir=None, extra=None, now=None,
                     wow_pid=None, detect_wow_pid=True):
    """Record a hard stop in hard_stops.tsv and conditionally write safety_latch.json.

    live_only stops NEVER write a blocking latch file.
    """
    ts = time.time() if now is None else float(now)
    xy = _parse_pos(pos)
    norm = str(code or "unknown").strip().lower()
    policy = classify_stop(norm, has_pos=(xy is not None))
    ap = append_audit(norm, policy, message, map_id=map_id, pos=xy, source=source,
                      logs_dir=logs_dir, mapdir=mapdir, now=ts)
    if policy == POLICY_LIVE_ONLY:
        return {
            "recorded": True,
            "code": norm,
            "policy": policy,
            "latched": False,
            "latch_path": None,
            "audit_path": str(ap),
        }

    if wow_pid is None and detect_wow_pid:
        wow_pid = current_wow_pid()
    ttl_s = None
    clear_yd = None
    if policy == POLICY_POSITION:
        ttl_s = DEFAULT_POSITION_TTL_S
        clear_yd = DEFAULT_POSITION_CLEAR_YD
    elif norm != "blindgap":
        ttl_s = DEFAULT_HARD_TTL_S

    payload = {
        "version": 1,
        "code": norm,
        "policy": policy,
        "created_at": _stamp(ts),
        "created_ts": round(ts, 3),
        "ttl_s": ttl_s,
        "map_id": int(map_id) if str(map_id).isdigit() else str(map_id),
        "pos": [round(xy[0], 4), round(xy[1], 4)] if xy is not None else None,
        "clear_moved_yd": clear_yd,
        "wow_pid": wow_pid,
        "source": str(source or "navdrive"),
        "message": str(message or "").strip(),
        "notes": [],
    }
    if extra:
        payload["extra"] = dict(extra)
    lp = latch_path(logs_dir, mapdir)
    current = read_active(logs_dir=logs_dir, mapdir=mapdir)
    if current and current.get("policy") == POLICY_HARD and policy != POLICY_HARD:
        notes = list(current.get("notes") or [])
        notes.append("later stop %s: %s" % (norm, str(message or "").strip()))
        current["notes"] = notes
        _atomic_write_json(lp, current)
        return {
            "recorded": True,
            "code": current.get("code", "unknown"),
            "policy": POLICY_HARD,
            "latched": True,
            "latch_path": str(lp),
            "audit_path": str(ap),
            "latch": current,
        }
    _atomic_write_json(lp, payload)
    return {
        "recorded": True,
        "code": norm,
        "policy": policy,
        "latched": True,
        "latch_path": str(lp),
        "audit_path": str(ap),
        "latch": payload,
    }


def append_note(text, logs_dir=None, mapdir=None, now=None):
    """Attach a follow-up note (e.g. walk-mode left warning) to active latch and audit log."""
    msg = str(text or "").strip()
    if not msg:
        return False
    lp = latch_path(logs_dir, mapdir)
    updated = False
    if lp.is_file():
        try:
            data = json.loads(lp.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                notes = list(data.get("notes") or [])
                notes.append(msg)
                data["notes"] = notes
                _atomic_write_json(lp, data)
                updated = True
        except (OSError, ValueError):
            pass
    append_audit("note", POLICY_LIVE_ONLY, msg, source="safety_latch.note",
                 logs_dir=logs_dir, mapdir=mapdir, now=now)
    return updated


def read_active(logs_dir=None, mapdir=None):
    """Return active latch dict (nav_blind.flag takes precedence), or None."""
    bf = blind_flag_path(logs_dir, mapdir)
    if bf.is_file():
        try:
            first = bf.read_text(encoding="utf-8", errors="replace").splitlines()[0].strip()
        except (OSError, IndexError):
            first = "blindgap"
        st = bf.stat()
        return {
            "version": 1,
            "code": "blindgap",
            "policy": POLICY_HARD,
            "legacy_blind_flag": True,
            "flag_path": str(bf),
            "created_at": _stamp(st.st_mtime),
            "created_ts": round(st.st_mtime, 3),
            "ttl_s": None,
            "map_id": None,
            "pos": None,
            "clear_moved_yd": None,
            "wow_pid": None,
            "source": "executor:nav_blind.flag",
            "message": first,
            "notes": [],
        }
    lp = latch_path(logs_dir, mapdir)
    if not lp.is_file():
        return None
    try:
        data = json.loads(lp.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("code"):
            return data
    except (OSError, ValueError):
        pass
    return {
        "version": 1,
        "code": "latch_unreadable",
        "policy": POLICY_HARD,
        "legacy_unreadable": True,
        "latch_path": str(lp),
        "created_at": "",
        "created_ts": None,
        "ttl_s": None,
        "map_id": None,
        "pos": None,
        "clear_moved_yd": None,
        "wow_pid": None,
        "source": "safety_latch.read_active",
        "message": "safety_latch.json is unreadable or invalid",
        "notes": [],
    }


def clear(logs_dir=None, mapdir=None, include_blind_flag=False, legacy_hn_path=None,
          reason="manual clear", caller="safety_latch.clear"):
    """Remove safety_latch.json (and optionally nav_blind.flag / legacy HUMAN_NEEDED.txt)."""
    removed = []
    lp = latch_path(logs_dir, mapdir)
    active = read_active(logs_dir=logs_dir, mapdir=mapdir)
    if lp.is_file():
        try:
            lp.unlink()
            removed.append(str(lp))
        except OSError:
            pass
    if include_blind_flag:
        bf = blind_flag_path(logs_dir, mapdir)
        if bf.is_file():
            try:
                bf.unlink()
                removed.append(str(bf))
            except OSError:
                pass
    if legacy_hn_path:
        hp = Path(legacy_hn_path)
        if hp.is_file():
            try:
                hp.unlink()
                removed.append(str(hp))
            except OSError:
                pass
    if removed:
        append_audit("clear", "clear", "%s; caller=%s; removed=%s; prior=%s" % (
            reason, caller, ",".join(Path(r).name for r in removed),
            (active or {}).get("code", "none")), logs_dir=logs_dir, mapdir=mapdir)
    return removed


def migrate_legacy_human_needed(nav_mapdir, logs_dir=None):
    """Archive any leftover HUMAN_NEEDED.txt into hard_stops.tsv and remove the legacy file."""
    hp = Path(nav_mapdir) / "HUMAN_NEEDED.txt"
    if not hp.is_file():
        return False
    try:
        raw = hp.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        raw = ""
    append_audit("legacy_human_needed", POLICY_LIVE_ONLY, raw or "(empty)",
                 map_id=Path(nav_mapdir).name, source="migrated_human_needed",
                 logs_dir=logs_dir, mapdir=nav_mapdir)
    try:
        hp.unlink()
        return True
    except OSError:
        return False


def evaluate(mode="interactive", map_id=None, pos=None, logs_dir=None, mapdir=None,
             now=None, auto_clear=True, scale=DEFAULT_SCALE, proc_alive_fn=None):
    """Evaluate whether a start is blocked by an active safety latch.

    Returns dict: {blocked, reason, auto_cleared, latch, message}.
    Auto-clears position_latch on movement >= clear_moved_yd, map change, TTL expiry,
    or WoW restart; auto-clears non-blindgap hard_latch on TTL expiry or WoW restart.
    """
    ts = time.time() if now is None else float(now)
    latch = read_active(logs_dir=logs_dir, mapdir=mapdir)
    if latch is None:
        return {"blocked": False, "reason": "", "auto_cleared": "", "latch": None, "message": ""}

    if latch.get("legacy_blind_flag"):
        return {
            "blocked": True,
            "reason": "legacy_blind_flag",
            "auto_cleared": "",
            "latch": latch,
            "message": "HARD STOP (blindgap): %s exists (%s)" % (
                latch.get("flag_path", BLIND_FLAG_FILE), latch.get("message", "")),
        }

    policy = latch.get("policy", POLICY_HARD)
    code = latch.get("code", "unknown")
    if policy == POLICY_LIVE_ONLY:
        if auto_clear:
            clear(logs_dir=logs_dir, mapdir=mapdir)
        return {"blocked": False, "reason": "", "auto_cleared": "live_only", "latch": None, "message": ""}

    auto_reason = ""
    created_ts = latch.get("created_ts")
    ttl_s = latch.get("ttl_s")
    if policy == POLICY_POSITION and ttl_s is not None and created_ts is not None:
        age = ts - float(created_ts)
        if age > float(ttl_s):
            auto_reason = "ttl_expired_%.0fs" % age

    if not auto_reason and policy == POLICY_POSITION and latch.get("wow_pid") is not None and code != "blindgap":
        alive_check = pid_alive if proc_alive_fn is None else proc_alive_fn
        alive = alive_check(latch["wow_pid"])
        if alive is False:
            auto_reason = "wow_restarted"

    if not auto_reason and policy == POLICY_POSITION:
        lmap = latch.get("map_id")
        if map_id is not None and lmap is not None and str(map_id) != str(lmap):
            auto_reason = "map_changed_%s_to_%s" % (lmap, map_id)
        else:
            lpos = _parse_pos(latch.get("pos"))
            cpos = _parse_pos(pos)
            thr = float(latch.get("clear_moved_yd") or DEFAULT_POSITION_CLEAR_YD)
            if lpos is not None and cpos is not None:
                moved = math.hypot((cpos[0] - lpos[0]) * float(scale[0]),
                                   (cpos[1] - lpos[1]) * float(scale[1]))
                if moved >= thr:
                    auto_reason = "moved_%.1fyd" % moved

    if auto_reason:
        if auto_clear:
            clear(logs_dir=logs_dir, mapdir=mapdir, reason=auto_reason, caller="safety_latch.evaluate")
        return {
            "blocked": False,
            "reason": "",
            "auto_cleared": auto_reason,
            "latch": None,
            "message": "safety latch (%s) auto-cleared: %s" % (code, auto_reason),
        }

    pos_txt = ""
    if latch.get("pos"):
        pos_txt = " at %.4f,%.4f" % (latch["pos"][0], latch["pos"][1])
    hint = ("move >= %.0f yd away or run 'safety_latch.py clear'" % float(latch.get("clear_moved_yd") or DEFAULT_POSITION_CLEAR_YD)
            if policy == POLICY_POSITION else "inspect the character and logs, fix the cause, then manually clear the safety latch")
    msg = "HARD STOP (%s, %s%s): %s [%s]" % (
        code, policy, pos_txt, latch.get("message") or "-", hint)
    return {
        "blocked": True,
        "reason": policy,
        "auto_cleared": "",
        "latch": latch,
        "message": msg,
    }


def format_status(logs_dir=None, mapdir=None, now=None):
    ev = evaluate(mode="batch", logs_dir=logs_dir, mapdir=mapdir, now=now, auto_clear=False)
    if not ev["blocked"]:
        return ""
    latch = ev["latch"] or {}
    lines = [
        "SAFETY LATCH ACTIVE: %s (%s, %s)" % (
            latch.get("code", "?"), latch.get("policy", "?"), latch.get("created_at", "?")),
        "  detail: %s" % (latch.get("message") or "-"),
    ]
    if latch.get("pos"):
        lines.append("  pos: %.4f,%.4f (auto-clears after moving %.0f yd or %ds)" % (
            latch["pos"][0], latch["pos"][1],
            float(latch.get("clear_moved_yd") or DEFAULT_POSITION_CLEAR_YD),
            int(latch.get("ttl_s") or 0)))
    for note in latch.get("notes") or []:
        lines.append("  note: %s" % note)
    return "\n".join(lines)


def _serve_image_checks(reader, writer):
    """Fresh read-only process snapshot for each numbered launcher query. Do not cache results."""
    for serial, line in enumerate(reader, 1):
        fields = line.split()
        if (len(fields) != 2 or fields[0] != str(serial) or not fields[1].isascii()
                or not fields[1].endswith(".exe") or len(fields[1]) > 255):
            return 2
        running = process_image_running((fields[1].lower(),))
        if running is None:
            return 2
        writer.write("%s %s %s\n" % (serial, fields[1], "present" if running else "absent"))
        writer.flush()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_running = sub.add_parser("process-running", help="query one launcher guard by image name")
    p_running.add_argument("name")
    sub.add_parser("process-stream", help="read numbered launcher process checks from stdin")

    p_chk = sub.add_parser("check", help="check active safety latch; exit 0 clear, 3 blocked")
    p_chk.add_argument("--mode", choices=("interactive", "batch"), default="interactive")
    p_chk.add_argument("--map", dest="map_id", default=None)
    p_chk.add_argument("--pos", default=None, help="current X,Y map coordinates")
    p_chk.add_argument("--logs-dir", default=None)
    p_chk.add_argument("--no-auto-clear", action="store_true")
    p_chk.add_argument("--json", action="store_true")

    p_st = sub.add_parser("status", help="print active safety latch status")
    p_st.add_argument("--logs-dir", default=None)
    p_st.add_argument("--json", action="store_true")

    p_clr = sub.add_parser("clear", help="clear active safety latch")
    p_clr.add_argument("--logs-dir", default=None)
    p_clr.add_argument("--all", action="store_true", help="also remove nav_blind.flag and legacy HUMAN_NEEDED.txt")
    p_clr.add_argument("--map", dest="map_id", default="1453")

    args = ap.parse_args(argv)
    if args.cmd == "process-stream":
        return _serve_image_checks(sys.stdin, sys.stdout)
    if args.cmd == "process-running":
        running = process_image_running((args.name.lower(),))
        if running is None:
            return 2
        print("present" if running else "absent")
        return 0
    if args.cmd == "check":
        res = evaluate(mode=args.mode, map_id=args.map_id, pos=args.pos,
                       logs_dir=args.logs_dir, auto_clear=not args.no_auto_clear)
        if args.json:
            print(json.dumps(res, indent=2))
        elif res["blocked"]:
            print(res["message"])
        elif res["auto_cleared"]:
            print(res["message"])
        return 3 if res["blocked"] else 0

    if args.cmd == "status":
        latch = read_active(logs_dir=args.logs_dir)
        if args.json:
            print(json.dumps({"active": latch is not None, "latch": latch}, indent=2))
        else:
            txt = format_status(logs_dir=args.logs_dir)
            print(txt if txt else "safety latch: clear")
        return 0

    if args.cmd == "clear":
        legacy = (DEFAULT_NAV_ROOT / str(args.map_id) / "HUMAN_NEEDED.txt") if args.all else None
        removed = clear(logs_dir=args.logs_dir, include_blind_flag=args.all, legacy_hn_path=legacy)
        print("cleared: %s" % (", ".join(removed) if removed else "nothing active"))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
