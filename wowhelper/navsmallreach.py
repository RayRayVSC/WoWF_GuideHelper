"""Short negative certificates for isolated standing areas of a mapped city.

A disconnected directed travel graph alone does not prove that the NPC's
level graph is separate. The latter includes side hops and even edges that
cannot be used for travel. Keep the two questions independent.
"""
import math


def _closed_ground(m, ground, source, targets, cap=192):
    """Return a small component only when it cannot be entered from outside."""
    import navmap
    if navmap.LEVEL_SIDE_YD > 2.0:
        return set()
    seen=set()
    failed=set()
    for target in targets:
        if target in seen or target in failed or target == source:
            continue
        area={target}
        todo=[target]
        while todo and len(area)<=cap and source not in area:
            i=todo.pop()
            for j,_ in m._lad_row(i):
                if j not in area:
                    area.add(j)
                    todo.append(j)
        if todo or source in area:
            failed.update(area)
        else:
            seen.update(area)
    if not seen or len(seen)>cap or source in seen:
        return set()
    # _lad_row symmetrizes portals. The side-hop rule adds an edge to
    # both endpoints (2-cell stencil, LEVEL_SIDE_YD <= 2). Verify also
    # that no one-way ground edge enters from outside. Count *all* heads
    # inside and subtract those originating in the completely walked set.
    memo=getattr(m,"_lad_memo",None)
    if not memo or memo[0] is not m.gx or memo[3] is not ground:
        return set()
    return seen if all_incoming(m,ground,seen,seen) else set()


def all_incoming(m,ground,region,interior):
    """Every incoming ground edge of interior must originate in region."""
    if any(p["tail"] in interior and p["head"] not in region for p in getattr(m,"gportals",())):
        return False
    import numpy as np
    inside=np.zeros(len(ground),dtype=np.bool_)
    inside[list(interior)]=True
    import navsnap
    if type(ground) is navsnap.SharedGroundView:
        cache=vars(m).get("_reach_cache")
        if (ground._travel is not m.gadj or not cache or type(cache.get("radj")) is not navsnap.RevView
                or cache["key"][:4]!=m._reach_key(False,False)[:4]):
            return False
        # Common rows share the travel graph. Replaced rows are a complete
        # second CSR; their offsets must never index the travel head array.
        repl=ground._positions
        for target in interior:
            if any(j not in region and j not in repl for j in cache["radj"][target]):
                return False
        graph=ground._extra
        sources=[repl[i] for i in region if i in repl]
    else:
        graph=ground
        sources=region
    internal=0
    heads=graph._nb
    for i in sources:
        a,b=graph._ip[i:i+2]
        internal+=int(np.count_nonzero(inside[heads[a:b]]))
    for a in range(0,len(heads),1<<20):
        internal-=int(np.count_nonzero(inside[heads[a:a+(1<<20)]]))
        if internal<0:
            return False
    return internal==0


def _short_reverse(rev, goals, starts, cap=192):
    """Prove only disconnection. Ignore filters here to form a superset."""
    seen=set(goals)
    todo=list(seen)
    if seen.intersection(starts):
        return False
    while todo:
        if len(seen)>cap:
            return False
        for j in rev[todo.pop()]:
            if j in starts:
                return False
            if j not in seen:
                seen.add(j)
                todo.append(j)
    return True


def install(m, view_type, reverse_type):
    import navsnap
    if (not hasattr(m,"_fp_graph_dist_to") or not hasattr(m,"_fp_reach_any") or
            "_fp_graph_dist_to" in vars(m) or "_fp_reach_any" in vars(m)):
        return
    distances=m._fp_graph_dist_to
    reach=m._fp_reach_any
    def isolated(source,targets,limit):
        ground=getattr(m,"gadj_all",None)
        if (type(ground) in (view_type,navsnap.SharedGroundView) and len(ground)>=100000 and navsnap.attached(m)
                and limit==600.0 and type(targets) in (list,tuple) and 1<=len(targets)<=12):
            # The driver uses the same nearby anchor for all of these
            # requests. A known short route should never pay for this test.
            far=[i for i in targets if math.hypot(m.gx[source]-m.gx[i],m.gy[source]-m.gy[i])>=40]
            if far:
                skip=_closed_ground(m,ground,source,far)
                if skip:
                    targets=[i for i in targets if i not in skip]
        return distances(source,targets,limit)
    def possible(goals,starts,verified_only=False,av_on=False,hint=None):
        cache=vars(m).get("_reach_cache")
        if (type(getattr(m,"gadj",None)) is view_type and len(m.gadj)>=100000
                and navsnap.attached(m) and cache and type(cache.get("radj")) is reverse_type
                and cache["key"][:4]==m._reach_key(verified_only,av_on)[:4]
                and type(goals) is set and type(starts) is list
                and (bool(verified_only),bool(av_on),frozenset(goals)) not in cache["of"]
                and all(type(i) is int and 0<=i<len(m.gadj) for i in goals)
                and _short_reverse(cache["radj"],goals,set(starts))):
            # Use the regular solver with the original filters and normal
            # retention policy. Its exact reverse set is at most cap entries.
            hit=m.goal_reach_set(goals,verified_only,av_on)
            return any(i in hit for i in starts)
        return reach(goals,starts,verified_only,av_on,hint=hint)
    m._fp_graph_dist_to=isolated
    m._fp_reach_any=possible
