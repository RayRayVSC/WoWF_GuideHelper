"""A private planning view on proven roads, with current terrain observations.

Keep the last published node set for the lifetime of one menu order. No new
ground, links or shortcuts can be granted by an unprocessed walked.tsv tail.
Use the ordinary cell, contact and step-cost code. Decline when the existing
connections cannot be retained, or when an append boundary is uncertain.
"""
import copy
import csv
import gc
import hashlib
import json
import math
import os
import pickle
import time

import navmap
import navsnap as ns
import navsnap_delta as delta


FILENAME = "street_v1.pkl"
TRACK = "walked.tsv"
FOLDS = ("open.tsv", "void.tsv", "mmwater.tsv")
ALLOWED = {TRACK, *FOLDS, "contacts.tsv", "stepdown.tsv", "jumps.tsv", "mmcover.tsv"}
MAX_APPEND = 24 << 20
MAX_WATER_CELLS = 4096
MAX_BANK_CELLS = 512
PENDING_JOINS = 65536
MAX_FILE = 64 << 20
ERRORS = (OSError, ValueError, EOFError, KeyError, TypeError, IndexError, OverflowError,
          AttributeError, AssertionError, ImportError, pickle.PickleError)
MARKER = "street_v1.json"


def layers(state, portals):
    gr = state["_gr"]
    return dict(seed=(state.get("_scache") or ())[:3], against=gr["against"], tp=gr["tp"], portal=portals)


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def _proved_drop(m, a, b, heading):
    # Same radius, half-plane, tolerance and recorded-uphill test as the graph
    # builder. A reverse link by itself is never proof of the uphill direction.
    ci, cj = math.floor(a[0]), math.floor(a[1])
    for i in range(ci-3, ci+4):
        for j in range(cj-3, cj+4):
            for k in m.ghash.get((i, j), ()):
                x, y = m.gx[k], m.gy[k]
                for q, _ in m.gadj_all[k]:
                    xx, yy = m.gx[q], m.gy[q]
                    angle = math.degrees(math.atan2(yy-y, xx-x)) % 360.
                    if (abs((angle-heading+180.) % 360.-180.) > 90. and
                            navmap.seg_seg_le(x, y, xx, yy, *a, *b, 1.) and m.gekind.get((k, q)) in ("f", "fx")):
                        return True
    return False


def _contact_rows(v, prior, extra, rev):
    """Reprice contacts and water penalties; require exact old weights."""
    old, new = prior["odist"], v.odist
    suspect = v.seed_suspect - prior["seed_suspect"]
    wet = prior["wdist"] != v.wdist
    cells = {c for c in v.ghash if old.get(c) != new.get(c)} if old != new else set()
    wet_cells = v.ghash if wet else ()
    obstacle_nodes = set()
    if cells:
        n = len(prior["contacts"])
        require(v.contacts[:n] == prior["contacts"], "changed obstacle history")
        require(all(0 <= new.get(c, math.inf) < old.get(c, math.inf) for c in cells), "cleared obstacle")
        obstacles = {c for c in cells if not wet or new[c] != v.wdist.get(c)
                     or prior["wdist"].get(c) == v.wdist.get(c)}
        require(not obstacles or n < len(v.contacts), "changed obstacle history")
        obstacle_nodes = {i for c in obstacles for i in v.ghash[c]}
    for c in wet_cells:
        a, b = prior["wdist"].get(c, math.inf), v.wdist.get(c, math.inf)
        if a != b:
            require(1. <= b < a, "changed water clearance")
            if b < navmap.WATER_BUF:
                cells.add(c)
    cells.update(c for c in suspect if c in v.ghash)
    side_updates = getattr(v, "_bank_side_updates", ())
    if not cells and not side_updates:
        return {}
    nodes = {i for c in cells for i in v.ghash[c]} | set(side_updates)
    require(len(nodes) <= 1024, "wide contact update")
    # The compact reverse index covers travel. Ground also has blocked incoming edges.
    rows = nodes | {i for j in nodes for i in rev[j]} | {i for i, j in v.gfailed if j in nodes}
    require(len(rows) <= 4096 and not rows.intersection(extra["portal"]), "wide or portal contact update")
    require(not any(i in rows or j in nodes for i, j in extra["tp"]), "portal endpoint")
    require(not getattr(v, "_against_added", None), "pending crossing cost")
    # Each endpoint participates in many edges on a dense street. The two
    # clearance multipliers decrease monotonically with distance. Apply each
    # to its own limiting endpoint, then multiply in the builder's order.
    endpoints = {}

    def factors(side, water):
        require(math.isfinite(side) and math.isfinite(water) and side >= 0. and water >= 0.,
                "invalid side clearance")
        k = 1. + (navmap.SIDE_K_MAX-1.) * max(0., (navmap.SIDE_OK_YD-side) / navmap.SIDE_OK_YD)
        wk = 1. + (navmap.WATER_SIDE_K_MAX-1.) * min(1., (3.-water) / 2.5) if water < 3. else 1.
        return k, wk

    # Every node in the same yard cell shares both terrain penalties.
    # Missing entries mean out of range. Explicit non-finite measurements
    # must not disappear into max(0., nan) or look like missing distances.
    penalties = {}

    def penalty(water, dist, flags, cell):
        wd = water.get(cell, navmap.WATER_BUF)
        od = dist.get(cell, navmap.OBST_RANGE)
        require(math.isfinite(wd) and wd >= 0. and math.isfinite(od) and od >= 0.,
                "invalid terrain clearance")
        return (navmap.WATER_K * max(0., (navmap.WATER_BUF-wd) / navmap.WATER_BUF)
                + navmap.OBST_K * max(0., navmap.OBST_RANGE-od)
                + (1. if cell in flags else 0.))

    def endpoint(i):
        x, y = v.gx[i], v.gy[i]
        c = math.floor(x), math.floor(y)
        pair = penalties.get(c)
        if pair is None:
            pair = penalties[c] = (penalty(prior["wdist"], old, prior["seed_suspect"], c),
                                   penalty(v.wdist, new, v.seed_suspect, c))
        a, b = pair
        side, water = factors(prior["gclr"][i], prior["gwside"][i])
        new_side, new_water = factors(v.gclr[i], v.gwside[i]) if side_updates else (side, water)
        data = (x, y, a, b, side, water, new_side, new_water)
        endpoints[i] = data
        return data

    # Joins use the same endpoint penalties, length and multipliers in
    # either direction. Retain a bounded set until the other row is read.
    # A different kind, a zone or an inconsistent old price cannot reuse it.
    waiting = {i:{} for i in rows}
    remaining = PENDING_JOINS
    kinds, zones = v.gekind, v.gzone
    sqrt, finite, join_cost = math.sqrt, math.isfinite, navmap.JOIN_COST

    def price_row(i):
        nonlocal remaining
        touched = i in nodes
        side_changed = i in side_updates
        joins = waiting.pop(i)
        lookup = None
        if type(kinds) is ns.KindView and type(i) is int and 0 <= i < kinds._noff:
            lookup = kinds._rows[i]
            if lookup is None:
                lookup = kinds._row(i)
        result = []
        source = None
        for link in prior["gadj_all"][i]:
            j, recorded = link
            if not touched and j not in nodes:
                result.append(link if type(link) is tuple else (j, recorded))
                continue
            kind = lookup.get(j) if lookup is not None else kinds.get((i, j))
            if zones[i] or zones[j]:
                raise ValueError("special edge near a contact")
            join = kind == "j"
            if join:
                mirrored = joins.get(j)
                if mirrored is not None:
                    before, after = mirrored
                    if before != recorded:
                        raise ValueError("unverified road weight")
                    result.append((j, after))
                    continue
            else:
                transfer = (kind == "xb" and wet and i not in obstacle_nodes and j not in obstacle_nodes
                            and v.gbridge[i] and v.gbridge[j])
                require(transfer or kind in ("r", "f", "fx", "ru", "rx"), "special edge near a contact")
            if source is None:
                source = endpoints.get(i) or endpoint(i)
                xi, yi, a, updated_a, side_i, water_i, new_side_i, new_water_i = source
            xj, yj, b, updated_b, side_j, water_j, new_side_j, new_water_j = endpoints.get(j) or endpoint(j)
            x, y = xi-xj, yi-yj
            if join:
                # Match the builder, including rounding at an exact-weight check.
                length = sqrt(x**2 + y**2)
                base = length + join_cost
            else:
                length = math.hypot(x, y)
                base = length * (navmap.COST_VERIFIED if v.gcov[i] and v.gcov[j] else
                                 1.1 if v.gappr[i] and v.gappr[j] else navmap.COST_SEED)
            f = (side_i if side_i >= side_j else side_j) * (water_i if water_i >= water_j else water_j)
            half = length * .5
            before = (base + half * (a + b)) * f
            if side_changed or j in side_updates:
                f = ((new_side_i if new_side_i >= new_side_j else new_side_j) *
                     (new_water_i if new_water_i >= new_water_j else new_water_j))
            after = (base + half * (updated_a + updated_b)) * f
            if not join:
                reverse = (navmap.XFER_K if transfer else navmap.REVERSE_OWN_K if kind == "rx"
                           else navmap.REVERSE_K if kind == "ru" else 1.)
                before *= reverse
                after *= reverse
            if before != recorded or not finite(after) or after < recorded:
                raise ValueError("unverified road weight")
            if join and remaining:
                back = waiting.get(j)
                if back is not None and i not in back:
                    back[i] = before, after
                    remaining -= 1
            result.append((j, after))
        # This row is now complete. Count live pairs, not all pairs ever
        # computed. All duplicates in the row were checked independently.
        remaining += len(joins)
        return result

    return {i: price_row(i) for i in rows}


def _check_bank_segments(v, x, y):
    """Prove even hypothetical short connections cannot reach this closed square."""
    limit = 4.1  # above hypot(XFER_MAX_YD, .7), line, crossing and join lengths
    local = []
    for i in range(x-5,x+6):
        for j in range(y-5,y+6):
            for k in v.ghash.get((i,j), ()):
                a,b = v.gx[k],v.gy[k]
                d = math.hypot(max(x-a, 0., a-x-1), max(y-b, 0., b-y-1))
                require(d > 1., "water touches route network")
                if d < limit:
                    local.append((d,a,b))
                    require(len(local) <= 2048, "dense shoreline")
    corners = [(x,y),(x+1,y),(x+1,y+1),(x,y+1),(x,y)]
    local.sort()
    checks = 0
    for k,(d,a,b) in enumerate(local):
        if 2*d > limit:
            break
        for l in range(k+1,len(local)):
            e,u,w = local[l]
            if d+e > limit:
                break
            checks += 1
            require(checks <= 65536, "dense shoreline pairs")
            if max(a,u)<x or min(a,u)>x+1 or max(b,w)<y or min(b,w)>y+1 or math.hypot(a-u,b-w)>limit:
                continue
            require(all(navmap.seg_seg_dist(a,b,u,w,*p,*q)>1e-6
                        for p,q in zip(corners,corners[1:])), "water intersects possible crossing")


def _bank_ray(x, y, ux, uy, cells):
    """Conservative projection test for the two 12-yard side probes.

    Project the entire unit square onto the road tangent and normal.
    The probes lie at tangent coordinate zero. Keep every boundary
    and leave the actual quarter-yard sampling to _side_clearance.
    """
    half = .5 * (abs(ux) + abs(uy)) + 1e-7
    for i,j in cells:
        a,b = i+.5-x, j+.5-y
        if abs(a*ux+b*uy) <= half and abs(b*ux-a*uy) <= 12.+half:
            return True
    return False


def _shoreline(v, water):
    """Keep the original work limit for any cell that could affect a road."""
    require(len(water) <= MAX_WATER_CELLS and type(v.ghash) is dict and v.ghash and
            navmap.WATER_BUF == 5. and navmap.OBST_RANGE == 2., "changed terrain")
    # Test a whole 8x8 tile plus the same 13-cell halo as _bank_update.
    # Extra candidates are harmless. A tile without a single road node
    # cannot change a side probe, a crossing, or either endpoint penalty.
    tiles = {}
    local = set()
    for x, y in water:
        require(type(x) is int and type(y) is int, "invalid water cell")
        key = x // 8, y // 8
        if key not in tiles:
            a, b = key[0] * 8, key[1] * 8
            tiles[key] = any((i,j) in v.ghash for i in range(a-13,a+21) for j in range(b-13,b+21))
        if tiles[key]:
            local.add((x,y))
            require(len(local) <= MAX_BANK_CELLS, "changed terrain")
    return local


def _scan_bridges(v, previous, sampled):
    """Keep connectivity only if no new bridge point can be the source
    OR the target of a sideways transfer. Test a superset of the builder's
    rays. Even a candidate later rejected as a duplicate can hide the
    previous nearest transfer, so reject it here too."""
    changed = [i for i, flag in sampled.items() if flag != previous[i]]
    require(len(changed) <= 1024, "wide bridge update")
    result = list(previous)
    directions = {}
    checked = 0

    def direction(i):
        if i not in directions:
            ux, uy = v._node_dir(i, v.gx, v.gy, v.gpoly, len(v.gx))
            require(abs(math.hypot(ux, uy)-1.) < 1e-9, "unknown bridge direction")
            directions[i] = ux, uy
        return directions[i]

    for i in changed:
        require(not previous[i] and sampled[i] and v.galive[i], "lost bridge")
        direction(i)
        result[i] = True
    # The builder requires a lateral gap of 1..XFER_MAX_YD and
    # longitudinal offset <= .7 yd. Add a conservative rounding margin.
    margin = 1e-7
    radius = math.ceil(math.hypot(navmap.XFER_MAX_YD, .7) + margin)
    for i in changed:
        x, y = math.floor(v.gx[i]), math.floor(v.gy[i])
        require(i in v.ghash.get((x, y), ()), "missing bridge node")
        for cx in range(x-radius, x+radius+1):
            for cy in range(y-radius, y+radius+1):
                for j in v.ghash.get((cx, cy), ()):
                    checked += 1
                    require(checked <= 200000, "dense bridge scan")
                    if not result[j] or v.gpoly[i] == v.gpoly[j]:
                        continue
                    dx, dy = v.gx[j]-v.gx[i], v.gy[j]-v.gy[i]
                    for ux, uy in (direction(i), direction(j)):
                        side = abs(dy*ux-dx*uy)
                        along = abs(dx*ux+dy*uy)
                        require(math.isfinite(side) and math.isfinite(along) and
                                (side < 1.-margin or side > navmap.XFER_MAX_YD+margin or along > .7+margin),
                                "possible bridge transfer")
    return result


def _bank_update(v, prior, additions, stationary=False):
    """Recompute the same side probes as NavMap, on the same live nodes.

    A 13-cell square bounds the probe's inputs. It is not a road closure.
    Refuse water within the edge footprint, including bridge transfers.
    Graph nodes are spaced <2 NODE_STEP apart by _poly_chunks. A crossing
    uses the closest endpoints of segments within JOIN_YD. A transfer is
    at most hypot(XFER_MAX_YD, .7) long. Every sample on any of these
    edges is within three cells of at least one endpoint.
    """
    require(type(v) is navmap.NavMap and v.mapid == 1453 and
            navmap.NODE_STEP == 1. and navmap.JOIN_YD == .7 and navmap.XFER_MAX_YD == 4.,
            "unknown water footprint")
    touched = set()
    adjacent = {}
    total = 0
    for x, y in additions:
        near = False
        for i in range(x-13, x+14):
            for j in range(y-13, y+14):
                group = v.ghash.get((i,j))
                if group:
                    radius = max(abs(x-i), abs(y-j))
                    if radius <= navmap.WATER_BUF and math.hypot(x-i, y-j) <= navmap.WATER_BUF:
                        require(prior["wdist"].get((x,y)) == 1., "unknown shoreline")
                    near |= radius <= 3
                    if (i,j) not in adjacent:
                        total += len(group)
                        require(total <= 16384, "wide water update")
                        adjacent[i,j] = []
                    adjacent[i,j].append((x,y))
        if near:
            _check_bank_segments(v, x, y)
    for cell,water in adjacent.items():
        for k in v.ghash[cell]:
            ux,uy = v._node_dir(k, v.gx, v.gy, v.gpoly, len(v.gx))
            require(math.isfinite(ux) and math.isfinite(uy), "unknown probe direction")
            if _bank_ray(v.gx[k],v.gy[k],ux,uy,water):
                touched.add(k)
    if not touched:
        return
    clr, ws, bridge = {}, {}, {}
    v._side_clearance(v.gx, v.gy, v.gpoly, v.galive, v.ghash, len(v.gx),
                      idx=sorted(touched), out=(clr, ws, bridge))
    v._bank_side_updates = set()
    for i in touched:
        require(stationary or bridge[i] == prior["gbridge"][i], "changed bridge transfer")
        require(0. <= clr[i] <= prior["gclr"][i] and 0. <= ws[i] <= prior["gwside"][i],
                "increased side clearance")
        if (min(navmap.SIDE_OK_YD, clr[i]) != min(navmap.SIDE_OK_YD, prior["gclr"][i])
                or min(3., ws[i]) != min(3., prior["gwside"][i])):
            v._bank_side_updates.add(i)
    # Keep the newly measured distances for planning and speed checks.
    # Do not modify the published lists, even on a later validation failure.
    if stationary and any(bridge[i] != prior["gbridge"][i] for i in touched):
        v.gbridge = _scan_bridges(v, prior["gbridge"], bridge)
    v.gclr = list(prior["gclr"])
    v.gwside = list(prior["gwside"])
    for i in touched:
        v.gclr[i], v.gwside[i] = clr[i], ws[i]


def _reuse(v, prior, extra, rev, info):
    # Preserve connectivity and exact geometry. Only additions of raster
    # water can change clearance. Always use the newly derived distances.
    for attr in ("exact_cells", "shapes", "closed", "known_stalls", "soft"):
        require(getattr(v, attr) == prior[attr], "changed " + attr)
    # Close-up water on a seed cell that is already VERIFIED by prior
    # executor samples adds a penalty and the normal narrow approach checks.
    # Keep both, never promote ground or clear an existing caution.
    if v.seed_suspect != prior["seed_suspect"]:
        added = v.seed_suspect - prior["seed_suspect"]
        # water_src indexes a single centre. The actual near observation
        # covers four cells, as computed by _fold_mmwater. Require that
        # exact evidence and disregard retracted sources.
        seen = v._fold_cache["mmwater.tsv"]["state"]
        retracted = {r.get("src","") for r in navmap.read_tsv(v.path("retract.tsv"))}
        require(prior["seed_suspect"] < v.seed_suspect and len(added) <= 32 and
                all(v.cls.get(c) == prior["cls"].get(c) == navmap.VERIFIED and
                    any(c in layers[1] for src,layers in seen.items() if src not in retracted)
                    for c in added),
                "changed seed_suspect")
    if v.cls != prior["cls"]:
        before = prior["cls"]
        require(0 < len(v.cls)-len(before) <= MAX_WATER_CELLS and
                all(v.cls.get(c) == value for c,value in before.items()), "changed terrain")
        additions = v.cls.keys() - before.keys()
        require(all(v.cls[c] == navmap.WATER for c in additions), "changed terrain")
        _bank_update(v, prior, additions if len(additions) <= MAX_BANK_CELLS else _shoreline(v, additions),
                     stationary=extra.get("stationary", False))
    else:
        require(prior["wdist"] == v.wdist, "unexplained water distance")
    contacts = _contact_rows(v, prior, extra, rev)
    require(v.stepdowns[:len(prior["stepdowns"])] == prior["stepdowns"], "rewritten steps")
    for coords, air in prior["stepdown_air"].items():
        require(v.stepdown_air.get(coords) == air, "changed drop duration")
    for a, b, h, xy, kind in v.stepdowns[len(prior["stepdowns"]):]:
        if kind == "drop" and v.stepdown_air.get(tuple(xy), 0.) > navmap.DROP_UP_JUMP_MS:
            require(_proved_drop(v, a, b, h), "unproven return over new drop")
    # A failed or untested jump can revoke an old stall exemption. Only allow
    # identical histories, successful additions and upgrades, never a downgrade.
    old = prior["jumps"]
    require(len(v.jumps) >= len(old), "removed jump")
    for i, jp in enumerate(v.jumps):
        if i < len(old):
            require(all(jp[k] == old[i][k] for k in ("x", "y", "wx", "wy", "h")), "moved jump")
            if jp["state"] == old[i]["state"]:
                continue
        require(jp["state"] == "ok", "new jump restriction")
    # Keep failed edges even if a new jump would grant passage. Only reweight
    # the original neighbour lists. _against_costs replays near new steps and
    # jumps, restoring base weights via U (ground rows before portal insertion).
    v.gadj = delta.PlanRows(prior["gadj"], rev)
    if contacts:
        v.gadj_all = delta.ChangedRows(prior["gadj_all"], contacts)
        for i, row in contacts.items():
            v.gadj[i] = [(j,w) for j,w in row if (i,j) not in v.gfailed]
    info["contact_rows"] = len(contacts)
    # Only weights can change. During _against_costs the neighbour IDs are
    # still the original IDs. Read the existing forward index without expanding rows.
    import navroute_rows
    v._fp_fx_row = lambda i: navroute_rows._forward(v, i, prior["gadj"])
    v._gr = dict(against_prev=extra["against"], U=delta.ChangedRows(v.gadj_all, extra["portal"]),
                 tp=extra["tp"], failed=v.gfailed, redo=set(contacts), n_old=len(v.gx), ogx=v.gx, ogy=v.gy)
    require(extra["against"]["cost"] == float(getattr(v, "against_cost_yd", navmap.AGAINST_COST_YD)),
            "changed step cost")
    # For a fixed graph every former crossing is still available in its
    # original heading bucket. Added evidence can remove marks, never create
    # one for a previously clear episode. Only use explicit empty mark lists.
    old_marks = extra["against"]["marks"]
    v._street_proven = {(a, b, h) for k, (a, b, h, xy, kind) in enumerate(prior["stepdowns"])
                        if kind in ("step", "drop") and old_marks.get(k) == []}
    info["graph_build"] = "street"
    info["graph"] = prior["build_info"].get("graph", {})


def refresh(m, st, rev, extra):
    """Consume a private planning snapshot. Do not mutate the requesting map."""
    v = copy.copy(m)
    # Instance helpers installed by the driver close over the requesting map.
    # Use the real NavMap methods on this private view.
    for k, value in list(vars(v).items()):
        if callable(value):
            del vars(v)[k]
    vars(v).update(st)
    wc = st["_wcache"]
    v._walked_layers = lambda: (wc["verified"], wc["vcentre"])
    if extra["seed"]:
        v._scache = (*extra["seed"], v.smean, v.seed_sample_cells, v.seed_polys, v.seed_poly_src)
    v._fold_cache = {name: st["_obs_dedup"][name] for name in FOLDS if name in st.get("_obs_dedup", {})}
    # The writer's copy is filled by _obs_prime after the fold, never shared.
    v._obs_dedup = {}
    v._build_graph = lambda info: _reuse(v, st, extra, rev, info)
    v._build_gen = st["_build_gen"] + 1
    try:
        v._build()
        require(v.build_info["graph_build"] == "street", "unexpected graph builder")
        v._obs_prime()
        # A new immutable view shares the adjacency columns, never the ground
        # view's weights or memo. Pin corrected rows outside the eviction FIFO.
        # Adjacency order and multiplicity must match exactly for fast reach.
        base = st["gadj"]
        travel = ns.AdjView(base._ipa, base._nb, base._w, offsets=base._ip)
        for i, row in v.gadj.changed.items():
            require([j for j, w in row] == [j for j, w in st["gadj"][i]], "connectivity changed")
            travel._rows[i] = row
        v.build_info["street_rows"] = len(v.gadj.changed)
        v.gadj = travel
        out = {name: vars(v)[name] for name in st}
        out["_fold_cache"] = {"mmwater.tsv": v._fold_cache["mmwater.tsv"]}
        out.pop("_ep_grid", None)
        out["_lad_memo"] = None
        out["_lad_cls"] = v.cls
        out["_ladj"] = None
        return out
    finally:
        vars(v).pop("_build_graph", None)
        vars(v).pop("_fp_fx_row", None)


def fingerprint(folder, meta):
    # _saved_stat is a property of the pointer, not the immutable generation.
    source = {k: v for k, v in meta.items() if not k.startswith("_")}
    digest = hashlib.sha256(json.dumps(source, sort_keys=True, separators=(",", ":")).encode("ascii"))
    return [os.path.basename(folder), digest.hexdigest()]


def publish(m, folder, meta, state, say, portals=None):
    """A single optional companion file, bound to the published snapshot.

    Neither file is part of the map inputs. A crash between replacements is
    harmless: readers verify both the generation and CRC before deserializing.
    """
    if (m.mapid != 1453 or meta.get("format") != ns.SHARED_GROUND_FORMAT
            or delta.FILENAME not in meta.get("files", {}) or (vars(m).get("_snap") or {}).get("attached")):
        return False
    cd = ns.cache_dir(m)
    payload, marker = (os.path.join(cd, f) for f in (FILENAME, MARKER))
    suffix = ".tmp%d" % os.getpid()
    try:
        if portals is None:
            gr = state["_gr"]
            portals = {a: gr["U"][a] for a, _ in gr["tp"]}
        data = layers(state, portals)
        guards = {}
        for name, size, stamp in meta["inputs"]:
            if name in ALLOWED:
                crc = m._prefix_crc(m.path(name), size)
                require(crc is not None, "input unavailable")
                guards[name] = crc
        for name in FOLDS:
            if name in guards:
                require(guards[name] == state["_fold_cache"][name]["crc"], "fold mismatch")
        require(guards[TRACK] == state["_wcache"]["crc"], "walk mismatch")
        checksum = ns.write_checked_pickle(payload+suffix, data)
        size = os.path.getsize(payload+suffix)
        require(0 < size <= MAX_FILE, "oversized street index")
        origin = fingerprint(folder, meta)
        record = dict(origin=origin, crc=checksum, size=size, guards=guards)
        with open(marker+suffix, "w", encoding="ascii", newline="\n") as f:
            json.dump(record, f, sort_keys=True)
        current, live, reason = ns.current(m)
        require(not reason and fingerprint(current, live) == origin, "publication changed")
        require(ns._norm(m._input_sig()) == meta["inputs"], "inputs changed at publication")
        os.replace(payload+suffix, payload)
        os.replace(marker+suffix, marker)
        say("compact map: street index ready (%.2f MiB)" % (size/2**20))
        return True
    except ERRORS as exc:
        say("compact map: no street index (%s)" % str(exc)[:100])
        return False
    finally:
        for path in (payload+suffix, marker+suffix):
            try:
                os.unlink(path)
            except OSError:
                pass


def _marker(m):
    with open(os.path.join(ns.cache_dir(m), MARKER), "rb") as f:
        raw = f.read(65537)
    require(len(raw) <= 65536, "oversized marker")
    return json.loads(raw)


def changes(meta, sig, cells, *, scans=False):
    old = {n: (s, t) for n, s, t in meta["inputs"]}
    now = {n: (s, t) for n, s, t in sig}
    if old.keys() != now.keys() or len(now) != len(sig) or len(old) != len(meta["inputs"]):
        return
    changed = {k for k in old if old[k] != now[k]}
    if TRACK not in changed:
        if (not scans or os.environ.get("NAVDRIVE_COMPACT_MAP") != "on"
                or "mmcover.tsv" not in changed
                or not changed <= {"mmcover.tsv", "open.tsv", "mmwater.tsv"}
                or not old.get(TRACK, (0,))[0]):
            return
        if sum(now[k][0]-old[k][0] for k in changed) > 2 << 20:
            return
    if not changed <= ALLOWED:
        return
    for k in changed:
        if not (0 < old[k][0] < now[k][0] and old[k][1] <= now[k][1]):
            return
    if sum(now[k][0]-old[k][0] for k in changed) > MAX_APPEND:
        return
    expected = [[k, *now[k]] if k in changed else [k, s, t] for k, s, t in meta["cell_sig"]]
    if ns._norm(cells) != expected:
        return
    return {k: (old[k][0], now[k][0]) for k in changed}


def _read(m, folder, meta, record, additions):
    stationary = TRACK not in additions
    if stationary:
        # Check every prefix the original reader requires, plus the
        # unchanged, non-empty walked track as a zero-length delta.
        track, = [size for name, size, _ in meta["inputs"] if name == TRACK]
        require(track > 0, "empty track")
        additions = dict(additions)
        additions[TRACK] = (track, track)
    for name, (size, end) in additions.items():
        path = m.path(name)
        with open(path, "rb") as source:
            source.seek(size-1)
            require(source.read(1) == b"\n", "partial input prefix")
            source.seek(end-1)
            require(source.read(1) == b"\n" and not source.read(1), "partial input tail")
        crc = m._prefix_crc(path, size)
        require(crc is not None and crc == record["guards"][name], "changed prefix " + name)
    enabled = gc.isenabled()
    gc.disable()
    try:
        size = record["size"]
        require(type(size) is int and 0 < size <= MAX_FILE, "invalid index size")
        extra = ns.read_checked_pickle(os.path.join(ns.cache_dir(m), FILENAME), size, record["crc"])
        st, rev, _ = ns.load(folder, meta)
        require(ns._norm(st["_inputs_sig_built"]) == meta["inputs"] and
                ns._norm(st["_sig_cells"]) == meta["cell_sig"] and st["_built_here"] and st["built_once"]
                and len(st["gx"]) == meta["n"] and st["_build_gen"] == meta["build_gen"], "wrong generation")
        require(st["_wcache"]["offset"] == additions[TRACK][0], "partial track")
        for name in FOLDS:
            if name in record["guards"]:
                require(st["_obs_dedup"][name]["crc"] == record["guards"][name], "incomplete observations")
        evidence = _stationary_check(m, st, additions, record["guards"]) if stationary else None
        ns._menu_check(m)
        state = refresh(m, st, rev, dict(extra, stationary=stationary))
        ns._menu_check(m)
        if evidence:
            _check_stationary_result(m, state, additions, evidence)
        return state, rev
    finally:
        if enabled:
            gc.enable()


def can_prime(m, folder, meta):
    """Speculative read permission only. The normal reader rechecks everything."""
    if (type(m) is not navmap.NavMap or m.mapid != 1453
            or os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") != "1"
            or os.environ.get("NAVDRIVE_MENU_HANDOFF") != "1"):
        return False
    try:
        sig = m._input_sig()
        return bool(sig and changes(meta, sig, m._cell_sig(), scans=True) and
                    not ns.why_stale(m, folder, meta, check_inputs=False, include_builder=False)
                    and _marker(m)["origin"] == fingerprint(folder, meta))
    except ERRORS:
        return False


def ensure_after_step(driver, res, info, leg):
    """Request one fresh view at a clean leg boundary. Never carry a plan over a new step."""
    m = driver.m
    snap = vars(m).get("_snap") or {}
    att = snap.get("attached") or {}
    step = None
    if (type(m) is navmap.NavMap and m.mapid == 1453 and snap.get("street_order") == "visit"
            and att.get("folder") and driver.menu_handoff and info.get("stepdowns") == 1
            and not any(k in snap for k in ("walk_builder", "last_walk_hold", "street_leg", "step_refresh"))
            and not m.built and not m.build_held() and not m.build_postponed() and not getattr(m, "closed_skip", None)
            and driver.leg_no == 1 and res.get("result") == "arrived" and not info.get("contact_pts")
            and not getattr(driver, "_pending_mmfix", None) and not getattr(driver, "_defer_thread", None)
            and not driver.leg_news(res, dict(info, stepdowns=0), leg, "known ground", False)[0]):
        try:
            from street_continuation import own_appends
            prior, old_cells = att.get("observations", (m._inputs_sig_built, m._sig_cells))
            # Check the writer of every new record. With no retained route,
            # distance tests are unnecessary: all terrain is read again below.
            sig = own_appends(m, prior, "exec:%s:%d" % (driver.session, driver.leg_no), (), 0.)
            cells = m._cell_sig()
            changed = changes({"inputs":prior, "cell_sig":old_cells}, sig, cells) if sig else None
            if changed and "stepdown.tsv" in changed and "contacts.tsv" not in changed:
                step = (att["folder"], sig, cells, len(m.stepdowns), m._build_gen)
        except ERRORS + (csv.Error,):
            ns._menu_check(m)
    if step is None:
        return m.ensure()
    snap["step_refresh"] = step
    try:
        return m.ensure()
    finally:
        snap.pop("step_refresh", None)


def _settings(m, meta, step):
    if step is None:
        return ns.pre_attrs(m)
    attrs = ns.mid_attrs(m, meta)
    require(attrs is not None, "settings changed on the previous leg")
    return attrs


def try_attach(m, step=None):
    """Validate a private planning view on departure or after a single new step."""
    if (type(m) is not navmap.NavMap or m.mapid != 1453 or m._snap.get("street_order") not in ("visit", "go")
            or os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") != "1"
            or os.environ.get("NAVDRIVE_MENU_HANDOFF") != "1" or os.environ.get("NAVMAP_FULL_BUILD") == "1"
            or not os.path.isfile(os.path.join(ns.cache_dir(m), MARKER))):
        return
    start = time.monotonic()
    try:
        folder, meta, why = ns.current(m)
        if why or meta.get("format") != ns.SHARED_GROUND_FORMAT:
            return
        sig, cells = m._input_sig(), m._cell_sig()
        added = changes(meta, sig, cells, scans=step is None) if sig else None
        if not added or ns.why_stale(m, folder, meta, _settings(m, meta, step),
                                     check_inputs=False, include_builder=False):
            return
        if step is not None and ((folder, sig, cells) != step[:3] or "stepdown.tsv" not in added):
            return
        record = _marker(m)
        if record["origin"] != fingerprint(folder, meta):
            return
        free = ns._free_gb()
        if free is None or not math.isfinite(free) or free < ns.LEARN_ABORT_FREE_GB + 4:
            return
        st, rev = ns._menu_read(m, _read, m, folder, meta, record, added)
        current, live, reason = ns.current(m)
        if (reason or fingerprint(current, live) != record["origin"] or record != _marker(m)
                or ns.why_stale(m, current, live, _settings(m, live, step), check_inputs=False, include_builder=False)
                or m._input_sig() != sig or m._cell_sig() != cells):
            return
        if step is not None:
            require(len(st["stepdowns"]) == step[3]+1 and st["stepdowns"][-1][-1] == "step",
                    "unexpected step history")
            # A previous street view may itself have been built from this generation.
            # Local memo keys must still advance and the on-disk generation stays unchanged.
            st["_build_gen"] = max(st["_build_gen"], step[4]+1)
            ns._menu_check(m)
    except ERRORS as exc:
        ns._menu_check(m)
        ns._say(m, "compact map: street view declined (%s)" % str(exc)[:100])
        return
    initial = vars(m).copy()
    try:
        ns.attach(m, folder, meta, st, rev)
        m._snap["attached"]["street"] = True
        m._snap["attached"]["observations"] = (sig, cells)
    except BaseException:
        vars(m).clear()
        vars(m).update(initial)
        m._snap["attached"] = None
        raise
    elapsed = time.monotonic() - start
    m.build_wall_main = getattr(m, "build_wall_main", 0.) + elapsed
    ns._say(m, "compact map: current terrain on %d existing nodes (%d reweighted rows, %.3f s)" %
            (len(m.gx), m.build_info["street_rows"], elapsed))
    return m.build_info


def _observed(m):
    snap = vars(m).get("_snap") or {}
    att = snap.get("attached")
    if (not att or snap.get("street_order") not in ("visit", "go") or getattr(m, "closed_skip", None)
            or os.environ.get("NAVMAP_FULL_BUILD") == "1" or not m.build_cache_enabled
            or m.build_held() or m.build_postponed()):
        return
    current = m._input_sig(), m._cell_sig()
    expected = att.get("observations", (m._inputs_sig_built, m._sig_cells))
    if current[0] and current == expected:
        return current


def before_look(m):
    if type(m) is navmap.NavMap and m.mapid == 1453 and m.built:
        try:
            return _observed(m)
        except ERRORS:
            return


def _scan_rows(m, additions, name, count):
    start, end = additions[name]
    require(0 < start < end <= start + (2 << 20), "oversized scan")
    with open(m.path(name), "rb") as src:
        src.seek(start)
        tail = src.read(end-start+1)
    require(len(tail) == end-start and tail.endswith(b"\n"), "incomplete scan")
    import re
    for line in tail.split(b"\n")[:-1]:
        fields = line.rstrip(b"\r").split(b"\t")
        require(len(fields) == count and re.fullmatch(rb"look:([0-9]{14}):[0-9]+:[1-9][0-9]*", fields[-1]),
                "unidentified scan")
        stamp, x, y = map(float, fields[:3])
        require(math.isfinite(stamp) and stamp > 0 and 0 <= x <= 100 and 0 <= y <= 100, "invalid scan")
        yield fields


def _check_vetoes(st, additions, vetoes, rejected, *, refreshed):
    """Prove water vetoes against the writer's permanent layers.

    log_mmwater can omit a sample whose centre and all its contributions
    are already held by compact sources. Never synthesize an observation
    for the new source, and never let an unrelated temporary scan prove it.
    """
    import re
    ground = st["_obs_dedup"]["open.tsv"]
    water = st["_fold_cache" if refreshed else "_obs_dedup"]["mmwater.tsv"]
    end = int(refreshed)
    require(ground["hdr"] == ["t", "x", "y", "cls", "clear_yd", "seen_yd", "src"]
            and water["hdr"] == ["t", "x", "y", "seen_yd", "src"]
            and ground["off"] == additions["open.tsv"][end]
            and water["off"] == additions["mmwater.tsv"][end],
            "incomplete water veto history")
    obs, removed = ground["state"]
    permanent = [layers for src, layers in water["state"].items()
                 if src not in rejected and re.fullmatch(r"compact:[0-9]{14}", src)]
    for cell, near in vetoes.items():
        if refreshed:
            require(cell in removed and cell not in obs and cell not in st["open_seen"]
                    and cell not in st["open"], "water veto not applied")
        else:
            require(cell in obs and obs[cell][0] and cell in st["open_seen"], "missing previous ground")
        if near is not None:  # None means matched to an actual row of the new source.
            require(any(cell in p[0] for p in permanent)
                    and (all(any(c in p[1] for p in permanent) for c in near) if near else
                         any(cell in p[1] or cell in p[2] for p in permanent)),
                    "missing permanent water")


def _repeat_scan(m, additions, prefix, layers, seen):
    """A publication may split the two observations of a stationary look.

    Accept only the same rows, in the same order, directly across both
    checked append boundaries. No new ground or water cells are implied.
    """
    require(prefix is not None and len(seen) == len(layers) == 1, "missing ground for close water")
    tag = next(iter(seen))
    first = tag[:-1] + b"1"
    require(tag.endswith(b":2") and prefix["hdr"] == ["t", "x", "y", "seen_yd", "src"]
            and prefix["state"].get(first.decode("ascii")) == layers[tag.decode("ascii")],
            "different scan before publication")
    last_first, first_second, last_second = 0., math.inf, 0.
    for name, count in (("mmwater.tsv", 5), ("mmcover.tsv", 4)):
        start, end = additions[name]
        size = end-start
        require(0 < size < start, "missing first frame")
        with open(m.path(name), "rb") as stream:
            stream.seek(start-size-1)
            require(stream.read(1) == b"\n", "partial first frame")
            previous = stream.read(size)
        require(len(previous) == size and previous.endswith(b"\n"), "incomplete first frame")
        prior = previous[:-1].split(b"\n")
        rows = _scan_rows(m, additions, name, count)
        for line, row in zip(prior, rows, strict=True):
            old = line.rstrip(b"\r").split(b"\t")
            require(old[1:] == row[1:-1] + [first] and row[-1] == tag, "different repeated observation")
            a, b = float(old[0]), float(row[0])
            require(0 < a <= b <= a+60, "stale repeated observation")
            if name == "mmcover.tsv":
                require(last_first <= a <= first_second and last_second <= b, "out-of-order repeated scan")
            else:
                last_first = max(a, last_first)
                first_second = min(b, first_second)
                last_second = max(b, last_second)


def _scan_evidence(m, additions, *, ground_check=False, terrain=False, vetoes=None, prefix=None):
    # The ordinary return value is for far-water updates only. The private
    # terrain reader gets expected fold layers instead, never a far-water map.
    seen = {}
    stamps = {}
    for fields in _scan_rows(m, additions, "mmcover.tsv", 4):
        stamps[fields[-1]] = float(fields[0])
        require(fields[-1] not in seen and len(seen) < 6, "duplicate or excessive scans")
        seen[fields[-1]] = m.to_yd(float(fields[1]), float(fields[2]))
    require(len({tag.split(b":")[1] for tag in seen}) <= 3, "too many orders")
    water = {}
    layers = {}
    close = set()
    samples = set()
    water_time = {}
    if "mmwater.tsv" in additions:
        require(sum(end-start for start,end in additions.values()) <= 2 << 20,
                "oversized water scan")
        for fields in _scan_rows(m, additions, "mmwater.tsv", 5):
            src = fields[-1]
            require(src in seen, "unpaired water scan")
            wx, wy = seen[src]
            require(stamps[src]-60 <= float(fields[0]) <= stamps[src], "water time mismatch")
            water_time.setdefault(src, float(fields[0]))
            x, y, distance = map(float, fields[1:4])
            cx, cy = m.to_yd(x, y)
            actual = math.hypot(cx + .5 - wx, cy + .5 - wy)
            # log_mmwater writes tenths of a yard and coordinates to four
            # decimal places. A rounded close reading still affects terrain.
            distant = distance > navmap.MM_NEAR_YD and actual > navmap.MM_NEAR_YD
            require((distant or (terrain and 0. <= distance <= navmap.MM_NEAR_YD))
                    and abs(distance-actual) <= .06,
                    "close or inconsistent scan water")
            cell = m.grid_cell(x, y)
            water.setdefault(src, set()).add(cell)
            if terrain:
                entry = layers.setdefault(src.decode("ascii"), [set(), set(), set()])
                entry[0].add(cell)
                if distant:
                    entry[2].add(cell)
                else:
                    entry[1].update(m.grid_cells4(x, y))
                    close.add(src)
            if terrain or ground_check:
                samples.add((src, x, y, distance))
        require(water, "missing scan water")
    if "open.tsv" not in additions:
        if close:
            _repeat_scan(m, additions, prefix, layers, seen)
            return layers
        return {} if terrain else water
    ground = set()
    first = next(iter(seen))
    water_only = first.endswith(b":1") and first in close
    direct = set()
    direct_near = False
    for fields in _scan_rows(m, additions, "open.tsv", 7):
        cls, clear, distance, src = fields[3:]
        require(stamps[src]-60 <= float(fields[0]) <= stamps[src], "ground time mismatch")
        wet = cls == b"W"
        water_only = water_only and wet and src == first
        if wet and m.grid_cell(float(fields[1]), float(fields[2])) not in water.get(src, ()):
            require(terrain and vetoes is not None and src in close, "unpaired scan")
            # Only the fresh terrain reader checks both old and new folds.
            # Record the exact data suppressed by the writer for that check.
            x, y = float(fields[1]), float(fields[2])
            d = float(distance)
            cell = m.grid_cell(x, y)
            require(cell not in vetoes and len(vetoes) < MAX_WATER_CELLS
                    and stamps[src]-60 <= float(fields[0]) <= water_time[src] <= stamps[src]
                    and fields[1:3] == [b"%.4f" % x, b"%.4f" % y] and distance == b"%.1f" % d,
                    "invalid withheld water")
            vetoes[cell] = m.grid_cells4(x, y) if d <= navmap.MM_NEAR_YD else ()
            wet = False
        else:
            require(src in seen and (wet or cls in (b"G", b"X", b"V")), "unpaired scan")
        require(0 <= float(distance) < math.inf and
                (not clear or (cls == b"G" and 0 <= float(clear) < math.inf)), "invalid clearance")
        if ground_check or close:
            # Match ingest_mmscan and the log's tenth-yard rounding. G must
            # be in the original observation range. Restrict this optional
            # fast read to nearby exclusions (observed V/X up to 52.24 yd).
            if wet:
                require((src, float(fields[1]), float(fields[2]), float(distance)) in samples,
                        "inconsistent water removal")
                if water_only:
                    cell = m.grid_cell(float(fields[1]), float(fields[2]))
                    water_only = (cell not in direct and stamps[src]-60 <= float(fields[0])
                                  <= water_time[src] <= stamps[src])
                    direct.add(cell)
                    direct_near |= float(distance) <= navmap.MM_NEAR_YD
            x, y = m.to_yd(float(fields[1]), float(fields[2]))
            wx, wy = seen[src]
            actual = math.hypot(x + .5 - wx, y + .5 - wy)
            limit = navmap.OPEN_SEE_YD if cls == b"G" else 55.
            require(actual <= limit and float(distance) <= limit and
                    abs(actual - float(distance)) <= .06, "unverified ground distance")
            if cls == b"G" and clear:
                ground.add(src)
    # A blind frame can still withdraw ground through W rows. It must
    # not promote ground or apply X/V classifications. Demand both a new
    # near observation and a permanent veto, and verify every withdrawal.
    witnessed = ground.copy()
    if water_only and direct_near and vetoes and len(seen) <= 2:
        require(direct.isdisjoint(vetoes) and len(direct)+len(vetoes) <= MAX_WATER_CELLS
                and set(seen) == close, "ambiguous water-only scan")
        vetoes.update(dict.fromkeys(direct))
        witnessed.add(first)
    for tag in close - witnessed:
        # Repeated ground rows can be suppressed on the second frame.
        # Only an adjacent, same-position pair with identical source layers
        # can use the first frame's observations.
        first = tag[:-1] + b"1"
        require(tag.endswith(b":2") and first in witnessed and first in close
                and list(seen).index(first) + 1 == list(seen).index(tag)
                and seen[first] == seen[tag]
                and layers[first.decode("ascii")] == layers[tag.decode("ascii")],
                "missing ground for close water")
    if terrain:
        return layers if close else {}
    return water


def _stationary_check(m, st, additions, guards):
    """Bounded menu scans with no change in the road base. Validate each
    tail, including cells omitted by deduplication against permanent water."""
    import zlib
    require(not ns.attached(m) and not m._snap.get("heavy"), "not a fresh order")
    require(st["_wcache"]["crc"] == guards[TRACK], "uncertain road base")
    rejected = {r.get("src", "") for r in navmap.read_tsv(m.path("retract.tsv"))}
    vetoes = {}
    checks = {}
    for name, (start, end) in additions.items():
        if name == TRACK:
            continue
        with open(m.path(name), "rb") as f:
            f.seek(start)
            raw = f.read(end-start+1)
        require(len(raw) == end-start, "incomplete scan tail")
        checks[name] = (end, zlib.crc32(raw, guards[name]))
    for point in _scan_rows(m, additions, "mmcover.tsv", 4):
        require(point[-1].decode("ascii") not in rejected, "withdrawn scan")
    pending = st["_obs_dedup"].get("mmwater.tsv")
    water = _scan_evidence(m, additions, terrain=True, ground_check=True, vetoes=vetoes, prefix=pending)
    if water:
        require(pending["off"] == additions["mmwater.tsv"][0] and
                all(tag not in rejected and tag not in pending["state"] for tag in water),
                "retracted or repeated water source")
        if "open.tsv" not in additions:
            tag, = water
            first = tag[:-1]+"1"
            require(first not in rejected, "retracted first frame")
            water[first] = water[tag]
    if vetoes:
        _check_vetoes(st, additions, vetoes, rejected, refreshed=False)
    return checks, water, vetoes, rejected


def _check_stationary_result(m, st, additions, evidence):
    checks, water, vetoes, rejected = evidence
    for name, (size, crc) in checks.items():
        require(m._prefix_crc(m.path(name), size) == crc, "scan changed during refresh")
        if name in FOLDS:
            folded = st["_obs_dedup"][name]
            require(folded["off"] == size and folded["crc"] == crc, "inconsistent scan fold")
    if water:
        current = st["_fold_cache"]["mmwater.tsv"]
        require((current["off"], current["crc"]) == checks["mmwater.tsv"] and
                all(current["state"].get(tag) == rows for tag, rows in water.items()),
                "incomplete water update")
    if vetoes:
        _check_vetoes(st, additions, vetoes, rejected, refreshed=True)


def _far_look(m, additions, products):
    """Retain graph and costs only for newly observed distant minimap cells."""
    groups = _scan_evidence(m, additions, ground_check=True)
    require(len(groups) == 1, "multiple water sources in one scan")
    _far_products(m, additions, groups, products)


def _far_products(m, additions, groups, products):
    """Only new, paired sources may add distant cells. Never demote a near cell."""
    name = "mmwater.tsv"
    old, new = m._fold_cache[name], m._obs_dedup[name]
    start, end = additions[name]
    require(old["hdr"] == new["hdr"] == ["t", "x", "y", "seen_yd", "src"]
            and old["off"] == start and new["off"] == end
            and old["tail"].endswith(b"\n") and new["tail"].endswith(b"\n")
            and type(old["crc"]) is int and type(new["crc"]) is int
            and m._prefix_crc(m.path(name), start) == old["crc"]
            and m._prefix_crc(m.path(name), end) == new["crc"], "changed water observation")
    ignored = {r.get("src", "") for r in navmap.read_tsv(m.path("retract.tsv"))}
    state = old["state"].copy()
    points = set()
    for tag, cells in groups.items():
        src = tag.decode("ascii")
        require(src not in ignored, "retracted water scan")
        require(src not in state and cells and new["state"][src] == [cells, set(), cells],
                "mixed scan distances")
        state[src] = [cells.copy(), set(), cells.copy()]
        points.update(cells)
    require(points and len(state) == len(new["state"]), "incomplete water evidence")
    # Reproduce the builder's subtraction of all near cells, including
    # earlier minimap rows saved before the distance column was introduced.
    far = points.copy()
    for source, layers in old["state"].items():
        if source not in ignored:
            far.difference_update(layers[1])
    for row in navmap.read_tsv(m.path("water.tsv")):
        if row.get("kind") == "minimap" and row.get("src", "") not in ignored:
            x, y = navmap.ffloat(row.get("x")), navmap.ffloat(row.get("y"))
            if x is not None and y is not None:
                far.difference_update(m.grid_cells4(x, y))
    sources = m.water_src.copy()
    for c in points:
        if sources.get(c) != "wcircle/wpoly shape":
            sources[c] = "minimap water (mmwater.tsv)"
    # Preserve the independent reader and writer states. Only the fresh
    # source is appended to the reader, never a reference to a writer set.
    folded = m._fold_cache.copy()
    folded[name] = dict(new, state=state, hdr=list(new["hdr"]))
    products.update(_fold_cache=folded, mm_far=m.mm_far | far, water_src=sources)
    products["build_info"] = dict(products.get("build_info", m.build_info),
                                  minimap_water_far_only=len(products["mm_far"]))


def _look_changes(m, prior):
    sig, cells = m._input_sig(), m._cell_sig()
    before = {k: (n, t) for k, n, t in prior[0]}
    now = {k: (n, t) for k, n, t in sig}
    require(before.keys() == now.keys(), "different look inputs")
    changed = {k for k in now if before[k] != now[k]}
    require("mmcover.tsv" in changed and changed <= {"mmcover.tsv", "open.tsv", "mmwater.tsv"},
            "non-look changes")
    require(all(0 < before[k][0] < now[k][0] <= before[k][0] + MAX_APPEND and
                before[k][1] <= now[k][1] for k in changed), "not an append")
    require(cells == [(k, *now[k]) if k in changed else (k, n, t) for k, n, t in prior[1]], "cell inputs")
    return sig, cells, {k:(before[k][0], now[k][0]) for k in changed}


def _seen_after_water(m, prior, tag):
    """Read the first scan's ground observations without granting any travel."""
    snap = m._snap
    att = snap["attached"]
    require(type(m) is navmap.NavMap and m.mapid == 1453 and not m.built
            and att and snap.get("street_order") in ("visit", "go")
            and att.get("observations", (m._inputs_sig_built, m._sig_cells)) == prior
            and not getattr(m, "closed_skip", None) and m.build_cache_enabled
            and not m.build_held() and not m.build_postponed()
            and os.environ.get("NAVMAP_FULL_BUILD") != "1"
            and os.environ.get("NAVDRIVE_COMPACT_MAP") == "on"
            and os.environ.get("NAVDRIVE_MENU_HANDOFF") == "1"
            and os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1", "not a pending menu scan")
    sig, cells, changed = _look_changes(m, prior)
    require("mmwater.tsv" in changed and sum(b-a for a,b in changed.values()) <= 2 << 20,
            "not a bounded water scan")
    src = tag.encode("ascii")
    require([r[-1] for r in _scan_rows(m, changed, "mmcover.tsv", 4)] == [src],
            "different coverage source")
    sizes = {k:n for k,n,t in sig}
    for name, count in (("mmwater.tsv", 5), ("open.tsv", 7)):
        cache = m._obs_dedup[name]
        size = sizes[name]
        require(cache["off"] == size and type(cache["crc"]) is int
                and m._prefix_crc(m.path(name), size) == cache["crc"], "incomplete scan state")
        if name in changed:
            require(all(row[-1] == src for row in _scan_rows(m, changed, name, count)),
                    "mixed scan sources")
    obs, vetoed = m._obs_dedup["open.tsv"]["state"]
    require(type(obs) is dict and type(vetoed) is set, "unknown ground observations")
    # Same definition as NavMap._build_open. Ground classification, step
    # costs and the graph are never queried by ingest_mmscan.
    return sig, cells, frozenset(obs)


def scan_recorder(m, prior, tag):
    """Only the last frame of a pair. The real map stays unbuilt until look finishes."""
    from types import SimpleNamespace
    try:
        sig, cells, seen = ns._menu_read(m, _seen_after_water, m, prior, tag)
        ns._menu_check(m)
        if not m.built and m._input_sig() == sig and m._cell_sig() == cells:
            return SimpleNamespace(ensure=lambda: ns._menu_check(m), open_seen=seen,
                                   grid_cell=m.grid_cell, to_yd=m.to_yd, log_cover=m.log_cover,
                                   log_open=m.log_open, log_mmwater=m.log_mmwater)
    except ERRORS:
        ns._menu_check(m)
    return m


def _look(m, prior):
    # The second scan MUST see the first scan's vetoed cells.
    sig, cells, changed = _look_changes(m, prior)
    with open(m.path("mmcover.tsv"), "rb") as stream:
        stream.seek(-1, os.SEEK_END)
        require(stream.read(1) == b"\n", "partial coverage")
    # Reject close water before parsing coverage or folding ground that
    # would immediately be replaced by the terrain build.
    products = {}
    if "mmwater.tsv" in changed:
        require(os.environ.get("NAVMAP_FULL_BUILD") != "1"
                and os.environ.get("NAVDRIVE_COMPACT_MAP") == "on"
                and os.environ.get("NAVDRIVE_MENU_HANDOFF") == "1"
                and os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1",
                "not a compact menu order")
        _far_look(m, changed, products)
    products["cover"] = ns._read_coverage(m)
    if "open.tsv" in changed:
        cache = m._obs_dedup["open.tsv"]
        size = changed["open.tsv"][1]
        require(cache["off"] == size and type(cache["crc"]) is int and
                m._prefix_crc(m.path("open.tsv"), size) == cache["crc"], "open observation mismatch")
        view = copy.copy(m)
        view._tsv_fold = lambda name, init, fold: cache["state"]
        info = dict(products.get("build_info", m.build_info))
        view._build_open(info)
        products.update(open=view.open, open_seen=view.open_seen, nostep_cells=view.nostep_cells, build_info=info)
    require(not m.built and m._input_sig() == sig and m._cell_sig() == cells, "changed during look")
    return (sig, cells), products


def after_look(m, prior, result):
    # Only proven far additions or unchanged water may bypass terrain work.
    if not prior or m.built or "water" not in result:
        return False
    try:
        observed, update = ns._menu_read(m, _look, m, prior)
    except ERRORS:
        ns._menu_check(m)
        return False
    vars(m).update(update)
    att = m._snap["attached"]
    att["observations"] = observed
    if not att.get("street"):
        m._inputs_sig_built, m._sig_cells = observed
    m.built = True
    ns._say(m, "compact map: updated scan ground and coverage on existing roads")
    return True
