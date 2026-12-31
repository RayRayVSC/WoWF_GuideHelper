"""Only the stand sorter may reuse a proven ordering instead of distances."""
import heapq
import math
import navmap
import navsmallreach


def distances(rev,target):
    heap=[(0.,target)]
    costs={target:0.}
    while heap:
        d,i=heapq.heappop(heap)
        if d!=costs[i]:
            continue
        for j,w in rev[i]:
            value=d+w
            if value<costs.get(j,math.inf):
                costs[j]=value
                heapq.heappush(heap,(value,j))
    return costs


def dominates(m,ground,source,a,b,region):
    """Every path to b enters this area for the last time at its boundary.
    A shorter remaining path to a from every such entrance is sufficient.
    No assumption about obstacles, direction or length of the prefix.
    """
    if (source in region or a not in region or b not in region or len(region)>192
            or navmap.LEVEL_SIDE_YD>2.0):
        return False
    rev={i:[] for i in region}
    boundary=set()
    for i in region:
        for j,w in m._lad_row(i):
            if not math.isfinite(w) or w<0:
                return False
            if j in region:
                rev[j].append((i,w))
            else:
                boundary.add(i)
    if b in boundary or not boundary:
        return False
    memo=getattr(m,"_lad_memo",None)
    if not memo or memo[0] is not m.gx or memo[3] is not ground:
        return False
    db=distances(rev,b)
    da=distances(rev,a)
    # A strict margin covers accumulated rounding near the 600 yd limit.
    if not all(da.get(i,math.inf)+.01<db[i] for i in boundary if i in db):
        return False
    # Side hops and portals are bidirectional in the level graph. Also
    # account for asymmetric ground rows that have no outgoing counterpart.
    return navsmallreach.all_incoming(m,ground,region,region-boundary)


def ordered(m,pos,source,targets):
    ux,uy=m.to_yd(*pos[:2])
    (d1,a),(d2,b)=sorted((math.hypot(m.gx[i]-ux,m.gy[i]-uy),i) for i in targets)
    if d1<40 or d2-d1<.01:
        return False
    x=(m.gx[a]+m.gx[b])/2
    y=(m.gy[a]+m.gy[b])/2
    for radius in (9.,16.,28.):
        region={i for d,i in m.nodes_near(x,y,radius)}
        if len(region)>192:
            return False
        if dominates(m,m.gadj_all,source,a,b,region):
            return True
    return False


class StandView:
    """Forward all public state and preserve the underlying map for other calls."""
    __slots__=("model","pos","proved")

    def __init__(self,m,pos):
        object.__setattr__(self,"model",m)
        object.__setattr__(self,"pos",pos)
        object.__setattr__(self,"proved",False)

    def __getattr__(self,name):
        return getattr(self.model,name)

    def __setattr__(self,name,value):
        setattr(self.model,name,value)

    def graph_dist_to(self,source,targets,limit):
        if limit==600. and type(targets) is list and len(targets)==2 and ordered(self.model,self.pos,source,targets):
            # When b is within 600 yd, a must be even closer. If only a
            # is within range it wins as well. When neither is in range,
            # the normal plane tie-breaker still puts a first. Returning
            # no distance here selects that exact same ordering.
            object.__setattr__(self,"proved",True)
            return {}
        return self.model.graph_dist_to(source,targets,limit)


def choices(m,alt,spots,pos,max_n):
    import navsnap
    if (pos and getattr(m,"mapid",None)==1453 and navsnap.attached(m) and navmap.fast_plan_on(m)
            and type(getattr(m,"gadj_all",None)) is navsnap.SharedGroundView):
        view=StandView(m,pos)
        result=navmap.stand_options(view,alt,spots,pos,max_n=max_n)
        if view.proved:
            m.stand_search_info.update(ordered_locally=True,searched=False,skipped=True,searched_pieces=0)
        return result
    return navmap.stand_options(m,alt,spots,pos,max_n=max_n)
