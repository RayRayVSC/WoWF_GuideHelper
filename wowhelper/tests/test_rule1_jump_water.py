"""Offline tests for Item #3 (jump_bend active fix) and Item #5 (proven water_step Rule 1/3 fix)."""
import math
import os
import subprocess
import sys

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
WOWHELPER_DIR = os.path.dirname(TESTS_DIR)
ROOT_DIR = os.path.dirname(WOWHELPER_DIR)
if WOWHELPER_DIR not in sys.path:
    sys.path.insert(0, WOWHELPER_DIR)

import navdrive as nd  # noqa: E402
import navmap  # noqa: E402


class _StepMap:
    """Lightweight NavMap stub for testing rule1_water_step and drv48_jump_check without 22 GB map loads."""

    def __init__(self, stepdowns=None, nojump_pts=None, own_pass_map=None, cls=None, known_stalls=None):
        self.mapid = 1453
        self.sx = 17.7
        self.sy = 11.8
        self.stepdowns = list(stepdowns or ())
        self._nojump_pts = list(nojump_pts or ())
        self._own_pass = dict(own_pass_map or {})
        self.cls = dict(cls or {})
        self.known_stalls = list(known_stalls or ())
        self.built_once = True
        self.dir = None

    def to_yd(self, x, y):
        return x * self.sx, y * self.sy

    def to_pct(self, ux, uy):
        return ux / self.sx, uy / self.sy

    def yd_dist(self, ax, ay, bx, by):
        return math.hypot((bx - ax) * self.sx, (by - ay) * self.sy)

    def _against_stepdown(self, A, B):
        L = math.hypot(B[0] - A[0], B[1] - A[1])
        if L < 0.1:
            return None
        h = math.degrees(math.atan2(B[1] - A[1], B[0] - A[0])) % 360.0
        for (sx, sy, hd) in self.stepdowns:
            if abs((h - hd + 180.0) % 360.0 - 180.0) <= 120.0:
                continue
            wx, wy = self.to_yd(sx, sy)
            if navmap.dist_pt_seg(wx, wy, A[0], A[1], B[0], B[1]) <= 1.2:
                return (sx, sy)
        return None

    def no_jump_at(self, wx, wy):
        for (nx, ny) in self._nojump_pts:
            ux, uy = self.to_yd(nx, ny)
            if math.hypot(ux - wx, uy - wy) <= 1.5:
                return True
        return False

    def own_passed(self, wx, wy, _heading, r=1.5):
        for (px, py), val in self._own_pass.items():
            ux, uy = self.to_yd(px, py)
            if math.hypot(ux - wx, uy - wy) <= r:
                return val
        return None

    def route_in_avoid(self, _pts):
        return None

    def own_covers_segment(self, ax, ay, bx, by):
        return True


def _make_driver(m, cfg=None):
    drv = object.__new__(nd.Driver)
    drv.m = m
    drv.cfg = dict({"rule1_run_all": True, "jump_bend_check": True, "jump_bend_yd": 1.5}, **(cfg or {}))
    drv.leg_no = 1
    drv.stats = {}
    drv._logs = []
    drv.log = drv._logs.append
    drv._cur_label = "test"
    drv.named_shape = lambda: None
    drv.run_speed_yds = lambda: 9.1
    drv.drv48_jump_air_ms = lambda _xy, _h: (1085.0, "stub", 749.0)
    drv.drv48_conflict = lambda x, y, kind, why, tried, label: drv._logs.append(
        "CONFLICT %s %.4f,%.4f %s | %s" % (kind, x, y, why, tried)
    )
    return drv


def _load_route_file(path):
    pts = []
    with open(path, encoding="ascii") as f:
        for ln in f:
            if not ln.startswith("p "):
                continue
            toks = ln.split()
            x, y = float(toks[1]), float(toks[2])
            mode = toks[3] if len(toks) > 3 and toks[3] in ("run", "walk") else "walk"
            flags = [t for t in toks[4:] if not t.startswith("#")]
            pts.append({"x": x, "y": y, "mode": mode, "flags": flags, "tol": None, "why": "connector" if mode == "walk" else None})
    return pts


def test_proven_water_step_converts_to_run_and_drops_gentle_stop():
    # W58 at (58.3390, 64.3072), downhill heading 30 deg; route climbs at ~210 deg (+22 deg corner < 35 deg)
    m = _StepMap(
        stepdowns=[(58.3390, 64.3072, 30.0)],
        nojump_pts=[(58.3390, 64.3072)],
        own_pass_map={(58.3390, 64.3072): "run"},
    )
    drv = _make_driver(m)
    pts = [
        {"x": 58.4700, "y": 64.3600, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 58.2512, "y": 64.2372, "mode": "walk", "flags": ["narrow", "stop"], "tol": None, "why": "connector"},
        {"x": 58.0711, "y": 63.9892, "mode": "walk", "flags": ["narrow"], "tol": None, "why": "connector"},
    ]
    out = drv.rule1_exec(pts, stand=None)
    assert [q["mode"] for q in out] == ["run", "run", "run"]
    assert "stop" not in out[1]["flags"]
    assert "narrow" in out[1]["flags"]
    assert drv.stats.get("rule1_water_step_n", 0) == 0
    assert drv.stats.get("rule1_water_step_proven_run", 0) >= 1
    assert drv.stats.get("rule1_water_step_stops_dropped", 0) == 1


def test_unproven_or_too_close_to_water_step_stays_walk():
    # Unproven (own_passed is None): must keep walk narrow stop
    m_unp = _StepMap(
        stepdowns=[(58.3390, 64.3072, 30.0)],
        nojump_pts=[(58.3390, 64.3072)],
        own_pass_map={},
    )
    drv1 = _make_driver(m_unp)
    pts = [
        {"x": 58.4700, "y": 64.3600, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 58.2512, "y": 64.2372, "mode": "walk", "flags": ["narrow", "stop"], "tol": None, "why": "connector"},
        {"x": 58.0711, "y": 63.9892, "mode": "run", "flags": ["narrow"], "tol": None},
    ]
    out1 = drv1.rule1_exec(pts, stand=None)
    assert out1[1]["mode"] == "walk" and "stop" in out1[1]["flags"]
    assert drv1.stats.get("rule1_water_step_n") == 1

    # Proven, but WATER cell is only 0.5 yd away (< 1.5 yd): must keep walk narrow stop!
    wx, wy = m_unp.to_yd(58.3390, 64.3072)
    m_wet = _StepMap(
        stepdowns=[(58.3390, 64.3072, 30.0)],
        nojump_pts=[(58.3390, 64.3072)],
        own_pass_map={(58.3390, 64.3072): "run"},
        cls={(int(math.floor(wx)), int(math.floor(wy))): navmap.WATER},
    )
    drv2 = _make_driver(m_wet)
    out2 = drv2.rule1_exec(pts, stand=None)
    assert out2[1]["mode"] == "walk" and "stop" in out2[1]["flags"]


def test_jump_bend_drops_unneeded_jump_but_keeps_needed_jump():
    # Unneeded jump at 54.5922,53.7944 over proven run-passable step S54 with 0 stalls
    m_ok = _StepMap(
        stepdowns=[(54.5386, 53.6790, 35.0)],
        own_pass_map={(54.5386, 53.6790): "run"},
    )
    drv_ok = _make_driver(m_ok)
    wleg = [
        {"x": 54.6873, "y": 53.9973, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 54.6440, "y": 53.9148, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 54.5922, "y": 53.7944, "mode": "run", "flags": ["jump"], "tol": None},
        {"x": 54.5286, "y": 53.6465, "mode": "run", "flags": [], "tol": None},
        {"x": 54.4737, "y": 53.5785, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 54.1853, "y": 53.2800, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 53.8693, "y": 52.8314, "mode": "run", "flags": ["narrow"], "tol": None},
    ]
    out_ok = drv_ok.drv48_jump_check(wleg, "go 52.15,45.62")
    assert "jump" not in out_ok[2]["flags"]
    assert "narrow" in out_ok[2]["flags"] and "narrow" in out_ok[3]["flags"]
    assert drv_ok.stats.get("jump_bend_dropped_proven") == 1
    assert not any(ln.startswith("CONFLICT jump_") for ln in drv_ok._logs)

    # Genuine ledge: logged stall right at the jump point -> must NOT drop jump
    jx, jy = m_ok.to_yd(54.5922, 53.7944)
    m_stall = _StepMap(
        stepdowns=[(54.5386, 53.6790, 35.0)],
        own_pass_map={(54.5386, 53.6790): "run"},
        known_stalls=[(jx, jy, 232.0)],
    )
    drv_st = _make_driver(m_stall, cfg={"jump_bend_straighten": False})
    out_st = drv_st.drv48_jump_check(wleg, "go 52.15,45.62")
    assert "jump" in out_st[2]["flags"]
    assert any(ln.startswith("CONFLICT jump_bend") for ln in drv_st._logs)


def test_real_route_183121_measured_with_rules_check(tmp_path):
    route_in = os.path.join(ROOT_DIR, "logs", "nav2", "route_183121_0001.txt")
    if not os.path.isfile(route_in):
        return
    pts = _load_route_file(route_in)
    # Populate the 3 exact step-downs from 2026-12-02 walk (all proven run-passable with 0 stalls)
    m = _StepMap(
        stepdowns=[
            (58.3390, 64.3072, 30.0),
            (54.5386, 53.6790, 35.0),
            (54.1942, 53.3482, 40.0),
        ],
        nojump_pts=[(58.3390, 64.3072), (54.1942, 53.3482)],
        own_pass_map={
            (58.3390, 64.3072): "run",
            (54.5386, 53.6790): "run",
            (54.1942, 53.3482): "run",
        },
    )
    drv = _make_driver(m)
    wleg = drv.rule1_exec(pts, stand=None)
    wleg = drv.drv48_jump_check(wleg, "go 52.15,45.62")

    assert all(q["mode"] == "run" for q in wleg)
    assert not any("jump" in (q.get("flags") or []) for q in wleg)
    assert not any(ln.startswith("CONFLICT ") for ln in drv._logs)

    rc_script = os.path.join(ROOT_DIR, "wowhelper_dev", "rules_check", "rules_check.py")
    rc_out = os.path.join(ROOT_DIR, "wowhelper_dev", "rules_check", "out")
    os.makedirs(rc_out, exist_ok=True)
    out_route = os.path.join(rc_out, "route_183121_fixed_pytest.txt")
    tag = "pytest_fixed_183121"
    try:
        navmap.write_route(out_route, 1453, 17.7, 11.8, wleg, "fixed 183121", mmscale=21.3, mmscale_in=23.7)
        cp = subprocess.run(
            [sys.executable, "-B", rc_script, "routes", out_route, "--out", rc_out, "--tag", tag],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=True,
        )
        out_txt = cp.stdout.decode("utf-8", "replace")
        rep_path = os.path.join(rc_out, "REPORT_%s.md" % tag)
        assert os.path.isfile(rep_path), out_txt
        rep = open(rep_path, encoding="utf-8").read()
        # Baseline had: clip 22.4 yd seg 22.4 yd pts 4; r3 stop 12 (Round 5: 10, Round 7 open_street_relax: 7)
        assert "clip 0.0 yd seg 0.0 yd pts 0" in rep, rep
        assert "r3 stop 7 hard 0 soft 0" in rep, rep
    finally:
        for fn in (
            "route_183121_fixed_pytest.txt",
            "REPORT_%s.md" % tag,
            "routes_%s.tsv" % tag,
            "routes_%s_details.tsv" % tag,
        ):
            p_ = os.path.join(rc_out, fn)
            if os.path.isfile(p_):
                os.remove(p_)


def test_round4_slow_jump_dropped_when_proven_run_kept_when_unproven():
    """(Round 4 live fix) slow_jump at 54.5948,53.7918 (t1/t3) has 0 stalls and proven run-passable
    step-down 54.5386,53.6790 -> drops both 'jump' and 'slow' with zero slow_jump conflict;
    unproven ledge 52.2112,50.6607 (t2) keeps slow_jump and logs the conflict."""
    wleg_proven = [
        {"x": 54.8200, "y": 54.1500, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 54.6800, "y": 53.9500, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 54.5948, "y": 53.7918, "mode": "run", "flags": ["jump", "slow"], "tol": None},
        {"x": 54.5948, "y": 53.7917, "mode": "run", "flags": ["jump", "slow"], "tol": None},
        {"x": 54.4700, "y": 53.5800, "mode": "run", "flags": ["narrow"], "tol": None},
    ]
    m_ok = _StepMap(
        stepdowns=[(54.5386, 53.6790, 35.0)],
        own_pass_map={(54.5386, 53.6790): "run"},
    )
    drv_ok = _make_driver(m_ok)
    out_ok = drv_ok.drv48_jump_check(wleg_proven, "t1")
    assert all("jump" not in q["flags"] and "slow" not in q["flags"] for q in out_ok)
    assert "narrow" in out_ok[2]["flags"] and "narrow" in out_ok[3]["flags"]
    assert not any(ln.startswith("CONFLICT slow_jump") for ln in drv_ok._logs)

    # Unproven ledge (t2 at 52.2112,50.6607): step-down NOT proven run -> keep slow_jump
    wleg_unp = [
        {"x": 52.0500, "y": 50.8500, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 52.2112, "y": 50.6607, "mode": "run", "flags": ["jump", "slow"], "tol": None},
        {"x": 52.3500, "y": 50.5800, "mode": "run", "flags": ["narrow"], "tol": None},
    ]
    m_unp = _StepMap(stepdowns=[(52.2906, 50.6230, 145.0)], own_pass_map={})
    drv_unp = _make_driver(m_unp)
    out_unp = drv_unp.drv48_jump_check(wleg_unp, "t2")
    assert "jump" in out_unp[1]["flags"] and "slow" in out_unp[1]["flags"]
    assert any(ln.startswith("CONFLICT slow_jump") for ln in drv_unp._logs)


def test_round4_connector_run_proven_on_water_step_stairs():
    """(Round 4 live fix) drv48_connector_run must not emit false connector_run_unproven conflicts on
    water_step staircases already proven run-passable and water-clear by _water_step_proven_run."""
    wleg = [
        {"x": 58.4700, "y": 64.3600, "mode": "run", "flags": ["narrow"], "why": None},
        {"x": 58.2512, "y": 64.2371, "mode": "run", "flags": ["narrow"], "why": "connector"},
        {"x": 58.1806, "y": 64.1524, "mode": "run", "flags": ["narrow"], "why": "connector"},
    ]
    m_ok = _StepMap(
        stepdowns=[(58.3390, 64.3072, 30.0)],
        nojump_pts=[(58.3390, 64.3072)],
        own_pass_map={(58.3390, 64.3072): "run"},
    )
    drv_ok = _make_driver(m_ok, cfg={"connector_run": True})
    drv_ok.drv48_connector_run(wleg, "t1")
    assert not any(ln.startswith("CONFLICT connector_run_unproven") for ln in drv_ok._logs), drv_ok._logs

    # Unproven step-down must still log connector_run_unproven
    m_unp = _StepMap(stepdowns=[(58.3390, 64.3072, 30.0)], nojump_pts=[(58.3390, 64.3072)], own_pass_map={})
    drv_unp = _make_driver(m_unp, cfg={"connector_run": True})
    drv_unp.drv48_connector_run(wleg, "t1")
    assert any(ln.startswith("CONFLICT connector_run_unproven") for ln in drv_unp._logs), drv_unp._logs


def test_round4_jump_landing_narrow_relaxed_open_street_and_kept_near_water():
    """(Round 4 live fix: 66.96,71.84 & 68.25,72.98 on 352; 51.54,56.10 on t3)
    Post-jump landing points within flight+pad on open water/stall-free street drop 'narrow' to prevent
    1.6-1.8 s sideways recentres, while points near water keep 'narrow'."""
    wleg = [
        {"x": 65.7322, "y": 70.7732, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 66.4610, "y": 71.4232, "mode": "run", "flags": ["jump"], "tol": None},
        {"x": 66.5969, "y": 71.5445, "mode": "run", "flags": [], "tol": None},
        {"x": 67.6836, "y": 72.3438, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 68.5867, "y": 73.4194, "mode": "run", "flags": ["narrow"], "tol": None},
    ]
    m_open = _StepMap()
    drv = _make_driver(m_open)
    out = drv._drv48_relax_jump_landing_narrow(wleg, "352")
    assert "narrow" not in out[3]["flags"]
    assert "narrow" in out[4]["flags"]  # far past landing zone (> 12 yd from jump)
    assert drv.stats.get("jump_land_narrow_relaxed") == 1

    # Water right next to landing segment -> MUST keep 'narrow'
    wx, wy = m_open.to_yd(67.1, 71.9)
    m_wet = _StepMap(cls={(int(math.floor(wx)), int(math.floor(wy))): navmap.WATER})
    drv_wet = _make_driver(m_wet)
    out_wet = drv_wet._drv48_relax_jump_landing_narrow(wleg, "352_wet")
    assert "narrow" in out_wet[3]["flags"]


def test_round5_slow_jump_3d_walkable_drop_and_spurious_stop_cleanup():
    """(Round 5 live fix: 70.6350,57.8481 & 70.7045,58.2812 in goldshire_a / walk2_4495)
    When own_passed cannot prove a slow_jump step-down (because previous runs always jumped over it),
    allow_3d drops the slow_jump + twin + spurious gentle-corner against-stepdown 'stop' ONLY when
    3D single-floor LOS confirms walkability, no 'drop' step-down is within 2 yd, and water/stalls are clear."""
    wleg = [
        {"x": 70.6208, "y": 57.7155, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 70.6350, "y": 57.8481, "mode": "run", "flags": ["jump", "slow"], "tol": None},
        {"x": 70.6376, "y": 57.8731, "mode": "run", "flags": ["jump", "slow"], "tol": None},
        {"x": 70.6516, "y": 58.0042, "mode": "run", "flags": [], "tol": None},
        {"x": 70.7045, "y": 58.2812, "mode": "run", "flags": ["narrow", "stop"], "tol": None},
        {"x": 70.8802, "y": 58.6155, "mode": "run", "flags": ["narrow"], "tol": None},
    ]
    # Step-down at 70.6930,57.9500 (downhill NW ~248 deg), NOT proven by own_passed
    m_unp = _StepMap(stepdowns=[(70.6930, 57.9500, 248.0)], own_pass_map={})

    # 1. Mock 3D walkable -> drops both jump+slow points AND drops spurious 'stop' at pt 4 (70.7045,58.2812)
    drv_ok = _make_driver(m_unp)
    drv_ok._mesh3d_walkable_runner = lambda _p: {
        "ok": True, "why": "ok", "max_step_up_yd": 0.01, "total_rise_yd": 0.0, "min_clr_yd": 1.2
    }
    out_ok = drv_ok.drv48_jump_check(wleg, "goldshire_a")
    assert all("jump" not in q["flags"] and "slow" not in q["flags"] for q in out_ok), out_ok
    assert "stop" not in out_ok[4]["flags"], out_ok[4]
    assert drv_ok.stats.get("jump_bend_dropped_3d") == 2
    assert drv_ok.stats.get("jump_bend_stops_dropped") == 1
    assert not any(ln.startswith("CONFLICT slow_jump") for ln in drv_ok._logs)

    # 2. Mock 3D rejected (e.g. multifloor / los_blocked) -> MUST keep slow_jump and stop
    drv_no = _make_driver(m_unp)
    drv_no._mesh3d_walkable_runner = lambda _p: {"ok": False, "why": "los_blocked"}
    out_no = drv_no.drv48_jump_check(wleg, "goldshire_a_blocked")
    assert "jump" in out_no[1]["flags"] and "slow" in out_no[1]["flags"]
    assert "stop" in out_no[4]["flags"]
    assert any(ln.startswith("CONFLICT slow_jump") for ln in drv_no._logs)

    # 3. Logged 'drop' step-down within 2 yd -> MUST refuse 3D drop even if runner would pass
    p0 = m_unp.to_yd(70.6930, 57.9500)
    p1 = m_unp.to_yd(70.6840, 57.9184)
    m_drop = _StepMap(stepdowns=[(70.6930, 57.9500, 248.0)], own_pass_map={})
    orig_ag = m_drop._against_stepdown
    m_drop.stepdowns = [(p0, p1, 248.0, (70.6930, 57.9500, 70.6840, 57.9184), "drop")]
    m_drop._against_stepdown = lambda A, B: (70.6930, 57.9500) if math.hypot(B[0] - A[0], B[1] - A[1]) >= 0.1 else None
    drv_drop = _make_driver(m_drop)
    drv_drop._mesh3d_walkable_runner = lambda _p: {"ok": True, "why": "ok", "max_step_up_yd": 0.0, "min_clr_yd": 1.2}
    out_drop = drv_drop.drv48_jump_check(wleg, "drop_guard")
    assert "jump" in out_drop[1]["flags"] and "slow" in out_drop[1]["flags"]
    assert orig_ag is not None


def test_round5_real_3d_walkable_seg_accepts_7063_rejects_multifloor_and_steps():
    """Real walkgrid_dd.npz check: 70.6350,57.8481 (goldshire_a downhill street) passes 3D single-floor LOS,
    while 52.2112,50.6607 (t2 multi-floor), 74.5699,55.9717 (building step), and 61.10,69.95 (AH curb) fail."""
    import mesh_connector as mc
    if not mc.available():
        return

    ok_res = mc.check_segment_walkable_3d([
        (70.6208, 57.7155),
        (70.6350, 57.8481),
        (70.6376, 57.8731),
        (70.6516, 58.0042),
        (70.7045, 58.2812),
    ])
    assert ok_res["ok"], ok_res
    assert ok_res["max_step_up_yd"] <= 0.1 and ok_res["min_clr_yd"] >= 1.0, ok_res

    bad_t2 = mc.check_segment_walkable_3d([
        (52.0500, 50.8500),
        (52.2112, 50.6607),
        (52.3500, 50.5800),
    ])
    assert not bad_t2["ok"] and "multifloor" in bad_t2["why"], bad_t2

    bad_74 = mc.check_segment_walkable_3d([
        (74.5699, 55.9717),
        (74.6950, 55.9000),
    ])
    assert not bad_74["ok"], bad_74

    bad_ah = mc.check_segment_walkable_3d([
        (61.1033, 69.9465),
        (60.9547, 70.0507),
    ])
    assert not bad_ah["ok"], bad_ah


def test_round6_3d_dropped_slow_jump_relaxes_open_narrow_and_guards_tight():
    """Round 6 (B.1, 70.6096,58.0240 0.33s curb narrow pause): when a slow_jump is dropped via 3D single-floor LOS
    on a wide open street (min_clr >= 1.0 yd, water/hazard clear >= 2.0 yd, stall-free >= 1.5 yd, avoid-free,
    gentle corner < 35 deg), 'narrow' is relaxed across the exit (idx 79..82) so normal turning drift (< 1.5 yd)
    does not halt at the 0.5 yd narrow limit; tight clearance (< 1.0 yd) or nearby water (< 2.0 yd) keeps narrow."""
    wleg = [
        {"x": 70.6533, "y": 57.6161, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 70.6208, "y": 57.7155, "mode": "run", "flags": ["narrow"], "tol": None},
        {"x": 70.6350, "y": 57.8481, "mode": "run", "flags": ["jump", "slow"], "tol": None},
        {"x": 70.6376, "y": 57.8731, "mode": "run", "flags": ["jump", "slow"], "tol": None},
        {"x": 70.6516, "y": 58.0042, "mode": "run", "flags": [], "tol": None},
        {"x": 70.7044, "y": 58.2813, "mode": "run", "flags": ["narrow", "stop"], "tol": None},
        {"x": 70.8807, "y": 58.6145, "mode": "run", "flags": ["narrow"], "tol": None},
    ]
    m_unp = _StepMap(stepdowns=[(70.6930, 57.9500, 248.0)], own_pass_map={})

    # 1. Wide 3D clearance (1.20 yd >= 1.0) + clear water/stalls -> relaxes narrow on pt 3 (twin) and pt 5 (70.7044)
    drv_open = _make_driver(m_unp)
    drv_open._mesh3d_walkable_runner = lambda _p: {
        "ok": True, "why": "ok", "max_step_up_yd": 0.01, "total_rise_yd": 0.0, "min_clr_yd": 1.20
    }
    out_open = drv_open.drv48_jump_check(wleg, "v5ab_open")
    assert all("jump" not in q["flags"] and "slow" not in q["flags"] for q in out_open), out_open
    assert "stop" not in out_open[5]["flags"], out_open[5]
    assert "narrow" not in out_open[3]["flags"], out_open[3]
    assert "narrow" not in out_open[5]["flags"], out_open[5]
    assert drv_open.stats.get("jump_bend_narrow_relaxed", 0) >= 1

    # 2. Tight 3D clearance (0.85 yd < 1.0) -> still drops jump/stop, MUST keep narrow
    drv_tight = _make_driver(m_unp)
    drv_tight._mesh3d_walkable_runner = lambda _p: {
        "ok": True, "why": "ok", "max_step_up_yd": 0.01, "total_rise_yd": 0.0, "min_clr_yd": 0.85
    }
    out_tight = drv_tight.drv48_jump_check(wleg, "v5ab_tight")
    assert all("jump" not in q["flags"] for q in out_tight)
    assert "narrow" in out_tight[2]["flags"] and "narrow" in out_tight[5]["flags"], out_tight

    # 3. Water within 1.8 yd (< 2.0 open-narrow guard, >= 1.5 jump-drop guard) -> keeps narrow
    drv_wat = _make_driver(m_unp)
    drv_wat._mesh3d_walkable_runner = lambda _p: {
        "ok": True, "why": "ok", "max_step_up_yd": 0.01, "total_rise_yd": 0.0, "min_clr_yd": 1.20
    }
    drv_wat._seg_water_hazard_clear = lambda ax, ay, bx, by, margin: margin <= 1.6
    out_wat = drv_wat.drv48_jump_check(wleg, "v5ab_water_guard")
    assert all("jump" not in q["flags"] for q in out_wat)
    assert "narrow" in out_wat[5]["flags"], out_wat[5]


def test_round6_water_proven_pass_holds_build_no_midwalk_rebuild(tmp_path):
    """Round 6 (B.2, navtest_v5tram_1203_150118 73.8s mid-walk builds): a waterahead stop on an executor-proven
    clean stretch must hold the existing map build across both the waterahead retraction (Leg 1 -> Leg 2) AND
    the clean 40 yd pass leg (Leg 2 -> Leg 3), so zero mid-walk map builds run before arrival; the final
    report-first build runs once after arrival and folds all legs + the retraction."""
    d = str(tmp_path / "map9960")
    os.makedirs(d, exist_ok=True)
    # 120 yd verified straight road x=50..110, y=50 (scale 2x2 yd/pct)
    m = navmap.NavMap(9960, mapdir=d, scale=(2.0, 2.0))
    m.log_walked("exec:seed:1", [(1000.0 + i * 0.1, 50.0 + i * 0.5, 50.0, "0x20007") for i in range(121)])
    m.log_walked("exec:seed:2", [(1020.0 + i * 0.1, 110.0 - i * 0.5, 50.0, "0x20007") for i in range(121)])
    m.log_cover([(50.0 + i * 2.0, 50.0) for i in range(31)], "exec:seed:1:out")
    # Against-direction step-down on Leg 2 so leg_against_unproven -> own_passed -> nodes_near -> ensure() runs
    m.log_stepdown(75.0, 50.0, 74.0, 50.0, 200, 180.0, "exec:seed:2", "step", 200)
    m.build()
    assert m.built is True
    gen0 = m._build_gen

    def _csv(name, x0, x1):
        p = str(tmp_path / name)
        with open(p, "w", encoding="ascii", newline="\n") as f:
            f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys\n")
            steps = max(2, int(abs(x1 - x0) * 2))
            for i in range(steps + 1):
                x = x0 + (x1 - x0) * i / float(steps)
                f.write("%d,%.4f,50.0000,0.0,9.1,0x24007,0x04000,1,0.0,W\n" % (i * 50, x))
        return p

    wf1 = str(tmp_path / "leg1_water.txt")
    with open(wf1, "w", encoding="ascii", newline="\n") as f:
        f.write("72.0000 50.0000 7.0\n")

    outdir = str(tmp_path / "logs")
    os.makedirs(outdir, exist_ok=True)
    calls = []

    class _FakeExec(object):
        def __init__(self):
            self.kind = "sim"
            self.outdir = outdir
            self.walk_before_once = None
            self.t = 100.0

        def route_path(self, n):
            return os.path.join(self.outdir, "r_%d.txt" % n)

        def clock(self):
            self.t += 1.0
            return self.t

        def hud(self):
            return {"ok": True, "x": 50.0, "y": 50.0, "facing": 0.0, "flags1": "0x20007"}

        def walk(self, rp, timeout, shot=None, fall_ms=None):
            wb = list(self.walk_before_once or [])
            self.walk_before_once = None
            idx = len(calls) + 1
            calls.append((idx, wb, m._build_gen))
            if idx == 1:
                return {
                    "result": "waterahead", "pos": "65.0000,50.0000", "heading": "0.0",
                    "dist_yd": "30.0", "water_at_yd": "7.2", "flags1": "0x20007", "flags2": "0x04000",
                    "csv": _csv("w1.csv", 50.0, 65.0), "waterfile": wf1,
                    "mmzoom": "5", "mmset": "out", "mm_src": "table", "mm_out": "-", "mm_in": "23.70",
                    "mm_mode": "mixed", "walkmode": "run_verified", "line": "walk2 result=waterahead",
                }
            if idx == 2:
                return {
                    "result": "arrived", "pos": "85.0000,50.0000", "heading": "0.0",
                    "dist_yd": "40.0", "flags1": "0x20007", "flags2": "0x04000",
                    "csv": _csv("w2.csv", 65.0, 85.0),
                    "mmzoom": "5", "mmset": "out", "mm_src": "table", "mm_out": "21.30", "mm_in": "-",
                    "mm_mode": "out", "walkmode": "run_verified", "line": "walk2 result=arrived",
                }
            return {
                "result": "arrived", "pos": "109.0000,50.0000", "heading": "0.0",
                "dist_yd": "48.0", "flags1": "0x20007", "flags2": "0x04000",
                "csv": _csv("w3.csv", 85.0, 109.0),
                "mmzoom": "5", "mmset": "out", "mm_src": "table", "mm_out": "21.30", "mm_in": "-",
                "mm_mode": "out", "walkmode": "run_verified", "line": "walk2 result=arrived",
            }

        def walkmode(self, mode):
            return {"result": "ok", "state": mode}

    cfg = dict(nd.DEFAULT_CONFIG)
    cfg["water_pass_yd"] = 40.0
    cfg["water_pass_known_min"] = 0
    cfg["report_first_enabled"] = True
    cfg["replan_first"] = True
    cfg["kept_plan_enabled"] = True
    cfg["skip_redundant_walk_ingest"] = False
    cfg["leg_max_yd"] = 200.0
    logs = []
    drv = nd.Driver(m, _FakeExec(), logs.append, cfg)
    m.ensure()
    gen0 = m._build_gen
    drv._report_first_cmd = True
    drv.pos = (50.0, 50.0, 0.0)

    budget = drv.new_budget()
    st, msg = drv.go_to((109.0, 50.0), budget, "test_wp_hold", final_walk=False)
    assert st == "arrived", (st, msg)
    assert len(calls) == 3, calls
    assert calls[1][1] == ["navset:waterallsegs:0"], calls
    # ZERO mid-walk map builds across all 3 legs (gen stayed at gen0 before result line!)
    assert [c[2] for c in calls] == [gen0, gen0, gen0], calls
    assert m._build_gen == gen0, "no build should run before report_first_flush"
    assert drv.stats.get("water_proven_pass") == 1
    assert drv.stats.get("water_proven_pass_holds") == 1
    # Leg 1's water sources were retracted
    ret = [r["src"] for r in navmap.read_tsv(m.path("retract.tsv"))]
    assert any(":1:out" in s for s in ret), ret
    # Flushing report_first runs ONE build after arrival and clears postpone/hold
    assert drv.build_after_postpone("after test", late=True) is True
    assert m._build_gen == gen0 + 1
    assert m.built is True and not m.build_held() and not m.build_postponed()


def test_round6_water_proven_pass_releases_hold_if_pass_leg_fails(tmp_path):
    """Safety check: if the 40 yd pass leg ends non-arrived (e.g. offroute/stall), the held build is released
    so the map rebuilds before planning the recovery leg."""
    d = str(tmp_path / "map9961")
    os.makedirs(d, exist_ok=True)
    m = navmap.NavMap(9961, mapdir=d, scale=(2.0, 2.0))
    m.log_walked("exec:seed:1", [(1000.0 + i * 0.1, 50.0 + i * 0.5, 50.0, "0x20007") for i in range(121)])
    m.log_walked("exec:seed:2", [(1020.0 + i * 0.1, 110.0 - i * 0.5, 50.0, "0x20007") for i in range(121)])
    m.log_cover([(50.0 + i * 2.0, 50.0) for i in range(31)], "exec:seed:1:out")
    # Against-direction step-down on Leg 2 so leg_against_unproven -> own_passed -> nodes_near -> ensure() runs
    m.log_stepdown(75.0, 50.0, 74.0, 50.0, 200, 180.0, "exec:seed:2", "step", 200)
    m.build()
    gen0 = m._build_gen

    def _csv(name, x0, x1):
        p = str(tmp_path / name)
        with open(p, "w", encoding="ascii", newline="\n") as f:
            f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys\n")
            steps = max(2, int(abs(x1 - x0) * 2))
            for i in range(steps + 1):
                x = x0 + (x1 - x0) * i / float(steps)
                f.write("%d,%.4f,50.0000,0.0,9.1,0x24007,0x04000,1,0.0,W\n" % (i * 50, x))
        return p

    wf1 = str(tmp_path / "leg1_water.txt")
    with open(wf1, "w", encoding="ascii", newline="\n") as f:
        f.write("72.0000 50.0000 7.0\n")

    outdir = str(tmp_path / "logs")
    os.makedirs(outdir, exist_ok=True)
    gens_at_walk = []

    class _FakeExecFail(object):
        def __init__(self):
            self.kind = "sim"
            self.outdir = outdir
            self.walk_before_once = None
            self.t = 100.0

        def route_path(self, n):
            return os.path.join(self.outdir, "rf_%d.txt" % n)

        def clock(self):
            self.t += 1.0
            return self.t

        def hud(self):
            return {"ok": True, "x": 72.0, "y": 50.0, "facing": 0.0, "flags1": "0x20007"}

        def walk(self, rp, timeout, shot=None, fall_ms=None):
            self.walk_before_once = None
            idx = len(gens_at_walk) + 1
            gens_at_walk.append((idx, m._build_gen))
            if idx == 1:
                return {
                    "result": "waterahead", "pos": "65.0000,50.0000", "heading": "0.0",
                    "dist_yd": "30.0", "water_at_yd": "7.2", "flags1": "0x20007", "flags2": "0x04000",
                    "csv": _csv("f1.csv", 50.0, 65.0), "waterfile": wf1,
                    "mmzoom": "5", "mmset": "out", "mm_src": "table", "mm_out": "-", "mm_in": "23.70",
                    "mm_mode": "mixed", "walkmode": "run_verified", "line": "walk2 result=waterahead",
                }
            if idx == 2:
                return {
                    "result": "offroute", "pos": "72.0000,50.0000", "heading": "0.0",
                    "dist_yd": "14.0", "flags1": "0x20007", "flags2": "0x04000",
                    "csv": _csv("f2.csv", 65.0, 72.0), "contact": "wall",
                    "mmzoom": "5", "mmset": "out", "mm_src": "table", "mm_out": "21.30", "mm_in": "-",
                    "mm_mode": "out", "walkmode": "run_verified", "line": "walk2 result=offroute",
                }
            return {
                "result": "arrived", "pos": "109.0000,50.0000", "heading": "0.0",
                "dist_yd": "74.0", "flags1": "0x20007", "flags2": "0x04000",
                "csv": _csv("f3.csv", 72.0, 109.0),
                "mmzoom": "5", "mmset": "out", "mm_src": "table", "mm_out": "21.30", "mm_in": "-",
                "mm_mode": "out", "walkmode": "run_verified", "line": "walk2 result=arrived",
            }

        def walkmode(self, mode):
            return {"result": "ok", "state": mode}

    cfg = dict(nd.DEFAULT_CONFIG)
    cfg["water_pass_yd"] = 40.0
    cfg["water_pass_known_min"] = 0
    cfg["report_first_enabled"] = False
    cfg["replan_first"] = True
    cfg["kept_plan_enabled"] = True
    cfg["skip_redundant_walk_ingest"] = False
    cfg["leg_max_yd"] = 200.0
    logs = []
    drv = nd.Driver(m, _FakeExecFail(), logs.append, cfg)
    m.ensure()
    gen0 = m._build_gen
    drv.pos = (50.0, 50.0, 0.0)
    st, msg = drv.go_to((109.0, 50.0), drv.new_budget(), "test_wp_fail", final_walk=False)
    assert st == "arrived", (st, msg)
    # Leg 2 ran without rebuilding; after Leg 2 offroute+contact, the hold released and Leg 3 saw a fresh build
    assert gens_at_walk[0][1] == gen0 and gens_at_walk[1][1] == gen0, gens_at_walk
    assert gens_at_walk[2][1] > gen0, gens_at_walk
    assert drv.__dict__.get("_wp_hold") is None
