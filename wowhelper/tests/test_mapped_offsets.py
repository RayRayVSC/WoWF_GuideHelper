"""Offset columns in immutable route snapshots should stay on disk when a walk starts."""
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navsnap


def views(offsets):
    ids = np.array([1, 0, 2], dtype="i4")
    weights = np.array([0.5, 2.0, 3.0])
    kinds = np.array([0, 1, 0], dtype="u1")
    travel = navsnap.AdjView(offsets, ids, weights)
    reverse = navsnap.RevView(offsets, ids)
    edge = navsnap.KindView(offsets, ids, kinds, ["ground", "jump"], ids, ids, kinds)
    return travel, reverse, edge


@pytest.mark.parametrize("source", ["numpy", "memoryview"])
def test_readonly_snapshot_keeps_all_three_numeric_offset_columns(tmp_path, source):
    path = tmp_path / "offsets.npy"
    np.save(path, np.array([0, 1, 3, 3], dtype="i8"))
    mapped = np.load(path, mmap_mode="r")
    vector = mapped if source == "numpy" else memoryview(mapped)
    travel, reverse, edge = views(vector)
    for offsets in (travel._ip, reverse._ip, edge._off):
        assert isinstance(offsets, memoryview) and offsets.readonly
        assert np.shares_memory(mapped, np.asarray(offsets))
    assert travel[0] == [(1, 0.5)] and travel[1] == [(0, 2.0), (2, 3.0)] and travel[-1] == []
    assert reverse[1] == [0, 2] and edge.get((1, 0)) == "jump"
    assert travel.reach(0) == frozenset((0, 1, 2))


def test_writable_constructor_input_remains_independent():
    offsets = np.array([0, 1, 3, 3], dtype="i8")
    travel, reverse, edge = views(offsets)
    offsets[1] = 0
    assert travel[0] == [(1, 0.5)] and reverse[0] == [1] and edge[0, 1] == "ground"


def test_offset_adapter_without_buffer_can_still_construct_views():
    class Offsets:
        def tolist(self):
            return [0, 1, 3, 3]
    travel, reverse, edge = views(Offsets())
    assert travel[0] == [(1, 0.5)] and reverse[0] == [1] and edge[0, 1] == "ground"


def test_non_native_endian_legacy_offsets(tmp_path):
    path = tmp_path / "opposite.npy"
    dtype = ">i8" if sys.byteorder == "little" else "<i8"
    np.save(path, np.array([0, 1, 3, 3], dtype=dtype))
    travel, reverse, edge = views(np.load(path, mmap_mode="r"))
    assert travel[0] == [(1, 0.5)] and reverse[1] == [0, 2] and edge[1, 0] == "jump"


@pytest.mark.parametrize("start", [0, 1, 5, 11])
def test_wide_frontier_limits_transient_edge_arrays(monkeypatch, start):
    # Row 0 spans several batches. Other frontiers have empty rows, overlapping targets, and gaps in the CSR.
    dests = [[1, 3, 5, 7] * 9, list(range(1, 9)) * 3, [], [9, 0, 5, 9], [],
             [5, 2, 0, 4], [], [7, 10, 1], [], [], [], []]
    view = navsnap.AdjView(*navsnap.csr_of([[(j, 1.0) for j in row] for row in dests], len(dests)))
    visited, todo = {start}, [start]
    while todo:
        for node in dests[todo.pop()]:
            if node not in visited:
                visited.add(node)
                todo.append(node)
    cap = 7
    monkeypatch.setattr(navsnap, "REACH_BATCH_EDGES", cap, raising=False)
    native = np.unique
    def bounded(values, *args, **kwargs):
        assert values.size <= cap, "search assembled an entire wide frontier into a temporary array"
        return native(values, *args, **kwargs)
    monkeypatch.setattr(np, "unique", bounded)
    assert view.reach(start) == frozenset(visited)
    assert view.made == 0


@pytest.mark.parametrize("cap", [1, 7, 32])
def test_frontier_chunks_preserve_destinations_and_row_order(monkeypatch, cap):
    monkeypatch.setattr(navsnap, "REACH_BATCH_EDGES", cap)
    rng = np.random.default_rng(312)
    lengths = rng.integers(0, 26, 45)
    lengths[::3] = 0
    ip = np.r_[0, lengths.cumsum()]
    ids = rng.integers(0, len(lengths), int(ip[-1]), dtype="i4")
    frontiers = [np.array([0]), np.array([1]), np.arange(12), np.arange(0, 45, 3)]
    frontiers.extend(rng.integers(0, 45, int(rng.integers(1, 56))) for _ in range(30))
    for frontier in frontiers:
        expected = [int(node) for row in frontier for node in ids[ip[row]:ip[row + 1]]]
        blocks = list(navsnap._frontier_destinations(ip, ids, frontier))
        assert all(0 < len(block) <= cap for block in blocks)
        assert [int(node) for block in blocks for node in block] == expected
