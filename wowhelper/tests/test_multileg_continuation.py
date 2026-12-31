"""Replay four real-length cuts using only one synthetic street and a simulated walker."""
import json
import os
from pathlib import Path
import runpy
import sys

import pytest

sys.path.insert(0, os.environ.get("MULTILEG_APP", str(Path(__file__).resolve().parents[1])))
import navdrive
import navmap


def four_legs(tmp_path, monkeypatch, scenario):
    lib = runpy.run_path(str(Path(navmap.__file__).resolve().parent / "tests/navdrive_legacy_tests.py"),
                         init_globals=vars(navdrive).copy())
    scale = 32.
    start = (8., 50.)
    goal = (90., 50.)
    m = navmap.NavMap(1453, mapdir=str(tmp_path / "map"), scale=(scale, 2.))
    navmap.write_tsv(m.path("seed.tsv"), ["seg", "t", "x", "y", "session", "in"], [
        ["seed:only:0", "%.3f" % (1000. + k*.15), "%.5f" % (start[0]+k/scale), 50., "map", 0]
        for k in range(int((goal[0]-start[0])*scale)+1)])
    navmap.write_tsv(m.path("nogo.tsv"), ["kind","coords","reason"], [["levels", "8 50 12","tower"]])
    m.ensure()
    cfg = navdrive.default_config()
    cfg.update(leg_seed_yd=800., leg_max_yd=800., max_legs_per_target=6 if scenario == "water" else 4,
               explore_enabled=False, rule1_run_all=True)
    builds, seams, walks, lines = [], [], [], []
    build = m.build
    def build_map(*a, **kw):
        builds.append(len(walks))
        return build(*a, **kw)

    class Walker(lib["_Fake16"]):
        def walk(self, route_path, max_s=60., shot=None, fall_ms=600):
            route = navmap.parse_route(route_path)["points"]
            seq = len(walks)+1
            walks.append([int(Path(route_path).stem.split("_")[-1]), route[0]["x"], route[-1]["x"],
                          m.built, m.build_held(), m._inputs_sig_built == m._input_sig(), max(p["y"] for p in route)])
            result = super().walk(route_path, max_s, shot, fall_ms)
            path = Path(self.outdir) / ("cut_%d.csv" % seq)
            cells = path.with_suffix(".water")
            if seq == 2 and scenario == "water":
                water = "65.0000 50.4000 1.0\n"
            elif seq == 1:
                water = "10.0000 80.0000 9.0\n"
            else:
                water = "25.0000 80.0000 9.0\n"
            cells.write_text(water)
            # Write representative ground frames in map-percent coordinates.
            with path.open("w", newline="\n") as stream:
                stream.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys,cycle_ms\n")
                ms = 0
                for i, (a,b) in enumerate(zip(route, route[1:]), start=1):
                    ticks = max(1, round(m.yd_dist(a["x"],a["y"],b["x"],b["y"])/.35))
                    for j in range(ticks):
                        x = a["x"] + (b["x"]-a["x"])*j/ticks
                        y = a["y"] + (b["y"]-a["y"])*j/ticks
                        stream.write("%d,%.5f,%.5f,0,7.0,0x20007,0x0,%d,0.00,W,40\n" % (ms,x,y,i))
                        ms += 50
            result.update(csv=str(path), waterfile=str(cells), water="cells=1/0", arr_err_yd="0.01",
                          flags1="0x20007", flags2="0x0", mmzoom="5", mmset="out")
            if seq == 2 and scenario == "foreign":
                navmap.append_tsv(m.path("nogo.tsv"), ["kind","coords","reason"],
                                  [["avoid","65 50 3","changed by another writer"]])
            return result

    ex = Walker(str(tmp_path / "out"), 1453, start, [])
    old = navdrive.Driver.kept_usable
    def kept(driver, route):
        ok = old(driver, route)
        seams.append([len(walks), ok, "street_sig" in route, m.built, m.build_held(),
                      m._input_sig() == route.get("street_sig")])
        return ok
    if scenario in ("smoothed", "past_water", "late_foreign"):
        smooth = navdrive.Driver.hopsmooth_leg
        def changed(driver, route, label):
            path = smooth(driver, route, label)
            if scenario == "late_foreign" and driver.leg_no == 3:
                navmap.append_tsv(m.path("nogo.tsv"), ["kind","coords","reason"],
                                  [["avoid","65 50 3","new restriction while preparing walk"]])
            if ((scenario == "smoothed" and driver.leg_no == 2) or
                    (scenario == "past_water" and driver.leg_no == 3)):
                return [path[0], dict(path[0], x=10., y=80.), *path[1:]]
            return path
        monkeypatch.setattr(navdrive.Driver, "hopsmooth_leg", changed)
    monkeypatch.setattr(navdrive.Driver, "kept_usable", kept)
    monkeypatch.setattr(m, "build", build_map)
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    monkeypatch.setattr(navdrive, "make_context", lambda *a, **kw: (m, ex, lines.append, cfg, m.dir, None))
    status = navdrive.main(["--dry-run", "--from", "8", "50", "go", "90", "50"])
    event = {"case":scenario, "status":status, "build_after_n_walks":builds, "seams":seams,
             "walks":walks, "marks":[line for line in lines if any(msg in line for msg in (
                 "cleared levels", "planned afresh", "requires fresh planning", "give up", "failed"))]}
    print(json.dumps(event))
    return event


@pytest.mark.parametrize("scenario", ["clean","water","foreign","smoothed","past_water","late_foreign"])
def test_four_legs(tmp_path, monkeypatch, scenario):
    event = four_legs(tmp_path, monkeypatch, scenario)
    walks = event["walks"]
    assert all(w[6] == 50. for w in walks), event
    if scenario in ("foreign", "late_foreign"):
        assert event["status"] != 0 and len(walks) == 2 and walks[-1][2] == 58., event
        assert any("keep-away" in line for line in event["marks"]), event
    else:
        assert event["status"] == 0 and len(walks) == (6 if scenario == "water" else 4), event
        assert walks[-1][2] == 90., event
    builds = {"clean":[], "smoothed":[1], "water":[2], "past_water":[2], "foreign":[2,2], "late_foreign":[2]}
    assert event["build_after_n_walks"] == builds[scenario], event
    if scenario == "clean":
        assert all(s[1:] == [True, True, False, True, True] for s in event["seams"]), event
