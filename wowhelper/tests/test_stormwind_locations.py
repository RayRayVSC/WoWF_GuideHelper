"""Stormwind location hints are for browsing; the original source still gates travel."""
from pathlib import Path
import sys

import pytest

WH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WH))
import navmenu
import navmenu_test
import npcmenu_build

TRADE = {"8118", "14991", "15102", "15103"}
SOD = {"213077", "233335"}


@pytest.fixture
def menu():
    result, _, _ = navmenu_test.make_menu(navmenu.Paths(str(WH)), [])
    result._walk_ids = lambda: {}
    return result


def test_district_selection_and_detail_match(menu):
    frames = []
    groups = {}

    def choose(head, items, **options):
        frames.append(items)
        labels = [line.split()[0] for line in items]
        for key in ("trade", "sod"):
            label = menu.d.district_label(1453, key)
            if label not in groups:
                return "pick", labels.index(label)
        return ("back",)

    menu.choose = choose
    menu.npc_list = lambda city, path, members: groups.update({path[-1]: {n.npc_id for n in members}})
    menu.district_menu(1453)
    assert menu.d.district_label(1453, "nopos") not in "\n".join(frames[0])
    assert TRADE <= groups[menu.d.district_label(1453, "trade")]
    assert SOD == groups[menu.d.district_label(1453, "sod")]
    for npc in menu.d.city_npcs(1453):
        if npc.npc_id not in TRADE | SOD:
            continue
        detail = menu.detail_lines(npc, [])
        assert npc.note and npc.note in detail[1] and npc.note in menu.tag_text(npc)
        assert npc.src == "ft_fit" and not menu.mesh_only(npc)
        assert any(menu.T("warn_unverified_pos") in line for line in detail)
        if npc.npc_id in ("14991", "15102", "15103"):
            assert navmenu.HAND_ROUTE_ACTION in menu.way_actions(npc)
        else:
            assert menu.status(npc, {})[0] == "status_shut"


def test_hints_do_not_rewrite_coordinates_or_affect_other_rows(menu):
    city = menu.d
    rows = city.city_npcs(1453)
    before = [(n.district, n.note) for n in rows]
    city._load_districts(1453)
    assert before == [(n.district, n.note) for n in rows]
    assert {n.npc_id for n in rows if n.district != n.row["district"]} == TRADE | SOD
    for n in rows:
        if n.npc_id in TRADE | SOD:
            assert (n.x, n.y) == (float(n.row["x"]), float(n.row["y"]))
    for pt in [(61.67, 72.77), (61.58, 72.93), (62.4, 70.1), (62.4, 70.3)]:
        assert city.district_at(1453, *pt) == "trade"
    assert city.district_at(1453, 99, 99) == ""


def test_new_questie_locations_outrank_old_estimates(menu):
    city = menu.d
    table = WH / "data" / "npcmenu"
    districts = npcmenu_build.Districts(city.district_rows[1453],
                                        navmenu.read_tsv(str(table / "district_overrides_1453.tsv")))
    assert districts.assign(1756, [(61, 71)])[0] == "keep"
    assert districts.assign(1, [(99, 99)])[0] == "unassigned"
    for npc_id in TRADE | SOD:
        assert districts.assign(int(npc_id), [(48.8, 86.7)])[0] == "mage"
    # Simulate a newer table with a real spawn and another unreviewed estimate.
    future = navmenu.Npc(dict(map_id="1453", npc_id="15103", district="mage", src="questie",
                              district_note="border", x="48.8", y="86.7"))
    other = navmenu.Npc(dict(map_id="1453", npc_id="999999", district="nopos", src="ft_fit",
                             district_note="unverified", x="61.8", y="72.9"))
    city.npcs[1453] = [future, other]
    city._load_districts(1453)
    assert (future.district, future.note) == ("mage", "border")
    assert (other.district, other.note) == ("nopos", "unverified")
