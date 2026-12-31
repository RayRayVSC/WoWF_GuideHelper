"""Restore the incremental builder from a snapshot without expanding its three edge tables."""
import gc
import io
import math
import mmap
import operator
import os
import pickle
import sys
import tempfile
import zlib
from collections.abc import MutableMapping, Sequence
from contextlib import contextmanager, nullcontext


FILENAME = "builder.pkl"
ARRAY_TYPES = {"<i8": "q", "<i4": "i", "<f8": "d", "|u1": "B"}
OBSERVATIONS = frozenset(("walked.tsv", "mmcover.tsv", "mmwater.tsv", "open.tsv", "void.tsv",
                          "jumps.tsv", "stepdown.tsv", "water.tsv", "closed_places.tsv"))
# Contacts are read from scratch on each ordinary incremental build:
# NavMap repopulates contacts, the dense-session index and contact_idx.
# They are not folded prefixes. Keep the full signature and length guards.
LOCAL_INPUTS = OBSERVATIONS | {"nogo.tsv", "contacts.tsv"}
# A matching 0.9 MiB checkpoint in the recorded replay loaded in 0.03 s; rebuilding its changes took 0.22 s.
MATCHED_SMALL_CACHE_BYTES = 1 << 20
# In two successive recordings even a 26 MiB checkpoint yielded its route faster via one ordinary build.
INTERMEDIATE_SMALL_CACHE_BYTES = 32 << 20


class CacheHeaderReader(pickle.Unpickler):
    """The first pickle in the cache is a small dictionary of plain strings, tuples and numbers."""
    def find_class(self, module, name):
        raise pickle.UnpicklingError("cache header contains a class")


def checkpoint_plan(m, old, signature):
    """Return () for an exact match, the intermediate recording boundary for append-only changes, or None."""
    try:
        with open(m.cache_path(), "rb") as data:
            header = CacheHeaderReader(io.BytesIO(data.read(65536))).load()
        if not isinstance(header, dict) or header.get("key") != m._cache_key():
            return None
        middle = header["inputs"]
        if middle == signature:
            return ()
        if not isinstance(middle, tuple) or tuple(row[0] for row in middle) != tuple(row[0] for row in signature):
            return None
        now = {name: (size, stamp) for name, size, stamp in signature}
        if old.keys() != now.keys() or len(now) != len(signature):
            return None
        cuts = {}
        guards = header["guards"]
        folded = {"walked.tsv", "mmwater.tsv", "open.tsv", "void.tsv"}
        if not isinstance(guards, dict) or not guards.keys() <= folded:
            return None
        for name, size, stamp in middle:
            before, at, after = old[name], (size, stamp), now[name]
            if before == at == after:
                continue
            if name not in LOCAL_INPUTS:
                return None
            if any(type(value) is not int or value < 0 for pair in (before, at, after) for value in pair):
                return None
            for first, last in ((before, at), (at, after)):
                if first != last and not (first[0] < last[0] and first[1] <= last[1]):
                    return None
            if name in folded and size and name not in guards:
                return None
            if at != after:
                cuts[name] = at
        sizes = {name: size for name, size, stamp in middle}
        for name, (offset, crc) in guards.items():
            if type(offset) is not int or offset != sizes[name] or type(crc) is not int or not 0 <= crc <= 0xffffffff:
                return None
        return (middle, cuts, guards) if cuts else None
    except (OSError, EOFError, IndexError, KeyError, ValueError, TypeError, OverflowError, pickle.PickleError):
        return None


def _verified_prefix(source_path, shadow_path, boundaries, final_size, stop=None):
    """Read overlapping saved prefixes once. Only changed files need a private copy."""
    if stop is not None:
        stop.check()
    source_path = os.fspath(source_path)
    boundaries = sorted(boundaries, key=lambda pair: pair[0])
    if boundaries and boundaries[-1][0] > final_size:
        raise ValueError("guard beyond intermediate input: " + source_path)
    boundaries.append((final_size, None))
    crc = position = 0
    last = b""
    with open(source_path, "rb") as source, (open(shadow_path, "wb") if shadow_path else nullcontext()) as shadow:
        for end, expected in boundaries:
            while position < end:
                block = source.read(min(end - position, 1 << 20))
                if stop is not None:
                    stop.check()
                if not block:
                    raise ValueError("intermediate input shortened: " + source_path)
                if shadow is not None:
                    shadow.write(block)
                crc = zlib.crc32(block, crc)
                position += len(block)
                last = block[-1:]
            if expected is not None and crc != expected:
                raise ValueError("intermediate input prefix changed: " + source_path)
    if shadow_path and final_size and last != b"\n":
        raise ValueError("intermediate input ended inside a record: " + source_path)


@contextmanager
def checkpoint_inputs(m, plan, snapshot_guards=None):
    """Expose the intermediate byte boundaries to one ordinary build without altering the map or its cache."""
    middle, cuts, guards = plan
    original_path = m.path
    stop = (vars(m).get("_snap") or {}).get("menu_stop")
    boundaries = {}
    for source in (snapshot_guards or {}, guards):
        for name, boundary in source.items():
            boundaries.setdefault(name, []).append(boundary)
    with tempfile.TemporaryDirectory(prefix="navsnap-") as directory:
        paths = {}
        for name in sorted(cuts.keys() | boundaries.keys()):
            checks = boundaries.get(name, [])
            if name in cuts:
                size, stamp = cuts[name]
                path = os.path.join(directory, name)
                _verified_prefix(original_path(name), path, checks, size, stop)
                os.utime(path, ns=(stamp, stamp))
                paths[name] = path
            else:
                _verified_prefix(original_path(name), None, checks, max(offset for offset, _ in checks), stop)
        if stop is not None:
            stop.check()
        overrides = {"path": lambda name: paths[name] if name in paths else original_path(name),
                     "_input_sig": lambda: middle, "build_cache_autosave": False}
        previous = {key: vars(m)[key] for key in overrides if key in vars(m)}
        vars(m).update(overrides)
        try:
            yield
        finally:
            for key in overrides:
                vars(m).pop(key, None)
            vars(m).update(previous)


def map_vector(path, descriptor, count):
    """Map one vector from an optional builder snapshot using its exact writer-recorded NumPy header."""
    import ast
    dtype, header_hex = descriptor
    if sys.byteorder != "little" or dtype not in ARRAY_TYPES or len(header_hex) > 8192:
        raise ValueError("incompatible builder vector")
    header = bytes.fromhex(header_hex)
    version = header[6:8]
    if version not in (b"\x01\x00", b"\x02\x00", b"\x03\x00"):
        raise ValueError("unsupported builder vector header")
    start = 10 if version == b"\x01\x00" else 12
    if int.from_bytes(header[8:start], "little") != len(header)-start:
        raise ValueError("incomplete builder vector header")
    try:
        fields = ast.literal_eval(header[start:].decode("ascii").strip())
    except (SyntaxError, UnicodeError) as exc:
        raise ValueError("invalid builder vector header") from exc
    if fields != {"descr": dtype, "shape": (count,), "fortran_order": False}:
        raise ValueError("builder vector descriptor disagrees with its header")
    with open(path, "rb") as f:
        if not header.startswith(b"\x93NUMPY") or f.read(len(header)) != header:
            raise ValueError("builder vector header mismatch")
        buf = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    values = memoryview(buf)[len(header):].cast(ARRAY_TYPES[dtype])
    if len(values) != count:
        raise ValueError("builder vector size mismatch")
    return values


class ChangedRows(Sequence):
    """List operations used by NavMap._build_graph: replace rows, truncate a suffix and append rows.

    Portal insertion appends to a row replaced in the same build. The unchanged base rows stay read-only.
    """
    def __init__(self, base, overrides=None):
        self.base = base
        self.base_length = self.length = len(base)
        self.changed = dict(overrides or {})

    def __len__(self):
        return self.length

    def index_of(self, key):
        index = operator.index(key)
        if index < 0:
            index += self.length
        if not 0 <= index < self.length:
            raise IndexError(key)
        return index

    def __getitem__(self, key):
        if type(key) is int and 0 <= key < self.length:
            i = key
        elif isinstance(key, slice):
            return [self[i] for i in range(*key.indices(self.length))]
        else:
            i = self.index_of(key)
        if i in self.changed:
            return self.changed[i]
        return self.base[i] if i < self.base_length else None

    def __setitem__(self, key, value):
        self.changed[self.index_of(key)] = value

    def __iter__(self):
        # Stream unchanged rows without filling the random-access memo during a graph scan.
        for i, row in enumerate(self.base):
            if i >= self.base_length:
                break
            yield self.changed.get(i, row)
        for i in range(self.base_length, self.length):
            yield self.changed.get(i)

    def as_csr(self, node_count):
        """Copy contiguous inherited array slices and serialize only the replaced Python rows."""
        import numpy as np
        import navsnap
        ground = self.base
        source = getattr(ground, "_travel", ground)
        base_end = self.base_length
        # Staged base arrays were verified before the learner starts a mapped build.
        native = sorted(self.changed)
        native_rows = [self.changed[k] for k in native]
        ri, rn, rw = navsnap.csr_of(native_rows, len(native), node_count=node_count)
        columns = [(np.asarray(source._ipa), np.asarray(source._nb), np.asarray(source._w)), (ri, rn, rw)]
        replacements = {k: (1, j) for j, k in enumerate(native)}
        if hasattr(ground, "_extra"):
            extra = ground._extra
            columns.append((np.asarray(extra._ipa), np.asarray(extra._nb), np.asarray(extra._w)))
            for k, j in ground._positions.items():
                if k < base_end:
                    replacements.setdefault(k, (2, j))
        if not replacements and base_end == self.length:
            ip, nb, weights = columns[0]
            return ip[:base_end+1], nb[:ip[base_end]], weights[:ip[base_end]]
        if sum(k >= base_end for k in native) != self.length-base_end:
            raise ValueError("new graph row has no data")
        lengths = np.empty(self.length, dtype=np.int64)
        lengths[:base_end] = np.diff(columns[0][0][:base_end+1])
        for k, (seg, j) in replacements.items():
            offsets = columns[seg][0]
            lengths[k] = offsets[j+1]-offsets[j]
        ip = np.zeros(self.length+1, dtype=np.int64)
        np.cumsum(lengths, out=ip[1:])
        nb = np.empty(ip[-1], dtype=np.int32)
        weights = np.empty(ip[-1], dtype=np.float64)
        def copy_rows(dest, seg, lo, hi):
            offsets, ids, values = columns[seg]
            start, end = offsets[lo], offsets[hi]
            output = slice(ip[dest], ip[dest] + end-start)
            nb[output], weights[output] = ids[start:end], values[start:end]
        first = 0
        for k in sorted(replacements):
            if first < k:
                copy_rows(first, 0, first, k)
            seg, j = replacements[k]
            copy_rows(k, seg, j, j+1)
            first = k+1
        if first < self.length:
            copy_rows(first, 0, first, self.length)
        return ip, nb, weights

    def __delitem__(self, key):
        if not isinstance(key, slice) or key.stop is not None or key.step is not None:
            raise TypeError("expected a suffix")
        keep = key.indices(self.length)[0]
        if keep < self.length:
            self.changed = {i: row for i, row in self.changed.items() if i < keep}
        self.base_length = min(keep, self.base_length)
        self.length = keep

    def extend(self, rows):
        for row in rows:
            if row is not None:
                self.changed[self.length] = row
            self.length += 1


class PlanRows(ChangedRows):
    """For stand queries only neighbour IDs matter. The base distances and row tuples can stay on disk."""
    def __init__(self, base, reverse):
        super().__init__(base)
        self.reverse = reverse
        self.neighbours = memoryview(base._nb)

    def reach(self, start):
        seen = bytearray(self.length)
        seen[start] = 1
        stack = [start]
        offsets = self.base._ip
        while stack:
            i = stack.pop()
            if i in self.changed:
                targets = (j for j, _ in self.changed[i])
            else:
                targets = self.neighbours[offsets[i]:offsets[i + 1]]
            for j in targets:
                if not seen[j]:
                    seen[j] = 1
                    stack.append(j)
        return frozenset(i for i, value in enumerate(seen) if value)


class ReverseRows:
    """Read the saved incoming edges of one destination, replacing only sources whose neighbours changed."""
    def __init__(self, graph):
        self.base = graph.reverse
        self.length = len(graph)
        self.base_length = graph.base_length
        self.replaced = set()
        self.incoming = {}
        offsets = graph.base._ip
        for source, row in sorted(graph.changed.items()):
            new = [dest for dest, _ in row]
            if source < self.base_length:
                old = graph.neighbours[offsets[source]:offsets[source + 1]]
                if old.tolist() == new:
                    continue
                self.replaced.add(source)
            for dest in new:
                self.incoming.setdefault(dest, []).append(source)

    def __len__(self):
        return self.length

    def __getitem__(self, dest):
        dest = operator.index(dest)
        if dest < 0:
            dest += self.length
        if not 0 <= dest < self.length:
            raise IndexError(dest)
        previous = self.base[dest] if dest < len(self.base) else ()
        kept = [i for i in previous if i < self.base_length and i not in self.replaced]
        added = self.incoming.get(dest)
        if added:
            kept.extend(added)
            kept.sort()
        return kept


def goal_reach_set(m, goals, verified_only=False, av_on=False):
    graph = m.gadj
    if isinstance(graph, PlanRows):
        key = m._reach_key(verified_only, av_on)
        cache = m.__dict__.get("_reach_cache")
        if cache is None or cache["key"][:4] != key[:4]:
            cache = m._reach_cache = {"key": key, "of": {}, "radj": None}
            m.reach_builds = getattr(m, "reach_builds", 0) + 1
        if cache["radj"] is None:
            cache["radj"] = ReverseRows(graph)
    return type(m).goal_reach_set(m, goals, verified_only, av_on)


def level_hops(m, i, base, has=None):
    """The level search repeatedly asks if a node has any edge, including an incoming portal."""
    memo = m.__dict__.get("_lad_memo")
    if has is not None and memo is not None and isinstance(memo[3], ChangedRows):
        previous = m.__dict__.get("_snap_level_nodes")
        generation = getattr(m, "_build_gen", 0)
        if previous is None or previous[0] != generation or previous[1] != id(memo):
            rows, incoming = memo[3], memo[4]
            offsets = rows.base._ip
            nonempty = bytearray(len(rows))
            for k in range(rows.base_length):
                nonempty[k] = offsets[k + 1] != offsets[k]
            for k, row in rows.changed.items():
                nonempty[k] = bool(row)
            for k in incoming:
                nonempty[k] = 1
            previous = (generation, id(memo), nonempty.__getitem__)
            m._snap_level_nodes = previous
        has = previous[2]
    return type(m)._lad_hops(m, i, base, has)


class ChangedKinds(MutableMapping):
    """An ordered base dictionary of edge kinds plus private additions, replacements and removals."""
    def __init__(self, base):
        self.base = base
        self.replaced = {}
        self.removed = set()
        self.added = {}

    def __len__(self):
        return len(self.base) - len(self.removed) + len(self.added)

    def __getitem__(self, key):
        if key in self.added:
            return self.added[key]
        if key in self.removed:
            raise KeyError(key)
        if key in self.replaced:
            return self.replaced[key]
        return self.base[key]

    def __setitem__(self, key, value):
        if key in self.removed or key not in self.base:
            self.added[key] = value
        else:
            self.replaced[key] = value

    def __delitem__(self, key):
        if key in self.added:
            del self.added[key]
        elif key not in self.removed and key in self.base:
            self.replaced.pop(key, None)
            self.removed.add(key)
        else:
            raise KeyError(key)

    def __iter__(self):
        # KindView.keys() materializes the entire graph. Iterate its on-disk insertion-order arrays.
        for a, b in zip(self.base._src_i, self.base._dst_i):
            key = (int(a), int(b))
            if key not in self.removed:
                yield key
        yield from self.added

    def kind_table(self, n):
        """Retain insertion order while applying sparse edits directly to the original numeric columns."""
        import numpy as np
        import navsnap
        base = self.base
        src, dst, kinds = (np.asarray(a) for a in (base._src_i, base._dst_i, base._kind_i))
        if not (self.added or self.removed or self.replaced):
            rows = max(n, int(src.max())+1 if len(src) else 0)
            off = np.full(rows+1, len(src), dtype=np.int64)
            retained = min(rows+1, len(base._off))
            off[:retained] = base._off[:retained]
            return {"src": src, "dst": dst, "kind": kinds, "names": base._names, "rows": rows,
                    "off": off, "dst_sorted": np.asarray(base._dst), "kind_sorted": np.asarray(base._kind)}
        labels = set(base._names) | set(self.replaced.values()) | set(self.added.values())
        if any(type(s) is not str for s in labels):
            raise ValueError("non-string edge kind")
        names = sorted(labels)
        codes = {s: i for i, s in enumerate(names)}
        translate = np.array([codes[s] for s in base._names], dtype=np.int32)
        ns = np.empty(len(self), dtype=np.int32)
        nd = np.empty_like(ns)
        nk = np.empty_like(ns)
        def key_number(key):
            if (type(key) is not tuple or len(key) != 2
                    or any(type(i) is not int or not 0 <= i < 1 << 31 for i in key)):
                raise ValueError("invalid edge-kind node ids")
            return (key[0] << 32) | key[1]
        edits = sorted([(key_number(k), -1) for k in self.removed] +
                       [(key_number(k), codes[v]) for k, v in self.replaced.items()])
        keys = np.fromiter((k for k, _ in edits), dtype=np.int64, count=len(edits))
        values = np.fromiter((v for _, v in edits), dtype=np.int32, count=len(edits))
        count = 0
        for i in range(0, len(src), 65536):
            a, b = src[i:i+65536], dst[i:i+65536]
            v = translate[kinds[i:i+65536]]
            if len(keys):
                ids = (a.astype(np.int64) << 32) | b
                positions = np.minimum(np.searchsorted(keys, ids), len(keys)-1)
                hits = keys[positions] == ids
                v[hits] = values[positions[hits]]
                if self.removed:
                    keep = v >= 0
                    a, b, v = a[keep], b[keep], v[keep]
            out = slice(count, count+len(v))
            ns[out], nd[out], nk[out] = a, b, v
            count += len(v)
        for key, value in self.added.items():
            key_number(key)
            ns[count], nd[count], nk[count] = key[0], key[1], codes[value]
            count += 1
        if count != len(self):
            raise ValueError("inconsistent edge-kind count")
        used = np.flatnonzero(np.bincount(nk, minlength=len(names)))
        if len(used) > 250:
            raise ValueError("too many edge kinds")
        remap = np.zeros(len(names), dtype=np.uint8)
        remap[used] = np.arange(len(used), dtype=np.uint8)
        return navsnap._kind_indexes(ns, nd, remap[nk], [names[j] for j in used], n)

    def pop(self, key, *default):
        if key in self.added:
            return self.added.pop(key)
        if key not in self.removed:
            value = self.base.get(key)
            if value is not None:
                self.removed.add(key)
                return self.replaced.pop(key, value)
        if default:
            return default[0]
        raise KeyError(key)


def open_side_clearance(m, gx, gy, gpoly, alive, h, n, closed_cells=None, idx=None, out=None):
    """Check each distinct cell on a side once, preserving the first quarter-yard sample entering water."""
    import navmap
    original = type(m)._side_clearance
    if closed_cells is None or out is None or idx is None:
        return original(m, gx, gy, gpoly, alive, h, n, closed_cells, idx, out)
    danger = {navmap.WATER, navmap.BLOCKED, navmap.HAZARD}
    # A 12 yd probe can only reach cells in this node's 16 yd tile or its eight neighbours.
    occupied = {(x // 16, y // 16) for (x, y), value in m.cls.items() if value in danger}
    occupied.update((x // 16, y // 16) for x, y in closed_cells)
    near = {(x + dx, y + dy) for x, y in occupied for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    clr, water, bridge = out
    for i in idx:
        if not alive[i]:
            continue
        x, y = gx[i], gy[i]
        check_obstacles = (math.floor(x / 16), math.floor(y / 16)) in near
        ux, uy = m._node_dir(i, gx, gy, gpoly, n)
        sides = []
        water_sides = []
        for sd in (1.0, -1.0):
            nx, ny = -uy * sd, ux * sd
            water_at = limit = 99.0
            if check_obstacles:
                last = None
                for step in range(1, 49):
                    d = step * 0.25
                    cell = (math.floor(x + nx * d), math.floor(y + ny * d))
                    if cell == last:
                        continue
                    last = cell
                    kind = m.cls.get(cell)
                    if d <= 8.0 and limit == 99.0 and (kind in danger or cell in closed_cells):
                        limit = d
                    if kind == navmap.WATER:
                        water_at = d
                        break
            band = 0.0
            last = None
            for step in range(1, min(12, int(water_at * 2)) + 1):
                d = step * 0.5
                cell = (math.floor(x + nx * d), math.floor(y + ny * d))
                if cell == last:
                    continue
                last = cell
                for j in h.get(cell, ()):
                    if gpoly[j] != gpoly[i]:
                        lat = (gx[j] - x) * nx + (gy[j] - y) * ny
                        if band < lat <= 6.0 and lat > 0.3:
                            band = lat
            sides.append(min(band + 0.5, limit))
            water_sides.append(water_at)
        clr[i] = min(sides)
        water[i] = min(water_sides)
        bridge[i] = max(water_sides) <= 12.0
    return out


def write_base(m, folder):
    """Write the builder's ordinary state beside the arrays, in the same unpublished snapshot directory."""
    import navsnap
    state = {k: vars(m)[k] for k in m.CACHE_ATTRS if k in vars(m) and k not in ("gadj", "gadj_all", "gekind")}
    graph = dict(state["_gr"])
    state["_gr"] = graph
    before_portals = graph.pop("U")
    # gadj_all is copied from U before one-way portal edges are appended to their tail rows.
    portal_rows = {a: before_portals[a] for a, _ in graph["tp"]}
    guards = {name: (c["off"], c.get("crc")) for name, c in state.get("_fold_cache", {}).items()}
    walked = state.get("_wcache")
    if walked is not None:
        guards["walked.tsv"] = (walked["offset"], walked.get("crc"))
    return navsnap.write_checked_pickle(os.path.join(folder, FILENAME), (m._cache_key(), guards, state, portal_rows))


def read_base(m, folder, meta, pending_prefixes=None):
    """Stage a builder. A two-build replay checks its log prefixes together with the intermediate boundaries."""
    import navsnap
    path = os.path.join(folder, FILENAME)
    products, reverse, _ = navsnap.load(folder, meta, graph_only=True)
    adj, all_edges, kinds = (products.pop(k) for k in navsnap.GRAPH_ATTRS)
    del products
    enabled = gc.isenabled()
    try:
        gc.disable()
        size, crc = meta["files"][FILENAME], meta["crc"][FILENAME]
        prepared = None
        if "walk_builder" in (vars(m).get("_snap") or {}):
            import navleg_read
            prepared = navleg_read.take(m, path, size, crc)
        key, guards, state, portal_rows = prepared if prepared is not None else navsnap.read_checked_pickle(
            path, size, crc)
    finally:
        if enabled:
            gc.enable()
    if key != m._cache_key() or len(state["gx"]) != len(adj):
        raise ValueError("builder key or node count mismatch")
    for name, (offset, crc) in guards.items():
        if name not in OBSERVATIONS or type(offset) is not int or offset < 0 or type(crc) is not int:
            raise ValueError("invalid builder input guard")
        if pending_prefixes is not None:
            pending_prefixes[name] = (offset, crc)
        elif m._prefix_crc(m.path(name), offset) != crc:
            raise ValueError("builder input prefix changed: " + name)
    state["_gr"]["U"] = ChangedRows(all_edges, portal_rows)
    state.update(gadj=PlanRows(adj, reverse), gadj_all=ChangedRows(all_edges), gekind=ChangedKinds(kinds),
                 built_once=True, built=False)
    return state
