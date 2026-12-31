"""Physical size, distinct road views and compatibility with the dense snapshot layout."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navmap
import navsnap


def graph(tmp, monkeypatch, enabled, alterations=None):
    m = navmap.NavMap(9952, mapdir=str(tmp), scale=(2., 2.))
    m.build_cache_autosave = False
    for k in range(5):
        m.log_walked("exec:test%d" % k, [(i+200*k, 50+i*.4, 50.+k*.08, "0x20007") for i in range(55)])
    keys, attrs = set(vars(m)), navsnap.pre_attrs(m)
    m.build()
    m.save_build_cache()
    if alterations:
        alterations(m)
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1" if enabled else "0")
    meta = navsnap.write_snapshot(m, keys, attrs, navsnap.cache_stat(m), say=lambda t: None)
    return m, Path(navsnap.cache_dir(m))/meta["_name"], meta


def test_shared_file_and_both_distinct_read_views(tmp_path, monkeypatch):
    def change(m):
        # The ground view can have a different ordering, weight, an empty row, and a duplicate edge.
        m.gadj_all[0] = [(len(m.gx)-1, 33.), (1, 2.), (1, 2.)]
        m.gadj_all[2] = []
        m.gadj_all[3] = list(reversed(m.gadj[3])) + [(0, 4.)]
    m, folder, meta = graph(tmp_path, monkeypatch, True, change)
    assert not (folder/"all_nbr.npy").exists() and not (folder/"all_w.npy").exists()
    assert sum(meta["files"][n] for n in meta["files"] if n.startswith("ground_")) < meta["all_entries"]*12
    assert navsnap.verify_all(folder, meta) is None
    for mapped in (False, True):
        state, _, _ = navsnap.load(folder, meta, graph_only=mapped)
        travel, ground = state["gadj"], state["gadj_all"]
        assert list(travel) == m.gadj and list(ground) == m.gadj_all
        assert ground[-1] == m.gadj_all[-1] and ground[1:5] == m.gadj_all[1:5]
        with pytest.raises(IndexError):
            ground[len(ground)]
        found = {0}
        stack = [0]
        while stack:
            for j, _ in m.gadj_all[stack.pop()]:
                if j not in found:
                    stack.append(j)
                    found.add(j)
        assert ground.reach(0) == found
        k = next(i for i in range(4, len(travel)) if m.gadj[i])
        assert ground[k] is ground[k] and ground[k] is not travel[k]
        travel[k].append((k, 9.))
        assert ground[k] == m.gadj_all[k]
        assert [ground._ip[i+1]-ground._ip[i] for i in range(len(ground))] == list(map(len, m.gadj_all))


@pytest.mark.parametrize("case", ["off", "all_different", "signed_zero"])
def test_format_selection_and_signed_zero(tmp_path, monkeypatch, case):
    def change(m):
        if case == "all_different":
            for i, row in enumerate(m.gadj_all):
                row.append((i, 2.))
        if case == "signed_zero":
            m.gadj[0][0] = (1, -0.)
            m.gadj_all[0][0] = (1, 0.)
    m, folder, meta = graph(tmp_path, monkeypatch, case != "off", change)
    shared = case == "signed_zero"
    assert (folder/"all_nbr.npy").is_file() != shared
    assert meta["format"] == (4 if shared else 3)
    state, _, _ = navsnap.load(folder, meta)
    assert list(state["gadj_all"]) == m.gadj_all
    if case == "signed_zero":
        assert state["gadj"][0][0][1].hex() == (-0.).hex()
        assert state["gadj_all"][0][0][1].hex() == (0.).hex()


def test_corrupt_row_index_is_rejected(tmp_path, monkeypatch):
    from struct import pack
    def change(m):
        m.gadj_all[0] = [(len(m.gx)-1, 1.)]
    m, folder, meta = graph(tmp_path, monkeypatch, True, change)
    path = folder/"ground_rows.npy"
    assert path.exists()
    with path.open("r+b") as f:
        f.seek(-4, 2)
        f.write(pack("<i", len(m.gx)))
    with pytest.raises(ValueError):
        navsnap.load(folder, meta)
    meta["crc"][path.name] = navsnap.file_crc(path)
    with pytest.raises(ValueError):
        navsnap.load(folder, meta, graph_only=True)


def test_fresh_reader_can_use_shared_or_legacy_with_switch_off(tmp_path, monkeypatch):
    for enabled in (True, False):
        m, folder, meta = graph(tmp_path/str(enabled), monkeypatch, enabled)
        assert meta["format"] == (4 if enabled else 3)
        monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "0")
        fresh = navmap.NavMap(m.mapid, mapdir=m.dir, scale=(m.sx,m.sy))
        fresh.build_cache_autosave = False
        navsnap.enable(fresh, lambda s: None, m.dir)
        fresh._snap["rival_fn"] = lambda excluded: []
        fresh.build()
        assert navsnap.attached(fresh)
        p, q = fresh.plan((52,50), (68,50), explore=False), m.plan((52,50), (68,50), explore=False)
        assert p.ok and p.points == q.points


def test_identical_graph_uses_only_travel_vectors_with_independent_memos(tmp_path, monkeypatch):
    m, folder, meta = graph(tmp_path, monkeypatch, True)
    assert meta["ground_rows"] == 0
    assert not any(p.name.startswith(("ground_", "all_")) for p in folder.iterdir())
    for graph_only in (True, False):
        state, _, _ = navsnap.load(folder, meta, graph_only=graph_only)
        travel, ground = state["gadj"], state["gadj_all"]
        assert travel._ip is ground._ip and travel._rows is not ground._rows
        assert ground.reach(0) == travel.reach(0)
    meta["ground_entries"] = 1
    with pytest.raises(ValueError):
        navsnap.load(folder, meta)


def test_equal_values_with_wrong_types_are_rejected(tmp_path, monkeypatch):
    def change(m):
        m.gadj[0][0] = (1, 1.)
        m.gadj_all[0][0] = (True, 1)
    with pytest.raises(ValueError):
        graph(tmp_path, monkeypatch, True, change)
