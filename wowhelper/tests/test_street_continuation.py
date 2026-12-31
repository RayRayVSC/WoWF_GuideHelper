"""Menu go keeps a completed levels-zone exit only when its outdoor remainder is still safe."""
from pathlib import Path
import runpy
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap
import street_continuation


@pytest.fixture(scope="module")
def legacy():
    path = Path(navmap.__file__).parent / "tests/navdrive_legacy_tests.py"
    return runpy.run_path(str(path), init_globals=vars(navdrive).copy())


def leg_loop(tmp_path, monkeypatch, legacy, change=None):
    d = tmp_path / "map"
    src = [(100.0+k, 100.0) for k in range(201)]
    m = legacy["_t18_map"](str(d), [src], mapid=1453)
    navmap.write_tsv(m.path("nogo.tsv"), ["kind", "coords", "reason"], [["levels", "50 50 12", "multi-floor"]])
    m.built = False
    m.ensure()
    cfg = navdrive.default_config()
    cfg.update(leg_seed_yd=101.0, leg_max_yd=101.0, explore_enabled=False, rule1_run_all=True)
    builds = []
    build = m.build
    def count_build(*a, **kw):
        builds.append(len(ex.walks))
        return build(*a, **kw)

    class TestExecutor(legacy["_Fake16"]):
        def walk(self, route_path, max_s=60, shot=None, fall_ms=600):
            rt = navmap.parse_route(route_path)
            result = super().walk(route_path, max_s, shot, fall_ms)
            csv_path = Path(self.outdir) / ("leg%d.csv" % len(self.walks))
            pts = [m.to_yd(p["x"], p["y"]) for p in rt["points"]]
            legacy["_t18_csv"](str(csv_path), pts)
            water = csv_path.with_suffix(".water")
            water.write_text({"water":"99.7500 50.0000 3\n", "empty_water":""}.get(change, "58.0000 67.0000 10\n"))
            result.update(csv=str(csv_path), waterfile=str(water), water="cells=1/30", arr_err_yd="0.02",
                          flags1="0x20007", flags2="0x0", mmzoom="5", mmset="out")
            if len(self.walks) == 1 and change == "outside_writer":
                with open(m.path("nogo.tsv"), "a") as stream:
                    stream.write("circle\t80 70 1\texternal\n")
            if len(self.walks) == 1 and change == "combat":
                result["combat_ms"] = "500"
            return result

    ex = TestExecutor(str(tmp_path / "out"), 1453, (50.,50.), [])
    if change == "smoothed_water":
        smooth = navdrive.Driver.hopsmooth_leg
        def change_first_remainder(driver, leg, label):
            actual = smooth(driver, leg, label)
            if len(ex.walks) == 1 and driver.leg_no == 2:
                return [actual[0], dict(actual[0], x=58., y=67.), *actual[1:]]
            return actual
        monkeypatch.setattr(navdrive.Driver, "hopsmooth_leg", change_first_remainder)
    monkeypatch.setattr(m, "build", count_build)
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    lines = []
    monkeypatch.setattr(navdrive, "make_context", lambda *a, **kw: (m, ex, lines.append, cfg, str(d), None))
    status = navdrive.main(["--dry-run", "--from", "50", "50", "go", "150", "50"])
    return status, builds, lines


def test_normal_go_skips_build_between_legs(tmp_path, monkeypatch, legacy):
    status, builds, lines = leg_loop(tmp_path, monkeypatch, legacy)
    assert status == 0, lines[-8:]
    assert 1 not in builds, "built at leg seam: %r" % builds
    assert any("cleared levels zone" in line for line in lines), lines


@pytest.mark.parametrize("change", ["water", "empty_water", "combat", "outside_writer"])
def test_normal_go_revalidates_changes(tmp_path, monkeypatch, legacy, change):
    status, builds, lines = leg_loop(tmp_path, monkeypatch, legacy, change)
    assert 1 in builds, (status, builds, lines)
    assert not any("cleared levels zone" in line for line in lines)


def test_normal_go_checks_final_smoothed_path(tmp_path, monkeypatch, legacy):
    status, builds, lines = leg_loop(tmp_path, monkeypatch, legacy, "smoothed_water")
    assert status == 0, lines
    assert 1 in builds and any("final outdoor route requires fresh planning" in line for line in lines)


def test_levels_zone_between_vertices_is_refused(tmp_path):
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(2.,2.))
    navmap.write_tsv(m.path("nogo.tsv"), ["kind","coords","reason"], [["levels","50 50 2","multi-floor"]])
    assert not street_continuation.outside_levels(m, [(90,100),(110,100)])
    assert street_continuation.outside_levels(m, [(110,100),(115,100)])


@pytest.mark.parametrize(("raw", "count"), [
    (b"", "cells=0/3"), (b"NaN 50 3\n", "cells=1/3"), (b"58 50 NaN\n", "cells=1/3"),
    (b"58 50 3\ninvalid row\n", "cells=2/3"), (b"58 50 3\n", "cells=2/3"),
    (b"58 50 3", "cells=1/3"), (b"58 50 3\n58 50 3\n", "cells=2/3"), (b"58 50 3\n", "-"),
])
def test_incomplete_water_report_is_refused(tmp_path, raw, count):
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(2.,2.))
    water = tmp_path / "walk2_1_water.txt"
    water.write_bytes(raw)
    res = {"waterfile":str(water), "water":count}
    assert not street_continuation.clear_water_file(m, res, [(0.,0.),(1.,1.)], 6.)


def test_unrelated_observations_during_commit_are_refused(tmp_path):
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(2.,2.))
    before = m._input_sig()
    navmap.write_tsv(m.path("contacts.tsv"), ["t","x","y","src"], [[1,1,1,"exec:someone:1"]])
    assert street_continuation.own_appends(m, before, "exec:correct:1", [(0, 0), (1, 0)], 18.) is None


@pytest.mark.parametrize("record", [
    ("mmwater.tsv", ["t","x","y","seen_yd","src"], [1,2,2,3,"exec:correct:1:out"]),
    ("stepdown.tsv", ["x0","y0","x1","y1","src"], [0,.5,3,.5,"exec:correct:1"]),
    ("jumps.tsv", ["x","y","state","src"], [99,99,"failed","exec:correct:1"]),
    ("open.tsv", ["x","y","cls","src"], [2,2,"E","exec:correct:1"]),
])
def test_changed_terrain_can_invalidate_an_existing_route(tmp_path, record):
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(2.,2.))
    before = m._input_sig()
    name, header, row = record
    navmap.write_tsv(m.path(name), header, [row])
    assert street_continuation.own_appends(m, before, "exec:correct:1", [(0, 0), (10, 0)], 18.) is None


def test_shifted_live_origin_cannot_use_exited_zone_proof(tmp_path):
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(2.,2.))
    m.built = True
    driver = navdrive.Driver.__new__(navdrive.Driver)
    driver.m, driver.pos = m, (51.,50.,0.)
    assert not driver.kept_usable({"rest":[{"x":50., "y":50.}], "street_sig":m._input_sig()})


@pytest.mark.parametrize("result", ["fall", "offroute", "waterahead", "levelchange", "stopped"])
def test_failed_walk_never_enters_continuation(result):
    driver = navdrive.Driver.__new__(navdrive.Driver)
    assert driver.kept_candidate(result, {}, {}, [], False, None, "known ground", True,
                                 [], set(), None, "test") is None


def test_jump_requires_evidence_from_before_the_leg(tmp_path):
    driver = navdrive.Driver.__new__(navdrive.Driver)
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(2.,2.))
    driver.m = m
    leg = [{"x":49, "y":50, "zone":True}] + [
        {"x":x, "y":50, "flags":["jump"]} for x in (51, 65, 80)]
    driver._known_before = ([], [(*m.to_yd(p["x"],p["y"]), "ok") for p in leg[1:]])
    why, known = driver.leg_news({"jumps":"3"}, {}, leg, "known ground", True)
    assert why == ["levels zone"] and known["jumps"]
    driver._known_before[1].pop()
    why, known = driver.leg_news({"jumps":"3"}, {}, leg, "known ground", True)
    assert "jumps=3" in why and not known["jumps"]
