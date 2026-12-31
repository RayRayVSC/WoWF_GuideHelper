"""The current foreground order can defer only a previously observed directed line."""
from pathlib import Path
import os
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navmap
import navsnap
import navleg_road
from test_leg_read import _inside, _new, route


@pytest.mark.parametrize("route",["levels"],indirect=True)
def test_no_delay_if_new_samples_cross_a_floor(route,monkeypatch):
    m, _, _ = route
    _inside(route,monkeypatch)
    old = len(m.gx)
    m.log_walked("exec:again",[(120000+i*.1,8+i/20,50.,"0x20007") for i in range(1201)])
    m.built = False
    m.ensure()
    assert len(m.gx) > old and not m._snap.get("pending_lines")


def _line(y=50., indoor=False, step=.05):
    return [(160+i, y, False, i*step, indoor) for i in range(300)]


@pytest.mark.parametrize("change", ["reverse","bend","floor","unknown","start","end","invalid","moved","too_many"])
def test_missing_proof(change):
    old = _line()
    new = old.copy()
    if change == "reverse":
        new.reverse()
    elif change == "bend":
        new[123] = (283.,51.,False,1.,False)
    elif change == "floor":
        new[123] = (283.,50.,False,1.,True)
    elif change == "unknown":
        new[123] = (283.,50.,False,1.,None)
    elif change == "start":
        new.pop(0)
    elif change == "end":
        new.pop()
    elif change == "invalid":
        new[123] = (float("nan"),50.,False,1.,False)
    elif change == "moved":
        new = _line(50.42)
    else:
        new = new[:150] + [new[150]]*5000 + new[150:]
    assert not navleg_road.same_line(old,new)


def test_match_keeps_order_with_a_repeat():
    new = _line(50.2)
    new.insert(177, new[177])
    assert navleg_road.same_line(_line(),new)
    assert navleg_road.same_line(new,_line())


@pytest.mark.parametrize("case", ["same","offset","changed","water","avoid","different_indoor","no_prefetch"])
def test_only_defer_after_covered_order(route,monkeypatch,case):
    m, _, _ = route
    if case != "no_prefetch":
        _inside(route,monkeypatch)
    old = len(m.gx)
    y = 50.01 if case == "offset" else (50.5 if case == "changed" else 50.)
    m.log_walked("exec:rep",[(110000+i*.1,8+i/20,y,"0x20407" if case=="different_indoor" else "0x20007")
                             for i in range(1201)])
    if case == "water":
        m.log_water([(27,50,2)],"swim","current")
    if case == "avoid":
        navmap.append_tsv(m.path("nogo.tsv"),["kind","coords","reason"],[["avoid","27 50 4","new"]])
    m.built = False
    m.ensure()
    reference = _new(m.dir)
    reference.build(full=True)
    assert m.cls == reference.cls
    assert m._wcache["offset"] == os.stat(m.path("walked.tsv")).st_size
    assert "_graph_nodes" not in vars(m) and "_obs_prime" not in vars(m)
    if case == "water":
        assert m.cls_at(27.,50.) == navmap.WATER
    if case == "avoid":
        assert m.in_avoid(27.,50.)
    if case in ("water","same","offset"):
        assert len(m.gx) == old and len(reference.gx) > old
        assert m._snap.get("pending_lines") and m._snap.get("incremental")
        with pytest.raises(ValueError, match="pending"):
            navsnap.write_snapshot(m, set(), {}, None)
        assert m.save_build_cache() is None
        m.built = False
        m.ensure()
    assert list(m.gadj) == reference.gadj and m.gx == reference.gx
    assert not m._snap.get("pending_lines")
