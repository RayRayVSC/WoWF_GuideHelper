"""Defer extra parallel edges on a repeated street in a single foreground leg.

The normal builder still reads and rasterises every sample, applies every new
restriction, and recalculates connectivity on the existing recorded lines.
Only the duplicate lines are left for the next build. Never publish this view.
"""
from contextlib import contextmanager
import math

import navmap


MAX_DISTANCE = .35
MAX_POINTS = 4096


def near(a,b):
    return (a[4] is b[4] and type(a[4]) is bool and
            math.hypot(a[0]-b[0], a[1]-b[1]) <= MAX_DISTANCE)


def same_line(old,new):
    """Discrete Frechet check. Every point on both lines must match in order."""
    if (not 2 <= len(old) <= MAX_POINTS or not 2 <= len(new) <= MAX_POINTS
            or not near(old[0],new[0]) or not near(old[-1],new[-1])):
        return False
    previous = {0}
    work = 0
    for pt in new:
        # Each step may advance either track by one point, or both together.
        now = set()
        first, last = min(previous), max(previous)
        for j in range(first,len(old)):
            work += 1
            if work > 20*(len(old)+len(new)):
                return False
            if j > last+1 and j-1 not in now:
                break
            if (j in previous or j-1 in previous or j-1 in now) and near(old[j],pt):
                now.add(j)
        if not now:
            return False
        previous = now
    return len(old)-1 in previous


def redundant(m,old_count,last_size,nodes):
    cp = m._wcache["polys"]
    if (m.exec_polys is not cp or not old_count < len(cp) <= old_count+12 or len(cp[old_count-1]) != last_size
            or m._gr["shapes"] != m.shapes or getattr(m,"_force_full",False)):
        return False
    extra = cp[old_count:]
    count = sum(map(len,extra))
    if not 100 <= count <= MAX_POINTS:
        return False
    levels = any(sh.get("cat") == "levels" for sh in m.shapes)
    if levels:
        from street_continuation import outside_levels
        # Check both old and new lines against the expanded bounds of every zone.
        if not outside_levels(m,[(p[0],p[1]) for line in extra for p in line]):
            return False
    budget = 128
    for line in extra:
        if not 2 <= len(line) or any(not 0 < b[3]-a[3] <= navmap.EXEC_JOIN_S or
                                    not math.hypot(b[0]-a[0],b[1]-a[1]) <= navmap.JOIN_STEP_YD
                                    for a,b in zip(line,line[1:])):
            return False
        for k in range(old_count-1,-1,-1):
            old = cp[k]
            if not old or not near(old[0],line[0]) or not near(old[-1],line[-1]):
                continue
            budget -= 1
            if budget < 0:
                return False
            if same_line(old,line):
                if levels and not outside_levels(m, [(p[0],p[1]) for p in old]):
                    continue
                break
        else:
            return False
    n = len(m.gx)
    return (n < len(nodes["gx"]) and m._graph_prefix(nodes) == n
            and all(k == navmap.VERIFIED for k in nodes["gkind"][n:]))


@contextmanager
def existing_streets(m):
    """Only scope the node layout. Never suppress input rows or hazard recomputation."""
    cache = getattr(m,"_wcache",None) or {}
    polys = cache.get("polys")
    if (not polys or "_graph_nodes" in vars(m) or not m._snap.get("incremental")
            or not m._snap.get("heavy") or m.mapid != 1453):
        yield
        return
    original = m._graph_nodes
    count, size = len(polys), len(polys[-1])
    pending = []
    def graph_nodes():
        nodes = original()
        try:
            if cache is not m._wcache or not redundant(m,count,size,nodes):
                return nodes
        except (OSError,ValueError,TypeError,IndexError,KeyError,AttributeError,OverflowError):
            return nodes
        n = len(m.gx)
        pending.append(len(nodes["gx"])-n)
        return {k:v if k == "nseed" else v[:n] for k,v in nodes.items()}
    try:
        m._graph_nodes = graph_nodes
        yield
        if pending:
            m._snap["pending_lines"] = sum(pending)
            import navsnap
            navsnap._say(m,"compact map: refreshed terrain; %d repeated street nodes left for the next build"
                         % sum(pending))
    finally:
        vars(m).pop("_graph_nodes",None)
