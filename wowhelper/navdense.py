"""Grade dense reverse-drop candidates without revisiting proven heading buckets."""
import math
from collections import OrderedDict
from itertools import islice

import navmap


def proven_bins(crossings, candidates):
    """A single recorded interval may prove every heading in several bins."""
    remaining = set(candidates)
    for bearing, _, _, interval, _ in crossings:
        if interval is None or interval[1] - interval[0] < navmap.OWN_CROSS_COVER:
            continue
        for k in tuple(remaining):
            center = (k * 15.0 + 7.5) if k < 24 else 0.0
            distance = abs((bearing - center + 180.0) % 360.0 - 180.0)
            # Every angle in this bin is within 7.5 degrees of its center.
            # Leave boundary cases to the scalar predicate.
            if distance < 37.499999999:
                remaining.remove(k)
        if not remaining:
            break
    return candidates - remaining


def evidence_batches(m, mx, my, tol):
    if m._own_stall_blocked(mx, my):
        return
    eps = m._eps_near(mx, my, 2.5)
    if not eps:
        return
    if (not navmap.fast_plan_on(m) or getattr(m._own_crossings, "__func__", None) is not navmap.NavMap._own_crossings
            or getattr(m._fp_own_crossings, "__func__", None) is not navmap.NavMap._fp_own_crossings):
        yield m._own_crossings(mx, my, 1.5, eps, tol)
        return
    rows = m._fp_iter_own_crossings(mx, my, 1.5, eps, tol)
    size = 64
    while batch := list(islice(rows, size)):
        yield batch
        size = min(size * 4, 4096)


class HeadingRows:
    """An edge index for one grading pass. Edge weights are applied after the pass."""

    def __init__(self, m, limit=350000):
        self.map = m
        self.cap = limit
        self.cache = OrderedDict()
        self.size = 0

    def row(self, i):
        cached = self.cache.get(i)
        if cached is not None:
            self.cache.move_to_end(i)
            return cached
        m = self.map
        x, y = m.gx[i], m.gy[i]
        groups = {}
        edges = m.gadj[i]
        for idx, (j, _) in enumerate(edges):
            angle = math.degrees(math.atan2(m.gy[j] - y, m.gx[j] - x)) % 360.0
            groups.setdefault(int(angle // 15), []).append((idx, j, angle))
        entry = len(edges) + 1, groups
        if entry[0] <= self.cap:
            while self.size + entry[0] > self.cap:
                self.size -= self.cache.popitem(last=False)[1][0]
            self.cache[i] = entry
            self.size += entry[0]
        return entry

    def marks(self, near, p0, p1, hd, mx, my, tol):
        # With exactly the same incoming roads and stalls, an added
        # crossing or successful jump cannot revoke an existing proof.
        if (p0, p1, hd) in getattr(self.map, "_street_proven", ()):
            return []
        m = self.map
        ax, ay = p0
        bx, by = p1
        left, right = min(ax, bx) - tol, max(ax, bx) + tol
        bottom, top = min(ay, by) - tol, max(ay, by) + tol
        ux, uy = math.cos(math.radians(hd)), math.sin(math.radians(hd))
        # Include boundary bins conservatively. The original angle and dot
        # product tests below decide on each edge in the remaining bins.
        active = {k for k in range(24) if abs((k * 15 + 7.5 - hd + 180.) % 360. - 180.) >= 112.499999999}
        # atan2 just below zero can round to exactly 360 after modulo.
        if abs((360. - hd + 180.) % 360. - 180.) > 120.:
            active.add(24)
        failed = set()
        batches = None
        crossings = []
        result = []
        for _, i in near:
            x, y = m.gx[i], m.gy[i]
            _, groups = self.row(i)
            selected = []
            for k in groups.keys() & active:
                if k not in active:
                    continue
                for idx, j, angle in groups[k]:
                    xx, yy = m.gx[j], m.gy[j]
                    if ((xx - x) * ux + (yy - y) * uy >= 0 or abs((angle - hd + 180.) % 360. - 180.) <= 120.
                            or (x < left and xx < left) or (x > right and xx > right)
                            or (y < bottom and yy < bottom) or (y > top and yy > top)):
                        continue
                    if (not navmap.seg_seg_le(x, y, xx, yy, ax, ay, bx, by, tol)
                            or not navmap._overlaps_episode(x, y, xx, yy, p0, p1)):
                        continue
                    if k not in failed:
                        if batches is None:
                            jump = m.jump_near(mx, my, 1.5)
                            if jump is not None and jump["state"] == "ok":
                                return []
                            batches = evidence_batches(m, mx, my, tol)
                        for batch in batches:
                            crossings.extend(batch)
                            active -= proven_bins(batch, active)
                            if k not in active:
                                break
                        if k not in active:
                            break
                        # A single episode and recording can span several batches.
                        if navmap._own_from_crossings(crossings, angle) is not None:
                            active.remove(k)
                            break
                        failed.add(k)
                    selected.append((i, idx, j))
            result.extend(sorted(selected))
            if not active:
                break
        return result
