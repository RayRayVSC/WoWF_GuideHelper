"""Two real terminal frames, and fail-closed tests on a temporary map."""
from pathlib import Path
import math

import pytest

import navmap
import navportalstep as steps


PORTAL = dict(x0=48.7272, y0=88.1252, x1=48.174, y1=88.1972)
RES = {"result":"portal", "pos":"48.1736,88.1976", "_confirmed_portal":PORTAL}
HDR = "ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n"
FRAMES = [
    "73803,48.7140,88.1456,163.7,9.10,0x24407,0x04000,348,0.16,W+R,56\n"
    "73843,48.1736,88.1976,315.0,2.50,0x24607,0x04000,348,0.19,W,40\n",
    "67566,48.6772,88.1324,169.1,9.10,0x24407,0x04000,346,0.08,W,39\n"
    "67594,48.1736,88.1976,315.0,2.50,0x24607,0x04000,346,0.08,W,28\n",
]
SRC = ["exec:20261207224056:1", "exec:20261210120103:1"]


@pytest.fixture
def m(tmp_path):
    g = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(17.7, 11.8))
    g.fast_plan = False
    g.build_cache_autosave = False
    g.built = True
    return g


def feed(m, text, result=RES, handler=steps.ingest_walk):
    path = m.path("run.csv")
    Path(path).write_bytes((HDR + text).encode("ascii"))
    return handler(m, result, path, SRC[0], minimap=False)


@pytest.mark.parametrize("frames", FRAMES)
def test_verified_transfer(m, frames):
    info = feed(m, frames, handler=navmap.ingest_walk)
    assert info["stepdowns"] == 1 and info["episodes"][0]["ms"] == 0
    path = Path(m.path("stepdown.tsv"))
    old = path.read_bytes()
    m.built = True
    clean = feed(m, frames)
    assert clean["rows"] == 2 and clean["clean"] == 1
    assert clean["portal_steps_skipped"] == 1 and not clean["episodes"]
    assert clean["stepdowns"] == 0 and not m.built
    assert path.read_bytes() == old


@pytest.mark.parametrize("result,frames", [
    (dict(RES, result="offroute"), FRAMES[0]),
    (dict(RES, pos=""), FRAMES[0]),
    (dict(RES, pos="48.73,88.19"), FRAMES[0]),
    (dict(RES, _confirmed_portal=dict(PORTAL, x0=49.0)), FRAMES[0]),
    (dict(RES, _confirmed_portal=dict(PORTAL, y1=88.4)), FRAMES[0]),
    (RES, FRAMES[0].replace("73843", "74443")),
    (RES, FRAMES[0].replace("73843", "73803")),
    (RES, FRAMES[0].replace("48.7140", "48.2340")),
    (RES, FRAMES[0] + "73963,48.1600,88.1976,315,9,0x24407,0,348,0,W,120\n"),
])
def test_keep_step(m, result, frames):
    info = feed(m, frames, result)
    assert info["stepdowns"] == 1 and len(info["episodes"]) == 1
    assert not info.get("portal_steps_skipped")
    assert len(navmap.read_tsv(m.path("stepdown.tsv"))) == 1


def test_keep_fall_and_jump(m):
    assert feed(m, FRAMES[0], dict(RES, result="fall"))["fall"] == 1
    info = feed(m, FRAMES[1].replace("W,39", "W+J,39"))
    assert info["jumps_airborne"] == 1 and info["episodes"][0]["kind"] == "jump"


def test_separate_real_drop(m):
    seq = ["66000,48.92,88.1,170,9,0x24407,0,345,0,W,40",
           "66040,48.90,88.1,170,9,0x24607,0,345,0,W,40"]
    seq += ["%s,%.4f,88.1,170,9,0x24407,0,345,0,W,40" % (67000+i*40, 48.84-i*.01) for i in range(12)]
    info = feed(m, "\n".join(seq) + "\n" + FRAMES[1])
    assert info["stepdowns"] == 1 and info["portal_steps_skipped"] == 1
    assert info["stepdown_too_long"] and info["stepdown_max_ms"] == 960
    assert info["episodes"][0]["kind"] == "drop"
    assert [r["kind"] for r in navmap.read_tsv(m.path("stepdown.tsv"))] == ["drop"]


@pytest.fixture
def leg(m):
    m.stepdowns, m.stepdown_air = [], {}
    labels = ["t\tsession\tleg\tlabel\tmode\tresult\tplanned_yd\twalked_yd\tpos\tline"]
    for i, (x, y) in enumerate([(48.7140,88.1456), (48.6772,88.1324)]):
        v = (x, y, 48.1736, 88.1976)
        a, b = m.to_yd(x, y), m.to_yd(*v[2:])
        hd = math.degrees(math.atan2(b[1]-a[1], b[0]-a[0]))
        m.log_stepdown(*v, 0, hd, SRC[i], "step", 0)
        m.stepdowns.append((a, b, hd, list(v), "step"))
        m.stepdown_air[v] = 0
        labels.append("0\t%s\t1\tnpc\tknown ground\tportal\t642\t649\t48.1736,88.1976\tok" % SRC[i].split(":")[1])
    Path(m.path("legs.tsv")).write_bytes(("\n".join(labels)+"\n").encode())
    return [dict(x=48.174+i*.0372, y=88.1972-i*.0558, flags=["narrow","stop"], zone=True, mode="run",
                 fwd_seed=True, edges=["f"], seg=dict(graph=True, seed=0., unk=0.)) for i in range(5)]


def test_only_confirmed_straight_departure(m, leg):
    assert steps.redundant_pair(m, leg, PORTAL)
    assert leg[1]["flags"] == leg[2]["flags"] == ["narrow","stop"]
    assert len(m.stepdowns) == 2
    assert not steps.redundant_pair(m, leg, dict(PORTAL, x1=49.0))


@pytest.mark.parametrize("case", ["corner", "landing", "jump", "walk", "new_step", "changed_step", "other_level",
                                  "duplicate", "drop", "unverified", "missing", "not_passed", "conflict", "drift",
                                  "stairs", "missing_flag", "timed"])
def test_preserve_stops(m, leg, case):
    source = Path(m.path("legs.tsv"))
    v = tuple(m.stepdowns[0][3])
    if case == "corner":
        leg[3]["x"] -= .02
    if case == "landing":
        leg[0]["y"] -= .1
    if case == "jump":
        leg[1]["flags"].append("jump")
    if case == "walk":
        leg[2]["mode"] = "walk"
    if case == "new_step":
        m.log_stepdown(48.22,88.13,48.1740,88.1972,140,135,"exec:123:4")
    if case == "changed_step":
        m.stepdown_air[v] = 83.
    if case == "other_level":
        leg[1]["edges"] = ["join"]
    if case == "duplicate":
        m.log_stepdown(*v, 30, 175, "exec:123:4", "step", 30)
    if case == "drop":
        m.stepdowns.append((*m.stepdowns[1][:4], "drop"))
    if case == "unverified":
        leg[1]["seg"]["seed"] = .1
    if case == "missing":
        source.rename(source.with_suffix(".other"))
    if case == "not_passed":
        source.write_bytes(source.read_bytes().replace(b"portal", b"noportal", 1))
    if case == "conflict":
        source.write_bytes(source.read_bytes() + source.read_bytes().splitlines(True)[-1])
    if case == "drift":
        source.write_bytes(source.read_bytes().replace(b"48.1736", b"48.1720", 1))
    if case == "stairs":
        m.stepdowns.append((*m.stepdowns[0][:4], "stairs"))
    if case == "missing_flag":
        leg[2]["flags"] = ["narrow"]
    if case == "timed":
        path = Path(m.path("stepdown.tsv"))
        path.write_bytes(path.read_bytes().replace(b"\t0\t", b"\t145\t", 1))
    assert not steps.redundant_pair(m, leg, PORTAL)
