"""Fast iteration is read-only and cannot move a wall, add an edge or alter a tie-break."""
import array
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from navroute_rows import ScanRows, install


class Mapped:
    def __init__(self):
        self._ip = [0, 4, 4, 5, 7]
        self._nb = array.array("i", [2, 1, 2, 1, 0, 3, 2])
        self._w = array.array("d", [1.0, 0.0, 3.0, 7.1, 0.9, 2.2, 3.5])
        self._rows = [None, None, [(0, 0.9)], None]

    def __getitem__(self, index):
        if index < 0:
            index += 4
        s, e = self._ip[index], self._ip[index + 1]
        return list(zip(self._nb[s:e], self._w[s:e]))

    def __len__(self):
        return 170000


class Updated:
    def __init__(self):
        self.base = Mapped()
        self.changed = {0: [(1, 4.6)], 1: [], 3: [(2, 0.7)], 4: [(0, 1.0)]}
        self.base_length = 3
        self.length = 5

    def __getitem__(self, index):
        if index == 2:
            return self.base[2]
        return self.changed[index]

    def __len__(self):
        return self.length


class Map:
    def __init__(self, rows):
        self.gadj = rows
        self.before = self
        self.extra = 5

    def _fp_search(self, p, g, came, goals, explore):
        assert self.extra == 5
        return list(self.gadj[0]), self is self.before

    def ensure(self):
        return None

    def _fp_reach_subset(self, start, nodes):
        return set(nodes) & {0, 1, 2}

    def reachable_nodes(self, start):
        return frozenset((0, 1, 2))


def test_all_edges_including_zero_weights_and_memo():
    base = Mapped()
    rows = ScanRows(base, base)
    for i in (0, 1, 2, 3, -1, 0):
        assert list(rows[i]) == base[i]
    assert rows[2] is base._rows[2]
    assert base._rows[0] is None


def test_incremental_rows_not_skipped():
    updated = Updated()
    fast = ScanRows(updated, updated.base)
    for i in range(5):
        assert list(fast[i]) == updated[i]


@pytest.mark.parametrize("cls", (Mapped, Updated))
def test_search_delegation(cls):
    rows = cls()
    m = Map(rows)
    install(m, Mapped, Updated)
    assert m._fp_search(None, {}, {}, {}, False) == (rows[0], False)
    assert m._fp_search(None, {}, {}, {}, True) == (rows[0], True)
    assert m.gadj is rows
    assert m._fp_reach_subset("start", iter([3, 2, 1, 1])) == {2, 1}
    assert m._fp_reach_subset("start", []) == set()


def test_incompatible_numeric_type_uses_normal_search():
    rows = Mapped()
    rows._w = array.array("f", rows._w)
    m = Map(rows)
    install(m, Mapped, Updated)
    assert m._fp_search(None, {}, {}, {}, False) == (rows[0], True)


def test_subclasses_can_have_other_unmapped_edges():
    class GroundOnly(Mapped):
        def __getitem__(self, key):
            return [(2, 6.5)]

    m = Map(GroundOnly())
    install(m, Mapped, Updated)
    assert m._fp_search(None, {}, {}, {}, False) == ([(2, 6.5)], True)
