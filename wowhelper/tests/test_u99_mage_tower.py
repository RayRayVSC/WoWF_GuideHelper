"""Offline regression tests for U99 (Mage Tower levels zone + 3D floor ambiguity + auto-exit).

Covers all four offline-fixable parts of U99:
  1. navdrive._connector_mesh3d never selects or lands on a graph node inside a levels zone.
  2. navdrive.levels_single_floor is explicitly enabled by config and defaults off when absent.
  3. meshnav.py refuses stacked ambiguous roofed floors (134.8 vs 148.6 at 48.7608,87.4960) instead
     of blindly picking lowest_roofed, and supports --one-way when no return walk will run.
  4. navmenu.py place_gate allows single_outdoor inside levels, suppresses broken m on ambig_indoor,
     and records/runs proven mage_tower_exit.sh after an interactive stay at 211033 (Garion Wendell).

Pure ASCII, LF, no tabs. Strictly offline (never touches live WoW or sends keys).
"""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

TESTS_DIR = Path(__file__).resolve().parent
WOWHELPER_DIR = TESTS_DIR.parent
ROOT_DIR = WOWHELPER_DIR.parent
if str(WOWHELPER_DIR) not in sys.path:
    sys.path.insert(0, str(WOWHELPER_DIR))

import navdrive as nd  # noqa: E402
import navmap  # noqa: E402
import navmenu as nm  # noqa: E402
from .ownplace import settle  # noqa: E402
import navmenu_test as nt  # noqa: E402


MESH3D_PY = ROOT_DIR / "wowhelper_dev" / "mesh3d" / "venv" / "Scripts" / "python.exe"
MESH3D_CODE = ROOT_DIR / "wowhelper_dev" / "mesh3d" / "code"
MESH3D_GRID = ROOT_DIR / "wowhelper_dev" / "mesh3d" / "out" / "walkgrid_dd.npz"


def _make_levels_stub_driver(in_levels_nodes=()):
    class _Plan:
        def __init__(self, ok, level_unknown=False, reason=""):
            self.ok = ok
            self.level_unknown = level_unknown
            self.reason = reason
            self.length = 20.0
            self.pts = []

    class _StubMap:
        mapid = 1453
        CELL = 1.0
        ON_GRAPH_YD = 2.0

        def __init__(self):
            # Node 10: inside Mage Tower levels circle (49.1100, 84.4850)
            # Node 20: outside Mage Tower levels circle (51.3500, 82.0000)
            self.gx = {}
            self.gy = {}
            self.gadj = {10: [(11, 1.0)], 20: [(21, 1.0)]}
            self.gpoly = {10: 11094, 20: 9001}
            self.cls = {}
            self.gx[10], self.gy[10] = self.to_yd(49.1100, 84.4850)
            self.gx[20], self.gy[20] = self.to_yd(51.3500, 82.0000)

        def to_yd(self, x, y):
            return x * 17.374999, y * 11.583333

        def to_pct(self, ux, uy):
            return ux / 17.374999, uy / 11.583333

        def yd_dist(self, ax, ay, bx, by):
            return math.hypot((bx - ax) * 17.374999, (by - ay) * 11.583333)

        def in_levels(self, x, y):
            # Exact nogo.tsv Mage Tower levels circle: 48.80 86.70 r=38 yd
            if self.yd_dist(x, y, 48.80, 86.70) <= 38.0:
                return {"kind": "levels", "cx": 48.80, "cy": 86.70, "r": 38.0, "reason": "mage tower"}
            return None

        def usable_node_near(self, _x, _y, _lim):
            return None, None

        def last_track(self):
            return {}

        def nodes_near(self, _wx, _wy, rad):
            if rad >= 20.0:
                return [(13.2, 10), (35.0, 20)]
            return []

        def plan(self, _a, _b, explore=False, **_kw):
            return _Plan(ok=not explore)

        def reachable(self, _pos, **_kw):
            return []

        def route_in_avoid(self, _pts):
            return None

    class _StubExec:
        kind = "live"
        dry_run = False

        def mmscan(self):
            return {"result": "ok"}

    m = _StubMap()
    drv = object.__new__(nd.Driver)
    drv.m = m
    drv.ex = _StubExec()
    drv.cfg = {"connector_near_yd": 0.0, "connector_by_sight": True, "connector_mesh3d": True}
    # Start outside levels circle (exact 18:10 tramtrip coordinate: 39.97 yd from 48.80,86.70)
    drv.pos = (49.5024, 83.4140, 0.0)
    drv.stats = {}
    drv._logs = []
    drv.log = drv._logs.append
    drv.look = lambda _why: True
    drv.user_track = lambda *a, **k: None
    drv.direct_connector = lambda *a, **k: None
    drv.explore_allowed = lambda: False
    drv.named_shape = lambda: None
    drv._last_look_ground = 4
    return drv


def test_u99_connector_mesh3d_skips_levels_zone_nodes():
    """Exact 18:10 regression: starting outside Mage Tower levels circle must skip node 10 inside
    levels (49.1100,84.4850) and route to outside node 20 (51.3500,82.0000)."""
    drv = _make_levels_stub_driver()
    seen_cands = []

    def fake_runner(payload):
        seen_cands.extend(payload["candidates"])
        return {
            "ok": True,
            "why": "ok",
            "node": 20,
            "goal_xy": [51.3500, 82.0000],
            "pts": [[49.5024, 83.4140], [50.40, 82.70], [51.3500, 82.0000]],
            "length_yd": 35.0,
            "gate": "pass",
            "gate_tries": 0,
            "summary": "outside",
        }

    drv._mesh3d_runner = fake_runner
    leg = drv.connector_leg({}, "tram_u99", (68.1996, 31.8976))
    assert leg is not None
    assert [c["node"] for c in seen_cands] == [20], seen_cands
    assert drv.m.in_levels(leg[-1]["x"], leg[-1]["y"]) is None

    # Also verify defense-in-depth: even if runner returns a route landing inside levels, it is rejected.
    drv2 = _make_levels_stub_driver()
    drv2._mesh3d_runner = lambda payload: {
        "ok": True,
        "why": "ok",
        "node": 20,
        "goal_xy": [49.1236, 84.4300],
        "pts": [[49.5024, 83.4140], [49.1236, 84.4300]],
        "length_yd": 13.0,
        "gate": "pass",
    }
    with pytest.raises(nd.HardStop) as exc:
        drv2.connector_leg({}, "tram_u99_bad", (68.1996, 31.8976))
    assert exc.value.result == "off_graph_no_seen_way"
    assert any("enters_levels" in s or "lands inside levels zone" in s for s in drv2._logs)


def test_u99_levels_single_floor_resolves_outdoor_point_when_enabled():
    """Exact 18:11 regression: single outdoor floor (49.1236,84.4300, z=106.86, indoor=False) inside
    levels circle resolves continuity via levels_single_floor; activation is explicitly configured."""
    class _Plan:
        def __init__(self, ok, level_unknown=False, reason=""):
            self.ok = ok
            self.level_unknown = level_unknown
            self.reason = reason
            self.length = 20.0
            self.pts = []

    class _StubMap:
        mapid = 1453
        gx = {10: 49.1316 * 17.374999}
        gy = {10: 84.4092 * 11.583333}
        gadj = {10: [(11, 1.0)]}
        gpoly = {10: 11094}

        def to_yd(self, x, y):
            return x * 17.374999, y * 11.583333

        def to_pct(self, ux, uy):
            return ux / 17.374999, uy / 11.583333

        def nodes_near(self, _sx, _sy, _rad):
            return [(0.3, 10)]

        def _stretches(self, cands):
            return [{"d": 0.3, "nodes": [(0.3, 10)], "ind": False}]

        def cont_of(self, node):
            return ("cont", node)

    drv = object.__new__(nd.Driver)
    drv.m = _StubMap()
    drv.ex = type("LiveEx", (), {"kind": "live"})()
    drv.cfg = {"levels_single_floor": True}
    drv.pos = (49.1236, 84.4300, 0.0)
    drv._indoors = False
    drv.stats = {}
    drv._logs = []
    drv.log = drv._logs.append
    drv.mesh_floors_fn = lambda pts: {nd.mesh_key(p): [(106.86, True, False)] for p in pts}

    cont = drv.levels_single_floor("go", "level_unknown: 2 stretches within 3 yd")
    assert cont == ("cont", 10)
    assert drv.stats.get("levels_single_floor_used") == 1

    cfg = json.loads((WOWHELPER_DIR / "data" / "nav" / "config.json").read_text(encoding="utf-8"))
    assert nd.levels_single_floor_setting(cfg) == (True, "config")
    assert nd.levels_single_floor_setting({}) == (False, "default")


@pytest.mark.skipif(
    not (MESH3D_PY.is_file() and MESH3D_GRID.is_file()),
    reason="mesh3d venv/grid not present",
)
def test_u99_meshnav_real_grid_ambiguity_one_way_and_menu_probe(tmp_path):
    """Real Stormwind 3D grid checks (fast ~0.5s, zero navmap load, zero live game)."""
    mn_py = str(MESH3D_CODE / "meshnav.py")
    # 1. Ambiguous stacked roofed floors at 48.7608,87.4960 (134.8 vs 148.6) -> refused!
    r1 = subprocess.run(
        [str(MESH3D_PY), "-B", mn_py, "plan", "--npc", "1141", "--from-map", "48.7608", "87.4960",
         "--indoors", "1", "--out", str(tmp_path / "ambig.txt")],
        capture_output=True, text=True, check=False,
    )
    assert r1.returncode == 2
    assert "ok=0 why=start_ambiguous_roofed_floors_134.8_148.6" in r1.stdout, r1.stdout

    # 2. Explicit --z 134.8 + --one-way -> forward route passes plangate!
    r2 = subprocess.run(
        [str(MESH3D_PY), "-B", mn_py, "plan", "--npc", "1141", "--from-map", "48.7608", "87.4960",
         "--z", "134.8", "--one-way", "--out", str(tmp_path / "oneway.txt")],
        capture_output=True, text=True, check=False,
    )
    assert r2.returncode == 0
    assert "ok=1" in r2.stdout and "gate=pass" in r2.stdout, r2.stdout

    # 3. navmenu LEVELS_FLOOR_PROBE_SRC accurately classifies outdoor single-floor vs indoor stacked
    p_out = subprocess.run(
        [str(MESH3D_PY), "-B", "-c", nm.LEVELS_FLOOR_PROBE_SRC, str(MESH3D_CODE), "49.1236", "84.4300", "0"],
        capture_output=True, text=True, check=True,
    )
    assert "LEVELS_FLOOR single_outdoor" in p_out.stdout, p_out.stdout

    p_in = subprocess.run(
        [str(MESH3D_PY), "-B", "-c", nm.LEVELS_FLOOR_PROBE_SRC, str(MESH3D_CODE), "48.7608", "87.4960", "1"],
        capture_output=True, text=True, check=True,
    )
    assert "LEVELS_FLOOR ambig_indoor" in p_in.stdout, p_in.stdout


def test_u99_navmenu_place_gate_levels_single_outdoor_and_ambig_indoor():
    """place_gate allows single_outdoor inside levels, and refuses ambig_indoor WITHOUT broken m."""
    root, paths = nt.make_fixture()
    try:
        # Write nogo.tsv with exact Mage Tower levels circle
        nogo = os.path.join(paths.nav, "1453", "nogo.tsv")
        with open(nogo, "w", encoding="utf-8", newline="\n") as f:
            f.write("kind\tcoords\treason\nlevels\t48.80 86.70 38\tmage tower\n")

        # 1. single_outdoor (49.1236,84.4300 outdoors) -> allowed directly!
        hl1 = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
        out_hud = {"map": "1453", "pos": "49.1236,84.4300", "flags1": "0x20007"}
        m1, buf1, T1 = nt._int4_menu(
            paths, ["y", "ENTER"], launcher=hl1,
            reader=nt._int4_reader([out_hud]),
        )
        m1.levels_floor_checker = lambda mid, xy, ind: "single_outdoor" if not ind else "other"
        npc = nt._npc_of(m1, 1002)
        m1._life = {"state": "ok", "map": 1453, "x": 49.1236, "y": 84.4300, "life": "alive", "flags1": "0x20007"}
        assert m1._place_silent(npc, "visit", m1._life) is None
        assert m1.place_gate(npc, "visit") is True

        # 2. ambig_indoor (48.7608,87.4960 indoors) -> refused honestly, NO m offered!
        in_hud = {"map": "1453", "pos": "48.7608,87.4960", "flags1": "0x20407"}
        m2, buf2, T2 = nt._int4_menu(
            paths, ["ENTER"], launcher=hl1,
            reader=nt._int4_reader([in_hud]),
        )
        m2.levels_floor_checker = lambda mid, xy, ind: "ambig_indoor" if ind else "other"
        m2.mesh_here_ok = lambda _n: True
        m2._life = {"state": "ok", "map": 1453, "x": 48.7608, "y": 87.4960, "life": "alive", "flags1": "0x20407"}
        assert m2.place_gate(nt._npc_of(m2, 1002), "visit") is False
        out2 = buf2.getvalue()
        assert T2("place_what", place=T2("nogo_place_levels")) in out2
        assert T2("place_do", exit=T2("nogo_exit_levels")) in out2
        assert T2("offer_m_line") not in out2
        assert not getattr(m2, "_want_mesh", False)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_u99_navmenu_garion_stay_auto_exits_mage_tower():
    """Visiting 211033 with stay_on writes script stay; next start runs mage_tower_exit.sh first."""
    root, paths = nt.make_fixture()
    try:
        # Enable interactive_stay_at_npc and create dummy mage_tower_exit.sh in fixture
        nt._stay_cfg(paths, True)
        nogo = os.path.join(paths.nav, "1453", "nogo.tsv")
        with open(nogo, "w", encoding="utf-8", newline="\n") as f:
            f.write("kind\tcoords\treason\nlevels\t48.80 86.70 38\tmage tower\n")
        exit_sh = os.path.join(paths.wowhelper, "hand_1126", "mage_tower_exit.sh")
        os.makedirs(os.path.dirname(exit_sh), exist_ok=True)
        with open(exit_sh, "w", encoding="ascii", newline="\n") as f:
            f.write("#!/bin/bash\necho 'MAGE_EXIT_END code=0 why=done pos=51.3464,86.8108'\n")

        # 1. Simulate stay_after_visit for 211033 (Garion Wendell) at 48.9812,86.4972
        hl = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK], outs=["MAGE_EXIT_END code=0 why=done pos=51.3464,86.8108\n"])
        garion_hud = {"map": "1453", "pos": "48.9812,86.4972", "flags1": "0x20407"}
        outside_hud = {"map": "1453", "pos": "51.3464,86.8108", "flags1": "0x20007"}
        m, buf, T = nt._int4_menu(
            paths, ["y", "ENTER"], launcher=hl,
            reader=nt._int4_reader([garion_hud, garion_hud, outside_hud, outside_hud]),
        )
        m._plain_on = True
        garion = nm.Npc({
            "map_id": "1453", "npc_id": "211033", "name_zh": "Garion Wendell", "name_en": "Garion Wendell",
            "title_zh": "", "title_en": "", "roles": "quest", "cats": "quest", "friendly": "A",
            "x": "48.94", "y": "86.54", "patrol": "0", "district": "mage", "subplace": "mage_tower",
        })
        m.stay_after_visit(garion, "visited", "LEG 2 arrived pos=48.9812,86.4972\ntarget 211033 -> visited\n")
        st = m.stay_read()
        assert st is not None and st["way"] == "visit" and st["back_kind"] == "script"
        assert st["npc_id"] == "211033"

        # Verify stay_info refuses if character walked away (>3 yd) or is outdoors
        m._life = {"state": "ok", "map": 1453, "x": 48.7608, "y": 87.4960, "life": "alive", "flags1": "0x20407"}
        assert m.stay_info(nt._npc_of(m, 1002), "visit") is None  # moved > 3 yd away -> dropped/None

        # Re-write stay and run confirm_and_run for NPC 1002 while standing at Garion (indoors)
        m.stay_after_visit(garion, "visited", "LEG 2 arrived pos=48.9812,86.4972\ntarget 211033 -> visited\n")
        m.confirm_and_run(nt._npc_of(m, 1002), "visit")
        launched = [c[1].rsplit("/", 1)[-1] for c in hl.calls]
        assert launched == ["mage_tower_exit.sh", "navgo_wait.sh"], (launched, buf.getvalue()[-1200:])
        assert m.stay_read() is None
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_u99_the_exit_route_ends_at_the_transfer():
    """It looks like a comment, but the executor reads it: without this line no walk through the portal is confirmed."""
    route = WOWHELPER_DIR / "hand_1126" / "mage_tower" / "route_F_garion_to_exit_portal.txt"
    assert "\n# portalend 48.95 87.90\n" in route.read_text(encoding="ascii")


def test_u99_mage_tower_exit_script_offline(tmp_path):
    """Run mage_tower_exit.sh offline against a fake executor verifying start guards and portal+ramp exit."""
    bash = r"C:\Program Files\Git\bin\bash.exe"
    if not os.path.isfile(bash):
        pytest.skip("Git Bash not found")
    probe = subprocess.run([bash, "-c", "echo ok"], capture_output=True, text=True)
    if probe.returncode != 0 or probe.stdout.strip() != "ok":
        pytest.skip("Git Bash blocked in current sandbox")

    td = tmp_path / "mt"
    lg = td / "logs"
    (td / "data" / "nav").mkdir(parents=True)
    (td / "hand_1126" / "mage_tower").mkdir(parents=True)
    lg.mkdir()
    settle(td)
    (td / "data" / "nav" / "config.json").write_text(
        json.dumps({"exe": "fake_exec.sh", "prefix_steps": ["navchar:12345", "navset:turnrate:0.18"]}),
        encoding="ascii",
    )
    shutil.copy(WOWHELPER_DIR / "hand_1126" / "mage_tower_exit.sh", td / "hand_1126" / "mage_tower_exit.sh")
    shutil.copy(WOWHELPER_DIR / "hand_1126" / "mt_portal.py", td / "hand_1126" / "mt_portal.py")
    for rf in ("route_F_garion_to_exit_portal.txt", "route_G_ramp_to_street.txt"):
        shutil.copy(WOWHELPER_DIR / "hand_1126" / "mage_tower" / rf, td / "hand_1126" / "mage_tower" / rf)
    (td / "guard.sh").write_text("bw_guard() { return 0; }\n", encoding="ascii", newline="\n")
    pcsv = lg / "portal.csv"
    pcsv.write_text(
        "ms,x,y,keys,speed,flags1\n"
        "0,48.10,88.20,W,9.1,0x24407\n"
        "50,48.95,87.90,-,0.0,0x20407\n"
        "100,48.95,87.90,-,0.0,0x20407\n",
        encoding="ascii", newline="\n",
    )
    pcsv_posix = str(pcsv).replace("\\", "/")
    fake_exec = td / "fake_exec.sh"
    fake_exec.write_text(
        "#!/bin/bash\n"
        "case \"$2\" in\n"
        "  *hud*) cat \"$MT_HUDFILE\";;\n"
        "  *route_F*) echo \"walk2 result=${MT_TEST_RESULT:-portal_landed} pos=48.95,87.90 padding=" + "x" * 140
        + " log=" + pcsv_posix + "\";;\n"
        "  *route_G_ramp_to_street*) echo \"hud result=ok map=1453 pos=51.3464,86.8108 flags1=0x20007\" > \"$MT_HUDFILE\";"
        " echo \"walk2 result=arrived pos=51.3464,86.8108\";;\n"
        "esac\n",
        encoding="ascii", newline="\n",
    )
    hudf = td / "hud.txt"
    env = dict(
        os.environ,
        MT_ROOT=str(td).replace("\\", "/"),
        MT_EXE="fake_exec.sh",
        MT_GUARD="guard.sh",
        MT_LOGDIR=str(lg).replace("\\", "/"),
        MT_HUDFILE=str(hudf).replace("\\", "/"),
        MT_SKIP_SETTLE="1",
    )
    # 1. Outdoors -> refused (code 6)
    hudf.write_text("hud result=ok map=1453 pos=48.9812,86.4972 flags1=0x20007\n", encoding="ascii")
    r_out = subprocess.run([bash, str(td / "hand_1126" / "mage_tower_exit.sh")], env=env, capture_output=True, text=True)
    assert r_out.returncode == 6 and "why=notstart" in r_out.stdout, r_out.stdout

    # 2. Indoors but > 3 yd away (48.7608,87.4960) -> refused (code 6)
    hudf.write_text("hud result=ok map=1453 pos=48.7608,87.4960 flags1=0x20407\n", encoding="ascii")
    r_far = subprocess.run([bash, str(td / "hand_1126" / "mage_tower_exit.sh")], env=env, capture_output=True, text=True)
    assert r_far.returncode == 6 and "why=notstart" in r_far.stdout, r_far.stdout

    # 3. Indoors at Garion stand (48.9812,86.4972) -> portal judge + continuous descent -> code 0 done
    for unsafe in ("offroute", "stopped", "portal_unexpected"):
        hudf.write_text("hud result=ok map=1453 pos=48.9812,86.4972 flags1=0x20407\n", encoding="ascii")
        result = subprocess.run([bash, str(td / "hand_1126" / "mage_tower_exit.sh")],
                                env=dict(env, MT_TEST_RESULT=unsafe), capture_output=True, text=True)
        assert result.returncode == 5 and "why=portal_unconfirmed" in result.stdout
        assert "route_G_ramp_to_street" not in result.stdout
    hudf.write_text("hud result=ok map=1453 pos=48.9812,86.4972 flags1=0x20407\n", encoding="ascii")
    r_ok = subprocess.run([bash, str(td / "hand_1126" / "mage_tower_exit.sh")], env=env, capture_output=True, text=True)
    assert r_ok.returncode == 0 and "MAGE_EXIT_END code=0 why=done pos=51.3464,86.8108" in r_ok.stdout, (
        r_ok.returncode, r_ok.stdout, r_ok.stderr
    )
    assert "log=" + pcsv_posix in r_ok.stdout
    assert "route_G_ramp_to_street.txt: walk2 result=arrived" in r_ok.stdout


def test_u99_bug1_bearing_tries_restricted_preserves_bearing_and_otherfloor(tmp_path):
    """Bug 1 (live 2026-12-07 22:43:15 at 211033): in a levels/nostep zone, bearing_tries must keep
    the learned bearing (244.6 deg) instead of turning toward npcs.tsv (141.8 deg), keep label
    clicks off, AND keep interact2's otherfloor detection active; stand_talk uses proven lb within
    spot_bearing_stand_yd and falls back to 'today' (not None) if no window opens."""
    md = str(tmp_path / "m1453")
    os.makedirs(md, exist_ok=True)
    m = navmap.NavMap(1453, mapdir=md, scale=(17.374999, 11.583333))
    m.ensure()

    class _StubExec:
        kind = "live"
        dry_run = False
        noclick_ok = True
        keep_npc = "211033"

        def __init__(self, answers, soft_answers=None):
            self.answers = list(answers)
            self.soft_answers = list(soft_answers or [])
            self.faces = []
            self.interacts = []
            self.softtalks = []

        def hud(self):
            return {"ok": True, "map": 1453, "x": 48.9828, "y": 86.4932, "facing": 140.0,
                    "flags1": 0x20407, "soft": "0", "line": "hud pos=48.9828,86.4932 soft=0"}

        def face(self, deg, tol=3.0):
            self.faces.append((round(deg, 1), tol))
            return {"step": "face2", "result": "ok", "facing": "%.1f" % deg, "line": "face2 result=ok"}

        def interact(self, npc_id, x, y, mode="close", **kw):
            self.interacts.append(dict(kw, npc_id=str(npc_id), x=x, y=y, mode=mode))
            a = dict(self.answers.pop(0))
            a.setdefault("npc", str(npc_id))
            a.setdefault("line", "interact2 result=%s npc=%s" % (a["result"], npc_id))
            return a

        def softtalk(self, npc_id, bearing=None, **kw):
            self.softtalks.append((str(npc_id), bearing, kw))
            return dict(self.soft_answers.pop(0))

    pos_cur = (48.9828, 86.4932)
    alt_listed = (48.9400, 86.5400)  # npcs.tsv bearing from pos_cur is ~143.9 deg (wrong!)
    lb = {"x": 48.9812, "y": 86.4972, "bearing": 244.6, "method": "key",
          "t": "2026-12-07 17:52:41", "why": "2026-12-07 17:52:41 window how=key"}

    # Part A: restricted bearing_tries aims along 244.6 deg (NOT alt), noclick=True, face=None, opens window
    ex1 = _StubExec([{"result": "window", "how": "key", "pos": "48.9828,86.4932",
                      "stand": "48.9828,86.4932,244.6", "facing": "244.6", "soft": "211033",
                      "target": "0", "dist_yd": "3.00"}])
    drv1 = nd.Driver(m, ex1, nd.Log(os.path.join(md, "b1.log"), echo=False), nd.default_config(), md)
    drv1.pos = (pos_cur[0], pos_cur[1], 140.0)
    drv1._indoors = True
    drv1.level_restricts = lambda x, y, listed=None: (True, {"ambiguous": True, "nostep": "mage tower",
                                                             "far": 1, "far_groups": [], "r": 5.0, "indoors": True})
    r1, res1 = drv1.bearing_tries("211033", alt_listed, "npc 211033", lb, {})
    assert r1 == "window"
    assert ex1.faces == [(244.6, 5.0)]
    assert len(ex1.interacts) == 1
    c1 = ex1.interacts[0]
    assert c1.get("face") is None, c1
    assert c1.get("noclick") is True, c1
    assert c1.get("max_steps") == 0 and not c1.get("sight"), c1
    aim_brg = m.bearing_to(pos_cur, (c1["x"], c1["y"]))
    aim_yd = m.yd_dist(pos_cur[0], pos_cur[1], c1["x"], c1["y"])
    assert abs(((aim_brg - 244.6 + 180.0) % 360.0) - 180.0) < 0.5, (aim_brg, c1)
    assert 1.5 <= aim_yd <= 3.5, aim_yd

    # Part B: otherfloor is preserved when interact2 reports otherfloor and listed pos is within ia_reach_yd
    ex2 = _StubExec([{"result": "otherfloor", "how": "soft", "pos": "48.9828,86.4932",
                      "soft": "211033", "target": "0", "dist_yd": "3.00"}])
    drv2 = nd.Driver(m, ex2, nd.Log(os.path.join(md, "b2.log"), echo=False), nd.default_config(), md)
    drv2.pos = (pos_cur[0], pos_cur[1], 140.0)
    drv2._indoors = True
    drv2.level_restricts = drv1.level_restricts
    r2, res2 = drv2.bearing_tries("211033", alt_listed, "npc 211033", lb, {})
    assert r2 == "otherfloor", (r2, res2)
    assert res2.get("dist_yd_aim") == "3.00"

    # Part C: stand_talk with non-classic-db trust source + proven lb within 0.7 yd runs softtalk(244.6)
    ex3 = _StubExec([], soft_answers=[
        {"result": "window", "npc": "211033", "stand": "48.9828,86.4932,244.6", "closed": "-",
         "line": "interact2 result=window npc=211033"},
        {"result": "timeout", "line": "softwait result=timeout"},
    ])
    drv3 = nd.Driver(m, ex3, nd.Log(os.path.join(md, "b3.log"), echo=False), nd.default_config(), md)
    drv3.pos = (pos_cur[0], pos_cur[1], 140.0)
    drv3.last_hud = {"soft": "0"}
    drv3.talk_trust = lambda nid, alt: (48.9812, 86.4972, "median of 1 window stand(s)")
    t_garion = {"npc_id": "211033", "name_en": "Garion Wendell"}
    out_ok = drv3.stand_talk(t_garion, alt_listed, "npc 211033", lb=lb)
    assert isinstance(out_ok, tuple) and out_ok[0] == "visited" and out_ok[1] == "window", out_ok
    assert len(ex3.softtalks) == 1 and abs(ex3.softtalks[0][1] - 244.6) < 0.1, ex3.softtalks
    # If softtalk does not open the window, non-classic-db stand_talk returns 'today' so bearing_tries runs
    out_fb = drv3.stand_talk(t_garion, alt_listed, "npc 211033", lb=lb)
    assert out_fb == "today", out_fb
    # Without lb, still returns 'today'
    assert drv3.stand_talk(t_garion, alt_listed, "npc 211033", lb=None) == "today"


def test_u99_bug2_plain_reason_nowindow_maps_to_noanswer():
    """Bug 2 (live 2026-12-07 22:43:15): revisit_failed with 'interact2 nowindow' maps to 'noanswer'."""
    raw = "(interact2 nowindow within 2 yd of the proven spot): the state stays visited (revisit_failed noted)"
    key = nm.plain_reason("revisit_failed", "", raw)
    assert key == "noanswer", key
    T = nm.UiText(os.path.join(str(WOWHELPER_DIR), "data", "npcmenu", "ui_text.tsv"))
    assert T.has("why_noanswer_what") and T.has("why_noanswer_do") and T.has("short_noanswer")


def test_u99_bug3_stay_after_visit_revisit_failed_and_hud_fallback():
    """Bug 3 (live 2026-12-07 22:43-22:47):
    Layer 1: stay_after_visit writes menu_stay.json even on revisit_failed when log shows character
    stopped within start_yd of Garion's stand (but never when far away or missing pos).
    Layer 2: stay_info falls back to live HUD (map 1453, INDOORS=1, within start_yd) when
    menu_stay.json is absent or stale, never fires outdoors (INDOORS=0), and runs mage_tower_exit.sh."""
    root, paths = nt.make_fixture()
    try:
        nt._stay_cfg(paths, True)
        nogo = os.path.join(paths.nav, "1453", "nogo.tsv")
        with open(nogo, "w", encoding="utf-8", newline="\n") as f:
            f.write("kind\tcoords\treason\nlevels\t48.80 86.70 38\tmage tower\n")
        exit_sh = os.path.join(paths.wowhelper, "hand_1126", "mage_tower_exit.sh")
        os.makedirs(os.path.dirname(exit_sh), exist_ok=True)
        with open(exit_sh, "w", encoding="ascii", newline="\n") as f:
            f.write("#!/bin/bash\necho 'MAGE_EXIT_END code=0 why=done pos=51.3464,86.8108'\n")

        garion = nm.Npc({
            "map_id": "1453", "npc_id": "211033", "name_zh": "Garion Wendell", "name_en": "Garion Wendell",
            "title_zh": "", "title_en": "", "roles": "quest", "cats": "quest", "friendly": "A",
            "x": "48.94", "y": "86.54", "patrol": "0", "district": "mage", "subplace": "mage_tower",
        })

        # Layer 1a: revisit_failed with no pos or far pos -> must NOT write stay
        hl0 = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK])
        m0, _b0, _T0 = nt._int4_menu(paths, ["ENTER"], launcher=hl0, reader=nt._int4_reader([]))
        m0._plain_on = True
        m0.stay_after_visit(garion, "revisit_failed", "NOTICE: target 211033 revisit_failed\n")
        assert m0.stay_read() is None
        m0.stay_after_visit(garion, "failed", "LEG 1 walk2 result=arrived pos=67.7500,72.4800\n")
        assert m0.stay_read() is None

        # Layer 1b: revisit_failed with actual end pos at Garion stand (48.9828,86.4932) -> writes stay
        m0.stay_after_visit(
            garion, "revisit_failed",
            "LEG 2 arrived pos=48.9828,86.4932\ninteract2 result=nowindow pos=48.9828,86.4932\n",
        )
        st1 = m0.stay_read()
        assert st1 is not None and st1["npc_id"] == "211033" and st1["back_kind"] == "script", st1

        # Layer 2a: no stay state and no recorded 211033 arrival -> never infer the Sanctum floor from XY alone
        m0.stay_drop()
        assert m0.stay_read() is None
        npc1002 = nt._npc_of(m0, 1002)
        m0.d.npcs[1453].append(garion)
        assert m0._npc_by_id("211033") is not None and not m0.last_reached(garion)
        m0._life = {"state": "ok", "map": 1453, "x": 48.9828, "y": 86.4932, "life": "alive", "flags1": "0x20407"}
        p_out = m0.stay_info(npc1002, "visit")
        assert p_out is None, p_out
        # Without a stay record, targeting 211033 itself also has no inferred exit.
        p_same = m0.stay_info(garion, "visit")
        assert p_same is None, p_same
        assert m0.stay_info(npc1002, "mesh") is None

        # Layer 2b: INDOORS=0 at same 2D coords -> NEVER fires!
        m0._life = {"state": "ok", "map": 1453, "x": 48.9828, "y": 86.4932, "life": "alive", "flags1": "0x20007"}
        assert m0.stay_info(npc1002, "visit") is None

        # Layer 2c: Stale menu_stay.json for far NPC 1002 is dropped; without a 211033 arrival, no exit is inferred.
        m0.stay_write(npc1002, "hand", [1002], (60.0, 60.0), stand=(60.0, 60.0))
        m0._life = {"state": "ok", "map": 1453, "x": 48.9828, "y": 86.4932, "life": "alive", "flags1": "0x20407"}
        p_stale = m0.stay_info(npc1002, "visit")
        assert p_stale is None, p_stale
        assert m0.stay_read() is None

        # Layer 2d: Full end-to-end start from this position must not run the Mage Tower exit without recorded evidence.
        hl = nt.UI6DLauncher(paths, logs=[nt.UI6D_VISIT_OK], outs=["MAGE_EXIT_END code=0 why=done pos=51.3464,86.8108\n"])
        garion_hud = {"map": "1453", "pos": "48.9828,86.4932", "flags1": "0x20407"}
        outside_hud = {"map": "1453", "pos": "51.3464,86.8108", "flags1": "0x20007"}
        m1, buf1, _T1 = nt._int4_menu(
            paths, ["y", "ENTER"], launcher=hl,
            reader=nt._int4_reader([garion_hud, garion_hud, outside_hud, outside_hud]),
        )
        m1._plain_on = True
        assert m1.stay_read() is None
        m1.confirm_and_run(nt._npc_of(m1, 1002), "visit")
        launched = [c[1].rsplit("/", 1)[-1] for c in hl.calls]
        assert "mage_tower_exit.sh" not in launched, (launched, buf1.getvalue()[-1200:])

        # Same indoor HUD and no stay file, now with a real visit record.
        with open(paths.runs_file(False), "w", encoding="utf-8", newline="\n") as runs:
            runs.write("map_id\tnpc_id\taction\tverdict\tt_end\n"
                       "1453\t211033\tvisit\tvisited\t2026-12-07 22:40:00\n")
        assert m0.last_reached(garion) == "2026-12-07 22:40"
        assert m0.stay_read() is None
        exit_plan = m0.stay_info(npc1002, "visit")
        assert exit_plan and exit_plan["kind"] == "out" and exit_plan["script"] == exit_sh, exit_plan
    finally:
        shutil.rmtree(root, ignore_errors=True)

