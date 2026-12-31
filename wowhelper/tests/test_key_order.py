from types import SimpleNamespace

import pytest
from navstandretry import key_order


@pytest.mark.parametrize("case",["ok","npc","keep","memory","levels","unproven","area","floor","ambiguous",
                                  "click","failed","same","nopoints"])
def test_existing_floor_and_key_evidence_only(case):
    first=(48.0876,84.7104)
    second=(48.1524,84.5812)
    third=(48.1076,84.7176)
    opts=[dict(goal=g,why="proven standing spot (executor)",snap=1.5) for g in [first,second,third]]
    if case=="unproven": opts[-1]["why"]="estimated"
    events=[]
    def bearing(nid,g,r,one_press_only):
        assert r==0.03 and one_press_only and nid=="270581"
        if (g==first and case=="same") or (g==third and case!="failed"):
            return {"one_press":case!="click"}
    m=SimpleNamespace(in_levels=lambda *g:case!="area",to_yd=lambda *g:g,
                      level_proof_lines=lambda *g: [] if case=="floor" or (g==first and case!="same") else ["proof"],
                      level_goal=lambda *a,**kw: (None if case=="ambiguous" else [] if case=="nopoints" else [(0.,12)],""))
    d=SimpleNamespace(m=m,ex=SimpleNamespace(keep_npc="1" if case=="keep" else "270581"),log=events.append,
                      learned_bearing=bearing,cfg={"spot_bearing_memory":case!="memory","level_goal_proof_line":case!="levels"})
    result=key_order(d,opts,"100" if case=="npc" else "270581","test")
    assert [o["goal"] for o in opts]==[first,second,third]
    assert [o["goal"] for o in result]==([third,first,second] if case=="ok" else [first,second,third])
    assert len(events)==int(case=="ok")
