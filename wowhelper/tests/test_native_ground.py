"""Floor queries after fallback to the native build cache at menu departure."""
import pytest

import navsnap_floor as floor
from test_snapshot_stand_pieces import chain


def native(tmp_path, gap=False):
    m = chain(tmp_path, gap)
    m.gadj = m.gadj_all = [list(row) for row in m.gadj_all]
    return m


def test_cold_dense_group_uses_validated_paths(tmp_path, monkeypatch):
    m = native(tmp_path)
    nodes = list(range(65)) + [3]
    expected = type(m).level_pieces(m, nodes)
    def unexpected(*args):
        pytest.fail("repeated the full reference search despite a sufficient ground path")
    monkeypatch.setattr(m, "graph_dist_from", unexpected)
    assert m.level_pieces(iter(nodes)) == expected


def test_removed_native_edge_invalidates_cached_floor_proof(tmp_path):
    m = native(tmp_path)
    nodes = list(range(65))
    assert m.level_pieces(nodes) == [nodes]
    assert "local_ground" in m._snap
    # Both row lengths and list identities stay the same. The bridge is gone.
    m.gadj_all[31][-1] = (30, 1.)
    m.gadj_all[32][0] = (33, 1.)
    m.__dict__.pop("_lad_memo", None)
    expected = type(m).level_pieces(m, nodes)
    assert len(expected) == 2 and m.level_pieces(nodes) == expected


def test_native_ambiguity_and_closed_ground_reason_match_reference(tmp_path, monkeypatch):
    m = native(tmp_path, gap=True)
    x, y = m.to_pct(0., .5)
    monkeypatch.setattr(m, "in_nostep", lambda *_: {"reason": "closed cellar"})
    expected = type(m)._level_check(m, x, y, 10.)
    assert expected["ambiguous"] and expected["far"] and expected["nostep"] == "closed cellar"
    assert m._level_check(x, y, 10.) == expected


def test_native_rows_keep_direction_and_empty_rows(tmp_path):
    m = native(tmp_path)
    m.gadj_all[21] = []
    neighbors = floor.destinations(m.gadj_all)
    assert neighbors(21) == []
    assert 21 in neighbors(20)
    assert floor.destinations([]) is None
