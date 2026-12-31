"""Single visit, previous observations still pending, last leg runs on a kept plan."""
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navarrival
import navdrive
import navmap


@pytest.fixture
def arrival(tmp_path):
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(2., 2.))
    m._snap = {"street_order": "visit"}
    m._built_here = m.built_once = True
    m.built = False
    assert m.hold_build()
    m._inputs_sig_built = m._input_sig()
    Path(m.path("walked.tsv")).write_bytes(
        b"seg\tt\tx\ty\tsrc\tflags\nexec:demo:2:0\t1001\t50.0\t50.0\texec\t0x407\n")
    driver = SimpleNamespace(menu_handoff=True, m=m, cfg={}, _in_visit=True, defer_possible=lambda: True,
                             session="demo", leg_no=3, _defer_rec=dict(kind="kept",leg=2), log=lambda s: None)
    return driver, [{"x":50., "y":50.}, {"x":80., "y":50.}], (81.,50.)


@pytest.mark.parametrize("case", ["water","wall","different_leg","levels","portal","outside","batch",
                                  "incomplete","old_patch","upgrade","broken_jump","explore","stop","fresh"])
def test_no_hold_when_uncertain(arrival, case):
    d, route, goal = arrival
    if case == "water":
        Path(d.m.path("mmwater.tsv")).write_bytes(b"x\ty\tsrc\n81\t61\texec:demo:2:out\n")
    if case == "wall":
        Path(d.m.path("contacts.tsv")).write_bytes(b"x\ty\tsrc\n63\t51\texec:demo:2\n")
    if case == "different_leg":
        d.leg_no += 1
    if case == "levels":
        route[0]["zone"] = True
    if case == "portal":
        route[0]["portal"] = 0
    if case == "outside":
        Path(d.m.path("nogo.tsv")).write_bytes(b"kind\tcoords\treason\n")
    if case == "batch":
        d.menu_handoff = False
    if case == "incomplete":
        with open(d.m.path("walked.tsv"), "ab") as f:
            f.write(b"exec:demo")
    if case == "old_patch":
        d.m._snap = {}
    if case == "upgrade":
        d._defer_rec["walk_sig"] = []
    if case == "broken_jump":
        Path(d.m.path("jumps.tsv")).write_bytes(b"x\ty\tsrc\tstate\n24\t24\texec:demo:2\tfailed\n")
    if case == "explore":
        route[-1]["flags"] = ["explore"]
    if case == "stop":
        d._pending_mmfix = {"why":"stop"}
    if case == "fresh":
        d.m.release_hold()
    assert not navarrival.boundary(d, route, goal)


@pytest.mark.parametrize("state", ["changed","offroute","arrived","exception"])
def test_pending_walk_is_scoped(arrival, state):
    d, route, goal = arrival
    forced = []
    d.defer_force = forced.append
    budget = {}
    try:
        with navarrival.during(d, route, goal, budget) as sig:
            assert sig and d._visit_talk_hold is budget
            if state == "exception":
                raise navdrive.Stopped("cancelled")
            if state == "changed":
                Path(d.m.path("nogo.tsv")).write_bytes(b"kind\tcoords\treason\n")
    except navdrive.Stopped:
        assert state == "exception"
    assert d._visit_talk_hold is None
    if state != "exception":
        result = "arrived" if state != "offroute" else "offroute"
        assert navarrival.arrived(d, sig, dict(result=result)) == (state == "arrived")
        assert bool(forced) == (state != "arrived")


@pytest.mark.parametrize("menu", [False, True])
def test_visit_finishes_with_no_join_at_the_stand(tmp_path, menu):
    data = Path(navmap.__file__).parent / "tests/navdrive_legacy_tests.py"
    legacy = runpy.run_path(str(data),init_globals=vars(navdrive).copy())
    folder = str(tmp_path / "city")
    m = legacy["_t30_map"](folder,None,[("15351","General",90.,50.)])
    m.mapid = 1453
    m._snap = {"street_order": "visit"}
    m.built = False
    m.ensure()
    cfg = navdrive.default_config()
    cfg.update(explore_enabled=False, deferred_ingest_enabled=True, lazy_build_enabled=False,
               leg_seed_yd=44., leg_max_yd=44., skip_redundant_walk_ingest=False)
    events = []

    class Executor(legacy["_Fake30"]):
        def walk(self,route_path,max_s=60.,shot=None,fall_ms=600):
            result = super().walk(route_path,max_s,shot,fall_ms)
            events.append("walk")
            path = Path(self.outdir) / ("walk%d.csv" % len(self.walks))
            legacy["_t18_csv"](str(path), [m.to_yd(q["x"], q["y"]) for q in self.walks[-1]])
            result["csv"] = str(path)
            return result

        def interact(self, *args, **kw):
            events.append("talk")
            return super().interact(*args, **kw)

    ex = Executor(str(tmp_path / "exe"),1453,(50.,50.),[],
                  ia=[("window",dict(stand="90.0000,50.0000,0.0",win="0x1"))])
    lines = []
    d = navdrive.Driver(m, ex, lines.append, cfg, folder)
    d.menu_handoff = menu
    d.pos = (50.,50.,0.)
    join = d._defer_join

    def watched(*args, **kw):
        events.append("join")
        return join(*args, **kw)
    d._defer_join = watched
    d.campaign(limit=1, ids=["15351"], force=True)
    details = (events, lines[:20])
    assert len(ex.ia_calls) == 1 and any("target 15351 -> visited" in s for s in lines), details
    assert events.count("walk") == 2 and events.index("talk") > 1, details
    assert ("join" not in events[:events.index("talk")]) == menu, details
    assert any("menu arrival:" in s for s in lines) == menu, details
    assert not m.build_held() and not getattr(d, "_defer_thread", None)
    assert "exec:%s:2" % d.session in Path(m.path("walked.tsv")).read_text("ascii")
