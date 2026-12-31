"""Exact membership for the few travel nodes tested by keep_near_end."""
import heapq


class Reach:
    # A discovered directed path proves membership. Failure of this bounded
    # search does not prove anything: get the original exhaustive set once.
    def __init__(self, m, start, source, stop, budget=6144):
        self.m, self.start, self.stop = m, start, stop
        self.g, self.x, self.y = m.gadj, m.gx, m.gy
        self.left = budget
        self.front = {source}
        self.seen = {source}
        self.full = None

    def __contains__(self, target):
        if self.full is not None:
            return target in self.full
        if self.g is self.m.gadj and self.x is self.m.gx and self.y is self.m.gy:
            if target in self.seen:
                return True
            x, y = self.x[target], self.y[target]
            def score(k):
                return (self.x[k]-x)**2 + (self.y[k]-y)**2, k
            queue = [score(i) for i in self.front]
            heapq.heapify(queue)
            while queue and self.left > 0:
                if self.left % 32 == 0:
                    self.stop()
                self.left -= 1
                _, i = heapq.heappop(queue)
                self.front.remove(i)
                for j,_ in self.g[i]:
                    if j not in self.seen:
                        self.seen.add(j)
                        self.front.add(j)
                        heapq.heappush(queue, score(j))
                if target in self.seen:
                    return True
        self.stop()
        self.full = self.m.reachable_nodes(self.start)
        return target in self.full


def membership(driver, nid):
    m = driver.m
    if driver.pos is None:
        return None
    start = driver.pos[:2]
    if (driver.menu_handoff and str(nid).isascii() and str(nid).isdigit() and m.mapid == 1453
            and str(getattr(driver.ex, "keep_npc", "")) == str(nid)
            and (vars(m).get("_snap") or {}).get("attached") and not m.build_held()):
        import navsnap
        import navsnap_delta
        m.ensure()
        if type(m.gadj) in (navsnap.AdjView,navsnap_delta.PlanRows):
            near = m.nodes_near(*m.to_yd(*start),3.0)
            if near:
                memo = vars(m).get("_reach_memo")
                if memo and memo[0] is m.gx and near[0][1] in memo[1]:
                    return memo[1][near[0][1]]
                return Reach(m, start, near[0][1], driver.check_stop)
    return m.reachable_nodes(start)
