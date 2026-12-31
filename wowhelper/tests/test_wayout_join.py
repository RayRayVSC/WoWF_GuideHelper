"""(wayout_join, 2026-12-23) The menu walks out of a shop along the recorded way also when the owner has moved the character
inside it: the way out is joined at its nearest point, on the character's own floor only.

Offline: the fixtures of navmenu_test.py in a temporary folder, fake launchers and strip reads, a small 3D grid of its own.
The recorded routes of the project are only read. Nothing walks."""
import json
import math
import os
import re
import shutil
import sys
from pathlib import Path

import pytest

WH = Path(__file__).resolve().parents[1]
if str(WH) not in sys.path:
    sys.path.insert(0, str(WH))

import navmenu  # noqa: E402
import navmenu_test as nt  # noqa: E402

INDOORS, OUTDOORS = "0x20407", "0x20007"
# the shop: the way out in yards east and south of the stand (32 yd), with the words of the way in read backwards
WAY = [(0, 0), (8, 0), (16, 0), (16, 8), (16, 16)]
WORDS = [["run"], ["run", "narrow", "noedge"], ["run", "noedge", "curve"], ["run"], ["run", "stop"]]
ARRIVED = "walk2 result=arrived idx=3/3 pos=51.9040,87.3559 log=x\n"
STALL = "walk2 result=stall idx=1/3 pos=51.4000,86.1000 log=x\n"
STOPPED = "walk2 result=stopped idx=1/3 pos=51.4000,86.1000 log=x\n"


def xy(dx, dy):
    return round(51.0 + dx / 17.7, 4), round(86.0 + dy / 11.8, 4)


def point(dx, dy, *words):
    return "%.4f" % xy(dx, dy)[0], "%.4f" % xy(dx, dy)[1], list(words)


def line(*places, **words):
    """A way of run points through these places (yards); words: {'p<index>': [words]}."""
    return [point(dx, dy, *words.get("p%d" % i, ["run"])) for i, (dx, dy) in enumerate(places)]


OUT = [point(dx, dy, *w) for (dx, dy), w in zip(WAY, WORDS)]


def at(dx, dy, flags=INDOORS, where="1453"):
    """A strip read with the character at this place."""
    return {"map": where, "pos": "%.4f,%.4f" % xy(dx, dy), "flags1": flags}


def here(dx, dy):
    """The first point of a joined way: the character's position."""
    return point(dx, dy, "run", "narrow", "noedge")


def grid(paths, monkeypatch, floors, wall=lambda dx, dy: 0):
    """The 3D grid of the shop's surroundings (cells of 0.4 yd, the real file's arrays). floors(dx, dy) -> [(height, flags)]
    of the place dx, dy yards from the stand; flags 1: one can stand there, 2: open sky above. wall(dx, dy): on which side
    of a thin wall the place is. The direction bits as walkmesh.py _links makes them: a way leads to the next cell where
    its floor is at most 0.9 yd higher or lower, to a diagonal one only when it leads to both cells beside it too."""
    import numpy as np
    import nav_planner_v2
    cm = nav_planner_v2.cm
    ox, oy, sx, sy = cm.MAPS[1453].transform
    x1, y1 = cm.map_to_world(1453, *xy(-6, -6))
    x0, y0 = cm.map_to_world(1453, *xy(24, 24))
    ni, nj = int(math.ceil((x1 - x0) / 0.4)), int(math.ceil((y1 - y0) / 0.4))
    cs, fz, ff, side = [0], [], [], {}
    for i in range(ni):
        my = (ox - (x0 + (i + 0.5) * 0.4)) / sy
        for j in range(nj):
            mx = (oy - (y0 + (j + 0.5) * 0.4)) / sx
            place = (mx - 51.0) * 17.7, (my - 86.0) * 11.8
            side[i, j] = wall(*place)
            for z, flags in floors(*place):
                fz.append(z)
                ff.append(flags)
            cs.append(len(fz))

    def step(k, i, j, i2, j2):
        """The height of the floor of the cell i2, j2 to which a way leads from the floor k of the cell i, j, or None."""
        if side.get((i2, j2)) != side[i, j]:
            return None
        zs = [fz[q] for q in range(cs[i2 * nj + j2], cs[i2 * nj + j2 + 1]) if ff[q] & 1 and abs(fz[q] - fz[k]) <= 0.9]
        return min(zs, key=lambda z: abs(z - fz[k])) if zs else None

    mask = np.zeros(len(fz), np.uint8)
    for i, j in side:
        for k in range(cs[i * nj + j], cs[i * nj + j + 1]):
            for (di, dj), bit in nav_planner_v2._DIR_BITS.items() if ff[k] & 1 else ():
                z = step(k, i, j, i + di, j + dj)
                past = [step(k, i, j, i + di, j), step(k, i, j, i, j + dj)] if z is not None and di and dj else []
                if z is not None and all(p is not None and abs(p - z) <= 0.9 for p in past):
                    mask[k] |= bit
    path = os.path.join(paths.data, "grid.npz")
    np.savez(path, bbox=np.array([x0, x1, y0, y1]), cell=0.4, nci=ni, ncj=nj, cs=np.array(cs, np.int64),
             fz=np.array(fz, np.float64), ff=np.array(ff, np.uint8), clr=np.zeros(len(fz), np.uint8), mask=mask)
    monkeypatch.setenv("WOWF_WALKGRID_PATH_1453", path)


def flat(_dx, _dy):
    return [(90.0, 1)]


@pytest.fixture
def shop(monkeypatch):
    """The menu fixture; 1001 (with 1009) has the recorded route of WAY, the menu stays at the NPC; one flat floor."""
    first = ["%.4f" % v for v in xy(*WAY[-1])]
    root, paths = nt._b5_fixture(routes=[[1001, nt.HAND_SCRIPT] + first + ["shop"], [1009, nt.HAND_SCRIPT] + first + ["shop"],
                                         [1003, "hand_x/t1003.sh", "64.0000", "70.0000", "vendor"]])
    nt._stay_cfg(paths, True)
    rf = os.path.join(paths.wowhelper, nt._i6b_launcher(paths, first=tuple(first)))
    into = [[x, y] + [w for w in words if w != "stop"] for x, y, words in reversed(OUT)]
    into[-1] = into[-1][:2] + ["walk", "stop"]
    Path(rf).write_bytes(("map 1453\nscale 17.7 11.8\n" + "".join("p %s\n" % " ".join(p) for p in into)).encode("ascii"))
    nt._old(rf)
    grid(paths, monkeypatch, flat)
    yield paths
    shutil.rmtree(root, ignore_errors=True)


def stay(paths, pos=(0, 0)):
    """A menu that left the character at 1001's stand after his recorded route (the state file as the menu writes it)."""
    m, _buf, _T = nt._int4_menu(paths, [])
    m._plain_on = True
    m.stay_after_hand(nt._npc_of(m, 1001), ["1001", "1009"], "%.4f,%.4f" % xy(*pos), last_id="1009")
    assert m.stay_read()["way"] == "hand"
    return m


def state(paths):
    return os.path.exists(os.path.join(paths.data, navmenu.STAY_STATE_NAME))


def info(m, dx, dy, nid=1003, action="visit", flags=INDOORS, where="1453"):
    x, y = xy(dx, dy)
    m._life = {"state": "ok", "life": "alive", "map": where, "x": x, "y": y, "flags1": flags}
    return m.stay_info(nt._npc_of(m, nid), action)


# ------------------------------------------------------------------------------------------------ the join alone

def test_join_between_two_points_of_the_file():
    """8 yd from the stand and almost 3 from the line: his position, the nearest point of the line, the rest unchanged."""
    out, q, why = navmenu.way_join(OUT, xy(7.4, 2.98))
    assert why == "" and out == [here(7.4, 2.98), point(7.4, 0, "run", "narrow", "noedge")] + OUT[1:], out
    assert navmenu.yd_between(q, xy(7.4, 0)) < 0.01
    # the words of the point the segment ends at, without those that mean that point alone (a curve needs both its ends)
    out, q, why = navmenu.way_join(OUT, xy(12, -2))
    assert out == [here(12, -2), point(12, 0, "run", "noedge")] + OUT[2:], out


def test_join_at_a_point_of_the_file():
    """Beside a point of the file he goes to it and then on: the point belongs to the segment after it."""
    out, _q, why = navmenu.way_join(OUT, xy(8, 2))
    assert why == "" and out == [here(8, 2), point(8, 0, "run", "noedge")] + OUT[2:], out
    out, _q, why = navmenu.way_join(OUT, xy(17.5, -1.5))            # outside the corner
    assert why == "" and out == [here(17.5, -1.5), point(16, 0, "run")] + OUT[3:], out


def test_join_on_the_line_needs_no_extra_point():
    for dy in (0, 0.5, 0.97):
        out, _q, why = navmenu.way_join(OUT, xy(5, dy))
        assert why == "" and out == [here(5, dy)] + OUT[1:], (dy, out)


def test_join_on_the_line_over_its_nearest_point():
    """keep: the point also within 1 yd, but not where the executor would take it as reached without a step."""
    for dy in (0.66, 0.97):
        out, _q, why = navmenu.way_join(OUT, xy(5, dy), True)
        assert why == "" and out == [here(5, dy), point(5, 0, "run", "narrow", "noedge")] + OUT[1:], (dy, out)
    for dy in (0, 0.5, 0.64):
        assert navmenu.way_join(OUT, xy(5, dy), True)[0] == [here(5, dy)] + OUT[1:], dy
    for place in ((7.4, 2.98), (8, 2), (17.5, -1.5), (16, 18.5), (5, 3.1), (16.5, 16.5)):
        assert navmenu.way_join(OUT, xy(*place), True) == navmenu.way_join(OUT, xy(*place)), place


def test_the_executor_takes_a_point_this_near_as_reached():
    src = (WH / "WowHelperNav.cs").read_text(encoding="ascii", errors="replace")
    assert 0.01 < navmenu.STAY_JOIN_KEEP_YD - float(re.search(r"\bTnTolRun = ([0-9.]+)", src).group(1)) < 0.1


def test_join_only_near_the_line():
    assert navmenu.way_join(OUT, xy(5, 2.95))[2] == ""
    assert navmenu.way_join(OUT, xy(5, 3.1))[::2] == ([], "far")
    assert navmenu.way_join(OUT[:1], xy(1, 0)) == ([], None, "far")
    assert navmenu.way_join([], xy(1, 0)) == ([], None, "far")


def test_join_near_the_end_of_the_way():
    out, _q, why = navmenu.way_join(OUT, xy(14, 12))
    assert why == "" and out == [here(14, 12), point(16, 12, "run"), OUT[4]], out       # one point left
    out, _q, why = navmenu.way_join(OUT, xy(16, 18.5))
    assert why == "" and out == [here(16, 18.5), OUT[4]], out                          # past it: back to it
    assert navmenu.way_join(OUT, xy(16.5, 16.5))[::2] == ([], "end")                   # there already


def test_no_join_where_the_line_passes_itself():
    """A stair: the line comes back above itself. Which of the two parts is his cannot be told from the map."""
    stair = line((0, 0), (12, 0), (12, 6), (2, 6), (2, 1), (-10, 1))
    assert navmenu.way_join(stair, xy(3, 0.4))[::2] == ([], "twice")
    # the same place when the other part stays more than 4 yd away
    apart = line((0, 0), (12, 0), (12, 6), (2, 6), (2, 20))
    assert navmenu.way_join(apart, xy(3, 1.9))[2] == "" and navmenu.way_join(apart, xy(3, 2.1))[2] == "twice"
    # only what is more than 12 yd away along the line counts, to the yard: not the rest of a long straight segment, of a
    # sharp bend only the far end
    assert navmenu.way_join(line((0, 0), (40, 0)), xy(20, 1))[2] == ""
    bend = line((0, 0), (10, 0), (0, 3))
    assert navmenu.way_join(bend, xy(1, 1))[2] == "twice" and navmenu.way_join(bend, xy(9, 1))[2] == ""
    assert navmenu.way_join(line((0, 0), (5, 0), (5, 2), (0, 2), (-9, 9)), xy(3, -1))[2] == ""


def test_no_join_near_a_jump():
    """A jump needs its run-up and its take-off point: none is cut, whichever part of it the place is on."""
    way = line((0, 0), (20, 0), (26, 0), (60, 0), p1=["run", "jump"])
    for dx, want in ((8, ""), (11, "jump"), (19, "jump"), (20, "jump"), (23, "jump"), (29, "jump"), (31, "")):
        assert navmenu.way_join(way, xy(dx, 0.5))[2] == want, dx
    long = line((0, 0), (20, 0), (60, 0), (80, 0), p1=["run", "jump", "slow"])
    assert navmenu.way_join(long, xy(45, 0.5))[2] == "jump"         # the segment itself starts with the jump
    out, _q, why = navmenu.way_join(long, xy(5, 2))
    assert why == "" and out[1] == point(5, 0, "run") and out[2:] == long[1:], out


def test_join_with_twin_points():
    way = line((0, 0), (6, 0), (6, 0), (12, 0))
    out, _q, why = navmenu.way_join(way, xy(6, 2))
    assert why == "" and out == [here(6, 2), point(6, 0, "run"), way[3]], out


# ------------------------------------------------------------------------------------------------ one floor (the 3D grid)

def roofed(z, *more):
    return [(z, 1)] + list(more)


@pytest.mark.parametrize("name,floors,joins", [
    ("one floor", flat, True),
    ("one roofed floor under a roof one could stand on", lambda x, y: [(90.0, 1), (97.0, 3)], True),
    ("1.5 yd higher in two steps", lambda x, y: roofed(90.0 + 0.75 * ((y > 1.0) + (y > 2.0))), True),
    ("two floors at the character", lambda x, y: roofed(90.0, *[(96.0, 1)] * (y > 1.8)), False),
    ("two floors at the line", lambda x, y: roofed(90.0, *[(96.0, 1)] * (y < 1.0)), False),
    ("two floors between", lambda x, y: roofed(90.0, *[(96.0, 1)] * (1.0 < y < 1.8)), False),
    ("upstairs", lambda x, y: roofed(90.0 if y < 1.4 else 96.5), False),
    ("1.6 yd higher in two steps", lambda x, y: roofed(90.0 + 0.8 * ((y > 1.0) + (y > 2.0))), False),
    ("a wall between", lambda x, y: roofed(90.0) if not 1.0 < y < 1.6 else [(90.0, 0)], False),
    ("a wall across the line", lambda x, y: roofed(90.0) if not 6.8 < x < 7.4 else [(90.0, 0)], False),
    ("two floors along the line", lambda x, y: roofed(90.0, *[(96.0, 1)] * (x > 7.0)), False),
    ("1.6 yd lower along the line", lambda x, y: roofed(90.0 - 0.8 * ((x > 6.8) + (x > 7.4))), False),
    ("a counter along the line", lambda x, y: roofed(90.0 if not 6.8 < x < 7.4 else 91.1), False),
    ("up on a counter under a hole in the roof", lambda x, y: [(91.1, 1), (90.0, 3)] if x > 7.2 else roofed(90.0), False),
    ("other floors only behind the next point", lambda x, y: roofed(90.0, *[(96.0, 1)] * (x > 8.6)), True),
    ("open sky only", lambda x, y: [(90.0, 3)], False),
    ("open sky at the character", lambda x, y: [(90.0, 3 if y > 2.4 else 1)], False),
    ("open sky between", lambda x, y: [(90.0, 3 if 1.0 < y < 1.6 else 1)], False),
    ("open sky along the line", lambda x, y: [(90.0, 3 if x > 7.0 else 1)], False),
    ("open sky only behind the next point", lambda x, y: [(90.0, 3 if x > 8.6 else 1)], True),
    ("two roofed floors and an open one", lambda x, y: [(90.0, 1), (96.0, 1), (102.0, 3)], False),
    ("two open floors", lambda x, y: [(90.0, 3), (96.0, 3)], False),
    ("a counter between", lambda x, y: roofed(90.0 if not 1.0 < y < 1.8 else 91.1), False),
    ("on the counter", lambda x, y: roofed(90.0 if y < 2.0 else 91.1), False),
    ("no floor", lambda x, y: [] if y > 2.0 else roofed(90.0), False)])
def test_join_on_one_open_floor_only(shop, monkeypatch, name, floors, joins):
    """The character 2.8 yd beside the line and 2 yd before the next point of the file: he goes to the line and along it.
    Without a join the start is today's (the state goes)."""
    grid(shop, monkeypatch, floors)
    plan = info(stay(shop), 6, 2.8)
    assert (plan is not None and plan["joined"]) if joins else plan is None, name
    assert state(shop) == joins


def test_every_cell_the_line_touches_is_asked(shop, monkeypatch):
    """Also one of which the line only clips a corner between two looks a fifth of a yard apart."""
    import nav_planner_v2 as planner
    m, real, asked = stay(shop), planner.query_3d_point, set()

    def cell(x, y):
        g = planner._load_grid3d_arrays(os.environ["WOWF_WALKGRID_PATH_1453"], 1453)
        return planner._cell(g, *planner.cm.map_to_world(1453, x, y))

    def ask(x, y, **kw):
        asked.add(cell(x, y))
        return real(x, y, **kw)
    monkeypatch.setattr(planner, "query_3d_point", ask)
    for dx, dy in ((4.5, 0.96), (3.1, 0.7), (5.7, 0.33), (-1.9, 0.89), (0.3, -0.6)):
        a, b = xy(dx, dy), xy(8, 0)
        asked.clear()
        assert m._join_floor(a, b) and m._join_floor(a, a)
        assert {cell(a[0] + (b[0] - a[0]) * i / 9973.0, a[1] + (b[1] - a[1]) * i / 9973.0) for i in range(9974)} <= asked


@pytest.mark.parametrize("name,wall,joins", [
    ("between him and the line", lambda x, y: y > 1.2, False), ("across the line", lambda x, y: x > 7.0, False),
    ("behind him", lambda x, y: y > 3.4, True), ("behind the next point", lambda x, y: x > 8.6, True)])
def test_no_join_through_a_thin_wall(shop, monkeypatch, name, wall, joins):
    """One roofed floor of one height on both sides, but no way leads across in the grid."""
    grid(shop, monkeypatch, flat, wall)
    assert bool(info(stay(shop), 6, 2.8)) == joins == state(shop), name


def test_no_join_without_the_grid(shop, monkeypatch):
    import nav_planner_v2
    monkeypatch.setenv("WOWF_WALKGRID_PATH_1453", os.path.join(shop.data, "none.npz"))
    assert nav_planner_v2.query_3d_point(*xy(6, 2), indoors=True, mapid=1453)["reason"] == "no_walkgrid"
    assert info(stay(shop), 6, 2) is None and not state(shop)

    def broken(*_a, **_k):
        raise OSError("grid")
    monkeypatch.setattr(nav_planner_v2, "query_3d_point", broken)
    assert info(stay(shop), 6, 2) is None and not state(shop)


@pytest.mark.parametrize("wrong", [{"ok": False}, {"ok": 1}, {"ok": None}, {"z": None}, {"z": True}, {"z": float("nan")}, {"z": "90"},
                                   {"reason": "level_unknown"}, {"roofed": 0}, {"roofed": 2}, {"roofed": None}, None])
def test_no_join_on_an_answer_without_a_level(shop, monkeypatch, wrong):
    """One thing wrong with the grid's answer (None: no answer), all the rest as for one roofed floor."""
    import nav_planner_v2
    good = {"ok": True, "z": 90.0, "roofed": 1}
    monkeypatch.setattr(nav_planner_v2, "query_3d_point", lambda *a, **k: good)
    assert info(stay(shop), 6, 2)["joined"] is True
    monkeypatch.setattr(nav_planner_v2, "query_3d_point", lambda *a, **k: wrong and dict(good, **wrong))
    assert info(stay(shop), 6, 2) is None and not state(shop)


def test_no_join_inside_a_levels_zone(shop):
    """The mage tower: the 3D grid lacks the sanctum room, so its floors prove nothing there."""
    nt._i6_nogo(shop, [["levels", "%.4f %.4f 3" % xy(6, 4), "test tower"]])
    assert info(stay(shop), 6, 2) is None and not state(shop)
    assert info(stay(shop), 15, 6)["joined"] is True
    nt._i6_nogo(shop, [["levels", "%.4f %.4f 1.5" % xy(8, 0), "only the next point"]])
    assert info(stay(shop), 6, 2) is None and info(stay(shop), 6, 0.5) is None
    assert info(stay(shop), 10, 2)["joined"] is True


# ------------------------------------------------------------------------------------------------ what is checked is what is sent

def hole(x0, x1, y0, y1):
    """One roofed floor with a part without any."""
    return lambda x, y: [] if x0 < x < x1 and y0 < y < y1 else [(90.0, 1)]


CORNER = (5.2, 6.35, 0.22, 1.25)        # a corner beside the line, between him and the next point of the file
LINE = ("run", "narrow", "noedge")      # the words of the join point there


def sent(m, dx, dy):
    """The points of the joined way from this place, [] when the start is an ordinary one."""
    plan = info(m, dx, dy)
    return m.stay_out_points(plan["st"], xy(dx, dy), join=True) if plan else []


@pytest.mark.parametrize("name,floors,dy,want", [
    ("the straight cut is open", flat, 0.96, [here(4.5, 0.96)] + OUT[1:]),
    ("only the way over the line is", hole(*CORNER), 0.96, [here(4.5, 0.96), point(4.5, 0, *LINE)] + OUT[1:]),
    ("the same from 0.7 yd", hole(*CORNER), 0.7, [here(4.5, 0.7), point(4.5, 0, *LINE)] + OUT[1:]),
    ("too near for a step to the line", hole(*CORNER), 0.55, []),
    ("neither is open", hole(5.2, 6.35, -0.5, 1.25), 0.96, []),
    ("not even the way to the line", hole(4.0, 6.35, 0.22, 0.7), 0.96, [])])
def test_the_cut_within_a_yard_is_checked(shop, monkeypatch, name, floors, dy, want):
    """Codex's case (RC3-REVIEW-1223, test_corner): from within 1 yd of the line he cuts straight to the next point of the
    file. The way over the line was looked at, the cut that is walked was not."""
    grid(shop, monkeypatch, floors)
    m = stay(shop)
    out = sent(m, 4.5, dy)
    assert out == want and state(shop) == bool(want), (name, out[:3])
    ps = [(float(x), float(y)) for x, y, _w in out[:len(out) - len(OUT) + 2]]
    assert all(m._join_floor(a, b) for a, b in zip(ps, ps[1:])), name


def test_open_sky_alone_is_no_shop(shop, monkeypatch):
    """Codex's case (test_indoor_no_roof): the HUD says INDOORS and the grid knows no roof there at all."""
    grid(shop, monkeypatch, lambda dx, dy: [(90.0, 3)])
    assert info(stay(shop), 7, 2) is None and not state(shop)


def test_the_part_along_the_line_is_checked(shop, monkeypatch):
    grid(shop, monkeypatch, hole(5.2, 6.35, -0.5, 0.5))
    assert sent(stay(shop), 4.5, 2) == []
    assert sent(stay(shop), 7, 2) == [here(7, 2), point(7, 0, *LINE)] + OUT[1:]         # the hole lies behind him


def test_the_checks_get_the_points_of_the_route_file(shop, monkeypatch):
    """Both checks: every part up to the first point of the file, in walking order, with the four decimals of the file."""
    m = stay(shop)
    st = m.stay_read()
    for dx, dy, new, cut in ((6.031, 0.413, 1, True), (6.031, 1.277, 2, True), (14.313, 6.777, 2, True), (6.031, 0.777, 1, True),
                             (6.031, 0.777, 2, False)):                         # False: the straight cut is refused
        asked = [], []

        def answer(k, a, b):
            asked[k].append((a, b))
            return cut or (a, b) != (xy(dx, dy), xy(8, 0))
        monkeypatch.setattr(m, "_join_floor", lambda a, b: answer(0, a, b))
        monkeypatch.setattr(m, "_join_rules", lambda: lambda a, b: answer(1, a, b))
        out = m.stay_out_points(st, (51.0 + dx / 17.7, 86.0 + dy / 11.8), join=True)
        ps = [(float(x), float(y)) for x, y, _w in out]
        assert out[new:] == OUT[len(OUT) - len(out) + new:] and ps[0] == xy(dx, dy), (dx, dy, out)
        parts = list(zip(ps, ps[1:]))[:new]
        assert asked[1] == parts and asked[0] == [(xy(dx, dy), xy(8, 0))] * (not cut) + parts, (dx, dy)


# the files of the walking program's map that its own short links must respect
MAPFILES = {"closed_places.tsv": "t x y heading kind src note", "water.tsv": "t x y r_yd kind src",
            "stepdown.tsv": "t x0 y0 x1 y1 ms heading src kind longest_ms", "nogo.tsv": "kind coords reason",
            "learned_blocks.tsv": "t mapx mapy z radius_yd why"}


def record(paths, name, row):
    """The map with one row in this file."""
    folder = os.path.join(paths.wowhelper, "data", "mesh3d") if name == "learned_blocks.tsv" else os.path.join(paths.nav, "1453")
    os.makedirs(folder, exist_ok=True)
    nt._w(os.path.join(folder, name), MAPFILES[name].split(), [row])


def closed(dx, dy, heading):
    return "closed_places.tsv", [1.0] + ["%.4f" % v for v in xy(dx, dy)] + [heading, "manual", "test", "a shut door"]


def step_down(x0, y0, x1, y1, heading, kind="step"):
    return "stepdown.tsv", [1.0] + ["%.4f" % v for v in xy(x0, y0) + xy(x1, y1)] + [150, heading, "exec:1", kind, 150]


def shape(kind, dx, dy, r):
    return "nogo.tsv", [kind, "%.4f %.4f %s" % (xy(dx, dy) + (r,)), "test"]


def water(dx, dy):
    return "water.tsv", [1.0] + ["%.4f" % v for v in xy(dx, dy)] + [0.5, "swim", "exec:1"]


def stuck(dx, dy, r):
    return "learned_blocks.tsv", ["2026-12-23 12:00:00"] + ["%.4f" % v for v in xy(dx, dy)] + [90.0, r, "stall"]


# he stands at 6, 2, goes north to the line (heading 270) and east along it to the next point of the file at 8, 0
RECORDS = [
    ("a closed place on the way to the line", closed(6, 1, 270), False),
    ("the same, closed the other way", closed(6, 1, 90), True),
    ("a closed place along the line", closed(6.8, 0, 0), False),
    ("the same, closed on the way in", closed(6.8, 0, 180), True),
    ("a closed place behind the next point", closed(9, 0, 0), True),
    ("a no-go circle on the way", shape("circle", 6, 1, 0.4), False),
    ("a no-go circle on the line", shape("circle", 7, 0, 0.4), False),
    ("a no-go circle beside", shape("circle", 7, 1, 0.4), True),
    ("an obstacle field", shape("field", 6, 1, 0.4), False),
    ("no-go water", shape("wcircle", 7, 0, 0.4), False),
    ("a keep-away area", shape("avoid", 6, 1, 0.4), False),
    ("water seen on the way", water(6, 1), False),
    ("water seen on the line", water(7.2, 0), False),
    ("water beside", water(3, 2), True),
    ("a step he would have to climb", step_down(6, 0.8, 6, 1.4, 90), False),
    ("a step he walks down", step_down(6, 1.4, 6, 0.8, 270), True),
    ("a stair", step_down(6, 0.8, 6, 1.4, 90, "stairs"), True),
    ("a step to climb along the line", step_down(7.4, 0, 6.8, 0, 180), False),
    ("a place where a walk got stuck", stuck(6.2, 1, 0.3), False),
    ("the same on the line", stuck(7, 0.2, 0.3), False),
    ("the same beside", stuck(6.6, 1, 0.3), True)]


@pytest.mark.parametrize("name,row,joins", RECORDS, ids=[r[0].replace(" ", "-") for r in RECORDS])
def test_what_the_walking_program_avoids_is_avoided(shop, name, row, joins):
    """The new part of the way obeys the walking program's own rules for a short link, read fresh from its files."""
    m = stay(shop)
    assert sent(m, 6, 2) == [here(6, 2), point(6, 0, *LINE)] + OUT[1:] and state(shop)
    record(shop, *row)
    assert bool(info(m, 6, 2)) == joins == state(shop), name


def test_a_record_on_the_cut_sends_him_over_the_line(shop):
    """Within 1 yd: a place on the straight cut where a walk got stuck; the way over the line passes it."""
    record(shop, *stuck(5.8, 0.6, 0.3))
    assert sent(stay(shop), 4.5, 0.96) == [here(4.5, 0.96), point(4.5, 0, *LINE)] + OUT[1:]
    assert sent(stay(shop), 4.5, 0.55) == []
    assert sent(stay(shop), 6.5, 0.96) == [here(6.5, 0.96)] + OUT[1:]                   # past it


def test_a_closed_place_on_the_cut(shop):
    """Within 1 yd: shut in his direction it reaches across the line too, shut in the other one it does not concern him."""
    record(shop, *closed(6.2, 0.5, 345))
    assert sent(stay(shop), 4.5, 0.96) == []
    record(shop, *closed(6.2, 0.5, 165))
    assert sent(stay(shop), 4.5, 0.96) == [here(4.5, 0.96)] + OUT[1:]


def test_no_join_when_a_record_cannot_be_read(shop):
    record(shop, *stuck(30, 30, 0.3))
    assert info(stay(shop), 6, 2)["joined"] is True
    Path(shop.wowhelper, "data", "mesh3d", "learned_blocks.tsv").write_text("something else\n1\n", encoding="ascii")
    assert info(stay(shop), 6, 2) is None and not state(shop)


def test_the_project_s_own_records_count():
    """The real files of the city map, only read: every closed place shuts a short link across it in its direction."""
    import navmap
    clear = real_ways()[0]._join_rules()
    places = navmap.NavMap(1453, mapdir=str(WH / "data" / "nav" / "1453"), scale=(17.7, 11.8), create=False)._read_closed()
    for cp in places:
        a, b = (((cp["wx"] + s * cp["ux"]) / 17.7, (cp["wy"] + s * cp["uy"]) / 11.8) for s in (-1.0, 1.3))
        assert clear(a, b) is False, (cp["x"], cp["y"])
    assert places, "the project's closed places were not found"


def test_the_question_changes_no_file(shop):
    def files():
        return {os.path.join(d, f): (os.stat(os.path.join(d, f)).st_mtime_ns, os.path.getsize(os.path.join(d, f)))
                for d, _ds, fs in os.walk(shop.wowhelper) for f in fs}
    for name, row in (closed(12, 3, 0), step_down(12, 3, 12, 4, 90), water(12, 6), stuck(12, 3, 0.3)):
        record(shop, name, row)
    m = stay(shop)
    before = files()
    assert sent(m, 6, 2) and sent(m, 6, 0.5) and files() == before


# ------------------------------------------------------------------------------------------------ what a start does with it

def test_moved_inside_the_shop_gives_the_way_out(shop):
    m = stay(shop)
    plan = info(m, 6, 2)
    assert plan["kind"] == "out" and plan["joined"] is True and plan["name"] == nt._npc_of(m, 1009).name
    assert plan["secs"] == round((2 + 26) / navmenu.STAY_OUT_RUN_YD_S) and state(shop)
    assert m.stay_out_points(plan["st"], xy(6, 2)) == []            # only a caller that asks for the join gets it
    # the NPC of that stand himself: the character is not beside him any more
    for nid in (1001, 1009):
        plan = info(m, 6, 2, nid=nid, action="hand")
        assert plan["kind"] == "out" and plan["joined"] is True, nid


@pytest.mark.parametrize("what", [
    dict(flags=OUTDOORS), dict(flags=""), dict(flags=None), dict(flags="0xZZ"), dict(dy=3.1), dict(where="1429"),
    dict(action="mesh"), dict(dx=16.2, dy=16.2)])
def test_otherwise_the_state_goes_as_before(shop, what):
    """Outside, an unreadable strip word, too far from the line, another map, the 3D map from here, already at the end."""
    kw = dict(dict(dx=6, dy=2), **what)
    m = stay(shop)
    assert info(m, kw.pop("dx"), kw.pop("dy"), **kw) is None and not state(shop)


def test_near_the_stand_nothing_is_new(shop, monkeypatch):
    """Within 3 yd of the stand: the plan and the points of before, and the 3D grid is not asked."""
    m = stay(shop)
    monkeypatch.setattr(navmenu.Menu, "stay_join", lambda *a: pytest.fail("the join was asked near the stand"))
    assert info(m, 2.9, 0)["kind"] == "out" and "joined" not in info(m, 2.9, 0)
    assert info(m, 2.9, 0, nid=1001)["kind"] == "same" and info(m, 0, 2.9, action="mesh") is None
    st = m.stay_read()
    assert m.stay_out_points(st, xy(2, 0)) == [here(2, 0)] + OUT and m.stay_out_points(st, xy(0.9, 0)) == OUT
    # near the remembered end position but not near the way's first point: refused with its own text, as before
    plan = info(stay(shop, pos=(5, 0)), 6, 0)
    assert plan["kind"] == "refuse" and plan["way"] == "hand"


def test_a_joined_way_is_joined_at_every_distance(shop, monkeypatch):
    """(join_near, 2026-12-23) With join the join's answer counts, however near the stand he is; without it the points of before."""
    m, asked = stay(shop), []
    monkeypatch.setattr(navmenu.Menu, "stay_join", lambda _m, pts, cur: asked.append((pts, cur)) or ["joined"])
    st = m.stay_read()
    for yd in (0, 0.5, 1, 1.1, 2, 2.9, 3, 3.1, 8, 40):
        for cur in ((51.0 + yd / 17.7, 86.0), (51.0, 86.0 - yd / 11.8)):
            assert m.stay_out_points(st, cur) == points_before(st, cur) and asked == [], yd
            assert m.stay_out_points(st, cur, join=True) == ["joined"] and asked.pop() == (OUT, cur), yd


@pytest.mark.parametrize("other", [
    dict(way="mesh", back="", back_kind=""), dict(way="mesh", back_kind="one_way"), dict(way="mesh"),
    dict(way="mesh", named=True), dict(named=True), dict(way="visit", back_kind="script"), dict(back="gone.txt"), dict(back=""),
    dict(start=None), dict(map_id="1429")])
def test_other_stands_are_not_joined(shop, other):
    """A stand reached on the 3D map or by the walking program, one entered by name, a recorded route whose way back is not
    known, another map's."""
    m = stay(shop)
    p = Path(shop.data) / navmenu.STAY_STATE_NAME
    p.write_text(json.dumps(dict(json.loads(p.read_text(encoding="ascii")), **other)), encoding="ascii")
    assert m.stay_read() is not None
    assert info(m, 6, 2, where=other.get("map_id", "1453")) is None and not state(shop)


# ------------------------------------------------------------------------------------------------ the real recorded ways

def real_ways():
    """(a menu on the project's own tables, [(npc id, state, way out)]) of every launcher with a way out; only read."""
    data = str(WH / "data" / "npcmenu")
    paths = navmenu.Paths(wowhelper=str(WH), data=data, nav=str(WH / "data" / "nav"), logs=str(WH / "no_logs"))
    T = navmenu.UiText(os.path.join(data, "ui_text.tsv"))
    m = navmenu.Menu(navmenu.MenuData(data, paths.nav, T), T, navmenu.NullKeys(), out=lambda s: None, paths=paths)
    seen, out = set(), []
    for n in m.d.npcs[1453]:
        r = m.d.hand_route(n)
        parts = m.stay_route_parts(n) if r and r["script"] not in seen else None
        if parts is None:
            continue
        seen.add(r["script"])
        rf, bf, first, last = parts
        st = {"way": "hand", "back": bf or rf, "back_kind": "file" if bf else "reverse", "start": first, "stand": last}
        out.append((n.npc_id, st, m.stay_out_points(st, last)))
    assert len(out) > 10, "the project's recorded routes were not found"
    return m, out


def points_before(st, cur):
    """Menu.stay_out_points as it was before the join (navmenu.py ff482da6), word for word."""
    head, pts = navmenu.route_points(st.get("back", ""))
    if not pts:
        return []
    if st.get("back_kind") == "reverse":
        rev = [(x, y, [w for w in fl if w != "stop"]) for (x, y, fl) in reversed(pts)]
        rev = [(x, y, ["run" if w == "walk" else w for w in fl]) for (x, y, fl) in rev]
        out = []
        for k, (x, y, fl) in enumerate(rev):
            if k == 0:
                fl = [fl[0]] if fl else ["run"]
            if k == len(rev) - 1 and "stop" not in fl:
                fl = fl + ["stop"]
            out.append((x, y, fl))
        pts = out
    p0 = (float(pts[0][0]), float(pts[0][1]))
    d = navmenu.yd_between(cur, p0)
    if d > navmenu.STAY_NEAR_YD:
        return []
    if d > 1.0:
        pts = [("%.4f" % cur[0], "%.4f" % cur[1], ["run", "narrow", "noedge"])] + list(pts)
    return pts


def test_real_ways_out_are_the_same_near_the_stand():
    m, ways = real_ways()
    for nid, st, way in ways:
        x, y = st["stand"]
        assert way and way == points_before(st, (x, y)), nid
        for dx, dy in ((0, 0), (2, 0), (-2, 0), (0, 2), (0, -2), (2.1, 2.1)):
            cur = (x + dx / 17.7, y + dy / 11.8)
            assert m.stay_out_points(st, cur) == points_before(st, cur) != [], (nid, dx, dy)
        assert m.stay_out_points(st, (x + 3.01 / 17.7, y)) == points_before(st, (x + 3.01 / 17.7, y)) == [], nid


def test_real_ways_out_joined_everywhere():
    """Every 2 yd along every real way out and up to 2.9 yd beside it: a joined way is his position, at most one new point on
    the line, then the end of the real file; no segment is longer than the file's longest plus 3 yd."""
    joined = 0
    for nid, _st, way in real_ways()[1]:
        ps = [(float(p[0]), float(p[1])) for p in way]
        segs = [navmenu.yd_between(a, b) for a, b in zip(ps, ps[1:])]
        done = 0.0
        for k, w in enumerate(segs):
            for i in range(int(math.ceil(done / 2.0)), int((done + w) / 2.0) + 1):
                f = (2.0 * i - done) / w if w else 0.0
                ex, ey = (ps[k + 1][0] - ps[k][0]) * 17.7, (ps[k + 1][1] - ps[k][1]) * 11.8
                for side in (0.0, 1.5, -1.5, 2.9, -2.9):
                    cur = (ps[k][0] + (ex * f - ey / (w or 1) * side) / 17.7, ps[k][1] + (ey * f + ex / (w or 1) * side) / 11.8)
                    out, q, why = navmenu.way_join(way, cur)
                    assert why in ("", "twice", "end", "jump"), (nid, cur, why)
                    if why:
                        continue
                    joined += 1
                    rest = out[1:] if out[1:] == way[1 - len(out):] else out[2:]
                    assert rest and rest == way[-len(rest):] and "stop" in rest[-1][2], (nid, cur)
                    assert out[0][2] == ["run", "narrow", "noedge"] and navmenu.yd_between(cur, q) <= 3.0
                    if len(rest) < len(out) - 1:
                        assert "stop" not in out[1][2] and out[1][2][0] == "run"
                    ls = [(float(p[0]), float(p[1])) for p in out]
                    assert max(navmenu.yd_between(a, b) for a, b in zip(ls, ls[1:])) <= max(segs) + 3.0, (nid, cur)
            done += w
    assert joined > 1000, joined


def test_real_ways_out_joined_round_the_stand():
    """Up to 2.9 yd from the first point of every real way out, behind it too: the line is never far, he never walks back (at the
    new point he turns by a right angle at most) and the way is never longer than the one over the stand."""
    joined = 0
    for nid, _st, way in real_ways()[1]:
        ps = [(float(p[0]) * 17.7, float(p[1]) * 11.8) for p in way]
        for r in (0, 0.5, 0.9, 1.1, 2, 2.9):
            for a in range(0, 360, 30):
                him = ps[0][0] + r * math.cos(math.radians(a)), ps[0][1] + r * math.sin(math.radians(a))
                out, q, why = navmenu.way_join(way, (him[0] / 17.7, him[1] / 11.8))
                assert why in ("", "twice", "jump") or why == "end" and math.dist(him, ps[-1]) <= 1, (nid, r, a, why)
                if why:
                    continue
                joined += 1
                ls = [(float(p[0]) * 17.7, float(p[1]) * 11.8) for p in out]
                assert math.dist(ls[0], him) < 0.002 and out[2:] == way[len(way) - len(out) + 2:], (nid, r, a)
                assert sum(map(math.dist, ls, ls[1:])) <= math.dist(him, ps[0]) + sum(map(math.dist, ps, ps[1:])) + 0.01, (nid, r, a)
                if not any(out[1] is p for p in way):
                    new = q[0] * 17.7, q[1] * 11.8
                    assert math.dist(ls[1], new) < 0.002, (nid, r, a)
                    assert sum((new[i] - him[i]) * (ls[2][i] - new[i]) for i in (0, 1)) >= -1e-6, (nid, r, a)
    assert joined > 1000, joined


# ------------------------------------------------------------------------------------------------ the start itself

def go(paths, reads, keys=("y", "ENTER", "ESC", "ESC", "ESC"), npc=1003, action="visit", outs=(ARRIVED,), before=None):
    """(launched programs, menu, output, texts) of one start from the menu."""
    hl = nt._I6CLauncher(paths, logs=[nt.UI6D_VISIT_OK.replace("1002", str(npc))], outs=list(outs))
    m, buf, T = nt._int4_menu(paths, list(keys), launcher=hl, reader=nt._int4_reader(list(reads)))
    if before:
        before(m)
    m.confirm_and_run(nt._npc_of(m, npc), action)
    return nt._i6c_names(hl), m, buf.getvalue(), T


def walked_file(paths):
    """The points of the way-out file the menu wrote."""
    fs = [f for f in os.listdir(paths.logs) if f.startswith("menu_wayout_1001_") and not f.endswith("_walk.txt")]
    assert len(fs) == 1, fs
    head, pts = navmenu.route_points(os.path.join(paths.logs, fs[0]))
    assert head == ["map 1453", "scale 17.7 11.8"]
    return pts


def test_the_start_walks_out_from_where_he_stands(shop):
    stay(shop)
    names, m, out, T = go(shop, [at(6, 2), at(6.2, 2), at(16, 16)])
    assert names == ["h.sh", "navgo_wait.sh"], out[-1500:]
    # the confirmation and the start line say it in their own words; the point is the one of the fresh read
    said = T("stay_out_line_joined", name=nt._npc_of(m, 1009).name, secs=3)
    assert "{" not in said and said in out and out.index(said) < out.index(T("confirm_keys_live"))
    assert T("stay_out_start_joined", secs=3) in out and T("stay_out_done") in out
    assert T("stay_out_line", name=nt._npc_of(m, 1009).name, secs=3) not in out
    assert walked_file(shop) == [here(6.2, 2), point(6.2, 0, "run", "narrow", "noedge")] + OUT[1:]
    assert not state(shop) and not os.path.exists(shop.lock_file())


def test_the_same_npc_is_walked_out_and_in_again(shop):
    stay(shop)
    names, _m, out, T = go(shop, [at(6, 2), at(6, 2), at(16, 16)], npc=1001, action="hand",
                           outs=[ARRIVED, nt._rt_out([("1001", "window")], 0, "done", pos="51.0000,86.0000")])
    assert names == ["h.sh", "tour.sh"] and T("stay_same_what", name=nt._npc_of(_m, 1009).name) not in out, out[-1500:]


@pytest.mark.parametrize("fresh", [at(6, 2, OUTDOORS), at(6, 2, ""), at(6, 4), at(16.3, 16.3)])
def test_the_fresh_read_decides(shop, fresh):
    """Under the lock the same questions again: indoors, near the line, something left to walk."""
    stay(shop)
    names, _m, out, T = go(shop, [at(6, 2), fresh])
    if fresh["flags1"]:
        assert T("why_what_label", text=T("stay_out_moved")) in out, out[-1200:]
    assert names == [] and not os.path.exists(shop.lock_file()) and state(shop)


def test_the_fresh_read_asks_for_the_floor_again(shop, monkeypatch):
    grid(shop, monkeypatch, lambda x, y: roofed(90.0, *[(96.0, 1)] * (x > 9)))
    stay(shop)
    names, _m, out, T = go(shop, [at(6, 2), at(12, 2)])
    assert names == [] and T("why_what_label", text=T("stay_out_moved")) in out and state(shop)


SECOND = [
    ("no floor on the cut", hole(*CORNER), None, (4.5, 0.55)),
    ("no floor on the line", hole(5.2, 6.35, -0.5, 0.5), None, (4.5, 2)),
    ("open sky", lambda x, y: [(90.0, 3 if x < 7 else 1)], None, (6, 2)),
    ("two floors", lambda x, y: roofed(90.0, *[(96.0, 1)] * (x < 7)), None, (6, 2)),
    ("a closed place", flat, closed(6, 1, 270), (6, 2)),
    ("a no-go circle", flat, shape("circle", 6, 1, 0.4), (6, 2)),
    ("a step to climb", flat, step_down(6, 0.8, 6, 1.4, 90), (6, 2)),
    # within 3 yd of the way's first point
    ("a closed place before him near the stand", flat, closed(1.25, 0, 0), (0.9, 0)),
    ("no floor before him on the stand", hole(1.2, 1.9, -0.5, 0.5), None, (0, 0)),
    ("two floors at the stand", lambda x, y: roofed(90.0, *[(96.0, 1)] * (x < 2.5)), None, (1.9, 0)),
    ("open sky at the stand", lambda x, y: [(90.0, 3 if x < 2.5 else 1)], None, (0.9, 0)),
    ("no floor behind the stand", hole(-1.5, -0.7, -0.5, 0.5), None, (-2, 0)),
    ("a no-go circle beside the stand", flat, shape("circle", 0, 1.25, 0.4), (0, 2.5))]


@pytest.mark.parametrize("name,floors,row,place", SECOND, ids=[r[0].replace(" ", "-") for r in SECOND])
def test_the_second_reading_is_checked_like_the_first(shop, monkeypatch, name, floors, row, place):
    """Right before the start he stands somewhere else than on the confirmation: every check again from there."""
    grid(shop, monkeypatch, floors)
    if row:
        record(shop, *row)
    stay(shop)
    names, _m, out, T = go(shop, [at(10, 1), at(*place)])
    assert names == [] and T("why_what_label", text=T("stay_out_moved")) in out and state(shop), name
    names, _m, out, T = go(shop, [at(10, 1), at(10.5, 1), at(16, 16)])
    assert names == ["h.sh", "navgo_wait.sh"] and walked_file(shop) == [here(10.5, 1)] + OUT[2:], (name, out[-800:])


def test_the_second_reading_may_go_over_the_line(shop, monkeypatch):
    grid(shop, monkeypatch, hole(*CORNER))
    stay(shop)
    names, _m, out, T = go(shop, [at(10, 1), at(4.5, 0.96), at(16, 16)])
    assert names == ["h.sh", "navgo_wait.sh"], out[-1200:]
    assert walked_file(shop) == [here(4.5, 0.96), point(4.5, 0, *LINE)] + OUT[1:]


def launched(paths, first, second, wait=None):
    """A start confirmed with the character at one place (yards from the stand) and made at another: (the points of the route file
    named in the launcher's call, None when nothing was started and the screen says that he moved; output; texts). wait: the gate
    waited for this menu's last walk, so it planned again, from the second place too: "after" the confirmation, or "before" it was
    read where he stands (the menu asks again, now with the way out)."""
    def waiting(m):
        m._bg_walk = {"lock": "elsewhere"} if wait == "before" else None

        def done(queue_guard=False):
            m._bg_walk, m._bg_waited = None, True
            return True
        m._bg_wait = done
    names, m, out, T = go(paths, [at(*first)] + [at(*second)] * (2 if wait else 1) + [at(16, 16)], before=waiting if wait else None)
    assert out.count(T("stay_reconfirm_lead")) == (wait == "before"), out[-1500:]
    files = [c[3] for c in m.launcher.calls if c[1].endswith("h.sh")]
    if not files:
        assert names == [] and T("why_what_label", text=T("stay_out_moved")) in out and state(paths), out[-1200:]
        assert not os.path.exists(paths.lock_file())
        return None, out, T
    assert names == ["h.sh", "navgo_wait.sh"] and len(files) == 1, out[-1200:]
    pts = navmenu.route_points(files[0])[1]
    assert pts == walked_file(paths)
    return pts, out, T


# between him and the stand; the closed place only stops who walks back to the stand
BACK = [("a closed place", flat, closed(1.25, 0, 180)), ("no floor", hole(0.72, 1.55, -0.45, 0.45), None),
        ("a place where a walk got stuck", flat, stuck(1.25, 0, 0.3)), ("a no-go circle", flat, shape("circle", 1.25, 0, 0.3))]


@pytest.mark.parametrize("second", [3.1, 3.0, 2.998, 2.9, 1.9, 0.9, 0.0])
@pytest.mark.parametrize("name,floors,row", BACK, ids=[r[0].replace(" ", "-") for r in BACK])
def test_a_second_reading_near_the_stand_never_leads_back(shop, monkeypatch, name, floors, row, second):
    """Codex's cases (RC4-REVIEW-1223, test_boundary_return and test_change_branch): confirmed 3.1 yd from the stand, started nearer
    to it. He goes on along the line from where he stands, not back to the stand through what is in the way there; with that before
    him nothing starts. 3.0 and 2.998: the strip's two places next to 3 yd (four decimals)."""
    grid(shop, monkeypatch, floors)
    if row:
        record(shop, *row)
    m = stay(shop)
    clear = m._join_rules()

    def free(a, b):
        return m._join_floor(a, b) and clear(a, b)
    assert not free(xy(3.1, 0), xy(0, 0))
    way, out, T = launched(shop, (3.1, 0), (second, 0))
    assert T("stay_out_start_joined", secs=3) in out                # it was a joined way that the owner confirmed
    if second < 1.25 and name != "a closed place":
        assert way is None and not free(xy(second, 0), xy(8, 0))
    else:
        assert way == [here(second, 0)] + OUT[1:]
        assert free(*[(float(x), float(y)) for x, y, _words in way[:2]])


@pytest.mark.parametrize("second,want", [
    ((-2, 0), [here(-2, 0), point(0, 0, *LINE)] + OUT[1:]), ((0, 2.5), [here(0, 2.5), point(0, 0, *LINE)] + OUT[1:]),
    ((2, -2), [here(2, -2), point(2, 0, *LINE)] + OUT[1:]), ((-0.9, 0), [here(-0.9, 0)] + OUT[1:])],
    ids=["behind it", "beside it", "beside the line", "just behind it"])
def test_a_second_reading_beside_or_behind_the_stand(shop, second, want):
    """The nearest point of the line is then the stand itself, or a point of the line a little further on: once over that, then on."""
    stay(shop)
    assert launched(shop, (3.1, 0), second)[0] == want


@pytest.mark.parametrize("wait", ["after", "before"])
@pytest.mark.parametrize("second", [3.1, 2.9, 1.9, 0.9])
@pytest.mark.parametrize("name,floors,row", BACK, ids=[r[0].replace(" ", "-") for r in BACK])
def test_planned_again_after_a_wait_a_joined_way_stays_joined(shop, monkeypatch, name, floors, row, second, wait):
    """(join_near) The plan made anew within 3 yd of the stand is an ordinary one: not what the owner confirmed, and unchecked."""
    grid(shop, monkeypatch, floors)
    if row:
        record(shop, *row)
    stay(shop)
    way, out, T = launched(shop, (3.1, 0), (second, 0), wait)
    assert way == ([here(second, 0)] + OUT[1:] if second > 1.25 or name == "a closed place" else None)
    assert T("stay_out_start_joined", secs="#").split("#")[0] in out


@pytest.mark.parametrize("wait", ["after", "before"])
@pytest.mark.parametrize("second", [(0, 0), (0.9, 0), (1.9, 0), (2.9, 0), (-2, 0)])
def test_planned_again_after_a_wait_an_ordinary_way_stays_as_before(shop, monkeypatch, second, wait):
    grid(shop, monkeypatch, lambda dx, dy: [])
    st = stay(shop).stay_read()
    assert launched(shop, (0, 0), second, wait)[0] == points_before(st, xy(*second)) != []


def test_planned_again_only_the_way_that_was_confirmed_stays_joined(shop):
    """While the gate waited another program took him to a stand with a way out of its own: that one is an ordinary way as before."""
    m = stay(shop)
    confirmed, p = info(m, 3.1, 0), Path(shop.data) / navmenu.STAY_STATE_NAME
    st = json.loads(p.read_text(encoding="ascii"))
    other = shutil.copyfile(st["back"], st["back"] + ".other.txt")
    for back, joined in ((st["back"], True), (other, None)):
        p.write_text(json.dumps(dict(st, back=back, t="later")), encoding="ascii")
        m._stay_plan = dict(confirmed)
        assert info(m, 2.9, 0).get("joined") is None                # the plan alone does not know what was confirmed
        assert m.stay_recheck(nt._npc_of(m, 1003))
        assert m._stay_plan["st"]["back"] == back and m._stay_plan.get("joined") is joined


def test_refused_near_the_stand_the_next_start_is_an_ordinary_one(shop, monkeypatch):
    """No dead end: nothing was started and the state is kept, so the owner is asked again, now for the way out of before."""
    grid(shop, monkeypatch, hole(1.2, 1.9, -0.5, 0.5))
    stay(shop)
    assert launched(shop, (3.1, 0), (0.9, 0))[0] is None
    way, out, T = launched(shop, (0.9, 0), (0.9, 0))
    assert way == OUT and T("stay_out_start_joined", secs=3) not in out


@pytest.mark.parametrize("first", [(0, 0), (2.9, 0)], ids=["on the stand", "2.9 yd off"])
@pytest.mark.parametrize("second", [(0, 0), (0.9, 0), (1.1, 0), (1.9, 0), (2.9, 0), (-2, 0), (0, 2.5)])
def test_an_ordinary_way_out_keeps_the_points_of_before(shop, monkeypatch, first, second):
    """Confirmed beside the NPC, no join: within 3 yd of the stand the old rule's points, and nothing is asked (no floor anywhere here)."""
    grid(shop, monkeypatch, lambda dx, dy: [])
    m = stay(shop)
    st = m.stay_read()
    way, out, T = launched(shop, first, second)
    assert way == points_before(st, xy(*second)) != []
    assert T("stay_out_start", name=nt._npc_of(m, 1009).name, secs=4) in out


def test_an_ordinary_way_out_does_not_become_a_joined_one(shop):
    """The confirmation said he stands beside the NPC: moved since then, nothing starts (as before)."""
    stay(shop)
    names, _m, out, T = go(shop, [at(0, 0), at(6, 2)])
    assert names == [] and T("why_what_label", text=T("stay_out_moved")) in out and state(shop)


@pytest.mark.parametrize("result,left", [(STALL, False), (STOPPED, True)])
def test_a_joined_way_that_got_stuck_is_tried_once(shop, result, left):
    """Stuck: the next start is an ordinary one (the walking program's turn). Stopped by the owner: the way out again."""
    stay(shop)
    names, _m, out, T = go(shop, [at(6, 2)], outs=[result])
    assert names == ["h.sh"] and state(shop) == left, out[-1200:]
    names, _m, out, T = go(shop, [at(6, 2), at(6, 2), at(16, 16)])
    assert names == (["h.sh", "navgo_wait.sh"] if left else ["navgo_wait.sh"]), out[-1200:]


def test_an_ordinary_way_out_that_got_stuck_is_joined_on_the_next_start(shop):
    stay(shop)
    names, _m, out, T = go(shop, [at(0, 0)], outs=[STALL])
    assert names == ["h.sh"] and state(shop)
    names, _m, out, T = go(shop, [at(10, 1), at(10, 1), at(16, 16)])
    assert names == ["h.sh", "navgo_wait.sh"] and T("stay_out_start_joined", secs=2) in out, out[-1200:]


@pytest.mark.parametrize("keys,names", [(("y", "ENTER", "ESC"), ["h.sh", "navgo_wait.sh"]), (("y", "ESC", "ESC"), [])])
def test_a_way_out_found_after_the_confirmation_is_asked_for(shop, keys, names):
    """The strip could not be read before the confirmation (this menu's last walk was still ending): the screen again."""
    stay(shop)

    def last_walk(m):
        m._bg_walk = {"lock": "elsewhere"}

        def wait(queue_guard=False):
            m._bg_walk = None
            return True
        m._bg_wait = wait
    got, m, out, T = go(shop, [at(6, 2), at(6, 2), at(6, 2), at(16, 16)], keys=keys, before=last_walk)
    said = T("stay_out_line_joined", name=nt._npc_of(m, 1009).name, secs=3)
    assert got == names and T("stay_reconfirm_lead") in out and said in out, out[-1500:]
    assert out.count(T("confirm_keys_live")) == 2 and out.index(said) < out.rindex(T("confirm_keys_live"))
