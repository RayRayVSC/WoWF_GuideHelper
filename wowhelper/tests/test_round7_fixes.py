# Round 7 regression tests (offline, ASCII/LF, no live WoW / exe calls).
import os
import sys
import math
import shutil
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
WOWHELPER = os.path.dirname(HERE)
if WOWHELPER not in sys.path:
    sys.path.insert(0, WOWHELPER)

import navmap
import navdrive
import navmenu
import mesh_connector


def _load_real_menu_data():
    data_dir = os.path.join(WOWHELPER, "data", "npcmenu")
    nav_dir = os.path.join(WOWHELPER, "data", "nav")
    ui = navmenu.UiText(os.path.join(data_dir, "ui_text.tsv"))
    d = navmenu.MenuData(data_dir, nav_dir, ui)
    return d, ui


class _FakeProc(object):
    def __init__(self, rc):
        self._rc = rc
        self.pid = 99999

    def poll(self):
        return self._rc

    def wait(self, timeout=None):
        return self._rc


class _FakeLauncher(object):
    def __init__(self, rc, text):
        self.rc = rc
        self.text = text

    def start(self, cmd, logpath, cwd, env):
        with open(logpath, "w", encoding="utf-8", newline="\n") as f:
            f.write(self.text)
        return _FakeProc(self.rc)


def _make_isolated_menu(tmp_path, rc, log_text):
    src_data = os.path.join(WOWHELPER, "data", "npcmenu")
    dst_data = tmp_path / "npcmenu"
    dst_data.mkdir()
    for fn in os.listdir(src_data):
        p = os.path.join(src_data, fn)
        if os.path.isfile(p) and fn != "menu_runs.tsv":
            shutil.copyfile(p, str(dst_data / fn))
    nav_dir = os.path.join(WOWHELPER, "data", "nav")
    ui = navmenu.UiText(str(dst_data / "ui_text.tsv"))
    d = navmenu.MenuData(str(dst_data), nav_dir, ui)
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()
    paths = navmenu.Paths(
        wowhelper=WOWHELPER,
        data=str(dst_data),
        nav=nav_dir,
        logs=str(logs_dir),
        bash="bash",
    )
    menu = navmenu.Menu(
        d, ui, navmenu.ScriptedKeys([]),
        out=lambda s: None,
        live=True,
        paths=paths,
        launcher=_FakeLauncher(rc, log_text),
        proc_lister=lambda: [],
        clock=lambda: 100.0,
        sleep=lambda s: None,
    )
    menu._plain_on = True
    return d, menu


# ---------------------------------------------------------------------------
# Item 1: navmenu false-reached guard (6946) + menu_runs.tsv revert
# ---------------------------------------------------------------------------
def test_item1_qo_proof_rejects_wrong_npc():
    bad = (
        "interact2 result=silent npc=6946 win=0x0000 stand=78.3272,70.6968,167 "
        "how=click dist_yd=5.27 wrong_npc=332@78.3272,70.6968"
    )
    assert navmenu.wrong_npc_val(bad) == "332@78.3272,70.6968"
    assert navmenu.qo_proof("silent", bad) == (False, "wrong_npc")

    good = (
        "interact2 result=silent npc=12336 win=0x0000 stand=65.0000,60.0000,90 "
        "how=hardkey dist_yd=2.10 wrong_npc=-"
    )
    assert navmenu.wrong_npc_val(good) == ""
    assert navmenu.qo_proof("silent", good) == (True, "hardkey")
    assert navmenu.qo_proof("window", bad) == (True, "window")


def test_item1_run_hand_6946_missed_not_reached(tmp_path):
    log_text = "\n".join([
        "=== route_talk v9: npc 332 (78.3100,70.7400) route hand_1126/routes/route_332_in_pm.txt ===",
        "npc 332: interact2 result=nowindow npc=332 how=- dist_yd=0.61 wrong_npc=-",
        "stand_far npc=6946 d=5.3 (at 78.3272,70.6968)",
        "npc 6946: interact2 result=silent npc=6946 win=0x0000 itype=0 stand=78.3272,70.6968,167 "
        "how=click dist_yd=5.27 wrong_npc=332@78.3272,70.6968",
        "ROUTE_TALK reached: none of 2",
        "ROUTE_TALK_END code=1 why=missed pos=79.2660,70.6520 stand_far=6946",
    ])
    assert navmenu.rt_reached_ids(log_text) == set()

    # Fail key priority: stand_far and wrong_npc must beat nothingtosay
    m = object.__new__(navmenu.Menu)
    m._npc_by_id = lambda nid: {"npc_id": nid}
    m.nothing_to_say = lambda x: "questonly"
    line_wrong = "interact2 result=silent how=click wrong_npc=332@78.3272,70.6968"
    assert m.npc_fail_key("6946", "silent", line_wrong, log_text, "missed") == "stand_far"

    no_far = log_text.replace("stand_far npc=6946 d=5.3 (at 78.3272,70.6968)\n", "").replace(" stand_far=6946", "")
    assert m.npc_fail_key("6946", "silent", line_wrong, no_far, "missed") == "wrongwindow"

    # End-to-end _hand_core verdict check via isolated MenuData/Menu
    d, menu = _make_isolated_menu(tmp_path, 1, log_text)
    n = [x for x in d.npcs[1453] if x.npc_id == "6946"][0]
    hr = d.hand_route(n)
    hand = (["echo"], "go_6946.log", ["bash", hr["script"]], "hand_6946.log")
    res = menu._hand_core(n, hand, lock=None, skip_go="at start")
    rows_6946 = [r for r in res["rows"] if r["npc_id"] == "6946"]
    assert len(rows_6946) == 1
    assert rows_6946[0]["verdict"] == navmenu.HAND_VERDICT_FAILED
    assert "wrong_npc=332@78.3272,70.6968" in rows_6946[0]["reason"]
    d2 = navmenu.MenuData(str(tmp_path / "npcmenu"), os.path.join(WOWHELPER, "data", "nav"), menu.T)
    assert "6946" not in d2.hand_verified_at


def test_item1_run_hand_valid_silent_and_window_still_reached(tmp_path):
    ok_text = "\n".join([
        "=== route_talk v9: npc 6946 (78.2900,71.1400) route hand_1126/routes/route_6946_in_pm.txt ===",
        "npc 6946: interact2 result=silent npc=6946 win=0x0000 stand=78.3072,71.0388,180 "
        "how=hardkey dist_yd=1.23 wrong_npc=-",
        "ROUTE_TALK reached: 6946 of 1",
        "ROUTE_TALK_END code=0 why=done pos=79.2616,70.6508 stand_far=-",
    ])
    assert navmenu.rt_reached_ids(ok_text) == {"6946"}
    d, menu = _make_isolated_menu(tmp_path, 0, ok_text)
    n = [x for x in d.npcs[1453] if x.npc_id == "6946"][0]
    hr = d.hand_route(n)
    hand = (["echo"], "go_6946.log", ["bash", hr["script"]], "hand_6946.log")
    res = menu._hand_core(n, hand, lock=None, skip_go="at start")
    rows_6946 = [r for r in res["rows"] if r["npc_id"] == "6946"]
    assert len(rows_6946) == 1
    assert rows_6946[0]["verdict"] == navmenu.HAND_VERDICT_REACHED


def test_item1_live_menu_runs_6946_not_reached(tmp_path):
    """The live runs file up to the night of 2026-12-04, when 332's window was counted as a reach of 6946.
    (2026-12-23) Not the trips after it: one that really reaches 6946 is no defect."""
    _d, menu = _make_isolated_menu(tmp_path, 0, "")
    live = os.path.join(WOWHELPER, "data", "npcmenu", "menu_runs.tsv")
    for r in navmenu.read_tsv(live) if os.path.exists(live) else []:
        if r["npc_id"] == "6946" and r["t_end"] < "2026-12-05":
            navmenu.append_tsv(menu.paths.runs_file(False), navmenu.RUN_COLUMNS, r)
    ui = menu.T
    d = navmenu.MenuData(menu.paths.data, menu.paths.nav, ui)
    n = [x for x in d.npcs[1453] if x.npc_id == "6946"][0]
    menu = navmenu.Menu(d, ui, navmenu.NullKeys(), out=lambda s: None)
    st_key, _reason = menu.status(n)
    assert st_key != "status_ok"
    assert d.hand_verified_at.get("6946", "") != "2026-12-04 00:29:04"


# ---------------------------------------------------------------------------
# Item 2: 6946 own stand and launcher (Rule 4 & Rule 1)
# ---------------------------------------------------------------------------
def test_item2_6946_own_route_and_launcher():
    d, _ui = _load_real_menu_data()
    n = [x for x in d.npcs[1453] if x.npc_id == "6946"][0]
    hr = d.hand_route(n)
    assert hr is not None
    assert hr["script"].replace("\\", "/").endswith("hand_1126/routes/talk_6946_pm.sh")

    sh_6946 = open(os.path.join(WOWHELPER, "hand_1126", "routes", "talk_6946_pm.sh"), encoding="utf-8").read()
    assert "route_6946_in_pm.txt" in sh_6946
    assert "6946 78.2900 71.1400" in sh_6946

    sh_332 = open(os.path.join(WOWHELPER, "hand_1126", "routes", "talk_332_pm.sh"), encoding="utf-8").read()
    assert "6946:" not in sh_332

    pts = []
    for ln in open(os.path.join(WOWHELPER, "hand_1126", "routes", "route_6946_in_pm.txt"), encoding="utf-8"):
        s = ln.strip()
        if s.startswith("p "):
            toks = s.split()
            pts.append((float(toks[1]), float(toks[2]), toks[3], toks[4:]))
    assert len(pts) >= 5
    sx, sy = 17.374999, 11.583333
    ex, ey, _emode, eflags = pts[-1]
    d_6946 = math.hypot((ex - 78.29) * sx, (ey - 71.14) * sy)
    d_332 = math.hypot((ex - 78.31) * sx, (ey - 70.74) * sy)
    assert 0.5 <= d_6946 <= 3.5, "6946 stand too far: %.2f yd" % d_6946
    assert d_332 > 3.0, "6946 stand too close to 332: %.2f yd" % d_332
    assert "stop" in eflags

    # Rule 1: no walk segment outside 3.0 yd of 6946
    for i in range(1, len(pts)):
        x0, y0, _, _ = pts[i - 1]
        x1, y1, mode1, _ = pts[i]
        if mode1 == "walk":
            d0 = math.hypot((x0 - 78.29) * sx, (y0 - 71.14) * sy)
            d1 = math.hypot((x1 - 78.29) * sx, (y1 - 71.14) * sy)
            assert max(d0, d1) <= 3.05, "walk segment outside 3 yd of 6946: %.2f -> %.2f" % (d0, d1)


# ---------------------------------------------------------------------------
# Items 3 & 5: defer_start skips gap walk / visit_talk_hold / portal_hold
# ---------------------------------------------------------------------------
class _StubMap(object):
    def __init__(self):
        self.mapid = 1453
        self.sx = 17.374999
        self.sy = 11.583333
        self.built = False
        self._held = False
        self.ensure_calls = 0
        self.seed_suspect = []
        self.known_stalls = []
        self.stepdowns = []

    def hold_build(self):
        if self.built:
            return False
        self._held = True
        return True

    def build_held(self):
        return self._held and not self.built

    def release_hold(self):
        if not self.build_held():
            return False
        self._held = False
        self.built = False
        return True

    def ensure(self):
        if not self.built and not self._held:
            self.ensure_calls += 1
            self.built = True

    def to_yd(self, x, y):
        return (x * self.sx, y * self.sy)

    def to_pct(self, wx, wy):
        return (wx / self.sx, wy / self.sy)

    def yd_dist(self, x1, y1, x2, y2):
        return math.hypot((x2 - x1) * self.sx, (y2 - y1) * self.sy)

    def bearing_to(self, a, b):
        dx = (b[0] - a[0]) * self.sx
        dy = (b[1] - a[1]) * self.sy
        return math.degrees(math.atan2(dx, -dy)) % 360.0

    def in_levels(self, x, y):
        return None

    def in_nostep(self, x, y):
        return None

    def _against_stepdown(self, a, b):
        return None

    def own_passed(self, *a, **kw):
        return None

    def route_in_avoid(self, pts):
        return None


def _make_stub_driver():
    drv = object.__new__(navdrive.Driver)
    drv.m = _StubMap()
    drv.cfg = dict(navdrive.DEFAULT_CONFIG)
    drv.cfg["deferred_ingest_enabled"] = True
    drv.stats = {}
    drv.leg_no = 1
    drv.logs = []
    drv.log = lambda s: drv.logs.append(s)
    drv._defer_active = True
    drv._defer_thread = None
    drv._defer_rec = None
    drv.pos = (48.9804, 86.4956, 246.0)
    drv.last_hud = {}
    drv.session = "test"
    drv.ghost_mode = False
    drv.check_character = lambda h, why: None
    drv.mmzoom_check_hud = lambda h, why: h
    drv.note_run_speed = lambda rs: None
    drv.note_indoors = lambda f1: None
    return drv


def test_item3_gap_walk_and_visit_talk_hold_skip_build_before_talk():
    drv = _make_stub_driver()
    assert drv.m.hold_build() is True
    drv._defer_rec = {"leg": 1, "label": "npc 1285", "kind": "end"}

    # Gap walk must never start a 40s build thread
    drv._in_gap_walk = True
    assert drv._defer_start("walk") is False
    assert drv._defer_thread is None
    drv._in_gap_walk = False

    # _visit_talk_hold protects stand talk steps and defers build until defer_force at campaign end
    drv._visit_talk_hold = 1
    assert drv._defer_start("walk") is False
    assert drv.defer_end_waits() is True
    assert drv.m.ensure_calls == 0

    assert drv.defer_force("the end of the campaign") is True
    assert drv.m.ensure_calls == 1
    assert drv.__dict__.get("_visit_talk_hold") is None
    assert drv.m.build_held() is False


def test_item5_portal_outcome_holds_build_when_defer_active(tmp_path):
    drv = _make_stub_driver()
    drv.m.built = True
    drv.m.path = lambda fn: str(tmp_path / fn)
    drv.update_pos = lambda res: None
    drv.check_combat = lambda res, lbl: None

    def _fake_ingest(res, src, why, build=True):
        drv.m.built = False
        return {"rows": 100, "clean": 100}

    drv.ingest = _fake_ingest
    portal = {
        "x0": 48.7272, "y0": 88.1252, "x1": 48.1740, "y1": 88.1972,
        "head_poly": 170, "head_arc": 0.0,
    }
    res = {"result": "offroute", "pos": "48.1860,88.1792", "line": "walk2 offroute"}
    out = drv.portal_outcome(portal, res, [{"x": 48.7272, "y": 88.1252}], "npc 211033", "known ground", 100.0, 99.0)
    assert out == "passed"
    assert drv.m.ensure_calls == 0
    assert drv.m.build_held() is True
    assert drv.__dict__.get("_portal_hold") == 1
    assert drv._defer_rec["kind"] == "portal"
    assert drv._defer_start("walk") is False
    assert drv.defer_end_waits() is True


# ---------------------------------------------------------------------------
# Item 4: ON_TAXI raises HardStop("on_taxi") and skips walkmode:run & mmzoom
# ---------------------------------------------------------------------------
def test_item4_on_taxi_raises_hardstop_and_skips_walkmode():
    assert "on_taxi" in navdrive.NO_SEND_STOPS
    drv = _make_stub_driver()
    zoom_calls = []
    drv.mmzoom_check_hud = lambda h, why: (zoom_calls.append(why), h)[1]

    class _TaxiExec(object):
        dry_run = False

        def hud(self):
            return {
                "ok": True,
                "map": 1453,
                "x": 72.1164, "y": 83.8572, "facing": 195.0,
                "flags1": 0x05807,  # MOUNTED | ON_TAXI | MOVING
                "line": "hud pos=72.1164,83.8572 flags1=0x05807",
            }

    drv.ex = _TaxiExec()
    with pytest.raises(navdrive.HardStop) as ei:
        drv.refresh_pos("go_to start")
    assert ei.value.result == "on_taxi"
    assert "ON_TAXI" in ei.value.message
    assert zoom_calls == []


# ---------------------------------------------------------------------------
# Item 5: 211033 soft == nid presses interact immediately without turning away
# ---------------------------------------------------------------------------
def test_item5_talk_probe_soft_ready_no_turn(tmp_path):
    drv = _make_stub_driver()
    drv.m.path = lambda fn: str(tmp_path / fn)
    drv.m.log_spot = lambda *a, **kw: None
    drv.is_patrol_id = lambda nid: False
    drv.talk_trust = lambda nid, alt: (48.94, 86.54, "listed position (not verified)")
    drv.update_pos = lambda res: None
    drv.check_combat = lambda res, lbl: None

    calls = []

    class _SoftExec(object):
        dry_run = False
        keep_npc = "211033"

        def hud(self):
            calls.append(("hud",))
            return {
                "ok": True, "map": 1453,
                "x": 48.9804, "y": 86.4956, "facing": 246.0,
                "flags1": 0x00001, "soft": "211033",
                "line": "hud pos=48.9804,86.4956 facing=246 soft=211033",
            }

        def softtalk(self, nid, bearing, **kw):
            calls.append(("softtalk", nid, bearing, kw))
            return {
                "result": "window", "npc": nid, "stand": "48.9804,86.4956,246",
                "closed": "-", "line": "standtalk result=window npc=211033",
            }

        def labelprobe(self, *a, **kw):
            raise AssertionError("labelprobe must not run when soft target is already active")

        def labelcheck(self, *a, **kw):
            raise AssertionError("labelcheck must not run when soft target is already active")

    drv.ex = _SoftExec()
    t = {"npc_id": "211033", "name_en": "Garion Wendell"}
    lb = {"bearing": 138.3, "x": 48.9792, "y": 86.4912, "why": "2026-11-28 silent"}
    out = drv.talk_probe(t, (48.94, 86.54), "npc 211033", "quest-only list", lb=lb)
    assert isinstance(out, tuple) and out[0] == "visited" and out[1] == "window"
    st_calls = [c for c in calls if c[0] == "softtalk"]
    assert len(st_calls) == 1
    assert st_calls[0][1] == "211033"
    assert st_calls[0][2] is None  # NO turn away to 138.3!
    assert "keep_xy" in st_calls[0][3]

    # stand_talk also accepts soft == nid even when trust source is not classic-db,
    # and still returns 'today' when soft != nid.
    drv.last_hud = {"soft": "0"}
    assert drv.stand_talk(t, (48.94, 86.54), "npc 211033") == "today"
    drv.last_hud = {"soft": "211033"}
    out_st = drv.stand_talk(t, (48.94, 86.54), "npc 211033")
    assert isinstance(out_st, tuple) and out_st[0] == "visited"


# ---------------------------------------------------------------------------
# Item 6: _drv48_drop_unneeded_jump relaxes narrow up to 6.0 yd when 3D open
# ---------------------------------------------------------------------------
def test_item6_drop_unneeded_jump_extends_open_narrow_to_6yd():
    drv = _make_stub_driver()
    drv.ex = type("E", (), {"kind": "live"})()
    drv.named_shape = lambda: None
    drv._seg_water_hazard_clear = lambda ax, ay, bx, by, r: True

    sy = drv.m.sy
    wleg = [
        {"x": 70.64, "y": 57.70, "mode": "run", "flags": ["narrow"]},
        {"x": 70.64, "y": 57.70 + 1.5 / sy, "mode": "run", "flags": ["jump", "narrow"]},
        {"x": 70.64, "y": 57.70 + 3.0 / sy, "mode": "run", "flags": ["narrow"]},
        {"x": 70.64, "y": 57.70 + 4.8 / sy, "mode": "run", "flags": ["narrow"]},
        {"x": 70.64, "y": 57.70 + 6.7 / sy, "mode": "run", "flags": ["narrow"]},  # 5.2 yd after k=1
        {"x": 70.64, "y": 57.70 + 9.0 / sy, "mode": "run", "flags": ["narrow"]},  # 7.5 yd after k=1 (> 6.0 yd)
    ]
    P = [drv.m.to_yd(q["x"], q["y"]) for q in wleg]
    cum = [0.0]
    for i in range(1, len(P)):
        cum.append(cum[-1] + math.hypot(P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]))

    # Mark an unproven against-stepdown on the jump segment so the 3D check path (via_3d_wide) runs
    drv.m._against_stepdown = lambda a, b: (70.64, 57.70 + 1.5 / sy) if abs(b[1] - P[2][1]) < 0.05 else None

    # 1) Open 3D floor (clr=1.20) relaxes narrow at 5.2 yd (idx 4), keeps narrow at 7.5 yd (idx 5)
    drv._mesh3d_walkable_runner = lambda payload: {"ok": True, "max_step_up_yd": 0.02, "min_clr_yd": 1.20}
    new_open, _ = drv._drv48_drop_unneeded_jump(wleg, P, cum, 1, (0.0, 1.0), "test", allow_3d=True)
    assert new_open is not None
    assert "jump" not in new_open[1]["flags"]
    assert "narrow" not in new_open[4]["flags"]
    assert "narrow" in new_open[5]["flags"]

    # 2) Tight tail (clr=0.40 on extended tail segment) keeps narrow at idx 4
    drv._mesh3d_walkable_cache = {}

    def _tight_tail(payload):
        pts = payload["pts"]
        if len(pts) == 2 and pts[1][1] > 57.70 + 5.5 / sy:
            return {"ok": True, "max_step_up_yd": 0.02, "min_clr_yd": 0.40}
        return {"ok": True, "max_step_up_yd": 0.02, "min_clr_yd": 1.20}

    drv._mesh3d_walkable_runner = _tight_tail
    new_tight, _ = drv._drv48_drop_unneeded_jump(wleg, P, cum, 1, (0.0, 1.0), "test", allow_3d=True)
    assert new_tight is not None
    assert "narrow" not in new_tight[2]["flags"]
    assert "narrow" in new_tight[4]["flags"]


# ---------------------------------------------------------------------------
# Item 7: batch check_segments_walkable_3d + _drv48_relax_open_street
# ---------------------------------------------------------------------------
def test_item7_batch_check_segments_walkable_3d_runner():
    assert mesh_connector.check_segments_walkable_3d([]) == []
    segs = [[(71.30, 56.60), (71.26, 56.62), (71.22, 56.65)]]
    unsup = mesh_connector.check_segments_walkable_3d(segs, mapid=9999)
    assert unsup[0]["ok"] is False and "unsupported_map" in unsup[0]["why"]

    got = mesh_connector.check_segments_walkable_3d(
        segs, mapid=1453,
        runner=lambda payload: {"ok": True, "results": [{"ok": True, "min_clr_yd": 1.20}]}
    )
    assert got == [{"ok": True, "min_clr_yd": 1.20}]

    bad = mesh_connector.check_segments_walkable_3d(segs, mapid=1453, runner=lambda payload: {"ok": False})
    assert bad[0]["ok"] is False and bad[0]["why"] == "mesh3d_bad_batch"


def test_item7_relax_open_street_drops_open_stops_and_keeps_guarded():
    drv = _make_stub_driver()
    drv.ex = type("E", (), {"kind": "live"})()
    drv.named_shape = lambda: None
    drv._seg_water_hazard_clear = lambda ax, ay, bx, by, r: True

    sx, sy = drv.m.sx, drv.m.sy

    def step(p, yd, deg):
        rad = math.radians(deg)
        return (p[0] + yd * math.cos(rad) / sx, p[1] + yd * math.sin(rad) / sy)

    p0 = (71.00, 60.00)
    p1 = step(p0, 5.0, 0.0)
    p2 = step(p1, 5.0, 40.0)   # turn at p1 = +40 deg
    p3 = step(p2, 5.0, 0.0)    # turn at p2 = -40 deg
    p4 = step(p3, 6.0, 55.0)   # turn at p3 = +55 deg (> 48 deg)
    p5 = step(p4, 6.0, 55.0)   # straight tail so p3 is > 4 yd from end
    wleg = [
        {"x": p0[0], "y": p0[1], "mode": "run", "flags": ["narrow"]},
        {"x": p1[0], "y": p1[1], "mode": "run", "flags": ["narrow", "stop"]},
        {"x": p2[0], "y": p2[1], "mode": "run", "flags": ["narrow", "stop"]},
        {"x": p3[0], "y": p3[1], "mode": "run", "flags": ["narrow", "stop"]},
        {"x": p4[0], "y": p4[1], "mode": "run", "flags": ["narrow"]},
        {"x": p5[0], "y": p5[1], "mode": "run", "flags": ["narrow", "stop"]},
    ]

    def _batch_runner(payload):
        assert payload["mode"] == "walkable_segs"
        res = []
        for seg in payload["segs"]:
            mid = seg[1]
            if abs(mid[0] - p2[0]) < 1e-4 and abs(mid[1] - p2[1]) < 1e-4:
                res.append({"ok": False, "why": "min_clr_0.60", "min_clr_yd": 0.60})
            else:
                res.append({"ok": True, "min_clr_yd": 1.20})
        return {"ok": True, "results": res}

    drv._mesh3d_walkable_runner = _batch_runner
    out = drv._drv48_relax_open_street(wleg, "test_open")
    assert out[1]["flags"] == []  # open +40 deg: both stop & narrow relaxed
    assert "stop" in out[2]["flags"] and "narrow" in out[2]["flags"]  # tight clr=0.60 kept
    assert "stop" in out[3]["flags"] and "narrow" in out[3]["flags"]  # >48 deg kept
    assert out[4]["flags"] == []  # straight open point relaxed
    assert "stop" in out[5]["flags"]  # final vertex untouched

    # Water hazard guard: if water within 2.5 yd at p1, p1 keeps stop + narrow
    drv._mesh3d_walkable_batch_cache = {}
    drv._seg_water_hazard_clear = lambda ax, ay, bx, by, r: False
    out_w = drv._drv48_relax_open_street(wleg, "test_water")
    assert "stop" in out_w[1]["flags"] and "narrow" in out_w[1]["flags"]

    # Cumulative same-sign turn > 80 deg within 4.6 yd: keep stop on at least one corner
    drv._mesh3d_walkable_batch_cache = {}
    drv._seg_water_hazard_clear = lambda ax, ay, bx, by, r: True
    q0 = (71.00, 60.00)
    q1 = step(q0, 5.0, 0.0)
    q2 = step(q1, 2.0, 45.0)   # +45 deg at q1
    q3 = step(q2, 6.0, 90.0)   # +45 deg at q2 (2 yd away -> 90 deg > 80 deg same-sign!)
    wleg_cum = [
        {"x": q0[0], "y": q0[1], "mode": "run", "flags": ["narrow"]},
        {"x": q1[0], "y": q1[1], "mode": "run", "flags": ["narrow", "stop"]},
        {"x": q2[0], "y": q2[1], "mode": "run", "flags": ["narrow", "stop"]},
        {"x": q3[0], "y": q3[1], "mode": "run", "flags": ["narrow", "stop"]},
    ]
    drv._mesh3d_walkable_runner = lambda payload: {
        "ok": True, "results": [{"ok": True, "min_clr_yd": 1.20} for _ in payload["segs"]]
    }
    out_c = drv._drv48_relax_open_street(wleg_cum, "test_cum")
    assert "stop" in out_c[1]["flags"] or "stop" in out_c[2]["flags"]
