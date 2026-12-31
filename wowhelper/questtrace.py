#!/usr/bin/env python3
"""questtrace.py - offline reader for QuestieTrace SavedVariables (read only).

Session encoding (QuestieTrace Modules/Export/Encoding.lua):
  Lua table -> C_EncodingUtil.SerializeCBOR -> CompressString(Deflate)
            -> LibDeflate:EncodeForPrint (6-bit alphabet a-z A-Z 0-9 ( ))
Decoded session (Modules/globals.lua SessionRecord):
  schemaVersion, name, startedAt, duration, buildInfo,
  events   = [ {t, tp, e = eventName, a = {n = count, [1..n] = args}} ]
  functions = { apiName = stream | {param = stream} }, stream = [ {t, tp, v} ]
              (change-only samples; e.g. C_Map.GetPlayerMapPosition every 0.2 s)
  functionsDelta = { apiName = {t, tp, initial = [...], delta = [{t, add, remove}]} }

Usage:
  python questtrace.py sessions [--out f]
  python questtrace.py events <session|index> --out file.tsv
  python questtrace.py summary [--session s] --out file.json
  python questtrace.py streams <session> --out file.json   (stream names, counts, examples)
  python questtrace.py trail <session> --out file.tsv      (player position samples)
  python questtrace.py interactions <session> --out file.tsv
Options: --wtf <WTF dir>  (default: the folder WTF of the game, see navhome.py)
Account / character folder names are never printed; files are shown as char1, char2, ...
"""

import argparse
import bisect
import glob
import json
import os
import re
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import navhome  # noqa: E402
from questdb import CLIENT, cbor_loads, jsonable  # noqa: E402

DEFAULT_WTF = CLIENT and os.path.join(CLIENT, "WTF")
ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789()"
SIX = {c: i for i, c in enumerate(ALPHABET)}

# ---------------------------------------------------------------------------
# LibDeflate DecodeForPrint
# ---------------------------------------------------------------------------


def decode_for_print(s):
    s = s.strip()
    out = bytearray()
    n = len(s)
    i = 0
    while i + 4 <= n:
        x1, x2, x3, x4 = SIX[s[i]], SIX[s[i + 1]], SIX[s[i + 2]], SIX[s[i + 3]]
        cache = x1 + x2 * 64 + x3 * 4096 + x4 * 262144
        out += bytes((cache & 255, (cache >> 8) & 255, (cache >> 16) & 255))
        i += 4
    cache = 0
    bitlen = 0
    while i < n:
        cache += SIX[s[i]] << bitlen
        bitlen += 6
        i += 1
    while bitlen >= 8:
        out.append(cache & 255)
        cache >>= 8
        bitlen -= 8
    return bytes(out)


def inflate(data):
    for wbits in (-15, 15, 31):
        try:
            return zlib.decompress(data, wbits)
        except zlib.error:
            continue
    raise ValueError("cannot inflate payload")


def decode_session(encoded):
    return cbor_loads(inflate(decode_for_print(encoded)))


# ---------------------------------------------------------------------------
# Minimal Lua SavedVariables parser
# ---------------------------------------------------------------------------

class LuaParser(object):
    def __init__(self, text):
        self.s = text
        self.i = 0
        self.n = len(text)

    def ws(self):
        s, n = self.s, self.n
        while self.i < n:
            c = s[self.i]
            if c in " \t\r\n,;":
                self.i += 1
            elif s.startswith("--", self.i):
                j = s.find("\n", self.i)
                self.i = n if j < 0 else j + 1
            else:
                break

    def parse_file(self):
        out = {}
        while True:
            self.ws()
            if self.i >= self.n:
                break
            m = re.compile(r"[A-Za-z_][A-Za-z0-9_]*").match(self.s, self.i)
            if not m:
                raise ValueError("unexpected at %d" % self.i)
            name = m.group(0)
            self.i = m.end()
            self.ws()
            if self.s[self.i] != "=":
                raise ValueError("expected = at %d" % self.i)
            self.i += 1
            out[name] = self.value()
        return out

    def value(self):
        self.ws()
        s = self.s
        c = s[self.i]
        if c == "{":
            return self.table()
        if c == '"' or c == "'":
            return self.string()
        if s.startswith("true", self.i):
            self.i += 4
            return True
        if s.startswith("false", self.i):
            self.i += 5
            return False
        if s.startswith("nil", self.i):
            self.i += 3
            return None
        m = re.compile(r"-?(?:0x[0-9a-fA-F]+|(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|inf|nan)").match(s, self.i)
        if not m:
            raise ValueError("bad value at %d: %r" % (self.i, s[self.i:self.i + 20]))
        self.i = m.end()
        t = m.group(0)
        if "x" in t:
            return int(t, 16)
        try:
            return int(t)
        except ValueError:
            return float(t)

    def string(self):
        s = self.s
        q = s[self.i]
        self.i += 1
        buf = []
        while True:
            c = s[self.i]
            if c == q:
                self.i += 1
                break
            if c == "\\":
                d = s[self.i + 1]
                if d.isdigit():
                    m = re.compile(r"\d{1,3}").match(s, self.i + 1)
                    buf.append(chr(int(m.group(0))))
                    self.i = m.end()
                    continue
                buf.append({"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'",
                            "\n": "\n", "a": "\a", "b": "\b"}.get(d, d))
                self.i += 2
                continue
            buf.append(c)
            self.i += 1
        txt = "".join(buf)
        # \ddd escapes produce raw bytes; re-decode as UTF-8 when possible
        if any(ord(ch) > 127 and ord(ch) < 256 for ch in txt):
            try:
                txt = txt.encode("latin-1").decode("utf-8")
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
        return txt

    def table(self):
        self.i += 1
        out = {}
        auto = 1
        while True:
            self.ws()
            if self.s[self.i] == "}":
                self.i += 1
                break
            if self.s[self.i] == "[":
                self.i += 1
                key = self.value()
                self.ws()
                self.i += 1  # ]
                self.ws()
                self.i += 1  # =
                out[key] = self.value()
            else:
                m = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)").match(self.s, self.i)
                if m:
                    self.i = m.end()
                    out[m.group(1)] = self.value()
                else:
                    out[auto] = self.value()
                    auto += 1
        return out


def lua_list(t):
    if isinstance(t, list):
        return t
    if isinstance(t, dict):
        keys = sorted(k for k in t if isinstance(k, int))
        return [t[k] for k in keys]
    return []


# ---------------------------------------------------------------------------
# Session discovery
# ---------------------------------------------------------------------------

def find_files(wtf):
    chars = sorted(glob.glob(os.path.join(wtf, "Account", "*", "*", "*", "SavedVariables",
                                          "QuestieTrace.lua")))
    accts = sorted(glob.glob(os.path.join(wtf, "Account", "*", "SavedVariables", "QuestieTrace.lua")))
    return [("char%d" % (i + 1), p) for i, p in enumerate(chars)], \
           [("account%d" % (i + 1), p) for i, p in enumerate(accts)]


def load_sessions(wtf):
    if not wtf:
        raise SystemExit("questtrace: where is the game? Give --wtf <folder WTF>, or " + navhome.NO_GAME)
    chars, _ = find_files(wtf)
    out = []
    for label, path in chars:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            data = LuaParser(f.read()).parse_file()
        cdb = data.get("QuestieTraceCharacter") or {}
        for s in lua_list(cdb.get("sessions")):
            out.append({"file": label, "name": s.get("name"), "eventCount": s.get("eventCount"),
                        "duration": s.get("duration"), "schemaVersion": s.get("schemaVersion"),
                        "encoded": s.get("encoded"), "live": False})
        cur = cdb.get("currentSession")
        if isinstance(cur, dict) and cur.get("events"):
            out.append({"file": label, "name": (cur.get("name") or "currentSession"),
                        "eventCount": len(lua_list(cur.get("events"))),
                        "duration": cur.get("duration"), "schemaVersion": cur.get("schemaVersion"),
                        "raw": cur, "live": True})
    return out


def get_session(wtf, key):
    sessions = load_sessions(wtf)
    pick = None
    if key.isdigit() and int(key) < len(sessions):
        pick = sessions[int(key)]
    else:
        for s in sessions:
            if s["name"] == key or "%s:%s" % (s["file"], s["name"]) == key:
                pick = s
                break
    if pick is None:
        raise SystemExit("session not found: %s" % key)
    if pick.get("raw") is not None:
        return pick, normalize_lua(pick["raw"])
    return pick, decode_session(pick["encoded"])


def normalize_lua(v):
    """Turn Lua-parsed dicts with 1..n keys into lists (like CBOR arrays)."""
    if isinstance(v, dict):
        if v and all(isinstance(k, int) for k in v) and sorted(v) == list(range(1, len(v) + 1)):
            return [normalize_lua(v[k]) for k in sorted(v)]
        return {k: normalize_lua(x) for k, x in v.items()}
    return v


# ---------------------------------------------------------------------------
# Session analysis helpers
# ---------------------------------------------------------------------------

def args_of(ev):
    a = ev.get("a")
    if isinstance(a, dict):
        n = a.get("n") or 0
        return [a.get(i) for i in range(1, int(n) + 1)]
    if isinstance(a, list):
        return a
    return []


class Stream(object):
    def __init__(self, entries):
        self.entries = [e for e in (entries or []) if isinstance(e, dict) and "t" in e]
        self.times = [e["t"] for e in self.entries]

    def at(self, t):
        i = bisect.bisect_right(self.times, t) - 1
        if i < 0:
            return None, None
        return self.entries[i].get("v"), self.entries[i]["t"]


def stream_list(entries):
    if isinstance(entries, list):
        return entries
    if isinstance(entries, dict):
        # parameterized streams are keyed by their argument, e.g. {"player": [...]}
        if "player" in entries and not any(isinstance(k, int) for k in entries):
            return stream_list(entries["player"])
        return lua_list(entries)
    return []


GUID_RE = re.compile(r"^(Creature|Vehicle|GameObject|Pet)-\d+-\d+-\d+-\d+-(\d+)-")


def guid_id(g):
    if not isinstance(g, str):
        return None, None
    m = GUID_RE.match(g)
    if not m:
        return None, None
    return m.group(1), int(m.group(2))


class Context(object):
    def __init__(self, session):
        f = session.get("functions") or {}
        self.f = f
        self.pos = Stream(stream_list(f.get("C_Map.GetPlayerMapPosition")))
        self.map = Stream(stream_list(f.get("C_Map.GetBestMapForUnit")))
        self.zone = Stream(stream_list(f.get("GetZoneText")))
        self.subzone = Stream(stream_list(f.get("GetSubZoneText")))
        g = f.get("UnitGUID") or {}
        self.guid = {tok: Stream(stream_list(g.get(tok))) for tok in ("target", "npc", "questnpc", "mouseover")} \
            if isinstance(g, dict) else {}

    def where(self, t):
        p, _ = self.pos.at(t)
        m, _ = self.map.at(t)
        z, _ = self.zone.at(t)
        sz, _ = self.subzone.at(t)
        x = y = None
        if isinstance(p, dict):
            x, y = p.get("x"), p.get("y")
        return m, x, y, z, sz

    def unit(self, tok, t, maxage=None):
        st = self.guid.get(tok)
        if not st:
            return None
        v, vt = st.at(t)
        if v is None:
            return None
        if maxage is not None and t - vt > maxage:
            return v
        return v


QUEST_EVENTS = {"QUEST_ACCEPTED", "QUEST_TURNED_IN", "QUEST_REMOVED", "QUEST_COMPLETE",
                "QUEST_DETAIL", "QUEST_PROGRESS", "QUEST_FINISHED", "QUEST_LOG_UPDATE",
                "QUEST_WATCH_UPDATE", "QUEST_GREETING", "QUEST_ACCEPT_CONFIRM"}


def quest_id_from(ev_name, args):
    if ev_name == "QUEST_ACCEPTED":
        # Classic: (questLogIndex, questID); retail-style: (questID)
        nums = [a for a in args if isinstance(a, int)]
        return nums[-1] if nums else None
    if ev_name in ("QUEST_TURNED_IN", "QUEST_REMOVED", "QUEST_WATCH_UPDATE", "QUEST_ACCEPT_CONFIRM"):
        return args[0] if args and isinstance(args[0], int) else None
    return None


def event_rows(session):
    ctx = Context(session)
    rows = []
    for ev in stream_list(session.get("events")):
        if not isinstance(ev, dict):
            continue
        t = ev.get("t") or 0
        name = ev.get("e")
        args = args_of(ev)
        m, x, y, z, sz = ctx.where(t)
        tgt = ctx.unit("target", t)
        npc = ctx.unit("npc", t)
        qnpc = ctx.unit("questnpc", t)
        npc_kind, npc_id = guid_id(npc or qnpc)
        tgt_kind, tgt_id = guid_id(tgt)
        rows.append({
            "t": round(t, 3), "event": name, "mapId": m,
            "x": None if x is None else round(x * 100, 2),
            "y": None if y is None else round(y * 100, 2),
            "zone": z, "subzone": sz,
            "npc_kind": npc_kind, "npc_id": npc_id,
            "target_kind": tgt_kind, "target_id": tgt_id,
            "quest_id": quest_id_from(name, args),
            "args": jsonable(args),
        })
    return rows


def write_tsv(path, header, rows):
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(header) + "\n")
        for r in rows:
            cells = []
            for h in header:
                v = r.get(h)
                if v is None:
                    v = ""
                elif isinstance(v, (list, dict)):
                    v = json.dumps(v, ensure_ascii=False)
                cells.append(str(v).replace("\t", " ").replace("\n", " "))
            f.write("\t".join(cells) + "\n")


def emit(text, out):
    if out:
        d = os.path.dirname(os.path.abspath(out))
        os.makedirs(d, exist_ok=True)
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        sys.stdout.write("wrote %s\n" % out)
    else:
        sys.stdout.write(text)


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa
        pass
    ap = argparse.ArgumentParser(description="QuestieTrace session reader (read only)")
    ap.add_argument("--wtf", default=DEFAULT_WTF)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("sessions")
    p.add_argument("--out")
    p = sub.add_parser("events")
    p.add_argument("session")
    p.add_argument("--out", required=True)
    p = sub.add_parser("summary")
    p.add_argument("--session", action="append")
    p.add_argument("--out", required=True)
    p = sub.add_parser("streams")
    p.add_argument("session")
    p.add_argument("--out", required=True)
    p = sub.add_parser("trail")
    p.add_argument("session")
    p.add_argument("--out", required=True)
    p = sub.add_parser("interactions")
    p.add_argument("session")
    p.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2

    if args.cmd == "sessions":
        lines = ["index\tfile\tname\tevents\tduration_s\tschema\tlive"]
        for i, s in enumerate(load_sessions(args.wtf)):
            d = s["duration"]
            lines.append("%d\t%s\t%s\t%s\t%s\t%s\t%s" % (
                i, s["file"], s["name"], s["eventCount"],
                "" if d is None else "%.0f" % d, s["schemaVersion"], s["live"]))
        emit("\n".join(lines) + "\n", args.out)

    elif args.cmd == "events":
        info, sess = get_session(args.wtf, args.session)
        rows = event_rows(sess)
        write_tsv(args.out, ["t", "event", "mapId", "x", "y", "zone", "subzone", "npc_kind",
                             "npc_id", "target_kind", "target_id", "quest_id", "args"], rows)
        sys.stdout.write("wrote %s (%d events)\n" % (args.out, len(rows)))

    elif args.cmd == "summary":
        sessions = load_sessions(args.wtf)
        keys = args.session or [str(i) for i in range(len(sessions))]
        result = {}
        for k in keys:
            info, sess = get_session(args.wtf, k)
            per = {}
            for r in event_rows(sess):
                e = per.setdefault(r["event"], {"count": 0, "example": None})
                e["count"] += 1
                if e["example"] is None:
                    e["example"] = r
            f = sess.get("functions") or {}
            streams = {}
            for name, v in f.items():
                if isinstance(v, dict) and not ("t" in v):
                    streams[name] = {str(tok): len(stream_list(x)) for tok, x in v.items()}
                else:
                    streams[name] = len(stream_list(v))
            result["%s:%s" % (info["file"], info["name"])] = {
                "schemaVersion": sess.get("schemaVersion"), "duration": sess.get("duration"),
                "buildInfo": jsonable(sess.get("buildInfo")),
                "event_types": dict(sorted(per.items(), key=lambda kv: -kv[1]["count"])),
                "function_streams": streams,
                "functionsDelta": sorted((sess.get("functionsDelta") or {}).keys()),
                "other_keys": sorted(k2 for k2 in sess.keys()
                                     if k2 not in ("events", "functions", "functionsDelta")),
            }
        emit(json.dumps(jsonable(result), ensure_ascii=False, indent=1) + "\n", args.out)

    elif args.cmd == "streams":
        info, sess = get_session(args.wtf, args.session)
        f = sess.get("functions") or {}
        out = {}
        for name, v in f.items():
            if isinstance(v, dict) and "t" not in v:
                out[name] = {str(tok): {"count": len(stream_list(x)),
                                        "first": jsonable(stream_list(x)[:2])}
                             for tok, x in list(v.items())[:30]}
            else:
                lst = stream_list(v)
                out[name] = {"count": len(lst), "first": jsonable(lst[:3])}
        out["__functionsDelta__"] = {k: {"initial_n": len(stream_list((d or {}).get("initial"))),
                                         "delta_n": len(stream_list((d or {}).get("delta"))),
                                         "first_delta": jsonable(stream_list((d or {}).get("delta"))[:2])}
                                     for k, d in (sess.get("functionsDelta") or {}).items()}
        emit(json.dumps(out, ensure_ascii=False, indent=1) + "\n", args.out)

    elif args.cmd == "trail":
        info, sess = get_session(args.wtf, args.session)
        ctx = Context(sess)
        rows = []
        for e in ctx.pos.entries:
            v = e.get("v")
            m, _ = ctx.map.at(e["t"])
            z, _ = ctx.zone.at(e["t"])
            sz, _ = ctx.subzone.at(e["t"])
            if isinstance(v, dict):
                rows.append({"t": round(e["t"], 3), "mapId": m, "x": round(v["x"] * 100, 2),
                             "y": round(v["y"] * 100, 2), "zone": z, "subzone": sz})
            else:
                rows.append({"t": round(e["t"], 3), "mapId": m, "zone": z, "subzone": sz})
        write_tsv(args.out, ["t", "mapId", "x", "y", "zone", "subzone"], rows)
        sys.stdout.write("wrote %s (%d samples)\n" % (args.out, len(rows)))

    elif args.cmd == "interactions":
        info, sess = get_session(args.wtf, args.session)
        keep = {"QUEST_ACCEPTED", "QUEST_TURNED_IN", "QUEST_DETAIL", "QUEST_PROGRESS",
                "QUEST_COMPLETE", "QUEST_GREETING", "GOSSIP_SHOW", "MERCHANT_SHOW",
                "TRAINER_SHOW", "TAXIMAP_OPENED", "BANKFRAME_OPENED", "QUEST_REMOVED",
                "PLAYER_TARGET_CHANGED", "LOOT_OPENED"}
        rows = [r for r in event_rows(sess) if r["event"] in keep]
        write_tsv(args.out, ["t", "event", "mapId", "x", "y", "subzone", "npc_kind", "npc_id",
                             "target_kind", "target_id", "quest_id", "args"], rows)
        sys.stdout.write("wrote %s (%d rows)\n" % (args.out, len(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
