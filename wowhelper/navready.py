"""A completed incremental plan can survive interruption during builder/index serialization.

There is one replaceable set per map. No new build cache, no snapshot pointer changes.
Readers check the original graph AND the newly computed state. Never extend this
checkpoint: only the ordinary learner can issue the next complete generation.
"""
import gc
import hashlib
import json
import math
import os
import pickle
import shutil
import time

import navsnap as ns
import navsnap_delta as delta

STAMP = "walk_ready.json"
SMALL = "walk_ready.pkl"
ROWS = "walk_changes.pkl"
MAX_ROWS = 50000
MAX_EDGES = 1200000
MAX_BYTES = 96 << 20
VERSION = 1
DATA_ERRORS = (ValueError, KeyError, OSError, OverflowError, EOFError, pickle.PickleError,
               TypeError, IndexError, AttributeError, AssertionError, ImportError)


def signature(folder, meta):
    data = json.dumps(meta, sort_keys=True, separators=(",", ":")).encode("ascii")
    return [os.path.basename(folder), hashlib.sha256(data).hexdigest()]


def delta_rows(g, n):
    if not 0 <= g.base_length <= min(n, len(g.base)) or len(g) != n or len(g.changed) > MAX_ROWS:
        raise ValueError("unsupported change count")
    if any(i not in g.changed for i in range(g.base_length, n)):
        raise ValueError("updated graph has an unset row")
    if (not all(type(i) is int and 0 <= i < n for i in g.changed)
            or sum(len(row) for row in g.changed.values()) > MAX_EDGES):
        raise ValueError("oversized or incomplete rows")
    return g.base_length, g.changed


def pack(m):
    a, b, k = m.gadj, m.gadj_all, m.gekind
    if type(a) is not delta.PlanRows or type(b) is not delta.ChangedRows or type(k) is not delta.ChangedKinds:
        raise ValueError("not an incremental graph")
    if len(k.added) + len(k.replaced) + len(k.removed) > MAX_EDGES:
        raise ValueError("oversized kinds")
    n = len(m.gx)
    return (delta_rows(a, n), delta_rows(b, n), k.added, k.removed, k.replaced)


def unpack(products, reverse, n, edits):
    a, b, added, removed, replaced = edits
    travel = delta.PlanRows(products["gadj"], reverse)
    ground = delta.ChangedRows(products["gadj_all"])
    for graph, (limit, rows) in ((travel, a), (ground, b)):
        graph.base_length, graph.length, graph.changed = limit, n, rows
        delta_rows(graph, n)
    kinds = delta.ChangedKinds(products["gekind"])
    kinds.added, kinds.removed, kinds.replaced = added, removed, replaced
    return dict(gadj=travel, gadj_all=ground, gekind=kinds), delta.ReverseRows(travel)


def graph_stats(folder, meta):
    stats = {}
    for name in meta["files"]:
        if not name.endswith(".npy"):
            continue
        st = os.stat(os.path.join(folder, name))
        stats[name] = [st.st_ino, st.st_mtime_ns, st.st_size]
    return stats


def save(m, tmp, new, small_crc, say):
    """Called inside write_snapshot after small.pkl, before the more expensive full serialization."""
    began = time.monotonic()
    base = getattr(m.gadj, "ready_source", None)
    if not base or not new.get("learner", {}).get("mapped_builder"):
        return
    cd = ns.cache_dir(m)
    def path(name):
        return os.path.join(cd, name)
    def staging(name):
        return os.path.join(tmp, name)
    try:
        folder, meta, why = ns.current(m)
        if (why or signature(folder, meta) != base[0] or graph_stats(folder, meta) != base[1]
                or meta["format"] != ns.SHARED_GROUND_FORMAT or meta["pre_attrs"] != new["pre_attrs"]
                or not ns.cache_fits(meta, new["cache_stat"]) or meta["inputs"] == new["inputs"]):
            return
        marker = {k:new[k] for k in ("key","n","map","inputs","cell_sig","cache_stat","build_gen")}
        marker.update(version=VERSION, origin=base, small=[os.path.getsize(staging("small.pkl")), small_crc])
        if marker["small"][0] > 384 << 20:
            return
        edits = pack(m)
        crc = ns.write_checked_pickle(staging(ROWS), edits)
        size = os.path.getsize(staging(ROWS))
        if size > MAX_BYTES:
            return
        marker["changes"] = [size, crc]
        # Single bounded copy of the existing pickle. No second serialization,
        # and no shared writable files between the two publications.
        shutil.copyfile(staging("small.pkl"), staging(SMALL))
        with open(staging(STAMP), "x", encoding="ascii", newline="\n") as out:
            json.dump(marker, out, sort_keys=True)
        if (ns._norm(m._input_sig()) != new["inputs"] or ns._norm(m._cell_sig()) != new["cell_sig"]
                or ns.cache_stat(m) != new["cache_stat"]):
            return
        # A kill between replacements leaves a mismatch, rejected before unpickling either file.
        for name in (SMALL, ROWS, STAMP):
            os.replace(staging(name), path(name))
        say("%s compact map: planning checkpoint ready (%d + %d changed rows, %.2f MiB, %.3f s)" %
            (ns.stamp(), len(edits[0][1]), len(edits[1][1]), size/2**20, time.monotonic()-began))
    except DATA_ERRORS as exc:
        say("compact map: skipping planning checkpoint (%s)" % str(exc)[:120])
    finally:
        for name in (SMALL, ROWS, STAMP):
            try:
                os.unlink(staging(name))
            except FileNotFoundError:
                pass


def read_marker(m):
    with open(os.path.join(ns.cache_dir(m), STAMP), "rb") as f:
        raw = f.read(128*1024+1)
    if len(raw) > 128*1024:
        raise ValueError("oversized marker")
    return json.loads(raw)


def validate(m, marker, attrs):
    if (marker["version"] != VERSION or marker["map"] != 1453 or m.mapid != 1453
            or marker["key"] != ns._norm(m._cache_key()) or marker["cache_stat"] != ns.cache_stat(m)
            or marker["inputs"] != ns._norm(m._input_sig()) or marker["cell_sig"] != ns._norm(m._cell_sig())
            or not 0 < marker["small"][0] <= 384 << 20 or not 0 < marker["changes"][0] <= MAX_BYTES):
        return
    folder, meta, why = ns.current(m)
    if (why or meta["format"] != ns.SHARED_GROUND_FORMAT or meta["inputs"] == marker["inputs"]
            or signature(folder, meta) != marker["origin"][0] or graph_stats(folder, meta) != marker["origin"][1]
            or ns.why_stale(m, folder, meta, attrs, check_inputs=False, include_builder=False)):
        return
    return folder, meta


def load(m, marker, folder, meta):
    cd = ns.cache_dir(m)
    products, rev, _ = ns.load(folder, meta, graph_only=True)
    restore = gc.isenabled()
    gc.disable()
    try:
        edits = ns.read_checked_pickle(os.path.join(cd, ROWS), *marker["changes"])
        st = ns.read_checked_pickle(os.path.join(cd, SMALL), *marker["small"])
        if (ns._norm(st["_inputs_sig_built"]) != marker["inputs"] or ns._norm(st["_sig_cells"]) != marker["cell_sig"]
                or len(st["gx"]) != marker["n"] or st["_build_gen"] != marker["build_gen"]
                or not st.get("_built") or not st.get("built_once") or not st.get("_built_here")):
            raise ValueError("checkpoint state differs")
        graph, reverse = unpack(products, rev, marker["n"], edits)
        st.update(graph)
        return st, reverse
    finally:
        if restore:
            gc.enable()


def try_attach(m):
    if (m.mapid != 1453 or os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") != "1"
            or os.environ.get("NAVDRIVE_MENU_HANDOFF") != "1" or os.environ.get("NAVMAP_FULL_BUILD") == "1"):
        return
    t0 = time.monotonic()
    if not os.path.isfile(os.path.join(ns.cache_dir(m), STAMP)):
        return
    try:
        marker = read_marker(m)
        attrs = ns.pre_attrs(m)
        source = validate(m, marker, attrs)
        if not source:
            return
        free = ns._free_gb()
        if free is None or not math.isfinite(free) or free < ns.LEARN_ABORT_FREE_GB:
            return
        folder, meta = source
        st, rev = ns._menu_read(m, load, m, marker, folder, meta)
        if read_marker(m) != marker or not validate(m, marker, ns.pre_attrs(m)):
            return
    except DATA_ERRORS as exc:
        ns._say(m, "compact map: planning checkpoint rejected (%s)" % str(exc)[:120])
        return
    before = vars(m).copy()
    try:
        ns.attach(m, folder, marker, st, rev)
        m._snap["attached"]["ready"] = True
    except BaseException:
        vars(m).clear()
        vars(m).update(before)
        m._snap["attached"] = None
        raise
    elapsed = time.monotonic()-t0
    m.build_wall_main = getattr(m, "build_wall_main", 0.) + elapsed
    ns._say(m, "compact map: planning from completed update (%d nodes; loaded in %.3f s)" %
            (marker["n"], elapsed))
    return m.build_info
