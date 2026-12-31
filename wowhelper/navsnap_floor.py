"""Prove floor-distance bounds using existing local ground edges of a compact map."""
import math

import navmap


def destinations(rows):
    if rows is None:
        return None
    if type(rows) is list and rows:
        # A native build keeps directed (destination, weight) pairs in mutable lists.
        # local_ground validates these rows and coordinates again before every reuse.
        return lambda i: [j for j, _ in rows[i]]
    direct = getattr(rows, "_destinations", None)
    if direct is not None:
        return direct
    from navsnap_delta import ChangedRows
    if not isinstance(rows, ChangedRows) or not hasattr(rows.base, "_destinations"):
        return None

    def changed(i):
        if i < rows.base_length and i not in rows.changed:
            return rows.base._destinations(i)
        return [j for j, _ in rows[i] or ()]
    return changed


def local_rows(nodes, neighbors, np):
    parts, counts = [], []
    total = 0
    for i in nodes:
        row = neighbors(int(i))
        total += len(row)
        if total > 2500000:
            return None
        counts.append(len(row))
        parts.append(np.asarray(row, dtype=np.int32))
    return counts, np.concatenate(parts)


def local_coords(m, nodes, np):
    x = np.fromiter((m.gx[i] for i in nodes), dtype=float, count=len(nodes))
    y = np.fromiter((m.gy[i] for i in nodes), dtype=float, count=len(nodes))
    return x, y


def local_unchanged(m, index, guard, neighbors, np):
    # Row lists and coordinates may be edited in place without a new graph object.
    # Only paths entirely inside this subgraph certify a bound. Check its exact
    # directed destination rows and coordinates, including rows with no destinations.
    if max(index) >= min(len(m.gx), len(m.gy), len(m.gadj_all)):
        return False
    x, y, counts, adjacent = guard
    now_x, now_y = local_coords(m, index, np)
    if not np.array_equal(now_x, x) or not np.array_equal(now_y, y):
        return False
    rows = local_rows(index, neighbors, np)
    return rows is not None and rows[0] == counts and np.array_equal(rows[1], adjacent)


def local_ground(m, source, wanted, neighbors, np, csr_matrix):
    """A bounded directed subgraph. Omitting a node may lose a proof but can never create one."""
    immutable = hasattr(m.gadj_all, "_destinations")
    cached = m._snap.get("local_ground")
    if cached is not None:
        previous, gx, gy, generation, index, graph, guard = cached
        if (previous is m.gadj_all and gx is m.gx and gy is m.gy and generation == getattr(m, "_build_gen", 0)
                and source in index and all(i in index for i in wanted)
                and (immutable or local_unchanged(m, index, guard, neighbors, np))):
            return index, graph

    sx, sy = m.gx[source], m.gy[source]
    farthest = max(math.hypot(m.gx[i] - sx, m.gy[i] - sy) for i in wanted)
    radius = max(16.0, farthest + 3.0)
    if radius > 32.0:
        return None
    nodes = np.array(sorted(i for _, i in m.nodes_near(sx, sy, radius)), dtype=np.int32)
    if len(nodes) > 24000:
        return None
    index = {int(k): i for i, k in enumerate(nodes)}
    if source not in index or any(k not in index for k in wanted):
        return None
    rows = local_rows(nodes, neighbors, np)
    if rows is None:
        return None
    counts, adjacent = rows
    if len(m.gx) <= 1000000 and len(adjacent) and adjacent.min() >= 0 and adjacent.max() < len(m.gx):
        rank = np.full(len(m.gx), -1, dtype=np.int32)
        rank[nodes] = np.arange(len(nodes), dtype=np.int32)
        local = rank[adjacent]
        inside = local >= 0
    else:
        local = np.minimum(np.searchsorted(nodes, adjacent), len(nodes) - 1)
        inside = nodes[local] == adjacent
    starts = np.repeat(np.arange(len(nodes), dtype=np.int32), counts)[inside]
    ends = local[inside].astype(np.int32)
    x, y = local_coords(m, nodes, np)
    lengths = np.hypot(x[starts] - x[ends], y[starts] - y[ends])
    offsets = np.empty(len(nodes) + 1, dtype=np.int32)
    offsets[0] = 0
    np.cumsum(np.bincount(starts, minlength=len(nodes)), out=offsets[1:])
    graph = csr_matrix((lengths, ends, offsets), shape=(len(nodes), len(nodes)))
    guard = None if immutable else (x, y, counts, adjacent)
    m._snap["local_ground"] = m.gadj_all, m.gx, m.gy, getattr(m, "_build_gen", 0), index, graph, guard
    return index, graph


def proves(m, source, bounds, neighbors):
    # _lad_row includes each outgoing ground edge at its Euclidean length. A path on the
    # subgraph is an upper bound, including when a portal or a side hop would be shorter.
    # The level check only compares SEED nodes. A neighborhood with
    # thousands of recorded visits can have no such comparison at all.
    # Source selection and nostep checks remain in clear_floor.
    if not bounds:
        return True
    try:
        import numpy as np
        from scipy.sparse import csr_matrix
        from scipy.sparse.csgraph import dijkstra
    except ImportError:
        return False
    local = local_ground(m, source, bounds, neighbors, np, csr_matrix)
    if local is None:
        return False
    index, graph = local
    distance = dijkstra(graph, directed=True, indices=index[source], limit=max(bounds.values()))
    # Borderline comparisons go to the reference search. The margin exceeds accumulated
    # rounding for the bounded, nonnegative paths above.
    return all(distance[index[k]] + 1e-7 < limit for k, limit in bounds.items())


def clear_floor(m, x, y, radius, neighbors):
    wx, wy = m.to_yd(x, y)
    ground = m.gadj_all
    src = next(((d, i) for d, i in m.nodes_near(wx, wy, navmap.LEVEL_SRC_YD + 2.0)
                if m.gkind[i] == navmap.SEED and (m.gadj[i] or ground[i])), None)
    if src is None:
        src = next(((d, i) for d, i in m.nodes_near(wx, wy, navmap.LEVEL_SRC_YD)
                    if m.gadj[i] or ground[i]), None)
    if src is None:
        return None
    incoming = {p["head"] for p in getattr(m, "gportals", ())}
    # A level row can only contain a side-hop if it has an outgoing edge or an incoming portal.
    bounds = {i: navmap.LEVEL_K * d + navmap.LEVEL_ADD - src[0] for d, i in m.nodes_near(wx, wy, radius)
              if m.gkind[i] == navmap.SEED and (len(neighbors(i)) or i in incoming)}
    if not proves(m, src[1], bounds, neighbors):
        return None
    blocked = m.in_nostep(x, y)
    reason = (blocked.get("reason") or "nostep shape") if blocked is not None else None
    return dict(ambiguous=reason is not None, r=radius, src_yd=src[0], far=0, far_groups=[],
                checked=len(bounds), nostep=reason)


def install(m):
    original_pieces, original_check = type(m).level_pieces, type(m)._level_check

    def pieces(nodes):
        nodes = list(nodes)
        neighbors = destinations(getattr(m, "gadj_all", None))
        if neighbors is not None and len(nodes) >= 48:
            source = nodes[0]
            x, y = m.gx[source], m.gy[source]
            cap = navmap.LEVEL_K * 20.0 + navmap.LEVEL_ADD
            bounds = {i: min(cap, navmap.LEVEL_K * math.hypot(m.gx[i]-x, m.gy[i]-y) + navmap.LEVEL_ADD)
                      for i in nodes}
            if proves(m, source, bounds, neighbors):
                return [nodes]
        return original_pieces(m, nodes)

    def check(x, y, radius):
        neighbors = destinations(getattr(m, "gadj_all", None))
        if neighbors is not None:
            result = clear_floor(m, x, y, radius, neighbors)
            if result is not None:
                return result
        return original_check(m, x, y, radius)

    m.level_pieces, m._level_check = pieces, check
