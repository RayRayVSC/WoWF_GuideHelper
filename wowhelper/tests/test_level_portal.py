"""Offline regression for traversing a portal above a parallel street."""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

import pytest

WH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WH))
import build_nav
import check_env
import corridor_map
import navdrive
import navmap
import navtowerentry as entry


def ground():
    # 0 is the street, within the same snap radius and heading as 1.
    return SimpleNamespace(seed_poly_srcs=["seed:demo_r:0", "seed:demo_r:1"],
                           seed_pt_starts=[0, 2, 4], seed_pt_t=[1., 1.1, 1.2, 1.3],
                           nx=[0., 0., 9.], ny=[0., 0., 0.], n_poly=[99, 0, 1],
                           n_hx=[1., 1., 1.], n_hy=[0., 0., 0.])


def bind(g, src="demo:r", heading=0, nodes=None):
    return corridor_map.CorridorMap._level_portal(
        g, {"src": src}, 0, 0, 9, 0, heading, [0, 1, 2, 2] if nodes is None else nodes)


def test_street_not_an_entrance():
    assert bind(ground()) == [(1, 2)]
    assert bind(ground(), "seed:demo_r") == [(1, 2)]
    assert not bind(ground(), nodes=[0, 0, 2, 2])
    assert not bind(ground(), nodes=[0, -1, 2, 2])


@pytest.mark.parametrize("fault", ["different", "missing", "gap", "time", "reverse", "turn",
                                   "offset", "destination", "no_heading", "ambiguous"])
def test_no_fallback_to_nearby_street(fault):
    g = ground()
    opts = {}
    if fault == "different":
        opts["src"] = "demo:wrong"
    if fault == "missing":
        opts["src"] = ""
    if fault == "gap":
        g.seed_poly_srcs[1] = "seed:demo_r:2"
    if fault == "time":
        g.seed_pt_t[2] = 1.41
    if fault == "reverse":
        g.seed_pt_t[2] = 1.0
    if fault == "turn":
        opts["heading"] = 180
    if fault == "offset":
        g.nx[1] = 0.22
    if fault == "destination":
        g.ny[2] = 0.22
    if fault == "no_heading":
        opts["heading"] = None
    if fault == "ambiguous":
        g.seed_poly_srcs.extend(["seed:demo_r:2", "seed:demo_r:3"])
        g.seed_pt_starts.extend([6, 8])
        g.seed_pt_t.extend([2., 2.1, 2.2, 2.3])
        g.n_poly.extend([2, 3])
        g.nx.extend([0., 9.])
        g.ny.extend([0., 0.])
        g.n_hx.extend([1., 1.])
        g.n_hy.extend([0., 0.])
        opts["nodes"] = [0, 1, 2, 2, 3, 3, 4, 4]
    assert not bind(g, **opts)


def setup_entry(tmp_path, monkeypatch, src, exe=None):
    if exe is None:
        exe = tmp_path / "nav_own.exe"
        exe.write_bytes(b"offline-only")
        built_here = hashlib.sha256(exe.read_bytes()).hexdigest()
        monkeypatch.setattr(build_nav, "executor_sha256", lambda: built_here)
    ex = SimpleNamespace(kind="live", ghost=False, dry_run=False, keep_npc=211033, mapid=1453, exe=str(exe))
    (x, y), land, hd = entry.ENTRY_RECORDS[src]
    pr = dict(src=src, x0=x, y0=y, x1=land[0], y1=land[1], heading=hd, head_poly=5,
              level_transfer=True, tail=8)
    path = tmp_path / "route.txt"
    leg = [dict(x=x + .08, y=y, mode="run"), dict(x=x, y=y, node=8, mode="run"),
           dict(x=x + 2.5 * math.cos(math.radians(hd)) / 17.7, y=y + 2.5 * math.sin(math.radians(hd)) / 11.8,
                mode="run", flags=["narrow"], edges=["tp_push"], portal=pr)]
    navmap.write_route(str(path), 1453, 17.7, 11.8, leg)
    return ex, leg, copy.deepcopy(leg), path, land


@pytest.mark.parametrize("src", ["demo:b_1117", "demo:garion_1116"])
def test_detector_uses_the_same_executable_and_exact_landing(tmp_path, monkeypatch, src):
    ex, leg, out, path, land = setup_entry(tmp_path, monkeypatch, src)
    before = ex.exe
    with entry.dispatch(ex, leg, out, path) as armed:
        assert armed == land and ex.exe == before
        assert path.read_text().endswith("# portalend %.4f %.4f\n" % land)
        assert not entry._paired_landing(ex, leg, out, path)
    m = navmap.NavMap(1453, str(tmp_path), (17.7, 11.8), create=False)
    assert entry.valid_result(m, dict(result="portal_landed", pos="48.1736,88.1976"), armed)
    assert not entry.valid_result(m, dict(result="portal_landed", pos="48.5136,88.3556"), armed)
    assert not entry.valid_result(m, dict(result="arrived", pos="48.1736,88.1976"), armed)


@pytest.mark.parametrize("fault", ["hash", "street", "head", "record", "file", "tail", "other", "dry", "push"])
def test_pairing_rejects_changed_route_or_executor(tmp_path, monkeypatch, fault):
    ex, leg, out, path, land = setup_entry(tmp_path, monkeypatch, "demo:b_1117")
    if fault == "hash":
        Path(ex.exe).write_bytes(b"wrong")
    if fault == "street":
        leg[-1]["portal"]["level_transfer"] = False
    if fault == "head":
        leg[-1]["portal"]["head_poly"] = None
    if fault == "record":
        leg[-1]["portal"]["src"] = "demo:wrong"
    if fault == "file":
        path.write_bytes(path.read_bytes().replace(b"48.6728", b"48.6312"))
    if fault == "tail":
        leg[-2]["node"] = 13
    if fault == "other":
        ex.keep_npc = 352
    if fault == "dry":
        ex.dry_run = True
    if fault == "push":
        out[-1]["x"] += 0.01
    assert entry.requires_landing(ex, leg) == (fault not in ("other", "dry"))
    before = path.read_bytes()
    with entry.dispatch(ex, leg, out, path) as armed:
        assert not armed and path.read_bytes() == before


@pytest.fixture(scope="module")
def compiled(tmp_path_factory):
    """A wowhelper folder with an executor that was really compiled there. Nothing starts it."""
    if not os.path.isfile(check_env.CSC):
        pytest.skip("no C# compiler here")
    here = tmp_path_factory.mktemp("built") / "w"
    (here / "data/nav").mkdir(parents=True)
    for name in build_nav.SOURCES + ("data/nav/config.json",):
        shutil.copyfile(WH / name, here / name)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(build_nav, "HERE", str(here))
        assert build_nav.main([]) == 0
    return here


def one_byte(path):
    raw = bytearray(path.read_bytes())
    raw[len(raw) // 2] ^= 1
    path.write_bytes(raw)


def other_name(path):
    path.write_text(json.dumps(dict(json.loads(path.read_text("utf-8")), exe="nav_other.exe")), "ascii")


LOST = {"one byte of the executor": lambda w, exe: one_byte(exe), "newer source": lambda w, exe: one_byte(w / "WowHelperNav.cs"),
        "no record": lambda w, exe: os.remove(w / build_nav.RECORD),
        "another name": lambda w, exe: other_name(w / "data/nav/config.json")}


@pytest.mark.parametrize("src", ["demo:b_1117", "demo:garion_1116"])
@pytest.mark.parametrize("lost", [None, *LOST])
def test_only_an_executor_that_was_built_here_is_armed(compiled, tmp_path, monkeypatch, src, lost):
    here = tmp_path / "w"
    shutil.copytree(compiled, here)
    monkeypatch.setattr(build_nav, "HERE", str(here))
    exe = here / build_nav.navhome.settings(str(here))["exe"]
    ex, leg, out, path, land = setup_entry(tmp_path, monkeypatch, src, exe)
    if lost:
        LOST[lost](here, exe)
    before = path.read_bytes()
    assert entry.requires_landing(ex, leg)                      # so the driver does not start the leg without the detector
    with entry.dispatch(ex, leg, out, path) as armed:
        assert armed == (False if lost else land)
    assert path.read_bytes() == before + (b"" if lost else b"# portalend %.4f %.4f\n" % land)


@pytest.mark.parametrize("pos", ["48.5136,88.3556", "48.1784,88.1904"])
def test_arrival_without_transfer_never_continues(tmp_path, pos):
    m = navmap.NavMap(1453, str(tmp_path), (17.7, 11.8), create=False)
    d = SimpleNamespace(m=m, leg_no=1, stats={}, ingest=lambda *a, **kw: None, update_pos=lambda r: None)
    pr = dict(x0=48.6728, y0=88.0868, x1=48.1784, y1=88.1904, heading=147.7, push_x=48.5118, push_y=88.3544)
    with pytest.raises(navdrive.HardStop) as error:
        navdrive.Driver.portal_outcome(d, pr, dict(result="arrived", pos=pos), [], "offline", "", 0, 0,
                                       armed=(48.1784, 88.1904))
    if pos.startswith("48.5136"):
        assert error.value.result == "noportal"
        assert "4.2 yd in XY" in str(error.value) and "0.0 yd from the push" in str(error.value)
    else:
        assert error.value.result == "portal_lost"
        assert not d.stats
