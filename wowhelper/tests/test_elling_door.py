"""Offline checks for the recorded ground-floor entrance to Elling Trias."""
from pathlib import Path
import math
import os
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import navmenu

FILE = Path(os.environ.get("ELLING_TEST_ROUTE", ROOT / "hand_1126/routes/route_482_in.txt"))


def points():
    return navmenu.route_points(str(FILE))[1]


def check_opening(pts):
    # Cross-sections of the jambs in the local frame of the doorway, in yards.
    # The return passes this XY on the upper storey too, so check only the ground leg.
    uv = []
    for x, y, _ in pts:
        dx, dy = (float(x)-66.1072)*17.7, (float(y)-74.2348)*11.8
        uv.append(((dx-dy)/math.sqrt(2), (dx+dy)/math.sqrt(2)))
    for h in (-0.25, 0.18, 0.9, 1.32, 1.75):
        cross = [v+(b-v)*(h-u)/(a-u) for (u,v),(a,b) in zip(uv,uv[1:]) if min(u,a)<=h<max(u,a)]
        assert len(cross)==1 and -2.0 < cross[0] < -0.90


def test_inbound_and_pace():
    p = points()
    assert len(p)==28 and all(t[0]=="run" for x,y,t in p)
    assert p[0][:2] == ("65.7300","75.8796")
    assert p[21][:2] == ("66.5256","74.5364")
    assert p[-1][:2] == ("66.1362","74.2417")
    assert [k for k,(_,_,t) in enumerate(p) if "stop" in t]==[27]
    check_opening(p[:13])


def test_return_from_previous_stand():
    ui = navmenu.Menu.__new__(navmenu.Menu)
    st = dict(npc_id="482", map_id="1453", way="hand", back_kind="reverse", back=str(FILE))
    rev = ui.stay_out_points(st, (66.1324, 74.2384))
    assert rev[-1][:2] == ("65.7300","75.8796")
    assert [i for i,(_,_,t) in enumerate(rev) if "stop" in t]==[len(rev)-1]
    check_opening(rev[-13:])


def test_reject_original_approach():
    bad = [("66.0128","74.3764",[]),("66.1060","74.1944",[]),("66.1388","74.1412",[]),
           ("66.2072","74.0304",[])]
    with pytest.raises(AssertionError):
        check_opening(bad)


def test_contiguous_lower_floor():
    import nav_planner_v2 as planner
    import corridor_map
    gp = planner.default_walkgrid_path(1453)
    if not gp or not Path(gp).exists():
        pytest.skip("3D grid unavailable")
    g = planner._load_grid3d_arrays(gp)
    pts = [(float(x),float(y)) for x,y,t in points()[3:13]]
    prev = 93.35
    for (x,y),(u,v) in zip(pts,pts[1:]):
        for i in range(51):
            cell = planner._cell(g,*corridor_map.map_to_world(1453,x+(u-x)*i/50,y+(v-y)*i/50))
            choices = [float(g["fz"][k]) for k in planner._floors(g,cell) if abs(float(g["fz"][k])-prev)<=.55]
            assert len(choices)==1
            prev = choices[0]
    assert abs(prev-94.69)<.15
