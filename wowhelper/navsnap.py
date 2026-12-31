#!/usr/bin/env python
# navsnap.py - the compact planning snapshot of a walking map (compactmap 2026-11-27; compactmap2 2026-11-28).
#
# Why: a walking order used to start by unpickling the 2.2 GB build cache (about 18 s) and building once on unchanged
# inputs (about 6 s); the loaded map then held about 22 GB, because its 30 million graph edges were stored as tens of
# millions of separate Python objects. The snapshot keeps what the order reads after the map is built, in the state a
# fresh process has after its first build, as one pickle plus flat arrays (memory-mapped, read-only): it loads in about
# a second and a process that plans from it stays under 2 GB.
#
# What a snapshot is (data/nav/<map>/cache/compact_<stamp>_<pid>/, the current one named in cache/compact.json):
#   meta.json     format, the build cache key (navmap code, map, scale, folder), the size and time of the build cache
#                 file it was built from, the input signature of that build (every input file: name, size, mtime),
#                 the cell signature, the NavMap attributes the build ran with (repr), counts, file sizes, crc32 of
#                 every file, the learner's timings
#   small.pkl     every attribute the first build made or changed, except the three graph structures and the
#                 build-only caches (_scache, _gr; _node_cache reduced to its "seed" lists, _fold_cache to its
#                 "mmwater.tsv" entry); compactmap2: _wcache is kept whole (the talk stage reads "verified" / "vcentre")
#   adj_*.npy     gadj as CSR (indptr int64 [n+1], neighbour int32 [E], weight float64 [E]), row order kept
#   all_*.npy     gadj_all the same way
#   rev_*.npy     the reversed gadj as goal_reach_set makes it (sources ascending, one per edge)
#   ek_*.npy      gekind in its insertion order (src, dst int32, kind uint8)
#   eks_*.npy     gekind sorted by (src, dst) for lookups (offsets int64 [n+1], dst int32, kind uint8)
# A snapshot stands for "a fresh process that loaded this build cache file and built once on these inputs with these
# attributes": the order uses it only when all of that is still true (else it loads the full map as before and says
# why in one line). It is written by the background learner (this file, command `learn`), never by an order.
#
# The driver (navdrive.py) uses it only when the switch is on: data/nav/config.json "compact_map": true (or the
# environment NAVDRIVE_COMPACT_MAP=on|off, which wins), and only for go / visit / campaign on a game map.
#
# One full map at a time: every process that loads the full map in compact-map mode (the learner, an order that has to
# load it) holds cache/compact.lock first. compactmap2: an order never loads the full map without the lock (it waits
# within ONE budget per order, ends a learner that is not yet writing, and otherwise stops with a plain line); the
# learner never loads without 26 GB free, gives up when free memory falls under 8 GB while it works, and skips the
# build-cache save when less than 10 GB are free.
#
# Commands (offline; nothing here talks to the game):
#   python -B navsnap.py learn  --map 1453 [--after-pid N] [--force] [--no-save]
#                               makes the snapshot current (loads the full map once: about 22 GB for about a minute)
#   python -B navsnap.py status --map 1453 [--verify]
#                               says whether the current snapshot fits the files (reads stats; --verify: every crc)
import os
import sys
import json
import time
import gc
import hashlib
import io
import pickle
import zlib
import itertools
import collections
import operator
import math
import threading
import re
from contextlib import contextmanager, nullcontext

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import navmap  # noqa: E402

FORMAT = 3                      # Rebuild legacy snapshots against the current driver.
SHARED_GROUND_FORMAT = 4        # Same planning graph; the ground graph stores only its differing rows.
POINTER = "compact.json"
COVER_LOG = "mmcover.tsv"
BAD_GRAPH = ".planning_data_invalid"
LOCK = "compact.lock"
PREFIX = "compact_"
_CACHE_CHANGED = "the build cache file changed since the snapshot was made"
CMDS = ("go", "visit", "campaign")
GRAPH_ATTRS = ("gadj", "gadj_all", "gekind")
# build-only caches: read and written only by builds (NavMap.build and what it calls), refresh_late, the build cache
# save and the writers' priming (navmap _obs_prime reads _fold_cache right after a build). The snapshot leaves them out;
# _node_cache is kept reduced to its "seed" chunk lists, which seed_line_src / is_demo_node / _seed_pids_of_poly read
# during planning; _fold_cache is kept reduced to its "mmwater.tsv" entry (Driver.water_cells_known folds that log
# through it outside a build). compactmap2: _wcache is NOT build-only (Driver._approach_water_pass_fn reads _wcache["verified"]
# and ["vcentre"] in the talk stage): it is kept whole. The proof that nothing else read after the build is missing:
# wowhelper_dev/compactmap2/NOTES_compactmap2.md, section "Attributes".
LEARN_ATTRS = ("_fold_cache", "_scache", "_gr", "_node_cache")
# A planning snapshot describes a graph, not the time its producer spent
# building it. Keep the per-process counters across attach and detach.
WALL_COUNTERS = ("build_wall_main", "build_wall_bg")
SKIP_ATTRS = ("_obs_lock_", "_snap", "_snaplock") + WALL_COUNTERS
INDEX_NPY = ("adj_indptr", "all_indptr", "rev_indptr", "eks_off")   # crc checked by every order at load (small)
ROW_MEMO_ENTRIES = 8000000      # AdjView: entries of the rows kept per view (about 0.9 GB each at most; FIFO beyond)
SMALL_REACH_EDGES = 16384       # Small recorded graphs can start without importing NumPy for traversal.
REACH_BATCH_EDGES = 65536       # At most 512 KiB per int64 edge index array.
KIND_MEMO_ENTRIES = 6000000     # KindView: entries of the rows kept as small dicts (about 0.6 GB at most; FIFO beyond)
LEARNER_WAIT_S = 180.0          # an order's whole budget for waiting on the lock (config compact_learner_wait_s)
LATE_EXTRA_S = 150.0            # ... plus at most this while the learner writes its snapshot or saves the cache
LATE_PHASES = ("write", "save")  # a learner in these phases is never ended by an order (its work is nearly done)
IDLE_PHASES = ("start", "memwait")  # a learner in these phases makes nothing soon: an order that needs the lock ends it
SAY_EVERY_S = 15.0              # a waiting order logs one line this often (the menu shows the driver's lines)
SAVE_BUILD_S = 12.0             # the learner saves the build cache when its build took longer (compact_learn_save_build_s)
SAVE_EVERY = 4                  # ... or after this many snapshots on an unsaved cache (compact_learn_save_every)
LEARN_MIN_FREE_GB = 26.0        # the learner loads the full map only with this much free memory
# The December 11 Stormwind learner peaked at 31.4 GiB for this serialized build cache.
STORMWIND_CACHE_BYTES = 3062581130
STORMWIND_LEARN_GB = 32.0
# Recorded full-map departures peaked at 26.9 GB. The input size also covers a missing checkpoint.
STORMWIND_ORDER_GB = 27.0
STORMWIND_INPUT_BYTES = 254097138
LEARN_MEM_WAIT_S = 900.0        # ... and waits at most this long for it; then it gives up (the snapshot stays stale)
LEARN_ABORT_FREE_GB = 8.0       # while the learner works: free memory under this = it ends itself at once (fix round
                                # 2: was 3 GB, too near swapping while a walk runs)
RIVAL_GB = 12.0                 # another navdrive.py / navmap.py python process over this = it holds a full map
RIVAL_EVERY_S = 2.0             # the learner looks for such a process this often while it works
SAVE_MIN_FREE_GB = 10.0         # the learner saves the build cache only with this much free memory (else snapshot only)
NPY = ("adj_indptr", "adj_nbr", "adj_w", "all_indptr", "all_nbr", "all_w", "rev_indptr", "rev_src", "ek_src",
       "ek_dst", "ek_kind", "eks_off", "eks_dst", "eks_kind")


def memory_usage():
    """Report the OS high-water mark where available, including allocations between samples."""
    try:
        import psutil
        mem = psutil.Process().memory_info()
        peak = getattr(mem, "peak_wset", None)
        text = "rss %.1f MiB" % (mem.rss / 1048576.0)
        if peak is not None:
            text += ", peak working set %.1f MiB" % (peak / 1048576.0)
        return text
    except (ImportError, OSError, RuntimeError):
        return "memory unavailable"


def stamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _stream_crc(f):
    c = 0
    size = min(1 << 20, os.fstat(f.fileno()).st_size)
    block = memoryview(bytearray(size))
    while (n := f.readinto(block)):
        c = zlib.crc32(block[:n], c)
    return c & 0xffffffff


def file_crc(path):
    with open(path, "rb") as f:
        return _stream_crc(f)


def read_checked_pickle(path, size, expected_crc):
    with open(path, "rb") as f:
        if os.fstat(f.fileno()).st_size != size or _stream_crc(f) != expected_crc:
            raise ValueError("%s size or checksum mismatch" % os.path.basename(path))
        # A prepared object is single-use. The ordinary on-disk size and full
        # CRC above, all graph indices and all inputs are checked on every order.
        import navprime
        prepared = navprime.consume(path, size, expected_crc)
        if prepared is not None:
            return prepared
        f.seek(0)
        return pickle.load(f)


def write_checked_pickle(path, value):
    with open(path, "wb") as f:
        class Writer:
            crc = 0

            def write(self, data):
                n = f.write(data)
                self.crc = zlib.crc32(data, self.crc)
                return n

        writer = Writer()
        pickle.dump(value, writer, protocol=pickle.HIGHEST_PROTOCOL)
        return writer.crc & 0xffffffff


# ---------------------------------------------------------------------------------------------------------------
# signatures
# ---------------------------------------------------------------------------------------------------------------
def _norm(x):
    """tuples -> lists, recursively (what json gives back)."""
    return json.loads(json.dumps(x))


def cache_dir(m):
    return os.path.dirname(m.cache_path())


def cache_stat(m):
    try:
        st = os.stat(m.cache_path())
        return [st.st_size, st.st_mtime_ns]
    except OSError:
        return None


def learner_start_budget(m, minimum_gb, reserve_gb):
    """Allow room for the learner as well as the watchdog reserve before unpickling the map."""
    if m.mapid != 1453:
        return minimum_gb
    stat = cache_stat(m)
    ratio = stat[0] / STORMWIND_CACHE_BYTES if stat and stat[0] > 0 else 1.0
    return max(minimum_gb, STORMWIND_LEARN_GB * ratio + reserve_gb)


def _mapped_refresh_budget(m, folder, meta, minimum_gb, reserve_gb):
    """Budget for the mutable snapshot, its mapped columns and their replacement. Never admits a full load."""
    import navsnap_delta
    if (m.mapid != 1453 or not folder or not meta or meta.get("format") != SHARED_GROUND_FORMAT
            or os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") != "1" or not m.build_cache_enabled
            or os.environ.get("NAVMAP_FULL_BUILD") == "1"):
        return math.inf
    files = meta.get("files")
    name = navsnap_delta.FILENAME
    if (not isinstance(files, dict) or name not in files or
            any(type(n) is not int or n < 0 for n in files.values()) or files[name] == 0 or
            not os.path.isfile(os.path.join(folder, name))):
        return math.inf
    sig = m._input_sig()
    if sig is None:
        return math.inf
    # Allow for Python expansion of recorded inputs and the mutable pickle, plus old and new mapped columns.
    expanded = max(STORMWIND_LEARN_GB * files[name] / STORMWIND_CACHE_BYTES,
                   LEARN_ABORT_FREE_GB * sum(size or 0 for _, size, _ in sig) / STORMWIND_INPUT_BYTES)
    return max(minimum_gb, reserve_gb + expanded + 2 * (sum(files.values()) - files[name]) / 2**30)


def pre_attrs(m):
    """The NavMap attributes before its first build (config and the like), as repr texts."""
    out = {}
    for k, v in m.__dict__.items():
        if k in SKIP_ATTRS or callable(v):
            continue
        out[k] = repr(v)
    return out


def _first_diff_sig(a, b):
    da = dict((q[0], q) for q in (a or []))
    db = dict((q[0], q) for q in (b or []))
    for k in sorted(set(da) | set(db)):
        if da.get(k) != db.get(k):
            return k
    return "?"


def current(m):
    """(folder, meta, None) of the snapshot named in cache/compact.json, or (None, None, reason). compactmap2 fix round
    2: meta["_saved_stat"] = the [size, mtime_ns] of a build cache file the learner saved from the very state this
    snapshot was written from (pointer key "saved_cache_stat", only when the pointer names this folder), else None."""
    cd = cache_dir(m)
    try:
        with open(os.path.join(cd, POINTER), encoding="utf-8") as f:
            ptr = json.load(f)
        name = ptr["folder"]
    except (OSError, ValueError, KeyError, TypeError):
        return None, None, "no snapshot yet"
    folder = os.path.join(cd, os.path.basename(str(name)))
    try:
        with open(os.path.join(folder, "meta.json"), encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError):
        return None, None, "snapshot %s unreadable" % os.path.basename(folder)
    if not isinstance(meta, dict):
        return None, None, "snapshot %s unreadable" % os.path.basename(folder)
    meta.pop("_live_cover", None)  # Set only by an in-process comparison with this order's inputs.
    ss = ptr.get("saved_cache_stat") if isinstance(ptr, dict) else None
    meta["_saved_stat"] = ss if (isinstance(ss, list) and len(ss) == 2 and
                                 ptr.get("saved_from") == os.path.basename(folder)) else None
    return folder, meta, None


def cache_fits(meta, cs):
    """compactmap2 fix round 2: the build cache file now (cs = [size, mtime_ns]) is the one the snapshot was built
    from, or the one the learner saved from the snapshot's own state right after writing it (navmap's contract: a
    build on unchanged inputs gives the same products whichever cache it starts from; checked on the real map:
    NOTES_compactmap2.md, 'The learner without the second load')."""
    return cs == meta.get("cache_stat") or (cs is not None and cs == meta.get("_saved_stat"))


def _use_live_coverage(m, meta, sig):
    """Accept a coverage-only difference. The graph uses no coverage points; route_side_stats/uncovered do."""
    if sig is None:
        return False
    inputs = _norm(sig)
    cells = _norm(m._cell_sig())
    def without_cover(rows):
        return [r for r in rows if r[0] != COVER_LOG]
    try:
        if (without_cover(inputs) != without_cover(meta["inputs"])
                or without_cover(cells) != without_cover(meta["cell_sig"])):
            return False
    except (TypeError, IndexError, KeyError):
        return False
    observed = next((r for r in inputs if r[0] == COVER_LOG), [COVER_LOG, None, None])
    if observed not in cells:
        return False  # Changed between the two stat calls.
    meta.update(inputs=inputs, cell_sig=cells, _live_cover=True)
    return True


def _coverage_signature(state):
    return next(((size, stamp) for name, size, stamp in state.get("_inputs_sig_built") or ()
                 if name == COVER_LOG), None)


def _coverage_digest(file, size):
    """Hash a complete prefix of the standard log and leave this descriptor at the first new row."""
    if size <= 0 or file.readline(32) not in (b"t\tx\ty\tsrc\n", b"t\tx\ty\tsrc\r\n"):
        return None
    file.seek(size - 1)
    if file.read(1) != b"\n":
        return None
    file.seek(0)
    digest = hashlib.sha256()
    left = size
    while left:
        block = file.read(min(left, 1 << 20))
        if not block:
            return None
        digest.update(block)
        left -= len(block)
    return digest.hexdigest()


def _coverage_guard(m, state):
    sig = _coverage_signature(state)
    if not sig or not sig[0]:
        return None
    try:
        with open(m.path(COVER_LOG), "rb") as file:
            stat = os.fstat(file.fileno())
            if (stat.st_size, stat.st_mtime_ns) != sig:
                return None
            digest = _coverage_digest(file, sig[0])
            stat = os.fstat(file.fileno())
            if digest and (stat.st_size, stat.st_mtime_ns) == sig:
                return [sig[0], digest]
    except OSError:
        pass  # Without the optional proof a departure can still read the current log normally.
    return None


def _read_coverage(m, state=None, guard=None):
    """Reuse saved points only if the current log still starts with their exact bytes."""
    cover = state.pop("cover", None) if state is not None else None
    try:
        raw = open(m.path(COVER_LOG), "rb")
    except FileNotFoundError:
        return {}
    with raw:
        sig = _coverage_signature(state) if state is not None else None
        reuse = (isinstance(cover, dict) and sig and isinstance(guard, list) and len(guard) == 2
                 and type(guard[0]) is int and guard[0] == sig[0] and isinstance(guard[1], str)
                 and _coverage_digest(raw, guard[0]) == guard[1])
        if not reuse:
            cover = {}
            raw.seek(0)
        with io.TextIOWrapper(raw, encoding="utf-8") as file:
            rows = (line.rstrip("\r\n").split("\t") for line in file if line.strip() and not line.startswith("#"))
            xi, yi = 1, 2
            if not reuse:
                columns = {name: i for i, name in enumerate(next(rows, []))}
                if "x" not in columns or "y" not in columns:
                    return cover
                xi, yi = columns["x"], columns["y"]
            last = max(xi, yi)
            for row in rows:
                if len(row) <= last:
                    continue
                x, y = navmap.ffloat(row[xi]), navmap.ffloat(row[yi])
                if x is not None and y is not None:
                    wx, wy = m.to_yd(x, y)
                    key = int(wx // navmap.COVER_YD), int(wy // navmap.COVER_YD)
                    cover.setdefault(key, []).append((wx, wy))
    return cover


def why_stale(m, folder, meta, attrs=None, check_inputs=True, verified_cache=None, live_coverage=False,
              include_builder=True):
    """None when the snapshot stands for what a fresh process of this map would build now, else the reason (short)."""
    if meta.get("format") not in (FORMAT, SHARED_GROUND_FORMAT):
        return "unsupported snapshot format %r" % meta.get("format")
    if meta.get("map") != m.mapid:
        return "snapshot of map %r" % meta.get("map")
    if _norm(m._cache_key()) != meta.get("key"):
        return "navmap.py code, map folder or scale differ from the snapshot's"
    if os.environ.get("NAVMAP_FULL_BUILD", "") == "1":
        return "NAVMAP_FULL_BUILD=1"
    if not getattr(m, "build_cache_enabled", True):
        return "build cache off"
    if getattr(m, "built_once", False) or m.built:
        return "the map is already built"
    cs = cache_stat(m)
    if not cache_fits(meta, cs) and (verified_cache is None or cs != verified_cache):
        return _CACHE_CHANGED
    sig = m._input_sig()
    if sig is None:
        return "the map folder cannot be listed"
    if check_inputs and _norm(sig) != meta.get("inputs"):
        if not live_coverage or not _use_live_coverage(m, meta, sig):
            return "an input changed since the snapshot was made (%s)" % _first_diff_sig(_norm(sig), meta.get("inputs"))
    if check_inputs and _norm(m._cell_sig()) != meta.get("cell_sig"):
        return "a cell input changed since the snapshot was made"
    if attrs is not None and attrs != meta.get("pre_attrs"):
        a, b = attrs, meta.get("pre_attrs") or {}
        names = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
        return "map settings differ from the snapshot's (%s)" % ", ".join(names[:6])
    return _check_snapshot_files(folder, meta, include_builder=include_builder)


def _check_snapshot_files(folder, meta, include_builder=True):
    from navsnap_delta import FILENAME as builder_file
    if os.path.isfile(os.path.join(folder, BAD_GRAPH)):
        return "a reader rejected this snapshot's planning data"
    crcs = meta.get("crc") or {}
    for fn, sz in (meta.get("files") or {}).items():
        if fn == builder_file and not include_builder:
            continue  # Immutable route readers never open the state used to build the next graph.
        try:
            if os.path.getsize(os.path.join(folder, fn)) != sz:
                return "snapshot file %s has the wrong size" % fn
        except OSError:
            return "snapshot file %s missing" % fn
        if fn != "meta.json" and fn not in crcs:
            return "snapshot file %s has no crc" % fn
    return None


# ---------------------------------------------------------------------------------------------------------------
# read-only views (they behave like today's objects for every operation the planner uses)
# ---------------------------------------------------------------------------------------------------------------
def _row_offsets(vector):
    """Index native read-only file buffers directly; retain snapshot semantics for writable inputs."""
    try:
        offsets = memoryview(vector)
    except TypeError:
        return vector.tolist()
    if offsets.readonly and offsets.ndim == 1 and offsets.c_contiguous and offsets.format in (
            "i", "I", "l", "L", "q", "Q"):
        return offsets
    return vector.tolist()


def _frontier_destinations(ip, neighbours, frontier):
    """Yield bounded slices of neighbours from the CSR rows in the current search frontier."""
    import numpy as np
    starts = np.asarray(ip[frontier], dtype=np.int64)
    ends = np.asarray(ip[frontier + 1], dtype=np.int64)
    if np.array_equal(starts[1:], ends[:-1]):
        # One row or adjacent rows are already a contiguous run in the mapped file.
        for pos in range(int(starts[0]), int(ends[-1]), REACH_BATCH_EDGES):
            yield neighbours[pos:min(pos + REACH_BATCH_EDGES, int(ends[-1]))]
        return
    counts = ends - starts
    stops = np.cumsum(counts)
    shifts = ends - stops
    total = int(stops[-1])
    for pos in range(0, total, REACH_BATCH_EDGES):
        stop = min(total, pos + REACH_BATCH_EDGES)
        first = int(stops.searchsorted(pos, side="right"))
        last = int(stops.searchsorted(stop))
        lengths = counts[first:last + 1].copy()
        lengths[0] -= pos - (stops[first] - counts[first])
        lengths[-1] -= stops[last] - stop
        indices = np.repeat(shifts[first:last + 1], lengths)
        indices += np.arange(pos, stop, dtype=np.int64)
        yield neighbours[indices]


class AdjView(object):
    """Read-only list of rows; row k = a list of (int, float) tuples (same order and values as the build's).
    compactmap2 fix round 2: rows are kept once made (the same list object for every read of row k, as today's list
    of lists gives), up to ROW_MEMO_ENTRIES entries per view; beyond that the rows made first are dropped first (FIFO;
    a dropped row is made again, equal, on its next read). Why: the level test asks bool(gadj_all[k]) millions of times
    round one place (_lad_row / _lad_hops: 6.6 million reads for one stand choice of npc 15659); making a new list for
    each read made the stand choice 2.5 times slower than on the full map (review of compactmap2)."""
    __slots__ = ("_ip", "_ipa", "_nb", "_w", "_n", "_rows", "_fifo", "_ent", "_cap", "made", "dropped")

    def __init__(self, indptr, nbr, w, cap=None, offsets=None):
        self._ipa = indptr                  # fix round 3: the index array itself (reach() works on it)
        self._ip = _row_offsets(indptr) if offsets is None else offsets
        self._nb = nbr
        self._w = w
        self._n = len(self._ip) - 1
        self._rows = [None] * self._n
        self._fifo = collections.deque()
        self._ent = 0
        self._cap = ROW_MEMO_ENTRIES if cap is None else int(cap)
        self.made = 0
        self.dropped = 0

    def __len__(self):
        return self._n

    def __bool__(self):
        return self._n > 0

    def _read_row(self, k):
        a, b = self._ip[k], self._ip[k + 1]
        return [] if a == b else list(zip(self._nb[a:b].tolist(), self._w[a:b].tolist()))

    def _make(self, k):
        """Row k (0 <= k < n) made from the arrays and kept."""
        r = self._read_row(k)
        self._rows[k] = r
        e = len(r) + 1
        self._fifo.append((k, e))
        self._ent += e
        self.made += 1
        if self._ent > self._cap:
            rows, fifo = self._rows, self._fifo
            keep = self._cap * 3 // 4
            while self._ent > keep and len(fifo) > 1:
                q, eq = fifo.popleft()
                rows[q] = None
                self._ent -= eq
                self.dropped += 1
        return r

    def __getitem__(self, k):
        if k.__class__ is int:
            r = self._rows[k]           # out of range: IndexError "list index out of range", as a list
            if r is not None:
                return r
            return self._make(k if k >= 0 else k + self._n)
        if isinstance(k, slice):
            return [self[i] for i in range(*k.indices(self._n))]
        return self[operator.index(k)]

    def __iter__(self):
        # a pass over every row (e.g. the reversed lists of goal_reach_set) does not fill the memo: kept rows are
        # given as they are, the others made fresh (equal lists)
        rows = self._rows
        for k in range(self._n):
            r = rows[k]
            if r is None:
                r = self._read_row(k)
            yield r

    def reach(self, s0):
        """compactmap2 fix round 3: the set of nodes reachable from node s0 over these rows (s0 included), as a
        frozenset of int: the same set navmap's reachable_nodes makes by its walk `for (j, w) in gadj[i]` (every edge,
        no filter; a set does not depend on the order of the walk), found level by level on the arrays (numpy). Rows
        are not made (the memo is not touched). Why: navtalk_fix7b's keep_near_order asks reachable_nodes once per
        order; walking the views made 498 257 rows of tuples (7.1-7.4 s against about 2 s on the full map; review of
        fix round 2); this takes about 0.4 s."""
        n = self._n
        s0 = operator.index(s0)
        if s0 < 0 or s0 >= n:
            raise IndexError("list index out of range")
        if isinstance(self._nb, memoryview) and len(self._nb) <= SMALL_REACH_EDGES:
            return self._walk_reachable(s0)
        import numpy as np
        ip = np.asarray(self._ipa)
        nb = np.asarray(self._nb)
        seen = np.zeros(n, dtype=bool)
        seen[s0] = True
        fr = np.array([s0], dtype=np.int64)
        count = 1
        while count < n:
            added = []
            for nodes in _frontier_destinations(ip, nb, fr):
                new = nodes[~seen[nodes]]
                if new.size:
                    new = np.unique(new)
                    seen[new] = True
                    added.append(new)
                    count += len(new)
                    if count == n:
                        break
            if not added or count == n:
                break
            fr = added[0] if len(added) == 1 else np.concatenate(added)
            fr = fr.astype(np.int64, copy=False)
        return frozenset(np.flatnonzero(seen).tolist())

    def _destinations(self, k):
        return self._nb[self._ip[k]:self._ip[k+1]]

    def _walk_reachable(self, start):
        seen, todo = {start}, [start]
        while todo:
            for dst in self._destinations(todo.pop()):
                dst = int(dst)
                if dst not in seen:
                    seen.add(dst)
                    todo.append(dst)
        return frozenset(seen)

    def __setitem__(self, k, v):
        raise TypeError("compact snapshot: the graph is read-only")

    def __delitem__(self, k):
        raise TypeError("compact snapshot: the graph is read-only")

    def __reduce__(self):
        raise TypeError("compact snapshot views are not pickled")

    def __repr__(self):
        return "<AdjView rows=%d entries=%d>" % (self._n, self._ip[-1])


class SharedGroundView(AdjView):
    """Keep a distinct memo for ground rows; only the immutable travel arrays are shared."""
    __slots__ = ("_travel", "_extra", "_positions")

    def __init__(self, indptr, travel, row_ids, extra):
        super().__init__(indptr, travel._nb, travel._w)
        self._travel, self._extra = travel, extra
        self._positions = {}
        last = -1
        delta = 0
        if self._ip[0] != 0 or extra._ip[0] != 0:
            raise ValueError("invalid first shared ground offset")
        for j, row in enumerate(row_ids):
            k = int(row)
            size = extra._ip[j+1] - extra._ip[j]
            if not last < k < len(travel) or size < 0 or self._ip[k] != travel._ip[k] + delta or \
                    self._ip[k+1] - self._ip[k] != size:
                raise ValueError("invalid shared ground row index or length")
            self._positions[k] = j
            last = k
            delta += size - (travel._ip[k+1] - travel._ip[k])
        if self._ip[-1] != travel._ip[-1] + delta:
            raise ValueError("invalid total shared ground length")

    def _read_row(self, k):
        j = self._positions.get(k)
        return self._travel._read_row(k) if j is None else self._extra._read_row(j)

    def reach(self, start):
        start = operator.index(start)
        if not 0 <= start < len(self):
            raise IndexError(start)
        return self._walk_reachable(start)

    def _destinations(self, k):
        j = self._positions.get(k)
        return self._travel._destinations(k) if j is None else self._extra._destinations(j)


class RevView(object):
    """goal_reach_set's reversed lists: [j] -> the sources i of the edges i->j, ascending, one per edge."""
    __slots__ = ("_ip", "_src", "_n")

    def __init__(self, indptr, src):
        self._ip = _row_offsets(indptr)
        self._src = src
        self._n = len(self._ip) - 1

    def __len__(self):
        return self._n

    def __getitem__(self, j):
        if j.__class__ is not int:
            j = operator.index(j)
        if j < 0:
            j += self._n
        if j < 0 or j >= self._n:
            raise IndexError("list index out of range")
        a, b = self._ip[j], self._ip[j + 1]
        return self._src[a:b].tolist()

    def __reduce__(self):
        raise TypeError("compact snapshot views are not pickled")


class KindView(object):
    """Read-only dict {(i, j): kind} (the build's gekind). Lookups go through a small dict per source row, made on
    first use (at most KIND_MEMO_ENTRIES entries kept); iteration (keys / values / items) keeps the build's insertion order."""
    __slots__ = ("_off", "_dst", "_kind", "_names", "_src_i", "_dst_i", "_kind_i", "_len", "_noff", "_rows",
                 "_fifo", "_ent", "_cap", "made", "dropped")
    _EMPTY = {}

    def __init__(self, off, dst_sorted, kind_sorted, names, src_i, dst_i, kind_i, cap=None):
        self._off = _row_offsets(off)
        self._noff = len(self._off) - 1
        self._dst = dst_sorted
        self._kind = kind_sorted
        self._names = list(names)
        self._src_i, self._dst_i, self._kind_i = src_i, dst_i, kind_i
        self._len = int(len(dst_sorted))
        self._rows = [None] * self._noff
        # compactmap2 fix round 2: the row memo drops the rows made first when it holds more than KIND_MEMO_ENTRIES
        # entries (FIFO, down to 3/4), instead of emptying itself at once (which made every row again)
        self._fifo = collections.deque()
        self._ent = 0
        self._cap = KIND_MEMO_ENTRIES if cap is None else int(cap)
        self.made = 0
        self.dropped = 0

    def _row(self, i):
        lo, hi = self._off[i], self._off[i + 1]
        if lo == hi:
            r = self._EMPTY
        else:
            nm = self._names
            r = dict(zip(self._dst[lo:hi].tolist(), [nm[c] for c in self._kind[lo:hi].tolist()]))
            e = hi - lo + 1
            self._fifo.append((i, e))
            self._ent += e
            self.made += 1
            if self._ent > self._cap:
                rows, fifo = self._rows, self._fifo
                keep = self._cap * 3 // 4
                while self._ent > keep and len(fifo) > 1:
                    q, eq = fifo.popleft()
                    rows[q] = None
                    self._ent -= eq
                    self.dropped += 1
        self._rows[i] = r
        return r

    def _slow(self, key):
        """Any key a dict of (int, int) keys would accept (e.g. (1.0, 2)); None when absent."""
        try:
            a, b = key
            if a != a or b != b:
                return None
            ia, ib = int(a), int(b)
            if ia != a or ib != b:
                return None
        except (TypeError, ValueError, OverflowError):
            return None
        if ia < 0 or ia >= self._noff:
            return None
        r = self._rows[ia]
        if r is None:
            r = self._row(ia)
        return r.get(ib)

    def get(self, key, default=None):
        try:
            i, j = key
            if i < 0:
                return default
            r = self._rows[i]
        except (TypeError, ValueError, IndexError):
            v = self._slow(key)
            return default if v is None else v
        if r is None:
            r = self._row(i)
        v = r.get(j)
        return default if v is None else v

    def __getitem__(self, key):
        v = self.get(key)
        if v is None:
            raise KeyError(key)
        return v

    def __contains__(self, key):
        return self.get(key) is not None

    def __len__(self):
        return self._len

    def __bool__(self):
        return self._len > 0

    def __iter__(self):
        return iter(self.keys())

    def keys(self):
        return list(zip(self._src_i.tolist(), self._dst_i.tolist()))

    def values(self):
        nm = self._names
        return [nm[k] for k in self._kind_i.tolist()]

    def items(self):
        return list(zip(self.keys(), self.values()))

    def __setitem__(self, k, v):
        raise TypeError("compact snapshot: the edge kinds are read-only")

    def __delitem__(self, k):
        raise TypeError("compact snapshot: the edge kinds are read-only")

    def pop(self, *a):
        raise TypeError("compact snapshot: the edge kinds are read-only")

    def setdefault(self, *a):
        raise TypeError("compact snapshot: the edge kinds are read-only")

    def update(self, *a, **k):
        raise TypeError("compact snapshot: the edge kinds are read-only")

    def __eq__(self, other):
        return dict(self.items()) == dict(other.items() if hasattr(other, "items") else other)

    def __ne__(self, other):
        return not self.__eq__(other)

    __hash__ = None

    def __reduce__(self):
        raise TypeError("compact snapshot views are not pickled")

    def __repr__(self):
        return "<KindView entries=%d>" % self._len


# ---------------------------------------------------------------------------------------------------------------
# load / attach (the order's side)
# ---------------------------------------------------------------------------------------------------------------
def load(folder, meta, graph_only=False):
    """(products dict incl. the three views, reversed-lists view, seconds). Raises on any doubt."""
    t0 = time.time()
    crcs = meta.get("crc") or {}
    st = {}
    if not graph_only:
        gc_on = gc.isenabled()
        gc.disable()
        try:
            st = read_checked_pickle(os.path.join(folder, "small.pkl"), meta["files"]["small.pkl"],
                                     crcs.get("small.pkl"))
        finally:
            if gc_on:
                gc.enable()
    shared = meta.get("format") == SHARED_GROUND_FORMAT
    identical = shared and meta["ground_rows"] == 0
    indexes = INDEX_NPY
    if identical:
        indexes = ("adj_indptr", "rev_indptr", "eks_off")
    elif shared:
        indexes += ("ground_rows", "ground_indptr")
    for nm in indexes:
        # compactmap2: the index arrays decide where every row starts: their crc is checked by every order (about
        # 15 MB); the large arrays were checked by the learner right after it wrote them (status --verify checks all)
        if file_crc(os.path.join(folder, nm + ".npy")) != crcs.get(nm + ".npy"):
            raise ValueError("%s.npy does not match its crc" % nm)
    n, e_adj, e_all, k = meta["n"], meta["adj_entries"], meta["all_entries"], meta["kind_entries"]
    shapes = {"adj_indptr": n + 1, "adj_nbr": e_adj, "adj_w": e_adj,
              "rev_indptr": n + 1, "rev_src": e_adj, "ek_src": k, "ek_dst": k, "ek_kind": k,
              "eks_off": meta["kind_rows"] + 1, "eks_dst": k, "eks_kind": k}
    if not identical:
        shapes["all_indptr"] = n + 1
    if identical:
        if e_adj != e_all or meta["ground_entries"] != 0:
            raise ValueError("identical graphs have different sizes")
    elif shared:
        rows, entries = meta["ground_rows"], meta["ground_entries"]
        shapes.update(ground_rows=rows, ground_indptr=rows+1, ground_nbr=entries, ground_w=entries)
    else:
        shapes.update(all_nbr=e_all, all_w=e_all)
    a = {}
    if "builder_vectors" in meta and (graph_only or (sys.byteorder == "little" and e_adj <= SMALL_REACH_EDGES)):
        import navsnap_delta
        try:
            for nm, ln in shapes.items():
                a[nm] = navsnap_delta.map_vector(os.path.join(folder, nm + ".npy"), meta["builder_vectors"][nm], ln)
        except (ValueError, TypeError, KeyError):
            if graph_only:
                raise
            a.clear()  # Optional builder metadata is not required to read a valid planning array.
    if not a:
        import numpy as np
        for nm, ln in shapes.items():
            arr = np.load(os.path.join(folder, nm + ".npy"), mmap_mode="r")
            if arr.ndim != 1 or arr.shape[0] != ln:
                raise ValueError("%s.npy has %r entries, meta says %d" % (nm, arr.shape, ln))
            a[nm] = arr.view(np.ndarray)
    if int(a["adj_indptr"][-1]) != e_adj or (not identical and int(a["all_indptr"][-1]) != e_all) or \
            int(a["eks_off"][-1]) != k or \
            int(a["rev_indptr"][-1]) != e_adj:
        raise ValueError("an index array does not end at its entry count")
    if not graph_only and len(st.get("gx") or ()) != n:
        raise ValueError("small.pkl holds %d nodes, meta says %d" % (len(st.get("gx") or ()), n))
    st["gadj"] = AdjView(a["adj_indptr"], a["adj_nbr"], a["adj_w"])
    if identical:
        st["gadj_all"] = AdjView(a["adj_indptr"], a["adj_nbr"], a["adj_w"], offsets=st["gadj"]._ip)
    elif shared:
        if int(a["ground_indptr"][-1]) != entries:
            raise ValueError("invalid shared ground entry count")
        extra = AdjView(a["ground_indptr"], a["ground_nbr"], a["ground_w"])
        st["gadj_all"] = SharedGroundView(a["all_indptr"], st["gadj"], a["ground_rows"], extra)
    else:
        st["gadj_all"] = AdjView(a["all_indptr"], a["all_nbr"], a["all_w"])
    st["gekind"] = KindView(a["eks_off"], a["eks_dst"], a["eks_kind"], meta["kind_names"], a["ek_src"], a["ek_dst"],
                            a["ek_kind"])
    rev = RevView(a["rev_indptr"], a["rev_src"])
    return st, rev, time.time() - t0


def verify_all(folder, meta):
    """The crc of every file of a snapshot (reads all of it, about 1.4 GB). None when all fit, else the first misfit."""
    return _verify_files(folder, meta, meta.get("files") or {})


def _verify_files(folder, meta, names):
    crcs = meta.get("crc") or {}
    for fn in sorted(names):
        if fn == "meta.json":
            continue
        try:
            if file_crc(os.path.join(folder, fn)) != crcs.get(fn):
                return "%s does not match its crc" % fn
        except OSError as e:
            return "%s unreadable (%s)" % (fn, e)
    return None


def attach(m, folder, meta, st, rev):
    """The snapshot's products on this NavMap, as its first build would have left them."""
    snap = m.__dict__["_snap"]
    st = {key:value for key,value in st.items() if key not in WALL_COUNTERS}
    # Planning can create these indexes even when small.pkl has no entry for them.
    # Detach them with their source lists before comparing the next build's settings.
    keys = set(st) | set(GRAPH_ATTRS) | {"_reach_cache", "_ep_grid", "_ppbb", "_fold_cache"}
    pre = dict((k, m.__dict__[k]) for k in keys if k in m.__dict__)
    m.__dict__.update(st)
    m.__dict__["_held"] = False
    # goal_reach_set's reversed lists for this build state (the same lists it would make by walking all 30 million
    # edges once; its key holds only the build generation and the graph objects)
    m.__dict__["_reach_cache"] = {"key": m._reach_key(False, False), "radj": rev, "of": {}}
    snap["attached"] = {"folder": folder, "attrs": sorted(keys), "pre": pre, "gen": meta.get("build_gen", 0)}
    navmap.gc_after_build()     # as after a build: the loaded objects leave the collector's sight
    return m


def _detach(m):
    """Takes the snapshot off the NavMap (before a full load and build of the files). Returns the objects taken off
    (the caller keeps them alive until the build is done, so that no memo keyed by object ids can match a new object)."""
    snap = m.__dict__["_snap"]
    snap.pop("local_ground", None)
    att = snap.get("attached")
    snap["attached"] = None
    if not att:
        return []
    old = [m.__dict__.pop(k, None) for k in att["attrs"]]
    for k, v in att["pre"].items():
        m.__dict__[k] = v
    m.__dict__["_built"] = False
    m.__dict__["_held"] = False
    m.__dict__["_build_gen"] = att["gen"]       # the next build is the next generation, as in today's process
    return old


def attached(m):
    return bool((m.__dict__.get("_snap") or {}).get("attached"))


def mode_on(m):
    return m.__dict__.get("_snap") is not None


# ---------------------------------------------------------------------------------------------------------------
# the lock: one process holding (or loading) the full map at a time (orders that load it, the learner)
# ---------------------------------------------------------------------------------------------------------------
def _lock_path(m):
    return os.path.normcase(os.path.realpath(os.path.join(cache_dir(m), LOCK)))


def _read_lock(p, *, strict=False):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return None
    except OSError:
        if strict:
            raise
        return None


def _alive(info):
    """True when the process named in a lock file still runs (the same process: its start time fits)."""
    if not info:
        return False
    try:
        import psutil
        pid = int(info.get("pid"))
        if not psutil.pid_exists(pid):
            return False
        pr = psutil.Process(pid)
        return pr.create_time() <= float(info.get("t", 0)) + 2.0
    except ImportError:
        return time.time() - float(info.get("t", 0)) < 1800
    except psutil.AccessDenied:
        return True
    except Exception:       # noqa - gone, or not ours to look at
        return False


def lock_holder(m):
    """The lock file's content when its process is alive (and not this one), else None."""
    info = _read_lock(_lock_path(m))
    if info and int(info.get("pid", -1)) != os.getpid() and _alive(info):
        return info
    return None


def _claim_guard(f):
    """Nonblocking kernel lock on a stable file; closing f also releases it after a crash."""
    import errno
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            return False
        raise


_local_lock = threading.RLock()
_exclusive_claims = {}


def take_lock(m, role):
    """Allow same-process reuse, but only a single unshared foreground claim can be released early."""
    p = _lock_path(m)
    snap = _state(m)
    token = snap.setdefault("_claim_token", object()) if snap is not None and role != "learner" else None
    with _local_lock:
        ok = _claim_file(p, role, token)
        if ok and _exclusive_claims.get(p) is not token:
            _exclusive_claims.pop(p, None)
        return ok


def _claim_file(p, role, token):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    info = _read_lock(p)
    if info and _alive(info):
        return int(info.get("pid", -1)) == os.getpid()
    # Never replace/unlink this guard: all contenders must lock the same underlying file.
    with open(p + ".claim", "a+b") as guard:
        if not _claim_guard(guard):
            return False
        try:
            info = _read_lock(p, strict=True)
        except PermissionError:
            return False
        if info and _alive(info):
            return int(info.get("pid", -1)) == os.getpid()
        try:
            if info is None and time.time() - os.path.getmtime(p) < 5.0:
                return False  # A legacy writer may not have finished publishing its owner yet.
            os.remove(p)
        except FileNotFoundError:
            pass
        except PermissionError:
            return False
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "role": role, "t": time.time(), "since": stamp(), "phase": "start",
                       "phase_since": stamp(), "phase_t": time.time()}, f)
        import atexit
        if token is not None:
            _exclusive_claims[p] = token
        else:
            _exclusive_claims.pop(p, None)
        atexit.register(release_lock, p)
        return True


def set_phase(m, phase):
    """compactmap2: the learner's phase in its lock file (start / memwait / load / write / save / reload), so that a
    waiting order knows whether it is nearly done. Only while this process holds the lock; never raises."""
    p = _lock_path(m)
    try:
        info = _read_lock(p)
        if not info or int(info.get("pid", -1)) != os.getpid():
            return False
        info.update({"phase": phase, "phase_since": stamp(), "phase_t": time.time()})
        tmp = p + ".ph%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(info, f)
        for _k in range(10):
            try:
                os.replace(tmp, p)
                return True
            except OSError:
                time.sleep(0.1)
        os.remove(tmp)
    except Exception:       # noqa - the phase is a hint only
        pass
    return False


def release_lock(p):
    with _local_lock:
        info = _read_lock(p)
        if info and int(info.get("pid", -1)) == os.getpid():
            try:
                os.remove(p)
            except OSError:
                return
        _exclusive_claims.pop(p, None)


def _release_unused_claim(m):
    snap = _state(m)
    token = snap.get("_claim_token")
    p = _lock_path(m)
    with _local_lock:
        if token is not None and _exclusive_claims.get(p) is token:
            release_lock(p)
        snap["heavy"] = False


def end_learner(m, log, info=None, late_too=False):
    """A learner holding the lock is ended (its snapshot is written to a temporary folder first and its cache save to
    build_v1.pkl.tmp<pid>, each put in place by one rename, so nothing half-written is ever used). Only a process
    whose command line is navsnap.py learn, and (unless late_too) never while it writes its snapshot or saves the
    build cache. True when the lock is free afterwards."""
    info = info or lock_holder(m)
    if info is None:
        return True
    if info.get("phase") in LATE_PHASES and not late_too:
        return False
    try:
        import psutil
        pr = psutil.Process(int(info["pid"]))
        argv = pr.cmdline()
        expected = os.path.normcase(os.path.realpath(__file__))
        if (info.get("role") != "learner" or not _alive(info) or len(argv) < 6 or argv[1] != "-B"
                or os.path.normcase(os.path.realpath(argv[2])) != expected
                or argv[3:6] != ["learn", "--map", str(m.mapid)]):
            log("compact map: the lock is held by pid %s, not a learner: left alone" % info["pid"])
            return False
        _menu_check(m)
        pr.terminate()
        if (_state(m) or {}).get("menu_stop") is None:
            pr.wait(20)
        else:
            # The owning process still has its own lock until it exits. A cancelled
            # menu need not wait for Windows to finish reclaiming the other process.
            deadline = time.monotonic() + 20.
            while True:
                _menu_check(m)
                try:
                    pr.wait(min(.1, max(0., deadline - time.monotonic())))
                    break
                except psutil.TimeoutExpired:
                    if time.monotonic() >= deadline:
                        raise
        log("compact map: the background learner (pid %s, %s) was ended: this order needs the full map now" % (
            info["pid"], info.get("phase", "?")))
        return True
    except Exception as e:      # noqa
        _menu_check(m)
        log("compact map: the background learner could not be ended (%s: %s)" % (type(e).__name__, e))
        return False


def _holder_text(info):
    return "%s pid %s (%s for %.0f s)" % (info.get("role", "?"), info.get("pid"), info.get("phase", "?"),
                                          max(0.0, time.time() - float(info.get("phase_t") or info.get("t") or 0)))


def _publication_stamp(m):
    """Watch for replacement without keeping the pointer open while a Windows writer renames it."""
    try:
        stat = os.stat(os.path.join(cache_dir(m), POINTER))
        return stat.st_ino, stat.st_mtime_ns, stat.st_size
    except OSError:
        return None


def _wait_window(snap, writing):
    return snap["wait_left"] + (snap.get("late_left", LATE_EXTRA_S) if writing else 0.)


def _charge_wait(snap, elapsed):
    base = snap["wait_left"]
    snap["wait_left"] = max(0., base - elapsed)
    if elapsed > base:
        snap["late_left"] = max(0., snap.get("late_left", LATE_EXTRA_S) - (elapsed - base))


def _menu_check(m):
    stop = (_state(m) or {}).get("menu_stop")
    if stop is not None:
        stop.check()


def _menu_pause(m, seconds):
    """Poll only the stop files during a wait. Do not repeat the process scan."""
    stop = (_state(m) or {}).get("menu_stop")
    if stop is None:
        time.sleep(seconds)
        return
    end = time.monotonic() + seconds
    while True:
        stop.check()
        remaining = end - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(.05, remaining))


def _owner_stamp(m):
    # set_phase replaces the lock; normal exit removes it even if no pointer was
    # published. A change merely requests the usual owner/identity check.
    if not hasattr(m, "cache_path"):
        return None
    try:
        st = os.stat(os.path.join(cache_dir(m), LOCK))
        return st.st_ino, st.st_mtime_ns, st.st_size
    except OSError:
        return None


def _menu_read(m, func, *args):
    stop = (_state(m) or {}).get("menu_stop")
    return stop.read(func, *args) if stop is not None else func(*args)


def _wait_learner_done(m, why, fits=None, can_take_over=None):
    """compactmap2: the order's first build found the snapshot stale while a learner holds the lock: wait for that
    learner (it is making the next snapshot) within the order's one budget, while it works (load ... save). A learner
    that makes nothing soon (start, memwait) or any other holder is not waited for here. True when the learner
    finished or its snapshot fits. Recheck fitness on entry, publication and phase changes, and periodically.
    If this order was waiting for builder memory, let it take over once enough memory becomes available."""
    snap = m.__dict__["_snap"]
    info = lock_holder(m)
    if info is None or info.get("role") != "learner" or info.get("phase") in IDLE_PHASES:
        return False
    t0 = time.monotonic()
    last = 0.0
    ph_last, t_fit = None, t0
    pointer = _publication_stamp(m) if fits else None
    next_owner_check = t0
    owner_stamp = None
    _say(m, "compact map: the snapshot is out of date (%s) and the background learner is making the next one: "
            "waiting for it (%s; at most %.0f s)" % (why, _holder_text(info), snap["wait_left"]))
    while True:
        _menu_check(m)
        now = time.monotonic()
        el = now - t0
        current_pointer = _publication_stamp(m) if fits else None
        changed = current_pointer != pointer
        pointer = current_pointer
        owner_now = _owner_stamp(m)
        check_owner = changed or now >= next_owner_check or owner_now != owner_stamp
        owner_stamp = owner_now
        if check_owner:
            info = lock_holder(m)
            next_owner_check = now + 1.
        if info is None:
            _charge_wait(snap, el)
            _say(m, "compact map: the background learner finished after %.0f s" % el)
            return True
        if fits is not None and (changed or info.get("phase") != ph_last or now - t_fit >= 5.0):
            ph_last, t_fit = info.get("phase"), now
            try:
                ok_ = fits()
            except Exception:       # noqa - a failed look: wait on
                ok_ = False
            if ok_:
                _charge_wait(snap, el)
                _say(m, "compact map: the background learner's new snapshot is there after %.0f s (%s)" % (
                    el, _holder_text(info)))
                return True
        late = info.get("phase") in LATE_PHASES
        remaining = _wait_window(snap, late) - el
        if (info.get("role") != "learner" or info.get("phase") in IDLE_PHASES or remaining <= 0 or
                (can_take_over is not None and check_owner and can_take_over())):
            _charge_wait(snap, el)
            return False
        if el - last >= SAY_EVERY_S:
            last = el
            _say(m, "compact map: still waiting for the background learner (%.0f s; %s)" % (el, _holder_text(info)))
        # Only file stamps and stop flags are polled at this rate.
        _menu_pause(m, min(.1 if fits else 1., remaining))


def _state(m):
    """The compact-map state dict of this NavMap: enable() (an order) or enable_lock_only() (any other command)."""
    d = m.__dict__
    return d.get("_snap") if d.get("_snap") is not None else d.get("_snaplock")


def _lock_for_full_load(m, mid=False, eager=False, rival_fn=None, departure_attrs=None, builder_gb=None,
                        wait_for_snapshot=None):
    """compactmap2: before an order loads the full map: the lock, always. Waits within the order's one budget
    (compact_learner_wait_s, shared with any wait at the first build); a learner that is not writing or saving is ended
    at once when it makes nothing soon (start / memwait), else after the budget; a learner that writes or saves is
    waited for up to LATE_EXTRA_S more. mid (a build in the middle of an order, after a leg changed the inputs): any
    learner is ended at once (the snapshot it makes no longer fits the files the leg just wrote; the character is
    standing). Any other holder (another order) is waited for within the budget. When the lock cannot be had, the
    order ends like a stop file (the driver's Stopped, one plain line), never loading the map beside the other
    holder. At an incremental menu departure, return False if a learner just published a usable snapshot;
    otherwise the verified learner yields its lock to the foreground builder.
    compactmap2 fix round 2: eager (enable_lock_only: corpserun and every other command that loads the full map with
    the switch on): a learner that is not writing or saving is ended at once. After the lock is taken, another process
    that holds or loads a full map without the lock (rivals(): e.g. navmap.py stats, a driver with the switch off by
    the environment) is waited for within the same budget; then the order stops the same way."""
    snap = _state(m)
    if snap.get("heavy"):
        return True
    rival_fn = rival_fn or snap.get("rival_fn") or rivals
    started = t0 = time.monotonic()
    last = -SAY_EVERY_S
    first = True
    checked = object()
    while True:
        _menu_check(m)
        if take_lock(m, snap.get("role", "order")):
            break
        if wait_for_snapshot is not None and wait_for_snapshot():
            return False
        info = lock_holder(m)
        el = time.monotonic() - t0
        if info is None:
            if el >= snap["wait_left"]:
                _charge_wait(snap, el)
                _refuse(m, snap, "an unidentified map lock", time.monotonic() - started)
            _menu_pause(m, min(.25, snap["wait_left"] - el))
            continue
        is_learner = info.get("role") == "learner"
        preparing = not mid and info.get("role") == "preflight"
        if preparing and departure_attrs is not None:
            # A menu helper can still be retiring its old graph. The immutable new
            # generation is usable as soon as the pointer and the order inputs match.
            stamp_now = _publication_stamp(m)
            if checked != stamp_now:
                checked = stamp_now
                if _snapshot_for_order(m, departure_attrs)[2] is None:
                    _charge_wait(snap, time.monotonic() - t0)
                    return False
        late = info.get("phase") in LATE_PHASES
        if wait_for_snapshot is not None and is_learner and info.get("phase") not in IDLE_PHASES:
            if el < _wait_window(snap, late):
                _charge_wait(snap, el)
                _wait_learner_done(m, "the previous order is updating the map", wait_for_snapshot)
                if wait_for_snapshot():
                    return False
                t0 = time.monotonic()
                continue
            if not late:
                # A cold menu order must be able to take over before interrupting the only publisher.
                _check_cold_memory(m, False)
        departure = departure_attrs is not None and is_learner
        if departure:
            def fits():
                return _snapshot_for_order(m, departure_attrs)[2] is None
            if fits():
                _say(m, "compact map: the new snapshot is ready; continuing while the learner finishes")
                return False
            if builder_gb is not None and info.get("phase") not in IDLE_PHASES and not _builder_fits_memory(builder_gb):
                # A publisher can still supply an immutable graph even if this order cannot run its own builder.
                _charge_wait(snap, el)
                finished = _wait_learner_done(m, "insufficient memory for foreground rebuilding", fits,
                                              lambda: _builder_fits_memory(builder_gb))
                if fits():
                    return False
                latest = lock_holder(m)
                if (not finished and snap["wait_left"] <= 0 and latest and latest.get("role") == "learner" and
                        latest.get("phase") not in IDLE_PHASES and not _builder_fits_memory(builder_gb)):
                    _refuse(m, snap, _holder_text(latest), time.monotonic() - started)
                t0 = time.monotonic()
                continue
        if is_learner and (mid or departure or (not late and (eager or info.get("phase") in IDLE_PHASES or
                                                 el >= snap["wait_left"]))):
            if end_learner(m, lambda s: _say(m, s), info, late_too=mid or departure):
                continue
        if first:
            first = False
            _say(m, "compact map: the full map must be loaded, but %s holds it: waiting (at most %.0f s)" % (
                _holder_text(info), _wait_window(snap, is_learner and late)))
        remaining = _wait_window(snap, is_learner and late) - el
        if remaining <= 0:
            _charge_wait(snap, el)
            _refuse(m, snap, _holder_text(info), time.monotonic() - started)
        if el - last >= SAY_EVERY_S:
            last = el
            _say(m, "compact map: still waiting for %s (%.0f s)" % (_holder_text(info), el))
        _menu_pause(m, min(.05 if preparing else 1., remaining))
    # A cancellation can arrive before the first rival scan or while waiting
    # after it. The exclusive token is still unused until the scan succeeds.
    try:
        _wait_for_rivals(m, snap, rival_fn, started, t0)
    except BaseException:
        _release_unused_claim(m)
        raise
    snap["heavy"] = True
    if time.monotonic() - t0 > 0.5:
        _charge_wait(snap, time.monotonic() - t0)
    return True


def _wait_for_rivals(m, snap, rival_fn, started, t0):
    last = -SAY_EVERY_S
    t1 = time.monotonic()
    while True:
        _menu_check(m)
        try:
            rv = rival_fn(())
        except Exception:       # noqa - a failed look is no reason to stop
            rv = []
        _menu_check(m)
        el = time.monotonic() - t0
        if not rv:
            break
        txt = "; ".join("pid %d %.1f GB %s" % q for q in rv)
        if el >= snap["wait_left"]:
            snap["wait_left"] = 0.0
            _refuse(m, snap, "another process (%s)" % txt, time.monotonic() - started)
        if time.monotonic() - t1 - last >= SAY_EVERY_S:
            last = time.monotonic() - t1
            _say(m, "compact map: the full map must be loaded, but another process holds one (%s): waiting (at most "
                    "%.0f s more)" % (txt, snap["wait_left"] - el))
        _menu_pause(m, min(2., snap["wait_left"] - el))


def _refuse(m, snap, holder, el):
    msg = ("compact map: the full map is needed now, but %s still holds it after %.0f s; this order stops "
           "here so that two full maps are never loaded at once. Start the order again in a minute." % (holder, el))
    _say(m, msg)
    # We may have obtained the map file before detecting a legacy process without a lock.
    _release_unused_claim(m)
    if not getattr(m, "built_once", False):
        snap["tried"] = False
    exc = snap.get("stopped") or RuntimeError
    raise exc(msg)


def enable_lock_only(m, log, cfg=None, stopped=None):
    """compactmap2 fix round 2: for every driver command other than go / visit / campaign (corpserun above all: the menu
    offers it right after a HARD STOP dead, when the background learner has just started) with the switch on: the map
    is used as today (no snapshot), but its full load takes the lock first (_lock_for_full_load, eager: a learner that
    is not writing or saving is ended at once; one that is, is waited for up to LATE_EXTRA_S; any other holder within
    compact_learner_wait_s; then the command stops with the driver's Stopped and one plain line). Nothing else
    changes (the command saves the build cache at its end as today)."""
    cfg = cfg or {}
    wait_s = float(cfg.get("compact_learner_wait_s", LEARNER_WAIT_S))
    m.__dict__["_snaplock"] = {"log": log, "cfg": cfg, "wait_s": wait_s, "wait_left": wait_s, "events": [],
                               "stopped": stopped, "role": "command"}
    cls = type(m)

    def build(quiet=True, full=False):
        _lock_for_full_load(m, eager=True)
        _check_cold_memory(m, full)
        return cls.build(m, quiet, full)
    m.__dict__["build"] = build
    return m


# ---------------------------------------------------------------------------------------------------------------
# the driver's hooks (installed on one NavMap by enable(); nothing changes when the switch is off)
# ---------------------------------------------------------------------------------------------------------------
def enable(m, log, outdir, cfg=None, stopped=None):
    """Compact-map mode for this NavMap of an order: use a matching snapshot, or rebuild supported observations
    against its mapped graph when incremental handoff is enabled. Other changes use the ordinary build. The
    build cache is never written by the order (the background learner does it, after the order). stopped: the
    exception class the driver ends an order with on a stop file (raised when the full map cannot be had)."""
    cfg = cfg or {}
    wait_s = float(cfg.get("compact_learner_wait_s", LEARNER_WAIT_S))
    m.__dict__["_snap"] = {"log": log, "outdir": outdir, "attached": None, "tried": False, "cfg": cfg,
                           "wait_s": wait_s, "wait_left": wait_s, "events": [], "stopped": stopped,
                           "autosave0": bool(getattr(m, "build_cache_autosave", False))}
    m.build_cache_autosave = False
    cls = type(m)

    def build(quiet=True, full=False):
        m._snap.pop("local_ground", None)
        try:
            return _build(m, cls, quiet, full)
        except Exception:
            # A failed restore rolls back its map products. Give its unused claim back before a retry.
            if m.__dict__.get("_build_incomplete"):
                m.built = False
            elif _state(m).get("heavy") and not getattr(m, "built_once", False):
                _release_unused_claim(m)
                _state(m)["tried"] = False
            raise

    def refresh_late(closed=False, graph=False):
        if attached(m):
            # The attached graph is immutable. Let the caller invalidate it; the next build consumes the observation.
            return False
        return cls.refresh_late(m, closed, graph)

    def save_build_cache():
        if attached(m) or m.__dict__["_snap"].get("incremental"):
            return None
        return cls.save_build_cache(m)

    def reachable_nodes(start, r=3.0):
        # compactmap2 fix round 3: navmap.NavMap.reachable_nodes line for line (ensure, nearest node within r, the
        # same memo _reach_memo keyed by the gx object), only the walk itself is AdjView.reach on the arrays. Once the
        # snapshot is off (a full load), today's method as it is.
        m.ensure()
        g = m.__dict__.get("gadj")
        if not callable(getattr(g, "reach", None)):
            return cls.reachable_nodes(m, start, r)
        sx, sy = m.to_yd(*start)
        near = m.nodes_near(sx, sy, r)
        if not near:
            return set()
        rm = m.__dict__.get("_reach_memo")
        if rm is None or rm[0] is not m.gx:
            rm = m._reach_memo = (m.gx, {})
        hit = rm[1].get(near[0][1])
        if hit is not None:
            return hit
        seen = g.reach(near[0][1])
        rm[1][near[0][1]] = seen
        return seen
    if getattr(m, "mapid", None) == 1453 and hasattr(cls, "level_pieces") and hasattr(cls, "_level_check"):
        import navsnap_floor
        navsnap_floor.install(m)
        import navroute_rows
        import navsnap_delta
        navroute_rows.install(m, AdjView, navsnap_delta.PlanRows, kind_type=KindView)
        import navsmallreach
        navsmallreach.install(m, AdjView, RevView)
    m.__dict__["build"] = build
    m.__dict__["refresh_late"] = refresh_late
    m.__dict__["save_build_cache"] = save_build_cache
    m.__dict__["reachable_nodes"] = reachable_nodes
    return m


def _say(m, msg):
    snap = _state(m) or {}
    snap.setdefault("events", []).append(msg)
    try:
        lg = snap.get("log")
        if lg is not None:
            lg(msg)
        else:
            print(msg)
    except Exception:       # noqa - a log line never stops an order
        pass


@contextmanager
def _mapped_refresh_only(m):
    """Keep both checkpoint deserialization and fresh edge-table allocation out of a restricted refresh."""
    original = m._side_clearance
    def partial_clearance(*args, idx=None, out=None, **kwargs):
        # NavMap requests full clearance immediately before constructing fresh edge tables from scratch.
        if idx is None or out is None:
            raise ValueError("the graph requires a full rebuild")
        return original(*args, idx=idx, out=out, **kwargs)

    def deny_load(*args, **kwargs):
        raise ValueError("the graph requires the full build cache")

    missing = object()
    old_load = vars(m).get("load_build_cache", missing)
    m._side_clearance, m.load_build_cache = partial_clearance, deny_load
    try:
        yield
    finally:
        m._side_clearance = original
        if old_load is missing:
            del m.load_build_cache
        else:
            m.load_build_cache = old_load


def _try_incremental_build(m, cls, quiet, mid=False, learner=False, mapped_budget=None, visit=False):
    if os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") != "1" or (
            not learner and os.environ.get("NAVDRIVE_MENU_HANDOFF") != "1"):
        return None
    for _ in range(2):
        result = _incremental_attempt(m, cls, quiet, mid, learner, mapped_budget, visit)
        if result is not _SNAPSHOT_CHANGED:
            return result
        if learner:
            return None  # The worker rechecks the admission conditions before doing more work.
        _say(m, "compact map: inputs or checkpoint changed during incremental planning")
    return None  # The ordinary build checks both its memory budget and the final input signature.


def _incremental_attempt(m, cls, quiet, mid, learner, mapped_budget, visit=False):
    initial = m.__dict__.copy()
    prefetched = mid and not learner and "walk_builder" in m._snap
    restored = _restore_incremental(m, mid, learner, mapped_budget)
    if restored is _ATTACHED_ON_HANDOFF:
        return m.build_info
    if restored is None or restored is _SNAPSHOT_CHANGED:
        return restored
    committed = False
    try:
        plan, snapshot_guards, signature, checkpoint = restored
        mapped_only = mapped_budget is not None or (learner and "_changed_hazard_cells" in vars(m))
        with _mapped_refresh_only(m) if mapped_only else nullcontext():
            if plan:
                import navsnap_delta
                # NavMap updates edge kinds in insertion order. Replay the saved order boundary before the new rows.
                with navsnap_delta.checkpoint_inputs(m, plan, snapshot_guards):
                    cls.build(m, quiet, False)
            # All inputs are still folded by the ordinary builder. Only an exact
            # street repeat may defer adding parallel edges to this temporary view.
            # Never change checkpoint replay, the learner or an explicit full build.
            street = (not learner and not plan and not mapped_only and m.mapid == 1453
                      and (visit or (mid and m._snap.get("street_leg")))
                      and os.environ.get("NAVMAP_FULL_BUILD") != "1")
            collect = roads = nullcontext()
            if prefetched:
                import navleg_read
                collect = navleg_read.collect_new_products(m)
            if street:
                import navleg_road
                roads = navleg_road.existing_streets(m)
            with collect, roads:
                info = cls.build(m, quiet, False)
        if m._input_sig() != signature or cache_stat(m) != checkpoint:
            return _SNAPSHOT_CHANGED
        committed = True
        return info
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, AttributeError, AssertionError, OSError) as exc:
        _say(m, "compact map: incremental build unavailable (%s)" % exc)
    finally:
        if not committed:
            m.__dict__.clear()
            m.__dict__.update(initial)
            if not learner:
                m.__dict__["_snap"].pop("incremental", None)
                m.__dict__["_snap"].pop("pending_lines", None)
    return None


_SNAPSHOT_CHANGED = object()
_ATTACHED_ON_HANDOFF = object()


def _build(m, cls, quiet, full):
    snap = m.__dict__["_snap"]
    step = snap.pop("step_refresh", None)
    if snap.get("attached"):
        _lock_for_full_load(m, mid=True)    # compactmap2: before taking the snapshot off (a refusal leaves it on)
        old = _detach(m)
        if not full:
            try:
                if step is not None:
                    import navstreetview
                    info = navstreetview.try_attach(m, step=step)
                    if info is not None:
                        _release_unused_claim(m)
                        _say(m, "compact map: updated step costs before replanning the next leg")
                        return info
                info = _try_incremental_build(m, cls, quiet, mid=True)
            finally:
                snap.pop("last_walk_hold", None)
                snap.pop("street_leg", None)
            if info is not None:
                return info
        snap.pop("street_leg", None)
        _say(m, "compact map: the map changed during this order; checking the full build")
        if "walk_builder" in snap:
            import navleg_read
            navleg_read.discard(m)
        return _full_build(m, cls, quiet, full, old)
    if not snap.get("tried"):
        snap["tried"] = True
        if not full:
            pointer = _pointer_contents(m)
            info = _planning_source(m, cls, quiet)
            if info is not None:
                return info
            attrs = pre_attrs(m)
            locked = _lock_for_full_load(m, wait_for_snapshot=lambda: _snapshot_for_order(m, attrs)[2] is None)
            if not locked or _pointer_contents(m) != pointer:
                try:
                    info = _planning_source(m, cls, quiet)
                except MemoryError:
                    _release_unused_claim(m)
                    raise
                if info is not None:
                    return info
    return _full_build(m, cls, quiet, full, None)


def _pointer_contents(m):
    # Atomic publication replaces a tiny JSON file, including after a checkpoint save.
    try:
        with open(os.path.join(cache_dir(m), POINTER), "rb") as f:
            return f.read(4096)
    except OSError:
        return None


def _planning_source(m, cls, quiet):
    driver = m._snap.pop("repeat_visit", None)
    visit = False
    if driver is not None:
        import navlastwalk
        try:
            visit = navlastwalk.single_visit(m, driver)
            if visit:
                import navready
                ready = navready.try_attach(m)
                if ready is not None:
                    return ready
            pending = navlastwalk.prepare(m, driver, pre_attrs(m))
        except (KeyError, TypeError, OSError, ValueError):
            pending = None
        if pending:
            result = _try_attach(m, pending)
            if result is not None and result is not _SNAPSHOT_CHANGED:
                return result
    if m._snap.get("street_order"):
        import navstreetview
        result = navstreetview.try_attach(m)
        if result is not None:
            return result
    for _ in range(2):
        info = _try_incremental_build(m, cls, quiet, visit=visit)
        if info is not None:
            return info
        info = _try_attach(m)
        if info is _SNAPSHOT_CHANGED:
            continue
        if info is not None and _state(m).get("heavy"):
            _release_unused_claim(m)
        return info
    return None


def _builder_fits_memory(required):
    try:
        free = _free_gb()
    except OSError:
        return False
    return free is not None and math.isfinite(free) and free >= required


def _order_side_clearance(m, *args, idx=None, out=None, **kw):
    import navsnap_delta
    # NavMap can discover that a mapped base is unusable after it has read the current inputs.
    if idx is None or out is None:
        _check_cold_memory(m, True)
    return navsnap_delta.open_side_clearance(m, *args, idx=idx, out=out, **kw)


def mid_attrs(m, meta):
    # Detaching restored the original build inputs. Query memos and the generation only describe the old graph.
    # Avoid repr() on those potentially large structures. A new, unrecognised setting takes the ordinary path.
    keys = meta.get("pre_attrs")
    if not isinstance(keys, dict):
        return None
    # A visit also records stand diagnostics, nearby closures and the number of observations
    # written. Keep them for the driver. File signatures and prefix checks still cover the rows.
    transient = {"_build_gen", "_reach_memo", "_simp_idx", "_lad_memo", "_lvc_memo", "_trust_cache",
                 "_fp_fx_memo", "_obs_dedup", "_pm_spread", "last_needs_demo", "reach_builds",
                 "level_side_hops", "stand_search_info", "near_side_skipped", "obs_counts"}
    attrs = {}
    for k, v in vars(m).items():
        if k in keys:
            attrs[k] = repr(v)
        elif k not in SKIP_ATTRS and k not in transient and not callable(v):
            return None
    return attrs


def _restore_incremental(m, mid=False, learner=False, mapped_budget=None):
    import navsnap_delta
    folder, meta, why = current(m)
    if why or navsnap_delta.FILENAME not in meta.get("files", {}):
        return None
    try:
        old = {name: (size, stamp) for name, size, stamp in meta["inputs"]}
        old_cells = {name: (size, stamp) for name, size, stamp in meta["cell_sig"]}
    except (TypeError, ValueError, KeyError):
        return None
    sig = m._input_sig()
    if sig is None:
        return None
    now = {name: (size, stamp) for name, size, stamp in sig}
    changed = {name for name in old.keys() | now.keys() if old.get(name) != now.get(name)}
    if "nogo.tsv" in changed:
        from navshape_delta import expected
        if not expected(m, meta):
            return None
    held_folder = m._snap.get("last_walk_hold") if mid and not learner else None
    if not changed and (not held_folder or folder == held_folder):
        return None
    if not changed <= navsnap_delta.LOCAL_INPUTS:
        return None
    # The local builder consumes logged additions. A removed/truncated input takes the ordinary path.
    if any(name not in now or (name in old and now[name][0] < old[name][0]) for name in changed):
        return None
    cs = cache_stat(m)
    if changed == {COVER_LOG} and not mid and not learner and cache_fits(meta, cs):
        return None  # The immutable graph can be attached with current coverage from the log.
    plan = ()
    if not cache_fits(meta, cs):
        plan = navsnap_delta.checkpoint_plan(m, old, sig) if cs is not None else None
        if plan is None:
            return None
        small = navsnap_delta.INTERMEDIATE_SMALL_CACHE_BYTES if plan else navsnap_delta.MATCHED_SMALL_CACHE_BYTES
        if plan and not learner and small < cs[0] <= 2 * small:
            # The 33.5 MiB replay saved 169 MiB but cost 0.21 s at departure. Prefer latency with spare RAM.
            try:
                free = _free_gb()
            except OSError:
                free = None
            if free is not None and free >= LEARN_ABORT_FREE_GB:
                return None
        if cs[0] <= small:
            return None
        if plan and (not m.build_cache_enabled or os.environ.get("NAVMAP_FULL_BUILD") == "1"):
            return None
    if mid:
        attrs = mid_attrs(m, meta)
        if attrs is None:
            return None
    else:
        attrs = pre_attrs(m)
    if why_stale(m, folder, meta, attrs, check_inputs=False, verified_cache=cs) is not None:
        return None
    if not changed:
        # The previous learner can finish between validation and the start of the long walk.
        # We already have the claim and checked the driver's current configuration above.
        result = _try_attach(m, restored_attrs=attrs)
        if result is None or result is _SNAPSHOT_CHANGED:
            return result
        _release_unused_claim(m)
        return _ATTACHED_ON_HANDOFF
    cells = {name: (size, stamp) for name, size, stamp in m._cell_sig()}
    if any(cells.get(k) != old_cells.get(k) for k in (old_cells.keys() | cells.keys()) - changed):
        return None
    required = None
    if not learner and m.mapid == 1453:
        # The edge arrays are mapped, but read_base still expands the folded recordings and node dictionaries.
        input_bytes = sum(size or 0 for _, size, _ in sig)
        required = max(meta["files"][navsnap_delta.FILENAME] / 2**30,
                       LEARN_ABORT_FREE_GB * input_bytes / STORMWIND_INPUT_BYTES)
    if not learner and not _lock_for_full_load(m, departure_attrs=None if mid else attrs, builder_gb=required):
        return None
    if not mid and not learner:
        # The previous trip can publish and release the lock after we validated its older builder.
        latest, _, _ = current(m)
        if latest and latest != folder:
            result = _try_attach(m)
            if result is _SNAPSHOT_CHANGED:
                return result
            if result is not None:
                _release_unused_claim(m)
                return _ATTACHED_ON_HANDOFF
            if m._input_sig() != sig or cache_stat(m) != cs:
                return _SNAPSHOT_CHANGED
            # A bad publication does not invalidate the already checked source.
    if required is not None and mid and "walk_builder" in m._snap and not _builder_fits_memory(required):
        # Release a speculative allocation before the ordinary memory check. Never let it force a cold build.
        import navleg_read
        navleg_read.discard(m)
    if required is not None and not _builder_fits_memory(required):
        _say(m, "compact map: insufficient available memory for the incremental builder (need %.1f GiB)" % required)
        return None
    try:
        if learner:
            # read_base verifies the builder on the same descriptor it deserializes.
            error = _verify_files(folder, meta, meta["files"].keys() - {navsnap_delta.FILENAME})
            if error is not None:
                raise ValueError(error)
        if mapped_budget is not None:
            free = _free_gb()
            if free is None or not math.isfinite(free) or free < _mapped_refresh_budget(m, folder, meta, *mapped_budget):
                return None
        snapshot_guards = {}
        state = (_menu_read(m, navsnap_delta.read_base, m, folder, meta, snapshot_guards) if plan
                 else _menu_read(m, navsnap_delta.read_base, m, folder, meta))
        if learner and m.mapid == 1453 and not plan and isinstance(state.get("gadj"), navsnap_delta.PlanRows):
            import navready
            state["gadj"].ready_source = (navready.signature(folder, meta), navready.graph_stats(folder, meta))
        if "nogo.tsv" in changed:
            from navshape_delta import added_hazard_cells
            if added_hazard_cells(m, state["_gr"]["shapes"], m.read_nogo()) is None:
                return None
        if m._input_sig() != sig or cache_stat(m) != cs:
            return _SNAPSHOT_CHANGED
    except (OSError, EOFError, KeyError, TypeError, ValueError, pickle.PickleError) as exc:
        _say(m, "compact map: incremental base unavailable (%s)" % exc)
        return None
    m.__dict__.update(state)
    if "nogo.tsv" in changed:
        from navshape_delta import mapped_hazard_cells
        m._changed_hazard_cells = mapped_hazard_cells.__get__(m)
    clearance = _order_side_clearance if not learner and m.mapid == 1453 else navsnap_delta.open_side_clearance
    m.__dict__["_side_clearance"] = clearance.__get__(m)
    m.__dict__["goal_reach_set"] = navsnap_delta.goal_reach_set.__get__(m)
    m.__dict__["_lad_hops"] = navsnap_delta.level_hops.__get__(m)
    if not learner:
        m.__dict__["_snap"]["incremental"] = True
    _say(m, "compact map: rebuilding changed observations from the mapped graph")
    return plan, snapshot_guards, sig, cs


def _check_cold_memory(m, full):
    """Check a cold Stormwind build using file sizes only, after the previous holder has left."""
    if m.mapid != 1453 or (getattr(m, "built_once", False) and not full
                           and os.environ.get("NAVMAP_FULL_BUILD") != "1" and m.build_cache_enabled):
        return
    cs = cache_stat(m)
    sig = m._input_sig()
    ratios = []
    if cs and cs[0]:
        ratios.append(cs[0] / STORMWIND_CACHE_BYTES)
    if sig is not None:
        ratios.append(sum(size or 0 for _, size, _ in sig) / STORMWIND_INPUT_BYTES)
    needed = STORMWIND_ORDER_GB * max(ratios, default=1.0)
    try:
        free = _free_gb()
    except OSError:
        free = None
    if free is not None and math.isfinite(free) and free >= needed:
        return
    available = "%.1f GiB" % free if free is not None and math.isfinite(free) else "unknown"
    msg = ("compact map: available memory %s; the full Stormwind build needs an estimated %.1f GiB. "
           "Retry after the current snapshot is ready or more memory is available." % (available, needed))
    snap = _state(m)
    if not getattr(m, "built_once", False) and not m.__dict__.get("_build_incomplete"):
        _release_unused_claim(m)
        snap["tried"] = False
    _say(m, msg)
    raise (snap.get("stopped") or RuntimeError)(msg)


def _full_build(m, cls, quiet, full, old):
    _lock_for_full_load(m)              # compactmap2: never without the lock
    t0 = time.time()
    for attempt in range(2):
        _check_cold_memory(m, full)
        import navsnap_cold
        info = navsnap_cold.build(m, cls, quiet, full)
        if m._inputs_sig_built is not None and m._inputs_sig_built == m._input_sig():
            break
        m.built = False
        if attempt:
            raise (_state(m).get("stopped") or RuntimeError)(
                "compact map: map files kept changing during planning; retry when the current recording is ready")
        _say(m, "compact map: inputs changed during the build; updating the map before planning")
    m._snap.pop("pending_lines", None)
    if old is not None:
        del old
        _say(m, "compact map: full map loaded and built in %.1f s" % (time.time() - t0))
    return info


def _snapshot_for_order(m, attrs, live_coverage=True, include_builder=False):
    folder, meta, why = current(m)
    if why is None:
        why = why_stale(m, folder, meta, attrs, live_coverage=live_coverage, include_builder=include_builder)
        if why == _CACHE_CHANGED:
            # The reader may have opened the pointer before the learner announced its new checkpoint.
            folder, meta, why = current(m)
            if why is None:
                why = why_stale(m, folder, meta, attrs, live_coverage=live_coverage, include_builder=include_builder)
    return folder, meta, why


def _try_attach(m, pending=None, restored_attrs=None):
    t0 = time.monotonic()
    attrs = pre_attrs(m) if restored_attrs is None else restored_attrs
    if pending:
        folder, meta, data = pending
        why = None
    else:
        folder, meta, why = _snapshot_for_order(m, attrs)

    if why is not None:
        _say(m, "compact map: not used (%s)" % why)
        return None
    try:
        try:
            st, rev, t_load = _menu_read(m, load, folder, meta)
        except (ValueError, EOFError, pickle.UnpicklingError):
            # A size check alone cannot detect damaged data of the same length. The marker belongs to
            # this generation. A replacement generation can be used normally.
            try:
                with open(os.path.join(folder, BAD_GRAPH), "ab"):
                    pass
            except OSError:
                pass
            raise
        if pending:
            import navlastwalk
            if not _menu_read(m, navlastwalk.validate, m, st, data):
                return None
            if data["coverage"]:
                st["cover"] = _read_coverage(m, st, meta.get("coverage_prefix"))
        elif meta.get("_live_cover"):
            st["cover"] = _read_coverage(m, st, meta.get("coverage_prefix"))
            st["_sig_cells"] = [tuple(r) for r in meta["cell_sig"]]
            st["_inputs_sig_built"] = tuple(tuple(r) for r in meta["inputs"])
        why = why_stale(m, folder, meta, attrs, include_builder=False)
        if why == _CACHE_CHANGED:
            latest, latest_meta, reason = _snapshot_for_order(m, attrs)
            if latest == folder and reason is None:
                if latest_meta["inputs"] != meta["inputs"] or latest_meta["cell_sig"] != meta["cell_sig"]:
                    return _SNAPSHOT_CHANGED
                meta, why = latest_meta, None
        if why is not None:
            _say(m, "compact map: snapshot changed while opening it (%s); checking the current map" % why)
            return _SNAPSHOT_CHANGED
        initial = dict(vars(m))
        try:
            attach(m, folder, meta, st, rev)
            if pending:
                navlastwalk.hold(m, data)
        except BaseException:
            m.__dict__.clear()
            m.__dict__.update(initial)
            m.__dict__["_snap"]["attached"] = None
            raise
    except MemoryError:
        m.__dict__["_snap"]["tried"] = False
        raise
    except Exception as e:
        _menu_check(m)
        if isinstance(e, OSError):
            latest, _, reason = _snapshot_for_order(m, attrs)
            if reason is None and latest != folder:
                return _SNAPSHOT_CHANGED
        _say(m, "compact map: not used (snapshot %s could not be loaded: %s: %s)" % (
            os.path.basename(folder), type(e).__name__, str(e)[:160]))
        return None
    elapsed = time.monotonic() - t0
    key = "build_wall_main" if threading.current_thread() is threading.main_thread() else "build_wall_bg"
    vars(m)[key] = vars(m).get(key, 0.0) + elapsed
    _say(m, "compact map: planning from snapshot %s (%d nodes, %d edges; made %s; loaded in %.1f s)" % (
        os.path.basename(folder), meta.get("n", 0), meta.get("adj_entries", 0), meta.get("created", "?"),
        elapsed))
    if pending:
        _say(m, "compact map: verified %d clean street samples (%.1f yd); update at the next long walk" % (
            data["count"], data["length"]))
    elif meta.get("_live_cover"):
        _say(m, "compact map: minimap coverage read from the current observation log")
    return m.build_info


def after_order(m, dry_run=False, checkpoint_full=True):
    """At the end of an order (compact-map mode): when the snapshot no longer fits the files, the background learner
    is started (detached, below-normal priority; nothing waits for it). Never raises. Returns the line logged."""
    try:
        snap = m.__dict__.get("_snap")
        if snap is None:
            return None
        if "walk_builder" in snap:
            import navleg_read
            navleg_read.discard(m)
        # Interactive menu orders have already persisted their observations. A
        # full fallback can hold gigabytes of cache; leave its checkpoint to
        # the learner so the next departure can acquire the released driver.
        if checkpoint_full:
            save_after_full_load(m)
        folder, meta, why = current(m)
        if why is None:
            why = _why_stale_disk(m, folder, meta)
        if why is None:
            why = _missing_builder(folder, meta)
        if why is None:
            line = ("compact map: only minimap coverage changed; no learner needed" if meta.get("_live_cover") else
                    "compact map: the snapshot still fits the files; no learner needed")
        elif dry_run:
            line = "compact map: dry run: no learner started (%s)" % why
        else:
            _menu_check(m)
            pid = spawn_learner(m, snap.get("outdir"))
            if pid is None:
                line = "compact map: the existing background learner will check this order's observations: %s" % why
            else:
                line = "compact map: background learner started (pid %d): %s; it checks available memory " \
                       "after this order exits" % (pid, why)
        _say(m, "compact map foreground: " + memory_usage())
        _say(m, line)
        return line
    except Exception as e:      # noqa
        line = "compact map: learner not started (%s: %s)" % (type(e).__name__, e)
        _say(m, line)
        return line


def save_after_full_load(m):
    """compactmap2 fix round 3 (the review's note: in compact mode no order saved the build cache, even after it had
    loaded and built the full map itself, so the learner after it loaded the older cache and built all of it again):
    an order that holds the lock and built the full map in this process (a stale snapshot at its start, or a build in
    the middle) saves the build cache at its end as today's program does (save_build_cache_quietly: the same call, the
    same skip when nothing changed since the last save). The learner started after it then begins from that cache.
    Never raises; returns the path or None."""
    try:
        snap = m.__dict__.get("_snap")
        if snap is None or attached(m) or not snap.get("heavy") or not m.__dict__.get("_built_here", False) or \
                not snap.get("autosave0"):     # today's save_build_cache_quietly writes only data/nav/<map>
            return None
        if lock_holder(m) is not None:      # the lock is not ours (cannot happen while heavy; never save beside one)
            return None
        t0 = time.time()
        # The order's hook owns the checkpoint policy for mapped build products.
        p = m.save_build_cache()
        if p:
            _say(m, "compact map: this order loaded and built the full map itself: build cache saved as today "
                    "(%.1f s)" % (time.time() - t0))
        return p
    except Exception as e:      # noqa - as save_build_cache_quietly: a failure only means a longer learner
        _say(m, "compact map: build cache not written (%s: %s)" % (type(e).__name__, str(e)[:160]))
        return None


def _why_stale_disk(m, folder, meta):
    """why_stale without the questions about this NavMap's own state (it is built by now): files only."""
    if meta.get("format") not in (FORMAT, SHARED_GROUND_FORMAT) or _norm(m._cache_key()) != meta.get("key"):
        return "snapshot of another code / map / format"
    if not cache_fits(meta, cache_stat(m)):
        return "the build cache file changed"
    sig = m._input_sig()
    if sig is None or _norm(sig) != meta.get("inputs"):
        if not _use_live_coverage(m, meta, sig):
            return "an input changed (%s)" % _first_diff_sig(_norm(sig) if sig else [], meta.get("inputs"))
    return _check_snapshot_files(folder, meta)


def _missing_builder(folder, meta):
    if os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1":
        import navsnap_delta
        name = navsnap_delta.FILENAME
        if name not in meta.get("files", {}) or not os.path.isfile(os.path.join(folder, name)):
            return "the current snapshot needs incremental builder data"
    return None


def spawn_learner(m, outdir):
    import navsnap_jobs
    expected = os.path.join(navmap.NAVROOT, str(m.mapid))
    if not os.path.samefile(m.dir, expected):
        raise ValueError("automatic refresh cannot use this map directory")
    stop = (_state(m) or {}).get("menu_stop")
    return navsnap_jobs.request(cache_dir(m), lambda token: _launch_learner(m, outdir, token),
                                check=stop.check if stop is not None else None)


def _launch_learner(m, outdir, token):
    import subprocess
    outdir = outdir or os.path.join(HERE, "..", "logs", "nav2")
    os.makedirs(outdir, exist_ok=True)
    logp = os.path.join(outdir, "navsnap_learn.log")
    f = open(logp, "a", encoding="utf-8", newline="\n")
    try:
        f.write("%s started by pid %d (map %d)\n" % (stamp(), os.getpid(), m.mapid))
        f.flush()
        flags = 0
        if os.name == "nt":
            # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | BELOW_NORMAL_PRIORITY_CLASS
            flags = 0x00000008 | 0x00000200 | 0x00004000
        _menu_check(m)
        p = subprocess.Popen([sys.executable, "-B", os.path.join(HERE, "navsnap.py"), "learn", "--map",
                              str(m.mapid), "--after-pid", str(os.getpid()), "--refresh-token", token],
                             cwd=HERE, stdin=subprocess.DEVNULL,
                             stdout=f, stderr=subprocess.STDOUT, close_fds=True, creationflags=flags)
    finally:
        f.close()
    return p.pid


# ---------------------------------------------------------------------------------------------------------------
# writer (the learner's side)
# ---------------------------------------------------------------------------------------------------------------
def _types(it):
    return set(map(type, it))


def _pair_chunks(pairs, count, dtype):
    """Convert interleaved pairs in bounded batches; each caller owns only the two final columns."""
    import numpy as np
    values = itertools.chain.from_iterable(pairs)
    for start in range(0, count, 65536):
        end = min(start + 65536, count)
        both = np.fromiter(values, dtype=dtype, count=2 * (end - start))
        yield slice(start, end), both[0::2], both[1::2]


def _check_edge_types(adj):
    ch = itertools.chain.from_iterable
    if _types(ch(adj)) != {tuple} or set(map(len, ch(adj))) != {2}:
        raise ValueError("an entry is not a 2-tuple")
    if _types(map(operator.itemgetter(0), ch(adj))) != {int}:
        raise ValueError("a node id is not an int")
    if _types(map(operator.itemgetter(1), ch(adj))) != {float}:
        raise ValueError("a weight is not a float")


def csr_of(adj, n, node_count=None):
    """list of lists of (int, float) -> (indptr int64 [n+1], nbr int32 [E], w float64 [E]); raises unless every row
    is a list and every entry a 2-tuple (int node id in range, float weight)."""
    import numpy as np
    if len(adj) != n:
        raise ValueError("%d rows for %d nodes" % (len(adj), n))
    if hasattr(adj, "as_csr"):
        limit = n if node_count is None else node_count
        ip, nb, w = adj.as_csr(limit)
        if len(nb) and (nb.min() < 0 or nb.max() >= limit):
            raise ValueError("a mapped node id is out of range")
        return ip, nb, w
    if n and _types(adj) != {list}:
        raise ValueError("rows of types %s" % sorted(t.__name__ for t in _types(adj)))
    ch = itertools.chain.from_iterable
    lens = np.fromiter(map(len, adj), dtype=np.int64, count=n)
    indptr = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(lens, out=indptr[1:])
    E = int(indptr[-1])
    if E:
        _check_edge_types(adj)
    limit = min(n if node_count is None else node_count, 1 << 31)
    nb = np.empty(E, dtype=np.int32)
    w = np.empty(E, dtype=np.float64)
    for span, ids, weights in _pair_chunks(ch(adj), E, np.float64):
        if ids.min() < 0 or ids.max() >= limit:
            raise ValueError("a node id is out of range")
        nb[span], w[span] = ids, weights
    return indptr, nb, w


def _rows_with_zero_weight(ip, weights):
    import numpy as np
    rows = set()
    if len(weights) and not float(weights.min()) > 0.:
        for start in range(0, len(weights), 65536):
            zeros = np.flatnonzero(weights[start:start+65536] == 0.)
            if len(zeros):
                rows.update((np.searchsorted(ip, zeros + start, side="right") - 1).tolist())
    return rows


def _write_ground(travel, ground, n, meta, save, zero_rows):
    import numpy as np
    if zero_rows is not None and len(ground) == n and (not n or _types(ground) == {list}):
        distinct = []
        for i, row in enumerate(ground):
            other = travel[i]
            if row != other or (i in zero_rows and any(w == 0. and math.copysign(1., w) != math.copysign(1., v)
                                                      for (_, w), (_, v) in zip(row, other))):
                distinct.append(i)
        rows = [ground[i] for i in distinct]
        total = sum(map(len, ground))
        stored = sum(map(len, rows))
        # Two extra .npy headers, one int32 row id and one int64 offset per differing row.
        if (total - stored)*12 > 12*len(rows) + 1024:
            _check_edge_types(ground)
            meta.update(format=SHARED_GROUND_FORMAT, all_entries=total, ground_rows=len(rows), ground_entries=stored)
            if not rows:
                return
            full_ip = np.zeros(n+1, dtype=np.int64)
            np.cumsum(np.fromiter(map(len, ground), dtype=np.int64, count=n), out=full_ip[1:])
            ip, nb, w = csr_of(rows, len(rows), node_count=n)
            save("all_indptr", full_ip)
            save("ground_rows", np.asarray(distinct, dtype=np.int32))
            save("ground_indptr", ip)
            save("ground_nbr", nb)
            save("ground_w", w)
            return
    ip, nb, w = csr_of(ground, n)
    save("all_indptr", ip)
    save("all_nbr", nb)
    save("all_w", w)
    meta["all_entries"] = int(ip[-1])


def _write_mapped_ground(travel, ground, n, meta, save):
    """Compare CSR columns in bounded blocks, preserving bitwise weights and the original row order."""
    import numpy as np
    ip, nb, w = travel
    gi, gn, gw = csr_of(ground, n)
    mismatch = np.diff(ip) != np.diff(gi)
    gaps = np.flatnonzero(mismatch)
    first = 0
    tw, gwords = w.view(np.uint64), gw.view(np.uint64)
    for last in itertools.chain(gaps, (n,)):
        # Every row between two different-length rows has aligned entries after this fixed shift.
        shift = int(gi[first]-ip[first])
        for start in range(int(ip[first]), int(ip[last]), 262144):
            end = min(start + 262144, int(ip[last]))
            dest = slice(start+shift, end+shift)
            positions = np.flatnonzero((nb[start:end] != gn[dest]) | (tw[start:end] != gwords[dest]))
            if len(positions):
                mismatch[np.searchsorted(ip, positions+start, side="right")-1] = True
        first = last+1
    rows = np.flatnonzero(mismatch)
    sizes = gi[rows+1] - gi[rows]
    stored, total = int(sizes.sum()), len(gn)
    meta["all_entries"] = total
    if (total-stored)*12 <= len(rows)*12 + 1024:
        save("all_indptr", gi)
        save("all_nbr", gn)
        save("all_w", gw)
        return
    meta.update(format=SHARED_GROUND_FORMAT, ground_rows=len(rows), ground_entries=stored)
    if len(rows):
        offsets = np.zeros(len(rows)+1, dtype=np.int64)
        np.cumsum(sizes, out=offsets[1:])
        ids = np.empty(stored, dtype=np.int32)
        weights = np.empty(stored, dtype=np.float64)
        for j, k in enumerate(rows):
            a, b = gi[k:k+2]
            dest = slice(offsets[j], offsets[j+1])
            ids[dest], weights[dest] = gn[a:b], gw[a:b]
        save("all_indptr", gi)
        save("ground_rows", rows.astype(np.int32))
        save("ground_indptr", offsets)
        save("ground_nbr", ids)
        save("ground_w", weights)


def rev_of(indptr, nbr, n):
    import numpy as np
    src = np.repeat(np.arange(n, dtype=np.int32), np.diff(indptr))
    order = np.argsort(nbr, kind="stable")
    rsrc = src[order]
    del order, src
    cnt = np.bincount(nbr, minlength=n).astype(np.int64)
    rip = np.zeros(n + 1, dtype=np.int64)
    np.cumsum(cnt, out=rip[1:])
    return rip, rsrc


def kinds_of(ek, n):
    import numpy as np
    if hasattr(ek, "kind_table"):
        return ek.kind_table(n)
    K = len(ek)
    names = sorted(set(ek.values()))
    if any(type(s) is not str for s in names) or len(names) > 250:
        raise ValueError("edge kinds are not a few strings")
    code = dict((s, i) for i, s in enumerate(names))
    ch = itertools.chain.from_iterable
    if K:
        if _types(ek) != {tuple} or set(map(len, ek)) != {2} or _types(ch(ek)) != {int}:
            raise ValueError("gekind keys are not (int, int)")
    src = np.empty(K, dtype=np.int32)
    dst = np.empty(K, dtype=np.int32)
    for span, sources, targets in _pair_chunks(ek, K, np.int64):
        if min(sources.min(), targets.min()) < 0 or max(sources.max(), targets.max()) >= 1 << 31:
            raise ValueError("gekind node ids out of range")
        src[span], dst[span] = sources, targets
    kind = np.fromiter(map(code.__getitem__, ek.values()), dtype=np.uint8, count=K)
    return _kind_indexes(src, dst, kind, names, n)


def _kind_indexes(src, dst, kind, names, n):
    import numpy as np
    K = len(src)
    rows = max(n, int(src.max()) + 1 if K else 0)
    sort_keys = np.multiply(src, int(dst.max()) + 1 if K else 1, dtype=np.int64)
    sort_keys += dst
    order = np.argsort(sort_keys, kind="stable")
    del sort_keys
    cnt = np.bincount(src, minlength=rows).astype(np.int64)
    off = np.zeros(rows + 1, dtype=np.int64)
    np.cumsum(cnt, out=off[1:])
    return {"src": src, "dst": dst, "kind": kind, "names": names, "rows": rows,
            "off": off, "dst_sorted": dst[order], "kind_sorted": kind[order]}


def graph_memo(v, graphs):
    """compactmap2: True for a memo that holds one of the graph structures themselves (fast_plan's _fp_fx_memo =
    (gx, gadj, gekind, len, {...}) is made during the build). Such a memo is valid only while it holds the very same
    graph objects (its users compare with `is`), so on a snapshot map, whose graph is the views, it is always remade
    on first use; pickling it would put the whole graph (about 1 GB, 12 GB in memory) into small.pkl."""
    if isinstance(v, (tuple, list)) and len(v) <= 16:
        return any(x is g for x in v for g in graphs)
    return False


def products_of(m, pre_keys, attrs):
    """The names small.pkl holds: every attribute the first build made (not there before it), plus build_info /
    _built, plus (compactmap2) every attribute that was there before the build and whose value the build changed
    (repr before = attrs[k], after = repr now); never the graph structures, the build-only caches, SKIP_ATTRS or
    callables."""
    d = m.__dict__
    pre = set(pre_keys)
    graphs = [d.get(g) for g in GRAPH_ATTRS if d.get(g) is not None]
    out = []
    for k in d:
        if k in GRAPH_ATTRS or k in LEARN_ATTRS or k in SKIP_ATTRS or callable(d[k]):
            continue
        if graph_memo(d[k], graphs):
            continue
        if k not in pre or k in ("build_info", "_built"):
            out.append(k)
            continue
        try:
            v = d[k]
            # a value that grew large in the build has changed (no repr of millions of entries)
            changed = (hasattr(v, "__len__") and len(v) > 10000) or repr(v) != attrs.get(k)
        except Exception:       # noqa - an attribute without a usable repr: kept
            changed = True
        if changed:
            out.append(k)
    return sorted(out)


def point_saved(m, name, cs, say=print):
    """Record [size, mtime_ns] for a completed cache made from snapshot 'name'.
    The learner calls this before the staged cache becomes canonical. Both cache identities fit this snapshot."""
    cd = cache_dir(m)
    pp = os.path.join(cd, POINTER)
    try:
        with open(pp, encoding="utf-8") as f:
            ptr = json.load(f)
    except (OSError, ValueError):
        return False
    if not isinstance(ptr, dict) or ptr.get("folder") != name or cs is None:
        return False
    ptr.update({"saved_cache_stat": list(cs), "saved_from": name, "saved": stamp(), "saved_by": os.getpid()})
    ptmp = os.path.join(cd, POINTER + ".tmp%d" % os.getpid())
    with open(ptmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(ptr, f)
    os.replace(ptmp, pp)
    say("%s pointer: snapshot %s also stands for the saved build cache %s" % (stamp(), name, list(cs)))
    return True


def _save_snapshot_cache(m, name, previous_stat, say):
    """Announce the staged cache in the snapshot pointer before replacing the canonical file."""
    import copy
    import tempfile
    destination = m.cache_path()
    with tempfile.TemporaryDirectory(dir=cache_dir(m), prefix="compact_save_%d_" % os.getpid(),
                                     suffix=".tmp") as folder:
        path = os.path.join(folder, os.path.basename(destination))
        # Reuse NavMap's serializer, including its input guards and unchanged-generation check.
        # Only the checkpoint pathname and the saved-generation bookkeeping belong to this copy.
        staged = copy.copy(m)
        staged.cache_path = lambda: path
        if staged.save_build_cache() != path or not os.path.isfile(path):
            return 0, "no new checkpoint"
        signature = m.__dict__.get("_inputs_sig_built")
        if signature is None or m._input_sig() != signature or cache_stat(m) != previous_stat:
            return 6, "deferred: inputs or canonical cache changed during save"
        if not point_saved(m, name, cache_stat(staged), say=say):
            return 6, "deferred: current snapshot changed during save"
        os.replace(path, destination)
        m._cache_saved_gen = staged._cache_saved_gen
        return 0, "published"


def _room_to_save(minimum, say, operation="build cache save"):
    free = _free_gb()
    if free is not None and math.isfinite(free) and free >= minimum:
        return True
    available = "unavailable" if free is None else "%.1f GB" % free
    say("%s skipping %s (free memory %s; need %.0f GB)" % (stamp(), operation, available, minimum))
    return False


def write_snapshot(m, pre_keys, attrs, cstat, extra=None, say=print, verify=True, point=True, publish_later=False):
    """Writes the snapshot of a NavMap right after its first build (pre_keys / attrs: its attributes before that build;
    cstat: the build cache file's [size, mtime_ns] it was loaded from). Atomic: a new folder, then the pointer file.
    compactmap2: the crc of every file is stored; with verify, every file is read back and checked before the pointer
    is switched (a misfit raises; the folder is left as .tmp and swept later). Returns the meta dict."""
    if ((vars(m).get("_snap") or {}).get("attached") or {}).get("street"):
        raise ValueError("a temporary road view cannot be published")
    if (vars(m).get("_snap") or {}).get("pending_lines"):
        raise ValueError("pending street nodes cannot be published")
    import numpy as np
    t0 = time.time()
    d = m.__dict__
    n = len(d["gx"])
    prod = products_of(m, pre_keys, attrs)
    small = dict((k, d[k]) for k in prod)
    nc = d.get("_node_cache")
    if nc is not None:
        small["_node_cache"] = {"seed": nc.get("seed"), "seed_obj": None, "exec_obj": None, "exec": []}
    fc = d.get("_fold_cache")
    if fc is not None and "mmwater.tsv" in fc:
        # compactmap2: Driver.water_cells_known folds mmwater.tsv through the build's fold cache (navmap _tsv_fold with
        # cache=None) outside any build: its entry is kept, so that call answers from the same state without folding
        # the whole log again
        small["_fold_cache"] = {"mmwater.tsv": fc["mmwater.tsv"]}
    cd = cache_dir(m)
    name = "%s%s_%03d_%d" % (PREFIX, time.strftime("%Y%m%d_%H%M%S"), int(time.time() * 1000) % 1000, os.getpid())
    while any(os.path.lexists(os.path.join(cd, name + suffix)) for suffix in ("", ".tmp", ".publish")):
        name += "x"
    tmp = os.path.join(cd, name + ".tmp")
    os.makedirs(tmp, exist_ok=True)
    meta = {"format": FORMAT, "map": m.mapid, "created": stamp(), "key": _norm(m._cache_key()), "cache_stat": cstat,
            "inputs": _norm(d.get("_inputs_sig_built")), "cell_sig": _norm(d.get("_sig_cells")), "pre_attrs": attrs,
            "build_gen": d.get("_build_gen", 0), "n": n, "attrs": sorted(small),
            "changed_pre_attrs": sorted(k for k in small if k in set(pre_keys) and k not in ("build_info", "_built")),
            "graph_memos_left_out": sorted(k for k in d if k not in GRAPH_ATTRS and not callable(d[k]) and
                                           graph_memo(d[k], [d.get(g) for g in GRAPH_ATTRS if d.get(g) is not None]))}
    meta.update(extra or {})
    coverage_prefix = _coverage_guard(m, small)
    if coverage_prefix is not None:
        meta["coverage_prefix"] = coverage_prefix
    crcs = {}
    gc_on = gc.isenabled()
    gc.disable()
    try:
        t = time.time()
        crcs["small.pkl"] = write_checked_pickle(os.path.join(tmp, "small.pkl"), small)
        meta["t_small_s"] = round(time.time() - t, 2)
        if publish_later and m.mapid == 1453 and (extra or {}).get("learner", {}).get("mapped_builder"):
            import navready
            navready.save(m, tmp, meta, crcs["small.pkl"], say)

        if os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1":
            import navsnap_delta
            from navshape_delta import shape_key
            meta["manual_hazard_base"] = shape_key(m.shapes)
            crcs[navsnap_delta.FILENAME] = navsnap_delta.write_base(m, tmp)
            meta["builder_vectors"] = {}

        def save(nm, arr):
            path = os.path.join(tmp, nm + ".npy")
            np.save(path, arr)
            crcs[nm + ".npy"] = file_crc(path)
            if "builder_vectors" in meta:
                with open(path, "rb") as f:
                    header = f.read(os.path.getsize(path) - arr.nbytes)
                meta["builder_vectors"][nm] = [arr.dtype.str, header.hex()]
        t = time.time()
        ip, nb, w = csr_of(d["gadj"], n)
        save("adj_indptr", ip)
        save("adj_nbr", nb)
        save("adj_w", w)
        mapped_travel = (ip, nb, w) if hasattr(d["gadj"], "as_csr") else None
        zero_rows = _rows_with_zero_weight(ip, w) if mapped_travel is None and "builder_vectors" in meta else None
        del w
        meta["adj_entries"] = int(ip[-1])
        rip, rsrc = rev_of(ip, nb, n)
        save("rev_indptr", rip)
        save("rev_src", rsrc)
        del ip, nb, rip, rsrc
        if mapped_travel is None:
            _write_ground(d["gadj"], d["gadj_all"], n, meta, save, zero_rows)
        else:
            _write_mapped_ground(mapped_travel, d["gadj_all"], n, meta, save)
            del mapped_travel
        meta["t_graph_s"] = round(time.time() - t, 2)
        t = time.time()
        kd = kinds_of(d["gekind"], n)
        for nm, key in (("ek_src", "src"), ("ek_dst", "dst"), ("ek_kind", "kind"), ("eks_off", "off"),
                        ("eks_dst", "dst_sorted"), ("eks_kind", "kind_sorted")):
            save(nm, kd[key])
        meta["kind_entries"] = len(d["gekind"])
        meta["kind_rows"] = kd["rows"]
        meta["kind_names"] = kd["names"]
        del kd
        meta["t_kinds_s"] = round(time.time() - t, 2)
    finally:
        if gc_on:
            gc.enable()
    meta["crc"] = crcs
    meta["files"] = dict((fn, os.path.getsize(os.path.join(tmp, fn))) for fn in sorted(os.listdir(tmp)))
    meta["total_mb"] = round(sum(meta["files"].values()) / 1048576.0, 1)
    if verify:
        t = time.time()
        bad = verify_all(tmp, meta)
        meta["t_verify_s"] = round(time.time() - t, 2)
        if bad is not None:
            raise ValueError("snapshot read back wrong: %s" % bad)
    meta["t_write_s"] = round(time.time() - t0, 1)
    with open(os.path.join(tmp, "meta.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, indent=1, sort_keys=True)
    final = os.path.join(cd, name)
    if publish_later:
        # This future pointer identifies the uncommitted folder even if the watchdog exits after its rename.
        # Committing consumes the very same file atomically, so a previously published folder cannot be reaped.
        _write_pointer(final + ".publish", name)
        meta["_prepared_pointer"] = True
    os.replace(tmp, final)
    meta["_name"] = name
    if not point:
        # compactmap2 fix round 2 (tests, proofs): written beside the current one; the pointer is not touched
        say("%s snapshot %s written (not made current): %.1f MB in %.1f s" % (stamp(), name, meta["total_mb"],
                                                                             meta["t_write_s"]))
        return meta
    _publish_snapshot(m, meta, say)
    return meta


def _write_pointer(path, name):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"folder": name, "written": stamp()}, f)


def _publish_snapshot(m, meta, say, *, discard_build=None):
    cd = cache_dir(m)
    name = meta["_name"]
    if meta.get("_prepared_pointer"):
        ptmp = os.path.join(cd, name + ".publish")
    else:
        ptmp = os.path.join(cd, POINTER + ".tmp%d" % os.getpid())
        _write_pointer(ptmp, name)
    os.replace(ptmp, os.path.join(cd, POINTER))
    if meta.get("map") == 1453 and "builder_vectors" in meta:
        import navstreetview
        navstreetview.publish(m, os.path.join(cd, name), meta, vars(m), say)
    say("%s snapshot %s written: %.1f MB in %.1f s" % (stamp(), name, meta["total_mb"], meta["t_write_s"]))
    if discard_build is not None:
        # Only private, final mapped builds. Drop the writer's own mapped file
        # references after committing the pointer, before retiring the old generation.
        m.__dict__ = discard_build
    cleanup(m, keep=name, say=say)


def _discard_unpublished(m, name, say, writer=None):
    """Under the map lock, discard our rejected write or a dead writer's unconsumed publication."""
    import re
    import shutil
    cd = os.path.realpath(cache_dir(m))
    pid = os.getpid() if writer is None else writer
    if not re.fullmatch(re.escape(PREFIX) + r"\d{8}_\d{6}_\d{3}_" + str(pid) + "x*", name):
        return
    folder = os.path.join(cd, name)
    pending = folder + ".publish"
    if writer is not None and not os.path.isfile(pending):
        return
    current_name = None
    try:
        with open(os.path.join(cd, POINTER), encoding="utf-8") as stream:
            pointer = json.load(stream)
        current_name = pointer.get("folder") if isinstance(pointer, dict) else None
        if not isinstance(current_name, str) or not current_name or os.path.basename(current_name) != current_name:
            return
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        return
    if os.path.normcase(os.path.realpath(folder)) != os.path.normcase(folder):
        return
    try:
        # A dead writer's .tmp is eligible for sweep if Windows temporarily denies file deletion.
        if os.path.normcase(current_name or "") != os.path.normcase(name) and os.path.isdir(folder):
            abandoned = folder + ".tmp"
            os.rename(folder, abandoned)
            shutil.rmtree(abandoned)
        if os.path.isfile(pending):
            os.remove(pending)
    except OSError as exc:
        say("%s could not discard unpublished snapshot %s: %s" % (stamp(), name, exc))


def cleanup(m, keep, say=print):
    """Removes older snapshot folders (an order may still have files of one open: those stay until the next time)."""
    import re
    import shutil
    cd = os.path.realpath(cache_dir(m))
    for fn in sorted(os.listdir(cd)):
        if os.path.normcase(fn) == os.path.normcase(keep) or not re.fullmatch(
                re.escape(PREFIX) + r"\d{8}_\d{6}_\d{3}_\d+x*", fn):
            continue
        folder = os.path.join(cd, fn)
        if (os.path.isdir(folder) and not os.path.lexists(folder + ".publish")
                and os.path.normcase(os.path.realpath(folder)) == os.path.normcase(folder)):
            shutil.rmtree(folder, ignore_errors=True)
            if os.path.isdir(folder):
                say("%s old snapshot %s not removed yet (in use)" % (stamp(), fn))


# ---------------------------------------------------------------------------------------------------------------
# the learner
# ---------------------------------------------------------------------------------------------------------------
def sweep(m, say=print):
    """Removes what an ended learner or order left in the cache folder: build_v1.pkl.tmp<pid> (an interrupted cache
    save), compact_save_* and compact_*.tmp folders (interrupted cache and snapshot writes) and phase temporaries, only when the
    process named in the name is gone."""
    import re
    import shutil
    cd = cache_dir(m)
    try:
        names = os.listdir(cd)
    except OSError:
        return
    for fn in names:
        pending = re.fullmatch(r"%s\d{8}_\d{6}_\d{3}_(\d+)x*\.publish" % re.escape(PREFIX), fn)
        mo = pending or re.match(r"^compact_save_(\d+)_[a-z0-9_]+\.tmp$", fn) or re.match(r"^build_v\d+\.pkl\.tmp(\d+)$", fn) \
            or re.match(r"^%s\d{8}_\d{6}_\d{3}_(\d+)x*\.tmp$" % PREFIX, fn) \
            or re.match(r"^%s\.tmp(\d+)$" % re.escape(POINTER), fn) or re.match(r"^%s\.ph(\d+)$" % re.escape(LOCK), fn)
        if not mo:
            continue
        pid = int(mo.group(1))
        if pid == os.getpid() or _alive({"pid": pid, "t": time.time()}):
            continue
        if pending:
            _discard_unpublished(m, fn[:-len(".publish")], say, writer=pid)
            continue
        p = os.path.join(cd, fn)
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        else:
            try:
                os.remove(p)
            except OSError:
                pass
        say("%s removed %s (left by process %d, which has ended)" % (stamp(), fn, pid))


def _free_gb():
    try:
        import psutil
        return psutil.virtual_memory().available / 2.0 ** 30
    except ImportError:
        return None


def _lower_priority():
    try:
        import psutil
        p = psutil.Process()
        if os.name == "nt":
            p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        else:
            p.nice(10)
    except Exception:       # noqa
        pass


MAP_WORDS = ("navdrive.py", "navmap.py")


def walk_in_progress():
    """Use the same walk and round marker files as the menu. A stale marker also defers learning."""
    menu = os.path.join(HERE, "data", "npcmenu")
    return any(os.path.exists(os.path.join(menu, marker)) for marker in ("menu_live.lock", "ROUND_RUNNING"))


_WALK_IMAGE = re.compile(r"nav_r[0-9][a-z0-9_]*\.exe")


def _rival_processes(psutil, excluded, include_walkers):
    # Toolhelp names are only a prefilter. Reopen each possible owner and use its
    # live image name; a PID can be reused between the snapshot and this lookup.
    try:
        from safety_latch import complete_process_snapshot
        entries = complete_process_snapshot()
    except (ImportError, OSError):
        entries = None
    if entries:
        candidates = []
        for pid, image in sorted(entries):
            if pid in excluded or ("python" not in image and not (include_walkers and _WALK_IMAGE.fullmatch(image))):
                continue
            try:
                proc = psutil.Process(pid)
                name = proc.name()
                if not name:
                    break
                candidates.append((proc, name.lower()))
            except psutil.NoSuchProcess:
                continue
            except (psutil.Error, OSError):
                break   # An uncertain live lookup uses the original process inventory.
        else:
            return candidates
    return ((proc, (proc.info.get("name") or "").lower()) for proc in psutil.process_iter(["name"])
            if proc.pid not in excluded)


def rivals(exclude=(), min_gb=None, include_walkers=False):
    """compactmap2 fix round 2: other python processes of the walking program that hold (or are loading) a full map:
    a command line word navdrive.py or navmap.py and more than RIVAL_GB of memory (an order that plans from the
    snapshot stayed under 8 GB in every measured case, 7.9 GB for the city-wide stand search of npc 11827; a process
    that loads the full map passes 12 GB within seconds and holds about 22 GB). Not this process,
    not the pids in exclude. [(pid, GB, short text)]; [] when psutil is missing. Lists python processes only (a name
    look at every process, the command line of the python ones)."""
    try:
        import psutil
    except ImportError:
        return []
    lim = (RIVAL_GB if min_gb is None else min_gb) * 2.0 ** 30
    excluded = set(exclude) | {os.getpid()}
    out = []
    for p, name in _rival_processes(psutil, excluded, include_walkers):
        try:
            if include_walkers and _WALK_IMAGE.fullmatch(name):
                out.append((p.pid, 0.0, name))
                continue
            if "python" not in name:
                continue
            rss = p.memory_info().rss
            if rss <= lim:
                continue
            ws = [w.replace("\\", "/").rsplit("/", 1)[-1].lower() for w in (p.cmdline() or [])]
            if not any(w in MAP_WORDS for w in ws[1:]):
                continue
            k = max(i for i, w in enumerate(ws) if w in MAP_WORDS)
            out.append((p.pid, round(rss / 2.0 ** 30, 1), " ".join(ws[k:k + 4])))
        except Exception:       # noqa - gone, or not ours to look at
            continue
    return out


class MemWatch(object):
    """compactmap2: while the learner loads, builds, writes or saves, a thread looks at the free memory every 0.5 s;
    under LEARN_ABORT_FREE_GB the learner ends itself at once (os._exit: the old snapshot and the build cache stay as
    they were; its temporary files are swept by the next learner; its lock is stale for every reader).
    compactmap2 fix round 2: the limit is 8 GB (was 3), and every RIVAL_EVERY_S the thread also looks for another
    process of the walking program that holds or loads a full map (rivals(): e.g. navmap.py stats, an order with the
    switch off by the environment): the learner then ends itself too (rc 6), so that two full maps never stay loaded
    side by side."""

    def __init__(self, say, limit_gb, period=0.5, exit_fn=None, rival_every=None, exclude=(), rival_fn=None,
                 walk_check=walk_in_progress):
        self.say, self.limit, self.period = say, limit_gb, period
        self.exit_fn = exit_fn or (lambda code: os._exit(code))
        self.stop = threading.Event()
        self.low = None
        self.rival = None
        self.th = None
        self.rival_every = RIVAL_EVERY_S if rival_every is None else rival_every
        self.exclude = tuple(exclude)
        self.rival_fn = rival_fn or rivals
        self.walk_check = walk_check

    def start(self):
        if _free_gb() is None:
            return self
        self.th = threading.Thread(target=self._run, name="navsnap-memwatch", daemon=True)
        self.th.start()
        return self

    def _quit(self, code, msg):
        try:
            self.say(msg + " (" + memory_usage() + ")")
        except Exception:   # noqa
            pass
        self.exit_fn(code)

    def _run(self):
        last_r = time.time()
        while not self.stop.wait(self.period):
            if self.walk_check():
                self._quit(6, "%s a walk has started; deferring the full-map learner" % stamp())
                return
            fg = _free_gb()
            if fg is not None and fg < self.limit:
                self.low = fg
                self._quit(5, "%s free memory fell to %.1f GB (< %.0f GB): the learner gives up now; the snapshot "
                              "stays out of date and the next order loads the full map itself, as before" % (
                                  stamp(), fg, self.limit))
                return
            if self.rival_every and time.time() - last_r >= self.rival_every:
                last_r = time.time()
                try:
                    rv = self.rival_fn(self.exclude)
                except Exception:   # noqa - a failed look is no reason to stop
                    rv = []
                if rv:
                    self.rival = rv
                    self._quit(6, "%s another process holds or loads a full map (%s): the learner gives up now so "
                                  "that two full maps are not loaded side by side; the snapshot stays out of date "
                                  "and the next order loads the full map itself, as before" % (
                                      stamp(), "; ".join("pid %d %.1f GB %s" % q for q in rv)))
                    return

    def close(self):
        self.stop.set()


def learn(mapid, after_pid=None, force=False, no_save=False, max_passes=3, say=None, cfg_over=None, parent_born=None):
    """Makes the current snapshot fit the files: loads the map as a fresh order process would (the build cache, then
    one build on the files, with the attributes the driver sets), writes the snapshot of that state.
    compactmap2: never loads the full map with less than LEARN_MIN_FREE_GB free (waits at most LEARN_MEM_WAIT_S, then
    gives up: rc 3); ends itself when free memory falls under LEARN_ABORT_FREE_GB while it works (rc 5); saves the build
    cache only with SAVE_MIN_FREE_GB free.
    compactmap2 fix round 2: (1) the snapshot is written FIRST, right after the build (orders can use it from then on),
    and only then, when that build folded much (or the cache was not saved for a while), the build cache is saved from
    the same state and the pointer records the saved file (point_saved): no second load and build of the saved cache
    any more (it took about 33 s, during which the next order waited). The proof that a fresh process gets the same
    products from the saved cache: NOTES_compactmap2.md, 'The learner without the second load' (config
    compact_learn_reload true = the old way: save, then load and build again, then write). (2) Before loading, and
    every RIVAL_EVERY_S while it works, it looks for another process that holds or loads a full map (rivals()): before
    loading it waits (as for memory, within LEARN_MEM_WAIT_S), while working it gives up (rc 6). Returns 0 when the
    snapshot fits at the end. An automatic refresh after an order can update a verified mapped builder for appended
    observations. That publishes a complete standalone planning and builder snapshot, retaining the prior canonical
    pickle. Manual rebuilds, explicit reloads and incompatible inputs retain the ordinary cache path."""
    say = say or (lambda s: (print(s), sys.stdout.flush()))
    _lower_priority()
    import argparse
    import navdrive
    if after_pid:
        try:
            import psutil
        except ImportError:
            say("%s cannot verify the parent process; refresh deferred" % stamp())
            return 6
        try:
            parent = psutil.Process(after_pid)
            if parent_born is None or parent.create_time() == parent_born:
                say("%s waiting for the order process %d to end" % (stamp(), after_pid))
                parent.wait(1800)
        except psutil.NoSuchProcess:
            pass
        except psutil.Error as e:
            say("%s could not confirm parent %s ended: %s" % (stamp(), after_pid, e))
            return 6
    args = argparse.Namespace(map=mapid, sim=None, cmd="learn", dry_run=True, from_=None, fresh=False)
    m = None
    got = False
    t_lock = time.time()
    watch = None
    excl = ()  # The parent has exited. A reused pid could now belong to a new walker.
    try:
        for p_ in range(max_passes):
            m, _ex, log, cfg, mapdir, _w = navdrive.make_context(args, need_exec=False)
            cfg = dict(cfg)
            cfg.update(cfg_over or {})
            m.build_cache_autosave = False
            minimum = float(cfg.get("compact_learn_min_free_gb", LEARN_MIN_FREE_GB))
            mem_wait = float(cfg.get("compact_learn_mem_wait_s", LEARN_MEM_WAIT_S))
            abort_gb = float(cfg.get("compact_learn_abort_free_gb", LEARN_ABORT_FREE_GB))
            save_free = float(cfg.get("compact_learn_save_min_free_gb", SAVE_MIN_FREE_GB))
            reload_way = bool(cfg.get("compact_learn_reload", False))
            # A direct driver may start without a menu marker. Yield even before its map becomes large.
            rival_fn = cfg.get("_rival_fn") or (lambda excluded: rivals(excluded, min_gb=0, include_walkers=True))
            if not got:
                # The parent can exit just before the menu releases its marker.
                # Leave the full-map lock free while waiting between orders.
                while walk_in_progress():
                    if not after_pid or time.time() - t_lock >= mem_wait:
                        say("%s walk in progress; refresh deferred" % stamp())
                        return 6
                    time.sleep(1.0)
                while not take_lock(m, "learner"):
                    if time.time() - t_lock > 1800:
                        say("%s the lock stayed taken for 30 minutes: given up" % stamp())
                        return 2
                    time.sleep(2.0)
                got = True
                sweep(m, say)
            navdrive.Driver(m, None, log, cfg, mapdir)
            attrs = pre_attrs(m)
            automatic_coverage = bool(after_pid) and not force and not reload_way
            folder, meta, why = _snapshot_for_order(m, attrs, live_coverage=automatic_coverage, include_builder=True)
            if why is None:
                why = _missing_builder(folder, meta)
            if why is None and not force:
                note = "fits the road data; coverage is read at departure" if meta.get("_live_cover") else "fits the files"
                say("%s the snapshot %s %s: nothing to do" % (stamp(), os.path.basename(folder), note))
                return 0
            say("%s pass %d: %s" % (stamp(), p_ + 1, why or "forced"))
            t_mem = time.time()
            set_phase(m, "memwait")
            tried_folder = None
            pre_keys = set(m.__dict__)
            while True:
                if walk_in_progress():
                    say("%s walk in progress; deferring refresh before loading the map" % stamp())
                    return 6
                fg = _free_gb()
                if fg is None or not math.isfinite(fg):
                    say("%s memory use is unavailable; deferring refresh before loading the map" % stamp())
                    return 3
                rv = rival_fn(excl)
                if rv:
                    say("%s another process held a full map or started navigation; refresh deferred" % stamp())
                    return 3
                # A different order may have replaced the checkpoint before we acquired or reacquired this lock.
                min_free = learner_start_budget(m, minimum, abort_gb)
                full_ready = fg >= min_free
                try_mapped = (automatic_coverage and os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1"
                              and folder and folder != tried_folder and
                              (full_ready or fg >= _mapped_refresh_budget(m, folder, meta, minimum, abort_gb)))
                if full_ready or try_mapped:
                    watch = MemWatch(say, abort_gb, exclude=excl, rival_fn=rival_fn).start()
                    set_phase(m, "load" if p_ == 0 else "reload")
                    cs0 = cache_stat(m)
                    t = time.time()
                    info = None
                    if try_mapped:
                        before_build = vars(m).copy()
                        tried_folder = folder
                        if not full_ready:
                            say("%s trying the mapped refresh with %.1f GiB free; full load requires %.1f GiB" %
                                (stamp(), fg, min_free))
                        budget = None if full_ready else (minimum, abort_gb)
                        info = _try_incremental_build(m, type(m), True, learner=True, mapped_budget=budget)
                    mapped = info is not None
                    if mapped:
                        break
                    if full_ready and not try_mapped:
                        info = m.build()
                        break
                    # A declined restore may have consumed memory. Recheck all admission conditions before fallback.
                    watch.close()
                    watch = None
                    gc.collect()
                    set_phase(m, "memwait")
                    continue
                if time.time() - t_mem >= mem_wait:
                    say("%s %s for %.0f s: the learner gives up without loading the map; the next order will "
                        "check the available planning sources" % (
                            stamp(), "free memory stayed under %.0f GB (now %.1f GB)" % (min_free, fg),
                            time.time() - t_mem))
                    return 3
                delay = min(30.0, max(0.0, mem_wait - (time.time() - t_mem)))
                release_lock(_lock_path(m))
                got = False
                say("%s free memory %.1f GB < %.0f GB: lock released while waiting %.1f s" % (
                    stamp(), fg, min_free, delay))
                time.sleep(delay)
                if not take_lock(m, "learner"):
                    say("%s another map process took the lock; refresh deferred" % stamp())
                    return 6
                got = True
                set_phase(m, "memwait")
                folder, meta, why = _snapshot_for_order(m, attrs, live_coverage=automatic_coverage, include_builder=True)
                if not force and why is None and _missing_builder(folder, meta) is None:
                    say("%s another process already refreshed the snapshot" % stamp())
                    return 0
            tb = time.time() - t
            cs1 = cache_stat(m)
            mem = ""
            try:
                import psutil
                mem = " rss %.0f MB, free %.1f GB" % (psutil.Process().memory_info().rss / 1048576.0, _free_gb())
            except Exception:       # noqa
                pass
            say("%s pass %d: %s in %.1f s (graph %s, inputs unchanged %s, build %.1f s)%s" % (
                stamp(), p_ + 1, "updated mapped snapshot" if mapped else "full map loaded and built",
                tb, info.get("graph_build"), info.get("cache_inputs_unchanged"),
                float(info.get("build_ms") or 0) / 1000.0, mem))
            again = None
            if cs0 != cs1:
                again = "the build cache file changed during the load"
            elif _norm(m._input_sig()) != _norm(m.__dict__.get("_inputs_sig_built")):
                again = "an input changed during the build"
            if again is None:
                prev = (meta or {}).get("unsaved_snapshots", 0) if (meta or {}).get("cache_stat") == cs0 else 0
                unchanged = bool(info.get("cache_inputs_unchanged"))
                bs = float(info.get("build_ms") or 0) / 1000.0
                save_s = float(cfg.get("compact_learn_save_build_s", SAVE_BUILD_S))
                save_n = int(cfg.get("compact_learn_save_every", SAVE_EVERY))
                save_due = info.get("graph_build") == "full" or bs > save_s or prev + 1 >= save_n
                want_save = save_due and not (mapped or no_save or unchanged)
                lb = {"pass": p_ + 1, "mapped_builder": mapped, "load_build_s": round(tb, 1),
                      "build_info": dict((k, info.get(k)) for k in (
                    "graph_build", "cache_loaded", "cache_inputs_unchanged", "build_ms"))}
                if want_save and reload_way:
                    # the old way (config compact_learn_reload): save, then a second fresh load, then the snapshot
                    if _room_to_save(save_free, say):
                        set_phase(m, "save")
                        t = time.time()
                        pth = m.save_build_cache()
                        say("%s pass %d: build cache saved (%s) in %.1f s (build %.1f s, %d snapshot(s) on the old "
                            "cache); the snapshot is made from a fresh load of it" % (stamp(), p_ + 1, pth,
                                                                                      time.time() - t, bs, prev))
                        again = "after the save"
                        force = False
                    else:
                        want_save = False
                if again is None:
                    checkpoint = m.mapid == 1453 and os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1"
                    if checkpoint and not _room_to_save(max(LEARN_ABORT_FREE_GB, save_free, abort_gb),
                                                        say, "incremental snapshot write"):
                        return 3
                    set_phase(m, "write")
                    meta_w = write_snapshot(m, pre_keys, attrs, cs0, extra={
                        "unsaved_snapshots": 0 if unchanged else prev + 1, "learner": lb}, say=say,
                        point=not checkpoint, publish_later=checkpoint)
                    if m._input_sig() != m.__dict__.get("_inputs_sig_built") or cache_stat(m) != cs0:
                        say("%s inputs or cache changed while writing snapshot; refresh deferred" % stamp())
                        if checkpoint:
                            _discard_unpublished(m, meta_w["_name"], say)
                        return 6
                    if checkpoint:
                        if walk_in_progress():
                            say("%s walk started while writing snapshot; keeping the previous checkpoint" % stamp())
                            _discard_unpublished(m, meta_w["_name"], say)
                            return 6
                        _publish_snapshot(m, meta_w, say, discard_build=before_build if mapped and not want_save else None)
                    if not want_save or reload_way:
                        return 0
                    # fix round 2: the save after the snapshot (orders already plan from it)
                    if not _room_to_save(save_free, say):
                        return 0
                    set_phase(m, "save")
                    t = time.time()
                    rc, result = _save_snapshot_cache(m, meta_w["_name"], cs0, say)
                    say("%s pass %d: build cache %s in %.1f s (snapshot %s)" % (
                        stamp(), p_ + 1, result, time.time() - t, meta_w["_name"]))
                    return rc
            say("%s pass %d: %s: again" % (stamp(), p_ + 1, again))
            watch.close()
            watch = None
            gc.unfreeze()
            del m, _ex, log
            m = None
            gc.collect()
        say("%s no snapshot after %d passes" % (stamp(), max_passes))
        return 1
    finally:
        if watch is not None:
            watch.close()
            say("compact map learner: " + memory_usage())
        if got:
            release_lock(os.path.join(navmap.NAVROOT, str(mapid), "cache", LOCK))


@contextmanager
def _menu_checkpoint_preference(mapid):
    """Manual maintenance and the menu must agree on whether to retain the mutable builder."""
    key = "NAVDRIVE_INCREMENTAL_SNAPSHOT"
    setting = None
    if mapid == 1453 and key not in os.environ:
        try:
            with open(os.path.join(HERE, "data", "npcmenu", "menu_config.json"), encoding="utf-8-sig") as f:
                config = json.load(f)
            if isinstance(config, dict):
                setting = config.get("compact_incremental_snapshot")
        except (OSError, ValueError):
            pass
    if type(setting) is not bool:
        yield
        return
    os.environ[key] = "1" if setting else "0"
    try:
        yield
    finally:
        os.environ.pop(key, None)


def main(argv=None):
    import argparse
    navmap.setup_stdout()
    ap = argparse.ArgumentParser(description="compact planning snapshot of a walking map")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("learn")
    p.add_argument("--map", type=int, default=1453)
    p.add_argument("--after-pid", type=int)
    p.add_argument("--refresh-token", help=argparse.SUPPRESS)
    p.add_argument("--force", action="store_true")
    p.add_argument("--no-save", action="store_true")
    p = sub.add_parser("status")
    p.add_argument("--map", type=int, default=1453)
    p.add_argument("--verify", action="store_true", help="also check the crc of every snapshot file (reads 1.4 GB)")
    a = ap.parse_args(argv)
    if a.cmd is None:
        ap.print_help()
        return 2
    with _menu_checkpoint_preference(a.map):
        return _command(a)


def _command(a):
    if a.cmd == "learn":
        t0 = time.time()
        if a.refresh_token:
            import navsnap_jobs
            cache = os.path.join(navmap.NAVROOT, str(a.map), "cache")
            def refresh(parent, born, incremental, full_build):
                os.environ["NAVDRIVE_INCREMENTAL_SNAPSHOT"] = str(incremental)
                os.environ["NAVMAP_FULL_BUILD"] = str(full_build)
                return learn(a.map, parent, parent_born=born)
            def release_previous_map():
                gc.unfreeze()
                gc.collect()
            rc = navsnap_jobs.run(cache, a.refresh_token, refresh, release_previous_map)
        else:
            rc = learn(a.map, a.after_pid, a.force, a.no_save)
        print("%s learn end rc=%d (%.0f s)" % (stamp(), rc, time.time() - t0))
        sys.stdout.flush()
        return rc
    if a.cmd == "status":
        # Use the same build-input exclusions as learn() and live planning.
        import navdrive  # noqa: F401
        m = navmap.NavMap(a.map)
        m.build_cache_autosave = False
        folder, meta, why = current(m)
        if why is None:
            why = _why_stale_disk(m, folder, meta)
        if why is None and a.verify:
            why = _missing_builder(folder, meta)
            if (why is None and m.mapid == 1453 and os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1"
                    and meta.get("format") != SHARED_GROUND_FORMAT):
                why = "this snapshot cannot refresh below the full-load memory budget (requires format 4)"
        if why is None and a.verify:
            why = verify_all(folder, meta)
        fits = "fits the road data; coverage is read at departure" if (meta or {}).get("_live_cover") else "fits the files"
        print("snapshot %s: %s" % (os.path.basename(folder) if folder else "-", why or fits))
        info = lock_holder(m)
        if info:
            print("lock held by %s since %s" % (_holder_text(info), info.get("since")))
        return 0 if why is None else 1


if __name__ == "__main__":
    sys.exit(main())
