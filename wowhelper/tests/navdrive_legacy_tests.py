#!/usr/bin/env python3
# -*- coding: ascii -*-
"""Offline legacy test suites extracted from wowhelper/navdrive.py.

Loaded on demand into navdrive's namespace by navdrive.run_tests() so module-level
monkey-patches in historical test groups remain 100% compatible while keeping
production navdrive.py ~15,200 lines smaller.
"""
import os as _os_lt
import sys as _sys_lt

if "navdrive" not in _sys_lt.modules:
    _WOWHELPER_DIR = _os_lt.path.dirname(_os_lt.path.dirname(_os_lt.path.abspath(__file__)))
    if _WOWHELPER_DIR not in _sys_lt.path:
        _sys_lt.path.insert(0, _WOWHELPER_DIR)
    import navdrive  # noqa: E402
else:
    navdrive = _sys_lt.modules["navdrive"]


# ---------------------------------------------------------------------------
# unit tests (no exe)
# ---------------------------------------------------------------------------

def _run_legacy_tests(only=None):
    import tempfile
    ok = [0, 0]

    def check(name, cond):
        ok[0 if cond else 1] += 1
        print("%s %s" % ("ok  " if cond else "FAIL", name))
    if only:
        # one group only (tests --only 12 | 114 | 13): the full suite takes minutes
        tmp = tempfile.mkdtemp()
        {"12": run_tests_12, "114": run_tests_114, "13": run_tests_13, "14": run_tests_14,
         "15": run_tests_15, "15b": run_tests_15b, "15c": run_tests_15c, "16": run_tests_16,
         "17": run_tests_17, "18": run_tests_18, "19": run_tests_19,
         "19b": run_tests_19b, "20": run_tests_20, "21": run_tests_21, "22": run_tests_22,
         "23": run_tests_23, "24": run_tests_24, "25": run_tests_25, "26": run_tests_26,
         "29": run_tests_29, "30": run_tests_30, "31": run_tests_31,
         "33": run_tests_33, "34": run_tests_34, "35": run_tests_35,
         "38": run_tests_38, "36": run_tests_36, "39": run_tests_39, "37": run_tests_37,
         "40": run_tests_40, "41": run_tests_41, "42": run_tests_42,
         "44": run_tests_44, "45": run_tests_45, "46": run_tests_46, "46b": run_tests_46b,
         "47": run_tests_47, "x25": run_tests_x25, "r1": run_tests_r1}[only](check, tmp)
        print("%d passed, %d failed" % (ok[0], ok[1]))
        return 0 if ok[1] == 0 else 1
    ln = ("walk2 result=stall idx=3/7 pos=55.9600,69.3000 facing=271.5 dist_yd=12.4 ms=4210 cycles=40 "
          "cycle_ms=98/140 cross_max_yd=0.42 reaims=1 stall=55.9610,69.2950,271.5 flags1=0x20007 flags2=0x0 "
          "log=walk2_3.csv")
    d = navmap.parse_result_line(ln)
    check("walk2 line: step and result", d["step"] == "walk2" and d["result"] == "stall")
    check("walk2 line: pos", split_nums(d["pos"], 2) == [55.96, 69.3])
    check("walk2 line: stall triple", split_nums(d["stall"], 3) == [55.961, 69.295, 271.5])
    check("walk2 line: idx", d["idx"] == "3/7" and d["cycle_ms"] == "98/140")
    check("walk2 line: flags hex", navmap.parse_int_flags(d["flags1"]) == 0x20007)
    check("walk2 line: log", d["log"] == "walk2_3.csv")
    d = navmap.parse_result_line("interact2 result=window npc=1286 win=0x60 itype=5 stand=64.5600,71.5500,92.0 "
                                 "steps=2")
    check("interact2 line", d["result"] == "window" and d["npc"] == "1286" and
          split_nums(d["stand"], 3) == [64.56, 71.55, 92.0] and d["steps"] == "2")
    d = navmap.parse_result_line("walk2 result=water idx=2/5 pos=56.9,73.7 left=1 flags1=0x200A1 log=walk2_9.csv")
    check("water line with left=", d["result"] == "water" and d["left"] == "1")
    check("not a result line", navmap.parse_result_line("walk2 starting route.txt") is None)
    out = "navchar ok\nsome text\nwalk2 result=arrived idx=4/4 pos=1.0,2.0 log=a.csv\n"
    check("find_result picks the step line", find_result(out, "walk2")["result"] == "arrived")
    check("find_result ignores other steps", find_result(out, "interact2") is None)
    # lines from the real executor (offline mode, 2026-11-14)
    real = [
        "walk2 result=notexpected idx=0/0 pos=0.0000,0.0000 facing=0.0 dist_yd=0.00 ms=939 cycles=6 cycle_ms=154/175 "
        "cross_max_yd=0.00 reaims=0 stall=- flags1=0x00000 flags2=0x00000 log=C:\\WoWF_GuideHelper\\logs"
        "\\nav2_review\\walk2_1.csv arr_err_yd=- turns=0 toggles=0 decode_fails=0 turn_rate=0.2100 reason=namestrip "
        "water=cells=0/0 walkmode=run_assumed",
        "walk2 result=notexpected reason=nonavchar (give navchar:<hash> first; nothing sent)",
        "interact2 result=notexpected npc=1719 win=0x0000 itype=0 stand=- steps=0 how=- presses=0 clicks=0 wrong=0 "
        "closed=- dist_yd=- soft_seen=0 reason=namestrip",
        "backoff result=notexpected moved_yd=0.00 pos=51.5012,69.2036 facing=142.3 reason=namestrip",
        "face2 result=notexpected facing=142.3 err=999.0 presses=0 turn_rate=0.2100 reason=namestrip",
        "walkmode result=notexpected state=run verified=0 how=- probe_speed=-1.00 runspeed=-1.00 toggled=0 "
        "runspeed_follows_toggle=-1 reason=namestrip",
        "navchar result=ok hash=35622",
    ]
    pr = [navmap.parse_result_line(x) for x in real]
    check("real lines: all parse, steps and results", [(d["step"], d["result"]) for d in pr] == [
        ("walk2", "notexpected"), ("walk2", "notexpected"), ("interact2", "notexpected"), ("backoff", "notexpected"),
        ("face2", "notexpected"), ("walkmode", "notexpected"), ("navchar", "ok")])
    check("real walk2: stall=- gives no stall, log keeps the Windows path, reason",
          split_nums(pr[0]["stall"], 3) is None and pr[0]["log"].endswith("walk2_1.csv") and
          pr[0]["reason"] == "namestrip" and pr[0]["water"] == "cells=0/0")
    check("real walk2 nonavchar", pr[1]["reason"] == "nonavchar")
    check("real interact2: stand=- gives none", split_nums(pr[2]["stand"], 2) is None and pr[2]["npc"] == "1719")
    check("real backoff pos / moved_yd", split_nums(pr[3]["pos"], 2) == [51.5012, 69.2036] and
          pr[3]["moved_yd"] == "0.00")
    check("notexpected is a hard stop", "notexpected" in HARD_RESULTS)
    for w in ("noscale", "badroute", "notsent", "noprobe"):
        check("%s is a hard stop" % w, w in HARD_RESULTS)
    check("backoff done is known, ok is not", "done" in BACKOFF_RESULTS and "ok" not in BACKOFF_RESULTS)
    newl = ("walk2 result=waterahead idx=2/5 pos=56.1,73.2 facing=90.0 water_at_yd=6.5 waterfile=E:/x/walk2_4_water.txt "
            "voidfile=- mm_out=21 mm_in=- mm_measured_out=23.5 mm_measured_in=- note=rule9_skipped_noscale_in "
            "log=walk2_4.csv")
    d = navmap.parse_result_line(newl)
    check("new walk2 fields", d["waterfile"] == "E:/x/walk2_4_water.txt" and d["voidfile"] == "-" and
          ffloat(d["mm_measured_out"]) == 23.5 and ffloat(d["mm_measured_in"]) is None and
          d["note"].startswith("rule9_skipped"))
    h = parse_hud_output("hud result=ok ok=1 map=1453 pos=55.1234,69.4321 heading=12.0 speed=0 runspeed=7000 "
                         "flags1=0x2000F flags2=0x0 hash=35622 target=0 npc=0 soft=0 itype=0 err_count=0 health=1000 "
                         "breath=0 counter=123 calib=ok pitch=0 strip=ok\n  hud detail line\n  x=1 y=2\n")
    check("new hud line", h["ok"] and h["map"] == 1453 and abs(h["x"] - 55.1234) < 1e-9 and
          abs(h["facing"] - 12.0) < 1e-9 and h["hash"] == 35622)  # round 20: int
    h = parse_hud_output("hud result=fail ok=0 reason=nostrip\n")
    check("new hud failure", not h["ok"] and h["reason"] == "nostrip")
    h = parse_hud_output("hud ok=1 map=1453 x=55.1234 y=69.4321 facing=12.0 hash=4242 flags1=0x20007\n")
    check("hud line percent", h["ok"] and h["map"] == 1453 and abs(h["x"] - 55.1234) < 1e-9 and h["hash"] == 4242)
    h = parse_hud_output("hud ok=1 mapid=1453 mapx=137808 mapy=173580 heading=90\n")
    check("hud line raw MAPX", h["ok"] and abs(h["x"] - 55.1232) < 1e-3 and abs(h["y"] - 69.432) < 1e-3)
    h = parse_hud_output("hud ok=0 reason=checksum\n")
    check("hud failure", not h["ok"] and h["reason"] == "checksum")
    check("flags parse", navmap.parse_int_flags("0x1F") == 31 and navmap.parse_int_flags("31") == 31 and
          navmap.parse_int_flags("1F") == 31 and navmap.parse_int_flags("") is None)
    tmp = tempfile.mkdtemp()
    rp = os.path.join(tmp, "r.txt")
    pts = [{"x": 55.96, "y": 69.3, "mode": "run", "flags": []},
           {"x": 56.01, "y": 70.1, "mode": "walk", "flags": ["narrow"]},
           {"x": 56.05, "y": 70.6, "mode": "walk", "flags": ["explore", "stop"], "tol": 0.4}]
    navmap.write_route(rp, 1453, 17.7, 11.8, pts, "test")
    rt = navmap.parse_route(rp)
    check("route round trip", rt["map"] == 1453 and rt["scale"] == (17.7, 11.8) and len(rt["points"]) == 3 and
          rt["points"][2]["flags"] == ["explore", "stop"] and rt["points"][2]["tol"] == 0.4 and
          rt["points"][1]["mode"] == "walk")
    with open(rp, encoding="ascii") as f:
        txt = f.read()
    check("route line format", "p 56.0100 70.1000 walk narrow\n" in txt and "p 56.0500 70.6000 walk explore stop "
          "tol=0.40\n" in txt)
    cp = os.path.join(tmp, "walk2_1.csv")
    with open(cp, "w", encoding="ascii", newline="\n") as f:
        f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
        f.write("0,55.9600,69.3000,270.0,0.000,0x2000F,0x0,1,0.00,,0\n")
        f.write("100,55.9600,69.2900,270.0,7.000,0x2400F,0x0,1,0.05,W,100\n")
        f.write("200,55.9600,69.0500,270.0,7.000,0x2408F,0x0,1,0.05,W,100\n")
    rows = navmap.read_exec_csv(cp)
    check("csv rows", len(rows) == 3 and rows[2]["flags1"] == 0x2408F and rows[1]["keys"] == "W")
    cfg = default_config()
    cfg["prefix_steps"] = ["navchar:4242"]
    lx = LiveExecutor(cfg, Log(os.path.join(tmp, "l.log"), echo=False), dry_run=True, dry_pos=(55.0, 69.0),
                      mapid=1453)
    cmd = lx.command(["walk2:%s:30" % lx.route_ref(os.path.join(lx.outdir, "route_x.txt"))])
    st2 = cmd[2].split(";")[1]
    check("command line shape (abs route, forward slashes)", cmd[0].endswith("nav_test.exe") and
          cmd[2].startswith("navchar:4242;walk2:") and st2.endswith("/route_x.txt:30") and "\\" not in st2 and
          st2[6:8] in ("E:", "e:"))
    cfg2 = dict(cfg)
    cfg2["route_ref"] = "cwd"
    lx2 = LiveExecutor(cfg2, Log(os.path.join(tmp, "l.log"), echo=False), dry_run=True, mapid=1453)
    check("route_ref cwd has no drive letter", ":" not in lx2.route_ref(os.path.join(lx2.outdir, "r.txt")))
    r = lx.interact(1286, 64.56, 71.55)
    check("dry-run interact command", lx.commands[-1][2] == "navchar:4242;interact2:1286:64.5600:71.5500:close"
          and r["result"] == "dryrun")
    lx.backoff(1.5)
    check("dry-run backoff command", lx.commands[-1][2].endswith(";backoff:1.5"))
    # ingest into a scratch map
    m = navmap.NavMap(9999, mapdir=os.path.join(tmp, "map"), scale=(17.7, 11.8))
    res = navmap.parse_result_line("walk2 result=stall idx=1/2 pos=55.96,69.28 facing=270 stall=55.80,69.40,180 "
                                   "log=walk2_1.csv")
    info = navmap.ingest_walk(m, res, cp, "test:1")
    m.build()
    check("ingest: clean rows, swim row, stall", info["clean"] == 2 and info["swim"] == 1 and info["stall"] == 1)
    check("ingest: classes", m.build_info["classes"].get("VERIFIED", 0) > 0 and
          m.build_info["classes"].get("WATER", 0) > 0 and m.build_info["classes"].get("BLOCKED", 0) > 0)
    # step-down: FALLING rows without result=fall -> stepdown.tsv, no fall, no hazard; result=fall -> fall
    m2 = navmap.NavMap(9998, mapdir=os.path.join(tmp, "map2"), scale=(17.7, 11.8))
    cp2 = os.path.join(tmp, "walk2_2.csv")
    with open(cp2, "w", encoding="ascii", newline="\n") as f:
        f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
        f.write("0,52.4800,70.7500,60.0,2.5,0x2400F,0x0,1,0.0,W,37\n")
        f.write("37,52.4888,70.7632,60.0,2.5,0x2400F,0x0,1,0.0,W,37\n")
        for k in range(4):
            f.write("%d,52.49%02d,70.77%02d,60.0,2.5,0x2420F,0x0,1,0.0,W,37\n" % (74 + 37 * k, k * 2, k * 4))
        f.write("222,52.5012,70.7876,60.0,2.5,0x2400F,0x0,1,0.0,W,37\n")
        f.write("259,52.5100,70.8000,60.0,2.5,0x2400F,0x0,1,0.0,W,37\n")
    res2 = navmap.parse_result_line("walk2 result=arrived idx=2/2 pos=52.51,70.80 log=walk2_2.csv")
    info2 = navmap.ingest_walk(m2, res2, cp2, "test:2")
    m2.build()
    check("step-down logged, no fall, no hazard", info2["stepdowns"] == 1 and info2["fall"] == 0 and
          not os.path.exists(m2.path("falls.tsv")) and m2.build_info["classes"].get("HAZARD", 0) == 0 and
          not info2["stepdown_too_long"] and abs(info2["stepdown_max_ms"] - 148) < 1)
    P2 = m2.plan((52.51, 70.80), (52.48, 70.75))
    check("plan against the step-down: note and walk narrow stop", P2.ok and P2.notes and
          any("stop" in q["flags"] and "narrow" in q["flags"] for q in P2.points[1:]))
    info3 = navmap.ingest_walk(m2, res2, cp2, "test:3", stepdown_max_ms=100)
    check("step-down longer than stepdown_max_ms is flagged", info3["stepdown_too_long"])
    res4 = navmap.parse_result_line("walk2 result=fall idx=1/2 pos=52.51,70.80 from=52.4888,70.7632 to=52.5012,70.7876 "
                                    "log=walk2_2.csv")
    info4 = navmap.ingest_walk(m2, res4, cp2, "test:4")
    check("result=fall logs a fall", info4["fall"] == 1 and info4["stepdowns"] == 0)
    # stairs: flickering FALLING while walking = one 'stairs' episode; FALLING while standing still is ignored
    cp5 = os.path.join(tmp, "walk2_5.csv")
    with open(cp5, "w", encoding="ascii", newline="\n") as f:
        f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
        pat = [0, 0, 1, 1, 1, 0, 0, 1, 1, 1, 1, 0, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0]
        for k, fl in enumerate(pat):
            f.write("%d,%.4f,70.0000,0.0,2.5,%s,0x0,1,0.0,W,33\n" % (k * 33, 60.0 + k * 0.0047,
                                                                     "0x2420F" if fl else "0x2400F"))
        for k in range(20):   # standing still with FALLING set for 660 ms
            f.write("%d,%.4f,70.0000,0.0,0.0,0x2020F,0x0,1,0.0,-,33\n" % (800 + k * 33, 60.0 + 24 * 0.0047))
    m5 = navmap.NavMap(9997, mapdir=os.path.join(tmp, "map5"), scale=(17.7, 11.8))
    res5 = navmap.parse_result_line("walk2 result=arrived idx=1/1 pos=60.11,70.0 log=walk2_5.csv")
    info5 = navmap.ingest_walk(m5, res5, cp5, "test:5", stepdown_max_ms=600)
    check("stairs: one episode, kind stairs, standing FALLING ignored, not too long",
          info5["stepdowns"] == 1 and info5["episodes"][0]["kind"] == "stairs" and
          info5["episodes"][0]["longest_ms"] < 200 and not info5["stepdown_too_long"] and
          len(info5["standing_falling"]) == 1 and m5.build() and len(m5.stepdowns) == 1)
    # a FALLING run right after a row with J in keys is the commanded jump, not a drop
    cp6 = os.path.join(tmp, "walk2_6.csv")
    with open(cp6, "w", encoding="ascii", newline="\n") as f:
        f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
        for k in range(50):
            fl = "0x24207" if 5 <= k < 40 else "0x24007"
            f.write("%d,%.4f,64.3000,180.0,7.0,%s,0x0,1,0.0,%s,33\n" % (k * 33, 58.9 - k * 0.004, fl,
                                                                       "JW" if k == 5 else "W"))
    m6 = navmap.NavMap(9995, mapdir=os.path.join(tmp, "map6"), scale=(17.7, 11.8))
    res6 = navmap.parse_result_line("walk2 result=arrived idx=1/1 pos=58.70,64.30 log=walk2_6.csv")
    info6 = navmap.ingest_walk(m6, res6, cp6, "test:6", stepdown_max_ms=600)
    sd6 = navmap.read_tsv(m6.path("stepdown.tsv"))
    m6.build()
    check("commanded jump: kind=jump, no drop, not too long, no hazard, no step-downs in the map",
          info6.get("jumps_airborne") == 1 and info6["stepdowns"] == 0 and not info6["stepdown_too_long"] and
          len(sd6) == 1 and sd6[0]["kind"] == "jump" and info6["fall"] == 0 and
          m6.build_info["classes"].get("HAZARD", 0) == 0 and len(m6.stepdowns) == 0)
    m5.ensure()
    P5 = m5.plan((60.11, 70.0), (60.0, 70.0))
    check("no step-down note against stairs", P5.ok and not any("step-down" in t_ for t_ in P5.notes))
    # circuit breaker: the sixth contact within 3 minutes is a hard stop
    import navsim
    wb = navsim.load_world("planter")
    mb = navmap.NavMap(9996, mapdir=os.path.join(tmp, "mapb"), scale=(wb.sx, wb.sy))
    exb = navsim.SimExecutor(wb, os.path.join(tmp, "exb"))
    drb = Driver(mb, exb, Log(os.path.join(tmp, "b.log"), echo=False), default_config(), os.path.join(tmp, "mapb"))
    drb.leg_no = 1
    hit = None
    nb_ = default_config()["breaker_contacts_3min"]
    for k in range(nb_ + 2):
        try:
            drb.record_contact([20.0 + 2.0 * k, 20.0, 0.0], "test", "breaker")
        except HardStop as e:
            hit = (k + 1, e.result)
            break
    check("circuit breaker stops at contact number breaker_contacts_3min (%d)" % nb_, hit == (nb_, "too_many_contacts"))
    check("contacts close their places (closed_places.tsv)", len(navmap.read_tsv(mb.path("closed_places.tsv"))) == nb_)
    # one place is one place: contacts within 1 yd count together whatever the heading
    drp = Driver(mb, exb, Log(os.path.join(tmp, "p.log"), echo=False), default_config(), os.path.join(tmp, "mapb"))
    drp.leg_no = 1
    drp.cfg["breaker_contacts_3min"] = 6
    cnts = [drp.record_contact([30.0, 30.0 + 0.01 * k, h_], "test", "place")[1] for k, h_ in enumerate((236, 44, 230))]
    check("contacts at one point with headings 236 / 44 / 230 count as one place (1, 2, 3)", cnts == [1, 2, 3])

    class _NoMove(navsim.SimExecutor):
        word = "stall"

        def walk(self, route_path, max_s=60.0, fall_ms=600):
            self.n += 1
            self.t += 1.0
            sx, sy = self.w.to_pct(self.x, self.y)
            ex_ = [("stall", "%.4f,%.4f,%.1f" % (sx, sy, self.facing)), ("log", "-"), ("mm_out", "21.00")]
            if self.word == "chatfocus":
                ex_ = [("focus", "chat"), ("log", "-")]
            d = self._result("walk2", self.word, ex_)
            d["csv"] = None
            return d

        def backoff(self, yd):
            self.stats["backoffs"] += 1
            return self._result("backoff", "stall", [("moved_yd", "0.00")])

    for word, want in (("stall", "wedged"), ("chatfocus", "chatfocus")):
        wn = navsim.load_world("planter")
        mn, mdn = navsim.sim_setup(wn, fresh=True)
        mn.build()
        exn = _NoMove(wn, os.path.join(tmp, "exn_" + word))
        exn.word = word
        drn = Driver(mn, exn, Log(os.path.join(tmp, "n.log"), echo=False), default_config(), mdn)
        gx, gy = wn.to_pct(*wn.seeds[0][-1])
        got = None
        try:
            drn.go_to((gx, gy), drn.new_budget(), "nomove")
        except HardStop as e:
            got = e.result
        except Exception as e:  # noqa
            got = "exception %s" % e
        ncl = len(navmap.read_tsv(mn.path("closed_places.tsv")))
        if word == "stall":
            check("wedged: two legs ending at the same spot and a backoff that does not move -> HARD STOP wedged "
                  "(got %s, %d contact)" % (got, ncl), got == "wedged" and ncl <= 1 and exn.n == 2)
        else:
            check("chatfocus -> HARD STOP at once, no contact, no closed place (got %s)" % got,
                  got == "chatfocus" and ncl == 0 and exn.n == 1)
    # roaming: more than 3 spawn points more than 15 yd apart
    mr = navmap.NavMap(9989, mapdir=os.path.join(tmp, "mapr"), scale=(17.7, 11.8))
    rows_r = [{"npc_id": "1", "roles": "vendor", "positions": "40.00,40.00;42.00,40.00;44.00,40.00;46.00,40.00"},
              {"npc_id": "2", "roles": "vendor", "positions": "40.00,40.00;40.20,40.00;40.40,40.00;40.60,40.00"}]
    mark_roaming(mr, rows_r)
    check("roaming: 4 spawn points 35 yd apart marked, 4 points within 4 yd not",
          is_roaming(rows_r[0]) and not is_roaming(rows_r[1]))
    # wrongwindow twice -> wrong_npc_answers, not failed
    drw = Driver(mb, exb, Log(os.path.join(tmp, "w.log"), echo=False), default_config(), os.path.join(tmp, "mapb"))
    drw.pos = [40.0, 40.0, 0.0]
    drw.order_alternatives = lambda t, sp: [(0, 1.0, (40.0, 40.0))]
    drw.choose_goal = lambda alt, sp: ((40.0, 40.0), "estimate", 1.0)
    drw.go_to = lambda *a, **k: ("arrived", "test")
    drw.do_interact = lambda nid, alt, label: ("wrongwindow", {})
    vs = drw.visit({"npc_id": "218160", "roles": "questgiver", "positions": "40.00,40.00"})
    check("wrongwindow twice -> wrong_npc_answers (got %s)" % vs[0], vs[0] == "wrong_npc_answers")
    # not_found: no proven spot, nowindow 1.2 yd from the listed position, target never the NPC
    calls = []

    def _nf_interact(nid, alt, label):
        calls.append(alt)
        return "nowindow", {"result": "nowindow", "dist_yd": "1.20", "target": "1976", "soft": "0"}
    drw.do_interact = _nf_interact
    drw.order_alternatives = lambda t, sp: [(0, 1.0, (40.0, 40.0)), (0, 2.0, (40.2, 40.0)), (1, 9.0, (48.0, 40.0)),
                                            (1, 12.0, (60.0, 40.0))]
    vs = drw.visit({"npc_id": "13435", "roles": "questgiver", "positions": "40.00,40.00"})
    check("not_found after one attempt per position, a second position only when >10 yd away, at most two "
          "(got %s, %d interacts %s)" % (vs[0], len(calls), calls), vs[0] == "not_found" and len(calls) == 2 and
          calls[1] == (48.0, 40.0))
    calls[:] = []
    drw.order_alternatives = lambda t, sp: [(0, 1.0, (40.0, 40.0)), (0, 2.0, (40.2, 40.0))]
    vs = drw.visit({"npc_id": "13435", "roles": "questgiver", "positions": "40.00,40.00"})
    check("not_found: no other position more than 10 yd away -> one interact only", vs[0] == "not_found" and
          len(calls) == 1)

    def _seen_interact(nid, alt, label):
        calls.append(alt)
        return "nowindow", {"result": "nowindow", "dist_yd": "1.20", "target": "13435", "soft": "0"}
    drw.do_interact = _seen_interact
    calls[:] = []
    drw.go_to = lambda *a, **k: ("failed", "noroute: test")
    vs2 = npc_not_seen({"result": "nowindow", "dist_yd": "1.2", "target": "13435"}, "13435")
    check("NPC targeted once -> not 'not seen'; 4.5 yd -> not 'not seen' (limit 4 yd since section 9)", not vs2 and
          not npc_not_seen({"result": "blocked", "dist_yd": "4.5", "target": "0"}, "1"))
    # section 9: interact2 lines old and new, wrong_npc, max steps on the command line
    old_l = ("interact2 result=wrongwindow npc=7207 win=0x0000 itype=0 stand=- steps=1 how=- presses=1 clicks=2 "
             "wrong=2 closed=- labels_skipped=0 dist_yd=1.42 soft_seen=1 target=1325 soft=1325 stalled_steps=0 "
             "pos=79.9928,69.9660 facing=320.1")
    new_l = ("interact2 result=notseen npc=1325 win=0x0000 itype=0 stand=- steps=0 how=- presses=1 clicks=1 wrong=1 "
             "closed=- labels_skipped=0 dist_yd=4.70 soft_seen=0 target=1325 soft=0 stalled_steps=0 "
             "pos=80.5456,70.1028 "
             "facing=200.0 seen=0 blind_yd=0.00 clicked_target=1 wrong_npc=7207@80.5400,70.1000|332@80.5000,70.2000 "
             "extra=text")
    do_, dn_ = navmap.parse_result_line(old_l), navmap.parse_result_line(new_l)
    check("old interact2 line parses (no seen / wrong_npc fields)", do_["result"] == "wrongwindow" and
          do_.get("seen") is None and navmap.parse_wrong_npc(do_.get("wrong_npc")) == [] and
          split_nums(do_["pos"], 2) == [79.9928, 69.966])
    check("new interact2 line: notseen, seen, blind_yd, clicked_target, two wrong_npc entries",
          dn_["result"] == "notseen" and dn_["seen"] == "0" and dn_["blind_yd"] == "0.00" and
          dn_["clicked_target"] == "1" and navmap.parse_wrong_npc(dn_["wrong_npc"]) ==
          [("7207", 80.54, 70.1), ("332", 80.5, 70.2)] and "notseen" in INTERACT_RESULTS and
          "stepsout" in INTERACT_RESULTS)
    lx.interact(1325, 80.28, 70.07, max_steps=0)
    check("dry-run interact2 with max steps 0 passes :close:0", lx.commands[-1][2].endswith(
        "interact2:1325:80.2800:70.0700:close:0"))
    # learned spots: no duplicates within 1 yd; backfill from a drive.log is idempotent
    ml = navmap.NavMap(9988, mapdir=os.path.join(tmp, "mapl"), scale=(17.7, 11.8))
    a1 = navmap.add_learned_spot(ml, "1325", 79.9928, 69.9660, "test")
    a2 = navmap.add_learned_spot(ml, "1325", 79.9950, 69.9700, "test")
    check("learned spot stored once within 1 yd", a1 and not a2 and
          navmap.load_spots(ml)["1325"][0]["src"] == "learned")
    with open(ml.path("drive.log"), "w", encoding="utf-8", newline="\n") as f:
        f.write("2026-11-15 00:51:07 npc 7207 Doc: interact2 -> wrongwindow (%s)\n" % old_l.replace(
            "pos=79.9928", "pos=79.9000"))
        f.write("2026-11-15 00:51:08 npc 7207 Doc: interact2 -> wrongwindow (%s)\n" % old_l.replace(
            "target=1325", "target=0"))
        f.write("2026-11-15 01:00:00 npc 1325 Jasper: interact2 -> notseen (%s)\n" % new_l)
    add1 = learn_spots_from_log(ml, out=lambda *_: None)
    add2 = learn_spots_from_log(ml, out=lambda *_: None)
    check("learnspots: target=soft=other id and wrong_npc entries, target=0 ignored, idempotent (%s)" % [
        a[0] for a in add1], sorted(a[0] for a in add1) == ["1325", "332", "7207"] and add2 == [])
    # notseen / stepsout / seen=1 -> unreached or not_found by distance
    calls9 = []

    def _mk(res_):
        def f(nid, alt, label, max_steps=None):
            calls9.append(alt)
            return res_["result"], dict(res_)
        return f
    drw.go_to = lambda *a, **k: ("arrived", "test")
    drw.order_alternatives = lambda t, sp: [(0, 1.0, (40.0, 40.0))]
    tg9 = {"npc_id": "1325", "roles": "questgiver", "positions": "40.00,40.00"}
    for res_, want, ncalls in (
            ({"result": "notseen", "dist_yd": "2.0", "seen": "0"}, "not_found", 1),
            ({"result": "notseen", "dist_yd": "6.0", "seen": "0", "clicked_target": "1"}, "unreached", 1),
            ({"result": "stepsout", "dist_yd": "5.0", "seen": "1"}, "unreached", 1),
            ({"result": "blocked", "dist_yd": "1.0", "seen": "1", "target": "0", "soft": "0"}, "unreached", 1),
            ({"result": "nowindow", "dist_yd": "1.0", "seen": "0", "target": "0", "soft": "0"}, "not_found", 1)):
        calls9[:] = []
        drw.do_interact = _mk(res_)
        vs = drw.visit(tg9)
        check("%s at %s yd (seen=%s) -> %s (got %s, %s)" % (res_["result"], res_["dist_yd"], res_["seen"], want, vs[0],
                                                            vs[2][:80]), vs[0] == want and len(calls9) == ncalls)
    # notseen far at the first of two stand points -> the second is tried
    drw.__dict__.pop("choose_goal", None)
    drw.stand_choices = lambda alt, sp: [
        {"goal": (40.1, 40.0), "why": "walked line (piece 1 of 2)", "snap": 0.5, "spot": False, "ambiguous": True},
        {"goal": (39.9, 40.0), "why": "walked line (piece 2 of 2)", "snap": 0.5, "spot": False, "ambiguous": True}]
    calls9[:] = []
    seq = [{"result": "notseen", "dist_yd": "6.0", "seen": "0"}, {"result": "window", "dist_yd": "2.0"}]

    def _seq(nid, alt, label, max_steps=None):
        calls9.append(alt)
        r_ = seq[len(calls9) - 1]
        return r_["result"], dict(r_)
    drw.do_interact = _seq
    drw.level_restricts = lambda *a, **k: (True, {"ambiguous": True, "nostep": None, "far": 1, "far_groups": [],
                                                  "r": 8.0, "indoors": True})
    vs = drw.visit(tg9)
    check("notseen far at stand 1 -> stand 2 tried -> visited (got %s, %d interacts)" % (vs[0], len(calls9)),
          vs[0] == "visited" and len(calls9) == 2)
    seq[1] = {"result": "stepsout", "dist_yd": "5.0", "seen": "1"}
    calls9[:] = []
    vs = drw.visit(tg9)
    check("notseen then stepsout at the last stand point -> unreached (got %s)" % vs[0], vs[0] == "unreached")
    seq[0] = {"result": "notseen", "dist_yd": "2.0", "seen": "1"}
    seq[1] = {"result": "window", "dist_yd": "2.0"}
    calls9[:] = []
    vs = drw.visit(tg9)
    check("notseen near at a level-ambiguous stand point -> the other piece is tried first (got %s, %d)" % (
        vs[0], len(calls9)), vs[0] == "visited" and len(calls9) == 2)
    # section 10 walking pace (the user's ruling): run everywhere, walk the last 4 yd to an NPC and off the lines
    def pace_map(name, speed, length=26.0, stairs=None, step=None, water=None, against=None):
        mp = navmap.NavMap(9980, mapdir=os.path.join(tmp, name), scale=(17.7, 11.8))
        cpp = os.path.join(tmp, name + ".csv")
        x0, y0 = 50.0, 60.0
        with open(cpp, "w", encoding="ascii", newline="\n") as f:
            f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
            n_ = int(length / 0.5) + 1
            for k_ in range(n_):
                f.write("%d,%.5f,%.4f,0.0,%.2f,0x2400F,0x0,1,0.0,W,100\n" % (
                    int(k_ * 0.5 / speed * 1000), x0 + k_ * 0.5 / 17.7, y0, speed))
        for kind_, ab_ in (("stairs", stairs), ("step", step)):
            if ab_ is not None:
                mp.log_stepdown(x0 + ab_[0] / 17.7, y0, x0 + ab_[1] / 17.7, y0, 150, 0.0, "test", kind=kind_)
        if against is not None:
            # a step walked down westwards (heading 180): the route eastwards takes it against its direction
            mp.log_stepdown(x0 + against[1] / 17.7, y0, x0 + against[0] / 17.7, y0, 150, 180.0, "test", kind="step")
        if water:
            navmap.write_tsv(mp.path("nogo.tsv"), ["kind", "coords", "reason"],
                             [["wcircle", "%.4f %.4f %.1f" % (x0 + water[0] / 17.7, y0 + water[1] / 11.8, water[2]),
                               "test"]])
        res_ = navmap.parse_result_line("walk2 result=arrived idx=1/1 pos=%.4f,%.4f log=x.csv" % (
            x0 + length / 17.7, y0))
        navmap.ingest_walk(mp, res_, cpp, "test:%s" % name)
        mp.build()
        return mp, (x0 + 0.2 / 17.7, y0), (x0 + (length - 0.2) / 17.7, y0)

    def pace_profile(mp, pts_):
        out_, acc = [], 0.0
        for a_, b_ in zip(pts_, pts_[1:]):
            L_ = mp.yd_dist(a_["x"], a_["y"], b_["x"], b_["y"])
            if out_ and out_[-1][2] == b_["mode"]:
                out_[-1][1] = acc + L_
            else:
                out_.append([acc, acc + L_, b_["mode"], b_.get("why")])
            acc += L_
        return out_
    mp, a_, b_ = pace_map("pace1", 2.5)
    P_ = mp.plan(a_, b_)
    pr = pace_profile(mp, P_.points)
    check("section 10: a leg to an NPC (slowly walked executor line) = run, then walk the last 4 yd (%s)" % pr,
          P_.ok and [q[2] for q in pr] == ["run", "walk"] and pr[1][3] == "npc" and abs(pr[1][1] - pr[1][0] - 4.0) < 0.5)
    P_ = mp.plan(a_, b_, final_walk=False)
    pr = pace_profile(mp, P_.points)
    check("section 10: a plan that does not end at an NPC (go / verify) is all run (%s)" % pr,
          [q[2] for q in pr] == ["run"])
    long_ = mp.plan(a_, b_)
    leg_, full_ = navmap.cut_leg(mp, long_.points, 8.0, 10.0, 10.0)
    pr = pace_profile(mp, leg_)
    check("section 10: an intermediate leg (cut at 10 yd) ends running (%s)" % pr,
          not full_ and [q[2] for q in pr] == ["run"])
    for nm_, kw_ in (("pace2", {"stairs": (12.0, 13.0)}), ("pace3", {"step": (12.0, 13.0)}),
                     ("pace4", {"water": (14.0, 4.0, 1.0)}), ("pace5", {"against": (12.0, 13.0)})):
        mp, a_, b_ = pace_map(nm_, 7.0, **kw_)
        P_ = mp.plan(a_, b_, final_walk=False)
        pr = pace_profile(mp, P_.points)
        fl_ = sorted(set(f for q in P_.points[1:] for f in q["flags"]))
        extra_ok = True
        if "against" in kw_:
            # round 34 (S1): the executor's own track (7 yd/s) crossed the step-down here at run pace: narrow, no stop
            extra_ok = any("crossed at run pace before (proven): narrow, no stop" in n_ for n_ in P_.notes) and \
                "stop" not in fl_
        check("section 10: %s -> all run, flags %s kept%s (%s)" % (
            list(kw_)[0], fl_, " (note + narrow, no stop: crossed at run pace before, round 34 S1)" if "against" in kw_
            else "", pr),
            [q[2] for q in pr] == ["run"] and "narrow" in fl_ and extra_ok)
    # connector legs (forced, from the driver) are walk narrow explore and count as connector
    cn_ = [{"x": 50.0, "y": 60.0, "mode": "walk", "flags": [], "tol": None},
           {"x": 50.1, "y": 60.0, "mode": "walk", "flags": ["narrow", "explore"], "tol": None}]
    tx_ = navmap.walk_text(cn_, mp)
    check("section 10: a connector leg is walk explore and counted as connector (%s)" % tx_,
          tx_.startswith("walk_yd=2 run_yd=0 (npc 0, leave 0, connector 2)"))
    mp, a_, b_ = pace_map("pace1", 2.5)
    P_ = mp.plan(a_, b_)
    check("section 10: plan line carries walk_yd=<n> run_yd=<m> (npc <a>, connector <b>) (%s)" % navmap.walk_text(
        P_.points, mp), "walk_yd=4 run_yd=22 (npc 4, leave 0, connector 0)" in P_.summary())
    # event NPCs (data/nav/event_npcs.tsv): state event, previous state kept in the reason, not chosen
    evp = os.path.join(tmp, "event_npcs.tsv")
    check("event file missing -> empty", load_events(evp) == {})
    with open(evp, "w", encoding="utf-8", newline="\n") as f:
        f.write("npc_id\tevent\tbasis\tnote\n15760\twinter_veil\tQuestieDB event flag\t\n"
                "13435\twinter_veil\twiki\t\n1325\tquest_event\ttest\t\n")
    evs = load_events(evp)
    rows_e = [{"npc_id": "15760", "state": "todo", "reason": ""},
              {"npc_id": "13435", "state": "not_found", "reason": "alt 1: nowindow at 1.2 yd"},
              {"npc_id": "1325", "state": "visited", "reason": ""},
              {"npc_id": "1", "state": "todo", "reason": ""}]
    ch = apply_events(rows_e, evs)
    check("events: todo / not_found -> event with the old state in the reason, visited stays (%s)" % ch,
          [r["state"] for r in rows_e] == ["event", "event", "visited", "todo"] and
          rows_e[1]["reason"].startswith("event: winter_veil (basis wiki); before: not_found alt 1") and
          apply_events(rows_e, evs) == [])
    me = navmap.NavMap(9987, mapdir=os.path.join(tmp, "mape"), scale=(17.7, 11.8))
    dre = Driver(me, exb, Log(os.path.join(tmp, "e.log"), echo=False), default_config(), os.path.join(tmp, "mape"))
    dre.pos = (40.0, 40.0, 0.0)
    dre.order_alternatives = lambda t, sp: [(0, 1.0, (40.0, 40.0))]
    tg_e = [dict(r, positions="40.00,40.00", attempts="0", roles="") for r in rows_e]
    nx_ = dre.pick_next(tg_e, set())
    dre.include_event = True
    nx2 = dre.pick_next(tg_e, set(), allowed=set(["15760"]))
    dre.include_event = False
    check("events: campaign skips event targets, --include-event picks them (%s / %s)" % (
        nx_ and nx_[1]["npc_id"], nx2 and nx2[1]["npc_id"]),
        nx_ is not None and nx_[1]["npc_id"] == "1" and nx2 is not None and nx2[1]["npc_id"] == "15760")
    del evs["13435"]
    apply_events(rows_e, evs)
    check("events: an id removed from the file gets its previous state back (%s %s)" % (
        rows_e[1]["state"], rows_e[1]["reason"]), rows_e[1]["state"] == "not_found" and
        rows_e[1]["reason"] == "alt 1: nowindow at 1.2 yd")

    # nostep shapes and interact2 falls
    mf = pace_map("pacef", 7.0)[0]      # a 26 yd executor line from 50.0,60.0 eastwards
    lv0 = mf.level_check(50.5, 60.0)
    mf.add_nostep(50.6, 60.0, 4.0, "test two floors")
    mf.build()
    lv1 = mf.level_check(50.5, 60.0)
    check("nostep: a point inside is level-ambiguous (before %s, after %s: %s)" % (
        lv0["ambiguous"], lv1["ambiguous"], lv1["nostep"]), lv0["ambiguous"] is False and lv1["ambiguous"] and
        lv1["nostep"] == "test two floors" and mf.build_info["classes"].get("HAZARD", 0) == 0)
    resf = navmap.parse_result_line("interact2 result=fall npc=7 pos=50.9,60.0 facing=0 from=50.8000,60.0000 "
                                    "to=50.9000,60.0000")
    msg_ = record_interact_fall(mf, resf, "7", "test", targets=[{"npc_id": "7", "positions": "51.40,61.00"}])
    mf.build()
    fl_ = navmap.read_tsv(mf.path("falls.tsv"))
    check("interact2 fall on known ground: falls.tsv row flagged nohazard (the disc would cut the line), nostep "
          "8 yd added, no HAZARD (%s)" % msg_, len(fl_) == 1 and "nohazard" in fl_[0]["note"] and
          mf.build_info["classes"].get("HAZARD", 0) == 0 and mf.in_nostep(50.8, 60.6) is not None)
    mg = navmap.NavMap(9985, mapdir=os.path.join(tmp, "mapg"), scale=(17.7, 11.8))
    msg_ = record_interact_fall(mg, resf, "7", "test", targets=[])
    mg.build()
    check("interact2 fall off known ground, no NPC near: HAZARD at the ledge (%s)" % msg_,
          mg.build_info["classes"].get("HAZARD", 0) > 0 and "with a HAZARD disc" in msg_)

    # section 11: mmscan line and file, OPEN needs two observations, a newer non-ground look removes it
    d = navmap.parse_result_line("mmscan result=ok mode=out scale=21.30 ground_cells=812 water_cells=40 void_cells=0 "
                                 "other_cells=1200 seed=ring file=E:/x/mmscan_3.txt")
    check("mmscan result line", d["step"] == "mmscan" and d["result"] == "ok" and d["file"] == "E:/x/mmscan_3.txt" and
          d["seed"] == "ring")
    mo = navmap.NavMap(9984, mapdir=os.path.join(tmp, "mapo"), scale=(17.7, 11.8))
    sp_ = os.path.join(tmp, "mmscan_1.txt")
    with open(sp_, "w", encoding="ascii", newline="\n") as f:
        for i in range(880, 900):
            for j in range(700, 712):
                f.write("%.4f %.4f %s %s\n" % (i / 17.7, j / 11.8, "G" if j < 708 else "X", "1.5" if j < 708 else "-"))
    pos_ = (890 / 17.7, 704 / 11.8)
    navmap.ingest_mmscan(mo, {"file": sp_}, pos_, "look:1")
    mo.build()
    one = len(mo.open)
    navmap.ingest_mmscan(mo, {"file": sp_}, pos_, "look:2")
    mo.build()
    two = len(mo.open)
    with open(sp_, "w", encoding="ascii", newline="\n") as f:
        f.write("%.4f %.4f W -\n" % (885 / 17.7, 703 / 11.8))
    navmap.ingest_mmscan(mo, {"file": sp_}, pos_, "look:3")
    mo.build()
    check("OPEN: one look -> none, a second look -> %d cells, a newer W look removes it (water near) (%d -> %d)" % (
        two, two, len(mo.open)), one == 0 and two == 160 and len(mo.open) < 160 and (885, 703) not in mo.open)
    gf_ = os.path.join(tmp, "walk2_9_ground.txt")
    with open(gf_, "w", encoding="ascii", newline="\n") as f:
        f.write("%.4f %.4f 2.5 10.0\n%.4f %.4f 2.5 40.0\n" % (885 / 17.7, 703 / 11.8, 870 / 17.7, 703 / 11.8))
    n_ = navmap.ingest_ground(mo, gf_, "exec:t:9")
    navmap.ingest_mmscan(mo, {"file": sp_ + ".none"}, pos_, "look:4")
    mo.build()
    check("ground file: rows seen from beyond 35 yd are ignored (%d of 2 kept)" % n_, n_ == 1)
    lx3 = LiveExecutor(cfg, Log(os.path.join(tmp, "l3.log"), echo=False), dry_run=True, dry_pos=(55.0, 69.0),
                       mapid=1453)
    check("dry-run mmscan answers dryrun (the driver then keeps today's behaviour)", lx3.mmscan()["result"] == "dryrun")
    P_ = mo.plan(pos_, (897 / 17.7, 704 / 11.8), explore=True, goal_snap=0.6, final_walk=False)
    check("explore plan over OPEN only: %s" % P_.summary()[:60], P_.ok and all(
        "explore" in q["flags"] and "narrow" in q["flags"] for q in P_.points[1:]) and
        all(q["mode"] == "walk" for q in P_.points[1:]))
    P_ = mo.plan(pos_, (890 / 17.7, 711 / 11.8), explore=True, goal_snap=0.6)
    check("explore plan never over UNKNOWN cells (goal in X cells: %s)" % P_.reason, not P_.ok)

    # section 11.1: the seventh part, the new words and fields, path=, click rules, no repeats, reclass
    lx.interact(279, 63.16, 74.41, max_steps=0, sight=10)
    check("dry-run interact2 with <sight yd>: :close:0:10", lx.commands[-1][2].endswith(
        "interact2:279:63.1600:74.4100:close:0:10"))
    l1 = ("interact2 result=otherfloor npc=2401 win=0x0000 itype=0 stand=- steps=0 how=- presses=1 clicks=0 wrong=0 "
          "closed=- labels_skipped=0 dist_yd=1.70 soft_seen=1 target=0 soft=2401 stalled_steps=0 pos=64.5,72.0 "
          "facing=10.0 seen=1 blind_yd=0.00 clicked_target=0 wrong_npc=- sight_yd=0.00 path=- click_err=0")
    l2 = ("interact2 result=silent npc=279 win=0x0000 itype=0 stand=63.2,74.1,90 steps=0 how=click presses=0 clicks=2 "
          "wrong=0 closed=- labels_skipped=0 dist_yd=3.9 soft_seen=0 target=279 soft=0 stalled_steps=0 pos=63.2,74.1 "
          "facing=90.0 seen=0 blind_yd=0.00 clicked_target=1 wrong_npc=- sight_yd=4.20 "
          "path=63.1000,73.9000|63.1500,74.0000|63.2000,74.1000 click_err=0")
    d1, d2 = navmap.parse_result_line(l1), navmap.parse_result_line(l2)
    check("new interact2 lines: otherfloor / silent how=click, sight_yd, path, click_err",
          d1["result"] == "otherfloor" and d2["result"] == "silent" and d2["how"] == "click" and
          d2["sight_yd"] == "4.20" and parse_path(d2["path"]) == [(63.1, 73.9), (63.15, 74.0), (63.2, 74.1)] and
          parse_path(d1["path"]) == [] and "otherfloor" in INTERACT_RESULTS and "lostsight" in INTERACT_RESULTS)
    check("reasons: otherfloor -> another floor; notseen + clicked_target=1 + click_err=0 -> silent; click_err=1 not",
          "another floor" in ia_reason(d1) and
          silent_by_click({"result": "notseen", "clicked_target": "1", "click_err": "0"}) and
          not silent_by_click({"result": "notseen", "clicked_target": "1", "click_err": "1"}) and
          not silent_by_click({"result": "notseen", "clicked_target": "1"}))
    rk = [{"npc_id": "957", "state": "failed", "reason": "alt 1 stand 1: noroute: known ground only (explore_enabled "
                                                           "is false)"},
          {"npc_id": "332", "state": "failed", "reason": "alt 1: blocked then blocked"}]
    ch_ = reclass_known_only(rk)
    check("failed only for want of exploring -> unreached, other failures stay (%s)" % ch_,
          ch_ == ["957"] and rk[0]["state"] == "unreached" and rk[0]["reason"].startswith("needs exploring") and
          rk[1]["state"] == "failed")
    # path= ingested once as walked track, and no repeated interact2 from the same place
    mi = navmap.NavMap(9983, mapdir=os.path.join(tmp, "mapi"), scale=(17.7, 11.8))
    dri = Driver(mi, exb, Log(os.path.join(tmp, "i.log"), echo=False), default_config(), os.path.join(tmp, "mapi"))
    dri.pos = (63.10, 73.90, 0.0)
    ncall = [0]

    class _IaStub(object):
        kind = "sim"

        def interact(self, *a, **k):
            ncall[0] += 1
            r_ = navmap.parse_result_line(l2)
            r_["line"] = l2
            return r_
    dri.ex = _IaStub()
    r_, res_ = dri.do_interact("279", (63.16, 74.41), "t", max_steps=0, sight=10)
    wk_ = navmap.read_tsv(mi.path("walked.tsv"))
    check("path= ingested once as the executor's track (%d rows, segment %s), not also the old start-stand line" % (
        len(wk_), wk_[0]["seg"] if wk_ else "-"), r_ == "silent" and len(wk_) == 3 and ":interact:" in wk_[0]["seg"])
    dri.pos = (63.2, 74.1, 0.0)
    dri.do_interact("279", (63.16, 74.41), "t", max_steps=0, sight=10)
    dri.do_interact("279", (63.16, 74.41), "t", max_steps=0, sight=0)
    n1 = ncall[0]
    dri.do_interact("279", (63.16, 74.41), "t", max_steps=2, sight=10)
    check("no interact2 repeat from the same place with no larger arguments (calls %d, then %d after max steps 2)" % (
        n1, ncall[0]), n1 == 1 and ncall[0] == 2)

    # A: a stall fails only edges that lead past the stall point, not one that ends there
    ms_, a_, b_ = pace_map("stallend", 7.0)
    ms_.log_stall(50.0 + 13.0 / 17.7, 60.0, 0.0, "test", "ground=SEED")
    ms_.build()
    sx_, sy_ = ms_.to_yd(50.0 + 13.0 / 17.7, 60.0)
    bad_ = [(i, j) for (i, j) in ms_.gfailed if (ms_.gx[j] - sx_) <= 0.2 and abs(ms_.gy[j] - sy_) < 1.0 and
            ms_.gx[j] > ms_.gx[i]]
    ahead_ = [(i, j) for (i, j) in ms_.gfailed if ms_.gx[j] - sx_ > 0.2]
    check("stall rule: edges ending at the stall point stay usable, edges past it fail (%d ending, %d past)" % (
        len(bad_), len(ahead_)), not bad_ and ahead_ and ms_.plan(a_, (50.0 + 12.9 / 17.7, 60.0)).ok)
    # C: a step-up crossed against its direction gets a jump 0.5 yd before it (run, no narrow / stop on that
    # segment, jumps_planned); not when the executor's own track passed there at run pace
    mc_, a_, b_ = pace_map("stepup_walked", 2.5, against=(12.0, 13.0))
    P_ = mc_.plan(a_, b_, final_walk=False)
    jp_ = [q for q in P_.points if "jump" in q["flags"]]
    kj = P_.points.index(jp_[0]) if jp_ else -1
    jx_ = mc_.to_yd(jp_[0]["x"], jp_[0]["y"])[0] - mc_.to_yd(*a_)[0] if jp_ else -1
    # round 10 (13:2x, the Stockade ledge): a step-down the executor passed in that direction only at walking pace
    # is crossed the way it was proven: walk narrow stop, no jump (it was a jump before round 10)
    wk_ = [q for q in P_.points[1:] if q["mode"] == "walk"]
    check("step-up against its direction (own track walked slowly): no jump (%d), walk narrow stop over it, note "
          "'walked as proven' (%s)" % (len(jp_), [n_ for n_ in P_.notes if "proven" in n_][:1]),
          not jp_ and bool(wk_) and all("narrow" in q["flags"] for q in wk_) and
          any("walked as proven" in n_ for n_ in P_.notes) and getattr(P_, "jumps_planned", 0) == 0)
    mc2_, a_, b_ = pace_map("stepup_ran", 7.0, against=(12.0, 13.0))
    P_ = mc2_.plan(a_, b_, final_walk=False)
    # round 34 (S1): crossed at run pace before (proven): narrow, no stop (the stop came back with
    # against_proven_no_stop False)
    check("step-up already passed by the executor at run pace without a contact: no jump, narrow, no stop (round 34 "
          "S1: crossed at run pace before)",
          not any("jump" in q["flags"] for q in P_.points) and not any("stop" in q["flags"] for q in P_.points[1:]) and
          any("narrow" in q["flags"] for q in P_.points[1:]) and
          any("crossed at run pace before (proven)" in n_ for n_ in P_.notes))
    mc3_, a_, b_ = pace_map("stepup_short", 2.5, against=(1.2, 2.0))
    P_ = mc3_.plan(a_, b_, final_walk=False)
    check("step-up with less than 1.5 yd of run-up on its segment: no jump (narrow stop stays)",
          not any("jump" in q["flags"] for q in P_.points))

    # nojump reason=walkmode: once walkmode:run and the leg again, then the direction fails; no touch
    class _NoJump(navsim.SimExecutor):
        def walk(self, route_path, max_s=60.0, fall_ms=600):
            self.n += 1
            self.t += 1.0
            d = self._result("walk2", "nojump", [("reason", "walkmode"), ("log", "-"), ("mm_out", "21.00")])
            d["csv"] = None
            return d
    wj = navsim.load_world("planter")
    mj, mdj = navsim.sim_setup(wj, fresh=True)
    mj.build()
    exj = _NoJump(wj, os.path.join(tmp, "exj"))
    drj = Driver(mj, exj, Log(os.path.join(tmp, "j.log"), echo=False), default_config(), mdj)
    gxj, gyj = wj.to_pct(*wj.seeds[0][-1])
    drj.go_to((gxj, gyj), drj.new_budget(), "nojump")
    nst_ = [r_ for r_ in navmap.read_tsv(mj.path("stalls.tsv")) if "nojump_walkmode" in r_.get("note", "")]
    check("nojump reason=walkmode: walkmode:run once, the leg once more, then the direction fails (no contact, no "
          "touch): walkmode calls %d, synthetic stalls %d, contacts %d, touches %d" % (
              exj.stats.get("walkmode_calls", 0), len(nst_), len(getattr(drj, "_contacts", [])),
              len(getattr(drj, "_touches", []))),
          exj.stats.get("walkmode_calls", 0) >= 1 and len(nst_) >= 1 and not getattr(drj, "_contacts", []) and
          not getattr(drj, "_touches", []))

    run_tests_12(check, tmp)
    run_tests_114(check, tmp)
    run_tests_13(check, tmp)
    run_tests_14(check, tmp)
    run_tests_15(check, tmp)
    run_tests_15b(check, tmp)
    run_tests_15c(check, tmp)
    run_tests_16(check, tmp)
    run_tests_17(check, tmp)
    run_tests_18(check, tmp)
    run_tests_19(check, tmp)
    run_tests_19b(check, tmp)
    run_tests_20(check, tmp)
    run_tests_21(check, tmp)
    run_tests_22(check, tmp)
    run_tests_23(check, tmp)
    run_tests_24(check, tmp)
    run_tests_25(check, tmp)
    run_tests_26(check, tmp)
    run_tests_29(check, tmp)
    run_tests_30(check, tmp)
    run_tests_31(check, tmp)
    run_tests_33(check, tmp)
    run_tests_34(check, tmp)
    run_tests_35(check, tmp)
    run_tests_38(check, tmp)
    run_tests_36(check, tmp)
    run_tests_39(check, tmp)
    run_tests_37(check, tmp)
    run_tests_40(check, tmp)
    run_tests_41(check, tmp)
    run_tests_42(check, tmp)
    run_tests_44(check, tmp)
    run_tests_45(check, tmp)
    run_tests_46(check, tmp)
    run_tests_46b(check, tmp)
    run_tests_47(check, tmp)
    print("%d passed, %d failed" % (ok[0], ok[1]))
    return 0 if ok[1] == 0 else 1


def _t22_map(d, loop=False):
    """Round 22 synthetic map (scale 2): area A (x 100-130 with a cross line at x 110) and area B (x 150-180 with a
    cross line at x 165) joined by one line x 130-150 (y 100); loop=True adds a second way round (y 120). Every pass
    is recorded both ways (east and west), so the planner may use each line in either direction at forward cost."""
    passes = [[(100.0, 100.0), (130.0, 100.0)], [(130.0, 100.0), (100.0, 100.0)],
              [(110.0, 90.0), (110.0, 110.0)], [(110.0, 110.0), (110.0, 90.0)],
              [(130.0, 100.0), (150.0, 100.0)], [(150.0, 100.0), (130.0, 100.0)],
              [(150.0, 100.0), (180.0, 100.0)], [(180.0, 100.0), (150.0, 100.0)],
              [(165.0, 90.0), (165.0, 110.0)], [(165.0, 110.0), (165.0, 90.0)]]
    if loop:
        passes += [[(100.0, 100.0), (100.0, 120.0), (180.0, 120.0), (180.0, 100.0)],
                   [(180.0, 100.0), (180.0, 120.0), (100.0, 120.0), (100.0, 100.0)]]
    return _t18_map(d, passes, mapid=9922, segname="t22")



def run_tests_22(check, tmp):
    """Round 22: a closed place that makes a dead end (deadend=1, exemption while the character stands in the part it
    cuts off), two targets in a row with no route from one place end the campaign (stuck), the reach test that makes
    "no path" cheap (and answers exactly what the search answers), a jump first at a low ledge on known ground, a
    picture when a known NPC is not identified at its proven spot."""
    import io
    import navsim
    import random
    cfg = default_config()
    cfg["explore_enabled"] = False

    # ---------------- 1c: the reach test answers what the search answers ----------------
    m1 = _t22_map(os.path.join(tmp, "r22_reach"))
    A, B = (105.0 / 2, 100.0 / 2), (170.0 / 2, 100.0 / 2)
    P0 = m1.plan(A, B, explore=False)
    navmap.append_tsv(m1.path("closed_places.tsv"), ["t", "x", "y", "heading", "kind", "src", "note"],
                      [["1000.000", "%.4f" % (140.0 / 2), "%.4f" % (100.0 / 2), "0.0", "stall ground=SEED", "t22",
                        "t22"]])
    m1.built = False
    m1.ensure()
    Pr = m1.plan(A, B, explore=False, reach_only=True)
    Pk = m1.plan(A, B, explore=False)
    Pb = m1.plan(B, A, explore=False)
    check("22 1c: two areas joined by one line: A -> B ok before the closed place (%s); with it closed eastwards the "
          "reach test says no (%s: %s, reach_only %s), the search that follows takes the kept set at once (%s, tested "
          "%s); B -> A still ok (%s)" % (P0.ok, Pr.ok, Pr.reason, getattr(Pr, "reach_only", False), Pk.reason,
                                         getattr(Pk, "reach_tested", False), Pb.ok),
          P0.ok and not Pr.ok and Pr.reason == "no path (search exhausted)" and not Pk.ok and
          Pk.reason == "no path (search exhausted)" and getattr(Pk, "reach_tested", False) and Pb.ok and
          m1.plan(B, (175.0 / 2, 100.0 / 2), explore=False, reach_only=True).ok)
    # the same answers with the test on every search (threshold 1) and with no test at all
    old_after = navmap.REACH_TEST_AFTER
    rnd = random.Random(22)
    pts = [(rnd.uniform(98.0, 182.0) / 2, rnd.uniform(88.0, 112.0) / 2) for _k in range(40)]
    diffs = []
    try:
        for k in range(0, 40, 2):
            a_, b_ = pts[k], pts[k + 1]
            for vo in (False, True):
                navmap.REACH_TEST_AFTER = 10 ** 9
                m1._reach_cache = None
                p_off = m1.plan(a_, b_, explore=False, verified_only=vo)
                navmap.REACH_TEST_AFTER = 1
                m1._reach_cache = None
                p_on = m1.plan(a_, b_, explore=False, verified_only=vo)
                p_ro = m1.plan(a_, b_, explore=False, verified_only=vo, reach_only=True)
                if (p_off.ok, p_off.reason) != (p_on.ok, p_on.reason) or p_ro.ok != p_off.ok or \
                        [(q["x"], q["y"], q["mode"], tuple(q["flags"])) for q in p_off.points] != \
                        [(q["x"], q["y"], q["mode"], tuple(q["flags"])) for q in p_on.points]:
                    diffs.append((a_, b_, vo, p_off.reason, p_on.reason, p_ro.ok))
    finally:
        navmap.REACH_TEST_AFTER = old_after
    check("22 1c: 40 plans (20 start / goal pairs, verified_only both ways): with the test after every node, without "
          "it, and reach_only give the same answers and the same routes (differences: %s)" % diffs[:3], not diffs)
    m1.plan(A, B, explore=False, reach_only=True)
    nb0 = getattr(m1, "reach_builds", 0)
    m1.plan(A, B, explore=False, reach_only=True)
    nb1 = getattr(m1, "reach_builds", 0)
    m1.build()
    m1.plan(A, B, explore=False, reach_only=True)
    check("22 1c: the reach sets are kept per build state (same state: no new cache %d -> %d; after a build: a new "
          "one %d)" % (nb0, nb1, getattr(m1, "reach_builds", 0)),
          nb1 == nb0 and getattr(m1, "reach_builds", 0) == nb1 + 1)

    # ---------------- 1a: a closed place that makes a dead end ----------------
    d2 = os.path.join(tmp, "r22_dead")
    m2 = _t22_map(d2)
    dv2 = Driver(m2, _Fake16(os.path.join(d2, "x"), 9922, (139.0 / 2, 50.0), []),
                 Log(os.path.join(d2, "dead.log"), echo=False), dict(cfg), d2)
    dv2.pos = (139.0 / 2, 50.0, 0.0)
    dv2._cur_goal = B
    dv2.record_contact([139.8 / 2, 50.0, 0.0], "stall ground=SEED contact=block", "t22")
    rows2 = navmap.read_tsv(m2.path("closed_places.tsv"))
    l2 = open(os.path.join(d2, "dead.log"), encoding="utf-8").read()
    m2.ensure()
    shut = m2.plan(dv2.pos[:2], B, explore=False)
    dv2.update_deadend_exempt("t22")
    m2.ensure()
    out_ok = m2.plan((120.0 / 2, 50.0), B, explore=False)
    skip_in = list(getattr(m2, "closed_skip", []))
    check("22 1a: the only line from A to B closed eastwards with the character in A: the row has deadend=1 (%s), "
          "stat %s, one clear log line; while it stands in A the place is not closed for its routes (closed_skip %d, "
          "A -> B %s; before the exemption %s)" % (rows2[-1]["note"][:12] if rows2 else "-",
                                                    dv2.stats.get("deadend_closures"), len(skip_in), out_ok.ok,
                                                    shut.reason),
          len(rows2) == 1 and rows2[0]["note"].startswith("deadend=1") and dv2.stats.get("deadend_closures") == 1 and
          l2.count("DEAD END") == 1 and not shut.ok and len(skip_in) == 1 and out_ok.ok and not m2.closed)
    dv2.pos = (170.0 / 2, 50.0, 0.0)
    dv2.update_deadend_exempt("t22")
    m2.ensure()
    again = m2.plan((120.0 / 2, 50.0), B, explore=False)
    check("22 1a: once the character is outside the part it cut off, the place is closed again (closed %d, A -> B "
          "%s)" % (len(m2.closed), again.reason), len(m2.closed) == 1 and not again.ok and m2.closed[0].get("deadend"))
    dv2.pos = (139.0 / 2, 50.0, 0.0)
    dv2.update_deadend_exempt("t22")
    dv2.record_contact([139.8 / 2, 50.0, 0.0], "stall ground=SEED contact=block", "t22")
    dv2.update_deadend_exempt("t22")
    m2.ensure()
    l2b = open(os.path.join(d2, "dead.log"), encoding="utf-8").read()
    check("22 1a: a second contact at the dead-end place while it was not closed: closed for every route from then on "
          "(stat %s, closed_skip %d, closed %d, A -> B %s, no second deadend row: %d rows with deadend=1)" % (
              dv2.stats.get("deadend_dropped"), len(m2.closed_skip), len(m2.closed),
              m2.plan((120.0 / 2, 50.0), B, explore=False).ok,
              sum(1 for r_ in navmap.read_tsv(m2.path("closed_places.tsv")) if r_["note"].startswith("deadend=1"))),
          dv2.stats.get("deadend_dropped") == 1 and not m2.closed_skip and len(m2.closed) == 1 and
          not m2.plan((120.0 / 2, 50.0), B, explore=False).ok and "closed for every route from now on" in l2b and
          sum(1 for r_ in navmap.read_tsv(m2.path("closed_places.tsv")) if r_["note"].startswith("deadend=1")) == 1)
    # a second way round: not a dead end
    d3 = os.path.join(tmp, "r22_dead_loop")
    m3 = _t22_map(d3, loop=True)
    dv3 = Driver(m3, _Fake16(os.path.join(d3, "x"), 9922, (139.0 / 2, 50.0), []),
                 Log(os.path.join(d3, "dead.log"), echo=False), dict(cfg), d3)
    dv3.pos = (139.0 / 2, 50.0, 0.0)
    dv3._cur_goal = B
    dv3.record_contact([139.8 / 2, 50.0, 0.0], "stall ground=SEED contact=block", "t22")
    rows3 = navmap.read_tsv(m3.path("closed_places.tsv"))
    check("22 1a: with a second way round the same contact is an ordinary closed place (note %r, stat %s)" % (
        rows3[0]["note"] if rows3 else "-", dv3.stats.get("deadend_closures")),
        len(rows3) == 1 and not rows3[0]["note"].startswith("deadend") and not dv3.stats.get("deadend_closures"))
    c4 = dict(cfg, deadend_check_enabled=False)
    d4 = os.path.join(tmp, "r22_dead_off")
    m4 = _t22_map(d4)
    dv4 = Driver(m4, _Fake16(os.path.join(d4, "x"), 9922, (139.0 / 2, 50.0), []),
                 Log(os.path.join(d4, "dead.log"), echo=False), c4, d4)
    dv4.pos = (139.0 / 2, 50.0, 0.0)
    dv4._cur_goal = B
    dv4.record_contact([139.8 / 2, 50.0, 0.0], "stall ground=SEED contact=block", "t22")
    note4 = navmap.read_tsv(m4.path("closed_places.tsv"))[0]["note"]
    check("22 1a: deadend_check_enabled false: no test, an ordinary row (%r)" % note4, not note4.startswith("deadend"))
    # the driver with the scripted executor: a stall on the joining line (no ledge signs) closes it; the dead end lets
    # the character leave through it on the next leg
    d5 = os.path.join(tmp, "r22_dead_drive")
    m5 = _t22_map(d5)
    c5 = dict(cfg, detours_enabled=False)

    def stall5(ex, rt):
        return "stall", 139.8 / 2, 50.0, {"stall": "%.4f,%.4f,0.0" % (139.8 / 2, 50.0), "contact": "block"}
    ex5 = _Fake22(os.path.join(d5, "x"), 9922, (125.0 / 2, 50.0), [stall5])
    dv5 = Driver(m5, ex5, Log(os.path.join(d5, "drive.log"), echo=False), c5, d5)
    dv5.pos = (125.0 / 2, 50.0, 0.0)
    st5, in5 = dv5.go_to(B, dv5.new_budget(), "t22", final_walk=False)
    l5 = open(os.path.join(d5, "drive.log"), encoding="utf-8").read()
    w5 = ex5.walks[1] if len(ex5.walks) > 1 else []
    check("22 1a: the driver: a stall on the only line out closes it with deadend=1, the next plan from the cut-off "
          "part goes through it (second route reaches x %.1f) and the character arrives (%s: %s; walks %d; stat %s; "
          "log lines %s/%s)" % (max([q["x"] * 2 for q in w5] or [0.0]), st5, in5[:60], len(ex5.walks),
                                dv5.stats.get("deadend_closures"), "DEAD END" in l5,
                                "is not closed for routes from here" in l5),
          st5 == "arrived" and len(ex5.walks) >= 2 and max([q["x"] * 2 for q in w5] or [0.0]) > 141.0 and
          dv5.stats.get("deadend_closures") == 1 and "DEAD END" in l5 and "is not closed for routes from here" in l5)

    # ---------------- 1b: two targets in a row with no route from one place ----------------
    w6 = navsim.load_world("room6")
    for moved in (False, True):
        m6, md6 = navsim.sim_setup(w6, fresh=True)
        tg6 = navsim.sim_targets(w6)
        tg6[0]["state"] = "visited"
        tg6[0]["visits"] = "2"
        write_targets(m6, tg6)
        ex6 = navsim.SimExecutor(w6, os.path.join(md6, "exec_nr"), seed=3, pos_noise=0.0)
        d6 = Driver(m6, ex6, Log(os.path.join(md6, "drive.log"), echo=False), dict(cfg), md6)
        calls6 = []

        def fake_visit6(t, d6=d6, ex6=ex6, calls6=calls6, moved=moved):
            calls6.append(t["npc_id"])
            d6.last_budget = {"stalls": 0}
            if moved:
                ex6.x += 3.0
                h_ = ex6.hud()
                d6.pos = (h_["x"], h_["y"], h_["facing"])
            return "failed", "walk:noroute", "alt 1 stand 1: noroute: no path (search exhausted)"
        d6.visit = fake_visit6
        d6.try_soft_target = lambda *a, **k: None
        summ6 = d6.campaign(revisit=True)     # the visited one counts too: three targets
        st6 = dict((t_["npc_id"], (t_["state"], t_["attempts"])) for t_ in read_targets(m6))
        before6 = dict((t_["npc_id"], (t_["state"], t_["attempts"])) for t_ in tg6)
        if not moved:
            rest6 = [n_ for n_ in before6 if n_ not in calls6]
            check("22 1b: two targets in a row end noroute from the same place: no third of %d (tried %s), the summary "
                  "line "
                  "'%s', the rest keep their state and attempts (%s), a visited one stays visited (%s)" % (
                      len(tg6), calls6, summ6.get("stuck"), [st6[n_] for n_ in rest6][:3], st6[tg6[0]["npc_id"]]),
                  len(tg6) == 3 and len(calls6) == 2 and
                  (summ6.get("stuck") or "").startswith("stuck: no route to any target from ") and
                  "(after 2 targets); last closed place none in this command" in (summ6.get("stuck") or "") and
                  summ6.get("stuck") in summ6.get("text", "") and not summ6.get("hard_stop") and
                  all(st6[n_] == before6[n_] for n_ in rest6) and st6[tg6[0]["npc_id"]][0] == "visited" and
                  not os.path.exists(os.path.join(md6, "HUMAN_NEEDED.txt")))
        else:
            check("22 1b: the same noroute answers from places more than 2 yd apart: the campaign goes on (tried %d of "
                  "%d, stuck %s)" % (len(calls6), len(tg6), summ6.get("stuck")),
                  len(calls6) == len(tg6) and not summ6.get("stuck"))

    # the same with the real visit on the synthetic map: the only line to B closed (an old row), three targets in B
    d6b = os.path.join(tmp, "r22_stuck_map")
    m6b = _t22_map(d6b)
    navmap.append_tsv(m6b.path("closed_places.tsv"), ["t", "x", "y", "heading", "kind", "src", "note"],
                      [["1000.000", "%.4f" % (140.0 / 2), "%.4f" % (100.0 / 2), "0.0", "stall ground=SEED", "old",
                        "an old row"]])
    m6b.built = False
    tg6b = []
    for k_, (x_, y_) in enumerate(((165.0, 92.0), (175.0, 101.0), (155.0, 101.0))):
        tg6b.append({"npc_id": str(601 + k_), "name_zh": "", "name_en": "t22 %d" % k_, "roles": "",
                     "positions": "%.4f,%.4f" % (x_ / 2, y_ / 2), "stand": "", "state": "todo", "attempts": "0",
                     "last_result": "", "reason": "", "t_first": "", "t_last": "", "visits": "0"})
    write_targets(m6b, tg6b)
    ex6b = _Fake22(os.path.join(d6b, "x"), 9922, (120.0 / 2, 50.0), [])
    d6b_ = Driver(m6b, ex6b, Log(os.path.join(d6b, "drive.log"), echo=False), dict(cfg), d6b)
    summ6b = d6b_.campaign()
    st6b = dict((t_["npc_id"], (t_["state"], t_["attempts"])) for t_ in read_targets(m6b))
    check("22 1b: on the synthetic map with the real visit: the character in A, the only line to B closed: two targets "
          "end noroute, the third keeps todo / 0 (%s), %s, no walk (%d)" % (st6b, summ6b.get("stuck"), len(ex6b.walks)),
          sorted(v_ for v_ in st6b.values()) == [("failed", "1"), ("failed", "1"), ("todo", "0")] and
          (summ6b.get("stuck") or "").startswith("stuck: no route to any target from 60.0000,50.0000 (after 2 "
                                                  "targets)") and not ex6b.walks)

    # ---------------- 2: a jump first at a low ledge on known ground ----------------
    # one line A -> B recorded both ways plus a way round (y 120); the ledge at x 140 going east
    def ledge_csv(path):
        _t18_csv(path, [(125.0, 100.0), (139.8, 100.0)], falling_rows=(39, 40, 41))
        return path

    def stall_l(ex, rt):
        return "stall", 139.8 / 2, 50.0, {"stall": "%.4f,%.4f,0.0" % (139.8 / 2, 50.0), "contact": "slide",
                                         "csv": ledge_csv(os.path.join(ex.outdir, "ledge_%d.csv" % len(ex.walks)))}

    def jump_pt(route):
        return [q for q in route if "jump" in q.get("flags", [])]

    def retry_ok(ex, rt):
        p = rt["points"][-1]
        return "arrived", p["x"], p["y"], {"jumps": "1"}
    d7 = os.path.join(tmp, "r22_ledge_ok")
    m7 = _t22_map(d7, loop=True)
    ex7 = _Fake22(os.path.join(d7, "x"), 9922, (125.0 / 2, 50.0), [stall_l, retry_ok])
    dv7 = Driver(m7, ex7, Log(os.path.join(d7, "drive.log"), echo=False), dict(cfg, detours_enabled=False), d7)
    dv7.pos = (125.0 / 2, 50.0, 0.0)
    st7, in7 = dv7.go_to((160.0 / 2, 50.0), dv7.new_budget(), "t22", final_walk=False)
    l7 = open(os.path.join(d7, "drive.log"), encoding="utf-8").read()
    jr7 = navmap.read_tsv(m7.path("jumps.tsv"))
    jp7 = jump_pt(ex7.walks[1]) if len(ex7.walks) > 1 else []
    jd7 = m7.yd_dist(jp7[0]["x"], jp7[0]["y"], 139.8 / 2, 50.0) if jp7 else -1.0
    check("22 2: stall with contact=slide and FALLING with the forward key held: no closed place (%d rows), one retry "
          "of the same route with a jump %.2f yd before the stall, it got over: jumps.tsv ok how=ledge (%s), stats "
          "%s/%s, arrived (%s)" % (len(navmap.read_tsv(m7.path("closed_places.tsv"))), jd7,
                           [(r_["state"], r_["note"][:9]) for r_ in jr7], dv7.stats.get("ledge_jump_tried"),
                           dv7.stats.get("ledge_jump_ok"), st7),
          not navmap.read_tsv(m7.path("closed_places.tsv")) and 0.4 <= jd7 <= 0.6 and len(jr7) == 1 and
          jr7[0]["state"] == "ok" and jr7[0]["note"].startswith("how=ledge") and
          dv7.stats.get("ledge_jump_tried") == 1 and dv7.stats.get("ledge_jump_ok") == 1 and st7 == "arrived" and
          "looks like a low ledge" in l7 and "got over: learned" in l7 and len(ex7.walks) >= 2 and
          abs(float(jr7[0]["heading"]) - 0.0) < 1.0)
    seen8 = []

    def must_jump(ex, rt):
        xs_ = [q["x"] * 2 for q in rt["points"]]
        if not (min(xs_) < 139.0 and max(xs_) > 140.5):
            p = rt["points"][-1]
            return "arrived", p["x"], p["y"], {}
        seen8.append(jump_pt(rt["points"]))
        if not seen8[-1]:
            return stall_l(ex, rt)
        p = rt["points"][-1]
        return "arrived", p["x"], p["y"], {"jumps": "1"}
    ex8 = _Fake22(os.path.join(d7, "x8"), 9922, (125.0 / 2, 50.0), [must_jump] * 4)
    dv8 = Driver(m7, ex8, Log(os.path.join(d7, "drive8.log"), echo=False), dict(cfg, detours_enabled=False), d7)
    dv8.pos = (125.0 / 2, 50.0, 0.0)
    m7.built = False
    st8, _in8 = dv8.go_to((160.0 / 2, 50.0), dv8.new_budget(), "t22", final_walk=False)
    jd8 = m7.yd_dist(seen8[0][0]["x"], seen8[0][0]["y"], 139.8 / 2, 50.0) if seen8 and seen8[0] else -1.0
    check("22 2: a second pass plans the learned jump there (%.2f yd before the stall) and does not stall (%s, %d "
          "walk(s) over the place, stalls %d, no new closed place %d)" % (
              jd8, st8, len(seen8), dv8.stats.get("stalls", 0), len(navmap.read_tsv(m7.path("closed_places.tsv")))),
          st8 == "arrived" and len(seen8) == 1 and not dv8.stats.get("stalls") and 0.0 < jd8 <= 1.0 and
          not navmap.read_tsv(m7.path("closed_places.tsv")))
    # the jump does not get over: today's handling (closed place, the way round)
    d9 = os.path.join(tmp, "r22_ledge_fail")
    m9 = _t22_map(d9, loop=True)
    ex9 = _Fake22(os.path.join(d9, "x"), 9922, (125.0 / 2, 50.0), [stall_l, stall_l])
    dv9 = Driver(m9, ex9, Log(os.path.join(d9, "drive.log"), echo=False), dict(cfg, detours_enabled=False), d9)
    dv9.pos = (125.0 / 2, 50.0, 0.0)
    st9, in9 = dv9.go_to((160.0 / 2, 50.0), dv9.new_budget(), "t22", final_walk=False)
    cp9 = navmap.read_tsv(m9.path("closed_places.tsv"))
    jr9 = navmap.read_tsv(m9.path("jumps.tsv"))
    w9 = [q for w_ in ex9.walks[2:] for q in w_]
    check("22 2: the ledge jump does not get over: the jump place failed (%s), then the place is closed as before (%d "
          "row, deadend %s), the next route goes the way round (max y %.1f) and arrives (%s); stats %s/%s" % (
              [r_["state"] for r_ in jr9], len(cp9), cp9[0]["note"][:9] if cp9 else "-",
              max([q["y"] * 2 for q in w9] or [0.0]), st9, dv9.stats.get("ledge_jump_tried"),
              dv9.stats.get("ledge_jump_ok")),
          [r_["state"] for r_ in jr9] == ["failed"] and len(cp9) == 1 and not cp9[0]["note"].startswith("deadend") and
          st9 == "arrived" and len(ex9.walks) >= 3 and max([q["y"] * 2 for q in w9] or [0.0]) > 115.0 and
          dv9.stats.get("ledge_jump_tried") == 1 and not dv9.stats.get("ledge_jump_ok") and
          "did not get over" in open(os.path.join(d9, "drive.log"), encoding="utf-8").read())
    # the refusals (the decision itself)
    d10 = os.path.join(tmp, "r22_ledge_no")
    m10 = _t22_map(d10, loop=True)
    leg10 = [{"x": 125.0 / 2, "y": 50.0, "mode": "walk", "flags": []},
             {"x": 160.0 / 2, "y": 50.0, "mode": "run", "flags": [], "edges": ["f"]}]
    csv10 = ledge_csv(os.path.join(d10, "ledge.csv"))
    csv10b = os.path.join(d10, "flat.csv")
    _t18_csv(csv10b, [(125.0, 100.0), (139.8, 100.0)])

    def decide(res_over=None, cfg_over=None, zone=False, water=False, budget=None):
        dv_ = Driver(m10, _Fake16(os.path.join(d10, "x"), 9922, (139.8 / 2, 50.0), []),
                     Log(os.path.join(d10, "no.log"), echo=False), dict(cfg, **(cfg_over or {})), d10)
        dv_.pos = (139.8 / 2, 50.0, 0.0)
        if zone:
            dv_.in_zone = lambda x=None, y=None: {"reason": "t22 zone"}
        old_nj = m10.no_jump_at
        if water:
            m10.no_jump_at = lambda wx, wy: True
        res_ = {"result": "stall", "stall": "%.4f,%.4f,0.0" % (139.8 / 2, 50.0), "contact": "slide", "csv": csv10}
        res_.update(res_over or {})
        try:
            return dv_.ledge_jump_decision(res_, leg10, budget or {"jumps": 0}, "SEED", {}, "t22")
        finally:
            m10.no_jump_at = old_nj
    base10 = decide()
    outs = {"block": decide({"contact": "block"}) is not None,
            "no contact": decide({"contact": "-"}) is None,
            "no FALLING, no episode": decide({"csv": csv10b}) is None,
            "water": decide(water=True) is None,
            "levels zone": decide(zone=True) is None,
            "fight": decide({"combat": "1"}) is None,
            "off the route": decide({"stall": "%.4f,%.4f,0.0" % (139.8 / 2, 50.0 + 0.8 / 2)}) is None,
            "budget used": decide(budget={"jumps": 3}) is None,
            "switched off": decide(cfg_over={"ledge_jump_enabled": False}) is None}
    l10 = open(os.path.join(d10, "no.log"), encoding="utf-8").read()
    check("22 2: the decision: a retry record with the jump 0.5 yd before the stall (%s); and %s; refusals logged "
          "(water: %s, zone: %s)" % (
              "%.2f yd" % m10.yd_dist(base10["jx"], base10["jy"], 139.8 / 2, 50.0) if base10 else None,
              ", ".join("%s %s" % kv for kv in sorted(outs.items())), "nojump" in l10, "inside a levels zone" in l10),
          base10 is not None and abs(m10.yd_dist(base10["jx"], base10["jy"], 139.8 / 2, 50.0) - 0.5) < 0.02 and
          all(outs.values()) and "nojump" in l10 and "inside a levels zone" in l10 and "in a fight" in l10)

    # ---------------- 3: a picture when a known NPC is not identified at its proven spot ----------------
    w = navsim.load_world("room6")

    class _Stub22(object):
        kind = "stub"

        def __init__(self, answers, dry=False):
            self.answers = list(answers)
            self.calls = []
            self.shots = []
            self.dry_run = dry

        def clock(self):
            return 0.0

        def interact(self, npc_id, x, y, mode="close", **kw):
            self.calls.append(dict(kw))
            a = self.answers.pop(0) if self.answers else {"result": "notseen"}
            line = "interact2 result=%s npc=%s %s" % (a["result"], npc_id, " ".join(
                "%s=%s" % kv for kv in sorted(a.items()) if kv[0] != "result"))
            d = navmap.parse_result_line(line)
            d["line"] = line
            return d

        def fullshot(self, name):
            self.shots.append(name)
            return {"step": "fullshot", "result": "ok", "file": os.path.join("out", name)}
    m11, md11 = navsim.sim_setup(w, fresh=True)
    write_targets(m11, navsim.sim_targets(w))
    m11.ensure()
    sp11 = w.to_pct(20.0, 15.4)
    m11.log_spot("101", sp11[0], sp11[1], 90.0, "exec", "window")
    c11 = default_config()
    c11["explore_enabled"] = False
    ps11 = "%.4f,%.4f" % sp11
    miss = {"result": "notseen", "target": "999", "soft": "0", "sight_state": "off", "pos": ps11,
            "clicked_target": "0"}
    lmiss = {"result": "notseen", "target": "999", "soft": "0", "sight_state": "noid", "pos": ps11,
             "clicked_target": "0"}
    win = {"result": "window", "how": "key", "clicked_target": "0", "target": "0", "soft": "101",
           "sight_state": "off", "pos": ps11, "stand": ps11 + ",90.0"}

    def visit11(answers, name, state="visited", visits="3", dry=False):
        st_ = _Stub22(answers, dry)
        d_ = Driver(m11, st_, Log(os.path.join(md11, "22_%s.log" % name), echo=False), dict(c11), md11)
        d_.pos = (sp11[0], sp11[1], 0.0)
        d_.go_to = lambda *a, **k: ("arrived", "")
        d_._targets = read_targets(m11)
        t_ = dict([q for q in d_._targets if q["npc_id"] == "101"][0], state=state, visits=visits)
        stt_ = d_.visit(t_)
        return stt_, st_, d_, open(os.path.join(md11, "22_%s.log" % name), encoding="utf-8").read()
    s1, x1, e1, g1 = visit11([miss, lmiss], "m1")
    s2, x2, e2, g2 = visit11([win], "m2")
    s3, x3, e3, g3 = visit11([miss, lmiss], "m3", state="todo", visits="0")
    s4, x4, e4, g4 = visit11([miss, lmiss], "m4", dry=True)
    s5, x5, e5, g5 = visit11([miss, win], "m5")
    nm = x1.shots[0] if x1.shots else ""
    check("22 3: a target visited before, notseen with the key and the label at its proven spot: one fullshot %s after "
          "the last try (%d interact2 calls before it), stat %s, the file named in the log; a window: none (%d); never "
          "visited: none (%d); --dry-run: none (%d); the label retry opened it: none (%d)" % (
              nm, len(x1.calls), e1.stats.get("miss_shots"), len(x2.shots), len(x3.shots), len(x4.shots),
              len(x5.shots)),
          len(x1.shots) == 1 and nm.startswith("miss_101_") and nm.endswith(".png") and len(nm) == len(
              "miss_101_HHMMSS.png") and e1.stats.get("miss_shots") == 1 and nm in g1 and len(x1.calls) == 2 and
          s1[0] in ("not_found", "unreached", "failed") and not x2.shots and not x3.shots and not x4.shots and
          not x5.shots)
    exs = LiveExecutor(dict(default_config(), outdir=d10, prefix_steps=["anychar"]),
                       Log(os.path.join(d10, "shot.log"), echo=False), dry_run=True)
    old = sys.stdout
    sys.stdout = io.StringIO()
    try:
        fs = exs.fullshot("miss_1_000000.png")
    finally:
        sys.stdout = old
    check("22 3: LiveExecutor.fullshot: the step alone after the prefix (%s), dryrun under --dry-run (%s)" % (
        exs.commands[-1][-1] if exs.commands else "-", fs.get("result")),
        exs.commands and exs.commands[-1][-1].endswith(";fullshot:miss_1_000000.png") and fs.get("result") == "dryrun")


def _t25_map(d, exec_passes, seed_passes=(), stepdowns=(), mapid=9925):
    """Round 25 synthetic map (scale 2: yards = 2 x map percent). exec_passes: polylines in yards, each one executor
    leg in walked.tsv (seg exec:t25:<k>:0, one row per 0.35 yd every 50 ms = 7 yd/s, 10 s between legs); seed_passes:
    recorded seed lines (as _t18_map); stepdowns: (x0, y0, x1, y1, kind) yards, stepdown.tsv rows."""
    m = _t18_map(d, list(seed_passes) or [[(0.0, 0.0), (1.0, 0.0)]], mapid=mapid, segname="t25")
    rows = []
    t = 1000.0
    for k, pl in enumerate(exec_passes):
        t += 10.0
        for q in range(1, len(pl)):
            (ax, ay), (bx, by) = pl[q - 1], pl[q]
            n = max(1, int(round(math.hypot(bx - ax, by - ay) / 0.35)))
            for j in range(0 if q == 1 else 1, n + 1):
                t += 0.05
                rows.append(["exec:t25:%d:0" % k, "%.3f" % t, "%.4f" % ((ax + (bx - ax) * j / float(n)) / 2.0),
                             "%.4f" % ((ay + (by - ay) * j / float(n)) / 2.0), "exec", "0x20007"])
    navmap.write_tsv(m.path("walked.tsv"), ["seg", "t", "x", "y", "src", "flags"], rows)
    if stepdowns:
        navmap.write_tsv(m.path("stepdown.tsv"), navmap.STEPDOWN_HDR,
                         [["1000.000", "%.4f" % (a / 2.0), "%.4f" % (b / 2.0), "%.4f" % (c / 2.0), "%.4f" % (e / 2.0),
                           "80", "0.0", "t25", kd, "80"] for (a, b, c, e, kd) in stepdowns])
    m.built = False
    m.ensure()
    return m


def _t25_csv(path, rows):
    """A walk2 CSV from rows (ms, x yd, y yd, facing, flags1, cross_yd, keys) on the scale-2 map."""
    out = ["ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms"]
    for (ms, x, y, fc, f1, cr, keys) in rows:
        out.append("%d,%.4f,%.4f,%.1f,7.00,0x%X,0x0,1,%.2f,%s,40" % (ms, x / 2.0, y / 2.0, fc, f1, cr, keys))
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    return path


def _t25_run_csv(path, x0, x1, y, stand_ms=0, falling_stand=False, jump=False, cross_end=None):
    """East along y from x0 to x1 (yards) at 7 yd/s (0.35 yd per 50 ms row), then standing at x1 for stand_ms with
    the forward key held (FALLING on those rows when falling_stand; with jump: a J row 400 ms after the stop and
    FALLING from there on); cross_end: the
    cross-track error grows linearly to it over the last 1000 ms of running."""
    rows = []
    ms = 0
    n = max(1, int((x1 - x0) / 0.35))
    for j in range(n + 1):
        cr = 0.02
        if cross_end is not None and (n - j) * 50 <= 1000:
            cr = 0.02 + (cross_end - 0.02) * (1.0 - (n - j) * 50 / 1000.0)
        rows.append((ms, x0 + (x1 - x0) * j / float(n), y, 0.0, 0x24007, cr, "W"))
        ms += 50
    k = 0
    k0 = 8 if jump else 0       # the executor's reflex jump comes 400 ms after the stop (the stall test)
    while k * 50 < stand_ms:
        f1 = 0x24207 if falling_stand and k >= k0 else 0x24007
        rows.append((ms, x1, y, 0.0, f1, rows[-1][5], "JW" if (jump and k == k0) else "W"))
        ms += 50
        k += 1
    return _t25_csv(path, rows)


T25_CUTS = ("2026-11-18 02:00:00", "2026-11-18 03:20:00", "2026-11-18 04:22:00", "2026-11-18 05:24:00",
            "2026-11-18 05:43:00", "2026-11-18 06:40:00")
# corridor point (map percent), travel heading, lateral offset (yd, + = right) and distance back (yd) of the point the
# replay measures at: the doorway (the stalls of c20 / c21), the side aisle of the cathedral, the approach to the shop
T25_CORRIDORS = (("doorway 78.02,66.45", 78.0160, 66.4472, 94.0, -0.19, 0.0),
                 ("cathedral aisle 55.65,55.38", 55.6484, 55.3808, 75.8, -1.27, 0.0),
                 ("shop approach 76.58,53.74", 76.5844, 53.7388, 309.4, 1.03, 3.0))


def _t25_snapshot(dst, cut_s):
    """Round 25: data/nav/1453 as it stood at cut_s ('YYYY-mm-dd HH:MM:SS'): rows written later left out (epoch or
    stamp in column t; nogo.tsv by the stamp in the row), as tmp\\r24\\snapshot.py. Returns the files written."""
    import re
    import shutil
    src = os.path.join(navmap.NAVROOT, "1453")
    cut_e = time.mktime(time.strptime(cut_s, "%Y-%m-%d %H:%M:%S"))
    os.makedirs(dst, exist_ok=True)
    for fn in os.listdir(src):
        p = os.path.join(src, fn)
        if not os.path.isfile(p) or fn.endswith((".png", ".bak")) or fn.startswith(("campaign_", "report_")):
            continue
        if not fn.endswith(".tsv"):
            shutil.copyfile(p, os.path.join(dst, fn))
            continue
        with open(p, encoding="utf-8") as f:
            lines = f.read().split("\n")
        hdr = lines[0].split("\t")
        ti = hdr.index("t") if "t" in hdr else None
        out = [lines[0]]
        for ln in lines[1:]:
            if not ln:
                continue
            keep = True
            q = ln.split("\t")
            if ti is not None and ti < len(q) and q[ti]:
                try:
                    fv = float(q[ti])
                    if fv > 1e9 and fv > cut_e:
                        keep = False
                except ValueError:
                    if re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", q[ti]) and q[ti][:19] > cut_s:
                        keep = False
            if fn == "nogo.tsv":
                m_ = re.search(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", ln)
                if m_ and m_.group(1) > cut_s:
                    keep = False
            if keep:
                out.append(ln)
        with open(os.path.join(dst, fn), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(out) + "\n")


def _t25_corridor(m, c):
    """(x, y yards, heading) of a T25_CORRIDORS entry."""
    _nm, x, y, h, lat, back = c
    wx, wy = m.to_yd(x, y)
    ux, uy = math.cos(math.radians(h)), math.sin(math.radians(h))
    return wx - back * ux - lat * uy, wy - back * uy + lat * ux, h


def _t25_route_lat(m, points, wx, wy, h):
    """Lateral offset (yd, + = right of h) where the route crosses the line through (wx, wy) square to h (within 2.5
    yd), or None."""
    dx, dy = math.cos(math.radians(h)), math.sin(math.radians(h))
    pts = [m.to_yd(q["x"], q["y"]) for q in points]
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        sa = (ax - wx) * dx + (ay - wy) * dy
        sb = (bx - wx) * dx + (by - wy) * dy
        if sa > 0.0 or sb <= 0.0:
            continue
        f = sa / (sa - sb)
        lat = (ax + (bx - ax) * f - wx) * (-dy) + (ay + (by - ay) * f - wy) * dx
        if abs(lat) <= 2.5:
            return lat
    return None


def _t25_replay(check, tmp):
    """Round 25 (2): the data as it stood at 02:00 tonight, then the stored legs of the later campaigns added in order
    (snapshots after c11, c16, c18, c20, c21; incremental builds of one map); after each, the planned line through three
    corridors walked again and again against the median of the clean passes there (same direction, within 1 yd)."""
    d = os.path.join(tmp, "r25_replay", "1453")
    _t25_snapshot(d, T25_CUTS[-1])
    mfin = navmap.NavMap(1453, mapdir=d)
    mfin.ensure()
    have = [len(mfin.proven_passes(*_t25_corridor(mfin, c))) for c in T25_CORRIDORS]
    del mfin
    if min(have) < navmap.CENTRE_MIN:
        print("REAL DATA 25: the data copy lacks tonight's passes (%s): replay skipped" % have)
        check("25 2: replay skipped (data copy without the passes of 2026-11-18: %s)" % have, True)
        return
    for fn in os.listdir(d):
        if os.path.isfile(os.path.join(d, fn)):
            os.remove(os.path.join(d, fn))
    m = None
    rows = []
    prev_w = None
    for cut in T25_CUTS:
        _t25_snapshot(d, cut)
        with open(os.path.join(d, "walked.tsv"), "rb") as f:
            w = f.read()
        if m is None or prev_w is None or not w.startswith(prev_w):
            m = navmap.NavMap(1453, mapdir=d)       # walked.tsv not a growth of the last one: a new map
        prev_w = w
        m.built = False
        m.ensure()
        if cut == T25_CUTS[0]:
            ends = []
            for c in T25_CORRIDORS:
                wx, wy, h = _t25_corridor(m, c)
                pp = m.proven_passes(wx, wy, h)
                _med, mid = m.proven_median(pp)
                if mid is not None:
                    tr, _pace = m.proven_track(mid, 10.0, 10.0)
                else:
                    ux_, uy_ = math.cos(math.radians(h)), math.sin(math.radians(h))
                    tr = [(wx - 10.0 * ux_, wy - 10.0 * uy_), (wx + 10.0 * ux_, wy + 10.0 * uy_)]
                ends.append((m.to_pct(*tr[0]), m.to_pct(*tr[-1])))
        line = []
        for c, (a, b) in zip(T25_CORRIDORS, ends):
            wx, wy, h = _t25_corridor(m, c)
            med, _mid = m.proven_median(m.proven_passes(wx, wy, h))
            n = len(m.proven_passes(wx, wy, h))
            out = {}
            # round 37: the centring measured on its own (contact relief off); with relief: printed only
            for en in (False, True, "relief"):
                m.centre_enabled = bool(en)
                m.contact_relief_enabled = en == "relief"
                P = m.plan(a, b, explore=False, final_walk=False)
                lat = _t25_route_lat(m, P.points, wx, wy, h) if P.ok else None
                out[en] = None if lat is None or med is None else lat - med
            m.centre_enabled = True
            m.contact_relief_enabled = True
            line.append((c[0], n, med, out[False], out[True], out["relief"]))
        rows.append((cut, line))
        print("REAL DATA 25: %s: %s" % (cut[11:16], " | ".join(
            "%s n=%d median %+.2f: old %s, new %s, with contact relief %s" % (
                nm_[:8], n_, md_ if md_ is not None else 0.0, "-" if o_ is None else "%+.2f" % o_,
                "-" if w_ is None else "%+.2f" % w_, "-" if r_ is None else "%+.2f" % r_)
            for (nm_, n_, md_, o_, w_, r_) in line)))
    rows = [(c_, [q_[:5] for q_ in line_]) for c_, line_ in rows]
    new_ok = all(w_ is not None and abs(w_) <= 0.15 for _c, line in rows for (_n, _k, _m, _o, w_) in line)
    old_max = max(abs(o_) for _c, line in rows for (_n, _k, _m, o_, _w) in line if o_ is not None)
    new_max = max(abs(w_) for _c, line in rows for (_n, _k, _m, _o, w_) in line if w_ is not None)
    check("25 2: replay of tonight's growth (02:00, then after c11, c16, c18, c20, c21; incremental builds): the "
          "planned line through the doorway, the cathedral aisle and the shop approach stays within 0.15 yd of the "
          "median of the clean passes after every campaign (largest %.2f yd; without the centring %.2f yd)" % (
              new_max, old_max),
          new_ok and old_max > 0.15)


T26_WORLD = """
name t26
map 9026
scale 2.0 1.5
origin 5.0 5.0
size 140 40
fill .
frame # 0 0 140 40 1
rect # 40 23 46 30
rect ~ 60 32 72 38
start 5 20 0
npc 2601 22 24 5 window west stall
npc 2602 52 16 5 window north door
npc 2603 85 24 5 silent pond guard
npc 2604 118 16 5 window east vendor
npc 2605 132 24 5 window far east
est 2601 0.5 0.5
est 2602 -0.5 0.5
est 2603 0.5 -0.5
est 2604 0.5 0.5
est 2605 -0.5 -0.5
seed 5 20 30 20 60 20 90 20 120 20 135 20
seed 22 20 22 22.5
seed 52 20 52 17.5
seed 85 20 85 22.5
seed 118 20 118 17.5
seed 132 20 132 22.5
expect every NPC from the street; pass 1 on SEED ground in short legs (kept plans), pass 2 on VERIFIED ground
"""

T26_TS = None


def _t26_norm_file(path):
    """Round 26: a data file with its time stamps (epoch seconds, 'YYYY-mm-dd HH:MM:SS') replaced, for comparing two
    runs of one scripted campaign."""
    import re
    global T26_TS
    if T26_TS is None:
        T26_TS = (re.compile(r"\b1[6-9]\d{8}(\.\d+)?\b"), re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d"))
    with open(path, encoding="utf-8", errors="replace") as f:
        txt = f.read().replace("t26_off", "t26_X").replace("t26_on", "t26_X")
    return T26_TS[1].sub("S", T26_TS[0].sub("T", txt))


def _t26_same_map(a, b):
    """Round 26: _t19_same_build, with the run speeds of graph lines (gspd) compared to 1e-4 relative: they come from
    the wall-clock stamps of the walked rows (3 decimals), which two runs cannot share."""
    bad = [k for k in _t19_same_build(a, b) if k != "gspd"]
    ga, gb = getattr(a, "gspd", None), getattr(b, "gspd", None)
    if ga != gb and (ga is None or gb is None or len(ga) != len(gb) or any(
            (x is None) != (y is None) or (x is not None and abs(x - y) > 1e-4 * max(1.0, abs(x)))
            for x, y in zip(ga, gb))):
        bad.append("gspd")
    return bad


def _t26_campaign(tmp, name, deferred, check_joins=False, end_at_walk=False, slow=None, lazy=False, world=None):
    """Round 26: the scripted campaign of the proof test: world t26 in the simulator, two passes (SEED ground in legs of
    15 yd, then VERIFIED ground), fixed sessions; deferred ingest on or off. Returns (map, mapdir, drivers, joins)
    where joins = [(leg, step, differences from a build from scratch of the files at that moment)] (check_joins).
    Round 34: end_at_walk = config deferred_end_at_walk (False: round 32's behaviour, the group 26 proof); slow =
    (walk s, interact s, build s): real seconds every walk2 / interact2 takes and every build in the worker thread
    takes on top (faked durations); joins then also carry the wall seconds the join took."""
    import navsim
    navsim.WORLDS["t26"] = T26_WORLD
    if world is not None:
        navsim.WORLDS["t36w"] = world       # round 36: another world for the lazy build tests
    w = navsim.load_world("t36w" if world is not None else "t26")
    w.name = "t26_" + name
    m, mapdir = navsim.sim_setup(w, fresh=True)
    ex = navsim.SimExecutor(w, os.path.join(mapdir, "exec"), seed=11)
    write_targets(m, navsim.sim_targets(w))
    cfg = default_config()
    cfg["explore_enabled"] = False
    cfg["leg_seed_yd"] = 15.0
    cfg["leg_max_yd"] = 40.0
    cfg["deferred_ingest_enabled"] = bool(deferred)
    cfg["deferred_end_at_walk"] = bool(end_at_walk)
    cfg["lazy_build_enabled"] = bool(lazy)     # round 36: off for the round 26 / 34 proofs
    log = Log(os.path.join(mapdir, "drive.log"), echo=False)
    drivers = []
    joins = []
    if slow is not None:
        import threading as _th
        ow_, oi_, ob_ = ex.walk, ex.interact, m.build

        def walk_s(*a, **k):
            time.sleep(slow[0])
            return ow_(*a, **k)

        def ia_s(*a, **k):
            time.sleep(slow[1])
            return oi_(*a, **k)

        def build_s(*a, **k):
            if _th.current_thread() is not _th.main_thread():
                time.sleep(slow[2])
            return ob_(*a, **k)
        ex.walk, ex.interact, m.build = walk_s, ia_s, build_s
    for pas in (1, 2):
        if pas > 1:
            ex.reset()
            tg = read_targets(m)
            for t in tg:
                t["state"] = "todo"
                t["attempts"] = "0"
            write_targets(m, tg)
        drv = Driver(m, ex, log, dict(cfg), mapdir=mapdir)
        drv.session = "2026111800000%d" % pas
        h = ex.hud()
        drv.pos = (h["x"], h["y"], h["facing"])
        if check_joins:
            orig = drv._defer_join

            def jn(step, raise_error=True, orig=orig, drv=drv):
                rec = dict(getattr(drv, "_defer_rec", None) or {})
                t0_ = time.time()
                out = orig(step, raise_error)
                waited_ = time.time() - t0_
                f = navmap.NavMap(w.mapid, mapdir=mapdir, scale=(w.sx, w.sy))
                f.build_cache_enabled = False
                f.build()
                joins.append((rec.get("leg"), rec.get("kind"), step, drv.m.built, _t19_same_build(drv.m, f), waited_))
                return out
            drv._defer_join = jn
        drv.summ = drv.campaign()
        drivers.append(drv)
    return m, mapdir, drivers, joins


def run_tests_26(check, tmp):
    """Round 26: deferred ingest: after a clean leg the next step is decided on the map before it and the map build runs
    in one worker thread during the next long executor step; the proof (the same scripted campaign with it on and
    off writes the same data and builds the same map), the hold on the map, the worker's errors and interrupts, the
    clean test, the time account's build wait."""
    import shutil
    import threading as _th
    import navsim  # noqa: F401
    # ---------------- A: the proof: one scripted campaign twice ----------------
    m_off, d_off, dv_off, _j = _t26_campaign(tmp, "off", False)
    m_on, d_on, dv_on, joins = _t26_campaign(tmp, "on", True, check_joins=True)
    skip = ("drive.log", "last_track.json", "render.png")
    names = sorted(fn for fn in os.listdir(d_off) if os.path.isfile(os.path.join(d_off, fn)) and fn not in skip and
                   not fn.startswith("campaign_"))
    names_on = sorted(fn for fn in os.listdir(d_on) if os.path.isfile(os.path.join(d_on, fn)) and fn not in skip and
                      not fn.startswith("campaign_"))
    diff = [fn for fn in names if fn not in names_on or
            _t26_norm_file(os.path.join(d_off, fn)) != _t26_norm_file(os.path.join(d_on, fn))]
    diff += [fn for fn in names_on if fn not in names]
    rows_off = sum(len(navmap.read_tsv(os.path.join(d_off, fn))) for fn in names if fn.endswith(".tsv"))
    st_on = [dv.stats for dv in dv_on]
    holds = sum(s.get("deferred_holds", 0) for s in st_on)
    builds_bg = sum(s.get("deferred_builds", 0) for s in st_on)
    kinds = sorted(set(j[1] for j in joins))
    check("26 A: the same scripted campaign (world t26, 2 passes, %d targets visited / silent) with deferred ingest "
          "off and on writes the same data files (%d files, %d rows; differing: %s)" % (
              sum(len(dv.summ.get("per_target", {})) for dv in dv_off), len(names), rows_off, diff or "none"),
          not diff and len(names) >= 10 and rows_off > 100)
    lt_on = open(os.path.join(d_on, "drive.log"), encoding="utf-8").read()
    lt_off = open(os.path.join(d_off, "drive.log"), encoding="utf-8").read()
    check("26 A: deferred: %d holds, %d builds in the worker thread (kinds %s; %.2f s in the background, %.2f s in the "
          "main thread); off: none (%d holds, %.2f s in the background, no deferred build line)" % (
              holds, builds_bg, kinds, m_on.__dict__.get("build_wall_bg", 0.0),
              m_on.__dict__.get("build_wall_main", 0.0), sum(dv.stats.get("deferred_holds", 0) for dv in dv_off),
              m_off.__dict__.get("build_wall_bg", 0.0)),
          holds >= 4 and builds_bg >= 4 and kinds == ["end", "kept"] and m_on.__dict__.get("build_wall_bg", 0.0) > 0 and
          not m_off.__dict__.get("build_wall_bg") and "deferred map build" not in lt_off and "clean (" not in lt_off and
          not any(dv.stats.get("deferred_holds") for dv in dv_off))
    badj = [j for j in joins if not j[3] or j[4]]
    check("26 A: at each of the %d joins the map is built and is exactly a build from scratch of the files at that "
          "moment (bad: %s)" % (len(joins), badj[:3] or "none"), len(joins) >= 4 and not badj)
    m_off.ensure()
    m_on.ensure()
    bad = _t26_same_map(m_on, m_off)
    check("26 A: after the campaign the built maps of the two runs are the same (%s; line speeds from wall-clock "
          "stamps to 1e-4)" % (bad or "same"), not bad)
    sm_off = [dv.summ for dv in dv_off]
    sm_on = [dv.summ for dv in dv_on]
    same_st = [sorted((k, v.get("stalls", 0)) for k, v in s["per_target"].items()) for s in sm_off] == \
        [sorted((k, v.get("stalls", 0)) for k, v in s["per_target"].items()) for s in sm_on]
    tw = [t_.get("build_wait_s") is not None for s in sm_on for t_ in s["times"]]
    check("26 A: same targets and stalls per pass (%s); same legs (%s / %s) and executor time (%.1f / %.1f s); every "
          "target row has build_wait_s (%d rows) and the time account line says it" % (
              same_st, [s["legs"] for s in sm_off], [s["legs"] for s in sm_on], sm_off[0]["sim_s"],
              sm_on[0]["sim_s"], len(tw)),
          same_st and [s["legs"] for s in sm_off] == [s["legs"] for s in sm_on] and
          abs(sm_off[0]["sim_s"] - sm_on[0]["sim_s"]) < 1e-6 and abs(sm_off[1]["sim_s"] - sm_on[1]["sim_s"]) < 1e-6 and
          tw and all(tw) and "time account: campaign build wait" in lt_on and "; build wait " in lt_on and
          sm_on[0]["time_all"].get("build_wait_s") is not None)
    check("26 A: deferred log lines: 'clean (end of route)' and 'clean (the plan is kept)' holds, 'deferred map build "
          "done during walk / interact'; no held build left at the end (%s)" % m_on.build_held(),
          "clean (end of route)" in lt_on and "clean (the plan is kept)" in lt_on and
          "deferred map build done during walk" in lt_on and "deferred map build done during interact" in lt_on and
          not m_on.build_held())
    shutil.rmtree(d_off, ignore_errors=True)
    shutil.rmtree(d_on, ignore_errors=True)
    del m_off, m_on, dv_off, dv_on
    # ---------------- B: the hold on the map ----------------
    lineL = [(100.0 + k, 100.0) for k in range(101)]
    dd = os.path.join(tmp, "r26_hold")
    mm = _t18_map(dd, [lineL], mapid=9926, segname="t26")
    nb = [0]
    rb = mm.build

    def cb(*a, **k):
        nb[0] += 1
        return rb(*a, **k)
    mm.build = cb
    w_ = navmap.read_tsv(mm.path("walked.tsv"))
    mm.log_walked("exec:t26:1", [(2000.0 + k * 0.1, 55.0 + k * 0.2, 50.3, "0x20007") for k in range(20)])
    mm.built = False
    h1 = mm.hold_build()
    gx0 = mm.gx
    mm.ensure()
    lv_ = mm.level_check(60.0, 50.0)
    held1 = mm.build_held()
    nb1 = nb[0]
    mm.log_stall(70.0, 50.0, 0.0, "exec:t26:2", "ground=SEED")
    mm.built = False        # another write that needs a build ends the hold
    held2 = mm.build_held()
    mm.ensure()
    check("26 B: hold_build after a leg's rows (%s): ensure() and a level test use the products of the build before "
          "(same graph %s, %d build(s)); another write (built = False) ends the hold (%s -> %s), the next ensure() "
          "builds (%d)" % (h1, mm.gx is gx0, nb1, held1, held2, nb[0]),
          h1 and held1 and nb1 == 0 and lv_ is not None and not held2 and nb[0] == 1 and mm.built and len(w_) == 0)
    mm.log_walked("exec:t26:3", [(3000.0 + k * 0.1, 55.0 + k * 0.2, 50.6, "0x20007") for k in range(20)])
    mm.built = False
    mm.hold_build()
    mm.build()
    m2 = navmap.NavMap(9926, mapdir=dd, scale=(2.0, 2.0))
    m2.built = False
    check("26 B: a build() ends the hold (%s); a map not built in this process is never held (%s); release_hold "
          "without a hold: %s" % (mm.build_held(), m2.hold_build(), mm.release_hold()),
          not mm.build_held() and m2.hold_build() is False and mm.release_hold() is False)
    mm.build = rb
    # ---------------- C: the worker thread: errors, a step that raises, an interrupt ----------------
    cfg = default_config()
    cfg["explore_enabled"] = False
    exd = os.path.join(tmp, "r26_exec")
    os.makedirs(exd, exist_ok=True)

    class _SlowEx(_Fake16):
        def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600):
            time.sleep(self.sleep_s)
            if self.raise_ is not None:
                raise self.raise_
            return {"result": "arrived", "line": "walk2 result=arrived", "csv": None}
    exs = _SlowEx(exd, 9926, (50.0, 50.0), [])
    exs.sleep_s, exs.raise_ = 0.05, None
    dvs = Driver(mm, exs, Log(os.path.join(dd, "drive26.log"), echo=False), dict(cfg), dd)
    dvs._defer_active = True
    te = _TimedExec(exs, lambda n, r, s: None, dvs)

    def hold_again():
        mm.log_walked("exec:t26:%d" % (int(time.time() * 1000) % 100000),
                      [(4000.0 + k * 0.1, 55.0 + k * 0.2, 50.9, "0x20007") for k in range(10)])
        mm.built = False
        return mm.hold_build()
    hold_again()
    boom = ValueError("t26 build failed")

    def bad_build(*a, **k):
        raise boom
    mm.build = bad_build
    got = None
    try:
        te.walk("r.txt")
    except ValueError as e:
        got = e
    mm.build = rb
    lt_ = open(os.path.join(dd, "drive26.log"), encoding="utf-8").read()
    check("26 C: an exception in the worker thread is raised in the main thread at the join (%r, same object %s), "
          "logged; no worker left (%s)" % (got, got is boom, dvs._defer_thread),
          got is boom and "the deferred map build raised during walk" in lt_ and dvs._defer_thread is None)
    mm.built = False
    mm.ensure()
    done = []

    def slow_build(*a, **k):
        time.sleep(0.4)
        r_ = rb(*a, **k)
        done.append(_th.current_thread().name)
        return r_
    for exc_ in (Stopped("t26 stop file"), HardStop("t26", "t26 hard stop"), KeyboardInterrupt()):
        hold_again()
        mm.build = slow_build
        exs.sleep_s, exs.raise_ = 0.05, exc_
        del done[:]
        got = None
        try:
            te.walk("r.txt")
        except BaseException as e:      # noqa
            got = e
        alive = dvs._defer_thread is not None
        mm.build = rb
        check("26 C: the step raises %s while the worker builds (0.4 s): the worker is joined before it goes on "
              "(build done in %s, worker left %s, map built %s)" % (type(exc_).__name__, done, alive, mm.built),
              got is exc_ and done == ["navdrive-deferred-build"] and not alive and mm.built)
    exs.raise_ = None
    # a short step does not start the worker: the hold stays until a long one
    hold_again()
    st0 = dvs.stats.get("deferred_builds", 0)
    started = dvs._defer_start("face")
    held_s = mm.build_held()
    te.walk("r.txt")
    check("26 C: a short step (face) leaves the hold (started %s, still held %s); a long one (walk) takes it (%d -> "
          "%d builds in the worker, held %s, built %s)" % (started, held_s, st0, dvs.stats.get("deferred_builds", 0),
                                                           mm.build_held(), mm.built),
          not started and held_s and dvs.stats.get("deferred_builds", 0) == st0 + 1 and not mm.build_held() and
          mm.built)
    # ---------------- D: the clean test ----------------
    leg_ = [{"x": 50.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]},
            {"x": 60.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
    info0 = {"rows": 10, "clean": 10, "swim": 0, "fall": 0, "stall": 0, "stepdowns": 0, "episodes": []}
    res0 = {"result": "arrived", "csv": None}
    dvs._known_before = ([], [])
    dvs._pending_mmfix = None
    out = {}
    for case, kw in (("clean end", {}), ("contact", {"res": dict(res0, contact="slide")}),
                     ("stall field", {"res": dict(res0, stall="60.0,50.0,0.0")}),
                     ("new step-down", {"info": dict(info0, stepdowns=1, episodes=[
                         {"kind": "step", "x0": 55.0, "y0": 50.0, "x1": 55.1, "y1": 50.0, "ms": 200,
                          "heading": 0.0}])}),
                     ("keylost", {"res": dict(res0, keylost="1")}), ("explore", {"mode": "explore"}),
                     ("forced", {"forced": leg_}), ("not arrived", {"r": "offroute"}),
                     ("cut not at the end", {"full": False}), ("zoom fix pending", {"pmf": True}),
                     ("deferral off", {"off": True})):
        mm.built = False
        dvs._pending_mmfix = {"target": "3", "table": True} if kw.get("pmf") else None
        dvs.cfg["deferred_ingest_enabled"] = not kw.get("off")
        rec = dvs.defer_decision(kw.get("r", "arrived"), kw.get("res", res0), kw.get("info", info0), leg_,
                                 kw.get("full", True), kw.get("forced"), kw.get("mode", "known ground"), False, leg_,
                                 set(), None, "t26", 0)
        out[case] = rec is not None and rec["kind"]
        mm.release_hold()
        mm.ensure()
    dvs.cfg["deferred_ingest_enabled"] = True
    dvs._pending_mmfix = None
    check("26 D: the clean test (only a clean end of route is held): %s" % out,
          out["clean end"] == "end" and not any(v for k, v in out.items() if k != "clean end"))
    # new minimap water near the stand point: built at once; far away: held
    wf = os.path.join(exd, "walk2_77_water.txt")
    csv77 = os.path.join(exd, "walk2_77.csv")
    _t18_csv(csv77, [(100.0, 100.0), (120.0, 100.0)])
    res_w = dict(res0, csv=csv77, waterfile=wf)
    near_far = []
    for (wx, wy) in ((60.5, 52.0), (85.0, 50.0)):       # map percent (scale 2): 4.1 yd and 50 yd from the end
        with open(wf, "w", encoding="ascii", newline="\n") as f:
            f.write("# t26\n%.1f %.1f 4.0\n" % (wx, wy))
        mm.built = False
        news_ = dvs.leg_new_water_contacts(res_w, info0, set())
        rec = dvs.defer_decision("arrived", res_w, info0, leg_, True, None, "known ground", False, leg_, set(), None,
                                 "t26", 0)
        near_far.append((len(news_), rec is not None))
        mm.release_hold()
        mm.ensure()
    check("26 D: a new minimap water cell 4 yd from the stand point: built at once (%s); 50 yd away: held (%s) "
          "(deferred_water_yd %s)" % (near_far[0], near_far[1], cfg.get("deferred_water_yd")),
          near_far[0] == (1, False) and near_far[1] == (1, True) and cfg.get("deferred_water_yd") == 25.0)
    check("26: config deferred_ingest_enabled defaults to false (round 32: the port onto round 31b is off unless "
          "switched on), steps %s" % cfg.get("deferred_ingest_steps"),
          cfg.get("deferred_ingest_enabled") is False and cfg.get("deferred_ingest_steps") ==
          ["walk", "interact", "look", "mmscan", "backoff"])
    _t32_checks(check, tmp)


def _t32_hold(dv, mm, label, k=[0]):
    """Round 32 tests: a pending hold as a clean leg leaves it (rows written, the map out of date, the build held)."""
    k[0] += 1
    mm.log_walked("exec:t32:%d" % k[0], [(5000.0 + 100.0 * k[0] + j * 0.1, 55.0 + j * 0.2, 50.0 + 0.001 * k[0],
                                          "0x20007") for j in range(10)])
    mm.built = False
    ok = mm.hold_build()
    dv._defer_rec = {"leg": 900 + k[0], "label": label, "kind": "end", "nsus": None}
    return ok


def _t32_checks(check, tmp):
    """Round 32 (the port of round 26 onto round 31b): with deferred ingest off nothing is held; a pending hold and the
    code of rounds 29-31b that reads the map: (a) a leg ending offroute after a kept leg, the round 29 settle and the
    replan; (b) a merged connector leg (round 31 B) planned; (c) the jump bend test (round 31 C, flight_ground_why);
    (d) a patrol wait (round 30); (e) the end of a target, the campaign ending with editbox_in_window (round 31 D1) or
    a hard stop."""
    def logtext(lp):
        with open(lp, encoding="utf-8") as f:
            return f.read()
    cfg = default_config()
    cfg["explore_enabled"] = False
    cfg["prefix_steps"] = ["navchar:123456", "navset:keyrunwalk:NUMMUL"]
    on = dict(cfg)
    on["deferred_ingest_enabled"] = True
    on["deferred_end_at_walk"] = False      # round 34: these checks are round 32's (the build at the next long step)
    on["lazy_build_enabled"] = False        # round 36: and not the lazy build

    def drv(name, cfg_, start, script=None):
        dd = os.path.join(tmp, "r32_" + name)
        mm = _t31_map(dd, [[(50.0, 50.0), (100.0, 50.0)]])
        ex = _Fake29(os.path.join(dd, "exec"), 9931, start, list(script or []))
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), dict(cfg_), dd)
        dv.pos = (start[0], start[1], 0.0)
        dv._defer_active = bool(dv.cfg.get("deferred_ingest_enabled", False))     # as campaign() sets it
        dv.ex = _TimedExec(ex, lambda n, r, s: None, dv)
        return mm, ex, dv, lp, dd

    # ---------------- E: off (the default): nothing is held, no worker, no new log text ----------------
    cfg_e = dict(cfg)
    cfg_e.update({"leg_seed_yd": 15.0, "leg_max_yd": 40.0})
    mE, exE, dvE, lpE, dE = drv("off", cfg_e, (52.0, 50.0))
    stE, _ = dvE.go_to((90.0, 50.0), dvE.new_budget(), "t32e", final_walk=False)
    heldE = _t32_hold(dvE, mE, "t32e")
    stE0 = dvE._defer_start("walk")
    mE.release_hold()
    ltE = logtext(lpE)
    check("32 E: deferred ingest off (default config): go_to %s in %d legs (%d with a kept plan) holds nothing (%s "
          "holds, %s worker builds), _defer_start refuses even with a hold made by hand (%s), defer_possible %s; no "
          "deferred / held / build wait text in the log" % (
              stE, dvE.stats.get("legs", 0), dvE.stats.get("kept_plan_legs", 0), dvE.stats.get("deferred_holds", 0),
              dvE.stats.get("deferred_builds", 0), stE0, dvE.defer_possible()),
          stE == "arrived" and dvE.stats.get("legs", 0) >= 2 and dvE.stats.get("kept_plan_legs", 0) >= 1 and
          not dvE.stats.get("deferred_holds") and not dvE.stats.get("deferred_builds") and not stE0 and
          not dvE.defer_possible() and heldE and "deferred" not in ltE and "held map build" not in ltE and
          "build wait" not in ltE and "clean (" not in ltE)

    # ---------------- F (a): a kept leg held, the next leg ends offroute: settle and replan on the built map --------
    on_a = dict(on)
    on_a.update({"leg_seed_yd": 15.0, "leg_max_yd": 40.0})

    def off_mid(ex, rt):
        p = rt["points"][-1]
        x_ = (rt["points"][0]["x"] + p["x"]) / 2.0
        return "offroute", x_, 50.6, {"arr_err_yd": "1.2", "cross_max_yd": "1.2"}
    mA, exA, dvA, lpA, dA = drv("a", on_a, (52.0, 50.0))
    exA.script = [lambda ex, rt: ("arrived", rt["points"][-1]["x"], rt["points"][-1]["y"], {}), off_mid]
    seenA = []
    rs_ = dvA.settle_pos

    def settle_w(res, why):
        seenA.append(("settle", mA.built, mA.build_held()))
        return rs_(res, why)
    dvA.settle_pos = settle_w
    rp_ = mA.plan

    def plan_w(*a, **k):
        seenA.append(("plan", mA.built, mA.build_held()))
        return rp_(*a, **k)
    mA.plan = plan_w
    stA, _ = dvA.go_to((90.0, 50.0), dvA.new_budget(), "t32a", final_walk=False)
    ltA = logtext(lpA)
    badA = [s_ for s_ in seenA if s_[2] or (s_[0] == "settle" and not s_[1])]
    endA = mA.build_held()
    fA = dvA.defer_force("the t32 test")
    check("32 F (a): a kept leg held (%s), the next walk2 builds it in the worker (%s) and ends offroute: the round 29 "
          "settle and every plan after it see the built map, never a held one (%d calls, bad %s); arrived %s; the "
          "end-of-route hold (%s) is built by defer_force (%s, held after %s)" % (
              "clean (the plan is kept)" in ltA, "deferred map build done during walk" in ltA, len(seenA), badA, stA,
              endA, fA, mA.build_held()),
          "clean (the plan is kept)" in ltA and "deferred map build done during walk" in ltA and
          "settle after walk2 offroute" in ltA and any(s_[0] == "settle" for s_ in seenA) and not badA and
          stA == "arrived" and not mA.build_held() and mA.built and fA == endA)

    # ---------------- F (b): a merged connector leg planned while a hold is pending ----------------
    on_b = dict(on)
    on_b.update({"leg_seed_yd": 400.0, "leg_max_yd": 400.0})
    mB, exB, dvB, lpB, dB = drv("b", on_b, (60.0, 50.45))

    def conn_stub(budget, label, goal, verified_only=False, goal_snap=3.0):
        tried = budget.setdefault("connector_tried", [])
        if len(tried) >= 3:
            return None
        tried.append(len(tried))
        return [{"x": dvB.pos[0], "y": dvB.pos[1], "mode": "walk", "flags": [], "tol": None},
                {"x": dvB.pos[0], "y": 50.0, "mode": "walk", "flags": ["narrow", "explore"], "tol": None}]
    dvB.connector_leg = conn_stub
    seenB = []
    cm_ = dvB.connector_merge

    def cm_w(*a, **k):
        seenB.append((mB.built, mB.build_held()))
        return cm_(*a, **k)
    dvB.connector_merge = cm_w
    hB = _t32_hold(dvB, mB, "t32b")
    stB, _ = dvB.go_to((90.0, 50.0), dvB.new_budget(), "t32b", final_walk=False)
    ltB = logtext(lpB)
    check("32 F (b): a hold pending (%s) when a merged connector leg is planned: the fresh plan builds first (%s); "
          "connector_merge sees the built map (%s); merged %s; the merged leg that ends the route is not held as "
          "'end' (held after %s, 'clean (end of route)' %s); %s" % (
              hB, "a fresh plan: the held map build runs now" in ltB, seenB, dvB.stats.get("connector_merged"),
              mB.build_held(), "clean (end of route)" in ltB, stB),
          hB and "a fresh plan: the held map build runs now" in ltB and seenB and
          all(b_ and not h_ for (b_, h_) in seenB) and dvB.stats.get("connector_merged") == 1 and
          not mB.build_held() and "clean (end of route)" not in ltB and stB == "arrived")

    # ---------------- F (c): the jump bend test with a hold pending ----------------
    hC = _t32_hold(dvB, mB, "t32c")
    whyC = dvB.flight_ground_why((110.0, 100.0), (114.0, 100.0))
    ltC = logtext(lpB)
    check("32 F (c): a hold pending (%s) when jump_bend_fix asks flight_ground_why: the build runs first (%s; held "
          "after %s, built %s); the straight stretch on the line is ok (%s)" % (
              hC, "the held map build runs now (the jump bend test" in ltC, mB.build_held(), mB.built, whyC),
          hC and "the held map build runs now (the jump bend test" in ltC and not mB.build_held() and mB.built and
          whyC is None)

    # ---------------- F (d): a patrol wait starts with a hold pending ----------------
    NP = "4301"
    PATH = [(75.0, 50.5), (145.0, 50.5)]

    def seen_at(nid, wx, wy):
        def f(ex):
            b = math.degrees(math.atan2(wy - ex.y * 2.0, wx - ex.x * 2.0)) % 360.0
            return "ok", {"seen": "%s:%.1f:40x12" % (nid, b)}
        return f

    def win(ex, nid, x, y, kw):
        return "window", {"stand": "%.4f,%.4f,0.0" % (ex.x, ex.y), "win": "0x1"}
    outD = []
    for steps_ in (None, ["walk", "interact"]):
        ddD = os.path.join(tmp, "r32_d%d" % len(outD))
        mD = _t30_map(ddD, {NP: [PATH]}, [(NP, "Patroller", 145.0, 52.0)])
        exD = _Fake30(os.path.join(ddD, "exec"), 9918, (50.0, 50.0), [], ia=[win],
                      looks=[seen_at(NP, 165.0, 101.0)])
        cD = dict(on)
        if steps_ is not None:
            cD["deferred_ingest_steps"] = steps_
        lpD = os.path.join(ddD, "drive.log")
        dvD = Driver(mD, exD, Log(lpD, echo=False), cD, ddD)
        dvD.pos = (50.0, 50.0, 0.0)
        dvD._defer_active = True
        dvD.ex = _TimedExec(exD, lambda n, r, s: None, dvD)
        natural = []

        def go_w(*a, **k):
            r_ = Driver.go_to(dvD_[0], *a, **k)
            if r_[0] == "arrived" and "patrol watch point" in a[2]:
                natural.append(mD_[0].build_held())
                if not mD_[0].build_held():
                    _t32_hold(dvD_[0], mD_[0], a[2])
            return r_
        dvD_, mD_ = [dvD], [mD]
        dvD.go_to = go_w
        seenD = []

        def sc_w(*a, **k):
            seenD.append((mD_[0].built, mD_[0].build_held()))
            return Driver.seen_calls(dvD_[0], *a, **k)
        dvD.seen_calls = sc_w
        tD = [r_ for r_ in read_targets(mD) if r_["npc_id"] == NP][0]
        stD = dvD.visit(tD)
        outD.append((stD[0], natural, seenD, logtext(lpD)))
    ltD0, ltD1 = outD[0][3], outD[1][3]
    check("32 F (d): a patrol wait starts with a hold pending (natural end-of-route hold %s / %s): with look in "
          "deferred_ingest_steps the first look builds it (%s); without, the build runs after the look, before the "
          "catch (%s); the catch sees the built map in both (%s, %s); caught (%s, %s)" % (
              outD[0][1], outD[1][1], "deferred map build done during look" in ltD0,
              "the held map build runs now (the patrol catch" in ltD1, outD[0][2], outD[1][2], outD[0][0], outD[1][0]),
          "deferred map build done during look" in ltD0 and "the held map build runs now (the patrol catch" in ltD1
          and "deferred map build done during look" not in ltD1 and outD[0][2] and outD[1][2] and
          all(b_ and not h_ for o_ in outD for (b_, h_) in o_[2]) and outD[0][0] == "visited" and
          outD[1][0] == "visited")

    # ---------------- F (e): the end of a target; the campaign ends with editbox_in_window or a hard stop ----------
    outE = []
    for case in ("normal", "editbox", "hard"):
        ddE = os.path.join(tmp, "r32_e_" + case)
        mEc = _t31_map(ddE, [[(50.0, 50.0), (100.0, 50.0)]])
        tr_ = dict((c_, "") for c_ in TARGET_COLS)
        tr_.update({"npc_id": "3201", "name_en": "T32", "positions": "70.00,50.50", "state": "todo",
                    "attempts": "0", "visits": "0"})
        write_targets(mEc, [tr_])
        exEc = _Fake31(os.path.join(ddE, "exec"), 9931, (60.0, 50.0), [])
        lpEc = os.path.join(ddE, "drive.log")
        dvEc = Driver(mEc, exEc, Log(lpEc, echo=False), dict(on), ddE)
        dvEc.pos = (60.0, 50.0, 0.0)
        nw0 = len(navmap.read_tsv(mEc.path("walked.tsv")))

        def vis(t, case=case, dv_=dvEc, m_=mEc):
            _t32_hold(dv_, m_, "npc %s" % t["npc_id"])
            if case == "editbox":
                raise EditboxInWindow(t["npc_id"], {"result": "chatfocus", "line": "face2 result=chatfocus"},
                                      {"ok": True, "npc": t["npc_id"], "itype": "5"}, "face2 at the stand point")
            if case == "hard":
                raise HardStop("t32", "t32 hard stop with a hold pending")
            return "visited", "window", ""
        dvEc._visit = vis
        dvEc.campaign(limit=1)
        ltEc = logtext(lpEc)
        nw1 = len(navmap.read_tsv(mEc.path("walked.tsv")))
        held_after = mEc.build_held()
        built_after = mEc.built
        mEc.ensure()
        fr_ = navmap.NavMap(9931, mapdir=ddE, scale=(2.0, 2.0))
        fr_.build_cache_enabled = False
        fr_.build()
        outE.append((case, held_after, built_after, nw1 - nw0, _t19_same_build(mEc, fr_), ltEc))
    eN, eE, eH = outE
    check("32 F (e): a hold pending at the end of a target that returned: built there (%s; held after the campaign %s, "
          "built %s, nothing left for the campaign's end %s; same as a build from scratch %s)" % (
              "the held map build runs now (the end of the target" in eN[5], eN[1], eN[2],
              "left to the next command" not in eN[5], eN[4] or "yes"),
          "the held map build runs now (the end of the target" in eN[5] and not eN[1] and eN[2] and
          "left to the next command" not in eN[5] and not eN[4])
    check("32 F (e): the campaign ends with editbox_in_window / a hard stop while a build is held: released at the "
          "campaign's end, not built (%s / %s; held after %s / %s, built %s / %s), the leg's rows are in the files "
          "(%d / %d walked rows) and the next ensure() builds exactly what a build from scratch gives (%s / %s); "
          "stop words logged (%s, %s)" % (
              "left to the next command" in eE[5], "left to the next command" in eH[5], eE[1], eH[1], eE[2], eH[2],
              eE[3], eH[3], eE[4] or "same", eH[4] or "same", "campaign ends: editbox_in_window" in eE[5],
              "HARD STOP (t32)" in eH[5]),
          all("left to the next command" in e_[5] and not e_[1] and not e_[2] and e_[3] == 10 and not e_[4]
              for e_ in (eE, eH)) and "campaign ends: editbox_in_window" in eE[5] and "HARD STOP (t32)" in eH[5] and
          "the held map build runs now" not in eE[5] and "the held map build runs now" not in eH[5])


def run_tests_25(check, tmp):
    """Round 25: the walk again along the middle clean pass after a stall on proven ground (no closed place, no stall
    row); the connector to a node on the near side of a closed place; the tightened ledge evidence (FALLING with
    motion; a jamb is not a ledge)."""
    cfg = default_config()
    cfg["explore_enabled"] = False

    # ---------------- proven_passes ----------------
    east = [[(100.0, 100.0 + dy), (180.0, 100.0 + dy)] for dy in (-0.3, -0.1, 0.1, 0.25)]
    d0 = os.path.join(tmp, "r25_pp")
    m0 = _t25_map(d0, east + [[(180.0, 101.0), (100.0, 101.0)], [(100.0, 99.0), (140.5, 99.0)]])
    pp = m0.proven_passes(140.0, 100.0, 0.0)
    med, mid = m0.proven_median(pp)
    pw = m0.proven_passes(140.0, 100.0, 180.0)
    p3 = m0.proven_passes(140.0, 100.0, 0.0, before_t=1000.0 + 3 * 10.0 + 25.0)
    check("25 pp: clean passes across the line square to east within 1 yd: the 4 eastward legs (lat %s; + = right = "
          "south), not the westward one (westward query %d), not the one that ends 0.5 yd past (it went on less "
          "than 1.5 yd); median %+.2f, middle pass at %+.2f; before_t keeps the first ones (%d)" % (
              ["%+.2f" % e["lat"] for e in pp], len(pw), med if med is not None else 0.0,
              mid["lat"] if mid else 0.0, len(p3)),
          [round(e["lat"], 2) for e in pp] == [-0.3, -0.1, 0.1, 0.25] and len(pw) == 1 and abs(med) < 1e-9 and
          abs(mid["lat"] - (-0.1)) < 1e-9 and len(p3) == 2)
    tr, pace = m0.proven_track(mid, 6.0, 6.0)
    trl = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(tr, tr[1:]))
    check("25 pp: the middle pass's track 6 yd before to 6 yd after its crossing (%.2f yd long, x %.2f..%.2f, on y "
          "%.2f), pace %.1f yd/s (run)" % (trl, tr[0][0], tr[-1][0], tr[0][1], pace or 0.0),
          abs(trl - 12.0) < 0.05 and abs(tr[0][0] - 134.0) < 0.05 and abs(tr[-1][0] - 146.0) < 0.05 and
          all(abs(q[1] - 99.9) < 0.01 for q in tr) and pace is not None and abs(pace - 7.0) < 0.3)

    # ---------------- 3: the proven retry with the scripted executor ----------------
    # a corridor east (4 clean passes round y 100) with a way round (y 120, both ways); the stall at x 139.8
    def corr_map(name, passes=None, seed=False):
        d_ = os.path.join(tmp, "r25_%s" % name)
        loop = [[(100.0, 100.0), (100.0, 120.0), (180.0, 120.0), (180.0, 100.0)],
                [(180.0, 100.0), (180.0, 120.0), (100.0, 120.0), (100.0, 100.0)]]
        if seed:
            return _t25_map(d_, [], seed_passes=(passes or east) + loop), d_
        return _t25_map(d_, (east if passes is None else passes) + loop), d_

    def stall_at(x, y=100.0, **kw):
        def f(ex, rt):
            p = os.path.join(ex.outdir, "s25_%d.csv" % len(ex.walks))
            _t25_run_csv(p, 125.0 if x > 128.0 else x - 3.0, x, y, stand_ms=kw.get("stand_ms", 600),
                         falling_stand=kw.get("falling", False))
            return "stall", x / 2, y / 2, {"stall": "%.4f,%.4f,0.0" % (x / 2, y / 2), "contact": "block", "csv": p}
        return f

    def arrive(ex, rt):
        p = rt["points"][-1]
        return "arrived", p["x"], p["y"], {}

    def drive(name, script, m_, d_, cfg_over=None, goal=(160.0 / 2, 50.0)):
        ex_ = _Fake22(os.path.join(d_, "x_%s" % name), 9925, (125.0 / 2, 50.0), script)
        dv_ = Driver(m_, ex_, Log(os.path.join(d_, "%s.log" % name), echo=False),
                     dict(cfg, detours_enabled=False, jump_retry_enabled=False, **(cfg_over or {})), d_)
        dv_.pos = (125.0 / 2, 50.0, 0.0)
        st_, in_ = dv_.go_to(goal, dv_.new_budget(), "t25", final_walk=False)
        return st_, in_, ex_, dv_, open(os.path.join(d_, "%s.log" % name), encoding="utf-8").read()
    m3, d3 = corr_map("proven_ok")
    st3, in3, ex3, dv3, l3 = drive("ok", [stall_at(139.8), arrive], m3, d3)
    w3 = ex3.walks[1] if len(ex3.walks) > 1 else []
    on3 = all(abs(q["y"] * 2 - 99.9) < 0.02 for q in w3[1:])
    xs3 = [q["x"] * 2 for q in w3[1:]]
    check("25 3: a stall on VERIFIED ground that 4 earlier legs passed clean eastwards: no closed place (%d), no stall "
          "row (%d), one back-off of 2 yd (%d, now x %.1f), the next leg walks the middle pass (y 99.9: %s, x %.1f.."
          "%.1f, %d points, mode %s), stats proven_retry %s / ok %s, then the plan goes on and arrives (%s)" % (
              len(navmap.read_tsv(m3.path("closed_places.tsv"))), len(navmap.read_tsv(m3.path("stalls.tsv"))),
              ex3.backoffs, 2 * 137.8 / 2, on3, min(xs3 or [0.0]), max(xs3 or [0.0]), len(w3),
              w3[1]["mode"] if len(w3) > 1 else "-", dv3.stats.get("proven_retry"), dv3.stats.get("proven_retry_ok"),
              st3),
          not navmap.read_tsv(m3.path("closed_places.tsv")) and not navmap.read_tsv(m3.path("stalls.tsv")) and
          ex3.backoffs == 1 and on3 and len(w3) >= 3 and min(xs3) > 138.0 and abs(max(xs3) - 145.8) < 0.1 and
          all(q["mode"] == "run" for q in w3[1:]) and dv3.stats.get("proven_retry") == 1 and
          dv3.stats.get("proven_retry_ok") == 1 and st3 == "arrived" and "passed clean in this direction" in l3 and
          "proven retry passed the place" in l3 and len(ex3.walks) == 3 and
          max(q["y"] * 2 for w_ in ex3.walks for q in w_) < 105.0)
    lr3 = [r_ for r_ in navmap.read_tsv(m3.path("legs.tsv"))]
    check("25 3: legs.tsv: the stalled leg, then mode 'proven retry' arrived, then the plan (%s)" % (
        [(r_["mode"], r_["result"]) for r_ in lr3]),
        [(r_["mode"], r_["result"]) for r_ in lr3][:2] == [("known ground", "stall"), ("proven retry", "arrived")])
    # the walk again stalls within 1 yd too: today's handling (closed place, the way round)
    m4, d4 = corr_map("proven_fail")
    st4, in4, ex4, dv4, l4 = drive("fail", [stall_at(139.8), stall_at(139.9)], m4, d4)
    cp4 = navmap.read_tsv(m4.path("closed_places.tsv"))
    sr4 = navmap.read_tsv(m4.path("stalls.tsv"))
    check("25 3: the walk again stalls 0.1 yd from the first stall: handled as before: one closed place (%d), one "
          "stall row (the second stall: %d), the way round (max y %.1f), arrived (%s); stats %s / %s" % (
              len(cp4), len(sr4), max(q["y"] * 2 for w_ in ex4.walks[2:] for q in w_) if len(ex4.walks) > 2 else 0.0,
              st4, dv4.stats.get("proven_retry"), dv4.stats.get("proven_retry_ok")),
          len(cp4) == 1 and len(sr4) == 1 and len(ex4.walks) >= 3 and
          max(q["y"] * 2 for w_ in ex4.walks[2:] for q in w_) > 115.0 and st4 == "arrived" and
          dv4.stats.get("proven_retry") == 1 and not dv4.stats.get("proven_retry_ok") and
          "proven retry stalled too" in l4)
    # not proven: 2 passes only, seed ground, passes the other way
    for nm_, ps_, sd_ in (("two", east[:2], False), ("seed", None, True),
                          ("west", [east[1]] + [[(180.0, 100.0 + dy), (100.0, 100.0 + dy)] for dy in (-0.3, 0.1, 0.25)],
                           False)):
        m5, d5 = corr_map("not_%s" % nm_, ps_, seed=sd_)
        st5, in5, ex5, dv5, l5 = drive(nm_, [stall_at(139.8)], m5, d5)
        check("25 3: %s: no proven retry, today's handling at once (closed places %d, stall rows %d, stat %s, %s)" % (
            {"two": "2 earlier clean passes only", "seed": "recorded seed ground (not VERIFIED)",
             "west": "1 clean pass eastwards, 3 the other way"}[nm_],
            len(navmap.read_tsv(m5.path("closed_places.tsv"))), len(navmap.read_tsv(m5.path("stalls.tsv"))),
            dv5.stats.get("proven_retry"), st5),
            len(navmap.read_tsv(m5.path("closed_places.tsv"))) == 1 and
            len(navmap.read_tsv(m5.path("stalls.tsv"))) == 1 and not dv5.stats.get("proven_retry"))
    m6, d6 = corr_map("proven_off")
    st6, in6, ex6, dv6, l6 = drive("off", [stall_at(139.8)], m6, d6, cfg_over={"proven_retry_enabled": False})
    check("25 3: proven_retry_enabled false: today's handling (closed places %d)" % len(
        navmap.read_tsv(m6.path("closed_places.tsv"))),
        len(navmap.read_tsv(m6.path("closed_places.tsv"))) == 1 and not dv6.stats.get("proven_retry"))
    # a ledge stall (FALLING while moving) on proven ground: the ledge jump first; it fails: then the proven retry
    m7, d7 = corr_map("proven_ledge")

    def ledge_stall(ex, rt):
        p = os.path.join(ex.outdir, "l25_%d.csv" % len(ex.walks))
        _t18_csv(p, [(125.0, 100.0), (139.8, 100.0)], falling_rows=(39, 40, 41))
        return "stall", 139.8 / 2, 50.0, {"stall": "%.4f,%.4f,0.0" % (139.8 / 2, 50.0), "contact": "slide", "csv": p}
    st7, in7, ex7, dv7, l7 = drive("ledge", [ledge_stall, ledge_stall, arrive], m7, d7)
    lr7 = [(r_["mode"], r_["result"]) for r_ in navmap.read_tsv(m7.path("legs.tsv"))]
    check("25 3: a ledge stall on proven ground: the ledge jump first (stat %s), it does not get over, then the proven "
          "retry (stat %s / ok %s) passes; no closed place (%d), legs %s, %s" % (
              dv7.stats.get("ledge_jump_tried"), dv7.stats.get("proven_retry"), dv7.stats.get("proven_retry_ok"),
              len(navmap.read_tsv(m7.path("closed_places.tsv"))), lr7[:3], st7),
          dv7.stats.get("ledge_jump_tried") == 1 and dv7.stats.get("proven_retry") == 1 and
          dv7.stats.get("proven_retry_ok") == 1 and not navmap.read_tsv(m7.path("closed_places.tsv")) and
          lr7[:3] == [("known ground", "stall"), ("jump retry", "stall"), ("proven retry", "arrived")] and
          st7 == "arrived")

    # ---------------- 4: the connector to a node on the near side of a closed place ----------------
    # c20 05:41 in small: a closed place eastwards at x 140 on the line y 100; the character backed off and stands
    # 0.6 yd beside the line, 0.6 yd before the closed point (off the graph); the goal lies back west
    d8 = os.path.join(tmp, "r25_conn")
    m8 = _t25_map(d8, [[(100.0, 100.0), (180.0, 100.0)], [(180.0, 100.0), (100.0, 100.0)]])
    navmap.append_tsv(m8.path("closed_places.tsv"), ["t", "x", "y", "heading", "kind", "src", "note"],
                      [["1000.000", "%.4f" % (140.0 / 2), "%.4f" % (100.0 / 2), "0.0", "stall ground=VERIFIED",
                        "t25", "t25"]])
    m8.built = False
    m8.ensure()
    ex8 = _Fake22(os.path.join(d8, "x"), 9925, (139.4 / 2, 100.6 / 2), [])
    dv8 = Driver(m8, ex8, Log(os.path.join(d8, "conn.log"), echo=False), dict(cfg), d8)
    dv8.pos = (139.4 / 2, 100.6 / 2, 0.0)
    old8 = m8.line_blocked(139.4, 100.6, 139.0, 100.0, 1.0)
    dc8 = dv8.direct_connector((110.0 / 2, 50.0), False, 3.0, [])
    l8 = open(os.path.join(d8, "conn.log"), encoding="utf-8").read()
    ahead8 = m8.line_blocked(139.4, 100.6, 141.0, 100.0, 1.0, near_side_ok=True)
    back8 = m8.line_blocked(141.0, 100.6, 139.0, 100.0, 1.0, near_side_ok=True)
    check("25 4: the straight hop back to the line next to the closed place: refused before (%s); now the node "
          "behind (x %.1f, %.2f yd) is taken (the place blocks one direction, the node lies on its near side), log "
          "line, stat %s; a node beyond the closed point is still refused (%s); a hop from beyond the place back to "
          "the near side (against the closed direction) is not refused for it (%s)" % (
              old8, m8.gx[dc8[0]] if dc8 else -1.0, dc8[1] if dc8 else -1.0, dv8.stats.get("connector_near_side"),
              ahead8, back8),
          old8 is not None and old8.startswith("closed place") and dc8 is not None and m8.gx[dc8[0]] <= 140.0 and
          "near side of the closed place" in l8 and dv8.stats.get("connector_near_side") == 1 and
          ahead8 is not None and ahead8.startswith("closed place") and back8 is None)

    # ---------------- 5: the ledge evidence ----------------
    # the doorway of 2026-11-18 in small: a step on record 0.7 yd ahead (the sill), the character stood at the
    # jamb: the reflex jump's FALLING without motion; the clean passes went by 0.19 yd to the left (north)
    def ev(name, passes, csv_kw, steps=((140.4, 100.0, 140.5, 100.0, "step"),), res_over=None):
        d_ = os.path.join(tmp, "r25_ev_%s" % name)
        m_ = _t25_map(d_, passes, stepdowns=steps)
        dv_ = Driver(m_, _Fake16(os.path.join(d_, "x"), 9925, (139.8 / 2, 50.0), []),
                     Log(os.path.join(d_, "ev.log"), echo=False), dict(cfg), d_)
        dv_.pos = (139.8 / 2, 50.0, 0.0)
        csv_ = _t25_run_csv(os.path.join(d_, "s.csv"), 130.0, 139.8, 100.0, **csv_kw)
        res_ = {"result": "stall", "stall": "%.4f,%.4f,0.0" % (139.8 / 2, 50.0), "contact": "block", "csv": csv_}
        res_.update(res_over or {})
        leg_ = [{"x": 125.0 / 2, "y": 50.0, "mode": "walk", "flags": []},
                {"x": 160.0 / 2, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
        rows_ = navmap.read_exec_csv(csv_)
        e_ = dv_.ledge_eval(res_, leg_, {"jumps": 0}, "VERIFIED", {"episodes": navmap.detect_stepdowns(m_, rows_)[0]})
        dec_ = dv_.ledge_jump_decision(res_, leg_, {"jumps": 0}, "VERIFIED",
                                       {"episodes": navmap.detect_stepdowns(m_, rows_)[0]}, "t25")
        lp_ = os.path.join(d_, "ev.log")
        return e_, dec_, dv_, open(lp_, encoding="utf-8").read() if os.path.exists(lp_) else ""
    left = [[(100.0, 100.0 - dy), (180.0, 100.0 - dy)] for dy in (0.15, 0.19, 0.25)]
    centre = [[(100.0, 100.0 + dy), (180.0, 100.0 + dy)] for dy in (-0.1, 0.0, 0.1)]
    eA, dA, vA, lA = ev("door", left, {"stand_ms": 1000, "falling_stand": True, "jump": True})
    check("25 5: the doorway: FALLING only while standing (the reflex jump), a step on record 0.6 yd ahead, the clean "
          "passes 0.19 yd to the left: evidence '%s' but a jamb (%s): no ledge jump (%s), log line, stat %s" % (
              eA["why"] if eA else None, (eA or {}).get("jamb"), dA, vA.stats.get("ledge_jamb")),
          eA is not None and eA["jamb"] and "unchanged facing" in eA["jamb"] and dA is None and
          "a jamb, not a ledge" in lA and vA.stats.get("ledge_jamb") == 1 and eA["rec"] is None)
    eB, dB, vB, lB = ev("centre", centre, {"stand_ms": 1000, "falling_stand": True, "jump": True})
    check("25 5: the same with the clean passes centred on the stall: no jamb, the ledge jump (%s, %s)" % (
        eB["why"] if eB else None, dB is not None), eB is not None and not eB["jamb"] and dB is not None)
    eC, dC, vC, lC = ev("nostep", left, {"stand_ms": 1000, "falling_stand": True, "jump": True}, steps=())
    check("25 5: FALLING while standing still and no step / drop on record: no ledge evidence at all (%s; round 22 "
          "took it)" % (eC,), eC is None and dC is None)
    eD, dD, vD, lD = ev("cross", centre, {"stand_ms": 0, "cross_end": 0.35})
    check("25 5: a step on record and the cross-track error growing 0.02 -> 0.35 yd in the last second: a jamb (%s)" % (
        (eD or {}).get("jamb"),), eD is not None and eD["jamb"] and "cross-track" in eD["jamb"] and dD is None)
    eE, dE, vE, lE = ev("moving", left, {"stand_ms": 0, "cross_end": 0.35}, steps=(),
                        res_over={"csv": None})
    # FALLING while moving: the round 22 test csv (rows 39-41 of a run at 7 yd/s)
    dE_ = os.path.join(tmp, "r25_ev_moving")
    csvE = os.path.join(dE_, "fall.csv")
    _t18_csv(csvE, [(125.0, 100.0), (139.8, 100.0)], falling_rows=(39, 40, 41))
    resE = {"result": "stall", "stall": "%.4f,%.4f,0.0" % (139.8 / 2, 50.0), "contact": "slide", "csv": csvE}
    legE = [{"x": 125.0 / 2, "y": 50.0, "mode": "walk", "flags": []},
            {"x": 160.0 / 2, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
    eE = vE.ledge_eval(resE, legE, {"jumps": 0}, "VERIFIED", {})
    check("25 5: FALLING while moving (0.35 yd per row) with the passes to one side: the ledge evidence stands, no "
          "jamb test (%s, jamb %s, jump %s)" % (eE["why"] if eE else None, (eE or {}).get("jamb"),
                                           (eE or {}).get("rec") is not None),
          eE is not None and "moving" in eE["why"] and not eE["jamb"] and eE["rec"] is not None)
    check("25 config: defaults %s" % dict((k_, cfg[k_]) for k_ in (
        "proven_retry_enabled", "proven_retry_min_passes", "proven_retry_r_yd", "proven_retry_back_yd",
        "proven_retry_window_yd", "jamb_median_yd")),
        cfg["proven_retry_enabled"] is True and cfg["proven_retry_min_passes"] == 3 and
        cfg["proven_retry_r_yd"] == 1.0 and cfg["proven_retry_back_yd"] == 2.0 and
        cfg["proven_retry_window_yd"] == 6.0 and cfg["jamb_median_yd"] == 0.15)

    # ---------------- 2: the route along the middle of the passes ----------------
    d9 = os.path.join(tmp, "r25_centre")
    m9 = _t25_map(d9, east)
    a9, b9 = (105.0 / 2, 99.7 / 2), (175.0 / 2, 99.7 / 2)
    m9.centre_enabled = False
    P9o = m9.plan(a9, b9, explore=False, final_walk=False)
    m9.centre_enabled = True
    P9 = m9.plan(a9, b9, explore=False, final_walk=False)
    mid9 = [q["y"] * 2 for q in P9.points[1:-1]]
    check("25 2: four clean passes side by side (y 99.7 .. 100.25): the route runs along their median y 100.0 (%s; "
          "%s points moved), not along the one it starts on (without the centring: %s)" % (
              ["%.2f" % v for v in mid9], getattr(P9, "centred", 0), ["%.2f" % (q["y"] * 2) for q in P9o.points]),
          P9.ok and mid9 and all(abs(v - 100.0) < 0.01 for v in mid9) and getattr(P9, "centred", 0) > 0 and
          all(abs(q["y"] * 2 - 99.7) < 0.01 for q in P9o.points))
    m10 = _t25_map(os.path.join(tmp, "r25_centre2"), east[:2] + [[(180.0, 100.6), (100.0, 100.6)]] * 2)
    m10.centre_enabled = False
    P10o = m10.plan(a9, b9, explore=False, final_walk=False)
    m10.centre_enabled = True
    P10 = m10.plan(a9, b9, explore=False, final_walk=False)
    check("25 2: two passes eastwards (and two the other way): first-walk rule, the plan is unchanged (%s)" % (
        _t18_same_path(m10, P10o.points, P10.points),),
        _t18_same_path(m10, P10o.points, P10.points) == "same" and not getattr(P10, "centred", 0))
    _t25_replay(check, tmp)


def _t24_pieces_ref(m, nodes):
    """Round 24 test reference: level_pieces as round 23 computed it (every representative searched to the fixed
    limit LEVEL_K x 20 + LEVEL_ADD)."""
    pieces, reps = [], []
    for i in nodes:
        hit = None
        for k, (rep, dist) in enumerate(reps):
            d = math.hypot(m.gx[i] - m.gx[rep], m.gy[i] - m.gy[rep])
            g = dist.get(i)
            if g is not None and g <= navmap.LEVEL_K * d + navmap.LEVEL_ADD:
                hit = k
                break
        if hit is None:
            reps.append((i, m.graph_dist_from({i: 0.0}, navmap.LEVEL_K * 20.0 + navmap.LEVEL_ADD)))
            pieces.append([i])
        else:
            pieces[hit].append(i)
    return pieces


def _t24_answers(m, drv, pts):
    """The level answers at stand points pts [(stand (x, y), listed (x, y))]: level_check, level_restricts (indoors
    unknown), level_pieces of the nodes 1.5-8 yd from the listed position, level_start, reachable_nodes size."""
    out = []
    for (s, a) in pts:
        lv = m.level_check(s[0], s[1], listed=a)
        rs, lv2 = drv.level_restricts(s[0], s[1], listed=a)
        wx, wy = m.to_yd(a[0], a[1])
        nodes = [nd for dd, nd in m.nodes_near(wx, wy, 8.0) if dd >= 1.5 and m.gadj[nd]]
        pcs = m.level_pieces(nodes)
        sx, sy = m.to_yd(s[0], s[1])
        sel, why = m.level_start(sx, sy, indoors=True)
        out.append((sorted(lv.items(), key=lambda kv: kv[0]), rs, sorted(lv2.items(), key=lambda kv: kv[0]),
                    pcs, (None if sel is None else [i for _d, i in sel]), why, len(m.reachable_nodes(s))))
    return out


def run_tests_24(check, tmp):
    """Round 24: the level-test rows kept across incremental builds (same answers as rows computed afresh, on the real
    data copy after a stored leg), the bounded searches of level_pieces, the answer memos; the walk back out of a field
    made on known ground; the fall limit from the step-downs on record; the recorded approach not forced next to the
    spot."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    # ---------------- A: level rows across an incremental build, real data copy ----------------
    d = os.path.join(tmp, "r24_lvl", "1453")
    m = test_map_copy(d)
    m.build_cache_enabled = True
    m.build()
    drv = Driver(m, None, Log(os.path.join(tmp, "r24a.log"), echo=False), dict(cfg), tmp)
    logs = os.path.join(os.path.dirname(navmap.HERE), "logs", "nav2")
    legs_ = [r for r in navmap.read_tsv(m.path("legs.tsv")) if r.get("result") == "arrived" and
             "log=" in (r.get("line") or "")]
    leg_ = None
    for r in reversed(legs_):
        res_ = navmap.parse_result_line(r["line"])
        p_ = os.path.join(logs, os.path.basename((res_.get("log") or "").replace("\\", "/")))
        if os.path.isfile(p_) and ffloat(r.get("walked_yd"), 0.0) >= 60.0:
            res_["csv"] = p_
            leg_ = (r, res_, p_)
            break
    spots = navmap.load_spots(m)
    rows_ = dict((t["npc_id"], t) for t in read_targets(m))
    end_ = split_nums(leg_[0]["pos"], 2) if leg_ else [64.12, 80.49]
    cand = []
    for nid, lst in spots.items():
        t = rows_.get(nid)
        if t is None or not lst or not target_positions(t):
            continue
        s0 = lst[0]
        cand.append((m.yd_dist(s0["x"], s0["y"], end_[0], end_[1]), (s0["x"], s0["y"]), target_positions(t)[0]))
    cand.sort()
    # the 25 stand points nearest to where the stored leg ends (where its new nodes change the rows) and every
    # fourth of the rest
    pts = [(c[1], c[2]) for c in cand[:25]] + [(c[1], c[2]) for c in cand[25::4]]
    pts.append(((end_[0], end_[1]), cand[0][2]))
    a0 = _t24_answers(m, drv, pts)
    if leg_:
        navmap.ingest_walk(m, leg_[1], leg_[2], "exec:t24:1")
        what = "stored leg %s (%s yd) ingested" % (os.path.basename(leg_[2]), leg_[0]["walked_yd"])
    else:
        w = navmap.read_tsv(m.path("walked.tsv"))[-400:]
        m.log_walked("exec:t24:1", [(float(r["t"]) + 1e5, float(r["x"]) + 0.02, float(r["y"]), r.get("flags", ""))
                                    for r in w])
        what = "400 walked rows copied (no stored leg csv found)"
    t0 = time.time()
    m.build()
    t_b = time.time() - t0
    car = dict(getattr(m, "lad_carried", None) or {})
    t0 = time.time()
    a1 = _t24_answers(m, drv, pts)
    t_carried = time.time() - t0
    m._lad_memo = None
    m._lvc_memo = None
    m._reach_memo = None
    t0 = time.time()
    a2 = _t24_answers(m, drv, pts)
    t_fresh = time.time() - t0
    nd_ = sum(1 for x_, y_ in zip(a1, a2) if x_ != y_)
    check("24: %s, incremental build %.1f s (%s): rows kept %s of %s, hop lists kept %s of %s (dirty cells %s, changed "
          "nodes %s); level answers at %d real stand points with kept rows = with rows computed afresh (%d differ; "
          "%.2f s vs %.2f s)" % (what, t_b, m.build_info.get("graph_build"), car.get("rows"), car.get("rows_before"),
                                 car.get("hops"), car.get("hops_before"), car.get("dirty_cells"),
                                 car.get("changed_nodes"), len(pts), nd_, t_carried, t_fresh),
          len(pts) >= 40 and nd_ == 0 and m.build_info.get("graph_build") == "incremental" and
          0 < car.get("rows", 0) < car.get("rows_before", 0))
    nch = sum(1 for x_, y_ in zip(a0, a2) if x_ != y_)
    print("INFO 24: %d of %d stand points have other answers after the leg (the reachable node count included)" % (
        nch, len(pts)))
    # rows on demand (kept or fresh) = the whole-map level adjacency, for a sample and every kept row near the leg
    full_l = m._level_adj()
    m._lad_memo = None
    a1b = _t24_answers(m, drv, pts[:3])
    del a1b
    nb = sum(1 for i in range(0, len(m.gx), 11) if sorted(full_l[i]) != sorted(m._lad_row(i)))
    check("24: level-test rows = the whole-map level adjacency (%d of every 11th of %d rows differ)" % (nb, len(m.gx)),
          nb == 0)
    del full_l
    # the bounded level_pieces = round 23's fixed limit
    npc_ = 0
    for (s, a) in pts:
        wx, wy = m.to_yd(a[0], a[1])
        nodes = [nd for dd, nd in m.nodes_near(wx, wy, 8.0) if dd >= 1.5 and m.gadj[nd]]
        if m.level_pieces(nodes) != _t24_pieces_ref(m, nodes):
            npc_ += 1
    check("24: level_pieces with the search bounded by the farthest later node = the fixed 50 yd search of round 23 "
          "(%d of %d differ)" % (npc_, len(pts)), npc_ == 0)
    # the level_check memo: a second call is a copy (a caller's change does not reach the memo)
    s_, a_ = pts[0]
    lv1 = m.level_check(s_[0], s_[1], listed=a_)
    lv1["indoors"] = "changed by a caller"
    lv1["far_groups"].append("x")
    lv2 = m.level_check(s_[0], s_[1], listed=a_)
    check("24: level_check memo returns copies (%s)" % sorted(lv2.keys()),
          "indoors" not in lv2 and "x" not in lv2["far_groups"])
    # timing after a second stored leg near the first (what the driver pays before interact2 after a leg)
    del m, drv
    shutil_ = __import__("shutil")
    shutil_.rmtree(os.path.dirname(d), ignore_errors=True)
    # ---------------- B: the walk back out of a field made on known ground ----------------
    dd = os.path.join(tmp, "r24_field")
    lineL = [(float(x), 0.0) for x in range(0, 81)]
    mm = _t18_map(dd, [lineL])
    exd = os.path.join(tmp, "r24_field_exec")

    def field_case(track, pos, script=()):
        mm.shapes = None
        navmap.write_tsv(mm.path("nogo.tsv"), ["kind", "coords", "reason"], [])
        mm.built = False
        mm.ensure()
        ex = _Fake16(exd, 9918, pos, list(script))
        dv = Driver(mm, ex, Log(os.path.join(dd, "drive.log"), echo=False), dict(cfg), dd)
        dv.pos = (pos[0], pos[1], 0.0)
        dv.leg_no = 2
        dv._cur_budget = {"track": list(track), "explore": {}}
        dv._touches = [{"x": 15.0, "y": 0.0, "kind": "stall", "t": ex.clock(), "leg": 1, "label": "t24"}]
        res = {"result": "stall", "stall": "%.4f,%.4f,90.0" % pos, "pos": "%.4f,%.4f" % pos, "facing": "90.0"}
        try:
            made = dv.check_fields(res, "npc 9 t24")
            return dv, ex, made, None
        except HardStop as e:
            return dv, ex, None, e
    # forward along the line to the first touch (15.0, 0), backed off 1.5 yd (not in the track), a side step to the
    # second touch (14.3, 0.4) (map units; 2 yd each)
    fwd = [(5.0 + 0.1 * k, 0.0) for k in range(101)]
    side = [(14.25 + 0.01 * k, 0.08 * k) for k in range(6)]
    dv, ex, made, err = field_case(fwd + side, (14.3, 0.4))
    wk = ex.walks[-1] if ex.walks else []
    cxy = (made or {}).get("x"), (made or {}).get("y")
    far_ = made is not None and mm.yd_dist(wk[-1]["x"], wk[-1]["y"], made["x"], made["y"]) if wk else 0.0
    exc = max([q["x"] for q in wk[1:]] or [0.0])
    check("24: inside a field made on known ground: walked back along the own track (%s) to %.1f yd from the centre "
          "(r %.1f + 1 needed), walk only, no explore flag (%s), the back-off loop cut (farthest point east %.2f, the "
          "first touch at 15.00): %s" % (
              err, far_ or 0.0, (made or {}).get("r", 0.0), sorted(set(q["mode"] for q in wk)), exc,
              (made or {}).get("track_back")),
          err is None and made is not None and made.get("walked_back") and made.get("track_back") and
          far_ >= made["r"] + 1.0 and all(q["mode"] == "walk" and "explore" not in q.get("flags", []) for q in wk) and
          exc <= 14.31 and dv.pos[0] < 14.0)
    dv, ex, made, err = field_case(side, (14.3, 0.4))
    check("24: ... no track that leads r + 1 yd out: hard stop obstacle_field (%s), nothing walked (%d)" % (
        err and err.result, len(ex.walks)), err is not None and err.result == "obstacle_field" and not ex.walks)

    def stall_back(ex_, rt):
        p = rt["points"][1]
        return "stall", p["x"], p["y"], {"stall": "%.4f,%.4f,180.0" % (p["x"], p["y"])}
    dv, ex, made, err = field_case(fwd + side, (14.3, 0.4), [stall_back])
    check("24: ... the walk back itself stalls: hard stop obstacle_field (%s)" % (err and err.message[:90]),
          err is not None and err.result == "obstacle_field" and "walk back" in err.message)
    # visit: the reason ends the target failed (no other stand point is tried)
    dv2 = Driver(mm, _Fake16(exd, 9918, (5.0, 0.0), []), Log(os.path.join(dd, "drive2.log"), echo=False),
                 dict(cfg), dd)
    dv2.pos = (5.0, 0.0, 0.0)
    gcalls = []

    def fake_go(goal, budget, label, **kw):
        gcalls.append(goal)
        return "failed", "obstacle_field: field 14.6500,0.2000 r 4.0 found round the character (t24); walked back"
    dv2.go_to = fake_go
    dv2.choose_goal = lambda alt, spots: ((20.0, 0.0), "walked line 2.0 yd from the estimated NPC position", 0.5)
    tq = {"npc_id": "924", "name_en": "T24", "positions": "21.0000,0.0000", "state": "todo", "attempts": "0",
          "roles": "", "stand": ""}
    st_ = dv2.visit(tq)
    check("24: visit: go_to ended on the field walk back -> target failed, last obstacle_field, the reason names the "
          "field, one go_to (%s, %d)" % (st_, len(gcalls)),
          st_[0] == "failed" and st_[1] == "obstacle_field" and "field 14.6500,0.2000" in st_[2] and len(gcalls) == 1)
    # ---------------- C: the fall limit from the step-downs on record ----------------
    dc = os.path.join(tmp, "r24_fall")
    mf = _t18_map(dc, [[(float(x), 0.0) for x in range(0, 121)]])
    navmap.write_tsv(mf.path("stepdown.tsv"), ["t", "x0", "y0", "x1", "y1", "ms", "heading", "src", "kind",
                                                "longest_ms"],
                     [["1000.0", "30.0000", "0.0000", "30.2000", "0.0000", "1530", "0.0", "exec:t24:1", "stairs",
                       "800"],
                      ["1000.0", "30.5000", "0.3000", "30.7000", "0.3000", "300", "0.0", "exec:t24:2", "drop", ""],
                      ["1000.0", "40.0000", "0.0000", "39.8000", "0.0000", "1000", "180.0", "exec:t24:3", "stairs",
                       "1000"]])
    mf.built = False
    mf.ensure()
    fc = dict(cfg)
    fc["stepdown_max_ms"] = 1500
    fms = []

    class _FallEx(_Fake16):
        def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600):
            fms.append(fall_ms)
            return _Fake16.walk(self, route_path, max_s, shot, fall_ms)
    lgf = Log(os.path.join(dc, "drive.log"), echo=False)
    dvf = Driver(mf, _FallEx(os.path.join(tmp, "r24_fall_exec"), 9918, (5.0, 0.0), []), lgf, fc, dc)
    dvf.pos = (5.0, 0.0, 0.0)
    stf, _i = dvf.go_to((50.0, 0.0), dvf.new_budget(), "t24 fall", final_walk=False)
    txt = open(os.path.join(dc, "drive.log"), encoding="utf-8").read()
    check("24: the leg east past stairs on record heading east (longest 800 ms) and a drop (300): fall limit "
          "800 x 1.5 + 150 = 1350 ms; the other legs (the episode at 40 heads west) keep fallms_seed_forward 1100 "
          "(%s), named in the log (%s)" % (
              fms, "fall limit 1350 ms" in txt),
          stf == "arrived" and 1350 in fms and all(v in (1100, 1350) for v in fms) and
          "fall limit 1350 ms (not 1100)" in txt and "longest single airborne time there is 800 ms" in txt)
    leg_w = [{"x": 55.0, "y": 0.0}, {"x": 25.0, "y": 0.0}]
    leg_e = [{"x": 25.0, "y": 0.0}, {"x": 55.0, "y": 0.0}]
    r_w = dvf.fall_limit_records(leg_w)
    fc2 = dict(fc)
    fc2["stepdown_max_ms"] = 600
    dvf2 = Driver(mf, None, lgf, fc2, dc)
    r_cap = dvf2.fall_limit_records(leg_e)
    navmap.append_tsv(mf.path("stepdown.tsv"), ["t", "x0", "y0", "x1", "y1", "ms", "heading", "src", "kind",
                                                "longest_ms"],
                      [["1001.0", "31.0000", "0.0000", "31.2000", "0.0000", "1300", "0.0", "exec:t24:4", "stairs",
                        "1300"]])
    mf.built = False
    mf.ensure()
    r_hi = dvf.fall_limit_records(leg_e)
    check("24: ... westward the 1000 ms stairs at 40 count (%s); stepdown_max_ms 600 caps at 600 (%s); 1300 ms on "
          "record caps at stepdown_max_ms 1500 (%s); far from any episode: none (%s)" % (
              r_w[0], r_cap[0], r_hi[0], dvf.fall_limit_records([{"x": 80.0, "y": 0.0}, {"x": 100.0, "y": 0.0}])[0]),
          r_w[0] == 1500 and r_cap[0] == 600 and r_hi[0] == 1500 and
          dvf.fall_limit_records([{"x": 80.0, "y": 0.0}, {"x": 100.0, "y": 0.0}])[0] is None)
    # real data: the plan of leg 28 (2026-11-18, the porch stairs of the shop)
    import glob
    rp28 = sorted(glob.glob(os.path.join(logs, "route_0522*_0028.txt")) +
                  glob.glob(os.path.join(logs, "route_0523*_0028.txt")))
    mr = navmap.NavMap(1453)
    mr.ensure()
    rc = dict(cfg)
    rc["stepdown_max_ms"] = 1500
    dr = Driver(mr, None, Log(os.path.join(tmp, "r24r.log"), echo=False), rc, tmp)
    if rp28:
        pts28 = navmap.parse_route(rp28[0])["points"]
        r28 = dr.fall_limit_records(pts28)
        print("REAL DATA 24: %s: fall limit %s (%s)" % (os.path.basename(rp28[0]), r28[0], r28[1]))
        check("24 real data: the leg 28 route over the porch stairs (%s) gets a fall limit above 600 from the records: "
              "%s ms" % (os.path.basename(rp28[0]), r28[0]), r28[0] is not None and r28[0] > 600)
    # ---------------- D: the recorded approach is not forced next to the spot ----------------
    s28, g28 = (58.1128, 67.0468), (58.1308, 66.8080)
    Pb = mr.plan_approach(s28, g28, goal_snap=3.0, final_walk=True)
    Pa = mr.plan_approach(s28, g28, goal_snap=3.0, final_walk=True, skip_yd=float(cfg["approach_skip_yd"]))
    print("REAL DATA 24: 58.1128,67.0468 -> spot 58.1308,66.8080 (%.1f yd): plan %.1f yd (%s) before, %.1f yd (%s) "
          "with approach_skip_yd %.0f" % (mr.yd_dist(s28[0], s28[1], g28[0], g28[1]), Pb.length, Pb.approach,
                                          Pa.length, Pa.approach, cfg["approach_skip_yd"]))
    check("24 real data: shop spot to shop spot 2.6 yd: %.1f yd along the recorded approach before, %.1f yd now "
          "(%s)" % (
        Pb.length, Pa.length, Pa.approach), Pa.ok and Pa.approach == "skipped" and
        Pa.length < 2.5 * mr.yd_dist(s28[0], s28[1], g28[0], g28[1]) + 2.0 and Pa.length < Pb.length)
    del mr, dr
    da = os.path.join(tmp, "r24_appr")
    # spot at the end of a 40 yd line L1; the character 4 yd beside it on L2, which joins L1 only at its far end
    ma = _t18_map(da, [[(float(x), 0.0) for x in range(0, 41)], [(40.0, 4.0), (0.0, 4.0), (0.0, 0.5)]])
    spot_ = ma.to_pct(40.0, 0.0)
    st0 = ma.to_pct(40.0, 4.0)
    P1 = ma.plan_approach(st0, spot_, goal_snap=0.5, final_walk=True, skip_yd=6.0)
    check("24: the direct way blocked (the only known way is 80 yd round): the recorded approach is still used (%s, "
          "%.1f yd)" % (P1.approach, P1.length), P1.ok and P1.approach == "followed" and P1.length > 60.0)
    mb = _t18_map(da + "b", [[(float(x), 0.0) for x in range(0, 41)], [(40.0, 4.0), (40.0, 0.3)]])
    P2b = mb.plan_approach(st0, spot_, goal_snap=0.5, final_walk=True)
    P2 = mb.plan_approach(st0, spot_, goal_snap=0.5, final_walk=True, skip_yd=6.0)
    check("24: a 4 yd line to the spot beside a 40 yd recorded approach: %.1f yd out and back before (%s), %.1f yd now "
          "(%s)" % (P2b.length, P2b.approach, P2.length, P2.approach),
          P2.ok and P2.approach == "skipped" and P2.length < 12.0 and P2b.length > P2.length)
    check("24: config approach_skip_yd 6.0, fallms_record_k 1.5, fallms_record_add 150, near 1.5 yd, 60 deg",
          cfg["approach_skip_yd"] == 6.0 and cfg["fallms_record_k"] == 1.5 and cfg["fallms_record_add"] == 150.0 and
          cfg["fallms_record_near_yd"] == 1.5 and cfg["fallms_record_deg"] == 60.0)


def run_tests_23(check, tmp):
    """Round 23: an NPC identified before is identified again: the bearing learned at its proven spot (visits.tsv),
    the short leg back to the learned stand point, face2 to the bearing, the key along it, the label try aimed along
    it (not at the listed position), the look round without the indoor zoom when both fail; a first visit as before;
    a wrong NPC is still refused."""
    import navsim
    w = navsim.load_world("room6")
    c0 = default_config()
    c0["explore_enabled"] = False

    class _Stub23(object):
        kind = "stub"
        dry_run = False

        def __init__(self, answers, looks=None):
            self.answers = list(answers)
            self.look_answers = list(looks or [])
            self.calls = []
            self.faces = []
            self.looks = []
            self.shots = []

        def clock(self):
            return 0.0

        def _mk(self, step, a):
            line = "%s result=%s %s" % (step, a["result"], " ".join(
                "%s=%s" % kv for kv in sorted(a.items()) if kv[0] != "result"))
            d = navmap.parse_result_line(line)
            d["line"] = line
            return d

        def interact(self, npc_id, x, y, mode="close", **kw):
            self.calls.append(dict(kw, x=x, y=y))
            a = self.answers.pop(0) if self.answers else {"result": "notseen", "target": "0", "soft": "0"}
            return self._mk("interact2", dict(a, npc=npc_id))

        def face(self, deg, tol=3.0):
            self.faces.append((round(deg, 1), tol))
            return self._mk("face2", {"result": "ok", "facing": "%.1f" % deg})

        def look(self, headings=6, clicks=8, nozoom=False):
            self.looks.append((headings, clicks, nozoom))
            a = self.look_answers.pop(0) if self.look_answers else {"result": "ok", "seen": "-", "opened": "-"}
            return self._mk("look", a)

        def fullshot(self, name):
            self.shots.append(name)
            return {"step": "fullshot", "result": "ok", "file": name}

    def yd_pt(m_, p, bearing, d):
        x_, y_ = m_.to_yd(p[0], p[1])
        return m_.to_pct(x_ + d * math.cos(math.radians(bearing)), y_ + d * math.sin(math.radians(bearing)))

    S = (15.0, 15.0)        # the learned stand point (known ground: the seed line of room6)
    ps = "%.4f,%.4f" % S

    def setup(name, learned=None, listed=None):
        """A fresh room6 map, the proven spot of 101 at S, optionally one window row of 101 in visits.tsv (how,
        facing) and another listed position. Returns (m, mapdir, target)."""
        m_, md_ = navsim.sim_setup(w, fresh=True)
        write_targets(m_, navsim.sim_targets(w))
        m_.ensure()
        t_ = dict([q for q in read_targets(m_) if q["npc_id"] == "101"][0])
        if listed is not None:
            t_["positions"] = "%.4f,%.4f" % listed
        m_.log_spot("101", S[0], S[1], 90.0, "exec", "window")
        if learned is not None:
            how_, fc_ = learned
            t_["state"], t_["visits"] = "visited", "2"
            ln_ = ("interact2 result=window npc=101 win=0x0020 itype=3 stand=%s,%.1f steps=0 how=%s presses=1 "
                   "clicks=0 wrong=0 closed=1 dist_yd=4.68 soft_seen=1 target=0 soft=101 pos=%s facing=%.1f "
                   "clicked_target=0 sight_state=off" % (ps, fc_, how_, ps, fc_))
            navmap.append_tsv(m_.path("visits.tsv"), ["t", "session", "npc_id", "result", "x", "y", "est", "line"],
                              [["2026-11-18 02:21:36", "s", "101", "window", "%.4f" % S[0], "%.4f" % S[1],
                                t_["positions"], ln_]])
        return m_, md_, t_

    def visit(m_, md_, t_, stub, name, arrive, cfg=None):
        """Visit t_ with the stub; the walk to the proven spot ends at arrive (map percent), a leg to the learned
        stand point ends exactly there. Returns (state tuple, driver, log text, go_to goals)."""
        d_ = Driver(m_, stub, Log(os.path.join(md_, "23_%s.log" % name), echo=False), dict(cfg or c0), md_)
        d_.pos = (arrive[0], arrive[1], 0.0)
        goals = []

        def go(goal, budget, label, **kw):
            goals.append((goal, label, d_.cfg.get("arrive_yd")))
            if "(learned stand)" in label:
                d_.pos = (goal[0], goal[1], 0.0)
            else:
                d_.pos = (arrive[0], arrive[1], 0.0)
            return "arrived", ""
        d_.go_to = go
        d_._targets = read_targets(m_)
        stt_ = d_.visit(t_)
        lt_ = open(os.path.join(md_, "23_%s.log" % name), encoding="utf-8").read()
        return stt_, d_, lt_, goals

    # ---------------- 1: npc 4974: arrival 1.4 yd off facing 286, the key opened it facing 215 before -------------
    m1, md1, t1 = setup("a", learned=("key", 215.0))
    off1 = yd_pt(m1, S, 261.0, 1.4)
    win1 = {"result": "window", "how": "key", "target": "0", "soft": "101", "sight_state": "off", "pos": ps,
            "stand": ps + ",215.3", "facing": "215.3", "clicked_target": "0"}
    st1 = _Stub23([win1])
    s1, d1, l1, g1 = visit(m1, md1, t1, st1, "a", off1)
    lb1 = d1.learned_bearing("101", off1)
    check("23 1: learned_bearing from visits.tsv 1.4 yd from the stand (the newest row: the window just had): %s" % (
        lb1 and lb1["why"]),
          lb1 is not None and abs(lb1["bearing"] - 215.3) < 1e-6 and lb1["method"] == "key" and
          abs(lb1["x"] - S[0]) < 1e-6)
    check("23 1: npc 4974 tonight: arrival 1.4 yd off -> one short leg to the learned stand point (%s, arrive limit "
          "%s), face2 215 tol 5 (%s), the key with the facing 215 (%s), window in one call (%s)" % (
              [(round(g[0][0], 4), round(g[0][1], 4)) for g in g1[1:]], [g[2] for g in g1[1:]], st1.faces,
              [c_.get("face") for c_ in st1.calls], s1[0]),
          len(g1) == 2 and "(learned stand)" in g1[1][1] and abs(g1[1][0][0] - S[0]) < 1e-6 and
          abs(g1[1][0][1] - S[1]) < 1e-6 and g1[1][2] == 0.7 and st1.faces == [(215.0, 5.0)] and
          len(st1.calls) == 1 and st1.calls[0].get("face") == 215.0 and not st1.calls[0].get("sight") and
          abs(st1.calls[0]["x"] - 15.0) < 1e-6 and abs(st1.calls[0]["y"] - 17.0) < 1e-6 and s1[0] == "visited" and
          d1.cfg["arrive_yd"] == c0["arrive_yd"] and "a short leg back to it" in l1 and st1.looks == [])
    m1b, md1b, t1b = setup("a2", learned=("key", 215.0))
    st1b = _Stub23([dict(win1)])
    s1b, d1b, l1b, g1b = visit(m1b, md1b, t1b, st1b, "a2", yd_pt(m1b, S, 261.0, 3.5))
    check("23 1: 3.5 yd off (more than 3 yd): no leg back (%d go_to), still face2 and the key with the facing (%s)" % (
        len(g1b), [c_.get("face") for c_ in st1b.calls]),
        len(g1b) == 1 and "no leg back" in l1b and st1b.faces == [(215.0, 5.0)] and
        st1b.calls[0].get("face") == 215.0 and s1b[0] == "visited")
    m1c, md1c, t1c = setup("a3", learned=("key", 215.0))
    st1c = _Stub23([dict(win1)])
    s1c, d1c, l1c, g1c = visit(m1c, md1c, t1c, st1c, "a3", (S[0] + 0.1, S[1]))
    check("23 1: 0.2 yd off: no leg (%d go_to), face2 and the key (%s)" % (len(g1c), st1c.faces),
          len(g1c) == 1 and st1c.faces == [(215.0, 5.0)] and s1c[0] == "visited")

    # tonight's rows (visits.tsv of map 1453 up to 03:14, copied): what is learned at the two misses
    vsrc = os.path.join(HERE, "data", "nav", "1453", "visits.tsv")
    if os.path.exists(vsrc):
        d0 = os.path.join(tmp, "r23_tonight")
        os.makedirs(d0, exist_ok=True)
        rows0 = [r_ for r_ in navmap.read_tsv(vsrc) if r_.get("npc_id") in ("4974", "5484") and
                 r_.get("t", "") <= "2026-11-18 03:14:00"]
        hdr0 = ["t", "session", "npc_id", "result", "x", "y", "est", "line"]
        navmap.write_tsv(os.path.join(d0, "visits.tsv"), hdr0, [[r_.get(h, "") for h in hdr0] for r_ in rows0])
        m0 = navmap.NavMap(1453, mapdir=d0, scale=(17.7, 11.8))
        d0_ = Driver(m0, _Stub23([]), Log(os.path.join(d0, "t.log"), echo=False), dict(c0), d0)
        a0 = d0_.learned_bearing("4974", (64.0012, 76.8984))
        b0 = d0_.learned_bearing("5484", (51.9456, 47.2632))
        aim0 = d0_.bearing_aim(b0) if b0 else (0.0, 0.0)
        check("23 0: tonight's rows: at the 4974 miss place the window of 02:21:36 (%s; %.1f yd from its stand); at "
              "the 5484 miss place the window of 01:50:07 (%s), aim point %.4f,%.4f" % (
                  a0 and a0["why"], m0.yd_dist(64.0012, 76.8984, a0["x"], a0["y"]) if a0 else -1, b0 and b0["why"],
                  aim0[0], aim0[1]),
              a0 is not None and abs(a0["bearing"] - 217.6) < 1e-6 and a0["method"] == "key" and
              abs(m0.yd_dist(64.0012, 76.8984, a0["x"], a0["y"]) - 1.42) < 0.01 and b0 is not None and
              abs(b0["bearing"] - 37.0) < 1e-6 and abs(m0.yd_dist(b0["x"], b0["y"], aim0[0], aim0[1]) - 3.0) < 0.01)

    # ---------------- 2: npc 5484: listed position 7.5 yd off, the label try aimed along the bearing ---------------
    L2 = yd_pt(m1, S, 120.0, 7.5)
    m2, md2, t2 = setup("b", learned=("key", 37.0), listed=L2)
    aim2 = yd_pt(m2, S, 37.0, 3.0)
    key_none = {"result": "notseen", "target": "0", "soft": "0", "sight_state": "off", "pos": ps,
                "clicked_target": "0", "dist_yd": "7.50"}
    lab_none = {"result": "notseen", "target": "0", "soft": "0", "sight_state": "nolabel", "pos": ps,
                "clicked_target": "0", "dist_yd": "3.00", "labels_seen": "0"}
    lab_win = {"result": "window", "how": "click", "clicked_target": "1", "target": "101", "soft": "101",
               "sight_state": "identified_window", "pos": ps, "stand": ps + ",40.0", "facing": "40.0",
               "dist_yd": "3.00"}
    st2 = _Stub23([key_none, lab_win])
    s2, d2, l2, g2 = visit(m2, md2, t2, st2, "b", S)
    c2 = st2.calls
    rows2 = navmap.read_tsv(m2.path("visits.tsv"))
    aim_d = m2.yd_dist(S[0], S[1], c2[1]["x"], c2[1]["y"]) if len(c2) > 1 else -1
    check("23 2: npc 5484 tonight: face2 37 (%s), the key along 37 (%s), then the label try (sight %s, max steps "
          "%s) given %.4f,%.4f = %.2f yd from the stand on bearing 37, not the listed position %.4f,%.4f; window "
          "(%s)" % (st2.faces, c2[0].get("face") if c2 else "-", c2[1].get("sight") if len(c2) > 1 else "-",
                    c2[1].get("max_steps") if len(c2) > 1 else "-", c2[1]["x"] if len(c2) > 1 else 0,
                    c2[1]["y"] if len(c2) > 1 else 0, aim_d, L2[0], L2[1], s2[0]),
          st2.faces == [(37.0, 5.0)] and len(c2) == 2 and c2[0].get("face") == 37.0 and c2[1].get("sight") == 4 and
          c2[1].get("max_steps") == 0 and c2[1].get("face") is None and abs(aim_d - 3.0) < 0.01 and
          abs(c2[1]["x"] - aim2[0]) < 1e-4 and abs(c2[1]["y"] - aim2[1]) < 1e-4 and s2[0] == "visited" and
          len(g2) == 1)
    check("23 2: ... the listed position stays in visits.tsv (est %s) and the log; the aim point is noted (aim=)" % (
        rows2[-1].get("est")),
        rows2[-1].get("est") == "%.4f,%.4f" % L2 and rows2[-1]["line"].endswith("aim=%.4f,%.4f" % aim2) and
        "listed position %.4f,%.4f" % L2 in l2 and "learned bearing at this spot: 37.0" in l2)
    lb2 = d2.learned_bearing("101", S)
    check("23 2: the new window row is the newest record: bearing %.1f by %s" % (lb2["bearing"], lb2["method"]),
          abs(lb2["bearing"] - 40.0) < 1e-6 and lb2["method"] == "click")
    # both tries fail: the look round without zoom finds its window (opened=)
    m3, md3, t3 = setup("c", learned=("key", 37.0), listed=L2)
    st3 = _Stub23([dict(key_none), dict(lab_none)],
                  looks=[{"result": "ok", "pos": ps, "seen": "101:52.0:60x18", "opened": "101@%s" % ps}])
    s3, d3, l3, g3 = visit(m3, md3, t3, st3, "c", S)
    check("23 2: key and aimed label fail -> the picture, then one look round without zoom (%s) opens its window "
          "(%s, %s)" % (st3.looks, s3[0], st3.shots),
          len(st3.calls) == 2 and st3.looks == [(8, 8, True)] and s3[0] == "visited" and len(st3.shots) == 1 and
          d3.stats.get("spot_look_ok") == 1 and "look round without zoom" in l3)
    # the look round made it the hard target (seen=, no window): the key along that bearing
    m4, md4, t4 = setup("d", learned=("key", 37.0), listed=L2)
    win4 = {"result": "window", "how": "key", "target": "101", "soft": "0", "pos": ps, "stand": ps + ",52.0",
            "facing": "52.0", "sight_state": "off"}
    st4 = _Stub23([dict(key_none), dict(lab_none), win4],
                  looks=[{"result": "ok", "pos": ps, "seen": "104:300.0:60x18|101:52.0:60x18", "opened": "-"}])
    s4, d4, l4, g4 = visit(m4, md4, t4, st4, "d", S)
    check("23 2: the look round made it the hard target at 52: the key along 52, max steps 0, sight 0 (%s) -> %s" % (
        st4.calls[2:] if len(st4.calls) > 2 else "-", s4[0]),
        len(st4.calls) == 3 and st4.calls[2].get("face") == 52.0 and st4.calls[2].get("max_steps") == 0 and
        not st4.calls[2].get("sight") and s4[0] == "visited" and
        not navmap.load_sightings(m4).get("101") and not navmap.load_sightings(m4).get("104"))
    # the label first where the label opened it last time, the key along the bearing second
    m5, md5, t5 = setup("e", learned=("click", 37.0), listed=L2)
    navmap.append_tsv(m5.path("visits.tsv"), ["t", "session", "npc_id", "result", "x", "y", "est", "line"],
                      [["2026-11-18 02:30:00", "s", "101", "window", "%.4f" % S[0], "%.4f" % S[1], t5["positions"],
                        "interact2 result=window npc=101 stand=%s,37.0 how=click clicked_target=1 "
                        "sight_state=identified_window pos=%s facing=37.0" % (ps, ps)]])
    st5 = _Stub23([dict(lab_none), dict(win4)])
    s5, d5, l5, g5 = visit(m5, md5, t5, st5, "e", S)
    check("23 2: the label opened it here last time: the aimed label first, the key along 37 second (%s) -> %s, "
          "round 21 counters %s/%s" % ([(c_.get("sight"), c_.get("face")) for c_ in st5.calls], s5[0],
                                       d5.stats.get("label_first"), d5.stats.get("label_first_key_ok")),
          [(c_.get("sight"), c_.get("face")) for c_ in st5.calls] == [(4, None), (None, 37.0)] and
          s5[0] == "visited" and d5.stats.get("label_first") == 1 and d5.stats.get("label_first_key_ok") == 1)
    # a call that moved the character: back to the stand point before the second try
    m6, md6, t6 = setup("f", learned=("key", 37.0), listed=L2)
    moved = yd_pt(m6, S, 270.0, 1.4)
    st6 = _Stub23([dict(key_none, pos="%.4f,%.4f" % moved), dict(lab_win)])
    s6, d6, l6, g6 = visit(m6, md6, t6, st6, "f", S)
    check("23 2: the key try moved the character 1.4 yd: a leg back to the stand point and face2 again before the "
          "label try (%d go_to, faces %s) -> %s" % (len(g6), st6.faces, s6[0]),
          len(g6) == 2 and "(learned stand)" in g6[1][1] and st6.faces == [(37.0, 5.0), (37.0, 5.0)] and
          s6[0] == "visited" and "moved the character 1.4 yd" in l6)

    # ---------------- 3: aim fields: dist_yd from the listed position, otherfloor judged against it ---------------
    m7, md7, t7 = setup("g", learned=("key", 37.0), listed=L2)
    st7 = _Stub23([{"result": "otherfloor", "how": "soft", "soft": "101", "target": "0", "pos": ps,
                    "dist_yd": "3.00"},
                   {"result": "otherfloor", "how": "soft", "soft": "101", "target": "0", "pos": ps,
                    "dist_yd": "3.00"}])
    d7 = Driver(m7, st7, Log(os.path.join(md7, "23_g.log"), echo=False), dict(c0), md7)
    d7.pos = (S[0], S[1], 0.0)
    r7, res7 = d7.do_interact("101", L2, "t23", max_steps=0, sight=4, aim=aim2)
    near = yd_pt(m7, S, 37.0, 2.0)
    r7b, res7b = d7.do_interact("101", near, "t23", max_steps=0, sight=4, aim=aim2, repeat_ok=True)
    check("23 3: otherfloor against the aim point with the listed position 7.5 yd away -> %s (dist_yd %s, aim %s); "
          "with the listed position 2 yd away it stays %s" % (r7, res7.get("dist_yd"), res7.get("dist_yd_aim"),
                                                              r7b),
          r7 == "stepsout" and res7.get("result") == "stepsout" and res7.get("dist_yd") == "7.50" and
          res7.get("dist_yd_aim") == "3.00" and r7b == "otherfloor")

    # ---------------- 4: a first visit with nothing learned behaves as before ----------------
    m8, md8, t8 = setup("h")
    key_none8 = dict(key_none, dist_yd="3.00")
    lab_win8 = dict(lab_win, stand=ps + ",90.0")
    st8 = _Stub23([key_none8, lab_win8])
    s8, d8, l8, g8 = visit(m8, md8, t8, st8, "h", S)
    check("23 4: nothing learned: no face2 (%s), the key then the label retry at the listed position (%s), no look "
          "(%s), no aim= (%s)" % (st8.faces, [(c_.get("sight"), round(c_["x"], 4), round(c_["y"], 4))
                                              for c_ in st8.calls], st8.looks, s8[0]),
          st8.faces == [] and [int(c_.get("sight") or 0) for c_ in st8.calls] == [0, 4] and
          all(abs(c_["x"] - 15.0) < 1e-6 and abs(c_["y"] - 17.0) < 1e-6 and c_.get("face") is None
              for c_ in st8.calls) and st8.looks == [] and s8[0] == "visited" and
          "aim=" not in open(m8.path("visits.tsv"), encoding="utf-8").read() and "learned bearing" not in l8)
    m9, md9, t9 = setup("i", learned=("key", 37.0), listed=L2)
    st9 = _Stub23([dict(key_none), dict(lab_win)])
    s9, d9, l9, g9 = visit(m9, md9, t9, st9, "i", S, cfg=dict(c0, spot_bearing_memory=False))
    check("23 4: spot_bearing_memory False: round 22 (no face2, listed position, %s)" % s9[0],
          st9.faces == [] and all(c_.get("face") is None and abs(c_["x"] - L2[0]) < 1e-6 for c_ in st9.calls))

    # ---------------- 5: a wrong NPC answering is still refused ----------------
    m10, md10, t10 = setup("j", learned=("key", 37.0), listed=L2)
    wrong = {"result": "wrongwindow", "how": "-", "wrong": "1", "wrong_npc": "104@15.2000,15.1000", "target": "0",
             "soft": "104", "pos": ps}
    st10 = _Stub23([wrong], looks=[{"result": "ok", "pos": ps, "seen": "104:300.0:60x18",
                                     "opened": "104@15.2000,15.1000"}])
    s10, d10, l10, g10 = visit(m10, md10, t10, st10, "j", S)
    sp10 = navmap.load_spots(m10)
    check("23 5: the key along the bearing answers another NPC (wrongwindow) and the look round opens only 104's "
          "window: 101 is not visited (%s), 104's spot logged (%d), no sighting written" % (
              s10[0], len(sp10.get("104", []))),
          s10[0] != "visited" and len(sp10.get("104", [])) >= 1 and st10.looks == [(8, 8, True)] and
          not navmap.load_sightings(m10).get("101"))
    exd = LiveExecutor(dict(default_config(), outdir=md10, prefix_steps=["anychar"]),
                       Log(os.path.join(md10, "23_d.log"), echo=False), dry_run=True)
    exd.look(8, 8, nozoom=True)
    exd.look(6, 8)
    check("23 5: LiveExecutor.look nozoom: navset:iasightzoomnotches:0 before look:8:8 (%s); without it unchanged "
          "(%s)" % (exd.commands[0][-1], exd.commands[1][-1]),
          exd.commands[0][-1].endswith("navset:iasightzoomnotches:0;look:8:8") and
          exd.commands[1][-1].endswith("anychar;look:6:8"))


def run_tests_21(check, tmp):
    """Round 21: a bridge node beside a demonstration line keeps its trust; route points the executor could reach only
    by taps are dropped at a leg's ends; walk segments walked at run speed are named; the label try first where it
    worked last time; the executor's single-driver lock refusal is retried."""
    import navsim
    # ---------------- 1: a trace seed over a bridge with a demonstration line 0.6 yd beside part of it ------------
    line_e = [(100.0 + k, 100.0) for k in range(61)]
    wat_both = [(120.0 + k, 103.5) for k in range(21)] + [(120.0 + k, 96.5) for k in range(21)]
    m1 = _t18_map(os.path.join(tmp, "r21_bridge_demo"), [line_e], wat_both)
    sp_ = m1.path("seed.tsv")
    rows_ = navmap.read_tsv(sp_)
    t_ = 5000.0
    for k in range(36):
        t_ += 0.15
        rows_.append({"seg": "seed:demo_t21:0", "t": "%.3f" % t_, "x": "%.4f" % ((125.0 + k) / 2.0),
                      "y": "%.4f" % (100.6 / 2.0), "session": "t21", "in": "0"})
    navmap.write_tsv(sp_, ["seg", "t", "x", "y", "session", "in"],
                     [[r_[h] for h in ("seg", "t", "x", "y", "session", "in")] for r_ in rows_])
    m1.built = False
    m1.ensure()
    parts_ = m1.segment_trust_parts(140.0, 100.0, 118.0, 100.0)
    check("21: a trace seed over a bridge, a demonstration line 0.6 yd beside its x 125-160: trust_at there 'demo' "
          "(%s), the segment x 140 -> 118 along the trace one bridge part (%s)" % (m1.trust_at(130.0, 100.0), parts_),
          m1.trust_at(130.0, 100.0) == "demo" and len(parts_) == 1 and parts_[0][2] == "bridge")
    lq_, nq_ = m1.mark_trusted([{"x": 70.0, "y": 50.0, "flags": []}, {"x": 59.0, "y": 50.0, "flags": ["explore"]}])
    check("21: ... mark_trusted: the whole explore segment noedge, no split (%s)" % [
        (q["x"], " ".join(q["flags"]), q.get("trusted")) for q in lq_],
        nq_ == 1 and len(lq_) == 2 and "noedge" in lq_[1]["flags"] and lq_[1].get("trusted") == "bridge")
    check("21: bridge_near beside the demonstration line %s, far from every bridge node %s" % (
        m1.bridge_near(130.0, 100.0), m1.bridge_near(105.0, 100.0)),
        m1.bridge_near(130.0, 100.0) and not m1.bridge_near(105.0, 100.0))

    # ---------------- 2: route ends and walk segments at run speed (tonight's legs) ----------------
    d2 = os.path.join(tmp, "r21_ends")
    os.makedirs(d2, exist_ok=True)
    for fn in os.listdir(d2):
        if os.path.isfile(os.path.join(d2, fn)):
            open(os.path.join(d2, fn), "w").close()
    m2 = navmap.NavMap(9921, mapdir=d2, scale=(17.7, 11.8))
    m2.ensure()
    cfg = default_config()
    cfg["explore_enabled"] = False

    def pts(spec):
        out = []
        for (x, y, mode, fl) in spec:
            out.append({"x": x, "y": y, "mode": mode, "flags": fl.split() if fl else []})
        return out
    # walk2_931 (b05_19, leg 2): a walk stop 0.33 yd from the start
    r931 = pts([(76.8212, 53.1656, "walk", ""), (76.8370, 53.1548, "walk", "narrow stop"),
                (76.7997, 52.8469, "walk", "narrow"), (76.7884, 52.7532, "run", "narrow"),
                (76.8689, 52.8690, "run", "narrow"), (77.0320, 53.1036, "walk", "narrow")])
    # walk2_953 (b06_08, leg 1): passes the goal by 0.3 yd and turns back
    r953 = pts([(58.1540, 66.8568, "walk", ""), (58.1230, 66.9978, "run", "narrow"),
                (58.1200, 67.0480, "run", "narrow stop"), (58.1216, 67.0244, "walk", "narrow")])
    # walk2_917 (b05_09, leg 1): nothing to drop
    r917 = pts([(71.9664, 62.8544, "walk", ""), (71.8684, 62.7360, "walk", "narrow")])
    dv2 = Driver(m2, _Fake16(os.path.join(d2, "x"), 9921, (76.8212, 53.1656), []),
                 Log(os.path.join(d2, "ends.log"), echo=False), dict(cfg), d2)
    t931 = dv2.trim_route_ends([dict(q) for q in r931], True, "t21")
    t953 = dv2.trim_route_ends([dict(q) for q in r953], True, "t21")
    t953c = dv2.trim_route_ends([dict(q) for q in r953], False, "t21")
    t917 = dv2.trim_route_ends([dict(q) for q in r917], True, "t21")
    j931 = [dict(q) for q in r931]
    j931[1]["flags"] = ["narrow", "stop", "jump"]
    tj = dv2.trim_route_ends(j931, True, "t21")
    check("21: route ends: the walk stop 0.33 yd from the start dropped (%d -> %d points, first kept %s), the turn "
          "back "
          "0.3 yd before the goal dropped (%d -> %d, goal kept %s), not on a cut leg (%d), nothing on a plain leg "
          "(%d), a jump point kept (%d)" % (
              len(r931), len(t931), (t931[0]["x"], t931[1]["x"]), len(r953), len(t953),
              (t953[-1]["x"], t953[-1]["y"]), len(t953c), len(t917), len(tj)),
          len(t931) == 5 and t931[1]["x"] == 76.7997 and len(t953) == 3 and
          (t953[-1]["x"], t953[-1]["y"]) == (58.1216, 67.0244) and t953[1]["x"] == 58.1230 and len(t953c) == 4 and
          len(t917) == 2 and len(tj) == 6 and dv2.stats.get("route_ends_trimmed") == 2)
    # the driver with the scripted executor: tonight's leg 2 of b05_19 (the plan of that leg), the executor's csv of
    # that leg (walk segments at 7.0 / 4.5 yd/s), offroute after 0 yd; the next leg arrives
    csv931 = os.path.join(d2, "walk2_931.csv")
    with open(csv931, "w", encoding="ascii", newline="\n") as f:
        f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
        # round 35 (TG1): a standing row at 100 ms puts the csv on the walk segment more than WALK_ENTER_GRACE_MS before
        # the run-speed rows (the leg of tonight started on that segment), so they still count
        for row in ("15,76.8212,53.1656,275.1,0.00,0x20407,0x04001,0,0.00,-,0",
                    "100,76.8212,53.1656,275.1,0.00,0x20407,0x04001,1,0.00,-,85",
                    "794,76.8212,53.1656,335.3,0.00,0x20407,0x04001,1,0.00,W,33",
                    "941,76.8580,53.1404,335.3,7.00,0x24407,0x04001,1,0.00,-,147",
                    "962,76.8700,53.1320,335.3,0.00,0x20407,0x04001,1,0.00,-,21",
                    "1304,76.8148,53.1700,335.3,4.50,0x24407,0x04001,1,0.00,-,311",
                    "2642,76.9128,53.1024,335.3,7.00,0x24407,0x04001,1,0.00,-,415",
                    "2660,76.9248,53.0940,335.3,0.00,0x20407,0x04001,1,0.00,-,18"):
            f.write(row + "\n")

    def off931(ex, rt):
        return "offroute", 76.9248, 53.0940, {"csv": csv931, "arr_err_yd": "1.71", "cross_max_yd": "0.00",
                                              "dist_yd": "0.00", "walkmode": "run_assumed"}
    ex2 = _Fake16(os.path.join(d2, "x2"), 9921, (76.8212, 53.1656), [off931])
    dv2 = Driver(m2, ex2, Log(os.path.join(d2, "drv.log"), echo=False), dict(cfg), d2)
    dv2.pos = (76.8212, 53.1656, 0.0)

    def plan931(start, goal, **kw):
        P_ = navmap.Plan()
        P_.ok = True
        P_.points = [dict(q, flags=list(q["flags"])) for q in r931]
        P_.points[0]["x"], P_.points[0]["y"] = start[0], start[1]
        P_.length = sum(m2.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P_.points, P_.points[1:]))
        return P_
    m2.plan = plan931
    m2.plan_approach = lambda start, goal, **kw: plan931(start, goal)
    st2, in2 = dv2.go_to((77.0320, 53.1036), dv2.new_budget(), "t21", final_walk=False)
    lt2 = open(os.path.join(d2, "drv.log"), encoding="utf-8").read()
    w1 = ex2.walks[0] if ex2.walks else []
    check("21: the driver: the first route sent has no point within 0.5 yd of the start (%s), the log names the "
          "dropped point; the csv's walk segment at 7.0 yd/s is named as the toggle without effect and the offroute as "
          "the taps overshooting (stat %s); arrived on the next leg (%s, %d walks)" % (
              [(q["x"], q["y"]) for q in w1[:2]], dv2.stats.get("walk_at_run_speed"), st2, len(ex2.walks)),
          len(w1) == 5 and m2.yd_dist(w1[0]["x"], w1[0]["y"], w1[1]["x"], w1[1]["y"]) >= 0.5 and
          "route point(s) dropped at the leg's ends" in lt2 and "76.8370,53.1548 0.31 yd from the start" in lt2 and
          dv2.stats.get("walk_at_run_speed") == 1 and "the run/walk toggle had no effect" in lt2 and
          "is those taps overshooting" in lt2 and st2 == "arrived" and len(ex2.walks) == 2)
    leg_run = [dict(q) for q in t931]
    for q in leg_run[1:]:
        q["mode"] = "run"
    check("21: ... the same csv on a leg of run segments: nothing named (%d rows)" % dv2.walk_speed_note(
        leg_run, {"csv": csv931}, "t21"), dv2.walk_speed_note(leg_run, {"csv": csv931}, "t21") == 0)

    # ---------------- 3: the label try first where it worked last time ----------------
    w = navsim.load_world("room6")

    class _Stub21(object):
        kind = "stub"
        dry_run = False

        def __init__(self, answers):
            self.answers = list(answers)
            self.calls = []

        def clock(self):
            return 0.0

        def interact(self, npc_id, x, y, mode="close", **kw):
            self.calls.append(dict(kw))
            a = self.answers.pop(0) if self.answers else {"result": "notseen"}
            line = "interact2 result=%s npc=%s %s" % (a["result"], npc_id, " ".join(
                "%s=%s" % kv for kv in sorted(a.items()) if kv[0] != "result"))
            d = navmap.parse_result_line(line)
            d["line"] = line
            return d
    m3, md3 = navsim.sim_setup(w, fresh=True)
    write_targets(m3, navsim.sim_targets(w))
    m3.ensure()
    t101 = [q for q in read_targets(m3) if q["npc_id"] == "101"][0]
    sp3 = w.to_pct(20.0, 15.4)
    m3.log_spot("101", sp3[0], sp3[1], 90.0, "exec", "window")
    c3 = default_config()
    c3["explore_enabled"] = False
    ps3 = "%.4f,%.4f" % sp3
    key_other = {"result": "notseen", "target": "999", "soft": "0", "sight_state": "off", "pos": ps3,
                 "clicked_target": "0"}
    key_none = {"result": "notseen", "target": "0", "soft": "0", "sight_state": "off", "pos": ps3,
                "clicked_target": "0"}
    lab_win = {"result": "window", "how": "click", "clicked_target": "1", "target": "101", "soft": "101",
               "sight_state": "off", "pos": ps3, "stand": ps3 + ",90.0"}
    lab_fail = {"result": "notseen", "target": "0", "soft": "0", "sight_state": "nolabel", "pos": ps3,
                "clicked_target": "0"}
    key_win = {"result": "window", "how": "key", "clicked_target": "0", "target": "0", "soft": "101",
               "sight_state": "off", "pos": ps3, "stand": ps3 + ",90.0"}

    def visit3(answers, name):
        st_ = _Stub21(answers)
        d_ = Driver(m3, st_, Log(os.path.join(md3, "21_%s.log" % name), echo=False), dict(c3), md3)
        d_.pos = (sp3[0], sp3[1], 0.0)
        d_.go_to = lambda *a, **k: ("arrived", "")
        d_._targets = read_targets(m3)
        stt_ = d_.visit(t101)
        lt_ = open(os.path.join(md3, "21_%s.log" % name), encoding="utf-8").read()
        return stt_, st_.calls, d_, lt_

    def sights(calls):
        return [int(c_.get("sight") or 0) for c_ in calls]
    s1, c1, d1_, l1 = visit3([key_none, lab_win], "v1")
    check("21: no record yet: the key first, the label as the retry (sights %s, %s)" % (sights(c1), s1[0]),
          sights(c1) == [0, 4] and s1[0] == "visited")
    s2, c2, d2_, l2 = visit3([lab_win], "v2")
    check("21: the label opened it here last time: the label first, one call (sights %s, max steps %s, %s), stat %s, "
          "log line" % (sights(c2), [c_.get("max_steps") for c_ in c2], s2[0], d2_.stats.get("label_first")),
          sights(c2) == [4] and c2[0].get("max_steps") == 0 and s2[0] == "visited" and
          d2_.stats.get("label_first") == 1 and d2_.stats.get("label_first_ok") == 1 and "the label first" in l2)
    s3, c3_, d3_, l3 = visit3([lab_fail, key_win], "v3")
    check("21: the label first answers notseen: the key second opens it (sights %s, %s), stats %s/%s" % (
        sights(c3_), s3[0], d3_.stats.get("label_first_key_second"), d3_.stats.get("label_first_key_ok")),
        sights(c3_) == [4, 0] and s3[0] == "visited" and d3_.stats.get("label_first_key_second") == 1 and
        d3_.stats.get("label_first_key_ok") == 1 and "the key as the second try" in l3)
    s4, c4, d4_, l4 = visit3([key_win], "v4")
    check("21: the key opened it last time: the key first, one call (sights %s, %s; log '%s')" % (
        sights(c4), s4[0], "the key first" in l4), sights(c4) == [0] and s4[0] == "visited" and "the key first" in l4)
    s5, c5, d5_, l5 = visit3([key_other, lab_fail], "v5")
    s6, c6, d6_, l6 = visit3([lab_win], "v6")
    check("21: the key answered notseen with another target (target=999) and the label retry failed: next time the "
          "label first (sights %s then %s)" % (sights(c5), sights(c6)), sights(c5) == [0, 4] and sights(c6) == [4])
    m7, md7 = navsim.sim_setup(w, fresh=True)
    meth_none = Driver(m7, _Stub21([]), Log(os.path.join(md7, "21_v7.log"), echo=False), dict(c3), md7).ia_method_at(
        "101", sp3)
    old_ln = ("interact2 result=window npc=101 win=0x0020 itype=3 stand=%s,90.0 steps=0 how=key presses=1 clicks=0 "
              "wrong=0 closed=1 dist_yd=4.10 soft_seen=1 stalled_steps=0 pos=%s facing=90.0" % (ps3, ps3))
    navmap.append_tsv(m7.path("visits.tsv"), ["t", "session", "npc_id", "result", "x", "y", "est", "line"],
                      [["2026-11-14 20:47:20", "s", "101", "window", "%.4f" % sp3[0], "%.4f" % sp3[1], "-", old_ln]])
    meth_old = Driver(m7, _Stub21([]), Log(os.path.join(md7, "21_v7.log"), echo=False), dict(c3), md7).ia_method_at(
        "101", sp3)
    far_ = Driver(m7, _Stub21([]), Log(os.path.join(md7, "21_v7.log"), echo=False), dict(c3), md7).ia_method_at(
        "101", w.to_pct(30.0, 15.4))
    check("21: ia_method_at: no rows -> %s; an old line without sight_state / clicked_target -> %s; 10 yd away -> "
          "%s" % (
        meth_none[0], meth_old[0], far_[0]), meth_none[0] is None and meth_old[0] == "key" and far_[0] is None)
    c8 = dict(c3, spot_method_memory=False)
    st8 = _Stub21([key_win])
    d8 = Driver(m3, st8, Log(os.path.join(md3, "21_v8.log"), echo=False), c8, md3)
    d8.pos = (sp3[0], sp3[1], 0.0)
    d8.go_to = lambda *a, **k: ("arrived", "")
    d8._targets = read_targets(m3)
    visit3([lab_win], "v8a")
    d8.visit(t101)
    check("21: spot_method_memory False: the key first although the label opened it last time (sights %s)" % sights(
        st8.calls), sights(st8.calls) == [0])

    # ---------------- 4: the executor's single-driver lock ----------------
    refused = ("character check OFF for this run (anychar)\nanother helper process is already driving the character "
               "(hunt.exe, guard.exe, nav_test.exe or wowhelper.exe): nothing sent\n")
    d9 = os.path.join(tmp, "r21_lock")
    os.makedirs(d9, exist_ok=True)

    def lock_exec(n_refuse, name, bwstop=None, bw_present=False, free_when_made=False):
        c_ = default_config()
        c_["outdir"] = d9
        c_["prefix_steps"] = ["anychar"]
        if bwstop is not None:
            c_["driver_lock_bwstop"] = bwstop
        logp = os.path.join(d9, "%s.log" % name)
        if os.path.exists(logp):
            os.remove(logp)
        lg_ = Log(logp, echo=False)
        ex_ = LiveExecutor(c_, lg_)
        # bwrace: never the real wowhelper/BARWATCH_STOP in a test
        ex_.bwstop_path = os.path.join(d9, "BARWATCH_STOP_%s" % name)
        if os.path.exists(ex_.bwstop_path):
            os.remove(ex_.bwstop_path)
        if bw_present:
            open(ex_.bwstop_path, "a").close()
        st_ = {"t": 100.0, "calls": 0, "slept": []}
        ex_.clock = lambda: st_["t"]

        def sleep_(s):
            st_["slept"].append(s)
            st_["t"] += s
        ex_.sleep = sleep_

        def once(cmd, shown, timeout):
            st_["calls"] += 1
            st_["t"] += 0.2
            if free_when_made:
                # bwrace: a fake monitor holds the lock until it sees the stop file (it ends within one pass)
                if not os.path.exists(ex_.bwstop_path):
                    return refused
            elif n_refuse is None or st_["calls"] <= n_refuse:
                return refused
            if cmd[-1].endswith(";hud"):
                return "hud result=ok ok=1 map=1453 pos=50.0000,60.0000 heading=10.0 flags1=0x407 hash=1\n"
            return "navchar result=ok\nwalkmode result=ok state=run\n"
        ex_._run_once = once
        return ex_, st_, logp
    # bwrace: the stop file is in place here (as navgo.sh leaves it), so the round-21 lines are unchanged
    ex9, st9, lp9 = lock_exec(1, "one", bw_present=True)
    r9 = ex9._step("walkmode:run", "walkmode", 20)
    l9 = open(lp9, encoding="utf-8").read()
    check("21: one refusal: waited 1.5 s once and ran the same command again (%s, calls %d, slept %s, retries %s), "
          "log line" % (r9.get("result"), st9["calls"], st9["slept"], getattr(ex9, "lock_retries", 0)),
          r9.get("result") == "ok" and st9["calls"] == 2 and st9["slept"] == [1.5] and ex9.lock_retries == 1 and
          "executor refused: another helper holds the driver lock; retry 1 of 8" in l9)
    ex9b, st9b, lp9b = lock_exec(2, "two")
    h9 = ex9b.hud()
    check("21: two refusals on hud: retried twice, then the position (%s, calls %d, waited %.1f s)" % (
        (h9.get("x"), h9.get("y")), st9b["calls"], ex9b.lock_wait_s),
        h9.get("ok") and abs(h9.get("x", 0) - 50.0) < 1e-6 and st9b["calls"] == 3 and
        abs(ex9b.lock_wait_s - 3.0) < 1e-6)
    ex9c, st9c, lp9c = lock_exec(None, "always")
    hs_ = None
    try:
        ex9c._step("walkmode:run", "walkmode", 20)
    except HardStop as e:
        hs_ = e
    # bwrace: the stop file was missing, so it was created at the first refusal and the call waited 4 more retries
    check("21: always refused: 8 (+4 after BARWATCH_STOP was created) retries, then hard stop driverlock naming the "
          "processes and 'nothing was sent' (%s: %s; calls %d)" % (
              hs_.result if hs_ else "-", hs_.message[:150] if hs_ else "-", st9c["calls"]),
          hs_ is not None and hs_.result == "driverlock" and "hunt.exe, guard.exe" in hs_.message and
          "nothing was sent" in hs_.message and st9c["calls"] == 13 and
          "not the hand-play monitor" in hs_.message and os.path.exists(ex9c.bwstop_path))
    # bwrace: a second call in the same process after that hard stop (the walkmode:run of the cleanup): 8 retries
    c9c = st9c["calls"]
    hs2_ = None
    try:
        ex9c._step("walkmode:run", "walkmode", 20)
    except HardStop as e:
        hs2_ = e
    check("bwrace: after a driverlock hard stop the next call waits the plain 8 retries (calls %d)" % (
        st9c["calls"] - c9c), hs2_ is not None and hs2_.result == "driverlock" and st9c["calls"] - c9c == 9)
    # bwrace: switch off -> exactly the round-21 behaviour (9 calls, the old message, no file)
    ex9d, st9d, lp9d = lock_exec(None, "always_off", bwstop=False)
    hs_d = None
    try:
        ex9d._step("walkmode:run", "walkmode", 20)
    except HardStop as e:
        hs_d = e
    l9d = open(lp9d, encoding="utf-8").read()
    check("bwrace: driver_lock_bwstop false: 8 retries, the round-21 message, no stop file, no new log line (calls %d)"
          % st9d["calls"],
          hs_d is not None and st9d["calls"] == 9 and "Stop the other helper, then resume. Last output: " in
          hs_d.message and not os.path.exists(ex9d.bwstop_path) and "BARWATCH_STOP" not in l9d and
          not getattr(ex9d, "lock_bw_made", 0))
    # bwrace: the stop file already in place (another helper, not the monitor): nothing created, 8 retries as before
    ex9e, st9e, lp9e = lock_exec(None, "always_present", bw_present=True)
    hs_e = None
    try:
        ex9e._step("walkmode:run", "walkmode", 20)
    except HardStop as e:
        hs_e = e
    l9e = open(lp9e, encoding="utf-8").read()
    check("bwrace: stop file already there: 8 retries, the round-21 message, no new log line (calls %d)" % st9e["calls"],
          hs_e is not None and st9e["calls"] == 9 and "Stop the other helper, then resume. Last output: " in
          hs_e.message and "BARWATCH_STOP" not in l9e)
    # bwrace: the 01:41 case: the monitor had deleted the stop file and holds the lock until it sees the file again
    ex9f, st9f, lp9f = lock_exec(None, "monitor", free_when_made=True)
    r9f = ex9f._step("walkmode:run", "walkmode", 20)
    l9f = open(lp9f, encoding="utf-8").read()
    check("bwrace: monitor started in between: the stop file created again, one retry, the walk goes on, one plain "
          "line, counted (%s, calls %d, made %s, restops %s)" % (
              r9f.get("result"), st9f["calls"], getattr(ex9f, "lock_bw_made", 0), getattr(ex9f, "lock_bw_restops", 0)),
          r9f.get("result") == "ok" and st9f["calls"] == 2 and st9f["slept"] == [1.5] and
          ex9f.lock_bw_made == 1 and ex9f.lock_bw_restops == 1 and os.path.exists(ex9f.bwstop_path) and
          "the hand-play monitor had started in between; stopped it again; going on" in l9f and
          "retry 1 of 12" in l9f)
    ok_line = refused + "walkmode result=ok state=run\n"
    check("21: lock_refused: refusal + no result line -> refused (%r); with the step's result line -> not refused; "
          "other output -> not refused" % lock_refused(refused, ["walkmode:run"]),
          lock_refused(refused, ["walkmode:run"]) and not lock_refused(ok_line, ["walkmode:run"]) and
          not lock_refused("walkmode result=ok\n", ["walkmode:run"]))
    exd = LiveExecutor(dict(default_config(), outdir=d9, prefix_steps=["anychar"]), Log(os.path.join(d9, "d.log"),
                                                                                         echo=False), dry_run=True)
    check("21: --dry-run is not affected (%s)" % exd._step("walkmode:run", "walkmode", 20).get("result"),
          exd._step("walkmode:run", "walkmode", 20).get("result") == "dryrun")
    # the time account: a wait inside a call is standing
    acc_ = []

    class _E(object):
        def __init__(self):
            self.t = 0.0
            self.lock_wait_s = 0.0

        def clock(self):
            return self.t

        def hud(self):
            self.t += 2.0
            self.lock_wait_s += 1.5
            return {"ok": True}
    te_ = _TimedExec(_E(), lambda n, r, s: acc_.append((n, s)))
    te_.hud()
    check("21: the time account: 2.0 s around a hud call with 1.5 s of lock waits counts 0.5 s as executor time (%s)" %
          acc_, len(acc_) == 1 and abs(acc_[0][1] - 0.5) < 1e-9)


T20_PLACES = (("bank bridge stop 17:58", 48.8156, 62.7116), ("canal bridge stop 20:59 leg 3", 68.5328, 51.6320),
              ("... edge 68.3381,51.2261", 68.3381, 51.2261), ("canal bridge stop 20:59 leg 4", 68.4352, 51.4616),
              ("... edge 68.3486,51.1381", 68.3486, 51.1381), ("canal bridge stop 21:03", 68.4636, 51.4020),
              ("... edge 68.2714,50.9832", 68.2714, 50.9832))
T20_STREETS = ((62.2252, 30.5016), (63.7848, 80.7144), (40.9700, 44.9850), (75.2200, 63.0600), (43.8400, 54.2200),
               (62.8972, 32.8884), (64.0476, 66.8708))


def run_tests_20(check, tmp):
    """Round 20: trusted stretches of recorded lines (bridge stretches by water on both sides, demonstration lines):
    noedge in plans and legs, an edgeahead / voidahead there walked on once; the character in the world against the
    configured one; stalls after dropped keys and keylost walked on without records; campaign --revisit, the time
    account, the stuck-place guard; the stand options without the whole-graph search (E)."""
    import navsim

    class _Fake20(_Fake16):
        """_Fake16 with wait() (keylost)."""
        def wait(self, seconds):
            self.t += seconds
            self.waited = getattr(self, "waited", 0.0) + seconds
    cfg = default_config()
    cfg["explore_enabled"] = False
    cfg5 = dict(cfg, leg_seed_yd=150.0, leg_max_yd=400.0)
    # ---------------- A: synthetic bridge (trace seed) and demonstration line ----------------
    line_e = [(100.0 + k, 100.0) for k in range(61)]
    wat_both = [(120.0 + k, 103.5) for k in range(21)] + [(120.0 + k, 96.5) for k in range(21)]
    d1 = os.path.join(tmp, "r20_bridge")
    m1 = _t18_map(d1, [line_e], wat_both)
    on_ = {}
    for xq in (100.0, 110.0, 117.0, 130.0, 143.0, 150.0, 160.0):
        nn = [i for d_, i in m1.nodes_near(xq, 100.0, 0.6) if m1.gkind[i] == navmap.SEED]
        on_[xq] = bool(nn) and m1.node_on_bridge(nn[0])
    check("20: synthetic bridge (water both sides at x 120-140, margin 4): bridge stretch at %s" % on_,
          on_ == {100.0: False, 110.0: False, 117.0: True, 130.0: True, 143.0: True, 150.0: False, 160.0: False})
    P1 = m1.plan((50.0, 50.0), (80.0, 50.0), final_walk=False)
    ex1 = [q for q in P1.points[1:] if "explore" in q["flags"]]
    exb = [b for a, b in zip(P1.points, P1.points[1:]) if "explore" in b["flags"] and
           118.0 <= (a["x"] + b["x"]) <= 142.0]
    check("20: ... a plan across it: every explore segment on the deck carries noedge, trusted bridge (%s)" % sorted(
        set((" ".join(q["flags"]), q.get("trusted")) for q in ex1)),
        P1.ok and exb and all("noedge" in q["flags"] and q.get("trusted") == "bridge" for q in exb))
    segs1 = [(a["x"] * 2.0, b["x"] * 2.0, "noedge" in b["flags"], "explore" in b["flags"])
             for a, b in zip(P1.points, P1.points[1:])]
    check("20: ... a segment only partly on the stretch is split there: noedge only on segments within the stretch "
          "(112-148 yd), explore without noedge before it (%s)" % [(round(a_, 1), round(b_, 1), ne_)
                                                                    for a_, b_, ne_, _e in segs1],
          all(112.0 <= min(a_, b_) and max(a_, b_) <= 148.0 for a_, b_, ne_, _e in segs1 if ne_) and
          any(e_ and not ne_ and max(a_, b_) <= 117.0 for a_, b_, ne_, e_ in segs1))
    lg1, full1 = navmap.cut_leg(m1, P1.points, 8.0, 150.0, 400.0)
    l1 = sum(m1.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(lg1, lg1[1:]))
    check("20: ... a bridge stretch of a trace seed is still cut like explore ground (leg %.1f yd, full "
          "%s)" % (l1, full1),
          not full1)
    wat_one = [(100.0 + k, 103.5) for k in range(61)]
    d2 = os.path.join(tmp, "r20_oneside")
    m2 = _t18_map(d2, [line_e], wat_one)
    P2 = m2.plan((50.0, 50.0), (80.0, 50.0), final_walk=False)
    check("20: water on ONE side only (trace seed, recorded one way): no bridge, explore without noedge (%s)" % sorted(
        set(" ".join(q["flags"]) for q in P2.points[1:])),
        P2.ok and all("explore" in q["flags"] and "noedge" not in q["flags"] for q in P2.points[1:]) and
        not any(m2.node_on_bridge(i) for i in range(len(m2.gx))))
    d3 = os.path.join(tmp, "r20_demo")
    m3 = _t18_map(d3, [line_e], wat_one, segname="demo_t20")
    P3 = m3.plan((50.0, 50.0), (80.0, 50.0), final_walk=False)
    check("20: the same line from a demonstration recording (seed:demo_...): explore noedge, trusted demo "
          "(%s)" % sorted(
        set((" ".join(q["flags"]), q.get("trusted")) for q in P3.points[1:])),
        P3.ok and all("explore" in q["flags"] and "noedge" in q["flags"] and q.get("trusted") == "demo"
                      for q in P3.points[1:]))
    lg3, full3 = navmap.cut_leg(m3, P3.points, 8.0, 150.0, 400.0)
    l3 = sum(m3.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(lg3, lg3[1:]))
    check("20: ... cut like seed ground walked both ways, not after 8 yd (%.1f yd, full %s)" % (l3, full3),
          full3 and l3 > 50.0)
    check("20: trust_at: demo line %s, bridge %s, trace line away from water %s" % (
        m3.trust_at(110.0, 100.0), m1.trust_at(130.0, 100.0), m1.trust_at(104.0, 100.0)),
        m3.trust_at(110.0, 100.0) == "demo" and m1.trust_at(130.0, 100.0) == "bridge" and
        m1.trust_at(104.0, 100.0) is None)

    # ---------------- A3: the driver on a trusted stretch ----------------
    def drv20(m_, name, script, cfg_=None, start=(50.0, 50.0)):
        ex_ = _Fake20(os.path.join(tmp, "r20_%s_exec" % name), 9918, start, script)
        dv_ = Driver(m_, ex_, Log(os.path.join(m_.dir, "drive_%s.log" % name), echo=False), dict(cfg_ or cfg5), m_.dir)
        dv_.pos = (start[0], start[1], 0.0)
        return ex_, dv_

    def logt(m_, name):
        p_ = os.path.join(m_.dir, "drive_%s.log" % name)
        return open(p_, encoding="utf-8").read() if os.path.exists(p_) else ""

    def edge_at(px, ex_x):
        def f(ex, rt):
            return "edgeahead", px, 50.0, {"edge": "%.4f,%.4f" % (ex_x, 50.0), "mmshot": "walk2_20_mm.png"}
        return f

    def edge_end(ex, rt):
        # 1 yd before the leg's end (the leg over the bridge is cut after 8 yd of explore), the edge at its end
        lx = rt["points"][-1]["x"]
        return "edgeahead", lx - 0.5, 50.0, {"edge": "%.4f,%.4f" % (lx, 50.0), "mmshot": "walk2_20_mm.png"}

    def edge_start(ex, rt):
        # where the leg starts (the same place as the stop before), the edge 2 yd ahead
        sx_ = rt["points"][0]["x"]
        return "edgeahead", sx_ + 0.1, 50.0, {"edge": "%.4f,%.4f" % (sx_ + 1.0, 50.0)}
    m1 = _t18_map(d1, [line_e], wat_both)
    ex_, dv_ = drv20(m1, "edge1", [edge_end], start=(60.0, 50.0))
    st_, in_ = dv_.go_to((80.0, 50.0), dv_.new_budget(), "t20", final_walk=False)
    lt_ = logt(m1, "edge1")
    er_ = [r for r in navmap.read_tsv(m1.path("open.tsv")) if r.get("src", "").startswith("edge:")]
    check("20: an edgeahead on a bridge stretch of a recorded line: walked on (%s, %d walks), stat edge_bridge_passed "
          "%s, "
          "no E cells (%d), nothing closed (%d), log line (%s), the next leg carries noedge there (%s)" % (
              st_, len(ex_.walks), dv_.stats.get("edge_bridge_passed"), len(er_),
              len(navmap.read_tsv(m1.path("closed_edges.tsv"))),
              "on a bridge stretch of a recorded line: edge test off there" in lt_,
              [" ".join(q["flags"]) for q in ex_.walks[1][1:]] if len(ex_.walks) > 1 else "-"),
          st_ == "arrived" and dv_.stats.get("edge_bridge_passed") == 1 and not er_ and
          not navmap.read_tsv(m1.path("closed_edges.tsv")) and
          "on a bridge stretch of a recorded line: edge test off there" in lt_ and
          all("noedge" in q["flags"] for q in ex_.walks[1][1:] if "explore" in q["flags"]))
    m1 = _t18_map(d1, [line_e], wat_both)
    ex_, dv_ = drv20(m1, "edge2", [edge_end, edge_start], start=(60.0, 50.0))
    bud_ = dv_.new_budget()
    st_, in_ = dv_.go_to((80.0, 50.0), bud_, "t20", final_walk=False)
    check("20: ... a second edgeahead at the same place ends the trip with a text that says so (%s: "
          "%s)" % (st_, in_[:110]),
          st_ == "failed" and "second edgeahead" in in_ and "on a trusted stretch" in in_ and len(ex_.walks) == 2 and
          bud_.get("mm_trusted_end") and bud_["waterahead"] == 0)
    m1 = _t18_map(d1, [line_e], wat_both)
    ex_, dv_ = drv20(m1, "edge3", [edge_at(51.5, 52.5)])
    st_, in_ = dv_.go_to((80.0, 50.0), dv_.new_budget(), "t20", final_walk=False)
    check("20: an edgeahead on the same recorded line away from the water: edge_on_recorded_line as in round 18 (%s: "
          "%s)"
          % (st_, in_[:70]), st_ == "failed" and in_.startswith("edge_on_recorded_line") and "trusted" not in in_ and
          not dv_.stats.get("trusted_passed"))

    def void_at(px):
        def f(ex, rt):
            return "voidahead", px, 50.0, {"void_at_yd": "5.5"}
        return f
    m3 = _t18_map(d3, [line_e], wat_one, segname="demo_t20")
    ex_, dv_ = drv20(m3, "void1", [void_at(55.0)])
    bud_ = dv_.new_budget()
    st_, in_ = dv_.go_to((80.0, 50.0), bud_, "t20", final_walk=False)
    check("20: a voidahead on a demonstrated line (recorded one way): walked on, not counted in the water / void "
          "budget "
          "(%s, budget %d, passed %s)" % (st_, bud_["waterahead"], dv_.stats.get("trusted_passed")),
          st_ == "arrived" and bud_["waterahead"] == 0 and dv_.stats.get("trusted_passed") == 1 and
          dv_.stats.get("voidahead_trusted_demo") == 1)
    m3 = _t18_map(d3, [line_e], wat_one, segname="demo_t20")
    ex_, dv_ = drv20(m3, "void2", [void_at(55.0), void_at(55.1)])
    bud_ = dv_.new_budget()
    st_, in_ = dv_.go_to((80.0, 50.0), bud_, "t20", final_walk=False)
    check("20: ... a second voidahead at the same place ends the target (%s: %s)" % (st_, in_[:90]),
          st_ == "failed" and "second voidahead" in in_ and "on a trusted stretch" in in_ and
          bud_.get("mm_trusted_end"))
    m2 = _t18_map(d2, [line_e], wat_one)
    ex_, dv_ = drv20(m2, "void3", [void_at(55.0)] * 4)
    bud_ = dv_.new_budget()
    st_, in_ = dv_.go_to((80.0, 50.0), bud_, "t20", final_walk=False)
    check("20: voidahead on a trace seed beside water (not trusted): counted as before, the budget ends it (%s: %s)" % (
        st_, in_[:60]), st_ == "failed" and "water / void ahead 3 times" in in_ and not dv_.stats.get("trusted_passed"))
    # the grants: explore points near a place walked on get noedge, others not
    dv_._trusted_grants = [{"pos": (60.0, 50.0), "edge": None}]
    lgq = [{"x": 50.0, "y": 50.0, "flags": []}, {"x": 58.0, "y": 50.0, "flags": ["explore"]},
           {"x": 75.0, "y": 50.0, "flags": ["explore"]}, {"x": 75.0, "y": 70.0, "flags": ["explore"]}]
    ng_ = dv_.apply_trusted_grants(lgq)
    check("20: grants: explore points whose segment passes within 12 yd of the place get noedge (%d: %s)" % (
        ng_, [" ".join(q["flags"]) for q in lgq[1:]]),
        ng_ == 2 and "noedge" in lgq[1]["flags"] and "noedge" in lgq[2]["flags"] and "noedge" not in lgq[3]["flags"])

    # ---------------- A: the real map (refreshed data copy) ----------------
    real = os.path.isdir(os.path.join(navmap.NAVROOT, "1453"))
    if not real:
        print("20: no data/nav/1453 here; the real-map tests are skipped")
    else:
        dst = os.path.join(HERE, "tmp", "r20_real", "1453")
        mr = test_map_copy(dst)
        mr.build_cache_enabled = False
        mr.build()
        got_ = []
        for name, x, y in T20_PLACES:
            wx, wy = mr.to_yd(x, y)
            nn = [i for d_, i in mr.nodes_near(wx, wy, 1.5) if mr.gkind[i] == navmap.SEED and mr.galive[i]]
            got_.append((name, bool(nn) and any(mr.node_on_bridge(i) for i in nn[:3]), mr.trust_at(wx, wy)))
        print("20: the places of the evening of 2026-11-17: %s" % got_)
        check("20: real map: the four stop places (and their edge points) lie on bridge stretches (%s)" % [
            g[0] for g in got_ if not g[1]], all(g[1] for g in got_))
        sg_ = []
        for (x, y) in T20_STREETS:
            wx, wy = mr.to_yd(x, y)
            nn = [i for d_, i in mr.nodes_near(wx, wy, 1.5) if mr.gkind[i] == navmap.SEED and mr.galive[i]]
            sg_.append(((x, y), bool(nn), any(mr.node_on_bridge(i) for i in nn)))
        print("20: street points (point, on a recorded line, bridge): %s" % sg_)
        check("20: real map: %d street points on recorded lines away from water are not bridge stretches (%s)" % (
            len(sg_), [s_[0] for s_ in sg_ if s_[2] or not s_[1]]), all(s_[1] and not s_[2] for s_ in sg_))
        wwx, wwy = mr.to_yd(49.4308, 61.9332)
        print("20: canal-side walkway point 49.4308,61.9332: bridge stretch %s, trust %s" % (
            any(mr.node_on_bridge(i) for d_, i in mr.nodes_near(wwx, wwy, 1.0) if mr.gkind[i] == navmap.SEED),
            mr.trust_at(wwx, wwy)))
        vx, vy = mr.to_yd(49.1033, 60.4761)
        check("20: real map: the voidahead place of 23:52 (route point 49.1033,60.4761) lies on a demonstrated line "
              "(%s)" %
              mr.trust_at(vx, vy), mr.trust_at(vx, vy) == "demo")
        # plans across each bridge, both ways. Round 21: the check says what the rule promises, whichever of two
        # parallel lines the planner takes: on an explore segment within 8 yd of a stop place, no run of points (every
        # 0.5 yd) 1 yd or longer with a live bridge-stretch node of any recorded line within reach (SEED_ON_LINE_YD +
        # 0.3; nodes found directly, not through trust_at) lies on a segment without noedge (shorter runs join the
        # part beside them: segment_trust_parts)
        reach_ = navmap.SEED_ON_LINE_YD + 0.3

        def bridge_run(ax_, ay_, bx_, by_, wx, wy):
            L_ = math.hypot(bx_ - ax_, by_ - ay_)
            n_ = max(1, int(L_ / 0.5))
            run0 = None
            for k_ in range(n_ + 1):
                px_, py_ = ax_ + (bx_ - ax_) * k_ / n_, ay_ + (by_ - ay_) * k_ / n_
                on_ = math.hypot(px_ - wx, py_ - wy) <= 8.0 and any(
                    mr.gkind[i] == navmap.SEED and mr.galive[i] and mr.node_on_bridge(i)
                    for _d, i in mr.nodes_near(px_, py_, reach_))
                if not on_:
                    run0 = None
                    continue
                if run0 is None:
                    run0 = k_
                if (k_ - run0) * L_ / n_ >= 1.0 - 1e-9:
                    return mr.to_pct(px_, py_)
            return None
        bad_ = []
        info_ = []
        nplan = 0
        for name, x, y in T20_PLACES[0:2] + T20_PLACES[3:4] + T20_PLACES[5:6]:
            wx, wy = mr.to_yd(x, y)
            nn = [i for d_, i in mr.nodes_near(wx, wy, 1.5) if mr.gkind[i] == navmap.SEED and mr.galive[i]]
            ids_ = list(mr.line_nodes(mr.gpoly[nn[0]]))
            k_ = ids_.index(nn[0])
            A_ = mr.to_pct(mr.gx[ids_[max(0, k_ - 20)]], mr.gy[ids_[max(0, k_ - 20)]])
            B_ = mr.to_pct(mr.gx[ids_[min(len(ids_) - 1, k_ + 20)]], mr.gy[ids_[min(len(ids_) - 1, k_ + 20)]])
            for (s_, g_) in ((A_, B_), (B_, A_)):
                Pq = mr.plan(s_, g_, final_walk=False)
                nplan += 1
                if not Pq.ok:
                    bad_.append((name, "no plan"))
                    continue
                for a_, b_ in zip(Pq.points, Pq.points[1:]):
                    if "explore" not in b_["flags"] or "noedge" in b_["flags"]:
                        continue
                    ax_, ay_ = mr.to_yd(a_["x"], a_["y"])
                    bx_, by_ = mr.to_yd(b_["x"], b_["y"])
                    if navmap.dist_pt_seg(wx, wy, ax_, ay_, bx_, by_) > 8.0:
                        continue
                    info_.append((name, b_["x"], b_["y"]))
                    br_ = bridge_run(ax_, ay_, bx_, by_, wx, wy)
                    if br_ is not None:
                        bad_.append((name, "segment to %.4f,%.4f" % (b_["x"], b_["y"]), "bridge at %.4f,%.4f" % br_))
        check("20: real map: %d plans across the bridges (both ways): within 8 yd of the stop places every explore "
              "stretch beside a bridge-stretch node (any line, 1 yd or longer) carries noedge (round 21 wording; "
              "%s)" % (
                  nplan, bad_ or "none"), not bad_ and nplan == 8)
        print("20: explore segments without noedge within 8 yd of the stop places (round 20 wording, information "
              "only: depends on the line the planner takes): %s" % (info_ or "none"))
        # the bridge clusters of the whole map
        nodes_ = [i for i in range(len(mr.gx)) if mr.gkind[i] == navmap.SEED and mr.galive[i] and mr.node_on_bridge(i)]
        runs_ = []      # contiguous runs of bridge-stretch nodes along one line
        for i in nodes_:
            if runs_ and runs_[-1][-1] == i - 1 and mr.gpoly[i] == mr.gpoly[i - 1]:
                runs_[-1].append(i)
            else:
                runs_.append([i])
        cl_ = []        # runs joined into one cluster when two of their nodes lie within 4 yd
        for rn in runs_:
            hit = [c_ for c_ in cl_ if any(math.hypot(mr.gx[i] - mr.gx[j], mr.gy[i] - mr.gy[j]) <= 4.0
                                           for i in rn[::2] + [rn[-1]] for j in c_["n"][::2] + [c_["n"][-1]])]
            new_ = {"n": list(rn), "runs": [rn]}
            for c_ in hit:
                new_["n"] += c_["n"]
                new_["runs"] += c_["runs"]
                cl_.remove(c_)
            cl_.append(new_)
        longest = 0.0
        for c_ in cl_:
            c_["len"] = max(abs(mr.garc[rn[-1]] - mr.garc[rn[0]]) for rn in c_["runs"])
            longest = max(longest, c_["len"])
            xs_ = [mr.to_pct(mr.gx[i], mr.gy[i]) for i in c_["n"]]
            c_["c"] = (sum(p_[0] for p_ in xs_) / len(xs_), sum(p_[1] for p_ in xs_) / len(xs_))
        print("20: bridge stretches on map 1453: %d seed nodes (of %d), %d clusters:" % (
            len(nodes_), sum(1 for i in range(len(mr.gx)) if mr.gkind[i] == navmap.SEED and mr.galive[i]), len(cl_)))
        for c_ in sorted(cl_, key=lambda q: -len(q["n"])):
            print("   %.4f,%.4f  %d nodes in %d run(s), longest run along one line %.1f yd" % (
                c_["c"][0], c_["c"][1], len(c_["n"]), len(c_["runs"]), c_["len"]))
        check("20: real map: the bridge stretches form a handful of clusters (%d), none longer than 60 yd along a line "
              "(longest %.1f yd: canal bridges, not walkways)" % (len(cl_), longest), 3 <= len(cl_) <= 15 and
              longest <= 60.0)
        # (E) stand options and plans for real targets: the code before round 20 against this one
        _t20_stand_compare(check, mr, dst)
        del mr
        gc_collect()

    # ---------------- B: the character in the world ----------------
    old_root = navsim.SIMROOT
    navsim.SIMROOT = os.path.join(tmp, "r20_sim")
    try:
        _tests_20_sim(check, tmp, navsim, cfg)
    finally:
        navsim.SIMROOT = old_root

    # ---------------- C: dropped keys ----------------
    lineL = [(100.0 + k, 100.0) for k in range(301)]

    def kstall(dx, kl="3"):
        def f(ex, rt):
            x = 50.0 + dx
            return "stall", x, 50.0, {"stall": "%.4f,%.4f,0.0" % (x, 50.0), "contact": "block", "keylost": kl}
        return f
    d6 = os.path.join(tmp, "r20_kstall")
    m6 = _t18_map(d6, [lineL])
    ex6, dv6 = drv20(m6, "k1", [kstall(10.0)], dict(cfg5, detours_enabled=True))
    st6, i6 = dv6.go_to((200.0, 50.0), dv6.new_budget(), "t20", final_walk=False)
    lt6 = logt(m6, "k1")
    check("20: a stall after dropped keys (keylost=3) on SEED ground: no stalls.tsv row (%d), no closed place (%d), no "
          "failed edge, no detour; one back-off (%d); the same plan again (kept %s); arrived (%s); stat %s; log "
          "line" % (
              len(navmap.read_tsv(m6.path("stalls.tsv"))), len(navmap.read_tsv(m6.path("closed_places.tsv"))),
              ex6.backoffs, dv6.stats.get("kept_plan_legs"), st6, dv6.stats.get("stall_after_keylost")),
          st6 == "arrived" and not navmap.read_tsv(m6.path("stalls.tsv")) and
          not navmap.read_tsv(m6.path("closed_places.tsv")) and not navmap.read_tsv(m6.path("detours.tsv")) and
          ex6.backoffs == 1 and dv6.stats.get("stall_after_keylost") == 1 and
          dv6.stats.get("kept_plan_legs", 0) >= 1 and
          "stall after dropped keys (keylost=3): walked again once before anything is recorded" in lt6)
    m6 = _t18_map(d6, [lineL])
    ex6, dv6 = drv20(m6, "k2", [kstall(10.0), kstall(10.5)], dict(cfg5, detours_enabled=False))
    st6, i6 = dv6.go_to((200.0, 50.0), dv6.new_budget(), "t20", final_walk=False)
    check("20: ... a second stall within 1.5 yd in the same command is handled as before (stalls.tsv %d, closed places "
          "%d, back-offs %d)" % (len(navmap.read_tsv(m6.path("stalls.tsv"))),
                                 len(navmap.read_tsv(m6.path("closed_places.tsv"))), ex6.backoffs),
          len(navmap.read_tsv(m6.path("stalls.tsv"))) == 1 and len(navmap.read_tsv(m6.path("closed_places.tsv"))) == 1
          and ex6.backoffs == 2 and dv6.stats.get("stall_after_keylost") == 1)
    m6 = _t18_map(d6, [lineL])
    ex6, dv6 = drv20(m6, "k3", [kstall(10.0, "0")], dict(cfg5, detours_enabled=False))
    dv6.go_to((200.0, 50.0), dv6.new_budget(), "t20", final_walk=False)
    check("20: the same stall without dropped keys: recorded as before (stalls.tsv %d, closed places %d)" % (
        len(navmap.read_tsv(m6.path("stalls.tsv"))), len(navmap.read_tsv(m6.path("closed_places.tsv")))),
        len(navmap.read_tsv(m6.path("stalls.tsv"))) == 1 and len(navmap.read_tsv(m6.path("closed_places.tsv"))) == 1 and
        not dv6.stats.get("stall_after_keylost"))

    def kres(ex, rt):
        x = rt["points"][0]["x"] + 4.0
        return "keylost", x, 50.0, {"keylost": "4"}
    m6 = _t18_map(d6, [lineL])
    ex6, dv6 = drv20(m6, "k4", [kres, kres], dict(cfg5))
    files0 = dict((fn, os.path.getsize(m6.path(fn))) for fn in ("stalls.tsv", "closed_places.tsv", "closed_edges.tsv",
                                                                "contacts.tsv", "detours.tsv", "open.tsv")
                  if os.path.exists(m6.path(fn)))
    st6, i6 = dv6.go_to((200.0, 50.0), dv6.new_budget(), "t20", final_walk=False)
    files1 = dict((fn, os.path.getsize(m6.path(fn))) for fn in files0)
    check("20: result keylost twice: waits %.1f s in all (1 s each by default), map files unchanged (%s), the next "
          "legs "
          "from the plan at hand (kept %s), arrived (%s)" % (
              getattr(ex6, "waited", 0.0), files0 == files1, dv6.stats.get("kept_plan_legs"), st6),
          st6 == "arrived" and abs(getattr(ex6, "waited", 0.0) - 2.0) < 1e-6 and files0 == files1 and
          dv6.stats.get("kept_plan_legs", 0) >= 2 and DEFAULT_CONFIG["keylost_retries"] == 5)


def gc_collect():
    import gc
    gc.collect()


def _t20_stand_compare(check, mr, dst):
    """(E) navmap.stand_options and the first plan for real targets: the code before round 20 (tmp/r20/before) on the
    same data copy against this code; plans compared without the round 20 flag noedge / key trusted."""
    import importlib.util
    bdir = os.path.join(HERE, "tmp", "r20", "before")
    if not os.path.isfile(os.path.join(bdir, "navmap.py")):
        print("20: no tmp/r20/before/navmap.py here; the before / after comparison is skipped")
        return
    rows = [r for r in read_targets(mr) if target_positions(r)]
    starts = [(52.8516, 44.8680), (63.7848, 80.7144), (62.2252, 30.5016), (48.8172, 59.9512)]
    picks = []
    for k, r in enumerate(rows[::max(1, len(rows) // 28)][:28]):
        picks.append((r, starts[k % len(starts)]))

    def run(mod, m_):
        out = []
        spots = mod.load_spots(m_)
        t0 = time.time()
        for r, st in picks:
            alt = target_positions(r)[0]
            opts = mod.stand_options(m_, alt, spots.get(r["npc_id"], []), (st[0], st[1], 0.0), max_n=3)
            o2 = [(round(o["goal"][0], 6), round(o["goal"][1], 6), o["why"], o["snap"], o.get("ambiguous"))
                  for o in opts]
            pl = None
            if opts:
                P_ = m_.plan(st, opts[0]["goal"], explore=False, goal_snap=opts[0]["snap"], final_walk=True)
                pl = (P_.ok, round(P_.length, 4), [(round(q["x"], 6), round(q["y"], 6), q["mode"],
                                                   tuple(sorted(f for f in q["flags"] if f != "noedge")))
                                                  for q in P_.points])
            out.append((r["npc_id"], o2, pl))
        return out, time.time() - t0
    # round 25: the route centring on parallel passes moves first plans on purpose; this comparison is about the
    # round 20 stand options and plans, so it runs with the centring off
    ce_ = getattr(mr, "centre_enabled", True)
    mr.centre_enabled = False
    try:
        after, ta = run(navmap, mr)
    finally:
        mr.centre_enabled = ce_
    spec = importlib.util.spec_from_file_location("navmap_r20_before", os.path.join(bdir, "navmap.py"))
    nb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nb)
    nb.NAVROOT = navmap.NAVROOT
    mb = nb.NavMap(1453, mapdir=dst)
    mb.build_cache_enabled = False
    mb.build()
    before, tb = run(nb, mb)
    del mb
    gc_collect()
    diff_o = [a[0] for a, b in zip(after, before) if a[1] != b[1]]
    diff_p = [a[0] for a, b in zip(after, before) if a[2] != b[2]]
    print("20 (E): stand options for %d targets: %.1f s before, %.1f s now" % (len(picks), tb, ta))
    check("20 (E): stand options of %d real targets from 4 start points: the same options in the same order as before "
          "round 20 (different: %s)" % (len(picks), diff_o or "none"), len(picks) >= 20 and not diff_o)
    check("20 (E): ... and the same first plans (points, modes, flags without noedge; centring off) (different: %s)" % (
        diff_p or "none"), not diff_p)


def _tests_20_sim(check, tmp, navsim, cfg):
    w = navsim.load_world("floors")
    gx, gy = w.to_pct(30.0, 11.5)

    def sim_go(name, hash_=12345, prefix=None, chars=None, later=None, dry=False):
        mg, mdg = navsim.sim_setup(w, fresh=True)
        mg.build()
        ex = navsim.SimExecutor(w, os.path.join(tmp, "r20_" + name))
        ex.hash = hash_
        if later is not None:
            real_hud = ex.hud
            cnt = [0]

            def hud2():
                cnt[0] += 1
                h_ = real_hud()
                if cnt[0] > 1:
                    h_["hash"] = later
                return h_
            ex.hud = hud2
        c_ = dict(cfg)
        c_["prefix_steps"] = list(prefix if prefix is not None else ["anychar", "navchar:22222"])
        c_["characters"] = chars or {}
        lp = os.path.join(tmp, "r20_%s.log" % name)
        dv = Driver(mg, ex, Log(lp, echo=False), c_, mdg)
        got = st = None
        try:
            dv.refresh_pos("start of go")
            st, _info = dv.go_to((gx, gy), dv.new_budget(), "go20", final_walk=False)
            dv.refresh_pos("end of go")
        except HardStop as e:
            got = e
        lt = open(lp, encoding="utf-8").read() if os.path.exists(lp) else ""
        return ex, dv, st, got, lt
    chars = {"123456": {"name": "hunter"}, "22222": {"name": "paladin"}}
    ex, dv, st, got, lt = sim_go("nohash", None)
    check("20 B: no hash in the hud line: nothing (%s, %s)" % (st, got and got.result), st == "arrived" and got is None)
    ex, dv, st, got, lt = sim_go("same", 22222, chars=chars)
    check("20 B: the configured character: nothing (%s, switched %s)" % (st, dv.stats.get("char_switched")),
          st == "arrived" and got is None and not dv.stats.get("char_switched"))
    ex, dv, st, got, lt = sim_go("switch", 123456, chars=chars)
    check("20 B: another character listed in config characters: used for this command (%s, prefix %s, stat %s, log %s)"
          % (st, dv.cfg["prefix_steps"], dv.stats.get("char_switched"),
             "character in the world: hunter (hash 123456); config.json has navchar:22222: using navchar:123456" in lt),
          st == "arrived" and got is None and dv.cfg["prefix_steps"] == ["anychar", "navchar:123456"] and
          dv.stats.get("char_switched") == 1 and
          "character in the world: hunter (hash 123456); config.json has navchar:22222: using navchar:123456 for this "
          "command" in lt)
    ex, dv, st, got, lt = sim_go("wrong", 99999, chars=chars)
    check("20 B: a character not listed: hard stop wrongchar before anything is sent (%s, walks %d): %s" % (
        got and got.result, ex.n, (got.message[:100] if got else "-")),
        got is not None and got.result == "wrongchar" and ex.n == 0 and "hash=99999" in got.message and
        "navchar:22222" in got.message and '"characters"' in got.message and "wrongchar" in NO_SEND_STOPS)
    ex, dv, st, got, lt = sim_go("change", 22222, chars=chars, later=123456)
    check("20 B: the character changes during the command: hard stop charchange at the next hud reading (%s)" % (
        got and got.result), got is not None and got.result == "charchange" and "charchange" in NO_SEND_STOPS)
    ex, dv, st, got, lt = sim_go("noprefix", 99999, prefix=["anychar"], chars=chars)
    check("20 B: no navchar step in the prefix (old config): nothing (%s, %s)" % (st, got and got.result),
          st == "arrived" and got is None)
    # --dry-run: the executor's printed command lines carry the character in use
    lcfg = dict(cfg)
    lcfg["prefix_steps"] = ["anychar", "navchar:22222", "navset:fallms:600"]
    lcfg["characters"] = chars
    lcfg["outdir"] = os.path.join(tmp, "r20_dry")
    mg, mdg = navsim.sim_setup(w, fresh=True)
    lx = LiveExecutor(lcfg, Log(os.path.join(tmp, "r20_dry.log"), echo=False), dry_run=True, mapid=w.mapid)
    lx.dry_state = {"map": w.mapid, "x": 10.0, "y": 10.0, "flags1": 0x20007, "hash": 123456}
    dd = Driver(mg, lx, Log(os.path.join(tmp, "r20_dry.log"), echo=False), lcfg, mdg)
    import io as _io
    old = sys.stdout
    sys.stdout = _io.StringIO()
    try:
        dd.refresh_pos("dry")
        lx.walkmode("run")
        txt = sys.stdout.getvalue()
    finally:
        sys.stdout = old
    check("20 B: --dry-run: a listed other character switches the printed command lines to its navchar (%s)" % (
        "navchar:123456" in txt), "navchar:123456;navset:fallms:600;walkmode:run" in txt and
        lcfg["prefix_steps"][1] == "navchar:22222")
    lx.dry_state["hash"] = 5
    dd2 = Driver(mg, lx, Log(os.path.join(tmp, "r20_dry.log"), echo=False), lcfg, mdg)
    lx.prefix = list(lcfg["prefix_steps"])
    sys.stdout = _io.StringIO()
    got2 = None
    try:
        dd2.refresh_pos("dry")
    except HardStop as e:
        got2 = e
    finally:
        sys.stdout = old
    check("20 B: --dry-run: an unlisted character is the hard stop wrongchar (%s)" % (got2 and got2.result),
          got2 is not None and got2.result == "wrongchar")
    lx.dry_state.pop("hash")
    dd3 = Driver(mg, lx, Log(os.path.join(tmp, "r20_dry.log"), echo=False), lcfg, mdg)
    sys.stdout = _io.StringIO()
    try:
        dd3.refresh_pos("dry")
        got3 = None
    except HardStop as e:
        got3 = e
    finally:
        sys.stdout = old
    check("20 B: --dry-run without a hash (the dry-run hud of --from): nothing (%s)" % (got3 and got3.result),
          got3 is None)

    # ---------------- D: --revisit, the time account, the stuck place ----------------
    w6 = navsim.load_world("room6")
    m6, md6 = navsim.sim_setup(w6, fresh=True)
    write_targets(m6, navsim.sim_targets(w6))
    ex6 = navsim.SimExecutor(w6, os.path.join(md6, "exec_rv"), seed=3)
    d6 = Driver(m6, ex6, Log(os.path.join(md6, "drive.log"), echo=False), dict(cfg), md6)
    h6 = ex6.hud()
    d6.pos = (h6["x"], h6["y"], h6["facing"])
    tg = read_targets(m6)
    for t_ in tg:
        t_["state"] = "visited"
    tg[-1]["state"] = "silent"
    d6.revisit = False
    n0 = d6.pick_next(tg, set())
    d6.revisit = True
    n1 = d6.pick_next(tg, set())
    n2 = d6.pick_next(tg, set(t_["npc_id"] for t_ in tg))
    check("20 D: pick_next: visited / silent targets only with --revisit (without: %s; with: %s; all done: %s)" % (
        n0 and n0[1]["npc_id"], n1 and n1[1]["npc_id"], n2 and n2[1]["npc_id"]),
        n0 is None and n1 is not None and n2 is None)
    write_targets(m6, tg)
    sims = []

    class _MsSim(navsim.SimExecutor):
        def walk(self, route_path, max_s=60.0, fall_ms=600):
            t0_ = self.t
            d_ = navsim.SimExecutor.walk(self, route_path, max_s, fall_ms)
            sims.append((ffloat(d_.get("ms"), 0.0) / 1000.0, self.t - t0_))
            return d_
    ex7 = _MsSim(w6, os.path.join(md6, "exec_rv2"), seed=3)
    d7 = Driver(m6, ex7, Log(os.path.join(md6, "drive7.log"), echo=False), dict(cfg), md6)
    summ = d7.campaign(limit=2, revisit=True)
    rows_ = navmap.read_tsv(m6.path("visit_times.tsv"))
    tr_ = summ.get("times") or []
    ta_ = summ.get("time_all") or {}
    ok_sum = all(abs(r_["total_s"] - r_["walk_s"] - r_["interact_s"] - r_["stand_s"]) < 1e-6 for r_ in tr_)
    wsum = sum(min(a_, b_) for a_, b_ in sims)
    check("20 D: campaign --revisit on the simulator: %d targets tried (states before: visited / silent), %d rows in "
          "visit_times.tsv, every total = walk + other + stand (%s), walk_s = the sum of the walk2 ms (%.2f / %.2f), "
          "campaign = targets + between (%.2f = %.2f + %.2f), the summary prints it" % (
              len(tr_), len(rows_), ok_sum, ta_.get("walk_s", -1), wsum, ta_.get("total_s", -1),
              ta_.get("targets_total_s", -1), ta_.get("outside_targets_s", -1)),
          len(tr_) == 2 and len(rows_) == 2 and ok_sum and abs(ta_.get("walk_s", -1) - wsum) < 1e-6 and
          abs(ta_.get("total_s", 0) - ta_.get("targets_total_s", 0) - ta_.get("outside_targets_s", 0)) < 1e-6 and
          "time account: campaign" in summ.get("text", "") and all(r_["interact_s"] > 0 for r_ in tr_) and
          list(rows_[0].keys()) == VISIT_TIMES_HDR)
    # the stuck place (D2) and the kept state after a trusted-stretch stop
    m8, md8 = navsim.sim_setup(w6, fresh=True)
    tg8 = navsim.sim_targets(w6)
    write_targets(m8, tg8)
    ex8 = navsim.SimExecutor(w6, os.path.join(md8, "exec_st"), seed=3)
    d8 = Driver(m8, ex8, Log(os.path.join(md8, "drive.log"), echo=False), dict(cfg), md8)
    place = w6.to_pct(20.0, 15.0)
    calls = []

    def fake_visit(t):
        calls.append(t["npc_id"])
        d8.leg_no += 1
        d8.last_budget = {"mm_stop": (place[0] + 0.01 * len(calls), place[1], "voidahead"), "mm_stop_leg": d8.leg_no,
                          "mm_trusted_end": len(calls) == 1, "stalls": 0}
        if len(calls) == 1:
            return "failed", "voidahead", "void_on_recorded_line: second voidahead at x on a demonstrated line (on a " \
                                          "trusted stretch: ...)"
        return "failed", "voidahead", "water / void ahead 3 times"
    d8.visit = fake_visit
    d8.stuck_blocks = lambda t: place if (d8._stuck_places and t["npc_id"] not in calls) else None
    summ8 = d8.campaign()
    blocked = set(t_["npc_id"] for t_ in tg8) - set(calls)
    st8 = dict((t_["npc_id"], (t_["state"], t_["attempts"])) for t_ in read_targets(m8))
    check("20 D2: two targets in a row ending on a minimap stop at one place: the rest whose first leg passes it are "
          "deferred (tried %s; states %s), the summary says stuck_place=... deferred=%d (%s)" % (
              calls, st8, len(blocked), "stuck_place=" in summ8.get("text", "")),
          len(calls) == 2 and "stuck_place=" in summ8.get("text", "") and
          ("deferred=%d" % len(blocked)) in summ8.get("text", "") and
          all(st8[n_][0] == "todo" and str(st8[n_][1] or "0") in ("", "0") for n_ in blocked))
    check("20 D2: a target that failed only on a minimap stop on a trusted stretch keeps its state (%s), the other is "
          "recorded failed (%s)" % (st8[calls[0]], st8[calls[1]]),
          st8[calls[0]][0] == "todo" and str(st8[calls[0]][1] or "0") in ("", "0") and st8[calls[1]][0] == "failed")
    # stuck_blocks itself on a real plan of the simulator world
    m9, md9 = navsim.sim_setup(w6, fresh=True)
    write_targets(m9, navsim.sim_targets(w6))
    ex9 = navsim.SimExecutor(w6, os.path.join(md9, "exec_sb"), seed=3)
    d9 = Driver(m9, ex9, Log(os.path.join(md9, "drive.log"), echo=False), dict(cfg), md9)
    h9 = ex9.hud()
    d9.pos = (h9["x"], h9["y"], h9["facing"])
    t9 = read_targets(m9)[0]
    spots9 = navmap.load_spots(m9).get(t9["npc_id"], [])
    goal9, _w9, snap9 = d9.choose_goal(d9.order_alternatives(t9, spots9)[0][2], spots9)
    P9 = m9.plan(d9.pos[:2], goal9, explore=False, goal_snap=snap9 or 3.0, start_snap=6.0)
    mid9 = P9.points[len(P9.points) // 2] if P9.ok else {"x": 0.0, "y": 0.0}
    d9._stuck_places = [(mid9["x"], mid9["y"])]
    on9 = d9.stuck_blocks(t9)
    d9._stuck_places = [(1.0, 1.0)]
    off9 = d9.stuck_blocks(t9)
    check("20 D2: stuck_blocks: a place on the target's first leg blocks it (%s), a place far away does not (%s)" % (
        on9, off9), P9.ok and on9 is not None and off9 is None)


def run_tests_19b(check, tmp):
    """Round 19b: the minimap zoom rule by zoom memory (mmset= of NavHud 1.2, the legacy rule without it) and the
    self-fix through the sending step navmmzoom."""
    import navsim
    old_root = navsim.SIMROOT
    navsim.SIMROOT = os.path.join(tmp, "r19b_sim")      # the sim maps of this group live in the temp folder
    try:
        _tests_19b(check, tmp, navsim)
    finally:
        navsim.SIMROOT = old_root


def _tests_19b(check, tmp, navsim):
    cfg = default_config()
    # ---------------- A: parsing ----------------
    h1 = parse_hud_output("hud result=ok ok=1 map=1453 pos=50.0000,60.0000 heading=1.00 flags1=0x00007 mmzoom=3 "
                          "mmset=in")
    h0 = parse_hud_output("hud result=ok ok=1 map=1453 pos=50.0000,60.0000 heading=1.00 flags1=0x00007 mmzoom=3")
    check("19b: hud mmset= is read (%s) and '-' when absent (%s)" % (h1.get("mmset"), h0.get("mmset")),
          h1.get("mmset") == "in" and h0.get("mmset") == "-")
    d_ = navmap.parse_result_line("walk2 result=arrived idx=2/2 pos=1.0,2.0 mmzoom=0 mmset=out mm_src=table")
    check("19b: walk2 mmset= / mm_src= reach the result dict (%s, %s)" % (d_.get("mmset"), d_.get("mm_src")),
          d_.get("mmset") == "out" and d_.get("mm_src") == "table")
    # ---------------- B: the judgement table ----------------
    w = navsim.load_world("floors")
    m, md = navsim.sim_setup(w, fresh=True)
    dz = Driver(m, None, Log(os.path.join(tmp, "r19b_j.log"), echo=False), dict(cfg), md)
    o_, i_ = 0x20007, 0x20007 | (1 << navmap.F1_INDOORS)
    cases = [
        ("-", o_, None, ("ok", None)), (None, o_, "out", ("ok", None)), ("-", i_, "equal", ("ok", None)),
        ("5", o_, "out", ("ok", None)), ("3", o_, "out", ("fix", "5")), ("0", i_, "out", ("fix", "5")),
        ("3", o_, "in", ("ok", None)), ("5", o_, "in", ("fix", "3")), ("3", i_, "in", ("ok", None)),
        ("3", o_, "equal", ("fix", "auto")), ("5", o_, "equal", ("fix", "auto")), ("4", i_, "equal", ("fix", "auto")),
        ("3", i_, None, ("ok", None)), ("5", i_, None, ("fix", "3")), ("0", i_, "-", ("fix", "3")),
        ("5", i_, "none", ("fix", "3")), ("3", o_, None, ("ok", None)), ("5", o_, None, ("ok", None)),
        ("0", o_, None, ("stop", None)), ("4", o_, "none", ("stop", None)), ("2", o_, "err", ("stop", None)),
        ("1", o_, "-", ("stop", None)), ("0", None, None, ("ok", None)), ("0", None, "-", ("ok", None)),
    ]
    got_ = [(z, f1 if f1 is None else hex(f1), ms, dz.mmzoom_judge(z, f1, ms)) for (z, f1, ms, _e) in cases]
    bad_ = [g for g, c in zip(got_, cases) if g[3] != c[3]]
    check("19b: zoom judgement table (zoom, flags1, mmset -> verdict, target), %d rows; wrong: %s" % (
        len(cases), bad_ or "none"), not bad_)
    check("19b: INDOORS clear, zoom 3, picture mode out, no mmset: ok (the 16 legs on record; mm_mode is ignored)",
          dz.mmzoom_problem("3", o_, "t", "out") is None and dz.mmzoom_problem("3", o_, "t", "out", mmset="-") is None)
    check("19b: INDOORS set, zoom 5, no mmset: fix to 3 (%s)" % (dz.mmzoom_judge("5", i_, None),),
          dz.mmzoom_judge("5", i_, None) == ("fix", "3"))
    check("19b: mmset in, INDOORS clear, zoom 3 (the Park): ok", dz.mmzoom_judge("3", o_, "in") == ("ok", None))
    msg_ = dz.mmzoom_problem("0", o_, "hud at the start of go") or ""
    check("19b: the legacy STOP text names the level, both valid levels, the keys and NavHud 1.2 (%s)" % msg_[:120],
          "level 0" in msg_ and "level 5" in msg_ and "level 3" in msg_ and "numpad +" in msg_ and "numpad -" in msg_
          and "NavHud 1.2" in msg_)
    cz = dict(cfg)
    cz["maps"] = {str(m.mapid): {"mmzoom_out": 4, "mmzoom_in": 2}}
    dz2 = Driver(m, None, Log(os.path.join(tmp, "r19b_j2.log"), echo=False), cz, md)
    check("19b: maps.<id> overrides both reference levels (out 4 ok %s, out 5 -> %s, in 3 -> %s, legacy outdoors 2 ok "
          "%s)" % (dz2.mmzoom_judge("4", o_, "out"), dz2.mmzoom_judge("5", o_, "out"), dz2.mmzoom_judge("3", i_, "in"),
                   dz2.mmzoom_judge("2", o_, None)),
          dz2.mmzoom_judge("4", o_, "out") == ("ok", None) and dz2.mmzoom_judge("5", o_, "out") == ("fix", "4") and
          dz2.mmzoom_judge("3", i_, "in") == ("fix", "2") and dz2.mmzoom_judge("2", o_, None) == ("ok", None))

    gx, gy = w.to_pct(30.0, 11.5)

    def sim_go(name, setup=None, cfg_over=None, refresh=True):
        mg, mdg = navsim.sim_setup(w, fresh=True)
        mg.build()
        ex = navsim.SimExecutor(w, os.path.join(tmp, "r19b_" + name))
        if setup:
            setup(ex)
        c_ = dict(cfg)
        c_.update(cfg_over or {})
        dv = Driver(mg, ex, Log(os.path.join(tmp, "r19b_%s.log" % name), echo=False), c_, mdg)
        got = None
        st = None
        try:
            if refresh:
                dv.refresh_pos("start of go")
            st, _info = dv.go_to((gx, gy), dv.new_budget(), "go19b", final_walk=False)
        except HardStop as e:
            got = e
        lt = open(os.path.join(tmp, "r19b_%s.log" % name), encoding="utf-8").read() \
            if os.path.exists(os.path.join(tmp, "r19b_%s.log" % name)) else ""
        return mg, ex, dv, st, got, lt

    # ---------------- C: the self-fix at a hud reading ----------------
    def in5(ex):
        ex.mm_level["in"] = 5
    mg, ex, dv, st, got, lt = sim_go("fix", in5)
    check("19b: go starting INDOORS with the inside memory at 5 (old strip): put right by the program (calls %s), "
          "arrives (%s), mmzoom_fixed %s, no hard stop (%s), log line (%s)" % (
              ex.mm_calls, st, dv.stats.get("mmzoom_fixed"), got and got.result,
              "put right by the program, 2 taps" in lt),
          st == "arrived" and got is None and ex.mm_calls == ["3"] and dv.stats.get("mmzoom_fixed") == 1 and
          "mmzoom: level 5 -> 3 (memory in use)" in lt and "put right by the program, 2 taps" in lt)
    mg, ex, dv, st, got, lt = sim_go("nofix", in5, {"mmzoom_autofix": False})
    check("19b: the same with mmzoom_autofix false: hard stop %s, no navmmzoom step (%s), the text says why" % (
        got and got.result, ex.mm_calls),
        got is not None and got.result == "mmzoom" and not ex.mm_calls and "mmzoom_autofix" in got.message and
        "level 3" in got.message)

    def nostep(ex):
        ex.mm_level["in"] = 5
        ex.mm_step = None
    mg, ex, dv, st, got, lt = sim_go("nostep", nostep)
    check("19b: an executor without navmmzoom: hard stop %s with a clear text (%s)" % (
        got and got.result, (got.message[-160:] if got else "")),
        got is not None and got.result == "mmzoom" and "does not know the step navmmzoom" in got.message)

    def wrongway(ex):
        ex.mm_level["in"] = 5
        ex.mm_step = "wrongway"
    mg, ex, dv, st, got, lt = sim_go("wrongway", wrongway)
    check("19b: navmmzoom answering wrongway: hard stop %s with the result line (%s)" % (
        got and got.result, got and "navmmzoom result=wrongway" in got.message),
        got is not None and got.result == "mmzoom" and "navmmzoom result=wrongway" in got.message)
    mg, ex, dv, st, got, lt = sim_go("max0", in5, {"mmzoom_fix_max": 0})
    check("19b: mmzoom_fix_max 0: the first fix is a hard stop (%s), nothing sent (%s)" % (
        got and got.result, ex.mm_calls),
        got is not None and got.result == "mmzoom" and not ex.mm_calls and "mmzoom_fix_max 0" in got.message)
    # a zoom that does not stay put: two fixes, the third is a hard stop
    mg, mdg = navsim.sim_setup(w, fresh=True)
    exm = navsim.SimExecutor(w, os.path.join(tmp, "r19b_max2"))
    c2 = dict(cfg)
    c2["mmzoom_fix_max"] = 2
    dvm = Driver(mg, exm, Log(os.path.join(tmp, "r19b_max2.log"), echo=False), c2, mdg)
    seq = []
    for k_ in range(3):
        exm.mm_level["in"] = 5
        try:
            dvm.refresh_pos("reading %d" % k_)
            seq.append("fixed")
        except HardStop as e:
            seq.append(e.result)
    check("19b: mmzoom_fix_max 2 and a zoom that changes back each time: %s" % seq,
          seq == ["fixed", "fixed", "mmzoom"] and exm.mm_calls == ["3", "3"])

    # a dead character outside corpserun: the hard stop dead, no zoom step
    mg, mdg = navsim.sim_setup(w, fresh=True)
    exd_ = navsim.SimExecutor(w, os.path.join(tmp, "r19b_dead"))
    exd_.mm_level["in"] = 5
    exd_.dead = True
    dvd_ = Driver(mg, exd_, Log(os.path.join(tmp, "r19b_dead.log"), echo=False), dict(cfg), mdg)
    gotd_ = None
    try:
        dvd_.refresh_pos("start of go")
    except HardStop as e:
        gotd_ = e.result
    check("19b: hud of a dead character with a wrong zoom: hard stop %s, no navmmzoom (%s)" % (gotd_, exd_.mm_calls),
          gotd_ == "dead" and not exd_.mm_calls)

    # mmset reported (NavHud 1.2): equal -> auto; the Park -> nothing to do; out at 3 -> 5
    def equal(ex):
        ex.mm_report_set = True
        ex.mm_inside = False
        ex.mm_level["out"] = 3
    mg, ex, dv, st, got, lt = sim_go("equal", equal)
    # round 29: equal is resolved by a nudge (navmmzoom:4 makes the strip name the outside memory), then its level 5;
    # the executor's navmmzoom:auto is no longer used
    check("19b: mmset=equal at the start: nudge and fix (%s), then mmset out level %s, arrives (%s)" % (
        ex.mm_calls, ex.mm_level["out"], st),
        ex.mm_calls == ["4", "5"] and ex.mm_level["out"] == 5 and st == "arrived" and got is None and
        dv.stats.get("mmzoom_fixed") == 1 and "(out)" in lt)

    def park(ex):
        ex.mm_report_set = True
        ex.mm_inside = True
        ex.mm_level["out"] = 0
    mg, ex, dv, st, got, lt = sim_go("park", park)
    check("19b: mmset=in with the inside level 3 (the Park; the outside memory at 0 is not in use): no fix (%s), "
          "arrives (%s)" % (ex.mm_calls, st), not ex.mm_calls and st == "arrived" and got is None)
    # corpserun's hud reading fixes too
    mg, mdg = navsim.sim_setup(w, fresh=True)
    exc = navsim.SimExecutor(w, os.path.join(tmp, "r19b_cr"))
    exc.mm_report_set = True
    exc.mm_inside = False
    exc.mm_level["out"] = 2
    dvc = Driver(mg, exc, Log(os.path.join(tmp, "r19b_cr.log"), echo=False), dict(cfg), mdg)
    hc = dvc.cr_hud("test")
    check("19b: corpserun hud with mmset out at level 2: navmmzoom:5 (%s), the hud after the fix is returned (%s)" % (
        exc.mm_calls, hc.get("mmzoom")), exc.mm_calls == ["5"] and hc.get("mmzoom") == "5")

    # ---------------- D: after a leg ----------------
    def cover_rows(mg, dv, leg):
        pre = "exec:%s:%d:" % (dv.session, leg)
        return [r for r in navmap.read_tsv(mg.path("mmcover.tsv")) if r.get("src", "").startswith(pre)]

    def table0(ex):
        ex.mm_report_set = True
        ex.mm_inside = False
        ex.mm_src = "table"
        ex.mm_after_walk = {1: {"out": 0}}
    mg, ex, dv, st, got, lt = sim_go("table", table0)
    check("19b: a leg with mm_src=table ending at zoom 0 (mmset out): its minimap cells ARE ingested (%d coverage "
          "rows), the fix runs after the leg (%s), arrives (%s)" % (len(cover_rows(mg, dv, 1)), ex.mm_calls, st),
          cover_rows(mg, dv, 1) and ex.mm_calls == ["5"] and st == "arrived" and got is None and
          dv.stats.get("mmzoom_fixed") == 1 and not dv.stats.get("mmzoom_stops"))

    def legacy5(ex):
        ex.mm_after_walk = {1: {"in": 5}}
    mg, ex, dv, st, got, lt = sim_go("legacy", legacy5)
    lg = navmap.read_tsv(mg.path("legs.tsv"))
    check("19b: a legacy leg ending INDOORS at zoom 5: its minimap cells are not ingested (%d coverage rows), the leg "
          "is in legs.tsv (%d rows), fixed (%s), the run goes on to arrive (%s)" % (
              len(cover_rows(mg, dv, 1)), len(lg), ex.mm_calls, st),
          not cover_rows(mg, dv, 1) and len(lg) >= 1 and ex.mm_calls == ["3"] and st == "arrived" and got is None and
          "are not ingested" in lt)
    # a legacy leg ending outdoors at 0 (no mmset): cells not ingested, deferred hard stop as in round 19
    mg, mdg = navsim.sim_setup(navsim.load_world("planter"), fresh=True)
    mg.build()
    wp = navsim.load_world("planter")
    exs = navsim.SimExecutor(wp, os.path.join(tmp, "r19b_stop"))
    exs.mm_after_walk = {1: {"out": 0}}
    dvs = Driver(mg, exs, Log(os.path.join(tmp, "r19b_stop.log"), echo=False), dict(cfg), mdg)
    gots = None
    try:
        dvs.refresh_pos("start of go")
        dvs.go_to(wp.to_pct(*wp.seeds[0][-1]), dvs.new_budget(), "go19b", final_walk=False)
    except HardStop as e:
        gots = e.result
    check("19b: a legacy leg ending outdoors at zoom 0: hard stop %s after the leg is in legs.tsv (%d), no cells, no "
          "step (%s)" % (gots, len(navmap.read_tsv(mg.path("legs.tsv"))), exs.mm_calls),
          gots == "mmzoom" and len(navmap.read_tsv(mg.path("legs.tsv"))) == 1 and not cover_rows(mg, dvs, 1) and
          not exs.mm_calls)

    # ---------------- --dry-run: nothing is run ----------------
    lex = LiveExecutor(dict(cfg), Log(os.path.join(tmp, "r19b_dry.log"), echo=False), dry_run=True,
                       dry_pos=(gx, gy), mapid=m.mapid)
    dvd = Driver(m, lex, Log(os.path.join(tmp, "r19b_dry.log"), echo=False), dict(cfg), md)
    real_run = subprocess.run
    ran = []

    def no_run(*a, **k):
        ran.append(a)
        raise RuntimeError("subprocess.run called in a dry run")
    subprocess.run = no_run
    try:
        r_ = dvd.fix_mmzoom("3", "test", {"mmzoom": "5", "mmset": "-", "flags1": i_, "pos": "1.0,2.0"})
    finally:
        subprocess.run = real_run
    ltd = open(os.path.join(tmp, "r19b_dry.log"), encoding="utf-8").read()
    check("19b: --dry-run: navmmzoom is not run (subprocess calls %d), the log says so, the command carries on (%s)" % (
        len(ran), r_), not ran and r_ is None and "dry run: navmmzoom:3 is not run" in ltd and
        any("navmmzoom:3" in c[-1] for c in lex.commands) and not dvd.stats.get("mmzoom_fixed"))
    # the live executor's step: no result line = unsupported; a result line is parsed
    lex2 = LiveExecutor(dict(cfg), Log(os.path.join(tmp, "r19b_live.log"), echo=False), dry_run=True)
    lex2.dry_run = False
    lex2._run = lambda steps, timeout: "navchar ok\nunknown step navmmzoom:3\n"
    u_ = lex2.mmzoom("3")
    lex2._run = lambda steps, timeout: "navchar ok\nnavmmzoom result=ok from=5 to=3 target=3 taps=2 set=in\n"
    k_ = lex2.mmzoom("3")
    check("19b: live navmmzoom without a result line -> %s; with one -> %s taps %s" % (
        u_.get("result"), k_.get("result"), k_.get("taps")),
        u_.get("result") == "unsupported" and k_.get("result") == "ok" and k_.get("taps") == "2")


class _Fake29Zoom(object):
    """Round 29: the two zoom memories of the game (lv out / in) and the one in use (inuse). The strip reads the level
    of the memory in use and mmset=equal when both hold the same level, else the name of the one in use; navmmzoom
    changes only the memory in use. override: mmset words reported instead by the next hud readings."""
    kind = "fake"

    def __init__(self, inuse, out, inn, pos=(50.0, 50.0), mapid=9918):
        self.inuse = inuse
        self.lv = {"out": out, "in": inn}
        self.calls = []
        self.huds = 0
        self.waits = []
        self.override = []
        self.t = 0.0
        self.x, self.y = pos
        self.mapid = mapid

    def clock(self):
        return self.t

    def wait(self, seconds):
        self.waits.append(seconds)
        self.t += seconds
        return {"result": "ok"}

    def _set(self):
        return "equal" if self.lv["out"] == self.lv["in"] else self.inuse

    def hud(self):
        self.huds += 1
        ms = self.override.pop(0) if self.override else self._set()
        z = self.lv[self.inuse]
        line = "hud result=ok ok=1 map=%d pos=%.4f,%.4f heading=0.00 speed=0.000 flags1=0x00007 mmzoom=%d mmset=%s" % (
            self.mapid, self.x, self.y, z, ms)
        return {"ok": True, "map": self.mapid, "x": self.x, "y": self.y, "facing": 0.0, "flags1": 0x7, "hash": None,
                "mmzoom": str(z), "mmset": ms, "speed": 0.0, "line": line}

    def mmzoom(self, target):
        self.calls.append(str(target))
        a = self.lv[self.inuse]
        t = int(target)
        self.lv[self.inuse] = t
        line = "navmmzoom result=ok from=%d to=%d target=%d taps=%d set=%s" % (a, t, t, abs(t - a), self._set())
        d = navmap.parse_result_line(line)
        d["line"] = line
        return d


def run_tests_29(check, tmp):
    """Round 29: both minimap zoom memories at one level (mmset=equal) resolved by a nudge and a park; the position
    settled after a leg that ended in the air / offroute / timeout; a re-aim stall is no wall; a reflex jump followed by
    offroute is not learned; the executor's result word leftover; a blind minimap look removes no seen ground."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    d = os.path.join(tmp, "r29_map")
    lineL = [(100.0 + k, 100.0) for k in range(301)]
    m = _t18_map(d, [lineL])

    def zdrv(name, inuse, out, inn, over=None):
        c_ = dict(cfg)
        c_.update(over or {})
        ex = _Fake29Zoom(inuse, out, inn)
        lp = os.path.join(tmp, "r29_%s.log" % name)
        dv = Driver(m, ex, Log(lp, echo=False), c_, d)
        return dv, ex, lp

    def zfix(dv, ex):
        got = None
        h2 = None
        try:
            h2 = dv.mmzoom_check_hud(ex.hud(), "test")
        except HardStop as e:
            got = e
        return h2, got

    def logtext(lp):
        return open(lp, encoding="utf-8").read() if os.path.exists(lp) else ""

    # ---------------- A: equal resolved by a nudge, park ----------------
    dv, ex, lp = zdrv("eq3in", "in", 3, 3)
    h2, got = zfix(dv, ex)
    pk = getattr(dv, "_mm_park", None)
    check("29 A: equal@3 with the inside memory in use: nudged to 4 (%s), the strip names it, its reference 3 is what "
          "the outside memory holds: parked at 4 (%s), the reading after it is judged ok (%s), one fix counted (%s/%s), "
          "no hard stop (%s), the log says why" % (
              ex.calls, pk, dv.mmzoom_judge(h2 and h2.get("mmzoom"), 0x7, h2 and h2.get("mmset")),
              getattr(dv, "_mmzoom_fixes", 0), dv.stats.get("mmzoom_fix_runs"), got and got.result),
          ex.calls == ["4"] and pk is not None and pk["set"] == "in" and pk["level"] == 4 and pk["equal_level"] == 3 and
          dv.mmzoom_judge("4", 0x7, "in") == ("ok", None) and got is None and getattr(dv, "_mmzoom_fixes", 0) == 1 and
          dv.stats.get("mmzoom_fix_runs") == 1 and dv.stats.get("mmzoom_fixed") == 1 and
          dv.stats.get("mmzoom_parks") == 1 and dv.stats.get("mmzoom_equal_resolved") == 1 and
          "stays at 4 (parked)" in logtext(lp) and "INSIDE memory" in logtext(lp))
    # while parked: a reading of the outside memory at 3 is fixed to 5 and ends the park; then in@4 is fixed to 3
    ex.inuse = "out"
    h3, got3 = zfix(dv, ex)
    pk3 = getattr(dv, "_mm_park", None)
    ex.inuse = "in"
    h4, got4 = zfix(dv, ex)
    check("29 A: while parked, out@3 -> navmmzoom:5 and the park ends (%s, park %s); then in@4 -> navmmzoom:3 (%s), "
          "the strip names in at 3 (%s %s), no hard stop (%s %s), the log says the park ended" % (
              ex.calls[1:2], pk3, ex.calls[2:], h4 and h4.get("mmzoom"), h4 and h4.get("mmset"),
              got3 and got3.result, got4 and got4.result),
          ex.calls == ["4", "5", "3"] and pk3 is None and got3 is None and got4 is None and
          h4.get("mmzoom") == "3" and h4.get("mmset") == "in" and ex.lv == {"out": 5, "in": 3} and
          "no longer kept at level 4" in logtext(lp))
    dv, ex, lp = zdrv("eq3out", "out", 3, 3)
    h2, got = zfix(dv, ex)
    check("29 A: equal@3 with the outside memory in use: nudge to 4, the strip names out, then navmmzoom:5 (%s), no park "
          "(%s), one fix (%s), no hard stop (%s)" % (ex.calls, getattr(dv, "_mm_park", None),
                                                    getattr(dv, "_mmzoom_fixes", 0), got and got.result),
          ex.calls == ["4", "5"] and getattr(dv, "_mm_park", None) is None and got is None and
          getattr(dv, "_mmzoom_fixes", 0) == 1 and dv.stats.get("mmzoom_fixed") == 1 and
          dv.stats.get("mmzoom_equal_resolved") == 1 and not dv.stats.get("mmzoom_parks") and ex.lv["out"] == 5)
    dv, ex, lp = zdrv("eq5out", "out", 5, 5)
    h2, got = zfix(dv, ex)
    pk = getattr(dv, "_mm_park", None)
    check("29 A: equal@5 with the outside memory in use: nudge to 4 (%s), the outside reference 5 is what the inside "
          "memory holds: parked at 4 (%s), no hard stop (%s)" % (ex.calls, pk, got and got.result),
          ex.calls == ["4"] and pk is not None and pk["set"] == "out" and pk["level"] == 4 and got is None)
    dv, ex, lp = zdrv("eq5in", "in", 5, 5)
    h2, got = zfix(dv, ex)
    check("29 A: equal@5 with the inside memory in use: nudge to 4, then navmmzoom:3 (%s), no park (%s), no hard stop "
          "(%s)" % (ex.calls, getattr(dv, "_mm_park", None), got and got.result),
          ex.calls == ["4", "3"] and getattr(dv, "_mm_park", None) is None and got is None and ex.lv["in"] == 3)
    # a named fix that makes the two equal
    dv, ex, lp = zdrv("named", "in", 3, 4)
    h2, got = zfix(dv, ex)
    pk = getattr(dv, "_mm_park", None)
    check("29 A: in@4 fixed to 3, the strip then reads equal (the outside memory holds 3): parked at 4 (%s, park %s), "
          "one fix (%s), no hard stop (%s)" % (ex.calls, pk, getattr(dv, "_mmzoom_fixes", 0), got and got.result),
          ex.calls == ["3", "4"] and pk is not None and pk["set"] == "in" and pk["level"] == 4 and got is None and
          getattr(dv, "_mmzoom_fixes", 0) == 1 and dv.stats.get("mmzoom_parks") == 1 and
          dv.stats.get("mmzoom_fixed") == 1)
    # while parked: leg end readings, scale checks, notes
    seen_mm = []
    real_iw = navmap.ingest_walk

    def iw(*a, **k):
        seen_mm.append(k.get("minimap"))
        return {"rows": 0, "clean": 0, "episodes": []}
    navmap.ingest_walk = iw
    try:
        for src_ in ("guess", "table"):
            dv.ingest({"result": "arrived", "mmzoom": "4", "mmset": "in", "mm_src": src_, "flags1": "0x7",
                       "pos": "50.0000,50.0000", "csv": None}, "walk2", build=False)
        dv.ingest({"result": "arrived", "mmzoom": "5", "mmset": "out", "mm_src": "guess", "flags1": "0x7",
                   "pos": "50.0000,50.0000", "csv": None}, "walk2", build=False)
    finally:
        navmap.ingest_walk = real_iw
    check("29 A: while parked a leg ending in@4 with mm_src=guess ingests no minimap cells, with table it does (%s); a "
          "leg end reading out@5 (the other memory at its reference) is ok and ends the park (%s)" % (
              seen_mm, getattr(dv, "_mm_park", None)),
          seen_mm == [False, True, True] and getattr(dv, "_mm_park", None) is None and
          "are not ingested (their scale was not the zoom table's)" in logtext(lp))
    dv._mm_park = {"set": "in", "level": 4, "equal_level": 3, "pos": "-"}
    nlog0 = len(navmap.read_tsv(m.path("mmscale_log.tsv")))
    dv.check_mmscale({"mmzoom": "4", "mmset": "in", "mm_measured_in": "30.0"})
    dv.handle_mm_note({"mmzoom": "4", "mmset": "in", "mm_note": "replaced_in", "mm_measured_in": "30.0"})
    check("29 A: a scale measured with the memory parked is not logged to mmscale_log.tsv (%d -> %d rows) nor used in "
          "the route headers (%s)" % (nlog0, len(navmap.read_tsv(m.path("mmscale_log.tsv"))), dv.mm_override),
          len(navmap.read_tsv(m.path("mmscale_log.tsv"))) == nlog0 and "in" not in dv.mm_override)
    dv.check_mmscale({"mmzoom": "3", "mmset": "in", "mm_measured_in": "30.0"})
    check("29 A: ... the same at the reference level is logged as before (%d rows)" % (
        len(navmap.read_tsv(m.path("mmscale_log.tsv")))), len(navmap.read_tsv(m.path("mmscale_log.tsv"))) == nlog0 + 1)
    check("29 A: while parked a reading of the parked memory at another level or equal again ends the park (%s, %s)" % (
        dv.mmzoom_judge("2", 0x7, "in"), getattr(dv, "_mm_park", None)),
        dv.mmzoom_judge("2", 0x7, "in") == ("fix", "3") and getattr(dv, "_mm_park", None) is None)
    dv._mm_park = {"set": "in", "level": 4, "equal_level": 3, "pos": "-"}
    check("29 A: ... equal again: (%s, park %s)" % (dv.mmzoom_judge("3", 0x7, "equal"), getattr(dv, "_mm_park", None)),
          dv.mmzoom_judge("3", 0x7, "equal") == ("fix", "auto") and getattr(dv, "_mm_park", None) is None)
    # the strip lags one reading behind; the nudge leaves equal; park disabled; other reference levels
    dv, ex, lp = zdrv("lag", "in", 3, 3)
    h0_ = ex.hud()
    ex.override = ["none"]      # the first reading after the nudge
    got = None
    try:
        dv.mmzoom_check_hud(h0_, "test")
    except HardStop as e:
        got = e
    check("29 A: the hud says none once after the nudge, then in: read again after 0.3 s (%s), parked (%s), no hard stop "
          "(%s)" % (ex.waits, getattr(dv, "_mm_park", None), got and got.result),
          ex.waits == [0.3] and getattr(dv, "_mm_park", None) is not None and got is None and ex.calls == ["4"])
    dv, ex, lp = zdrv("stuck", "in", 3, 3)
    ex.override = ["equal", "equal", "equal", "equal", "equal"]
    h2, got = zfix(dv, ex)
    check("29 A: the nudge leaves mmset=equal on 4 readings: hard stop %s with a clear text and both lines (%s)" % (
        got and got.result, (got.message[-200:] if got else "")),
        got is not None and got.result == "mmzoom" and "did not make the strip name the memory" in got.message and
        "navmmzoom result=ok" in got.message and "hud result=ok" in got.message and ex.waits == [0.3, 0.3, 0.3])
    dv, ex, lp = zdrv("nopark", "in", 3, 3, {"mmzoom_park_enabled": False})
    h2, got = zfix(dv, ex)
    check("29 A: mmzoom_park_enabled false: no nudge (%s), hard stop %s whose text explains both memories (%s)" % (
        ex.calls, got and got.result, (got.message[-160:] if got else "")),
        got is not None and got.result == "mmzoom" and not ex.calls and "mmzoom_park_enabled" in got.message and
        "cannot be put right from here" in got.message)
    dv, ex, lp = zdrv("nopark2", "in", 3, 4, {"mmzoom_park_enabled": False})
    h2, got = zfix(dv, ex)
    check("29 A: park disabled, a named fix that reads equal: hard stop %s that says so (%s)" % (
        got and got.result, ex.calls), got is not None and got.result == "mmzoom" and ex.calls == ["3"] and
        "mmzoom_park_enabled is false" in got.message)
    cz = {"maps": {"9918": {"mmzoom_out": 4, "mmzoom_in": 2}}}
    dv, ex, lp = zdrv("ref42a", "in", 2, 2, cz)
    zfix(dv, ex)
    pa = getattr(dv, "_mm_park", None)
    dv, ex2, lp = zdrv("ref42b", "out", 4, 4, cz)
    zfix(dv, ex2)
    pb = getattr(dv, "_mm_park", None)
    dv, ex3, lp = zdrv("ref42c", "out", 2, 2, cz)
    zfix(dv, ex3)
    pc = getattr(dv, "_mm_park", None)
    check("29 A: references out 4 / in 2: equal@2 inside -> nudge 3, parked (%s %s); equal@4 outside -> nudge 5, parked "
          "(%s %s); equal@2 outside -> nudge 3 then 4, no park (%s %s)" % (ex.calls, pa, ex2.calls, pb, ex3.calls, pc),
          ex.calls == ["3"] and pa is not None and pa["level"] == 3 and ex2.calls == ["5"] and pb is not None and
          pb["level"] == 5 and pb["set"] == "out" and ex3.calls == ["3", "4"] and pc is None)
    # --dry-run: nothing is run, the command carries on
    lex = LiveExecutor(dict(cfg), Log(os.path.join(tmp, "r29_dry.log"), echo=False), dry_run=True,
                       dry_pos=(50.0, 50.0), mapid=m.mapid)
    dvd = Driver(m, lex, Log(os.path.join(tmp, "r29_dry.log"), echo=False), dict(cfg), d)
    real_run = subprocess.run
    ran = []

    def no_run(*a, **k):
        ran.append(a)
        raise RuntimeError("subprocess.run called in a dry run")
    subprocess.run = no_run
    try:
        r_ = dvd.fix_mmzoom("auto", "test", {"mmzoom": "3", "mmset": "equal", "flags1": 0x7, "pos": "1.0,2.0"})
    finally:
        subprocess.run = real_run
    check("29 A: --dry-run with mmset=equal: nothing run (%d), the command carries on (%s), no park (%s)" % (
        len(ran), r_, getattr(dvd, "_mm_park", None)),
        not ran and r_ is None and getattr(dvd, "_mm_park", None) is None and
        "dry run: navmmzoom:4 is not run" in logtext(os.path.join(tmp, "r29_dry.log")))
    h_ = parse_hud_output("hud result=ok ok=1 map=1453 pos=50.0000,60.0000 heading=1.00 speed=7.000 flags1=0x00007")
    check("29 B: hud speed= is read (%s)" % h_.get("speed"), h_.get("speed") == 7.0)

    # ---------------- B / C: legs (scripted walk executor on a straight recorded line) ----------------
    def run_go(name, script, over=None):
        dd = os.path.join(tmp, "r29_go_" + name)
        mm = _t18_map(dd, [lineL])
        c_ = dict(cfg)
        c_.update(over or {})
        exf = _Fake29(os.path.join(dd, "exec"), 9918, (50.0, 50.0), script)
        dvf = Driver(mm, exf, Log(os.path.join(dd, "drive.log"), echo=False), c_, dd)
        dvf.pos = (50.0, 50.0, 0.0)
        got = None
        st = None
        try:
            st, _i = dvf.go_to((200.0, 50.0), dvf.new_budget(), "t29", final_walk=False)
        except HardStop as e:
            got = e
        return mm, exf, dvf, st, got, logtext(os.path.join(dd, "drive.log"))

    def off_air(ex, rt):
        p0 = rt["points"][0]
        x_ = p0["x"] + 10.0
        return "offroute", x_, 50.0, {"flags1": "0x24207", "_land": (x_ + 1.0, 50.0)}
    mm, exf, dvf, st, got, lt = run_go("air", [off_air])
    s2 = exf.walks[1][0] if len(exf.walks) > 1 else None
    check("29 B: a leg ending offroute in the air (FALLING) with the character 2 yd further on the hud: the next leg "
          "starts at the hud position (%s), %d hud reads, one settle log line, arrives (%s, %s)" % (
              s2, exf.huds, "settle after walk2 offroute" in lt, st),
          s2 is not None and abs(s2["x"] - 61.0) < 0.01 and abs(s2["y"] - 50.0) < 0.01 and exf.huds == 2 and
          "result line pos 60.0000,50.0000, settled pos 61.0000,50.0000 (2.00 yd" in lt and st == "arrived" and
          got is None)
    mm, exf, dvf, st, got, lt = run_go("arr", [])
    check("29 B: legs ending arrived without FALLING: no hud read (%d), arrives (%s)" % (exf.huds, st),
          exf.huds == 0 and st == "arrived" and "settle after" not in lt)

    def reaim(ex, rt):
        p0 = rt["points"][0]
        x_ = p0["x"] + 5.0
        return "stall", x_, 50.0, {"stall": "%.4f,50.0000,0.0" % x_, "contact": "block", "reaim_stall": "1",
                                   "flags1": "0x24007"}
    mm, exf, dvf, st, got, lt = run_go("reaim", [reaim])
    nst = len(navmap.read_tsv(mm.path("stalls.tsv")))
    ncl = len(navmap.read_tsv(mm.path("closed_places.tsv")))
    nce = len(navmap.read_tsv(mm.path("closed_edges.tsv")))
    nco = len(navmap.read_tsv(mm.path("contacts.tsv")))
    njp = len(navmap.read_tsv(mm.path("jumps.tsv")))
    check("29 C: first re-aim stall (reaim_stall=1, contact=block): no stall row (%d), closed place (%d), closed edge "
          "(%d), contact (%d), jump (%d), no back-off (%d), counted soft (%s), position settled (%d hud reads), replanned "
          "from there and arrives (%s)" % (nst, ncl, nce, nco, njp, exf.backoffs, dvf.stats.get("reaim_stalls"),
                                           exf.huds, st),
          nst == 0 and ncl == 0 and nce == 0 and nco == 0 and njp == 0 and exf.backoffs == 0 and
          dvf.stats.get("reaim_stalls") == 1 and dvf.stats.get("soft", 0) >= 1 and exf.huds == 2 and
          st == "arrived" and got is None and len(exf.walks) >= 2 and abs(exf.walks[1][0]["x"] - 55.0) < 0.01 and
          "no wall is proven" in lt)

    def reaim2(ex, rt):
        p0 = rt["points"][0]
        x_ = p0["x"] + 0.2
        return "stall", x_, 50.0, {"stall": "%.4f,50.0000,0.0" % x_, "contact": "block", "reaim_stall": "1",
                                   "flags1": "0x24007"}
    mm, exf, dvf, st, got, lt = run_go("reaim2", [reaim, reaim2])
    nst = len(navmap.read_tsv(mm.path("stalls.tsv")))
    check("29 C: a second re-aim stall within 1.5 yd for the same target: an ordinary stall (stall rows %d, back-offs "
          "%d, re-aim stalls counted %s)" % (nst, exf.backoffs, dvf.stats.get("reaim_stalls")),
          nst >= 1 and exf.backoffs >= 1 and dvf.stats.get("reaim_stalls") == 1 and
          "second re-aim stall within 1.5 yd" in lt)

    def block(ex, rt):
        p0 = rt["points"][0]
        x_ = p0["x"] + 5.0
        return "stall", x_, 50.0, {"stall": "%.4f,50.0000,0.0" % x_, "contact": "block", "flags1": "0x24007"}
    mm, exf, dvf, st, got, lt = run_go("block", [block])
    nst = len(navmap.read_tsv(mm.path("stalls.tsv")))
    check("29 C: an ordinary stall with contact=block and no reaim_stall still records (stall rows %d, back-offs %d, "
          "re-aim stalls %s)" % (nst, exf.backoffs, dvf.stats.get("reaim_stalls")),
          nst >= 1 and exf.backoffs >= 1 and not dvf.stats.get("reaim_stalls"))
    # C2: reflex jumps followed by offroute
    dj = os.path.join(tmp, "r29_jump")
    mj = _t18_map(dj, [lineL])
    lpj = os.path.join(dj, "drive.log")
    dvj = Driver(mj, _Fake29(os.path.join(dj, "exec"), 9918, (50.0, 50.0), []), Log(lpj, echo=False), dict(cfg), dj)
    dvj.pos = (50.0, 50.0, 0.0)
    dvj.record_reflex_jumps({"result": "offroute", "stall_jump_at": "60.0000,50.0000,0.0", "pos": "62.0000,50.5000",
                             "flags1": "0x24207"}, "t29")
    n1 = len(navmap.read_tsv(mj.path("jumps.tsv")))
    dvj.record_reflex_jumps({"result": "offroute", "stall_jump_at": "70.0000,50.0000,0.0", "pos": "72.0000,50.0000",
                             "flags1": "0x24007"}, "t29")
    n2 = len(navmap.read_tsv(mj.path("jumps.tsv")))
    dvj.record_reflex_jumps({"result": "offroute", "stall_jump_at": "80.0000,50.0000,0.0", "pos": "90.0000,50.0000",
                             "flags1": "0x24007"}, "t29")
    n3 = len(navmap.read_tsv(mj.path("jumps.tsv")))
    dvj.record_reflex_jumps({"result": "arrived", "stall_jump_at": "100.0000,50.0000,0.0", "pos": "101.0000,50.0000",
                             "flags1": "0x24007"}, "t29")
    n4 = len(navmap.read_tsv(mj.path("jumps.tsv")))
    ltj = logtext(lpj)
    check("29 C: reflex jump then offroute in the air: not learned (%d rows); offroute 4 yd later: not learned (%d); "
          "offroute 20 yd later: learned (%d); then arrived: learned (%d); stats %s" % (
              n1, n2, n3, n4, dvj.stats.get("reflex_not_learned")),
          n1 == 0 and n2 == 0 and n3 == 1 and n4 == 2 and dvj.stats.get("reflex_not_learned") == 2 and
          "followed by offroute 4.0 yd later: not learned" in ltj and "(still in the air): not learned" in ltj and
          dvj.stats.get("reflex_ok") == 2)

    # ---------------- D: the result word leftover ----------------
    def ia_drv(name, ia, looks=None):
        dd = os.path.join(tmp, "r29_ia_" + name)
        mm = _t18_map(dd, [lineL])
        exi = _Fake29(os.path.join(dd, "exec"), 9918, (50.0, 50.0), [], ia=ia, looks=looks)
        dvi = Driver(mm, exi, Log(os.path.join(dd, "drive.log"), echo=False), dict(cfg), dd)
        dvi.pos = (50.0, 50.0, 0.0)
        return mm, exi, dvi, os.path.join(dd, "drive.log")
    mm, exi, dvi, lpi = ia_drv("once", [("leftover", {"leftover_npc": "777"}),
                                        ("window", {"stand": "50.0000,50.0000,0.0", "win": "0x1"})])
    r_, res_ = dvi.do_interact("4242", (51.0, 50.0), "t29", max_steps=0, sight=0)
    check("29 D: interact2 leftover once, then window: the same call repeated (%d calls, %s), the window counts (%s), "
          "no hard stop" % (len(exi.ia_calls), exi.ia_calls, r_),
          r_ == "window" and len(exi.ia_calls) == 2 and exi.ia_calls[0] == exi.ia_calls[1] and
          dvi.stats.get("ia_leftover") == 1 and "the same call once more" in logtext(lpi))
    mm, exi, dvi, lpi = ia_drv("twice", [("leftover", {"leftover_npc": "777", "stand": "50.1000,50.0000,0.0"}),
                                         ("leftover", {"leftover_npc": "777", "stand": "50.1000,50.0000,0.0"})])
    got = None
    try:
        dvi.do_interact("4242", (51.0, 50.0), "t29", max_steps=0, sight=0)
    except TargetLeftover as e:
        got = e
    except HardStop as e:
        got = e
    check("29 D: leftover twice: the target ends (%s: %s), no spot / visit rows (%d, %d), no hard stop" % (
        type(got).__name__, got and str(got)[:90], len(navmap.read_tsv(mm.path("spots.tsv"))),
        len(navmap.read_tsv(mm.path("visits.tsv")))),
        isinstance(got, TargetLeftover) and "777" in got.reason and len(exi.ia_calls) == 2 and
        not navmap.read_tsv(mm.path("spots.tsv")) and not navmap.read_tsv(mm.path("visits.tsv")))
    dvi._visit = lambda t: dvi.do_interact("4242", (51.0, 50.0), "t29", max_steps=0, sight=0) and ("visited", "", "")
    exi.ia = [("leftover", {"leftover_npc": "888"}), ("leftover", {"leftover_npc": "888"})]
    vs_ = dvi.visit({"npc_id": "4242", "state": "todo"})
    check("29 D: visit() turns it into failed with a reason that names leftover_npc (%s)" % (vs_,),
          vs_[0] == "failed" and vs_[1] == "leftover" and "888" in vs_[2])
    mm, exi, dvi, lpi = ia_drv("look", [], looks=[("leftover", {"leftover_npc": "999", "seen": "4242:10:5:5",
                                                                "opened": "4243:50.0:50.0"}),
                                                   ("leftover", {"leftover_npc": "999"})])
    got = None
    try:
        lr_ = dvi.look_round("t29")
        sl_ = dvi.spot_look("4242", (51.0, 50.0), "t29")
    except HardStop as e:
        got = e
        lr_ = sl_ = "hard"
    check("29 D: look rounds ending leftover: nothing identified (%s, %s), no sighting / spot rows (%d, %d), no hard "
          "stop (%s)" % (lr_, sl_, len(navmap.read_tsv(mm.path("sightings.tsv"))),
                         len(navmap.read_tsv(mm.path("spots.tsv"))), got and got.result),
          got is None and lr_ == ([], []) and sl_ is None and not navmap.read_tsv(mm.path("sightings.tsv")) and
          not navmap.read_tsv(mm.path("spots.tsv")) and dvi.stats.get("look_leftover") == 2)
    check("29 D: leftover is a known interact2 word", "leftover" in INTERACT_RESULTS)

    # ---------------- E: a blind minimap look removes no seen ground ----------------
    mo = navmap.NavMap(9929, mapdir=os.path.join(tmp, "r29_mapo"), scale=(17.7, 11.8))
    sp_ = os.path.join(tmp, "r29_mmscan.txt")

    def scan(rows):
        with open(sp_, "w", encoding="ascii", newline="\n") as f:
            for (i, j, c) in rows:
                f.write("%.4f %.4f %s %s\n" % (i / 17.7, j / 11.8, c, "2.5" if c == "G" else "-"))
    pos_ = (890 / 17.7, 704 / 11.8)
    scan([(i, j, "G") for i in range(880, 900) for j in range(700, 708)])
    navmap.ingest_mmscan(mo, {"file": sp_}, pos_, "look:1")
    navmap.ingest_mmscan(mo, {"file": sp_}, pos_, "look:2")
    mo.build()
    n0 = len(mo.open)
    scan([(i, j, "X") for i in range(880, 900) for j in range(700, 708)])
    inf_ = navmap.ingest_mmscan(mo, {"file": sp_}, (870 / 17.7, 704 / 11.8), "look:3")
    mo.build()
    n1 = len(mo.open)
    scan([(i, j, "X") for i in range(880, 890) for j in range(700, 708)] + [(870, 700, "G")])
    inf2_ = navmap.ingest_mmscan(mo, {"file": sp_}, (870 / 17.7, 704 / 11.8), "look:4")
    mo.build()
    n2 = len(mo.open)
    check("29 E: a look that sees no ground at all removes no OPEN ground (%d -> %d cells, removed %d, blind %s); a "
          "look that sees some ground still removes (%d cells, removed %d)" % (
              n0, n1, inf_["removed"], inf_.get("blind"), n2, inf2_["removed"]),
          n0 == 160 and n1 == 160 and inf_["removed"] == 0 and inf_.get("blind") is True and
          inf2_["removed"] == 80 and n2 == 80)


def _t30_map(d, patrols=None, targets=None, levels=None, sightings=None):
    """Round 30 synthetic map (scale 2 yd per map unit): a road x 100-300 yd at y 100, a side street x 200 yd from y 100
    north to 40. patrols {npc id: [[(x, y) map units], ...]} -> patrols.tsv; targets [(id, name, x, y)] -> targets.tsv;
    levels: the coords of one levels circle; sightings [(id, x, y, bearing)]."""
    lineA = [(100.0 + k, 100.0) for k in range(201)]
    lineB = [(200.0, 100.0 - k) for k in range(61)]
    m = _t18_map(d, [lineA, lineB])
    rows = []
    for nid, paths in sorted((patrols or {}).items()):
        for k, pts in enumerate(paths):
            for s, (x, y) in enumerate(pts):
                rows.append([nid, str(k), str(s), "%.4f" % x, "%.4f" % y])
    if rows:
        navmap.write_tsv(patrols_path(m), PATROL_COLS, rows)
    trows = []
    for (nid, name, x, y) in targets or []:
        r_ = dict((c_, "") for c_ in TARGET_COLS)
        r_.update({"npc_id": nid, "name_en": name, "positions": "%.2f,%.2f" % (x, y), "state": "todo",
                   "attempts": "0", "visits": "0"})
        trows.append(r_)
    if trows:
        write_targets(m, trows)
    if levels:
        navmap.write_tsv(m.path("nogo.tsv"), ["kind", "coords", "reason"], [["levels", levels, "t30 zone"]])
    for k, (nid, x, y, b) in enumerate(sightings or []):
        navmap.log_sighting(m, nid, x, y, b, 20, 10, "look:t30:%d" % (k + 1), t=navmap.now_s() - 60.0)
    m.built = False
    m.ensure()
    return m


def run_tests_30(check, tmp):
    """Round 30 (NAV2_SPEC 28): patrol targets. patrols.tsv writer / loader, length / closed / lap, the bearing estimate
    on the path, the watch points, the wait loop (looks, catches by the mover rule, back to the watch point), the end
    states and reasons, the second watch point and the total cap, stop file / combat, a non-patrol target unchanged,
    the dry run, the summary line and the time account. Faked time: no real sleeping."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    NP = "4301"
    PATH = [(75.0, 50.5), (145.0, 50.5)]         # 140 yd, open, along the road 1 yd off it (yards x 150-290, y 101)
    PAT = {NP: [PATH]}
    TG = [(NP, "Patroller", 145.0, 52.0), ("4302", "Shopkeeper", 101.0, 44.0)]

    def logtext(lp):
        with open(lp, encoding="utf-8") as f:
            return f.read()

    def drv30(name, patrols=PAT, ia=None, looks=None, over=None, levels=None, pos=(50.0, 50.0), sightings=None):
        dd = os.path.join(tmp, "r30_" + name)
        mm = _t30_map(dd, patrols, TG, levels, sightings)
        ex = _Fake30(os.path.join(dd, "exec"), 9918, pos, [], ia=ia, looks=looks)
        c_ = dict(cfg)
        c_.update(over or {})
        dv = Driver(mm, ex, Log(os.path.join(dd, "drive.log"), echo=False), c_, dd)
        dv.pos = (pos[0], pos[1], 0.0)
        return mm, ex, dv, os.path.join(dd, "drive.log")

    def tgt(mm, nid):
        return [r_ for r_ in read_targets(mm) if r_["npc_id"] == nid][0]

    def seen_at(nid, wx, wy):
        """A look answer that identifies nid at the point (wx, wy) yards, bearing from where the fake stands."""
        def f(ex):
            b = math.degrees(math.atan2(wy - ex.y * 2.0, wx - ex.x * 2.0)) % 360.0
            return "ok", {"seen": "%s:%.1f:40x12" % (nid, b)}
        return f

    def win(ex, nid, x, y, kw):
        return "window", {"stand": "%.4f,%.4f,0.0" % (ex.x, ex.y), "win": "0x1"}

    # ---------------- 1: patrols.tsv, length, closed / open, lap ----------------
    class _DB(object):
        def f(self, typ, eid, name):
            return {4301: {1519: [[[75.0, 50.5], [75.0, 50.5], [145.0, 50.5]]], 1537: [[[1.0, 1.0], [2.0, 2.0]]]},
                    4302: {1519: [[[10.0, 10.0]]]},
                    4303: {"1519": [[[20.0, 20.0], [20.0, 20.0]]], 1537: [[[3.0, 3.0], [9.0, 9.0]]]}}.get(eid)
    d1 = os.path.join(tmp, "r30_db")
    m1 = _t30_map(d1, None, TG + [("4303", "Other", 20.0, 20.0)])
    MAP_ZONE[9918] = "zone_1519"
    try:
        out1 = []
        got1 = write_patrols(m1, _DB(), out=out1.append)
    finally:
        MAP_ZONE.pop(9918, None)
    lp1 = load_patrols(m1)
    loop = [(75.0, 50.5), (145.0, 50.5), (145.0, 60.5), (75.0, 60.5), (75.0, 50.5)]
    check("30 1: patrols.tsv from QuestieDB: the duplicate point dropped, other zones and paths of one point ignored "
          "(%s; %s); loaded back the same (%s)" % (sorted(got1), out1[:1], lp1),
          sorted(got1) == [NP] and lp1 == {NP: [PATH]} and len(navmap.read_tsv(patrols_path(m1))) == 2 and
          "140 yd, open" in out1[0])
    check("30 1: length / closed / lap: open path 140 yd, lap %.0f s (2 x 140 / 2.5); closed loop %.0f yd, lap %.0f s; "
          "zone 1519 of map 1453 (%s)" % (patrol_lap_s(m1, PATH, 2.5), patrol_length_yd(m1, loop),
                                          patrol_lap_s(m1, loop, 2.5), patrol_zone_id(1453)),
          abs(patrol_length_yd(m1, PATH) - 140.0) < 1e-6 and not patrol_closed(m1, PATH) and
          abs(patrol_lap_s(m1, PATH, 2.5) - 112.0) < 1e-6 and patrol_closed(m1, loop) and
          abs(patrol_length_yd(m1, loop) - 320.0) < 1e-6 and abs(patrol_lap_s(m1, loop, 2.5) - 128.0) < 1e-6 and
          patrol_zone_id(1453) == 1519 and patrol_paths_of({"1519": [[[1, 2], [3, 4]]]}, 1519) == [[(1.0, 2.0),
                                                                                                    (3.0, 4.0)]])
    mm, ex, dv, lp = drv30("short", patrols={NP: [PATH], "4302": [[(100.0, 53.0), (100.0, 58.0)]]})
    check("30 1: patrol target only with a path of patrol_min_yd or more (4301: %s, 4302 with 10 yd: %s, 4303 none: "
          "%s); is_mover for a patrol target (%s)" % (dv.is_patrol(tgt(mm, NP)), dv.is_patrol(tgt(mm, "4302")),
                                                dv.is_patrol_id("4303"), dv.is_mover(tgt(mm, NP), 0.0)),
          dv.is_patrol(tgt(mm, NP)) and not dv.is_patrol(tgt(mm, "4302")) and not dv.is_patrol_id("4303") and
          dv.is_mover(tgt(mm, NP), 0.0))

    # ---------------- 2: the estimate on the path ----------------
    lines2 = [[(55.0, 40.0), (55.0, 60.0)], [(65.0, 40.0), (65.0, 60.0)]]    # x 110 and 130 yd, y 80-120 yd
    e0 = patrol_estimate(m1, lines2, (50.0, 50.0), 0.0)
    e30 = patrol_estimate(m1, lines2, (50.0, 50.0), 30.0)
    e180 = patrol_estimate(m1, lines2, (50.0, 50.0), 180.0)
    check("30 2: estimate: bearing 0 crosses both paths -> the nearer crossing %s %.1f yd (%d crossings); bearing 30 "
          "-> the least-off point of the crossing %s; bearing 180 (no path) -> 8 yd along it %s" % (
              e0["pt"], e0["d"], e0["n"], e30["pt"], e180["pt"]),
          e0["kind"] == "path" and e0["n"] == 2 and abs(e0["pt"][0] - 55.0) < 1e-6 and abs(e0["pt"][1] - 50.0) < 1e-6
          and abs(e0["d"] - 10.0) < 1e-6 and e30["kind"] == "path" and abs(e30["pt"][0] - 55.0) < 1e-6 and
          abs(e30["pt"][1] - 53.0) < 1e-6 and e30["off"] <= 1.0 and e180["kind"] == "guess" and
          abs(e180["pt"][0] - 46.0) < 1e-6 and abs(e180["pt"][1] - 50.0) < 1e-6)
    e45 = patrol_estimate(m1, lines2, (50.0, 50.0), 0.0, see_yd=20.0)
    check("30 2: only path points within patrol_see_yd count (see 20 yd: %s, %d crossing)" % (e45["pt"], e45["n"]),
          e45["n"] == 1 and abs(e45["pt"][0] - 55.0) < 1e-6)

    # ---------------- 3: watch points ----------------
    mm, ex, dv, lp = drv30("wp")
    wps, ref = dv.patrol_watch_points(PATH and [PATH], "t30")
    lst = (145.0, 52.0)
    check("30 3: watch points: nearest to the path on known ground first, then the route; the second %.0f+ yd along "
          "the path (%s); the listed dead end %s is not used" % (
              cfg["patrol_point_gap_yd"], ["%.2f,%.2f path %.1f route %.0f" % (w["goal"][0], w["goal"][1],
                                                                              w["path_yd"], w["route_yd"])
                                           for w in wps], lst),
          len(wps) == 2 and wps[0]["path_yd"] <= 1.5 and 73.5 <= wps[0]["goal"][0] <= 75.5 and
          wps[1]["s"] - wps[0]["s"] >= 60.0 and wps[1]["path_yd"] <= 1.5 and
          all(mm.yd_dist(w["goal"][0], w["goal"][1], lst[0], lst[1]) > 40.0 for w in wps))
    mz, exz, dvz, lpz = drv30("wp_levels", levels="75 50 15")
    wpz, refz = dvz.patrol_watch_points([PATH], "t30")
    check("30 3: a place inside a levels zone is refused (%d refused; first watch point %s)" % (
        refz["levels"], wpz and "%.2f,%.2f" % wpz[0]["goal"]),
          wpz and refz["levels"] > 0 and mz.in_levels(*wpz[0]["goal"]) is None and wpz[0]["goal"][0] * 2.0 > 164.0)
    far = {NP: [[(110.0, 70.0), (145.0, 70.0)]]}       # 40 yd south of the road
    mn, exn, dvn, lpn = drv30("wp_none", patrols=far, ia=[("window", {"stand": "145.0000,50.5000,0.0"})])
    vs_ = dvn.visit(tgt(mn, NP))
    ltn = logtext(lpn)
    check("30 3: no watch point -> the log says why and the old flow runs (%s; interact2 at the listed position %s)" % (
        vs_, exn.ia_xy[:1]),
          "no watch point on known ground" in ltn and "the old flow runs" in ltn and exn.ia_xy and
          exn.ia_xy[0][1:3] == (145.0, 52.0) and exn.look_n == 0)

    # ---------------- 4 + 11: the wait loop in a campaign: not seen twice, seen, window ----------------
    mm, ex, dv, lp = drv30("catch", looks=[("ok", {}), ("ok", {}), seen_at(NP, 170.0, 101.0)], ia=[win])
    wp0 = dv.patrol_watch_points([PATH], "t30")[0][0]["goal"]
    summ = dv.campaign(limit=1, ids=[NP], force=True)
    t4 = tgt(mm, NP)
    lt = logtext(lp)
    est = patrol_estimate(mm, [PATH], (ex.x, ex.y), math.degrees(math.atan2(101.0 - ex.y * 2.0, 170.0 - ex.x * 2.0))
                          % 360.0)
    sg4 = [r_ for r_ in navmap.read_tsv(mm.path("sightings.tsv")) if r_["npc_id"] == NP]
    check("30 4: not seen twice (waits %s), seen on the third look -> the facing call at the estimated point %s (%s) "
          "-> window -> %s" % (ex.waits, est["pt"], ex.ia_xy, t4["state"]),
          t4["state"] == "visited" and ex.waits == [3.0, 3.0] and ex.look_n == 3 and len(ex.ia_xy) == 1 and
          ex.ia_xy[0][1:3] == (round(est["pt"][0], 4), round(est["pt"][1], 4)) and ex.ia_xy[0][3] is not None and
          abs(ex.ia_xy[0][3] - math.degrees(math.atan2(101.0 - ex.y * 2.0, 170.0 - ex.x * 2.0))) < 0.2 and
          t4["reason"].startswith("patrol: caught") and est["kind"] == "path" and
          mm.yd_dist(ex.x, ex.y, wp0[0], wp0[1]) < 1.3)
    check("30 4: no standing spot / learned spot / stand written (spots %d, learned %d, stand %r); the sighting logged "
          "as moving (%s)" % (len(navmap.read_tsv(mm.path("spots.tsv"))),
                              len(navmap.read_tsv(mm.path("learned_spots.tsv"))), t4["stand"],
                              [r_["src"] for r_ in sg4]),
          not navmap.read_tsv(mm.path("spots.tsv")) and not navmap.read_tsv(mm.path("learned_spots.tsv")) and
          t4["stand"] == "" and sg4 and all(r_["src"].startswith("moving") for r_ in sg4) and
          "patrol target: no standing spot recorded" in lt and NP not in navmap.load_sightings(mm))
    tm4 = [r_ for r_ in summ.get("times", []) if r_["npc_id"] == NP]
    check("30 11: the summary line (%s) and the time account: the waits are standing of the target (%s)" % (
        [ln_ for ln_ in summ["text"].split("\n") if ln_.startswith("patrol targets")],
        tm4 and "stand %.1f, waits %.1f" % (tm4[0]["stand_s"], sum(ex.waits))),
          "patrol targets 1: waited " in summ["text"] and "at 1 place(s), looks 3, sightings 1, catch tries 1, caught 1"
          in summ["text"] and tm4 and tm4[0]["stand_s"] >= sum(ex.waits) - 0.01 and tm4[0]["state"] == "visited")

    # ---------------- 5: catches that fail, back to the watch point, caught ----------------
    def move_fail(ex_, nid, x, y, kw):
        ex_.x += 10.0       # 20 yd east along the road
        return "lostsight", {"target": nid}
    mm, ex, dv, lp = drv30("retry", looks=[seen_at(NP, 165.0, 101.0), seen_at(NP, 190.0, 101.0),
                                           seen_at(NP, 172.0, 101.0)],
                           ia=[("stepsout", {"target": NP}), ("notseen", {"target": NP}), move_fail, win])
    wp5 = dv.patrol_watch_points([PATH], "t30")[0][0]["goal"]
    st5 = dv.visit(tgt(mm, NP))
    lt = logtext(lp)
    at5 = [w_ for w_ in ex.walks if mm.yd_dist(w_[-1]["x"], w_[-1]["y"], wp5[0], wp5[1]) < 1.3]
    check("30 5: seen, catch stepsout + notseen with it as the hard target, seen again, a catch that carried the "
          "character 20 yd off -> walked back -> seen, caught (%s; interact2 calls %d, legs ending at the watch point "
          "%d, waits %s)" % (st5[:2], len(ex.ia_xy), len(at5), ex.waits),
          st5[0] == "visited" and len(ex.ia_xy) == 4 and len(at5) == 2 and ex.waits == [] and
          "with it as the hard target; looking again at once" in lt and "walking back" in lt and
          dv.stats.get("patrol_catch_tries") == 3 and "catch try 3" in st5[2])

    # ---------------- 6: seen but never caught; never seen ----------------
    over6 = {"patrol_wait_max_s": 30.0, "patrol_points_max": 1}
    mm, ex, dv, lp = drv30("nocatch", looks=[seen_at(NP, 170.0, 101.0)] * 40, over=over6)
    st6 = dv.visit(tgt(mm, NP))
    check("30 6: seen every look, never caught -> unreached (%s: %s), %.0f s at the watch point (budget 30 + one "
          "look)" % (st6[0], st6[2][:90], dv.stats.get("patrol_wait_s", 0.0)),
          st6[0] == "unreached" and st6[2].startswith("patrol: seen 5 time(s), not caught") and
          30.0 <= dv.stats.get("patrol_wait_s", 0.0) <= 30.0 + 6.0 + 1e-6)
    mm, ex, dv, lp = drv30("notseen", over=over6)
    st6b = dv.visit(tgt(mm, NP))
    ws6 = dv.stats.get("patrol_wait_s", 0.0)
    check("30 6: never seen -> not_found (%s: %s); waits %s (sum %.0f <= 30), %.0f s at the watch point (30 + one "
          "look)" % (st6b[0], st6b[2][:100], ex.waits, sum(ex.waits), ws6),
          st6b[0] == "not_found" and st6b[2].startswith("patrol: not seen in 32 s at ") and
          "path 140 yd open, lap about 112 s" in st6b[2] and sum(ex.waits) <= 30.0 + 1e-6 and
          30.0 <= ws6 <= 30.0 + 4.0 + 1e-6 and ex.look_n == 5)

    # ---------------- 7: the second watch point, the total cap ----------------
    mm, ex, dv, lp = drv30("second", over={"patrol_wait_max_s": 30.0, "patrol_total_max_s": 45.0})
    wps7 = dv.patrol_watch_points([PATH], "t30")[0]
    st7 = dv.visit(tgt(mm, NP))
    end2 = ex.walks[-1][-1] if ex.walks else None
    w7 = dv.stats.get("patrol_wait_s", 0.0)
    check("30 7: silent at watch point 1 -> watch point 2 with what is left of patrol_total_max_s (%s; %d legs, the "
          "last ends at %s; %.0f s waited in all, cap 45 + one look per watch point)" % (
              st7[0], len(ex.walks), end2 and "%.2f,%.2f" % (end2["x"], end2["y"]), w7),
          st7[0] == "not_found" and len(wps7) == 2 and
          mm.yd_dist(end2["x"], end2["y"], wps7[1]["goal"][0], wps7[1]["goal"][1]) < 1.3 and
          45.0 <= w7 <= 45.0 + 2 * 4.0 + 1e-6 and dv.stats.get("patrol_places") == 2 and
          "at watch point 2" in logtext(lp))
    mm, ex, dv, lp = drv30("cap", over={"patrol_wait_max_s": 30.0, "patrol_total_max_s": 30.0})
    st7b = dv.visit(tgt(mm, NP))
    check("30 7: patrol_total_max_s spent at watch point 1 -> watch point 2 not used (%s, %d legs, none toward it)" % (
        st7b[0], len(ex.walks)),
          st7b[0] == "not_found" and "watch point 2 not used" in logtext(lp) and
          not any(mm.yd_dist(w_[-1]["x"], w_[-1]["y"], wps7[1]["goal"][0], wps7[1]["goal"][1]) < 5.0
                  for w_ in ex.walks))

    # ---------------- 8: stop file, combat ----------------
    def stop_then_ok(ex_):
        with open(os.path.join(tmp, "r30_stop", "STOP"), "w") as f_:
            f_.write("t30\n")
        return "ok", {}
    mm, ex, dv, lp = drv30("stop", looks=[("ok", {}), stop_then_ok])
    got = None
    try:
        dv.visit(tgt(mm, NP))
    except Stopped as e:
        got = e
    os.remove(os.path.join(tmp, "r30_stop", "STOP"))
    check("30 8: STOP file during the wait -> Stopped propagates (%s; looks %d)" % (got, ex.look_n),
          isinstance(got, Stopped) and ex.look_n == 2)
    mm, ex, dv, lp = drv30("combat", looks=[("ok", {"combat_end": "1", "combat_ms": "800"})],
                           over={"maps": {"9918": {"combat": "run"}}})
    got = None
    try:
        dv.visit(tgt(mm, NP))
    except CombatSeen as e:
        got = e
    check("30 8: combat during a look -> CombatSeen (the campaign's flee path), nothing interacted (%s, ia %d)" % (
        type(got).__name__, len(ex.ia_xy)), isinstance(got, CombatSeen) and not ex.ia_xy)

    # ---------------- 9: a non-patrol target with a sighting: unchanged ----------------
    def sight_run(name, patrols):
        mm_, ex_, dv_, lp_ = drv30(name, patrols=patrols, ia=[win],
                                   sightings=[("4302", 100.0, 47.0, None)])
        b_ = mm_.bearing_to((100.0, 47.0), (101.0, 44.0))
        navmap.log_sighting(mm_, "4302", 100.0, 47.0, b_, 20, 10, "look:t30:9")
        r_ = dv_.visit(tgt(mm_, "4302"))
        walks_ = [[(round(q["x"], 4), round(q["y"], 4)) for q in w_] for w_ in ex_.walks]
        return r_, walks_, list(ex_.ia_xy), logtext(lp_), ex_.look_n
    a9 = sight_run("sight_a", None)
    b9 = sight_run("sight_b", {"4303": [PATH]})
    check("30 9: a non-patrol target with a sighting: visit_from_sighting as before, the same walks and interact2 "
          "calls with and without an unrelated patrols.tsv (%s / %s; %s)" % (a9[0][:2], b9[0][:2], a9[2]),
          a9[0] == b9[0] and a9[1] == b9[1] and a9[2] == b9[2] and a9[0][0] == "visited" and
          "sighting from 100.0000,47.0000" in a9[3] and "sighting from 100.0000,47.0000" in b9[3] and
          "patrol" not in b9[3] and a9[4] == b9[4] == 0)

    # ---------------- 10: dry run ----------------
    dd10 = os.path.join(tmp, "r30_dry")
    m10 = _t30_map(dd10, PAT, TG)
    c10 = dict(cfg)
    c10["outdir"] = os.path.join(dd10, "out")
    c10["prefix_steps"] = ["navchar:1"]
    os.makedirs(c10["outdir"], exist_ok=True)
    lp10 = os.path.join(dd10, "drive.log")
    ex10 = LiveExecutor(c10, Log(lp10, echo=False), dry_run=True, dry_pos=(50.0, 50.0), mapid=9918)
    dv10 = Driver(m10, ex10, Log(lp10, echo=False), c10, dd10)
    dv10.pos = (50.0, 50.0, 0.0)
    sent = []
    real_run = subprocess.run

    def no_run(*a, **k):
        sent.append(a)
        raise RuntimeError("t30: nothing may be run in a dry run")
    subprocess.run = no_run
    try:
        st10 = dv10.visit(tgt(m10, NP))
    finally:
        subprocess.run = real_run
    lt10 = logtext(lp10)
    check("30 10: dry run: nothing run (%d), the plan logged (watch points, distance to the path, route, lap, budget): "
          "%s" % (len(sent), st10),
          st10 == ("todo", "dryrun", "") and not sent and "patrol watch point 1/2 at " in lt10 and
          "patrol watch point 2/2 at " in lt10 and "yd from the path" in lt10 and "route " in lt10 and
          "lap about 112 s" in lt10 and "budget per watch point 176 s" in lt10 and
          all(not any(s_.startswith("look") or s_.startswith("interact2") for s_ in c_) for c_ in ex10.commands))

    # ---------------- 3b (round 30b): a path that passes the same place twice ----------------
    # road y 100 yd (x 100-300), a street y 104 yd (x 140-200) joined to it at both ends; the path runs east on the
    # street (150 -> 190), steps to y 101 and comes back west 1 yd off the road to x 151: 82 yd, open, its last part
    # within 4.3 yd of its start
    dtw = os.path.join(tmp, "r30_twin")
    mtw = _t18_map(dtw, [[(100.0 + k, 100.0) for k in range(201)], [(140.0 + k, 104.0) for k in range(61)],
                         [(140.0, 100.0), (140.0, 104.0)], [(200.0, 100.0), (200.0, 104.0)]])
    ptw = [(75.0, 52.0), (95.0, 52.0), (95.0, 50.5), (75.5, 50.5)]
    dvt = Driver(mtw, _Fake30(os.path.join(dtw, "exec"), 9918, (50.0, 50.0), []),
                 Log(os.path.join(dtw, "drive.log"), echo=False), dict(cfg), dtw)
    dvt.pos = (50.0, 50.0, 0.0)
    dvt._indoors = False        # outdoors: two lines 4 yd apart are a street and a road, not two floors
    wtw, rtw = dvt.patrol_watch_points([ptw], "t30b")
    dvt.cfg["patrol_point_apart_yd"] = 0.0
    wtw0, _r0 = dvt.patrol_watch_points([ptw], "t30b")
    check("30 3b: the path comes back within 4.3 yd of itself after 82 yd: without the straight-line rule the second "
          "watch point is the near twin (%s); with patrol_point_apart_yd 30 it is refused (%d refused as apart) and, "
          "with no other candidate, one watch point is returned (%s)" % (
              ["%.2f,%.2f s %.0f" % (w["goal"][0], w["goal"][1], w["s"]) for w in wtw0], rtw["apart"],
              ["%.2f,%.2f s %.0f" % (w["goal"][0], w["goal"][1], w["s"]) for w in wtw]),
          not patrol_closed(mtw, ptw) and len(wtw0) == 2 and
          mtw.yd_dist(wtw0[0]["goal"][0], wtw0[0]["goal"][1], wtw0[1]["goal"][0], wtw0[1]["goal"][1]) < 6.0 and
          abs(wtw0[1]["s"] - wtw0[0]["s"]) >= 60.0 and len(wtw) == 1 and rtw["apart"] > 0 and
          mtw.yd_dist(wtw[0]["goal"][0], wtw[0]["goal"][1], wtw0[0]["goal"][0], wtw0[0]["goal"][1]) < 0.01)


def _t19_same_build(a, b):
    """Round 19: the differences between two built maps (graph arrays, adjacency lists in order, edge kinds, failed
    edges and their causes, against-cost marks, portals, joins, the cell classes, OPEN cells and the build stats
    without the timings): [] when they are the same."""
    bad = []
    for k in ("gx", "gy", "gkind", "gappr", "gpoly", "garc", "gstep", "gspd", "gind", "galive", "gzone", "gcov", "gclr",
              "gwside", "gbridge", "gadj", "gadj_all", "gfailed", "gfail_cause", "against_unproven_edges", "gportals",
              "gportal_unmatched", "gjoins", "field_touched_polys", "cls", "open", "closed", "stepdowns", "jumps"):
        if getattr(a, k, None) != getattr(b, k, None):
            bad.append(k)
    if dict(a.gekind) != dict(b.gekind):
        bad.append("gekind")
    ia, ib = dict(a.build_info), dict(b.build_info)
    for d in (ia, ib):
        for k in ("build_ms", "against_ms", "graph_build", "graph_changed_cells", "against_episodes_judged",
                  "cache_loaded", "cache_inputs_unchanged"):
            d.pop(k, None)
        d["graph"] = dict(d.get("graph", {}))
        d["graph"].pop("ms", None)
    if ia != ib:
        bad.append("build stats %s" % sorted(k for k in set(ia) | set(ib) if ia.get(k) != ib.get(k)))
    return bad


def _t19_plans(m, pairs):
    out = []
    for (s_, g_) in pairs:
        P = m.plan(s_, g_, final_walk=False)
        out.append((P.ok, round(P.length, 6) if P.ok else P.reason[:80],
                    [(round(q["x"], 6), round(q["y"], 6), q["mode"], tuple(q["flags"])) for q in P.points]))
    return out


def _t19_levels_map(d, lines, zone):
    """Round 19 synthetic map for the start rule inside a levels zone: lines = [(polyline in yards, indoors 0/1 or
    None)], each one recorded pass with its INDOORS column; zone = (x, y, r) yards, a levels circle."""
    os.makedirs(d, exist_ok=True)
    for fn in os.listdir(d):
        if os.path.isfile(os.path.join(d, fn)):
            open(os.path.join(d, fn), "w").close()
    m = navmap.NavMap(9919, mapdir=d, scale=(2.0, 2.0))
    rows = []
    t = 1000.0
    for seg, (pl, ind) in enumerate(lines):
        t += 10.0
        for k in range(1, len(pl)):
            (ax, ay), (bx, by) = pl[k - 1], pl[k]
            n = max(1, int(round(math.hypot(bx - ax, by - ay))))
            for j in range(0 if k == 1 else 1, n + 1):
                t += 0.15
                x, y = ax + (bx - ax) * j / float(n), ay + (by - ay) * j / float(n)
                rows.append(["seed:t19:%d" % seg, "%.3f" % t, "%.4f" % (x / 2.0), "%.4f" % (y / 2.0), "t19",
                             "" if ind is None else str(ind)])
    navmap.write_tsv(m.path("seed.tsv"), ["seg", "t", "x", "y", "session", "in"], rows)
    navmap.write_tsv(m.path("nogo.tsv"), ["kind", "coords", "reason"],
                     [["levels", "%.4f %.4f %g" % (zone[0] / 2.0, zone[1] / 2.0, zone[2]), "t19 floors"]])
    m.built = False
    m.ensure()
    return m


def run_tests_19(check, tmp):
    """Round 19: the map build from kept products (incremental builds and the build cache on disk give what a build from
    scratch gives), one build per event in the leg loop, the level-test rows on demand, the reasons that keep the plan
    (known step-downs / jumps), the minimap zoom check, the straight connector beside a recorded line, `plan --out`
    headers, the start inside a levels zone by INDOORS."""
    import shutil
    cfg = default_config()
    cfg["explore_enabled"] = False
    # ---------------- A: incremental builds and the build cache on a copy of the real data ----------------
    d = os.path.join(tmp, "r19_inc", "1453")
    m = test_map_copy(d)
    m.build_cache_enabled = True
    t0 = time.time()
    m.build()
    t_cold = time.time() - t0
    pairs = [((47.5988, 57.6412), (74.90, 93.20)), ((45.9732, 68.5892), (76.22, 42.95)),
             ((58.6552, 64.3284), (68.4316, 50.2120)), ((67.7392, 63.7096), (76.22, 42.95))]
    logs = os.path.join(os.path.dirname(navmap.HERE), "logs", "nav2")
    rows_ = navmap.read_tsv(os.path.join(navmap.NAVROOT, "1453", "legs.tsv"))
    line_ = dict((int(r["leg"]), r["line"]) for r in rows_ if r["session"] == "20261117145450")

    def stage1():
        csv_ = os.path.join(logs, "walk2_851.csv")
        if 1 in line_ and os.path.isfile(csv_):
            res = navmap.parse_result_line(line_[1])
            res["csv"] = csv_
            navmap.ingest_walk(m, res, csv_, "exec:t19:1")
            return "stored leg walk2_851 ingested (walked, minimap water / void / ground, coverage, step-down)"
        w = navmap.read_tsv(m.path("walked.tsv"))[-400:]
        m.log_walked("exec:t19:1", [(float(r["t"]) + 1e5, float(r["x"]) + 0.02, float(r["y"]), r.get("flags", ""))
                                    for r in w])
        return "400 walked rows copied (logs/nav2/walk2_851.csv not found)"

    def stage2():
        # a stall on a recorded line, an obstacle stall, a closed place, a contact, a jump, a step and a drop, minimap
        # water on a line (nodes die there), E rows
        m.log_stall(58.0, 64.30, 0.0, "exec:t19:2", "ground=SEED")
        m.log_stall(60.0, 66.00, 90.0, "exec:t19:2", "ground=UNKNOWN")
        m.log_closed(62.0, 64.0, 45.0, "stall", "exec:t19:2", "t19")
        navmap.append_tsv(m.path("contacts.tsv"), ["t", "x", "y", "src"], [["1.0", "61.5000", "64.2000", "t19"]])
        m.log_jump(57.9, 64.30, 0.0, "ok", "exec:t19:2", "t19")
        m.log_stepdown(59.0, 64.30, 59.05, 64.30, 200, 0.0, "exec:t19:2", "step", 200)
        m.log_stepdown(63.0, 64.0, 63.1, 64.0, 600, 0.0, "exec:t19:2", "drop", 600)
        m.log_mmwater([(50.0 + k * 0.05, 64.30, 5.0) for k in range(10)], "exec:t19:2:out")
        m.log_open([(55.0, 60.0, "E", None, None), (55.05, 60.0, "E", None, None)], "edge:t19:2")
        return "stalls, closed place, contact, jump, step, drop, minimap water, E rows"

    def stage3():
        w = navmap.read_tsv(m.path("walked.tsv"))[-200:]
        m.log_walked("exec:t19:3", [(float(r["t"]) + 2e5, float(r["x"]) + 0.03, float(r["y"]) + 0.03,
                                     r.get("flags", "")) for r in w])
        m.retract(["exec:t19:2:out"], "t19 retract")
        return "walked rows of a second pass, the stage-2 water retracted"
    for k_, fn in ((1, stage1), (2, stage2), (3, stage3)):
        what = fn()
        t0 = time.time()
        m.build()
        t_inc = time.time() - t0
        gb = m.build_info.get("graph_build")
        f = navmap.NavMap(1453, mapdir=d)
        f.build_cache_enabled = False
        f.build()
        bad = _t19_same_build(m, f)
        pm, pf = _t19_plans(m, pairs), _t19_plans(f, pairs)
        check("19: incremental build after stage %d (%s): %s in %.2f s (full build %.1f s); same graph / cells / stats "
              "as a build from scratch (%s) and the same 4 plans (%s)" % (
                  k_, what, gb, t_inc, f.build_info.get("build_ms", 0) / 1000.0, bad or "same",
                  "same" if pm == pf else "DIFFER"), gb == "incremental" and not bad and pm == pf)
        del f       # one map of the real data at a time besides m (about 1 GB each)
    # refresh after a build: E rows and a closed edge, a closed place
    m.log_open([(56.0, 61.0, "E", None, None)], "edge:t19:r")
    r1 = m.refresh_late()
    m.log_closed_edge(58.60, 64.30, 58.65, 64.33, "t19", refresh=True)
    m.log_closed(64.0, 63.0, 90.0, "stall", "exec:t19:r", "t19", refresh=True)
    f = navmap.NavMap(1453, mapdir=d)
    f.build_cache_enabled = False
    f.build()
    bad = _t19_same_build(m, f)
    check("19: E rows, a closed edge and a closed place applied after a build without a new build (refresh %s, still "
          "built %s, %d refreshes): same as a build from scratch (%s)" % (r1, m.built, getattr(m, "refreshes", 0),
                                                                         bad or "same"),
          r1 and m.built and getattr(m, "refreshes", 0) == 3 and not bad)
    del f
    # a refresh is refused once a cell input changed since the build
    m.log_stall(58.2, 64.30, 0.0, "exec:t19:r", "ground=SEED")
    r2 = m.refresh_late(closed=True)
    check("19: refresh_late refuses after a stall row was written (cell input changed): %s" % r2, r2 is False)
    m.build()
    # the level-test rows on demand are the rows of the whole-map level adjacency
    full_l = m._level_adj()
    nb = sum(1 for i in range(0, len(m.gx), 7) if sorted(full_l[i]) != sorted(m._lad_row(i)))
    t0 = time.time()
    m._lad_memo = None
    lv = m.level_check(68.4316, 50.2120)
    t_lv = time.time() - t0
    check("19: level-test rows on demand = the whole-map level adjacency (%d of every 7th of %d rows differ); one "
          "level test %.3f s" % (nb, len(m.gx), t_lv), nb == 0 and lv.get("ambiguous") is not None)
    del full_l
    # the build cache on disk: written, taken over by a new NavMap, which then builds incrementally the same map
    m.build_cache_autosave = False
    pth = m.save_build_cache()
    m2 = navmap.NavMap(1453, mapdir=d)
    m2.build_cache_enabled = True
    t0 = time.time()
    m2.build()
    t_warm = time.time() - t0
    bad = _t19_same_build(m2, m)
    check("19: build cache %s (%.0f MB): a new NavMap takes it over (cache_loaded %s, graph %s), first build %.2f s "
          "warm vs %.2f s cold; same as the map it was written from (%s)" % (
              os.path.basename(pth or "-"), os.path.getsize(pth) / 1e6 if pth else 0, m2.build_info.get("cache_loaded"),
              m2.build_info.get("graph_build"), t_warm, t_cold, bad or "same"),
          pth and m2.build_info.get("cache_loaded") and m2.build_info.get("graph_build") == "incremental" and not bad)
    del m2
    # never across a code change
    m3 = navmap.NavMap(1453, mapdir=d)
    m3._code_hash = lambda: "another version of navmap.py"
    check("19: a cache written by other code is not taken over (load_build_cache %s)" % m3.load_build_cache(),
          m3.load_build_cache() is False)
    del m3, m
    # a folded log whose first bytes changed: that fold is parsed again from the start, the build is the same as a
    # build from scratch of the changed file
    with open(os.path.join(d, "mmwater.tsv"), "r+b") as fh:
        b0 = fh.read(400)
        k0 = b0.index(b"\n", b0.index(b"\n") + 1) + 1       # first byte of the second data row
        fh.seek(k0)
        fh.write(b"9" if b0[k0:k0 + 1] != b"9" else b"8")
    m4 = navmap.NavMap(1453, mapdir=d)
    m4.build_cache_enabled = True
    took = m4.load_build_cache()
    dropped = "mmwater.tsv" not in (m4.__dict__.get("_fold_cache") or {})
    m4.build()
    f = navmap.NavMap(1453, mapdir=d)
    f.build_cache_enabled = False
    f.build()
    bad = _t19_same_build(m4, f)
    check("19: mmwater.tsv changed inside its folded part: the cache is taken (%s) but that fold is dropped (%s); the "
          "build is the same as a build from scratch (%s)" % (took, dropped, bad or "same"),
          took and dropped and not bad)
    del m4, f
    # config switch off: every build from scratch, no cache written
    m5 = navmap.NavMap(1453, mapdir=d)
    m5.build_cache_enabled = False
    m5.build()
    m5.built = False
    m5.build()
    check("19: build_cache_enabled false: the rebuild is a full build (%s), save_build_cache writes nothing (%s), "
          "refresh_late refuses (%s)" % (m5.build_info.get("graph_build"), m5.save_build_cache(), m5.refresh_late()),
          m5.build_info.get("graph_build") == "full" and m5.save_build_cache() is None and m5.refresh_late() is False)
    del m5
    check("19: config build_cache_enabled defaults to true, read by the Driver (%s)" % cfg.get("build_cache_enabled"),
          cfg.get("build_cache_enabled") is True)
    shutil.rmtree(os.path.dirname(d), ignore_errors=True)
    # ---------------- A.3: one build per event in the leg loop ----------------
    lineL = [(100.0 + k, 100.0) for k in range(301)]
    for name in ("stall", "nojump", "keylost"):
        dd = os.path.join(tmp, "r19_one_" + name)
        mm = _t18_map(dd, [lineL])
        if name == "nojump":
            mm.log_jump(55.0, 50.0, 0.0, "ok", "t19:earlier", "t19 known jump")    # 10 yd on: in the first leg
            mm.build()
        nb2 = [0]
        rb = mm.build

        def cb(*a, **k):
            nb2[0] += 1
            return rb(*a, **k)
        mm.build = cb
        exd = os.path.join(tmp, "r19_one_%s_exec" % name)
        os.makedirs(exd, exist_ok=True)

        def first(ex, rt, name=name, exd=exd):
            p0, p1 = rt["points"][0], rt["points"][-1]
            csvp = os.path.join(exd, "walk2_1.csv")
            if name == "stall":
                sx_ = p0["x"] + 10.0
                _t18_csv(csvp, [(p0["x"] * 2.0, p0["y"] * 2.0), (sx_ * 2.0, p1["y"] * 2.0)])
                return "stall", sx_, p1["y"], {"csv": csvp, "stall": "%.4f,%.4f,0.0" % (sx_, p1["y"]),
                                               "contact": "slide"}
            if name == "nojump":
                jp_ = [q for q in rt["points"] if "jump" in q.get("flags", [])]
                jx = jp_[0]["x"] if jp_ else p0["x"] + 5.0
                _t18_csv(csvp, [(p0["x"] * 2.0, p0["y"] * 2.0), ((jx - 0.3) * 2.0, p1["y"] * 2.0)])
                return "nojump", jx - 0.3, p1["y"], {"csv": csvp, "reason": "water"}
            _t18_csv(csvp, [(p0["x"] * 2.0, p0["y"] * 2.0), ((p0["x"] + 10.0) * 2.0, p1["y"] * 2.0)])
            return "keylost", p0["x"] + 10.0, p1["y"], {"csv": csvp, "keylost": "4"}
        bat = []

        class _CW(_Fake16):
            def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600, bat=bat, nb2=nb2):
                bat.append(nb2[0])
                return _Fake16.walk(self, route_path, max_s, shot, fall_ms)

            def wait(self, seconds):
                self.t += seconds
                return {"result": "ok"}
        exf = _CW(exd, 9918, (50.0, 50.0), [first])
        dvf = Driver(mm, exf, Log(os.path.join(dd, "drive.log"), echo=False), dict(cfg), dd)
        dvf.pos = (50.0, 50.0, 0.0)
        stf, _if = dvf.go_to((200.0, 50.0), dvf.new_budget(), "t19", final_walk=False)
        mm.build = rb
        check("19: a leg ending %s: %d build(s) before the next leg (round 18: 2 for a stall / nojump; round 20: 0 "
              "after keylost), %d "
              "refresh(es); the trip goes on (%s)" % (name, (bat[1] - bat[0]) if len(bat) > 1 else -1,
                                                       getattr(mm, "refreshes", 0), stf),
              len(bat) > 1 and bat[1] - bat[0] == (0 if name == "keylost" else 1) and stf == "arrived")
    # round 20 (by design): after a keylost leg nothing was learned: the next leg comes from the plan at hand, no build
    # ---------------- B: a step-down / jump at a known place keeps the plan ----------------
    cfg5 = dict(cfg, leg_seed_yd=40.0, leg_max_yd=40.0)
    for case in ("known", "new"):
        dd = os.path.join(tmp, "r19_kept_" + case)
        mm = _t18_map(dd, [lineL])
        exd = os.path.join(tmp, "r19_kept_%s_exec" % case)
        os.makedirs(exd, exist_ok=True)
        if case == "known":
            # an earlier run's record where the scripted leg's falling rows lie (rows 100-103 of the CSV, 35 yd on)
            mm.log_stepdown(67.45, 50.0, 67.55, 50.0, 180, 0.0, "exec:earlier:1", "step", 180)
            mm.build()

        def firstk(ex, rt, exd=exd):
            p0, p1 = rt["points"][0], rt["points"][-1]
            csvp = os.path.join(exd, "walk2_1.csv")
            _t18_csv(csvp, [(p0["x"] * 2.0, p0["y"] * 2.0), (p1["x"] * 2.0, p1["y"] * 2.0)],
                     falling_rows=(100, 101, 102, 103))
            return "arrived", p1["x"], p1["y"], {"csv": csvp}
        exk = _Fake16(exd, 9918, (50.0, 50.0), [firstk])
        dvk = Driver(mm, exk, Log(os.path.join(dd, "drive.log"), echo=False), dict(cfg5), dd)
        dvk.pos = (50.0, 50.0, 0.0)
        stk, _ik = dvk.go_to((200.0, 50.0), dvk.new_budget(), "t19", final_walk=False)
        ltk = open(os.path.join(dd, "drive.log"), encoding="utf-8").read()
        sd_rows = [r for r in navmap.read_tsv(mm.path("stepdown.tsv")) if r.get("src", "").startswith("exec:")]
        if case == "known":
            check("19: a step-down episode within 1.5 yd of an earlier record with the same direction is no news: the "
                  "next leg comes from the kept plan (%s; episodes %s)" % (
                      "no news" in ltk and "leg 2 (known ground, kept plan)" in ltk,
                      [(r["x0"], r["src"]) for r in sd_rows][:3]),
                  stk == "arrived" and "no news" in ltk and "leg 2 (known ground, kept plan)" in ltk)
        else:
            check("19: a step-down episode at a new place still drops the kept plan (%s)" % (
                "planned afresh (stepdowns 1)" in ltk), stk == "arrived" and "planned afresh (stepdowns 1)" in ltk)
    # a planned jump replayed where jumps.tsv already has an ok record
    dd = os.path.join(tmp, "r19_kept_jump")
    mm = _t18_map(dd, [lineL])
    mm.log_jump(60.0, 50.0, 0.0, "ok", "exec:earlier:2", "t19")
    mm.build()
    nbj = [0]
    rbj = mm.build

    def cbj(*a, **k):
        nbj[0] += 1
        return rbj(*a, **k)
    mm.build = cbj
    exd = os.path.join(tmp, "r19_kept_jump_exec")
    os.makedirs(exd, exist_ok=True)

    def firstj(ex, rt, exd=exd):
        p0, p1 = rt["points"][0], rt["points"][-1]
        csvp = os.path.join(exd, "walk2_1.csv")
        _t18_csv(csvp, [(p0["x"] * 2.0, p0["y"] * 2.0), (p1["x"] * 2.0, p1["y"] * 2.0)])
        nj = sum(1 for q in rt["points"] if "jump" in q.get("flags", []))
        return "arrived", p1["x"], p1["y"], {"csv": csvp, "jumps": str(nj)}
    batj = []

    class _CJ(_Fake16):
        def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600):
            batj.append(nbj[0])
            return _Fake16.walk(self, route_path, max_s, shot, fall_ms)
    exj = _CJ(exd, 9918, (50.0, 50.0), [firstj])
    dvj = Driver(mm, exj, Log(os.path.join(dd, "drive.log"), echo=False), dict(cfg5), dd)
    dvj.pos = (50.0, 50.0, 0.0)
    stj, _ij = dvj.go_to((200.0, 50.0), dvj.new_budget(), "t19", final_walk=False)
    mm.build = rbj
    ltj = open(os.path.join(dd, "drive.log"), encoding="utf-8").read()
    jflag = any("jump" in q.get("flags", []) for q in exj.walks[0]) if exj.walks else False
    check("19: a planned jump replayed where jumps.tsv already has an ok record is no news: kept plan (%s), no build "
          "before the next leg (%s), jump point in leg 1 (%s)" % (
              "leg 2 (known ground, kept plan)" in ltj, [b - a for a, b in zip(batj, batj[1:])][:1], jflag),
          stj == "arrived" and jflag and "leg 2 (known ground, kept plan)" in ltj and len(batj) > 1 and
          batj[1] - batj[0] == 0)
    # ---------------- C: minimap zoom ----------------
    hh = parse_hud_output("hud result=ok ok=1 map=1453 pos=50.0000,60.0000 heading=1.00 flags1=0x00007 mmzoom=0 "
                          "focus=-")
    check("19: the hud line's mmzoom is read (%s)" % hh.get("mmzoom"), hh.get("mmzoom") == "0")
    mzs = _t18_map(os.path.join(tmp, "r19_zmap"), [lineL])
    dz = Driver(mzs, None, Log(os.path.join(tmp, "r19_z.log"), echo=False), dict(cfg), tmp)
    o_, i_ = 0x20007, 0x20007 | (1 << navmap.F1_INDOORS)
    cases = [("5", o_, None, False), ("0", o_, None, True), ("3", i_, None, False), ("5", i_, None, True),
             ("3", o_, "in", False), ("3", o_, "mixed", False), ("3", o_, "out", False), ("5", o_, "out", False),
             ("-", o_, "out", False), (None, o_, None, False), ("1", i_, "in", True)]
    res_z = [(z, hex(f1), mo, bool(dz.mmzoom_problem(z, f1, "t", mo))) for (z, f1, mo, _e) in cases]
    check("19: mmzoom check (zoom, flags1, mm_mode -> stop): %s" % res_z,
          all(bool(dz.mmzoom_problem(z, f1, "t", mo)) == e for (z, f1, mo, e) in cases))
    cz = dict(cfg)
    cz["maps"] = {str(mzs.mapid): {"mmscale_out": 21.3, "mmscale_in": 23.7, "mmzoom_out": 4}}
    dz2 = Driver(mzs, None, Log(os.path.join(tmp, "r19_z2.log"), echo=False), cz, tmp)
    check("19: maps.<id>.mmzoom_out overrides the default (zoom 4 outdoors accepted: %s, 5 refused: %s)" % (
        dz2.mmzoom_problem("4", o_, "t", "out") is None, bool(dz2.mmzoom_problem("5", o_, "t", "out"))),
        dz2.mmzoom_problem("4", o_, "t", "out") is None and bool(dz2.mmzoom_problem("5", o_, "t", "out")))
    msg = dz.mmzoom_problem("0", o_, "hud at the start of go", "out") or ""
    check("19: the stop text names the level, the level it must be and the keys (%s)" % msg[:150],
          "level 0" in msg and "level 5" in msg and "numpad +" in msg)

    class _HudZ(object):
        kind = "fake"

        def __init__(self, z):
            self.z = z

        def hud(self):
            return {"ok": True, "x": 50.0, "y": 50.0, "facing": 0.0, "map": 9918, "flags1": 0x20007, "mmzoom": self.z}
    for z, stop in (("0", True), ("5", False), ("-", False)):
        dd = os.path.join(tmp, "r19_hz_" + z.replace("-", "u"))
        mm = _t18_map(dd, [lineL])
        dh = Driver(mm, _HudZ(z), Log(os.path.join(dd, "drive.log"), echo=False), dict(cfg), dd)
        got = None
        try:
            dh.refresh_pos("start of go")
        except HardStop as e:
            got = e.result
        check("19: hud with mmzoom=%s outdoors at the start: %s" % (z, got or "no stop"),
              (got == "mmzoom") == stop)
    # a leg whose result shows the wrong zoom: its minimap cells are not ingested, the walked track is; hard stop
    for z, stop in (("0", True), ("-", False)):
        dd = os.path.join(tmp, "r19_lz_" + z.replace("-", "u"))
        mm = _t18_map(dd, [lineL])
        exd = os.path.join(tmp, "r19_lz_%s_exec" % z.replace("-", "u"))
        os.makedirs(exd, exist_ok=True)

        def firstz(ex, rt, exd=exd, z=z):
            p0, p1 = rt["points"][0], rt["points"][-1]
            csvp = os.path.join(exd, "walk2_1.csv")
            _t18_csv(csvp, [(p0["x"] * 2.0, p0["y"] * 2.0), (p1["x"] * 2.0, p1["y"] * 2.0)])
            with open(os.path.join(exd, "walk2_1_water.txt"), "w") as fw:
                for k_ in range(5):
                    fw.write("%.4f %.4f 5.0\n" % ((p1["x"] * 2.0 + 20.0 + k_) / 2.0, (p1["y"] * 2.0 + 15.0) / 2.0))
            return "arrived", p1["x"], p1["y"], {"csv": csvp, "mmzoom": z, "flags1": "0x20007", "mm_mode": "out",
                                                 "mm_out": "21.30"}
        exz = _Fake16(exd, 9918, (50.0, 50.0), [firstz])
        dvz = Driver(mm, exz, Log(os.path.join(dd, "drive.log"), echo=False), dict(cfg5), dd)
        dvz.pos = (50.0, 50.0, 0.0)
        got = None
        try:
            dvz.go_to((200.0, 50.0), dvz.new_budget(), "t19", final_walk=False)
        except HardStop as e:
            got = e.result
        wr = [r for r in navmap.read_tsv(mm.path("mmwater.tsv")) if "t19" not in r.get("src", "")]
        cv = navmap.read_tsv(mm.path("mmcover.tsv"))
        wk = [r for r in navmap.read_tsv(mm.path("walked.tsv"))]
        lg = navmap.read_tsv(mm.path("legs.tsv"))
        if stop:
            check("19: a leg with mmzoom=0 outdoors: hard stop %s after the leg is in legs.tsv (%d rows); no minimap "
                  "water (%d rows) or coverage (%d) from it; its walked track is kept (%d rows)" % (
                      got, len(lg), len(wr), len(cv), len(wk)),
                  got == "mmzoom" and len(lg) == 1 and not wr and not cv and wk)
        else:
            check("19: a leg with mmzoom=- (unknown): no stop (%s), its minimap water is ingested (%d rows)" % (
                got, len(wr)), got is None and len(wr) == 5)
    # ---------------- D: the straight connector beside a recorded line ----------------
    for case, off, water, expect in (("near", 1.2, False, "connector"), ("water", 1.2, True, "stop"),
                                     ("far", 2.6, False, "stop")):
        dd = os.path.join(tmp, "r19_conn_" + case)
        mm = _t18_map(dd, [lineL], [(140.0, 100.0 + off + 0.5)] if water else None)

        class _ExL(_Fake16):
            def mmscan(self, png=None):
                return {"result": "ok", "ground_cells": "0"}
        exc = _ExL(os.path.join(dd, "exec"), 9918, (70.0, 50.0 + off / 2.0), [])
        dc = Driver(mm, exc, Log(os.path.join(dd, "drive.log"), echo=False), dict(cfg), dd)
        dc.pos = (70.0, 50.0 + off / 2.0, 0.0)
        dc.look = lambda why: 1
        dc._last_look_ground = 500        # the look saw plenty of ground: not the small-room case
        got = None
        try:
            pts = dc.connector_leg(dc.new_budget(), "t19", (100.0, 50.0))
        except HardStop as e:
            got, pts = e.result, None
        lt = open(os.path.join(dd, "drive.log"), encoding="utf-8").read() if os.path.isfile(
            os.path.join(dd, "drive.log")) else ""
        if expect == "connector":
            check("19: start %.1f yd beside a recorded line, no seen ground joins it: straight connector to the node "
                  "(%s), flags %s" % (off, "straight to the node" in lt, pts[-1]["flags"] if pts else None),
                  got is None and pts and len(pts) == 2 and pts[-1]["flags"] == ["narrow", "explore", "door"] and
                  "straight to the node" in lt and "attempt 1 of 3" in lt)
        else:
            check("19: start %.1f yd beside a recorded line%s: still the hard stop off_graph_no_seen_way (%s)" % (
                off, " with water beside the straight way" if water else " (farther than connector_direct_yd)", got),
                got == "off_graph_no_seen_way")
    # ---------------- E: plan --out writes the minimap scale header lines ----------------
    outp = os.path.join(tmp, "r19_plan_route.txt")
    import io
    import contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        rc = main(["--map", "1453", "--from", "68.0", "50.5", "plan", "--out", outp, "76.22", "42.95"])
    txt = open(outp, encoding="ascii").read() if os.path.isfile(outp) else ""
    mmc = load_config().get("maps", {}).get("1453", {})
    check("19: plan --out writes the mmscale / mmscale_in header lines of the driver's leg files (%s)" % [
        ln_ for ln_ in txt.splitlines() if ln_.startswith("mmscale")],
        rc == 0 and ("mmscale %g " % mmc.get("mmscale_out")) in txt and
        ("mmscale_in %g " % mmc.get("mmscale_in")) in txt)
    # ---------------- F: the start inside a levels zone by INDOORS ----------------
    zone = (100.0, 100.0, 15.0)
    mz = _t19_levels_map(os.path.join(tmp, "r19_lv1"), [
        ([(90.0, 100.3), (110.0, 100.3)], 0), ([(90.0, 101.5), (110.0, 101.5)], 1),
        ([(90.0, 103.6), (110.0, 103.6)], None)], zone)
    s1, w1 = mz.level_start(100.0, 100.0, indoors=True)
    s0, w0 = mz.level_start(100.0, 100.0, indoors=None)
    check("19: INDOORS=1, the nearest stretch (0.3 yd) is outdoors: left out, the indoor stretch 1.5 yd away is the "
          "start (%s)" % w1[:110], s1 is not None and all(abs(mz.gy[i] - 101.5) < 0.01 for _d, i in s1))
    check("19: indoors=None: the rule as before, the nearest stretch is 1.2 yd nearer than any other (%s)" % w0[:90],
          s0 is not None and all(abs(mz.gy[i] - 100.3) < 0.01 for _d, i in s0) and "left out" not in w0)
    mz2 = _t19_levels_map(os.path.join(tmp, "r19_lv2"), [
        ([(90.0, 99.0), (110.0, 99.0)], 1), ([(90.0, 101.0), (110.0, 101.0)], 1),
        ([(90.0, 100.2), (110.0, 100.2)], 0)], zone)
    s2, w2 = mz2.level_start(100.0, 100.0, indoors=True)
    check("19: two indoor stretches equally near (the outdoor one left out): still level_unknown (%s)" % w2[:120],
          s2 is None and "left out" in w2)


# ---------------------------------------------------------------------------
# section 12 tests (parsers, real-data checks on the 1453 data, corpserun with a scripted executor)
# ---------------------------------------------------------------------------

DASHEL = (74.26, 59.17)
CORPSE_TODAY = (73.5672, 60.1216)
GATE_1453 = (74.88, 93.17)


class CorpseScript(object):
    """Scripted executor for corpserun tests: hud answers from a state (map, x, y, dead, ghost), walk2 arrives at
    the route's last point unless a scripted answer says otherwise (e.g. mapchange onto the corpse map), dialogs
    answers from a list, navrelease / navrez change the state. Every call is recorded with its step list."""
    kind = "script"
    dry_run = False

    def __init__(self, outdir, cfg, state, dialogs=None, walks=None, release_to=None):
        self.outdir = outdir
        os.makedirs(outdir, exist_ok=True)
        self.prefix = list(cfg.get("prefix_steps") or [])
        self.combatrun = False
        self.ghost = False
        self.st = dict(state)
        self.dialog_answers = list(dialogs or [])
        self.walk_answers = list(walks or [])
        self.release_to = release_to
        self.calls = []
        self.routes = []
        self.t = 0.0
        self.n = 0

    def step_list(self, steps):
        extra = ["navghost"] if self.ghost else (["navset:combatrun:1"] if self.combatrun else [])
        return self.prefix + extra + list(steps)

    def _rec(self, name, steps):
        self.calls.append((name, ";".join(self.step_list(steps))))

    def clock(self):
        return self.t

    def route_path(self, n):
        return os.path.join(self.outdir, "route_%04d.txt" % n)

    def _flags(self):
        f = 0x20007
        if self.st.get("dead"):
            f |= 1 << navmap.F1_DEAD
        if self.st.get("ghost"):
            f |= 1 << navmap.F1_GHOST
        return f

    def hud(self):
        self._rec("hud", ["hud"])
        self.t += 0.3
        s = self.st
        return {"ok": True, "map": s["map"], "x": s["x"], "y": s["y"], "facing": 0.0, "flags1": self._flags(),
                "soft": "0", "line": "hud result=ok map=%d pos=%.4f,%.4f flags1=0x%05X" % (s["map"], s["x"], s["y"],
                                                                                         self._flags())}

    def _res(self, step, result, extra=None):
        d = {"step": step, "result": result, "pos": "%.4f,%.4f" % (self.st["x"], self.st["y"]), "facing": "0.0",
             "csv": None}
        d.update(extra or {})
        d["line"] = "%s result=%s %s" % (step, result, " ".join("%s=%s" % kv for kv in sorted(d.items())
                                                                if kv[0] not in ("step", "result", "csv")))
        return d

    def walk(self, route_path, max_s=60.0, shot=None, fall_ms=None):
        rt = navmap.parse_route(route_path)
        self._rec("walk2", ["walk2:%s:%d" % (route_path.replace("\\", "/"), int(max_s))])
        self.routes.append(dict(rt, ghost=self.ghost, path=route_path))
        self.n += 1
        if rt["map"] != self.st["map"]:
            return self._res("walk2", "mapchange")
        pts = rt["points"]
        sx, sy = rt["scale"]
        L = sum(math.hypot((b["x"] - a["x"]) * sx, (b["y"] - a["y"]) * sy) for a, b in zip(pts, pts[1:]))
        self.t += L / (8.75 if self.st.get("ghost") else 7.0) + 0.5
        if self.walk_answers:
            ans = self.walk_answers.pop(0)
            if ans is not None:
                return ans(self, rt)
        self.st["x"], self.st["y"] = pts[-1]["x"], pts[-1]["y"]
        return self._res("walk2", "arrived", {"dist_yd": "%.1f" % L, "idx": "%d/%d" % (len(pts) - 1, len(pts) - 1)})

    def backoff(self, yd):
        self._rec("backoff", ["backoff:%.1f" % yd])
        return self._res("backoff", "done", {"moved_yd": "%.2f" % yd})

    def dialogs(self, shot=None):
        self._rec("dialogs", ["dialogs"])
        acc = self.dialog_answers.pop(0) if self.dialog_answers else True
        return {"step": "dialogs", "result": "ok", "release": False, "accept": bool(acc),
                "line": "dialogs release=False accept=%s" % bool(acc)}

    def navrelease(self):
        self._rec("navrelease", ["navrelease"])
        if not self.st.get("dead"):
            return self._res("navrelease", "notdead")
        if self.st.get("ghost"):
            return self._res("navrelease", "alreadyghost")
        self.st["ghost"] = True
        if self.release_to:
            self.st["map"], self.st["x"], self.st["y"] = self.release_to
        self.t += 5.0
        return self._res("navrelease", "ok", {"map": str(self.st["map"])})

    def navrez(self):
        self._rec("navrez", ["navrez"])
        if not self.st.get("ghost"):
            return self._res("navrez", "notghost")
        self.st["dead"] = self.st["ghost"] = False
        self.t += 2.0
        return self._res("navrez", "ok")

    def walkmode(self, mode):
        self._rec("walkmode", ["walkmode:%s" % mode])
        return {"step": "walkmode", "result": "ok", "state": mode, "how": "state", "line": "walkmode result=ok"}

    def wait(self, seconds):
        self.calls.append(("wait", "%g" % seconds))
        self.t += seconds


def flip_to(mapid, x, y):
    """Scripted walk answer: the map changes during the leg; the strip shows (mapid, x, y) afterwards."""
    def ans(ex, rt):
        ex.st["map"], ex.st["x"], ex.st["y"] = mapid, x, y
        return ex._res("walk2", "mapchange")
    return ans


def test_map_copy(dst):
    """A copy of data/nav/1453 for tests that walk (the scripted executor's legs are ingested): everything but
    void.tsv (no effect on planning), pictures, backups, logs. Files the tests create are emptied, not deleted. Round
    30: patrols.tsv is left out too (the older tests ran without patrol targets)."""
    import shutil
    src = os.path.join(navmap.NAVROOT, "1453")
    os.makedirs(dst, exist_ok=True)
    skip_ext = (".png", ".bak")
    names = set()
    for fn in os.listdir(src):
        p = os.path.join(src, fn)
        if not os.path.isfile(p) or fn.endswith(skip_ext) or fn in ("void.tsv", "drive.log", "HUMAN_NEEDED.txt",
                                                                      "last_death.json", "patrols.tsv") or \
                fn.startswith("campaign_") or fn.startswith("report_"):
            continue
        shutil.copyfile(p, os.path.join(dst, fn))
        names.add(fn)
    for fn in os.listdir(dst):
        if fn not in names and os.path.isfile(os.path.join(dst, fn)):
            open(os.path.join(dst, fn), "w").close()
    return navmap.NavMap(1453, mapdir=dst)


def _near_yd(m, pts, c):
    cx, cy = m.to_yd(*c)
    best = 1e9
    for a, b in zip(pts, pts[1:]):
        ax, ay = m.to_yd(a["x"], a["y"])
        bx, by = m.to_yd(b["x"], b["y"])
        best = min(best, navmap.dist_pt_seg(cx, cy, ax, ay, bx, by))
    return best



def _t16_map(d, demo_stand=False):
    """Round 16 synthetic map (scale 2 yd per map unit, yards = 2 x map percent): an approach line from the east, a
    three-quarter ring (r 20 yd round C = 100,100 yd) clockwise on the map, a connector inwards, an inner double
    loop (1.5 turns, r 6.0 -> 5.8 yd: the passes overlap for half a turn), a teleport at its end to the ring at
    135 deg, a line from there across the loops to the stand place S (108, 92) yd, a line X crossing everything
    (x = 103 yd), a line O crossing the approach outside the zone (x = 150 yd), and `levels 50 50 30`."""
    os.makedirs(d, exist_ok=True)
    for fn in os.listdir(d):
        if os.path.isfile(os.path.join(d, fn)):
            open(os.path.join(d, fn), "w").close()
    m = navmap.NavMap(9916, mapdir=d, scale=(2.0, 2.0))
    C = (100.0, 100.0)
    line1 = []
    for k in range(41):
        line1.append((160.0 - k, 100.0, "0"))
    for k in range(1, 91):
        a = math.radians(3.0 * k)
        line1.append((C[0] + 20.0 * math.cos(a), C[1] + 20.0 * math.sin(a), "0"))
    for k in range(1, 15):
        line1.append((100.0, 80.0 + k, "1"))
    for k in range(1, 55):
        ad = 270.0 + 10.0 * k
        r = 6.0 - 0.2 * (ad - 270.0) / 540.0
        line1.append((C[0] + r * math.cos(math.radians(ad)), C[1] + r * math.sin(math.radians(ad)), "1"))
    t0 = line1[-1]
    a135 = math.radians(135.0)
    t1 = (C[0] + 20.0 * math.cos(a135), C[1] + 20.0 * math.sin(a135))
    S = (108.0, 92.0)
    L2 = math.hypot(S[0] - t1[0], S[1] - t1[1])
    n2 = int(L2)
    line2 = [(t1[0] + (S[0] - t1[0]) * k / float(n2), t1[1] + (S[1] - t1[1]) * k / float(n2), "1")
             for k in range(n2 + 1)]
    lineX = [(103.0, 60.0 + k, "") for k in range(81)]
    lineO = [(150.0, 90.0 + k, "") for k in range(21)]
    rows = []
    t = 1000.0
    for seg, ln in enumerate((line1, line2, lineX, lineO)):
        t += 10.0
        for (x, y, ind) in ln:
            t += 0.15
            rows.append(["seed:t16:%d" % seg, "%.3f" % t, "%.4f" % (x / 2.0), "%.4f" % (y / 2.0), "t16", ind])
    navmap.write_tsv(m.path("seed.tsv"), ["seg", "t", "x", "y", "session", "in"], rows)
    navmap.write_tsv(m.path("nogo.tsv"), ["kind", "coords", "reason"],
                     [["levels", "50 50 30", "test tower: ring, double loop and room overlap"]])
    navmap.write_tsv(m.path("portals.tsv"), navmap.PORTAL_HDR,
                     [["1.0", "%.4f" % (t0[0] / 2.0), "%.4f" % (t0[1] / 2.0), "%.4f" % (t1[0] / 2.0),
                       "%.4f" % (t1[1] / 2.0), "180.0", "demo:t16", "test portal"]])
    if demo_stand:
        navmap.write_tsv(m.path("demo_stands.tsv"), navmap.DEMO_STAND_HDR,
                         [["7716", "%.4f" % (S[0] / 2.0), "%.4f" % (S[1] / 2.0), "45.0", "0", "demo:t16"]])
    m.built = False
    m.ensure()
    geo = {"C": C, "t0": (t0[0] / 2.0, t0[1] / 2.0), "t1": (t1[0] / 2.0, t1[1] / 2.0), "S": (S[0] / 2.0, S[1] / 2.0),
           "line1": line1, "line2": line2}
    return m, geo


class _Fake16(object):
    """Scripted executor for group 16: walk answers come from a list of functions f(ex, route) -> (result, x, y,
    extra); when the list is empty the character arrives at the route's last point."""
    kind = "fake"

    def __init__(self, outdir, mapid, pos, script):
        self.outdir = outdir
        self.mapid = mapid
        self.x, self.y = pos
        self.t = 0.0
        self.script = list(script)
        self.walks = []
        self.backoffs = 0
        os.makedirs(outdir, exist_ok=True)

    def clock(self):
        return self.t

    def route_path(self, n):
        return os.path.join(self.outdir, "route_%d.txt" % n)

    def _res(self, step, result, extra=None):
        d = {"step": step, "result": result, "pos": "%.4f,%.4f" % (self.x, self.y), "facing": "0.0",
             "flags1": "0x407", "csv": None}
        d.update(extra or {})
        d["line"] = "%s result=%s pos=%s" % (step, result, d["pos"])
        return d

    def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600):
        self.t += 5.0
        rt = navmap.parse_route(route_path)
        self.walks.append(rt["points"])
        if self.script:
            result, x, y, extra = self.script.pop(0)(self, rt)
        else:
            p = rt["points"][-1]
            result, x, y, extra = "arrived", p["x"], p["y"], {}
        self.x, self.y = x, y
        ex = {"idx": "%d/%d" % (len(rt["points"]) - 1, len(rt["points"])), "dist_yd": "5.0"}
        ex.update(extra)
        return self._res("walk2", result, ex)

    def backoff(self, yd):
        self.t += 1.0
        self.backoffs += 1
        return self._res("backoff", "done", {"moved_yd": "%.2f" % yd})

    def hud(self):
        return {"ok": True, "x": self.x, "y": self.y, "facing": 0.0, "map": self.mapid, "flags1": 0x407}

    def walkmode(self, mode):
        return self._res("walkmode", "ok")


class _Fake22(_Fake16):
    """Round 22: the scripted executor of group 16 whose back-off moves the character west (the travel direction of
    the group 22 tests is east; scale 2: 1 map unit = 2 yd)."""

    def backoff(self, yd):
        self.x -= yd / 2.0
        return _Fake16.backoff(self, yd)


class _Fake29(_Fake16):
    """Round 29: the scripted walk executor of group 16 with a hud counter, wait, a landing place (extra key _land:
    where the character comes to rest after the result line was taken), interact2 and look answers from lists."""

    def __init__(self, outdir, mapid, pos, script, ia=None, looks=None):
        _Fake16.__init__(self, outdir, mapid, pos, script)
        self.huds = 0
        self.ia = list(ia or [])
        self.ia_calls = []
        self.looks = list(looks or [])

    def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600):
        res = _Fake16.walk(self, route_path, max_s, shot, fall_ms)
        land = res.pop("_land", None)
        if land is not None:
            self.x, self.y = land
        return res

    def hud(self):
        self.huds += 1
        return _Fake16.hud(self)

    def wait(self, seconds):
        self.t += seconds
        return {"result": "ok"}

    def interact(self, npc_id, x, y, close="close", **kw):
        self.ia_calls.append((str(npc_id), kw))
        r, extra = self.ia.pop(0) if self.ia else ("nowindow", {})
        return self._res("interact2", r, dict(extra, npc=str(npc_id)))

    def look(self, headings=6, clicks=8, nozoom=False):
        r, extra = self.looks.pop(0) if self.looks else ("ok", {})
        return self._res("look", r, extra)


class _Fake30(_Fake29):
    """Round 30: the scripted executor of group 29 with faked time for looks (look_s) and interact2 (ia_s), the waits
    recorded, interact2 calls recorded with the point given (x, y), and callable entries in the look / interact2 lists:
    f(ex) -> (result, extra) for a look, f(ex, npc_id, x, y, kw) -> (result, extra) for interact2."""

    def __init__(self, outdir, mapid, pos, script, ia=None, looks=None, look_s=4.0, ia_s=2.0):
        _Fake29.__init__(self, outdir, mapid, pos, script, ia=ia, looks=looks)
        self.look_s = look_s
        self.ia_s = ia_s
        self.waits = []
        self.ia_xy = []
        self.look_n = 0

    def wait(self, seconds):
        self.waits.append(seconds)
        return _Fake29.wait(self, seconds)

    def interact(self, npc_id, x, y, close="close", **kw):
        self.t += self.ia_s
        self.ia_calls.append((str(npc_id), kw))
        self.ia_xy.append((str(npc_id), round(x, 4), round(y, 4), kw.get("face")))
        e = self.ia.pop(0) if self.ia else ("nowindow", {})
        r, extra = e(self, npc_id, x, y, kw) if callable(e) else e
        return self._res("interact2", r, dict(extra, npc=str(npc_id)))

    def look(self, headings=6, clicks=8, nozoom=False):
        self.t += self.look_s
        self.look_n += 1
        e = self.looks.pop(0) if self.looks else ("ok", {})
        r, extra = e(self) if callable(e) else e
        return self._res("look", r, extra)


class _Fake31(_Fake30):
    """Round 31: the scripted executor of group 30 whose hud reports npc= / itype= (hud_npc, hud_itype), whose walkmode
    answers wm_result, whose walk results carry walkmode=walk_mode (when set) and whose walk answers chatfocus once an
    interact2 was made (chat_after_ia)."""

    def __init__(self, outdir, mapid, pos, script, ia=None, looks=None, hud_npc=None, hud_itype=None,
                 wm_result="ok", walk_mode=None, chat_after_ia=False):
        _Fake30.__init__(self, outdir, mapid, pos, script, ia=ia, looks=looks)
        self.hud_npc = hud_npc
        self.hud_itype = hud_itype
        self.wm_result = wm_result
        self.walk_mode = walk_mode
        self.chat_after_ia = chat_after_ia
        self.wm_calls = 0

    def hud(self):
        d = _Fake30.hud(self)
        d.update({"npc": self.hud_npc, "itype": self.hud_itype,
                  "line": "hud result=ok npc=%s itype=%s" % (self.hud_npc, self.hud_itype)})
        return d

    def walkmode(self, mode):
        self.wm_calls += 1
        return self._res("walkmode", self.wm_result, {"state": "run"})

    def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600):
        if self.chat_after_ia and self.ia_calls:
            self.t += 1.0
            self.walks.append(navmap.parse_route(route_path)["points"])
            return self._res("walk2", "chatfocus", {"focus": "keyboard"})
        res = _Fake30.walk(self, route_path, max_s, shot, fall_ms)
        if self.walk_mode:
            res["walkmode"] = self.walk_mode
        return res


def _t31_map(d, lines, scale=(2.0, 2.0), mapid=9931):
    """Round 31 synthetic map: lines = polylines in map percent, each one recorded seed pass (samples every 0.5 yd)."""
    os.makedirs(d, exist_ok=True)
    for fn in os.listdir(d):
        if os.path.isfile(os.path.join(d, fn)):
            open(os.path.join(d, fn), "w").close()
    m = navmap.NavMap(mapid, mapdir=d, scale=scale)
    rows = []
    t = 1000.0
    for seg, pl in enumerate(lines):
        t += 10.0
        for k in range(1, len(pl)):
            (ax, ay), (bx, by) = pl[k - 1], pl[k]
            L = math.hypot((bx - ax) * scale[0], (by - ay) * scale[1])
            n = max(1, int(round(L / 0.5)))
            for j in range(0 if k == 1 else 1, n + 1):
                t += 0.1
                rows.append(["seed:t31:%d" % seg, "%.3f" % t, "%.4f" % (ax + (bx - ax) * j / float(n)),
                             "%.4f" % (ay + (by - ay) * j / float(n)), "t31", "0"])
    navmap.write_tsv(m.path("seed.tsv"), ["seg", "t", "x", "y", "session", "in"], rows)
    m.built = False
    m.ensure()
    return m


def _t31_csv(path, rows, keys="W", flags1="0x407"):
    """rows: (ms, x, y, speed, idx[, keys[, flags1]]) -> a walk2 CSV (default keys W, flags1 0x407: position valid,
    not falling, not in a fight)."""
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
        for r_ in rows:
            ms, x, y, sp, idx = r_[:5]
            ky = r_[5] if len(r_) > 5 else keys
            f1 = r_[6] if len(r_) > 6 else flags1
            f.write("%d,%.4f,%.4f,0.0,%.2f,%s,0x0,%d,0.00,%s,50\n" % (ms, x, y, sp, f1, idx, ky))
    return path


def run_tests_31(check, tmp):
    """Round 31: (A) the run/walk toggle without effect: run-only route files, walk_toggle.json, overshoot offroutes
    not taken for a wall; (B) a short connector walked as the start of the next leg; (C) a jump point with a bend of
    the route inside the flight; (D) chatfocus while the target's own window is open, the walk mode left behind."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    cfg["prefix_steps"] = ["navchar:123456", "navset:keyrunwalk:NUMMUL"]
    cfg["jump_flight_path_enabled"] = True     # round 33 (F): these cases test the flight-path rewrite itself
    cfg["jump_heading_back_yd"] = 0.0        # round 35 (SJ3): the measured cases of round 31 use the segment into J
    cfg["jump_unsafe_yd"] = 0.0              # round 38 (JO1): these cases test the bend rules of round 31 / 31b alone
    # round 46: case A tests the one-leg toggle rule of round 31: the old values of the round-46 toggle keys
    cfg.update({"walk_toggle_dead_min_rows": 2, "walk_toggle_dead_min_legs": 1,
                "walk_toggle_dead_skip_doubtful": False})

    def logtext(lp):
        with open(lp, encoding="utf-8") as f:
            return f.read()

    # ---------------- A: a line map (scale 2), a plan stub with walk points at its end ----------------
    LINE = [(50.0, 50.0), (100.0, 50.0)]
    GOAL = (76.0, 50.0)
    PL = [(60.0, 50.0, "walk", ""), (70.0, 50.0, "run", ""), (75.0, 50.0, "walk", "narrow"),
          (76.0, 50.0, "walk", "narrow")]
    PLACE = (74.0, 50.4)

    def plan_stub(m_):
        def pl(start, goal, **kw):
            P_ = navmap.Plan()
            P_.ok = True
            P_.points = [{"x": x, "y": y, "mode": md, "flags": fl.split() if fl else [], "tol": None}
                         for (x, y, md, fl) in PL]
            P_.points[0]["x"], P_.points[0]["y"] = start[0], start[1]
            P_.length = sum(m_.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P_.points, P_.points[1:]))
            return P_
        return pl

    def fast_csv(path, keys="W", flags1="0x407"):
        # walk segments (route points 2 and 3) at 9.1 yd/s; round 35 (TG1): the rows of each walk segment lie more than
        # WALK_ENTER_GRACE_MS after the csv entered it (the first ones are graced), so they still count
        return _t31_csv(path, keys=keys, flags1=flags1, rows=[
            (0, 60.0, 50.0, 9.1, 1), (300, 70.0, 50.0, 9.1, 2), (1000, 72.0, 50.0, 9.1, 2),
                               (1700, 73.5, 50.2, 9.1, 3), (2400, 73.9, 50.4, 9.1, 3), (3100, 74.0, 50.4, 9.1, 3)])

    def drvA(name, script, over=None, wt=True):
        dd = os.path.join(tmp, "r31_" + name)
        mm = _t31_map(dd, [LINE])
        mm.plan = plan_stub(mm)
        mm.plan_approach = lambda start, goal, **kw: mm.plan(start, goal)
        ex = _Fake29(os.path.join(dd, "exec"), 9931, (60.0, 50.0), script)
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (60.0, 50.0, 0.0)
        if wt:
            dv._walk_toggle_path = os.path.join(dd, "walk_toggle.json")
        return mm, ex, dv, lp, dd

    def off_fast(dd):
        def f(ex, rt):
            return "offroute", PLACE[0], PLACE[1], {"csv": fast_csv(os.path.join(dd, "fast_%d.csv" % len(ex.walks))),
                                                    "arr_err_yd": "2.31", "cross_max_yd": "0.70",
                                                    "walkmode": "run_assumed"}
        return f

    def off_plain(ex, rt):
        return "offroute", PLACE[0], PLACE[1], {"arr_err_yd": "3.0", "cross_max_yd": "2.5"}

    # A1: the leg after the detection is written run only; the state file
    dA = os.path.join(tmp, "r31_a1")
    mA, exA, dvA, lpA, _ = drvA("a1", [])
    exA.script = [off_fast(dA)]
    stA, _inA = dvA.go_to(GOAL, dvA.new_budget(), "t31", final_walk=False)
    ltA = logtext(lpA)
    wtp = dvA._walk_toggle_path
    recA = (Driver._walk_toggle_read(wtp).get("records") or {}).get("123456|NUMMUL") or {}
    modes0 = [q["mode"] for q in exA.walks[0][1:]] if exA.walks else []
    modes1 = [q["mode"] for q in exA.walks[1]] if len(exA.walks) > 1 else []
    check("31 A1: walk segments at run speed in leg 1 (route modes %s) -> leg 2 written with no walk point (%s), the "
          "log says it once (%d), stat walk_toggle_dead %s, walk_toggle.json 123456|NUMMUL = %s; arrived (%s)" % (
              modes0, modes1, ltA.count("run/walk toggle has no effect in this run"),
              dvA.stats.get("walk_toggle_dead"), recA.get("state"), stA),
          "walk" in modes0 and modes1 and "walk" not in modes1 and
          ltA.count("run/walk toggle has no effect in this run") == 1 and dvA.stats.get("walk_toggle_dead") == 1 and
          recA.get("state") == "dead" and stA == "arrived" and dvA.stats.get("walk_written_as_run", 0) >= 2)
    # a new Driver with the same character + key starts dead; another key or an old record starts normally
    lpB = os.path.join(tmp, "r31_a1", "drive_b.log")
    dvB = Driver(mA, _Fake29(os.path.join(dA, "exec_b"), 9931, (60.0, 50.0), []), Log(lpB, echo=False), dict(cfg), dA)
    dvB._walk_toggle_path = wtp
    pB, nB = dvB.exec_modes([{"x": 1.0, "y": 1.0, "mode": "walk", "flags": []},
                             {"x": 2.0, "y": 1.0, "mode": "walk", "flags": ["narrow"]}])
    c2 = dict(cfg)
    c2["prefix_steps"] = ["navchar:123456", "navset:keyrunwalk:NUMDIV"]
    dvC = Driver(mA, _Fake29(os.path.join(dA, "exec_c"), 9931, (60.0, 50.0), []), Log(lpB, echo=False), c2, dA)
    dvC._walk_toggle_path = wtp
    c3 = dict(cfg)
    c3["prefix_steps"] = ["navchar:22222", "navset:keyrunwalk:NUMMUL"]
    dvC2 = Driver(mA, _Fake29(os.path.join(dA, "exec_c2"), 9931, (60.0, 50.0), []), Log(lpB, echo=False), c3, dA)
    dvC2._walk_toggle_path = wtp
    d_old = Driver._walk_toggle_read(wtp)
    d_old["records"]["123456|NUMMUL"]["t"] = time.time() - 25 * 3600.0
    wtp_old = os.path.join(dA, "walk_toggle_old.json")
    with open(wtp_old, "w", encoding="utf-8") as f:
        json.dump(d_old, f)
    dvD = Driver(mA, _Fake29(os.path.join(dA, "exec_d"), 9931, (60.0, 50.0), []), Log(lpB, echo=False), dict(cfg), dA)
    dvD._walk_toggle_path = wtp_old
    check("31 A1: a new run, same character + key: starts dead (%s, %d point(s) written as run: %s); key NUMDIV: %s; "
          "another character: %s; the record 25 h old: %s" % (
              dvB.walk_toggle_dead(), nB, [q["mode"] for q in pB], dvC.walk_toggle_dead(), dvC2.walk_toggle_dead(),
              dvD.walk_toggle_dead()),
          dvB.walk_toggle_dead() and nB == 2 and all(q["mode"] == "run" for q in pB) and
          not dvC.walk_toggle_dead() and not dvC2.walk_toggle_dead() and not dvD.walk_toggle_dead() and
          "tested again" in logtext(lpB))
    # walking pace -> ok; a dry run writes nothing
    wtp2 = os.path.join(dA, "walk_toggle_ok.json")
    dvE = Driver(mA, _Fake29(os.path.join(dA, "exec_e"), 9931, (60.0, 50.0), []), Log(lpB, echo=False), c2, dA)
    dvE._walk_toggle_path = wtp2
    dvE.leg_no = 1
    csv_pace = _t31_csv(os.path.join(dA, "pace.csv"), [(k * 100, 70.0 + 0.1 * k, 50.0, 2.5, 2) for k in range(10)])
    legw = [{"x": x, "y": y, "mode": md, "flags": []} for (x, y, md, fl) in PL]
    nE = dvE.walk_speed_note(legw, {"csv": csv_pace}, "t31")
    dvE.note_walk_toggle(nE, "t31")
    recE = (Driver._walk_toggle_read(wtp2).get("records") or {}).get("123456|NUMDIV") or {}
    exF = _Fake29(os.path.join(dA, "exec_f"), 9931, (60.0, 50.0), [])
    exF.dry_run = True
    wtp3 = os.path.join(dA, "walk_toggle_dry.json")
    dvF = Driver(mA, exF, Log(lpB, echo=False), dict(cfg), dA)
    dvF._walk_toggle_path = wtp3
    dvF.leg_no = 1
    dvF.note_walk_toggle(dvF.walk_speed_note(legw, {"csv": fast_csv(os.path.join(dA, "fast_dry.csv"))}, "t31"), "t31")
    exG = _Fake29(os.path.join(dA, "exec_g"), 9931, (60.0, 50.0), [])
    dvG = Driver(mA, exG, Log(lpB, echo=False), dict(cfg), dA)
    check("31 A1: a leg walked at walking pace records ok (%s, %d pace rows); a dry run turns the run to run-only "
          "routes (%s) but writes no file (%s); a fake executor without a path uses no file (%s)" % (
              recE.get("state"), dvE._walk_pace_rows, dvF.walk_toggle_dead(), os.path.exists(wtp3),
              dvG.walk_toggle_path()),
          recE.get("state") == "ok" and nE == 0 and dvF.walk_toggle_dead() and not os.path.exists(wtp3) and
          dvG.walk_toggle_path() is None)
    exH = _Fake29(os.path.join(dA, "exec_h"), 9931, (60.0, 50.0), [])
    exH.kind = "live"
    dvH = Driver(mA, exH, Log(lpB, echo=False), dict(cfg), dA)
    check("31 A1: a live executor uses data/nav/walk_toggle.json (%s)" % dvH.walk_toggle_path(),
          dvH.walk_toggle_path() == os.path.join(navmap.NAVROOT, WALK_TOGGLE_FILE))

    # after review: a takeover (keys without W), a fight (IN_COMBAT rows, combat=1 on the result line) and toofar give
    # no evidence: no dead record, the next route file still has walk points, A2 not switched on
    def no_evidence(name, keys="W", flags1="0x407", result="offroute", extra=None):
        mN, exN, dvN, lpN, dN = drvA(name, [])

        def f(ex, rt):
            e_ = {"csv": fast_csv(os.path.join(dN, "n_%d.csv" % len(ex.walks)), keys=keys, flags1=flags1),
                  "arr_err_yd": "2.31", "cross_max_yd": "0.70", "walkmode": "run_assumed"}
            e_.update(extra or {})
            return result, PLACE[0], PLACE[1], e_
        exN.script = [f]
        stN, _ = dvN.go_to(GOAL, dvN.new_budget(), "t31", final_walk=False)
        recN = (Driver._walk_toggle_read(dvN._walk_toggle_path).get("records") or {}).get("123456|NUMMUL")
        m1 = [q["mode"] for q in exN.walks[1]] if len(exN.walks) > 1 else []
        return recN, m1, dvN, stN
    rows_ne = []
    for nm, kw in (("takeover", {"keys": "-"}), ("combat_rows", {"flags1": "0x417"}),
                   ("combat_line", {"extra": {"combat": "1", "combat_ms": "800", "combat_at": "74.0,50.4"}}),
                   ("toofar", {"result": "toofar"})):
        rec_, m1_, dv_, st_ = no_evidence("ne_" + nm, **kw)
        rows_ne.append((nm, rec_, m1_, dv_.stats.get("walk_toggle_dead", 0), dv_.stats.get("overshoot_soft_free", 0),
                        st_))
    check("31 A1 (review): no toggle evidence from a takeover (keys -), IN_COMBAT rows, a result line with combat=1, "
          "or toofar: no record, next route file keeps walk points, no switch, no A2 (%s)" % (
              [(r_[0], r_[1], "walk" in r_[2], r_[3], r_[4], r_[5]) for r_ in rows_ne]),
          all(r_[1] is None and "walk" in r_[2] and r_[3] == 0 and r_[4] == 0 for r_ in rows_ne))
    # correction taps between csv rows (walk2_54 of 13:49:21): a run-speed row 64 ms after a W row, an isolated
    # run-speed row without keys (a tap shorter than the row interval) count; 400 ms of movement without keys (a user
    # steering) does not
    dT = os.path.join(tmp, "r31_tap")
    os.makedirs(dT, exist_ok=True)
    csvT = _t31_csv(os.path.join(dT, "tap.csv"), [
        # round 35 (TG1): both walk segments entered long before (standing rows), so the grace after entering a segment
        # does not cover the rows below
        (0, 74.0, 50.0, 0.0, 2, "W"), (100, 74.0, 50.0, 0.0, 3, "W"),
        (1247, 74.0, 50.0, 0.0, 2, "W"), (1286, 74.1, 50.0, 9.1, 2, "W"), (1350, 74.3, 50.0, 9.1, 3, "-"),
        (1381, 74.3, 50.0, 0.0, 3, "-"), (1900, 74.4, 50.0, 9.1, 3, "-"), (1946, 74.4, 50.0, 0.0, 3, "-"),
        (2500, 74.6, 50.0, 9.1, 3, "-"), (2600, 74.8, 50.0, 9.1, 3, "-"), (2700, 75.0, 50.0, 9.1, 3, "-"),
        (2900, 75.2, 50.0, 9.1, 3, "-"), (3000, 75.2, 50.0, 0.0, 3, "-")])
    dvT = Driver(mA, _Fake29(os.path.join(dT, "exec"), 9931, (60.0, 50.0), []), Log(lpB, echo=False), dict(cfg), dT)
    nT = dvT.walk_speed_note(legw, {"csv": csvT}, "t31")
    check("31 A1 (review): taps between csv rows count (W row, 64 ms after it, an isolated row: 3), 400 ms of movement "
          "without keys does not (%d rows)" % nT, nT == 3)

    # A2: two overshoot offroutes within 1 yd (toggle switching off so that both legs have walk segments)
    mA2, exA2, dvA2, lpA2, dA2 = drvA("a2", [], over={"walk_toggle_dead_run_enabled": False})
    exA2.script = [off_fast(dA2), off_fast(dA2)]
    st2, _ = dvA2.go_to(GOAL, dvA2.new_budget(), "t31", final_walk=False)
    cl2 = navmap.read_tsv(mA2.path("closed_places.tsv"))
    sl2 = [r_ for r_ in navmap.read_tsv(mA2.path("stalls.tsv")) if "synthetic" in (r_.get("note") or "")]
    check("31 A2: two offroutes within 1 yd after walk segments at run speed: no closed place (%d), no synthetic stall "
          "(%d), no detour (%s), repeat_offroute %s, overshoot offroutes %s; arrived (%s, %d walks)" % (
              len(cl2), len(sl2), dvA2.stats.get("detour_tried", 0), dvA2.stats.get("repeat_offroute", 0),
              dvA2.stats.get("overshoot_soft_free"), st2, len(exA2.walks)),
          not cl2 and not sl2 and not dvA2.stats.get("detour_tried") and not dvA2.stats.get("repeat_offroute") and
          dvA2.stats.get("overshoot_soft_free") == 2 and st2 == "arrived" and len(exA2.walks) == 3 and
          "not taken for a wall" in logtext(lpA2))
    # today's sequence with A1 on: overshoot, then (run only) an ordinary offroute at the same place: no pair
    mA3, exA3, dvA3, lpA3, dA3 = drvA("a3", [])
    exA3.script = [off_fast(dA3), off_plain]
    st3, _ = dvA3.go_to(GOAL, dvA3.new_budget(), "t31", final_walk=False)
    check("31 A2: overshoot then an ordinary offroute at the same place: not a pair (repeat_offroute %s, closed %d); "
          "arrived (%s)" % (dvA3.stats.get("repeat_offroute", 0), len(navmap.read_tsv(mA3.path("closed_places.tsv"))),
                            st3),
          not dvA3.stats.get("repeat_offroute") and not navmap.read_tsv(mA3.path("closed_places.tsv")) and
          st3 == "arrived")
    # two ordinary offroutes within 1 yd still close the place
    mA4, exA4, dvA4, lpA4, dA4 = drvA("a4", [off_plain, off_plain])
    st4, _ = dvA4.go_to(GOAL, dvA4.new_budget(), "t31", final_walk=False)
    cl4 = navmap.read_tsv(mA4.path("closed_places.tsv"))
    sl4 = [r_ for r_ in navmap.read_tsv(mA4.path("stalls.tsv"))
           if "synthetic=repeat_offroute" in (r_.get("note") or "")]
    check("31 A2: two ordinary offroutes within 1 yd: contact as before (repeat_offroute %s, closed %d, synthetic "
          "stall %d)" % (dvA4.stats.get("repeat_offroute", 0), len(cl4), len(sl4)),
          dvA4.stats.get("repeat_offroute") == 1 and len(cl4) == 1 and len(sl4) == 1)

    # ---------------- B: a short connector walked as the start of the next leg (real planner) ----------------
    LINEB = [(50.0, 50.0), (100.0, 50.0)]
    GB = (90.0, 50.0)

    def drvB(name, start, script=None, conn_max=3):
        dd = os.path.join(tmp, "r31_" + name)
        mm = _t31_map(dd, [LINEB])
        ex = _Fake29(os.path.join(dd, "exec"), 9931, start, list(script or []))
        lp = os.path.join(dd, "drive.log")
        c_ = dict(cfg)
        c_.update({"leg_seed_yd": 400.0, "leg_max_yd": 400.0})
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (start[0], start[1], 0.0)

        def conn_stub(budget, label, goal, verified_only=False, goal_snap=3.0):
            tried = budget.setdefault("connector_tried", [])
            if len(tried) >= conn_max:
                return None
            tried.append(len(tried))
            dv.log("%s: start is off the graph: connector leg t31 (attempt %d of 3)" % (label, len(tried)))
            return [{"x": dv.pos[0], "y": dv.pos[1], "mode": "walk", "flags": [], "tol": None},
                    {"x": dv.pos[0], "y": 50.0, "mode": "walk", "flags": ["narrow", "explore"], "tol": None}]
        dv.connector_leg = conn_stub
        return mm, ex, dv, lp

    mB1, exB1, dvB1, lpB1 = drvB("b1", (60.0, 50.45))
    sb1, _ = dvB1.go_to(GB, dvB1.new_budget(), "t31", final_walk=False)
    w0 = exB1.walks[0] if exB1.walks else []
    lgB1 = navmap.read_tsv(mB1.path("legs.tsv"))
    check("31 B: connector 0.9 yd + plan from its end -> one executor call (%d), connector points first (%s), the goal "
          "last (%s), no stop on the shared point (%s); legs.tsv one row %s; log names it (%s); %s" % (
              len(exB1.walks), [(q["x"], q["y"]) for q in w0[:3]], (w0[-1]["x"], w0[-1]["y"]) if w0 else None,
              w0[1]["flags"] if len(w0) > 1 else None, [r_.get("mode") for r_ in lgB1],
              "with connector 0.9 yd" in logtext(lpB1), sb1),
          len(exB1.walks) == 1 and len(w0) > 2 and abs(w0[0]["y"] - 50.45) < 1e-6 and abs(w0[1]["y"] - 50.0) < 1e-6
          and abs(w0[1]["x"] - 60.0) < 1e-6 and "stop" not in w0[1]["flags"] and abs(w0[-1]["x"] - 90.0) < 0.05 and
          [r_.get("mode") for r_ in lgB1] == ["known ground+connector"] and "with connector 0.9 yd" in logtext(lpB1)
          and sb1 == "arrived" and dvB1.stats.get("connector_merged") == 1)
    mB2, exB2, dvB2, lpB2 = drvB("b2", (60.0, 52.5))
    sb2, _ = dvB2.go_to(GB, dvB2.new_budget(), "t31", final_walk=False)
    check("31 B: connector 5 yd -> its own leg as before (%d walks, first %d points; %s)" % (
        len(exB2.walks), len(exB2.walks[0]) if exB2.walks else -1, sb2),
          len(exB2.walks) == 2 and len(exB2.walks[0]) == 2 and sb2 == "arrived" and
          not dvB2.stats.get("connector_merged"))
    mB3, exB3, dvB3, lpB3 = drvB("b3", (60.0, 50.45))
    real_plan = mB3.plan

    def plan_fail_end(start, goal, **kw):
        if abs(start[0] - 60.0) < 1e-6 and abs(start[1] - 50.0) < 1e-6 and not kw.get("reach_only"):
            P_ = navmap.Plan()
            P_.reason = "t31 no path from the connector end"
            return P_
        return real_plan(start, goal, **kw)
    mB3.plan = plan_fail_end
    sb3, ib3 = dvB3.go_to(GB, dvB3.new_budget(), "t31", final_walk=False)
    check("31 B: no plan from the connector's end -> the connector alone as before (%d walk(s), first %d points); log "
          "%s; then %s" % (len(exB3.walks), len(exB3.walks[0]) if exB3.walks else -1,
                           "walked as its own leg" in logtext(lpB3), sb3),
          len(exB3.walks) >= 1 and len(exB3.walks[0]) == 2 and "walked as its own leg" in logtext(lpB3) and
          not dvB3.stats.get("connector_merged"))

    def off_conn(ex, rt):
        return "offroute", 60.0, 50.45, {"idx": "1/%d" % (len(rt["points"]) - 1), "arr_err_yd": "0.9"}
    mB4, exB4, dvB4, lpB4 = drvB("b4", (60.0, 50.45), script=[off_conn] * 6)
    sb4, ib4 = dvB4.go_to(GB, dvB4.new_budget(), "t31", final_walk=False)
    check("31 B: merged legs ending offroute inside the connector: failed connector attempts, the limit of 3 ends the "
          "loop (%d walks, merged failed %s; %s: %s)" % (len(exB4.walks), dvB4.stats.get("connector_merged_failed"),
                                                         sb4, ib4),
          len(exB4.walks) == 3 and dvB4.stats.get("connector_merged_failed") == 3 and sb4 == "failed" and
          "off_graph" in ib4)

    # ---------------- C: a jump point with a bend of the route inside the flight (map 1453 scale) ----------------
    def pts(spec):
        return [{"x": x, "y": y, "mode": md, "flags": fl.split() if fl else [], "tol": None} for (x, y, md, fl) in spec]
    L1 = [(65.2646, 65.3493, "run", "narrow"), (65.9332, 64.4485, "run", "narrow"), (66.0246, 64.4004, "run", "jump"),
          (66.0639, 64.3798, "run", "jump"), (66.1572, 64.3308, "run", ""), (66.8296, 64.5740, "run", "narrow stop"),
          (67.0913, 64.4667, "run", "narrow stop"), (67.2133, 64.3772, "run", "narrow")]
    L3 = [(70.4377, 53.8228, "run", "narrow"), (70.2158, 53.2192, "run", "narrow"), (70.1422, 53.1124, "run", "jump"),
          (70.1160, 53.0744, "run", ""), (69.9157, 52.9738, "run", "narrow"), (69.8461, 52.9649, "run", "narrow"),
          (69.7691, 52.9788, "run", "narrow"), (69.6955, 52.9755, "run", "narrow"), (69.6374, 52.9550, "run", "narrow"),
          (69.5760, 52.9147, "run", "narrow"), (69.4634, 52.8048, "run", "narrow"), (69.2542, 52.5274, "run", "narrow")]
    dC = os.path.join(tmp, "r31_c")
    mC = _t31_map(dC, [[(q[0], q[1]) for q in L1]], scale=(17.7, 11.8))
    lpC = os.path.join(dC, "drive.log")
    dvC_ = Driver(mC, _Fake16(os.path.join(dC, "exec"), 9931, (65.2646, 65.3493), []), Log(lpC, echo=False),
                  dict(cfg), dC)
    dvC_.flight_ground_why = lambda a, b: None
    dvC_._run_speed = 9.1

    def near(q, x, y, tol=0.6):
        return q is not None and mC.yd_dist(q["x"], q["y"], x, y) <= tol

    o1, n1 = dvC_.jump_bend_fix(pts(L1), "t31")
    o3, n3 = dvC_.jump_bend_fix(pts(L3), "t31")
    check("31 C: leg 1 of 13:48 at 9.1 yd/s: flight point %s (want 66.386,64.210), the twin jump dropped (%d jump "
          "points left), rejoin at %s (66.8296,64.5740), %d points; note %s" % (
              (round(o1[3]["x"], 4), round(o1[3]["y"], 4)) if len(o1) > 3 else None,
              sum(1 for q in o1 if "jump" in q["flags"]), (o1[4]["x"], o1[4]["y"]) if len(o1) > 4 else None, len(o1),
              n1[:1]),
          len(o1) == 7 and near(o1[3], 66.386, 64.210) and o1[3]["mode"] == "run" and not o1[3]["flags"] and
          sum(1 for q in o1 if "jump" in q["flags"]) == 1 and (o1[4]["x"], o1[4]["y"]) == (66.8296, 64.5740) and
          n1 and "route follows the flight path" in n1[0] and "(2 planned points cut" in n1[0])
    check("31 C: leg 3 of 13:49 at 9.1 yd/s: flight point %s (want 69.867,52.712), rejoin at %s (69.5760,52.9147), "
          "6 points cut (%s)" % ((round(o3[3]["x"], 4), round(o3[3]["y"], 4)) if len(o3) > 3 else None,
                                 (o3[4]["x"], o3[4]["y"]) if len(o3) > 4 else None, n3[:1]),
          len(o3) == 7 and near(o3[3], 69.867, 52.712) and (o3[4]["x"], o3[4]["y"]) == (69.5760, 52.9147) and
          n3 and "(6 planned points cut" in n3[0])
    dvC_._run_speed = 7.0
    o1s, _n = dvC_.jump_bend_fix(pts(L1), "t31")
    o3s, _n = dvC_.jump_bend_fix(pts(L3), "t31")
    check("31 C: at 7.0 yd/s the numbers scale: leg 1 flight point %s (66.2965,64.2575), rejoin %s; leg 3 flight point "
          "%s (69.935,52.812), rejoin %s (69.6955,52.9755)" % (
              (round(o1s[3]["x"], 4), round(o1s[3]["y"], 4)) if len(o1s) > 3 else None,
              (o1s[4]["x"], o1s[4]["y"]) if len(o1s) > 4 else None,
              (round(o3s[3]["x"], 4), round(o3s[3]["y"], 4)) if len(o3s) > 3 else None,
              (o3s[4]["x"], o3s[4]["y"]) if len(o3s) > 4 else None),
          len(o1s) > 4 and near(o1s[3], 66.2965, 64.2575, 0.1) and (o1s[4]["x"], o1s[4]["y"]) == (66.8296, 64.5740) and
          len(o3s) > 4 and near(o3s[3], 69.935, 52.812, 0.1) and (o3s[4]["x"], o3s[4]["y"]) == (69.6955, 52.9755))
    dvC_._run_speed = 9.1
    dvC_.flight_ground_why = lambda a, b: "t31 ground refused"
    og, ng = dvC_.jump_bend_fix(pts(L1), "t31")
    dvC_.flight_ground_why = lambda a, b: None
    LS = [(60.0 + 0.1 * k, 60.0, "run", "jump" if k == 5 else "") for k in range(20)]
    os_, ns_ = dvC_.jump_bend_fix(pts(LS), "t31")
    L3j = [tuple(q) if k != 5 else (q[0], q[1], q[2], "narrow jump") for k, q in enumerate(L3)]
    oj, nj = dvC_.jump_bend_fix(pts(L3j), "t31")
    check("31 C: not applied when the ground test fails (%d points, note %s), on a straight route after the jump "
          "(%d of %d, notes %d), or with a separate jump point inside the flight (%d, note %s)" % (
              len(og), ng[:1], len(os_), len(LS), len(ns_), len(oj), nj[:1]),
          len(og) == len(L1) and ng and "flight path not on known ground" in ng[0] and len(os_) == len(LS) and
          not ns_ and len(oj) > 3 and (oj[3]["x"], oj[3]["y"]) == (70.1160, 53.0744) and nj and
          "separate jump point" in nj[0])
    del dvC_.flight_ground_why
    why_real = dvC_.flight_ground_why(mC.to_yd(70.1422, 53.1124), mC.to_yd(69.867, 52.712))
    check("31 C: the real ground test refuses a flight over ground the map does not know (%s)" % why_real,
          why_real is not None and "neither known ground" in why_real)
    # the driver: the route file follows the flight, the planned leg (self.routes) keeps the twin
    exC2 = _Fake16(os.path.join(dC, "exec2"), 9931, (65.2646, 65.3493), [])
    dvC2_ = Driver(mC, exC2, Log(lpC, echo=False), dict(cfg), dC)
    dvC2_.flight_ground_why = lambda a, b: None
    dvC2_._run_speed = 9.1
    dvC2_.pos = (65.2646, 65.3493, 0.0)
    plc = mC.plan

    def plan_l1(start, goal, **kw):
        P_ = navmap.Plan()
        P_.ok = True
        P_.points = pts(L1)
        P_.points[0]["x"], P_.points[0]["y"] = start[0], start[1]
        P_.length = sum(mC.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P_.points, P_.points[1:]))
        return P_
    mC.plan = plan_l1
    scC, _ = dvC2_.go_to((67.2133, 64.3772), dvC2_.new_budget(), "t31", final_walk=False)
    mC.plan = plc
    wC = exC2.walks[0] if exC2.walks else []
    rC = dvC2_.routes[0] if dvC2_.routes else []
    check("31 C: go_to: the route file has the flight point and one jump point (%d points, %d jumps), the planned leg "
          "keeps the twin (%d points, %d jumps); %s" % (
              len(wC), sum(1 for q in wC if "jump" in q["flags"]), len(rC), sum(1 for q in rC if "jump" in q["flags"]),
              scC),
          len(wC) == 7 and sum(1 for q in wC if "jump" in q["flags"]) == 1 and len(rC) == 8 and
          sum(1 for q in rC if "jump" in q["flags"]) == 2 and scC == "arrived" and
          "route follows the flight path" in logtext(lpC))
    # bookkeeping: an ok jump followed by offroute within the flight
    jx, jy = mC.to_yd(66.0246, 64.4004)
    ux, uy = 0.9437, -0.3307
    rowsC = [(k * 40, (jx + ux * (k * 0.35 - 1.0)) / 17.7, (jy + uy * (k * 0.35 - 1.0)) / 11.8, 9.1, 3)
             for k in range(22)]
    csvC = _t31_csv(os.path.join(dC, "flight.csv"), rowsC)
    dvC_.leg_no = 1
    dvC_.evaluate_jumps(pts(L1), {"result": "offroute", "pos": "66.3728,64.1736", "csv": csvC, "jumps": "2"}, "t31")
    ltC = logtext(lpC)
    check("31 C: an ok jump followed by offroute within the flight: logged as such (%s), counted (%s)" % (
        "-> ok, but the leg went offroute" in ltC, dvC_.stats.get("jump_ok_then_offroute")),
          "jump at 66.0246,64.4004 -> ok, but the leg went offroute" in ltC and "(flight across a bend)" in ltC and
          dvC_.stats.get("jump_ok_then_offroute", 0) >= 1)
    _t31b_tests(check, tmp, cfg, pts, mC, dC, L1, L3, logtext)

    # ---------------- D: chatfocus while the target's own window is open; walk mode left behind ----------------
    TG = [("4302", "Shopkeeper", 101.0, 44.0), ("4304", "Second", 101.0, 30.0)]

    def drvD(name, **kw):
        dd = os.path.join(tmp, "r31_" + name)
        mm = _t30_map(dd, None, TG)
        ex = _Fake31(os.path.join(dd, "exec"), 9918, (50.0, 50.0), [], **kw)
        c_ = dict(cfg)
        c_["prefix_steps"] = ["navchar:123456"]
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (50.0, 50.0, 0.0)
        return mm, ex, dv, lp, dd

    def tstate(mm, nid):
        return [r_ for r_ in read_targets(mm) if r_["npc_id"] == nid][0]

    chat = ("chatfocus", {"focus": "keyboard"})
    mD1, exD1, dvD1, lpD1, dD1 = drvD("d1", ia=[chat], hud_npc="4302", hud_itype="21", walk_mode="walk_verified_kept")
    sD1 = dvD1.campaign(limit=1, ids=["4302"], force=True)
    ltD1 = logtext(lpD1)
    vrow = (navmap.read_tsv(mD1.path("visits.tsv")) or [{}])[-1]
    check("31 D1: chatfocus at interact2 with hud npc=4302 itype=21 -> visited (%s), how=open row (%s), no hard stop "
          "(%s), no HUMAN_NEEDED.txt (%s), clean end %s, no walkmode:run sent (%d); summary says so (%s)" % (
              tstate(mD1, "4302")["state"], "how=open" in (vrow.get("line") or ""), sD1.get("hard_stop"),
              os.path.exists(os.path.join(dD1, "HUMAN_NEEDED.txt")), sD1.get("end_word"), exD1.wm_calls,
              "ended editbox_in_window" in ltD1),
          tstate(mD1, "4302")["state"] == "visited" and "how=open" in (vrow.get("line") or "") and
          sD1.get("hard_stop") is None and not os.path.exists(os.path.join(dD1, "HUMAN_NEEDED.txt")) and
          sD1.get("end_word") == "editbox_in_window" and exD1.wm_calls == 0 and "ended editbox_in_window" in ltD1 and
          "a human closes the window" in ltD1 and "window open, an edit box in it has the keyboard focus" in ltD1)
    check("31 D2: the last leg ended walk_verified_kept and no walkmode:run was sent -> the walk mode line (%s)" % (
        "may be left in WALK mode: press the run/walk key (NUMDIV) once" in ltD1),
          "the character may be left in WALK mode: press the run/walk key (NUMDIV) once" in ltD1)
    mD2, exD2, dvD2, lpD2, dD2 = drvD("d2", ia=[chat], hud_npc="0", hud_itype="0", walk_mode="walk_verified_kept")
    sD2 = dvD2.campaign(limit=1, ids=["4302"], force=True)
    hn2 = os.path.join(dD2, "HUMAN_NEEDED.txt")
    sl2 = os.path.join(dD2, "safety_latch.json")
    hs2 = os.path.join(dD2, "hard_stops.tsv")
    hs2t = open(hs2, encoding="utf-8").read() if os.path.exists(hs2) else ""
    check("31 D1: hud npc=0 itype=0 -> live_only hard stop chatfocus (%s), no latch file (hn=%s, sl=%s), "
          "hard_stops.tsv has chatfocus + walk mode line (%s); target not visited (%s)" % (
              sD2.get("hard_stop"), os.path.exists(hn2), os.path.exists(sl2),
              "may be left in WALK mode" in hs2t, tstate(mD2, "4302")["state"]),
          sD2.get("hard_stop") == "chatfocus" and not os.path.exists(hn2) and not os.path.exists(sl2) and
          "\tchatfocus\tlive_only\t" in hs2t and
          "may be left in WALK mode: press the run/walk key (NUMDIV) once" in hs2t and
          tstate(mD2, "4302")["state"] != "visited" and not sD2.get("end_word"))

    def win(ex, nid, x, y, kw):
        return "window", {"stand": "%.4f,%.4f,0.0" % (ex.x, ex.y), "win": "0x1", "how": "key"}
    mD3, exD3, dvD3, lpD3, dD3 = drvD("d3", ia=[win], hud_npc="4302", hud_itype="21", chat_after_ia=True,
                                      walk_mode="run_verified")
    sD3 = dvD3.campaign(limit=2, ids=["4302", "4304"], force=True)
    ltD3 = logtext(lpD3)
    check("31 D1: chatfocus on the next step after interact2 -> window of 4302: 4302 stays visited (%s), 4304 keeps "
          "its state (%s, attempts %s), clean end %s, no HUMAN_NEEDED.txt (%s)" % (
              tstate(mD3, "4302")["state"], tstate(mD3, "4304")["state"], tstate(mD3, "4304").get("attempts"),
              sD3.get("end_word"), os.path.exists(os.path.join(dD3, "HUMAN_NEEDED.txt"))),
          tstate(mD3, "4302")["state"] == "visited" and tstate(mD3, "4304")["state"] == "todo" and
          str(tstate(mD3, "4304").get("attempts")) in ("0", "") and sD3.get("end_word") == "editbox_in_window" and
          sD3.get("hard_stop") is None and not os.path.exists(os.path.join(dD3, "HUMAN_NEEDED.txt")))
    check("31 D2: after a run-mode leg no walk mode line (%s)" % ("may be left in WALK mode" in ltD3),
          "may be left in WALK mode" not in ltD3)
    mD4, exD4, dvD4, lpD4, dD4 = drvD("d4", ia=[win], hud_npc="0", hud_itype="0", walk_mode="walk_verified_kept")
    sD4 = dvD4.campaign(limit=1, ids=["4302"], force=True)
    check("31 D2: a normal end with walkmode:run answered ok: no walk mode line (%s; %d walkmode call(s))" % (
        "may be left in WALK mode" in logtext(lpD4), exD4.wm_calls),
          "may be left in WALK mode" not in logtext(lpD4) and exD4.wm_calls == 1 and
          tstate(mD4, "4302")["state"] == "visited")
    h = parse_hud_output("hud result=ok ok=1 map=1453 pos=60.8616,71.2116 heading=262.30 speed=0.000 runspeed=9.100 "
                         "flags1=0x00407 flags2=0x00000 hash=123456 target=8670 npc=8670 soft=0 itype=21 focus=-")
    check("31: hud parse: runspeed 9.1 yd/s, npc 8670, itype 21 (%s, %s, %s); runspeed=7000 -> 7.0 (%s)" % (
        h.get("runspeed"), h.get("npc"), h.get("itype"),
        parse_hud_output("hud result=ok ok=1 map=1 pos=1,1 heading=0 runspeed=7000").get("runspeed")),
          abs((h.get("runspeed") or 0) - 9.1) < 1e-9 and h.get("npc") == "8670" and h.get("itype") == "21" and
          abs((parse_hud_output("hud result=ok ok=1 map=1 pos=1,1 heading=0 runspeed=7000").get("runspeed") or 0) -
              7.0) < 1e-9)


def _t31b_tests(check, tmp, cfg, pts, mC, dC, L1, L3, logtext):
    """Round 31b (part of group 31): (1) stop points inside a jump's flight are cut; (2) the point flag slow on a jump
    point with a bend inside the flight (jump_slow_enabled), its fall-backs and the bookkeeping after the leg."""
    # the route of the 14:46 dry run (npc 5518, 9.1 yd/s) around the jump at 66.0290,64.4068
    R1 = [(65.2219, 65.4058, "run", "narrow"), (65.8577, 64.5722, "run", "narrow"), (66.0290, 64.4068, "run", "jump"),
          (66.0568, 64.3800, "run", ""), (66.2101, 64.3384, "run", "narrow stop"),
          (66.8340, 64.5760, "run", "narrow stop"), (67.0889, 64.4688, "run", "narrow"),
          (67.3000, 64.2784, "run", "narrow")]
    # around the jump at 70.1353,53.1249: the point before it gives the direction (-1.30, -1.26) yd into J
    J3 = (70.1353, 53.1249)
    R3 = [(round(J3[0] + 1.30 / 17.7, 4), round(J3[1] + 1.26 / 11.8, 4), "run", "narrow"),
          (J3[0], J3[1], "run", "jump"), (70.0536, 53.0164, "run", ""), (69.9881, 52.9599, "run", "narrow"),
          (69.9149, 52.9466, "run", "narrow"), (69.7864, 52.9771, "run", "narrow"),
          (69.6955, 52.9755, "run", "narrow")]

    def drv(name, over=None):
        lp_ = os.path.join(dC, "drive_31b_%s.log" % name)
        c_ = dict(cfg)
        c_.update(over or {})
        dv_ = Driver(mC, _Fake16(os.path.join(dC, "exec_31b_" + name), 9931, (65.2219, 65.4058), []),
                     Log(lp_, echo=False), c_, dC)
        dv_.flight_ground_why = lambda a, b: None
        dv_._run_speed = 9.1
        return dv_, lp_

    def rtext(points, name):
        p_ = os.path.join(dC, "rt_31b_%s.txt" % name)
        navmap.write_route(p_, 9931, 17.7, 11.8, points, "t31b")
        with open(p_, encoding="ascii") as f:
            return f.read()

    def xy(q):
        return (q["x"], q["y"])

    # ---- item 1: stop points inside the flight are cut ----
    dv1, lp1 = drv("i1")
    o1, n1 = dv1.jump_bend_fix(pts(R1), "t31b")
    check("31b 1: the dry-run geometry at 9.1 yd/s: applied (%s), the stop point 66.2101,64.3384 inside the flight cut "
          "(%s), rejoin at %s (66.8340,64.5760), %d points" % (
              n1[:1], (66.2101, 64.3384) not in [xy(q) for q in o1], xy(o1[4]) if len(o1) > 4 else None, len(o1)),
          len(o1) == 7 and o1[3].get("flight") and xy(o1[4]) == (66.8340, 64.5760) and
          (66.2101, 64.3384) not in [xy(q) for q in o1] and (66.0568, 64.3800) not in [xy(q) for q in o1] and
          n1 and "route follows the flight path" in n1[0] and "1 stop point(s) inside the flight" in n1[0] and
          dv1.stats.get("jump_bend_stop_cut") == 1)
    # a stop point between the landing (6.8 yd) and R (9.8 yd): about 8 yd after J on the segment to 66.8340,64.5760
    R1b = list(R1[:5]) + [(66.4677, 64.4365, "run", "narrow stop")] + list(R1[5:])
    o1b, n1b = dv1.jump_bend_fix(pts(R1b), "t31b")
    R1d = [q if k != 4 else (q[0], q[1], q[2], "narrow door") for k, q in enumerate(R1)]
    o1d, n1d = dv1.jump_bend_fix(pts(R1d), "t31b")
    check("31b 1: refused with a stop point between the landing and R (%d of %d points, %s) and with a door point "
          "inside the flight (%d of %d, %s)" % (len(o1b), len(R1b), n1b[:1], len(o1d), len(R1d), n1d[:1]),
          len(o1b) == len(R1b) and n1b and "lies between the landing and the rejoin point" in n1b[0] and
          "66.4677,64.4365" in n1b[0] and len(o1d) == len(R1d) and n1d and "a door point at 66.2101,64.3384" in n1d[0])

    # ---- item 2: jump_slow_enabled False = round 31 (byte-identical route files of the round 31 cases) ----
    want = {
        (9.1, 1): ["p 65.2646 65.3493 run narrow", "p 65.9332 64.4485 run narrow", "p 66.0246 64.4004 run jump",
                   "p 66.3861 64.2102 run", "p 66.8296 64.5740 run narrow stop", "p 67.0913 64.4667 run narrow stop",
                   "p 67.2133 64.3772 run narrow"],
        (9.1, 3): ["p 70.4377 53.8228 run narrow", "p 70.2158 53.2192 run narrow", "p 70.1422 53.1124 run jump",
                   "p 69.8669 52.7129 run", "p 69.5760 52.9147 run narrow", "p 69.4634 52.8048 run narrow",
                   "p 69.2542 52.5274 run narrow"],
        (7.0, 1): ["p 65.2646 65.3493 run narrow", "p 65.9332 64.4485 run narrow", "p 66.0246 64.4004 run jump",
                   "p 66.2965 64.2573 run", "p 66.8296 64.5740 run narrow stop", "p 67.0913 64.4667 run narrow stop",
                   "p 67.2133 64.3772 run narrow"],
        (7.0, 3): ["p 70.4377 53.8228 run narrow", "p 70.2158 53.2192 run narrow", "p 70.1422 53.1124 run jump",
                   "p 69.9351 52.8119 run", "p 69.6955 52.9755 run narrow", "p 69.6374 52.9550 run narrow",
                   "p 69.5760 52.9147 run narrow", "p 69.4634 52.8048 run narrow", "p 69.2542 52.5274 run narrow"]}
    hdr = "# t31b\nmap 9931\nscale 17.7 11.8            # SX SY, yards per map unit\n"
    same = []
    for over in ({}, {"jump_slow_enabled": False}):
        dv0, _lp0 = drv("off", over)
        for (v, wh), lines in sorted(want.items()):
            dv0._run_speed = v
            o_, _n = dv0.jump_bend_fix(pts(L1 if wh == 1 else L3), "t31b")
            same.append(rtext(o_, "off") == hdr + "\n".join(lines) + "\n")
        o_, _n = dv0.jump_bend_fix(pts(R3), "t31b")
        same.append(not any("slow" in q["flags"] for q in o_) and not any("walking pace" in t_ for t_ in _n))
    check("31b 2: jump_slow_enabled absent / False: the round 31 route files byte for byte, no slow anywhere (%s)" %
          same, all(same) and len(same) == 10)

    # ---- item 2: jump_slow_enabled True ----
    dvS, lpS = drv("on", {"jump_slow_enabled": True})
    oS1, nS1 = dvS.jump_bend_fix(pts(R1), "t31b")
    sp1 = list(dvS._leg_slow_pts)
    oS3, nS3 = dvS.jump_bend_fix(pts(R3), "t31b")
    sp3 = list(dvS._leg_slow_pts)
    unch1 = [(xy(a), a["mode"], [f for f in a["flags"] if f != "slow"]) for a in oS1] == \
        [(xy(b), b["mode"], b["flags"]) for b in pts(R1)]
    unch3 = [(xy(a), a["mode"], [f for f in a["flags"] if f != "slow"]) for a in oS3] == \
        [(xy(b), b["mode"], b["flags"]) for b in pts(R3)]
    check("31b 2: enabled: 66.0290,64.4068 gets slow (%s), no flight point (%s), route otherwise unchanged (%s), note "
          "%s; 70.1353,53.1249 gets slow (%s), unchanged otherwise (%s), note %s; slow points %s %s" % (
              oS1[2]["flags"], any(q.get("flight") for q in oS1), unch1, nS1[:1], oS3[1]["flags"], unch3, nS3[:1],
              sp1, sp3),
          oS1[2]["flags"] == ["jump", "slow"] and sum(1 for q in oS1 if "slow" in q["flags"]) == 1 and
          not any(q.get("flight") for q in oS1) and unch1 and len(oS1) == len(R1) and
          nS1 and nS1[0].startswith("jump at 66.0290,64.4068: bend inside the flight (landing 3.4 yd off the route at "
                                    "9.1 yd/s): taken at walking pace (slow)") and
          oS3[1]["flags"] == ["jump", "slow"] and sum(1 for q in oS3 if "slow" in q["flags"]) == 1 and
          not any(q.get("flight") for q in oS3) and unch3 and len(oS3) == len(R3) and
          nS3 and "taken at walking pace (slow)" in nS3[0] and sp1 == [(66.0290, 64.4068)] and
          sp3 == [J3] and dvS.stats.get("slow_jump_written") == 2)
    txt = rtext(oS1, "slow")
    check("31b 2: the route file names the flag: %s" % [ln for ln in txt.split("\n") if "jump" in ln],
          "p 66.0290 64.4068 run jump slow\n" in txt)
    # twin jump points within JUMP_TWIN_YD get slow too (the round 31 leg 1 with its twin)
    oT, nT = dvS.jump_bend_fix(pts(L1), "t31b")
    LS = [(60.0 + 0.1 * k, 60.0, "run", "jump" if k == 5 else "") for k in range(20)]
    oL, nL = dvS.jump_bend_fix(pts(LS), "t31b")
    check("31b 2: the twin jump point is slow as well (%s); a straight route after the jump: no slow (%s, notes %d)" % (
        [q["flags"] for q in oT[2:4]], [q["flags"] for q in oL if "jump" in q["flags"]], len(nL)),
          [q["flags"] for q in oT[2:4]] == [["jump", "slow"], ["jump", "slow"]] and len(oT) == len(L1) and
          "1 twin jump point(s) also slow" in nT[0] and not any("slow" in q["flags"] for q in oL) and not nL)
    # fall-backs: J in jump_slow_exclude; the toggle known dead -> the flight path of item C
    dvX, _lpX = drv("excl", {"jump_slow_enabled": True, "jump_slow_exclude": ["66.0291,64.4069", "bad"]})
    oX, nX = dvX.jump_bend_fix(pts(R1), "t31b")
    dvD, _lpD = drv("dead", {"jump_slow_enabled": True})
    dvD._wt = {"key": dvD.walk_toggle_key(), "dead": True}
    oD, nD = dvD.jump_bend_fix(pts(R1), "t31b")
    check("31b 2: J in jump_slow_exclude -> item C (%s; %s); toggle known dead -> item C (%s; %s)" % (
        any(q.get("flight") for q in oX), nX[:1], any(q.get("flight") for q in oD), nD[:1]),
          not any("slow" in q["flags"] for q in oX) and any(q.get("flight") for q in oX) and
          "jump_slow_exclude" in nX[0] and any("route follows the flight path" in t_ for t_ in nX) and
          not any("slow" in q["flags"] for q in oD) and any(q.get("flight") for q in oD) and
          "toggle has no effect" in nD[0] and any("route follows the flight path" in t_ for t_ in nD))
    # the landing at walking pace also off the route (a sharp turn right after J) -> item C
    RW = [(60.0, 60.0, "run", ""), (60.5, 60.0, "run", ""), (61.0, 60.0, "run", "jump"), (61.0, 60.1, "run", ""),
          (61.0, 61.0, "run", ""), (61.0, 62.0, "run", "")]
    dvW, _lpW = drv("wturn", {"jump_slow_enabled": True})
    oW, nW = dvW.jump_bend_fix(pts(RW), "t31b")
    check("31b 2: walking-pace landing off the route too -> not slow, item C tried (%s)" % nW[:2],
          not any("slow" in q["flags"] for q in oW) and nW and "landing at walking pace" in nW[0] and
          "also" in nW[0])

    # ---- after the leg: slowjump_failed -> no slow for the rest of the run; a stall next to a slow jump ----
    plc = mC.plan

    def plan_r1(start, goal, **kw):
        P_ = navmap.Plan()
        P_.ok = True
        P_.points = pts(R1)
        P_.points[0]["x"], P_.points[0]["y"] = start[0], start[1]
        P_.length = sum(mC.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P_.points, P_.points[1:]))
        return P_

    def off_failed(ex, rt):
        return "offroute", 65.2219, 65.4058, {"slowjumps": "0", "slowjump_failed": "1"}
    # round 35 (SJ1): jump_slow_fail_legs 1 = the round 31b rule (one failed leg switches slow jumps off) tested here
    dvF, lpF = drv("failed", {"jump_slow_enabled": True, "jump_slow_fail_legs": 1})
    dvF.pos = (65.2219, 65.4058, 0.0)
    exF = dvF.ex
    exF.script = [off_failed]
    mC.plan = plan_r1
    try:
        sF, _iF = dvF.go_to((67.3000, 64.2784), dvF.new_budget(), "t31b", final_walk=False)
    finally:
        mC.plan = plc
    ltF = logtext(lpF)
    w0 = exF.walks[0] if exF.walks else []
    w1 = exF.walks[1] if len(exF.walks) > 1 else []
    check("31b 2: slowjump_failed=1 in leg 1 (route file 1 slow: %s) -> route file 2 without slow (%s, flight point "
          "%s), logged (%s), counted %s; %s" % (
              any("slow" in q["flags"] for q in w0), any("slow" in q["flags"] for q in w1), len(w1) == 7,
              "1 slow jump(s) not slowed (the run/walk toggle did not take)" in ltF, dvF.stats.get("slow_jump_failed"),
              sF),
          any("slow" in q["flags"] for q in w0) and w1 and not any("slow" in q["flags"] for q in w1) and
          len(w1) == 7 and "slow jumps are off for the rest of this run" in ltF and
          "leg 1: 1 slow jump(s) not slowed (the run/walk toggle did not take): jump points are written without slow "
          "for the rest of this run" in ltF and dvF.stats.get("slow_jump_failed") == 1 and sF == "arrived")

    def stall_near(ex, rt):
        x_, y_ = 66.0290 + 1.0 / 17.7, 64.4068
        return "stall", x_, y_, {"stall": "%.4f,%.4f,0.0" % (x_, y_), "slowjumps": "0", "slowjump_failed": "0"}
    dvN, lpN = drv("stall", {"jump_slow_enabled": True})
    dvN.pos = (65.2219, 65.4058, 0.0)
    dvN.ex.script = [stall_near]
    mC.plan = plan_r1
    try:
        sN, _iN = dvN.go_to((67.3000, 64.2784), dvN.new_budget(), "t31b", final_walk=False)
    finally:
        mC.plan = plc
    ltN = logtext(lpN)
    lnN = [ln for ln in ltN.split("\n") if "slow jump at" in ln]
    check("31b 2: a stall 1 yd from a slow jump point -> logged (%s), counted (%s); %s" % (
        lnN[:1], dvN.stats.get("slow_jump_end_near"), sN),
          lnN and "slow jump at 66.0290,64.4068: the leg ended stall 1.0 yd from it: add it to jump_slow_exclude if it "
          "repeats" in lnN[0] and dvN.stats.get("slow_jump_end_near") == 1)
    # the summary line
    dvN.note_slow_jumps({"slowjumps": "3", "slowjump_failed": "0"}, "arrived", [], "t31b")
    smN = dvN.summary({}, [], 0.0, 0.0).get("text", "")
    lnS = [ln for ln in smN.split("\n") if ln.startswith("round 31b:")]
    check("31b: the summary line %s" % lnS,
          lnS and ("slow jumps written %d " % dvN.stats.get("slow_jump_written", -1)) in lnS[0] and
          "done at walking pace 3, not slowed 0, legs ended near a slow jump 1" in lnS[0] and
          not dvN.stats.get("slow_jump_failed"))


def _t16_demo_csv(path, with_stop=True):
    """A synthetic hudlog: run east on map 9917 with a FALLING blip, a teleport, a stop of 2.5 s with target 4242,
    10 failed rows, a carried stretch (speed 0, MOVING clear, 8 yd in 2 s), then map 9918."""
    hdr = "ms,ok,counter,x,y,heading,speed,flags1,flags2,mapid,health,target,npc,soft,itype,errtype,errcount," \
          "worlda,worldb,worldz,fps,cap_ms"
    out = [hdr]
    st = {"ms": 0, "x": 20.0, "y": 30.0}

    def row(mp, x, y, f1, speed, target="0", ok=True, sx=10.0, sy=8.0, wb0=1000.0, wa0=500.0):
        if not ok:
            out.append("%d,0,,,,,,,,,,,,,,,,,,,," % st["ms"])
        else:
            out.append("%d,1,1,%.4f,%.4f,0.0,%.3f,0x%X,0x0,%d,0,%s,0,0,0,0,0,%.3f,%.3f,0.0,60,30" % (
                st["ms"], x, y, speed, f1, mp, target, wa0 - y * sy, wb0 - x * sx))
        st["ms"] += 50
    for k in range(60):
        f1 = 0x4207 if 20 <= k <= 23 else 0x4007
        st["x"] += 0.035
        st["y"] += 0.01
        row(9917, st["x"], st["y"], f1, 7.0)
    st["x"] += 1.0        # teleport: 10 yd in 0.05 s
    row(9917, st["x"], st["y"], 0x4007, 7.0)
    for k in range(40):
        st["x"] += 0.035
        row(9917, st["x"], st["y"], 0x4007, 7.0)
    if with_stop:
        for k in range(50):
            row(9917, st["x"], st["y"], 0x0007, 0.0, target="4242")
    for k in range(10):
        row(9917, 0, 0, 0, 0, ok=False)
    for k in range(40):
        st["x"] += 0.02
        row(9917, st["x"], st["y"], 0x0007, 0.0)
    for k in range(10):
        st["x"] += 0.035
        row(9917, st["x"], st["y"], 0x4007, 7.0)
    for k in range(30):
        row(9918, 40.0 + 0.02 * k, 40.0 + 0.01 * k, 0x4007, 7.0, sx=20.0, sy=15.0, wb0=2000.0, wa0=900.0)
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(out) + "\n")


class _Fake33(_Fake31):
    """Round 33: the scripted executor of group 31 that records the order of its walkmode and walk calls (events)."""

    def __init__(self, *a, **kw):
        _Fake31.__init__(self, *a, **kw)
        self.events = []
        self.befores = []

    def walkmode(self, mode):
        self.events.append("walkmode:" + mode)
        return _Fake31.walkmode(self, mode)

    def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600):
        self.events.append("walk")
        self.befores.append(list(getattr(self, "walk_before_once", None) or []))    # consumed like Exec.walk
        self.walk_before_once = None
        return _Fake31.walk(self, route_path, max_s, shot, fall_ms)


def run_tests_38(check, tmp):
    """Round 38: (JO1) no run-pace jump whose flight ends off the route on ground the executor has not walked; an
    overshoot after the fact is no wall and is jumped back once; (OG1) a second start off the graph from the same place
    ends the campaign; (WP1) the water-proven pass in advance at a known place."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    cfg["jump_slow_enabled"] = False

    def logtext(lp):
        if not os.path.isfile(lp):
            return ""
        with open(lp, encoding="utf-8") as f:
            return f.read()

    SC = (17.7, 11.8)
    # the 03:35 route of leg 32 (inside the weapon shop; two jump points of one ledge)
    R = [(63.7472, 68.8928, "walk", ""), (63.8939, 68.7305, "run", "jump"), (63.9291, 68.6916, "run", ""),
         (63.9635, 68.6535, "run", "jump"), (64.0108, 68.6012, "run", "stop"), (64.0176, 68.6024, "walk", "narrow")]

    def pts(spec):
        return [{"x": x, "y": y, "mode": md, "flags": fl.split() if fl else [], "tol": None} for (x, y, md, fl) in spec]

    def jmap(name, own_flight=False):
        dd = os.path.join(tmp, "r38_" + name)
        mm = _t31_map(dd, [[(q[0], q[1]) for q in R]], scale=SC, mapid=9961)
        if own_flight:
            # the executor's own clean track along the run-pace flight of the first jump point
            ax, ay = mm.to_yd(R[0][0], R[0][1])
            jx, jy = mm.to_yd(R[1][0], R[1][1])
            L = math.hypot(jx - ax, jy - ay)
            ux, uy = (jx - ax) / L, (jy - ay) / L
            rows = []
            for k in range(60):
                d = -3.0 + 0.35 * k
                x, y = mm.to_pct(jx + d * ux, jy + d * uy)
                rows.append(["exec:t38:0:0", "%.3f" % (1000.0 + 0.05 * k), "%.4f" % x, "%.4f" % y, "exec", "0x20007"])
            navmap.write_tsv(mm.path("walked.tsv"), ["seg", "t", "x", "y", "src", "flags"], rows)
            mm.built = False
            mm.ensure()
        return mm, dd

    def drv(mm, dd, name, over=None, script=None, ex_cls=None):
        c_ = dict(cfg)
        c_.update(over or {})

        def pl(start, goal, **kw):
            P_ = navmap.Plan()
            P_.ok = True
            P_.points = pts(R)
            P_.points[0]["x"], P_.points[0]["y"] = start[0], start[1]
            P_.length = sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P_.points, P_.points[1:]))
            return P_
        mm.plan = pl
        mm.plan_approach = lambda start, goal, **kw: mm.plan(start, goal)
        ex = (ex_cls or _Fake16)(os.path.join(dd, "exec_" + name), 9961, (R[0][0], R[0][1]), list(script or []))
        lp = os.path.join(dd, "drive_%s.log" % name)
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (R[0][0], R[0][1], 0.0)
        dv._run_speed = 9.1
        return dv, ex, lp

    def slow_of(o):
        return [("slow" in q["flags"]) for q in o if "jump" in q["flags"]]

    # (a) slow jumps switched off, no own track over the flight: both jump points written slow, the note
    mA, dA = jmap("a")
    dvA, exA, lpA = drv(mA, dA, "a")
    oA, nA = dvA.jump_bend_fix(pts(R), "t38")
    check("38 JO1 a: the 03:35 route with jump_slow_enabled false and no own track over the flight: both jump points "
          "slow (%s), note %s" % (slow_of(oA), nA[:1]),
          slow_of(oA) == [True, True] and any("the run-pace landing lies 4.1 yd off the route" in n_ and
                                               "on ground the executor has not walked: taken at walking pace although "
                                               "slow jumps are switched off" in n_ for n_ in nA) and
          dvA.stats.get("jump_unsafe_slow", 0) >= 1 and DEFAULT_CONFIG.get("jump_unsafe_yd") == 2.5)
    # (b) the points in jump_slow_exclude: the leg is not walked, the target ends unsafe_jump
    dvB, exB, lpB = drv(mA, dA, "b", over={"jump_slow_exclude": ["63.8939,68.7305", "63.9635,68.6535"]})
    sB, iB = dvB.go_to((R[-1][0], R[-1][1]), dvB.new_budget(), "t38", final_walk=False)
    check("38 JO1 b: the jump points in jump_slow_exclude: no walk (%d), the target ends %s (%s), counted %s, nothing "
          "written (stall rows %d)" % (len(exB.walks), sB, iB[:120], dvB.stats.get("unsafe_jump"),
                                       len(navmap.read_tsv(mA.path("stalls.tsv")))),
          not exB.walks and sB == "failed" and iB.startswith("unsafe_jump: the jump at 63.8939,68.7305 cannot be "
                                                             "taken at walking pace (it is in jump_slow_exclude") and
          "4.1 yd off the route (3.0 yd past the end of the leg) on ground the executor has not walked" in iB and
          dvB.stats.get("unsafe_jump") == 1 and
          not navmap.read_tsv(mA.path("stalls.tsv")))
    # (c) the flight covered by an own clean track: left as planned as today (for the first jump point)
    mC, dC = jmap("c", own_flight=True)
    dvC, exC, lpC = drv(mC, dC, "c")
    oC, nC = dvC.jump_bend_fix(pts(R), "t38")
    check("38 JO1 c: the flight of the first jump point covered by the own clean track: it is left as planned (%s, "
          "%s), the log says the map was read (%s)" % (slow_of(oC)[:1], nC[:1],
                                                       "(test a;" in
                                                       logtext(lpC)),
          slow_of(oC)[:1] == [False] and nC and "jump at 63.8939,68.7305" in nC[0] and "left as planned" in nC[0] and
          "(test a; the map was read for this test" in logtext(lpC))     # round 39 (JO2): the landing test

    # (d) after the fact: a stall 4 yd past the end of the leg 0.1 s after an airborne run from the jump point
    def flight_csv(path, mm):
        jx, jy = mm.to_yd(R[1][0], R[1][1])
        ax, ay = mm.to_yd(R[0][0], R[0][1])
        bx, by = mm.to_yd(R[-2][0], R[-2][1])
        ex_, ey_ = mm.to_yd(R[-1][0], R[-1][1])
        L = math.hypot(ex_ - bx, ey_ - by)
        lx, ly = ex_ + 4.0 * (ex_ - bx) / L, ey_ + 4.0 * (ey_ - by) / L
        rows = []
        for k in range(6):
            x, y = mm.to_pct(ax + (jx - ax) * k / 5.0, ay + (jy - ay) * k / 5.0)
            rows.append((k * 100, x, y, 9.1, 1, "JW" if k == 5 else "W", "0x407"))
        for k in range(1, 8):
            x, y = mm.to_pct(jx + (lx - jx) * k / 7.0, jy + (ly - jy) * k / 7.0)
            rows.append((500 + k * 100, x, y, 9.1, 3, "W", "0x607"))
        lpx, lpy = mm.to_pct(lx, ly)
        rows.append((1300, lpx, lpy, 0.0, 5, "-", "0x407"))
        return _t31_csv(path, rows), (lpx, lpy)

    def overshoot(mm, dd):
        def f(ex, rt):
            csvp, (lpx, lpy) = flight_csv(os.path.join(dd, "flight_%d.csv" % len(ex.walks)), mm)
            return "stall", lpx, lpy, {"csv": csvp, "stall": "%.4f,%.4f,323.0" % (lpx, lpy), "contact": "block"}
        return f
    mD, dD = jmap("d")
    dvD, exD, lpD = drv(mD, dD, "d", script=[overshoot(mD, dD)])
    sD, iD = dvD.go_to((R[-1][0], R[-1][1]), dvD.new_budget(), "t38", final_walk=False)
    _c, (lpxD, lpyD) = flight_csv(os.path.join(dD, "probe.csv"), mD)
    wk = navmap.read_tsv(mD.path("walked.tsv"))
    near_land = [r_ for r_ in wk if mD.yd_dist(float(r_["x"]), float(r_["y"]), lpxD, lpyD) <= 2.0]
    w1 = exD.walks[1] if len(exD.walks) > 1 else []
    ov = navmap.read_tsv(mD.path(JUMP_OVERSHOOT_FILE))
    check("38 JO1 d: a stall 4 yd past the end of the leg right after the flight: no stall row (%d), closed place (%d), "
          "contact (%d), jump / stepdown rows of that leg (%d / %d), walked rows near the landing %d (of %d), "
          "jump_overshoot.tsv %d "
          "row(s); the return leg %s; %s, %d walks; logged (%s)" % (
              len(navmap.read_tsv(mD.path("stalls.tsv"))), len(navmap.read_tsv(mD.path("closed_places.tsv"))),
              len(navmap.read_tsv(mD.path("contacts.tsv"))), len([r_ for r_ in navmap.read_tsv(mD.path("jumps.tsv"))
                                                                   if r_.get("src", "").endswith(":1")]),
              len(navmap.read_tsv(mD.path("stepdown.tsv"))), len(near_land), len(wk), len(ov),
              [(q["mode"], q["flags"]) for q in w1], sD, len(exD.walks), "an overshoot, not a wall" in logtext(lpD)),
          not navmap.read_tsv(mD.path("stalls.tsv")) and not navmap.read_tsv(mD.path("closed_places.tsv")) and
          not navmap.read_tsv(mD.path("contacts.tsv")) and
          not [r_ for r_ in navmap.read_tsv(mD.path("jumps.tsv")) if r_.get("src", "").endswith(":1")] and
          not navmap.read_tsv(mD.path("stepdown.tsv")) and wk and not near_land and len(ov) == 1 and
          abs(float(ov[0]["x"]) - 63.8939) < 0.002 and len(w1) == 3 and w1[1]["flags"] == ["jump"] and
          w1[1]["mode"] == "run" and w1[2]["mode"] == "run" and sD == "arrived" and len(exD.walks) == 3 and
          dvD.stats.get("jump_overshoot") == 1 and dvD.stats.get("overshoot_return_ok") == 1 and
          "an overshoot, not a wall" in logtext(lpD))
    # (e) the return leg stalls: hard stop overshoot_stuck
    mE, dE = jmap("e")

    def stall_back(ex, rt):
        return "stall", ex.x, ex.y, {"stall": "%.4f,%.4f,142.0" % (ex.x, ex.y), "contact": "block"}
    dvE, exE, lpE = drv(mE, dE, "e", script=[overshoot(mE, dE), stall_back])
    gotE = None
    try:
        dvE.go_to((R[-1][0], R[-1][1]), dvE.new_budget(), "t38", final_walk=False)
    except HardStop as e:
        gotE = e
    check("38 JO1 e: the return leg stalls: hard stop %s (%s), no stall row of the return leg (%d)" % (
        gotE.result if gotE else None, (gotE.message[:90] if gotE else ""), len(navmap.read_tsv(mE.path("stalls.tsv")))),
          gotE is not None and gotE.result == "overshoot_stuck" and "route_shop_pocket_out_1121.txt" in gotE.message and
          not navmap.read_tsv(mE.path("stalls.tsv")))
    # (f) a later Driver on the map of (c) with a jump_overshoot.tsv row at the first jump point: slow although covered
    navmap.append_tsv(mC.path(JUMP_OVERSHOOT_FILE), ["t", "x", "y", "heading", "land_x", "land_y", "src", "note"],
                      [[navmap.stamp(), "63.8939", "68.7305", "%.1f" % (math.degrees(math.atan2(
                          mC.to_yd(R[1][0], R[1][1])[1] - mC.to_yd(R[0][0], R[0][1])[1],
                          mC.to_yd(R[1][0], R[1][1])[0] - mC.to_yd(R[0][0], R[0][1])[0])) % 360.0), "64.1208",
                        "68.4740", "t38", "t38"]])
    dvF, exF, lpF = drv(mC, dC, "f")
    oF, nF = dvF.jump_bend_fix(pts(R), "t38")
    check("38 JO1 f: a jump_overshoot.tsv row at the point: written slow although the flight is covered (%s, %s)" % (
        slow_of(oF)[:1], nF[:1]), slow_of(oF)[:1] == [True] and any("taken at walking pace" in n_ for n_ in nF))

    # (g) the real csv and route of 03:35 (walk2_452.csv and route_033528_0032.txt of logs/nav2, copied in here):
    # one airborne run with two JW taps, standing 2.4 s at the landing before the stall verdict
    REAL_CSV = [
        "17,63.7476,68.8932,46.8,0.00,0x20407,0x04011,0,0.00,-,0",
        "121,63.7476,68.8932,46.8,0.00,0x20407,0x04011,1,0.00,-,103",
        "171,63.7476,68.8932,46.8,0.00,0x20407,0x04011,1,0.01,-,51",
        "199,63.7476,68.8932,46.8,0.00,0x20407,0x04011,1,0.01,-,27",
        "699,63.7476,68.8932,334.8,0.00,0x20407,0x04011,1,0.01,-,501",
        "858,63.7476,68.8932,322.9,0.00,0x20407,0x04001,1,0.01,-,159",
        "897,63.7476,68.8932,322.9,0.00,0x20407,0x04001,1,0.01,W,39",
        "962,63.7616,68.8772,322.9,9.10,0x24407,0x04001,1,0.01,W,65",
        "995,63.7760,68.8612,322.9,9.10,0x24407,0x04001,1,0.00,W,32",
        "1035,63.7896,68.8456,322.9,9.10,0x24407,0x04001,1,0.00,W,40",
        "1062,63.8036,68.8300,322.9,9.10,0x24407,0x04001,1,0.00,W,27",
        "1102,63.8172,68.8144,322.9,9.10,0x24407,0x04001,1,0.00,W,40",
        "1128,63.8312,68.7988,322.9,9.10,0x24407,0x04001,1,0.01,W,26",
        "1169,63.8452,68.7824,322.9,9.10,0x24407,0x04001,1,0.01,W,41",
        "1247,63.8872,68.7352,322.9,9.10,0x24607,0x04001,1,0.02,JW,78",
        "1302,63.9008,68.7196,322.9,9.10,0x24607,0x04001,2,0.03,W,55",
        "1328,63.9148,68.7040,322.9,9.10,0x24607,0x04001,3,0.03,W,27",
        "1419,63.9564,68.6564,322.9,9.10,0x24607,0x04001,3,0.03,JW,91",
        "1508,63.9848,68.6244,322.9,9.10,0x24607,0x04001,4,0.05,-,89",
        "1528,63.9980,68.6092,322.9,9.10,0x24607,0x04001,4,0.05,-,21",
        "1562,64.0124,68.5932,322.9,9.10,0x24607,0x04001,4,0.05,-,33",
        "1596,64.0268,68.5768,322.9,9.10,0x24607,0x04001,4,0.05,-,34",
        "1629,64.0400,68.5616,322.9,9.10,0x24607,0x04001,4,0.05,-,33",
        "1663,64.0540,68.5456,322.9,9.10,0x24607,0x04001,4,0.05,-,34",
        "1696,64.0680,68.5300,322.9,9.10,0x24607,0x04001,4,0.05,-,33",
        "1728,64.0816,68.5144,322.9,9.10,0x24607,0x04001,4,0.05,-,32",
        "1762,64.0960,68.4984,322.9,9.10,0x24607,0x04001,4,0.05,-,33",
        "2245,64.1208,68.4740,322.9,0.00,0x20407,0x04001,4,0.05,-,483",
        "2294,64.1208,68.4740,322.9,0.00,0x20407,0x04001,4,0.05,-,49",
        "2893,64.1208,68.4740,322.9,0.00,0x20407,0x04001,4,0.05,-,599",
        "2928,64.1208,68.4740,322.9,0.00,0x20407,0x04001,4,0.05,-,35",
        "3527,64.1208,68.4740,322.9,0.00,0x20407,0x04001,4,0.05,-,599",
        "3561,64.1208,68.4740,322.9,0.00,0x20407,0x04001,4,0.05,-,34",
        "4162,64.1208,68.4740,322.9,0.00,0x20407,0x04001,4,0.05,-,601",
        "4195,64.1208,68.4740,322.9,0.00,0x20407,0x04001,4,0.05,-,34",
    ]
    mG, dG = jmap("g")
    csvG = os.path.join(dG, "walk2_452.csv")
    with open(csvG, "w", encoding="ascii", newline="\n") as f:
        f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
        for ln_ in REAL_CSV:
            f.write(ln_ + "\n")
    rtG = os.path.join(dG, "route_033528_0032.txt")
    navmap.write_route(rtG, 1453, SC[0], SC[1], pts(R), "navdrive npc 1287 Marda Weller leg 32 2026-11-21 03:35:28")
    wlegG = navmap.parse_route(rtG)["points"]
    dvG, exG, lpG = drv(mG, dG, "g")
    resG = {"result": "stall", "csv": csvG, "stall": "64.1208,68.4740,322.9", "pos": "64.1208,68.4740"}
    ovG = dvG.jump_overshoot_end(wlegG, resG)

    def real_stall(ex, rt):
        return "stall", 64.1208, 68.4740, {"csv": csvG, "stall": "64.1208,68.4740,322.9", "contact": "block"}
    dvG2, exG2, lpG2 = drv(mG, dG, "g2", script=[real_stall])
    sG2, iG2 = dvG2.go_to((R[-1][0], R[-1][1]), dvG2.new_budget(), "t38", final_walk=False)
    w1G = exG2.walks[1] if len(exG2.walks) > 1 else []
    dj_ = mG.yd_dist(w1G[0]["x"], w1G[0]["y"], w1G[1]["x"], w1G[1]["y"]) if len(w1G) > 1 else -1
    check("38 JO1 g: the real csv of 03:35 (two JW taps in one airborne run, 2.4 s standing at the landing): an "
          "overshoot (%s: take-off row %s, jump point %s); through go_to: the overshoot branch (%s), the return leg's "
          "jump point %.2f yd ahead of the character (%s), %s" % (
              ovG is not None, ovG[0] if ovG else None,
              ("%.4f,%.4f" % mG.to_pct(ovG[1][0], ovG[1][1])) if ovG else None,
              "an overshoot, not a wall" in logtext(lpG2), dj_, w1G[1]["flags"] if len(w1G) > 1 else None, sG2),
          ovG is not None and ovG[0] == 13 and mG.yd_dist(*(mG.to_pct(ovG[1][0], ovG[1][1]) + (63.8939, 68.7305))) < 0.01
          and "an overshoot, not a wall" in logtext(lpG2) and abs(dj_ - 0.4) < 0.02 and w1G[1]["flags"] == ["jump"] and
          sG2 == "arrived" and not navmap.read_tsv(mG.path("stalls.tsv")))
    # ---------------- OG1 ----------------
    TG = [("5101", "One", 101.0, 44.0), ("5102", "Two", 103.0, 44.0), ("5103", "Three", 105.0, 44.0),
          ("5104", "Four", 107.0, 44.0), ("5105", "Five", 109.0, 44.0)]

    def camp(name, moves):
        dd = os.path.join(tmp, "r38_" + name)
        mm = _t30_map(dd, None, TG)
        ex = _Fake31(os.path.join(dd, "exec"), 9918, (50.0, 52.0), [])
        c_ = dict(cfg)
        c_["prefix_steps"] = ["navchar:123456"]
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (50.0, 52.0, 0.0)
        calls = []

        def visit(t):
            calls.append(t["npc_id"])
            dx_ = moves[len(calls) - 1] if len(calls) - 1 < len(moves) else 0.0
            ex.x += dx_
            dv.pos = (ex.x, ex.y, 0.0)
            return "failed", "walk:off_graph", "alt 1 stand 1: off_graph: connector legs failed (1 tried)"
        dv.visit = visit
        summ = dv.campaign(limit=5, force=True)
        return mm, dv, calls, summ, dd
    mO, dvO, cO, sO, dO = camp("og1", [0.0, 0.0])
    tsO = dict((r_["npc_id"], r_) for r_ in read_targets(mO))
    hnO = os.path.join(dO, "HUMAN_NEEDED.txt")
    slO = os.path.join(dO, "safety_latch.json")
    slt = open(slO, encoding="utf-8").read() if os.path.exists(slO) else ""
    check("38 OG1: five targets, the character boxed in after target 1: visits %s, hard stop %s, target 1 %s (attempts "
          "%s), target 2 untouched (%s, attempts %s, reason %r), safety_latch (%s, no legacy hn %s)" % (
              cO, sO.get("hard_stop"), tsO["5101"]["state"], tsO["5101"].get("attempts"), tsO["5102"]["state"],
              tsO["5102"].get("attempts"), tsO["5102"].get("reason"), "off_graph_start" in slt, not os.path.exists(hnO)),
          cO == ["5101", "5102"] and sO.get("hard_stop") == "off_graph_start" and tsO["5101"]["state"] == "failed" and
          tsO["5102"]["state"] == "todo" and str(tsO["5102"].get("attempts") or "0") == "0" and
          not tsO["5102"].get("reason") and not os.path.exists(hnO) and "off_graph_start" in slt and
          "Nothing was written for target 5102" in slt and "the last leg before was leg" in slt)
    mO2, dvO2, cO2, sO2, dO2 = camp("og1_moved", [0.0, 2.0, 2.0, 2.0, 2.0])
    check("38 OG1: the character moved more than 1 yd between the targets: no hard stop (%s), all five tried (%s)" % (
        sO2.get("hard_stop"), cO2), sO2.get("hard_stop") is None and len(cO2) == 5)

    # ---------------- WP1 ----------------
    def drvW(name, rows, script=(), over=None, stall=None):
        dd = os.path.join(tmp, "r38_" + name)
        line_ = [(100.0, 100.0), (300.0, 100.0)]
        mm = _t25_map(dd, [line_], seed_passes=[line_], mapid=9962)
        if rows:
            navmap.write_tsv(mm.path(WATER_PASSES_FILE), ["t", "x", "y", "heading", "proven_yd", "src", "note"],
                             [[navmap.stamp(), "%.4f" % x_, "%.4f" % y_, "%.1f" % h_, "40.0", src_, "t38"]
                              for (x_, y_, h_, src_) in rows])
        if stall:
            mm.log_stall(stall[0], stall[1], stall[2], "exec:t38:1", "ground=VERIFIED")
            mm.built = False
            mm.ensure()
        ex = _Fake33(os.path.join(dd, "exec"), 9962, (55.0, 50.0), list(script))
        c_ = dict(cfg)
        c_.update({"leg_seed_yd": 400.0, "leg_max_yd": 400.0})
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (55.0, 50.0, 0.0)
        try:
            st_, inf_ = dv.go_to((140.0, 50.0), dv.new_budget(), "t38", final_walk=False)
        except HardStop as e:
            st_ = "hardstop:" + e.result      # the stall_now case: the fake back-off does not move (wedged)
        lens_ = [sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(w_, w_[1:])) for w_ in ex.walks]
        return mm, ex, dv, lp, st_, lens_
    TWO = [(62.0, 50.0, 0.0, "exec:20261121010000:9"), (62.1, 50.1, 5.0, "exec:20261121020000:10")]
    mW1, exW1, dvW1, lpW1, sW1, lW1 = drvW("wp1", TWO)
    rtW1 = [r_.get("src") for r_ in navmap.read_tsv(mW1.path("retract.tsv"))]
    check("38 WP1: a known place of two sessions 14 yd into the leg: the first leg cut at %.1f yd (place + 40), walked "
          "with the one-shot step (%s), its sources retracted (%s), %s, no waterahead, counted %s, logged (%s)" % (
              lW1[0] if lW1 else -1, exW1.befores[:2], rtW1, sW1, dvW1.stats.get("water_pass_advance"),
              "where a waterahead was walked on 2 times before (water_passes.tsv)" in logtext(lpW1)),
          lW1 and abs(lW1[0] - 54.0) < 0.6 and exW1.befores[0] == ["navset:waterallsegs:0"] and
          all(b_ == [] for b_ in exW1.befores[1:]) and
          rtW1 == ["exec:%s:1:%s" % (dvW1.session, st_) for st_ in ("out", "in", "mixed")] and sW1 == "arrived" and
          dvW1.stats.get("water_pass_advance") == 1 and "leg 1 passes the place 62.0000,50.0000 where a waterahead was "
          "walked on 2 times before (water_passes.tsv): the water test of ordinary segments is off for this leg of" in
          logtext(lpW1))
    mW2, exW2, dvW2, lpW2, sW2, lW2 = drvW("wp1_one", TWO[:1])
    mW3, exW3, dvW3, lpW3, sW3, lW3 = drvW("wp1_stall", TWO, stall=(65.0, 50.25, 80.0))
    mW4, exW4, dvW4, lpW4, sW4, lW4 = drvW("wp1_back", [(62.0, 50.0, 180.0, "exec:a:1"), (62.1, 50.0, 175.0,
                                                                                      "exec:b:2")])
    check("38 WP1: as today (no step, no cut) with one row (%s, %.0f yd), with a stall row in the travel direction on the "
          "stretch (%s, %.0f yd), with the place's heading 180 deg off (%s, %.0f yd)" % (
              exW2.befores[:1], lW2[0] if lW2 else -1, exW3.befores[:1], lW3[0] if lW3 else -1, exW4.befores[:1],
              lW4[0] if lW4 else -1),
          exW2.befores[:1] == [[]] and lW2[0] > 100.0 and exW3.befores[:1] == [[]] and lW3[0] > 100.0 and
          exW4.befores[:1] == [[]] and lW4[0] > 100.0 and not dvW2.stats.get("water_pass_advance") and
          not dvW3.stats.get("water_pass_advance") and not dvW4.stats.get("water_pass_advance"))

    def wa_at(x):
        def f(ex, rt):
            return "waterahead", x, 50.0, {"water_at_yd": "7.0", "dist_yd": "12.7", "mm_mode": "in"}
        return f

    def stall_now(ex, rt):
        return "stall", ex.x, ex.y, {"stall": "%.4f,%.4f,0.0" % (ex.x, ex.y), "contact": "block"}
    mW5, exW5, dvW5, lpW5, sW5, lW5 = drvW("wp1_write", [], script=[wa_at(62.0)])
    rW5 = navmap.read_tsv(mW5.path(WATER_PASSES_FILE))
    mW6, exW6, dvW6, lpW6, sW6, lW6 = drvW("wp1_nowrite", [], script=[wa_at(62.0), stall_now])
    mW7, exW7, dvW7, lpW7, sW7, lW7 = drvW("wp1_off", TWO, script=[wa_at(62.0)], over={"water_pass_known_min": 0})
    rW7 = navmap.read_tsv(mW7.path(WATER_PASSES_FILE))
    check("38 WP1: the row is written after the pass leg arrived (%d row(s): %s), not when the pass leg stalls at once "
          "(%d); water_pass_known_min 0: no advance (%s), no row written (%d rows, the 2 of the test)" % (
              len(rW5), [(r_.get("x"), r_.get("heading"), r_.get("src")) for r_ in rW5],
              len(navmap.read_tsv(mW6.path(WATER_PASSES_FILE))), exW7.befores[:1], len(rW7)),
          len(rW5) == 1 and abs(float(rW5[0]["x"]) - 62.0) < 1e-4 and abs(float(rW5[0]["heading"])) < 1.0 and
          rW5[0]["src"] == "exec:%s:1" % dvW5.session and not navmap.read_tsv(mW6.path(WATER_PASSES_FILE)) and
          exW7.befores[:1] == [[]] and len(rW7) == 2 and DEFAULT_CONFIG.get("water_pass_known_min") == 2)
    mW8, exW8, dvW8, lpW8, sW8, lW8 = drvW("wp1_still", TWO, script=[wa_at(66.0)])
    check("38 WP1: a leg walked in advance that still ends waterahead: handled as today (item E: %s), the place is not "
          "used again in this command (%s); %s" % (dvW8.stats.get("water_proven_pass"),
                                                   sorted(getattr(dvW8, "_wp_places_off", ())), sW8),
          exW8.befores[0] == ["navset:waterallsegs:0"] and sorted(getattr(dvW8, "_wp_places_off", ())) == [0] and
          dvW8.stats.get("water_pass_advance") == 1)

    # ---------------- PR1: the proven retry on a SEED-class segment ----------------
    def drvP(name, n_pass, over=None):
        dd = os.path.join(tmp, "r38_" + name)
        line_ = [(100.0, 100.0), (160.0, 100.0)]
        mm = _t25_map(dd, [line_] * n_pass, seed_passes=[line_], mapid=9963)

        def pl(start, goal, **kw):
            P_ = navmap.Plan()
            P_.ok = True
            P_.points = [{"x": start[0], "y": start[1], "mode": "walk", "flags": [], "tol": None},
                         {"x": 60.0, "y": 50.0, "mode": "run", "flags": [], "tol": None, "edges": ["f"]},
                         {"x": 70.0, "y": 50.0, "mode": "run", "flags": [], "tol": None, "edges": ["f"]}]
            P_.length = sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P_.points, P_.points[1:]))
            return P_
        mm.plan = pl
        mm.plan_approach = lambda start, goal, **kw: mm.plan(start, goal)

        def stall_seed(ex, rt):
            csvp = _t31_csv(os.path.join(dd, "st_%d.csv" % len(ex.walks)),
                            [(k * 100, 55.0 + 0.25 * k, 50.0, 7.0, 1 if k < 20 else 2) for k in range(29)])
            return "stall", 62.0, 50.0, {"csv": csvp, "stall": "62.0000,50.0000,0.0", "contact": "block"}
        ex = _Fake22(os.path.join(dd, "exec"), 9963, (55.0, 50.0), [stall_seed])
        c_ = dict(cfg)
        c_.update({"leg_seed_yd": 400.0, "leg_max_yd": 400.0})
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (55.0, 50.0, 0.0)
        try:
            st_, _i = dv.go_to((70.0, 50.0), dv.new_budget(), "t38", final_walk=False)
        except HardStop as e:
            st_ = "hardstop:" + e.result
        return mm, dv, logtext(lp), st_
    mP1, dvP1, lP1, sP1 = drvP("pr1_3", 3)
    check("38 PR1: a stall on a SEED-class segment with three proven passes: the proven retry (%s, logged %s), no stall "
          "row (%d), no closed place (%d); %s" % (
              dvP1.stats.get("proven_retry"), "on SEED ground where 3 earlier legs passed clean" in lP1,
              len(navmap.read_tsv(mP1.path("stalls.tsv"))), len(navmap.read_tsv(mP1.path("closed_places.tsv"))), sP1),
          dvP1.stats.get("proven_retry") == 1 and "on SEED ground where 3 earlier legs passed clean" in lP1 and
          not navmap.read_tsv(mP1.path("stalls.tsv")) and not navmap.read_tsv(mP1.path("closed_places.tsv")) and
          DEFAULT_CONFIG.get("proven_retry_seed") is True)
    mP2, dvP2, lP2, sP2 = drvP("pr1_2", 2)
    mP3, dvP3, lP3, sP3 = drvP("pr1_off", 3, over={"proven_retry_seed": False})
    check("38 PR1: two passes (%s, stall rows %d, logged %s) and proven_retry_seed false (%s, stall rows %d): today's "
          "handling" % (dvP2.stats.get("proven_retry"), len(navmap.read_tsv(mP2.path("stalls.tsv"))),
                        "on SEED ground: 2 earlier clean pass(es)" in lP2, dvP3.stats.get("proven_retry"),
                        len(navmap.read_tsv(mP3.path("stalls.tsv")))),
          not dvP2.stats.get("proven_retry") and len(navmap.read_tsv(mP2.path("stalls.tsv"))) >= 1 and
          "on SEED ground: 2 earlier clean pass(es)" in lP2 and not dvP3.stats.get("proven_retry") and
          len(navmap.read_tsv(mP3.path("stalls.tsv"))) >= 1)


def run_tests_39(check, tmp):
    """Round 39: (SJ5) the chain of slow jumps (SJ2 transitive, and plain jumps shortly after a slow one); (SJ6) a
    refused slow jump is not a failed hop (SJ4 only after a jump key tap; a refusal in the air is walked again; SJ1's
    run-local list only the slow points reached)."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    cfg["jump_slow_enabled"] = True
    cfg["jump_bend_yd"] = 1.5       # the live value (config.json): with it 64.0719,37.2120 is no bend jump of its own

    def logtext(lp):
        if not os.path.isfile(lp):
            return ""
        with open(lp, encoding="utf-8") as f:
            return f.read()

    SC = (17.7, 11.8)
    # route_043231_0007.txt of 04:32 (logs/nav2), copied in here: the planner's points with the flags as written
    ROUTE = [
        (64.6912, 37.4592, "walk", ""),
        (64.7268, 37.4184, "walk", "narrow stop"),
        (64.9016, 37.4901, "walk", "narrow"),
        (65.1792, 37.6040, "run", "narrow"),
        (65.3640, 37.8348, "run", "narrow stop"),
        (65.3576, 37.9268, "run", "narrow stop"),
        (65.3032, 37.8616, "run", "narrow stop"),
        (65.2496, 37.9284, "run", "narrow stop"),
        (65.1992, 38.4464, "run", "narrow stop"),
        (65.0100, 38.4944, "run", "narrow stop"),
        (64.8312, 38.3384, "run", "narrow"),
        (64.6645, 38.1011, "run", "jump"),
        (64.6513, 38.0822, "run", "jump"),
        (64.2497, 37.5105, "run", ""),
        (64.0864, 37.2432, "run", "narrow"),
        (64.0719, 37.2120, "run", "jump"),
        (63.9883, 37.0317, "run", "jump slow"),
        (63.9863, 37.0274, "run", "jump slow"),
        (63.9226, 36.8902, "run", ""),
        (63.8940, 36.7901, "run", "narrow"),
        (63.8919, 36.7313, "run", "narrow stop"),
        (63.8172, 36.6092, "run", "narrow"),
        (63.7895, 36.5919, "run", "jump slow"),
        (63.5140, 36.4200, "run", ""),
        (63.4467, 36.4141, "run", "narrow"),
        (63.3692, 36.4424, "run", "narrow stop"),
        (63.3031, 36.3034, "run", "narrow"),
        (63.2716, 36.1980, "run", "narrow"),
        (63.2320, 36.1172, "run", "narrow stop"),
        (63.4095, 36.6148, "run", "narrow"),
        (63.4792, 36.7088, "run", "narrow stop"),
        (63.4816, 36.7968, "run", "narrow stop"),
        (63.4372, 36.7024, "run", "narrow stop"),
        (63.3808, 36.7180, "run", "narrow stop"),
        (63.2996, 36.9892, "walk", "narrow stop"),
        (63.2545, 37.1788, "run", "narrow"),
        (63.2284, 37.3380, "walk", "narrow"),
    ]
    # walk2_514.csv of that leg (logs/nav2), its last 28 rows (from ms 11020): the plain jump tapped at ms 11836, the
    # rows after it in the air up to the slow point (idx 16), the leg ends there nojump reason=walkmode
    CSV_TAIL = [
        "11020,64.3652,37.6656,224.8,9.10,0x24007,0x04001,13,0.07,W,34",
        "11051,64.3528,37.6468,224.8,9.10,0x24007,0x04001,13,0.08,W,30",
        "11086,64.3404,37.6284,224.8,9.10,0x24007,0x04001,13,0.09,W,35",
        "11117,64.3280,37.6104,224.8,9.10,0x24007,0x04001,13,0.10,W,31",
        "11154,64.3156,37.5916,224.8,9.10,0x24007,0x04001,13,0.10,W,37",
        "11186,64.3032,37.5732,224.8,9.10,0x24007,0x04001,13,0.11,W,32",
        "11221,64.2912,37.5548,224.8,9.10,0x24007,0x04001,13,0.12,W,36",
        "11253,64.2784,37.5360,224.8,9.10,0x24007,0x04001,13,0.13,W,31",
        "11287,64.2660,37.5176,224.8,9.10,0x24007,0x04001,14,0.13,W,34",
        "11317,64.2540,37.4996,224.8,9.10,0x24007,0x04001,14,0.14,W,31",
        "11354,64.2412,37.4808,224.8,9.10,0x24007,0x04001,14,0.14,W,36",
        "11385,64.2292,37.4624,224.8,9.10,0x24007,0x04001,14,0.13,W,31",
        "11421,64.2168,37.4440,224.8,9.10,0x24007,0x04001,14,0.12,W,36",
        "11452,64.2040,37.4252,224.8,9.10,0x24007,0x04001,14,0.10,W,32",
        "11487,64.1920,37.4068,225.0,9.10,0x24007,0x04001,14,0.08,W,35",
        "11517,64.1800,37.3880,229.3,9.10,0x24007,0x04001,14,0.07,W,30",
        "11553,64.1688,37.3684,229.3,9.10,0x24007,0x04001,14,0.07,W,36",
        "11585,64.1572,37.3480,229.3,9.10,0x24007,0x04001,14,0.08,W,32",
        "11621,64.1460,37.3284,229.2,9.10,0x24007,0x04001,14,0.09,W,36",
        "11652,64.1336,37.3088,224.7,9.10,0x24007,0x04001,14,0.10,W,31",
        "11692,64.1216,37.2908,224.7,9.10,0x24007,0x04001,14,0.09,W+R,40",
        "11719,64.1092,37.2724,224.8,9.10,0x24007,0x04001,14,0.08,W,28",
        "11755,64.0972,37.2528,229.3,9.10,0x24007,0x04001,15,0.06,W,36",
        "11836,64.0644,37.1912,233.7,9.10,0x24207,0x04001,15,0.06,JW,80",
        "11888,64.0544,37.1704,233.7,9.10,0x24207,0x04001,16,0.03,W,53",
        "11971,64.0236,37.1076,233.7,9.10,0x24207,0x04001,16,0.03,W,82",
        "12020,64.0132,37.0860,233.7,9.10,0x24207,0x04001,16,0.00,W,49",
        "12052,64.0028,37.0652,233.7,9.10,0x24207,0x04001,16,0.00,W,32",
    ]

    def pts(spec, strip_slow=False):
        out = []
        for (x, y, md, fl) in spec:
            fl_ = [f_ for f_ in fl.split() if not (strip_slow and f_ == "slow")]
            out.append({"x": x, "y": y, "mode": md, "flags": fl_, "tol": None})
        return out

    def rmap(name):
        dd = os.path.join(tmp, "r39_" + name)
        mm = _t31_map(dd, [[(q[0], q[1]) for q in ROUTE]], scale=SC, mapid=9971)
        return mm, dd

    def drv(mm, dd, name, over=None, script=None, plan_slow=False, bend_stub=False):
        c_ = dict(cfg)
        c_.update(over or {})

        def pl(start, goal, **kw):
            P_ = navmap.Plan()
            P_.ok = True
            P_.points = pts(ROUTE, strip_slow=not plan_slow)
            P_.points[0]["x"], P_.points[0]["y"] = start[0], start[1]
            P_.length = sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P_.points, P_.points[1:]))
            return P_
        mm.plan = pl
        mm.plan_approach = lambda start, goal, **kw: mm.plan(start, goal)
        ex = _Fake29(os.path.join(dd, "exec_" + name), 9971, (ROUTE[0][0], ROUTE[0][1]), list(script or []))
        lp = os.path.join(dd, "drive_%s.log" % name)
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (ROUTE[0][0], ROUTE[0][1], 0.0)
        dv._run_speed = 9.1
        if bend_stub:
            # the route file's own flags stand (the 04:32 leg as it was written)
            def jbf(leg, label):
                dv._leg_slow_pts = [(q["x"], q["y"]) for q in leg if "slow" in (q.get("flags") or [])]
                dv._leg_unsafe_jump = None
                return leg, []
            dv.jump_bend_fix = jbf
        return dv, ex, lp

    def slow_set(o):
        return sorted((round(q["x"], 4), round(q["y"], 4)) for q in o if "slow" in q["flags"])

    # ---------------- SJ5 ----------------
    mS, dS = rmap("sj5")
    dvS, exS, lpS = drv(mS, dS, "sj5")
    oS, nS = dvS.jump_bend_fix(pts(ROUTE, strip_slow=True), "t39")
    also_ = [n_ for n_ in nS if "also slow" in n_]
    check("39 SJ5: the 04:32 route: slow points %s (64.0719,37.2120 too), %d 'also slow' notes (%s)" % (
        slow_set(oS), len(also_), [n_[:60] for n_ in also_]),
          slow_set(oS) == [(63.7895, 36.5919), (63.9863, 37.0274), (63.9883, 37.0317), (64.0719, 37.212)] and
          len(also_) == 3 and any("jump at 64.0719,37.2120: also slow: the slow jump at 63.9" in n_ for n_ in also_))
    dvS2, exS2, lpS2 = drv(mS, dS, "sj5x", over={"jump_slow_exclude": ["64.0719,37.2120"]})
    sS2, iS2 = dvS2.go_to((ROUTE[-1][0], ROUTE[-1][1]), dvS2.new_budget(), "t39", final_walk=False)
    check("39 SJ5: 64.0719,37.2120 in jump_slow_exclude: the whole chain refused, the target ends %s before anything "
          "is walked (%d walks): %s" % (sS2, len(exS2.walks), iS2[:150]),
          sS2 == "failed" and iS2.startswith("unsafe_jump: the jump at 63.7895,36.5919") and not exS2.walks and
          "64.0719,37.2120" in iS2)
    # a plain jump 2.5 yd after a slow one (beyond its twins): written slow too
    dvA, exA, lpA = drv(mS, dS, "after")
    AFT2 = [(60.0, 50.0, "run", ""), (60.6, 50.0, "run", "jump"), (60.7, 50.0, "run", ""), (60.74, 50.04, "run", ""),
            (60.78, 50.10, "run", "jump"), (60.95, 50.4, "run", ""), (61.05, 50.7, "run", "")]
    oA2, nA2 = dvA.jump_bend_fix(pts(AFT2), "t39")
    check("39 SJ5: a plain jump within jump_slow_after_yd (4.0) after a jump written slow is written slow too (%s, note %s)" % (
        slow_set(oA2), [n_[:70] for n_ in nA2 if "after the slow jump" in n_]),
          len(slow_set(oA2)) == 2 and any("lies" in n_ and "after the slow jump at 60.6000,50.0000" in n_ for n_ in nA2))

    # ---------------- SJ6 ----------------
    def real_csv(dd, name):
        pth = os.path.join(dd, name)
        with open(pth, "w", encoding="ascii", newline="\n") as f:
            f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
            for ln_ in CSV_TAIL:
                f.write(ln_ + "\n")
        return pth

    def nojump_air(dd):
        def f(ex, rt):
            return "nojump", 64.0028, 37.0652, {"csv": real_csv(dd, "walk2_514_%d.csv" % len(ex.walks)),
                                                "reason": "walkmode", "jump_point": "16", "walkmode": "run_assumed",
                                                "slowjumps": "0", "slowjump_failed": "1",
                                                "_land": (64.0010, 37.0620)}     # where it comes to stand
        return f
    mA6, dA6 = rmap("sj6a")
    dv6, ex6, lp6 = drv(mA6, dA6, "a", script=[nojump_air(dA6)], plan_slow=True, bend_stub=True)
    s6, i6 = dv6.go_to((ROUTE[-1][0], ROUTE[-1][1]), dv6.new_budget(), "t39", final_walk=False)
    w1 = ex6.walks[1] if len(ex6.walks) > 1 else []
    lt6 = logtext(lp6)
    check("39 SJ6 a: the real nojump of 04:32 (csv tail, route): refused in the air (%s), no slow_jump_off.tsv row (%d), "
          "no run-local entry (%s), the next route file starts at %s with the slow points still slow (%s); %s" % (
              "slow jump at 63.9883,37.0317 refused in the air (a jump before it was still flying): walked again from "
              "here" in lt6, len(navmap.read_tsv(mA6.path(SLOW_JUMP_OFF_FILE))), getattr(dv6, "_slow_jump_local_off",
                                                                                          None),
              (w1[0]["x"], w1[0]["y"]) if w1 else None, slow_set(w1)[:3], s6),
          "slow jump at 63.9883,37.0317 refused in the air (a jump before it was still flying): walked again from "
          "here" in lt6 and not navmap.read_tsv(mA6.path(SLOW_JUMP_OFF_FILE)) and
          not getattr(dv6, "_slow_jump_local_off", None) and w1 and abs(w1[0]["x"] - 64.0010) < 1e-6 and
          abs(w1[0]["y"] - 37.0620) < 1e-6 and (63.9883, 37.0317) in slow_set(w1) and (63.7895, 36.5919) in slow_set(w1)
          and s6 == "arrived" and dv6.stats.get("slow_jump_air_refused") == 1 and not dv6.stats.get("slow_jump_not_over"))
    # (e) the second refusal in the air at the same point in one command: SJ1, the list only the points reached
    mE6, dE6 = rmap("sj6e")
    dvE, exE, lpE = drv(mE6, dE6, "e", script=[nojump_air(dE6), nojump_air(dE6)], plan_slow=True, bend_stub=True)
    sE, iE = dvE.go_to((ROUTE[-1][0], ROUTE[-1][1]), dvE.new_budget(), "t39", final_walk=False)
    locE = sorted((round(x_, 4), round(y_, 4)) for (x_, y_, _l) in (getattr(dvE, "_slow_jump_local_off", None) or []))
    check("39 SJ6 e: a second refusal in the air at the same point: SJ1 (local list %s: the points reached, not "
          "63.7895,36.5919), no slow_jump_off.tsv row (%d); %s" % (
              locE, len(navmap.read_tsv(mE6.path(SLOW_JUMP_OFF_FILE))), sE),
          dvE.stats.get("slow_jump_air_refused") == 1 and locE == [(63.9863, 37.0274), (63.9883, 37.0317)] and
          not navmap.read_tsv(mE6.path(SLOW_JUMP_OFF_FILE)))

    # (b) / (c): a stall 0.6 yd after a slow point, with and without a jump key row (scale 2)
    c60, s60 = 0.5, 0.8660254
    BEND = [(100.0, 100.0, ""), (113.7, 100.0, "jump"), (118.0, 100.0, ""), (118.0 + 8 * c60, 100.0 + 8 * s60, ""),
            (118.0 + 16 * c60, 100.0 + 16 * s60, "")]

    def bmap(name, with_j):
        dd = os.path.join(tmp, "r39_" + name)
        line_ = [(x, y) for (x, y, _f) in BEND]
        mm = _t25_map(dd, [line_], seed_passes=[line_], mapid=9972)

        def pl(start, goal, **kw):
            P_ = navmap.Plan()
            P_.ok = True
            P_.points = [{"x": x / 2.0, "y": y / 2.0, "mode": "run", "flags": fl.split() if fl else [], "tol": None}
                         for (x, y, fl) in BEND]
            P_.points[0]["x"], P_.points[0]["y"] = start[0], start[1]
            P_.length = sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P_.points, P_.points[1:]))
            return P_
        mm.plan = pl
        mm.plan_approach = lambda start, goal, **kw: mm.plan(start, goal)

        def st(ex, rt):
            rows_ = [(k_ * 100, 50.0 + 0.3 * k_, 50.0, 9.1, 1, "W") for k_ in range(22)]
            rows_.append((2200, 56.65, 50.0, 2.5, 1, "JW" if with_j else "W"))
            rows_.append((2300, 57.15, 50.0, 0.0, 2, "W"))
            csvp = _t31_csv(os.path.join(dd, "st_%d.csv" % len(ex.walks)), rows_)
            return "stall", 57.15, 50.0, {"csv": csvp, "stall": "57.1500,50.0000,0.0", "contact": "slide"}
        ex = _Fake22(os.path.join(dd, "exec"), 9972, (50.0, 50.0), [st])
        c_ = dict(cfg)
        c_.update({"leg_seed_yd": 400.0, "leg_max_yd": 400.0})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (50.0, 50.0, 0.0)
        dv.flight_ground_why = lambda a, b: None
        dv._run_speed = 9.1
        try:
            sx_, _i = dv.go_to(((118.0 + 16 * c60) / 2.0, (100.0 + 16 * s60) / 2.0), dv.new_budget(), "t39",
                               final_walk=False)
        except HardStop as e:
            sx_ = "hardstop:" + e.result
        return mm, dv, sx_
    mB, dvB, sB = bmap("sj6b", True)
    mC, dvC, sC = bmap("sj6c", False)
    check("39 SJ6 b/c: a stall 0.6 yd after a slow point with a jump key row: SJ4 (not over %s, slow_jump_off rows %d, "
          "stall rows %d); without one: an ordinary stall (not over %s, slow_jump_off rows %d, stall rows %d)" % (
              dvB.stats.get("slow_jump_not_over"), len(navmap.read_tsv(mB.path(SLOW_JUMP_OFF_FILE))),
              len(navmap.read_tsv(mB.path("stalls.tsv"))), dvC.stats.get("slow_jump_not_over"),
              len(navmap.read_tsv(mC.path(SLOW_JUMP_OFF_FILE))), len(navmap.read_tsv(mC.path("stalls.tsv")))),
          dvB.stats.get("slow_jump_not_over") == 1 and len(navmap.read_tsv(mB.path(SLOW_JUMP_OFF_FILE))) == 1 and
          not navmap.read_tsv(mB.path("stalls.tsv")) and not dvC.stats.get("slow_jump_not_over") and
          not navmap.read_tsv(mC.path(SLOW_JUMP_OFF_FILE)) and len(navmap.read_tsv(mC.path("stalls.tsv"))) >= 1)
    # (d) nojump reason=walkmode on the ground with slowjump_failed=1: SJ1, only the slow points up to the end position
    TWO = [(100.0, 100.0, ""), (113.7, 100.0, "jump slow"), (118.0, 100.0, ""), (130.0, 100.0, ""),
           (140.0, 100.0, "jump slow"), (150.0, 100.0, "")]
    wlegD = [{"x": x / 2.0, "y": y / 2.0, "mode": "run", "flags": fl.split() if fl else [], "tol": None}
             for (x, y, fl) in TWO]
    dD = os.path.join(tmp, "r39_sj6d")
    mD = _t31_map(dD, [[(50.0, 50.0), (75.0, 50.0)]], mapid=9973)
    dvD = Driver(mD, _Fake16(os.path.join(dD, "exec"), 9973, (50.0, 50.0), []),
                 Log(os.path.join(dD, "drive.log"), echo=False), dict(cfg), dD)
    dvD.leg_no = 1
    dvD.pos = (56.6, 50.0, 0.0)
    dvD.note_slow_jumps({"result": "nojump", "reason": "walkmode", "slowjump_failed": "1", "slowjumps": "0",
                         "pos": "56.6000,50.0000"}, "nojump", [(56.85, 50.0), (70.0, 50.0)], "t39", wlegD)
    locD = sorted((x_, y_) for (x_, y_, _l) in (getattr(dvD, "_slow_jump_local_off", None) or []))
    check("39 SJ6 d: nojump on the ground with slowjump_failed=1: SJ1, the local list only the point reached (%s)" % (
        locD,), locD == [(56.85, 50.0)])


    # ---------------- SJ7: two slow groups a few yards apart, joined by walk segments ----------------
    # route_051440_0016.txt of lap 14 leg 16 (logs/nav2), copied in here with its flags as written.
    # The encoding relies on the executor of round 21 (wowhelper/dev_x21/WowHelperNav.cs):
    #   2746-2747  on landing: a slow twin still ahead -> slState 2, else slState 0 (the stretch ends)
    #   2761-2762  segment rule: "bool slowWalk = slState >= 1 && slState <= 3; if (c.ModeRun != (run && !slowWalk) ...)
    #              TapToggle" - with the next segment walk (B.Run false) no toggle back to run
    #   2671-2683  the next slow point starts its stretch: NavSlowJumpStart (6097-6101) returns 3 for a verified walk
    #              mode -> "else slState = 2; // walk mode verified already" (no slow-down tap)
    #   2722, 2728 slowed = slPt && slState == 2; NavSlowJumpGate (6115) lets a slowed hop go in verified walk mode
    ROUTE7 = [
        (67.6480, 36.1756, "walk", ""),
        (67.6116, 36.2955, "run", "jump"),
        (67.5543, 36.4841, "run", ""),
        (67.4440, 36.8476, "run", ""),
        (67.1362, 37.2575, "run", "narrow"),
        (66.9832, 37.4260, "run", "narrow"),
        (66.9155, 37.4604, "run", "narrow"),
        (66.7318, 37.6112, "run", "narrow"),
        (66.6110, 37.7000, "run", "narrow"),
        (66.4792, 37.8036, "run", "narrow"),
        (66.4106, 37.8294, "run", "narrow"),
        (66.2999, 37.9139, "run", "jump slow"),
        (66.1748, 38.0092, "run", ""),
        (66.0652, 38.2812, "run", "narrow"),
        (65.6020, 38.6126, "run", "narrow"),
        (65.3148, 38.8000, "run", "narrow stop"),
        (65.1647, 38.7474, "run", "narrow"),
        (64.9972, 38.5543, "run", "narrow"),
        (64.7596, 38.2455, "run", "narrow"),
        (64.6625, 38.1048, "run", "jump"),
        (64.6493, 38.0856, "run", "jump"),
        (64.2218, 37.4663, "run", ""),
        (64.0864, 37.2432, "run", "narrow"),
        (64.0718, 37.2144, "run", "jump slow"),
        (63.9832, 37.0400, "run", "jump slow"),
        (63.9799, 37.0336, "run", "jump slow"),
        (63.8988, 36.8740, "run", "stop"),
        (63.9016, 36.8400, "run", "narrow"),
        (63.8882, 36.7932, "run", "narrow"),
        (63.8919, 36.7313, "run", "narrow"),
        (63.7857, 36.6106, "run", "jump slow"),
        (63.7832, 36.6077, "run", "jump slow"),
        (63.7004, 36.5136, "run", ""),
        (63.5140, 36.4012, "run", "narrow stop"),
        (63.2777, 36.0436, "run", "narrow"),
        (63.1903, 35.8826, "run", "narrow"),
        (63.0358, 35.3891, "run", "narrow"),
        (62.8304, 34.9824, "run", "narrow"),
        (62.7863, 34.9005, "run", "narrow"),
        (62.7239, 34.7123, "run", "narrow"),
        (62.6242, 34.3208, "run", "narrow"),
        (62.5352, 34.0644, "run", "narrow"),
        (62.4968, 33.9920, "run", "narrow"),
        (62.3444, 33.5214, "run", "narrow"),
        (62.2580, 33.0980, "run", "narrow"),
        (62.1656, 32.5947, "run", "narrow"),
        (62.1210, 32.2850, "run", "narrow"),
        (62.1452, 32.1828, "run", "narrow"),
        (62.2080, 31.7788, "run", "narrow"),
        (62.1688, 31.5792, "run", "narrow"),
        (62.1424, 31.4892, "run", "narrow stop"),
        (62.3008, 30.8524, "run", "narrow"),
        (62.2604, 30.5476, "walk", "narrow"),
    ]
    dS7 = os.path.join(tmp, "r39_sj7")
    mS7 = _t31_map(dS7, [[(q[0], q[1]) for q in ROUTE7]], scale=SC, mapid=9976)
    dv7 = Driver(mS7, _Fake16(os.path.join(dS7, "exec"), 9976, (ROUTE7[0][0], ROUTE7[0][1]), []),
                 Log(os.path.join(dS7, "drive.log"), echo=False), dict(cfg), dS7)
    n7 = []
    o7 = dv7.join_slow_groups(pts(ROUTE7), n7)
    mode_of = dict(((round(q["x"], 4), round(q["y"], 4)), q["mode"]) for q in o7)
    changed7 = [(round(a["x"], 4), round(a["y"], 4)) for a, b in zip(o7, pts(ROUTE7)) if a["mode"] != b["mode"]]
    check("39 SJ7: the lap 14 route: the stretch after 64.0718,37.2144 up to the next slow group written walk (changed "
          "%s), the group after it (6.5 yd on) not joined (63.7857,36.6106 %s), one note (%s); the planned points "
          "untouched (%s)" % (changed7, mode_of.get((63.7857, 36.6106)), n7[:1],
                               [q[2] for q in ROUTE7 if q[0] == 63.9832]),
          changed7 == [(63.9832, 37.04)] and mode_of.get((63.9799, 37.0336)) == "run" and
          mode_of.get((63.7857, 36.6106)) == "run" and len(n7) == 1 and
          "slow jumps at 64.0718,37.2144 and 63.9832,37.0400 (2.6 yd apart): the stretch between them written walk" in
          n7[0] and [q[2] for q in ROUTE7 if q[0] == 63.9832] == ["run"] and DEFAULT_CONFIG.get("jump_slow_join_yd") == 6.0)
    c7 = dict(cfg)
    c7["jump_slow_join_yd"] = 0
    dv7b = Driver(mS7, _Fake16(os.path.join(dS7, "exec_b"), 9976, (ROUTE7[0][0], ROUTE7[0][1]), []),
                  Log(os.path.join(dS7, "drive_b.log"), echo=False), c7, dS7)
    n7b = []
    o7b = dv7b.join_slow_groups(pts(ROUTE7), n7b)
    c7c = dict(cfg)
    c7c["jump_slow_join_yd"] = 7.0
    dv7c = Driver(mS7, _Fake16(os.path.join(dS7, "exec_c"), 9976, (ROUTE7[0][0], ROUTE7[0][1]), []),
                  Log(os.path.join(dS7, "drive_c.log"), echo=False), c7c, dS7)
    n7c = []
    o7c = dv7c.join_slow_groups(pts(ROUTE7), n7c)
    ch7c = [(round(a["x"], 4), round(a["y"], 4)) for a, b in zip(o7c, pts(ROUTE7)) if a["mode"] != b["mode"]]
    check("39 SJ7: jump_slow_join_yd 0: nothing changed (%d notes); 7.0: the second gap (6.5 yd) joined too, every "
          "point after the twin up to 63.7857,36.6106 walk (%d points changed, %d notes)" % (len(n7b), len(ch7c),
                                                                                         len(n7c)),
          [q["mode"] for q in o7b] == [q["mode"] for q in pts(ROUTE7)] and not n7b and len(n7c) == 2 and
          (63.7857, 36.6106) in ch7c and (63.8988, 36.874) in ch7c and (63.7832, 36.6077) not in ch7c)
    # through jump_bend_fix (the planned points without slow flags, the live jump_bend_yd 1.5, 9.1 yd/s): the route
    # file joins
    dv7._run_speed = 9.1
    o7d, n7d = dv7.jump_bend_fix(pts(ROUTE7, strip_slow=True), "t39")
    sl7d = [(round(q["x"], 4), round(q["y"], 4)) for q in o7d if "slow" in q["flags"]]
    wk7d = [(round(q["x"], 4), round(q["y"], 4)) for q in o7d if q["mode"] == "walk"]
    check("39 SJ7: through jump_bend_fix: slow points %s, walk points of the route file %s" % (sl7d, wk7d),
          (64.0718, 37.2144) in sl7d and (63.9832, 37.04) in sl7d and (63.9832, 37.04) in wk7d and
          any("the stretch between them written walk" in n_ for n_ in n7d))
    # ---------------- JO2: JO1's flight test looks at the landing and at earlier run-pace jumps ----------------
    # the 03:35 shop route with its first jump point only (scale 17.7 x 11.8), the point in jump_slow_exclude, slow
    # jumps off: the run-pace landing lies 4.1 yd off the route
    RJ = [(63.7472, 68.8928, "walk", ""), (63.8939, 68.7305, "run", "jump"), (63.9291, 68.6916, "run", ""),
          (63.9635, 68.6535, "run", ""), (64.0108, 68.6012, "run", "stop"), (64.0176, 68.6024, "walk", "narrow")]

    def jo2(name, walked_landing=False, rows=None):
        dd = os.path.join(tmp, "r39_" + name)
        mm = _t31_map(dd, [[(q[0], q[1]) for q in RJ]], scale=SC, mapid=9974)
        ax, ay = mm.to_yd(RJ[0][0], RJ[0][1])
        jx, jy = mm.to_yd(RJ[1][0], RJ[1][1])
        L = math.hypot(jx - ax, jy - ay)
        ux, uy = (jx - ax) / L, (jy - ay) / L
        sfl = 9.1 * 0.8 - 0.5
        fx, fy = jx + sfl * ux, jy + sfl * uy
        hj = math.degrees(math.atan2(uy, ux)) % 360.0
        if walked_landing:
            # the executor's own clean track through the landing and from it to the nearest route point
            rp = min([mm.to_yd(q[0], q[1]) for q in RJ[2:]], key=lambda q: math.hypot(q[0] - fx, q[1] - fy))
            pl_ = [(fx - 2.0 * ux, fy - 2.0 * uy), (fx, fy), rp, (rp[0] + (rp[0] - fx) * 0.3, rp[1] + (rp[1] - fy) * 0.3)]
            wr = []
            t_ = 1000.0
            for a_, b_ in zip(pl_, pl_[1:]):
                n_ = max(1, int(math.hypot(b_[0] - a_[0], b_[1] - a_[1]) / 0.35))
                for k_ in range(n_):
                    t_ += 0.05
                    x_, y_ = mm.to_pct(a_[0] + (b_[0] - a_[0]) * k_ / n_, a_[1] + (b_[1] - a_[1]) * k_ / n_)
                    wr.append(["exec:t39:0:0", "%.3f" % t_, "%.4f" % x_, "%.4f" % y_, "exec", "0x20007"])
            navmap.write_tsv(mm.path("walked.tsv"), ["seg", "t", "x", "y", "src", "flags"], wr)
            mm.built = False
            mm.ensure()
        if rows:
            navmap.write_tsv(mm.path("jumps.tsv"), ["t", "x", "y", "heading", "state", "src", "note"],
                             [["1000.000", "63.8939", "68.7305", "%.1f" % hj, "ok", "exec:t39:1", note_]
                              for note_ in rows])
        c_ = dict(cfg)
        c_.update({"jump_slow_exclude": ["63.8939,68.7305"], "jump_slow_enabled": False, "jump_bend_yd": 1.0})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, _Fake16(os.path.join(dd, "exec"), 9974, (RJ[0][0], RJ[0][1]), []), Log(lp, echo=False), c_, dd)
        dv._run_speed = 9.1
        o_, n_ = dv.jump_bend_fix(pts(RJ), "t39")
        return dv, n_, logtext(lp), mm.to_pct(fx, fy)
    dvJa, nJa, lJa, Fa = jo2("jo2_walked", walked_landing=True)
    dvJu, nJu, lJu, Fu = jo2("jo2_unwalked")
    check("39 JO2 a: the point in jump_slow_exclude, landing (%.4f,%.4f) 4.1 yd off the route on walked ground: left as "
          "planned (unsafe %s, test a logged %s); on unwalked ground: unsafe as today (%s)" % (
              Fa[0], Fa[1], getattr(dvJa, "_leg_unsafe_jump", None), "(test a;" in lJa,
              (getattr(dvJu, "_leg_unsafe_jump", None) or {}).get("why")),
          getattr(dvJa, "_leg_unsafe_jump", None) is None and "(test a;" in lJa and
          any("left as planned" in n_ for n_ in nJa) and getattr(dvJu, "_leg_unsafe_jump", None) is not None and
          DEFAULT_CONFIG.get("jump_land_yd") == 1.0)
    dvJb, nJb, lJb, _F = jo2("jo2_runrow", rows=["jumps=1 result=arrived attempt=replay pace=run"])
    dvJs, nJs, lJs, _F = jo2("jo2_slowrow", rows=["jumps=1 result=arrived attempt=replay pace=slow",
                                                 "jumps=1 result=arrived attempt=replay"])
    check("39 JO2 b: an ok row with pace=run and an unwalked landing: left as planned (unsafe %s, test b logged %s); "
          "only pace=slow / untagged rows: unsafe (%s)" % (
              getattr(dvJb, "_leg_unsafe_jump", None), "test b)" in lJb, getattr(dvJs, "_leg_unsafe_jump", None) is not
              None),
          getattr(dvJb, "_leg_unsafe_jump", None) is None and "test b)" in lJb and
          getattr(dvJs, "_leg_unsafe_jump", None) is not None)
    # evaluate_jumps writes the pace: a straight run-pace jump that arrived -> a pace=run ok row
    dP = os.path.join(tmp, "r39_jo2_pace")
    mP = _t31_map(dP, [[(60.0, 50.0), (70.0, 50.0)]], mapid=9975)
    SP = [(60.0, 50.0, "run", ""), (62.0, 50.0, "run", "jump"), (66.0, 50.0, "run", "")]

    def plP(start, goal, **kw):
        P_ = navmap.Plan()
        P_.ok = True
        P_.points = pts(SP)
        P_.points[0]["x"], P_.points[0]["y"] = start[0], start[1]
        P_.length = sum(mP.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P_.points, P_.points[1:]))
        return P_
    mP.plan = plP
    mP.plan_approach = lambda start, goal, **kw: mP.plan(start, goal)
    dvP = Driver(mP, _Fake16(os.path.join(dP, "exec"), 9975, (60.0, 50.0), []),
                 Log(os.path.join(dP, "drive.log"), echo=False), dict(cfg), dP)
    dvP.pos = (60.0, 50.0, 0.0)
    sP, _iP = dvP.go_to((66.0, 50.0), dvP.new_budget(), "t39", final_walk=False)
    jrP = navmap.read_tsv(mP.path("jumps.tsv"))
    check("39 JO2: an arrived leg with a run-pace jump writes its ok row with pace=run (%s); %s" % (
        [r_.get("note") for r_ in jrP], sP),
          sP == "arrived" and len(jrP) == 1 and jrP[0]["state"] == "ok" and "pace=run" in jrP[0]["note"] and
          dvP.jump_run_ok(62.0, 50.0, 0.0))


def _t41_rows(seed):
    """Round 41: synthetic observation rows (scale-2 map, yards = 2 x map percent) from a seeded random generator:
    (void rows, mmwater rows, open rows) as lists of row lists in file order, sources of 12 legs
    (exec:<14 digits>:<leg>) with in / out / mixed suffixes for void / mmwater, close and far water on the same cells, vetoes and re-opening in
    open (W / X / E rows, ground seen from nearer and farther than OPEN_NEAR_MIN_YD and without a distance), up to 6
    sources on one cell, clearances with ties within 1 yd."""
    import random
    rnd = random.Random(seed)
    void, mm, op = [], [], []
    t = 1000.0
    cells = [(50.0 + i * 0.5, 50.0 + j * 0.5) for i in range(12) for j in range(10)]
    for leg in range(12):
        sess = "exec:%014d:%d" % (41000000000000 + (leg // 4) * 1000000, leg)
        st = rnd.choice(("in", "out", "mixed"))
        for _k in range(rnd.randint(10, 40)):
            t += 0.01
            x, y = rnd.choice(cells)
            void.append(["%.3f" % t, "%.4f" % x, "%.4f" % y, "0.60", "%s:%s" % (sess, st)])
        for _k in range(rnd.randint(10, 40)):
            t += 0.01
            x, y = rnd.choice(cells)
            x += rnd.choice((0.0, 0.25))        # another point of the same cell: other 4-cell squares too
            sn = rnd.choice(("", "3.0", "24.9", "25.0", "25.1", "40.0"))
            mm.append(["%.3f" % t, "%.4f" % x, "%.4f" % y, sn, "%s:%s" % (sess, st)])
        for _k in range(rnd.randint(20, 60)):
            t += 0.01
            x, y = rnd.choice(cells[:40])
            cls = rnd.choice(("G", "G", "G", "G", "W", "X", "E"))
            cl = rnd.choice(("", "0.5", "1.3", "1.5", "2.0", "3.0"))
            sn = rnd.choice(("", "2.0", "6.9", "7.0", "8.0", "8.5", "20.0", "35.0", "36.0"))
            src = rnd.choice((sess, sess, "edge:41:%d" % leg, "look:%d" % rnd.randint(0, 3), ""))
            op.append(["%.3f" % t, "%.4f" % x, "%.4f" % y, cls, cl if cls == "G" else "", sn, src])
    return void, mm, op


T41_HDR = {"void.tsv": ["t", "x", "y", "r_yd", "src"], "mmwater.tsv": ["t", "x", "y", "seen_yd", "src"],
           "open.tsv": ["t", "x", "y", "cls", "clear_yd", "seen_yd", "src"]}


def _t41_inputs(m):
    """Round 41: the fold inputs of the three logs of map m (the comparable form of navmap._compact_inputs)."""
    ret = set(r.get("src", "") for r in navmap.read_tsv(m.path("retract.tsv")))
    out = {}
    for name, fold, init in (("void.tsv", m._fold_void, dict), ("mmwater.tsv", m._fold_mmwater, dict),
                             ("open.tsv", m._fold_open, lambda: ({}, set()))):
        st = m._fold_stream(m.path(name), init, fold)[0] if os.path.exists(m.path(name)) else init()
        out[name] = m._compact_inputs(name, st, ret, lambda s: False)
    return out


def _t41_products(m):
    """Round 41: the build products that read the three logs (after m.ensure())."""
    import copy
    m.built = False
    m.ensure()
    return dict((k, copy.copy(m.__dict__.get(k))) for k in ("void", "mm_far", "water_src", "open", "open_seen",
                                                            "seed_suspect", "cls"))


def run_tests_41(check, tmp):
    # These compaction fixtures use private map data. Keep their busy guard
    # independent of a real executor or barwatch in the same Windows session.
    from unittest.mock import patch
    with patch.object(navmap, "driver_mutex_exists", return_value=False):
        _run_compaction_fixtures_41(check, tmp)


def _run_compaction_fixtures_41(check, tmp):
    """Round 41: navmap compact - void.tsv / mmwater.tsv / open.tsv rewritten into the smallest logs that fold to the
    same state; later rows and later retractions give the same build inputs; a second run changes nothing; a mismatch
    replaces nothing; the old build cache is not trusted for the rewritten logs. Stage B: _t41_stage_b."""
    import shutil
    passes = [[(98.0, 100.0 + dy), (122.0, 100.0 + dy)] for dy in (0.0, 0.5)]
    stable0 = navmap.COMPACT_STABLE_S
    navmap.COMPACT_STABLE_S = 0.0
    msgs = []

    def say(s):
        msgs.append(s)
    try:
        def twin(name, seed):
            """Two maps with the same synthetic logs (one gets compacted, one stays as it is)."""
            mm_ = []
            for k in ("a", "b"):
                m_ = _t25_map(os.path.join(tmp, "r41_%s_%s" % (name, k)), passes)
                v, w, o = _t41_rows(seed)
                for fn, rows in (("void.tsv", v), ("mmwater.tsv", w), ("open.tsv", o)):
                    navmap.write_tsv(m_.path(fn), T41_HDR[fn], rows)
                navmap.write_tsv(m_.path("retract.tsv"), ["t", "src", "reason"],
                                 [["1000.0", v[0][4], "t41: an old retraction"], ["1000.0", w[-1][4], "t41"]])
                m_.built = False
                mm_.append(m_)
            return mm_
        # ---------------- the compaction folds to the same state ----------------
        ok_all, rows_all, detail = True, [], []
        for seed in range(6):
            ma, mb = twin("s%d" % seed, seed)
            pa0 = _t41_products(ma)
            pb0 = _t41_products(mb)
            ia0 = _t41_inputs(ma)
            n0 = sum(len(navmap.read_tsv(ma.path(fn))) for fn in T41_HDR)
            rc = ma.compact_logs(quiet_s=0, out=say)
            n1 = sum(len(navmap.read_tsv(ma.path(fn))) for fn in T41_HDR)
            ia1 = _t41_inputs(ma)
            pa1 = _t41_products(ma)
            same_in = all(ma._compact_inputs_equal(fn, ia0[fn], ia1[fn]) == "" for fn in T41_HDR)
            same_pr = pa1 == pa0 == pb0
            # later rows (a new leg, with vetoes and close water) and a retraction of the newest source, on both maps
            v2, w2, o2 = _t41_rows(100 + seed)
            for m_ in (ma, mb):
                for fn, rows in (("void.tsv", v2[:30]), ("mmwater.tsv", w2[:30]), ("open.tsv", o2[:60])):
                    navmap.append_tsv(m_.path(fn), T41_HDR[fn], [[r_[0], r_[1], r_[2]] + r_[3:-1] +
                                                                  ["exec:49990000:%d:%s" % (seed, "out")
                                                                   if fn != "open.tsv" else r_[-1]] for r_ in rows])
                navmap.append_tsv(m_.path("retract.tsv"), ["t", "src", "reason"],
                                  [["2000.0", "exec:49990000:%d:out" % seed, "t41: the newest leg retracted"]])
            ia2, ib2 = _t41_inputs(ma), _t41_inputs(mb)
            same_later = all(ma._compact_inputs_equal(fn, ia2[fn], ib2[fn]) == "" for fn in T41_HDR)
            same_later_pr = _t41_products(ma) == _t41_products(mb)
            ok = rc == 0 and n1 < n0 and same_in and same_pr and same_later and same_later_pr
            ok_all = ok_all and ok
            rows_all.append((n0, n1))
            if not ok:
                detail.append((seed, rc, same_in, same_pr, same_later, same_later_pr))
        check("41: six random logs (retracted sources, close and far water, vetoes and re-opening, up to 6 sources "
              "on a cell): compacted (rows %s), the fold inputs and the build products equal the uncompacted twin's; "
              "rows and a retraction of the newest source appended to both afterwards: equal again (%s)" % (
                  rows_all, detail or "all equal"), ok_all)
        # ---------------- the open cap: more sources than COMPACT_OPEN_KEEP_SRC, then later rows ----------------
        mc, md = twin("cap", 7)
        for m_ in (mc, md):
            navmap.write_tsv(m_.path("open.tsv"), T41_HDR["open.tsv"],
                             [["1000.%03d" % k, "60.0000", "60.0000", "G", "", "10.0", "exec:4111:%d" % k]
                              for k in range(6)] +
                             [["1001.000", "60.5000", "60.0000", "G", "2.0", "", "exec:4111:0"],
                              ["1001.100", "61.0000", "60.0000", "W", "", "3.0", "look:1"],
                              ["1001.200", "61.0000", "60.0000", "G", "1.0", "8.0", "exec:4111:1"],
                              ["1001.300", "61.0000", "60.0000", "G", "0.5", "6.0", "exec:4111:2"]])
        mc.compact_logs(quiet_s=0, out=say)
        o_rows = navmap.read_tsv(mc.path("open.tsv"))
        for m_, srcs in ((mc, ("exec:4111:0", "exec:4111:9")), (md, ("exec:4111:0", "exec:4111:9"))):
            navmap.append_tsv(m_.path("open.tsv"), T41_HDR["open.tsv"],
                              [["1002.000", "60.5000", "60.0000", "G", "1.5", "4.0", srcs[0]],
                               ["1002.100", "61.0000", "60.0000", "G", "", "", srcs[1]],
                               ["1002.200", "60.0000", "60.0000", "X", "", "", "edge:41:9"],
                               ["1002.300", "60.0000", "60.0000", "G", "", "8.0", srcs[1]]])
        ic, id_ = _t41_inputs(mc), _t41_inputs(md)
        check("41: open: a cell with 6 sources keeps %d rows (cap %d), a vetoed cell re-opened from 8 yd keeps its "
              "veto row; the same later rows (a source already there, a new one, a veto, a re-opening) on both: equal "
              "inputs (%s), equal OPEN (%s)" % (
                  sum(1 for r_ in o_rows if r_["x"] == "60.0000" and r_["y"] == "60.0000"),
                  navmap.COMPACT_OPEN_KEEP_SRC,
                  mc._compact_inputs_equal("open.tsv", ic["open.tsv"], id_["open.tsv"]) or "same",
                  _t41_products(mc)["open"] == _t41_products(md)["open"]),
              sum(1 for r_ in o_rows if r_["x"] == "60.0000" and r_["y"] == "60.0000") == navmap.COMPACT_OPEN_KEEP_SRC
              and mc._compact_inputs_equal("open.tsv", ic["open.tsv"], id_["open.tsv"]) == "" and
              _t41_products(mc)["open"] == _t41_products(md)["open"])
        # ---------------- a second run changes nothing ----------------
        me, _mf = twin("again", 8)
        me.compact_logs(quiet_s=0, out=say)
        b1 = dict((fn, open(me.path(fn), "rb").read()) for fn in T41_HDR)
        del msgs[:]
        rc2 = me.compact_logs(quiet_s=0, out=say)
        b2 = dict((fn, open(me.path(fn), "rb").read()) for fn in T41_HDR)
        check("41: a second run on compacted logs: exit %d, '%s', the files byte-identical (%s), no backup folder for "
              "it, no .tmp left" % (rc2, msgs[-1][:60] if msgs else "", b1 == b2),
              rc2 == 0 and b1 == b2 and any("nothing to do" in s for s in msgs) and
              len([d_ for d_ in os.listdir(me.dir) if d_.startswith("compact_backup_")]) == 1 and
              not [d_ for d_ in os.listdir(me.dir) if d_.endswith(".tmp")])
        # ---------------- a mismatch replaces nothing ----------------
        mg, _mh = twin("bad", 9)
        g0 = dict((fn, open(mg.path(fn), "rb").read()) for fn in T41_HDR)
        orig_one = mg._compact_one

        def broken(name, retracted, kept, tag):
            r_ = orig_one(name, retracted, kept, tag)
            if name == "open.tsv":
                with open(mg.path(name) + ".tmp", "rb") as f:
                    lines_ = f.read().split(b"\n")
                with open(mg.path(name) + ".tmp", "wb") as f:
                    f.write(b"\n".join(lines_[:1] + lines_[2:]))       # the first data row lost
            return r_
        mg._compact_one = broken
        del msgs[:]
        rc3 = mg.compact_logs(quiet_s=0, out=say)
        del mg._compact_one
        g1 = dict((fn, open(mg.path(fn), "rb").read()) for fn in T41_HDR)
        check("41: a forced mismatch (one row of the new open.tsv dropped): exit %d, %s, nothing replaced (%s), no "
              "backup folder, no .tmp left" % (rc3, [s for s in msgs if "MISMATCH" in s][:1], g0 == g1),
              rc3 == 1 and g0 == g1 and any("MISMATCH" in s for s in msgs) and
              not [d_ for d_ in os.listdir(mg.dir) if d_.startswith("compact_backup_") or d_.endswith(".tmp")])
        # ---------------- refusals ----------------
        mi, _mj = twin("busy", 10)
        del msgs[:]
        rc4 = mi.compact_logs(quiet_s=3600, out=say)
        check("41: a log written within quiet_s: refused (exit %d, %s), nothing replaced" % (rc4, msgs[:1]),
              rc4 == 1 and any("refused" in s for s in msgs) and
              not [d_ for d_ in os.listdir(mi.dir) if d_.startswith("compact_backup_")])
        # ---------------- the old build cache is not trusted for the rewritten logs ----------------
        mk, ml = twin("cache", 11)
        mk.ensure()
        mk.build_cache_enabled = True
        cp = mk.save_build_cache()
        old_cache = open(cp, "rb").read() if cp else b""
        mk.compact_logs(quiet_s=0, out=say)
        with open(cp, "wb") as f:
            f.write(old_cache)          # the cache written before the compaction
        mn = navmap.NavMap(mk.mapid, mapdir=mk.dir, scale=(2.0, 2.0))
        loaded = mn.load_build_cache()
        refolded = all(fn not in (mn.__dict__.get("_fold_cache") or {}) for fn in T41_HDR)
        mn.ensure()
        refolded = refolded and all(mn.__dict__["_fold_cache"][fn]["off"] == os.path.getsize(mn.path(fn))
                                    for fn in T41_HDR)
        p_cache = _t41_products(mn)
        ms = navmap.NavMap(mk.mapid, mapdir=mk.dir, scale=(2.0, 2.0))
        ms.build_cache_enabled = False
        p_scratch = _t41_products(ms)
        check("41: the build cache written before the compaction, loaded afterwards (loaded %s): the fold states of "
              "the rewritten logs are dropped by the crc guard, then folded again over the new files (%s); the "
              "products equal a build from scratch (%s) and the uncompacted twin's (%s)" % (
                  loaded, refolded, p_cache == p_scratch, p_cache == _t41_products(ml)),
              loaded and refolded and p_cache == p_scratch == _t41_products(ml))
        # ---------------- keep-since: a later hand retraction of a kept source still works ----------------
        mo, mp = twin("keep", 12)
        mo.compact_logs(quiet_s=0, keep_since="41000002000000", out=say)
        srcs_ = set(r_["src"] for r_ in navmap.read_tsv(mo.path("void.tsv")))
        for m_ in (mo, mp):
            navmap.append_tsv(m_.path("retract.tsv"), ["t", "src", "reason"],
                              [["3000.0", s_, "t41: hand retraction of a kept source"] for s_ in sorted(srcs_)
                               if s_.startswith("exec:41000002000000:")])
        io_, ip_ = _t41_inputs(mo), _t41_inputs(mp)
        check("41: --keep-since 41000002000000: the rows of sessions from then on stay as they are (%d sources kept); "
              "a hand retraction of them afterwards gives the same inputs as on the uncompacted log (%s)" % (
                  len([s_ for s_ in srcs_ if s_.startswith("exec:")]),
                  all(mo._compact_inputs_equal(fn, io_[fn], ip_[fn]) == "" for fn in T41_HDR)),
              any(s_.startswith("exec:41000002000000:") for s_ in srcs_) and
              all(mo._compact_inputs_equal(fn, io_[fn], ip_[fn]) == "" for fn in T41_HDR))
        for d_ in os.listdir(tmp):
            if d_.startswith("r41_"):
                shutil.rmtree(os.path.join(tmp, d_), ignore_errors=True)
    finally:
        navmap.COMPACT_STABLE_S = stable0
    _t41_stage_b(check, tmp)


def _t41_old_writers(m, kind, pts, src):
    """Round 41 (stage B): what the stage A writers appended (the reference for obs_dedup_enabled false)."""
    if kind == "void":
        navmap.append_tsv(m.path("void.tsv"), ["t", "x", "y", "r_yd", "src"],
                          [["%.3f" % navmap.now_s(), "%.4f" % x, "%.4f" % y, "%.2f" % (0.6 if r is None else r), src]
                           for (x, y, r) in pts])
    elif kind == "water":
        navmap.append_tsv(m.path("mmwater.tsv"), ["t", "x", "y", "seen_yd", "src"],
                          [["%.3f" % navmap.now_s(), "%.4f" % x, "%.4f" % y, "" if sn is None else "%.1f" % sn, src]
                           for (x, y, sn) in pts])
    else:
        navmap.append_tsv(m.path("open.tsv"), ["t", "x", "y", "cls", "clear_yd", "seen_yd", "src"],
                          [["%.3f" % navmap.now_s(), "%.4f" % x, "%.4f" % y, c, "" if cl is None else "%.1f" % cl,
                            "" if sn is None else "%.1f" % sn, src] for (x, y, c, cl, sn) in pts])


def _t41_calls(seed, nlegs=14):
    """Round 41 (stage B): a random sequence of write calls and events: ("void" | "water" | "open", pts, src),
    ("foreign", file, row), ("retract", src), ("compact",), ("build",). Values round across MM_NEAR_YD (24.96 / 25.04
    -> "25.0", 25.06 -> "25.1"), OPEN_SEE_YD, OPEN_NEAR_MIN_YD and the 1-yd clearance window; open calls mix G rows and
    vetoes of the same cells; a veto in one call and G rows of known sources in the next."""
    import random
    rnd = random.Random(seed)
    cells = [(50.0 + 0.5 * i + dx, 50.0 + 0.5 * j) for i in range(6) for j in range(5) for dx in (0.0, 0.2)]
    # fixed cases first: a veto of a cell never seen, then ground from 5 yd in the next call (the veto must be written:
    # the ground row is refused by it); ground seen twice by one source, then in ONE call a veto and the same ground
    # again (the second ground row re-opens the cell: it must be written although the cell held it before the call)
    out = [("open", [(57.0, 57.0, "W", None, 3.0)], "look:41:v"),
           ("open", [(57.0, 57.0, "G", 1.0, 5.0)], "exec:41990000000000:0"),
           ("open", [(57.5, 57.0, "G", 1.0, 8.0)], "exec:41990000000000:0"),
           ("open", [(57.5, 57.0, "G", 1.0, 8.0)], "exec:41990000000000:1"),
           ("open", [(57.5, 57.0, "X", None, None), (57.5, 57.0, "G", 1.0, 8.0)], "exec:41990000000000:0")]
    srcs = []
    for leg in range(nlegs):
        st = rnd.choice(("in", "out", "mixed"))
        run = "exec:41990000000000:%d" % leg
        srcs.append(run)
        out.append(("void", [rnd.choice(cells) + (None,) for _k in range(rnd.randint(5, 30))], "%s:%s" % (run, st)))
        out.append(("water", [rnd.choice(cells) + (rnd.choice((None, 3.0, 24.96, 25.04, 25.06, 40.0)),)
                              for _k in range(rnd.randint(5, 30))], "%s:%s" % (run, st)))
        for _call in range(rnd.randint(1, 3)):
            src = rnd.choice(srcs + ["look:41:%d" % leg, "edge:41:%d" % leg])
            rows = []
            for _k in range(rnd.randint(3, 25)):
                x, y = rnd.choice(cells[:24])
                c = rnd.choice(("G", "G", "G", "W", "X", "E"))
                rows.append((x, y, c, rnd.choice((None, 0.5, 1.0, 1.04, 1.06, 2.0, 2.05)) if c == "G" else None,
                             rnd.choice((None, 6.94, 6.96, 7.0, 7.04, 20.0, 34.96, 35.04, 35.06))))
            out.append(("open", rows, src))
        if rnd.random() < 0.3:
            out.append(("foreign", "open.tsv", ["999.000", "%.4f" % cells[0][0], "%.4f" % cells[0][1],
                                                rnd.choice(("G", "W")), "1.0", "8.0", "edge:foreign:%d" % leg]))
        if rnd.random() < 0.2:
            out.append(("foreign", "mmwater.tsv", ["999.000", "%.4f" % cells[1][0], "%.4f" % cells[1][1], "",
                                                   "file:foreign"]))
        if rnd.random() < 0.25:
            out.append(("retract", "%s:%s" % (run, st)))
        if rnd.random() < 0.3:
            out.append(("build",))
        if leg == nlegs // 2:
            out.append(("compact",))
    return out


def _t41_stage_b(check, tmp):
    """Round 41 (stage B): the writers leave out rows that cannot change the folded state."""
    import shutil
    import threading as _th
    passes = [[(98.0, 100.0 + dy), (122.0, 100.0 + dy)] for dy in (0.0, 0.5)]
    now0 = navmap.now_s
    clock = [5000.0]

    def fake_now():
        clock[0] += 0.001
        return clock[0]
    navmap.now_s = fake_now
    stable0 = navmap.COMPACT_STABLE_S
    navmap.COMPACT_STABLE_S = 0.0
    try:
        def mk(name, seed, dedup):
            m_ = _t25_map(os.path.join(tmp, "r41b_%s" % name), passes)
            v, w, o = _t41_rows(seed)
            for fn, rows in (("void.tsv", v), ("mmwater.tsv", w), ("open.tsv", o)):
                navmap.write_tsv(m_.path(fn), T41_HDR[fn], rows)
            m_.obs_dedup_enabled = dedup
            m_.built = False
            m_.ensure()
            return m_

        def apply(m_, ev, writer=None):
            if ev[0] in ("void", "water", "open"):
                if writer is not None:
                    writer(m_, ev[0], ev[1], ev[2])
                else:
                    {"void": m_.log_void, "water": m_.log_mmwater, "open": m_.log_open}[ev[0]](ev[1], ev[2])
            elif ev[0] == "foreign":
                navmap.append_tsv(m_.path(ev[1]), T41_HDR[ev[1]], [ev[2]])
            elif ev[0] == "retract":
                navmap.append_tsv(m_.path("retract.tsv"), ["t", "src", "reason"], [["6000.0", ev[1], "t41b"]])
            elif ev[0] == "compact":
                m_.compact_logs(quiet_s=0, out=lambda s_: None)

        def same(a, b):
            ia, ib = _t41_inputs(a), _t41_inputs(b)
            return all(a._compact_inputs_equal(fn, ia[fn], ib[fn]) == "" for fn in T41_HDR)
        res, counts = [], []
        for seed in range(5):
            calls = _t41_calls(300 + seed)
            for lag in ("dedup map builds", "plain map builds"):
                ma = mk("a%d_%d" % (seed, lag == "dedup map builds"), seed, True)
                mb = mk("b%d_%d" % (seed, lag == "dedup map builds"), seed, False)
                ok, bad_at = True, None
                for k, ev in enumerate(calls):
                    apply(ma, ev)
                    apply(mb, ev)
                    if ev[0] == "build" or ev[0] in ("void", "water", "open"):
                        bm = ma if lag == "dedup map builds" else mb
                        bm.built = False
                        bm.ensure()
                    if not same(ma, mb):
                        ok, bad_at = False, (k, ev[0])
                        break
                pa, pb = _t41_products(ma), _t41_products(mb)
                n_a = sum(len(navmap.read_tsv(ma.path(fn))) for fn in T41_HDR)
                n_b = sum(len(navmap.read_tsv(mb.path(fn))) for fn in T41_HDR)
                res.append(ok and pa == pb)
                counts.append((n_a, n_b))
                if not (ok and pa == pb):
                    counts.append(("seed %d %s: inputs differ at %s, products equal %s" % (seed, lag, bad_at,
                                                                                          pa == pb)))
        check("41b: 5 random write sequences x 2 lag patterns (dedup map built after every call / never until the end, "
              "and the other way round), with G rows and vetoes in one call, vetoes before G rows of known sources "
              "with no build between, foreign appends, a compaction in the middle, retractions of the newest sources, "
              "values rounding across 25 / 35 / 7 yd and the 1-yd window: the fold inputs equal after every step and "
              "the build products at the end; rows in the files with / without the dedup %s" % counts,
              all(res) and all(isinstance(c_, tuple) and c_[0] < c_[1] for c_ in counts))
        # obs_dedup_enabled false: the files are what the stage A writer made
        calls = [ev for ev in _t41_calls(400) if ev[0] in ("void", "water", "open", "foreign")]
        mc = mk("off", 3, False)
        md = mk("ref", 3, False)
        for ev in calls:
            clock[0] = 7000.0
            apply(mc, ev)
            clock[0] = 7000.0
            apply(md, ev, writer=_t41_old_writers)
        bc = dict((fn, open(mc.path(fn), "rb").read()) for fn in T41_HDR)
        bd = dict((fn, open(md.path(fn), "rb").read()) for fn in T41_HDR)
        check("41b: obs_dedup_enabled false: the three files byte-identical to what the stage A writers append (%s)" % (
            dict((fn, bc[fn] == bd[fn]) for fn in T41_HDR)), bc == bd)
        # the open example of the brief: the same three G rows written twice. The second time the second row fires
        # (within 1 yd, smaller clearance): the plain file and the deduped one both end at 2.0; the dedup state is the
        # fold of its file (each byte folded once), not the rows folded twice on top of it
        me, mpl = mk("ex", 1, True), mk("ex_b", 1, False)
        for m_ in (me, mpl):
            navmap.write_tsv(m_.path("open.tsv"), T41_HDR["open.tsv"], [])
            m_.built = False
            m_.ensure()
        rows_ = [(60.0, 60.0, "G", 1.0, 10.0), (60.0, 60.0, "G", 2.0, 9.5), (60.0, 60.0, "G", 3.0, 8.9)]
        for m_ in (me, mpl):
            m_.log_open(rows_, "exec:4199:1")
            m_.log_open(rows_, "exec:4199:1")
        cx = me.grid_cell(60.0, 60.0)
        ent = me._obs_dedup["open.tsv"]["state"][0].get(cx)
        fo, fp = [_t41_inputs(m_)["open.tsv"][1].get(cx) for m_ in (me, mpl)]
        check("41b: the brief's open example (1.0 @ 10.0, 2.0 @ 9.5, 3.0 @ 8.9, the same call twice): rows %d deduped "
              "/ %d plain; the dedup state %s = the fold of its file %s = the plain file's %s (2.0 at 8.9)" % (
                  len(navmap.read_tsv(me.path("open.tsv"))), len(navmap.read_tsv(mpl.path("open.tsv"))),
                  ent and ent[1:], fo and fo[1:], fp and fp[1:]),
              len(navmap.read_tsv(me.path("open.tsv"))) == 3 and ent is not None and ent[1:] == [2.0, 8.9] and
              fo == fp and fo[1:] == (2.0, 8.9))
        # fail open: an exception inside the dedup writes every row and drops the state
        mf = mk("failopen", 2, True)
        n0 = len(navmap.read_tsv(mf.path("void.tsv")))
        orig_f = mf._obs_filter

        def boom(*a_):
            raise RuntimeError("t41b")
        mf._obs_filter = boom
        mf.log_void([(50.0, 50.0, None)] * 3, "exec:4199:2:out")
        del mf._obs_filter
        check("41b: an exception in the dedup: every row written (%d of 3), the dedup state dropped (%s)" % (
            len(navmap.read_tsv(mf.path("void.tsv"))) - n0, "void.tsv" not in (mf.__dict__.get("_obs_dedup") or {})),
            len(navmap.read_tsv(mf.path("void.tsv"))) - n0 == 3 and
            "void.tsv" not in (mf.__dict__.get("_obs_dedup") or {}) and orig_f is not None)
        # a new map folder without rows: the first rows are written (tsv_has_rows answers as before)
        mg = _t25_map(os.path.join(tmp, "r41b_empty"), passes)
        mg.log_mmwater([(50.0, 50.0, None), (50.0, 50.0, None)], "exec:4199:3:out")
        check("41b: a map folder with no mmwater.tsv: the first call writes (%d row(s)), tsv_has_rows %s" % (
            len(navmap.read_tsv(mg.path("mmwater.tsv"))), navmap.tsv_has_rows(mg.path("mmwater.tsv"))),
            len(navmap.read_tsv(mg.path("mmwater.tsv"))) >= 1 and navmap.tsv_has_rows(mg.path("mmwater.tsv")))
        # two threads: one writes legs (to the dedup map and its plain twin), one builds the dedup map in a loop
        mh = mk("th_a", 4, True)
        mi = mk("th_b", 4, False)
        calls = [ev for ev in _t41_calls(500, 20) if ev[0] in ("void", "water", "open", "retract")]
        errs, stop = [], [False]

        def writer():
            try:
                for ev in calls:
                    apply(mh, ev)
                    apply(mi, ev)
            except Exception as e_:        # noqa
                errs.append(repr(e_))
            stop[0] = True

        def builder():
            nb = 0
            try:
                while not stop[0] or nb < 3:
                    mh.built = False
                    mh.ensure()
                    nb += 1
            except Exception as e_:        # noqa
                errs.append(repr(e_))
        t1, t2 = _th.Thread(target=writer), _th.Thread(target=builder)
        t2.start()
        t1.start()
        t1.join()
        t2.join()
        check("41b: one thread writing 20 legs while another builds the dedup map in a loop: no exception (%s), equal "
              "fold inputs (%s) and build products (%s); rows %d / %d" % (
                  errs or "none", same(mh, mi), _t41_products(mh) == _t41_products(mi),
                  sum(len(navmap.read_tsv(mh.path(fn))) for fn in T41_HDR),
                  sum(len(navmap.read_tsv(mi.path(fn))) for fn in T41_HDR)),
              not errs and same(mh, mi) and _t41_products(mh) == _t41_products(mi))
        # the driver reads the config into the map
        dv_ = Driver(mh, None, Log(os.path.join(tmp, "r41b_drv.log"), echo=False),
                     dict(default_config(), obs_dedup_enabled=False), mh.dir)
        check("41b: config obs_dedup_enabled default %s; the driver sets m.obs_dedup_enabled (%s)" % (
            default_config().get("obs_dedup_enabled"), mh.obs_dedup_enabled),
            default_config().get("obs_dedup_enabled") is True and mh.obs_dedup_enabled is False and dv_ is not None)
        for d_ in os.listdir(tmp):
            if d_.startswith("r41b_"):
                shutil.rmtree(os.path.join(tmp, d_), ignore_errors=True)
    finally:
        navmap.now_s = now0
        navmap.COMPACT_STABLE_S = stable0


def _t42_hudlog(path, pieces, mapid=9942, scale=2.0, step=0.35, dt=50):
    """Round 42: a synthetic recording of the read-only recorder (demo_*.csv, the hudlog format) from pieces
    (pts_yd, flags1, speed, stand_rows[, mapid[, ok]]): rows every dt ms (50), one per step yd (0.35) along the polyline
    (yards; map percent = yards / scale), the last point once more, then stand_rows rows there with speed 0. ok False:
    rows without a position (a failed reading)."""
    hdr = "ms,ok,counter,x,y,heading,speed,flags1,flags2,mapid,health,target,npc,soft,itype,errtype,errcount," \
          "worlda,worldb,worldz,fps,cap_ms"
    out = [hdr]
    ms = [0]

    def row(x, y, f1, sp, mp, ok):
        if not ok:
            out.append("%d,0,0" % ms[0] + "," * 19)
        else:
            out.append("%d,1,1,%.4f,%.4f,0.00,%.3f,0x%X,0x4000,%d,0,0,0,0,0,0,0,0.0,0.0,0.0,60,30" % (
                ms[0], x / scale, y / scale, sp, f1, mp))
        ms[0] += dt
    for pc in pieces:
        pts, f1, sp, stand = pc[:4]
        mp = pc[4] if len(pc) > 4 else mapid
        ok = pc[5] if len(pc) > 5 else True
        for a, b in zip(pts, pts[1:]):
            n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / step))
            for j in range(n):
                row(a[0] + (b[0] - a[0]) * j / float(n), a[1] + (b[1] - a[1]) * j / float(n), f1, sp, mp, ok)
        row(pts[-1][0], pts[-1][1], f1, sp, mp, ok)
        for _k in range(stand):
            row(pts[-1][0], pts[-1][1], f1, 0.0, mp, ok)
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    return path


def _t42_logtext(lp):
    if not os.path.isfile(lp):
        return ""
    with open(lp, encoding="utf-8") as f:
        return f.read()


def _t42_norm(txt):
    import re
    return re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", "S", txt)


def run_tests_42(check, tmp):
    """Round 42: (U) the connector back along the account owner's own recorded walk (T29(1) P1) and every refusal;
    (R) the same on the two real recordings of 2026-11-25 (fixture data/nav_testdata/r42); (P) the distance to the
    nearest known ground in a refused plan and the first plan's reason in the driver's give-up line (P3); (A) the first
    plan of a leg as a reach test (A1); (B) report first: the result line of a clean go before its map build (B1);
    (C) the build cache written only when its inputs changed (B4)."""
    _t42_user_track(check, tmp)
    _t42_real(check, tmp)
    _t42_refusal_text(check, tmp)
    _t42_reach_first(check, tmp)
    _t42_report_first(check, tmp)
    _t42_cache_skip(check, tmp)


def _t42_user_track(check, tmp):
    """Round 42 (U): a road y = 100 yd from x 100 to 200 yd (scale 2); the owner walked along it from x 120 to 140 and
    then 6.9 yd off it to E = (142, 106.6) yd, where the character stands; goal (190, 100) yd."""
    F_OK, F_SWIM, F_FALL, F_COMBAT, F_IN = 0x20007, 1 << navmap.F1_SWIM, 1 << navmap.F1_FALLING, \
        1 << navmap.F1_COMBAT, 1 << navmap.F1_INDOORS
    E = (142.0, 106.6)
    GOAL = (95.0, 50.0)
    ROAD = ([(120.0, 100.0), (140.0, 100.0)], F_OK, 7.0, 0)
    OFF1 = ([(140.0, 100.0), (140.0, 103.0)], F_OK, 7.0, 0)
    OFF2 = ([(140.0, 103.0), (142.0, 106.6)], F_OK, 7.0, 20)
    CLEAN = [ROAD, OFF1, OFF2]

    class _Ex42(_Fake16):
        def mmscan(self, png=None):
            return {"result": "ok", "ground_cells": "0"}

    def setup(name, files, over=None, pos_yd=E, water=None, nogo=None, seed_in=None, walk2_after=False, lines=None,
              seed_in_seg=None, age_s=100.0):
        dd = os.path.join(tmp, "r42u_" + name)
        mm = _t18_map(dd, lines or [[(100.0, 100.0), (200.0, 100.0)]], water, mapid=9942)
        if nogo or seed_in is not None or seed_in_seg:
            if nogo:
                navmap.write_tsv(mm.path("nogo.tsv"), ["kind", "coords", "reason"], nogo)
            if seed_in is not None or seed_in_seg:
                rows_ = navmap.read_tsv(mm.path("seed.tsv"))
                navmap.write_tsv(mm.path("seed.tsv"), ["seg", "t", "x", "y", "session", "in"],
                                 [[r_["seg"], r_["t"], r_["x"], r_["y"], r_["session"],
                                   (seed_in_seg or {}).get(int(r_["seg"].rsplit(":", 1)[1]), seed_in
                                                           if seed_in is not None else r_["in"])] for r_ in rows_])
            mm.built = False
            mm.ensure()
        od = os.path.join(dd, "exec")
        ex = _Ex42(od, 9942, (pos_yd[0] / 2.0, pos_yd[1] / 2.0), [])
        now = time.time()
        for k, fe_ in enumerate(files):        # newest first; (name, pieces[, hudlog keywords])
            p_ = _t42_hudlog(os.path.join(od, fe_[0]), fe_[1], **(fe_[2] if len(fe_) > 2 else {}))
            os.utime(p_, (now - age_s - 10.0 * k, now - age_s - 10.0 * k))
        if walk2_after:
            p_ = os.path.join(od, "walk2_9.csv")
            with open(p_, "w", encoding="ascii", newline="\n") as f:
                f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
            os.utime(p_, (now - 50.0, now - 50.0))
        cfg = default_config()
        cfg["explore_enabled"] = False
        cfg["user_track_glob"] = "demo_*.csv"     # the test files' short names (the default is tested in part D)
        cfg.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), cfg, dd)
        dv.pos = (pos_yd[0] / 2.0, pos_yd[1] / 2.0, 0.0)
        looks = []
        dv.look = lambda why: looks.append(why) or True
        dv._last_look_ground = 100
        return mm, ex, dv, lp, looks

    def conn(dv):
        try:
            return dv.connector_leg(dv.new_budget(), "t42", GOAL), None
        except HardStop as e:
            return None, e.result

    def on_road(p):
        return abs(p["y"] * 2.0 - 100.0) <= 0.5 and 100.0 <= p["x"] * 2.0 <= 200.0

    # (a) a clean recording ending at the character: the connector is the track back to the road, no look
    mA, exA, dvA, lpA, lkA = setup("a", [("demo_1125_000001_after.csv", CLEAN)])
    pA, hA = conn(dvA)
    ltA = _t42_logtext(lpA)
    flA = [sorted(q["flags"]) for q in (pA or [])[1:]]
    check("42 U a: a clean recording ending at the character: connector back along it (%d points, the last %s on the "
          "road), flags narrow explore noedge on every point (%s), no door, walk mode, logged as attempt 1 of 3, no "
          "look (%s)" % (len(pA or []), (round(pA[-1]["x"] * 2.0, 2), round(pA[-1]["y"] * 2.0, 2)) if pA else None,
                         flA[:1], lkA),
          pA is not None and hA is None and len(pA) >= 10 and on_road(pA[-1]) and
          abs(pA[0]["x"] - E[0] / 2.0) < 1e-9 and
          all(f == ["explore", "narrow", "noedge"] for f in flA) and all(q["mode"] == "walk" for q in pA) and
          "start is off the graph: connector leg back along the account owner's recorded walk (" in ltA and
          "demo_1125_000001_after.csv" in ltA and "(attempt 1 of 3)" in ltA and not lkA and
          dvA.stats.get("connector_user_track") == 1)
    trA = [(q["x"] * 2.0, q["y"] * 2.0) for q in pA or []]
    gapA = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(trA, trA[1:])]
    check("42 U a: ... no segment of length zero: the first point after the character is %.2f yd away (TRIM_START_YD "
          "%.1f or more), the shortest segment %.2f yd (0.05 or more)" % (gapA[0] if gapA else -1.0, TRIM_START_YD,
                                                                         min(gapA) if gapA else -1.0),
          bool(gapA) and gapA[0] >= TRIM_START_YD - 1e-9 and min(gapA) >= 0.05)
    check("42 U a: ... the points follow the recording backwards (each within 0.05 yd of the walked polyline), 0.4 yd "
          "or more apart (%d points)" % len(trA),
          pA is not None and all(min(navmap.dist_pt_seg(x, y, a[0], a[1], b[0], b[1]) for (a, b) in (
              ((140.0, 100.0), (140.0, 103.0)), ((140.0, 103.0), (142.0, 106.6)), ((120.0, 100.0), (140.0, 100.0))))
              <= 0.05 for (x, y) in trA) and
          all(math.hypot(b[0] - a[0], b[1] - a[1]) >= 0.39 for a, b in zip(trA[1:-1], trA[2:-1])))
    # (a2) the same through go_to: one connector leg walked, then the plan on the road; the route file keeps noedge
    mA2, exA2, dvA2, lpA2, lkA2 = setup("a2", [("demo_1125_000001_after.csv", CLEAN)])
    sA2, iA2 = dvA2.go_to(GOAL, dvA2.new_budget(), "t42", final_walk=False)
    w0 = exA2.walks[0] if exA2.walks else []
    check("42 U a2: go_to from E: %s; the first walk is the connector (%d points, flags read back from the route file "
          "%s), ends on the road; then the road (%d walks); no look" % (
              sA2, len(w0), sorted(set(tuple(sorted(q["flags"])) for q in w0[1:])), len(exA2.walks)),
          sA2 == "arrived" and len(w0) >= 10 and all(set(("narrow", "explore", "noedge")) <= set(q["flags"]) and
                                                    "door" not in q["flags"] for q in w0[1:]) and
          on_road(w0[-1]) and len(exA2.walks) >= 2 and not lkA2)

    # refusals: each one leaves the old way, which here ends in the hard stop off_graph_no_seen_way
    def refused(name, files, text, hook=None, **kw):
        mm_, ex_, dv_, lp_, lk_ = setup(name, files, **kw)
        if hook:
            hook(dv_)
        p_, h_ = conn(dv_)
        lt_ = _t42_logtext(lp_)
        ok_ = p_ is None and h_ == "off_graph_no_seen_way" and lk_ and \
            "the account owner's recorded walk is not used: " in lt_ and text in lt_ and \
            "back along the account owner's" not in lt_
        line_ = [ln_ for ln_ in lt_.splitlines() if "recorded walk is not used" in ln_]
        check("42 U %s: refused (%s); the old way runs (looks %d), hard stop %s" % (
            name, line_[0].split("is not used: ", 1)[1][:150] if line_ else "no log line", len(lk_), h_), ok_)
    refused("b_falling", [("demo_b.csv", [ROAD, OFF1, ([(140.0, 103.0), (142.0, 106.6)], F_OK | F_FALL, 7.0, 0),
                                          ([E], F_OK, 0.0, 10)])], "FALLING with displacement at")
    refused("c_gap", [("demo_c.csv", [ROAD, OFF1, ([(140.0, 103.4), (140.0, 103.6)], F_OK, 7.0, 0),
                                      ([(141.0, 106.9), E], F_OK, 7.0, 10)])], "a step of")
    refused("d_far_end", [("demo_d.csv", CLEAN)], "ends 1.5 yd from the character", pos_yd=(143.5, 106.6))
    refused("e_swim", [("demo_e.csv", [ROAD, OFF1, ([(140.0, 103.0), (142.0, 106.6)], F_OK | F_SWIM, 7.0, 0),
                                       ([E], F_OK, 0.0, 10)])], "swimming at")
    refused("e2_combat", [("demo_e2.csv", [ROAD, OFF1, ([(140.0, 103.0), (142.0, 106.6)], F_OK | F_COMBAT, 7.0, 0),
                                           ([E], F_OK, 0.0, 10)])], "in a fight at")
    refused("f_water", [("demo_f.csv", CLEAN)], "water (", water=[(141.4, 104.6)])
    refused("g_levels", [("demo_g.csv", CLEAN)], "levels shape",
            nogo=[["levels", "70.0 51.6 1.5", "t42 two floors"]])
    refused("g2_avoid", [("demo_g2.csv", CLEAN)], "avoid shape",
            nogo=[["avoid", "70.0 51.6 1.0", "t42 keep away"]])
    refused("h_max", [("demo_h.csv", CLEAN)], "no point on the graph within 4 yd of track (user_track_max_yd)",
            over={"user_track_max_yd": 4.0})
    refused("i_map", [("demo_i.csv", [ROAD, OFF1, ([(140.0, 103.0), (140.5, 104.0)], F_OK, 7.0, 0, 9999),
                                      ([(140.5, 104.0), E], F_OK, 7.0, 10)])], "a row of map 9999")
    refused("i2_noread", [("demo_i2.csv", [ROAD, OFF1, ([(140.0, 103.0), (140.5, 104.0)], F_OK, 7.0, 0, 9942,
                                                          False), ([(140.5, 104.0), E], F_OK, 7.0, 10)])],
            "a row without a position")
    refused("m_stale", [("demo_m.csv", CLEAN)], "ends before the executor's last walk", walk2_after=True)
    refused("k2_chain_gap", [("demo_k2_new.csv", [([(144.0, 106.6)], F_OK, 0.0, 40)]),
                             ("demo_k2_old.csv", CLEAN)], "do not join", pos_yd=(144.0, 106.6))
    refused("p_indoors", [("demo_p.csv", CLEAN)], "no point of demo_p.csv within 0.5 yd of a usable node",
            seed_in="1")

    # still used: FALLING while standing still, a chain of two recordings, the indoors flag agreeing
    def used(name, files, text, hook=None, **kw):
        mm_, ex_, dv_, lp_, lk_ = setup(name, files, **kw)
        if hook:
            hook(dv_)
        p_, h_ = conn(dv_)
        lt_ = _t42_logtext(lp_)
        check("42 U %s: used (%s); no look" % (name, [ln_.split("connector leg ", 1)[1][:120] for ln_ in lt_.splitlines()
                                                    if "connector leg back along" in ln_][:1]),
              p_ is not None and on_road(p_[-1]) and not lk_ and text in lt_)
    used("n_fall_standing", [("demo_n.csv", [ROAD, OFF1, OFF2, ([E], F_OK | F_FALL, 0.0, 20)])],
         "back along the account owner's recorded walk")
    used("k_chain", [("demo_k_new.csv", [([E], F_OK, 0.0, 40)]), ("demo_k_old.csv", CLEAN)],
         "demo_k_new.csv+demo_k_old.csv")
    used("p2_indoors", [("demo_p2.csv", [(pc[0], pc[1] | F_IN, pc[2], pc[3]) for pc in CLEAN])],
         "back along the account owner's recorded walk", seed_in="1")

    # (j) no recording / (l) user_track_enabled false: exactly the old way (same result, same log)
    mJ, exJ, dvJ, lpJ, lkJ = setup("j_none", [])
    pJ, hJ = conn(dvJ)
    mL, exL, dvL, lpL, lkL = setup("l_off", [("demo_l.csv", CLEAN)], over={"user_track_enabled": False})
    pL, hL = conn(dvL)
    check("42 U j / l: no recording, and user_track_enabled false with a usable one: the old way, the same hard stop "
          "(%s / %s), the same log (%s), the same looks (%d / %d)" % (
              hJ, hL, _t42_norm(_t42_logtext(lpJ)) == _t42_norm(_t42_logtext(lpL)), len(lkJ), len(lkL)),
          pJ is None and pL is None and hJ == hL == "off_graph_no_seen_way" and
          _t42_norm(_t42_logtext(lpJ)) == _t42_norm(_t42_logtext(lpL)) and lkJ == lkL and
          "recorded walk" not in _t42_logtext(lpJ))
    # a second attempt of the same target does not read the recording again
    mS, exS, dvS, lpS, lkS = setup("s_once", [("demo_s.csv", CLEAN)], water=[(141.4, 104.6)])
    bS = dvS.new_budget()
    for _k in range(2):
        try:
            dvS.connector_leg(bS, "t42", GOAL)
        except HardStop:
            pass
    check("42 U s: asked once per target (refusal lines %d)" % _t42_logtext(lpS).count("recorded walk is not used"),
          _t42_logtext(lpS).count("recorded walk is not used") == 1)
    _t42_review_u(check, refused, used, setup, conn, on_road, E, CLEAN, ROAD, OFF1, OFF2)


def _t42_review_u(check, refused, used, setup, conn, on_road, E, CLEAN, ROAD, OFF1, OFF2):
    """Round 42 (review): the guards added after the review of round 42, part U (synthetic road of _t42_user_track)."""
    F_OK, F_FALL, F_IN, F_TAXI = 0x20007, 1 << navmap.F1_FALLING, 1 << navmap.F1_INDOORS, 1 << navmap.F1_TAXI
    # carried: rows moving while the speed column reads standing (a boat, a lift, a knock-back)
    refused("q_carried", [("demo_q.csv", [ROAD, OFF1, ([(140.0, 103.0), (142.0, 106.6)], F_OK, 0.0, 0),
                                          ([E], F_OK, 0.0, 10)])], "the character was carried at")
    BOAT = ([(120.0, 80.0), (120.0, 100.0)], F_OK, 0.0, 0)      # carried onto the road's start, then walked
    refused("q2_boat", [("demo_q2.csv", [BOAT, ROAD, OFF1, OFF2])], "the character was carried (rows moving while")
    refused("q2b_taxi", [("demo_q2b.csv", [([(120.0, 90.0), (120.0, 100.0)], F_OK | F_TAXI, 7.0, 0), ROAD, OFF1,
                                           OFF2])], "the character was on a taxi")
    refused("q2c_map", [("demo_q2c.csv", [([(10.0, 10.0)], F_OK, 0.0, 5, 9999), ([(120.0, 100.0)], F_OK, 0.0, 5),
                                          ROAD, OFF1, OFF2])], "a row of map 9999")
    used("q2d_boat_long_ago", [("demo_q2d.csv", [BOAT, ([(120.0, 100.0)], F_OK, 0.0, 2500), ROAD, OFF1, OFF2])],
         "back along the account owner's recorded walk")
    used("q2e_window_off", [("demo_q2e.csv", [BOAT, ROAD, OFF1, OFF2])], "back along the account owner's recorded walk",
         over={"user_track_transport_s": 0})
    # a transport in the older recording of a chain (the window goes on into it)
    refused("q2f_boat_chain", [("demo_q2f_new.csv", [([(120.0, 100.0)], F_OK, 0.0, 5), ROAD, OFF1, OFF2]),
                               ("demo_q2f_old.csv", [BOAT])], "the character was carried (rows moving while")
    # a FALLING row that moved, two rows only (not carried), the speed column reading 0
    refused("q3_fall_speed0", [("demo_q3.csv", [ROAD, OFF1, ([(140.0, 103.0), (140.0, 103.35)], F_OK | F_FALL, 0.0, 0),
                                                ([(140.0, 103.35), E], F_OK, 7.0, 20)])], "FALLING with displacement")
    # shapes the planner keeps unknown ground out of (nostep, field, noexplore are not seen by line_blocked)
    for nm_, kind_, coords_, text_ in (
            ("g3_nostep", "nostep", "70.3 52.0 1.0", "inside a nostep shape"),
            ("g4_field", "field", "70.3 52.0 1.0", "inside a field shape"),
            ("g5_noexplore", "noexplore", "70.3 52.0 1.0", "inside a noexplore shape"),
            ("g6_hazard", "circle", "70.3 52.0 1.0", "HAZARD"),
            ("g7_hazpoly", "poly", "70.0 51.7 70.6 51.7 70.6 52.3 70.0 52.3", "HAZARD"),
            ("g8_wcircle", "wcircle", "70.3 52.0 1.0", "water")):
        refused(nm_, [("demo_%s.csv" % nm_, CLEAN)], text_, nogo=[[kind_, coords_, "t42 " + nm_]])
    # an isolated scrap of line across the track: not the point on the graph (the goal is not reachable from it)
    used("t_scrap", [("demo_t.csv", CLEAN)], "back along the account owner's recorded walk",
         lines=[[(100.0, 100.0), (200.0, 100.0)], [(138.0, 104.8), (144.0, 104.8)]])
    # an indoor line beside the road: the outdoor rows within 0.8 yd of its nodes do not join there (risk 3)
    mI, exI, dvI, lpI, lkI = setup("t2_indoor_beside", [("demo_t2.csv", CLEAN)],
                                   lines=[[(100.0, 100.0), (200.0, 100.0)], [(138.5, 100.6), (141.5, 100.6)]],
                                   seed_in_seg={1: "1"})
    pI, hI = conn(dvI)
    check("42 U t2: an indoor line 0.6 yd beside the road where the track meets it: the point on the graph lies beyond "
          "its reach (ends at %s; x 138 yd or less)" % (((round(pI[-1]["x"] * 2.0, 2), round(pI[-1]["y"] * 2.0, 2))
                                                        if pI else hI),),
          pI is not None and on_road(pI[-1]) and pI[-1]["x"] * 2.0 <= 138.0)
    # a doorway: the INDOORS bit changes along the stretch
    refused("v_door", [("demo_v.csv", [ROAD, OFF1, ([(140.0, 103.0), (142.0, 106.6)], F_OK | F_IN, 7.0, 20)])],
            "passes a doorway")

    # the run/walk toggle recorded dead: the leg would run
    def dead(dv_):
        dv_._wt = {"key": dv_.walk_toggle_key(), "dead": True}
    refused("w_toggle_dead", [("demo_w.csv", CLEAN)], "the run/walk toggle is recorded dead", hook=dead)
    # every failure of the helper is nothing found (config values, the folder)
    refused("x_cfg_max", [("demo_x1.csv", CLEAN)], "error while reading it (ValueError",
            over={"user_track_max_yd": "sixty"})
    refused("x_cfg_chain", [("demo_x2.csv", CLEAN)], "error while reading it (ValueError",
            over={"user_track_chain_files": "x"})

    def no_folder(dv_):
        def boom():
            raise PermissionError("t42 no access")
        dv_.user_track_files = boom
    refused("x_scandir", [("demo_x3.csv", CLEAN)], "error while reading it (PermissionError", hook=no_folder)
    # age, default name pattern, hand-cut copies
    refused("y_old", [("demo_y.csv", CLEAN)], "ended 180 min ago (more than user_track_max_age_min 120)",
            age_s=3 * 3600.0)
    used("y2_old_unbounded", [("demo_y2.csv", CLEAN)], "back along the account owner's recorded walk", age_s=3 * 3600.0,
         over={"user_track_max_age_min": 0})
    ELSEWHERE = [([(150.0, 100.0), (150.0, 110.0)], F_OK, 7.0, 10)]
    used("y3_default_glob", [("demo_1125_000003_hand.csv", ELSEWHERE), ("demo_1125_000002_after_cut.csv", ELSEWHERE),
                             ("demo_1125_000001_after.csv", CLEAN)], "demo_1125_000001_after.csv",
         over={"user_track_glob": DEFAULT_CONFIG["user_track_glob"]})
    used("y4_skip_cut", [("demo_1124_154639_mauren_cut.csv", ELSEWHERE), ("demo_y4.csv", CLEAN)], "demo_y4.csv")
    # sparse recordings round the corner at (140, 100): the straight lines between rows nobody walked
    refused("z_sparse", [("demo_z.csv", CLEAN, {"step": 2.0})], "yd between two rows at")
    refused("z2_slow_rows", [("demo_z2.csv", CLEAN, {"step": 0.7, "dt": 300})], "300 ms apart while moving")
    used("z3_dense_enough", [("demo_z3.csv", CLEAN, {"step": 0.7, "dt": 150})],
         "back along the account owner's recorded walk")


def _t42_real(check, tmp):
    """Round 42 (R): the real recordings of 2026-11-25 on a cut of the real map (fixture data/nav_testdata/r42)."""
    import shutil
    fx = os.path.join(HERE, "data", "nav_testdata", "r42")
    if not os.path.isfile(os.path.join(fx, "demo_park_1125_151601.csv")):
        check("42 R: the fixture %s is missing (install it with the round)" % fx, False)
        return
    dd = os.path.join(tmp, "r42r")
    os.makedirs(dd, exist_ok=True)
    for fn in os.listdir(fx):
        if fn.endswith(".tsv"):
            shutil.copyfile(os.path.join(fx, fn), os.path.join(dd, fn))
    mm = navmap.NavMap(1453, mapdir=dd, scale=(17.7, 11.8))
    mm.build()
    cfg = default_config()
    cfg["explore_enabled"] = False

    def drv(name, demo, pos):
        od = os.path.join(dd, "exec_" + name)
        os.makedirs(od, exist_ok=True)
        shutil.copyfile(os.path.join(fx, demo), os.path.join(od, "demo_" + name + "_after.csv"))
        lp = os.path.join(dd, "drive_%s.log" % name)
        dv = Driver(mm, _Fake16(od, 1453, pos, []), Log(lp, echo=False), dict(cfg), dd)
        dv.pos = (pos[0], pos[1], 0.0)
        return dv, lp
    # case B (15:20): the Park, 6.6 yd from the nearest recorded point; the owner's walk crossed the line 11.4 yd back
    dvB, lpB = drv("park", "demo_park_1125_151601.csv", (37.5300, 64.5784))
    trB = dvB.user_track((38.69, 63.85), label="t42 park")
    endB = trB["pts"][-1] if trB else None
    check("42 R park (case B, 15:20): the owner's walk back to the graph: %s points, %.1f yd, ends at %s (expected "
          "about 11.4 yd, near 37.2792,63.7436), read in %.2f s" % (
              trB["n"] if trB else None, trB["yd"] if trB else -1.0, endB, trB.get("s", -1.0) if trB else -1.0),
          trB is not None and 8.0 <= trB["yd"] <= 16.0 and endB is not None and
          mm.yd_dist(endB[0], endB[1], 37.2792, 63.7436) <= 2.0 and trB.get("s", 9.0) < 2.0)
    gB = [mm.yd_dist(a[0], a[1], b[0], b[1]) for a, b in zip([(37.5300, 64.5784)] + (trB["pts"] if trB else []),
                                                             trB["pts"] if trB else [])]
    check("42 R park: no segment of length zero in the route (the character -> first point %.2f yd, TRIM_START_YD or "
          "more; shortest segment %.2f yd)" % (gB[0] if gB else -1.0, min(gB) if gB else -1.0),
          bool(gB) and gB[0] >= TRIM_START_YD - 1e-9 and min(gB) >= 0.05)
    # case C (17:29): the tram exit, where the character landed after a drop: refused
    dvC, lpC = drv("tram", "demo_tram_1125_162514_last247s.csv", (65.8332, 34.6068))
    trC = dvC.user_track((65.0996, 33.7768), label="t42 tram")
    ltC = _t42_logtext(lpC)
    check("42 R tram (case C, 17:29): the stretch back to the graph holds the drop: refused (%s)" % (
        [ln_.split("is not used: ", 1)[1][:110] for ln_ in ltC.splitlines() if "is not used" in ln_][:1]),
          trC is None and "FALLING with displacement at 65.94" in ltC)
    # (A1 on real geometry) the first plan as a reach test against the full search, 60 start / goal pairs of the cut
    import random
    rnd = random.Random(42)
    nodes = [i for i in range(len(mm.gx)) if mm.gadj[i]]
    bad, n_ok, n_fail = [], 0, 0
    for _k in range(60):
        a_, b_ = rnd.choice(nodes), rnd.choice(nodes)
        off = rnd.choice((0.0, 0.0, 0.7, 2.5, 5.0, 7.0))
        ang = rnd.uniform(0.0, 2.0 * math.pi)
        st_ = mm.to_pct(mm.gx[a_] + off * math.cos(ang), mm.gy[a_] + off * math.sin(ang))
        go_ = mm.to_pct(mm.gx[b_], mm.gy[b_])
        Pf = mm.plan(st_, go_, explore=False, goal_snap=3.0, start_snap=6.0)
        Pr = mm.plan(st_, go_, explore=False, goal_snap=3.0, start_snap=6.0, reach_only=True)
        kf = (Pf.ok, round(Pf.start_snap or 0.0, 6), Pf.reason)
        if kf != (Pr.ok, round(Pr.start_snap or 0.0, 6), Pr.reason):
            bad.append((st_, go_, kf))
        n_ok += 1 if Pf.ok else 0
        n_fail += 0 if Pf.ok else 1
    check("42 R (A1): on the cut of the real map, 60 random pairs (starts 0-7 yd off the graph): the reach test gives "
          "the full search's ok, start_snap and reason (%d ok, %d refused; differences %s)" % (n_ok, n_fail, bad[:2]),
          not bad and n_ok > 0 and n_fail > 0)


def _t42_refusal_text(check, tmp):
    """Round 42 (P): plan_refusal_lines (navmap plan) and the first plan's reason in the driver's give-up line."""
    dd = os.path.join(tmp, "r42p")
    mm = _t18_map(dd, [[(100.0, 100.0), (200.0, 100.0)]], mapid=9943)
    P1 = mm.plan((75.0, 52.5), (95.0, 50.0))
    l1 = navmap.plan_refusal_lines(mm, P1, (75.0, 52.5), (95.0, 50.0))
    P2 = mm.plan((75.0, 52.5), (95.0, 50.0), start_snap=6.0)
    P3 = mm.plan((75.0, 50.0), (75.0, 60.0))
    l3 = navmap.plan_refusal_lines(mm, P3, (75.0, 50.0), (75.0, 60.0))
    P4 = mm.plan((75.0, 90.0), (95.0, 50.0))
    l4 = navmap.plan_refusal_lines(mm, P4, (75.0, 90.0), (95.0, 50.0))
    check("42 P: a start 5 yd off: '%s' / start snap 6: %s, no lines (%s) / a goal 20 yd off: '%s' / 80 yd off: '%s'" % (
        l1[:1], P2.ok, navmap.plan_refusal_lines(mm, P2, (75.0, 52.5), (95.0, 50.0)), l3[:1], l4[:1]),
          len(l1) == 1 and "start 75.0000,52.5000: the nearest known ground (a graph node with edges) is 5.0 yd away" in
          l1[0] and P2.ok and navmap.plan_refusal_lines(mm, P2, (75.0, 52.5), (95.0, 50.0)) == [] and
          len(l3) == 1 and l3[0].startswith("goal 75.0000,60.0000: the nearest known ground") and "20.0 yd" in l3[0]
          and len(l4) == 1 and "no known ground" in l4[0])
    cfg = default_config()
    cfg["explore_enabled"] = False
    lp = os.path.join(dd, "drive.log")
    ex = _Fake16(os.path.join(dd, "exec"), 9943, (75.0, 52.5), [])
    dv = Driver(mm, ex, Log(lp, echo=False), cfg, dd)
    dv.pos = (75.0, 52.5, 0.0)
    st, info = dv.go_to((75.0, 60.0), dv.new_budget(), "t42p", final_walk=False)
    lt = _t42_logtext(lp)
    check("42 P: a start 5 yd off and a goal 20 yd off: %s (%s); the give-up line names both (%s)" % (
        st, info, [ln_[20:] for ln_ in lt.splitlines() if "give up" in ln_][:1]),
          st == "failed" and "start not within 3.0 yd of allowed ground; the first plan (start snap 6.0 yd) said: goal "
          "not within 3.0 yd of allowed ground" in lt and not ex.walks)
    # round 42 (review): plan --start-snap is bounded, and a route file (--out) only with the old snap of 3.0 or less
    cases = [((3.0, None), True), ((6.0, None), True), ((6.5, None), False), ((-1.0, None), False),
             ((3.0, "r.route"), True), ((4.0, "r.route"), False), ((8.0, "r.route"), False)]
    got = [(a, not navmap.plan_start_snap_error(*a)) for a, _w in cases]
    check("42 P: plan --start-snap bounds (allowed: %s)" % got, all(g_[1] == w_ for g_, (_a, w_) in zip(got, cases)))


def _t42_reach_first(check, tmp):
    """Round 42 (A): the first plan of a leg (start snap 6 yd) as a reach test gives the full search's ok, start_snap
    and reason; go_to walks the same routes either way."""
    dd = os.path.join(tmp, "r42a")
    mm = _t18_map(dd, [[(100.0, 100.0), (200.0, 100.0)], [(100.0, 140.0), (200.0, 140.0)]], mapid=9944)
    navmap.write_tsv(mm.path("nogo.tsv"), ["kind", "coords", "reason"], [["avoid", "90.0 50.0 3", "t42 keep away"]])
    mm.built = False
    mm.ensure()
    pairs = [((60.0, 50.0), (80.0, 50.0)), ((60.0, 50.5), (80.0, 50.0)), ((60.0, 52.5), (80.0, 50.0)),
             ((60.0, 54.0), (80.0, 50.0)), ((60.0, 50.0), (75.0, 70.0)), ((60.0, 50.0), (75.0, 85.0)),
             ((60.0, 50.0), (90.0, 50.0)), ((90.0, 50.0), (60.0, 50.0)), ((60.0, 71.0), (80.0, 70.0))]
    bad = []
    for a, b in pairs:
        for av in (False, True):
            Pf = mm.plan(a, b, explore=False, goal_snap=3.0, start_snap=6.0, allow_avoid=av)
            Pr = mm.plan(a, b, explore=False, goal_snap=3.0, start_snap=6.0, allow_avoid=av, reach_only=True)
            kf = (Pf.ok, round(Pf.start_snap or 0.0, 6), Pf.reason)
            kr = (Pr.ok, round(Pr.start_snap or 0.0, 6), Pr.reason)
            if kf != kr:
                bad.append((a, b, av, kf, kr))
    reasons = sorted(set(mm.plan(a, b, start_snap=6.0).reason for a, b in pairs))
    check("42 A: reach test = full search in ok, start_snap, reason on %d cases (on, 1, 5 and 8 yd off the graph, no "
          "path, goal far, goal / start in a keep-away area, with and without allow_avoid; reasons %s): differences %s" % (
              2 * len(pairs), reasons, bad[:2]), not bad and len(reasons) >= 4)
    walks = {}
    kinds = {}
    for on in (False, True):
        for k, st in enumerate(((60.0, 50.0), (60.0, 50.6), (60.0, 51.5))):
            dk = os.path.join(tmp, "r42a_%d_%d" % (on, k))
            mk = _t18_map(dk, [[(100.0, 100.0), (200.0, 100.0)]], mapid=9944)
            c_ = default_config()
            c_.update({"explore_enabled": False, "plan_start_reach_only": on})
            ek = _Fake16(os.path.join(dk, "exec"), 9944, st, [])
            dvk = Driver(mk, ek, Log(os.path.join(dk, "drive.log"), echo=False), c_, dk)
            dvk.pos = (st[0], st[1], 0.0)
            dvk.look = lambda why: None
            sk, _ik = dvk.go_to((95.0, 50.0), dvk.new_budget(), "t42a", final_walk=False)
            walks[(on, k)] = (sk, [[(round(q["x"], 4), round(q["y"], 4), q["mode"], sorted(q["flags"])) for q in w]
                                   for w in ek.walks])
            kinds[(on, k)] = (dvk.stats.get("plan_start_reach_only", 0), dvk.stats.get("plan_start_full", 0))
    check("42 A: go_to from on, 0.6 and 1.5 yd off the graph: the same results and route files with "
          "plan_start_reach_only true and false (%s)" % [walks[(True, k)][0] for k in range(3)],
          all(walks[(True, k)] == walks[(False, k)] for k in range(3)) and
          all(walks[(True, k)][0] == "arrived" for k in range(3)))
    check("42 A: the first plans were reach tests with the key on and full searches with it off ((reach, full) per run: "
          "on %s, off %s)" % ([kinds[(True, k)] for k in range(3)], [kinds[(False, k)] for k in range(3)]),
          all(kinds[(True, k)][0] > 0 and kinds[(True, k)][1] == 0 for k in range(3)) and
          all(kinds[(False, k)][0] == 0 and kinds[(False, k)][1] > 0 for k in range(3)))


def _t42_report_first(check, tmp):
    """Round 42 (B): go_command on group 36's road with its scripted executor: the order of executor steps, result
    line and map builds; the data written; the late build failing."""
    class _Cap(object):
        def __init__(self, ev):
            self.ev = ev

        def write(self, s):
            for ln_ in str(s).splitlines():
                if ln_.strip():
                    self.ev.append(("out", ln_))

        def flush(self):
            pass

    def run(name, over=None, extra=None, fail_late=False, pre_cache=False, pending_hard=False):
        o_ = {"report_first_enabled": True}
        o_.update(over or {})
        mm, ex, dv, lp, dd, _b = _t36_setup(tmp, "r42b_" + name, False, (), extra=extra, over=o_)
        ev = []
        ob_ = mm.build

        def bld(*a, **k):
            ev.append(("build",))
            return ob_(*a, **k)
        mm.build = bld
        if fail_late:
            o_b = navmap.NavMap._build

            def bad_build(*a, **k):
                if any(e_[0] == "out" and e_[1].startswith("go: ") for e_ in ev):
                    raise RuntimeError("t42 late build fails")
                return o_b(mm, *a, **k)
            mm._build = bad_build
        if pre_cache:
            mm.build_cache_autosave = True
            mm.ensure()
            mm.save_build_cache()
            os.utime(mm.cache_path(), (1000000000.0, 1000000000.0))
        for nm_ in ("walk", "walkmode"):
            def wrap(f_, nm_=nm_):
                def g_(*a, **k):
                    r_ = f_(*a, **k)
                    ev.append(("exec", nm_))
                    if pending_hard and nm_ == "walk":
                        dv._pending_hard = HardStop("t42hard", "t42: a hard stop found after the leg")
                    return r_
                return g_
            setattr(ex, nm_, wrap(getattr(ex, nm_)))
        old = sys.stdout
        sys.stdout = _Cap(ev)
        try:
            rc = go_command(dv, mm, 180.0, 50.0, os.path.join(dd, "HUMAN_NEEDED.txt"), False)
        finally:
            sys.stdout = old
        return mm, ex, dv, _t42_logtext(lp), ev, rc, dd

    def order(ev):
        gi = [k for k, e_ in enumerate(ev) if e_[0] == "out" and e_[1].startswith("go: ")]
        wi = [k for k, e_ in enumerate(ev) if e_ == ("exec", "walk")]
        g_ = gi[0] if gi else -1
        lw = wi[-1] if wi else -1
        return {"go": g_, "builds_between": sum(1 for e_ in ev[lw + 1:g_] if e_ == ("build",)),
                "exec_after": [e_ for e_ in ev[g_ + 1:] if e_[0] == "exec"],
                "builds_after": sum(1 for e_ in ev[g_ + 1:] if e_ == ("build",)),
                "walkmode_before": any(e_ == ("exec", "walkmode") for e_ in ev[:g_]), "walks": len(wi)}
    mR, exR, dvR, ltR, evR, rcR, dR = run("on")
    oR = order(evR)
    check("42 B: report first, one clean leg: rc %d; no build between the last walk and the result line (%d), "
          "walkmode:run before it (%s), no executor step after it (%s), the build after it (%d); marker and build time "
          "logged" % (rcR, oR["builds_between"], oR["walkmode_before"], oR["exec_after"], oR["builds_after"]),
          rcR == 0 and oR["go"] > 0 and oR["builds_between"] == 0 and oR["walkmode_before"] and not oR["exec_after"]
          and oR["builds_after"] >= 1 and REPORT_FIRST_MARK in ltR and "report first: map build after the result line"
          in ltR and mR.built and not mR.build_postponed() and dvR.stats.get("report_first") == 1)
    mO, exO, dvO, ltO, evO, rcO, dO = run("off", over={"report_first_enabled": False})
    oO = order(evO)
    check("42 B: report_first_enabled false: today's order (the build before the result line %d, walkmode:run after it "
          "%s, no marker)" % (oO["builds_between"], oO["exec_after"]),
          rcO == 0 and oO["builds_between"] >= 1 and oO["exec_after"] == [("exec", "walkmode")] and
          REPORT_FIRST_MARK not in ltO and not dvO.stats.get("report_first"))
    mR.ensure()
    mO.ensure()
    files = ("walked.tsv", "legs.tsv", "contacts.tsv", "stepdown.tsv", "jumps.tsv", "stalls.tsv", "closed_places.tsv",
             "open.tsv", "void.tsv", "mmwater.tsv")
    diff = [fn for fn in files if (os.path.isfile(os.path.join(dR, fn)) or os.path.isfile(os.path.join(dO, fn))) and
            (not os.path.isfile(os.path.join(dR, fn)) or not os.path.isfile(os.path.join(dO, fn)) or
             _t26_norm_file(os.path.join(dR, fn)) != _t26_norm_file(os.path.join(dO, fn)))]
    bad = _t26_same_map(mR, mO)
    check("42 B: the same data files (different: %s) and the same map (%s) on and off" % (diff, bad or "same"),
          not diff and not bad)
    for nm_, ex_x, why in (("contact", {1: {"contact": "slide"}}, "a contact"),
                           ("fight", {1: {"combat_ms": "1500", "combat_at": "60.0000,50.0000"}}, "a fight seen")):
        mX, exX, dvX, ltX, evX, rcX, dX = run(nm_, extra=ex_x)
        oX = order(evX)
        check("42 B: a last leg with %s: built before the result line as today (%d), no marker" % (
            why, oX["builds_between"]),
              rcX == 0 and oX["builds_between"] >= 1 and REPORT_FIRST_MARK not in ltX)
    mH, exH, dvH, ltH, evH, rcH, dH = run("hard", pending_hard=True)
    hi_ = [k for k, e_ in enumerate(evH) if e_[0] == "out" and e_[1].startswith("HARD STOP (t42hard)")]
    wi_ = [k for k, e_ in enumerate(evH) if e_ == ("exec", "walk")]
    check("42 B: a hard stop pending after a clean last leg: rc %d, built before the HARD STOP line (%d build(s) after the "
          "walk, before the line), safety_latch.json written (%s, no legacy hn %s), no marker, not left postponed" % (
              rcH, sum(1 for e_ in evH[(wi_[-1] if wi_ else 0):(hi_[0] if hi_ else 0)] if e_ == ("build",)),
              os.path.isfile(os.path.join(dH, "safety_latch.json")),
              not os.path.exists(os.path.join(dH, "HUMAN_NEEDED.txt"))),
          rcH == 3 and hi_ and wi_ and any(e_ == ("build",) for e_ in evH[wi_[-1]:hi_[0]]) and
          os.path.isfile(os.path.join(dH, "safety_latch.json")) and
          not os.path.exists(os.path.join(dH, "HUMAN_NEEDED.txt")) and REPORT_FIRST_MARK not in ltH and
          not mH.build_postponed())
    mK, exK, dvK, ltK, evK, rcK, dK = run("kept", over={"leg_seed_yd": 100.0, "leg_max_yd": 100.0})
    oK = order(evK)
    mKo, exKo, dvKo, ltKo, evKo, rcKo, dKo = run("kept_off", over={"leg_seed_yd": 100.0, "leg_max_yd": 100.0,
                                                                   "report_first_enabled": False})
    mK.ensure()
    mKo.ensure()
    diffK = [fn for fn in files if os.path.isfile(os.path.join(dK, fn)) and os.path.isfile(os.path.join(dKo, fn)) and
             _t26_norm_file(os.path.join(dK, fn)) != _t26_norm_file(os.path.join(dKo, fn))]
    ltk_same = _t42_logtext(os.path.join(dK, "last_track.json")) == _t42_logtext(os.path.join(dKo, "last_track.json"))
    check("42 B: a route cut into %d legs with the kept plan: no build between the last walk and the result line (%d), "
          "no executor step after it; the same data files (different: %s) and map (%s) as with report first off; "
          "last_track.json the same: %s (may differ: judged on the map before the earlier leg)" % (
              oK["walks"], oK["builds_between"], diffK, _t26_same_map(mK, mKo) or "same", ltk_same),
          rcK == 0 and oK["walks"] >= 2 and oK["builds_between"] == 0 and not oK["exec_after"] and
          "kept plan" in ltK and not diffK and not _t26_same_map(mK, mKo))
    # the late build fails: the result stands, the cache from before is kept, a fresh map builds the same map
    mF, exF, dvF, ltF, evF, rcF, dF = run("fail", fail_late=True, pre_cache=True)
    cp_ = mF.cache_path()
    mt0 = os.stat(cp_).st_mtime if os.path.isfile(cp_) else None
    sv_ = mF.save_build_cache_quietly()
    mt1 = os.stat(cp_).st_mtime if os.path.isfile(cp_) else None
    fresh = navmap.NavMap(9936, mapdir=dF, scale=(2.0, 2.0))
    fresh.build()
    full_ = navmap.NavMap(9936, mapdir=dF, scale=(2.0, 2.0))
    full_.build_cache_enabled = False
    full_.build()
    check("42 B: the build after the result line fails: rc %d, logged (%s), no cache written (save %s, cache time %s -> "
          "%s); a new map from the old cache builds the same map as a build from scratch (%s)" % (
              rcF, "the map build after the result line failed" in ltF, sv_, mt0, mt1,
              _t26_same_map(fresh, full_) or "same"),
          rcF == 0 and "the map build after the result line failed (RuntimeError" in ltF and sv_ is None and
          mt0 == mt1 == 1000000000.0 and fresh.build_info.get("cache_loaded") and not _t26_same_map(fresh, full_) and
          any(e_[0] == "out" and e_[1].startswith("go: arrived") for e_ in evF))
    # postpone basics
    calls = []
    obm = mR.build

    def cnt(*a, **k):
        calls.append(1)
        return obm(*a, **k)
    mR.build = cnt
    ok1 = mR.postpone_build(True)
    mR.built = False
    mR.ensure()
    n_post = len(calls)
    mR.build()
    n_expl = len(calls)
    mR.postpone_build(False)
    mR.built = False
    mR.ensure()
    nm2 = navmap.NavMap(9936, mapdir=dR, scale=(2.0, 2.0))
    check("42 B: postpone_build: set on a map built here (%s); ensure() does not build while set (%d), build() does (%d); "
          "cleared, ensure() builds (%d); refused on a map not built here (%s)" % (
              ok1, n_post, n_expl, len(calls), nm2.postpone_build(True)),
          ok1 and n_post == 0 and n_expl == 1 and len(calls) == 2 and not nm2.postpone_build(True) and
          not nm2.build_postponed())
    _t42_review_b(check, tmp)


def _t42_review_b(check, tmp):
    """Round 42 (review): each condition of report_first_leg, the clearing of a postponed build at the top of the leg
    loop, and evaluate_jumps while the build is postponed."""
    import types
    dd = os.path.join(tmp, "r42rb")
    mm = _t18_map(dd, [[(100.0, 100.0), (200.0, 100.0)]], mapid=9946)
    cfg = default_config()
    cfg["explore_enabled"] = False
    ex = _Fake16(os.path.join(dd, "exec"), 9946, (60.0, 50.0), [])
    dv = Driver(mm, ex, Log(os.path.join(dd, "drive.log"), echo=False), cfg, dd)
    dv.pos = (60.0, 50.0, 0.0)
    dv._report_first_cmd = True
    P = types.SimpleNamespace(explore_partial=False)
    ok_res = {"result": "arrived"}

    def rf(res=None, mode="known ground", full=True, forced=False, P_=P):
        return dv.report_first_leg(dict(ok_res, **(res or {})), mode, full, forced, P_)
    cases = [("clean", rf(), True),
             ("not the route's end (full false)", rf(full=False), False),
             ("forced", rf(forced=True), False),
             ("a connector leg", rf(mode="connector"), False),
             ("explore_partial", rf(P_=types.SimpleNamespace(explore_partial=True)), False),
             ("a stall result", rf({"result": "stall"}), False),
             ("a contact", rf({"contact": "slide"}), False),
             ("combat_end", rf({"combat_end": "1"}), False),
             ("combat_ms", rf({"combat_ms": "800"}), False),
             ("a reflex jump (stall_jump_at)", rf({"stall_jump_at": "70.0000,50.0000"}), False),
             ("a failed reflex jump (stall_jump_failed)", rf({"stall_jump_failed": "1"}), False)]
    dv._report_first_cmd = False
    cases.append(("not a go command", rf(), False))
    dv._report_first_cmd = True
    dv.cfg["report_first_enabled"] = False
    cases.append(("report_first_enabled false", rf(), False))
    dv.cfg["report_first_enabled"] = True
    bad = [(nm_, got_) for nm_, got_, want_ in cases if bool(got_) != want_]
    check("42 B: report_first_leg: true only for the clean last leg of a go (%d cases; wrong: %s)" % (len(cases), bad),
          not bad)
    # a postponed build that reaches the top of the leg loop (any leg that loops on) is built before the next plan
    ev = []
    ob_ = mm.build

    def bld(*a, **k):
        ev.append("build")
        return ob_(*a, **k)
    mm.build = bld
    ow_ = ex.walk

    def wlk(*a, **k):
        ev.append("walk")
        return ow_(*a, **k)
    ex.walk = wlk
    mm.ensure()
    dv._report_first_cmd = False    # not a go: nothing may postpone the build of the legs walked here
    pp_ = mm.postpone_build(True)
    mm.built = False
    st_, _in = dv.go_to((90.0, 50.0), dv.new_budget(), "t42rb", final_walk=False)
    w0 = ev.index("walk") if "walk" in ev else len(ev)
    check("42 B: a postponed build at the top of the leg loop: cleared and built before the first walk (%s; events %s; "
          "postponed after: %s)" % (st_, ev[:4], mm.build_postponed()),
          pp_ and st_ == "arrived" and "build" in ev[:w0] and not mm.build_postponed())
    # evaluate_jumps with a new jump record: built at once as before, only marked unbuilt while postponed
    res = {}
    for post in (False, True):
        dj = os.path.join(tmp, "r42rb_j%d" % post)
        mj = _t18_map(dj, [[(100.0, 100.0), (200.0, 100.0)]], mapid=9947)
        dvj = Driver(mj, _Fake16(os.path.join(dj, "exec"), 9947, (60.0, 50.0), []),
                     Log(os.path.join(dj, "drive.log"), echo=False), dict(cfg), dj)
        dvj.pos = (60.0, 50.0, 0.0)
        dvj._leg_jumps = lambda leg: [(1, (150.0, 100.0), 0.0)]
        n_ = []
        obj_ = mj.build

        def bj(*a, **k):
            n_.append(1)
            return obj_(*a, **k)
        mj.build = bj
        if post:
            mj.postpone_build(True)
        dvj.evaluate_jumps([], {"result": "arrived"}, "t42j")
        res[post] = (len(n_), bool(mj.built), len(navmap.read_tsv(mj.path("jumps.tsv"))))
        mj.postpone_build(False)
    check("42 B: evaluate_jumps with a new jump record ((builds, built, rows) not postponed %s, postponed %s): the "
          "postponed map is only marked unbuilt" % (res[False], res[True]),
          res[False][0] == 1 and res[False][2] == 1 and res[True][0] == 0 and not res[True][1] and res[True][2] == 1)


def _t42_cache_skip(check, tmp):
    """Round 42 (C): the build cache is written again only when the inputs of the build changed."""
    import weakref
    dd = os.path.join(tmp, "r42c")
    _t25_map(dd, [[(100.0, 100.0), (200.0, 100.0)]], seed_passes=[[(100.0, 100.0), (200.0, 100.0)]], mapid=9945)

    def nm(skip=True):
        m_ = navmap.NavMap(9945, mapdir=dd, scale=(2.0, 2.0))
        m_.build_cache_autosave = True
        m_.build_cache_skip_unchanged = skip
        return m_
    OLD = 1000000000.0
    m1 = nm()
    m1.build()
    p1 = m1.save_build_cache()
    os.utime(p1, (OLD, OLD))
    m2 = nm()
    m2.build()
    s2 = m2.save_build_cache_quietly()
    t2 = os.stat(p1).st_mtime
    m2b = nm()
    m2b.build()
    navmap._save_at_exit(weakref.ref(m2b))
    t2b = os.stat(p1).st_mtime
    m2c = nm(skip=False)
    m2c.build()
    m2c.save_build_cache()
    t2c = os.stat(p1).st_mtime
    os.utime(p1, (OLD, OLD))
    check("42 C: nothing changed: the next process loads the cache and does not write it again (save %s, at exit too: "
          "%s, unchanged=%s); build_cache_skip_unchanged false writes it (%s)" % (
              s2 is not None, t2b == OLD, m2.build_info.get("cache_inputs_unchanged"), t2c != OLD),
          s2 is not None and t2 == OLD and t2b == OLD and m2.build_info.get("cache_loaded") and
          m2.build_info.get("cache_inputs_unchanged") and t2c != OLD)
    with open(os.path.join(dd, "walked.tsv"), "a", encoding="utf-8", newline="\n") as f:
        f.write("exec:t42c:1:0\t2000.000\t75.0000\t50.0000\texec\t0x20007\n")
    m3 = nm()
    m3.build()
    m3.save_build_cache()
    t3 = os.stat(p1).st_mtime
    os.utime(p1, (OLD, OLD))
    m4 = nm()
    m4.build()
    m4.built = False
    m4.build()
    m4.save_build_cache()
    t4 = os.stat(p1).st_mtime
    os.utime(p1, (OLD, OLD))
    m5 = nm()

    def boom(*a, **k):
        raise RuntimeError("t42 build fails")
    m5._build = boom
    try:
        m5.build()
        r5 = "no error"
    except RuntimeError:
        r5 = "raised"
    m5.built_once = True
    s5 = m5.save_build_cache()
    t5 = os.stat(p1).st_mtime
    check("42 C: one appended row: written (%s); a second build in the same process: written (%s); a build that fails "
          "(%s): nothing written (%s, %s)" % (t3 != OLD, t4 != OLD, r5, s5, t5 == OLD),
          t3 != OLD and t4 != OLD and r5 == "raised" and s5 is None and t5 == OLD)
    # round 42 (review): the driver's bookkeeping files (no build reads them) do not count as inputs
    m6 = nm()
    m6.build()
    m6.save_build_cache()
    os.utime(p1, (OLD, OLD))
    for fn in ("targets.tsv", "spots.tsv", "learned_spots.tsv", "demo_stands.tsv", "patrols.tsv", "surveyed.tsv",
               "detours.tsv", "water_passes.tsv", "slow_jump_off.tsv", "seed_spots.tsv"):
        with open(os.path.join(dd, fn), "a", encoding="utf-8", newline="\n") as f:
            f.write("t\tx\n1\t2\n")
    m7 = nm()
    m7.build()
    m7.save_build_cache_quietly()
    t7 = os.stat(p1).st_mtime
    with open(os.path.join(dd, "nogo.tsv"), "a", encoding="utf-8", newline="\n") as f:
        f.write("")
    os.utime(os.path.join(dd, "nogo.tsv"), None)
    m8 = nm()
    m8.build()
    m8.save_build_cache_quietly()
    t8 = os.stat(p1).st_mtime
    check("42 C: targets.tsv and the other bookkeeping files rewritten: the cache is not written (%s, unchanged=%s); "
          "nogo.tsv touched: written (%s)" % (t7 == OLD, m7.build_info.get("cache_inputs_unchanged"), t8 != OLD),
          t7 == OLD and m7.build_info.get("cache_inputs_unchanged") and t8 != OLD)


class _Fake44(_Fake33):
    """Round 44: the scripted executor of group 33 whose walkmode answers the state it was asked for (verified=1)."""

    def walkmode(self, mode):
        self.events.append("walkmode:" + mode)
        self.wm_calls += 1
        return self._res("walkmode", self.wm_result, {"state": mode, "verified": "1"})


def run_tests_44(check, tmp):
    """Round 44: (1) a slow first jump near the leg start gets no walkmode:run, a slow jump refused before the tap
    keeps its flag; (3) record_target keeps silent, the stuck rule and 'known ground only'; (4) a look round answering
    notsent waits and looks again; (5) a patrol target seen standing still: one walk on known ground; (7) the second
    interact2 at a proven spot after a skipped label; (9) a silent revisit with the hard target is a reached revisit.
    Synthetic maps and scripted executors; faked time."""
    _t44_slow_first(check, tmp)
    _t44_record_stuck(check, tmp)
    _t44_look_notsent(check, tmp)
    _t44_patrol_still(check, tmp)
    _t44_spot_retry(check, tmp)
    _t44_revisit_silent(check, tmp)
    d_ = DEFAULT_CONFIG
    keys_ = {"jump_slow_first_walk": True, "jump_slow_first_walk_yd": 2.5, "jump_slow_refused_keep": True,
             "jump_slow_refused_split": 4.5,
             "record_keep_silent": True, "stuck_noroute_known_only": True, "stuck_noroute_conn_nodes_max": 50,
             "look_notsent_retries": 3, "look_notsent_wait_s": 5.0, "patrol_still_walk": True, "patrol_still_deg": 3.0,
             "patrol_still_width_frac": 0.25, "patrol_still_d_yd": 3.0, "patrol_still_short_yd": 4.0,
             "patrol_still_route_mult": 3.0, "patrol_still_route_add_yd": 20.0, "patrol_still_snap_yd": 3.0,
             "spot_skip_retry": True, "spot_skip_retry_wait_s": 2.0, "revisit_silent_ok": True}
    bad_ = [k_ for k_, v_ in keys_.items() if d_.get(k_) != v_]
    check("44: config defaults of the round-44 keys (wrong or missing: %s)" % (bad_ or "none"), not bad_)


def run_tests_46(check, tmp):
    """Round 46: (1) the approach corridor passes over minimap water an own clean walk crosses or seen only from far,
    and still blocks on minimap water nobody walked seen from near; (3) a silent battlemaster on the hard target stays
    silent; (4) the run/walk toggle is recorded dead only from enough rows over enough legs, never from a doubtful leg.
    Synthetic maps and scripted executors."""
    _t46_water(check, tmp)
    _t46_roles(check, tmp)
    _t46_toggle(check, tmp)
    d_ = DEFAULT_CONFIG
    keys_ = {"approach_water_walked_ok": True, "approach_water_walked_yd": 1.0, "approach_water_far_yd": 0.0,
             "window_roles_silent_ok": ["battlemaster"], "window_roles_silent_need_hard": True,
             "walk_toggle_dead_min_rows": 40, "walk_toggle_dead_min_legs": 2, "walk_toggle_dead_skip_doubtful": True}
    bad_ = [k_ for k_, v_ in keys_.items() if d_.get(k_) != v_]
    check("46: config defaults of the round-46 keys (wrong or missing: %s)" % (bad_ or "none"), not bad_)


def _t46_water(check, tmp):
    """Round 46 (1): 1301 at 03:35:23 on 2026-11-26 ('water on the line (minimap water (mmwater.tsv), ...)')."""
    dd = os.path.join(tmp, "r46_water")
    mm = _t30_map(dd, None, [("4601", "One", 101.0, 44.0)])

    def pct(xy, yy):
        return mm.to_pct(xy, yy)

    def cell_pt(xy, yy):
        # the middle of the cell of (xy, yy) yards, in map units, and that cell
        c_ = mm.cell_of_yd(xy, yy)
        return pct(c_[0] + 0.5, c_[1] + 0.5), c_
    # three water cells, each on its own 11 yd approach line: walked across (near), nobody walked (near), far only
    pW, cW = cell_pt(405.0, 405.0)
    pN, cN = cell_pt(405.0, 425.0)
    pF, cF = cell_pt(405.0, 445.0)
    mm.log_mmwater([(pW[0], pW[1], 5.0), (pN[0], pN[1], 5.0)], "t46:near")
    mm.log_mmwater([(pF[0], pF[1], 40.0)], "t46:far")
    a_ = pct(cW[0] + 0.5, cW[1] - 5.0)
    b_ = pct(cW[0] + 0.5, cW[1] + 6.0)
    mm.log_walked("exec:t46:1", [(4000.0 + k * 0.1, a_[0] + (b_[0] - a_[0]) * k / 20.0,
                                  a_[1] + (b_[1] - a_[1]) * k / 20.0, "0x20007") for k in range(21)])
    mm.built = False
    mm.ensure()

    def drv(name, over=None):
        c_ = default_config()
        c_["explore_enabled"] = False
        c_.update(over or {})
        lp = os.path.join(dd, "drive_%s.log" % name)
        dv = Driver(mm, _Fake30(os.path.join(dd, "exec_" + name), 9946, (100.0, 50.0), []), Log(lp, echo=False), c_,
                    dd)
        return dv, lp

    def line(c_):
        return pct(c_[0] - 4.5, c_[1] + 0.5), pct(c_[0] + 6.5, c_[1] + 0.5)
    # round 46 review: the far rule is off by default (approach_water_far_yd 0): the far-only cell blocks
    dv0, _lp0 = drv("default")
    d0F = dv0.approach_block(*line(cF))
    check("46 1: default (approach_water_far_yd 0): far-only minimap water still blocks (%s)" % d0F,
          bool(d0F) and d0F.startswith("water on the line"))
    dvA, lpA = drv("on", {"approach_water_far_yd": 25.0})
    bW, bN, bF = [dvA.approach_block(*line(c_)) for c_ in (cW, cN, cF)]
    ltA = _t44_logtext(lpA)
    check("46 1: walked-across minimap water on the line does not block (%s), far-only minimap water does not block "
          "(%s), one log line per cell passed over (%d); minimap water nobody walked, seen from near, still blocks (%s)" % (
              bW, bF, ltA.count("approach corridor: minimap water cell at"), bN),
          bW is None and bF is None and ltA.count("approach corridor: minimap water cell at") >= 2 and
          "approach_water_walked_ok" in ltA and "approach_water_far_yd" in ltA and
          bool(bN) and bN.startswith("water on the line"))
    dvB, lpB = drv("off", {"approach_water_walked_ok": False, "approach_water_far_yd": 0.0})
    oW, oN, oF = [dvB.approach_block(*line(c_)) for c_ in (cW, cN, cF)]
    check("46 1: off (approach_water_walked_ok False, approach_water_far_yd 0): all three block as before (%s / %s / "
          "%s), no pass line (%d)" % (oW, oN, oF, _t44_logtext(lpB).count("approach corridor: minimap water")),
          all(bool(x_) and x_.startswith("water on the line") for x_ in (oW, oN, oF)) and
          _t44_logtext(lpB).count("approach corridor: minimap water") == 0)
    dvC, _lpC = drv("farbig", {"approach_water_far_yd": 30.0})
    fC = dvC.approach_block(*line(cF))
    check("46 1: approach_water_far_yd above navmap.MM_NEAR_YD (30): the far set cannot answer it, the far cell blocks "
          "(%s)" % fC, bool(fC) and fC.startswith("water on the line"))
    # a water.tsv (swim) cell on a walked line keeps blocking: only minimap water is passed over
    mm.log_water([(pW[0], pW[1], 0.5)], "swim", "t46:swim")
    mm.built = False
    mm.ensure()
    dvD, _lpD = drv("swim")
    sD = dvD.approach_block(*line(cW))
    check("46 1: swim water (water.tsv) on the walked line still blocks (%s)" % sD,
          bool(sD) and sD.startswith("water on the line"))


def _t46_roles(check, tmp):
    """Round 46 (3): 14991 at 03:26:49 ('failed silent, but its roles (battlemaster) promise a window')."""
    dd = os.path.join(tmp, "r46_roles")
    TG = [("4611", "Bm", 101.0, 44.0), ("4612", "BmVendor", 101.0, 40.0), ("4613", "Bm2", 101.0, 36.0),
          ("4614", "Bm3", 101.0, 30.0)]
    mm = _t30_map(dd, None, TG)
    targets = read_targets(mm)
    roles = {"4611": "battlemaster", "4612": "battlemaster,vendor", "4613": "battlemaster", "4614": "battlemaster"}
    for t_ in targets:
        t_["roles"] = roles[t_["npc_id"]]
    write_targets(mm, targets)
    targets = read_targets(mm)

    def drv(name, over=None):
        c_ = default_config()
        c_["explore_enabled"] = False
        c_.update(over or {})
        lp = os.path.join(dd, "drive_%s.log" % name)
        return Driver(mm, _Fake30(os.path.join(dd, "exec_" + name), 9947, (100.0, 50.0), []), Log(lp, echo=False),
                      c_, dd), lp

    def tg(nid):
        return [t_ for t_ in targets if t_["npc_id"] == nid][0]
    dv, lp = drv("on")
    dv.record_target(tg("4611"), "silent", "interact", "", {}, hard_target_ok=True)
    dv.record_target(tg("4612"), "silent", "interact", "", {}, hard_target_ok=True)
    dv.record_target(tg("4613"), "silent", "interact", "", {}, hard_target_ok=False)
    dvO, _lpO = drv("off", {"window_roles_silent_ok": []})
    dvO.record_target(tg("4614"), "silent", "interact", "", {}, hard_target_ok=True)
    st = dict((n_, tg(n_)["state"]) for n_ in ("4611", "4612", "4613", "4614"))
    check("46 3: battlemaster silent on the hard target -> silent (%s); with another window role (vendor) -> failed "
          "(%s); not the hard target -> failed (%s); window_roles_silent_ok [] -> failed as before (%s)" % (
              st["4611"], st["4612"], st["4613"], st["4614"]),
          st == {"4611": "silent", "4612": "failed", "4613": "failed", "4614": "failed"} and
          "are in window_roles_silent_ok" in _t44_logtext(lp))
    t5 = dict(tg("4613"))
    t5["state"] = "todo"
    dvN, _lpN = drv("nohard", {"window_roles_silent_need_hard": False})
    dvN.record_target(t5, "silent", "interact", "", {}, hard_target_ok=False)
    check("46 3: window_roles_silent_need_hard False: battlemaster silent without the hard target -> silent (%s)" %
          t5["state"], t5["state"] == "silent")


def _t46_toggle(check, tmp):
    """Round 46 (4): 02:00:51 in menu_batch_fast2_1126_01 (a 4.9 yd detour after a stall, 9 rows, run_assumed)."""
    dd = os.path.join(tmp, "r46_toggle")
    mm = _t30_map(dd, None, [("4621", "One", 101.0, 44.0)])

    def drv(name, over=None):
        c_ = default_config()
        c_["explore_enabled"] = False
        c_["prefix_steps"] = ["navchar:123456", "navset:keyrunwalk:NUMDIV"]
        c_.update(over or {})
        lp = os.path.join(dd, "drive_%s.log" % name)
        dv = Driver(mm, _Fake30(os.path.join(dd, "exec_" + name), 9948, (100.0, 50.0), []), Log(lp, echo=False), c_,
                    dd)
        dv._walk_toggle_path = os.path.join(dd, "wt_%s.json" % name)
        dv.leg_no = 1
        return dv, lp

    def leg(dv, n, res, mode="known ground"):
        dv.note_walk_toggle(n, "t46", res, mode=mode)
        dv.leg_no += 1
        return dv.walk_toggle_dead()
    STALL = {"result": "stall", "walkmode": ""}
    DET = {"result": "edgeahead", "walkmode": "run_assumed"}
    ARR = {"result": "arrived", "walkmode": ""}
    dA, lpA = drv("case")
    a0 = leg(dA, 0, STALL)
    a1 = leg(dA, 9, DET, "detour")
    check("46 4: the 02:00:51 case (a 9-row run_assumed detour after a stall): not recorded dead (%s), a log line "
          "says why (%s)" % (a1, "not counted against the run/walk toggle" in _t44_logtext(lpA)),
          not a0 and not a1 and "not counted against the run/walk toggle" in _t44_logtext(lpA))
    dO, _lpO = drv("old", {"walk_toggle_dead_min_rows": 2, "walk_toggle_dead_min_legs": 1,
                           "walk_toggle_dead_skip_doubtful": False})
    leg(dO, 0, STALL)
    o1 = leg(dO, 9, DET, "detour")
    check("46 4: old values (2, 1, False): the same leg records dead as before (%s)" % o1, o1)
    dB, _lpB = drv("sum")
    b1 = leg(dB, 25, ARR)
    b2 = leg(dB, 20, ARR)
    dS, _lpS = drv("single")
    s1 = leg(dS, 60, ARR)
    dT, _lpT = drv("afterstall")
    leg(dT, 0, STALL)
    t1 = leg(dT, 50, ARR)
    t2 = leg(dT, 50, {"result": "arrived", "walkmode": "run_assumed"})
    check("46 4: 25 then 20 rows over two clean legs: dead only after the second (%s, %s); 60 rows in one leg: not "
          "dead (%s); 50 rows right after a stall / with run_assumed: not dead (%s, %s)" % (b1, b2, s1, t1, t2),
          not b1 and b2 and not s1 and not t1 and not t2)


def run_tests_45(check, tmp):
    """Round 45: (1) the pocket streak (pocket_stop_after targets in a row with 0 legs, not reached, from one place,
    known ground not reaching: hard stop pocket, rows restored; a walked leg or another place breaks it; 0 = off);
    (3) an explore leg that starts indoors carries no jump points and gets navset:stalljump:0; an airborne time above
    explore_drop_ms after it ends the target explore_dropped. Synthetic maps and scripted executors."""
    _t45_pocket(check, tmp)
    _t45_explore(check, tmp)
    d_ = DEFAULT_CONFIG
    keys_ = {"pocket_stop_after": 3, "pocket_same_yd": 1.0, "explore_no_jump_indoors": True, "explore_drop_ms": 700,
             "explore_drop_jump_ms": 900}
    bad_ = [k_ for k_, v_ in keys_.items() if d_.get(k_) != v_]
    check("45: config defaults of the round-45 keys (wrong or missing: %s)" % (bad_ or "none"), not bad_)


class _FakePrio47(object):
    """Round 47: a stand-in for _OwnPrioApi (get_class / set_class), counting the calls."""

    def __init__(self, cur=0x20, get_err=0, set_err=0):
        self.cur = cur
        self.get_err = get_err
        self.set_err = set_err
        self.sets = []
        self.gets = 0

    def get_class(self):
        self.gets += 1
        return (0, self.get_err) if self.get_err else (self.cur, 0)

    def set_class(self, c):
        self.sets.append(c)
        if self.set_err:
            return False, self.set_err
        self.cur = c
        return True, 0


def run_tests_47(check, tmp):
    """Round 47: (C1) the driver lowers its own priority after a report-first result line (rank table, never raised,
    unknown values untouched, env before config, a real typed call on the own process); (C3) the build time lines; the
    round-42 order (go: -> priority line -> marker -> late build) and the readers of 'go:' lines unchanged."""
    import re
    env_old = os.environ.pop(PRIO_ENV, None)
    try:
        _t47_prio(check)
        _t47_go(check, tmp)
        _t47_cache_line(check, tmp)
    finally:
        os.environ.pop(PRIO_ENV, None)
        if env_old is not None:
            os.environ[PRIO_ENV] = env_old
    tail = build_info_tail(type("M", (), {"build_info": {"graph_build": "incremental", "build_ms": 2500,
                                                           "against_ms": 300,
                                                           "graph_changed_cells": {"nodes_kept": 10, "nodes_old": 12,
                                                                                   "nodes_new": 14, "hash_cells": 3,
                                                                                   "obstacle_cells": 1}}})(), 3.0)
    ln_ = "report first: map build after the result line: 3.0 s" + tail
    m_ = re.search(r"report first: map build after the result line: ([\d.]+) s", ln_)
    check("47 C3a: the late build tail (%s); the number still parses (%s)" % (tail, m_.group(1) if m_ else None),
          m_ is not None and m_.group(1) == "3.0" and "nodes kept 10 of 14 (old 12)" in tail and
          "build 2.5 s, against 0.3 s, other 0.5 s" in tail)
    check("47 C3a: no build info -> no tail ('%s'); a broken object -> no tail ('%s')" % (
        build_info_tail(type("M", (), {"build_info": {}})(), 1.0), build_info_tail(None, 1.0)),
          build_info_tail(type("M", (), {"build_info": {}})(), 1.0) == "" and build_info_tail(None, 1.0) == "")


def _t47_prio(check):
    cases = [  # (name, start class, cfg, env, expected prefix, expected sets)
        ("Normal -> BelowNormal", 0x20, {}, None, "lowered: BelowNormal", [0x4000]),
        ("AboveNormal -> BelowNormal", 0x8000, {}, None, "lowered: BelowNormal", [0x4000]),
        ("High -> BelowNormal", 0x80, {}, None, "lowered: BelowNormal", [0x4000]),
        ("RealTime -> BelowNormal", 0x100, {}, None, "lowered: BelowNormal", [0x4000]),
        ("BelowNormal stays", 0x4000, {}, None, "left: BelowNormal", []),
        ("Idle stays (never raised)", 0x40, {}, None, "left: Idle", []),
        ("unknown class untouched", 0x1234, {}, None, "not lowered: unknown class value 0x1234", []),
        ("idle from config, Normal -> Idle", 0x20, {"report_first_priority": "idle"}, None, "lowered: Idle", [0x40]),
        ("idle wanted, BelowNormal -> Idle", 0x4000, {"report_first_priority": "idle"}, None, "lowered: Idle", [0x40]),
        ("off in config", 0x20, {"report_first_priority": "off"}, None, "not lowered: off (report_first_priority)",
         []),
        ("env off beats config idle", 0x20, {"report_first_priority": "idle"}, "off",
         "not lowered: off (NAVDRIVE_REPORT_FIRST_PRIO)", []),
        ("env idle beats config off", 0x20, {"report_first_priority": "off"}, "idle", "lowered: Idle", [0x40]),
        ("unknown setting", 0x20, {"report_first_priority": "background"}, None, "not lowered: unknown setting", []),
    ]
    bad = []
    for (nm, cur, cfg, ev, want, sets) in cases:
        api = _FakePrio47(cur)
        if ev is None:
            os.environ.pop(PRIO_ENV, None)
        else:
            os.environ[PRIO_ENV] = ev
        txt = own_priority_text(cfg, api)
        if not txt.startswith(want) or api.sets != sets:
            bad.append((nm, txt, api.sets))
    os.environ.pop(PRIO_ENV, None)
    check("47 C1: %d priority cases (rank table, never raised, unknown untouched, env before config, off; wrong: %s)" % (
        len(cases), bad or "none"), not bad)
    a1 = _FakePrio47(0x20, get_err=6)
    t1 = own_priority_text({}, a1)
    a2 = _FakePrio47(0x20, set_err=5)
    t2 = own_priority_text({}, a2)
    check("47 C1: a failed GetPriorityClass (%s) and SetPriorityClass (%s) are reported, nothing raised" % (t1, t2),
          t1 == "not lowered: GetPriorityClass failed (error 6)" and t2.startswith("not lowered: SetPriorityClass "
                                                                                    "failed (error 5; still Normal)"))
    o_api = own_prio_api
    try:
        globals()["own_prio_api"] = lambda: None
        t3 = own_priority_text({}, None)
    finally:
        globals()["own_prio_api"] = o_api
    check("47 C1: no API (not Windows): '%s'" % t3, t3 == "not lowered: not Windows")

    # Driver.lower_own_priority: the line, a raising API, the stats key
    class _Boom(object):
        def get_class(self):
            raise OSError("t47 boom")
    lines = []
    d_ = Driver.__new__(Driver)
    d_.cfg = {}
    d_.stats = {}
    d_.log = lines.append
    d_._prio_api = _Boom()
    r_ = d_.lower_own_priority()
    d_._prio_api = _FakePrio47(0x20)
    r2 = d_.lower_own_priority()
    check("47 C1: lower_own_priority never raises (%s) and logs one line with the fixed prefix (%s)" % (r_, r2),
          r_.startswith(REPORT_FIRST_PRIO + "not lowered: OSError") and r2.startswith(REPORT_FIRST_PRIO + "lowered: ")
          and lines == [r_, r2] and d_.stats.get("own_priority") == "lowered")
    # review M1: a real typed call on the own process that runs at any runner priority (a no-op set to the current
    # class). This only touches the test process itself.
    if os.name == "nt":
        api = _OwnPrioApi()
        cur, err = api.get_class()
        ok, err2 = api.set_class(cur) if cur else (False, -1)
        cur2, _e = api.get_class()
        print("     47 real call: GetPriorityClass 0x%x (%s, err %d), SetPriorityClass(same) %s (err %d), after 0x%x" % (
            cur, prio_name(cur) if cur else "-", err, ok, err2, cur2))
        check("47 C1 (review M1): the typed kernel32 calls work on this process: GetPriorityClass 0x%x != 0, "
              "SetPriorityClass(the same class) ok %s, class unchanged 0x%x" % (cur, ok, cur2),
              cur != 0 and ok and cur2 == cur)
    else:
        check("47 C1: not Windows: own_prio_api() is None", own_prio_api() is None)


def _t47_go(check, tmp):
    import re
    rx_go = re.compile(r"^(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d )?go: ([a-z_]+)(?: \((.*)\))?\s*$", re.M)  # navmenu RX_GO

    class _Cap(object):
        def __init__(self, ev):
            self.ev = ev

        def write(self, s):
            for ln_ in str(s).splitlines():
                if ln_.strip():
                    self.ev.append(("out", ln_))

        def flush(self):
            pass

    def run(name, over=None, prio=0x20):
        o_ = {"report_first_enabled": True}
        o_.update(over or {})
        mm, ex, dv, lp, dd, _b = _t36_setup(tmp, "r47_" + name, False, (), over=o_)
        ev = []
        ol = dv.log

        def lg(msg):
            ev.append(("log", msg))
            ol(msg)
        dv.log = lg
        api = _FakePrio47(prio)
        dv._prio_api = api
        for nm_ in ("walk", "walkmode"):
            def wrap(f_, nm_=nm_):
                def g_(*a, **k):
                    r_ = f_(*a, **k)
                    ev.append(("exec", nm_))
                    return r_
                return g_
            setattr(ex, nm_, wrap(getattr(ex, nm_)))
        had_build = "build" in mm.__dict__
        old = sys.stdout
        sys.stdout = _Cap(ev)
        try:
            rc = go_command(dv, mm, 180.0, 50.0, os.path.join(dd, "HUMAN_NEEDED.txt"), False)
        finally:
            sys.stdout = old
        return mm, dv, ev, rc, api, had_build

    def idx(ev, pred):
        for k, e_ in enumerate(ev):
            if pred(e_):
                return k
        return -1
    mR, dvR, evR, rcR, apiR, hbR = run("on")
    gi = idx(evR, lambda e_: e_[0] == "out" and e_[1].startswith("go: "))
    pi = idx(evR, lambda e_: e_[0] == "log" and e_[1].startswith(REPORT_FIRST_PRIO))
    mi = idx(evR, lambda e_: e_[0] == "log" and e_[1] == REPORT_FIRST_MARK)
    li = idx(evR, lambda e_: e_[0] == "log" and e_[1].startswith("report first: map build after the result line: "))
    bi = idx(evR, lambda e_: e_[0] == "log" and e_[1].startswith("builds before the result line: "))
    ex_after = [e_ for e_ in evR[gi + 1:] if e_[0] == "exec"] if gi >= 0 else ["no go line"]
    late = evR[li][1] if li >= 0 else ""
    check("47 go, report first: rc %d; order builds-before %d < go: %d < priority %d < marker %d < late build %d; "
          "no executor step after go: (%s); priority lowered once (%s)" % (rcR, bi, gi, pi, mi, li, ex_after,
                                                                           apiR.sets),
          rcR == 0 and 0 <= bi < gi < pi < mi < li and not ex_after and apiR.sets == [0x4000] and
          evR[pi][1].startswith(REPORT_FIRST_PRIO + "lowered: BelowNormal"))
    check("47 go: the late build line keeps its number and has the tail (%s)" % late,
          re.search(r"report first: map build after the result line: [\d.]+ s \((graph|no build)", late) is not None)
    newl = [e_[1] for e_ in evR if e_[0] == "log" and (e_[1].startswith(REPORT_FIRST_PRIO) or
                                                         e_[1].startswith("builds before the result line"))]
    gos = [e_[1] for e_ in evR if e_[0] in ("out", "log") and rx_go.match(e_[1])]
    check("47 go: the new lines are no 'go:' result for navmenu RX_GO / navgo.sh '^go: ' and hold no 'exec: ' / "
          "'HARD STOP' (new %s; go lines %s)" % (newl, gos),
          len(newl) == 2 and gos == [evR[gi][1]] and not any("exec: " in t_ or "HARD STOP" in t_ or
                                                             t_.startswith("go: ") for t_ in newl))
    check("47 go: the instance wrappers are put back after the go (build was an instance attribute before: %s, "
          "load_build_cache instance attribute now: %s)" % (hbR, "load_build_cache" in mR.__dict__),
          ("build" in mR.__dict__) == hbR and "load_build_cache" not in mR.__dict__)
    mO, dvO, evO, rcO, apiO, _h = run("off", over={"report_first_enabled": False})
    gO = idx(evO, lambda e_: e_[0] == "out" and e_[1].startswith("go: "))
    bO = idx(evO, lambda e_: e_[0] == "log" and e_[1].startswith("builds before the result line: "))
    pO = idx(evO, lambda e_: e_[0] == "log" and e_[1].startswith(REPORT_FIRST_PRIO))
    check("47 go, report first off: no priority line (%d), no priority call (%s), the builds line before go: (%d < %d: "
          "%s)" % (pO, apiO.sets, bO, gO, evO[bO][1] if bO >= 0 else None),
          rcO == 0 and pO == -1 and apiO.gets == 0 and 0 <= bO < gO and
          evO[bO][1].startswith("builds before the result line: 1, "))
    mI, dvI, evI, rcI, apiI, _h = run("idle", prio=0x40)
    pI = idx(evI, lambda e_: e_[0] == "log" and e_[1].startswith(REPORT_FIRST_PRIO))
    check("47 go: a driver already at Idle is left (%s), never raised (%s)" % (evI[pI][1] if pI >= 0 else None,
                                                                               apiI.sets),
          rcI == 0 and pI >= 0 and evI[pI][1].startswith(REPORT_FIRST_PRIO + "left: Idle") and apiI.sets == [])


def _t47_cache_line(check, tmp):
    dd = os.path.join(tmp, "r47_cache")
    mm = _t25_map(dd, [[(100.0, 100.0), (200.0, 100.0)]], seed_passes=[[(100.0, 100.0), (200.0, 100.0)]],
                  mapid=9937)
    mm.build_cache_autosave = True
    mm.ensure()
    lines = []

    class _D(object):
        def log(self, s):
            lines.append(s)
    d_ = _D()
    g0 = getattr(mm, "_cache_saved_gen", None)
    t0 = time.time()
    p_ = mm.save_build_cache_quietly()
    l1 = log_cache_write(d_, mm, p_, g0, t0)
    g1 = getattr(mm, "_cache_saved_gen", None)
    p2 = mm.save_build_cache_quietly()
    l2 = log_cache_write(d_, mm, p2, g1, time.time())
    l3 = log_cache_write(None, mm, p_, g0, t0)
    check("47 C3c: a cache write is logged (%s); a save that wrote nothing is not (%s); no driver -> nothing (%s)" % (
        l1, l2, l3), l1 is not None and l1.startswith("build cache: written in ") and l2 is None and l3 is None and
          lines == [l1])
    # C3 b on a fresh map over that cache: the first build loads it (timed), a second build after a new row does not
    fresh = navmap.NavMap(9937, mapdir=dd, scale=(2.0, 2.0))
    bt = _GoBuildTimer(fresh)
    fresh.ensure()
    fresh.built = False
    fresh.ensure()
    ln1 = bt.line()
    bt.restore()
    f0 = bt.builds[0] if bt.builds else {}
    check("47 C3b: the first build of a fresh process loads the cache (timed) and the line says so; a later build is "
          "counted (%s)" % ln1,
          len(bt.builds) == 2 and f0.get("loaded") is True and f0.get("load_s") is not None and
          bt.builds[1].get("load_s") is None and "cache load " in ln1 and "(loaded yes, inputs unchanged yes)" in ln1
          and "; later: 1 build(s)" in ln1 and not ln1.startswith("go:") and "build" not in fresh.__dict__ and
          "load_build_cache" not in fresh.__dict__)


def run_tests_46b(check, tmp):
    """Round 46 (b): the goal stretch inside a levels zone from the proof row's own recorded line (03:22:01 today: the
    five mage tower NPCs demonstrated with demo:hand_mage_1126 ended level_unknown_goal with 6-22 stretches within
    1.5 yd). Synthetic two-floor map: two lines 0.3 yd apart through a levels circle; a stand point between them."""
    def mk(name, lines, stands=None, sspots=None):
        # lines = [(seg, session, [(x0, y0, x1, y1, t0)], indoors)] in yards (scale 2: percent = yd / 2)
        d = os.path.join(tmp, "r46b_" + name)
        os.makedirs(d, exist_ok=True)
        for fn in os.listdir(d):
            if os.path.isfile(os.path.join(d, fn)):
                open(os.path.join(d, fn), "w").close()
        m = navmap.NavMap(9946, mapdir=d, scale=(2.0, 2.0))
        rows = []
        for seg, ses, passes, ind in lines:
            for (x0, y0, x1, y1, t) in passes:
                n = int(round(math.hypot(x1 - x0, y1 - y0)))
                for j in range(n + 1):
                    rows.append([seg, "%.3f" % (t + 0.15 * j), "%.4f" % ((x0 + (x1 - x0) * j / float(n)) / 2.0),
                                 "%.4f" % ((y0 + (y1 - y0) * j / float(n)) / 2.0), ses, str(ind)])
        navmap.write_tsv(m.path("seed.tsv"), ["seg", "t", "x", "y", "session", "in"], rows)
        navmap.write_tsv(m.path("nogo.tsv"), ["kind", "coords", "reason"], [["levels", "25.0000 25.0000 6", "t46b"]])
        navmap.write_tsv(m.path("demo_stands.tsv"), navmap.DEMO_STAND_HDR, stands or [])
        navmap.write_tsv(m.path("seed_spots.tsv"), ["npc_id", "x", "y", "event", "session", "t"], sspots or [])
        m.built = False
        m.ensure()
        return m
    A = ("seed:demo_pf_1126:0", "demo_pf_1126", [(20.0, 50.0, 80.0, 50.0, 1000.0)], 1)
    B = ("seed:demo_ot_1126:0", "demo_ot_1126", [(20.0, 50.3, 80.0, 50.3, 2000.0)], 0)
    ST = ["9901", "25.0000", "25.0500", "90.0", "1", "demo:pf_1126"]
    goal = (25.0, 25.05)
    start = (12.5, 25.05)

    def lg(m, on):
        wx, wy = m.to_yd(*goal)
        return m.level_goal(wx, wy, navmap.LEVEL_GOAL_YD, proof=m.level_proof_lines(*goal) if on else None)

    def src_of(m, sel):
        return set((m.seed_line_src(i) or "") for _d, i in (sel or []))
    # 1: the proof line named (demo_stands window=1, src demo:pf_1126) -> its stretch is the goal
    m = mk("named", [A, B], [ST])
    pr = m.level_proof_lines(*goal)
    check("46b: demo_stands window=1 row names its line (%s)" % pr,
          len(pr) == 1 and pr[0]["prefix"] == "seed:demo_pf_1126:")
    sel0, why0 = lg(m, False)
    check("46b: without the proof the stand point is ambiguous (%s)" % why0[:120], sel0 is None)
    sel1, why1 = lg(m, True)
    check("46b: with the proof line the goal is its stretch (%s; %s)" % (why1[:140], sorted(src_of(m, sel1))),
          sel1 is not None and src_of(m, sel1) == set(["seed:demo_pf_1126:0"]) and "proof line" in why1)
    m.level_goal_proof_line = True
    P = m.plan(start, goal)
    check("46b: plan to the stand point succeeds and names the proof line (%s; %s)" % (
        P.reason, [q for q in P.notes if "proof" in q][:1]), P.ok and any("proof line" in q for q in P.notes))
    # 3: setting False -> as before
    m.level_goal_proof_line = False
    P = m.plan(start, goal)
    check("46b: level_goal_proof_line False refuses as before (%s)" % (P.reason or "")[:120],
          not P.ok and (P.reason or "").startswith("level_unknown_goal") and "proof line" not in (P.reason or ""))
    # two proof rows naming both lines (5694 at 03:22 had three): both stretches are goals (each a window opened there)
    m = mk("twoproof", [A, B], [ST, ST[:5] + ["demo:ot_1126"]])
    sel2, why2 = lg(m, True)
    check("46b: two proof lines -> the stretches of both are goals (%s; %s)" % (why2[:120], sorted(src_of(m, sel2))),
          src_of(m, sel2) == set(["seed:demo_pf_1126:0", "seed:demo_ot_1126:0"]))
    # 2: no proof row -> level_unknown_goal as before
    m = mk("noproof", [A, B], [])
    m.level_goal_proof_line = True
    P = m.plan(start, goal)
    check("46b: no proof row -> level_unknown_goal as before (%s)" % (P.reason or "")[:120],
          not P.ok and (P.reason or "").startswith("level_unknown_goal") and "proof line" not in (P.reason or ""))
    # a window=0 (weak) demo row is no proof; a row 1 yd away is no proof
    m = mk("weak", [A, B], [ST[:4] + ["0", ST[5]], ["9901", "25.5000", "25.0500", "90.0", "1", "demo:pf_1126"]])
    check("46b: a window=0 row and a row 1 yd away name no line", m.level_proof_lines(*goal) == [])
    # 4: the proof row's line has no stretch here -> refused, the reason says so
    m = mk("otherline", [A, B], [ST[:5] + ["demo:zz_1126"]])
    P = m.plan(start, goal)
    check("46b: a proof line without a stretch here -> refused with the reason (%s)" % (P.reason or "")[-120:],
          not P.ok and "no stretch of a proof line" in (P.reason or ""))
    # 5: one line passes the stand point twice (two floors, one trace session): seed_spots time picks the pass
    A2 = ("seed:pf2:0", "pf2", [(20.0, 50.0, 80.0, 50.0, 1000.0), (80.0, 50.4, 20.0, 50.4, 1100.0)], 1)
    t2 = 1100.0 + 0.15 * 30
    m = mk("twice", [A2], [], [["9902", "25.0000", "25.0500", "GOSSIP_SHOW", "pf2", "%.3f" % t2]])
    wx, wy = m.to_yd(*goal)
    s0, w0 = m.level_goal(wx, wy, navmap.LEVEL_GOAL_YD, proof=None)
    s1, w1 = lg(m, True)
    ys = sorted(set(round(m.gy[i], 1) for _d, i in (s1 or [])))
    check("46b: two passes of the proof line, the window time picks the second (%s; %s; y %s)" % (
        (w0 or "")[:60], (w1 or "")[:140], ys), s0 is None and s1 is not None and ys and min(ys) >= 50.2)
    m = mk("twice_t1", [A2], [], [["9902", "25.0000", "25.0500", "GOSSIP_SHOW", "pf2", "1004.500"]])
    s1, w1 = lg(m, True)
    ys = sorted(set(round(m.gy[i], 1) for _d, i in (s1 or [])))
    check("46b: ... and a window time on the first pass picks the first (%s; y %s)" % ((w1 or "")[:120], ys),
          s1 is not None and ys and max(ys) <= 50.1)
    # round 46 review: the same two passes named by a demo_stands row (no window time): the recorded point on the
    # row's own point picks the pass; a row on neither pass (0.2 yd from both) is no guess between floors
    A3 = ("seed:demo_pf3_1126:0", "demo_pf3_1126", A2[2], 1)
    m = mk("twice_demo", [A3], [["9903", "25.0000", "25.1900", "90.0", "1", "demo:pf3_1126"]])
    s3, w3 = lg(m, True)
    ys = sorted(set(round(m.gy[i], 1) for _d, i in (s3 or [])))
    check("46b: two passes of a demo proof line, the row on the second pass picks it (%s; y %s)" % (
        (w3 or "")[-140:], ys), s3 is not None and ys and min(ys) >= 50.2)
    m = mk("twice_demo_mid", [A3], [["9903", "25.0000", "25.1000", "90.0", "1", "demo:pf3_1126"]])
    s3, w3 = lg(m, True)
    check("46b: two passes of a demo proof line, the row on neither pass, none clearly nearest -> no goal (%s)" % (
        (w3 or "")[-140:]), s3 is None and "none clearly nearest" in (w3 or ""))
    check("46b: config default level_goal_proof_line True", DEFAULT_CONFIG.get("level_goal_proof_line") is True)


def _t45_pocket(check, tmp):
    """Round 45 (1): the 01:38-01:48 batches: targets ending 'not identified from 0 stand place(s): no known ground
    within 14 yd reachable on known ground', 0 legs, from 58.7960,38.3948 (here 100,50 on a synthetic map)."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    TG = [("4501", "One", 101.0, 44.0), ("4502", "Two", 101.0, 40.0), ("4503", "Three", 101.0, 36.0),
          ("4504", "Four", 101.0, 30.0), ("4505", "Five", 101.0, 26.0)]
    WHY = "not identified from 0 stand place(s): no known ground within 14 yd reachable on known ground"

    def drv(name, over=None):
        dd = os.path.join(tmp, "r45_pk_" + name)
        mm = _t30_map(dd, None, TG)
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, _Fake30(os.path.join(dd, "exec"), 9918, (100.0, 50.0), []), Log(lp, echo=False), c_, dd)
        dv.pos = (100.0, 50.0, 0.0)
        dv._pocket_streak = []
        targets = read_targets(mm)
        olds = {"4501": ("failed", "old reason one", "20261125-2200"), "4502": ("todo", "", ""),
                "4503": ("unreached", "old reason three", "20261125-2300")}
        for t_ in targets:
            if t_["npc_id"] in olds:
                t_["state"], t_["reason"], t_["t_last"] = olds[t_["npc_id"]]
        write_targets(mm, targets)
        targets = read_targets(mm)
        return mm, dv, lp, targets

    def one(dv, targets, nid, legs=0, kg=True, state="unreached", reason=WHY, pos=None, dropped=None, ps0=None):
        t_ = [r_ for r_ in targets if r_["npc_id"] == nid][0]
        dv._pass_row0 = dict(t_)
        dv._pass_state0 = (nid, ps0 or t_.get("state"))
        dv._conn_noreach = None
        if pos is not None:
            dv.pos = pos
        dv._kgnr_start = (dv.pos[0], dv.pos[1]) if kg else None
        dv._explore_dropped = dropped
        dv._hard_present = None
        dv.record_target(t_, state, "explore", reason, {})
        try:
            dv.note_pocket(t_, state, reason, legs, targets)
        except HardStop as e:
            return e
        return None

    mm, dv, lp, targets = drv("streak")
    before = dict((t_["npc_id"], dict(t_)) for t_ in targets)
    e1 = one(dv, targets, "4501")
    e2 = one(dv, targets, "4502")
    mid_ = [t_["state"] for t_ in targets if t_["npc_id"] == "4502"][0]
    e3 = one(dv, targets, "4503")
    after = dict((t_["npc_id"], t_) for t_ in targets)
    disk = dict((t_["npc_id"], t_) for t_ in read_targets(mm))
    same_ = all(after[n_] == before[n_] for n_ in ("4501", "4502", "4503"))
    same_disk = all((disk[n_]["state"], disk[n_]["reason"], disk[n_]["t_last"], disk[n_]["attempts"]) == (
        before[n_]["state"], before[n_]["reason"], before[n_]["t_last"], before[n_]["attempts"])
        for n_ in ("4501", "4502", "4503"))
    lt = _t44_logtext(lp)
    check("45 1: three targets in a row, 0 legs, known ground not reaching, one place: no stop after one or two (%s, "
          "%s; the second recorded %s meanwhile), hard stop pocket after the third (%s) naming the place and another "
          "floor (%s)" % (e1, e2, mid_, e3 and e3.result, e3 and e3.message[:80]),
          e1 is None and e2 is None and mid_ == "unreached" and e3 is not None and e3.result == "pocket" and
          "100.0000,50.0000" in e3.message and "another floor" in e3.message)
    check("45 1: the three rows get back the whole row of the pass start (in memory %s, targets.tsv %s), one restore "
          "line each in the log (%d)" % (same_, same_disk, lt.count("campaign: pocket: target ")),
          same_ and same_disk and lt.count("campaign: pocket: target ") == 3 and
          "restored to the row it had when its pass began: state failed, reason 'old reason one'" in lt)
    # a walked leg in between breaks the streak
    mm, dv, lp, targets = drv("broken")
    r_ = [one(dv, targets, "4501"), one(dv, targets, "4502", legs=1), one(dv, targets, "4503"),
          one(dv, targets, "4504")]
    lt = _t44_logtext(lp)
    st4 = [t_["state"] for t_ in targets if t_["npc_id"] == "4504"][0]
    check("45 1: a target with a walked leg between breaks the streak: no stop after four targets (%s), streak now %d, "
          "the rows keep the recorded state (%s), log names the break (%s)" % (
              [x_ and x_.result for x_ in r_], len(dv._pocket_streak), st4, "pocket streak of 1 broken" in lt),
          all(x_ is None for x_ in r_) and len(dv._pocket_streak) == 2 and st4 == "unreached" and
          "pocket streak of 1 broken by target 4502" in lt)
    # a reached target and a target without the known-ground evidence break it too; another place starts anew
    mm, dv, lp, targets = drv("other")
    r_ = [one(dv, targets, "4501"), one(dv, targets, "4502", kg=False, reason="walk:stall"),
          one(dv, targets, "4503"), one(dv, targets, "4504", pos=(110.0, 50.0, 0.0)), one(dv, targets, "4505")]
    check("45 1: no known-ground evidence breaks it, a target ending 10 yd away starts a new streak: no stop (%s), "
          "streak %d" % ([x_ and x_.result for x_ in r_], len(dv._pocket_streak)),
          all(x_ is None for x_ in r_) and len(dv._pocket_streak) == 2)
    # noroute from the start and explore_dropped count
    mm, dv, lp, targets = drv("mixed")
    r_ = [one(dv, targets, "4501", legs=3, kg=False, state="failed", reason="explore_dropped: x",
              dropped="explore_dropped: x"),
          one(dv, targets, "4502", kg=False, state="failed", reason="noroute: no path (x)"),
          one(dv, targets, "4503")]
    check("45 1: explore_dropped (legs walked) and a noroute from the start count: stop pocket after the third (%s), "
          "4501 back to failed / 'old reason one' (%s)" % (r_[2] and r_[2].result, [
              (t_["state"], t_["reason"]) for t_ in targets if t_["npc_id"] == "4501"]),
          r_[0] is None and r_[1] is None and r_[2] is not None and r_[2].result == "pocket" and
          [(t_["state"], t_["reason"]) for t_ in targets if t_["npc_id"] == "4501"] == [("failed", "old reason one")])
    # review r45: exploring off, never-reached targets on unknown ground ending 'noroute: known ground only' from one
    # place with 0 legs are the normal case (round 44): no stop; the same for a target visited before: it counts
    mm, dv, lp, targets = drv("knownonly")
    KO = "alt 1 stand 1: needs exploring: no route on known ground (noroute: known ground only (exploring is off))"
    r_ = [one(dv, targets, n_, kg=False, reason=KO) for n_ in ("4501", "4502", "4503", "4504", "4505")]
    check("45 1 (review): five never-reached targets ending noroute known ground only, 0 legs, one place: no stop "
          "(%s), streak %d" % ([x_ and x_.result for x_ in r_], len(dv._pocket_streak)),
          all(x_ is None for x_ in r_) and len(dv._pocket_streak) == 0)
    mm, dv, lp, targets = drv("knownonly_v")
    r_ = [one(dv, targets, n_, kg=False, reason=KO, ps0="visited") for n_ in ("4501", "4502", "4503")]
    check("45 1 (review): the same three targets, each visited when its pass began: stop pocket after the third (%s)" % (
        [x_ and x_.result for x_ in r_]), r_[0] is None and r_[1] is None and r_[2] is not None and
        r_[2].result == "pocket")
    # pocket_stop_after 0: as before
    mm, dv, lp, targets = drv("off", {"pocket_stop_after": 0})
    r_ = [one(dv, targets, n_) for n_ in ("4501", "4502", "4503", "4504", "4505")]
    lt = _t44_logtext(lp)
    check("45 1: pocket_stop_after 0: five such targets, no stop (%s), every row keeps the recorded state (%s), no "
          "pocket line (%s)" % ([x_ and x_.result for x_ in r_], sorted(set(t_["state"] for t_ in targets)),
                                "pocket" in lt),
          all(x_ is None for x_ in r_) and set(t_["state"] for t_ in targets) == {"unreached"} and "pocket" not in lt)
    # (2) a single such target keeps its new row
    mm, dv, lp, targets = drv("single")
    one(dv, targets, "4501")
    t1 = [t_ for t_ in targets if t_["npc_id"] == "4501"][0]
    check("45 2: a single such target keeps the recorded row (%s, %r)" % (t1["state"], t1["reason"][:40]),
          t1["state"] == "unreached" and t1["reason"] == WHY)
    # review r45: the 3 yd fallback branch is evidence only when known ground near the NPC is cut off from the start
    dk = os.path.join(tmp, "r45_pk_cut")
    mk_ = _t31_map(dk, [[(50.0, 50.0), (60.0, 50.0)], [(80.0, 50.0), (90.0, 50.0)]], mapid=9946)
    res_ = []
    for (nm_, pos_, goal_, over_) in (("cut", (52.0, 50.0), (85.0, 51.0), {}),
                                      ("far", (52.0, 50.0), (85.0, 80.0), {}),
                                      ("same", (82.0, 50.0), (85.0, 51.0), {}),
                                      ("off", (52.0, 50.0), (85.0, 51.0), {"pocket_stop_after": 0})):
        c_ = default_config()
        c_.update(over_)
        dk_ = Driver(mk_, None, Log(os.path.join(dk, nm_ + ".log"), echo=False), c_, dk)
        dk_.pos = (pos_[0], pos_[1], 0.0)
        dk_._kgnr_start = None
        rv_ = dk_.known_does_not_reach([{"why": "3 yd short of the estimated NPC position", "goal": goal_,
                                         "snap": 0.6}])
        res_.append((nm_, rv_, dk_._kgnr_start))
    check("45 1 (review): 3 yd fallback: known ground near the NPC not reachable from the start = evidence (%s); NPC "
          "25+ yd from known ground, start on the NPC's piece, pocket_stop_after 0 = no evidence; all return True" % (
              res_,), [r_[1] for r_ in res_] == [True] * 4 and res_[0][2] == (52.0, 50.0) and
          all(r_[2] is None for r_ in res_[1:]))


def _t45_explore(check, tmp):
    """Round 45 (3): leg 6 (explore) of 01:37:44: a route with a jump point, the leg starts indoors."""
    cfg = default_config()
    cfg["explore_enabled"] = True
    cfg["jump_slow_enabled"] = False
    LINE = [(50.0, 50.0), (100.0, 50.0)]
    GOAL = (76.0, 50.0)
    PL = [(60.0, 50.0, "run", ""), (64.0, 50.0, "run", "jump"), (70.0, 50.0, "run", ""), (76.0, 50.0, "run", "")]

    def drv(name, over=None, indoors=True, air=None):
        dd = os.path.join(tmp, "r45_ex_" + name)
        mm = _t31_map(dd, [LINE], mapid=9945)

        def mk(start):
            P3 = navmap.Plan()
            P3.ok = True
            P3.points = [{"x": x, "y": y, "mode": md, "flags": fl.split() if fl else [], "tol": None}
                         for (x, y, md, fl) in PL]
            P3.points[0]["x"], P3.points[0]["y"] = start[0], start[1]
            P3.length = sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P3.points, P3.points[1:]))
            P3.explore_partial = False
            return P3

        def pl(start, goal, **kw):
            P0 = navmap.Plan()
            P0.ok = False
            P0.reason = "no path (test)"
            return P0
        mm.plan = pl
        mm.plan_approach = lambda start, goal, **kw: pl(start, goal)
        ex = _Fake44(os.path.join(dd, "exec"), 9945, (60.0, 50.0), [])
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (60.0, 50.0, 0.0)
        dv.flight_ground_why = lambda a, b: None
        dv.explore_plan = lambda goal, budget, label, final_walk, dv=dv: (mk(dv.pos[:2]), "")
        dv.explore_leg_uncovered = lambda leg: None
        dv._indoors = indoors
        dv._in_visit = True
        if air is not None:
            ing0 = dv.ingest

            def ing(*a, **kw):
                info_ = ing0(*a, **kw)
                info_["jump_air_max_ms"] = air
                return info_
            dv.ingest = ing
        return ex, dv, lp

    def run(ex, dv):
        try:
            st, info = dv.go_to(GOAL, dv.new_budget(), "npc 4510 t45", goal_snap=1.5)
        except ExploreDropped as e:
            return "dropped", e.reason
        return st, info

    def jumps(ex):
        return sum(1 for q in (ex.walks[0] if ex.walks else []) if "jump" in (q.get("flags") or []))

    ex, dv, lp = drv("in")
    st, info = run(ex, dv)
    lt = _t44_logtext(lp)
    check("45 3: an explore leg that starts indoors: no jump point in the route file (%d), navset:stalljump:0 before "
          "that walk2 (%s), log line (%s), the leg walked (%s %s)" % (
              jumps(ex), ex.befores[:1], "explore leg starts indoors" in lt, st, info[:60]),
          ex.walks and jumps(ex) == 0 and "navset:stalljump:0" in ex.befores[0] and
          "explore leg starts indoors (explore_no_jump_indoors): 1 jump point(s)" in lt and st == "arrived")
    ex, dv, lp = drv("off", {"explore_no_jump_indoors": False})
    st, info = run(ex, dv)
    check("45 3: explore_no_jump_indoors false: the jump point stays (%d), no stalljump (%s) (as before)" % (
        jumps(ex), ex.befores[:1]),
        ex.walks and jumps(ex) == 1 and "navset:stalljump:0" not in ex.befores[0])
    ex, dv, lp = drv("out", indoors=False)
    st, info = run(ex, dv)
    check("45 3: an explore leg outdoors: the jump point stays (%d), no stalljump (%s)" % (jumps(ex), ex.befores[:1]),
          ex.walks and jumps(ex) == 1 and "navset:stalljump:0" not in ex.befores[0])
    ex, dv, lp = drv("drop", air=1035.0)
    st, info = run(ex, dv)
    check("45 3: 1035 ms in the air after an explore leg indoors: exploring ends explore_dropped (%s: %s)" % (
        st, info[:100]), st == "dropped" and info.startswith("explore_dropped: the explore leg") and
        "1035 ms in the air" in info)
    ex, dv, lp = drv("nodrop", air=500.0)
    st, info = run(ex, dv)
    check("45 3: 500 ms in the air (a step down): the leg goes on as before (%s)" % st, st == "arrived")
    ex, dv, lp = drv("dropoff", {"explore_no_jump_indoors": False}, air=1035.0)
    st, info = run(ex, dv)
    check("45 3: explore_no_jump_indoors false: no drop check (%s)" % st, st == "arrived")
    # visit: the exception ends the target failed explore_dropped
    ex, dv, lp = drv("visit")

    def vx(t_):
        raise ExploreDropped("explore_dropped: test")
    dv._visit = vx
    vr = dv.visit({"npc_id": "4510", "state": "todo"})
    check("45 3: visit catches it: failed / explore_dropped (%s), flag for the pocket streak (%s), not in a visit "
          "afterwards (%s)" % (vr[:2], dv._explore_dropped, dv._in_visit),
          vr[0] == "failed" and vr[1] == "explore_dropped" and dv._explore_dropped == "explore_dropped: test" and
          dv._in_visit is False)


def _t44_logtext(lp):
    if not os.path.isfile(lp):
        return ""
    with open(lp, encoding="utf-8") as f:
        return f.read()


def _t44_slow_first(check, tmp):
    """Round 44 (rank 1): the leg of group 33 C (a road y 50, jump point 0.6 yd after the start) with the jump point
    written slow; the walk2 line of walk2_960 (2026-11-25 23:15:34) fed to note_slow_jumps."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    cfg["jump_slow_enabled"] = True
    LINE = [(50.0, 50.0), (100.0, 50.0)]
    GOAL = (76.0, 50.0)

    def drv(name, wm="walk_verified_kept", slow=True, over=None, script=None, jx=60.3):
        dd = os.path.join(tmp, "r44_sf_" + name)
        mm = _t31_map(dd, [LINE], mapid=9944)
        PL = [(60.0, 50.0, "run", ""), (jx, 50.0, "run", "jump"), (70.0, 50.0, "run", ""), (76.0, 50.0, "run", "")]

        def pl(start, goal, **kw):
            P3 = navmap.Plan()
            P3.ok = True
            P3.points = [{"x": x, "y": y, "mode": md, "flags": fl.split() if fl else [], "tol": None}
                         for (x, y, md, fl) in PL]
            P3.points[0]["x"], P3.points[0]["y"] = start[0], start[1]
            P3.length = sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P3.points, P3.points[1:]))
            return P3
        mm.plan = pl
        mm.plan_approach = lambda start, goal, **kw: mm.plan(start, goal)
        ex = _Fake44(os.path.join(dd, "exec"), 9944, (60.0, 50.0), list(script or []))
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (60.0, 50.0, 0.0)
        dv.flight_ground_why = lambda a, b: None

        def jbf(leg, label, dv=dv, slow=slow):
            # the slow flag on every jump point that jump_slow_why allows (the planner's decision is not under test)
            out = [dict(q, flags=list(q.get("flags") or [])) for q in leg]
            dv._leg_slow_pts = []
            for q in out[1:]:
                if slow and "jump" in q["flags"] and dv.jump_slow_why(q) is None:
                    q["flags"].append("slow")
                    dv._leg_slow_pts.append((q["x"], q["y"]))
            return out, []
        dv.jump_bend_fix = jbf
        if wm is not None:
            dv._last_walkmode = wm
        return ex, dv, lp

    ex1, dv1, lp1 = drv("kept")
    s1, _i = dv1.go_to(GOAL, dv1.new_budget(), "t44", final_walk=False)
    lt1 = _t44_logtext(lp1)
    check("44 1a: slow first jump 0.6 yd after the start, walk_verified_kept: nothing before the walk (%s), counted "
          "%s, logged (%s); %s" % (ex1.events, dv1.stats.get("jump_slow_first_kept"),
                                   "is a slow jump and the walk mode is verified" in lt1, s1),
          ex1.events == ["walk"] and dv1.stats.get("jump_slow_first_kept") == 1 and
          "is a slow jump and the walk mode is verified (walkmode=walk_verified_kept): kept" in lt1 and
          not dv1.stats.get("jump_walkmode_pre") and s1 == "arrived")
    ex2, dv2, lp2 = drv("left", wm="walk_left_as_is")
    s2, _i = dv2.go_to(GOAL, dv2.new_budget(), "t44", final_walk=False)
    check("44 1a: slow first jump, walk_left_as_is: walkmode:walk (not run) before the walk (%s), counted %s; %s" % (
        ex2.events, dv2.stats.get("jump_slow_first_walk"), s2),
          ex2.events == ["walkmode:walk", "walk"] and dv2.stats.get("jump_slow_first_walk") == 1 and
          "walkmode:walk before the leg (not walkmode:run)" in _t44_logtext(lp2) and s2 == "arrived")
    ex3, dv3, lp3 = drv("plain", slow=False)
    s3, _i = dv3.go_to(GOAL, dv3.new_budget(), "t44", final_walk=False)
    ex4, dv4, lp4 = drv("off", over={"jump_slow_first_walk": False})
    s4, _i = dv4.go_to(GOAL, dv4.new_budget(), "t44", final_walk=False)
    ex5, dv5, lp5 = drv("run", wm="run_verified")
    s5, _i = dv5.go_to(GOAL, dv5.new_budget(), "t44", final_walk=False)
    ex6, dv6, lp6 = drv("far", jx=65.0)
    s6, _i = dv6.go_to(GOAL, dv6.new_budget(), "t44", final_walk=False)
    ex6b, dv6b, lp6b = drv("mid", jx=61.75)
    s6b, _i = dv6b.go_to(GOAL, dv6b.new_budget(), "t44", final_walk=False)
    check("44 1a unchanged: a slow first jump 3.5 yd after the start (beyond jump_slow_first_walk_yd 2.5, within "
          "jump_verify_yd 4.5), walk_verified_kept: walkmode:run as in round 33 C (%s; %s)" % (ex6b.events, s6b),
          ex6b.events == ["walkmode:run", "walk"] and s6b == "arrived" and dv6b.stats.get("jump_walkmode_pre") == 1 and
          not dv6b.stats.get("jump_slow_first_kept"))
    check("44 1a unchanged: a plain jump near the start, walk mode left: walkmode:run (%s); slow but "
          "jump_slow_first_walk false: walkmode:run (%s); slow, run mode left: nothing (%s); slow jump 10 yd on: "
          "nothing (%s)" % (ex3.events, ex4.events, ex5.events, ex6.events),
          ex3.events == ["walkmode:run", "walk"] and ex4.events == ["walkmode:run", "walk"] and
          ex5.events == ["walk"] and ex6.events == ["walk"] and s3 == s4 == s5 == s6 == "arrived" and
          dv3.stats.get("jump_walkmode_pre") == 1 and dv4.stats.get("jump_walkmode_pre") == 1)

    # (b) the walk2 line of 23:15:34 (driver_exec.log line 113251, the fields that matter kept as written)
    L960 = ("walk2 result=nojump idx=1/5 pos=67.3780,36.4176 facing=29.7 dist_yd=0.39 ms=1453 cycles=7 toggles=1 "
            "jumps=0 stall_jumps=0 mode_file=loaded speed_mul=1.00 jump_point=1 reason=walkmode mode=run verified=0 "
            "speed=%s walkmode=run_assumed slowjumps=0 slowjump_failed=1")
    SP = (67.4032, 36.4422)
    wleg = [{"x": 67.3780, "y": 36.4176, "mode": "run", "flags": [], "tol": None},
            {"x": SP[0], "y": SP[1], "mode": "run", "flags": ["jump", "slow"], "tol": None},
            {"x": 67.5000, "y": 36.5000, "mode": "run", "flags": [], "tol": None}]

    def feed(name, speed, over=None):
        dd = os.path.join(tmp, "r44_sj_" + name)
        mm = _t31_map(dd, [[(67.0, 36.0), (68.0, 37.0)]], mapid=9945)
        c_ = dict(cfg)
        c_.update(over or {})
        dv = Driver(mm, _Fake16(os.path.join(dd, "exec"), 9945, (67.378, 36.4176), []),
                    Log(os.path.join(dd, "drive.log"), echo=False), c_, dd)
        dv.leg_no = 8
        dv.pos = (67.378, 36.4176, 0.0)
        res = navmap.parse_result_line(L960 % speed if speed is not None else
                                       (L960 % "0").replace(" speed=0", ""))
        dv.note_slow_jumps(res, res["result"], [SP], "t44", wleg)
        loc = [(round(x_, 4), round(y_, 4)) for (x_, y_, _l) in (getattr(dv, "_slow_jump_local_off", None) or [])]
        return dv, loc, dv.jump_slow_why({"x": SP[0], "y": SP[1]}), os.path.join(dd, "drive.log")
    dvb, locb, whyb, lpb = feed("walk", "2.50")
    check("44 1b: walk2_960's line (nojump reason=walkmode jumps=0 speed=2.50): the slow point stays (local off %s, "
          "jump_slow_why %r, row %s), counted %s, logged" % (locb, whyb, getattr(dvb, "_slow_fail_row", 0),
                                                            dvb.stats.get("slow_jump_refused_kept")),
          locb == [] and whyb is None and getattr(dvb, "_slow_fail_row", 0) == 0 and
          dvb.stats.get("slow_jump_refused_kept") == 1 and dvb.stats.get("slow_jump_failed") == 1 and
          "slow jump not tried (refused before the tap" in _t44_logtext(lpb))
    dvr, locr, whyr, _l = feed("runspeed", "6.80")
    dvn, locn, whyn, _l = feed("nospeed", None)
    dvo, loco, whyo, _l = feed("off", "2.50", over={"jump_slow_refused_keep": False})
    check("44 1b unchanged: a run-class speed (%s, %r), no speed field (%s), jump_slow_refused_keep false (%s): the "
          "point goes on the local off list as before" % (locr, whyr, locn, loco),
          locr == [SP] and locn == [SP] and loco == [SP] and whyr and "not slowed in leg 8" in whyr and
          not dvr.stats.get("slow_jump_refused_kept") and not dvo.stats.get("slow_jump_refused_kept"))

    # (b) the nojump recovery at the slow point: walkmode:walk and the leg again, the flag kept
    def refused(speed):
        def f(ex, rt):
            return "nojump", ex.x, ex.y, {"reason": "walkmode", "jumps": "0", "speed": speed, "speed_mul": "1.00",
                                          "slowjump_failed": "1", "slowjumps": "0", "jump_point": "1",
                                          "dist_yd": "0.4"}
        return f
    ex7, dv7, lp7 = drv("rec", wm="run_verified", script=[refused("2.50")])
    s7, _i = dv7.go_to(GOAL, dv7.new_budget(), "t44", final_walk=False)
    lt7 = _t44_logtext(lp7)
    sl7 = ["slow" in (ex7.walks[k_][1].get("flags") or []) for k_ in range(len(ex7.walks))]
    check("44 1b: nojump at the slow point at a walking speed: walkmode:walk, the leg again with the point still slow "
          "and no walkmode before it (%s; slow per walk %s; %s)" % (ex7.events, sl7, s7),
          ex7.events == ["walk", "walkmode:walk", "walk"] and sl7 == [True, True] and s7 == "arrived" and
          "walkmode:walk sent, the leg is tried once more" in lt7 and dv7.stats.get("jump_slow_refused_walk") == 1)
    ex8, dv8, lp8 = drv("rec_run", wm="run_verified", script=[refused("6.80")])
    s8, _i = dv8.go_to(GOAL, dv8.new_budget(), "t44", final_walk=False)
    sl8 = ["slow" in (ex8.walks[k_][1].get("flags") or []) for k_ in range(len(ex8.walks))]
    check("44 1b unchanged: the same at a run-class speed: walkmode:run and the leg again without slow (%s; slow per "
          "walk %s; %s)" % (ex8.events, sl8, s8),
          ex8.events == ["walk", "walkmode:run", "walk"] and sl8 == [True, False] and s8 == "arrived" and
          "nojump (run mode not verified): walkmode:run sent" in _t44_logtext(lp8))


def _t44_record_stuck(check, tmp):
    """Round 44 (rank 3): record_target keeps silent; the stuck rule with 'noroute: known ground only'."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    TG = [("4401", "Silent one", 101.0, 44.0), ("4402", "Vendor", 101.0, 40.0), ("4403", "Todo", 101.0, 36.0),
          ("4404", "Todo two", 101.0, 30.0), ("4405", "Todo three", 101.0, 26.0)]

    def drv(name, over=None):
        dd = os.path.join(tmp, "r44_rs_" + name)
        mm = _t30_map(dd, None, TG)
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, _Fake30(os.path.join(dd, "exec"), 9918, (100.0, 50.0), []), Log(lp, echo=False), c_, dd)
        dv.pos = (100.0, 50.0, 0.0)
        return mm, dv, lp

    def tg(mm, nid, state, roles=""):
        t_ = [r_ for r_ in read_targets(mm) if r_["npc_id"] == nid][0]
        t_["state"], t_["roles"] = state, roles
        return t_
    mm, dv, lp = drv("keep")
    run = {}
    t1 = tg(mm, "4401", "silent")
    dv.record_target(t1, "failed", "walk:noroute", "alt 1 stand 1: noroute: no path (search exhausted)", run)
    t2 = tg(mm, "4401", "silent")
    dv.record_target(t2, "unreached", "notseen", "x", run)
    lt = _t44_logtext(lp)
    check("44 3a: a silent target that ends failed / unreached stays silent (%s, %s), attempts unchanged (%s), NOTICE "
          "with the real state word (%s)" % (t1["state"], t2["state"], t1["attempts"],
                                             "NOTICE: target 4401 was silent before; this pass ended failed" in lt),
          t1["state"] == "silent" and t2["state"] == "silent" and t1["attempts"] == "0" and
          "NOTICE: target 4401 was silent before; this pass ended failed" in lt and
          "the state stays silent (revisit_failed noted)" in lt and len(run.get("revisit_failed", [])) == 2)
    # review of round 44: copies of navmenu.py's RX_NOTICE / RX_KEPT (2026-11-25): the silent NOTICE is read by RX_KEPT
    import re
    rx_notice = re.compile(r"NOTICE: target (\d+) was visited before; this pass ended ([a-z_]+) ?(.*)$", re.M)
    rx_kept = re.compile(r"(?:^|\s)target (\d+) keeps its state ([a-z_]+): (.*)$", re.M)
    mk_ = [(m_.group(1), m_.group(2), m_.group(3)) for m_ in rx_kept.finditer(lt)]
    check("44 3a: navmenu reads the silent NOTICE through its RX_KEPT (%s), not its RX_NOTICE (%d matches)" % (
        mk_[:1], len(rx_notice.findall(lt))),
          len(mk_) == 2 and mk_[0][:2] == ("4401", "silent") and mk_[0][2] == "this pass ended failed" and
          mk_[1][2] == "this pass ended unreached" and not rx_notice.findall(lt))
    t3 = tg(mm, "4402", "silent", "vendor")
    dv.record_target(t3, "silent", "silent", "", run)
    t4 = tg(mm, "4401", "silent")
    dv.record_target(t4, "no_dialogue", "nowindow", "within 2 yd", run)
    t5 = tg(mm, "4401", "silent")
    dv.record_target(t5, "visited", "window", "", run)
    mo, dvo, lpo = drv("keep_off", {"record_keep_silent": False})
    t6 = tg(mo, "4401", "silent")
    dvo.record_target(t6, "failed", "walk:noroute", "noroute: no path (search exhausted)", {})
    check("44 3a unchanged: silent again on a vendor -> failed (%s); no_dialogue (%s) and visited (%s) replace silent; "
          "record_keep_silent false: failed (%s)" % (t3["state"], t4["state"], t5["state"], t6["state"]),
          t3["state"] == "failed" and t4["state"] == "no_dialogue" and t5["state"] == "visited" and
          t6["state"] == "failed")

    KO = "alt 1 stand 1: needs exploring: no route on known ground (noroute: known ground only (explore_enabled is " \
         "false in config.json (and no --explore)))"

    def pair(name, s0, conn=None, over=None, reason=KO):
        mm_, dv_, lp_ = drv("nr_" + name, over)
        out = []
        for nid in ("4403", "4404"):
            t_ = tg(mm_, nid, s0)
            dv_._pass_state0 = (nid, s0)
            dv_._conn_noreach = conn
            out.append(dv_.note_noroute(t_, "unreached", reason, len(out) + 1))
        return out, _t44_logtext(lp_)
    oT, _lt = pair("todo", "todo")
    oV, ltV = pair("visited", "visited")
    oS, _lt = pair("silent", "no_dialogue")
    oC, ltC = pair("conn", "todo", conn=31)
    oC2, _lt = pair("conn_many", "todo", conn=31, over={"stuck_noroute_conn_nodes_max": 30})
    oF, _lt = pair("off", "visited", over={"stuck_noroute_known_only": False})
    oP, _lt = pair("path", "todo", reason="alt 1 stand 1: noroute: no path (search exhausted)")
    check("44 3b: 'known ground only' twice from one place: todo targets -> no stuck (%s); targets visited / "
          "no_dialogue when the pass began -> stuck (%s / %s); the connector found no node among 31 -> stuck (%s), "
          "with the bound 30 -> no stuck (%s); stuck_noroute_known_only false -> no stuck (%s); 'no path (' as before "
          "(%s)" % (oT, oV[1] and oV[1][:40], oS[1] and oS[1][:40], oC[1] and oC[1][:40], oC2, oF,
                    oP[1] and oP[1][:40]),
          oT == [None, None] and oV[0] is None and (oV[1] or "").startswith("stuck: no route to any target") and
          oS[0] is None and (oS[1] or "").startswith("stuck:") and (oC[1] or "").startswith("stuck:") and
          oC2 == [None, None] and oF == [None, None] and (oP[1] or "").startswith("stuck:") and
          "although it was visited when this pass began" in ltV and "(31 nodes checked)" in ltC)

    # the campaign: three todo targets ending 'known ground only' from one place are all tried (the never batch)
    mc, dvc, lpc = drv("camp")
    calls = []

    def fake_visit(t_, dvc=dvc, calls=calls):
        calls.append(t_["npc_id"])
        dvc.last_budget = {"stalls": 0}
        return "unreached", "walk:noroute", KO
    dvc._visit = fake_visit
    dvc.try_soft_target = lambda *a, **k: None
    summ = dvc.campaign(ids=["4403", "4404", "4405"], force=True)
    mv, dvv, lpv = drv("camp_v")
    rows_v = read_targets(mv)
    for r_ in rows_v:
        if r_["npc_id"] in ("4403", "4404", "4405"):
            r_["state"] = "visited"
    write_targets(mv, rows_v)
    callv = []

    def fake_visit_v(t_, dvv=dvv, callv=callv):
        callv.append(t_["npc_id"])
        dvv.last_budget = {"stalls": 0}
        return "unreached", "walk:noroute", KO
    dvv._visit = fake_visit_v
    dvv.try_soft_target = lambda *a, **k: None
    summv = dvv.campaign(ids=["4403", "4404", "4405"], force=True)
    stv = dict((r_["npc_id"], r_["state"]) for r_ in read_targets(mv))
    check("44 3b campaign: three todo targets 'known ground only' from one place: all tried, no stuck (%s, %s); three "
          "visited ones: stuck after two, the third not tried, all stay visited (%s, %s, %s)" % (
              calls, summ.get("stuck"), callv, (summv.get("stuck") or "")[:40],
              [stv[n_] for n_ in ("4403", "4404", "4405")]),
          len(calls) == 3 and not summ.get("stuck") and len(callv) == 2 and
          (summv.get("stuck") or "").startswith("stuck: no route") and
          all(stv[n_] == "visited" for n_ in ("4403", "4404", "4405")))
    # review of round 44: todo targets whose pass ends with the connector's 'no node' count (set inside the pass as
    # the connector does; visit() resets it before each target)
    mn_, dvn, lpn = drv("camp_conn")
    seen_cn = []

    def fake_visit_c(t_, dvn=dvn, seen_cn=seen_cn):
        seen_cn.append(getattr(dvn, "_conn_noreach", "unset"))
        dvn._conn_noreach = 31
        dvn.last_budget = {"stalls": 0}
        return "unreached", "walk:noroute", KO
    dvn._visit = fake_visit_c
    dvn.try_soft_target = lambda *a, **k: None
    dvn._conn_noreach = 7       # left over from before the campaign: visit() must clear it
    summn = dvn.campaign(ids=["4403", "4404", "4405"], force=True)
    check("44 3b campaign: todo targets whose connector found no node among 31: stuck after two (%s), the count was "
          "cleared before each pass (%s)" % ((summn.get("stuck") or "")[:40], seen_cn),
          (summn.get("stuck") or "").startswith("stuck: no route") and seen_cn == [None, None] and
          "(31 nodes checked)" in _t44_logtext(lpn))


def _t44_look_notsent(check, tmp):
    """Round 44 (rank 4): look answers notsent."""
    cfg = default_config()
    cfg["explore_enabled"] = False

    def drv(name, looks, over=None):
        dd = os.path.join(tmp, "r44_ln_" + name)
        mm = _t30_map(dd, None, [("4410", "Someone", 101.0, 44.0)])
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        ex = _Fake30(os.path.join(dd, "exec"), 9918, (100.0, 50.0), [], looks=looks)
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (100.0, 50.0, 0.0)
        return ex, dv, lp
    NS = ("notsent", {})
    ex1, dv1, lp1 = drv("two", [NS, NS, ("ok", {"seen": "4410:10.0:40x12"})])
    h0 = ex1.huds
    lr1 = dv1.look_round("t44")
    lt1 = _t44_logtext(lp1)
    check("44 4: notsent twice, then ok: no hard stop, the sighting of the third look (%s), waits %s, hud reads %d, "
          "retries counted %s, %d NOTICE lines" % (lr1, ex1.waits, ex1.huds - h0, dv1.stats.get("look_notsent_retry"),
                                                   lt1.count("look answered notsent")),
          lr1 is not None and [s_[0] for s_ in lr1[0]] == ["4410"] and ex1.waits == [5.0, 5.0] and
          ex1.huds - h0 == 2 and dv1.stats.get("look_notsent_retry") == 2 and ex1.look_n == 3 and
          lt1.count("NOTICE: t44: look answered notsent") == 2 and "try 2 of 3" in lt1)
    ex2, dv2, lp2 = drv("four", [NS, NS, NS, NS, ("ok", {})])
    try:
        dv2.look_round("t44")
        r2 = None
    except HardStop as e:
        r2 = e.result
    check("44 4: notsent four times: the hard stop notsent after 3 waits (%s; waits %s, looks %d)" % (
        r2, ex2.waits, ex2.look_n), r2 == "notsent" and ex2.waits == [5.0] * 3 and ex2.look_n == 4)
    ex3, dv3, lp3 = drv("target", [NS, NS, ("ok", {}), NS, NS, ("ok", {})])
    dv3._look_notsent = {"n": 0}        # what visit() sets for a target
    dv3.look_round("t44")
    try:
        dv3.look_round("t44")
        r3 = None
    except HardStop as e:
        r3 = e.result
    check("44 4: within one target at most 3 retries in all (second look round: hard stop after one more wait: %s; "
          "waits %s)" % (r3, ex3.waits), r3 == "notsent" and ex3.waits == [5.0] * 3 and ex3.look_n == 5)
    ex4, dv4, lp4 = drv("off", [NS, ("ok", {})], over={"look_notsent_retries": 0})
    try:
        dv4.look_round("t44")
        r4 = None
    except HardStop as e:
        r4 = e.result
    ex5, dv5, lp5 = drv("other", [("chatfocus", {"focus": "keyboard"})])
    try:
        dv5.look_round("t44")
        r5 = None
    except Exception as e:  # noqa - the hard stop of today (chatfocus may raise its own kind)
        r5 = getattr(e, "result", type(e).__name__)
    check("44 4 unchanged: look_notsent_retries 0 -> hard stop at once (%s, waits %s); another result word is not "
          "retried (%s, waits %s)" % (r4, ex4.waits, r5, ex5.waits),
          r4 == "notsent" and ex4.waits == [] and ex4.look_n == 1 and r5 is not None and ex5.waits == [] and
          ex5.look_n == 1)
    # review of round 44: a STOP file placed during the wait ends it before the next look; the batch end returns
    # nothing identified
    ex6, dv6, lp6 = drv("stop", [NS, ("ok", {})])
    w6 = ex6.wait

    def w6_(seconds, dv6=dv6, w6=w6):
        open(os.path.join(dv6.mapdir, "STOP"), "w").close()
        return w6(seconds)
    ex6.wait = w6_
    try:
        dv6.look_round("t44")
        r6 = None
    except Stopped as e:
        r6 = str(e)
    try:
        os.remove(os.path.join(dv6.mapdir, "STOP"))
    except OSError:
        pass
    ex7, dv7, lp7 = drv("batch", [NS, ("ok", {"seen": "4410:10.0:40x12"})])
    dv7._batch_deadline = ex7.clock() + 1.0
    lr7 = dv7.look_round("t44")
    check("44 4: a STOP file during the notsent wait: stopped before a second look (%s, looks %d); the batch time "
          "reached during the wait: nothing identified, no second look (%s, looks %d)" % (
              r6 and r6[:30], ex6.look_n, lr7, ex7.look_n),
          r6 is not None and ex6.look_n == 1 and lr7 == ([], []) and ex7.look_n == 1 and
          "look round not repeated after notsent" in _t44_logtext(lp7))
    ex8, dv8, lp8 = drv("visit", [NS, NS, ("ok", {}), NS, NS, ("ok", {}), NS, ("ok", {})])
    rs8 = []

    def fv8(t_, dv8=dv8, rs8=rs8):
        for _k in range(2):
            try:
                dv8.look_round("t44")
                rs8.append("ok")
            except HardStop as e:
                rs8.append(e.result)
                break
        return "unreached", "notseen", "t44"
    dv8._visit = fv8
    t8 = [r_ for r_ in read_targets(dv8.m) if r_["npc_id"] == "4410"][0]
    dv8.visit(t8)
    n8a = list(rs8)
    dv8.visit(t8)
    check("44 4: through visit(): 3 retries per target (first target: %s), the count starts again for the next "
          "target (%s; waits %s)" % (n8a, rs8[len(n8a):], ex8.waits),
          n8a == ["ok", "notsent"] and rs8[len(n8a):] == ["ok", "ok"] and ex8.waits.count(5.0) == 4)


def _t44_patrol_still(check, tmp):
    """Round 44 (rank 5): the patrol of group 30 (a road y 100 yd, the path along it 1 yd off); the catch from the
    watch point is refused (a stand-in for the minimap water cell of 00:15-00:17)."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    NP = "4301"
    PATH = [(75.0, 50.5), (145.0, 50.5)]
    TG = [(NP, "Patroller", 145.0, 52.0)]

    def drv(name, looks, ia=None, over=None):
        dd = os.path.join(tmp, "r44_ps_" + name)
        mm = _t30_map(dd, {NP: [PATH]}, TG)
        ex = _Fake30(os.path.join(dd, "exec"), 9918, (50.0, 50.0), [], ia=ia, looks=looks)
        c_ = dict(cfg)
        c_.update({"patrol_wait_max_s": 30.0, "patrol_points_max": 1})
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (50.0, 50.0, 0.0)
        wp = dv.patrol_watch_points([PATH], "t44")[0][0]["goal"]
        real_ab = dv.approach_block

        def ab(a, p, wp=wp, mm=mm, real_ab=real_ab, **kw):
            if mm.yd_dist(a[0], a[1], wp[0], wp[1]) < 2.0:
                return "water on the line (t44 stand-in, %.4f,%.4f)" % (wp[0], wp[1] + 1.0)
            return real_ab(a, p, **kw)
        dv.approach_block = ab
        return mm, ex, dv, lp, wp

    def seen_at(wx, wy, w=40):
        def f(ex):
            b = math.degrees(math.atan2(wy - ex.y * 2.0, wx - ex.x * 2.0)) % 360.0
            return "ok", {"seen": "%s:%.1f:%dx12" % (NP, b, w)}
        return f

    def win(ex, nid, x, y, kw):
        return "window", {"stand": "%.4f,%.4f,0.0" % (ex.x, ex.y), "win": "0x1"}
    tgt = lambda mm: [r_ for r_ in read_targets(mm) if r_["npc_id"] == NP][0]

    def nline(ex_, mm_):
        # walk calls that ended near the point 4 yd short on the bearing line (88, 50) = (176, 100) yd
        return sum(1 for w_ in ex_.walks if mm_.yd_dist(w_[-1]["x"], w_[-1]["y"], 88.0, 50.0) <= 3.0)
    mm, ex, dv, lp, wp = drv("still", [seen_at(180.0, 101.0), seen_at(180.0, 101.0)], ia=[win])
    st = dv.visit(tgt(mm))
    lt = _t44_logtext(lp)
    endw = ex.walks[-1][-1] if ex.walks else None
    check("44 5: seen standing still twice from the watch point, the catch refused: one walk on known ground towards "
          "it (ends %s, %.1f yd from the point 4 yd short on the bearing line), then the catch -> %s (interact2 %d, "
          "walks to the line point %d, counted %s / %s)" % (
              endw and "%.2f,%.2f" % (endw["x"], endw["y"]),
              mm.yd_dist(endw["x"], endw["y"], 88.0, 50.0) if endw else -1, st[0], len(ex.ia_xy), nline(ex, mm),
              dv.stats.get("patrol_still_walks"), dv.stats.get("patrol_still_caught")),
          st[0] == "visited" and len(ex.ia_xy) == 1 and nline(ex, mm) == 1 and endw is not None and
          mm.yd_dist(endw["x"], endw["y"], 88.0, 50.0) <= 3.0 and dv.stats.get("patrol_still_walks") == 1 and
          dv.stats.get("patrol_still_caught") == 1 and "one walk on known ground to" in lt and
          ex.look_n == 2)
    mm2, ex2, dv2, lp2, wp2 = drv("moving", [seen_at(180.0, 101.0), seen_at(180.0, 108.0), seen_at(180.0, 101.0)])
    st2 = dv2.visit(tgt(mm2))
    mm3, ex3, dv3, lp3, wp3 = drv("width", [seen_at(180.0, 101.0), seen_at(180.0, 101.0, w=20)])
    st3 = dv3.visit(tgt(mm3))
    mm4, ex4, dv4, lp4, wp4 = drv("off", [seen_at(180.0, 101.0), seen_at(180.0, 101.0)],
                                  over={"patrol_still_walk": False})
    st4 = dv4.visit(tgt(mm4))
    mm5, ex5, dv5, lp5, wp5 = drv("once", [seen_at(180.0, 101.0)] * 4, ia=[("notseen", {"target": "0"})])
    st5 = dv5.visit(tgt(mm5))
    check("44 5 unchanged: raw bearings 15 deg apart (the estimate on the path the same): no walk (%s, walks to the "
          "line point %d); label widths 40 / 20: no walk (%s, %d); patrol_still_walk false: no walk (%s, %d); a failed "
          "catch after the walk: walked back, no second walk at that watch point (walks to the line point %d)" % (
              st2[0], nline(ex2, mm2), st3[0], nline(ex3, mm3), st4[0], nline(ex4, mm4), nline(ex5, mm5)),
          nline(ex2, mm2) == 0 and nline(ex3, mm3) == 0 and nline(ex4, mm4) == 0 and not ex2.ia_xy and
          not ex3.ia_xy and not ex4.ia_xy and not dv2.stats.get("patrol_still_walks") and
          not dv3.stats.get("patrol_still_walks") and not dv4.stats.get("patrol_still_walks") and
          dv5.stats.get("patrol_still_walks") == 1 and nline(ex5, mm5) == 1 and "walking back" in _t44_logtext(lp5))
    mm6, ex6, dv6, lp6, wp6 = drv("cap", [seen_at(180.0, 101.0), seen_at(180.0, 101.0)],
                                  over={"patrol_still_route_mult": 0.5, "patrol_still_route_add_yd": 0.0})
    st6 = dv6.visit(tgt(mm6))
    check("44 5: the route bound (0.5 x straight): no walk, logged (%s, walks to the line point %d)" % (
        st6[0], nline(ex6, mm6)),
          nline(ex6, mm6) == 0 and "reachable within" in _t44_logtext(lp6) and not dv6.stats.get("patrol_still_walks"))

    # review of round 44: the goal refusals of patrol_watch_points, applied only during the still approach
    def wrapped(dv_, mm_, kind):
        real = dv_.patrol_still_approach

        def psa(*a_, **k_):
            old_w = getattr(mm_, "wdist", None)
            if kind == "levels":
                mm_.in_levels = lambda x, y: "t44" if mm_.yd_dist(x, y, 90.0, 50.5) < 4.0 else None
            elif kind == "hazard":
                mm_.in_hazard_shape = lambda x, y: "t44" if mm_.yd_dist(x, y, 88.0, 50.0) < 3.6 else None
                mm_.field_ok_at = lambda x, y, r=0.7: False
            else:
                w_ = dict(old_w or {})
                for _d, i in mm_.nodes_near(176.0, 100.0, 3.6):
                    w_[mm_.cell_of_yd(mm_.gx[i], mm_.gy[i])] = 1.0
                mm_.wdist = w_
            try:
                return real(*a_, **k_)
            finally:
                for n_ in ("in_levels", "in_hazard_shape", "field_ok_at"):
                    mm_.__dict__.pop(n_, None)
                mm_.wdist = old_w
        dv_.patrol_still_approach = psa
    res_ = {}
    for kind in ("levels", "hazard", "water"):
        mk, exk, dvk, lpk, wpk = drv("ref_" + kind, [seen_at(180.0, 101.0), seen_at(180.0, 101.0)])
        wrapped(dvk, mk, kind)
        dvk.visit(tgt(mk))
        ltk = _t44_logtext(lpk)
        res_[kind] = (nline(exk, mk), dvk.stats.get("patrol_still_walks"), dvk.stats.get("patrol_still_seen"),
                      "lies in a levels zone" in ltk, "refused: water within 2 yd" in ltk and " 0 refused" not in ltk)
    check("44 5: still target, the estimated place in a levels zone / the nodes near the goal in a HAZARD shape / "
          "within 2 yd of water: no walk (%s)" % res_,
          res_["levels"][:4] == (0, None, 1, True) and res_["hazard"][:3] == (0, None, 1) and res_["hazard"][4] and
          res_["water"][:3] == (0, None, 1) and res_["water"][4])
    # a look that does not see it between two sightings: not two in a row
    mm7, ex7, dv7, lp7, wp7 = drv("miss", [seen_at(180.0, 101.0), ("ok", {}), seen_at(180.0, 101.0)])
    dv7.visit(tgt(mm7))
    check("44 5: a look without it between two equal sightings: no walk (walks to the line point %d, seen still %s)" % (
        nline(ex7, mm7), dv7.stats.get("patrol_still_seen")),
          nline(ex7, mm7) == 0 and not dv7.stats.get("patrol_still_seen") and ex7.look_n >= 3)
    # the sightings of npc 4982 at 00:15:45-00:17:34 (raw bearing, width, the distance the estimate gave)
    SEQ = [(59.0, 61, 25.4), (42.8, 58, 26.1), (59.1, 62, 25.4), (42.9, 58, 26.1), (38.4, 45, 36.6),
           (38.3, 45, 30.7), (37.9, 44, 35.7), (37.9, 44, 35.7)]
    mm8, ex8, dv8, lp8, wp8 = drv("replay", [("ok", {"seen": "%s:%.1f:%dx16" % (NP, b_, w_)}) for (b_, w_, _d) in SEQ],
                                  over={"patrol_wait_max_s": 300.0})
    calls8 = []

    def est8(m_, lines_, at, b_, see, tol, guess, calls8=calls8):
        i_ = len(calls8)
        calls8.append(b_)
        d_ = SEQ[i_][2] if i_ < len(SEQ) else 20.0
        px_, py_ = m_.to_yd(*at)
        pt_ = m_.to_pct(px_ + d_ * math.cos(math.radians(b_)), py_ + d_ * math.sin(math.radians(b_)))
        return {"pt": pt_, "d": d_, "kind": "path", "off": 0.0, "n": 1}
    g_ = globals()
    old_est = g_["patrol_estimate"]
    g_["patrol_estimate"] = est8
    try:
        dv8.visit(tgt(mm8))
    finally:
        g_["patrol_estimate"] = old_est
    lt8 = _t44_logtext(lp8)
    i8 = lt8.find("seen standing still at bearing")
    s8 = lt8.rfind("(sighting ", 0, i8) if i8 >= 0 else -1
    first8 = lt8[s8:s8 + 11] if s8 >= 0 else "-"
    check("44 5: replay of npc 4982 (38.4 / 45 at 36.6 yd, then 38.3 / 45 at 30.7 yd): not still; the first still "
          "pair is sightings 7 and 8 (35.7 / 35.7 yd) (first still after %s; still %s, sightings %d)" % (
              first8, dv8.stats.get("patrol_still_seen"), len(calls8)),
          first8 == "(sighting 8" and dv8.stats.get("patrol_still_seen") == 1 and len(calls8) == 8)


def _t44_spot_retry(check, tmp):
    """Round 44 (rank 7): a known NPC at its proven standing spot on the side street of group 30's map."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    NID = "4420"

    def drv(name, ia, over=None, visits="1"):
        dd = os.path.join(tmp, "r44_sr_" + name)
        mm = _t30_map(dd, None, [(NID, "Shopkeeper", 101.0, 44.0)])
        rows = read_targets(mm)
        for r_ in rows:
            if r_["npc_id"] == NID:
                r_["state"], r_["visits"], r_["roles"] = ("visited" if visits != "0" else "todo"), visits, "questgiver"
        write_targets(mm, rows)
        mm.log_spot(NID, 100.0, 44.0, 0.0, "exec", "window")
        ex = _Fake30(os.path.join(dd, "exec"), 9918, (100.0, 50.0), [], ia=ia)
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (100.0, 50.0, 0.0)
        return mm, ex, dv, lp

    def tgt(mm):
        return [r_ for r_ in read_targets(mm) if r_["npc_id"] == NID][0]
    SK = ("notseen", {"labels_skipped": "2", "target": "0", "presses": "3", "clicks": "2"})
    WIN = ("window", {"stand": "100.0000,44.0000,0.0", "win": "0x1"})
    mm, ex, dv, lp = drv("pet", [SK, WIN])
    st = dv.visit(tgt(mm))
    check("44 7: notseen with 2 labels skipped at the proven spot: wait 2 s, the same interact2 once more -> %s "
          "(interact2 %d with the same arguments %s, waits %s, counted %s / %s)" % (
              st[0], len(ex.ia_calls), ex.ia_calls[0][1] == ex.ia_calls[1][1] if len(ex.ia_calls) > 1 else "-",
              ex.waits, dv.stats.get("spot_skip_retries"), dv.stats.get("spot_skip_retry_ok")),
          st[0] == "visited" and len(ex.ia_calls) == 2 and ex.ia_calls[0][1] == ex.ia_calls[1][1] and
          ex.ia_xy[0][1:] == ex.ia_xy[1][1:] and ex.waits == [2.0] and dv.stats.get("spot_skip_retries") == 1 and
          dv.stats.get("spot_skip_retry_ok") == 1 and "label(s) skipped" in _t44_logtext(lp))
    NS0 = ("notseen", {"labels_skipped": "0", "target": "0"})
    mm2, ex2, dv2, lp2 = drv("none", [NS0, WIN])
    dv2.visit(tgt(mm2))
    mm3, ex3, dv3, lp3 = drv("off", [SK, WIN], over={"spot_skip_retry": False})
    dv3.visit(tgt(mm3))
    mm4, ex4, dv4, lp4 = drv("new", [SK, WIN], visits="0")
    dv4.visit(tgt(mm4))
    check("44 7 unchanged: labels_skipped 0 (waits %s, retries %s); spot_skip_retry false (waits %s, retries %s); a "
          "target never reached before (waits %s, retries %s): no wait of 2 s, no second call from the spot" % (
              ex2.waits, dv2.stats.get("spot_skip_retries"), ex3.waits, dv3.stats.get("spot_skip_retries"), ex4.waits,
              dv4.stats.get("spot_skip_retries")),
          2.0 not in ex2.waits and 2.0 not in ex3.waits and 2.0 not in ex4.waits and
          not dv2.stats.get("spot_skip_retries") and not dv3.stats.get("spot_skip_retries") and
          not dv4.stats.get("spot_skip_retries"))


def _t44_revisit_silent(check, tmp):
    """Round 44 (rank 9): a visited questgiver at its proven spot answers silent in a campaign --revisit."""
    import re
    cfg = default_config()
    cfg["explore_enabled"] = False
    NID = "4430"
    RXT = re.compile(r"(?:^|\s)target (\d+) -> ([a-z_]+)[ \t]*(.*)$", re.M)     # navmenu.RX_TARGET

    def run_(name, ia, roles="questgiver,quest", over=None):
        dd = os.path.join(tmp, "r44_rv_" + name)
        mm = _t30_map(dd, None, [(NID, "Questgiver", 101.0, 44.0)])
        rows = read_targets(mm)
        for r_ in rows:
            if r_["npc_id"] == NID:
                r_["state"], r_["visits"], r_["roles"], r_["attempts"] = "visited", "3", roles, "3"
        write_targets(mm, rows)
        mm.log_spot(NID, 100.0, 44.0, 0.0, "exec", "window")
        ex = _Fake30(os.path.join(dd, "exec"), 9918, (100.0, 50.0), [], ia=ia)
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (100.0, 50.0, 0.0)
        dv.try_soft_target = lambda *a, **k: None
        summ = dv.campaign(ids=[NID], revisit=True)
        t_ = [r_ for r_ in read_targets(mm) if r_["npc_id"] == NID][0]
        lt = _t44_logtext(lp)
        last = [m_.group(2) for m_ in RXT.finditer(lt) if m_.group(1) == NID]
        return t_, dv, lt, last, summ
    HK = ("silent", {"how": "hardkey", "target": NID, "dist_yd": "3.05", "stand": "100.0000,44.0000,0.0"})
    t1, dv1, lt1, last1, summ1 = run_("hard", [HK])
    check("44 9: silent with target=<id> on a visited questgiver: state visited (%s), 'target %s -> silent revisit' "
          "(last target line %s), no NOTICE (%s), counted %s, the run's silent list (%s)" % (
              t1["state"], NID, last1, "revisit_failed noted" in lt1, dv1.stats.get("revisits_silent"),
              "silent 1" in summ1.get("text", "")),
          t1["state"] == "visited" and ("target %s -> silent revisit (present, in reach" % NID) in lt1 and
          last1 and last1[-1] == "silent" and "revisit_failed noted" not in lt1 and
          dv1.stats.get("revisits_silent") == 1 and t1["reason"].startswith("revisit_silent ") and
          t1["visits"] == "4" and "this run: visited 0, silent 1" in summ1.get("text", ""))
    t2, dv2, lt2, last2, _s = run_("other", [("silent", {"how": "hardkey", "target": "9999",
                                                         "stand": "100.0000,44.0000,0.0"})])
    t3, dv3, lt3, last3, _s = run_("vendor", [HK], roles="questgiver,vendor")
    t4, dv4, lt4, last4, _s = run_("off", [HK], over={"revisit_silent_ok": False})
    check("44 9 unchanged: another NPC as the hard target (%s, NOTICE %s, last line %s); a vendor role (%s, NOTICE "
          "%s); revisit_silent_ok false (%s, NOTICE %s): revisit_failed as before, state visited" % (
              t2["state"], "revisit_failed noted" in lt2, last2, t3["state"], "revisit_failed noted" in lt3,
              t4["state"], "revisit_failed noted" in lt4),
          t2["state"] == t3["state"] == t4["state"] == "visited" and "revisit_failed noted" in lt2 and
          "revisit_failed noted" in lt3 and "revisit_failed noted" in lt4 and not last2 and not last3 and
          not last4 and not dv2.stats.get("revisits_silent") and t2["reason"].startswith("revisit_failed "))


def run_tests_40(check, tmp):
    """Round 40: (CT2) a connector that starts in contact: the near straight hop before the retrace when the start is
    less than connector_near_yd off the graph; a connector stall right after its start writes nothing (once per
    target)."""
    cfg = default_config()
    cfg["explore_enabled"] = False

    def logtext(lp):
        if not os.path.isfile(lp):
            return ""
        with open(lp, encoding="utf-8") as f:
            return f.read()

    class _ExB(_Fake16):
        """Scripted executor whose back-off puts the character at back_to (map percent) when given."""
        back_to = None

        def backoff(self, yd):
            if self.back_to is not None:
                self.x, self.y = self.back_to
            return _Fake16.backoff(self, yd)

        def mmscan(self, png=None):
            return {"result": "ok", "ground_cells": "0"}

    def cmap(name, track, water=None):
        dd = os.path.join(tmp, "r40_" + name)
        mm = _t18_map(dd, [[(100.0, 100.0), (200.0, 100.0)]], water, mapid=9981)
        if track:
            mm.update_last_track([(x / 2.0, y / 2.0) for (x, y) in track], "exec:t40:1:interact")
        return mm, dd

    def drv(mm, dd, name, start_yd, script=(), back_to=None):
        st = (start_yd[0] / 2.0, start_yd[1] / 2.0)
        ex = _ExB(os.path.join(dd, "exec_" + name), 9981, st, list(script))
        ex.back_to = back_to
        lp = os.path.join(dd, "drive_%s.log" % name)
        dv = Driver(mm, ex, Log(lp, echo=False), dict(cfg), dd)
        dv.pos = (st[0], st[1], 0.0)
        dv.look = lambda why: None
        return dv, ex, lp

    # (1) the start 0.9 yd off the graph, a node 0.9 yd away with a free line, and a last track ending here
    mA, dA = cmap("near", [(140.0, 100.0), (140.3, 100.4), (140.5, 100.75)])
    dvA, exA, lpA = drv(mA, dA, "a", (140.5, 100.75))
    pA = dvA.connector_leg(dvA.new_budget(), "t40", (90.0, 50.0))
    ltA = logtext(lpA)
    check("40 CT2 1: the start 0.9 yd off the graph, a node 0.9 yd away with a free line: the straight hop (%s), no "
          "retrace (%s)" % ((pA[-1]["x"] * 2.0, pA[-1]["y"] * 2.0) if pA else None, "back the way it came" in ltA),
          pA and len(pA) == 2 and "a node of known ground lies 0.9 yd away" in ltA and "back the way it came" not in ltA
          and DEFAULT_CONFIG.get("connector_start_stall_yd") == 1.5)
    mB, dB = cmap("nearblk", [(140.0, 100.0), (140.3, 100.4), (140.5, 100.75)],
                  water=[(139.0 + 0.5 * k, 100.2) for k in range(9)])
    dvB, exB, lpB = drv(mB, dB, "b", (140.5, 100.75))
    pB = dvB.connector_leg(dvB.new_budget(), "t40", (90.0, 50.0))
    ltB = logtext(lpB)
    check("40 CT2 1: the same with the straight line blocked: the retrace as today (%s, %d points)" % (
        "back the way it came" in ltB, len(pB) if pB else -1),
          pB and "back the way it came" in ltB)

    # (2) a retrace that stalls 0.6 yd after its start; the back-off brings the character onto the graph
    TR = [(140.0, 100.0), (140.0, 101.0), (140.0, 102.0)]

    def stall_after(yd):
        def f(ex, rt):
            x0, y0 = rt["points"][0]["x"], rt["points"][0]["y"]
            return "stall", ex.x, ex.y - yd / 2.0, {"stall": "%.4f,%.4f,270.0" % (ex.x, ex.y - yd / 2.0),
                                                     "contact": "slide", "dist_yd": "%.2f" % yd}
        return f
    mC, dC = cmap("stall", TR)
    dvC, exC, lpC = drv(mC, dC, "c", (140.0, 102.0), script=[stall_after(0.6)], back_to=(70.0, 50.1))
    sC, iC = dvC.go_to((90.0, 50.0), dvC.new_budget(), "t40", final_walk=False)
    w1C = exC.walks[1] if len(exC.walks) > 1 else []
    ltC = logtext(lpC)
    check("40 CT2 2: a retrace that stalls 0.6 yd after its start: no closed place (%d), stall row (%d), contact (%d); "
          "back-offs %d; the next leg starts at %s; %s; logged (%s), counted %s" % (
              len(navmap.read_tsv(mC.path("closed_places.tsv"))), len(navmap.read_tsv(mC.path("stalls.tsv"))),
              len(navmap.read_tsv(mC.path("contacts.tsv"))), exC.backoffs,
              (w1C[0]["x"], w1C[0]["y"]) if w1C else None, sC, "connector leg stalled 0.6 yd after its start (the "
              "character stood in contact): no closed place; backed off" in ltC,
              dvC.stats.get("connector_start_stalls")),
          not navmap.read_tsv(mC.path("closed_places.tsv")) and not navmap.read_tsv(mC.path("stalls.tsv")) and
          not navmap.read_tsv(mC.path("contacts.tsv")) and exC.backoffs == 1 and w1C and
          abs(w1C[0]["y"] - 50.1) < 1e-6 and sC == "arrived" and dvC.stats.get("connector_start_stalls") == 1 and
          "connector leg stalled 0.6 yd after its start (the character stood in contact): no closed place; backed off "
          "1.5 yd and planning again from there" in ltC)
    # a second such stall at the same target: today's handling (a closed place)
    mD, dD = cmap("stall2", TR)
    dvD, exD, lpD = drv(mD, dD, "d", (140.0, 102.0), script=[stall_after(0.6), stall_after(0.6)])
    try:
        sD, iD = dvD.go_to((90.0, 50.0), dvD.new_budget(), "t40", final_walk=False)
    except HardStop as e:
        sD = "hardstop:" + e.result
    check("40 CT2 2: a second connector stall at its start at the same target: today's handling (closed places %d, "
          "counted %s); %s" % (len(navmap.read_tsv(mD.path("closed_places.tsv"))),
                               dvD.stats.get("connector_start_stalls"), sD),
          len(navmap.read_tsv(mD.path("closed_places.tsv"))) >= 1 and dvD.stats.get("connector_start_stalls") == 1)
    # a connector stall 4 yd after its start: today's handling
    TR6 = [(140.0, 100.0)] + [(140.0, 100.0 + k) for k in range(1, 7)]
    mE, dE = cmap("stall4", TR6)
    dvE, exE, lpE = drv(mE, dE, "e", (140.0, 106.0), script=[stall_after(4.0)])
    try:
        sE, iE = dvE.go_to((90.0, 50.0), dvE.new_budget(), "t40", final_walk=False)
    except HardStop as e:
        sE = "hardstop:" + e.result
    check("40 CT2 2: a connector stall 4 yd after its start: today's handling (closed places %d, not counted %s); %s" % (
        len(navmap.read_tsv(mE.path("closed_places.tsv"))), dvE.stats.get("connector_start_stalls"), sE),
          len(navmap.read_tsv(mE.path("closed_places.tsv"))) >= 1 and not dvE.stats.get("connector_start_stalls"))

    run_tests_40_rz1(check, tmp)


def run_tests_40_rz1(check, tmp):
    """Round 40 (RZ1): the corpse run looks before it accepts. Light setup: a synthetic corpse map (scale 2, one line,
    map 9991) with the scripted executor of group 12 (CorpseScript); the ghost-route stall case uses the real ghost
    route 1453 / 1429 of data/nav (read only) through ghost_part alone. Not covered here: the real Stormwind map, the
    ghost route followed by the corpse-map part in one run (group 12 does that)."""
    def logtext(lp):
        if not os.path.isfile(lp):
            return ""
        with open(lp, encoding="utf-8") as f:
            return f.read()
    CORPSE = (72.0, 50.0)

    def rz(name, state, accept="look", dialogs=None, walks=None, accept_only=False, ex_cls=None, stop=False,
           dry=False):
        dd = os.path.join(tmp, "r40_" + name)
        mm = _t18_map(dd, [[(100.0, 100.0), (200.0, 100.0)]], mapid=9991)
        c_ = default_config()
        c_["explore_enabled"] = False
        c_["prefix_steps"] = ["anychar", "navchar:22222"]
        c_["corpserun_accept"] = accept
        ex = (ex_cls or CorpseScript)(os.path.join(dd, "exec"), c_, dict(state, map=9991), dialogs, walks)
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        if stop:    # round 43: a STOP file in the map folder before the start
            with open(os.path.join(dd, "STOP"), "w") as f:
                f.write("t40\n")
        try:
            got = dv.corpserun(CORPSE, accept_only=accept_only, dry=dry)
        except HardStop as e:
            got = {"result": "hardstop", "hard": e.result, "msg": e.message}
        except Stopped as e:
            got = {"result": "stopped", "msg": str(e)}
        if os.path.exists(os.path.join(dd, "STOP")):
            os.remove(os.path.join(dd, "STOP"))
        return ex, dv, got, logtext(lp)

    GH = {"x": 66.0, "y": 50.4, "dead": True, "ghost": True}
    exL, dvL, gL, lL = rz("rz_look", GH)
    namesL = [c[0] for c in exL.calls]
    check("40 RZ1: corpserun_accept look: the hard stop rez_needs_a_look with the screenshot and the --accept hint "
          "(%s: %s), no navrez sent (%s)" % (gL.get("hard"), (gL.get("msg") or "")[:150], "navrez" in namesL),
          gL.get("hard") == "rez_needs_a_look" and "screenshot shot_" in gL.get("msg", "") and
          "_rezlook.png" in gL.get("msg", "") and "corpserun --accept" in gL.get("msg", "") and
          "navrez" not in namesL and DEFAULT_CONFIG.get("corpserun_accept") == "look")
    check("40 RZ1 (r43): the --accept hint carries the corpse: --corpse 72.0000 50.0000 (%s)" % (
        "--corpse 72.0000 50.0000" in gL.get("msg", "")), "--accept --corpse 72.0000 50.0000" in gL.get("msg", ""))
    exA, dvA, gA, lA = rz("rz_auto", GH, accept="auto")
    exN, dvN, gN, lN = rz("rz_never", GH, accept="never")
    check("40 RZ1: auto: accepted as before (%s, navrez %s); never: the hard stop without the --accept hint (%s, %s)" % (
        gA.get("result"), "navrez" in [c[0] for c in exA.calls], gN.get("hard"), "--accept" in gN.get("msg", "")),
          gA.get("result") == "ok" and "navrez" in [c[0] for c in exA.calls] and gN.get("hard") == "rez_needs_a_look"
          and "--accept" not in gN.get("msg", "") and "navrez" not in [c[0] for c in exN.calls])
    # round 43: a value that is none of the three is taken as look (only "auto" accepts at once)
    exT, dvT, gT, lT = rz("rz_typo", GH, accept="yes")
    check("40 RZ1 (r43): corpserun_accept 'yes' is taken as look: the hard stop (%s), no navrez (%s), logged (%s)" % (
        gT.get("hard"), "navrez" in [c[0] for c in exT.calls], "taken as look" in lT),
          gT.get("hard") == "rez_needs_a_look" and "navrez" not in [c[0] for c in exT.calls] and
          "corpserun --accept" in gT.get("msg", "") and "taken as look" in lT)
    # corpserun --accept: a released ghost within 40 yd: the accept and the rest only
    exC, dvC, gC, lC = rz("rz_acc", {"x": 71.0, "y": 50.5, "dead": True, "ghost": True}, accept_only=True)
    namesC = [c[0] for c in exC.calls]
    check("40 RZ1: corpserun --accept within 40 yd: dialogs, navrez, rest, walkmode, no walk (%s); %s" % (
        namesC, gC.get("result")),
          gC.get("result") == "ok" and "walk2" not in namesC and namesC[:3] == ["hud", "dialogs", "navrez"] and
          "wait" in namesC and "walkmode" in namesC)
    exD, dvD, gD, lD = rz("rz_acc_body", {"x": 71.0, "y": 50.5, "dead": True, "ghost": False}, accept_only=True)
    exE, dvE, gE, lE = rz("rz_acc_far", {"x": 40.0, "y": 50.0, "dead": True, "ghost": True}, accept_only=True)
    check("40 RZ1: corpserun --accept refuses and sends nothing when not a ghost (%s, calls %s) or 64 yd from the corpse "
          "(%s, calls %s)" % (gD.get("why"), [c[0] for c in exD.calls], gE.get("why"), [c[0] for c in exE.calls]),
          gD.get("result") == "refused" and [c[0] for c in exD.calls] == ["hud"] and gE.get("result") == "refused"
          and [c[0] for c in exE.calls] == ["hud"] and "more than 40 yd" in gE.get("why", ""))

    # the release wait: navrelease answers nodialog; the game releases the spirit after three polls
    class _RelWait(CorpseScript):
        waits_ = 0

        def navrelease(self):
            self._rec("navrelease", ["navrelease"])
            return self._res("navrelease", "nodialog")

        def wait(self, seconds):
            CorpseScript.wait(self, seconds)
            self.waits_ += 1
            if self.waits_ >= 3:
                self.st["ghost"] = True
    exW, dvW, gW, lW = rz("rz_wait", {"x": 66.0, "y": 50.4, "dead": True, "ghost": False}, accept="auto",
                          ex_cls=_RelWait)
    w15 = [c for c in exW.calls if c[0] == "wait" and c[1] == "15"]
    check("40 RZ1: navrelease nodialog, dead without the ghost flag for three polls: waited (%d x 15 s), then the walk "
          "and the accept (%s); logged (%s)" % (len(w15), gW.get("result") or gW.get("hard"),
                                               "waiting for the game's own spirit release" in lW),
          len(w15) == 3 and gW.get("result") == "ok" and dvW.stats.get("release_waited") == 1 and
          "waiting for the game's own spirit release" in lW)

    # round 43: the release wait is bounded: no ghost flag ever, corpserun_release_wait_minutes 1 -> the hard stop
    # release_nodialog after 4 polls of 15 s (60 s), nothing walked, no navrez
    class _RelNever(_RelWait):
        def wait(self, seconds):
            CorpseScript.wait(self, seconds)

    dB = os.path.join(tmp, "r40_rz_wait_never")
    mB = _t18_map(dB, [[(100.0, 100.0), (200.0, 100.0)]], mapid=9991)
    cB = default_config()
    cB["explore_enabled"] = False
    cB["prefix_steps"] = ["anychar", "navchar:22222"]
    cB["corpserun_accept"] = "auto"
    cB["corpserun_release_wait_minutes"] = 1.0
    exB = _RelNever(os.path.join(dB, "exec"), cB, {"x": 66.0, "y": 50.4, "dead": True, "ghost": False, "map": 9991})
    dvB = Driver(mB, exB, Log(os.path.join(dB, "drive.log"), echo=False), cB, dB)
    try:
        gB = dvB.corpserun(CORPSE)
    except HardStop as e:
        gB = {"result": "hardstop", "hard": e.result}
    nB = [c[0] for c in exB.calls]
    check("40 RZ1 (r43): the release wait is bounded: never a ghost, 1 min -> %s after %d waits of 15 s; walk2 %s, "
          "navrez %s" % (gB.get("hard"), nB.count("wait"), "walk2" in nB, "navrez" in nB),
          gB.get("hard") == "release_nodialog" and nB.count("wait") == 4 and "walk2" not in nB and "navrez" not in nB)

    # round 43: the STOP file: before the --accept steps; during the release wait
    GA = {"x": 71.0, "y": 50.5, "dead": True, "ghost": True}
    exS, dvS, gS, lS = rz("rz_stop_acc", GA, accept_only=True, stop=True)

    class _RelStop(_RelWait):
        def wait(self, seconds):
            CorpseScript.wait(self, seconds)
            self.waits_ += 1
            if self.waits_ >= 2:
                with open(os.path.join(os.path.dirname(self.outdir), "STOP"), "w") as f:
                    f.write("t40\n")
    exS2, dvS2, gS2, lS2 = rz("rz_stop_wait", {"x": 66.0, "y": 50.4, "dead": True, "ghost": False}, accept="auto",
                              ex_cls=_RelStop)
    nS2 = [c[0] for c in exS2.calls]
    check("40 RZ1 (r43): STOP: --accept stops before dialogs / navrez (%s, calls %s); the release wait stops at the "
          "next poll (%s, waits %d, walk2 %s, navrez %s)" % (gS.get("result"), [c[0] for c in exS.calls],
                                                          gS2.get("result"), nS2.count("wait"), "walk2" in nS2,
                                                          "navrez" in nS2),
          gS.get("result") == "stopped" and [c[0] for c in exS.calls] == ["hud"] and gS2.get("result") == "stopped"
          and nS2.count("wait") == 2 and "walk2" not in nS2 and "navrez" not in nS2)

    # round 43: one unreadable strip during the release wait is read again 2 s later, not the hard stop hudlost
    class _RelBlink(_RelWait):
        huds_ = 0

        def hud(self):
            self.huds_ += 1
            if self.huds_ == 2:
                self._rec("hud", ["hud"])
                return {"ok": False, "reason": "loading", "line": "hud result=fail ok=0 reason=loading"}
            return CorpseScript.hud(self)
    exK, dvK, gK, lK = rz("rz_blink", {"x": 66.0, "y": 50.4, "dead": True, "ghost": False}, accept="auto",
                          ex_cls=_RelBlink)
    nK = [c for c in exK.calls if c[0] == "wait"]
    check("40 RZ1 (r43): an unreadable strip in the release wait: read again after 2 s (%s), the run goes on (%s)" % (
        [c[1] for c in nK], gK.get("result") or gK.get("hard")),
          gK.get("result") == "ok" and nK and nK[0][1] == "2" and "reading again in 2 s" in lK)

    # round 43: navrez answers stopped after its click (clicked=1): the hard stop says the click went out
    class _RezClicked(CorpseScript):
        def navrez(self):
            self._rec("navrez", ["navrez"])
            self.st["dead"] = self.st["ghost"] = False
            return self._res("navrez", "stopped", {"clicked": "1"})
    exR, dvR, gR, lR = rz("rz_clicked", GA, accept_only=True, ex_cls=_RezClicked)
    check("40 RZ1 (r43): navrez stopped with clicked=1: %s, the text says the click went out and the strip shows "
          "the character alive (%s)" % (gR.get("hard"), (gR.get("msg") or "")[-120:]),
          gR.get("hard") == "rez_stopped" and "WAS clicked" in gR.get("msg", "") and "ALIVE" in gR.get("msg", ""))

    # round 43: one reading after the rest: dead again -> the hard stop dead with last_death.json; combat -> no ok
    class _RestDies(CorpseScript):
        def wait(self, seconds):
            CorpseScript.wait(self, seconds)
            if seconds == 45:
                self.st["dead"] = True

    class _RestFight(CorpseScript):
        fight_ = False

        def wait(self, seconds):
            CorpseScript.wait(self, seconds)
            if seconds == 45:
                self.fight_ = True

        def _flags(self):
            return CorpseScript._flags(self) | ((1 << navmap.F1_COMBAT) if self.fight_ else 0)
    exP, dvP, gP, lP = rz("rz_restdies", GA, accept_only=True, ex_cls=_RestDies)
    exQ, dvQ, gQ, lQ = rz("rz_restfight", GA, accept_only=True, ex_cls=_RestFight)
    check("40 RZ1 (r43): after the rest: dead again -> %s, last_death.json %s; in combat -> %s" % (
        gP.get("hard"), os.path.isfile(os.path.join(tmp, "r40_rz_restdies", "last_death.json")), gQ.get("result")),
          gP.get("hard") == "dead" and os.path.isfile(os.path.join(tmp, "r40_rz_restdies", "last_death.json")) and
          gQ.get("result") == "combat" and "corpserun result=combat" in lQ)

    # round 43: dry runs: --accept returns dryrun (no hard stop, no navrez); the plan shows the look stop unless auto
    class _DryCS(CorpseScript):
        def command(self, steps):
            return self.step_list(steps)

    class _DryDlg(_DryCS):
        def dialogs(self, shot=None):
            self._rec("dialogs", ["dialogs"])
            return {"step": "dialogs", "result": "dryrun", "line": "dry-run"}
    import io as _io
    outs = {}
    old_ = sys.stdout
    try:
        for nm_, acc_, cls_, ao_ in (("acc", "look", _DryDlg, True), ("look", "look", _DryCS, False),
                                     ("auto", "auto", _DryCS, False)):
            sys.stdout = _io.StringIO()
            r_ = rz("rz_dry_" + nm_, GA if ao_ else GH, accept=acc_, ex_cls=cls_, accept_only=ao_, dry=True)
            outs[nm_] = (r_[0], r_[2], sys.stdout.getvalue())
    finally:
        sys.stdout = old_
    dA_, dL_, dU_ = outs["acc"], outs["look"], outs["auto"]
    check("40 RZ1 (r43): dry runs: --accept -> %s (navrez sent %s); the plan names rez_needs_a_look for look (%s) and "
          "not for auto (%s), both print navrez" % (
              dA_[1].get("result"), "navrez" in [c[0] for c in dA_[0].calls], "rez_needs_a_look" in dL_[2],
              "rez_needs_a_look" in dU_[2]),
          dA_[1].get("result") == "dryrun" and "navrez" not in [c[0] for c in dA_[0].calls] and
          dL_[1].get("result") == "dryrun" and "rez_needs_a_look" in dL_[2] and dU_[1].get("result") == "dryrun" and
          "rez_needs_a_look" not in dU_[2] and "navrez" in dL_[2] and "navrez" in dU_[2])

    # the ghost route: every point narrow; a stall: one back-off with navghost, one more try, narrow
    def stall_ans(ex, rt):
        return ex._res("walk2", "stall", {"stall": "%.4f,%.4f,90.0" % (ex.st["x"], ex.st["y"]), "contact": "block"})

    def ghost_run(name, walks):
        dd = os.path.join(tmp, "r40_" + name)
        mm = _t18_map(dd, [[(100.0, 100.0), (200.0, 100.0)]], mapid=9992)
        c_ = default_config()
        c_["prefix_steps"] = ["anychar", "navchar:22222"]
        ex = CorpseScript(os.path.join(dd, "exec"), c_, {"map": 1429, "x": 39.30, "y": 60.50, "dead": True,
                                                         "ghost": True}, None, walks)
        ex.ghost = True
        dv = Driver(mm, ex, Log(os.path.join(dd, "drive.log"), echo=False), c_, dd)
        dv.ghost_mode = True
        h = dv.cr_hud("t40")
        try:
            got = dv.ghost_part(h, 1453, 0.0)
        except HardStop as e:
            got = {"hard": e.result}
        return ex, got
    if load_ghost_route(1453, 1429) is not None and navmap.load_scales().get(1429):
        exG, gG = ghost_run("rz_ghost", [stall_ans, None, flip_to(1453, 74.78, 92.96)])
        bo = [c for c in exG.calls if c[0] == "backoff"]
        rG = exG.routes[:2]
        check("40 RZ1: a ghost route stall: one back-off with navghost (%s), one more try along the route (%d route "
              "legs), every route point narrow (%s), then the corpse map (%s)" % (
                  bo[0][1] if bo else None, len(rG), [all("narrow" in q["flags"] for q in r_["points"][1:]) for r_ in rG],
                  gG.get("map") if isinstance(gG, dict) else None),
              len(bo) == 1 and ";navghost;backoff:" in bo[0][1] and len(rG) == 2 and
              all(all("narrow" in q["flags"] for q in r_["points"][1:]) for r_ in rG) and
              isinstance(gG, dict) and gG.get("map") == 1453)
        exH, gH = ghost_run("rz_ghost2", [stall_ans, stall_ans])
        check("40 RZ1: a second ghost route stall: the hard stop of today (%s), one back-off (%d)" % (
            gH.get("hard") if isinstance(gH, dict) else None, len([c for c in exH.calls if c[0] == "backoff"])),
              isinstance(gH, dict) and gH.get("hard") is not None and
              len([c for c in exH.calls if c[0] == "backoff"]) == 1)
    else:
        check("40 RZ1: the ghost route 1453 / 1429 and the 1429 scale are in data/nav (needed for the stall cases)",
              False)


def run_tests_35(check, tmp):
    """Round 35: (SJ1) a failed slow-down switches off only that leg's slow points (everything off after
    jump_slow_fail_legs legs in a row or with a dead toggle); (SJ2) a plain jump whose flight contains a slow jump is
    written slow too, or neither is; (SJ3) the flight direction from jump_heading_back_yd before the tap; (CT1) the way
    back to the graph after an interaction: retrace within retrace_end_yd, the small-room fallback and the direct
    connector's refusals."""
    cfg = default_config()
    cfg["explore_enabled"] = False
    cfg["jump_slow_enabled"] = True

    def logtext(lp):
        if not os.path.isfile(lp):
            return ""
        with open(lp, encoding="utf-8") as f:
            return f.read()

    def P(spec):
        # spec in yards (map scale 2): (x, y, flags)
        return [{"x": x / 2.0, "y": y / 2.0, "mode": "run", "flags": fl.split() if fl else [], "tol": None}
                for (x, y, fl) in spec]

    dS = os.path.join(tmp, "r35_sj")
    mS = _t18_map(dS, [[(90.0, 100.0), (130.0, 100.0)]], mapid=9951)

    def drvS(name, over=None):
        c_ = dict(cfg)
        c_.update(over or {})
        lp_ = os.path.join(dS, "drive_%s.log" % name)
        dv_ = Driver(mS, _Fake16(os.path.join(dS, "exec_" + name), 9951, (50.0, 50.0), []), Log(lp_, echo=False), c_,
                     dS)
        dv_.flight_ground_why = lambda a, b: None
        dv_._run_speed = 9.1
        dv_.leg_no = 1
        return dv_, lp_

    def slow_at(o, x, y):
        return [("slow" in q["flags"]) for q in o if abs(q["x"] - x / 2.0) < 1e-6 and abs(q["y"] - y / 2.0) < 1e-6]

    # a jump J whose route turns 60 deg 4.3 yd after it: landing at run speed off the route, at walking pace on it
    c60, s60 = 0.5, 0.8660254
    BEND = [(100.0, 100.0, ""), (113.7, 100.0, "jump"), (118.0, 100.0, ""), (118.0 + 8 * c60, 100.0 + 8 * s60, ""),
            (118.0 + 16 * c60, 100.0 + 16 * s60, "")]
    # the same 40 yd further east (another place)
    BEND2 = [(x + 40.0, y, fl) for (x, y, fl) in BEND]

    # ---------------- SJ4: a slow jump that did not get over is no wall ----------------
    def drvJ(name, script, over=None, dd_=None):
        dd = dd_ or os.path.join(tmp, "r35_" + name)
        if dd_ is None:
            mm = _t25_map(dd, [[(x, y) for (x, y, _f) in BEND]], seed_passes=[[(x, y) for (x, y, _f) in BEND]],
                          mapid=9953)
        else:
            mm = navmap.NavMap(9953, mapdir=dd, scale=(2.0, 2.0))
            mm.ensure()

        def pl(start, goal, **kw):
            P_ = navmap.Plan()
            P_.ok = True
            P_.points = P(BEND)
            P_.points[0]["x"], P_.points[0]["y"] = start[0], start[1]
            P_.length = sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P_.points, P_.points[1:]))
            return P_
        mm.plan = pl
        mm.plan_approach = lambda start, goal, **kw: mm.plan(start, goal)
        ex = _Fake22(os.path.join(dd, "exec_" + name), 9953, (50.0, 50.0), list(script))    # back-off: west
        c_ = dict(cfg)
        c_.update({"leg_seed_yd": 400.0, "leg_max_yd": 400.0})
        c_.update(over or {})
        lp = os.path.join(dd, "drive_%s.log" % name)
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (50.0, 50.0, 0.0)
        dv.flight_ground_why = lambda a, b: None
        dv._run_speed = 9.1
        return mm, ex, dv, lp, dd

    def stall_at(x, y, h=0.0):
        def f(ex, rt):
            # round 39 (SJ6): the hop was made (slowjumps=1): SJ4 applies to a stall after a jump key tap only
            return "stall", x / 2.0, y / 2.0, {"stall": "%.4f,%.4f,%.1f" % (x / 2.0, y / 2.0, h), "contact": "slide",
                                               "slowjumps": "1"}
        return f

    def rows_of(mm, fn):
        return navmap.read_tsv(mm.path(fn))

    GOALJ = (BEND[-1][0] / 2.0, BEND[-1][1] / 2.0)
    mJ1, exJ1, dvJ1, lpJ1, dJ1 = drvJ("sj4a", [stall_at(114.5, 100.0)])
    sJ1, iJ1 = dvJ1.go_to(GOALJ, dvJ1.new_budget(), "t35", final_walk=False)
    w0 = exJ1.walks[0] if exJ1.walks else []
    w1 = exJ1.walks[1] if len(exJ1.walks) > 1 else []
    j0 = [q["flags"] for q in w0 if abs(q["x"] - 56.85) < 1e-4]
    j1 = [q["flags"] for q in w1 if abs(q["x"] - 56.85) < 1e-4]
    sjo = rows_of(mJ1, SLOW_JUMP_OFF_FILE)
    ltJ1 = logtext(lpJ1)
    check("35 SJ4 a: a stall 0.8 yd after the slow jump point (before the ledge): no stall row (%d), closed place (%d), "
          "contact (%d), jump rows %s (no failed one; the running retry's ok row may follow); slow_jump_off.tsv %d row(s); back-offs %d; route 1 %s -> route 2 %s; %s; "
          "logged (%s), counted %s" % (
              len(rows_of(mJ1, "stalls.tsv")), len(rows_of(mJ1, "closed_places.tsv")),
              len(rows_of(mJ1, "contacts.tsv")), [r_.get("state") for r_ in rows_of(mJ1, "jumps.tsv")], len(sjo),
              exJ1.backoffs, j0, j1, sJ1,
              "slow jump at 56.8500,50.0000 did not get over (leg ended stall 0.8 yd from it): no stall, no closed "
              "place; the point is written to slow_jump_off.tsv and the leg is walked again with a running jump" in
              ltJ1, dvJ1.stats.get("slow_jump_not_over")),
          not rows_of(mJ1, "stalls.tsv") and not rows_of(mJ1, "closed_places.tsv") and
          not rows_of(mJ1, "contacts.tsv") and
          all(r_.get("state") == "ok" for r_ in rows_of(mJ1, "jumps.tsv")) and len(sjo) == 1 and
          abs(float(sjo[0]["x"]) - 56.85) < 1e-4 and exJ1.backoffs == 1 and j0 == [["jump", "slow"]] and
          j1 == [["jump"]] and sJ1 == "arrived" and not dvJ1.stats.get("stalls") and
          dvJ1.stats.get("slow_jump_not_over") == 1 and "slow jump at 56.8500,50.0000 did not get over (leg ended "
          "stall 0.8 yd from it): no stall, no closed place; the point is written to slow_jump_off.tsv and the leg is "
          "walked again with a running jump" in ltJ1)
    mJ2, exJ2, dvJ2, lpJ2, _d = drvJ("sj4b", [], dd_=dJ1)
    oJ2, nJ2 = dvJ2.jump_bend_fix(P(BEND), "t35")
    check("35 SJ4 b: a later run on the same map plans that jump without slow (%s), note %s" % (
        slow_at(oJ2, 113.7, 100.0), nJ2[:1]),
          slow_at(oJ2, 113.7, 100.0) == [False] and nJ2 and "a walking hop did not get over it on " in nJ2[0] and
          "(slow_jump_off.tsv)" in nJ2[0])
    mJ3, exJ3, dvJ3, lpJ3, _d = drvJ("sj4c", [stall_at(114.5, 100.0), stall_at(114.5, 100.0)])
    try:
        sJ3, iJ3 = dvJ3.go_to(GOALJ, dvJ3.new_budget(), "t35", final_walk=False)
    except HardStop as e:
        sJ3, iJ3 = "hardstop", e.result
    check("35 SJ4 c: the retry at run pace stalls there again: ordinary stall handling (stall rows %d, closed places "
          "%d, stalls counted %s); %s %s" % (len(rows_of(mJ3, "stalls.tsv")), len(rows_of(mJ3, "closed_places.tsv")),
                                              dvJ3.stats.get("stalls"), sJ3, str(iJ3)[:80]),
          len(rows_of(mJ3, "stalls.tsv")) >= 1 and dvJ3.stats.get("stalls", 0) >= 1 and
          dvJ3.stats.get("slow_jump_not_over") == 1)
    mJ4, exJ4, dvJ4, lpJ4, _d = drvJ("sj4d", [stall_at(103.7, 100.0)])
    try:
        sJ4, iJ4 = dvJ4.go_to(GOALJ, dvJ4.new_budget(), "t35", final_walk=False)
    except HardStop as e:
        sJ4, iJ4 = "hardstop", e.result
    check("35 SJ4 d: a stall 10 yd before the slow jump point: ordinary handling (stall rows %d, stalls %s, not over "
          "%s, slow_jump_off rows %d)" % (len(rows_of(mJ4, "stalls.tsv")), dvJ4.stats.get("stalls"),
                                          dvJ4.stats.get("slow_jump_not_over"), len(rows_of(mJ4, SLOW_JUMP_OFF_FILE))),
          len(rows_of(mJ4, "stalls.tsv")) >= 1 and dvJ4.stats.get("stalls", 0) >= 1 and
          not dvJ4.stats.get("slow_jump_not_over") and not rows_of(mJ4, SLOW_JUMP_OFF_FILE))
    mJ5, exJ5, dvJ5, lpJ5, _d = drvJ("sj4e", [stall_at(114.5, 100.0)], over={"jump_slow_learn_off": False})
    sJ5, iJ5 = dvJ5.go_to(GOALJ, dvJ5.new_budget(), "t35", final_walk=False)
    w51 = exJ5.walks[1] if len(exJ5.walks) > 1 else []
    check("35 SJ4 e: jump_slow_learn_off false: no stall row (%d), back-off %d, route 2 plain (%s), no file (%s); %s" % (
        len(rows_of(mJ5, "stalls.tsv")), exJ5.backoffs, [q["flags"] for q in w51 if abs(q["x"] - 56.85) < 1e-4],
        os.path.exists(mJ5.path(SLOW_JUMP_OFF_FILE)), sJ5),
          not rows_of(mJ5, "stalls.tsv") and not rows_of(mJ5, "closed_places.tsv") and exJ5.backoffs == 1 and
          [q["flags"] for q in w51 if abs(q["x"] - 56.85) < 1e-4] == [["jump"]] and sJ5 == "arrived" and
          not rows_of(mJ5, SLOW_JUMP_OFF_FILE) and DEFAULT_CONFIG.get("jump_slow_learn_off") is True)
    mJ6, exJ6, dvJ6, lpJ6, _d = drvJ("sj4n", [lambda ex, rt: ("nojump", 113.0 / 2.0, 50.0, {"reason": "water"})])
    sJ6, iJ6 = dvJ6.go_to(GOALJ, dvJ6.new_budget(), "t35", final_walk=False)
    # round 39 (SJ6): a nojump is no hop that fell short: never SJ4, never slow_jump_off.tsv (was: handled the same)
    check("35 SJ4: nojump 0.7 yd before the slow jump point: not SJ4 since round 39 (not over %s, file rows %d); %s" % (
        dvJ6.stats.get("slow_jump_not_over"), len(rows_of(mJ6, SLOW_JUMP_OFF_FILE)), sJ6),
          not dvJ6.stats.get("slow_jump_not_over") and not rows_of(mJ6, SLOW_JUMP_OFF_FILE))
    # ---------------- SJ1 ----------------
    dv1, lp1 = drvS("sj1")
    o1, _n = dv1.jump_bend_fix(P(BEND), "t35")
    sp1 = list(dv1._leg_slow_pts)
    dv1.note_slow_jumps({"slowjumps": "0", "slowjump_failed": "1"}, "arrived", sp1, "t35")
    dv1.leg_no = 2
    o1b, n1b = dv1.jump_bend_fix(P(BEND), "t35")
    o1c, _n = dv1.jump_bend_fix(P(BEND2), "t35")
    lt1 = logtext(lp1)
    check("35 SJ1: slowjump_failed=1 in leg 1 (slow there: %s): its slow point written plain in leg 2 (%s, note %s), a "
          "slow point elsewhere still slow (%s); slow jumps not off (%s); the local line logged (%s); counted %s" % (
              slow_at(o1, 113.7, 100.0), slow_at(o1b, 113.7, 100.0), n1b[:1], slow_at(o1c, 153.7, 100.0),
              getattr(dv1, "_slow_jump_off", None), "the slow points of this leg (56.8500,50.0000) are written "
              "without slow for the rest of this run (other slow jumps stay" in lt1,
              dv1.stats.get("slow_jump_local_off")),
          slow_at(o1, 113.7, 100.0) == [True] and slow_at(o1b, 113.7, 100.0) == [False] and n1b and
          "it was not slowed in leg 1 of this run" in n1b[0] and slow_at(o1c, 153.7, 100.0) == [True] and
          not getattr(dv1, "_slow_jump_off", None) and dv1.stats.get("slow_jump_local_off") == 1 and
          "leg 1: 1 slow jump(s) not slowed: the slow points of this leg (56.8500,50.0000) are written without slow "
          "for the rest of this run (other slow jumps stay" in lt1)
    # three legs in a row with slowjump_failed -> everything off (today's line)
    dv2, lp2 = drvS("sj1row")
    offs = []
    for k_ in range(3):
        dv2.leg_no = k_ + 1
        dv2.note_slow_jumps({"slowjumps": "0", "slowjump_failed": "1"}, "arrived", [(60.0 + k_, 50.0)], "t35")
        offs.append(bool(getattr(dv2, "_slow_jump_off", None)))
    o2, n2 = dv2.jump_bend_fix(P(BEND2), "t35")
    check("35 SJ1: three legs in a row with slowjump_failed: everything off after the third (%s), today's line (%s), "
          "another place not slow then (%s, %s)" % (
              offs, "leg 3: 1 slow jump(s) not slowed (the run/walk toggle did not take): jump points are written "
              "without slow for the rest of this run" in logtext(lp2), slow_at(o2, 153.7, 100.0), n2[:1]),
          offs == [False, False, True] and "leg 3: 1 slow jump(s) not slowed (the run/walk toggle did not take): jump "
          "points are written without slow for the rest of this run" in logtext(lp2) and
          slow_at(o2, 153.7, 100.0) == [False] and n2 and "slow jumps are off for the rest of this run" in n2[0])
    # a leg with all its slow jumps done in between resets the count
    dv3, lp3 = drvS("sj1reset")
    seq3 = [("1", "0"), ("1", "0"), ("0", "2"), ("1", "0"), ("1", "0")]
    offs3 = []
    for k_, (f_, d_) in enumerate(seq3):
        dv3.leg_no = k_ + 1
        dv3.note_slow_jumps({"slowjumps": d_, "slowjump_failed": f_}, "arrived", [(60.0 + k_, 50.0)], "t35")
        offs3.append(bool(getattr(dv3, "_slow_jump_off", None)))
    check("35 SJ1: fail, fail, a leg with all slow jumps done, fail, fail: never all off (%s; row %s)" % (
        offs3, getattr(dv3, "_slow_fail_row", None)), offs3 == [False] * 5 and getattr(dv3, "_slow_fail_row", 0) == 2)
    dv4, lp4 = drvS("sj1dead")
    dv4.walk_toggle_dead = lambda: True
    dv4.note_slow_jumps({"slowjumps": "0", "slowjump_failed": "1"}, "arrived", [(60.0, 50.0)], "t35")
    check("35 SJ1: walk_toggle_dead -> off at once (%s)" % getattr(dv4, "_slow_jump_off", None),
          bool(getattr(dv4, "_slow_jump_off", None)) and DEFAULT_CONFIG.get("jump_slow_fail_legs") == 3)

    # ---------------- SJ2 ----------------
    SJ2 = [(100.0, 100.0, ""), (110.0, 100.0, "jump")] + BEND[1:]
    dv5, lp5 = drvS("sj2")
    o5, n5 = dv5.jump_bend_fix(P(SJ2), "t35")
    check("35 SJ2: a plain jump 3.7 yd before a jump the bend test writes slow: both slow (%s, %s), the note (%s)" % (
        slow_at(o5, 110.0, 100.0), slow_at(o5, 113.7, 100.0), [n_ for n_ in n5 if "also slow" in n_]),
          slow_at(o5, 110.0, 100.0) == [True] and slow_at(o5, 113.7, 100.0) == [True] and
          any("jump at 55.0000,50.0000: also slow: the slow jump at 56.8500,50.0000 lies inside its flight (3.7 "
              "yd)" in n_ for n_ in n5) and len(dv5._leg_slow_pts) == 2)
    dv6, lp6 = drvS("sj2x", {"jump_slow_exclude": ["55.0000,50.0000"]})
    o6, n6 = dv6.jump_bend_fix(P(SJ2), "t35")
    check("35 SJ2: the plain one in jump_slow_exclude: neither slow (%s, %s), the note says why (%s)" % (
        slow_at(o6, 110.0, 100.0), slow_at(o6, 113.7, 100.0), n6[:1]),
          slow_at(o6, 110.0, 100.0) == [False] and slow_at(o6, 113.7, 100.0) == [False] and n6 and
          "a plain jump 3.7 yd before the slow jump at 56.8500,50.0000 (at 55.0000,50.0000) would still be in the air "
          "there and may not be slow: it is in jump_slow_exclude" in n6[0] and "left as planned" in n6[0])
    dv6b, lp6b = drvS("sj2plain")
    o6b, n6b = dv6b.jump_bend_fix(P([(100.0, 100.0, ""), (105.0, 100.0, "jump"), (125.0, 100.0, "")]), "t35")
    check("35 SJ2: a plain jump on a straight line alone: unchanged (%s, %s)" % (slow_at(o6b, 105.0, 100.0), n6b),
          slow_at(o6b, 105.0, 100.0) == [False] and not n6b)

    # ---------------- SJ3 ----------------
    c23, s23 = math.cos(math.radians(23.0)), math.sin(math.radians(23.0))
    J3 = (110.0 + 0.55 * c23, 100.0 + 0.55 * s23)
    SJ3 = [(100.0, 100.0, ""), (110.0, 100.0, ""), (J3[0], J3[1], "jump"), (J3[0] + 15 * c23, J3[1] + 15 * s23, "")]
    dv7, lp7 = drvS("sj3")
    o7, n7 = dv7.jump_bend_fix(P(SJ3), "t35")
    dv8, lp8 = drvS("sj3off", {"jump_heading_back_yd": 0})
    o8, n8 = dv8.jump_bend_fix(P(SJ3), "t35")
    STR = [(100.0, 100.0, ""), (110.0, 100.0, "jump"), (125.0, 100.0, "")]
    o9, n9 = dv7.jump_bend_fix(P(STR), "t35")
    check("35 SJ3: a jump 0.55 yd after a 23-deg bend: slow with the heading from 3 yd back (%s, %s); "
          "jump_heading_back_yd 0: not (%s, %s); after a long straight segment: unchanged (%s, %s)" % (
              slow_at(o7, J3[0], J3[1]), n7[:1], slow_at(o8, J3[0], J3[1]), n8, slow_at(o9, 110.0, 100.0), n9),
          slow_at(o7, J3[0], J3[1]) == [True] and n7 and "taken at walking pace (slow)" in n7[0] and
          slow_at(o8, J3[0], J3[1]) == [False] and not n8 and slow_at(o9, 110.0, 100.0) == [False] and not n9 and
          DEFAULT_CONFIG.get("jump_heading_back_yd") == 3.0)
    uh = dv7.jump_heading_back(P(SJ3), 2, 0.5, 3.0)
    check("35 SJ3: the heading from 3 yd before the tap: %.1f deg (the segment into J: 23 deg)" % (
        math.degrees(math.atan2(uh[1], uh[0])) if uh else -1),
          uh is not None and abs(math.degrees(math.atan2(uh[1], uh[0]))) < 2.0)

    # ---------------- CT1 ----------------
    def drvC(name, start_yd, stall=None, water=None, over=None, track=True):
        dd = os.path.join(tmp, "r35_" + name)
        mm = _t18_map(dd, [[(100.0, 100.0), (200.0, 100.0)]], water, mapid=9952)
        if stall:
            mm.log_stall(stall[0] / 2.0, stall[1] / 2.0, 270.0, "exec:t35:1", "ground=UNKNOWN")
            mm.built = False
            mm.ensure()
        if track:
            # the last track: on the line at x 140, then 4 yd north (y grows) off the graph
            mm.update_last_track([(70.0, 50.0), (70.0, 50.5), (70.0, 51.0), (70.0, 51.5), (70.0, 52.0)], "exec:t35:1")
        st = (start_yd[0] / 2.0, start_yd[1] / 2.0)

        class _ExC(_Fake16):
            mmscans = 0

            def mmscan(self, png=None):
                self.mmscans += 1
                return {"result": "ok", "ground_cells": "0"}
        ex = _ExC(os.path.join(dd, "exec"), 9952, st, [])
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (st[0], st[1], 0.0)
        dv.look = lambda why: 1
        dv._last_look_ground = 0      # a small room: the look saw no ground
        got = None
        try:
            pts = dv.connector_leg(dv.new_budget(), "t35", (90.0, 50.0))
        except HardStop as e:
            got, pts = e.result, None
        return mm, dv, pts, got, logtext(lp)
    mC1, dvC1, pC1, gC1, lC1 = drvC("ct1a", (141.4, 104.0))
    check("35 CT1 a: 1.4 yd from the end of the last track, free hop: retrace (%s), first point the track's end "
          "(%s)" % (
        "back the way it came" in lC1, (pC1[1]["x"], pC1[1]["y"]) if pC1 and len(pC1) > 1 else None),
          pC1 and "back the way it came" in lC1 and abs(pC1[1]["x"] - 70.0) < 1e-6 and abs(pC1[1]["y"] - 52.0) < 1e-6
          and abs(pC1[-1]["x"] - 70.0) < 1e-6 and abs(pC1[-1]["y"] - 50.0) < 1e-6)
    mC2, dvC2, pC2, gC2, lC2 = drvC("ct1a_blk", (141.4, 104.0), stall=(140.7, 105.6))
    blk2 = mC2.line_blocked(141.4, 104.0, 140.0, 104.0, 1.0, near_side_ok=True)
    check("35 CT1 a: the same with a BLOCKED cell in the hop (%s): no retrace (%s)" % (blk2, "back the way it came" in
                                                                                     lC2),
          blk2 and "back the way it came" not in lC2)
    mC3, dvC3, pC3, gC3, lC3 = drvC("ct1a_far", (142.5, 104.0))
    check("35 CT1 a: 2.5 yd from the track's end (beyond retrace_end_yd 2.0): no retrace (%s); default %s" % (
        "back the way it came" in lC3, DEFAULT_CONFIG.get("retrace_end_yd")),
          "back the way it came" not in lC3 and DEFAULT_CONFIG.get("retrace_end_yd") == 2.0)
    mC4, dvC4, pC4, gC4, lC4 = drvC("ct1b", (140.6, 102.0), stall=(139.0, 101.8), track=False,
                                    over={"connector_near_yd": 0})
    near4 = [(round(d_, 2), mC4.gx[nd_]) for d_, nd_ in mC4.nodes_near(140.6, 102.0, 3.0)][:3]
    check("35 CT1 b: small room, a BLOCKED cell within 1.0 yd of the way to the nearest node (%s): not taken; a free "
          "one is (%s); the refusals in one line (%s)" % (
              near4, (round(pC4[-1]["x"] * 2.0, 2), round(pC4[-1]["y"] * 2.0, 2)) if pC4 else None,
              [ln_ for ln_ in lC4.splitlines() if "connector (small room)" in ln_][:1]),
          pC4 and abs(pC4[-1]["x"] * 2.0 - 142.0) < 1e-6 and abs(pC4[-1]["y"] * 2.0 - 100.0) < 1e-6 and
          "small room" in lC4 and lC4.count("connector (small room): 2 node(s) within 3 yd not taken straight") == 1)
    mC5, dvC5, pC5, gC5, lC5 = drvC("ct1c", (140.0, 101.0), water=[(140.0, 101.0)], track=False)
    open(os.path.join(tmp, "r35_ct1c", "drive.log"), "w").close()
    nn5 = len([1 for d_, nd_ in mC5.nodes_near(140.0, 101.0, 10.5) if mC5.gadj[nd_]])
    r5 = dvC5.direct_connector((90.0, 50.0), False, 3.0, [], lim=10.5)
    l5 = logtext(os.path.join(tmp, "r35_ct1c", "drive.log"))
    check("35 CT1 c: %d nodes refused by the direct connector (water in the way): one log line (%d), '(+%d more)' "
          "(%s); none taken (%s)" % (nn5, l5.count("not taken straight"), nn5 - 1, "(+%d more)" % (nn5 - 1) in l5, r5),
          nn5 >= 20 and r5 is None and l5.count("not taken straight") == 1 and
          ("connector: %d node(s) within 10.5 yd not taken straight: the node" % nn5) in l5 and
          "(+%d more)" % (nn5 - 1) in l5)
    # the way interact2 walked goes onto the last track
    mC6, dvC6, _p, _g, _l = drvC("ct1ia", (141.4, 104.0))
    ex6 = dvC6.ex

    def ia6(npc_id, x, y, close="close", **kw):
        ex6.x, ex6.y = 70.55, 52.3
        return ex6._res("interact2", "silent", {"npc": str(npc_id), "pos": "70.5500,52.3000", "steps": "1",
                                                "path": "70.0000,52.0000|70.3000,52.2000|70.5500,52.3000"})
    ex6.interact = ia6
    dvC6.pos = (70.0, 52.0, 0.0)
    dvC6.cfg["sight_stand_max_yd"] = 14.0
    try:
        dvC6.do_interact("777", (71.0, 52.5), "t35", max_steps=1, sight=0)
    except Exception as e:  # noqa
        dvC6.log("t35: do_interact raised %s" % e)
    lt6 = mC6.last_track()
    check("35 CT1 a: an interact2 that moved: its path and end appended to the last track (end %s, on_graph %s, %d "
          "points)" % (lt6.get("after", [None])[-1], lt6.get("on_graph"), len(lt6.get("after", []))),
          lt6.get("after") and abs(lt6["after"][-1][0] - 70.55) < 1e-6 and abs(lt6["after"][-1][1] - 52.3) < 1e-6 and
          lt6.get("on_graph") is not None and dvC6.stats.get("ia_track_appended") == 1)
    # ---------------- TG1: run-speed rows right after a landing / a segment change are no dead toggle ----------------
    dT = os.path.join(tmp, "r35_tg1")
    mT = _t31_map(dT, [[(50.0, 50.0), (100.0, 50.0)]], mapid=9954)
    cT = dict(cfg)
    cT["prefix_steps"] = ["navchar:123456", "navset:keyrunwalk:NUMDIV"]
    # round 46: these cases test the one-leg rule of round 35: the old values of the round-46 toggle keys
    cT.update({"walk_toggle_dead_min_rows": 2, "walk_toggle_dead_min_legs": 1,
               "walk_toggle_dead_skip_doubtful": False})

    def drvT(name):
        dv_ = Driver(mT, _Fake16(os.path.join(dT, "exec_" + name), 9954, (50.0, 50.0), []),
                     Log(os.path.join(dT, "drive_%s.log" % name), echo=False), dict(cT), dT)
        dv_._walk_toggle_path = os.path.join(dT, "wt_%s.json" % name)
        dv_.leg_no = 1
        return dv_

    def rec(dv_):
        return (Driver._walk_toggle_read(dv_._walk_toggle_path).get("records") or {}).get("123456|NUMDIV") or {}

    def lg(modes):
        return [{"x": 50.0 + k_, "y": 50.0, "mode": md, "flags": []} for k_, md in enumerate(modes)]
    # 02:45:35: an earlier walk segment at walking pace, run, the jump, 13 rows in the air, 5 ground rows at run speed
    # 0.13 s after landing, then walking pace
    legT1 = lg(["walk", "walk", "run", "run", "walk", "walk"])
    rT1 = [(k_ * 100, 50.0 + 0.25 * k_ / 10.0, 50.0, 2.5, 1) for k_ in range(16)]
    rT1 += [(1600 + k_ * 100, 52.0 + 0.1 * k_, 50.0, 9.1, 2 if k_ < 5 else 3) for k_ in range(10)]
    rT1 += [(2600 + k_ * 100, 53.0 + 0.1 * k_, 50.0, 9.1, 4, "W", "0x24207") for k_ in range(13)]
    rT1 += [(3833 + k_ * 33, 54.3 + 0.05 * k_, 50.0, 9.1, 4, "W", "0x24007") for k_ in range(5)]
    rT1 += [(4100 + k_ * 100, 54.6 + 0.025 * k_, 50.0, 2.5, 4 if k_ < 5 else 5, "W", "0x24007") for k_ in range(10)]
    dvT1 = drvT("land")
    nT1 = dvT1.walk_speed_note(legT1, {"csv": _t31_csv(os.path.join(dT, "land.csv"), rT1)}, "t35")
    dvT1.note_walk_toggle(nT1, "t35", {"result": "arrived"})
    check("35 TG1: five ground rows at run speed 0.13 s after a landing next to walking pace: not dead (%d, dead %s), "
          "ok recorded (%s)" % (nT1, dvT1.walk_toggle_dead(), rec(dvT1).get("state")),
          nT1 == 0 and not dvT1.walk_toggle_dead() and rec(dvT1).get("state") == "ok")
    # every walk segment at run speed on the ground for 30 rows: dead as today
    dvT2 = drvT("dead")
    rT2 = [(k_ * 100, 50.0 + 0.09 * k_, 50.0, 9.1, 1) for k_ in range(30)]
    nT2 = dvT2.walk_speed_note(lg(["walk", "walk", "walk"]), {"csv": _t31_csv(os.path.join(dT, "dead.csv"), rT2)},
                               "t35")
    dvT2.note_walk_toggle(nT2, "t35", {"result": "arrived"})
    check("35 TG1: walk segments all at run speed on the ground for 30 rows: dead as today (%d rows counted, dead %s, "
          "record %s)" % (nT2, dvT2.walk_toggle_dead(), rec(dvT2).get("state")),
          nT2 >= 2 and dvT2.walk_toggle_dead() and rec(dvT2).get("state") == "dead")
    # a walk segment entered from a run segment: 4 rows at run speed within 600 ms, then (3 rows) walking pace
    dvT3 = drvT("enter")
    rT3 = [(k_ * 100, 50.0 + 0.09 * k_, 50.0, 9.1, 1) for k_ in range(10)]
    rT3 += [(1000 + k_ * 100, 51.0 + 0.09 * k_, 50.0, 9.1, 2) for k_ in range(4)]
    rT3 += [(1400 + k_ * 100, 51.4 + 0.025 * k_, 50.0, 2.5, 2) for k_ in range(3)]
    nT3 = dvT3.walk_speed_note(lg(["walk", "run", "walk"]), {"csv": _t31_csv(os.path.join(dT, "enter.csv"), rT3)},
                               "t35")
    dvT3.note_walk_toggle(nT3, "t35", {"result": "arrived"})
    check("35 TG1: 4 rows at run speed within 600 ms of entering the walk segment: not dead (%d, dead %s, record %s)" % (
        nT3, dvT3.walk_toggle_dead(), rec(dvT3).get("state")),
          nT3 == 0 and not dvT3.walk_toggle_dead() and rec(dvT3).get("state") != "dead")
    # rule 2 alone: 6 rows at run speed late in a walk segment next to 8 rows at walking pace
    dvT4 = drvT("mixed")
    rT4 = [(k_ * 100, 50.0 + 0.025 * k_, 50.0, 2.5, 1) for k_ in range(8)]
    rT4 += [(800 + k_ * 100, 50.2 + 0.09 * k_, 50.0, 9.1, 1) for k_ in range(6)]
    nT4 = dvT4.walk_speed_note(lg(["walk", "walk", "walk"]), {"csv": _t31_csv(os.path.join(dT, "mixed.csv"), rT4)},
                               "t35")
    check("35 TG1: run-speed rows next to WALK_PACE_ROWS rows at walking pace: transitions, not dead (%d), logged (%s)" % (
        nT4, "transitions, not a dead toggle" in logtext(os.path.join(dT, "drive_mixed.log"))),
          nT4 == 0 and "leg 1: 6 row(s) at run speed on walk segments next to 8 rows at walking pace: transitions, not "
          "a dead toggle" in logtext(os.path.join(dT, "drive_mixed.log")))
    # ---------------- F2: no flight_ground_why with the flight-path rewrite off ----------------
    calls = []
    dvF2, lpF2 = drvS("f2off", {"jump_slow_enabled": False})
    dvF2.flight_ground_why = lambda a, b: (calls.append((a, b)), None)[1]
    oF2, nF2 = dvF2.jump_bend_fix(P(BEND), "t35")
    callsT = []
    dvF2t, lpF2t = drvS("f2on", {"jump_slow_enabled": False, "jump_flight_path_enabled": True})
    dvF2t.flight_ground_why = lambda a, b: (callsT.append((a, b)), None)[1]
    oF2t, nF2t = dvF2t.jump_bend_fix(P(BEND), "t35")
    check("35 F2: jump_flight_path_enabled False: the switched-off note (%s), flight_ground_why not called (%d); True: "
          "called as before (%d), the rewrite applied (%s)" % (nF2[:1], len(calls), len(callsT), nF2t[:1]),
          nF2 and "left as planned (the flight-path rewrite is switched off: jump_flight_path_enabled)" in nF2[0] and
          not calls and len(callsT) == 2 and nF2t and "route follows the flight path" in nF2t[0])
    # the round summary line
    dv1.stats["ia_track_appended"] = 1
    dv1.summary({}, [], dv1.ex.clock(), time.time())
    check("35: the round summary line names the counters (%s)" % (
        "slow points written plain after a failed slow-down in their leg 1; interact2 moves appended to the last "
        "track 1" in logtext(lp1)), "round 35: slow jumps that did not get over (walked again with a running jump, no "
        "wall recorded) 0; slow points written plain after a failed slow-down in their leg 1; interact2 moves appended "
        "to the last track 1" in logtext(lp1))


def _t37_map(tmp, name, passes, contacts=(), water=(), jumps=()):
    """Round 37 synthetic map (_t25_map, scale 2, yards): contacts (x, y, src) yards, water [(x, y)] yards of minimap
    water seen from close up, jumps [(x, y, heading)] yards of ok jump places."""
    m = _t25_map(os.path.join(tmp, "r37_%s" % name), passes)
    if contacts:
        navmap.write_tsv(m.path("contacts.tsv"), ["t", "x", "y", "src"],
                         [["1000.000", "%.4f" % (x / 2.0), "%.4f" % (y / 2.0), s] for (x, y, s) in contacts])
    if water:
        navmap.write_tsv(m.path("mmwater.tsv"), ["t", "x", "y", "seen_yd", "src"],
                         [["1000.000", "%.4f" % (x / 2.0), "%.4f" % (y / 2.0), "4.0", "exec:t37:0:out"]
                          for (x, y) in water])
    if jumps:
        navmap.write_tsv(m.path("jumps.tsv"), ["t", "x", "y", "heading", "state", "src", "note"],
                         [["1000.000", "%.4f" % (x / 2.0), "%.4f" % (y / 2.0), "%.1f" % h, "ok", "t37", "t37"]
                          for (x, y, h) in jumps])
    m.built = False
    m.ensure()
    return m


def _t37_row(x0, x1, y, sessions, step=0.2):
    """Contacts along y from x0 to x1 (yards), the sessions taking turns (src exec:3700000<k>:1)."""
    out, k = [], 0
    while x0 + k * step <= x1 + 1e-9:
        out.append((x0 + k * step, y, "exec:3700000%d:1" % (k % sessions)))
        k += 1
    return out


def _t37_plan(m, a, b, relief=True):
    """(plan, (pts0, pts1, out, meta) of the relief call or None) from a to b (yards) with contact relief on / off."""
    cap = {}
    orig = navmap.NavMap._relieve_contacts

    def wrap(pts0, pts1, kinds, keep, meta, devs):
        r = orig(m, pts0, pts1, kinds, keep, meta, devs)
        cap["c"] = (list(pts0), list(pts1), list(r[0]), r[2])
        return r
    m._relieve_contacts = wrap
    m.contact_relief_enabled = relief
    try:
        P = m.plan((a[0] / 2.0, a[1] / 2.0), (b[0] / 2.0, b[1] / 2.0), explore=False, final_walk=False)
    finally:
        del m._relieve_contacts
        m.contact_relief_enabled = True
    return P, cap.get("c")


def _t37_y_at(P, xv):
    """y (yards) of the route where it crosses x = xv (yards), or None."""
    q = [(p["x"] * 2.0, p["y"] * 2.0) for p in P.points]
    for (ax, ay), (bx, by) in zip(q, q[1:]):
        if (ax - xv) * (bx - xv) <= 0.0 and ax != bx:
            return ay + (by - ay) * (xv - ax) / (bx - ax)
    return None


def _t37_dmin(P, pts):
    """Smallest distance (yards) from the route's segments to the points pts (yards)."""
    q = [(p["x"] * 2.0, p["y"] * 2.0) for p in P.points]
    return min(navmap.dist_pt_seg(c[0], c[1], a[0], a[1], b[0], b[1]) for c in pts for a, b in zip(q, q[1:]))


def _t37_stops(P):
    return sum(1 for q in P.points if "stop" in q["flags"])


def run_tests_37(check, tmp):
    """Round 37 (CR1): contact relief - route points keep clear of dense slide contacts (three sessions within
    0.5 yd), inside the band of the executor's own clean passes, with the centring guards."""
    a, b = (105.0, 100.1), (175.0, 100.1)
    east5 = [[(100.0, 100.0 + dy), (180.0, 100.0 + dy)] for dy in (0.0, 0.05, 0.1, 0.15, 0.2)]
    west2 = [[(180.0, 100.7), (100.0, 100.7)]] * 2
    wall = _t37_row(138.0, 142.0, 99.7, 3)
    wxy = [(x, y) for (x, y, _s) in wall]
    cases = {}

    # (a) five eastward passes sliding along a wall on their left, two westward passes 0.5 yd further right
    mA = _t37_map(tmp, "a", east5 + west2, wall)
    PAo, _c = _t37_plan(mA, a, b, False)
    PA, cA = _t37_plan(mA, a, b)
    yA = _t37_y_at(PA, 140.0)
    cases["a"] = (mA, a, b)
    check("37 (a): dense contacts 0.3 yd left of the passes (3 sessions): the route at x 140 moves right to y %s "
          "(route points >= 0.75 yd from the contacts, the polyline %.2f yd at the ends of the row; off: y %s, %.2f yd), "
          "not beyond the outermost pass + 0.1 (100.8); relieved %s; "
          "stop flags %d -> %d; note %s" % (
              "%.2f" % yA if yA is not None else "-", _t37_dmin(PA, wxy) if PA.ok else -1.0,
              "%.2f" % (_t37_y_at(PAo, 140.0) or 0.0), _t37_dmin(PAo, wxy) if PAo.ok else -1.0,
              getattr(PA, "relieved", 0), _t37_stops(PAo), _t37_stops(PA),
              [t_ for t_ in PA.notes if t_.startswith("contact relief")][:1]),
          PA.ok and PAo.ok and yA is not None and yA - 99.7 >= 0.75 and yA <= 100.8 + 1e-6 and
          min(math.hypot(q["x"] * 2.0 - c[0], q["y"] * 2.0 - c[1]) for q in PA.points for c in wxy) >= 0.75 and
          _t37_dmin(PA, wxy) > _t37_dmin(PAo, wxy) + 0.25 and
          getattr(PA, "relieved", 0) > 0 and _t37_stops(PA) <= _t37_stops(PAo) and
          any(t_.startswith("contact relief: ") for t_ in PA.notes) and "relieved=" in PA.summary())
    nrel = sum(1 for v in cA[3].values() if v.get("relieved")) if cA else -1
    nmov = sum(1 for p1_, o_ in zip(cA[1], cA[2]) if p1_ != o_) if cA else -2
    check("37 (a): the moved points (%d) are marked relieved in the point meta (%d), plan count %s" % (
        nmov, nrel, getattr(PA, "relieved", 0)), nrel == nmov == getattr(PA, "relieved", 0) and nrel > 0)

    # (b) the same without the two far passes: the move ends at the outermost own pass + 0.1 yd
    mB = _t37_map(tmp, "b", east5, wall)
    PB, _c = _t37_plan(mB, a, b)
    yB = _t37_y_at(PB, 140.0)
    cases["b"] = (mB, a, b)
    check("37 (b): no pass further right: the route at x 140 ends at the outermost pass + 0.1 (y %s, wanted 100.30)" % (
        "%.3f" % yB if yB is not None else "-"),
        PB.ok and yB is not None and abs(yB - 100.3) <= 0.02 and getattr(PB, "relieved", 0) > 0)

    # (c) contacts of two sessions only / one session with twenty rows: nothing moves
    for nm_, rows_ in (("two sessions", _t37_row(138.0, 142.0, 99.7, 2)),
                       ("one session, 20 rows", _t37_row(138.0, 141.8, 99.7, 1))):
        mC = _t37_map(tmp, "c%d" % len(cases), east5 + west2, rows_)
        PCo, _c = _t37_plan(mC, a, b, False)
        PC, _c = _t37_plan(mC, a, b)
        cases["c%d" % len(cases)] = (mC, a, b)
        check("37 (c): %s (%d rows): no dense contact (%d), nothing moves (relieved %s), the route as with relief off "
              "(%s)" % (nm_, len(rows_), sum(len(v) for v in mC.contact_dense_idx.values()), getattr(PC, "relieved", 0),
                        [(q["x"], q["y"]) for q in PC.points] == [(q["x"], q["y"]) for q in PCo.points]),
              PC.ok and not mC.contact_dense_idx and not getattr(PC, "relieved", 0) and
              [(q["x"], q["y"], q["flags"]) for q in PC.points] == [(q["x"], q["y"], q["flags"]) for q in PCo.points])

    # (d) a doorway 1.4 yd wide: dense contacts on both sides; the route runs through the middle
    door = _t37_row(139.7, 140.3, 99.3, 3, 0.15) + _t37_row(139.7, 140.3, 100.7, 3, 0.15)
    pd = [[(100.0, 99.7 + dy), (180.0, 99.7 + dy)] for dy in (0.0, 0.05, 0.1)] + \
        [[(180.0, 100.3), (100.0, 100.3)]] * 2
    mD = _t37_map(tmp, "d", pd, door)
    PDo, _c = _t37_plan(mD, (105.0, 99.75), (175.0, 99.75), False)
    PD, _c = _t37_plan(mD, (105.0, 99.75), (175.0, 99.75))
    yD, yDo = _t37_y_at(PD, 140.0), _t37_y_at(PDo, 140.0)
    cases["d"] = (mD, (105.0, 99.75), (175.0, 99.75))
    check("37 (d): a doorway 1.4 yd wide (contacts y 99.3 / 100.7): the route at x 140 runs through the middle (y %s; "
          "off: %s), stop flags %d -> %d" % ("%.3f" % yD if yD is not None else "-",
                                             "%.3f" % yDo if yDo is not None else "-", _t37_stops(PDo), _t37_stops(PD)),
          PD.ok and yD is not None and abs(yD - 100.0) <= 0.09 and yDo is not None and abs(yDo - 100.0) > 0.2 and
          _t37_stops(PD) <= _t37_stops(PDo))

    # (e) a corner: the passes turn 40 deg over 3 yd at the contacts (inside of the turn, right); one pass the other
    # way 0.7 yd further out
    def bend(dy):
        pl, x, y, h = [(100.0, 100.0 + dy), (136.0, 100.0 + dy)], 136.0, 100.0 + dy, 0.0
        for _k in range(4):
            h += 10.0
            x, y = x + 0.75 * math.cos(math.radians(h)), y + 0.75 * math.sin(math.radians(h))
            pl.append((x, y))
        pl.append((x + 30.0 * math.cos(math.radians(40.0)), y + 30.0 * math.sin(math.radians(40.0))))
        return pl
    pe = [bend(dy) for dy in (0.0, 0.1, 0.2)] + [list(reversed(bend(-0.7)))]
    mid = bend(0.1)[3]
    rx_, ry_ = -math.sin(math.radians(20.0)), math.cos(math.radians(20.0))
    ux_, uy_ = math.cos(math.radians(20.0)), math.sin(math.radians(20.0))
    corner = [(mid[0] + 0.45 * rx_ + al * ux_, mid[1] + 0.45 * ry_ + al * uy_, "exec:3700000%d:1" % (k % 3))
              for k, al in enumerate((-0.3, -0.15, 0.0, 0.15, 0.3))]
    cxy = [(x, y) for (x, y, _s) in corner]
    end_e = bend(0.1)[-1]
    ae, be = (105.0, 100.1), (end_e[0] - 3.0, end_e[1] - 3.0 * math.tan(math.radians(40.0)))
    mE = _t37_map(tmp, "e", pe, corner)
    PEo, _c = _t37_plan(mE, ae, be, False)
    PE, cE = _t37_plan(mE, ae, be)
    cases["e"] = (mE, ae, be)
    cor_ok, ch_ok, dpts = False, False, None
    if cE:
        p0_, p1_, o_, _m = cE
        kc = min(range(len(p0_)), key=lambda k: math.hypot(p0_[k][0] - mid[0], p0_[k][1] - mid[1]))
        dmin_ = lambda p: min(math.hypot(p[0] - c[0], p[1] - c[1]) for c in cxy)      # noqa: E731
        cor_ok = p1_[kc] == p0_[kc] and dmin_(o_[kc]) > dmin_(p0_[kc]) + 0.05
        dpts = min(dmin_(o_[k]) for k in range(len(o_)) if math.hypot(o_[k][0] - mid[0], o_[k][1] - mid[1]) <= 3.0)
        ch_ok = PE.ok and _t37_dmin(PE, cxy) >= dpts - navmap.CENTRE_DEV - 0.01
    check("37 (e): a corner turning 40 deg at the contacts: centring leaves the corner point where it is, relief moves "
          "it off the contacts (%s); relieved %s; the simplified route keeps %.2f yd from the contacts, its path points "
          "%s yd (no chord cuts back); off: %.2f yd; stop flags %d -> %d" % (
              cor_ok, getattr(PE, "relieved", 0), _t37_dmin(PE, cxy) if PE.ok else -1.0,
              "%.2f" % dpts if dpts is not None else "-", _t37_dmin(PEo, cxy) if PEo.ok else -1.0, _t37_stops(PEo),
              _t37_stops(PE)),
          cor_ok and ch_ok and getattr(PE, "relieved", 0) > 0 and _t37_dmin(PE, cxy) > _t37_dmin(PEo, cxy) + 0.05 and
          _t37_stops(PE) <= _t37_stops(PEo))

    # (f) a move that would bring the point nearer to water inside CENTRE_KEEP_YD, onto an unknown cell, or nearer to
    # another contact: not made (the map of (a), where the route moves to y 100.5)
    mF1 = _t37_map(tmp, "f1", east5 + west2, wall, water=[(float(x), 102.5) for x in range(125, 156)])
    PF1, _c = _t37_plan(mF1, a, b)
    mF2 = _t37_map(tmp, "f2", east5 + west2, wall)
    for x in range(130, 151):
        mF2.cls[(x, 100)] = navmap.UNKNOWN
    PF2, _c = _t37_plan(mF2, a, b)
    mF3 = _t37_map(tmp, "f3", east5 + west2, wall + _t37_row(135.0, 145.0, 101.0, 1, 0.25))
    PF3, _c = _t37_plan(mF3, a, b)
    cases["f1"], cases["f3"] = (mF1, a, b), (mF3, a, b)
    yF = [_t37_y_at(P_, 140.0) for P_ in (PF1, PF2, PF3)]
    check("37 (f): minimap water seen at y 102.5 (relieved %s, water distance of the passes' cell %s yd), the cells of the stretch unknown "
          "(relieved %s), a one-session contact row 0.8 yd right of the passes (relieved %s): no move (route y at x 140 "
          "%s)" % (getattr(PF1, "relieved", 0), mF1.wdist.get((140, 100)), getattr(PF2, "relieved", 0),
                   getattr(PF3, "relieved", 0), ["%.2f" % v if v is not None else "-" for v in yF]),
          PF1.ok and PF2.ok and PF3.ok and not getattr(PF1, "relieved", 0) and not getattr(PF2, "relieved", 0) and
          not getattr(PF3, "relieved", 0) and mF1.wdist.get((140, 100)) is not None and
          all(v is not None and v < 100.3 for v in yF))

    # (g) an ok jump place among the dense contacts: the path points within CENTRE_JUMP_YD of it do not move
    mG = _t37_map(tmp, "g", east5 + west2, wall, jumps=[(140.0, 100.1, 0.0)])
    PG, cG = _t37_plan(mG, a, b)
    cases["g"] = (mG, a, b)
    nG = [k for k in range(len(cG[0])) if math.hypot(cG[0][k][0] - 140.0, cG[0][k][1] - 100.1) <=
          navmap.CENTRE_JUMP_YD] if cG else []
    check("37 (g): path points within %.1f yd of an ok jump place (%d) keep their place (%s)" % (
        navmap.CENTRE_JUMP_YD, len(nG), [cG[2][k] == cG[1][k] for k in nG] if cG else None),
        PG.ok and cG is not None and nG and all(cG[2][k] == cG[1][k] for k in nG))

    # (h) contact_relief_enabled False: the relief is never called and the points are those of the planner without it
    same = []
    for nm_, (m_, a_, b_) in sorted(cases.items()):
        P1, c1 = _t37_plan(m_, a_, b_, False)

        def boom(*_a):
            raise AssertionError("relief called")
        m_._relieve_contacts = boom
        m_.contact_relief_enabled = False
        try:
            P2 = m_.plan((a_[0] / 2.0, a_[1] / 2.0), (b_[0] / 2.0, b_[1] / 2.0), explore=False, final_walk=False)
            ok_ = True
        except AssertionError:
            P2, ok_ = None, False
        finally:
            del m_._relieve_contacts
            m_.contact_relief_enabled = True
        same.append((nm_, ok_ and c1 is None and P2 is not None and [(q["x"], q["y"], q["mode"], q["flags"])
                                                                    for q in P1.points] ==
                     [(q["x"], q["y"], q["mode"], q["flags"]) for q in P2.points] and
                     "relieved=" not in P1.summary()))
    check("37 (h): contact_relief_enabled false: relief never called, the points the same plan after plan, no relieved= "
          "(%s)" % same, all(v for _n, v in same))
    cfg = default_config()
    dvH = Driver(mA, None, Log(os.path.join(tmp, "r37_drv.log"), echo=False), dict(cfg, contact_relief_enabled=False),
                 mA.dir)
    offH = mA.contact_relief_enabled
    Driver(mA, None, Log(os.path.join(tmp, "r37_drv.log"), echo=False), dict(cfg), mA.dir)
    check("37 config: contact_relief_enabled default %s; the driver sets m.contact_relief_enabled from it (%s / %s)" % (
        cfg.get("contact_relief_enabled"), offH, mA.contact_relief_enabled),
        cfg.get("contact_relief_enabled") is True and offH is False and mA.contact_relief_enabled is True and
        dvH is not None)


def run_tests_34(check, tmp):
    """Round 34: (G1) recentres are no news; (G2) a held build of kind 'end' starts at the next walk step (the stand
    steps and the next target's first plan on the held map; a failed plan forces the build; the campaign's end builds
    it); (G3) the time account names the builds at a walk step; (S1) a step-down crossed against its direction where
    the executor's own clean track crossed at run pace: narrow, no stop; (M1) a minimized game window is waited out.
    Faked durations (real seconds scaled about 1/40: walk 0.6 s, interact2 0.05 s, a build in the worker 0.2 s)."""
    import shutil

    def logtext(lp):
        with open(lp, encoding="utf-8") as f:
            return f.read()

    def data_diff(d_a, d_b):
        skip = ("drive.log", "last_track.json", "render.png")
        na = sorted(fn for fn in os.listdir(d_a) if os.path.isfile(os.path.join(d_a, fn)) and fn not in skip and
                    not fn.startswith("campaign_"))
        nb = sorted(fn for fn in os.listdir(d_b) if os.path.isfile(os.path.join(d_b, fn)) and fn not in skip and
                    not fn.startswith("campaign_"))
        df = [fn for fn in na if fn not in nb or
              _t26_norm_file(os.path.join(d_a, fn)).replace("t26_X", "") !=
              _t26_norm_file(os.path.join(d_b, fn)).replace("t26_X", "")]
        return na, df + [fn for fn in nb if fn not in na]

    # ---------------- G2 (a): the scripted campaign of group 26 with faked durations ----------------
    SLOW = (0.6, 0.05, 0.2)
    m_off, d_off, dv_off, _j0 = _t26_campaign(tmp, "off", False, slow=SLOW)
    m_on, d_on, dv_on, joins = _t26_campaign(tmp, "on", True, check_joins=True, end_at_walk=True, slow=SLOW)
    names, diff = data_diff(d_off, d_on)
    lt_on = logtext(os.path.join(d_on, "drive.log"))
    st_on = [dv.stats for dv in dv_on]
    holds = sum(s_.get("deferred_holds", 0) for s_ in st_on)
    at_walk = sum(s_.get("deferred_builds_walk", 0) for s_ in st_on)
    end_j = [j for j in joins if j[1] == "end"]
    bad_j = [j for j in joins if not j[3] or j[4]]
    check("34 G2 (a): faked durations (walk2 %.2f s, interact2 %.2f s, worker build +%.2f s): %d holds, %d "
          "end-of-route joins, all at a walk step (%s), none during interact2 (%s); the worker joined at the end of "
          "the walk (longest join %.3f s); held plans %d; each join's map = a build from scratch (bad %s)" % (
              SLOW[0], SLOW[1], SLOW[2], holds, len(end_j), sorted(set(j[2] for j in end_j)),
              "deferred map build done during interact" not in lt_on, max([j[5] for j in joins] or [0.0]),
              sum(s_.get("deferred_held_plans", 0) for s_ in st_on), bad_j[:2] or "none"),
          holds >= 4 and len(end_j) >= 1 and all(j[2] == "walk" for j in end_j) and at_walk >= len(end_j) and
          "deferred map build done during interact" not in lt_on and max([j[5] for j in joins] or [9.0]) < 0.15 and
          sum(s_.get("deferred_held_plans", 0) for s_ in st_on) >= 1 and not bad_j and
          "the next leg is planned on the map before leg" in lt_on)
    m_off.ensure()
    m_on.ensure()
    bad_m = _t26_same_map(m_on, m_off)
    check("34 G2 (a): the same data files as the campaign with deferral off (%d files; differing %s) and the same map "
          "after the campaign (%s); no hold left (%s); the time account names the builds at a walk step (%s)" % (
              len(names), diff or "none", bad_m or "same", m_on.build_held(), "at a walk step, join wait" in lt_on),
          not diff and len(names) >= 10 and not bad_m and not m_on.build_held() and
          "at a walk step, join wait" in lt_on and "the held map build runs now (the end of the campaign" in lt_on)
    shutil.rmtree(d_off, ignore_errors=True)

    # ---------------- G2 (b): deferred_end_at_walk False = round 32 ----------------
    m_32, d_32, dv_32, joins32 = _t26_campaign(tmp, "r32", True, check_joins=True, end_at_walk=False, slow=SLOW)
    lt_32 = logtext(os.path.join(d_32, "drive.log"))
    end32 = [j for j in joins32 if j[1] == "end"]
    check("34 G2 (b): deferred_end_at_walk False: the end-of-route builds run during interact2 as in round 32 (%s), "
          "no held plan, no walk-step text, no build at the campaign's end, hold lines 'next long executor step' "
          "(%d joins, bad %s)" % (sorted(set(j[2] for j in end32)), len(joins32),
                                 [j for j in joins32 if not j[3] or j[4]][:2] or "none"),
          end32 and "interact" in set(j[2] for j in end32) and "deferred map build done during interact" in lt_32 and
          "the next leg is planned on the map before" not in lt_32 and "at a walk step" not in lt_32 and
          "the end of the campaign" not in lt_32 and "deferred to the next long executor step" in lt_32 and
          "deferred to the next walk step" not in lt_32 and not [j for j in joins32 if not j[3] or j[4]])
    shutil.rmtree(d_32, ignore_errors=True)
    shutil.rmtree(d_on, ignore_errors=True)
    del m_off, m_on, m_32

    # ---------------- G1 / G2 (c): a leg with recentres=1 and nothing else is held / kept ----------------
    cfg = default_config()
    cfg["explore_enabled"] = False
    cfg["lazy_build_enabled"] = False       # round 36: group 34 tests round 34 (the lazy build is group 36)
    cfg["prefix_steps"] = ["navchar:123456", "navset:keyrunwalk:NUMMUL"]
    on = dict(cfg)
    on["deferred_ingest_enabled"] = True
    dc = os.path.join(tmp, "r34_c")
    mc = _t31_map(dc, [[(40.0, 50.0), (100.0, 50.0)]])
    exc = _Fake29(os.path.join(dc, "exec"), 9931, (50.0, 50.0), [])
    lpc = os.path.join(dc, "drive.log")
    dvc = Driver(mc, exc, Log(lpc, echo=False), dict(on), dc)
    dvc.pos = (60.0, 50.0, 0.0)
    dvc._defer_active = True
    dvc._known_before = ([], [])
    dvc._pending_mmfix = None
    leg_ = [{"x": 50.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]},
            {"x": 60.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
    src_ = leg_ + [{"x": 70.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
    info0 = {"rows": 10, "clean": 10, "swim": 0, "fall": 0, "stall": 0, "stepdowns": 0, "episodes": []}
    res_r = {"result": "arrived", "csv": None, "recentres": "1"}
    dvc.leg_no = 7
    mc.built = False
    rec_c = dvc.defer_decision("arrived", res_r, info0, leg_, True, None, "known ground", False, leg_, set(), None,
                               "t34c", 0)
    mc.release_hold()
    mc.ensure()
    P_ = navmap.Plan()
    P_.ok = True
    P_.points = src_
    kept_c = dvc.kept_candidate("arrived", res_r, info0, leg_, False, None, "known ground", False, src_, set(), P_,
                                "t34c")
    why_c, _kn = dvc.leg_news(dict(res_r, recentres="1", contact="slide"), info0, leg_, "known ground", False)
    ltc = logtext(lpc)
    check("34 G1 (c): a leg with recentres=1 and nothing else: held as end of route (%s), its plan kept (%s), one log "
          "note each ('1 recentre(s) after a jump or drop: no news' x %d); with a contact it is still news (%s)" % (
              rec_c and rec_c.get("kind"), kept_c is not None, ltc.count("1 recentre(s) after a jump or drop: no news"),
              why_c),
          rec_c is not None and rec_c.get("kind") == "end" and kept_c is not None and
          ltc.count("1 recentre(s) after a jump or drop: no news") == 2 and why_c and
          not any("recentres" in w_ for w_ in why_c))

    # ---------------- G2 (d): the next target's plan fails on the held map ----------------
    on_d = dict(on)
    on_d.update({"leg_seed_yd": 400.0, "leg_max_yd": 400.0})
    dd = os.path.join(tmp, "r34_d")
    md = _t31_map(dd, [[(50.0, 50.0), (100.0, 50.0)]])
    exd = _Fake29(os.path.join(dd, "exec"), 9931, (60.0, 50.0), [])
    lpd = os.path.join(dd, "drive.log")
    dvd = Driver(md, exd, Log(lpd, echo=False), dict(on_d), dd)
    dvd.pos = (60.0, 50.0, 0.0)
    dvd._defer_active = True
    dvd.ex = _TimedExec(exd, lambda n, r, s: None, dvd)
    calls_d = []
    rp_d = md.plan

    def plan_d(start, goal, **kw):
        calls_d.append(md.build_held())
        if md.build_held():
            P0_ = navmap.Plan()
            P0_.reason = "t34 no path on the held map"
            return P0_
        return rp_d(start, goal, **kw)
    md.plan = plan_d
    hd_ = _t32_hold(dvd, md, "t34d")
    std_, _ = dvd.go_to((90.0, 50.0), dvd.new_budget(), "t34d", final_walk=False)
    ltd = logtext(lpd)
    check("34 G2 (d): a hold of kind end pending (%s): the next leg is planned on the held map, the plan fails there "
          "-> the build is forced with the reason logged, the plan made again on the built map (plan calls held %s); "
          "%s" % (hd_, calls_d, std_),
          hd_ and calls_d[:1] == [True] and False not in calls_d[:1] and calls_d[1:] and not any(calls_d[1:]) and
          "the next leg is planned on the map before leg" in ltd and
          "the held map build runs now (a failed plan on the held map (t34 no path on the held map)" in ltd and
          std_ == "arrived")
    # a plain plan on the held map: the walk step builds it
    dd2 = os.path.join(tmp, "r34_d2")
    md2 = _t31_map(dd2, [[(50.0, 50.0), (100.0, 50.0)]])
    exd2 = _Fake29(os.path.join(dd2, "exec"), 9931, (60.0, 50.0), [])
    lpd2 = os.path.join(dd2, "drive.log")
    dvd2 = Driver(md2, exd2, Log(lpd2, echo=False), dict(on_d), dd2)
    dvd2.pos = (60.0, 50.0, 0.0)
    dvd2._defer_active = True
    dvd2.ex = _TimedExec(exd2, lambda n, r, s: None, dvd2)
    seen_d2 = []
    rp2_ = md2.plan

    def plan_d2(*a, **k):
        seen_d2.append(md2.build_held())
        return rp2_(*a, **k)
    md2.plan = plan_d2
    hd2_ = _t32_hold(dvd2, md2, "t34d2")
    st0_ = dvd2._defer_start("interact")
    std2_, _ = dvd2.go_to((90.0, 50.0), dvd2.new_budget(), "t34d2", final_walk=False)
    ltd2 = logtext(lpd2)
    check("34 G2 (d): a plain plan on the held map (plan calls held %s); interact2 does not start the worker (%s); the "
          "walk step builds it ('deferred map build done during walk' %s, builds at a walk step %s); %s" % (
              seen_d2, st0_, "deferred map build done during walk" in ltd2, dvd2.stats.get("deferred_builds_walk"),
              std2_),
          hd2_ and seen_d2 and seen_d2[0] is True and not st0_ and "deferred map build done during walk" in ltd2 and
          dvd2.stats.get("deferred_builds_walk") == 1 and std2_ == "arrived")

    # ---------------- G2 (e): a campaign that ends while a build is held: built at the end ----------------
    outE = []
    for case in ("normal", "hard"):
        ddE = os.path.join(tmp, "r34_e_" + case)
        mE = _t31_map(ddE, [[(50.0, 50.0), (100.0, 50.0)]])
        tr_ = dict((c_, "") for c_ in TARGET_COLS)
        tr_.update({"npc_id": "3401", "name_en": "T34", "positions": "70.00,50.50", "state": "todo",
                    "attempts": "0", "visits": "0"})
        write_targets(mE, [tr_])
        exE = _Fake31(os.path.join(ddE, "exec"), 9931, (60.0, 50.0), [])
        lpE = os.path.join(ddE, "drive.log")
        dvE = Driver(mE, exE, Log(lpE, echo=False), dict(on), ddE)
        dvE.pos = (60.0, 50.0, 0.0)

        def vis(t, case=case, dv_=dvE, m_=mE):
            _t32_hold(dv_, m_, "npc %s" % t["npc_id"])
            if case == "hard":
                raise HardStop("t34", "t34 hard stop with a hold pending")
            return "visited", "window", ""
        dvE._visit = vis
        dvE.campaign(limit=1)
        ltE = logtext(lpE)
        held_after, built_after = mE.build_held(), mE.built
        fr_ = navmap.NavMap(9931, mapdir=ddE, scale=(2.0, 2.0))
        fr_.build_cache_enabled = False
        fr_.build()
        outE.append((case, held_after, built_after, _t19_same_build(mE, fr_), ltE))
    check("34 G2 (e): a hold of kind end at the end of the campaign (after a target that returned / a hard stop): "
          "not built at the end of the target (%s), built at the campaign's end (%s / %s; held after %s / %s, built "
          "%s / %s; same as a build from scratch %s / %s)" % (
              "the end of the target" not in outE[0][4],
              "the held map build runs now (the end of the campaign" in outE[0][4],
              "the held map build runs now (the end of the campaign" in outE[1][4], outE[0][1], outE[1][1], outE[0][2],
              outE[1][2], outE[0][3] or "yes", outE[1][3] or "yes"),
          all("the held map build runs now (the end of the campaign" in o_[4] and not o_[1] and o_[2] and not o_[3] and
              "left to the next command" not in o_[4] for o_ in outE) and "the end of the target" not in outE[0][4]
          and "HARD STOP (t34)" in outE[1][4])
    check("34: config deferred_end_at_walk %s, against_proven_no_stop %s, minimized_poll_s %s, minimized_wait_minutes "
          "%s; a Driver sets the map's against_proven_no_stop (%s)" % (
              cfg.get("deferred_end_at_walk"), cfg.get("against_proven_no_stop"), cfg.get("minimized_poll_s"),
              cfg.get("minimized_wait_minutes"), getattr(mc, "against_proven_no_stop", None)),
          cfg.get("deferred_end_at_walk") is True and cfg.get("against_proven_no_stop") is True and
          cfg.get("minimized_poll_s") == 10.0 and cfg.get("minimized_wait_minutes") == 600.0 and
          mc.against_proven_no_stop is True)

    # ---------------- S1: a step-down crossed against its direction ----------------
    def s1_map(name, speed=None, west=False, stall=False):
        """A line of 26 yd east from 50.0,60.0 (scale 17.7 x 11.8) with a step walked down westwards at 12-13 yd: the
        route eastwards takes it against its direction. speed: an executor track at that pace (west: walked
        westwards); None: a seed line only. stall: a stall logged 1.2 yd beside the crossing."""
        dm = os.path.join(tmp, "r34_s1_" + name)
        if os.path.isdir(dm):
            shutil.rmtree(dm, ignore_errors=True)
        os.makedirs(dm, exist_ok=True)
        mp = navmap.NavMap(9934, mapdir=dm, scale=(17.7, 11.8))
        x0, y0 = 50.0, 60.0
        n_ = 53
        if speed is None:
            navmap.write_tsv(mp.path("seed.tsv"), ["seg", "t", "x", "y", "session", "in"], [
                ["seed:t34:1", "%.3f" % (1000.0 + 0.1 * k_), "%.5f" % (x0 + k_ * 0.5 / 17.7), "%.4f" % y0, "t34", "0"]
                for k_ in range(n_)])
        else:
            cpp = os.path.join(dm, "track.csv")
            ks = list(range(n_))
            if west:
                ks.reverse()
            with open(cpp, "w", encoding="ascii", newline="\n") as f:
                f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
                for i_, k_ in enumerate(ks):
                    f.write("%d,%.5f,%.4f,%.1f,%.2f,0x2400F,0x0,1,0.0,W,100\n" % (
                        int(i_ * 0.5 / speed * 1000), x0 + k_ * 0.5 / 17.7, y0, 180.0 if west else 0.0, speed))
            res_ = navmap.parse_result_line("walk2 result=arrived idx=1/1 pos=%.4f,%.4f log=x.csv" % (
                x0 + (ks[-1] * 0.5) / 17.7, y0))
            navmap.ingest_walk(mp, res_, cpp, "test:%s" % name)
        mp.log_stepdown(x0 + 13.0 / 17.7, y0, x0 + 12.0 / 17.7, y0, 150, 180.0, "test", kind="step")
        if stall:
            mp.log_stall(x0 + 12.5 / 17.7, y0 + 1.2 / 11.8, 90.0, "test:stall", "ground=SEED")
        mp.built = False
        mp.build()
        return mp, (x0 + 0.2 / 17.7, y0), (x0 + 25.8 / 17.7, y0)

    def s1_plan(mp, a_, b_, attr=None):
        if attr is not None:
            mp.against_proven_no_stop = attr
        P1 = mp.plan(a_, b_, final_walk=False)
        return P1, (P1.points[1:] if P1.ok else [])

    out_s1 = {}
    for case, kw in (("run", {"speed": 7.0}), ("walk", {"speed": 2.5}), ("never", {"speed": None}),
                     ("stall", {"speed": 7.0, "stall": True})):
        mp, a_, b_ = s1_map(case, **kw)
        if case == "never":
            # a start 0.8 yd before the step: no 1.5 yd run-up, so no jump is planned there (round 10 / 11.2): the
            # narrow stop of the against block is what is left to see
            a_ = (50.0 + 11.2 / 17.7, 60.0)
        P1, at_ = s1_plan(mp, a_, b_)
        out_s1[case] = (P1.ok, [(q["mode"], sorted(q["flags"])) for q in at_],
                        [n_ for n_ in P1.notes if "step-down" in n_][:1], mp.own_passed(
                            mp.to_yd(50.0 + 12.5 / 17.7, 60.0)[0], mp.to_yd(50.0 + 12.5 / 17.7, 60.0)[1], 0.0, r=1.5))
        if case == "run":
            P2, at2 = s1_plan(mp, a_, b_, attr=False)
            out_s1["run_attr_off"] = (P2.ok, [(q["mode"], sorted(q["flags"])) for q in at2], [], None)

    def has(case, flag):
        return any(flag in fl for (_md, fl) in out_s1[case][1])
    check("34 S1 (a): crossed against its direction where the own track crossed at run pace (own_passed %s): narrow, "
          "no stop (%s; %s); the NavMap switch off gives the stop back (%s)" % (
              out_s1["run"][3], out_s1["run"][1], out_s1["run"][2], out_s1["run_attr_off"][1]),
          out_s1["run"][0] and out_s1["run"][3] == "run" and has("run", "narrow") and not has("run", "stop") and
          "crossed at run pace before (proven): narrow, no stop" in (out_s1["run"][2] or [""])[0] and
          has("run_attr_off", "stop"))
    check("34 S1 (b): crossed only at walking pace (own_passed %s): walk narrow stop as before (%s; %s)" % (
        out_s1["walk"][3], out_s1["walk"][1], out_s1["walk"][2]),
          out_s1["walk"][0] and out_s1["walk"][3] == "walk" and has("walk", "stop") and has("walk", "narrow") and
          any(md_ == "walk" for (md_, fl) in out_s1["walk"][1] if "stop" in fl))
    check("34 S1 (c): never crossed that way (own_passed %s): narrow stop as before (%s; %s)" % (
        out_s1["never"][3], out_s1["never"][1], out_s1["never"][2]),
          out_s1["never"][0] and out_s1["never"][3] is None and has("never", "stop") and has("never", "narrow"))
    check("34 S1 (d): crossed at run pace, but a stall logged within 1.5 yd (own_passed %s): narrow stop as before "
          "(%s; %s)" % (out_s1["stall"][3], out_s1["stall"][1], out_s1["stall"][2]),
          out_s1["stall"][0] and out_s1["stall"][3] is None and has("stall", "stop") and has("stall", "narrow"))

    # ---------------- M1: a minimized game window ----------------
    dm1 = os.path.join(tmp, "r34_m1")
    os.makedirs(dm1, exist_ok=True)
    MIN_LINE = "MINIMIZED: Wow window is minimized; cannot capture\n"
    HUD_OK = "hud result=ok ok=1 map=1453 pos=50.0000,60.0000 heading=10.0 flags1=0x407 hash=1\n"

    def min_exec(n_min, name, over=None):
        c_ = default_config()
        c_["outdir"] = dm1
        c_["prefix_steps"] = ["anychar"]
        c_.update(over or {})
        logp = os.path.join(dm1, "%s.log" % name)
        if os.path.exists(logp):
            os.remove(logp)
        ex_ = LiveExecutor(c_, Log(logp, echo=False))
        st_ = {"t": 100.0, "calls": 0, "slept": []}
        ex_.clock = lambda: st_["t"]

        def sleep_(s_):
            st_["slept"].append(s_)
            st_["t"] += s_
        ex_.sleep = sleep_

        def once(cmd, shown, timeout):
            st_["calls"] += 1
            st_["t"] += 0.2
            if n_min is None or st_["calls"] <= n_min:
                return MIN_LINE
            return HUD_OK
        ex_._run_once = once
        return ex_, st_, logp
    exm, stm, lpm = min_exec(2, "two")
    hm = exm.hud()
    lm = logtext(lpm)
    check("34 M1: MINIMIZED twice, then the hud: the step succeeds (%s), two waits of minimized_poll_s (%s), "
          "minimized_wait_s %.1f, one 'minimized' line (%d) and one 'is back' line (%d)" % (
              (hm.get("ok"), hm.get("x")), stm["slept"], getattr(exm, "minimized_wait_s", 0.0),
              lm.count("the game window is minimized (nothing was sent)"), lm.count("the game window is back after")),
          hm.get("ok") and abs(hm.get("x", 0.0) - 50.0) < 1e-6 and stm["slept"] == [10.0, 10.0] and
          stm["calls"] == 3 and abs(exm.minimized_wait_s - 20.0) < 1e-6 and
          lm.count("the game window is minimized (nothing was sent)") == 1 and
          lm.count("the game window is back after") == 1)
    exm0, stm0, lpm0 = min_exec(1, "zero", {"minimized_wait_minutes": 0})
    hm0 = exm0.hud()
    drm = Driver(_t31_map(os.path.join(dm1, "map0"), [[(50.0, 50.0), (60.0, 50.0)]]), exm0,
                 Log(os.path.join(dm1, "drv0.log"), echo=False), dict(exm0.cfg), dm1)
    exm0b, stm0b, _l0b = min_exec(1, "zero_b", {"minimized_wait_minutes": 0})
    drm.ex = exm0b
    hs0 = None
    try:
        drm.refresh_pos("start of go")
    except HardStop as e:
        hs0 = e
    check("34 M1: minimized_wait_minutes 0: the old path (one call, no wait, hud not ok: %s; the driver's hard stop "
          "%s: %s)" % (hm0.get("reason"), hs0.result if hs0 else "-", hs0.message[:70] if hs0 else "-"),
          not hm0.get("ok") and stm0["calls"] == 1 and stm0["slept"] == [] and hs0 is not None and
          hs0.result == "hudlost")
    exm2, stm2, lpm2 = min_exec(None, "limit", {"minimized_wait_minutes": 0.5, "minimized_poll_s": 10.0})
    hs2 = None
    try:
        exm2.hud()
    except HardStop as e:
        hs2 = e
    check("34 M1: still minimized after minimized_wait_minutes (0.5): HardStop minimized saying the window must be "
          "restored (%s: %s; calls %d, slept %s); minimized is a no-send stop (%s)" % (
              hs2.result if hs2 else "-", hs2.message[:80] if hs2 else "-", stm2["calls"], stm2["slept"],
              "minimized" in NO_SEND_STOPS),
          hs2 is not None and hs2.result == "minimized" and "Restore the game window" in hs2.message and
          "nothing was sent" in hs2.message and stm2["slept"] == [10.0, 10.0, 10.0] and stm2["calls"] == 4 and
          "minimized" in NO_SEND_STOPS)
    exm3, stm3, lpm3 = min_exec(2, "dry")
    exm3.dry_run = True
    exm3.dry_pos = (1.0, 2.0)
    hm3 = exm3.hud()
    check("34 M1: a dry run is not affected (no executor call: %d, hud %s)" % (stm3["calls"], hm3.get("line")),
          stm3["calls"] == 0 and hm3.get("line") == "dry-run")
    # ---------------- M1 (b): the game window minimized during a walk2 leg ----------------
    class _MinFake(_Fake30):
        """The scripted executor of group 30 whose hud answers 'minimized' hud_min times (set by a walk answer)."""
        hud_min = 0

        def hud(self):
            if self.hud_min > 0:
                self.hud_min -= 1
                return {"ok": False, "reason": "minimized", "line": ""}
            return _Fake30.hud(self)

    def min_walk(reason):
        def f(ex_, rt):
            p_ = rt["points"][len(rt["points"]) // 2]
            if reason == "minimized":
                ex_.hud_min = 2
            return "hudlost", p_["x"], p_["y"], {"reason": reason, "dist_yd": "3.0"}
        return f

    def win_b(ex_, nid, x, y, kw):
        return "window", {"stand": "%.4f,%.4f,0.0" % (ex_.x, ex_.y), "win": "0x1"}
    outb = {}
    for reason in ("minimized", "nostrip"):
        db = os.path.join(tmp, "r34_m1b_" + reason)
        mb = _t30_map(db, None, [("4302", "Shopkeeper", 101.0, 44.0)])
        exb = _MinFake(os.path.join(db, "exec"), 9918, (50.0, 50.0), [min_walk(reason)], ia=[win_b])
        lpb = os.path.join(db, "drive.log")
        dvb = Driver(mb, exb, Log(lpb, echo=False), dict(cfg), db)
        dvb.pos = (50.0, 50.0, 0.0)
        tb = [r_ for r_ in read_targets(mb) if r_["npc_id"] == "4302"][0]
        hs_b = None
        stb = None
        try:
            stb = dvb.visit(tb)
        except HardStop as e:
            hs_b = e
        outb[reason] = (stb, hs_b, exb, dvb, logtext(lpb), [r_.get("result") for r_ in navmap.read_tsv(
            mb.path("legs.tsv"))], len(navmap.read_tsv(mb.path("stalls.tsv"))))
    stb, hs_b, exb, dvb, ltb, legs_b, nst_b = outb["minimized"]
    w1 = exb.walks[1][0] if len(exb.walks) > 1 else None
    w0m = exb.walks[0][len(exb.walks[0]) // 2] if exb.walks else None
    check("34 M1 (b): walk2 hudlost reason=minimized, the hud minimized twice, then ok: no hard stop (%s), waits %s, "
          "minimized_waits %s, the next leg starts where the hud puts the character (%s / %s), legs %s, stall rows "
          "%d, soft %s; target %s; log lines (%s, %s)" % (
              hs_b, exb.waits, dvb.stats.get("minimized_waits"), w1 and (round(w1["x"], 4), round(w1["y"], 4)),
              w0m and (round(w0m["x"], 4), round(w0m["y"], 4)), legs_b, nst_b, dvb.stats.get("soft"),
              stb and stb[0], "the game window was minimized during walk2 of leg 1" in ltb,
              "the game window is back after" in ltb),
          hs_b is None and exb.waits == [10.0, 10.0] and dvb.stats.get("minimized_waits") == 1 and
          w1 is not None and abs(w1["x"] - w0m["x"]) < 1e-6 and abs(w1["y"] - w0m["y"]) < 1e-6 and
          legs_b[:1] == ["hudlost"] and nst_b == 0 and not dvb.stats.get("soft") and stb is not None and
          stb[0] == "visited" and "the game window was minimized during walk2 of leg 1" in ltb and
          "the game window is back after" in ltb and abs(getattr(exb, "minimized_wait_s", 0.0) - 20.0) < 1e-6)
    stn, hs_n, exn, dvn, ltn, legs_n, _ns = outb["nostrip"]
    check("34 M1 (b): walk2 hudlost reason=nostrip: the hard stop hudlost as before (%s), no wait (%s)" % (
        hs_n.result if hs_n else stn, exn.waits),
          hs_n is not None and hs_n.result == "hudlost" and exn.waits == [] and not dvn.stats.get("minimized_waits"))
    # interact2 hudlost reason=minimized: the step made again once
    di = os.path.join(tmp, "r34_m1b_ia")
    mi = _t30_map(di, None, [("4302", "Shopkeeper", 101.0, 44.0)])

    def ia_min(ex_, nid, x, y, kw):
        ex_.hud_min = 1
        return "hudlost", {"reason": "minimized"}
    exi = _MinFake(os.path.join(di, "exec"), 9918, (50.0, 50.0), [], ia=[ia_min, win_b])
    dvi = Driver(mi, exi, Log(os.path.join(di, "drive.log"), echo=False), dict(cfg), di)
    dvi.pos = (50.0, 50.0, 0.0)
    sti = dvi.visit([r_ for r_ in read_targets(mi) if r_["npc_id"] == "4302"][0])
    check("34 M1 (b): interact2 hudlost reason=minimized: waited (%s), the step made again once (%d calls); %s" % (
        exi.waits, len(exi.ia_calls), sti[0]),
          exi.waits == [10.0] and len(exi.ia_calls) == 2 and sti[0] == "visited" and
          dvi.stats.get("minimized_waits") == 1)
    # ---------------- C2: the leave-walk keeps a jump segment and the one after it run ----------------
    dc2 = os.path.join(tmp, "r34_c2")
    mc2 = _t31_map(dc2, [[(40.0, 50.0), (70.0, 50.0)]])       # a seed line only: never passed at running pace

    def c2_leg(jump):
        # yards from the start (scale 2): 1.1 (a jump point when jump), 2.0, 3.0, 10.0
        return [{"x": 50.0, "y": 50.0, "mode": "walk", "flags": [], "tol": None},
                {"x": 50.55, "y": 50.0, "mode": "run", "flags": ["jump"] if jump else [], "tol": None},
                {"x": 51.0, "y": 50.0, "mode": "run", "flags": [], "tol": None},
                {"x": 51.5, "y": 50.0, "mode": "run", "flags": ["narrow"], "tol": None},
                {"x": 55.0, "y": 50.0, "mode": "run", "flags": [], "tol": None}]
    lj, wj = mc2.leave_walk(c2_leg(True))
    ln, wn = mc2.leave_walk(c2_leg(False))
    mj = [(round(q["x"], 4), q["mode"]) for q in lj[1:]]
    mn = [(round(q["x"], 4), q["mode"]) for q in ln[1:]]
    check("34 C2: a leg from a stand point with a jump point 1.1 yd after the start on a line never passed at run "
          "pace: the jump segment and the one after stay run, the later segment inside the 4 yd and the cut piece "
          "walk (%s, walk %.1f yd); without the jump the first 4 yd walk as before (%s, walk %.1f yd)" % (
              mj, wj, mn, wn),
          [md for (_x, md) in mj] == ["run", "run", "walk", "walk", "run"] and abs(wj - 2.0) < 0.05 and
          "jump" in lj[1]["flags"] and [md for (_x, md) in mn] == ["walk", "walk", "walk", "walk", "run"] and
          abs(wn - 4.0) < 0.05 and abs(ln[4]["x"] - 52.0) < 1e-6 and abs(lj[4]["x"] - 52.0) < 1e-6)
    # ---------------- K1: the corner-stop angle from the config ----------------
    dk = os.path.join(tmp, "r34_k1")
    mk = _t31_map(dk, [[(40.0, 50.0), (60.0, 50.0), (70.0, 60.0)]])     # a 45-degree corner at 60.0,50.0

    def corner_flags(deg):
        if deg is None:
            mk.__dict__.pop("stop_turn_deg", None)
        else:
            mk.stop_turn_deg = deg
        Pk = mk.plan((45.0, 50.0), (68.0, 58.0), final_walk=False)
        near = [q for q in Pk.points[1:-1] if mk.yd_dist(q["x"], q["y"], 60.0, 50.0) <= 1.0]
        return Pk.ok, [sorted(q["flags"]) for q in near], [q for q in Pk.points if "stop" in q["flags"]]
    k35, k60, kd = corner_flags(35.0), corner_flags(60.0), corner_flags(None)
    dvk = Driver(mk, _Fake29(os.path.join(dk, "exec"), 9931, (45.0, 50.0), []), Log(os.path.join(dk, "d.log"),
                                                                                   echo=False), default_config(), dk)
    check("34 K1: a 45-degree corner: stop_turn_deg 35 -> stop (%s), 60 -> no stop (%s); the attribute unset gives the "
          "35 result (%s); config default %s, a Driver sets the map's stop_turn_deg (%s)" % (
              k35[1], k60[1], kd[1], default_config().get("stop_turn_deg"), mk.stop_turn_deg),
          k35[0] and k60[0] and k35[1] and any("stop" in fl for fl in k35[1]) and
          not any("stop" in fl for fl in k60[1]) and kd[1] == k35[1] and
          default_config().get("stop_turn_deg") == 35.0 and dvk.m.stop_turn_deg == 35.0)


class _Fake36(_Fake31):
    """Round 36: the scripted executor of group 31 whose walk writes a csv of the route it was given (rows every 0.35
    yd at 7 yd/s, position valid) and reports the route length; walk_s / ia_s: real seconds a walk2 / interact2 takes
    (faked durations); extra: per walk number (1-based) a dict merged into the result line (news, water files)."""

    def __init__(self, outdir, mapid, pos, script, ia=None, walk_s=0.0, ia_s=0.0, extra=None):
        _Fake31.__init__(self, outdir, mapid, pos, script, ia=ia)
        self.walk_s = walk_s
        self.ia_real_s = ia_s
        self.extra = dict(extra or {})
        self.nwalk = 0

    def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600):
        self.nwalk += 1
        if self.walk_s:
            time.sleep(self.walk_s)
        rt = navmap.parse_route(route_path)
        pts = rt["points"]
        rows = []
        ms = 0
        yd = 0.0
        for a, b in zip(pts, pts[1:]):
            ax, ay, bx, by = a["x"] * 2.0, a["y"] * 2.0, b["x"] * 2.0, b["y"] * 2.0
            L = math.hypot(bx - ax, by - ay)
            yd += L
            n = max(1, int(L / 0.35))
            for j in range(0 if not rows else 1, n + 1):
                rows.append((ms, (ax + (bx - ax) * j / float(n)) / 2.0, (ay + (by - ay) * j / float(n)) / 2.0))
                ms += 50
        cp = os.path.join(self.outdir, "walk2_%d.csv" % self.nwalk)
        with open(cp, "w", encoding="ascii", newline="\n") as f:
            f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
            for (ms_, x, y) in rows:
                f.write("%d,%.5f,%.5f,0.0,7.00,0x2400F,0x0,1,0.02,W,50\n" % (ms_, x, y))
        self.walks.append(pts)
        self.t += yd / 7.0
        self.x, self.y = pts[-1]["x"], pts[-1]["y"]
        ex = {"idx": "%d/%d" % (len(pts) - 1, len(pts) - 1), "dist_yd": "%.2f" % yd, "csv": cp,
              "log": cp}
        ex.update(self.extra.get(self.nwalk, {}))
        return self._res("walk2", ex.pop("_result", "arrived"), ex)

    def interact(self, npc_id, x, y, close="close", **kw):
        if self.ia_real_s:
            time.sleep(self.ia_real_s)
        return _Fake31.interact(self, npc_id, x, y, close, **kw)


def _t36_setup(tmp, name, lazy, targets=(), exec_to=400.0, pos=(55.0, 50.0), extra=None, walk_s=0.0, ia_s=0.0,
               build_s=0.0, over=None, stepdowns=(), west_only=False, east_passes=1):
    """Round 36: a road y = 100 yd from x 100 to 400 yd (map 50-200, scale 2), recorded as a seed line and as two
    executor passes up to exec_to yd; targets [(id, x, y)] map percent; a Driver with deferred ingest on, round 34's
    end-at-walk, lazy build on / off; builds in the worker take build_s more real seconds; every build is counted."""
    import threading as _th
    dd = os.path.join(tmp, "r36_" + name)
    road = [(100.0, 100.0), (400.0, 100.0)]
    ex_road = [(100.0, 100.0), (exec_to, 100.0)]
    mm = _t25_map(dd, [list(reversed(ex_road))] if west_only else [ex_road] * east_passes + [list(reversed(ex_road))],
                  seed_passes=[road], stepdowns=stepdowns, mapid=9936)
    if targets:
        trows = []
        for (nid, x, y) in targets:
            r_ = dict((c_, "") for c_ in TARGET_COLS)
            r_.update({"npc_id": nid, "name_en": "T" + nid, "positions": "%.2f,%.2f" % (x, y), "state": "todo",
                       "attempts": "0", "visits": "0"})
            trows.append(r_)
        write_targets(mm, trows)

    def win(ex_, nid, x, y, kw):
        return "window", {"stand": "%.4f,%.4f,0.0" % (ex_.x, ex_.y), "win": "0x1"}
    ex = _Fake36(os.path.join(dd, "exec"), 9936, pos, [], ia=[win] * 20, walk_s=walk_s, ia_s=ia_s, extra=extra)
    cfg = default_config()
    cfg.update({"explore_enabled": False, "prefix_steps": ["navchar:123456", "navset:keyrunwalk:NUMMUL"],
                "deferred_ingest_enabled": True, "deferred_end_at_walk": True, "lazy_build_enabled": bool(lazy),
                "leg_seed_yd": 400.0, "leg_max_yd": 400.0})
    cfg.update(over or {})
    lp = os.path.join(dd, "drive.log")
    dv = Driver(mm, ex, Log(lp, echo=False), cfg, dd)
    dv.pos = (pos[0], pos[1], 0.0)
    dv.session = "20261121000001"
    builds = []
    ob_ = mm.build

    def build_c(*a, **k):
        main_ = _th.current_thread() is _th.main_thread()
        if not main_ and build_s:
            time.sleep(build_s)
        builds.append("main" if main_ else "worker")
        return ob_(*a, **k)
    mm.build = build_c
    return mm, ex, dv, lp, dd, builds


def run_tests_36(check, tmp):
    """Round 36 (L1): a leg that only repeated ground the executor's own clean track covered keeps the map build held;
    the next walk does not take it; a leg with news, defer_force, lazy_build_max_legs / _yd (at a long enough walk)
    or the campaign's end builds it, folding the held legs. Scripted executor (group 31's, writing the csv of the
    route it gets); faked durations: real seconds about 1/40 (walk2 0.3 s, a build in the worker + 0.2 s = 8 s)."""
    def logtext(lp):
        with open(lp, encoding="utf-8") as f:
            return f.read()
    T = [("3601", 80.0, 51.0), ("3602", 110.0, 51.0), ("3603", 140.0, 51.0)]

    # ---------------- (a) three repeat legs to three stand points / (f) the same with lazy_build_enabled False -------
    runs = {}
    for lazy in (False, True):
        mm, ex, dv, lp, dd, builds = _t36_setup(tmp, "a%d" % lazy, lazy, T, walk_s=0.3, build_s=0.2)
        b0 = len(builds)
        summ = dv.campaign()
        lt = logtext(lp)
        runs[lazy] = (mm, ex, dv, lt, builds[b0:], summ)
    mE, exE, dvE, ltE, bE, sE = runs[False]
    mL, exL, dvL, ltL, bL, sL = runs[True]
    def rts(ex_):
        return [[(round(q["x"], 4), round(q["y"], 4), q["mode"], sorted(q["flags"])) for q in w] for w in ex_.walks]
    same_routes = rts(exE) == rts(exL)
    mE.ensure()
    mL.ensure()
    bad_ = _t26_same_map(mL, mE)
    check("36 (a): three repeat legs to three stand points (builds in the worker faked +0.2 s): held without a build "
          "(%d repeat legs; builds during the campaign %s, none in the worker, no join wait %.2f s); the same route "
          "files as with lazy_build_enabled False (%s, %d walks); one build at the campaign's end folds three legs "
          "(%s); the map after it equals the eager one (%s); states %s" % (
              dvL.stats.get("lazy_repeat_legs", 0), bL, dvL.__dict__.get("_wait_join_s", 0.0), same_routes,
              len(exL.walks), "it folds 3 held repeat leg(s)" in ltL, bad_ or "same",
              sorted(v["state"] for v in sL.get("per_target", {}).values())),
          dvL.stats.get("lazy_repeat_legs") == 3 and bL == ["main"] and not dvL.stats.get("deferred_builds") and
          dvL.__dict__.get("_wait_join_s", 0.0) < 0.05 and same_routes and len(exL.walks) == 3 and
          "forced by the end of the campaign; it folds 3 held repeat leg(s)" in ltL and not bad_ and
          ltL.count("repeat of known ground") == 3 and "repeat of known ground (3 legs" in ltL and
          "lazy build: 3 repeat leg(s) held without a map build, 0 accumulated build(s) (1 more at the campaign's "
          "end), 2 build(s) avoided" in ltL and
          sorted(v["state"] for v in sL.get("per_target", {}).values()) == ["visited"] * 3)
    check("36 (f): lazy_build_enabled False: round 34 (an end-of-route hold per leg built during the next walk: "
          "builds %s; no lazy / repeat text, no lazy time account line)" % bE,
          bE == ["worker", "worker", "main"] and "lazy" not in ltE and "repeat of known ground" not in ltE and
          ltE.count("clean (end of route)") == 3 and ltE.count("deferred map build done during walk") == 2)

    # ---------------- (b) a leg with news after two held repeat legs ----------------
    for mode, overrides in (("talk_first", {}), ("build_first", {"visit_talk_before_build": False})):
        mB, exB, dvB, lpB, dB, builds = _t36_setup(tmp, "b_" + mode, True, T,
                                                  extra={3: {"contact": "slide"}}, over=overrides)
        at_talk = []

        def fresh_map_diff():
            fresh = navmap.NavMap(9936, mapdir=dB, scale=(2.0, 2.0))
            fresh.build_cache_enabled = False
            fresh.build()
            return _t19_same_build(mB, fresh)

        def ia_b(ex_, nid, x, y, kw):
            at_talk.append((nid, mB.built, mB.build_held()))
            if mode == "build_first" and nid == "3603":
                check("36 (b): the map is current before talking to 3603 with talk-first off", not fresh_map_diff())
            return "window", {"stand": "%.4f,%.4f,0.0" % (ex_.x, ex_.y), "win": "0x1"}

        exB.ia = [ia_b] * len(T)
        summary = dvB.campaign()
        log = logtext(lpB)
        talk_first = mode == "talk_first"
        expected = [("3601", False, True), ("3602", False, True), ("3603", not talk_first, talk_first)]
        final_diff = fresh_map_diff()
        states = {nid: result["state"] for nid, result in summary["per_target"].items()}
        check("36 (b) %s: two held repeats followed by a slide; at talk %s; final map diff %s; visits %s" %
              (mode, at_talk, final_diff, states),
              log.count("repeat of known ground") == 2 and "leg 3 is not a repeat" in log and
              "folds the 2 held repeat leg(s) and this one" in log and at_talk == expected and
              states == {nid: "visited" for nid, _, _ in T} and mB.built and not mB.build_held() and
              not final_diff and builds == ["main"])

    # ---------------- (c) nine / twelve repeat legs: the build at a long enough walk ----------------
    def legs_run(name, goals):
        mC, exC, dvC, lpC, dC, bldC = _t36_setup(tmp, name, True)
        dvC._defer_active = True
        dvC.ex = _TimedExec(exC, lambda n, r, s: None, dvC)
        out_ = []
        for g in goals:
            st_, _i = dvC.go_to((g, 50.0), dvC.new_budget(), "t36c", final_walk=False)
            out_.append(st_)
        return dvC, logtext(lpC), bldC, out_
    short = [60.0, 65.0, 70.0, 75.0, 80.0, 85.0, 90.0, 95.0]
    dc1, ltc1, bc1, st1 = legs_run("c1", short + [175.0])
    dc2, ltc2, bc2, st2 = legs_run("c2", short + [100.0, 105.0, 110.0, 115.0])
    check("36 (c): eight short repeat legs held, the ninth walk 160 yd long: the accumulated build starts during it "
          "(%s; builds %s); eleven short legs: it starts at the walk of the twelfth (%s; builds %s)" % (
              [ln[ln.find("lazy build"):][:120] for ln in ltc1.splitlines() if "starts during" in ln], bc1,
              [ln[ln.find("lazy build"):][:120] for ln in ltc2.splitlines() if "starts during" in ln], bc2),
          all(s_ == "arrived" for s_ in st1 + st2) and
          "lazy build: the map build of 8 held repeat leg(s)" in ltc1 and "starts during the walk of leg 9 (8 legs" in
          ltc1 and bc1.count("worker") == 1 and "main" not in bc1 and
          "lazy build: the map build of 11 held repeat leg(s)" in ltc2 and "starts during the walk of leg 12 (11 legs"
          in ltc2 and bc2.count("worker") == 1 and "main" not in bc2 and
          ltc1.count("starts during the walk") == 1 and ltc2.count("starts during the walk") == 1)

    # ---------------- (d) one segment not covered by an older own track ----------------
    mD, exD, dvD, lpD, dD, bldD = _t36_setup(tmp, "d", True, exec_to=200.0)
    dvD._defer_active = True
    dvD.ex = _TimedExec(exD, lambda n, r, s: None, dvD)
    stD, _ = dvD.go_to((150.0, 50.0), dvD.new_budget(), "t36d", final_walk=False)
    ltD = logtext(lpD)
    check("36 (d): a leg partly beyond the older own track: not a repeat, round 34's end-of-route hold (%s; repeat "
          "lines %d), which since L1e waits for a long walk (its news is only the uncovered piece: %s); %s" % (
              "clean (end of route)" in ltD, ltD.count("repeat of known ground"), "its news can wait" in ltD, stD),
          stD == "arrived" and "clean (end of route)" in ltD and "repeat of known ground" not in ltD and
          mD.build_held() and dvD.lazy_waits() and "its news can wait (not covered by the own track" in ltD)

    # ---------------- (e) a new minimap water cell far from the leg's end ----------------
    dE_ = os.path.join(tmp, "r36_e_water")
    os.makedirs(dE_, exist_ok=True)
    wf = os.path.join(dE_, "walk2_1_water.txt")
    with open(wf, "w", encoding="ascii", newline="\n") as f:
        f.write("# t36\n60.0 70.0 4.0\n")       # map percent: 40 yd off the road, about 50 yd from the leg's end
    mE2, exE2, dvE2, lpE2, dE2, bldE2 = _t36_setup(tmp, "e", True, extra={1: {"waterfile": wf}})
    dvE2._defer_active = True
    dvE2.ex = _TimedExec(exE2, lambda n, r, s: None, dvE2)
    stE2, _ = dvE2.go_to((80.0, 50.0), dvE2.new_budget(), "t36e", final_walk=False)
    ltE2 = logtext(lpE2)
    check("36 (e): a new minimap water cell about 50 yd from the leg's end: not a repeat (repeat lines %d), round 34's "
          "end-of-route hold (%s); %s" % (ltE2.count("repeat of known ground"), "clean (end of route)" in ltE2, stE2),
          stE2 == "arrived" and "repeat of known ground" not in ltE2 and "clean (end of route)" in ltE2)
    # ---------------- (g) known jumps / step-downs are no obstacle; (h) a longer airborne time is ----------------
    mG, exG, dvG, lpG, dG, bG = _t36_setup(tmp, "g", True, stepdowns=[(150.0, 100.0, 152.0, 100.0, "step")])
    dvG._defer_active = True
    dvG._known_before = (list(mG.stepdowns), [(160.0, 100.0, "ok")])
    dvG._pending_mmfix = None
    dvG.leg_no = 4
    legG = [{"x": 70.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]},
            {"x": 80.0, "y": 50.0, "mode": "run", "flags": ["jump"], "edges": ["fx"]},
            {"x": 85.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
    resG = {"result": "arrived", "csv": None, "jumps": "1"}

    def infoG(air):
        return {"rows": 10, "clean": 10, "swim": 0, "fall": 0, "stall": 0, "stepdowns": 1, "episodes": [
            {"kind": "step", "x0": 75.1, "y0": 50.0, "x1": 75.9, "y1": 50.0, "ms": air, "longest_ms": air,
             "heading": 0.0}]}
    covG = dvG.leg_covered(legG)
    outG = []
    for air in (90, 200):
        mG.built = False
        recG = dvG.lazy_decision("arrived", resG, infoG(air), legG, True, None, "known ground", False, set(), False,
                                 covG, None, None, 30.0, "t36g", 0)
        outG.append((recG is not None, getattr(dvG, "_lazy_why", None)))
        mG.release_hold()
        dvG._defer_rec = None
        mG.ensure()
    check("36 (g): a leg with a planned jump at a place with an ok record (jumps=1) and a step-down episode at a known "
          "step-down record (90 ms against 80 ms): a repeat (%s); (h) the same episode 200 ms in the air (more than "
          "1.2 x the record): not a repeat (%s)" % (outG[0], outG[1]),
          covG is None and outG[0][0] and outG[0][1] is None and not outG[1][0] and
          "more than 1.2 x its record (80 ms)" in (outG[1][1] or ""))
    # ---------------- (i) a crossing against a step-down: a repeat only once it is run-proven ----------------
    outI = []
    for west in (False, True):
        mI, exI, dvI, lpI, dI, bI = _t36_setup(tmp, "i%d" % west, True, west_only=west,
                                               stepdowns=[(152.0, 100.0, 150.0, 100.0, "step")])
        legI = [{"x": 70.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]},
                {"x": 85.0, "y": 50.0, "mode": "run", "flags": ["narrow"], "edges": ["fx"]}]
        outI.append(dvI.leg_covered(legI))
        if west:
            legJ = [{"x": 70.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]},
                    {"x": 75.75, "y": 50.0, "mode": "run", "flags": ["jump"], "edges": ["fx"]},
                    {"x": 85.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
            outI.append(dvI.leg_covered(legJ))
    check("36 (i): a leg crossing a step-down against its direction: covered when the own track crossed it at run "
          "pace that way (%s); with only a pass the other way it is not a repeat (%s), unless the crossing is "
          "planned with a jump 0.5 yd before it (%s)" % (outI[0], outI[1], outI[2]),
          outI[0] is None and outI[1] is not None and "not run-proven" in outI[1] and outI[2] is None)
    # ---------------- L1b (j): a jump row that only adds a pace note does not build; the leg stays a repeat ----------
    dJ = os.path.join(tmp, "r36_j_rows")
    mJ, exJ, dvJ, lpJ, ddJ, bJ = _t36_setup(tmp, "j", True, extra={1: {"jumps": "1"}})
    navmap.write_tsv(mJ.path("jumps.tsv"), ["t", "x", "y", "heading", "state", "src", "note"],
                     [["1000.000", "75.0000", "50.0000", "0.0", "ok", "exec:t36:0", "jumps=1 result=arrived"]])
    mJ.built = False
    mJ.ensure()
    dvJ._defer_active = True
    dvJ.ex = _TimedExec(exJ, lambda n, r, s: None, dvJ)
    b0 = len(bJ)
    stJ, _ = dvJ.go_to((85.0, 50.0), dvJ.new_budget(), "t36j", final_walk=False)
    ltJ = logtext(lpJ)
    rowsJ = navmap.read_tsv(mJ.path("jumps.tsv"))
    check("36 L1b (j): a leg over a jump point with an ok record whose new jumps.tsv row only adds a pace note (%d "
          "rows, last %s): no build in evaluate_jumps (builds %s, stat %s), the leg is a repeat (%s); %s" % (
              len(rowsJ), (rowsJ[-1].get("note") or "")[-40:] if rowsJ else "-", bJ[b0:],
              dvJ.stats.get("jump_rows_no_build"), "repeat of known ground" in ltJ, stJ),
          stJ == "arrived" and len(rowsJ) == 2 and "pace=run" in (rowsJ[-1].get("note") or "") and bJ[b0:] == [] and
          dvJ.stats.get("jump_rows_no_build") == 1 and "repeat of known ground (1 legs" in ltJ and mJ.build_held())
    # ---------------- L1b (k): build_now_reasons is exact; unknown says so ----------------
    dvJ._lazy_why, dvJ._defer_why = None, None
    rk0 = dvJ.build_now_reasons({}, {}, [], True, "known ground", False, set(), False)
    dvJ._lazy_why = "hold_build() False (built True): the map was built after the leg's rows were written"
    dvJ._defer_why = "3 new minimap water cell(s), the nearest 4.2 yd from the stand point (within " \
        "deferred_water_yd 25)"
    rk1 = dvJ.build_now_reasons({}, {}, [], True, "known ground", False, set(), False)
    check("36 L1b (k): build_now_reasons: nothing recorded -> %s; recorded reasons -> %s" % (rk0, rk1),
          rk0[0] == "unknown (please look)" and rk1[0].startswith("not a repeat: hold_build() False") and
          rk1[1].startswith("not held: 3 new minimap water cell(s), the nearest 4.2 yd"))
    # ---------------- L1b (l): the coverage test never builds; the failing sample is named ----------------
    mL2, exL2, dvL2, lpL2, dL2, bL2 = _t36_setup(tmp, "l", True, exec_to=200.0)
    dvL2._defer_active = True
    mL2.log_walked("exec:t36l:1", [(5000.0 + j * 0.1, 60.0 + j * 0.2, 50.0, "0x20007") for j in range(10)])
    mL2.built = False       # rows waiting, nothing held
    b0 = len(bL2)
    legL = [{"x": 70.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]},
            {"x": 120.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
    covL = dvL2.leg_covered(legL)
    check("36 L1b (l): the map not built and not held: the coverage test holds it for the test, builds nothing (%s) "
          "and leaves it as it was (built %s, held %s); the failing sample is named (%s)" % (
              bL2[b0:], mL2.built, mL2.build_held(), covL),
          bL2[b0:] == [] and not mL2.built and not mL2.build_held() and covL is not None and
          "no own track within 0.7 yd of 100." in covL and not dvL2.stats.get("lazy_cover_builds"))
    # ---------------- L1b (m): an against-crossing walked as planned is a repeat; run across it is not ----------------
    mM, exM, dvM, lpM, dM, bM = _t36_setup(tmp, "m", True, west_only=True,
                                           stepdowns=[(152.0, 100.0, 150.0, 100.0, "step")])
    legM = [{"x": 70.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]},
            {"x": 85.0, "y": 50.0, "mode": "walk", "flags": ["narrow", "stop"], "edges": ["fx"]}]
    outM = []
    for sp_ in (2.5, 7.0):
        cpM = os.path.join(dM, "m_%d.csv" % int(sp_ * 10))
        with open(cpM, "w", encoding="ascii", newline="\n") as f:
            f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
            for j in range(0, 61):
                f.write("%d,%.4f,50.0000,0.0,%.2f,0x2400F,0x0,1,0.02,W,50\n" % (j * 100, 70.0 + j * 0.25, sp_))
        outM.append(dvM.leg_covered(legM, {"csv": cpM}))
    check("36 L1b (m): a step-down crossed against its direction, not run-proven: walked at 2.5 yd/s as planned -> a "
          "repeat (%s); run across at 7 yd/s -> not a repeat (%s)" % (outM[0], outM[1]),
          outM[0] is None and outM[1] is not None and "this leg ran across it" in outM[1])
    # ---------------- L1c (n): an old stall row with later clean passes does not block the cover test ----------------
    outN = []
    for t_stall in (500.0, 9.0e9):
        mN, exN, dvN, lpN, dN, bN = _t36_setup(tmp, "n%d" % int(t_stall > 1e6), True, east_passes=3)
        navmap.write_tsv(mN.path("stalls.tsv"), ["t", "x", "y", "heading", "src", "note"],
                         [["%.3f" % t_stall, "75.0000", "50.0000", "0.0", "exec:t36n:1", "ground=VERIFIED"]])
        mN.built = False
        mN.ensure()
        legN = [{"x": 70.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]},
                {"x": 80.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
        plainN = mN.own_covers_segment(140.0, 100.0, 160.0, 100.0, heading=0.0)
        outN.append((plainN, dvN.leg_covered(legN)))
    check("36 L1c (n): a stall row in the travel direction on the route: the planner's own_covers_segment says no "
          "(%s, %s); the driver's cover test ignores it when 3 clean passes crossed there later (%s), not when they "
          "are older than the row (%s)" % (outN[0][0], outN[1][0], outN[0][1], outN[1][1]),
          outN[0][0] is False and outN[1][0] is False and outN[0][1] is None and outN[1][1] is not None and
          "(0 later clean passes, fewer than 3)" in outN[1][1])
    # ---------------- L1c (o): own track 0.7-1.2 yd beside the line: covered only beside a matched step-down record
    mO, exO, dvO, lpO, dO, bO = _t36_setup(tmp, "o", True)
    legO = [{"x": 70.0, "y": 50.5, "mode": "run", "flags": [], "edges": ["fx"]},
            {"x": 80.0, "y": 50.5, "mode": "run", "flags": [], "edges": ["fx"]}]
    legO2 = [{"x": 70.0, "y": 50.7, "mode": "run", "flags": [], "edges": ["fx"]},
             {"x": 80.0, "y": 50.7, "mode": "run", "flags": [], "edges": ["fx"]}]
    covO = dvO.leg_covered(legO)
    covO2 = dvO.leg_covered(legO2)
    near_rec = {"matched": [((149.0, 101.0), (151.0, 101.0), 0.0, "drop")]}
    far_rec = {"matched": [((119.0, 101.0), (121.0, 101.0), 0.0, "drop")]}
    rO = (dvO.drop_relief(covO, {"matched": []}) if isinstance(covO, dict) else "no cands",
          dvO.drop_relief(covO, far_rec) if isinstance(covO, dict) else "no cands",
          dvO.drop_relief(covO, near_rec) if isinstance(covO, dict) else "no cands")
    check("36 L1c (o): the own track 1.0 yd beside a 20-yd piece: samples wait for the drop relief (%s); no matched "
          "record -> not covered (%s); a matched record 10 yd away -> still not covered for the far samples (%s); the "
          "same 1.4 yd beside -> not covered at once (%s)" % (
              "%d sample(s)" % len(covO.get("cands", [])) if isinstance(covO, dict) else covO, rO[0], rO[1], covO2),
          isinstance(covO, dict) and len(covO.get("cands", [])) >= 20 and rO[0] is not None and
          "no step-down record this leg matched within 2.0 yd" in rO[0] and rO[1] is not None and
          isinstance(covO2, str) and "nearest 1.40 yd" in covO2)
    lineO = {"matched": [((140.0, 101.0), (160.0, 101.0), 10.0, "drop")]}
    check("36 L1c (o): with a matched drop record along the piece (direction within 60 deg) the samples pass (%s); the "
          "same record walked the other way does not count (%s)" % (
              dvO.drop_relief(covO, lineO) if isinstance(covO, dict) else "no cands",
              dvO.drop_relief(covO, {"matched": [((160.0, 101.0), (140.0, 101.0), 190.0, "drop")]})
              if isinstance(covO, dict) else "no cands"),
          isinstance(covO, dict) and dvO.drop_relief(covO, lineO) is None and
          dvO.drop_relief(covO, {"matched": [((160.0, 101.0), (140.0, 101.0), 190.0, "drop")]}) is not None)
    # ---------------- L1d (p): a short step-down blip on own ground is no news ----------------
    def news_of(name, eps_, over=None, exec_to=400.0):
        mP, exP, dvP, lpP, dP, bP = _t36_setup(tmp, name, True, exec_to=exec_to, over=over)
        dvP._known_before = (list(mP.stepdowns), [])
        mP.built = False        # rows waiting, nothing held: the coverage test must not build
        dvP._pending_mmfix = None
        dvP.leg_no = 3
        legP = [{"x": 60.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]},
                {"x": 175.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
        infoP = {"rows": 10, "clean": 10, "swim": 0, "fall": 0, "stall": 0, "stepdowns": len(eps_), "episodes": [
            {"kind": k_, "x0": x_, "y0": 50.0, "x1": x_ + 0.2, "y1": 50.0, "ms": ms_, "longest_ms": ms_, "heading": 0.0}
            for (k_, x_, ms_) in eps_]}
        resP = {"result": "arrived", "csv": None}
        why_, kn_ = dvP.leg_news(resP, infoP, legP, "known ground", False)
        srcP = legP + [{"x": 190.0, "y": 50.0, "mode": "run", "flags": [], "edges": ["fx"]}]
        Pp = navmap.Plan()
        Pp.ok = True
        Pp.points = srcP
        keptP = dvP.kept_candidate("arrived", resP, infoP, legP, False, None, "known ground", False, srcP, set(), Pp,
                                   "t36p")
        return why_, kn_.get("notes"), keptP is not None, (mP.built, mP.build_held())
    p1 = news_of("p1", [("step", 80.0, 50)])
    p2 = news_of("p2", [("step", 80.0, 200)])
    p3 = news_of("p3", [("step", 80.0, 50)], over={"stepdown_news_min_ms": 0})
    p4 = news_of("p4", [("step", 150.0, 50)], exec_to=200.0)
    p5 = news_of("p5", [("step", 80.0, 50), ("step", 120.0, 300)])
    p6 = news_of("p6", [("drop", 80.0, 50)])
    check("36 L1d (p): a 50 ms step on own ground: no news, the plan is kept, the note says it (%s; %s; kept %s; map "
          "built/held after %s); 200 ms: news (%s); stepdown_news_min_ms 0: news (%s); off the own track: news (%s); "
          "with an unmatched 300 ms step: news, the text names the blip (%s); a drop: news (%s)" % (
              p1[0], p1[1], p1[2], p1[3], p2[0], p3[0], p4[0], p5[0], p6[0]),
          p1[0] == [] and p1[2] and any("1 short blip of 50 ms on own ground: no news" in t_ for t_ in p1[1]) and
          p1[3] == (False, False) and p2[0] == ["stepdowns 1"] and not p2[2] and p3[0] == ["stepdowns 1"] and
          p4[0] == ["stepdowns 1"] and p5[0] == ["stepdowns 2 (1 short blip of 50 ms on own ground: no news)"] and
          p6[0] == ["stepdowns 1"])
    # ---------------- L1e (q): a hold with news that can wait starts at a long walk / the third walk ----------------
    def waits_run(name, goals, fail_plan=False):
        mQ, exQ, dvQ, lpQ, dQ, bQ = _t36_setup(tmp, name, True, exec_to=200.0, pos=(130.0, 50.0), walk_s=0.6,
                                               build_s=0.2)
        dvQ.pos = (130.0, 50.0, 0.0)
        dvQ._defer_active = True
        dvQ.ex = _TimedExec(exQ, lambda n, r, s: None, dvQ)
        if fail_plan:
            rp_ = mQ.plan

            def pl_(*a, **k):
                if mQ.build_held() and dvQ.leg_no >= 1:
                    P_ = navmap.Plan()
                    P_.reason = "t36q no path on the held map"
                    return P_
                return rp_(*a, **k)
            mQ.plan = pl_
        sts = []
        for g in goals:
            st_, _i = dvQ.go_to((g, 50.0), dvQ.new_budget(), "t36q", final_walk=False)
            sts.append(st_)
        return dvQ, logtext(lpQ), bQ, sts
    q1, lq1, bq1, s1 = waits_run("q1", [95.0, 70.0, 100.0, 200.0])
    q2, lq2, bq2, s2 = waits_run("q2", [95.0, 70.0, 100.0, 80.0])
    q3, lq3, bq3, s3 = waits_run("q3", [95.0, 70.0], fail_plan=True)

    def started(lt_):
        return [ln[ln.find("starts during"):][:110] for ln in lt_.splitlines() if "starts during the walk" in ln]

    def done_lines(lt_):
        return [ln[ln.find("deferred map build done"):][:140] for ln in lt_.splitlines()
                if "deferred map build done" in ln]
    check("36 L1e (q): an arrived leg whose news can wait (a piece not covered by the own track), then walks of 50, 60 "
          "and 200 yd: the build starts at the 200-yd walk with no join wait (%s; %s; builds %s); then 50, 60, 40 yd: "
          "at the third walk (%s; %s); a failed plan on the held map in between forces it at once (%s); %s %s %s" % (
              started(lq1), done_lines(lq1), bq1, started(lq2), done_lines(lq2),
              [ln[ln.find("the held map build"):][:90] for ln in lq3.splitlines() if "held map build runs now" in ln],
              s1, s2, s3),
          all(x_ == "arrived" for x_ in s1 + s2 + s3) and "its news can wait" in lq1 and
          "starts during the walk of leg 4 (a hold with news, this walk 200 yd)" in lq1 and
          "(held over 2 walk step(s))" in lq1 and "waited 0.0" in (done_lines(lq1) or [""])[0] and
          "main" not in bq1 and
          "starts during the walk of leg 4 (a hold with news, walk step 3 under it" in lq2 and
          "(held over 2 walk step(s))" in lq2 and
          "the held map build runs now (a failed plan on the held map (t36q no path on the held map)" in lq3)
    # lazy build off: round 34 (the hold of the not-covered leg is built at the next walk)
    mQ4, exQ4, dvQ4, lpQ4, dQ4, bQ4 = _t36_setup(tmp, "q4", False, exec_to=200.0, pos=(130.0, 50.0))
    dvQ4.pos = (130.0, 50.0, 0.0)
    dvQ4._defer_active = True
    dvQ4.ex = _TimedExec(exQ4, lambda n, r, s: None, dvQ4)
    for g in (95.0, 70.0):
        dvQ4.go_to((g, 50.0), dvQ4.new_budget(), "t36q4", final_walk=False)
    lq4 = logtext(lpQ4)
    check("36 L1e (q): lazy_build_enabled False: round 34 (the end hold built during the next walk, no waiting text, "
          "no walk count: %s)" % done_lines(lq4),
          "its news can wait" not in lq4 and "held over" not in lq4 and len(done_lines(lq4)) == 1)
    cfg_ = default_config()
    check("36: config lazy_build_enabled %s, lazy_build_max_legs %s, lazy_build_max_yd %s, lazy_build_min_walk_yd "
          "%s" % (
        cfg_.get("lazy_build_enabled"), cfg_.get("lazy_build_max_legs"), cfg_.get("lazy_build_max_yd"),
        cfg_.get("lazy_build_min_walk_yd")),
          cfg_.get("lazy_build_enabled") is True and cfg_.get("lazy_build_max_legs") == 8 and
          cfg_.get("lazy_build_max_yd") == 2500.0 and cfg_.get("lazy_build_min_walk_yd") == 150.0)


def run_tests_33(check, tmp):
    """Round 33: (A) seed_two_way: the segment may lie on either pass; (B) ground the executor's own clean track covers
    is no first pass over seed ground near water; (C) walkmode:run before a leg with a jump near its start while walk
    mode may be left; (D) a node of known ground within connector_near_yd is taken without the minimap looks."""
    cfg = default_config()
    cfg["explore_enabled"] = False

    def logtext(lp):
        if not os.path.isfile(lp):
            return ""
        with open(lp, encoding="utf-8") as f:
            return f.read()

    # ---------------- A: two passes of opposite direction 2.2 yd apart for 10 yd, then one line ----------------
    def two_pass(name, gap, west=True, water=None):
        pe = [(100.0, 100.0), (160.0, 100.0)]
        pw = [(160.0, 100.0), (125.0, 100.0), (120.0, 100.0 + gap), (105.0, 100.0 + gap)]
        if not west:
            pw = list(reversed(pw))
        m_ = _t18_map(os.path.join(tmp, "r33_" + name), [pe, pw], water)
        m_.seed_two_way_yd = 2.5
        return m_
    def old_tw(m_, ax, ay, bx, by, opp=2.5):
        # the round-18 rule (same-direction pass within 0.7, the other within opp) for the before / after comparison
        hs = math.degrees(math.atan2(by - ay, bx - ax)) % 360.0
        n = max(1, int(math.hypot(bx - ax, by - ay) / 0.5))
        for k in range(n + 1):
            px, py = ax + (bx - ax) * k / n, ay + (by - ay) * k / n
            near = m_._seed_edges_near(px, py, max(navmap.SEED_ON_LINE_YD, opp))
            fwd = [(p, a) for (d, h, p, a) in near if d <= navmap.SEED_ON_LINE_YD and
                   abs((h - hs + 180.0) % 360.0 - 180.0) <= 45.0]
            rev = [(p, a) for (d, h, p, a) in near if d <= opp and abs((h - hs + 180.0) % 360.0 - 180.0) >= 135.0]
            if not any(pf != pr or abs(af - ar) > navmap.LOOP_GAP_YD for (pf, af) in fwd for (pr, ar) in rev):
                return False
        return True
    wat = [(100.0 + k, 104.5) for k in range(61)]
    mA = two_pass("a22", 2.2, water=wat)
    on_w_e = mA.seed_two_way(111.0, 102.2, 119.0, 102.2)      # on the west pass, walked east (against it)
    on_w_w = mA.seed_two_way(119.0, 102.2, 111.0, 102.2)      # on the west pass, walked west (the old rule held)
    on_e_w = mA.seed_two_way(119.0, 100.0, 111.0, 100.0)      # on the east pass, walked west (against it)
    on_e_e = mA.seed_two_way(111.0, 100.0, 119.0, 100.0)      # on the east pass, walked east (the old rule held)
    old_ = (old_tw(mA, 111.0, 102.2, 119.0, 102.2), old_tw(mA, 119.0, 102.2, 111.0, 102.2),
            old_tw(mA, 119.0, 100.0, 111.0, 100.0), old_tw(mA, 111.0, 100.0, 119.0, 100.0))
    check("33 A: a segment on a pass walked against it, the pass the other way 2.2 yd beside: True both ways (west "
          "pass east %s / west %s; east pass west %s / east %s); the round-18 rule: %s" % (
              on_w_e, on_w_w, on_e_w, on_e_e, old_),
          on_w_e and on_w_w and on_e_w and on_e_e and old_ == (False, True, False, True))
    mA3 = two_pass("a30", 3.0)
    r3 = (mA3.seed_two_way(111.0, 103.0, 119.0, 103.0), mA3.seed_two_way(119.0, 103.0, 111.0, 103.0),
          mA3.seed_two_way(111.0, 100.0, 119.0, 100.0), mA3.seed_two_way(119.0, 100.0, 111.0, 100.0))
    check("33 A: the other pass 3.0 yd beside: False (%s)" % (r3,), not any(r3))
    mAs = two_pass("asame", 2.2, west=False)
    rs = (mAs.seed_two_way(111.0, 100.0, 119.0, 100.0), mAs.seed_two_way(119.0, 100.0, 111.0, 100.0),
          mAs.seed_two_way(111.0, 102.2, 119.0, 102.2), mAs.seed_two_way(119.0, 102.2, 111.0, 102.2))
    check("33 A: two passes 2.2 yd apart walked in the same direction: False along them and against them (%s)" % (rs,),
          not any(rs))
    nb_ = [(111.0, 100.4, 119.0, 100.4), (119.0, 100.4, 111.0, 100.4), (130.0, 100.0, 150.0, 100.0),
           (150.0, 100.0, 130.0, 100.0), (111.0, 101.0, 119.0, 101.0)]
    kept_ = [(old_tw(mA, *q), mA.seed_two_way(*q)) for q in nb_]
    check("33 A: segments that satisfied the round-18 rule still do (%s)" % kept_,
          all(n_ for (o_, n_) in kept_ if o_) and any(o_ for (o_, n_) in kept_))
    mU = _t18_map(os.path.join(tmp, "r33_uturn"), [[(100.0, 100.0), (120.0, 100.0), (120.0, 100.6),
                                                     (100.0, 100.6)]])
    mU.seed_two_way_yd = 2.5
    # the tip of the U (the other leg within opp_yd 1.0 only 1-2 yd of arc further on: one pass, not two)
    ru = (mU.seed_two_way(119.6, 100.3, 119.95, 100.3, opp_yd=1.0), mU.seed_two_way(119.95, 100.3, 119.6, 100.3,
                                                                                  opp_yd=1.0))
    ruo = (old_tw(mU, 119.6, 100.3, 119.95, 100.3, 1.0), old_tw(mU, 119.95, 100.3, 119.6, 100.3, 1.0))
    rf = mU.seed_two_way(105.0, 100.0, 112.0, 100.0, opp_yd=1.0)
    check("33 A: one polyline turning round within LOOP_GAP_YD along its arc (the U-turn point): False (%s), as the "
          "round-18 rule (%s); its two legs far from the turn are two passes (%s)" % (ru, ruo, rf),
          not any(ru) and not any(ruo) and rf)
    P_ = navmap.Plan()
    mA._annotate(P_, [(111.0, 102.2), (119.0, 102.2)], None, False, jset=set())
    stA = mA._seg_stats((111.0, 102.2), (119.0, 102.2))
    check("33 A: _annotate: a first-pass seed segment near water on the reverse pass carries explore and noedge "
          "(%s; seed %.1f yd, water %.1f yd)" % (P_.points[1]["flags"], stA["seed"], stA["wdist"] or -1),
          stA["seed"] > 0.01 and stA["wdist"] is not None and stA["wdist"] < navmap.RUN_WATER and
          "explore" in P_.points[1]["flags"] and "noedge" in P_.points[1]["flags"])

    # ---------------- B: the executor's own clean track over seed ground near water ----------------
    wB = [["1000.000", "%.4f" % ((100.0 + k) / 2.0), "%.4f" % (103.5 / 2.0), "4.0", "exec:t33:0:out"]
          for k in range(61)]

    def mapB(name, exec_y):
        m_ = _t25_map(os.path.join(tmp, "r33_" + name), [[(100.0, exec_y), (160.0, exec_y)]],
                      seed_passes=[[(100.0, 99.5), (160.0, 99.5)]], mapid=9933)
        navmap.write_tsv(m_.path("mmwater.tsv"), ["t", "x", "y", "seen_yd", "src"], wB)
        m_.built = False
        m_.ensure()
        return m_

    def ann(m_, a, b, no_own=False):
        if no_own:
            m_.own_covers_segment = lambda *a_, **k_: False     # the decision of the unchanged code
        P2 = navmap.Plan()
        m_._annotate(P2, [a, b], None, False, jset=set())
        m_.__dict__.pop("own_covers_segment", None)
        return P2.points[1]["flags"], m_._seg_stats(a, b)
    SA, SB = (110.0, 100.2), (120.0, 99.95)
    mB = mapB("b_cov", 100.3)
    fB, sB = ann(mB, SA, SB)
    fB0, _s = ann(mB, SA, SB, no_own=True)
    covB = mB.own_covers_segment(SA[0], SA[1], SB[0], SB[1])
    check("33 B: seed ground near water that the executor's track covers (a corner of %.1f yd left SEED, water %.1f "
          "yd): no explore (%s; own_covers %s); with the decision of the unchanged code: explore (%s)" % (
              sB["seed"], sB["wdist"] or -1, fB, covB, fB0),
          sB["seed"] > 0.01 and sB["unk"] <= 0.01 and sB["wdist"] < navmap.RUN_WATER and covB and
          "explore" not in fB and "noedge" not in fB and "explore" in fB0)
    mB.log_stall(115.0 / 2.0, 101.0 / 2.0, 0.0, "exec:t33:1", "ground=SEED")
    mB.built = False
    mB.ensure()
    fBs, sBs = ann(mB, SA, SB)
    check("33 B: the same with a stall logged within 1.5 yd: explore stays (%s; seed %.1f yd)" % (fBs, sBs["seed"]),
          "explore" in fBs and sBs["seed"] > 0.01)
    mB2 = mapB("b_far", 101.4)
    cov2 = mB2.own_covers_segment(SA[0], SA[1], SB[0], SB[1])
    fB2, sB2 = ann(mB2, SA, SB)
    check("33 B: the executor track 1.2 yd beside the segment (not covering, %s): explore stays (%s; seed %.1f yd)" % (
        cov2, fB2, sB2["seed"]), not cov2 and "explore" in fB2 and sB2["seed"] > 0.01)
    mB3 = mapB("b_unk", 100.3)
    fBu, sBu = ann(mB3, (130.0, 100.2), (130.0, 96.0))
    check("33 B: a segment over unknown ground (%.1f yd unknown): explore stays (%s)" % (sBu["unk"], fBu),
          sBu["unk"] > 0.01 and "explore" in fBu)

    # ---------------- C: walkmode:run before a leg whose first jump lies near its start ----------------
    LINE = [(50.0, 50.0), (100.0, 50.0)]
    GOAL = (76.0, 50.0)

    def drvC(name, jx, wm_left=True, over=None, script=None):
        dd = os.path.join(tmp, "r33_" + name)
        mm = _t31_map(dd, [LINE], mapid=9933)
        PL = [(60.0, 50.0, "run", ""), (jx, 50.0, "run", "jump"), (70.0, 50.0, "run", ""), (76.0, 50.0, "run", "")]

        def pl(start, goal, **kw):
            P3 = navmap.Plan()
            P3.ok = True
            P3.points = [{"x": x, "y": y, "mode": md, "flags": fl.split() if fl else [], "tol": None}
                         for (x, y, md, fl) in PL]
            P3.points[0]["x"], P3.points[0]["y"] = start[0], start[1]
            P3.length = sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P3.points, P3.points[1:]))
            return P3
        mm.plan = pl
        mm.plan_approach = lambda start, goal, **kw: mm.plan(start, goal)
        ex = _Fake33(os.path.join(dd, "exec"), 9933, (60.0, 50.0), list(script or []))
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (60.0, 50.0, 0.0)
        dv.flight_ground_why = lambda a, b: None
        if wm_left:
            dv._last_walkmode = "walk_verified_kept"
        return ex, dv, lp

    def nojump_unless_run(ex, rt):
        if not any(e_.startswith("walkmode") for e_ in ex.events):
            return "nojump", ex.x, ex.y, {"reason": "walkmode", "dist_yd": "0.6"}
        p = rt["points"][-1]
        return "arrived", p["x"], p["y"], {}
    exC1, dvC1, lpC1 = drvC("c_near", 60.3, script=[nojump_unless_run])
    sC1, _i = dvC1.go_to(GOAL, dvC1.new_budget(), "t33", final_walk=False)
    ltC1 = logtext(lpC1)
    check("33 C: a jump 0.6 yd after the leg start, walk mode left: one walkmode:run before the walk (%s), no nojump "
          "retry (%s), counted %s, logged (%s); %s" % (
              exC1.events, "nojump (run mode not verified)" in ltC1, dvC1.stats.get("jump_walkmode_pre"),
              "walkmode:run before the leg" in ltC1, sC1),
          exC1.events == ["walkmode:run", "walk"] and "nojump (run mode not verified)" not in ltC1 and
          dvC1.stats.get("jump_walkmode_pre") == 1 and "first jump point 0.6 yd after the start" in ltC1 and
          sC1 == "arrived")
    exC2, dvC2, lpC2 = drvC("c_far", 65.0)
    sC2, _i = dvC2.go_to(GOAL, dvC2.new_budget(), "t33", final_walk=False)
    exC3, dvC3, lpC3 = drvC("c_run", 60.3, wm_left=False)
    sC3, _i = dvC3.go_to(GOAL, dvC3.new_budget(), "t33", final_walk=False)
    exC4, dvC4, lpC4 = drvC("c_off", 60.3, over={"jump_verify_yd": 0})
    sC4, _i = dvC4.go_to(GOAL, dvC4.new_budget(), "t33", final_walk=False)
    check("33 C: no walkmode call before the walk with the first jump 10 yd after the start (%s, %s), with walk mode "
          "not left (%s, %s), with jump_verify_yd 0 (%s, %s)" % (exC2.events, sC2, exC3.events, sC3, exC4.events, sC4),
          exC2.events == ["walk"] and exC3.events == ["walk"] and exC4.events == ["walk"] and
          sC2 == sC3 == sC4 == "arrived" and not dvC2.stats.get("jump_walkmode_pre") and
          not dvC3.stats.get("jump_walkmode_pre") and not dvC4.stats.get("jump_walkmode_pre"))
    exC5, dvC5, lpC5 = drvC("c_fallback", 60.3, over={"jump_verify_yd": 0}, script=[nojump_unless_run])
    sC5, _i = dvC5.go_to(GOAL, dvC5.new_budget(), "t33", final_walk=False)
    check("33 C: with the step off the nojump recovery stays the fallback (%s, %s)" % (exC5.events, sC5),
          exC5.events == ["walk", "walkmode:run", "walk"] and sC5 == "arrived" and
          "nojump (run mode not verified)" in logtext(lpC5))
    check("33 C/D: config defaults jump_verify_yd 4.5, connector_near_yd 1.5 (%s, %s)" % (
        DEFAULT_CONFIG.get("jump_verify_yd"), DEFAULT_CONFIG.get("connector_near_yd")),
          DEFAULT_CONFIG.get("jump_verify_yd") == 4.5 and DEFAULT_CONFIG.get("connector_near_yd") == 1.5)

    # ---------------- D: a node of known ground within connector_near_yd: no looks ----------------
    def drvD(name, start_yd, water=None, over=None):
        dd = os.path.join(tmp, "r33_" + name)
        mm = _t18_map(dd, [[(100.0, 100.0), (200.0, 100.0)]], water, mapid=9934)

        class _ExD(_Fake16):
            mmscans = 0

            def mmscan(self, png=None):
                self.mmscans += 1
                return {"result": "ok", "ground_cells": "0"}
        st = (start_yd[0] / 2.0, start_yd[1] / 2.0)
        ex = _ExD(os.path.join(dd, "exec"), 9934, st, [])
        c_ = dict(cfg)
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (st[0], st[1], 0.0)
        looks = []

        def look(why):
            looks.append(why)
            ex.mmscan()
            return 1
        dv.look = look
        dv._last_look_ground = 500
        got = None
        try:
            pts = dv.connector_leg(dv.new_budget(), "t33", (90.0, 50.0))
        except HardStop as e:
            got, pts = e.result, None
        return mm, ex, dv, pts, looks, got, logtext(lp)
    mD1, exD1, dvD1, pD1, lkD1, gD1, ltD1 = drvD("d_near", (140.0, 100.6))
    check("33 D: a start 0.6 yd beside a node over known ground: the connector at once (%s), flags %s, no look (%d, "
          "mmscan %d), logged (%s), counted %s" % (
              len(pD1) if pD1 else None, pD1[-1]["flags"] if pD1 else None, len(lkD1), exD1.mmscans,
              "known ground: straight to the node, no look" in ltD1, dvD1.stats.get("connector_near")),
          gD1 is None and pD1 and len(pD1) == 2 and pD1[-1]["flags"] == ["narrow", "explore", "door"] and
          not lkD1 and exD1.mmscans == 0 and "start is off the graph: connector leg a node of known ground lies 0.6 yd "
          "away over known ground: straight to the node, no look (attempt 1 of 3)" in ltD1 and
          dvD1.stats.get("connector_near") == 1 and mD1.yd_dist(pD1[-1]["x"], pD1[-1]["y"], 70.0, 50.0) < 0.05)
    mD2, exD2, dvD2, pD2, lkD2, gD2, ltD2 = drvD("d_unk", (140.0, 101.45))
    unk_ = mD2._seg_stats((140.0, 101.45), (140.0, 100.0))["unk"]
    check("33 D: the same 1.45 yd away over an UNKNOWN cell (%.2f yd unknown): the looks are made as today (%d, mmscan "
          "%d), not counted (%s)" % (unk_, len(lkD2), exD2.mmscans, dvD2.stats.get("connector_near")),
          unk_ > 0.01 and lkD2 == ["connector: start off the graph"] and exD2.mmscans == 1 and
          not dvD2.stats.get("connector_near"))
    mD3, exD3, dvD3, pD3, lkD3, gD3, ltD3 = drvD("d_water", (140.0, 100.6), water=[(140.0, 101.6)])
    check("33 D: a water cell beside the straight way: not taken straight (%s), the looks are made (%d), not counted "
          "(%s)" % ("not taken straight" in ltD3, len(lkD3), dvD3.stats.get("connector_near")),
          "not taken straight" in ltD3 and lkD3 == ["connector: start off the graph"] and
          not dvD3.stats.get("connector_near") and "no look" not in ltD3)
    mD4, exD4, dvD4, pD4, lkD4, gD4, ltD4 = drvD("d_off", (140.0, 100.6), over={"connector_near_yd": 0})
    check("33 D: connector_near_yd 0: the looks as today (%d, mmscan %d), not counted (%s)" % (
        len(lkD4), exD4.mmscans, dvD4.stats.get("connector_near")),
          lkD4 == ["connector: start off the graph"] and exD4.mmscans == 1 and not dvD4.stats.get("connector_near")
          and "no look" not in ltD4)
    # ---------------- E: a waterahead on ground the executor walked itself is walked on once ----------------
    def drvE(name, script, own=True, over=None):
        dd = os.path.join(tmp, "r33_" + name)
        line_ = [(100.0, 100.0), (300.0, 100.0)]
        if own:
            mm = _t25_map(dd, [line_], seed_passes=[line_], mapid=9935)
        else:
            mm = _t18_map(dd, [line_], mapid=9935)
        ex = _Fake33(os.path.join(dd, "exec"), 9935, (55.0, 50.0), list(script))
        c_ = dict(cfg)
        c_.update({"leg_seed_yd": 400.0, "leg_max_yd": 400.0})
        c_.update(over or {})
        lp = os.path.join(dd, "drive.log")
        dv = Driver(mm, ex, Log(lp, echo=False), c_, dd)
        dv.pos = (55.0, 50.0, 0.0)
        # the water cells the executor would have logged with leg 1 (ingest's src: exec:<session>:<leg>:<state>)
        mm.log_mmwater([(70.0 + 0.5 * k, 51.6, 4.0) for k in range(6)], "exec:%s:1:in" % dv.session)
        mm.log_mmwater([(20.0, 20.0, 4.0)], "exec:%s:11:in" % dv.session)
        st_, inf_ = dv.go_to((140.0, 50.0), dv.new_budget(), "t33", final_walk=False)
        rt_ = navmap.read_tsv(mm.path("retract.tsv"))
        return mm, ex, dv, lp, st_, inf_, rt_

    def wa_at(x):
        def f(ex, rt):
            return "waterahead", x, 50.0, {"water_at_yd": "7.0", "dist_yd": "12.7", "mm_mode": "in"}
        return f
    mE1, exE1, dvE1, lpE1, sE1, iE1, rtE1 = drvE("e_own", [wa_at(62.0)])
    lens1 = [sum(mE1.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(w_, w_[1:])) for w_ in exE1.walks]
    ltE1 = logtext(lpE1)
    check("33 E: waterahead with the next 40 yd on the executor's own clean track: not failed (%s), %d walks, steps "
          "before them %s, the leg after the stop %.1f yd (at most 40), retracted %s, water_known %s, counted %s, "
          "logged (%s)" % (
              sE1, len(exE1.walks), exE1.befores, lens1[1] if len(lens1) > 1 else -1,
              [r_.get("src") for r_ in rtE1], dvE1.stats.get("water_known"), dvE1.stats.get("water_proven_pass"),
              "on a stretch the executor has walked clean itself for the next 40.0 yd" in ltE1),
          sE1 == "arrived" and len(exE1.walks) >= 3 and exE1.befores[0] == [] and
          exE1.befores[1] == ["navset:waterallsegs:0"] and all(b_ == [] for b_ in exE1.befores[2:]) and
          lens1[1] <= 40.0 + 1e-6 and lens1[1] > 35.0 and
          [r_.get("src") for r_ in rtE1] == ["exec:%s:1:%s" % (dvE1.session, st_) for st_ in ("out", "in", "mixed")]
          and not dvE1.stats.get("water_known") and dvE1.stats.get("water_proven_pass") == 1 and
          not navmap.read_tsv(mE1.path("water_known.tsv")) and
          "on a stretch the executor has walked clean itself for the next 40.0 yd" in ltE1 and
          "the next leg at most 40.0 yd" in ltE1)
    # the leg ends 12 yd after the stop (leg_max_yd 26 from 110 yd): the proof covers 12 yd, the next leg at most 12
    mE5, exE5, dvE5, lpE5, sE5, iE5, rtE5 = drvE("e_short", [wa_at(62.0)], over={"leg_max_yd": 26.0})
    lens5 = [sum(mE5.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(w_, w_[1:])) for w_ in exE5.walks]
    ltE5 = logtext(lpE5)
    check("33 E: the leg ends 12 yd after the stop: proven 12 yd (%s), the next leg %.1f yd (at most 12; leg_max_yd "
          "26), steps %s; %s" % ("for the next 12.0 yd" in ltE5, lens5[1] if len(lens5) > 1 else -1,
                                 exE5.befores[:2], sE5),
          len(lens5) >= 3 and abs(lens5[0] - 26.0) < 0.6 and lens5[1] <= 12.0 + 1e-6 and lens5[1] > 10.0 and
          "for the next 12.0 yd" in ltE5 and "the next leg at most 12.0 yd" in ltE5 and
          exE5.befores[1] == ["navset:waterallsegs:0"] and sE5 == "arrived")
    # round 33b: a stall within 1.5 yd of the covered stretch walking the other way does not refuse the pass; one in the
    # direction of travel does; own_covers_segment without heading still counts both
    def drvE_stall(name, hd):
        dd = os.path.join(tmp, "r33_" + name)
        line_ = [(100.0, 100.0), (300.0, 100.0)]
        mm = _t25_map(dd, [line_], seed_passes=[line_], mapid=9935)
        mm.log_stall(70.0, 50.4, hd, "exec:t33b:1", "ground=VERIFIED")
        mm.built = False
        mm.ensure()
        ex = _Fake33(os.path.join(dd, "exec"), 9935, (55.0, 50.0), [wa_at(62.0)])
        c_ = dict(cfg)
        c_.update({"leg_seed_yd": 400.0, "leg_max_yd": 400.0})
        dv = Driver(mm, ex, Log(os.path.join(dd, "drive.log"), echo=False), c_, dd)
        dv.pos = (55.0, 50.0, 0.0)
        st_, _i = dv.go_to((140.0, 50.0), dv.new_budget(), "t33", final_walk=False)
        return mm, dv, st_
    mS1, dvS1, sS1 = drvE_stall("e_stall_back", 180.0)
    mS2, dvS2, sS2 = drvE_stall("e_stall_fwd", 80.0)
    plain_ = (mS1.own_covers_segment(130.0, 100.0, 150.0, 100.0), mS2.own_covers_segment(130.0, 100.0, 150.0, 100.0))
    hd_ = (mS1.own_covers_segment(130.0, 100.0, 150.0, 100.0, heading=0.0),
           mS2.own_covers_segment(130.0, 100.0, 150.0, 100.0, heading=0.0))
    check("33b E: a stall 0.8 yd beside the covered stretch heading 180 deg off the travel: the pass is granted (%s, "
          "%s); heading 80 deg off (within 90): not granted (%s, %s); own_covers_segment without heading False with "
          "either stall (%s), with heading 0: %s" % (sS1, dvS1.stats.get("water_proven_pass"), sS2,
                                        dvS2.stats.get("water_proven_pass"), plain_, hd_),
          sS1 == "arrived" and dvS1.stats.get("water_proven_pass") == 1 and sS2 == "failed" and
          not dvS2.stats.get("water_proven_pass") and dvS2.stats.get("water_known") == 1 and plain_ == (False, False)
          and hd_ == (True, False))
    mE2, exE2, dvE2, lpE2, sE2, iE2, rtE2 = drvE("e_again", [wa_at(62.0), wa_at(63.0)])
    check("33 E: a second waterahead within 3 yd in the same command: the target fails as today (%s: %s), "
          "water_known %s, passed once (%s)" % (sE2, iE2[:60], dvE2.stats.get("water_known"),
                                               dvE2.stats.get("water_proven_pass")),
          sE2 == "failed" and "water_on_known_ground" in iE2 and dvE2.stats.get("water_known") == 1 and
          dvE2.stats.get("water_proven_pass") == 1 and "again within 3.0 yd" in logtext(lpE2))
    mE3, exE3, dvE3, lpE3, sE3, iE3, rtE3 = drvE("e_seed", [wa_at(62.0)], own=False)
    check("33 E: the same on SEED-only ground: fails as today (%s), water_known %s, nothing retracted (%d), one walk "
          "(%d)" % (sE3, dvE3.stats.get("water_known"), len(rtE3), len(exE3.walks)),
          sE3 == "failed" and dvE3.stats.get("water_known") == 1 and not rtE3 and len(exE3.walks) == 1 and
          not dvE3.stats.get("water_proven_pass"))
    mE4, exE4, dvE4, lpE4, sE4, iE4, rtE4 = drvE("e_off", [wa_at(62.0)], over={"water_pass_yd": 0})
    check("33 E: water_pass_yd 0: as today (%s, water_known %s, retracted %d, walks %d)" % (
        sE4, dvE4.stats.get("water_known"), len(rtE4), len(exE4.walks)),
          sE4 == "failed" and dvE4.stats.get("water_known") == 1 and not rtE4 and len(exE4.walks) == 1 and
          not dvE4.stats.get("water_proven_pass") and DEFAULT_CONFIG.get("water_pass_yd") == 40.0)
    exO = LiveExecutor.__new__(LiveExecutor)
    seen_ = []
    exO.walk_before_once = ["navset:waterallsegs:0"]
    exO.dry_run = False
    exO.cfg = {}
    exO.route_ref = lambda p_: p_
    exO._csv_of = lambda d_: None
    exO._step = lambda text, name, to, after=None, before=None: (seen_.append((text, before)), {"result": "ok"})[1]
    LiveExecutor.walk(exO, "r.txt", 10.0, fall_ms=600)
    LiveExecutor.walk(exO, "r.txt", 10.0, fall_ms=600)
    LiveExecutor.walk(exO, "r.txt", 10.0)
    check("33 E: LiveExecutor.walk puts the one-shot steps after navset:fallms before walk2 once, then clears them "
          "(%s)" % ([b_ for (_t, b_) in seen_],),
          [b_ for (_t, b_) in seen_] == [["navset:fallms:600", "navset:waterallsegs:0"], ["navset:fallms:600"], None])
    # ---------------- F: the flight-path rewrite of round 31 (C) only with jump_flight_path_enabled ----------------
    def ptsF(spec):
        return [{"x": x, "y": y, "mode": md, "flags": fl.split() if fl else [], "tol": None} for (x, y, md, fl) in spec]

    def xyF(q):
        return (q["x"], q["y"], q["mode"], [f for f in q["flags"] if f != "slow"])
    R1 = [(65.2219, 65.4058, "run", "narrow"), (65.8577, 64.5722, "run", "narrow"), (66.0290, 64.4068, "run", "jump"),
          (66.0568, 64.3800, "run", ""), (66.2101, 64.3384, "run", "narrow stop"),
          (66.8340, 64.5760, "run", "narrow stop"), (67.0889, 64.4688, "run", "narrow"),
          (67.3000, 64.2784, "run", "narrow")]
    dF = os.path.join(tmp, "r33_f")
    mF = _t31_map(dF, [[(q[0], q[1]) for q in R1]], scale=(17.7, 11.8), mapid=9936)

    def drvF(name, over=None):
        c_ = dict(cfg)
        c_.pop("jump_flight_path_enabled", None)       # the key absent: the default
        c_["jump_unsafe_yd"] = 0.0      # round 38 (JO1): these cases test item F alone
        c_.update(over or {})
        lp_ = os.path.join(dF, "drive_%s.log" % name)
        dv_ = Driver(mF, _Fake16(os.path.join(dF, "exec_" + name), 9936, (65.2219, 65.4058), []), Log(lp_, echo=False),
                     c_, dF)
        dv_.flight_ground_why = lambda a, b: None
        dv_._run_speed = 9.1
        dv_.pos = (65.2219, 65.4058, 0.0)
        return dv_, lp_
    dvF1, lpF1 = drvF("absent")
    oF1, nF1 = dvF1.jump_bend_fix(ptsF(R1), "t33")
    check("33 F: the key absent: the route is the planned one (%s, %d points), note %s, jump_bend_applied %s, "
          "jump_bend_left %s" % ([xyF(q) for q in oF1] == [xyF(q) for q in ptsF(R1)], len(oF1), nF1[:1],
                                 dvF1.stats.get("jump_bend_applied"), dvF1.stats.get("jump_bend_left")),
          [xyF(q) for q in oF1] == [xyF(q) for q in ptsF(R1)] and not any(q.get("flight") for q in oF1) and
          len(nF1) == 1 and "left as planned (the flight-path rewrite is switched off: jump_flight_path_enabled)" in
          nF1[0] and "landing 3.4 yd off the route" in nF1[0] and not dvF1.stats.get("jump_bend_applied") and
          dvF1.stats.get("jump_bend_left") == 1 and DEFAULT_CONFIG.get("jump_flight_path_enabled") is False)
    plF = mF.plan

    def plan_r1(start, goal, **kw):
        P4 = navmap.Plan()
        P4.ok = True
        P4.points = ptsF(R1)
        P4.points[0]["x"], P4.points[0]["y"] = start[0], start[1]
        P4.length = sum(mF.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(P4.points, P4.points[1:]))
        return P4
    mF.plan = plan_r1
    dvF2, lpF2 = drvF("goto")
    sF2, _i = dvF2.go_to((67.3000, 64.2784), dvF2.new_budget(), "t33", final_walk=False)
    mF.plan = plF
    wF2 = dvF2.ex.walks[0] if dvF2.ex.walks else []
    check("33 F: go_to with the key absent: the route file is the planned leg (%d points, %d jumps, flight point %s); "
          "%s" % (len(wF2), sum(1 for q in wF2 if "jump" in q["flags"]), any(q.get("flight") for q in wF2), sF2),
          [(q["x"], q["y"]) for q in wF2] == [(q[0], q[1]) for q in R1] and
          sum(1 for q in wF2 if "jump" in q["flags"]) == 1 and sF2 == "arrived" and
          "switched off: jump_flight_path_enabled" in logtext(lpF2) and "route follows the flight path" not in
          logtext(lpF2))
    dvF3, lpF3 = drvF("slow", {"jump_slow_enabled": True})
    oF3, nF3 = dvF3.jump_bend_fix(ptsF(R1), "t33")
    check("33 F: jump_slow_enabled True, the key absent: the slow flag is still written on 66.0290,64.4068 (%s), the "
          "route otherwise unchanged (%s), note %s" % (
              oF3[2]["flags"], [xyF(q) for q in oF3] == [xyF(q) for q in ptsF(R1)], nF3[:1]),
          "slow" in oF3[2]["flags"] and [xyF(q) for q in oF3] == [xyF(q) for q in ptsF(R1)] and nF3 and
          "taken at walking pace (slow)" in nF3[0] and dvF3.stats.get("slow_jump_written") == 1)
    dvF4, lpF4 = drvF("slowx", {"jump_slow_enabled": True, "jump_slow_exclude": ["66.0291,64.4069"]})
    oF4, nF4 = dvF4.jump_bend_fix(ptsF(R1), "t33")
    check("33 F: a slow jump not possible (jump_slow_exclude), the key absent: left as planned, the note says so (%s), "
          "no slow flag (%s)" % (nF4[:1], oF4[2]["flags"]),
          [xyF(q) for q in oF4] == [xyF(q) for q in ptsF(R1)] and "slow" not in oF4[2]["flags"] and len(nF4) == 1 and
          "not taken at walking pace" in nF4[0] and "left as planned (the flight-path rewrite is switched off" in
          nF4[0] and "the flight path is tried" not in nF4[0])
    dvF5, lpF5 = drvF("on", {"jump_flight_path_enabled": True})
    oF5, nF5 = dvF5.jump_bend_fix(ptsF(R1), "t33")
    check("33 F: jump_flight_path_enabled True: today's rewrite (%s, %d points)" % (nF5[:1], len(oF5)),
          len(oF5) == 7 and oF5[3].get("flight") and nF5 and "route follows the flight path" in nF5[0])
    # the round summary line carries both counters
    dvD1.stats["jump_walkmode_pre"] = 2
    sm_ = dvD1.summary({}, [], dvD1.ex.clock(), time.time())
    lt_ = logtext(os.path.join(tmp, "r33_d_near", "drive.log"))
    check("33 C/D: the round summary line names both counters (%s)" % (
        "walkmode:run sent before a leg with a jump near its start 2; connectors straight to a node of known ground "
        "without a look 1" in lt_), "walkmode:run sent before a leg with a jump near its start 2; connectors straight "
        "to a node of known ground without a look 1" in lt_ and sm_ is not None)
    dvE1.summary({}, [], dvE1.ex.clock(), time.time())
    check("33 E: the round summary line names water-ahead stops walked on (%s)" % (
        "water-ahead stops walked on over the executor's own clean track 1" in logtext(lpE1)),
          "water-ahead stops walked on over the executor's own clean track 1" in logtext(lpE1))


def run_tests_16(check, tmp):
    """Round 16: levels zones (graph, plan, start by continuity, stand points only from proof, driver stalls), portals
    (tp edges, the cut at the portal, the three outcomes of a portal leg, ingest of the jump), `demo` on a synthetic
    hudlog (idempotent), trace exclusions and trace portal candidates (E.1, E.2)."""
    d = os.path.join(tmp, "r16_map")
    m, geo = _t16_map(d)
    gz = m.gzone
    bad = [(i, j, k) for (i, j), k in m.gekind.items() if k in ("j", "xb") and (gz[i] or gz[j])]
    outside_j = [(i, j) for (i, j), k in m.gekind.items() if k == "j" and not gz[i] and not gz[j]]
    check("16: no junction / bridge edge with an end inside the levels zone (%d bad, %d zone nodes); junctions outside "
          "stay (%d)" % (len(bad), sum(1 for q in gz if q), len(outside_j)), not bad and sum(gz) > 100 and outside_j)
    ru_in = [k for (i, j), k in m.gekind.items() if gz[i] and gz[j] and k == "r"]
    check("16: inside the zone no reverse edge is granted by an opposite line (%d 'r' edges)" % len(ru_in), not ru_in)
    lad = m._level_adj()
    side_in = [(i, j) for i in range(len(m.gx)) for (j, _L) in lad[i] if (gz[i] or gz[j]) and
               m.gpoly[i] != m.gpoly[j] and m.gekind.get((i, j)) != "tp" and m.gekind.get((j, i)) != "tp"]
    check("16: no level-test side hop with an end inside the zone (%d)" % len(side_in), not side_in)
    tp = [(i, j) for (i, j), k in m.gekind.items() if k == "tp"]
    check("16: one directed tp edge from the end of the loop line to the start of the room line (%s, reverse %s)" % (
        tp, [(j, i) in m.gekind for (i, j) in tp]), len(tp) == 1 and (tp[0][1], tp[0][0]) not in m.gekind and
        m.gpoly[tp[0][0]] != m.gpoly[tp[0][1]] and m.build_info["graph"]["portals"] == 1)
    start = (80.0, 50.0)
    P = m.plan(start, geo["S"], goal_snap=1.5)
    zn = [q["node"] for q in P.points if q.get("node") is not None and q.get("zone")]
    runs = []
    for a in zn:
        if runs and m.gpoly[a] == m.gpoly[runs[-1][-1]]:
            runs[-1].append(a)
        else:
            runs.append([a])
    inorder = all(all(b - a == 1 for a, b in zip(r_, r_[1:])) for r_ in runs)
    tpk = [k for k, q in enumerate(P.points) if "tp" in q.get("edges", [])]
    check("16: the plan from outside visits the zone nodes in recorded order, one tp edge, ends at S (ok %s, runs %s, "
          "in order %s, tp at %s, end %.2f yd from S, zone flags %s)" % (
              P.ok, [len(r_) for r_ in runs], inorder, tpk,
              m.yd_dist(P.points[-1]["x"], P.points[-1]["y"], *geo["S"]) if P.ok else -1,
              sorted(set(" ".join(q["flags"]) for q in P.points if q.get("zone")))),
          P.ok and len(runs) == 2 and inorder and len(tpk) == 1 and
          m.yd_dist(P.points[-1]["x"], P.points[-1]["y"], *geo["S"]) < 0.1 and
          all("narrow" in q["flags"] and "explore" not in q["flags"] for q in P.points if q.get("zone")))
    lw = [q for q in P.points if q.get("zone") and q["mode"] == "walk"]
    lr = [q for q in P.points if q.get("zone") and q["mode"] == "run"]
    check("16: inside the zone everything runs except the last 4 yd before the stand point (%d walk points, %d run)" % (
        len(lw), len(lr)), lw and lr and all(m.yd_dist(q["x"], q["y"], *geo["S"]) <= navmap.LAST_WALK + 1.1
                                            for q in lw) and
          all(m.yd_dist(q["x"], q["y"], *geo["S"]) > navmap.LAST_WALK - 0.6 for q in lr[-3:]))
    # start on the double loop where the passes overlap (angle 780 = 420 + 360)
    n1 = [i for i in range(len(m.gx)) if m.gpoly[i] == m.gpoly[tp[0][0]]]
    C = geo["C"]

    def loop_node(adeg):
        r = 6.0 - 0.2 * (adeg - 270.0) / 540.0
        px, py = C[0] + r * math.cos(math.radians(adeg)), C[1] + r * math.sin(math.radians(adeg))
        return min(n1, key=lambda i: math.hypot(m.gx[i] - px, m.gy[i] - py))
    k2, k1 = loop_node(780.0), loop_node(420.0)
    sp = m.to_pct(m.gx[k2], m.gy[k2])
    Pu = m.plan(sp, geo["S"], goal_snap=1.5)
    check("16: start on the overlapping loop without continuity -> level_unknown (%s)" % Pu.reason[:90],
          not Pu.ok and Pu.reason.startswith("level_unknown") and getattr(Pu, "level_unknown", False))
    Pc2 = m.plan(sp, geo["S"], goal_snap=1.5, cont=m.cont_of(k2))
    Pc1 = m.plan(sp, geo["S"], goal_snap=1.5, cont=m.cont_of(k1))
    check("16: ... with continuity the second pass goes straight to the portal, the first pass goes round once more "
          "(%.1f yd vs %.1f yd)" % (Pc2.length if Pc2.ok else -1, Pc1.length if Pc1.ok else -1),
          Pc2.ok and Pc1.ok and Pc1.length - Pc2.length > 30.0)
    leg, full = navmap.cut_leg(m, Pc2.points, 8.0, 30.0, 150.0)
    pr = leg[-1].get("portal") or {}
    pushd = m.yd_dist(leg[-2]["x"], leg[-2]["y"], leg[-1]["x"], leg[-1]["y"]) if len(leg) >= 2 else -1
    check("16: the first leg is cut at the portal with the push point %.2f yd further along the heading (full %s, "
          "flags %s, portal %s)" % (pushd, full, leg[-1].get("flags"), sorted(pr.keys())[:6]),
          not full and pr and abs(pushd - navmap.PORTAL_PUSH_YD) < 0.05 and leg[-1]["flags"] == ["narrow"] and
          leg[-1]["mode"] == "run" and m.yd_dist(leg[-2]["x"], leg[-2]["y"], *geo["t0"]) < 0.3 and
          "stop" not in leg[-2].get("flags", []))
    # one stretch clearly nearer, INDOORS decides when the nodes carry it (2.5 yd from the ring along the room line)
    n2 = [i for i in range(len(m.gx)) if m.gpoly[i] == m.gpoly[tp[0][1]]]
    q2 = min(n2, key=lambda i: abs(m.garc[i] - 2.5))
    qp = m.to_pct(m.gx[q2], m.gy[q2])
    Pi1 = m.plan(qp, geo["S"], goal_snap=1.5, indoors=True)
    # round 19 (README to-do 25): with INDOORS=0 the room stretch (its nodes are indoors) is left out before the
    # distances are compared, so the start is the ring (outdoors), not level_unknown as before round 19
    sel0, why0 = m.level_start(*m.to_yd(*qp), indoors=False)
    check("16: a stretch 2.5 yd nearer than the ring is taken when INDOORS matches (%s); with INDOORS=0 it is left out "
          "and the ring (outdoors) is the start (round 19: %s)" % (Pi1.ok, why0[:90]),
          Pi1.ok and sel0 is not None and all(m.gpoly[i] != m.gpoly[q2] for _d, i in sel0) and "left out" in why0)
    # stand points inside the zone: only from proof
    o0 = navmap.stand_options(m, geo["S"], [], None)
    check("16: an NPC listed inside the zone without proof gets no stand point and needs_demo (%d options: %s)" % (
        len(o0), (m.last_needs_demo or "")[:60]), not o0 and "needs_demo" in (m.last_needs_demo or ""))
    md, geod = _t16_map(os.path.join(tmp, "r16_map_demo"), demo_stand=True)
    sp_ = navmap.load_spots(md).get("7716", [])
    o1 = navmap.stand_options(md, geod["S"], sp_, None)
    check("16: ... with a demonstrated stand point it is the only option (%s)" % [o["why"][:50] for o in o1],
          len(o1) == 1 and o1[0]["spot"] and o1[0]["why"].startswith("proven standing spot (demonstrated"))
    near_ring = m.to_pct(C[0] + 21.0 * math.cos(math.radians(200.0)), C[1] + 21.0 * math.sin(math.radians(200.0)))
    o2 = navmap.stand_options(m, near_ring, [], None)
    check("16: never 'the nearest known ground' inside the zone (%d options)" % len(o2), not o2)
    # driver: the three portal outcomes
    cfg = default_config()
    cfg["explore_enabled"] = False

    def drv_at(name, node, script):
        mm, g_ = _t16_map(os.path.join(tmp, "r16_drv_" + name))
        p_ = mm.to_pct(mm.gx[node], mm.gy[node])
        ex = _Fake16(os.path.join(tmp, "r16_exec_" + name), 9916, p_, script)
        dv = Driver(mm, ex, Log(os.path.join(tmp, "r16_drv_" + name, "drive.log"), echo=False), cfg, mm.dir)
        dv.pos = (p_[0], p_[1], 0.0)
        dv._indoors = True
        dv._cont = mm.cont_of(node)
        return mm, g_, ex, dv

    def jump_to(pt, result="offroute"):
        return lambda ex, rt: (result, pt[0], pt[1], {})
    mm, g_, ex, dv = drv_at("pass", k2, [jump_to((geo["t1"][0] + 0.2, geo["t1"][1]))])
    st, info = dv.go_to(geo["S"], dv.new_budget(), "t16", goal_snap=1.5, approach=True)
    legs = navmap.read_tsv(mm.path("legs.tsv"))
    check("16: portal passed (offroute 0.2 yd from its far end) -> no failed edge, no soft count, next legs from the "
          "room line, arrived (%s %s; portals_passed %s, soft %d, stalls rows %d, legs %s)" % (
              st, info[:40], dv.stats.get("portals_passed"), dv.last_budget["soft"] if hasattr(dv, "last_budget") else
              0, len(navmap.read_tsv(mm.path("stalls.tsv"))), [r_["result"] for r_ in legs]),
          st == "arrived" and dv.stats.get("portals_passed") == 1 and not navmap.read_tsv(mm.path("stalls.tsv")) and
          legs and legs[0]["result"] == "portal" and dv.stats.get("soft", 0) == 0 and
          any(q.get("portal") is None and m.yd_dist(q["x"], q["y"], *geo["t1"]) < 3.5 for q in ex.walks[1][:2]))
    for name, pt, want in (("noportal", geo["t0"], "noportal"), ("lost", (30.0, 30.0), "portal_lost"),
                           ("stallshort", geo["t0"], "noportal")):
        mm, g_, ex, dv = drv_at(name, k2, [jump_to(pt, "stall" if name == "stallshort" else "offroute")])
        hs = None
        try:
            dv.go_to(geo["S"], dv.new_budget(), "t16", goal_snap=1.5, approach=True)
        except HardStop as e:
            hs = e
        check("16: portal leg ending at %.2f,%.2f -> hard stop %s (%s), no stall row" % (
            pt[0], pt[1], want, (hs.result if hs else None)), hs is not None and hs.result == want and
            not [r_ for r_ in navmap.read_tsv(mm.path("stalls.tsv")) if "ground=SEED" in r_.get("note", "")])
    # driver: a stall inside the zone -> one back-off and the same line again; the second one -> hard stop
    na = [i for i in n1 if abs(m.gx[i] - 128.0) < 0.6 and abs(m.gy[i] - 100.0) < 0.6][0]

    def stall_at(dx):
        def f(ex, rt):
            p0 = rt["points"][min(3, len(rt["points"]) - 1)]
            return "stall", p0["x"], p0["y"] + dx, {"stall": "%.4f,%.4f,180.0" % (p0["x"], p0["y"] + dx)}
        return f
    mm, g_, ex, dv = drv_at("zstall", na, [stall_at(0.0), stall_at(0.1)])
    nfail0 = len(mm.gfailed)
    hs = None
    try:
        dv.go_to(geo["S"], dv.new_budget(), "t16", goal_snap=1.5, approach=True)
    except HardStop as e:
        hs = e
    srows = navmap.read_tsv(mm.path("stalls.tsv"))
    mm.ensure()
    check("16: stall in the zone -> one back-off, the same line again; second stall -> hard stop levels_stall (%s; "
          "backoffs %d, walks %d, stall notes %s, failed edges %d -> %d)" % (
              hs.result if hs else None, ex.backoffs, len(ex.walks), [r_.get("note") for r_ in srows], nfail0,
              len(mm.gfailed)),
          hs is not None and hs.result == "levels_stall" and ex.backoffs == 1 and len(ex.walks) == 2 and
          all("ground=LEVELS" in r_.get("note", "") for r_ in srows) and len(mm.gfailed) == nfail0)
    # driver: level_unknown start -> hard stop with a text a human understands
    mm, g_, ex, dv = drv_at("unknown", k2, [])
    dv._cont = None
    hs = None
    try:
        dv.go_to(geo["S"], dv.new_budget(), "t16", goal_snap=1.5, approach=True)
    except HardStop as e:
        hs = e
    check("16: start on the overlapping loop without continuity -> hard stop level_unknown, nothing walked (%s, walks "
          "%d)" % (hs.result if hs else None, len(ex.walks)), hs is not None and hs.result == "level_unknown" and
          not ex.walks and "cannot tell which floor" in hs.message)
    # driver: in the room behind the one-way portal nothing recorded leads out -> hard stop levels_noway
    nS = min(n2, key=lambda i: math.hypot(m.gx[i] - 108.0, m.gy[i] - 92.0))
    mm, g_, ex, dv = drv_at("noway", nS, [])
    hs = None
    try:
        dv.go_to((80.0, 50.0), dv.new_budget(), "t16", goal_snap=1.5, final_walk=False)
    except HardStop as e:
        hs = e
    check("16: in the room behind a one-way portal with no recorded way out -> hard stop levels_noway, nothing walked "
          "(%s, walks %d)" % (hs.result if hs else None, len(ex.walks)),
          hs is not None and hs.result == "levels_noway" and not ex.walks)
    # ingest of a portal leg's CSV: the jump starts a new walked segment, no stall / contact rows
    csvp = os.path.join(tmp, "r16_portal_leg.csv")
    lines_ = ["ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms"]
    x_, y_ = 51.0, 52.9
    for k in range(10):
        x_ -= 0.3
        lines_.append("%d,%.4f,%.4f,180.0,7.0,0x4007,0x0,1,0.1,W,50" % (k * 50, x_, y_))
    x_, y_ = geo["t1"]
    for k in range(10, 16):
        x_ += 0.25
        y_ -= 0.25
        lines_.append("%d,%.4f,%.4f,315.0,7.0,0x4007,0x0,2,0.1,W,50" % (k * 50, x_, y_))
    with open(csvp, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(lines_) + "\n")
    mi, _g = _t16_map(os.path.join(tmp, "r16_ingest"))
    navmap.ingest_walk(mi, {"result": "portal"}, csvp, "t16:1")
    segs = sorted(set(r_["seg"] for r_ in navmap.read_tsv(mi.path("walked.tsv"))))
    check("16: ingesting the portal leg: two walked segments split at the jump, no stall / contact / fall rows (%s)" %
          segs, len(segs) == 2 and not navmap.read_tsv(mi.path("stalls.tsv")) and
          not navmap.read_tsv(mi.path("contacts.tsv")) and not navmap.read_tsv(mi.path("falls.tsv")))
    # demo on a synthetic hudlog, twice (idempotent)
    root = os.path.join(tmp, "r16_root")
    import shutil
    if os.path.isdir(root):
        shutil.rmtree(root)
    os.makedirs(os.path.join(root, "trace"))
    hp = os.path.join(tmp, "r16_demo.csv")
    _t16_demo_csv(hp)
    s1 = navmap.demo_import(hp, "t16", out=lambda *a: None, navroot=root)
    files1 = dict((fn, open(os.path.join(dp, fn), encoding="utf-8").read().count("\n"))
                  for dp, _dn, fns in os.walk(root) for fn in fns)
    trail1 = open(os.path.join(root, "trace", "trail_demo_t16.tsv"), encoding="utf-8").read()
    s2 = navmap.demo_import(hp, "t16", out=lambda *a: None, navroot=root)
    files2 = dict((fn, open(os.path.join(dp, fn), encoding="utf-8").read().count("\n"))
                  for dp, _dn, fns in os.walk(root) for fn in fns)
    a = s1["maps"].get("9917", {})
    b = s1["maps"].get("9918", {})
    check("16: demo: teleport %d, falling blip -> %s, carried %d, failed rows %d, stand point %s, map 9918 kept %d, "
          "breaks %s" % (len(a.get("teleports", [])), a.get("stepdowns"), len(a.get("carried_stretches", [])),
                         s1["failed_rows"], a.get("stand_points"), b.get("kept", 0), a.get("breaks")),
          len(a.get("teleports", [])) == 1 and a.get("stepdowns") == {"step": 1} and
          len(a.get("carried_stretches", [])) == 1 and s1["failed_rows"] == 10 and
          len(a.get("stand_points", [])) == 1 and "npc 4242" in a["stand_points"][0] and b.get("kept", 0) >= 5 and
          a.get("breaks", {}).get("portal") == 1)
    sc = navmap.read_tsv(os.path.join(root, "scales.tsv"))
    check("16: demo: the fitted scales of maps missing in scales.tsv are appended (%s)" % [
        (r_["map"], r_["sx"], r_["sy"]) for r_ in sc], sorted((r_["map"], r_["sx"], r_["sy"]) for r_ in sc) == [
        ("9917", "10.000", "8.000"), ("9918", "20.000", "15.000")])
    check("16: demo twice with the same tag: the same files and row counts (%s)" % sorted(files2.items()),
          files1 == files2 and trail1 == open(os.path.join(root, "trace", "trail_demo_t16.tsv"),
                                              encoding="utf-8").read() and s2["written"]["stepdowns"] == {} and
          s2["written"]["stands"] == {} and s2["written"]["portals"].get("9917", 0) == 0)
    md9 = navmap.NavMap(9917, mapdir=os.path.join(root, "9917"), scale=(10.0, 8.0))
    st9 = navmap.seed_import(md9, quiet=True, tracedir=os.path.join(root, "trace"))
    srows9 = navmap.read_tsv(md9.path("seed.tsv"))
    tr9 = [r_ for r_ in navmap.read_tsv(os.path.join(root, "trace", "trail_demo_t16.tsv")) if r_["mapId"] == "9917"
           and r_["x"]]
    check("16: seed takes the demo trail: every kept row of the map (%d of %d), breaks %d, `in` column filled (%s)" % (
        st9["kept"], len(tr9), st9["segment_breaks"]["demo"], sorted(set(r_.get("in") for r_ in srows9))),
        st9["kept"] == len(tr9) and st9["segment_breaks"]["demo"] >= 2 and
        set(r_.get("in") for r_ in srows9) == {"0"} and len(set(r_["seg"] for r_ in srows9)) >= 3)
    # round 16b: IN_COMBAT rows (speed unreadable: 0, MOVING clear) while the position advances are walked, not carried
    root_b = os.path.join(tmp, "r16b_root")
    if os.path.isdir(root_b):
        shutil.rmtree(root_b)
    os.makedirs(os.path.join(root_b, "trace"))
    hb = os.path.join(tmp, "r16b_combat.csv")
    hdr = "ms,ok,counter,x,y,heading,speed,flags1,flags2,mapid,health,target,npc,soft,itype,errtype,errcount," \
          "worlda,worldb,worldz,fps,cap_ms"
    lines_b = [hdr]
    xb, yb = 20.0, 30.0
    for k in range(200):
        combat = 60 <= k < 160          # 5 s in combat: 0x20017, speed 0, still running 7 yd/s
        xb += 0.035
        yb += 0.01
        lines_b.append("%d,1,1,%.4f,%.4f,0.0,%.3f,0x%X,0x0,9919,0,0,0,0,0,0,0,%.3f,%.3f,0.0,60,30" % (
            k * 50, xb, yb, 0.0 if combat else 7.0, 0x20017 if combat else 0x24007, 500.0 - yb * 8.0,
            1000.0 - xb * 10.0))
    with open(hb, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(lines_b) + "\n")
    sb = navmap.demo_import(hb, "t16b", out=lambda *a: None, navroot=root_b)
    mb = sb["maps"]["9919"]
    trb = [r_ for r_ in navmap.read_tsv(os.path.join(root_b, "trace", "trail_demo_t16b.tsv"))]
    check("16b: a walked stretch with IN_COMBAT, speed 0 and MOVING clear is kept, not carried (combat rows %d, carried "
          "%d, dropped %s, breaks %s, trail rows %d, break rows %d)" % (
              sb.get("combat_rows", 0), len(mb["carried_stretches"]), mb["dropped"], mb["breaks"], len(trb),
              sum(1 for r_ in trb if not r_["x"])),
          sb.get("combat_rows") == 100 and not mb["carried_stretches"] and mb["dropped"]["carried"] == 0 and
          not mb["breaks"] and not any(not r_["x"] for r_ in trb) and len(trb) >= 45)
    # round 16b: demo --force rewrites this tag's rows of the append-only files, everything else byte-for-byte
    other_line = "9\t1.0000\t2.0000\t0.0\t0\tdemo:other\n"
    with open(os.path.join(root, "9917", "demo_stands.tsv"), "a", encoding="utf-8", newline="\n") as f:
        f.write(other_line)
    sd0 = open(os.path.join(root, "9917", "stepdown.tsv"), "rb").read()
    st0 = open(os.path.join(root, "9917", "demo_stands.tsv"), "rb").read()
    navmap.demo_import(hp, "t16", out=lambda *a: None, navroot=root)          # no --force: nothing changes
    same = open(os.path.join(root, "9917", "demo_stands.tsv"), "rb").read() == st0 and \
        open(os.path.join(root, "9917", "stepdown.tsv"), "rb").read() == sd0
    hp2 = os.path.join(tmp, "r16_demo_nostop.csv")
    _t16_demo_csv(hp2, with_stop=False)
    s3 = navmap.demo_import(hp2, "t16", out=lambda *a: None, navroot=root, force=True)
    st1 = navmap.read_tsv(os.path.join(root, "9917", "demo_stands.tsv"))
    sd1 = navmap.read_tsv(os.path.join(root, "9917", "stepdown.tsv"))
    raw1 = open(os.path.join(root, "9917", "demo_stands.tsv"), encoding="utf-8").read()
    check("16b: without --force a re-import changes nothing (%s); with --force the tag's rows are removed and written "
          "again (removed %s; stands now %s; step-downs of the tag %d), the other demo's row is kept as it was" % (
              same, s3["written"]["removed"], [(r_["npc_id"], r_["src"]) for r_ in st1],
              sum(1 for r_ in sd1 if r_["src"] == "demo:t16")),
          same and s3["written"]["removed"].get("9917/demo_stands.tsv") == 1 and
          not any(r_["src"] == "demo:t16" for r_ in st1) and raw1.endswith(other_line) and
          sum(1 for r_ in sd1 if r_["src"] == "demo:t16") == 1 and
          s3["written"]["removed"].get("9917/stepdown.tsv") == 1)
    # E.1: exclusion by tag prefix; extract filters
    with open(os.path.join(root, "trace", "exclude.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("tag_or_prefix\treason\ndemo_t1\tprogram-driven test session\n")
    st9b = navmap.seed_import(md9, quiet=True, tracedir=os.path.join(root, "trace"))
    check("16: E.1 exclude.tsv: the matching trail is skipped and counted (%s, kept %d)" % (
        st9b["sessions_excluded"], st9b["kept"]), st9b["sessions_excluded"] and st9b["kept"] == 0)
    excl = [("char2_2026-11-14", "driven by the program")]
    tags = [os.path.basename(f_)[6:-4] for f_ in sorted(glob.glob(os.path.join(navmap.TRACEDIR, "trail_char*.tsv")))]
    since = navmap.parse_since("2026-11-13 12:00")
    picked = [t_ for t_ in tags if navmap.extract_pick(t_, t_.split("_", 1)[-1], since, None, excl) is None]
    only = [t_ for t_ in tags if navmap.extract_pick(t_, t_.split("_", 1)[-1], None, "char1", excl) is None]
    bad_since = False
    try:
        navmap.parse_since("13.11.2026")
    except ValueError:
        bad_since = True
    check("16: E.1 extract filters on the trace tags here: --since 2026-11-13 12:00 -> %s; --only char1 -> %d of %d; "
          "excluded char2_2026-11-14 never picked; a bad date is refused (%s)" % (picked, len(only), len(tags),
                                                                                 bad_since),
          tags and all(navmap.session_start(t_) >= since for t_ in picked) and
          not any(t_.startswith("char2_2026-11-14") for t_ in picked) and
          all("char1" in t_ for t_ in only) and bad_since)
    # E.2: a trace step of 8 yd in 0.2 s -> portal candidate (idempotent), the tp edge or an unmatched note
    rows_ = []
    t_ = 100.0
    x_ = 20.0
    for k in range(30):
        t_ += 0.2
        x_ += 0.14
        rows_.append({"t": "%.3f" % t_, "mapId": "9917", "x": "%.2f" % x_, "y": "60.00", "zone": "", "subzone": ""})
    t_ += 0.2
    x_ += 0.8
    for k in range(30):
        rows_.append({"t": "%.3f" % t_, "mapId": "9917", "x": "%.2f" % x_, "y": "60.00", "zone": "", "subzone": ""})
        t_ += 0.2
        x_ += 0.14
    navmap.write_tsv(os.path.join(root, "trace", "trail_char9_2026-11-16_10-00-00.tsv"), navmap.TRAIL_HDR, rows_)
    st_e2 = navmap.seed_import(md9, quiet=True, tracedir=os.path.join(root, "trace"))
    st_e2b = navmap.seed_import(md9, quiet=True, tracedir=os.path.join(root, "trace"))
    prow = [r_ for r_ in navmap.read_tsv(md9.path("portals.tsv")) if r_["src"].startswith("seed:")]
    md9.built = False
    md9.ensure()
    g9 = md9.build_info["graph"]
    check("16: E.2 trace portal candidate reported and written once (%s; rows %d, second run wrote %s); graph: "
          "portals %d, unmatched %s" % (st_e2["trace_portals"], len(prow), st_e2b.get("trace_portals_written"),
                                        g9["portals"], g9["portals_unmatched"]),
          len(st_e2["trace_portals"]) == 1 and len(prow) == 1 and not st_e2b.get("trace_portals_written") and
          "trace" in prow[0]["note"] and (g9["portals"] + len(g9["portals_unmatched"])) >= 2)


def _t17_hudlog(path, rows_spec):
    """A synthetic hudlog from (n, dx, dy, f1, f2, speed, heading, target, npc) blocks on map 9931 (scale 10 x 8)."""
    hdr = "ms,ok,counter,x,y,heading,speed,flags1,flags2,mapid,health,target,npc,soft,itype,errtype,errcount," \
          "worlda,worldb,worldz,fps,cap_ms"
    out = [hdr]
    ms, x, y = 0, 20.0, 30.0
    for (n, dx, dy, f1, f2, speed, hd, tgt, npc) in rows_spec:
        for k in range(n):
            x += dx
            y += dy
            out.append("%d,1,1,%.4f,%.4f,%.2f,%.3f,0x%X,0x%X,9931,0,%s,%s,0,0,0,0,%.3f,%.3f,0.0,60,30" % (
                ms, x, y, hd, speed, f1, f2, tgt, npc, 500.0 - y * 8.0, 1000.0 - x * 10.0))
            ms += 50
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(out) + "\n")


def run_tests_17(check, tmp):
    """Round 17: demonstrated stand points (window rows at the first window row, no rows for hostile / dead targets,
    the choice per NPC and demonstration, weak window=0 proof in a levels zone), no portal next to ON_TAXI / FLYING,
    hand-written same-floor joins (joins.tsv) inside a levels zone, hops on level ground (stepdown_hops.tsv),
    the Zephras Isle scale of servicenpc.py."""
    import shutil
    # --- A.1 import: window row at the first window row (position, heading); hostile / dead targets give no row
    root = os.path.join(tmp, "r17_root")
    if os.path.isdir(root):
        shutil.rmtree(root)
    os.makedirs(os.path.join(root, "trace"))
    hp = os.path.join(tmp, "r17_demo.csv")
    run = (20, 0.035, 0.01, 0x4007, 0x0, 7.0, 90.0, "0", "0")
    _t17_hudlog(hp, [
        (40, 0.035, 0.01, 0x4007, 0x0, 7.0, 90.0, "0", "0"),
        (20, 0.0, 0.0, 0x0007, 0x1, 0.0, 300.0, "501", "0"),         # stop: target 501, no window yet
        (30, 0.0, 0.0, 0x0007, 0x29, 0.0, 345.5, "501", "501"),      # window of 501 opens at heading 345.5
        (10, 0.0, 0.0, 0x0007, 0x1, 0.0, 118.0, "501", "0"),         # turning to leave
        run,
        (60, 0.0, 0.0, 0x0007, 0x3, 0.0, 10.0, "602", "0"),          # 3 s with a hostile target
        run,
        (60, 0.0, 0.0, 0x0007, 0x5, 0.0, 10.0, "603", "0"),          # 3 s with a dead target
        run,
        (40, 0.0, 0.0, 0x0007, 0x1, 0.0, 200.0, "604", "0"),         # 3 s with a friendly target, no window
        (20, 0.0, 0.0, 0x0007, 0x1, 0.0, 90.0, "604", "0"),
        (10, 0.035, 0.0, 0x4007, 0x0, 7.0, 90.0, "0", "0"),
        (20, 0.15, 0.0, 0x5807, 0x0, 30.0, 90.0, "0", "0"),          # on a gryphon (ON_TAXI, MOUNTED)
        (1, 0.8, 0.0, 0x20007, 0x0, 0.0, 90.0, "0", "0"),            # landing: 8 yd in 0.05 s
        (30, 0.0, 0.0, 0x20007, 0x0, 0.0, 90.0, "0", "0"),
        (20, 0.035, 0.0, 0x4007, 0x0, 7.0, 90.0, "0", "0")])
    s1 = navmap.demo_import(hp, "t17", out=lambda *a: None, navroot=root)
    st1 = navmap.read_tsv(os.path.join(root, "9931", "demo_stands.tsv"))
    got = [(r_["npc_id"], r_["window"], r_["heading"]) for r_ in st1]
    a9 = s1["maps"]["9931"]
    check("17: demo: window row of 501 at the first window row (heading 345.5, not the leave heading 118); the "
          "friendly stop gives window=0 with the arrival heading 200; hostile 602 / dead 603 give no row (%s, skipped "
          "%s)" % (got, s1.get("stops_skipped")),
          got == [("501", "1", "345.5"), ("604", "0", "200.0")] and
          s1.get("stops_skipped", {}).get("hostile_or_dead") == 2)
    pt1 = navmap.read_tsv(os.path.join(root, "9931", "portals.tsv"))
    check("17: a position step right after ON_TAXI rows is no portal, it stays a trail break (portals %d, teleports %d, "
          "not portals %s)" % (len(pt1), len(a9["teleports"]), a9.get("jumps_not_portals")),
          not pt1 and not a9["teleports"] and any("taxi/flying within 1 s=1" in q for q in
                                                    a9.get("jumps_not_portals", [])) and
          a9.get("breaks", {}).get("portal") == 1)
    # --- A.2 choice per NPC and demonstration (listed positions from targets.tsv)
    d2 = os.path.join(tmp, "r17_choice")
    if os.path.isdir(d2):
        shutil.rmtree(d2)
    m2 = navmap.NavMap(9932, mapdir=d2, scale=(2.0, 2.0))
    navmap.write_tsv(m2.path("targets.tsv"), TARGET_COLS, [
        {"npc_id": nid, "positions": pos} for nid, pos in (("701", "50,50"), ("702", "50,60"), ("703", "50,70"),
                                                            ("704", "50,80"), ("705", "50,90"))])
    navmap.write_tsv(m2.path("demo_stands.tsv"), navmap.DEMO_STAND_HDR, [
        ["705", "51.0000", "90.0000", "10.0", "1", "demo:b"],
        ["701", "51.0000", "50.0000", "10.0", "1", "demo:a"],
        ["701", "95.0000", "50.0000", "10.0", "0", "demo:a"],       # 90 yd off, later: hides nothing
        ["702", "50.5000", "60.0000", "10.0", "0", "demo:a"],
        ["702", "70.0000", "60.0000", "", "0", "demo:a"],           # 40 yd off, later, old row without heading
        ["703", "54.0000", "70.0000", "10.0", "0", "demo:a"],       # window=0 at 8 yd: not chosen
        ["704", "60.0000", "80.0000", "10.0", "1", "demo:a"],       # window=1 at 20 yd: never chosen
        ["705", "50.5000", "90.0000", "10.0", "0", "demo:a"],
        ["706", "30.0000", "30.0000", "10.0", "0", "demo:c"],       # not listed: checked by stand_options
        ["706", "60.0000", "30.0000", "10.0", "0", "demo:c"]])
    ds = navmap.load_demo_stands(m2)
    summ = dict((k, [(s_["x"], s_["window"], s_["demo"]) for s_ in v]) for k, v in ds.items())
    check("17: choice: 701 keeps its window row (a later far window=0 row hides nothing); 702 the near window=0 row "
          "(weak); 703 (window=0 at 8 yd) and 704 (window=1 at 20 yd) none; 705 the window demonstration first (%s)" %
          sorted(summ.items()),
          summ.get("701") == [(51.0, True, "demo:a")] and summ.get("702") == [(50.5, False, "demo:a")] and
          "703" not in summ and "704" not in summ and
          summ.get("705") == [(51.0, True, "demo:b"), (50.5, False, "demo:a")] and
          ds["702"][0]["weak"] and not ds["701"][0]["weak"])
    m2.ensure()
    o706 = navmap.demo_for_alt(m2, ds.get("706", []), (30.5, 30.0))
    check("17: an NPC without a listed position: every window=0 row is kept and the one within 5 yd of the position "
          "planned for is used, the later far one hides nothing (%s)" % [(s_["x"], s_["y"]) for s_ in o706],
          [(s_["x"], s_["y"]) for s_ in o706] == [(30.0, 30.0)])
    # --- A.3 a weak (window=0) stand point inside a levels zone stays proof, reported as weak
    md, geod = _t16_map(os.path.join(tmp, "r17_map_demo"), demo_stand=True)
    o1 = navmap.stand_options(md, geod["S"], navmap.load_spots(md).get("7716", []), None)
    lines_ = navmap.demo_stand_lines(md)
    check("17: a window=0 stand point inside a levels zone is still the option, marked weak (%s); status names it "
          "(%s)" % ([o_["why"][:90] for o_ in o1], lines_[1:2]),
          len(o1) == 1 and o1[0].get("weak") and "weak" in o1[0]["why"] and
          o1[0]["why"].startswith("proven standing spot (demonstrated") and
          any("weak stand npc 7716" in q and "levels zone" in q for q in lines_))
    # --- C joins: way-in line ends at S, a way-out line starts 0.8 yd from it (both in the levels zone)
    dc = os.path.join(tmp, "r17_joins")
    mc, geoc = _t16_map(dc)
    rows_ = navmap.read_tsv(mc.path("seed.tsv"))
    t_ = 5000.0
    for k in range(32):
        t_ += 0.15
        rows_.append({"seg": "seed:t17:9", "t": "%.3f" % t_, "x": "%.4f" % ((108.8 + k) / 2.0), "y": "46.0000",
                      "session": "t17", "in": "1"})
    navmap.write_tsv(mc.path("seed.tsv"), ["seg", "t", "x", "y", "session", "in"], rows_)
    mc.built = False
    mc.ensure()
    out_pt = ((108.8 + 31) / 2.0, 46.0)
    Pb = mc.plan(geoc["S"], out_pt, goal_snap=1.5)
    Pin_b = mc.plan((80.0, 50.0), geoc["S"], goal_snap=1.5)
    navmap.write_tsv(mc.path("joins.tsv"), ["x0", "y0", "x1", "y1", "note"], [
        ["54.0000", "46.0000", "54.4000", "46.0000", "test: end of the way in, start of the way out"],
        ["10.0000", "10.0000", "54.0000", "46.0000", "test: matches no node at the first end"]])
    mc.built = False
    mc.ensure()
    gc = mc.build_info["graph"]
    jn = [(i, j) for (i, j), k in mc.gekind.items() if k == "jn"]
    Pa = mc.plan(geoc["S"], out_pt, goal_snap=1.5)
    Pin_a = mc.plan((80.0, 50.0), geoc["S"], goal_snap=1.5)
    check("17: joins.tsv: one join both ways inside the levels zone, the other row listed unmatched (%d jn edges, joins "
          "%s, unmatched %s)" % (len(jn), gc.get("joins"), gc.get("joins_unmatched")),
          len(jn) == 2 and gc.get("joins") == 1 and len(gc.get("joins_unmatched", [])) == 1 and
          "first end" in gc["joins_unmatched"][0])
    check("17: from the stand point out: without the join level_unknown (%s), with it planned across the join (%s, "
          "%.1f yd)" % (Pb.reason[:50], Pa.ok, Pa.length if Pa.ok else -1),
          not Pb.ok and Pb.reason.startswith("level_unknown") and Pa.ok and
          any("jn" in (q.get("edges") or []) for q in Pa.points))
    check("17: the route into the stand point is unchanged by the join (%d / %d points)" % (
        len(Pin_b.points), len(Pin_a.points)),
        Pin_b.ok and Pin_a.ok and [(round(q["x"], 4), round(q["y"], 4)) for q in Pin_b.points] ==
        [(round(q["x"], 4), round(q["y"], 4)) for q in Pin_a.points])
    # --- D hops: a drop on a line walked one way is one-way; a clean flagged pass over it opens it (seed)
    rd = os.path.join(tmp, "r17_hops")
    if os.path.isdir(rd):
        shutil.rmtree(rd)
    os.makedirs(os.path.join(rd, "trace"))
    os.makedirs(os.path.join(rd, "9933"))
    mh = navmap.NavMap(9933, mapdir=os.path.join(rd, "9933"), scale=(2.0, 2.0))
    navmap.write_tsv(mh.path("nogo.tsv"), ["kind", "coords", "reason"], [["levels", "10 80 5", "test floors"]])

    def trail(name, y, falling):
        tr = []
        tt = 100.0
        for k in range(61):
            x = 10.0 + 0.5 * k
            tt += 0.15
            fl = 0x4207 if (falling and 25.0 <= x <= 27.0) else 0x4007
            tr.append({"t": "%.3f" % tt, "mapId": "9933", "x": "%.4f" % x, "y": "%.4f" % y, "zone": "", "subzone": "",
                       "fl": "0x%X" % fl})
        navmap.write_tsv(os.path.join(rd, "trace", "trail_demo_%s.tsv" % name), navmap.DEMO_TRAIL_HDR, tr)
    trail("h1", 50.0, True)
    navmap.write_tsv(mh.path("stepdown.tsv"), navmap.STEPDOWN_HDR, [
        ["1.0", "24.7500", "50.0000", "27.2500", "50.0000", "600", "90.0", "demo:h1", "drop", "600"]])
    sh1 = navmap.seed_import(mh, quiet=True, tracedir=os.path.join(rd, "trace"))
    mh.built = False
    mh.ensure()
    ow1 = mh.build_info["graph"]["oneway_edges"]
    Pw1 = mh.plan((39.0, 50.0), (11.0, 50.0))
    trail("h2", 50.15, False)
    sh2 = navmap.seed_import(mh, quiet=True, tracedir=os.path.join(rd, "trace"))
    hb1 = open(mh.path("stepdown_hops.tsv"), "rb").read()
    navmap.seed_import(mh, quiet=True, tracedir=os.path.join(rd, "trace"))
    hb2 = open(mh.path("stepdown_hops.tsv"), "rb").read()
    hr = navmap.read_tsv(mh.path("stepdown_hops.tsv"))
    mh.built = False
    mh.ensure()
    ow2 = mh.build_info["graph"]["oneway_edges"]
    Pw2 = mh.plan((39.0, 50.0), (11.0, 50.0))
    check("17: hop evidence: the pass that made the drop proves nothing (hops %d, one-way edges %d, back: %s); a clean "
          "flagged pass 0.3 yd beside it opens it (hops %d, %s, one-way edges %d, back: %s, %.0f yd); a second seed "
          "writes the same file (%s)" % (
              sh1["hops"]["hops"], ow1, Pw1.reason[:30] or "ok", sh2["hops"]["hops"],
              [(r_["evidence"], r_["src"], r_["air_ms"], r_["lat_yd"], r_["dir"], r_["pass_src"], r_["pass_t"]) for r_ in hr], ow2, Pw2.ok, Pw2.length if Pw2.ok else -1, hb1 == hb2),
          sh1["hops"]["hops"] == 0 and ow1 > 0 and not Pw1.ok and sh2["hops"]["hops"] == 1 and
          [(r_["evidence"], r_["air_ms"], r_["lat_yd"], r_["dir"], r_["pass_src"], r_["pass_t"]) for r_ in hr] ==
          [("pass", "600", "0.30", "down", "demo:h2", "104.500")] and ow2 == 0 and Pw2.ok and hb1 == hb2 and
          mh.build_info["graph"]["stepdown_hops"] == 1)
    # round 17b: the clean pass must go over the same strip (0.5 yd), over the whole chord; exec rows never change
    sd17 = [{"x0": "24.7500", "y0": "50.0000", "x1": "27.2500", "y1": "50.0000", "ms": "600", "longest_ms": "600",
             "src": "demo:h1", "kind": "drop"}]

    def ypass(y_yd, x_from, x_to):
        return [[(float(x_), y_yd, False, "demo_p", 200.0 + 0.15 * k)
                 for k, x_ in enumerate(range(int(x_from), int(x_to) + 1))]]
    r_on, s_on = navmap.find_hops(mh, ypass(100.3, 40, 64), sd17)
    r_off, s_off = navmap.find_hops(mh, ypass(100.8, 40, 64), sd17)
    r_half, s_half = navmap.find_hops(mh, ypass(100.0, 40, 52), sd17)
    sd_ex = [dict(sd17[0], src="exec:20261115003534:9")]
    r_ex, s_ex = navmap.find_hops(mh, ypass(100.0, 40, 64), sd_ex)
    check("17b: a clean pass 0.3 yd beside the chord counts (%s); 0.8 yd beside it does not (hops %d, rejected %s); "
          "one that covers only half the chord does not (hops %d); an exec: drop is never reclassified (hops %d, "
          "not demo %d)" % ([(q[5], q[7], q[8]) for q in r_on], len(r_off), s_off["rejected_lat_bins"], len(r_half),
                            len(r_ex), s_ex["drops_not_demo"]),
          [(q[5], q[7], q[8]) for q in r_on] == [("pass", "0.30", "down")] and not r_off and
          s_off["rejected_lat_bins"] == {"0.75": 1} and not r_half and not r_ex and s_ex["drops_not_demo"] == 1 and
          s_ex["drops_judged"] == 0)
    # (ii) opposite hops with level-hop airtime; one in the band alone stays; a pass in a levels zone is not used
    sdx = [{"x0": "60.0000", "y0": "60.0000", "x1": "62.8000", "y1": "60.0000", "ms": "800", "longest_ms": "800",
            "src": "demo:x", "kind": "drop"},
           {"x0": "62.6000", "y0": "60.2000", "x1": "59.9000", "y1": "60.2000", "ms": "850", "longest_ms": "850",
            "src": "demo:y", "kind": "drop"},
           {"x0": "70.0000", "y0": "60.0000", "x1": "72.8000", "y1": "60.0000", "ms": "800", "longest_ms": "800",
            "src": "demo:x", "kind": "drop"},
           {"x0": "80.0000", "y0": "60.0000", "x1": "77.2000", "y1": "60.0000", "ms": "650", "longest_ms": "650",
            "src": "demo:y", "kind": "drop"},
           {"x0": "79.9000", "y0": "60.1000", "x1": "82.7000", "y1": "60.1000", "ms": "800", "longest_ms": "800",
            "src": "demo:x", "kind": "drop"},
           {"x0": "9.5000", "y0": "80.0000", "x1": "10.5000", "y1": "80.0000", "ms": "500", "longest_ms": "500",
            "src": "demo:x", "kind": "drop"}]
    clean_in_zone = [[(2.0 * (9.0 + 0.25 * k), 160.0, False, "z", float(k)) for k in range(12)]]
    hrows, hst = navmap.find_hops(mh, clean_in_zone, sdx)
    check("17: hops both ways with level-hop airtime open each other; a hop in the band without a partner, and one "
          "whose opposite hop is outside the band, stay; a drop inside a levels zone is not judged (%s, %s)" % (
              [(q[0], q[5]) for q in hrows], hst),
          sorted((q[0], q[5]) for q in hrows) == [("60.0000", "both_ways"), ("62.6000", "both_ways")] and
          hst["drops_judged"] == 5 and hst["drops_in_hop_band"] == 4 and
          hst["drops_in_hop_band_without_evidence"] == 2)
    # --- F servicenpc: Zephras Isle measured scale
    import servicenpc
    check("17: servicenpc.py: map 2521 yards per y unit 37.083 (measured; x unit = 1.5 y units: %s)" % (
        servicenpc.MAP_SCALE_YD.get(2521), ), servicenpc.MAP_SCALE_YD.get(2521) == 37.083 and servicenpc.XW == 1.5)


def _t18_map(d, passes, water=None, mapid=9918, segname="t18"):
    """Round 18 synthetic map (scale 2 yd per map unit, yards = 2 x map percent). passes: list of polylines in yards
    [(x, y), ...], each one recorded seed pass (its own seg, 1 sample per yard every 0.15 s). water: [(x, y)] yards of
    minimap water cells seen from close up (mmwater.tsv)."""
    os.makedirs(d, exist_ok=True)
    for fn in os.listdir(d):
        if os.path.isfile(os.path.join(d, fn)):
            open(os.path.join(d, fn), "w").close()
    m = navmap.NavMap(mapid, mapdir=d, scale=(2.0, 2.0))
    rows = []
    t = 1000.0
    for seg, pl in enumerate(passes):
        t += 10.0
        for k in range(1, len(pl)):
            (ax, ay), (bx, by) = pl[k - 1], pl[k]
            n = max(1, int(round(math.hypot(bx - ax, by - ay))))
            for j in range(0 if k == 1 else 1, n + 1):
                t += 0.15
                x, y = ax + (bx - ax) * j / float(n), ay + (by - ay) * j / float(n)
                rows.append(["seed:%s:%d" % (segname, seg), "%.3f" % t, "%.4f" % (x / 2.0), "%.4f" % (y / 2.0),
                             "t18", "0"])
    navmap.write_tsv(m.path("seed.tsv"), ["seg", "t", "x", "y", "session", "in"], rows)
    if water:
        navmap.write_tsv(m.path("mmwater.tsv"), ["t", "x", "y", "seen_yd", "src"],
                         [["1000.000", "%.4f" % (x / 2.0), "%.4f" % (y / 2.0), "4.0", "exec:t18:0:out"]
                          for (x, y) in water])
    m.built = False
    m.ensure()
    return m


def _t18_csv(path, pts_yd, falling_rows=()):
    """A walk2 CSV along pts_yd (yards, scale 2), one row per 0.35 yd every 50 ms; rows whose index is in falling_rows
    carry FALLING."""
    out = ["ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms"]
    ms = 0
    k = 0
    for (a, b) in zip(pts_yd, pts_yd[1:]):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        hd = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360.0
        n = max(1, int(L / 0.35))
        for j in range(n):
            x, y = a[0] + (b[0] - a[0]) * j / float(n), a[1] + (b[1] - a[1]) * j / float(n)
            f1 = 0x20207 if k in falling_rows else 0x20007
            out.append("%d,%.4f,%.4f,%.1f,7.00,0x%X,0x0,1,0.00,W,40" % (ms, x / 2.0, y / 2.0, hd, f1))
            ms += 50
            k += 1
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(out) + "\n")


def _t18_same_path(m, a_pts, b_pts, tol=0.05):
    """'same' when two routes run along the same line (every point of each within tol yd of the other polyline, the
    same end points) and every 0.5 yd of the way lies on segments with the same mode and flags; else what differs."""
    def poly(pts):
        return [m.to_yd(q["x"], q["y"]) for q in pts]
    A, B = poly(a_pts), poly(b_pts)
    if len(A) < 2 or len(B) < 2:
        return "too short"
    for P_, Q_ in ((A, B), (B, A)):
        for p in P_:
            if min(navmap.dist_pt_seg(p[0], p[1], q0[0], q0[1], q1[0], q1[1]) for q0, q1 in zip(Q_, Q_[1:])) > tol:
                return "point %.2f,%.2f off the other route" % p
    if math.hypot(A[0][0] - B[0][0], A[0][1] - B[0][1]) > tol or math.hypot(A[-1][0] - B[-1][0],
                                                                            A[-1][1] - B[-1][1]) > tol:
        return "ends differ"

    def seg_at(P_, pts, s):
        acc = 0.0
        for k in range(1, len(P_)):
            L = math.hypot(P_[k][0] - P_[k - 1][0], P_[k][1] - P_[k - 1][1])
            if acc + L >= s - 1e-9:
                return pts[k]["mode"], tuple(sorted(pts[k]["flags"]))
            acc += L
        return pts[-1]["mode"], tuple(sorted(pts[-1]["flags"]))
    LA = sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(A, A[1:]))
    s = 0.25
    while s < LA:
        if seg_at(A, a_pts, s) != seg_at(B, b_pts, s):
            return "mode / flags differ %.1f yd along" % s
        s += 0.5
    return "same"


def run_tests_18(check, tmp):
    """Round 18: recorded lines under an arch (two-way lines without the edge test on their first walk; an edgeahead on
    a recorded line ends the trip, closes nothing, writes no E cells on the line); the next leg from the kept plan (no
    rebuild between clean legs; the replay timing on stored legs of 2026-11-16); the executor round 16 fields (combat
    stalls, mmshot, hoverpark / keyprobe_combat in the report); the island fallback scale."""
    import navsim
    cfg = default_config()
    cfg["explore_enabled"] = False
    # (A1) a recorded line walked both ways, water 3.5 yd beside it (first pass over seed ground near water)
    line_e = [(100.0 + k, 100.0) for k in range(61)]
    line_w = [(160.0 - k, 100.6) for k in range(61)]
    wat = [(100.0 + k, 103.5) for k in range(61)]
    d2 = os.path.join(tmp, "r18_two")
    m2 = _t18_map(d2, [line_e, line_w], wat)
    m2.seed_two_way_yd = 2.5
    P = m2.plan((50.0, 50.0), (80.0, 50.0), final_walk=False)
    segs = [q for q in P.points[1:]]
    tw = [q for q in segs if q.get("two_way")]
    check("18: a recorded line walked both ways beside water: its segments carry explore + noedge (%s); every segment "
          "keeps explore, so the water test stays on (%s)" % (
              sorted(set(" ".join(q["flags"]) for q in segs)), all("explore" in q["flags"] for q in segs)),
          P.ok and tw and all("noedge" in q["flags"] and "explore" in q["flags"] and "door" not in q["flags"]
                              for q in tw) and
          all("explore" in q["flags"] for q in segs))
    leg, full = navmap.cut_leg(m2, P.points, 8.0, 150.0, 400.0)
    llen = sum(m2.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(leg, leg[1:]))
    check("18: ... the leg is cut like seed ground, not after 8 yd of explore (%.1f yd, full %s)" % (llen, full),
          full and llen > 50.0)

    class _Pos(object):
        pass
    sx = _Pos()
    sx.x, sx.y = 100.0, 100.0
    pts_ = [(q["x"] * 2.0, q["y"] * 2.0) for q in P.points]
    eg_ne = navsim.SimExecutor._edge_segs_ahead(sx, pts_, 1, P.points)
    plain = [dict(q, flags=[f for f in q["flags"] if f != "noedge"]) for q in P.points]
    eg_plain = navsim.SimExecutor._edge_segs_ahead(sx, pts_, 1, plain)
    check("18: ... the first-walk leg asks for no edge test (sim, executor rule: explore without door / noedge within "
          "6 yd: %s; the same route without noedge: %s)" % (eg_ne, eg_plain), not eg_ne and eg_plain)
    lw_, _lwy = m2.leave_walk(P.points, 10.0)
    check("18: ... leave_walk keeps noedge on the points it splits (%d -> %d points: %s)" % (
        len(P.points), len(lw_), sorted(set(" ".join(q["flags"]) for q in lw_[1:]))),
        len(lw_) > len(P.points) and all("noedge" in q["flags"] for q in lw_[1:]))
    rp_ = os.path.join(d2, "r18_route.txt")
    navmap.write_route(rp_, m2.mapid, m2.sx, m2.sy, leg, "t18")
    back_ = navmap.parse_route(rp_)["points"]
    check("18: ... the route file carries 'explore noedge' and reads back the same (%s)" % (
        " ".join(back_[1]["flags"]) if len(back_) > 1 else "-"),
        len(back_) == len(leg) and all(sorted(a["flags"]) == sorted(b["flags"]) for a, b in zip(back_[1:], leg[1:])) and
        "noedge" in open(rp_).read())
    # the same line recorded one way only: explore without noedge, cut after 8 yd as before
    d1 = os.path.join(tmp, "r18_one")
    m1 = _t18_map(d1, [line_e], wat)
    P1 = m1.plan((50.0, 50.0), (80.0, 50.0), final_walk=False)
    check("18: the same line recorded one way only: explore without noedge (%s)" % sorted(
        set(" ".join(q["flags"]) for q in P1.points[1:])),
        P1.ok and all("explore" in q["flags"] and "noedge" not in q["flags"] for q in P1.points[1:]))
    # (A3) one-way recorded line: two passes of one polyline in the same direction 0.5 yd apart (east, a loop far
    # round, east again); water beside the place where the route hops from the first pass to the second
    way = [(100.0, 100.0), (130.0, 100.0), (130.0, 120.0), (110.0, 120.0), (110.0, 102.0), (115.0, 100.5),
           (140.0, 100.5)]
    wat3 = [(118.0 + k, 103.0) for k in range(20)]
    d3 = os.path.join(tmp, "r18_oneway")
    m3 = _t18_map(d3, [way], wat3)
    ex3 = _Fake16(os.path.join(tmp, "r18_oneway_exec"), 9918, (50.0, 50.0), [])
    dv3 = Driver(m3, ex3, Log(os.path.join(d3, "drive.log"), echo=False), dict(cfg, leg_seed_yd=150.0,
                                                                                leg_max_yd=400.0,
                                                                                leg_explore_yd=100.0), d3)
    dv3.pos = (50.0, 50.0, 0.0)
    hop = {}

    def edge_on_hop(ex, rt):
        best = None
        for a, b, q in zip(rt["points"], rt["points"][1:], dv3.routes[-1][1:] if dv3.routes else []):
            if "j" in (q.get("edges") or []) and "explore" in b["flags"]:
                best = best or (a, b)
        for a, b in zip(rt["points"], rt["points"][1:]):
            if "explore" in b["flags"]:
                best = best or (a, b)
        a, b = best if best else (rt["points"][-2], rt["points"][-1])
        hop["seg"] = (a, b)
        mx, my = (a["x"] + b["x"]) / 2.0, (a["y"] + b["y"]) / 2.0
        return "edgeahead", a["x"], a["y"], {"edge": "%.4f,%.4f" % (mx, my), "mmshot": "walk2_9_mm.png"}
    ex3.script = [edge_on_hop]
    st3, info3 = dv3.go_to((70.0, 50.25), dv3.new_budget(), "t18", final_walk=False)
    m3.ensure()
    leg3 = ex3.walks[0] if ex3.walks else []
    edges3 = []
    for q in dv3.routes[0] if dv3.routes else []:
        edges3.extend(q.get("edges") or [])
    closed3 = navmap.read_tsv(m3.path("closed_edges.tsv"))
    erows = [r for r in navmap.read_tsv(m3.path("open.tsv")) if r.get("src", "").startswith("edge:")]
    on_seed = [r for r in erows if m3.cls.get(m3.cell_of(float(r["x"]), float(r["y"])), navmap.UNKNOWN) in
               (navmap.SEED, navmap.VERIFIED)]
    check("18: edgeahead on a one-way recorded line: the trip ends with edge_on_recorded_line (%s: %s), one leg "
          "(%d), no closed edge (%d; the leg holds a junction between the two passes: %s), no E cell on the line's cells "
          "(%d of %d)" % (st3, info3[:60], len(ex3.walks), len(closed3), "j" in edges3, len(on_seed), len(erows)),
          st3 == "failed" and info3.startswith("edge_on_recorded_line") and len(ex3.walks) == 1 and not closed3 and
          "j" in edges3 and not on_seed)
    lt3 = open(os.path.join(d3, "drive.log"), encoding="utf-8").read()
    check("18: ... the minimap picture of the stop is logged with its name (%s)" % ("walk2_9_mm.png" in lt3),
          "minimap picture of the edgeahead stop" in lt3 and "walk2_9_mm.png" in lt3)
    # an edgeahead on a leg over unknown ground (a leg without graph edges, as explore and connector legs are): as
    # before (E cells round the edge point, also on known cells; replanning; the trip goes on)
    d4 = os.path.join(tmp, "r18_unknown")
    m4 = _t18_map(d4, [line_e])
    ex4 = _Fake16(os.path.join(tmp, "r18_unknown_exec"), 9918, (50.0, 50.0), [])

    def edge_mid(ex, rt):
        a, b = rt["points"][0], rt["points"][-1]
        return "edgeahead", a["x"], a["y"], {"edge": "%.4f,%.4f" % ((a["x"] + b["x"]) / 2.0, (a["y"] + b["y"]) / 2.0)}
    ex4.script = [edge_mid]
    dv4 = Driver(m4, ex4, Log(os.path.join(d4, "drive.log"), echo=False), dict(cfg), d4)
    dv4.pos = (50.0, 50.0, 0.0)
    dv4._forced_leg = [{"x": 50.0, "y": 50.0, "mode": "walk", "flags": []},
                       {"x": 53.0, "y": 50.0, "mode": "walk", "flags": ["narrow", "explore"]}]
    st4, info4 = dv4.go_to((70.0, 50.0), dv4.new_budget(), "t18", final_walk=False)
    lt4 = open(os.path.join(d4, "drive.log"), encoding="utf-8").read()
    erows4 = [r for r in navmap.read_tsv(m4.path("open.tsv")) if r.get("src", "").startswith("edge:")]
    check("18: edgeahead on unknown ground (connector leg): E cells as before (%d), replanning, the trip goes on (%s, "
          "%d legs), no edge_on_recorded_line" % (len(erows4), st4, len(ex4.walks)),
          len(erows4) >= 4 and "those cells are no longer OPEN; replanning" in lt4 and st4 == "arrived" and
          "edge_on_recorded_line" not in lt4)
    # (B) the next leg from the kept plan: a 300 yd recorded line, legs of 100 yd
    lineL = [(100.0 + k, 100.0) for k in range(301)]
    d5 = os.path.join(tmp, "r18_kept")
    m5 = _t18_map(d5, [lineL])
    cfg5 = dict(cfg, leg_seed_yd=100.0, leg_max_yd=100.0)
    nb = [0]
    real_build = m5.build

    def counting_build(*a, **k):
        nb[0] += 1
        return real_build(*a, **k)
    m5.build = counting_build
    builds_at = []

    class _CountWalk(_Fake16):
        def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600):
            builds_at.append(nb[0])
            return _Fake16.walk(self, route_path, max_s, shot, fall_ms)
    ex5 = _CountWalk(os.path.join(tmp, "r18_kept_exec"), 9918, (50.0, 50.0), [])
    dv5 = Driver(m5, ex5, Log(os.path.join(d5, "drive.log"), echo=False), cfg5, d5)
    dv5.pos = (50.0, 50.0, 0.0)
    st5, _i5 = dv5.go_to((200.0, 50.0), dv5.new_budget(), "t18", final_walk=False)
    between = [b - a for a, b in zip(builds_at, builds_at[1:])]
    check("18: clean arrived legs: the next legs come from the kept plan (%d of %d legs), no build between them (%s), "
          "arrived (%s)" % (dv5.stats.get("kept_plan_legs", 0), len(ex5.walks), between, st5),
          st5 == "arrived" and len(ex5.walks) == 3 and dv5.stats.get("kept_plan_legs") == 2 and between == [0, 0])
    m5.build = real_build
    w2 = ex5.walks[1]
    Pf = m5.plan((w2[0]["x"], w2[0]["y"]), (200.0, 50.0), final_walk=False)
    lf, _ff = navmap.cut_leg(m5, Pf.points, cfg5["leg_explore_yd"], cfg5["leg_seed_yd"], cfg5["leg_max_yd"])
    same = _t18_same_path(m5, lf, w2)
    check("18: ... the second leg cut from the kept plan runs where a fresh plan from its start runs, with the same "
          "modes and flags (%d / %d points: %s)" % (len(w2), len(lf), same), same == "same")
    # a leg with a step-down episode / a stall / new water near the route: the full path as before
    for name, script_fn in (("stepdown", "fall"), ("stall", "stall"), ("water", "water")):
        dd = os.path.join(tmp, "r18_full_" + name)
        mm = _t18_map(dd, [lineL])
        nb2 = [0]
        rb = mm.build

        def cb(*a, **k):
            nb2[0] += 1
            return rb(*a, **k)
        mm.build = cb
        exd = os.path.join(tmp, "r18_full_%s_exec" % name)
        os.makedirs(exd, exist_ok=True)

        def first(ex, rt, name=name, exd=exd):
            p0, p1 = rt["points"][0], rt["points"][-1]
            pts = [(p0["x"] * 2.0, p0["y"] * 2.0), (p1["x"] * 2.0, p1["y"] * 2.0)]
            csvp = os.path.join(exd, "walk2_1.csv")
            _t18_csv(csvp, pts, falling_rows=(100, 101, 102, 103) if name == "stepdown" else ())
            extra = {"csv": csvp}
            if name == "water":
                with open(os.path.join(exd, "walk2_1_water.txt"), "w") as f:
                    for k_ in range(10):
                        f.write("%.4f %.4f 5.0\n" % ((p1["x"] * 2.0 + 5.0 + k_) / 2.0, (p1["y"] * 2.0 + 3.0) / 2.0))
            if name == "stall":
                sx_ = p0["x"] + 10.0
                return "stall", sx_, p1["y"], dict(extra, stall="%.4f,%.4f,0.0" % (sx_, p1["y"]))
            return "arrived", p1["x"], p1["y"], extra
        bat = []

        class _CW(_Fake16):
            def walk(self, route_path, max_s=60.0, shot=None, fall_ms=600, bat=bat, nb2=nb2):
                bat.append(nb2[0])
                return _Fake16.walk(self, route_path, max_s, shot, fall_ms)
        exf = _CW(exd, 9918, (50.0, 50.0), [first])
        dvf = Driver(mm, exf, Log(os.path.join(dd, "drive.log"), echo=False), dict(cfg5), dd)
        dvf.pos = (50.0, 50.0, 0.0)
        stf, _if = dvf.go_to((200.0, 50.0), dvf.new_budget(), "t18", final_walk=False)
        ltf = open(os.path.join(dd, "drive.log"), encoding="utf-8").read()
        mm.build = rb
        check("18: a leg with %s -> the full path as before: rebuilt and planned afresh before the next leg (builds "
              "between legs 1 and 2: %d; leg 2 from a kept plan: %s; later clean legs from the kept plan: %d)" % (
                  name, (bat[1] - bat[0]) if len(bat) > 1 else -1, "leg 2 (known ground, kept plan)" in ltf,
                  dvf.stats.get("kept_plan_legs", 0)),
              ("planned afresh" in ltf or name == "stall") and len(bat) > 1 and bat[1] - bat[0] >= 1 and
              "leg 2 (" in ltf and "leg 2 (known ground, kept plan)" not in ltf)
    # the replay of two stored legs of 2026-11-16 (walk2_840 / walk2_841) on a copy of the real data: timing printed,
    # the number of builds between the legs asserted
    logs = os.path.join(os.path.dirname(HERE), "logs", "nav2")
    lrows = navmap.read_tsv(os.path.join(navmap.NAVROOT, "1453", "legs.tsv")) if os.path.isdir(
        os.path.join(navmap.NAVROOT, "1453")) else []
    lines = dict((r["leg"], r["line"]) for r in lrows if r.get("session") == "20261116154353")
    if not (os.path.isfile(os.path.join(logs, "walk2_840.csv")) and os.path.isfile(os.path.join(logs, "walk2_841.csv"))
            and "1" in lines and "2" in lines):
        print("18: no stored legs of 2026-11-16 here; replay skipped")
    else:
        stored = [(lines["1"], os.path.join(logs, "walk2_840.csv")), (lines["2"], os.path.join(logs, "walk2_841.csv"))]
        res_ = {}
        for enabled in (False, True):
            dst = os.path.join(HERE, "tmp", "r18_replay_%d" % int(enabled), "1453")
            mr = test_map_copy(dst)
            cr = load_config()
            cr["kept_plan_enabled"] = enabled
            mr.build()
            st_r, gaps, dr = replay_trip(mr, cr, (47.5988, 57.6412), (74.90, 93.20), list(stored),
                                         os.path.join(os.path.dirname(dst), "exec"), os.path.join(dst, "drive.log"))
            for ln_ in replay_table(gaps, "18 replay, kept_plan_enabled=%s" % enabled):
                print(ln_)
            res_[enabled] = (st_r, [g.get("builds", 0) for g in gaps], dr.stats.get("kept_plan_legs", 0))
        check("18: replay of the two 400 yd legs of 2026-11-16: builds between the legs %s before, %s with the kept plan "
              "(kept-plan legs %d); both trips arrive (%s, %s)" % (res_[False][1], res_[True][1], res_[True][2],
                                                                   res_[False][0], res_[True][0]),
              res_[False][1] == [1] and res_[True][1] == [0] and res_[True][2] == 1 and
              res_[False][0] == "arrived" and res_[True][0] == "arrived")
    # (C) a stall in a fight (combat=1): no edge fails, no field, no jump learned, no back-off; retried from where the
    # character stands; after combat_stall_max the target fails
    d6 = os.path.join(tmp, "r18_combat")
    m6 = _t18_map(d6, [lineL])

    def cstall(ex, rt):
        p1 = rt["points"][-1]
        x = rt["points"][0]["x"] + 3.0
        return "stall", x, p1["y"], {"stall": "%.4f,%.4f,0.0" % (x, p1["y"]), "combat": "1", "keyprobe_combat": "1",
                                      "contact": "block", "stall_jump_failed": "%.4f,%.4f" % (x, p1["y"])}
    ex6 = _Fake16(os.path.join(tmp, "r18_combat_exec"), 9918, (50.0, 50.0), [cstall, cstall])
    dv6 = Driver(m6, ex6, Log(os.path.join(d6, "drive.log"), echo=False), dict(cfg5), d6)
    dv6.pos = (50.0, 50.0, 0.0)
    st6, i6 = dv6.go_to((200.0, 50.0), dv6.new_budget(), "t18", final_walk=False)
    m6.built = False
    m6.ensure()
    srows = navmap.read_tsv(m6.path("stalls.tsv"))
    check("18: two stalls in a fight then clean legs: arrived (%s), no back-off (%d), stalls logged as ground=COMBAT "
          "(%s), no edge failed (%d), no closed place (%d), no field (%d), no jump row (%d), 3 walks after them (%d)" % (
              st6, ex6.backoffs, [r.get("note") for r in srows], len(m6.gfailed),
              len(navmap.read_tsv(m6.path("closed_places.tsv"))), len([s for s in m6.read_nogo() if s.get("field")]),
              len(navmap.read_tsv(m6.path("jumps.tsv"))), len(ex6.walks) - 2),
          st6 == "arrived" and ex6.backoffs == 0 and len(srows) == 2 and
          all("ground=COMBAT" in (r.get("note") or "") for r in srows) and not m6.gfailed and
          not navmap.read_tsv(m6.path("closed_places.tsv")) and not navmap.read_tsv(m6.path("jumps.tsv")) and
          not [s for s in m6.read_nogo() if s.get("field")] and dv6.stats.get("combat_stalls") == 2)
    ex7 = _Fake16(os.path.join(tmp, "r18_combat7_exec"), 9918, (50.0, 50.0), [cstall] * 6)
    d7 = os.path.join(tmp, "r18_combat7")
    m7 = _t18_map(d7, [lineL])
    dv7 = Driver(m7, ex7, Log(os.path.join(d7, "drive.log"), echo=False), dict(cfg5), d7)
    dv7.pos = (50.0, 50.0, 0.0)
    st7, i7 = dv7.go_to((200.0, 50.0), dv7.new_budget(), "t18", final_walk=False)
    check("18: a fourth stall in a fight on one target (combat_stall_max 3) -> failed, reason combat_stall (%s: %s)" % (
        st7, i7[:50]), st7 == "failed" and i7.startswith("combat_stall") and len(ex7.walks) == 4)
    # a stall NOT in a fight on the same line: the edge fails as before
    d8 = os.path.join(tmp, "r18_nocombat")
    m8 = _t18_map(d8, [lineL])

    def nstall(ex, rt):
        p1 = rt["points"][-1]
        x = rt["points"][0]["x"] + 3.0
        return "stall", x, p1["y"], {"stall": "%.4f,%.4f,0.0" % (x, p1["y"])}
    ex8 = _Fake16(os.path.join(tmp, "r18_nocombat_exec"), 9918, (50.0, 50.0), [nstall])
    dv8 = Driver(m8, ex8, Log(os.path.join(d8, "drive.log"), echo=False), dict(cfg5, detours_enabled=False), d8)
    dv8.pos = (50.0, 50.0, 0.0)
    dv8.go_to((200.0, 50.0), dv8.new_budget(), "t18", final_walk=False)
    s8 = navmap.read_tsv(m8.path("stalls.tsv"))
    check("18: the same stall out of a fight: handled as before (%s, back-offs %d, closed places %d)" % (
        [r.get("note") for r in s8][:1], ex8.backoffs, len(navmap.read_tsv(m8.path("closed_places.tsv")))),
        s8 and "COMBAT" not in s8[0].get("note", "") and ex8.backoffs == 1 and
        len(navmap.read_tsv(m8.path("closed_places.tsv"))) == 1)
    # hoverpark / keyprobe_combat / combat stalls / mmshot per session in the report
    legs_ = [{"t": "2026-11-17 10:00:00", "session": "S1", "leg": "1", "result": "arrived",
              "line": "walk2 result=arrived idx=3/3 pos=1,1 hoverpark=1 keyprobe_combat=2"},
             {"t": "2026-11-17 10:01:00", "session": "S1", "leg": "2", "result": "stall",
              "line": "walk2 result=stall idx=1/3 pos=1,1 hoverpark=1 keyprobe_combat=1 combat=1"},
             {"t": "2026-11-17 10:02:00", "session": "S1", "leg": "3", "result": "edgeahead",
              "line": "walk2 result=edgeahead idx=1/3 pos=1,1 hoverpark=0 mmshot=walk2_7_mm.png"}]
    rl = exec_field_lines(legs_)
    check("18: report: per session hoverpark 2, keyprobe_combat 3, combat stalls 1, mmshot 1 and the picture listed "
          "(%s)" % " | ".join(rl)[:200],
          any("S1" in l_ and "hoverpark 2 keyprobe_combat 3 combat_stalls 1 mmshot 1" in l_ for l_ in rl) and
          any("walk2_7_mm.png" in l_ for l_ in rl))
    dv9 = Driver(m8, None, Log(os.path.join(d8, "drive9.log"), echo=False), dict(cfg5), d8)
    dv9.note_exec_fields({"result": "arrived", "hoverpark": "1", "keyprobe_combat": "2"}, "t18")
    dv9.note_exec_fields({"result": "waterahead", "hoverpark": "1", "mmshot": "walk2_5_mm.png",
                          "csv": os.path.join(d8, "walk2_5.csv")}, "t18")
    lt9 = open(os.path.join(d8, "drive9.log"), encoding="utf-8").read()
    check("18: driver stats hoverpark %s, keyprobe_combat %s, mmshots %s; the picture is logged with its folder" % (
        dv9.stats.get("hoverpark"), dv9.stats.get("keyprobe_combat"), dv9.stats.get("mmshots")),
        dv9.stats.get("hoverpark") == 2 and dv9.stats.get("keyprobe_combat") == 2 and dv9.stats.get("mmshots") == 1 and
        os.path.join(d8, "walk2_5_mm.png") in lt9)
    # (D) the fallback scale of the island
    check("18: navmap DEFAULT_SCALES 2521 = 55.625 x 37.083 (%s)" % (navmap.DEFAULT_SCALES.get(2521),),
          navmap.DEFAULT_SCALES.get(2521) == (55.625, 37.083))


def run_tests_15(check, tmp):
    """Round 15: keylost (recovered in the leg / a recoverable stop / three targets in a row), one refusal line per
    target, the batch time limit during the slowcapture wait."""
    import navsim
    w = navsim.load_world("room6")

    class _Walk(navsim.SimExecutor):
        """walk2 answers from a script of result words (keylost / keylost_field / slowcapture), then the simulator."""
        script = []

        def walk(self, route_path, max_s=60.0, fall_ms=600):
            if self.script:
                word = self.script.pop(0)
                if word == "keylost_field":
                    d = navsim.SimExecutor.walk(self, route_path, max_s, fall_ms)
                    d["keylost"] = "1"
                    d["line"] = d["line"] + " keylost=1"
                    return d
                self.n += 1
                self.t += 1.0
                d = self._result("walk2", word, [("keylost", "4" if word == "keylost" else "0"), ("log", "-"),
                                                 ("mm_out", "21.00")])
                d["csv"] = None
                return d
            return navsim.SimExecutor.walk(self, route_path, max_s, fall_ms)

    def setup(name, script, cfg_over=None):
        m, md = navsim.sim_setup(w, fresh=True)
        write_targets(m, navsim.sim_targets(w))
        ex = _Walk(w, os.path.join(md, "exec_" + name), seed=3)
        ex.script = list(script)
        cfg = default_config()
        cfg["explore_enabled"] = False
        cfg.update(cfg_over or {})
        d = Driver(m, ex, Log(os.path.join(md, "drive.log"), echo=False), cfg, md)
        h = ex.hud()
        d.pos = (h["x"], h["y"], h["facing"])
        return m, md, ex, d
    goal = w.to_pct(50.0, 15.0)
    m, md, ex, d = setup("field", ["keylost_field"])
    st, info = d.go_to(goal, d.new_budget(), "t15", final_walk=False)
    check("15: keylost=1 in an arrived leg is only counted (%s, legs %d, events %d)" % (
        st, d.stats.get("keylost_legs", 0), d.stats.get("keylost_events", 0)),
        st == "arrived" and d.stats.get("keylost_legs") == 1 and d.stats.get("keylost_events") == 1)
    m, md, ex, d = setup("once", ["keylost"])
    t0 = ex.t
    st, info = d.go_to(goal, d.new_budget(), "t15", final_walk=False)
    check("15: result keylost once -> wait, hud, replan, arrived (%s, stops %d, waited %.0f s or more)" % (
        st, d.stats.get("keylost_stops", 0), ex.t - t0), st == "arrived" and d.stats.get("keylost_stops") == 1)
    # round 20: keylost_retries 5 (was 2): six keylost results end the target
    m, md, ex, d = setup("thrice", ["keylost"] * 6)
    st, info = d.go_to(goal, d.new_budget(), "t15", final_walk=False)
    check("15: result keylost six times (retries 5) -> the target ends failed with the reason (%s: %s)" % (
        st, info[:60]), st == "failed" and info.startswith("keylost"))
    m, md, ex, d = setup("campaign", ["keylost"] * 40)
    summ = d.campaign()
    hn = os.path.join(md, "HUMAN_NEEDED.txt")
    sl = os.path.join(md, "safety_latch.json")
    txt = open(sl, encoding="utf-8").read() if os.path.exists(sl) else ""
    states = dict((t["npc_id"], t["state"]) for t in read_targets(m))
    check("15: three targets in a row ending keylost -> hard stop keylost with what was seen (%s, %s, no legacy hn %s)" % (
        summ.get("hard_stop"), states, not os.path.exists(hn)),
        summ.get("hard_stop") == "keylost" and "after keylost" in txt and not os.path.exists(hn) and
        list(states.values()).count("failed") == 3)
    # (2) 40 refused stand places for one target -> one line
    m, md, ex, d = setup("refusals", [])
    d.approach_block = lambda *a, **k: "water on the line (test water, 1.0000,1.0000)"
    t0_ = read_targets(m)[0]

    def fake_visit(t):
        for k_ in range(40):
            d.sight_line_wet(w.to_pct(10.0 + k_ * 0.5, 15.0), w.to_pct(20.0, 18.0))
        return "unreached", "notseen", "test"
    d._visit = fake_visit
    d.visit(t0_)
    lt = open(os.path.join(md, "drive.log"), encoding="utf-8").read()
    one = [l_ for l_ in lt.splitlines() if "no approach from 40 stand place(s)" in l_]
    each = [l_ for l_ in lt.splitlines() if "no approach from " in l_ and " toward " in l_]
    check("15: 40 refused stand places of one target -> one log line (%d), no per-stand lines (%d): %s" % (
        len(one), len(each), one[0][20:140] if one else "-"), len(one) == 1 and not each)
    # (3) the batch time limit passes during the slowcapture wait
    m, md, ex, d = setup("slow", ["slowcapture"])
    ex.slow_until = 1e9
    summ = d.campaign(max_minutes=1.0)
    lt = open(os.path.join(md, "drive.log"), encoding="utf-8").read()
    states = dict((t["npc_id"], t["state"]) for t in read_targets(m))
    check("15: the batch limit passes during the slowcapture wait -> the campaign ends, the target stays todo (%s, "
          "first line shows cap_avg_ms: %s)" % (states, "at the stop cap_avg_ms=300" in lt),
          "batch time limit passed during the wait" in lt and "at the stop cap_avg_ms=300" in lt and
          "todo" in states.values() and not summ.get("hard_stop") and sim_minutes_ok(summ, 1.0))


def run_tests_15b(check, tmp):
    """Round 15 item 4: sightings that cannot be used do not send the character back to them."""
    import navsim
    w = navsim.World("""
name sightfar
map 9320
scale 2.0 1.5
origin 5 5
size 240 30
fill .
frame # 0 0 240 30 1
start 10 15 0
npc 7001 20 18 4 window near the start
npc 7002 170 18 4 window far away, with a sighting
seed 3 15 237 15
""")
    m, md = navsim.sim_setup(w, fresh=True)
    write_targets(m, navsim.sim_targets(w))
    m.ensure()
    cfg = default_config()
    cfg["explore_enabled"] = False
    d = Driver(m, None, Log(os.path.join(md, "drive.log"), echo=False), cfg, md)
    s_ = w.to_pct(168.0, 15.2)
    navmap.log_sighting(m, "7002", s_[0], s_[1], 90.0, 60, 18, "test")
    targets = read_targets(m)
    d.pos = (w.to_pct(10.0, 15.0)[0], w.to_pct(10.0, 15.0)[1], 0.0)
    p1 = d.pick_sighted(targets, set(), None)
    nx = d.pick_next(targets, set(), None)
    check("15b: a sighting 158 yd away is not chosen first with the default cap 120 (%s); the normal order picks %s" % (
        p1, nx[1]["npc_id"] if nx else None), p1 is None and nx is not None and nx[1]["npc_id"] == "7001")
    d.pos = (w.to_pct(70.0, 15.0)[0], w.to_pct(70.0, 15.0)[1], 0.0)
    p2 = d.pick_sighted(targets, set(), None)
    check("15b: ... and chosen when the character stands 98 yd from it (%s)" % (p2[1]["npc_id"] if p2 else None),
          p2 is not None and p2[1]["npc_id"] == "7002")
    d.approach_block = lambda *a, **k: "water on the line (test water, 1.0000,1.0000)"
    p3 = d.pick_sighted(targets, set(), None)
    marks = navmap.load_sighting_marks(m).get("7002", [])
    check("15b: a refused sighting is not chosen (%s) and is marked refused in sightings.tsv (%s)" % (
        p3, [mk["src"][:20] for mk in marks]), p3 is None and any(mk["src"].startswith("refused:") for mk in marks))
    d.approach_block = lambda *a, **k: None
    p4 = d.pick_sighted(targets, set(), None)
    check("15b: the same sighting becomes usable when the water record is gone (%s)" % (
        p4[1]["npc_id"] if p4 else None), p4 is not None and p4[1]["npc_id"] == "7002")
    d.go_to = lambda *a, **k: ("arrived", "")
    d.seen_calls = lambda *a, **k: ("lostsight", {"result": "lostsight", "sight_yd": "0.00", "steps": "0",
                                                  "dist_yd": "15.0", "target": "0"})
    t7002 = [q for q in targets if q["npc_id"] == "7002"][0]
    d.visit_from_sighting(t7002, {}, "t15b")       # go_to is a stub here: no budget needed
    d.visit_from_sighting(t7002, {}, "t15b")
    p5 = d.pick_sighted(targets, set(), None)
    marks = navmap.load_sighting_marks(m).get("7002", [])
    check("15b: two approaches from the sighting that walked 0 yd (lostsight) -> unusable (%s); not chosen (%s)" % (
        [mk["src"][:22] for mk in marks], p5), p5 is None and any(mk["src"].startswith("unusable:") for mk in marks))


def run_tests_15c(check, tmp):
    """Round 15c: build time on a copy of the real map data (printed, not asserted); a rebuild after appending one
    jump row gives the same against_unproven_edges as a build from scratch; an executor crossing appended to
    walked.tsv flips an episode to proven after the rebuild; one build per leg for the jump records."""
    import shutil
    import time as _t
    src = os.path.join(navmap.NAVROOT, "1453")
    if not os.path.isfile(os.path.join(src, "walked.tsv")):
        print("15c: no real data for map 1453 here; real-data checks skipped")
    else:
        dst = os.path.join(HERE, "tmp", "r15c_real", "1453")
        os.makedirs(dst, exist_ok=True)
        for fn in os.listdir(src):
            if fn.endswith((".tsv", ".json")) and os.path.isfile(os.path.join(src, fn)):
                shutil.copyfile(os.path.join(src, fn), os.path.join(dst, fn))      # overwrites the last copy
        m = navmap.NavMap(1453, mapdir=dst)
        t0 = _t.time()
        info = m.build()
        t1 = _t.time()
        m.built = False
        info2 = m.build()
        t2 = _t.time()
        print("15c: build on the real data copy: first %.2f s, rebuild %.2f s (against_ms %s / %s), "
              "against_unproven_edges %d, nodes %d" % (t1 - t0, t2 - t1, info.get("against_ms"),
                                                       info2.get("against_ms"), len(m.against_unproven_edges),
                                                       len(m.gx)))
        base = dict(m.against_unproven_edges)
        per = {}
        for e, k in base.items():
            per.setdefault(k, []).append(e)

        def ep_len(k):
            p0, p1 = m.stepdowns[k][0], m.stepdowns[k][1]
            return math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        cands = sorted(k for k, es in per.items() if m.stepdowns[k][4] == "step" and 3 <= len(es) <= 60 and
                       0.5 <= ep_len(k) <= 2.5)
        check("15c: real data has step episodes with unproven against edges to test with (%d)" % len(cands),
              len(cands) >= 2)
        if len(cands) >= 2:
            k1 = cands[0]
            p0, p1, hd, v, _kd = m.stepdowns[k1]
            mx, my = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
            jx, jy = m.to_pct(mx, my)
            m.log_jump(jx, jy, (hd + 180.0) % 360.0, "ok", "test:r15c", "round 15c test")
            m.build()
            after = dict(m.against_unproven_edges)
            fresh = navmap.NavMap(1453, mapdir=dst)
            fresh.build()
            check("15c: rebuild after one jump row == build from scratch (%d vs %d edges; episode %d: %d -> %d)" % (
                len(after), len(fresh.against_unproven_edges), k1, len(per[k1]),
                sum(1 for q in after.values() if q == k1)),
                after == fresh.against_unproven_edges and k1 not in after.values() and after != base)
            # an executor crossing (run pace, against the way down) over another episode
            k2 = None
            for k in cands[1:]:
                q0, q1, hq = m.stepdowns[k][0], m.stepdowns[k][1], m.stepdowns[k][2]
                qm = ((q0[0] + q1[0]) / 2.0, (q0[1] + q1[1]) / 2.0)
                if math.hypot(qm[0] - mx, qm[1] - my) < 4.0 or k not in after.values():
                    continue
                k2 = k
                break
            check("15c: a second episode for the walked.tsv crossing (%s)" % k2, k2 is not None)
            if k2 is not None:
                q0, q1, hq = m.stepdowns[k2][0], m.stepdowns[k2][1], m.stepdowns[k2][2]
                qm = ((q0[0] + q1[0]) / 2.0, (q0[1] + q1[1]) / 2.0)
                ha = (hq + 180.0) % 360.0
                ux, uy = math.cos(math.radians(ha)), math.sin(math.radians(ha))

                def near_ha(es):
                    out = []
                    for (i, j) in es:
                        eh = math.degrees(math.atan2(m.gy[j] - m.gy[i], m.gx[j] - m.gx[i])) % 360.0
                        if abs((eh - ha + 180.0) % 360.0 - 180.0) <= 20.0:
                            out.append((i, j))
                    return out
                before_k2 = [e for e, q in after.items() if q == k2]
                t_ = navmap.now_s()
                rows = []
                for s_ in range(13):
                    d_ = -4.2 + 0.7 * s_
                    x_, y_ = m.to_pct(qm[0] + d_ * ux, qm[1] + d_ * uy)
                    rows.append(["exec:r15ctest:1:0", "%.3f" % (t_ + 0.1 * s_), "%.4f" % x_, "%.4f" % y_, "exec",
                                 "0x20407"])
                navmap.append_tsv(m.path("walked.tsv"), ["seg", "t", "x", "y", "src", "flags"], rows)
                m.built = False
                m.build()
                after2 = dict(m.against_unproven_edges)
                left = [e for e, q in after2.items() if q == k2]
                fresh2 = navmap.NavMap(1453, mapdir=dst)
                fresh2.build()
                check("15c: an executor crossing appended to walked.tsv proves episode %d after the rebuild "
                      "(unproven edges within 20 deg of the crossing %d -> %d; all of the episode %d -> %d; own_passed "
                      "%s)" % (k2, len(near_ha(before_k2)), len(near_ha(left)), len(before_k2), len(left),
                               m.own_passed(qm[0], qm[1], ha, r=1.5)),
                      len(near_ha(before_k2)) >= 1 and not near_ha(left) and len(left) < len(before_k2) and
                      m.own_passed(qm[0], qm[1], ha, r=1.5) is not None)
                check("15c: ... and the rebuild == a build from scratch (%d vs %d edges)" % (
                    len(after2), len(fresh2.against_unproven_edges)), after2 == fresh2.against_unproven_edges)
    # one build per leg for the jump records (round 15c c.)
    import navsim
    w = navsim.load_world("room6")
    ms, mds = navsim.sim_setup(w, fresh=True)
    ms.ensure()
    d = Driver(ms, None, Log(os.path.join(mds, "drive.log"), echo=False), default_config(), mds)
    p_ = [w.to_pct(10.0 + 3.0 * k, 10.0) for k in range(4)]
    leg = [{"x": p_[0][0], "y": p_[0][1], "flags": []}, {"x": p_[1][0], "y": p_[1][1], "flags": ["jump"]},
           {"x": p_[2][0], "y": p_[2][1], "flags": ["jump"]}, {"x": p_[3][0], "y": p_[3][1], "flags": []}]
    nb = [0]
    real_build = ms.build

    def counting_build(*a, **k):
        nb[0] += 1
        return real_build(*a, **k)
    ms.build = counting_build
    d.leg_no = 1
    n0 = len(navmap.read_tsv(ms.path("jumps.tsv")))
    d.evaluate_jumps(leg, {"result": "arrived", "csv": None, "jumps": "2"}, "t15c")
    n1 = len(navmap.read_tsv(ms.path("jumps.tsv")))
    ms.build = real_build
    check("15c: two jump records of one leg -> %d jump rows, %d build(s) (one per leg, was one per record)" % (
        n1 - n0, nb[0]), n1 - n0 == 2 and nb[0] == 1)


def sim_minutes_ok(summ, minutes):
    """The batch ended within one slowcapture poll (30 s + hudwatch) of its limit."""
    return summ.get("sim_s", 1e9) <= minutes * 60.0 + 40.0


def run_tests_14(check, tmp):
    """Round 14: "as proven" needs a real crossing of the step-down episode (navmap.own_passed)."""
    def fixture(name, lines):
        """A fresh map with the two step-down rows of the 16:20 place (2026-11-15) and executor lines given in
        yards relative to the lower end of episode B: [(seg, [(dx, dy), ...], yd per second)]."""
        d = os.path.join(tmp, "own_" + name)
        os.makedirs(d, exist_ok=True)
        for fn in os.listdir(d):
            open(os.path.join(d, fn), "w").close()
        m = navmap.NavMap(9985, mapdir=d, scale=(17.7, 11.8))
        navmap.write_tsv(m.path("stepdown.tsv"), navmap.STEPDOWN_HDR, [
            ["1794667950.030", "70.2028", "52.8952", "70.1760", "52.9276", "193", "141.1", "exec:20261114224831:16",
             "step", "193"],
            ["1794680444.038", "70.2140", "52.8944", "70.1760", "53.0224", "164", "114.0", "exec:20261115021519:10",
             "step", "164"]])
        bx, by = m.to_yd(70.1760, 53.0224)
        rows = []
        for (seg, pts, v) in lines:
            t = 1000.0
            prev = None
            for (dx, dy) in pts:
                if prev is not None:
                    t += math.hypot(dx - prev[0], dy - prev[1]) / v
                x, y = m.to_pct(bx + dx, by + dy)
                rows.append([seg, "%.3f" % t, "%.4f" % x, "%.4f" % y, "exec", "0x20007"])
                prev = (dx, dy)
        navmap.write_tsv(m.path("walked.tsv"), ["seg", "t", "x", "y", "src", "flags"], rows)
        m.built = False
        m.ensure()
        return m

    def line(a, b, n=12):
        return [(a[0] + (b[0] - a[0]) * k / float(n), a[1] + (b[1] - a[1]) * k / float(n)) for k in range(n + 1)]
    # episode B runs from (0.67, -1.51) (top) to (0, 0) (bottom) in these yards; uphill = heading about 294
    up = ((-1.0, 2.25), (1.7, -3.8))           # a straight walk up over the step, heading about 294
    foot = [("exec:foot:1", line((-2.6, 0.6), (-2.2, -0.45), 4), 1.5),     # heading about 291, 2+ yd west of it
            ("exec:foot:2", line((-2.4, -1.5), (-1.7, -2.2), 4), 1.5),     # heading about 316
            ("exec:foot:3", line((-1.6, 1.2), (-0.9, 0.5), 4), 1.3)]       # heading about 315, below the step
    wx, wy = None, None
    m1 = fixture("foot", foot)
    wx, wy = m1.to_yd(70.1894, 52.9114)
    r1 = m1.own_passed(wx, wy, 307.0, r=1.5)
    check("14: the 16:20 place with only foot-of-the-step edges (headings 291 / 316 / 315, never over it), planned 307 "
          "-> None (got %s)" % r1, r1 is None)
    m2 = fixture("walkup", foot + [("exec:up:1", line(up[0], up[1]), 1.6)])
    r2 = m2.own_passed(wx, wy, 307.0, r=1.5)
    check("14: a real crossing up over the step at walking pace -> walk (got %s)" % r2, r2 == "walk")
    m3 = fixture("runup", [("exec:up:2", line(up[0], up[1]), 7.0)])
    r3 = m3.own_passed(wx, wy, 307.0, r=1.5)
    check("14: a real crossing up over the step at run pace -> run (got %s)" % r3, r3 == "run")
    m4 = fixture("downonly", [("exec:down:1", line(up[1], up[0]), 1.6)])
    r4 = m4.own_passed(wx, wy, 307.0, r=1.5)
    check("14: a crossing in the opposite (downhill) direction only -> None for the uphill plan (got %s)" % r4,
          r4 is None)
    r5 = m4.own_passed(wx, wy, 114.0, r=1.5)
    check("14: ... while the downhill plan is proven by it (got %s)" % r5, r5 == "walk")
    # round 14b: the half-length rule - the 02:15 edge of exec:20261115021519:10:5 starts at episode B's lower end
    # (heading 315, 0.76 yd) and barely enters the step: not a crossing
    m6 = fixture("barely", [("exec:barely:1", [(0.0, 0.0), (0.54, -0.54)], 1.3)])
    r6 = m6.own_passed(wx, wy, 307.0, r=1.5)
    check("14b: an edge that starts at the episode's end and covers less than half of it -> not a crossing (got %s)" %
          r6, r6 is None)

    # round 14b: the route search pays against_cost_yd for an unproven crossing against a step-down
    def two_routes(name, cost, proven=False):
        d = os.path.join(tmp, "two_" + name)
        os.makedirs(d, exist_ok=True)
        for fn in os.listdir(d):
            open(os.path.join(d, fn), "w").close()
        m = navmap.NavMap(9986, mapdir=d, scale=(17.7, 11.8))
        m.against_cost_yd = cost
        ox, oy = 500.0, 500.0           # yards

        def P(x, y):
            return m.to_pct(ox + x, oy + y)
        rows = []

        def walked(seg, pts, v=7.0):
            t = 2000.0
            prev = None
            for (x, y) in pts:
                if prev is not None:
                    t += math.hypot(x - prev[0], y - prev[1]) / v
                px, py = P(x, y)
                rows.append([seg, "%.3f" % t, "%.4f" % px, "%.4f" % py, "exec", "0x20007"])
                prev = (x, y)

        def dense(a, b, step=1.0):
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            k = max(1, int(L / step))
            return [(a[0] + (b[0] - a[0]) * j / float(k), a[1] + (b[1] - a[1]) * j / float(k)) for j in range(k + 1)]
        # the short way: two executor lines eastward with a 0.5 yd gap at x 19.8 .. 20.3 (a junction), the step-down
        # between them was walked down WESTWARD (heading 180): eastward is against it, and nothing walked it eastward
        walked("exec:s1:1", dense((0.0, 0.0), (19.8, 0.0)))
        walked("exec:s2:1", dense((20.3, 0.0), (40.0, 0.0)))
        # the long way, 40 yd longer, no step-down
        walked("exec:l1:1", dense((0.0, 0.0), (0.0, 20.0)) + dense((0.0, 20.0), (40.0, 20.0))[1:] +
               dense((40.0, 20.0), (40.0, 0.0))[1:])
        if proven:
            walked("exec:pr:1", dense((15.0, 0.2), (25.0, 0.2)), 2.0)
        navmap.write_tsv(m.path("walked.tsv"), ["seg", "t", "x", "y", "src", "flags"], rows)
        a0, a1 = P(20.2, 0.0), P(19.9, 0.0)
        navmap.write_tsv(m.path("stepdown.tsv"), navmap.STEPDOWN_HDR, [
            ["2000.0", "%.4f" % a0[0], "%.4f" % a0[1], "%.4f" % a1[0], "%.4f" % a1[1], "150", "180.0", "exec:down:1",
             "step", "150"]])
        m.built = False
        m.ensure()
        Pl = m.plan(P(1.0, 0.0), P(39.0, 0.0), goal_snap=1.0, final_walk=False)
        return Pl
    p80 = two_routes("default", navmap.AGAINST_COST_YD)
    p0 = two_routes("zero", 0.0)
    pp = two_routes("proven", navmap.AGAINST_COST_YD, proven=True)
    check("14b: the short way has an unproven against crossing: with against_cost_yd 80 the long way is planned "
          "(%.0f yd, against_unproven=%d), with 0 the short way (%.0f yd, against_unproven=%d)" % (
              p80.length if p80.ok else -1, getattr(p80, "against_unproven", -1), p0.length if p0.ok else -1,
              getattr(p0, "against_unproven", -1)),
          p80.ok and p0.ok and p80.length > p0.length + 30.0 and getattr(p80, "against_unproven", 1) == 0 and
          getattr(p0, "against_unproven", 0) == 1 and "against_unproven=0" in p80.summary())
    check("14b: a proven crossing (an executor line walked eastward over the step) costs nothing: the short way "
          "(%.0f yd, against_unproven=%d)" % (pp.length if pp.ok else -1, getattr(pp, "against_unproven", -1)),
          pp.ok and pp.length < 45.0 and getattr(pp, "against_unproven", 1) == 0)


def run_tests_13(check, tmp):
    """Round 13 (the Pig and Whistle, 2026-11-15 15:50-16:20): end distance, sightings only stale on notseen, the
    hard target is present, the new executor fields, silent against window roles, rolecheck."""
    import navsim
    # (1) ia_reason and the near rule: began 12.4 yd away, ended 2.4 yd away
    r1 = {"result": "stepsout", "dist_yd": "12.40", "sight_yd": "10.01", "steps": "0", "_end_yd": 2.4}
    t1 = ia_reason(r1)
    check("13: ia_reason names both distances (%s)" % t1, "began 12.4" in t1 and "ended 2.4" in t1)
    check("13: the near rule uses the end distance (%.1f)" % ia_end_yd(r1), ia_end_yd(r1) <= NOTSEEN_NEAR_YD)
    r1b = {"result": "notseen", "dist_yd": "2.60", "sight_yd": "0.00", "steps": "0", "_end_yd": 9.0}
    check("13: a call that did not walk keeps dist_yd (%.1f)" % ia_end_yd(r1b), abs(ia_end_yd(r1b) - 2.6) < 1e-6)
    w = navsim.load_world("room6")
    m, md = navsim.sim_setup(w, fresh=True)
    write_targets(m, navsim.sim_targets(w))
    m.ensure()
    alt = w.to_pct(20.0, 18.0)
    end = w.to_pct(20.0, 15.6)

    class _Stub(object):
        kind = "stub"
        dry_run = False

        def __init__(self, answers):
            self.answers = list(answers)
            self.calls = []

        def clock(self):
            return 0.0

        def interact(self, npc_id, x, y, mode="close", **kw):
            self.calls.append((str(npc_id), kw))
            a = self.answers.pop(0) if self.answers else {"result": "notseen"}
            line = "interact2 result=%s npc=%s %s" % (a["result"], npc_id, " ".join(
                "%s=%s" % kv for kv in sorted(a.items()) if kv[0] != "result"))
            d = navmap.parse_result_line(line)
            d["line"] = line
            return d
    cfg = default_config()
    st1 = _Stub([{"result": "stepsout", "dist_yd": "12.40", "sight_yd": "10.01", "steps": "0",
                  "pos": "%.4f,%.4f" % end, "target": "101"}])
    d1 = Driver(m, st1, Log(os.path.join(tmp, "13a.log"), echo=False), cfg, md)
    d1.pos = (w.to_pct(20.0, 5.0)[0], w.to_pct(20.0, 5.0)[1], 0.0)
    r_, res_ = d1.do_interact("101", alt, "t13", max_steps=0, sight=0)
    check("13: do_interact computes the end distance from pos= (%.1f yd, began %s)" % (
        res_.get("_end_yd", -1), res_.get("dist_yd")), abs(res_.get("_end_yd", -1) - 2.4) < 0.15)
    # (2) visit_from_sighting: only notseen marks the sighting stale
    for word, want_stale in (("stepsout", False), ("blocked", False), ("notseen", True)):
        m2, md2 = navsim.sim_setup(w, fresh=True)
        write_targets(m2, navsim.sim_targets(w))
        m2.ensure()
        s_ = w.to_pct(20.0, 15.2)
        navmap.log_sighting(m2, "101", s_[0], s_[1], 90.0, 60, 18, "test")
        d2 = Driver(m2, _Stub([]), Log(os.path.join(tmp, "13b.log"), echo=False), cfg, md2)
        d2.pos = (s_[0], s_[1], 0.0)
        d2.go_to = lambda *a, **k: ("arrived", "")
        d2.seen_calls = (lambda wd: (lambda *a, **k: (wd, {"result": wd, "dist_yd": "3.0", "target": "0",
                                                          "_end_yd": 2.5})))(word)
        t101 = [q for q in read_targets(m2) if q["npc_id"] == "101"][0]
        d2.visit_from_sighting(t101, d2.new_budget(), "t13")
        stale = any(r__["src"].startswith("stale") for r__ in navmap.read_tsv(m2.path("sightings.tsv")))
        check("13: visit_from_sighting %s -> sighting %s" % (word, "stale" if stale else "kept"), stale == want_stale)
    # (3) notseen 2.6 yd away with target= the wanted id -> unreached; another id -> not_found
    for tid, want in (("101", "unreached"), ("999", "not_found")):
        m3, md3 = navsim.sim_setup(w, fresh=True)
        write_targets(m3, navsim.sim_targets(w))
        st3 = _Stub([{"result": "notseen", "dist_yd": "2.60", "sight_yd": "0.00", "steps": "0", "seen": "0",
                      "target": tid, "soft": "0", "sight_state": "noid"}] * 6)
        c3 = default_config()
        c3["explore_enabled"] = False
        d3 = Driver(m3, st3, Log(os.path.join(tmp, "13c.log"), echo=False), c3, md3)
        d3.pos = (w.to_pct(20.0, 15.4)[0], w.to_pct(20.0, 15.4)[1], 0.0)
        d3.go_to = lambda *a, **k: ("arrived", "")
        t101 = [q for q in read_targets(m3) if q["npc_id"] == "101"][0]
        d3._targets = read_targets(m3)
        stt, lst, rsn = d3.visit(t101)
        check("13: notseen at 2.6 yd with target=%s -> %s (got %s: %s)" % (tid, want, stt, rsn[:80]), stt == want)
    # (3b) the same notseen at 2.6 yd after a refused approach (key only): unreached, not "absent"
    m3b, md3b = navsim.sim_setup(w, fresh=True)
    write_targets(m3b, navsim.sim_targets(w))
    st3b = _Stub([{"result": "notseen", "dist_yd": "2.60", "sight_yd": "0.00", "steps": "0", "seen": "0",
                   "target": "0", "soft": "0"}] * 6)
    c3b = default_config()
    c3b["explore_enabled"] = False
    d3b = Driver(m3b, st3b, Log(os.path.join(tmp, "13d.log"), echo=False), c3b, md3b)
    d3b.pos = (w.to_pct(20.0, 15.4)[0], w.to_pct(20.0, 15.4)[1], 0.0)
    d3b.go_to = lambda *a, **k: ("arrived", "")
    d3b.approach_block = lambda *a, **k: "water on the line (test water, 1.0,1.0)"
    t101 = [q for q in read_targets(m3b) if q["npc_id"] == "101"][0]
    d3b._targets = read_targets(m3b)
    stt, lst, rsn = d3b.visit(t101)
    check("13: a key-only call after a refused approach -> unreached, reason water / not judged absent (got %s: %s)" % (
        stt, rsn[:90]), stt == "unreached" and "absent or on another floor" not in rsn and "not judged absent" in rsn)
    # (4) the new executor fields parse; old lines parse without them
    ln4 = ("interact2 result=silent npc=6089 win=0x0000 itype=0 stand=- steps=0 how=hardkey presses=1 clicks=0 "
           "dist_yd=2.55 target=6089 soft=0 sight_state=key_in_reach pos=76.8,52.7 facing=10.0 hard_presses=2 "
           "key_err=- range=0x0021 wrong_skipped=1")
    d4 = navmap.parse_result_line(ln4)
    x4 = ia_extra(d4)
    x5 = ia_extra(navmap.parse_result_line("interact2 result=notseen npc=1 dist_yd=3.0 target=0 soft=0"))
    check("13: new fields parse (%s), old lines without them parse (%s)" % (x4, x5),
          x4 == {"hard_presses": 2, "key_err": None, "range": 0x21, "wrong_skipped": 1} and
          x5 == {"hard_presses": 0, "key_err": None, "range": None, "wrong_skipped": 0})
    check("13: silent how=hardkey reason (%s)" % ia_reason(d4), "hard target" in ia_reason(d4) and
          "nothing to say" in ia_reason(d4))
    # (5) silent on a vendor -> failed with the roles reason; silent on questgiver,quest -> silent; rolecheck
    m5, md5 = navsim.sim_setup(w, fresh=True)
    rows5 = navsim.sim_targets(w)
    rows5[0]["roles"] = "vendor"
    rows5[1]["roles"] = "questgiver,quest"
    rows5[2]["roles"] = "questgiver,vendor,quest"
    rows5[2]["state"] = "no_dialogue"
    write_targets(m5, rows5)
    d5 = Driver(m5, _Stub([]), Log(os.path.join(tmp, "13e.log"), echo=False), cfg, md5)
    run5 = {}
    tv, tq = read_targets(m5)[0], read_targets(m5)[1]
    d5.record_target(tv, "silent", "silent", "", run5)
    d5.record_target(tq, "silent", "silent", "", run5)
    check("13: silent on a vendor -> failed with the roles reason (%s / %s); silent on questgiver,quest -> silent (%s)" % (
        tv["state"], tv["reason"][:60], tq["state"]),
        tv["state"] == "failed" and tv["last_result"] == "silent" and "promise a window" in tv["reason"] and
        tq["state"] == "silent" and d5.stats.get("silent_against_roles") == 1)
    rl = rolecheck_lines(m5, cfg)
    check("13: rolecheck names the no_dialogue target with a window role (%s)" % rl,
          len(rl) == 2 and rows5[2]["npc_id"] in rl[1] and "vendor" in rl[1])


def run_tests_114(check, tmp):
    """Section 11.4 (and the round's small points): wide seen ground only, sparse-frame step-downs, the ghost route
    entry column, the walk-back simplification, and the real-data check of the three shop NPCs."""
    import navsim
    # -- settings and the passable rule ---------------------------------------------------------------------------
    cfg = default_config()
    check("11.4: explore_min_clear_yd default 1.5, sight_stand_max_yd 14", cfg["explore_min_clear_yd"] == 1.5 and
          cfg["sight_stand_max_yd"] == 14.0)
    w = navsim.load_world("plaza")
    mw, mdw = navsim.sim_setup(w, fresh=True)
    mw.ensure()
    Driver(mw, None, Log(os.path.join(tmp, "114.log"), echo=False), cfg, mdw)
    c_n, c_w = (500, 500), (501, 500)
    mw.open[c_n] = 0.5
    mw.open[c_w] = 2.0
    pas = mw._passable_fn(True, False)
    check("11.4: an OPEN cell with seen clearance 0.5 is not plannable, 2.0 is (min %.1f)" % mw.explore_min_clear,
          not pas(c_n) and pas(c_w))

    # -- sparse frames: never a drop ---------------------------------------------------------------------------
    def rows_(cyc, n_air=6):
        out = []
        t = 0.0
        x, y = 50.0, 50.0
        for k in range(14):
            air = 4 <= k < 4 + n_air
            out.append({"ms": t, "x": x, "y": y, "facing": 0.0, "speed": 7.0,
                        "flags1": 0x20007 | ((1 << navmap.F1_FALLING) if air else 0) | (1 << 14), "flags2": 0,
                        "idx": "1", "cross_yd": 0.0, "keys": "W", "cycle_ms": cyc})
            t += cyc
            x += 7.0 * cyc / 1000.0 / mw.sx
        return out
    ep_fast, _ = navmap.detect_stepdowns(mw, rows_(100.0))
    ep_slow, _ = navmap.detect_stepdowns(mw, rows_(400.0, 3))
    check("11.4 sparse frames: a long FALLING run at 100 ms cycles is a drop (%s); at 400 ms cycles it is stairs, never "
          "a drop (%s)" % ([e["kind"] for e in ep_fast], [e["kind"] for e in ep_slow]),
          [e["kind"] for e in ep_fast] == ["drop"] and [e["kind"] for e in ep_slow] == ["stairs"] and
          bool(ep_slow[0].get("sparse")))
    real = os.path.normpath(os.path.join(HERE, "..", "logs", "nav2", "walk2_537.csv"))
    if os.path.exists(real):
        m53 = navmap.NavMap(1453)
        eps, _ = navmap.detect_stepdowns(m53, navmap.read_exec_csv(real))
        print("REAL DATA: walk2_537.csv (door steps at 6-8 fps): episodes %s" % [
            (e["kind"], int(e["longest_ms"]), e.get("sparse")) for e in eps])
        check("11.4 sparse frames: walk2_537.csv gives no drop (%s)" % [e["kind"] for e in eps],
              bool(eps) and not any(e["kind"] == "drop" for e in eps))
    # -- ghost route entry from the column only ------------------------------------------------------------------
    gr = load_ghost_route(1453, 1429)
    check("11.4: ghost route entry from the column (%s, %s)" % (gr and gr["entry"], gr and gr["entry_src"]),
          gr is not None and gr["entry"] == (74.78, 92.96) and "column" in (gr["entry_src"] or ""))
    # -- walk-back simplification --------------------------------------------------------------------------------
    pts = [(k * 0.5, 0.2 * math.sin(k * 0.7)) for k in range(30)] + [(15.0, 5.0)]
    keep = rdp_indices(pts, 0.3)
    dev = 0.0
    for a_, b_ in zip(keep, keep[1:]):
        for q in range(a_ + 1, b_):
            dev = max(dev, navmap.dist_pt_seg(pts[q][0], pts[q][1], pts[a_][0], pts[a_][1], pts[b_][0], pts[b_][1]))
    check("11.4: the walk back is simplified within 0.3 yd of the track (%d of %d points, max %.2f yd)" % (
        len(keep), len(pts), dev), dev <= 0.3 and keep[0] == 0 and keep[-1] == len(pts) - 1 and len(keep) < len(pts))
    # -- addendum 2: navset:iamaxyd:14 before every interact2 with sight; sight = min(12, d - 2) >= 6 ---------------
    lcfg = default_config()
    lcfg["prefix_steps"] = ["anychar", "navchar:22222"]
    lcfg["outdir"] = tmp
    lx = LiveExecutor(lcfg, Log(os.path.join(tmp, "114.log"), echo=False), dry_run=True, mapid=1453)
    import io
    old = sys.stdout
    sys.stdout = io.StringIO()
    try:
        lx.interact(1292, 72.14, 62.21, "close", max_steps=0, sight=9)
        lx.interact(1292, 72.14, 62.21, "close", max_steps=0, sight=0)
    finally:
        sys.stdout = old
    c1, c2 = lx.commands[-2][2], lx.commands[-1][2]
    sys.stdout = io.StringIO()
    try:
        lx.interact(4981, 66.10, 74.20, "close", max_steps=0, sight=12, far_yd=23.0)
    finally:
        sys.stdout = old
    c3 = lx.commands[-1][2]
    sys.stdout = io.StringIO()
    try:
        lx.interact(6001, 10.0, 18.0, "close", max_steps=0, sight=12, face=11.0)
    finally:
        sys.stdout = old
    c5 = lx.commands[-1][2]
    check("11.11: facing call step list (%s)" % c5,
          c5 == "anychar;navchar:22222;navset:iamaxyd:999;navset:iasightclickyd:999;"
                "interact2:6001:10.0000:18.0000:close:0:12:11")
    check("11.7: far limits: navset:iamaxyd:<d+2>;navset:iasightclickyd:<d+2> before interact2 with sight 12 (%s)" % c3,
          c3 == "anychar;navchar:22222;navset:iamaxyd:23;navset:iasightclickyd:23;"
                "interact2:4981:66.1000:74.2000:close:0:12")
    sys.stdout = io.StringIO()
    try:
        lx.look(6, 8)
    finally:
        sys.stdout = old
    check("11.9: look step list (%s)" % lx.commands[-1][2], lx.commands[-1][2] == "anychar;navchar:22222;look:6:8")
    ln9 = ("look result=ok pos=72.2860,60.9680 headings=6 labels=4 clicks=3 seen=4981:212.5:64x19|1292:330.0:58x18 "
           "opened=11096@72.3180,62.5932 unknown=1 part=95.0:34x12 skipped=0 back=1 ms=9120 cam_zoom=0")
    d9 = navmap.parse_result_line(ln9)
    sv9 = navmap.parse_seen(d9["seen"])
    op9 = navmap.parse_wrong_npc(d9["opened"])
    check("11.9: look result parsed (seen %s, opened %s)" % (sv9, op9),
          sv9 == [("4981", 212.5, 64.0, 19.0), ("1292", 330.0, 58.0, 18.0)] and op9 and op9[0][0] == "11096" and
          navmap.parse_seen("-") == [])
    rc_ = default_config()
    check("11.9 settings: ring_tries 0, looks_per_target 2, survey_spacing_yd 25, survey_near_yd 40, survey_again_h 12",
          (rc_["ring_tries"], rc_["looks_per_target"], rc_["survey_spacing_yd"], rc_["survey_near_yd"],
           rc_["survey_again_h"]) == (0, 2, 25.0, 40.0, 12.0))
    check("11.7 settings: seen_max_yd 30, seen_rounds 3, sight_far_max_yd 25, explore_stage_s 0, "
          "ring_route_max_yd 80", (rc_["seen_max_yd"], rc_["seen_rounds"], rc_["sight_far_max_yd"],
                                   rc_["explore_stage_s"], rc_["ring_route_max_yd"]) ==
          (30.0, 3, 25.0, 0.0, 80.0))   # explore_stage_s 0 since 11.11 (stage (b) off)
    check("11.4 addendum 2: interact2 with sight is sent after navset:iamaxyd:14 (%s); without sight not (%s)" % (
        c1, c2), c1 == "anychar;navchar:22222;navset:iamaxyd:14;interact2:1292:72.1400:62.2100:close:0:9" and
        "iamaxyd" not in c2)
    sdrv = Driver(mw, None, Log(os.path.join(tmp, "114.log"), echo=False), dict(cfg, explore_enabled=True), mdw)
    sv = []
    for dd in (5.0, 9.0, 13.5, 15.0):
        a_ = mw.to_pct(20.0, 20.0)
        sdrv.pos = (mw.to_pct(20.0 + dd, 20.0)[0], a_[1], 0.0)
        sdrv.level_restricts = lambda x, y, listed=None: (False, {"ambiguous": False})
        sv.append(sdrv.interact_sight(a_))
    check("11.4 addendum 2: <sight yd> = min(12, d - 2), at least 6, 0 beyond 14 yd (%s)" % sv, sv == [6, 7, 11, 0])

    class _CloseStub(object):
        kind = "stub"
        dry_run = False

        def clock(self):
            return 0.0

        def interact(self, npc_id, x, y, mode="close", **kw):
            line = "interact2 result=window npc=%s win=0x60 stand=%.4f,%.4f,0 closed=0 close_tries=2 close_ms=- " \
                   "pos=%.4f,%.4f facing=0" % (npc_id, x, y, x, y)
            d = navmap.parse_result_line(line)
            d["line"] = line
            return d
    cdrv = Driver(mw, _CloseStub(), Log(os.path.join(tmp, "114c.log"), echo=False), cfg, mdw)
    cdrv.pos = (mw.to_pct(20.0, 20.0)[0], mw.to_pct(20.0, 20.0)[1], 0.0)
    rr, _res = cdrv.do_interact("1101", mw.to_pct(21.0, 20.0), "close test", max_steps=0, sight=0)
    check("11.4 addendum 2: closed=0 -> window counts, one NOTICE, nothing more sent (%s, notices %d)" % (
        rr, cdrv.stats.get("close_unverified", 0)), rr == "window" and cdrv.stats.get("close_unverified", 0) == 1)
    # -- real data, round 11: the canal dock of 14:40 must be refused by the corridor test ----------------------
    md_ = navmap.NavMap(1453)
    dd_ = Driver(md_, None, Log(os.path.join(tmp, "114w.log"), echo=False), default_config(), tmp)
    blk_ = dd_.approach_block((56.1756, 68.7444), (54.99, 69.65))
    real_hz = md_.in_hazard_shape
    md_.in_hazard_shape = lambda x, y: None
    dd_._ab_cache = None        # round 15: the gate's cache belongs to a map state; this test changes the map
    blkw_ = dd_.approach_block((56.1756, 68.7444), (54.99, 69.65))
    md_.in_hazard_shape = real_hz
    print("REAL DATA round 11: corridor 56.1756,68.7444 -> 54.99,69.65: %s; water alone: %s" % (blk_, blkw_))
    check("round 11 real data: the corridor to the canal dock is refused (%s), also by water alone (%s)" % (
        blk_, blkw_), bool(blk_) and bool(blkw_) and blkw_.startswith("water"))
    # -- real data: the three shop NPCs of 11:28 ------------------------------------------------------------------
    m = navmap.NavMap(1453)
    rcfg = default_config()
    rcfg["explore_enabled"] = True
    drv = Driver(m, None, Log(os.path.join(tmp, "114r.log"), echo=False), rcfg, tmp)
    m.ensure()
    start = (72.2860, 60.9680)
    drv.pos = (start[0], start[1], 0.0)
    rows = dict((t["npc_id"], t) for t in read_targets(m))
    spots_all = navmap.load_spots(m)
    all_bad = 0
    info_graph = [0]
    news = 0
    for nid in ("1320", "1292", "1321"):
        t = rows.get(nid)
        if t is None:
            continue
        alt = drv.order_alternatives(t, spots_all.get(nid, []))[0][2]
        opts = drv.stand_choices(alt, spots_all.get(nid, []))
        new = drv.known_does_not_reach(opts)
        news += 1 if new else 0
        ks = drv.known_stand_places(alt) if new else []
        wide = drv.wide_stand_places(alt, [q[3] for q in ks]) if new else []
        bad = 0
        goals = [(q[0], q[1]) for q in ks] + [(q[0], q[1]) for q in wide] + ([] if new else [opts[0]["goal"]])
        for g in goals:
            for ex_ in (False, True):
                P = m.plan(start, g, explore=ex_, goal_snap=0.6, final_walk=False)
                if not P.ok:
                    continue
                for a_, b_ in zip(P.points, P.points[1:]):
                    # round 24: the rule (section 11.4) is about ground the planner routes over CELLS (explore steps,
                    # edge kind "c", flag explore): those may cross unknown ground only where it is OPEN and wide. A
                    # segment made of graph edges replays walked lines (the straight chord between two kept points
                    # may cut the corner of an unclassified 1-yd cell beside the line: data of 02:28-03:34 tonight);
                    # such samples are counted as information only
                    eds_ = set(b_.get("edges") or [])
                    on_cells = "explore" in (b_.get("flags") or []) or "c" in eds_ or not eds_
                    L = m.yd_dist(a_["x"], a_["y"], b_["x"], b_["y"])
                    n = max(1, int(L / 0.25))
                    for k in range(1, n):
                        c = m.cell_of(a_["x"] + (b_["x"] - a_["x"]) * k / n, a_["y"] + (b_["y"] - a_["y"]) * k / n)
                        if m.cls.get(c, navmap.UNKNOWN) == navmap.UNKNOWN and m.open.get(c, 99.0) < 1.5:
                            if on_cells:
                                bad += 1
                            else:
                                info_graph[0] += 1
        all_bad += bad
        print("REAL DATA 11.4: %s %s listed %.2f,%.2f: %s; known-ground stand places within 14 yd: %s; wide seen "
              "ground 6-14 yd: %s; narrow OPEN samples on all their plans: %d" % (
                  nid, t.get("name_en", ""), alt[0], alt[1],
                  "known ground does not reach (stand options %s)" % ", ".join(
                      "%.4f,%.4f" % o["goal"] for o in opts) if new else "old order (reachable stand point)",
                  ", ".join("%.4f,%.4f (%.1f yd, bearing %.0f)" % q for q in ks) or "none",
                  ", ".join("%.4f,%.4f (%.1f yd, bearing %.0f)" % q for q in wide) or "none", bad))
    # round 9: informational only - live data changes (these NPCs have since been visited), so no pass / fail here
    print("INFO 11.4 real data (not a test): %d of 3 shop NPCs get the new order from 72.2860,60.9680; OPEN cells "
          "narrower than 1.5 yd on their plans: %d on segments routed over cells, %d on segments of graph edges "
          "(walked lines; information only)" % (news, all_bad, info_graph[0]))
    check("11.4 real data: no plan of the shop NPCs routes over an OPEN cell narrower than 1.5 yd (%d samples on "
          "explore / cell segments; %d more on segments of walked-line edges, not forbidden by the rule; the rule, "
          "not the data)" % (all_bad, info_graph[0]), all_bad == 0)


def run_tests_12(check, tmp):
    # -- parsers and step lists --------------------------------------------------------------------------------
    d = parse_dialogs_output("navghost: walking as a ghost is allowed for this run\ndialogs release=True accept=False\n")
    check("12: dialogs line parsed (release True, accept False)", d["result"] == "ok" and d["release"] and
          not d["accept"])
    d = navmap.parse_result_line("walk2 result=arrived idx=5/5 pos=74.1,60.2 combat_ms=2310 combat_at=74.2000,59.9000 "
                                 "combat_end=1 log=a.csv")
    check("12: walk2 combat fields parsed", d["combat_ms"] == "2310" and split_nums(d["combat_at"], 2) == [74.2, 59.9]
          and d["combat_end"] == "1")
    cfg = default_config()
    cfg["prefix_steps"] = ["anychar", "navchar:22222"]
    cfg["outdir"] = tmp
    lx = LiveExecutor(cfg, Log(os.path.join(tmp, "12.log"), echo=False), dry_run=True, mapid=1453)
    lx.combatrun = True
    a = lx.command(["walk2:r.txt:9"])[2]
    lx.ghost = True
    b = lx.command(["walk2:r.txt:9"])[2]
    check("12: step lists: run map -> prefix;navset:combatrun:1;step (%s); ghost part -> prefix;navghost;step (%s)" % (
        a, b), a == "anychar;navchar:22222;navset:combatrun:1;walk2:r.txt:9" and
        b == "anychar;navchar:22222;navghost;walk2:r.txt:9")
    cfg2 = default_config()
    cfg2["maps"] = {"1453": {"combat": "run"}}
    m0 = navmap.NavMap(1453)
    lx2 = LiveExecutor(cfg2, Log(os.path.join(tmp, "12.log"), echo=False), dry_run=True, mapid=1453)
    Driver(m0, lx2, Log(os.path.join(tmp, "12.log"), echo=False), cfg2, tmp)
    lx3 = LiveExecutor(default_config(), Log(os.path.join(tmp, "12.log"), echo=False), dry_run=True, mapid=1453)
    Driver(m0, lx3, Log(os.path.join(tmp, "12.log"), echo=False), default_config(), tmp)
    check("12: maps.1453.combat=run switches combatrun on; default stop leaves it off", lx2.combatrun and
          not lx3.combatrun)
    gr = load_ghost_route(1453, 1429)
    check("12: ghost route 1453/1429 loaded (%d points, first %s, last %s, entry %s)" % (
        len(gr["pts"]) if gr else 0, gr and gr["pts"][0], gr and gr["pts"][-1], gr and gr["entry"]),
        gr is not None and gr["pts"][0] == (39.30, 60.50) and gr["pts"][-1] == (32.11, 49.10))

    # -- real data (dev copy of data/nav/1453, read only) -------------------------------------------------------
    m = navmap.NavMap(1453)
    m.ensure()
    av = m.avoid_shapes()
    has = any(abs(s_["x"] - DASHEL[0]) < 1e-3 and abs(s_["y"] - DASHEL[1]) < 1e-3 and s_["r"] == 27 for s_ in av)
    check("12 real data: nogo.tsv has avoid 74.26 59.17 27 (%d avoid shape(s))" % len(av), has)
    if not has:
        return
    P = m.plan((74.2456, 56.7132), (73.4960, 62.1684), goal_snap=3.0)
    nd = _near_yd(m, P.points, DASHEL) if P.ok else -1
    Pd = m.plan((74.2456, 56.7132), (73.4960, 62.1684), goal_snap=3.0, allow_avoid=True)
    print("REAL DATA: plan 74.2456,56.7132 -> 73.4960,62.1684 with the avoid area: %s, %.1f yd, nearest approach to "
          "Dashel %.1f yd (without the area: %.1f yd, nearest %.1f yd)" % (
              P.ok, P.length if P.ok else 0, nd, Pd.length if Pd.ok else 0, _near_yd(m, Pd.points, DASHEL) if Pd.ok
              else -1))
    check("12 real data: the plan north of Dashel -> lower street exists and stays 27 yd from him (%.1f yd route, "
          "nearest %.1f yd)" % (P.length if P.ok else 0, nd), P.ok and nd >= 27.0 and m.route_in_avoid(P.points) is None)
    rows = read_targets(m)
    apply_avoid(m, rows)
    stt = dict((t["npc_id"], t["state"]) for t in rows)
    became = sorted(t["npc_id"] + " " + t.get("name_en", "") for t in rows if t["state"] == AVOID_STATE)
    print("REAL DATA: targets in avoid_area: %s" % (", ".join(became) or "none"))
    check("12 real data: 4961 Dashel Stonefist -> avoid_area (%s); 1333 Gerik Koen not (%s)" % (
        stt.get("4961"), stt.get("1333")), stt.get("4961") == AVOID_STATE and stt.get("1333") != AVOID_STATE)
    drv = Driver(m, None, Log(os.path.join(tmp, "12.log"), echo=False), default_config(), tmp)
    rp = drv.revive_point(CORPSE_TODAY, GATE_1453)
    dc = m.yd_dist(rp["x"], rp["y"], CORPSE_TODAY[0], CORPSE_TODAY[1]) if rp else -1
    dd = m.yd_dist(rp["x"], rp["y"], DASHEL[0], DASHEL[1]) if rp else -1
    print("REAL DATA: revive point for the corpse %.4f,%.4f from the gate %.2f,%.2f: %.4f,%.4f (%s), %.1f yd from the "
          "corpse, %.1f yd from Dashel, %.0f yd by route" % (CORPSE_TODAY + GATE_1453 + (
              rp["x"], rp["y"], rp["tier"], dc, dd, rp["route_yd"])) if rp else "REAL DATA: no revive point")
    check("12 real data: revive point within 25 (or 32) yd of the corpse and outside the 27 yd circle (%.1f / %.1f yd)"
          % (dc, dd), rp is not None and dc <= 32.0 and dd > 27.0)

    # -- corpserun with the scripted executor on a copy of the 1453 data ------------------------------------------
    mc = test_map_copy(os.path.join(HERE, "tmp", "test1453"))
    ccfg = default_config()
    ccfg["prefix_steps"] = ["anychar", "navchar:22222"]
    ccfg["maps"] = {"1453": {"mmscale_out": 21.3, "mmscale_in": 23.7, "combat": "run"}}
    ccfg["corpserun_accept"] = "auto"     # round 40 (RZ1): these cases test the accept itself (default now "look")

    def run_cr(state, name, dialogs=None, walks=None, release_to=None, corpse=CORPSE_TODAY):
        ex = CorpseScript(os.path.join(tmp, "cr_" + name), ccfg, state, dialogs, walks, release_to)
        dv = Driver(mc, ex, Log(os.path.join(tmp, "cr_%s.log" % name), echo=False), ccfg, mc.dir)
        got = None
        try:
            got = dv.corpserun(corpse)
        except HardStop as e:
            got = {"result": "hardstop", "hard": e.result, "msg": e.message}
        return ex, dv, got

    # (a) ghost at the Elwynn graveyard: route leg (arrived at its end, map still 1429), one straight-on leg ->
    # mapchange -> the Stormwind plan to the revive point -> dialogs accept -> navrez -> rest -> walkmode:run
    ex, dv, got = run_cr({"map": 1429, "x": 39.30, "y": 60.50, "dead": True, "ghost": True}, "a",
                         walks=[None, flip_to(1453, GATE_1453[0], GATE_1453[1])])
    r0 = ex.routes[0] if ex.routes else None
    names = [c[0] for c in ex.calls]
    check("12 corpserun (a): ghost route file: map 1429, scale 34.7 23.1, first point = the ghost, then the route, all "
          "run (%s points)" % (len(r0["points"]) if r0 else 0),
          r0 is not None and r0["map"] == 1429 and r0["scale"] == (34.7, 23.1) and
          (r0["points"][0]["x"], r0["points"][0]["y"]) == (39.30, 60.50) and len(r0["points"]) >= 30 and
          all(p_["mode"] == "run" for p_ in r0["points"]))
    w2 = [c[1] for c in ex.calls if c[0] == "walk2"]
    check("12 corpserun (a): every ghost step list is prefix;navghost;step (%s)" % (w2[0][:60] if w2 else "-"),
          bool(w2) and all(c.startswith("anychar;navchar:22222;navghost;") for c in w2) and
          all("combatrun" not in c for c in w2))
    r1 = ex.routes[1] if len(ex.routes) > 1 else None
    hd1 = math.degrees(math.atan2((r1["points"][1]["y"] - r1["points"][0]["y"]) * 23.1,
                                  (r1["points"][1]["x"] - r1["points"][0]["x"]) * 34.7)) % 360 if r1 else -1
    check("12 corpserun (a): arrived at the route's end on map 1429 -> straight-on leg of 10 yd at the last segment's "
          "heading (%.0f deg) -> mapchange" % hd1, r1 is not None and len(r1["points"]) == 2 and abs(hd1 - 233) < 3)
    rp_a = got.get("revive") if got else None
    last_w = ex.routes[-1] if ex.routes else None
    endp = (last_w["points"][-1]["x"], last_w["points"][-1]["y"]) if last_w else (0, 0)
    dca = mc.yd_dist(rp_a["x"], rp_a["y"], CORPSE_TODAY[0], CORPSE_TODAY[1]) if rp_a else -1
    dda = mc.yd_dist(rp_a["x"], rp_a["y"], DASHEL[0], DASHEL[1]) if rp_a else -1
    print("CORPSERUN (a): revive point %s: %.1f yd from the corpse, %.1f yd from Dashel; last route ends %.4f,%.4f; "
          "calls %s" % ("%.4f,%.4f" % (rp_a["x"], rp_a["y"]) if rp_a else "-", dca, dda, endp[0], endp[1],
                        " ".join(n_ for n_ in names if n_ != "hud")))
    sw = [r_ for r_ in ex.routes if r_["map"] == 1453]
    check("12 corpserun (a): Stormwind legs all run on known ground and end at the revive point (%d legs, end %.1f yd "
          "from it)" % (len(sw), mc.yd_dist(endp[0], endp[1], rp_a["x"], rp_a["y"]) if rp_a else -1),
          got.get("result") == "ok" and bool(sw) and rp_a is not None and
          mc.yd_dist(endp[0], endp[1], rp_a["x"], rp_a["y"]) <= 1.2 and dca <= 32.0 and dda > 27.0 and
          all(p_["mode"] == "run" or "explore" in p_["flags"] or "narrow" in p_["flags"]
              for r_ in sw for p_ in r_["points"][1:]))     # round 10: ledges proven at walking pace are walked
    tail = [c for c in ex.calls if c[0] != "hud"][-4:]
    check("12 corpserun (a): dialogs accept=True -> navrez -> stand rez_rest_s -> walkmode:run, summary ok (%s)" % (
        [c[0] if c[0] != "wait" else "wait " + c[1] for c in tail]),
        [c[0] for c in tail] == ["dialogs", "navrez", "wait", "walkmode"] and tail[2][1] == "45" and
        "navghost" not in tail[3][1] and got.get("result") == "ok")
    # (a2) the ghost already at the route's last point (live 2026-11-15): no route leg, one straight-on leg
    ex, dv, got = run_cr({"map": 1429, "x": 32.1048, "y": 49.0984, "dead": True, "ghost": True}, "a2",
                         walks=[flip_to(1453, GATE_1453[0], GATE_1453[1])])
    r0 = ex.routes[0] if ex.routes else None
    check("12 corpserun (a2): ghost at the route's end on 1429 -> no route leg, the first leg is one straight-on leg "
          "(%s points) -> mapchange -> Stormwind plan -> ok (%s)" % (r0 and len(r0["points"]), got.get("result")),
          r0 is not None and r0["map"] == 1429 and len(r0["points"]) == 2 and got.get("result") == "ok" and
          any(r_["map"] == 1453 for r_ in ex.routes))
    # (b) not offered at the revive point: legs of at most 8 yd toward the corpse with dialogs after each
    ex, dv, got = run_cr({"map": 1453, "x": GATE_1453[0], "y": GATE_1453[1], "dead": True, "ghost": True}, "b",
                         dialogs=[False, False, True])
    nd_ = [c[0] for c in ex.calls].count("dialogs")
    rp_b = got.get("revive") if got else None
    after = []
    if rp_b:
        k_ = None
        for i_, r_ in enumerate(ex.routes):
            q_ = r_["points"][-1]
            if mc.yd_dist(q_["x"], q_["y"], rp_b["x"], rp_b["y"]) <= 1.2:
                k_ = i_
        after = ex.routes[k_ + 1:] if k_ is not None else []
    lens = [sum(mc.yd_dist(a_["x"], a_["y"], b_["x"], b_["y"]) for a_, b_ in zip(r_["points"], r_["points"][1:]))
            for r_ in after]
    check("12 corpserun (b): not offered -> legs toward the corpse of at most 8 yd, dialogs after each (dialogs %d, "
          "legs %s), then navrez" % (nd_, ["%.1f" % v for v in lens]),
          nd_ == 3 and len(after) == 2 and all(v <= 8.05 for v in lens) and got.get("result") == "ok")
    # (c) alive: nothing sent
    ex, dv, got = run_cr({"map": 1453, "x": 74.0, "y": 60.0, "dead": False, "ghost": False}, "c")
    check("12 corpserun (c): alive -> nothing sent (calls %s)" % [c[0] for c in ex.calls],
          [c[0] for c in ex.calls] == ["hud"] and got.get("result") == "alive")
    # (d) the body is not released: navrelease first
    ex, dv, got = run_cr({"map": 1453, "x": CORPSE_TODAY[0], "y": CORPSE_TODAY[1], "dead": True, "ghost": False}, "d",
                         walks=[None, flip_to(1453, GATE_1453[0], GATE_1453[1])], release_to=(1429, 39.30, 60.50))
    check("12 corpserun (d): body not released -> navrelease first (with navghost), then the ghost part (%s)" % (
        [c[0] for c in ex.calls][:4]), [c[0] for c in ex.calls][:2] == ["hud", "navrelease"] and
        "navghost" in ex.calls[1][1] and got.get("result") == "ok")
    # (e) ghost far from the ghost route: hard stop, nothing sent
    ex, dv, got = run_cr({"map": 1429, "x": 45.0, "y": 70.0, "dead": True, "ghost": True}, "e")
    check("12 corpserun (e): ghost more than 40 yd from the ghost route -> hard stop ghost_far_from_route, nothing sent "
          "(%s, calls %s)" % (got.get("hard"), [c[0] for c in ex.calls]),
          got.get("hard") == "ghost_far_from_route" and [c[0] for c in ex.calls] == ["hud"])
    # (e2) still on the ghost map after the straight-on legs: hard stop ghost_no_mapchange
    ex, dv, got = run_cr({"map": 1429, "x": 32.1048, "y": 49.0984, "dead": True, "ghost": True}, "e2")
    check("12 corpserun (e2): 5 straight-on legs without a map change -> hard stop ghost_no_mapchange (%s, walks %d)" % (
        got.get("hard"), len(ex.routes)), got.get("hard") == "ghost_no_mapchange" and len(ex.routes) == 5)
    # (f) --dry-run executes nothing
    import subprocess as _sp
    real_run = _sp.run

    def boom(*a_, **k_):
        raise AssertionError("subprocess.run called in a dry run")
    _sp.run = boom
    fcfg = dict(ccfg)
    fcfg["outdir"] = os.path.join(tmp, "dry")
    out_ok = True
    try:
        lx = LiveExecutor(fcfg, Log(os.path.join(tmp, "dry.log"), echo=False), dry_run=True, mapid=1453)
        lx.dry_state = {"map": 1429, "x": 39.30, "y": 60.50, "flags1": 0x20067}
        dvf = Driver(mc, lx, Log(os.path.join(tmp, "dry.log"), echo=False), fcfg, mc.dir)
        import io
        buf = io.StringIO()
        old = sys.stdout
        sys.stdout = buf
        try:
            gotf = dvf.corpserun(CORPSE_TODAY, dry=True)
        finally:
            sys.stdout = old
        txt = buf.getvalue()
    except AssertionError as e:
        out_ok = False
        gotf, txt = {"result": str(e)}, ""
    finally:
        _sp.run = real_run
    check("12 corpserun (f): --dry-run runs no executor, prints the step lists and the planned routes (%s)" % (
        gotf.get("result")), out_ok and gotf.get("result") == "dryrun" and "navghost;walk2:" in txt and
        "PLAN revive point" in txt and "navrez" in txt and "walkmode:run" in txt and not lx.commands == [] and
        all(";" in c[2] for c in lx.commands))


X25_WALK2_GAP = ("walk2 result=blindgap idx=1/3 pos=75.0000,50.0000 facing=0.0 dist_yd=40.00 ms=9100 cycles=60 "
                 "cycle_ms=41/7742 cross_max_yd=0.21 reaims=0 stall=- flags1=0x20007 flags2=0x00000 log=walk2_x25.csv "
                 "arr_err_yd=- turns=0 toggles=0 mmzoom=3 mmset=out mm_src=table keylost=0 combat_ms=0 combat_at=- "
                 "combat_end=0 water=cells=0/0 waterfile=- voidfile=- mm_out=21.30 mm_in=- mm_mode=out walkmode=run "
                 "wd_ms=300 wd_fires=1 wd_refused=0 wd_prio=1 proc_prio=normal blind_how=watchdog blind_gap_ms=7742 "
                 "blind_age_ms=331 blind_jump_yd=30.00 blind_from=60.0000,50.0000 blind_at_ms=8000 blind_keys=W "
                 "blind_stage=capture blind_cross_yd=4.10 blind_why=jump blind_flag=E:/x/logs/nav2/nav_blind.flag")
X25_WALK2_REFUSED = ("walk2 result=blindgap combat_ms=0 combat_at=- combat_end=0 reason=latch (nothing sent; look at the "
                     "character, then delete E:/x/logs/nav2/nav_blind.flag)")


def _tx25_live(dd, script):
    """x25 tests: a LiveExecutor whose _run_once answers from script(steps) (no exe, nothing sent); every run is
    recorded in ex.calls (the step list without the prefix); nav_blind.flag is resolved under dd."""
    class _LiveX25(LiveExecutor):
        def _run_once(self, cmd, shown, timeout):
            steps = cmd[2].split(";")[len(self.prefix):]
            self.calls.append(steps)
            return script(self, steps)
    cfg = default_config()
    cfg.update({"exe": "nav_fake_x25.exe", "outdir": os.path.join(dd, "logs", "nav2"),
                "prefix_steps": ["navchar:123456"]})
    ex = _LiveX25(cfg, Log(os.path.join(dd, "exec.log"), echo=False), mapid=9936)
    ex.calls = []
    ex.blind_here = os.path.join(dd, "wowhelper")
    return ex


def _tx25_script(walk_line, csv_rows=None, ia_line=None):
    def script(ex_, steps):
        names = [s.split(":", 1)[0] for s in steps]
        if "walk2" in names:
            if csv_rows:
                with open(os.path.join(ex_.outdir, "walk2_x25.csv"), "w", encoding="ascii", newline="\n") as f:
                    f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
                    for r_ in csv_rows:
                        f.write("%d,%.4f,%.4f,0.0,9.1,0x20007,0x0,1,0.10,W,40\n" % r_)
            return walk_line + "\n"
        if "interact2" in names:
            return (ia_line or "interact2 result=window npc=1 win=0x1 stand=55.0,50.0,0.0 pos=55.0,50.0") + "\n"
        if "walkmode" in names:
            return "walkmode result=ok state=run how=probe\n"
        if "hud" in names:
            return "hud result=ok map=9936 pos=%s facing=0.0 hash=123456 flags1=0x20007 speed=0.000\n" % (
                getattr(ex_, "x25_pos", "55.0000,50.0000"))
        if "navmmzoom" in names:
            return "navmmzoom result=ok\n"
        if "look" in names:
            return "look result=ok seen=0 opened=- pos=55.0,50.0\n"
        return ""
    return script


def run_tests_x25(check, tmp):
    """x25 (executor round 25): blindgap from a walk leg (hard stop, own message, no walkmode:run after it, the leg's
    csv ingested); the executor's refusal line (hard stop, nothing ingested, no position taken); nav_blind.flag before
    a command and before a sending step; blindgap of another step; the parser with round 25's new fields."""
    import inspect

    class _Cap(object):
        def __init__(self):
            self.text = []

        def write(self, s):
            self.text.append(str(s))

        def flush(self):
            pass

    def go_with(name, walk_line, csv_rows):
        mm, ex0, dv, lp, dd, _b = _t36_setup(tmp, "x25_" + name, False, ())
        ex = _tx25_live(dd, _tx25_script(walk_line, csv_rows))
        dv.ex = ex
        hn = os.path.join(dd, "HUMAN_NEEDED.txt")
        cap = _Cap()
        old = sys.stdout
        sys.stdout = cap
        try:
            rc = go_command(dv, mm, 180.0, 50.0, hn, False)
        finally:
            sys.stdout = old
        return mm, ex, dv, dd, hn, rc, "".join(cap.text)

    def read(p):
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                return f.read()
        except (OSError, IOError):
            return ""

    # ---------------- (a) blindgap from a walk leg ----------------
    rows = [(k * 100, 55.0 + 0.2 * k, 50.0) for k in range(26)] + [(8000 + k * 40, 75.0, 50.0) for k in range(3)]
    mm, ex, dv, dd, hn, rc, out = go_with("leg", X25_WALK2_GAP, rows)
    names = [[s.split(":", 1)[0] for s in c_] for c_ in ex.calls]
    wi = [k for k, n_ in enumerate(names) if "walk2" in n_]
    after = names[wi[0] + 1:] if wi else ["no walk2"]
    legs = read(os.path.join(dd, "legs.tsv"))
    walked = read(os.path.join(dd, "walked.tsv"))
    run_id = "exec:%s:%d" % (dv.session, dv.leg_no)
    check("x25 a: a walk2 blindgap ends the go: rc %d, one walk2 (%d), no executor step after it (%s), HARD STOP "
          "(blindgap) printed" % (rc, len(wi), after),
          rc == 3 and len(wi) == 1 and after == [] and "HARD STOP (blindgap): " in out)
    check("x25 a: the message says what happened and what to do (%s)" % out.strip()[:260],
          "let go of every key after a capture gap during walk2" in out and "gap 7742 ms" in out and
          "Look at the character first" in out and "nav_blind.flag" in out and "result line: walk2 result=blindgap"
          in out)
    check("x25 a: no walkmode:run (restore_run) after it: blindgap is a no-send stop (%s)" % (
        "blindgap" in NO_SEND_STOPS), "blindgap" in NO_SEND_STOPS and "blindgap" in HARD_RESULTS and
          not any("walkmode" in n_ for n_ in after))
    check("x25 a: the leg's csv was ingested (legs.tsv row blindgap: %s; walked rows of %s: %s), the position is the "
          "fresh pos= (%s)" % ("\tblindgap\t" in legs, run_id, run_id in walked, dv.pos[:2] if dv.pos else None),
          "\tblindgap\t" in legs and run_id in walked and dv.pos is not None and abs(dv.pos[0] - 75.0) < 1e-6)
    sl_p = os.path.join(dd, "safety_latch.json")
    check("x25 a: safety_latch.json names blindgap (%s, no legacy hn %s); the executor is latched (%s)" % (
        read(sl_p).strip()[:80], not os.path.exists(hn), (ex.blind or {}).get("step")),
          '"code": "blindgap"' in read(sl_p) and not os.path.exists(hn) and (ex.blind or {}).get("step") == "walk2")
    n0 = len(ex.calls)
    try:
        ex.hud()
        got = "ran"
    except HardStop as e_:
        got = e_.result
    check("x25 a: after the latch even a hud read is not run (%s, calls %d -> %d)" % (got, n0, len(ex.calls)),
          got == "blindgap" and len(ex.calls) == n0)
    lines_ = [ln_ for ln_ in read(os.path.join(dd, "drive.log")).splitlines() if "restore" in ln_ or "walkmode:run" in ln_]
    check("x25 a: drive.log shows no walkmode:run attempt (%s)" % lines_[-2:], not lines_)

    # ---------------- (a) the refusal line ----------------
    mm2, ex2, dv2, dd2, hn2, rc2, out2 = go_with("refused", X25_WALK2_REFUSED, None)
    names2 = [[s.split(":", 1)[0] for s in c_] for c_ in ex2.calls]
    wi2 = [k for k, n_ in enumerate(names2) if "walk2" in n_]
    legs2 = read(os.path.join(dd2, "legs.tsv"))
    check("x25 a: the refusal line ends the go at once: rc %d, no step after it (%s), no legs.tsv row (%s), the "
          "position not taken from it (%s)" % (rc2, names2[wi2[0] + 1:] if wi2 else "-", "blindgap" in legs2,
                                                dv2.pos[:2] if dv2.pos else None),
          rc2 == 3 and len(wi2) == 1 and names2[wi2[0] + 1:] == [] and "blindgap" not in legs2 and
          dv2.pos is not None and abs(dv2.pos[0] - 55.0) < 1e-6)
    check("x25 a: its message names the refusal (%s)" % out2.strip()[:200],
          "HARD STOP (blindgap): " in out2 and "the executor refused walk2 and sent nothing (reason=latch" in out2 and
          not os.path.exists(os.path.join(ex2.outdir, "walk2_x25.csv")))

    # ---------------- (a) blindgap of another step / a refused look: raised at once ----------------
    dd3 = os.path.join(tmp, "x25_other")
    os.makedirs(os.path.join(dd3, "logs", "nav2"), exist_ok=True)
    ex3 = _tx25_live(dd3, _tx25_script("walk2 result=arrived idx=1/1 pos=55.0,50.0 log=x.csv",
                                       ia_line="interact2 result=blindgap npc=7 pos=55.1,50.0 facing=0.0 steps=1 "
                                               "wd_ms=300 wd_fires=1 wd_refused=0 wd_prio=1 proc_prio=normal "
                                               "blind_how=watchdog blind_gap_ms=900 blind_why=notresumable"))
    try:
        ex3.interact(7, 55.0, 50.0)
        g3 = "returned"
    except HardStop as e_:
        g3 = e_.result + ": " + e_.message
    check("x25 a: an interact2 blindgap raises at once (%s)" % g3[:160],
          g3.startswith("blindgap: the executor let go of every key after a capture gap during interact2") and
          (ex3.blind or {}).get("step") == "interact2")
    ex4 = _tx25_live(dd3, lambda ex_, steps: "look result=blindgap reason=latched (nothing sent; look at the "
                                             "character, then delete E:/x/nav_blind.flag)\n")
    try:
        ex4.look(6, 8)
        g4 = "returned"
    except HardStop as e_:
        g4 = e_.result + ": " + e_.message
    check("x25 a: a refused look raises at once (%s)" % g4[:120],
          g4.startswith("blindgap: the executor refused look and sent nothing (reason=latched"))
    e5 = blind_first(ex3, HardStop("fallinconsistent", "FALLING for 900 ms"))
    e6 = blind_first(_tx25_live(dd3, _tx25_script("")), HardStop("wedged", "x"))
    check("x25 a: a later hard stop is reported as blindgap when the executor saw one (%s / %s)" % (
        e5.result, e6.result), e5.result == "blindgap" and "then stopped with fallinconsistent" in e5.message and
          e6.result == "wedged")
    res_c = navmap.parse_result_line(X25_WALK2_GAP)
    try:
        dv.check_combat(dict(res_c, combat_end="1"), "x25")
        g7 = "no flee"
    except CombatSeen:
        g7 = "flee"
    check("x25 a: check_combat does not flee on a blindgap line (%s)" % g7, g7 == "no flee")

    # ---------------- (b) nav_blind.flag before a command and before a sending step ----------------
    dd8 = os.path.join(tmp, "x25_flag")
    ex8 = _tx25_live(dd8, _tx25_script("walk2 result=arrived idx=1/1 pos=55.0,50.0 log=x.csv"))
    flag = blind_flag_paths(ex8.outdir, ex8.blind_here)[0]
    check("x25 b: the flag path is <wowhelper>/../logs/nav2/nav_blind.flag (%s), one path when outdir is that folder "
          "(%d)" % (flag, len(blind_flag_paths(ex8.outdir, ex8.blind_here))),
          os.path.normcase(flag) == os.path.normcase(os.path.join(dd8, "logs", "nav2", "nav_blind.flag")) and
          len(blind_flag_paths(ex8.outdir, ex8.blind_here)) == 1)
    none0 = blind_start_refusal("go", ex8, False)
    with open(flag, "w", encoding="ascii", newline="\n") as f:
        f.write("blindgap 2026-11-27 05:59:00 step=walk2 pos=62.1000,52.0000 blind_gap_ms=7742 (written by "
                "nav_r25.exe; look at the character, then delete this file)\n")
    msgs = dict((c_, blind_start_refusal(c_, ex8, False)) for c_ in BLIND_START_CMDS + ("plan", "status", "seed"))
    check("x25 b: with the flag every sending command refuses (%s), the others do not (%s); without it none (%s)" % (
        sorted(c_ for c_, v_ in msgs.items() if v_), sorted(c_ for c_, v_ in msgs.items() if not v_), none0),
          all(msgs[c_] for c_ in BLIND_START_CMDS) and not any(msgs[c_] for c_ in ("plan", "status", "seed")) and
          none0 is None)
    mg = msgs["go"] or ""
    check("x25 b: the refusal text (%s)" % mg[:230],
          mg.startswith("HARD STOP (blindgap): refusing to start go: ") and "step=walk2 pos=62.1000,52.0000" in mg and
          "then delete %s" % flag in mg)
    sim_ = type("SimX25", (), {"kind": "sim", "outdir": ex8.outdir, "blind_here": ex8.blind_here})()
    check("x25 b: a dry run and the simulator do not refuse (%s, %s); exit code %d" % (
        blind_start_refusal("go", ex8, True), blind_start_refusal("go", sim_, False), BLIND_EXIT),
          blind_start_refusal("go", ex8, True) is None and blind_start_refusal("go", sim_, False) is None and
          BLIND_EXIT == 3)
    src_ = inspect.getsource(main)
    i_b, i_c, i_h = (src_.find("blind_start_refusal(args.cmd, ex, args.dry_run)"),
                     src_.find('if args.cmd == "corpserun":'), src_.find("safety_latch.evaluate("))
    check("x25 b: main checks the flag before corpserun and before safety_latch.evaluate (%d < %d < %d), returns "
          "BLIND_EXIT" % (i_b, i_c, i_h), 0 < i_b < i_c < i_h and "return BLIND_EXIT" in src_[i_b:i_c])
    h8 = ex8.hud()
    try:
        ex8.walk(os.path.join(dd8, "r.txt"), 10.0)
        g8 = "walked"
    except HardStop as e_:
        g8 = e_.result + ": " + e_.message
    names8 = [[s.split(":", 1)[0] for s in c_] for c_ in ex8.calls]
    check("x25 b: with the flag a hud read still runs (%s), a walk2 is not run (%s; runs %s)" % (
        h8.get("ok"), g8[:140], names8), h8.get("ok") is True and g8.startswith("blindgap: ") and
          "exists" in g8 and names8 == [["hud"]])
    os.remove(flag)
    try:
        ex8.hud()
        g9 = "ran"
    except HardStop as e_:
        g9 = e_.result
    check("x25 b: once refused for the flag the process stays latched after the file is gone (%s)" % g9,
          g9 == "blindgap")

    # ---------------- (c) the parser with round 25's fields ----------------
    wd = " wd_ms=300 wd_fires=0 wd_refused=0 wd_prio=1 proc_prio=normal"
    gap = (" wd_taps_clamped=2 wd_late_fires=0 blind_how=watchdog blind_gap_ms=2063 blind_age_ms=330 "
           "blind_jump_yd=3.31 blind_from=50.6187,50.0000 blind_at_ms=5216 blind_keys=W blind_stage=idle "
           "blind_resumed=1 blind_resumed_at=2350/2061ms/3.19yd/0.00yd/W/idle blind_cross_yd=0.00 wd_selftest=2000")
    real = [
        "walk2 result=stall idx=3/7 pos=55.9600,69.3000 facing=271.5 dist_yd=12.4 ms=4210 cycles=40 cycle_ms=98/140 "
        "cross_max_yd=0.42 reaims=1 stall=55.9610,69.2950,271.5 flags1=0x20007 flags2=0x0 log=walk2_3.csv",
        "walk2 result=softseen idx=4/10 pos=64.0636,72.8292 facing=225.1 dist_yd=7.73 ms=1743 cycles=36 cycle_ms=47/400 "
        "cross_max_yd=0.14 reaims=0 stall=- flags1=0x24007 flags2=0x04010 log=../logs/nav2/walk2_3191.csv "
        "combat_ms=0 combat_at=- combat_end=0",
        "interact2 result=window npc=5503 win=0x0020 itype=3 stand=55.6196,85.4268,334.0 steps=0 how=key presses=1 "
        "pos=55.6196,85.4268 facing=334.0 seen=1 blind_yd=0.00 clicked_target=0 wrong_npc=- seen_ids=-",
        "face2 result=ok facing=334.0 err=-4.0 presses=1 turn_rate=0.2043",
        "softwait result=window npc=5503 waited_ms=61 pos=55.6196,85.4268 soft_ids=5503",
        "backoff result=done moved_yd=1.52 pos=56.0000,70.0000 facing=90.0 keylost=0 keyprobe_combat=0",
        "walkmode result=ok state=run how=probe",
        "look result=ok seen=2 opened=- pos=55.0,50.0 soft_ids=5503,5504"]
    bad = []
    for ln_ in real:
        d0 = navmap.parse_result_line(ln_)
        for tail_ in (wd, wd + gap):
            d1 = navmap.parse_result_line(ln_ + tail_)
            lost = [k_ for k_ in d0 if k_ != "raw" and d1.get(k_) != d0[k_]]
            if lost or d1["result"] != d0["result"] or d1["step"] != d0["step"] or \
                    find_result(ln_ + tail_ + "\n", d0["step"]) is None:
                bad.append((d0["step"], lost))
    check("x25 c: %d real result lines with the round 25 fields appended keep every field they had (bad %s)" % (
        len(real), bad), not bad and len(real) == 8)
    newk = set(k_ for k_ in navmap.parse_result_line("x result=y" + wd + gap) if k_ not in ("step", "raw", "result"))
    newk |= set(["blind_why", "blind_after", "blind_series", "wd_late", "blind_nofresh_reads", "blind_flag",
                 "soft_ids"])
    srcs = ""
    for fn_ in (os.path.abspath(navdrive.__file__), os.path.abspath(navmap.__file__)):
        with open(fn_, encoding="ascii", errors="replace") as f:
            srcs += f.read()
    read_keys = [k_ for k_ in sorted(newk) if ('get("%s"' % k_) in srcs or ('["%s"]' % k_) in srcs]
    check("x25 c: none of the %d new field names is read by navdrive / navmap outside the x25 code (read: %s)" % (
        len(newk), read_keys), set(read_keys) <= set(["blind_gap_ms", "blind_jump_yd", "blind_after", "blind_why",
                                                      "soft_ids"]))     # round 23 field, read by navtalk_fix5
    d_ = navmap.parse_result_line(X25_WALK2_REFUSED)
    check("x25 c: the refusal line parses as result blindgap, reason latch, no pos / log (%s %s %s %s)" % (
        d_.get("result"), d_.get("reason"), d_.get("pos"), d_.get("log")),
          d_["result"] == "blindgap" and d_["reason"] == "latch" and "pos" not in d_ and "log" not in d_ and
          blind_refusal(d_) and not blind_refusal(navmap.parse_result_line(X25_WALK2_GAP)))
    dq = navmap.parse_result_line("walk2 result=blindgap idx=1/2 pos=? facing=? log=walk2_9.csv blind_how=cycle")
    check("x25 c: pos=? (no frame) gives no position (%s)" % split_nums(dq.get("pos"), 2),
          split_nums(dq.get("pos"), 2) is None)


class _R1Map(object):
    """rule1_driver tests: the geometry of a map with scale (sx, sy) and nothing else."""

    def __init__(self, sx=2.0, sy=2.0):
        self.sx, self.sy = sx, sy

    def to_yd(self, x, y):
        return (x * self.sx, y * self.sy)

    def to_pct(self, wx, wy):
        return (wx / self.sx, wy / self.sy)

    def yd_dist(self, x0, y0, x1, y1):
        return math.hypot((x1 - x0) * self.sx, (y1 - y0) * self.sy)


def rule1_walk_outside(m, pts, centres, near_yd=RULE1_NEAR_YD, tol=0.01):
    """rule1_driver tests: [(index, yd)] of walk segments with a part farther than near_yd + tol from every centre
    (map x, y); sampled every 0.05 yd."""
    bad = []
    for i in range(1, len(pts)):
        if pts[i].get("mode", "walk") == "run":
            continue
        A = m.to_yd(pts[i - 1]["x"], pts[i - 1]["y"])
        B = m.to_yd(pts[i]["x"], pts[i]["y"])
        L = math.hypot(B[0] - A[0], B[1] - A[1])
        n = max(1, int(L / 0.05))
        worst = 0.0
        for j in range(n + 1):
            x, y = A[0] + (B[0] - A[0]) * j / float(n), A[1] + (B[1] - A[1]) * j / float(n)
            d = min([math.hypot(x - m.to_yd(*c)[0], y - m.to_yd(*c)[1]) for c in centres] or [1e9])
            worst = max(worst, d)
        if worst > near_yd + tol:
            bad.append((i, round(worst, 2)))
    return bad


def run_tests_r1(check, tmp):
    """rule1_driver: rule1_modes (stand, leave, go, the 3.0 yd split, min_piece, the two exceptions, copies only);
    Driver.exec_modes off = today's (the same list), on = rule1_exec with its log line and counters; a go and a visit on
    group 36's road with the switch off and on (route files the executor got; whose position exec_modes was given); a
    step-down climbed against its direction beside water keeps its walk under the exception and is listed; the plan CLI
    path (source check)."""
    m = _R1Map(1.0, 1.0)

    def P(x, y, mode="run", flags=(), why=None):
        q = {"x": float(x), "y": float(y), "mode": mode, "flags": list(flags), "tol": None}
        if why:
            q["why"] = why
        return q

    def modes(pts):
        return ["%s@%.2f,%.2f" % (q["mode"], q["x"], q["y"]) for q in pts]

    # ---------------- (a) rule1_modes ----------------
    vis = [P(0, 0, "walk"), P(20, 0), P(26, 0), P(30, 0, "walk", ("narrow",), "npc")]
    snap = repr(vis)
    o, inf = rule1_modes(m, vis, (30.0, 0.0))
    check("r1 a: visit: the 4 yd npc walk is cut to the last 3.0 yd (a point at 27,0 run; %s; split %d, kept npc %.2f, "
          "run %s); the input list is not changed" % (modes(o), inf["split"], inf["kept_yd"]["npc"], inf["run_yd"]),
          modes(o) == ["run@0.00,0.00", "run@20.00,0.00", "run@26.00,0.00", "run@27.00,0.00", "walk@30.00,0.00"] and
          inf["split"] == 1 and abs(inf["kept_yd"]["npc"] - 3.0) < 1e-6 and abs(inf["run_yd"].get("npc", 0) - 1.0) < 1e-6
          and repr(vis) == snap and o[-1].get("flags") == ["narrow"] and o[3]["flags"] == ["narrow"] and
          not rule1_walk_outside(m, o, [(30.0, 0.0)]))
    o, inf = rule1_modes(m, vis, None)
    check("r1 a: go (no stand): every walk segment run (%s)" % modes(o),
          all(q["mode"] == "run" for q in o) and len(o) == len(vis) and inf["run_pts"] == 1)
    # fix round 2: the circle is the NPC's position, not the stand
    vis2 = [P(0, 0, "walk"), P(20, 0), P(26, 0), P(30, 0, "walk", ("narrow", "stop"), "npc")]
    o, inf = rule1_modes(m, vis2, (30.0, 5.0))
    o2, inf2 = rule1_modes(m, vis2, (32.0, 0.0))
    check("r1 a2: NPC 5 yd off the stand: the leg runs all the way to the stand, the last point keeps its flags (%s, "
          "%s); NPC 2 yd past the stand on the line: walk only the last 1 yd (%s)" % (
              modes(o), o[-1]["flags"], modes(o2)),
          [q["mode"] for q in o] == ["run"] * 4 and o[-1]["flags"] == ["narrow", "stop"] and inf["split"] == 0 and
          inf["kept_yd"]["npc"] == 0.0 and
          modes(o2) == ["run@0.00,0.00", "run@20.00,0.00", "run@26.00,0.00", "run@29.00,0.00", "walk@30.00,0.00"] and
          o2[-1]["flags"] == ["narrow", "stop"] and not rule1_walk_outside(m, o2, [(32.0, 0.0)]))
    lv = [P(0, 0, "walk"), P(4, 0, "walk", (), "leave"), P(20, 0), P(24, 0, "walk", ("narrow", "stop"), "npc")]
    o, inf = rule1_modes(m, lv, (24.0, 0.0))
    check("r1 a: fix round 2: a leave piece runs from the first point; the npc walk of the same leg cut at 21 yd (%s, "
          "kept %s); the added point has no stop" % (modes(o), inf["kept_yd"]),
          modes(o) == ["run@0.00,0.00", "run@4.00,0.00", "run@20.00,0.00", "run@21.00,0.00",
                       "walk@24.00,0.00"] and inf["kept_yd"]["leave"] == 0.0 and
          "stop" not in o[3]["flags"] and o[4]["flags"] == ["narrow", "stop"] and
          not rule1_walk_outside(m, o, [(24.0, 0.0)]))
    sh = [P(0, 0, "walk"), P(2.5, 0, "walk", (), "npc")]
    o, inf = rule1_modes(m, sh, (2.5, 0.0))
    check("r1 a: a leg shorter than 3 yd to the stand stays walk (%s)" % modes(o),
          modes(o) == ["run@0.00,0.00", "walk@2.50,0.00"] and inf["split"] == 0)
    two = [P(0, 0, "walk"), P(7, 0, "walk", (), "leave")]
    o, inf = rule1_modes(m, two, (7.0, 0.0))
    two2 = [P(0, 0, "walk"), P(6.2, 0, "walk", (), "leave")]
    o2, inf2 = rule1_modes(m, two2, (6.2, 0.0))
    check("r1 a: fix round 2: a short leg from a stand to the next NPC: one walk part at the NPC only (%s; %s)" % (
        modes(o), modes(o2)),
          modes(o) == ["run@0.00,0.00", "run@4.00,0.00", "walk@7.00,0.00"] and
          modes(o2) == ["run@0.00,0.00", "run@3.20,0.00", "walk@6.20,0.00"] and
          not rule1_walk_outside(m, o, [(7.0, 0.0)]) and not rule1_walk_outside(m, o2, [(6.2, 0.0)]))
    mp = [P(0, 0, "walk"), P(3.1, 0, "walk", (), "npc")]
    o, inf = rule1_modes(m, mp, (3.1, 0.0))
    check("r1 a: min_piece: a 0.1 yd run piece is not made, the walk shrinks to 2.8 yd (%s)" % modes(o),
          modes(o) == ["run@0.00,0.00", "run@0.30,0.00", "walk@3.10,0.00"] and
          not rule1_walk_outside(m, o, [(3.1, 0.0)]))
    side = [P(0, 0, "walk"), P(10, 0, "walk", (), "connector"), P(10, 2)]
    o, inf = rule1_modes(m, side, (5.0, 2.5))
    check("r1 a: a connector walk passing the stand: walk only inside the 3.0 yd circle (%s)" % modes(o),
          [q["mode"] for q in o] == ["run", "run", "walk", "run", "run"] and
          not rule1_walk_outside(m, o, [(5.0, 2.5)]))
    ws = [P(0, 0, "walk"), P(10, 0), P(14, 0, "walk", ("narrow", "stop"), "connector"), P(40, 0)]
    calls = []

    def wfun(a, b):
        calls.append((a["x"], b["x"]))
        return (12.0, 0.0) if (a["x"], b["x"]) == (10.0, 14.0) else None
    o, inf = rule1_modes(m, ws, None, water_step=wfun)
    check("r1 a: exception water_step: the segment keeps walk narrow stop, listed with its place and yards (%s, %s)" % (
        modes(o), inf["exc"]),
        [q["mode"] for q in o] == ["run", "run", "walk", "run"] and o[2] is ws[2] and len(inf["exc"]) == 1 and
        inf["exc"][0]["kind"] == RULE1_WATER_STEP and inf["exc"][0]["place"] == (12.0, 0.0) and
        abs(inf["exc"][0]["yd"] - 4.0) < 1e-6 and calls == [(10.0, 14.0)])
    sj = [P(0, 0, "walk"), P(5, 0, "run", ("jump", "slow")), P(8, 0, "walk"), P(9, 0, "walk", ("jump", "slow")),
          P(14, 0, "walk", (), "connector"), P(20, 0)]
    o, inf = rule1_modes(m, sj, None)
    check("r1 a: exception slow_jump: the stretch between two slow jump points stays walk, a walk after them is run "
          "(%s, %s)" % (modes(o), [e["kind"] for e in inf["exc"]]),
          [q["mode"] for q in o] == ["run", "run", "walk", "walk", "run", "run"] and
          [e["kind"] for e in inf["exc"]] == [RULE1_SLOW_JUMP] * 2)
    sj2 = [P(0, 0, "walk"), P(5, 0, "run", ("jump",)), P(8, 0, "walk"), P(9, 0, "run", ("jump", "slow"))]
    o, inf = rule1_modes(m, sj2, None)
    check("r1 a: no exception after a plain (not slow) jump (%s)" % modes(o),
          [q["mode"] for q in o] == ["run"] * 4 and not inf["exc"])
    # fix round 2 (review should-fix 1): only the stretch join_slow_groups joins (<= jump_slow_join_yd apart)
    far = [P(0, 0), P(5, 0, "run", ("jump", "slow")), P(15, 0, "walk", (), "connector"),
           P(25, 0, "walk", ("jump", "slow")), P(30, 0)]
    o, inf = rule1_modes(m, far, None)
    near_ = [P(0, 0), P(5, 0, "run", ("jump", "slow")), P(7, 0, "walk", (), "connector"),
             P(9, 0, "walk", ("jump", "slow")), P(30, 0)]
    o2, inf2 = rule1_modes(m, near_, None)
    o3, inf3 = rule1_modes(m, near_, None, slow_join_yd=0.0)
    check("r1 a3: two slow jumps 20 yd apart: the walk connector between them becomes run (%s, %s); 4 yd apart: stays "
          "walk and listed (%s, %s); jump_slow_join_yd 0: nothing joined (%s)" % (
              modes(o), [e["kind"] for e in inf["exc"]], modes(o2), [(e["kind"], e["yd"]) for e in inf2["exc"]],
              modes(o3)),
          [q["mode"] for q in o] == ["run"] * 5 and not inf["exc"] and
          [q["mode"] for q in o2] == ["run", "run", "walk", "walk", "run"] and
          [e["kind"] for e in inf2["exc"]] == [RULE1_SLOW_JUMP] * 2 and abs(sum(e["yd"] for e in inf2["exc"]) - 4.0)
          < 1e-6 and [q["mode"] for q in o3] == ["run"] * 5)
    # the joined path is measured along the route (a detour makes 4 yd straight into more than 6 yd), twins are one group
    det = [P(0, 0), P(5, 0, "run", ("jump", "slow")), P(7, 3, "walk"), P(9, 0, "walk", ("jump", "slow")), P(12, 0)]
    o4, inf4 = rule1_modes(m, det, None)
    tw = [P(0, 0), P(5, 0, "run", ("jump", "slow")), P(6, 0, "walk", ("jump", "slow")), P(20, 0, "walk")]
    o5, inf5 = rule1_modes(m, tw, None)
    check("r1 a3: path distance 7.2 yd (straight 4): not joined, run (%s); slow twins 1 yd apart (one group, as "
          "join_slow_groups): run (%s)" % (modes(o4), modes(o5)),
          [q["mode"] for q in o4] == ["run"] * 5 and not inf4["exc"] and [q["mode"] for q in o5] == ["run"] * 4 and
          not inf5["exc"])
    # the water-step test runs first: a water step inside a joined stretch is counted as a water step
    o6, inf6 =rule1_modes(m, near_, None, water_step=lambda a, b: (8.0, 0.0) if a["x"] == 7.0 else None)
    check("r1 a3: a water step between two joined slow jumps is listed as water_step, the other segment as slow_jump "
          "(%s)" % [(e["kind"], e["place"]) for e in inf6["exc"]],
          [e["kind"] for e in inf6["exc"]] == [RULE1_SLOW_JUMP, RULE1_WATER_STEP] and inf6["exc"][1]["place"] ==
          (8.0, 0.0) and [q["mode"] for q in o6] == ["run", "run", "walk", "walk", "run"])
    # the same stretch as Driver.join_slow_groups marks (route of group 39 SJ7's shape)
    mmj, exj, dvj, lpj, ddj, _bj = _t36_setup(tmp, "r1_sj", False, ())
    raw = [P(55, 50), P(57, 50, "run", ("jump", "slow")), P(58, 50), P(59.5, 50, "run", ("jump", "slow")),
           P(70, 50), P(80, 50, "run", ("jump", "slow")), P(90, 50)]
    jn = dvj.join_slow_groups([dict(q) for q in raw], [])
    o7, inf7 = rule1_modes(mmj, jn, None, slow_join_yd=float(dvj.cfg.get("jump_slow_join_yd", 6.0)))
    check("r1 a3: rule1_modes keeps walk exactly on the points join_slow_groups wrote walk (%s -> %s)" % (
        [q["mode"] for q in jn], [q["mode"] for q in o7]),
          [q["mode"] for q in jn] == ["run", "run", "walk", "walk", "run", "run", "run"] and
          [q["mode"] for q in o7] == [q["mode"] for q in jn] and len(inf7["exc"]) == 2)
    m2 = _R1Map(17.7, 11.8)
    vs2 = [P(50.0, 50.0, "walk"), P(50.5, 50.0), P(50.75, 50.25, "walk", ("narrow",), "npc")]
    o, inf = rule1_modes(m2, vs2, (50.75, 50.25))
    check("r1 a: on the 17.7 x 11.8 scale (a diagonal segment) the cut point lies 3.0 yd from the stand (%s, %.3f yd)"
          % (modes(o), m2.yd_dist(o[2]["x"], o[2]["y"], 50.75, 50.25)),
          len(o) == 4 and abs(m2.yd_dist(o[2]["x"], o[2]["y"], 50.75, 50.25) - 3.0) < 1e-6 and o[3]["mode"] == "walk"
          and not rule1_walk_outside(m2, o, [(50.75, 50.25)]))

    # ---------------- (b) Driver.exec_modes off / on ----------------
    mm, ex, dv, lp, dd, _b = _t36_setup(tmp, "r1_b", False, ())
    dv.cfg["walk_toggle_dead_run_enabled"] = False
    pts = [P(55.0, 50.0, "walk"), P(60.0, 50.0, "walk", (), "connector"), P(62.0, 50.0, "walk", (), "npc")]
    o, n = dv.exec_modes(pts)
    o2, n2 = dv.exec_modes(pts, stand=(62.0, 50.0))
    check("r1 b: switch off: exec_modes returns the very same list, 0 changed, with or without a stand (%s %s)" % (
        o is pts, o2 is pts), o is pts and n == 0 and o2 is pts and n2 == 0 and not dv.stats.get("rule1_routes"))
    dv.cfg["rule1_run_all"] = True
    o, n = dv.exec_modes(pts, stand=(62.0, 50.0))
    with open(lp, encoding="utf-8") as f:
        lt = f.read()
    check("r1 b: switch on: walk only within 3 yd of the stand (%s), n 0, the log line, counters %s" % (
        modes(o), dict((k_, v_) for k_, v_ in dv.stats.items() if k_.startswith("rule1_"))),
        n == 0 and not rule1_walk_outside(mm, o, [(62.0, 50.0)]) and o[-1]["mode"] == "walk" and
        "rule1_run_all: " in lt and "walk segment(s) written run" in lt and dv.stats.get("rule1_routes") == 1 and
        dv.stats.get("rule1_walk_written_as_run") == 2 and abs(dv.stats.get("rule1_kept_npc_yd", 0) - 3.0) < 1e-6)
    dv.cfg["walk_toggle_dead_run_enabled"] = True
    dv._wt = {"key": dv.walk_toggle_key(), "dead": True}
    o, n = dv.exec_modes(pts, stand=(62.0, 50.0))
    check("r1 b: with the toggle dead the round 31 path decides (all run, n %d)" % n,
          n == 3 and all(q["mode"] == "run" for q in o))
    # fix round 2: the NPC position (targets.tsv positions nearest the stand, only inside a visit, only switch on)
    dv._wt = None
    dv.cfg["walk_toggle_dead_run_enabled"] = False
    tg_ = {"npc_id": "9001", "positions": "40.00,40.00;62.00,50.50;80.00,50.00"}
    a_out = dv.rule1_npc_pos((62.0, 50.0))
    dv._in_visit, dv._cur_target = True, tg_
    a_in = dv.rule1_npc_pos((62.0, 50.0))
    a_t = dv.rule1_npc_pos((79.0, 50.0), {"npc_id": "9002", "positions": "40.00,40.00;80.00,50.00"})
    a_none = dv.rule1_npc_pos((62.0, 50.0), {"npc_id": "9003", "positions": ""})
    dv.cfg["rule1_run_all"] = False
    a_off = dv.rule1_npc_pos((62.0, 50.0))
    dv.cfg["rule1_run_all"] = True
    dv._in_visit, dv._cur_target = False, None
    with open(lp, encoding="utf-8") as f:
        lt_b2 = f.read()
    check("r1 b2: rule1_npc_pos: outside a visit %s; in a visit the listed position nearest the stand %s; a given row "
          "%s; no position %s (fix round 3: the stand, logged %s); switch off %s" % (
              a_out, a_in, a_t, a_none, "npc 9003 has no position" in lt_b2, a_off),
          a_out is None and a_in == (62.0, 50.5) and a_t == (80.0, 50.0) and a_none == (62.0, 50.0) and
          "npc 9003 has no position" in lt_b2 and "walk circle is the stand 62.0000,50.0000" in lt_b2 and
          a_off is None)
    # fix round 3: the checker's NPC position (rule1_pos_sources) on map 1453, loaded once per process
    global _RULE1_POS
    keep_pos_ = _RULE1_POS
    sd_ = os.path.join(tmp, "r1_b4_src")
    for sub_ in (("hand_1126", "routes"), ("data", "npcmenu"), ("data", "cmangos_classicdb")):
        os.makedirs(os.path.join(sd_, *sub_), exist_ok=True)

    def wr_(rel, txt):
        with open(os.path.join(sd_, *rel.split("/")), "w", encoding="utf-8", newline="\n") as f_:
            f_.write(txt)
    wr_("hand_1126/routes/talk_9101.sh", "#!/bin/bash\n# x\nROUTE_TALK_RECORD=0 exec bash hand_1126/route_talk.sh 9101 "
        "61.6700 72.7700 hand_1126/routes/route_9101_in.txt\n")
    wr_("hand_1126/routes/talk_9109_pm.sh", "exec bash hand_1126/route_talk.sh 9109 10.0000 10.0000 r.txt "
        "9110:11.0:11.0\n")
    wr_("hand_1126/routes/patrol_9108.sh", "exec bash hand_1126/route_talk.sh 9108 1.0 1.0 r.txt\n")
    wr_("hand_1126/mage_tower_tour_b5.sh", "walk route_A_x.txt\ntalk 9102 40.1000 80.2000 x\ntalk 9101 1.0 1.0\n"
        "talk 9102 40.3000 80.4000 y\n")
    wr_("data/npcmenu/npcs.tsv", "# c\nmap_id\tnpc_id\tx\ty\n1453\t9103\t50.00\t50.00\n1453\t9104\t20.00\t30.00\n"
        "1429\t9105\t5.00\t5.00\n1453\t9101\t61.00\t72.00\n1453\t9104\t21.00\t31.00\n")
    wr_("data/cmangos_classicdb/sw_creatures.tsv", "guid\tentry\tmx\tmy\n1\t9103\t60.00\t60.00\n2\t9103\t50.50\t50.50\n"
        "3\t9101\t61.10\t72.10\n4\t9102\t40.00\t80.00\n5\t9102\t90.00\t90.00\n6\t9106\t33.00\t33.00\n"
        "7\t9106\t34.00\t34.00\n")
    _RULE1_POS = None
    srcs_ = rule1_pos_sources(sd_)
    again_ = rule1_pos_sources(os.path.join(tmp, "no_such_folder")) is srcs_
    exp_ = {"9101": [("launcher talk_9101.sh", (61.67, 72.77)), ("cmangos", (61.1, 72.1)), ("npcs.tsv", (61.0, 72.0))],
            "9102": [("mage tour", (40.3, 80.4)), ("cmangos", (40.0, 80.0))],
            "9103": [("cmangos", (50.5, 50.5)), ("npcs.tsv", (50.0, 50.0))],
            "9104": [("npcs.tsv", (21.0, 31.0))],
            "9106": [("cmangos", (33.0, 33.0))],
            "9109": [("launcher talk_9109_pm.sh", (10.0, 10.0))]}
    check("r1 b4: rule1_pos_sources in the checker's priority (launcher talk_*.sh, else mage tour (last talk line); "
          "cmangos nearest npcs.tsv, else the launcher, else the first row; npcs.tsv map 1453, last row wins; not "
          "patrol_*.sh, not map 1429): %s; loaded once (%s)" % (sorted(srcs_.items()), again_),
          srcs_ == exp_ and again_)
    mid_ = mm.mapid
    mm.mapid = 1453
    dv._in_visit, dv._cur_target = True, {"npc_id": "9103", "positions": "70.00,70.00"}
    b4_ck = dv.rule1_npc_pos((52.0, 52.0))
    b4_src = dv._rule1_npc_src
    o_b4 = dv.exec_modes([P(48.0, 50.0, "walk"), P(50.0, 50.0, "walk", (), "connector"),
                          P(50.4, 50.4, "walk", (), "npc")], stand=b4_ck)[0]
    b4_fb = dv.rule1_npc_pos((52.0, 52.0), {"npc_id": "9107", "positions": "71.00,71.00;45.00,45.00"})
    b4_fb_src = dv._rule1_npc_src
    mm.mapid = mid_
    b4_other = dv.rule1_npc_pos((52.0, 52.0))
    dv._in_visit, dv._cur_target = False, None
    with open(lp, encoding="utf-8") as f:
        lt_b4 = f.read()
    check("r1 b4: rule1_npc_pos on map 1453 takes the checker's position (%s from %s), a target without one the "
          "targets.tsv position nearest the goal (%s, %s); on another map targets.tsv only (%s); the route-file line "
          "names the source (%s)" % (b4_ck, b4_src and b4_src[1], b4_fb, b4_fb_src and b4_fb_src[1], b4_other,
                                     "(position 50.5000,50.5000 from cmangos)" in lt_b4),
          b4_ck == (50.5, 50.5) and b4_src == ((50.5, 50.5), "cmangos") and b4_fb == (45.0, 45.0) and
          b4_fb_src == ((45.0, 45.0), "targets.tsv positions") and b4_other == (70.0, 70.0) and
          "of the target NPC (position 50.5000,50.5000 from cmangos): npc" in lt_b4 and
          not rule1_walk_outside(mm, o_b4, [(50.5, 50.5)]))
    # fix round 4: a launcher / mage-tour number the pattern accepts but float() cannot read is skipped (no exception)
    sd5_ = os.path.join(tmp, "r1_b5_src")
    for sub_ in (("hand_1126", "routes"), ("data", "npcmenu"), ("data", "cmangos_classicdb")):
        os.makedirs(os.path.join(sd5_, *sub_), exist_ok=True)

    def wr5_(rel, txt):
        with open(os.path.join(sd5_, *rel.split("/")), "w", encoding="utf-8", newline="\n") as f_:
            f_.write(txt)
    wr5_("hand_1126/routes/talk_9201.sh", "exec bash hand_1126/route_talk.sh 9201 . 72.0000 r.txt\n")
    wr5_("hand_1126/routes/talk_9203.sh", "exec bash hand_1126/route_talk.sh 9203 1.2.3 5.0 r.txt\n")
    wr5_("hand_1126/mage_tower_tour_b5.sh", "talk 9202 40.0000 80.0000 a\ntalk 9202 1.2.3 80.4000 b\n"
         "talk 9204 . . c\n")
    wr5_("data/npcmenu/npcs.tsv", "map_id\tnpc_id\tx\ty\n1453\t9201\t61.00\t72.00\n1453\t9203\t5.00\t5.00\n")
    wr5_("data/cmangos_classicdb/sw_creatures.tsv", "guid\tentry\tmx\tmy\n1\t9201\t61.10\t72.10\n")
    b5_exc = None
    b5_srcs = b5_pos = b5_src = b5_fb = None
    _RULE1_POS = None
    mid_ = mm.mapid
    try:
        b5_srcs = rule1_pos_sources(sd5_)
        mm.mapid = 1453
        dv._in_visit, dv._cur_target = True, {"npc_id": "9201", "positions": "70.00,70.00"}
        b5_pos = dv.rule1_npc_pos((61.5, 72.5))
        b5_src = dv._rule1_npc_src
        b5_fb = dv.rule1_npc_pos((61.5, 72.5), {"npc_id": "9204", "positions": "70.00,70.00"})
    except Exception as e_:
        b5_exc = "%s: %s" % (type(e_).__name__, e_)
    mm.mapid = mid_
    dv._in_visit, dv._cur_target = False, None
    exp5_ = {"9201": [("cmangos", (61.1, 72.1)), ("npcs.tsv", (61.0, 72.0))],
             "9202": [("mage tour", (40.0, 80.0))],
             "9203": [("npcs.tsv", (5.0, 5.0))]}
    check("r1 b5: launcher / mage-tour numbers float() cannot read ('.', '1.2.3') are skipped, no exception (%s); the "
          "next source is used: %s; rule1_npc_pos on map 1453 %s from %s, an npc left with no source the targets.tsv "
          "position %s" % (b5_exc, b5_srcs and sorted(b5_srcs.items()), b5_pos, b5_src and b5_src[1], b5_fb),
          b5_exc is None and b5_srcs == exp5_ and b5_pos == (61.1, 72.1) and
          b5_src == ((61.1, 72.1), "cmangos") and b5_fb == (70.0, 70.0))
    _RULE1_POS = keep_pos_
    # fix round 2: a leg with NO walk segment gives the round-31 toggle detector nothing: no 'dead', no 'ok'
    wtp_ = os.path.join(dd, "walk_toggle_r1.json")
    dv._walk_toggle_path = wtp_
    dv.cfg.update({"walk_toggle_dead_run_enabled": True, "walk_toggle_dead_min_rows": 2,
                   "walk_toggle_dead_min_legs": 1, "walk_toggle_dead_skip_doubtful": False})
    planned = [P(55.0, 50.0, "walk"), P(60.0, 50.0, "walk", (), "connector"), P(70.0, 50.0, "walk", (), "npc")]
    allrun, _i = rule1_modes(mm, planned, (70.0, 55.0))
    csv_r = _t31_csv(os.path.join(dd, "r1_run.csv"), [(k * 100, 55.0 + 0.4 * k, 50.0, 7.0, 1 + (k >= 10))
                                                       for k in range(25)])
    n_tot = 0
    for lg_ in range(3):
        dv.leg_no = 20 + lg_
        n_ = dv.walk_speed_note(allrun, {"csv": csv_r, "result": "arrived"}, "r1 t")
        dv.note_walk_toggle(n_, "r1 t", {"result": "arrived"})
        n_tot += n_
    dead_after = dv.walk_toggle_dead()
    n_planned = dv.walk_speed_note(planned, {"csv": csv_r, "result": "arrived"}, "r1 t")
    with open(os.path.abspath(navdrive.__file__), encoding="ascii", errors="replace") as f:
        src_ = f.read()
    check("r1 b3: a route file with no walk segment and 25 run-speed rows, 3 legs: walk_speed_note %d, no "
          "walk_toggle.json written (%s), toggle not dead (%s), pace rows %d; (the planned leg would count %d rows: "
          "go_to passes the route file copy wleg)" % (n_tot, os.path.exists(wtp_), dead_after,
                                                     dv._walk_pace_rows, n_planned),
          [q["mode"] for q in allrun] == ["run"] * 3 and n_tot == 0 and not os.path.exists(wtp_) and
          not dead_after and dv._walk_pace_rows == 0 and n_planned >= 2 and
          "n_wrs = self.walk_speed_note(wleg, res, label)" in src_)
    dv._wt = None
    dv.cfg["walk_toggle_dead_run_enabled"] = False
    dv._walk_toggle_path = None

    # ---------------- (c) go and visit on group 36's road, off and on ----------------
    def walk_rec(ex_):
        rec = []
        ow = ex_.walk

        def w(route_path, *a, **k):
            rec.append(navmap.parse_route(route_path)["points"])
            return ow(route_path, *a, **k)
        ex_.walk = w
        return rec

    def stand_rec(dv_):
        got = []
        oe = dv_.exec_modes

        def e(pts, stand=None, *a, **k):
            got.append(stand)
            return oe(pts, stand, *a, **k)
        dv_.exec_modes = e
        return got

    res = {}
    stands = {}
    # "place": a walk inside a visit that does not end at the NPC (final_walk False: a stand place, a look-round)
    npc_c = {"visit": "150.00,50.00", "visit_far": "150.00,52.50", "leave": "150.00,50.00", "place": "150.00,52.50"}
    for on in (False, True):
        for kind in ("go", "place", "visit", "visit_far", "leave"):
            mm, ex, dv, lp, dd, _b = _t36_setup(tmp, "r1_c_%s_%d" % (kind, on), False, (),
                                               over={"rule1_run_all": on, "walk_toggle_dead_run_enabled": False})
            rec = walk_rec(ex)
            stands[(kind, on)] = stand_rec(dv)
            if kind != "go":
                # fix round 2: inside a visit of a target whose listed position is npc_c (map x, y)
                dv._in_visit, dv._cur_target = True, {"npc_id": "9100", "positions": npc_c[kind]}
            if kind == "leave":
                dv._at_stand = True
                lw_calls = []

                def lw_fake(points, max_yd=None, _c=lw_calls):
                    # the road's line was passed at run pace (navmap.leave_walk would keep it run): mark the first
                    # segment walk 'leave' as an unpassed line would get it
                    _c.append(max_yd)
                    o_ = [dict(q) for q in points]
                    o_[1]["mode"], o_[1]["why"] = "walk", "leave"
                    return o_, 1.0
                mm.leave_walk = lw_fake
                dv._lw_calls = lw_calls
            st, _inf = dv.go_to((150.0, 50.0), dv.new_budget(), "r1 " + kind, final_walk=(kind not in ("go", "place")))
            with open(lp, encoding="utf-8") as f:
                res[(kind, on)] = (st, rec, f.read(), dv)
    for kind in ("visit_far", "leave"):
        st0, rec0, lt0, _d0 = res[(kind, False)]
        st1, rec1, lt1, dv1 = res[(kind, True)]
        cen = [(150.0, 52.5)] if kind == "visit_far" else [(150.0, 50.0)]
        first0 = [r_[1]["mode"] for r_ in rec0 if len(r_) > 1]
        first1 = [r_[1]["mode"] for r_ in rec1 if len(r_) > 1]
        w1 = [sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(r_, r_[1:]) if b["mode"] == "walk")
              for r_ in rec1]
        check("r1 c2: %s off -> on: both arrive (%s %s); on: walk yd per route %s, no walk outside 3 yd of the NPC %s; "
              "first segment off %s on %s; last point flags off %s on %s" % (
                  kind, st0, st1, [round(v, 2) for v in w1], [rule1_walk_outside(mm, r_, cen) for r_ in rec1],
                  first0, first1, rec0[-1][-1].get("flags") if rec0 else None,
                  rec1[-1][-1].get("flags") if rec1 else None),
              st0 == "arrived" and st1 == "arrived" and rec0 and rec1 and
              not any(rule1_walk_outside(mm, r_, cen) for r_ in rec1) and
              rec0[-1][-1].get("flags") == rec1[-1][-1].get("flags") and
              (kind != "visit_far" or sum(w1) == 0.0) and
              (kind != "leave" or (first0[0] == "walk" and first1[0] == "run" and abs(w1[-1] - 3.0) < 0.05 and
                                   len(_d0._lw_calls) == 1 and not dv1._lw_calls)))
    for kind in ("go", "visit"):
        st0, rec0, lt0, _d0 = res[(kind, False)]
        st1, rec1, lt1, dv1 = res[(kind, True)]
        w0 = [sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(r_, r_[1:]) if b["mode"] == "walk")
              for r_ in rec0]
        w1 = [sum(mm.yd_dist(a["x"], a["y"], b["x"], b["y"]) for a, b in zip(r_, r_[1:]) if b["mode"] == "walk")
              for r_ in rec1]
        cen = [(150.0, 50.0)] if kind == "visit" else []
        out1 = [rule1_walk_outside(mm, r_, cen) for r_ in rec1]
        check("r1 c: %s off -> on: both arrive (%s %s); walk yd per route off %s on %s; on: no walk outside 3 yd of the "
              "stand %s; the leg line keeps the planner's walk_yd (%s)" % (
                  kind, st0, st1, [round(v, 2) for v in w0], [round(v, 2) for v in w1], out1,
                  "npc 4" in lt1 if kind == "visit" else "-"),
              st0 == "arrived" and st1 == "arrived" and rec0 and rec1 and not any(out1) and
              (kind == "go" or (abs(w0[-1] - 4.0) < 0.05 and abs(w1[-1] - 3.0) < 0.05 and "(npc 4," in lt1 and
                                "rule1_run_all: r1 visit: route file:" in lt1)) and
              (kind == "visit" or (sum(w1) == 0.0)))

    # ---------------- (d) the beside-water step: exception, listed ----------------
    r_d = {}
    for on in (False, True):
        mm, ex, dv, lp, dd, _b = _t36_setup(tmp, "r1_d_%d" % on, False, (), stepdowns=[(205.0, 100.0, 203.0, 100.0,
                                                                                      "step")],
                                           over={"rule1_run_all": on, "walk_toggle_dead_run_enabled": False,
                                                 "rule1_water_step_proven_run": False})
        mm.no_jump_at = lambda wx, wy: True      # known water within JUMP_WATER_YD everywhere
        rec = walk_rec(ex)
        st, _inf = dv.go_to((130.0, 50.0), dv.new_budget(), "r1 water", final_walk=False)
        with open(lp, encoding="utf-8") as f:
            r_d[on] = (st, rec, f.read(), dv)
    st0, rec0, lt0, _d0 = r_d[False]
    st1, rec1, lt1, dv1 = r_d[True]
    wseg0 = [(a, b) for r_ in rec0 for a, b in zip(r_, r_[1:]) if b["mode"] == "walk"]
    wseg1 = [(a, b) for r_ in rec1 for a, b in zip(r_, r_[1:]) if b["mode"] == "walk"]
    check("r1 d: a go across a step-down against its direction beside water: off and on the same walk segments (%d / "
          "%d, crossing x 102: %s), the plan note names the rule, on: EXCEPTION rule1_water_step in the log and the "
          "summary, counter %s, %s" % (
              len(wseg0), len(wseg1), [(round(a["x"], 2), round(b["x"], 2)) for a, b in wseg1],
              dv1.stats.get("rule1_water_step_n"), dv1.rule1_summary()[:160]),
          st0 == "arrived" and st1 == "arrived" and wseg0 and len(wseg0) == len(wseg1) and
          all(min(a["x"], b["x"]) <= 102.0 <= max(a["x"], b["x"]) for a, b in wseg1) and
          "beside water" in lt1 and "EXCEPTION rule1_water_step" in lt1 and
          dv1.stats.get("rule1_water_step_n", 0) >= 1 and "water_step 1.0" not in dv1.rule1_summary() and
          "rule1_water_step 102.0" not in dv1.rule1_summary() and "water_step %d segment(s)" % dv1.stats.get(
              "rule1_water_step_n") in dv1.rule1_summary())
    # a failing test keeps the walk
    dv1.m = _R1Map(2.0, 2.0)
    ws_ = dv1.rule1_water_step(P(1, 1), P(2, 1, "walk"))
    check("r1 d: when the step test fails (a map without step-downs) the walk is kept with the reason (%s)" % (ws_,),
          ws_ is not None and len(ws_) == 3 and ws_[2].startswith("test failed"))

    # ---------------- (e) sources: plan CLI and leave_walk under the switch; the positions go_to passed in (c) -------
    with open(os.path.abspath(navdrive.__file__), encoding="ascii", errors="replace") as f:
        src = f.read()
    got = dict((kind, stands[(kind, True)]) for kind in ("visit", "visit_far", "leave", "go", "place"))
    check("r1 e: the plan CLI writes exec_modes' points under the switch (the target NPC's position), P.points "
          "otherwise; no leave_walk under the switch; go_to passes the target NPC's position of a visit, none on a go "
          "or on a walk of a visit that does not end at him (%s)" % got,
          "wpts = drv.exec_modes(P.points, stand=drv.rule1_npc_pos(pt, t) if t is not None else None)[0]" in src and
          "leg, lw = (leg, 0.0) if self.cfg.get(\"rule1_run_all\", False) else m.leave_walk(leg)" in src and
          got == {"visit": [(150.0, 50.0)], "visit_far": [(150.0, 52.5)], "leave": [(150.0, 50.0)], "go": [None],
                  "place": [None]} and default_config().get("rule1_run_all") is None)


