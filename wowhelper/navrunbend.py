"""Reviewed straight takeoffs on Stormwind corridors. Shared by all targets.

No jump or speed flag is changed in place. Only the matching local run-up
and landing are replaced. A failed check leaves the original leg intact.
The geometry and sampled anchors are tied to the audited grid, not an NPC.
"""
import math

# nav_planner_v2._map_hash() of the audited walkgrid_dd.npz.
_GRID = "5fb8a024c814886c49d826085937f2aefc2f41c0c1611259a2f88274d2d033cc"
# Original trigger, first / last retained point, actual replayable jump
# record, peak airtime, index of the takeoff in the new inner points.
_SPANS = (
    ((64.9144,69.1267), (64.5896,69.7766), (64.3437,66.9551),
     (64.9129,69.1770), 826, 2, (
         (64.7724,69.4510), (64.8590,69.3529), (64.8875,69.1109), (64.9719,68.3932))),
    ((66.0238,64.3303), (65.5768,64.8835), (66.8450,64.6148),
     (66.0662,64.3898), 1100, 5, (
         (65.6761,64.5590), (65.7138,64.4704), (65.7662,64.3916), (65.8293,64.3160),
         (65.9316,64.2552), (66.1396,64.3506), (66.6042,64.5637))),
    ((71.9318,60.5941), (71.1855,61.0142), (73.0262,61.9158),
     (71.9316,60.6481), 1100, 6, (
         (71.4821,60.5573), (71.5401,60.4905), (71.6085,60.4513), (71.6815,60.4429),
         (71.7530,60.4660), (71.8172,60.5188), (71.9316,60.6481), (72.3196,61.0867),
         (72.4230,61.2141))),
)

# A second approach to the same takeoff. Keep both narrow points before
# the merge. Bind the new, longer source window to its own entry, not
# to the original route's entry, so the two shapes cannot be mixed.
_SPANS += (((71.9415,60.6444), (71.3349,60.8325)) + _SPANS[2][2:],)
_JUMP_OFFSETS = (2,2,3,5)
_PAIRED = (2,3)

# Observed interiors, in travel order. Endpoints are checked separately.
_SOURCE = (
    (((64.8816,69.2566),(64.9144,69.1267),(64.9160,68.7813)),
     ((64.8627,69.3167),(64.8998,69.2081),(64.9190,68.8462))),
    (((65.9490,64.4083),(66.0238,64.3303),(66.1630,64.2663)),),
    (((71.7636,60.5303),(71.8805,60.5870),(71.9318,60.5941),(71.9773,60.6852),(72.0033,60.7259)),
     ((71.5517,60.6406),(71.8656,60.5256),(71.9318,60.5941),(71.9773,60.6852),(72.0035,60.7259))),
    (((71.3927,60.6600),(71.6000,60.4900),(71.7175,60.4973),
      (71.8805,60.5870),(71.9415,60.6444),(72.0033,60.7259)),),
)

def _xy(p):
    return p["x"],p["y"]

def _hd(a,b):
    return math.degrees(math.atan2(b[1]-a[1],b[0]-a[0])) % 360

def _turn(a,b):
    return abs((a-b+180)%360-180)

def _near(m,p,q,tol):
    return m.yd_dist(p[0],p[1],q[0],q[1])<=tol

def _safe_record(m,record,launch,hd):
    ok=False
    for jp in m.jumps:
        pos=_xy(jp)
        if not _near(m,pos,launch,1.5):
            continue
        if jp.get("state")!="ok":
            return False
        # The second span passes the side of the curb at a reviewed 17 degrees.
        # Pin the exact logged direction here as well as the launch bearing.
        if record==_SPANS[1][3]:
            direction=_turn(jp["h"],358.7)<.05 and _turn(hd,17)<.05
        else:
            direction=_turn(jp["h"],hd)<=10
        if _near(m,pos,record,0.04) and direction:
            ok=True
    return ok

def _retained_line(m,a,b,q):
    """A subsegment of the original slope, within coordinate rounding."""
    ax,ay=m.to_yd(*_xy(a))
    bx,by=m.to_yd(*_xy(b))
    px,py=m.to_yd(*q)
    vx,vy=bx-ax,by-ay
    length=math.hypot(vx,vy)
    return (0 < (px-ax)*vx+(py-ay)*vy < length*length and
            abs((px-ax)*vy-(py-ay)*vx) <= .002*length)

def _safe_window(m,leg,left,right,k,spec):
    slot=_SPANS.index(spec)
    entry,exit_=spec[1:3]
    if not (0<left<k<right<len(leg)-1):
        return False
    if not (_near(m,_xy(leg[left]),entry,.04) and _near(m,_xy(leg[right]),exit_,.04)):
        return False
    interior=leg[left+1:right]
    if not any(len(template)==len(interior) and
               all(_near(m,_xy(p),v,.04) for p,v in zip(interior,template))
               for template in _SOURCE[slot]):
        return False
    if slot==0 and not _retained_line(m,leg[left],leg[left+1],spec[-1][0]):
        return False
    if slot in _PAIRED and not _retained_line(m,leg[right-1],leg[right],spec[-1][-1]):
        return False
    if k-left!=_JUMP_OFFSETS[slot]:
        return False
    for i in range(left,right+1):
        p=leg[i]
        flags=set(p.get("flags") or ())
        expected={"jump","slow"} if i==k or (slot in _PAIRED and i==k+1) else set()
        if (p.get("mode")!="run" or p.get("zone") or p.get("portal") is not None
                or p.get("tol") is not None or flags!=expected):
            return False
    if slot in _PAIRED and not _near(m,_xy(leg[k]),_xy(leg[k+1]),1.5):
        return False
    return True

def propose(d,leg,k):
    m=d.m
    if (getattr(m,"mapid",None)!=1453 or not 8.95<=d.run_speed_yds()<=9.15
            or d.cfg.get("jump_lead_yd",.5)!=.5 or d.cfg.get("jump_air_s",.8)!=.8
            or d.cfg.get("jump_heading_back_yd",3.)!=3. or d.cfg.get("jump_bend_yd")!=1.5
            or not d.cfg.get("jump_bend_check") or not d.cfg.get("rule1_run_all")):
        return None
    # Two triggers are within the positional tolerance of one another.
    # Require the complete ordered subpath and the correct jump index.
    for slot,spec in enumerate(_SPANS):
        point,entry,exit_,record,max_ms,jump,chain=spec
        if not _near(m,_xy(leg[k]),point,1.10):
            continue
        left=k-_JUMP_OFFSETS[slot]
        if left<1 or not _near(m,_xy(leg[left]),entry,.04):
            continue
        right=left+1+len(_SOURCE[slot][0])
        if right<len(leg)-1 and _safe_window(m,leg,left,right,k,spec):
            break
    else:
        return None
    engine=getattr(m,"_corridor_engine",None)
    if engine is None or not getattr(engine,"cmap",None) or getattr(engine,"m",None) is not m:
        return None
    geometry=engine._current_geometry()
    if (geometry!=engine._geometry_sig or geometry.get("grid_sha256")!=_GRID
            or geometry.get("transform")!=[-7995.8333,1722.9166,17.374999,11.583333]
            or geometry.get("bounds")!=[-9160.,-7990.,-20.,1725.]
            or geometry.get("scale")!=[17.7,11.8] or engine._read_closed_edges_yd()):
        return None
    pts=[dict(x=x,y=y,flags=["jump"] if i==jump else ["curve"] if i<jump else [],
              mode="run") for i,(x,y) in enumerate(chain)]
    changed=leg[left:left+1]+pts+leg[right:right+1]
    path=[m.to_yd(*_xy(p)) for p in changed]
    takeoff=chain[jump]
    hd=_hd(path[jump],path[jump+1])
    if not _safe_record(m,record,takeoff,hd):
        return None
    # A jump may not erase an unproven climb, erode current hazard
    # margins, or extend past a changed closure. No cached safety verdict.
    for a,b in zip(path,path[1:]):
        if not engine.cmap.connector_ok_yd(*a,*b) or d.flight_ground_why(a,b):
            return None
    if m.leg_against_unproven(changed):
        return None
    ms,_,_=d.drv48_jump_air_ms(takeoff,hd)
    if not (300<=ms<=max_ms):
        return None
    return leg[:left+1]+pts+leg[right:],left+1+len(pts),takeoff,left,right,jump

def _input_indices(d,leg,planned):
    """A preceding hop removal can already have a non-identity map.
    If the upstream route changed shape without an index map, there is
    no safe correspondence to extend. Leave this leg as received."""
    old=getattr(d,"_hs_map",None)
    if old is None:
        old=list(range(len(leg)))
    if (not isinstance(old,(list,tuple)) or len(old)!=len(leg) or not old or
            old[0]!=0 or any(type(k) is not int for k in old) or
            any(a>=b for a,b in zip(old,old[1:]))):
        return None
    if planned is not None and (old[-1]!=len(planned)-1 or
            any(_xy(leg[j])!=_xy(planned[k]) for j,k in enumerate(old))):
        return None
    return list(old)

def _splice_indices(m,indices,leg,edited,left,right,exit_index,trigger,jump):
    """Map new run-up points to nearby nodes within that ordered window.
    Pin takeoff to its original trigger. Rejoin the exact old suffix.
    Several inserted points may legitimately share the same planned node."""
    mapped=indices[:left+1]
    cursor=left
    for index in range(left+1,exit_index):
        j=index-left-1
        if j==jump:
            cursor=trigger
        else:
            hi=trigger if j<jump else right
            x,y=_xy(edited[index])
            cursor=min(range(cursor,hi+1),
                       key=lambda k:m.yd_dist(x,y,leg[k]["x"],leg[k]["y"]))
        mapped.append(indices[cursor])
    return mapped+indices[right:]

def after_smoothing(d,leg,label,planned=None):
    """Only replace slow jumps derived by this leg's normal bend check.

    Preserve explicit slow commands, grouped jumps and connector restrictions.
    Keep the planned leg as the reference and update the dispatched pace ledger.
    """
    candidates=getattr(d,"_leg_run_candidates",())
    if not candidates or not d.cfg.get("run_bend_profiles",False):
        return leg
    indices=_input_indices(d,leg,planned)
    if indices is None:
        d.log("%s: run bend not used (no verified index map)"%label)
        return leg
    # Repeated coordinates cannot distinguish an explicit slow command
    # from an automatically marked bend in another lap.
    seen=set()
    duplicates=set()
    for p in leg:
        xy=_xy(p)
        if xy in seen:
            duplicates.add(xy)
        seen.add(xy)
    pending=list(d._leg_slow_pts)
    notes=[]
    i=1
    while i<len(leg)-1:
        old=_xy(leg[i])
        if old in duplicates or old not in candidates or old not in pending or set(leg[i].get("flags") or ())!={"jump","slow"}:
            i+=1
            continue
        try:
            proposed=propose(d,leg,i)
        except (OSError,KeyError,TypeError,IndexError,ValueError,AttributeError) as err:
            d.log("%s: run bend not used (%s)"%(label,type(err).__name__))
            proposed=None
        if proposed is None:
            i+=1
            continue
        edited,exit_index,launch,left,right,jump=proposed
        indices=_splice_indices(d.m,indices,leg,edited,left,right,exit_index,i,jump)
        leg,i=edited,exit_index
        pending.remove(old)
        notes.append("run bend: %.4f,%.4f changed to run after smoothing, takeoff %.4f,%.4f"%(old+launch))
    if notes:
        for note in notes:
            d.log("%s: %s"%(label,note))
        d._hs_map=indices
        d._leg_slow_pts=pending
        d.stats["slow_jump_written"]=max(0,d.stats.get("slow_jump_written",0)-len(notes))
        d.stats["run_bend_used"]=d.stats.get("run_bend_used",0)+len(notes)
    return leg
