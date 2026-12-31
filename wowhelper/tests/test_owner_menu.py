"""Offline: real menu, no real launch, no writes to the character or map."""
from pathlib import Path
from types import SimpleNamespace as Box
import os
import pytest
import navmenu as nm
import navrisk

HERE = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def snapshot():
    p = nm.Paths()
    assert Path(p.wowhelper).resolve() == HERE
    ui = nm.UiText(os.path.join(p.data,"ui_text.tsv"))
    data = nm.MenuData(p.data,p.nav,ui)
    return p,ui,data,{n.npc_id:n for n in data.npcs[1453]}


def sample(snapshot, tokens, line=False):
    p,ui,d,_ = snapshot
    out,now = [],[100.]
    def delay(t):
        now[0] += t
    m=nm.Menu(d,ui,nm.ScriptedKeys(tokens,line_mode=line),paths=p,
              out=out.append, proc_lister=lambda:[], clock=lambda:now[0], sleep=delay)
    m.live=True
    return m,out


@pytest.mark.parametrize("nid", sorted(navrisk.THRONE))
def test_all_throne_destinations(snapshot,nid):
    n=snapshot[-1][nid]
    m,out=sample(snapshot,["ENTER","y"])
    assert not m.refusal(n,"visit")
    assert nm.open_class(m.d,n,m.d.reach(n)[0])=="open"
    for action in (None,"hand","mesh","go","visit","seek"):
        assert m.warnings(n,action).count(m.T("warn_throne_room"))==1
    assert m._confirm_destination(n,True)
    assert m._t_confirm==m._owner_key_t==101.0
    assert not m.keys.tokens
    assert "1/2" in "".join(out) and "2/2" in "".join(out)


@pytest.mark.parametrize("line,inputs,expected", [
    (False,["ENTER","ENTER"],False),(False,["ENTER","LEFT"],False),
    (False,["y","y"],False),(False,["RIGHT","y"],False),
    (False,["ENTER","Y"],True),(False,["ENTER","n"],False),
    (False,["ENTER","ESC"],False),(True,["","y"],True),
    (True,["",""],False),(True,["y","y"],False),(True,["","yes"],False)])
def test_two_distinct_answers(snapshot,line,inputs,expected):
    m,_=sample(snapshot,inputs,line)
    assert m._confirm_destination(snapshot[-1]["1748"]) is expected


def test_unattended_or_held_key_cannot_authorize(snapshot):
    m,_=sample(snapshot,["ENTER","n"])
    n=snapshot[-1]["1748"]
    m.keys.push(["ENTER","y"])
    assert not m._confirm_destination(n)
    assert m.keys.drained==2
    m.keys=nm.NullKeys()
    assert not m._confirm_destination(n,True)
    m.keys=nm.ScriptedKeys(["ENTER","y"])
    m.keys.drain=lambda:1
    assert not m._confirm_destination(n)
    assert m.keys.tokens==["ENTER","y"]


def test_no_consent_on_ctrl_c(snapshot):
    m,_=sample(snapshot,["ENTER","CTRL_C"])
    with pytest.raises(nm.QuitMenu):
        m._confirm_destination(snapshot[-1]["1749"])


def test_no_implicit_walk_on_retry_or_mistyped_second_key(snapshot,monkeypatch):
    m,out=sample(snapshot,["ENTER","ENTER","ENTER","y"])
    m.live=False
    calls=[]
    monkeypatch.setattr(m,"run_dry",lambda n,*args,**kw:calls.append(n.npc_id))
    n=snapshot[-1]["1748"]
    m._confirm_once(n,"visit",confirmed=True)
    assert calls==[]
    m._confirm_once(n,"visit",confirmed=True)
    assert calls==["1748"]
    text="".join(out)
    assert text.index(m.T("warn_throne_room")) < text.index("1/2") < text.index("2/2")


def test_no_leak_to_other_places(snapshot,monkeypatch):
    m,_=sample(snapshot,["ENTER","ENTER"])
    assert not navrisk.throne(Box(map_id=1455,npc_id="15351"))
    assert m._confirm_destination(snapshot[-1]["352"])
    assert m.keys.tokens==["ENTER"]
    # (2026-12-23) an event NPC, closed here whatever targets.tsv says today: it has him open while his event runs
    rows=dict(m.d.targets.get(1453) or {})
    rows["16075"]={"npc_id":"16075","state":"event"}
    monkeypatch.setitem(m.d.targets,1453,rows)
    assert m.refusal(snapshot[-1]["16075"],"visit")
    assert "1747" not in snapshot[-1]
    assert not m._event_risk(snapshot[-1]["4961"])
    m._named_start={"kind":"avoid"}
    assert m._event_risk(snapshot[-1]["4961"])


def test_campaign_ids_never_include_throne_unattended():
    ids=set(navrisk.THRONE)|{"352","1439"}
    rows=[dict(npc_id=x) for x in ids]
    assert navrisk.batch_selection(1453,rows,None,False)=={"352","1439"}
    assert navrisk.batch_selection(1453,rows,{"7410"},False)==set()
    assert navrisk.batch_selection(1453,rows,{"7410"},True)=={"7410"}
    assert navrisk.batch_selection(1455,rows,ids,False)==ids


@pytest.mark.parametrize("script",[True,False])
@pytest.mark.parametrize("lines",[True,False])
def test_interrupt_without_stdin(snapshot,tmp_path,script,lines):
    m,out=sample(snapshot,[],line=lines)
    m.paths=Box(nav=str(tmp_path),logs=str(tmp_path))
    m._plain_on=True
    m.keys.read_line=m.keys.get=m.keys.drain=lambda *a: pytest.fail("no stdin at Ctrl+C")
    m._walk_output=Box(visible=lambda *a:pytest.fail("no prompt on stopped console"))
    flag=tmp_path/"nav_stop.flag"
    marker=tmp_path/"private.flag"
    proc=Box(_navmenu_cancel_file=str(marker))
    st={"abort":False,"script":{"names":["route"]} if script else None}
    m._watch_interrupt(proc,"",str(flag),st)
    assert st["abort"] and flag.exists() and marker.exists()
    assert (tmp_path/"STOP").exists()==script
    assert m._owner_stopped
    raw=flag.read_bytes()
    m._watch_interrupt(proc,"",str(flag),st)
    assert flag.read_bytes()==raw and not m.T.has("abort_question")


def test_official_entry_interrupt_during_loading(snapshot,tmp_path):
    import navmenu_report as r
    _,ui,d,_=snapshot
    timer=[0.]
    log=tmp_path/"order.txt"
    log.write_text("start 2026-12-22 19:00:00 navdrive visit 1748\n",encoding="ascii")
    def delay(t):
        timer[0]+=t
        if timer[0]==t:
            raise KeyboardInterrupt()
        assert timer[0]<3.0
    m=r.ReportingMenu(d,ui,nm.ScriptedKeys([]),out=lambda _:None,
                      paths=Box(logs=str(tmp_path),wowhelper=str(tmp_path)),
                      live=True,proc_lister=lambda:[],clock=lambda:timer[0],sleep=delay)
    m._plain_on=True
    proc=Box(_navmenu_cancel_file=str(tmp_path/"order.flag"))
    def poll():
        if timer[0]:
            assert (tmp_path/"nav_stop.flag").exists() and (tmp_path/"order.flag").exists()
            return 130
    proc.poll=poll
    assert m.watch(proc,str(log),0.)==(130,True)
    assert timer[0]<=.5
    assert not (tmp_path/"order.flag").exists() and not (tmp_path/"nav_stop.flag").exists()


@pytest.mark.parametrize("kind",["mesh_round","seek_round","hand_round"])
def test_no_interactive_risk_selection_in_rounds(snapshot,kind,monkeypatch):
    p,ui,d,_=snapshot
    for name in ("mesh_missing","seek_missing"):    # also in a copy of the project without the 3D map
        monkeypatch.setattr(d,name,lambda:[])
    lines=[]
    fn=getattr(nm,kind)
    fn(p,d,ui,ids_text="1748,7410",live=False,out=lines.append)
    assert all("would walk" not in s for s in lines)
    if kind!="hand_round":
        assert sum("two interactive confirmations required" in s for s in lines)==2
