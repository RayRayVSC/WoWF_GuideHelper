"""A slide can raise travel costs, but must never clear an obstacle or open a failed edge."""
import shutil
import pytest
from .test_street_view import navmap, ns, roads


def contacts(m, x, y, count):
    navmap.append_tsv(m.path("contacts.tsv"),["t","x","y","src"],
                      [[str(100+i),str(x+i*.002),str(y),"exec:contact%d:1"%i] for i in range(count)])


@pytest.fixture
def published(tmp_path, monkeypatch):
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT","1")
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF","1")
    monkeypatch.setattr(ns, "_free_gb", lambda: 36.)
    monkeypatch.setattr(ns, "rivals", lambda *a,**kw: [])
    def make(root=tmp_path):
        m=navmap.NavMap(1453,mapdir=str(root),scale=(20.,10.))
        m.build_cache_autosave=False
        return m
    m=make()
    for tag,y in enumerate([50.,50.12]):
        m.log_walked("exec:old:%d"%tag, [(1000+i*.1,31+i/20,y,"0x20007") for i in range(480)])
    m.log_stepdown(39.,50.,39.1,50.,220,0.,"old")
    m.log_mmwater([(10.,10.,7.)],"old")
    m.log_jump(35.,50.,0.,"ok","old")
    contacts(m,33.1,50.05,1)
    navmap.write_tsv(m.path("nogo.tsv"),["kind","coords","reason"],
                     [["levels","48 50 5","tower"],["circle","78 65 4","danger"]])
    m=make()
    keys, attrs = set(vars(m)),ns.pre_attrs(m)
    m.build()
    m.save_build_cache()
    ns.write_snapshot(m,keys,attrs,ns.cache_stat(m))
    v=make()
    v.log_walked("exec:new",[(8000+i*.1,31+i/20,50.,"0x20007") for i in range(320)])
    v.log_stepdown(38.95,50.,39.15,50.,170,0.,"added")
    ns.enable(v,print,str(tmp_path))
    v._snap["street_order"]="visit"
    return v,m,make,tmp_path


@pytest.mark.parametrize("x,count", [(39.05,1),(39.05,5),(33.1,3),(34.41,4)])
def test_same_weights_as_rebuilt_streets(published,x,count):
    v,original,make,root=published
    contacts(v,x,50.15,count)
    dest=root/"oracle"
    dest.mkdir()
    for p in root.glob("*.tsv"):
        shutil.copy2(p,dest/p.name)
    with (dest/"walked.tsv").open("r+b") as stream:
        stream.truncate(original._wcache["offset"])
    ref=make(dest)
    ref.build(full=True)
    assert roads.try_attach(v) is not None
    assert v.build_info["contact_rows"] > 0
    v.gadj._cap=1
    for k in ("contacts","contact_idx","contact_dense_idx","odist","gfailed","gzone","against_unproven_edges"):
        assert getattr(v,k)==getattr(ref,k), k
    assert list(v.gadj_all)==list(ref.gadj_all)
    assert list(v.gadj)==list(ref.gadj)
    assert list(v.gadj)!=list(original.gadj)
    for a,b in [((31.5,50.),(45.,50.)),((45.,50.),(31.5,50.)),((39.,50.),(78.,65.))]:
        p,q=v.plan(a,b),ref.plan(a,b)
        assert (p.ok,p.points,p.reason,p.length)==(q.ok,q.points,q.reason,q.length)
    assert not ns.lock_holder(v) and v.save_build_cache() is None


@pytest.mark.parametrize("case",["level","water","failed","corrupt","portal","no_history","special","stall"])
def test_contact_update_rejects_unknown_change(published,monkeypatch,case):
    v,original,make,root=published
    contacts(v,48.05 if case=="level" else 39.05,50.15,2)
    if case=="water":
        v.log_water([(39.,50.,2.)],"swim","new")
    if case=="failed":
        v.log_jump(39.,50.,0.,"failed","new")
    if case=="stall":
        v.log_stall(39.,50.,0.,"new")
    old=roads._contact_rows
    def intercept(m,prior,extra,rev):
        if case=="no_history":
            prior["contacts"]=m.contacts
        if case=="portal":
            extra["tp"]=[(i,i) for i in range(len(m.gx))]
        if case=="special":
            m.gekind={}
        if case=="corrupt":
            prior["gadj_all"]=[[(j,w+3.) for j,w in row] for row in prior["gadj_all"]]
        return old(m,prior,extra,rev)
    monkeypatch.setattr(roads,"_contact_rows",intercept)
    assert roads.try_attach(v) is None and not ns.attached(v)
