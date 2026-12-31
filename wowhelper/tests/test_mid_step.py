"""Single-visit handoff after a clean step. Use the regular ensure/build path."""
import os
import pytest
from .test_street_view import city, reference, roads, ns
import navdrive


def setup_leg(city, street=False):
    m, original, new, root = city
    for name, size, stamp in original._inputs_sig_built:
        if not street and name in roads.ALLOWED:
            with (root / name).open("r+b") as data:
                data.truncate(size)
            os.utime(root / name, ns=(stamp, stamp))
    m.ensure()
    assert ns.attached(m) and bool(m._snap["attached"].get("street")) == street
    # The published fixture uses NavMap defaults. Keep the same configuration.
    drv = object.__new__(navdrive.Driver)
    drv.m = m
    drv.session = "step"
    drv.leg_no = 1
    drv.menu_handoff = True
    m.log_walked("exec:step:1", [(9000+i*.1, 31+i/20, 50., "0x20007") for i in range(401)])
    m.log_stepdown(44., 50., 44.13, 50., 149, 0., "exec:step:1")
    m.built = False
    return drv, {"result":"arrived"}, {"stepdowns":1}, [{"x":31.,"y":50.}, {"x":51.,"y":50.}]


@pytest.mark.parametrize("street", [False, True])
def test_fresh_ground_after_step(city, monkeypatch, street):
    m, original, _, root = city
    args = setup_leg(city, street)
    old = m.gadj
    generation = m._build_gen
    oracle = reference(city)
    monkeypatch.setattr(ns, "_try_incremental_build", lambda *a, **k: pytest.fail("mutable rebuild"))
    roads.ensure_after_step(*args)
    assert m.built and ns.attached(m) and m._snap["attached"]["street"]
    assert m.gadj is not old and m._build_gen > generation
    assert m._snap["attached"]["observations"] == (m._input_sig(), m._cell_sig())
    assert not m._snap.get("heavy") and not ns.lock_holder(m) and "step_refresh" not in m._snap
    assert len(m.gx) == len(original.gx)
    assert m.stepdowns == oracle.stepdowns and m.stepdown_air == oracle.stepdown_air
    assert m.gzone == oracle.gzone and m.ghash == oracle.ghash
    assert all(list(m.gadj[i]) == list(oracle.gadj[i]) for i in range(len(m.gx)))
    assert m.save_build_cache() is None


@pytest.mark.parametrize("case", ["stall","slide","second","two_steps","fall","water","nogo","contact","setting",
                                  "interrupted","new_file","low_ram","explicit","open_look","prefetch","other",
                                  "foreign_append", "drop", "extra_step"])
def test_existing_guards_win(city, monkeypatch, case):
    args = setup_leg(city)
    d, res, info, leg = args
    m = d.m
    if case == "stall":
        res["result"] = "stall"
    elif case == "slide":
        res["contact"] = "slide"
    elif case == "second":
        d.leg_no = 2
    elif case == "two_steps":
        info["stepdowns"] = 2
    elif case == "fall":
        m.log_fall(42.,50.,42.15,50.,"new")
    elif case == "water":
        m.log_water([(40.,50.,2.)],"swim","new")
    elif case == "nogo":
        m.add_nostep(45.,50.,3.,"new")
    elif case == "contact":
        info["contact_pts"] = [(42.,50.)]
    elif case == "setting":
        m.unexpected_new_configuration = 3
    elif case == "interrupted":
        with (city[3]/"stepdown.tsv").open("ab") as stream:
            stream.write(b"partial")
    elif case == "new_file":
        refresh = roads.refresh
        def changed(*a):
            st = refresh(*a)
            m.log_stall(49.,50.,0.,"new")
            return st
        monkeypatch.setattr(roads,"refresh",changed)
    elif case == "low_ram":
        monkeypatch.setattr(ns, "_free_gb", lambda: 1.)
    elif case == "explicit":
        monkeypatch.setenv("NAVMAP_FULL_BUILD","1")
    elif case == "open_look":
        m._snap["attached"]["observations"] = (None,None)
    elif case == "prefetch":
        m._snap["street_leg"] = True
    elif case == "other":
        m._snap["street_order"] = "go"
    elif case == "foreign_append":
        m.log_cover([(39., 50.)], "exec:another:1")
    elif case == "drop":
        path = city[3]/"stepdown.tsv"
        path.write_bytes(path.read_bytes().replace(b"exec:step:1\tstep", b"exec:step:1\tdrop"))
    elif case == "extra_step":
        m.log_stepdown(45.,50.,45.13,50.,149,0.,"exec:step:1")
    calls = []
    monkeypatch.setattr(ns, "_try_incremental_build", lambda *a,**kw: calls.append(kw["mid"]) or {"fallback":1})
    roads.ensure_after_step(*args)
    assert calls == [True] and not ns.attached(m) and "step_refresh" not in m._snap
