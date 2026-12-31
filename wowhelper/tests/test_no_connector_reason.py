"""Off-graph replay when no safe connector was even dispatched."""
from pathlib import Path
import sys
import pytest

APP=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(APP))
import navmenu as menu

OLD="off_graph: connector legs failed (0 tried)"
NEW="off_graph: no safe connection"


def rejected(why):
    return "; ".join("alt 1 stand %d: %s"%(i,why) for i in (1,2,3))


@pytest.mark.parametrize("why",[OLD,NEW])
@pytest.mark.parametrize("action,verdict",[("visit","failed"),("go","go_failed"),("visit","revisit_failed")])
def test_no_connector_summary_and_details(why,action,verdict):
    raw=why if action=="go" else rejected(why)
    if verdict=="revisit_failed":
        raw="this pass ended failed ("+raw+")"
    assert menu.plain_reason(verdict,raw=raw)=="no_link"
    m=menu.Menu.__new__(menu.Menu)
    m.T=menu.UiText(str(APP/"data/npcmenu/ui_text.tsv"))
    m.paths=menu.Paths(str(APP))
    row=dict(action=action,verdict=verdict,reason=raw[:200])
    assert m.row_key(row)=="no_link"
    assert m.row_short(row)==m.T("short_no_link")!=m.T("short_noroute")
    assert len(m.plain_head("no_link",raw))==2
    assert not m.T.missing


@pytest.mark.parametrize("why",[OLD,NEW])
def test_actual_visit_parser_keeps_failure(why):
    line="2026-12-12 17:54:46 target 1311 -> failed "+rejected(why)+"\n"
    result=menu.find_target_result(line,"1311")
    assert result["verdict"]=="failed"
    assert menu.plain_reason(result["verdict"],raw=result["reason"])=="no_link"


@pytest.mark.parametrize("other",["nowindow","off_graph: connector legs failed (1 tried)",
    "stepsout off at 6.1 yd","walk:stall","no path","water"])
@pytest.mark.parametrize("order",[True,False])
def test_mixed_failures_do_not_claim_only_an_unavailable_connection(other,order):
    a,b=(other,NEW) if order else (NEW,other)
    assert menu.plain_reason("failed",raw="alt 1 stand 1: "+a+"; alt 1 stand 2: "+b)!="no_link"


@pytest.mark.parametrize("v,w", [("visited",""),("arrived",""),("hard_stop","off_graph_start"),
    ("hard_stop","portal_lost"),("hard_stop","noportal")])
def test_no_override_for_arrivals_and_safety_stops(v,w):
    assert menu.plain_reason(v,w,NEW)!="no_link"
