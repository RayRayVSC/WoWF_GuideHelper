"""Short, independently checked links between the static grid and the recorded street graph."""
import csv
import heapq
import math
import os

import corridor_map as cm
import nav_planner_v2 as v

MID = 1453
MAX_LINK = 96.0


def _distance(m, a, b):
    return m.yd_dist(a[0], a[1], b[0], b[1])


def _coord(p):
    return round(float(p[0]), 4), round(float(p[1]), 4)


def _points(leg):
    return [_coord((p["x"], p["y"])) for p in leg]


def _steps(points):
    return [dict(x=x, y=y, mode="run", flags=["narrow", "noedge"], mesh3d_sc=True) for x, y in points]


def _blocks(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        rows = csv.DictReader(f, delimiter="\t")
        if not {"mapx","mapy","radius_yd"}.issubset(rows.fieldnames or []):
            raise ValueError("invalid learned blocks")
        result = [(float(row["mapx"]), float(row["mapy"]), float(row["radius_yd"])) for row in rows]
    if any(not all(math.isfinite(n) for n in r) or r[2] <= 0 for r in result):
        raise ValueError("invalid learned radius")
    return result


class LocalGrid:
    """Use the actual collision gate's grid. No height from a nearby road is assigned to the character."""
    def __init__(self, driver):
        self.driver = driver
        self.m = m = driver.m
        self.engine = m._corridor_engine
        self.gate = getattr(self.engine, "_gap_auditor", None)
        if self.gate is None:
            self.gate = v.PlangateAuditor(mapid=MID, walkgrid_path=self.engine.walkgrid_path)
            self.engine._gap_auditor = self.gate
        driver.check_stop()
        if not self.gate._ensure_gate():
            raise ValueError(self.gate.load_err or "missing grid")
        self.g = self.gate._grid
        with v.np.load(self.engine.walkgrid_path, allow_pickle=False) as data:
            self.clr = data["clr"]
        if len(self.clr) != len(self.g["fz"]):
            raise ValueError("inconsistent clearance data")
        self.key = self.gate._key
        self.step = self.g["c"]
        self.width = self.g["ncj"]
        self.origin = self.g["bbox"]
        self.blocks = _blocks(driver._mesh3d_learned_path())
        driver.check_stop()

    def cell(self, pt):
        cid = v._cell(self.g, *cm.map_to_world(MID, *pt))
        if cid is None:
            raise ValueError("outside mesh")
        return cid

    def center(self, cid):
        i, j = divmod(cid, self.width)
        ox, oy, sx, sy = cm.map_spec(MID).transform
        return _coord(((oy - self.origin[2] - (j + 0.5)*self.step)/sx,
                       (ox - self.origin[0] - (i + 0.5)*self.step)/sy))

    def floor(self, cid, height=None):
        g = self.g
        opts = v._floors(g, cid)
        if height is not None:
            opts = [k for k in opts if abs(float(g["fz"][k])-height) <= 0.55]
        if len(opts) != 1:
            return None
        k = opts[0]
        z = float(g["fz"][k])
        water = float(g["wz"][cid])
        if not g["mask"][k] or (math.isfinite(water) and 0 <= water-z < 40):
            return None
        return k

    def height(self, pt):
        k = self.floor(self.cell(pt))
        if k is None:
            raise ValueError("unproved floor")
        return float(self.g["fz"][k])

    def straight(self, a, b, z):
        """Check the exact, rounded chord. Do not cross a closed grid edge or switch layers."""
        g = self.g
        n = max(1, math.ceil(_distance(self.m, a, b)/(0.25*self.step)))
        prev, pk = None, None
        for i in range(n+1):
            p = a[0]+(b[0]-a[0])*i/n, a[1]+(b[1]-a[1])*i/n
            cid = self.cell(p)
            if cid == prev:
                continue
            k = self.floor(cid, z)
            if k is None:
                return None
            if prev is not None:
                x, y = divmod(prev, self.width)
                u, w = divmod(cid, self.width)
                if not (int(g["mask"][pk]) & v._DIR_BITS.get((u-x, w-y), 0)):
                    return None
            prev, pk = cid, k
            z = float(g["fz"][k])
        return z

    def find(self, a, b, terminal=False, npc=None):
        """Bounded walk-only search. Use a small arrival disc only on the destination side."""
        g = self.g
        source, sink = self.cell(a), self.cell(b)
        src = self.floor(source)
        z1 = self.height(b)
        if src is None or _distance(self.m, a, b) > MAX_LINK + 1:
            return []
        goal_i, goal_j = divmod(sink, self.width)
        cost = {source: 0.0}
        parent = {}
        heap = [(0., 0., source, src)]
        visited = set()
        while heap and len(visited) < 32000:
            _, d, cell, k = heapq.heappop(heap)
            if cell in visited or d > MAX_LINK*1.5:
                continue
            visited.add(cell)
            if len(visited) % 256 == 0:
                self.driver.check_stop()
            i, j = divmod(cell, self.width)
            z = float(g["fz"][k])
            arrived = cell == sink
            if terminal:
                arrived = (math.hypot(i-goal_i,j-goal_j) <= 4 and int(self.clr[k]) >= 2 and
                           _distance(self.m,self.center(cell),b) <= 1.25 and
                           npc is not None and 2.4 <= _distance(self.m,self.center(cell),npc) <= 3.5)
            if arrived:
                if abs(z-z1) > 0.55:
                    continue
                route = [self.center(cell) if terminal else b]
                while cell != source:
                    cell = parent[cell]
                    if cell != source:
                        route.append(self.center(cell))
                route.append(a)
                route.reverse()
                return self.simplify(route)
            mask = int(g["mask"][k])
            for (di,dj),bit in v._DIR_BITS.items():
                if not mask & bit:
                    continue
                near = cell + di*self.width + dj
                if near in visited:
                    continue
                base = d + self.step * (1.41421356237 if di and dj else 1.)
                if base >= cost.get(near, math.inf):
                    continue
                child = self.floor(near,z)
                if child is None:
                    continue
                alt = base + 0.28 * max(0, 3-int(self.clr[child])) + abs(float(g["fz"][child])-z)
                if alt < cost.get(near, math.inf):
                    cost[near], parent[near] = alt, cell
                    h = math.hypot(i+di-goal_i,j+dj-goal_j) * self.step
                    heapq.heappush(heap,(alt+h,alt,near,child))
        return []

    def simplify(self, route):
        path, i, z = [route[0]], 0, self.height(route[0])
        while i+1 < len(route):
            for j in range(min(i+22,len(route)-1),i,-1):
                nz = self.straight(route[i],route[j],z)
                if nz is not None:
                    path.append(route[j])
                    z, i = nz, j
                    break
            else:
                return []
        return path

    def check(self, pts):
        if self.gate._key != self.key:
            return False
        if self.m.mapid != MID or len(pts) < 2 or self.m.route_in_avoid(pts) is not None:
            return False
        self.driver.check_stop()
        result = self.gate.check_points(pts,closed=self.m.closed,scale=(self.m.sx,self.m.sy))
        self.driver.check_stop()
        return (result.get("ok") is True and result.get("state")=="pass" and result.get("checked_3d") is True
                and bool(result.get("dirs")) and self.gate._key == self.key and all(
                    row.get("ok") is True and row.get("nofloor")==0 and row.get("under")==0 and row.get("n",0)>0
                    for row in result["dirs"]))

    def clear(self, u, w):
        m = self.m
        ayd, byd = m.to_yd(*u), m.to_yd(*w)
        return (self.engine.cmap.connector_ok_yd(*ayd,*byd,closed_places=m.closed)
                and m._line_free(*ayd,*byd) and m._against_stepdown(ayd,byd) is None
                and all(v._perp_dist_yd(*m.to_yd(x,y),*ayd,*byd) > r for x,y,r in self.blocks))

    def recorded_start(self, a, b, indoors):
        """Short join from an exact recorded position, only with matching HUD and floor evidence."""
        if self.m.in_levels(*a) is not None or _distance(self.m,a,b)>3.0:
            return False
        floors = v._floors(self.g,self.cell(a))
        chosen = [i for i in floors if bool(int(self.g["ff"][i]) & 2) != indoors]
        if len(floors)<2 or len(chosen)!=1:
            return False
        z = float(self.g["fz"][chosen[0]])
        z2 = self.straight(a,b,z)
        if z2 is None or not self.clear(a,b):
            return False
        c = self.engine.cmap
        for pt,h in ((a,z),(b,z2)):
            nodes = c.snap_nodes(*pt,max_yd=.5,indoors=indoors,strict_indoors=True)
            if not any(self.m.gadj[i] and int(c.n_ind[i])==int(indoors)
                       and abs(float(c.floor_z[i])-h)<.55 for _,i in nodes):
                return False
        return self.check([a,b])

    def link(self, a, b, end=False, npc=None):
        m = self.m
        pts = self.find(a,b,end,npc)
        if len(pts) < 2 or _distance(m,pts[-1],b) > (1.25 if end else 0.001):
            return []
        if self.driver._pts_near_water_hazard(pts,margin_yd=2.0) is not None:
            return []
        z = self.height(a)
        for u, w in zip(pts,pts[1:]):
            if not self.clear(u,w):
                return []
            z = self.straight(u,w,z)
            if z is None:
                return []
        if abs(z-self.height(pts[-1]))>0.2 or not self.check(pts):
            return []
        return pts

    def anchors(self, pt, origin=False):
        m = self.m
        c = self.engine.cmap
        z = self.height(pt)
        choices = []
        for d,i in sorted(m.nodes_near(*m.to_yd(*pt),MAX_LINK)):
            if not m.gadj[i] or (int(c.n_flags[i]) & (cm.NF_OBS_BLOCKED|cm.NF_AVOID)):
                continue
            h = float(c.floor_z[i])
            if not math.isfinite(h) or abs(h-z)>1.65:
                continue
            near = _coord(m.to_pct(m.gx[i],m.gy[i]))
            if m.in_levels(*near) is not None:
                if not origin or int(c.n_ind[i]) != 0 or self.driver._indoors is not False or d>18:
                    continue
            if any(_distance(m,near,p)<1.3 for p in choices):
                continue
            k = self.floor(self.cell(near))
            if k is None or abs(float(self.g["fz"][k])-h)>0.5:
                continue
            choices.append(near)
            if len(choices)>=6:
                break
        return choices


def _own_road(d, model, a, b, base=None):
    """The segment a-b runs along the start's own road, it is no new link. The HUD's flag leaves one floor in the cell
    of the start, and a node within ON_GRAPH_YD of it (of base, for a start beside its road) lies at that height. From
    there recorded edges lead to the node at b, within ON_GRAPH_YD of the segment, every node with the HUD's flag on
    record (none proves nothing) and without a jump in height. Else the character may stand above or below that road,
    the segment leads elsewhere, or the grid lacks the building."""
    m, g, indoors = d.m, model.g, getattr(d,"_indoors",None)
    floors = [k for k in v._floors(g,model.cell(a)) if bool(int(g["ff"][k]) & 2) != indoors]
    if indoors is None or len(floors) != 1:
        return False
    c, ayd, byd = m._corridor_engine.cmap, m.to_yd(*a), m.to_yd(*b)
    near = [(q,i) for q,i in m.nodes_near(*byd,m.ON_GRAPH_YD) if m.gadj[i]]
    ends = {i for q,i in near if q <= near[0][0]+.05}
    todo = [(i,float(g["fz"][floors[0]]),0.) for _,i in
            c.snap_nodes(*(base or a),max_yd=m.ON_GRAPH_YD,indoors=indoors,strict_indoors=True)]
    seen = set()
    while todo:
        i,z,step = todo.pop()
        h = float(c.floor_z[i])
        # Road nodes lie 1 to 2 yards apart, only a portal joins two over more than 4.
        if (i in seen or int(c.n_ind[i]) != int(indoors) or step > 4. or not abs(h-z) < .55+step or
                v._perp_dist_yd(m.gx[i],m.gy[i],*ayd,*byd) > m.ON_GRAPH_YD):
            continue
        if i in ends:
            return True
        seen.add(i)
        todo += [(j,h,math.hypot(m.gx[j]-m.gx[i],m.gy[j]-m.gy[i])) for j,_ in m.gadj[i]]
    return False


def _beside_road(d, model, a, b):
    """The driver's own near connector (connector_near_yd): straight to the start's own road at b, nothing in the way,
    no water."""
    return (_distance(d.m,a,b) <= float(d.cfg.get("connector_near_yd",1.5) or 0.) and _own_road(d,model,a,b,b) and
            model.clear(a,b) and d._pts_near_water_hazard([a,b],margin_yd=2.) is None)


def _verified(model, xy, d):
    m = model.m
    if len(xy) < 2 or not model.check(xy):
        return False
    # The first chord along the start's own road is no new link.
    return _own_road(d,model,*xy[:2]) or d._pts_near_water_hazard(xy[:2],margin_yd=2.) is None


def _local(driver):
    model = getattr(driver, "_gap_grid", None)
    if model is None or model.engine is not driver.m._corridor_engine:
        model = driver._gap_grid = LocalGrid(driver)
    else:
        model.blocks = _blocks(driver._mesh3d_learned_path())
    return model


def _anchors(model, xy, missing, start=False):
    if not missing:
        return [xy]
    return model.anchors(xy,origin=start)


def _assemble(d, model, a, b, snap, missing_start, missing_goal, indoors, cont, npc, approach=False):
    m = d.m
    if missing_goal and (not npc or abs(model.height(b)-npc[2]) > .9):
        return None
    starts = _anchors(model,a,missing_start,True)
    ends = _anchors(model,b,missing_goal)
    for finish in ends:
        for origin in starts:
            d.check_stop()
            if _distance(m,origin,finish) < 0.5:
                continue
            if approach:
                p = m.plan_approach(origin,finish,verified_only=False,goal_snap=snap,final_walk=True,
                                    indoors=indoors,cont=None,skip_yd=float(d.cfg.get("approach_skip_yd",6.0)))
            else:
                p = m.plan(origin,finish,explore=False,goal_snap=0.5 if missing_goal else snap,
                           indoors=indoors,cont=None if missing_start else cont)
            if not p.ok or len(p.points)<2 or p.portals:
                continue
            road = _points(p.points)
            if missing_start and _distance(m,origin,road[0])>0.75:
                continue
            if missing_goal and _distance(m,finish,road[-1])>0.75:
                continue
            prefix = [a]
            # A start within ON_GRAPH_YD of its own road is on it: no 3D link to prove, _verified checks the hop.
            own = not missing_start and _own_road(d,model,a,road[0])
            if _distance(m,a,road[0]) > (m.ON_GRAPH_YD if own else 0.001):
                if not missing_start and (_beside_road(d,model,a,road[0]) or
                                          model.recorded_start(a,road[0],indoors)):
                    prefix = [a,road[0]]
                else:
                    prefix = model.link(a,road[0])
                if not prefix:
                    continue
            suffix = [road[-1]]
            if missing_goal:
                suffix = model.link(road[-1],b,True,npc)
                if not suffix or _distance(m,b,suffix[-1]) > snap:
                    continue
            path = prefix[:-1]+road+suffix[1:]
            if not _verified(model,[a]+path if a!=path[0] else path,d):
                continue
            extra = sum(_distance(m,u,w) for pts in (prefix,suffix) for u,w in zip(pts,pts[1:]))
            if extra > MAX_LINK*2:
                continue
            p.points = _steps(prefix[:-1])+p.points+_steps(suffix[1:])
            p.length += extra
            p.start_snap = 0.0
            p.goal_snap = _distance(m,b,path[-1])
            p.mesh_gap = True
            p.notes.append("3D gap: %d entry and %d exit chords, %.1f yd; checked before dispatch" %
                           (len(prefix)-1,len(suffix)-1,extra))
            return p
    return None


def candidate(d,goal,snap,budget,cont,final_walk,approach=False):
    """Try only when an endpoint is out of reach, before repeated origin scans."""
    m = d.m
    if (m.mapid != MID or not getattr(m,"_corridor_engine",None) or
            budget.get("mesh3d_shortcut_disabled") or not d.cfg.get("connector_mesh3d",True) or
            getattr(d,"_mesh3d_connector_off",False) or d.cfg.get("levels_single_floor") is not True):
        return None
    a,b = _coord(d.pos),_coord(goal)
    indoors = getattr(d,"_indoors",None)
    if indoors is not True and indoors is not False:
        return None
    zone = m.in_levels(*a)
    if m.in_avoid(*b) is not None:
        return None
    if zone is not None and (indoors or cont is not None):
        return None
    # A missing stand can never be fixed by looking for more start nodes.
    no_goal = not any(m.gadj[i] for _,i in m.nodes_near(*m.to_yd(*b),float(snap)))
    no_start = not any(m.gadj[i] for _,i in m.nodes_near(*m.to_yd(*a),3.0))
    if not no_goal and not no_start:
        return None
    # The ordinary planner picks the floor of a goal on a road, nothing
    # here can pick one for a goal off the roads in a multi-floor place.
    if no_goal and m.in_levels(*b) is not None:
        return None
    # Proven destinations keep their existing approach. Only add an exit
    # from an isolated, unambiguous origin that has no road in 20 yards
    # (outdoors in a multi-floor place: in 4.5 yards).
    if approach and (not no_start or no_goal or cont is not None or
                     not final_walk or not getattr(d,"_in_visit",False)):
        return None
    npc = None
    if no_goal:
        import navdrive
        t = getattr(d,"_cur_target",None) or {}
        if not final_walk or not getattr(d,"_in_visit",False) or not t.get("npc_id"):
            return None
        rows = navdrive.talk_floor_rows()[1].get(str(t["npc_id"]),[])
        matches = [q for q in rows if _distance(m,q,b)<=4.5
                   and any(_distance(m,q,x)<=1.5 for x in navdrive.target_positions(t))]
        if len(matches)!=1 or not math.isfinite(matches[0][2]):
            return None
        npc = matches[0]
    if no_start and not no_goal and zone is None and any(
            m.gadj[i] and m.in_levels(*m.to_pct(m.gx[i],m.gy[i])) is None for _,i in m.nodes_near(*m.to_yd(*a),20.)):
        return None
    if no_start and not no_goal and zone is not None and any(m.gadj[i] for _,i in m.nodes_near(*m.to_yd(*a),4.5)):
        return None
    try:
        model = _local(d)
        if approach and indoors:
            # An indoor HUD cannot establish a safe origin on an open-only
            # cell. The reverse is not reliable beneath awnings and arches.
            floors = v._floors(model.g, model.cell(a))
            if len(floors) != 1 or int(model.g["ff"][floors[0]]) & 2:
                d.log("3D gap refused: indoor HUD without a unique roofed floor")
                return None
        plan = _assemble(d,model,a,b,float(snap),no_start,no_goal,indoors,cont,npc,approach)
    except (OSError,ValueError,IndexError,KeyError) as err:
        d.log("3D gap refused: %s" % err)
        plan = None
    if plan is None and no_goal:
        d.log("3D gap: no approved road to the target; start scans cannot supply the missing last segment")
        return False
    return plan


def dispatch_ok(d,leg):
    pts = _points(leg)
    a = _coord(d.pos)
    if not pts:
        return False
    marked = [bool(p.get("mesh3d_sc")) for p in leg]
    try:
        model = _local(d)
        if a != pts[0]:
            pts.insert(0,a)
            marked.insert(0,not _own_road(d,model,a,pts[1]))
        for i,(u,w) in enumerate(zip(pts,pts[1:])):
            if marked[i] or marked[i+1]:
                if not model.clear(u,w) or d._pts_near_water_hazard([u,w],margin_yd=2.) is not None:
                    return False
        return _verified(model,pts,d)
    except (OSError,ValueError,IndexError,KeyError) as err:
        d.log("3D gap dispatch refused: %s" % err)
        return False
