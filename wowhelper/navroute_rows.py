"""One-pass access to exactly the same ordered edges during a known-ground search."""
import heapq
import math


def _known_search(m, rows, plan, costs, came, goals, avoid, limit, reach_key, unreachable, x, y):
    """Same heap order and distances as NavMap._fp_search for unconstrained graph-only routes."""
    import navmap
    gx, gy = m.gx, m.gy
    n = len(gx)
    hyp, cv = math.hypot, navmap.COST_VERIFIED
    push, pop = heapq.heappush, heapq.heappop
    # Unseen, closed, blocked and near a restricted polygon. Use the regular exact
    # segment test if either endpoint is in the last group.
    state = bytearray(n)
    if avoid:
        for k in m.avoid_near:
            state[k] = 3
        for k in m.avoid_nodes:
            state[k] = 2
    blocked = m.edge_in_avoid
    queue, count = [], 0
    best = [1e18] * n
    for k, val in costs.items():
        best[k] = val
        count += 1
        push(queue, (val + hyp(gx[k]-x, gy[k]-y)*cv, count, k))
    expanded = plan.nodes
    while queue:
        _, _, k = pop(queue)
        flag = state[k]
        if flag == 1:
            continue
        if k in goals:
            plan.nodes = expanded
            return k
        expanded += 1
        if expanded > limit:
            break
        if reach_key is not None and expanded >= navmap.REACH_TEST_AFTER:
            plan.nodes = expanded
            if unreachable():
                return navmap._FP_LAZY
            reach_key = None
        state[k] = 1
        if flag == 2:
            continue
        gk = best[k]
        for j, weight in rows[k]:
            if flag or state[j]:
                if state[j] in (1, 2) or blocked(k, j):
                    continue
            value = gk + weight
            if value < best[j]:
                best[j] = costs[j] = value
                came[j] = k
                count += 1
                push(queue, (value + hyp(gx[j]-x, gy[j]-y)*cv, count, j))
    plan.nodes = expanded
    return None


def _forward(m, i, adj):
    """Filter by the source's kind row while retaining adjacency order and duplicates."""
    kinds = m.gekind
    memo = vars(m).get("_fp_fx_memo")
    if (memo is None or memo[0] is not m.gx or memo[1] is not adj or memo[2] is not kinds
            or memo[3] != len(kinds)):
        memo = m._fp_fx_memo = (m.gx, adj, kinds, len(kinds), {})
    rows = memo[4]
    if i not in rows:
        labels = kinds._rows[i] if i < kinds._noff else {}
        if labels is None:
            labels = kinds._row(i)
        if not labels:
            rows[i] = []
        elif adj._rows[i] is not None:
            rows[i] = [j for j, _ in adj._rows[i] if labels.get(j) == "fx"]
        else:
            ids = memoryview(adj._nb)[adj._ip[i]:adj._ip[i+1]]
            rows[i] = [j for j in ids if labels.get(j) == "fx"]
    return rows[i]


class ScanRows:
    __slots__ = ("adj", "changed", "ends", "nbr", "weights", "memo")

    def __init__(self, adj, source):
        self.adj = adj
        self.changed = adj.changed if source is not adj else None
        self.ends = source._ip
        self.memo = source._rows
        self.nbr = memoryview(source._nb)
        self.weights = memoryview(source._w)
        if (self.nbr.ndim != 1 or self.weights.ndim != 1 or self.nbr.format not in ("i", "I", "l", "L", "q", "Q")
                or self.weights.format != "d" or len(self.nbr) != len(self.weights)):
            raise ValueError("use ordinary rows")

    def __getitem__(self, index):
        if (type(index) is not int or not 0 <= index < len(self.memo) or
                (self.changed is not None and (index in self.changed or index >= self.adj.base_length
                                               or index >= self.adj.length))):
            return self.adj[index]
        entry = self.memo[index]
        if entry is not None:
            return entry
        a, b = self.ends[index], self.ends[index+1]
        return zip(self.nbr[a:b], self.weights[a:b])


class SearchView:
    __slots__ = ("model", "gadj")

    def __init__(self, model, rows):
        self.model, self.gadj = model, rows

    def __getattr__(self, key):
        return getattr(self.model, key)


def _crossing_pace(m, wx, wy, heading, r=1.0, tol=None):
    """Stop only at conclusive run evidence. A walk may still be upgraded."""
    import navmap
    if m._own_stall_blocked(wx, wy):
        return None
    eps = m._eps_near(wx, wy, r + 1.)
    if not eps:
        return None
    if tol is None:
        tol = navmap.OWN_CROSS_TOL_YD
    pending = []
    for row in m._fp_iter_own_crossings(wx, wy, r, eps, tol):
        bearing, _, _, interval, ran = row
        if abs((bearing - heading + 180.) % 360. - 180.) > 45.:
            continue
        if ran and interval is not None and interval[1] - interval[0] >= navmap.OWN_CROSS_COVER:
            return "run"
        pending.append(row)
    # Preserve all partial, overlapping and marginal intervals in native order.
    return navmap._own_from_crossings(pending, heading)


def _install_pace(m, view_type, changed_type):
    import navmap
    if type(m) is not navmap.NavMap or "own_passed" in vars(m):
        return
    original = m.own_passed

    def pace(wx, wy, heading, r=1.0, tol=None):
        if (type(m.gadj) in (view_type, changed_type) and navmap.fast_plan_on(m)
                and "_own_crossings" not in vars(m) and "_fp_own_crossings" not in vars(m)):
            return _crossing_pace(m, wx, wy, heading, r, tol)
        return original(wx, wy, heading, r, tol)

    m.own_passed = pace


def install(m, view_type, changed_type, reach=True, kind_type=None):
    """Use the normal map on every fallback. The proxy lives for just one call."""
    search = getattr(m, "_fp_search", None)
    subset = getattr(m, "_fp_reach_subset", None)
    if search is None or subset is None or "_fp_search" in vars(m) or "_fp_reach_subset" in vars(m):
        return

    def scan(P, g, came, goals, explore, *args, **kwargs):
        rows = getattr(m, "gadj", None)
        base = rows.base if type(rows) is changed_type else rows
        if not explore and type(base) is view_type:
            try:
                view = SearchView(m, ScanRows(rows, base))
            except (TypeError, ValueError, AttributeError, BufferError):
                pass
            else:
                if (not kwargs and len(args) == 15 and not args[0] and args[1] is None and args[2] is None
                        and len(rows) >= 100000 and len(m.gx) == len(rows)
                        and (not args[3] or (type(getattr(m, "avoid_nodes", None)) is set
                                             and type(getattr(m, "avoid_near", None)) is set))
                        and all(type(k) is int and 0 <= k < len(rows) for k in g)):
                    return _known_search(m, view.gadj, P, g, came, goals, args[3], *args[5:10])
                return type(m)._fp_search(view, P, g, came, goals, explore, *args, **kwargs)
        return search(P, g, came, goals, explore, *args, **kwargs)

    def narrow(start, nodes):
        m.ensure()
        rows = getattr(m, "gadj", None)
        if type(rows) in (view_type, changed_type) and len(rows) >= 100000:
            requested = set(nodes)
            if not requested:
                return set()
            return requested.intersection(m.reachable_nodes(start))
        return subset(start, nodes)

    m._fp_search = scan
    _install_pace(m, view_type, changed_type)
    if kind_type is not None and hasattr(m, "_fp_fx_row") and "_fp_fx_row" not in vars(m):
        original = m._fp_fx_row
        def forward(i):
            if type(m.gadj) is view_type and type(m.gekind) is kind_type and type(i) is int and 0 <= i < len(m.gadj):
                return _forward(m, i, m.gadj)
            return original(i)
        m._fp_fx_row = forward
    if reach:
        m._fp_reach_subset = narrow
