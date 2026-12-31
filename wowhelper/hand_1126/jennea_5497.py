"""Single visit to Jennea in the Sanctum. Run only through the guarded menu."""
import csv
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import mt_portal

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT))
import check_env  # noqa: E402
import navhome  # noqa: E402

LOGS = ROOT.parent / "logs" / "nav2"
ROOM = ROOT / "hand_1126" / "mage_tower"
STREET = (51.3464, 86.8108)
LAND = (48.1784, 88.1904)
GARION = (48.9832, 86.4920)
REJOIN = (48.7568, 86.6880)
JENNEA = (49.5240, 86.1248)
NPC = (49.56, 85.80)
FILES = {"entry": "route_J_entry.txt", "landing": "route_J_landing.txt",
         "rejoin": "route_J_rejoin.txt",
         "there": "route_J_garion_to_jennea.txt", "back": "route_J_back_to_garion.txt"}


class Halt(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Halt(reason)


def distance(a, b):
    return math.hypot((a[0]-b[0])*17.7, (a[1]-b[1])*11.8)


def fields(text, tag):
    lines = [x for x in text.splitlines() if x.startswith(tag + " result=")]
    require(len(lines) == 1, "noexec")
    return dict(x.split("=", 1) for x in lines[0].split() if "=" in x)


def coordinates(p):
    x, y = map(float, p.split(","))
    require(math.isfinite(x) and math.isfinite(y), "nopos")
    return x, y


def last_position(out):
    """Never report an earlier stand as the endpoint of a failed walk."""
    try:
        x, y = coordinates(out.get("pos", "-"))
        if 0 < x < 100 and 0 < y < 100:
            return "%.4f,%.4f" % (x, y)
    except (Halt, ValueError, AttributeError):
        pass
    return "-"


def confirmed_rejoin(p, heading):
    """The old bend overlaps other floors. Require the last trip's portal and stall evidence."""
    try:
        with (ROOT / "data/npcmenu/menu_runs.tsv").open(encoding="utf-8-sig", newline="") as f:
            row = None
            for row in csv.DictReader(f, delimiter="\t"):
                pass
        if not row or (row["map_id"], row["npc_id"], row["action"], row["verdict"]) != (
                "1453", "5497", "hand_route", "failed"):
            return False
        name = row["log_name"]
        if not re.fullmatch(r"menu_hand_5497_[0-9]{4}_[0-9]{6}\.txt", name):
            return False
        path = LOGS / name
        if not 0 <= time.time() - path.stat().st_mtime <= 3600:
            return False
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        i = lines.index("MTPORTAL verdict=jumped")
        if lines[i+1:i+3] != ["MTSETTLE verdict=settled", "route in: " + FILES["landing"]]:
            return False
        tail = lines[i+3:]
        if len(tail) != 2 or not tail[1].startswith("ROUTE_TALK_END code=4 why=legstop "):
            return False
        out = fields(tail[0], "walk2")
        return (out["result"] == "stall" and out["idx"] == "18/23"
                and distance(coordinates(out["pos"]), REJOIN) <= 0.15
                and distance(p, coordinates(out["pos"])) <= 0.15
                and abs((float(heading) - float(out["facing"]) + 180) % 360 - 180) <= 8)
    except (Halt, OSError, ValueError, KeyError, TypeError, csv.Error):
        return False


def safe(h, who):
    require(h and h.get("result") == "ok" and h.get("ok") == "1"
            and h.get("hash") == who and h.get("map") == "1453", "nopos")
    f, g = int(h["flags1"], 16), int(h["flags2"], 16)
    require((f & 0x20007) == 0x20007 and not (f & 0x7be0)
            and h.get("focus") == "-" and float(h["speed"]) == 0, "flags")
    require(not (g & 0x3fe8) and h.get("npc") == "0" and h.get("itype") == "0", "window")
    return coordinates(h["pos"]), bool(f & 0x400)


class Trip:
    def __init__(self, config):
        self.exe = ROOT / config["exe"]
        self.prefix = config["prefix_steps"]
        try:
            self.who = navhome.char_number(cfg=config)
        except navhome.NotSet as exc:
            print("navhome:", exc)
            raise Halt("usage")
        require(self.exe.name == "nav_r38npc2.exe" and self.prefix[:2] == ["anychar", "navchar:" + self.who]
                and all(s.startswith("navset:") and ";" not in s for s in self.prefix[2:]), "usage")
        self.pos = "-"

    def guard(self):
        for name in ("data/nav/STOP", "data/nav/1453/STOP", "data/npcmenu/ROUND_STOP"):
            require(not (ROOT / name).exists(), "stop")
        require(not (LOGS / "nav_blind.flag").exists(), "blindgap")
        require((ROOT / "BARWATCH_STOP").is_file(), "barwatch")

    def invoke(self, op):
        self.guard()
        steps = self.prefix[:2] if op == "hud" else self.prefix + ["navset:combatrun:1"]
        if op.startswith("walk2:") and FILES["entry"] in op:
            steps.append("navset:fallms:1000")
        r = subprocess.run([str(self.exe), str(LOGS), ";".join(steps + [op])],
                           cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           encoding="utf-8", errors="replace")
        for line in r.stdout.splitlines():
            if line.startswith(("walk2 result=", "standtalk result=", "softwait result=", "face2 result=")):
                print(line)
        require(r.returncode == 0, "noexec")
        return r.stdout

    def read(self):
        h = fields(self.invoke("hud"), "hud")
        p, indoors = safe(h, self.who)
        self.heading = h.get("heading")
        self.pos = h["pos"]
        return p, indoors

    def check(self, point, limit, inside=True):
        p, indoors = self.read()
        require(indoors == inside and distance(p, point) <= limit, "notstart")
        return p

    def walk(self, key, seconds):
        path = ROOM / FILES[key]
        print("route in:" if key != "back" else "route back:", path.name)
        self.pos = "-"
        out = fields(self.invoke("walk2:%s:%d" % (path.as_posix(), seconds)), "walk2")
        self.pos = last_position(out)
        if out["result"] == "blindgap":
            raise Halt("blindgap")
        if out["result"] == "stall":
            raise Halt("jennea_stall")
        if key != "entry":
            require(out["result"] == "arrived", "leg_notarrived")
            return
        require(out["result"] == "portal_landed", "portal")
        trace = Path(out["log"]).resolve()
        require(trace.parent == LOGS.resolve() and trace.match("walk2_*.csv"), "portal")
        verdict = mt_portal.judge(mt_portal.read_csv(str(trace)), LAND)
        print("MTPORTAL verdict=" + verdict["verdict"])
        require(verdict["verdict"] == "jumped", "portal")
        self.settle()

    def settle(self):
        reads = []
        for i in range(8):
            if i:
                time.sleep(1)
            h = fields(self.invoke("hud"), "hud")
            reads.append((time.monotonic(), h))
        v = mt_portal.settle(reads, LAND)
        print("MTSETTLE verdict=" + v["verdict"])
        require(v["verdict"] == "settled", "portal")
        self.check(LAND, 1.5)

    def exit_room(self):
        self.check(JENNEA, 1.0)
        # The Git Bash that the menu starts every script with. A plain "bash" can be the one of WSL: Windows looks in
        # System32 before PATH.
        if not os.path.isfile(check_env.BASH):
            print("no Git Bash:", check_env.BASH)
            raise Halt("notback")
        self.walk("back", 12)
        self.check(GARION, 1.0)
        self.guard()
        # The standard exit performs its own start, portal, settling and ramp checks.
        r = subprocess.run([check_env.BASH, "hand_1126/mage_tower_exit.sh"], cwd=ROOT)
        require(r.returncode == 0, "notback")
        self.check(STREET, 4.0, False)

    def run(self, mode):
        if mode == "exit":
            self.exit_room()
            return 0
        require(mode in ("inside", "street"), "usage")
        if mode == "street":
            self.check(STREET, 2.0, False)
            self.walk("entry", 70)
            self.walk("landing", 20)
        p, inside = self.read()
        require(inside, "notstart")
        if mode == "inside" and distance(p, REJOIN) <= 0.15:
            require(confirmed_rejoin(p, self.heading), "jennea_origin")
            self.walk("rejoin", 12)
            p = self.check(GARION, 1.0)
        beside = mode == "inside" and distance(p, JENNEA) <= 0.8
        if not beside:
            require(distance(p, GARION) <= 1.0, "notstart")
            self.walk("there", 12)
        p = self.check(JENNEA, 0.8)
        require(distance(p, NPC) <= 4.5, "stand_far")
        # One verified soft-target key. No click fallback, retries or window close.
        raw = self.invoke("standtalk:5497:49.5600:85.8000:4.5:2:-:0")
        st = fields(raw, "standtalk")
        if st["result"] == "window":
            ia = fields(raw, "interact2")
            require(st["npc"] == "5497" and st["st_press"] == "window" and st["st_close"] == "0"
                    and ia["npc"] == "5497" and ia["result"] == "window" and ia["how"] == "key"
                    and ia["presses"] == "1" and ia["clicks"] == "0" and ia["wrong"] == "0"
                    and float(ia["press_yards"]) <= 4.5, "wrongwindow")
            print("npc 5497: " + next(x for x in raw.splitlines() if x.startswith("interact2 result=")))
            print("ROUTE_TALK_KEEP npc=5497")
            print("ROUTE_TALK_END code=0 why=done pos=" + self.pos)
            return 0
        # Return only on a clean miss without a key. Never move after a possible window.
        require(st["result"] == "nosoft" and st.get("st_press") == "-"
                and st.get("npc") == "5497" and "interact2 result=" not in raw, "noanswer")
        print("npc 5497: interact2 result=notseen target=0")
        if mode == "street":
            self.exit_room()
        elif not beside:
            self.check(JENNEA, 0.8)
            self.walk("back", 12)
            self.check(GARION, 1.0)
        print("ROUTE_TALK back at " + self.pos)
        print("ROUTE_TALK_END code=1 why=missed pos=" + self.pos)
        return 1


def main(mode):
    trip = None
    try:
        require(mode == "exit" or os.environ.get("HAND_KEEP_WINDOW") == "5497", "usage")
        config = json.loads((ROOT / "data/nav/config.json").read_text(encoding="utf-8-sig"))
        trip = Trip(config)
        return trip.run(mode)
    except (Halt, OSError, ValueError, KeyError, TypeError) as exc:
        why = str(exc) if isinstance(exc, Halt) else "noexec"
        code = 3 if why == "stop" else 4
        tag = "MAGE_EXIT_END" if mode == "exit" else "ROUTE_TALK_END"
        reason = {"portal": "noportal", "window": "window_open", "noanswer": "press_nowindow",
                  "wrongwindow": "press_wrongwindow", "leg_notarrived": "legstop"}.get(why, why)
        print("%s code=%s why=%s pos=%s" % (tag, code, reason, trip.pos if trip else "-"))
        return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) == 2 else ""))
