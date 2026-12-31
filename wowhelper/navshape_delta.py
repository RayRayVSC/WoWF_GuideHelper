"""Bound the exact-cell effects of new, ordinary manual hazard circles, in yards."""
import math
import hashlib
import json
from collections.abc import MutableMapping
from copy import copy
from itertools import chain


def added_hazard_cells(m, old, new):
    # A new floor, field, water boundary, or moved/removed shape has additional
    # dependants. Keep the full graph rebuild for those changes.
    if not isinstance(old, list) or new[:len(old)] != old or len(new) <= len(old):
        return None
    cells = set()
    budget = 4096
    for s in new[len(old):]:
        if s.get("cat") != "hazard" or s.get("kind") != "circle" or s.get("nogo_kind") != "circle":
            return None
        x, y = m.to_yd(s["x"], s["y"])
        r = s["r"]
        if r < 0 or not all(math.isfinite(v) for v in (r, x-r, x+r, y-r, y+r)):
            return None
        # Include even tangent cells: nodes/edge samples can be in an older
        # exact cell whose centre retains the same classification after the edit.
        x0, x1 = math.floor(x-r)-1, math.floor(x+r)+1
        y0, y1 = math.floor(y-r)-1, math.floor(y+r)+1
        budget -= (x1-x0+1)*(y1-y0+1)
        if budget < 0:
            return None
        cells.update((i, j) for i in range(x0, x1+1) for j in range(y0, y1+1))
    return cells


def mapped_hazard_cells(m, old, new):
    from navsnap_delta import ChangedKinds, ChangedRows
    if type(m._gr["U"]) is not ChangedRows or not isinstance(m.gekind, (ChangedKinds, RowOrderedKinds)):
        return None
    return added_hazard_cells(m, old, new)


def shape_key(shapes):
    raw = json.dumps(shapes, sort_keys=True, separators=(",", ":")).encode("ascii")
    return [len(shapes), hashlib.sha256(raw).hexdigest()]


def expected(m, meta):
    """Check a manual edit for the confirmation page without opening the builder."""
    try:
        count, digest = meta["manual_hazard_base"]
        if type(count) is not int or count < 0 or not isinstance(digest, str):
            return False
        shapes = m.read_nogo(limit=65536)
        old = shapes[:count]
        return shape_key(old) == [count, digest] and added_hazard_cells(m, old, shapes) is not None
    except (KeyError, OSError, TypeError, UnicodeError, ValueError):
        return False


class RowOrderedKinds(MutableMapping):
    """Order a mapped graph like a scratch build without copying its edge dictionary."""
    def __init__(self, values, rows, appended_portals):
        self.values_map = values.values_map if isinstance(values, RowOrderedKinds) else values
        # ChangedRows replaces entire rows during the next build. The immutable
        # backing arrays are shared; only the sparse row index must be frozen.
        self.rows = copy(rows)
        self.rows.changed = rows.changed.copy()
        self.portals = tuple(appended_portals)
        self.removed = set()
        self.tail = {}

    def __iter__(self):
        for i, row in enumerate(self.rows):
            for j in dict.fromkeys(j for j, _ in row or ()):
                key = i, j
                if key not in self.removed:
                    yield key
        for key in self.portals:
            if key not in self.removed:
                yield key
        yield from self.tail

    def __len__(self):
        return len(self.values_map)

    def __getitem__(self, key):
        return self.values_map[key]

    def __setitem__(self, key, value):
        if key not in self.values_map:
            self.tail[key] = None
        self.values_map[key] = value

    def __delitem__(self, key):
        del self.values_map[key]
        if key in self.tail:
            del self.tail[key]
        else:
            self.removed.add(key)

    def kind_table(self, n):
        """Reuse the sorted type index; rebuild only its insertion-order columns."""
        import numpy as np
        import navsnap

        table = navsnap.kinds_of(self.values_map, n)
        size = len(self)
        for name in ("src", "dst", "kind"):
            del table[name]
        src = np.empty(size, dtype=np.int32)
        dst = np.empty(size, dtype=np.int32)
        kind = np.empty(size, dtype=np.uint8)
        off = table["off"]
        targets = table["dst_sorted"]
        types = table["kind_sorted"]
        excluded = {}
        for i, j in self.removed:
            excluded.setdefault(i, set()).add(j)
        base_targets = getattr(self.rows.base, "_destinations", None)
        pos = 0
        for i in range(len(self.rows)):
            if base_targets is not None and i < self.rows.base_length and i not in self.rows.changed:
                row = base_targets(i).tolist()
            else:
                row = (j for j, _ in self.rows[i] or ())
            # U is assembled in travel order. Parallel edges have one type entry,
            # in the position of their first occurrence, as in Python's dict.
            ordered = dict.fromkeys(row)
            for j in excluded.get(i, ()):
                ordered.pop(j, None)
            if not ordered:
                continue
            keys = np.fromiter(ordered, dtype=np.int64, count=len(ordered))
            left, right = off[i:i+2]
            slots = np.searchsorted(targets[left:right], keys) + left
            if np.any(slots >= right) or not np.array_equal(targets[slots], keys):
                raise ValueError("ground key absent from edge type index")
            span = slice(pos, pos + len(keys))
            src[span], dst[span], kind[span] = i, keys, types[slots]
            pos += len(keys)
        codes = {value: i for i, value in enumerate(table["names"])}
        for i, j in chain((key for key in self.portals if key not in self.removed), self.tail):
            src[pos], dst[pos], kind[pos] = i, j, codes[self.values_map[i, j]]
            pos += 1
        if pos != size:
            raise ValueError("inconsistent row-ordered edge type count")
        table.update(src=src, dst=dst, kind=kind)
        return table
