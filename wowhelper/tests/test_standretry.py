from types import SimpleNamespace
import pytest
import navstandretry


@pytest.mark.parametrize("case",["yes","same","notspot","generated","unknown_start","hazard","budget",
                                  "wrong","moved","leg","end","batch","legacy","near"])
def test_reject_specific_stand_only(case):
    opts=[dict(why="proven standing spot (executor)",goal=g)
          for g in ((48.0876,84.7104),(48.1524,84.5812))]
    origin=(51.3372,86.8144)
    d=SimpleNamespace(leg_no=0,pos=origin,menu_handoff=True,cfg={"talk_no_look":True},
                      ex=SimpleNamespace(keep_npc="270581"),budget_left=lambda b:b)
    st="failed"
    info="unreached: level_unknown_goal: 21 stretches"
    if case=="same": opts[1]["goal"]=opts[0]["goal"]
    if case=="notspot": opts[0]["why"]="listed"
    if case=="generated": opts[1]["why"]="sight"
    if case=="unknown_start": info="unreached: level_unknown: levels zone"
    if case=="hazard": info="unreached: obstacle_field: new"
    if case=="wrong": d.ex.keep_npc="1"
    if case=="moved": d.pos=(51.3,86.8)
    if case=="leg": d.leg_no=1
    if case=="end": opts.pop()
    if case=="batch": d.menu_handoff=False
    if case=="legacy": d.cfg["talk_no_look"]=False
    if case=="near": st="near"
    assert navstandretry.next_proven(d,270581,opts,0,(0,origin),st,info,case=="budget")== (case=="yes")
