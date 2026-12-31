#!/usr/bin/env python3
# -*- coding: ascii -*-
"""mesh_transfer.py - (menu b9, 2026-11-27) routes on the 3D walk grid between the start points of the groups of a
--hand-round --fast (navmenu.py). Sends nothing to the game: it reads the grid and the data files and writes route
files.

usage (python of the mesh3d venv, from anywhere):
  python -B mesh_transfer.py --code <mesh3d>/code --grid <mesh3d>/out/walkgrid_dd.npz --wowhelper <wowhelper>
                             --jobs <jobs.tsv> --out <transfers.tsv> --routes <folder>
  python -B mesh_transfer.py --selftest          checks of the helpers that need no grid

jobs.tsv (UTF-8, LF): header "k from_x from_y to_x to_y", one row per transfer (map 1453 percent points).
transfers.tsv: header TRANSFER_COLUMNS, then one row per job in job order, flushed after each job (the menu reads
rows while this process still runs); the last line is "#done <jobs> <seconds>" when every job was handled.

Per job:
  floor of each end: the standable floors of the main walkable area (walkmesh/meshnav: the largest connected part)
    within FLOOR_R yd (FLOOR_R2 when none is that near); their heights are put into clusters (gap FLOOR_GAP yd).
    Exactly one cluster = that floor. Two or more = ambiguous (under a bridge, beside a stair to another floor):
    why=ambig_<end>_z<z1>_<z2>.., no route (the menu keeps the walking program's go there). None = offgrid / offmain.
  closures: keep-away shapes of data/nav/1453/nogo.tsv and learned obstacles of data/mesh3d/learned_blocks.tsv, the
    way meshnav.py plan closes them (meshnav.apply_closures).
  goal: floors within GOAL_R2D yd (2D) and GOAL_RZ yd (height) of the end point, main area only.
  route: stand.find_route_goals (the A-star of walkmesh with a goal set), flags by pace.py rule "new" with
    npc_route=False (run everywhere; walk only on slopes, beside drops in turns, in one-cell gaps in sharp turns).
  known ground: the route is pushed onto ground the walking program's walks have covered (positions of
    data/nav/1453/walked.tsv): while a stretch longer than UNWALKED_MAX_YD lies farther than WALKED_R yd from every
    walked position, a disc of PUSH_R yd in its middle is closed and the route searched again (at most PUSH_MAX
    times; never within PUSH_KEEP_YD of an end). Reason: the 3D map's shortest way takes alleys and ways through
    buildings that nobody walked (measured 2026-11-27: 15-25 yd stretches more than 8 yd from any walked position
    on 4 of 6 real transfers), and a failed transfer must leave the character where a go can plan.
  refused (ok=0) when: still off known ground after the pushes (off_known_ground_..), any point lies more
    than DIP_YD below the lower end (a canal, a cellar), or a point more than WATER_DZ below the lower end lies
    within WATER_R yd of a point of data/nav/1453/mmwater.tsv (water the walking program has seen on the minimap;
    the 3D grid has no water). Door portals and indoor points are only counted (doors=, indoor_yd=): the grid's
    indoor flag and group names do not tell a street from a room in Stormwind (measured 2026-11-27: streets of Old
    Town and the Dwarven District came out "indoor" for 215 yd without open sky).
  missing data/nav/1453/nogo.tsv, mmwater.tsv or walked.tsv: nothing is planned ("#failed missing ...").
  first and last point: replaced by the exact end points (the cell centres are up to 0.3 yd off).
  (rule1_planners2, 2026-11-27) the safety gate: every written route is checked by <code>/plangate.py (the water_margin
  v2 --accept rule, the way the menu walks it: forward); a failing route is planned again with plangate's discs
  closed (at most plangate.TRIES times); one that still fails is refused: ok=0 why=gate_<why>, the route file stays.
  Column gate: pass/<tries>, fail/<tries>:<why>@<x>,<y>, error, or off (PLAN_GATE=off; PLAN_GATE=warn keeps ok=1).

(menu b10, 2026-11-27) added:
  --water-src <file>   the water cells (columns x, y; default <navdir>/mmwater.tsv). Part A of 2026-11-27 (x24) may
                       deliver a cleaned copy; the menu passes its path.
  --water-ignore <tsv> cells to drop from the water source (columns x, y, reason; matched within 0.05 yd). Cell
                       lists only, no circles (critique S3: a circle round the Mage Quarter could hide canal water).
                       A named file that cannot be read stops the planner (no silent "no ignore").
  --water-rule all3    (default) refused when ANY route point lies within WATER_ALL_R (3.0) yd of a water cell
                       (verify_loop.sh v6, live 2026-11-27 00:55); "low" = only the b9 low-point rule. The b9
                       low-point rule stays in both. Column water_min_yd: the smallest distance of a route point to a
                       water cell within 6 yd (for the refusal review, critique S2).
  keep-away check:     refused when a route point lies within r + 2 yd of a circle / wcircle / avoid row of nogo.tsv
                       (verify_loop.sh v4; the grid closure skips a shape that holds an end point).
  levels zones:        a route point inside a "levels" circle of nogo.tsv (floors overlap in the map plane; the grid
                       has no sanctum floor) refuses the route, except for jobs of kind home / moveout that START
                       within 1 yd of a proven point of --proven (exit_points_1453.tsv rows of kind "proven": a
                       place whose floor a recorded walk has shown). Critique M6. An end inside one is always refused
                       for the goal, and for the start unless proven.
  job columns (optional): kind (transfer | home | moveout | probe), bx, by, br (a disc closed in this process only,
                       never written to learned_blocks.tsv: critique S4).
  kind probe:          no route; columns floors (number of floor clusters within FLOOR_R / FLOOR_R2 yd, main area),
                       known (1 = walked ground within WALKED_R yd), levels (1 = inside a levels circle).
"""
import argparse
import ctypes
import math
import os
import sys
import time

TRANSFER_COLUMNS = ["k", "ok", "why", "from_x", "from_y", "from_z", "to_x", "to_y", "to_z", "len_yd", "up", "down",
                    "doors", "points", "run_yd", "walk_yd", "route", "warn", "indoor_yd", "unwalked_max_yd", "pushes",
                    "kind", "water_min_yd", "floors", "known", "levels", "gate"]
FLOOR_R = 1.0
FLOOR_R2 = 2.0
FLOOR_GAP = 1.5
GOAL_R2D = 1.0
GOAL_RZ = 1.0
DIP_YD = 4.0
WATER_R = 1.5
WATER_DZ = 1.0
WALKED_R = 3.0           # a route sample counts as known ground within this many yd of a walked.tsv position
                         # (navmap.plan's default start snap is 3.0 yd: a go can start from such a point)
UNWALKED_MAX_YD = 3.0    # the longest stretch of a route allowed off known ground (a corner cut)
PUSH_MAX = 20            # searches again with the worst off-ground stretch closed
PUSH_R = 2.0             # radius of each such closure (yd)
PUSH_KEEP_YD = 3.0       # never closed this near either end
WATER_ALL_R = 3.0        # (b10) verify_loop.sh v6: no route point nearer than this to a water cell
KEEP_MARGIN = 2.0        # (b10) verify_loop.sh v4: keep-away circles + this many yd
PROVEN_R = 1.0           # (b10) a home / moveout job may start inside a levels circle only this near a proven point
IGNORE_MATCH_YD = 0.05   # (b10) a --water-ignore cell drops water cells this near it
JOB_KINDS = ("transfer", "home", "moveout", "probe")
YD_X = 17.7          # yd per map unit, map 1453 (navmenu.yd_between)
YD_Y = 11.8


def set_idle_priority():
    try:
        k = ctypes.windll.kernel32
        k.SetPriorityClass(k.GetCurrentProcess(), 0x40)      # IDLE_PRIORITY_CLASS
    except Exception:
        pass


def word(s):
    s = "".join(c if (c.isalnum() or c in "._-,:") else "_" for c in str(s))
    return s or "-"


def clusters(zs, gap=FLOOR_GAP):
    """Heights -> list of clusters (sorted lists); consecutive heights more than gap apart start a new one."""
    out = []
    for z in sorted(zs):
        if out and z - out[-1][-1] <= gap:
            out[-1].append(z)
        else:
            out.append([z])
    return out


class WaterIndex(object):
    """Points (map percent) in 2 yd buckets; near(mx, my, r) -> True when one lies within r yd."""

    def __init__(self, pts, cell=2.0):
        self.cell = cell
        self.b = {}
        for mx, my in pts:
            key = (int(math.floor(mx * YD_X / cell)), int(math.floor(my * YD_Y / cell)))
            self.b.setdefault(key, []).append((mx, my))
        self.n = len(pts)

    def dist(self, mx, my, r):
        """(b10) the distance in yd to the nearest point within r yd, or None."""
        cx, cy = int(math.floor(mx * YD_X / self.cell)), int(math.floor(my * YD_Y / self.cell))
        k = int(math.ceil(r / self.cell))
        best = None
        for i in range(cx - k, cx + k + 1):
            for j in range(cy - k, cy + k + 1):
                for px, py in self.b.get((i, j), ()):
                    d = math.hypot((px - mx) * YD_X, (py - my) * YD_Y)
                    if d <= r and (best is None or d < best):
                        best = d
        return best

    def near(self, mx, my, r):
        cx, cy = int(math.floor(mx * YD_X / self.cell)), int(math.floor(my * YD_Y / self.cell))
        k = int(math.ceil(r / self.cell))
        for i in range(cx - k, cx + k + 1):
            for j in range(cy - k, cy + k + 1):
                for px, py in self.b.get((i, j), ()):
                    if math.hypot((px - mx) * YD_X, (py - my) * YD_Y) <= r:
                        return True
        return False


def read_water(path, ignore=None):
    """Water cells of path (columns x, y) as a WaterIndex; (b10) ignore: a WaterIndex of cells to drop (each drops the
    water cells within IGNORE_MATCH_YD of it). None when the file cannot be read."""
    pts = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.readline().rstrip("\n").split("\t")
            ix, iy = head.index("x"), head.index("y")
            for ln in f:
                a = ln.rstrip("\n").split("\t")
                try:
                    pts.append((float(a[ix]), float(a[iy])))
                except (ValueError, IndexError):
                    continue
    except (OSError, ValueError):
        return None
    if ignore is not None and ignore.n:
        pts = [p for p in pts if not ignore.near(p[0], p[1], IGNORE_MATCH_YD)]
    return WaterIndex(pts)


def read_cells(path):
    """(b10) a --water-ignore file (columns x, y, reason): a WaterIndex, or None when it cannot be read, has no x / y
    column or a row without numbers (the caller refuses then: a named ignore file that cannot be read is an error,
    not 'no ignore')."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.readline().rstrip("\n").split("\t")
            if "x" not in head or "y" not in head:
                return None
            ix, iy = head.index("x"), head.index("y")
            pts = []
            for ln in f:
                if not ln.strip() or ln.startswith("#"):
                    continue
                a = ln.rstrip("\n").split("\t")
                try:
                    pts.append((float(a[ix]), float(a[iy])))
                except (ValueError, IndexError):
                    return None
    except OSError:
        return None
    return WaterIndex(pts)


def read_nogo_rows(path):
    """(b10) (keep, levels): keep = [(kind, mx, my, r)] of the circle / wcircle / avoid rows with three numbers,
    levels = [(mx, my, r)] of the levels rows. Polygons are left to the grid closure."""
    keep, levels = [], []
    with open(path, encoding="utf-8", errors="replace") as f:
        head = f.readline().rstrip("\n").split("\t")
        ik, ic = head.index("kind"), head.index("coords")
        for ln in f:
            a = ln.rstrip("\n").split("\t")
            if len(a) <= max(ik, ic):
                continue
            try:
                nums = [float(t) for t in a[ic].split()]
            except ValueError:
                continue
            kind = a[ik].strip()
            if len(nums) != 3:
                continue
            if kind in ("circle", "wcircle", "avoid"):
                keep.append((kind, nums[0], nums[1], nums[2]))
            elif kind == "levels":
                levels.append((nums[0], nums[1], nums[2]))
    return keep, levels


def read_proven(path):
    """(b10) the rows of kind 'proven' of exit_points_1453.tsv (columns kind, x, y, ...): [(mx, my)]."""
    out = []
    if not path:
        return out
    with open(path, encoding="utf-8", errors="replace") as f:
        head = f.readline().rstrip("\n").split("\t")
        ik, ix, iy = head.index("kind"), head.index("x"), head.index("y")
        for ln in f:
            if not ln.strip() or ln.startswith("#"):
                continue
            a = ln.rstrip("\n").split("\t")
            if a[ik] == "proven":
                out.append((float(a[ix]), float(a[iy])))
    return out


def yd(a, b):
    return math.hypot((a[0] - b[0]) * YD_X, (a[1] - b[1]) * YD_Y)


def in_levels(levels, mx, my):
    for cx, cy, r in levels:
        if yd((mx, my), (cx, cy)) <= r:
            return (cx, cy, r)
    return None


def keepaway_hit(keep, mxs, mys, margin=KEEP_MARGIN):
    """(b10) the first (kind, cx, cy, i) of a route point within r + margin of a keep-away circle, else None."""
    for i, (mx, my) in enumerate(zip(mxs, mys)):
        for kind, cx, cy, r in keep:
            if yd((mx, my), (cx, cy)) < r + margin:
                return kind, cx, cy, i
    return None


class KnownGround(object):
    """The positions of walked.tsv as a set of 1 yd cells; near(mx, my, r) -> True when a walked cell centre lies
    within r yd (the cell size adds up to 0.7 yd)."""

    def __init__(self, cells):
        self.cells = cells

    def near(self, mx, my, r):
        cx, cy = mx * YD_X, my * YD_Y
        ix, iy = int(math.floor(cx)), int(math.floor(cy))
        k = int(math.ceil(r)) + 1
        for i in range(ix - k, ix + k + 1):
            for j in range(iy - k, iy + k + 1):
                if (i, j) in self.cells and math.hypot(i + 0.5 - cx, j + 0.5 - cy) <= r:
                    return True
        return False


def read_walked(path):
    cells = set()
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.readline().rstrip("\n").split("\t")
            ix, iy = head.index("x"), head.index("y")
            for ln in f:
                a = ln.split("\t")
                try:
                    cells.add((int(math.floor(float(a[ix]) * YD_X)), int(math.floor(float(a[iy]) * YD_Y))))
                except (ValueError, IndexError):
                    continue
    except (OSError, ValueError):
        return None
    return KnownGround(cells)


def longest_off(xs, ys, known, r=WALKED_R):
    """(yd, index): the longest stretch (yd along the samples) of map points xs, ys that is not near known ground,
    and the index of the sample in its middle (0 when there is none)."""
    best = cur = 0.0
    a = bi = 0
    best_ab = (0, 0)
    for i in range(len(xs)):
        if known.near(xs[i], ys[i], r):
            cur = 0.0
            a = i + 1
            continue
        if i > 0 and i > a:
            cur += math.hypot((xs[i] - xs[i - 1]) * YD_X, (ys[i] - ys[i - 1]) * YD_Y)
        if cur > best:
            best, best_ab = cur, (a, i)
    if best > 0:
        bi = (best_ab[0] + best_ab[1]) // 2
    return best, bi


def unwalked_max(xs, ys, known, r=WALKED_R):
    """The longest stretch (yd, along the samples) of map points xs, ys that is not near known ground."""
    return longest_off(xs, ys, known, r)[0]


def read_jobs(path, extra=False):
    """Rows of jobs.tsv: (k, fx, fy, tx, ty); (b10) with extra a sixth item, a dict of the optional columns kind
    (default transfer), bx, by, br (floats or None). probe rows may leave to_x / to_y empty."""
    jobs = []
    with open(path, encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        for ln in f:
            if not ln.strip() or ln.startswith("#"):
                continue
            r = dict(zip(head, ln.rstrip("\n").split("\t")))
            fx, fy = float(r["from_x"]), float(r["from_y"])
            tx = float(r["to_x"]) if r.get("to_x") else fx
            ty = float(r["to_y"]) if r.get("to_y") else fy
            if not extra:
                jobs.append((r["k"], fx, fy, tx, ty))
                continue
            ex = {"kind": r.get("kind") or "transfer"}
            for c in ("bx", "by", "br"):
                ex[c] = float(r[c]) if r.get(c) else None
            jobs.append((r["k"], fx, fy, tx, ty, ex))
    return jobs


def fix_ends(path, a, b):
    """Replace the coordinates of the first and the last 'p' line by a and b (map x, y); flags stay."""
    with open(path, encoding="ascii") as f:
        lines = f.read().split("\n")
    idx = [i for i, ln in enumerate(lines) if ln.startswith("p ")]
    if not idx:
        return False
    for i, xy in ((idx[0], a), (idx[-1], b)):
        p = lines[i].split()
        lines[i] = "p %.4f %.4f %s" % (xy[0], xy[1], " ".join(p[3:]))
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(lines))
    return True


class Planner(object):
    def __init__(self, code, grid, wowhelper, navdir=None, water_src=None, water_ignore=None, water_rule="all3",
                 proven=None):
        navdir = navdir or os.path.join(wowhelper, "data", "nav", "1453")
        water_src = water_src or os.path.join(navdir, "mmwater.tsv")
        need = [os.path.join(navdir, f) for f in ("nogo.tsv", "walked.tsv")] + [water_src]
        if water_ignore:
            need.append(water_ignore)
        if proven:
            need.append(proven)
        miss = [p for p in need if not os.path.isfile(p)]
        if miss:
            raise IOError("missing " + " ".join(miss))
        if code not in sys.path:
            sys.path.insert(0, code)
        import walkmesh as wm          # noqa: E402  (read-only use of the 3D map code)
        import meshnav as mn           # noqa: E402
        import pace                    # noqa: E402
        import stand                   # noqa: E402
        import plangate                # noqa: E402  (rule1_planners2: the safety gate)
        self.wm, self.mn, self.pace, self.stand = wm, mn, pace, stand
        self.plangate = plangate
        self.np = __import__("numpy")
        self.gr = wm.Grid.load(grid)
        self.grid_name = os.path.basename(grid)
        self.comp = mn.main_component(self.gr)
        paths = mn.Paths(wowhelper, None)
        self.shapes, self.ignored = mn.parse_nogo(os.path.join(navdir, "nogo.tsv"))
        self.blocks = mn.read_blocks(paths.learned) if os.path.isfile(paths.learned) else []
        ign = None
        if water_ignore:
            ign = read_cells(water_ignore)
            if ign is None:
                raise IOError("the water ignore file %s cannot be read (columns x, y)" % water_ignore)
        self.water_src = water_src
        self.water_ignored = ign.n if ign is not None else 0
        self.water = read_water(water_src, ign)
        self.known = read_walked(os.path.join(navdir, "walked.tsv"))
        if self.water is None or self.known is None:
            raise IOError("%s / walked.tsv could not be read" % water_src)
        if water_rule not in ("all3", "low"):
            raise ValueError("water rule %s" % water_rule)
        self.water_rule = water_rule
        self.keep, self.levels = read_nogo_rows(os.path.join(navdir, "nogo.tsv"))
        self.proven = read_proven(proven)

    def probe(self, k, fx, fy):
        """(b10) kind probe: floors, known ground, levels zone at one point; no route."""
        row = dict((c, "") for c in TRANSFER_COLUMNS)
        row.update(k=k, ok="1", why="-", from_x="%.4f" % fx, from_y="%.4f" % fy, warn="-", kind="probe")
        gr, (lab, main) = self.gr, self.comp
        wx, wy = self.wm.map_to_world(fx, fy)
        i0, j0 = gr.cell_of(wx, wy)
        zs = []
        for r in (FLOOR_R, FLOOR_R2):
            rr = int(math.ceil(r / gr.c))
            for di in range(-rr, rr + 1):
                for dj in range(-rr, rr + 1):
                    cx = gr.x0 + (i0 + di + 0.5) * gr.c
                    cy = gr.y0 + (j0 + dj + 0.5) * gr.c
                    if math.hypot(cx - wx, cy - wy) > r:
                        continue
                    for q in gr.floors(i0 + di, j0 + dj):
                        if gr.ff[q] & 1 and lab[q] == main:
                            zs.append(float(gr.fz[q]))
            if zs:
                break
        cl = clusters(zs)
        row["floors"] = str(len(cl))
        row["from_z"] = "_".join("%.1f" % c[0] for c in cl) or "-"
        row["known"] = "1" if self.known.near(fx, fy, WALKED_R) else "0"
        row["levels"] = "1" if in_levels(self.levels, fx, fy) else "0"
        return row

    def floor_at(self, mx, my, end):
        """(node, z, why). why '' = one floor; else offgrid / ambig_<end>_z.. (node None)."""
        gr, (lab, main) = self.gr, self.comp
        wx, wy = self.wm.map_to_world(mx, my)
        i0, j0 = gr.cell_of(wx, wy)
        for r in (FLOOR_R, FLOOR_R2):
            rr = int(math.ceil(r / gr.c))
            cand = []
            for di in range(-rr, rr + 1):
                for dj in range(-rr, rr + 1):
                    cx = gr.x0 + (i0 + di + 0.5) * gr.c
                    cy = gr.y0 + (j0 + dj + 0.5) * gr.c
                    d = math.hypot(cx - wx, cy - wy)
                    if d > r:
                        continue
                    for k in gr.floors(i0 + di, j0 + dj):
                        if gr.ff[k] & 1 and lab[k] == main:
                            cand.append((d, k))
            if cand:
                break
        if not cand:
            return None, None, "offgrid_or_offmain_%s" % end
        cl = clusters([float(gr.fz[k]) for d, k in cand])
        if len(cl) > 1:
            return None, None, "ambig_%s_z%s" % (end, "_".join("%.1f" % c[0] for c in cl))
        d, k = min(cand)
        return k, float(gr.fz[k]), ""

    def plan(self, k, fx, fy, tx, ty, out, ex=None):
        wm, mn, np = self.wm, self.mn, self.np
        ex = ex or {"kind": "transfer"}
        kind = ex.get("kind") or "transfer"
        row = dict((c, "") for c in TRANSFER_COLUMNS)
        row.update(k=k, ok="0", from_x="%.4f" % fx, from_y="%.4f" % fy, to_x="%.4f" % tx, to_y="%.4f" % ty,
                   warn="-", kind=kind)
        if kind not in JOB_KINDS:
            row["why"] = "unknown_kind_" + word(kind)
            return row
        if kind == "probe":
            return self.probe(k, fx, fy)
        # (b10, critique M6) levels zones: an end inside one is refused, except the start of a home / moveout job
        # that stands within PROVEN_R yd of a proven point
        start_proven = any(yd((fx, fy), p) <= PROVEN_R for p in self.proven)
        if in_levels(self.levels, tx, ty):
            row["why"] = "goal_in_levels_zone"
            return row
        if in_levels(self.levels, fx, fy) and not (kind in ("home", "moveout") and start_proven):
            row["why"] = "start_in_levels_zone_not_at_a_proven_point"
            return row
        st, sz, why = self.floor_at(fx, fy, "from")
        if st is None:
            row["why"] = why
            return row
        gn0, gz, why = self.floor_at(tx, ty, "to")
        if gn0 is None:
            row["why"] = why
            row["from_z"] = "%.2f" % sz
            return row
        row["from_z"], row["to_z"] = "%.2f" % sz, "%.2f" % gz
        sx, sy = wm.map_to_world(fx, fy)
        gx, gy = wm.map_to_world(tx, ty)
        proxy, warn, notes, closer = mn.apply_closures(self.gr, self.shapes, self.blocks, (gx, gy), (sx, sy), gz)
        if ex.get("bx") is not None and ex.get("by") is not None and ex.get("br"):
            # (b10, critique S4) the spot where the last walk stalled, closed in this process only
            bwx, bwy = wm.map_to_world(ex["bx"], ex["by"])
            closer.close_disc(bwx, bwy, ex["br"], "all")
            proxy = closer.grid()
            notes.append("stall_block_%.4f_%.4f_r%.1f" % (ex["bx"], ex["by"], ex["br"]))
        if ex.get("_gate_blocks"):
            # (rule1_planners2) the discs of the safety gate's failed checks, closed in this process only
            proxy, closer = self.plangate.close_on(self.gr, ex["_gate_blocks"], closer)
            notes.append("gate_discs_%d" % len(ex["_gate_blocks"]))
        row["warn"] = word(",".join(warn)) if warn else "-"
        if not (proxy.ff[st] & 1):
            row["why"] = "start_closed"
            return row
        gn, ge = wm.goal_nodes(proxy, gx, gy, gz, None, r2d=GOAL_R2D, rz=GOAL_RZ)
        lab, main = self.comp
        keep = np.array([lab[int(q)] == main for q in gn], bool) if len(gn) else np.zeros(0, bool)
        gn, ge = gn[keep], ge[keep]
        if len(gn) == 0:
            row["why"] = "goal_no_floor"
            return row
        # the route, pushed onto known ground: the middle of the longest stretch off walked.tsv ground is closed
        # (a disc of PUSH_R yd, never within PUSH_KEEP_YD of either end) and the route searched again, at most
        # PUSH_MAX times
        pushes = 0
        while True:
            S, e = self.stand.find_route_goals(proxy, st, gn, ge, gx, gy)
            if S is None:
                row["why"] = "noroute" if pushes == 0 else "noroute_on_known_ground_after_%d_pushes" % pushes
                row["pushes"] = str(pushes)
                return row
            mxs, mys = wm.world_to_map(S["x"], S["y"])
            uw, mid = longest_off(list(mxs), list(mys), self.known)
            if uw <= UNWALKED_MAX_YD or pushes >= PUSH_MAX:
                break
            px, py = float(S["x"][mid]), float(S["y"][mid])
            if math.hypot(px - sx, py - sy) < PUSH_KEEP_YD or math.hypot(px - gx, py - gy) < PUSH_KEEP_YD:
                break
            closer.close_disc(px, py, PUSH_R, "all")
            proxy = closer.grid()
            pushes += 1
        row["pushes"] = str(pushes)
        d2, ind, slope, steep, doors, neardoor = wm.analyse(proxy, S)
        length, up, down, floors, dl = wm.route_summary(proxy, S, d2, ind, steep, doors)
        indoor_yd = float(np.sum(np.diff(d2)[(ind[1:] > 0) & (ind[:-1] > 0)])) if len(d2) > 1 else 0.0
        row.update(len_yd="%.1f" % length, up="%.1f" % up, down="%.1f" % down, doors=str(len(dl)),
                   indoor_yd="%.1f" % indoor_yd)
        row["unwalked_max_yd"] = "%.1f" % uw
        if uw > UNWALKED_MAX_YD:
            row["why"] = "off_known_ground_%.1f_yd_after_%d_pushes" % (uw, pushes)
            return row
        zlow = min(sz, gz)
        zmin = float(np.min(S["z"]))
        if zmin < zlow - DIP_YD:
            row["why"] = "dip_%.1f_yd_below_the_lower_end" % (zlow - zmin)
            return row
        if self.water is not None:
            for mx, my, z in zip(mxs, mys, S["z"]):
                if z < zlow - WATER_DZ:
                    if self.water.near(mx, my, WATER_R):
                        row["why"] = "low_point_near_minimap_water_%.4f_%.4f" % (mx, my)
                        return row
            # (b10, critique S2) the smallest distance of a route point to a water cell (within 6 yd), and the
            # verify_loop.sh v6 rule: any point nearer than WATER_ALL_R yd refuses the route
            wmin, wfirst = None, None
            for mx, my in zip(mxs, mys):
                d = self.water.dist(mx, my, 6.0)
                if d is not None:
                    if wmin is None or d < wmin:
                        wmin = d
                    if wfirst is None and d < WATER_ALL_R:
                        wfirst = (mx, my)
            row["water_min_yd"] = "%.1f" % wmin if wmin is not None else ">6"
            if self.water_rule == "all3" and wfirst is not None:
                row["why"] = "point_within_%.0f_yd_of_water_%.4f_%.4f" % (WATER_ALL_R, wfirst[0], wfirst[1])
                return row
        hit = keepaway_hit(self.keep, list(mxs), list(mys))
        if hit is not None:
            row["why"] = "point_%d_within_r_plus_%.0f_yd_of_%s_%.2f_%.2f" % (hit[3], KEEP_MARGIN, hit[0], hit[1],
                                                                           hit[2])
            return row
        for i, (mx, my) in enumerate(zip(mxs, mys)):
            z_ = in_levels(self.levels, mx, my)
            if z_ is not None and not (kind in ("home", "moveout") and start_proven):
                row["why"] = "point_%d_in_levels_zone_%.2f_%.2f" % (i, z_[0], z_[1])
                return row
        comments = ["mesh_transfer (menu b10) job %s kind %s from %.4f,%.4f z %.2f to %.4f,%.4f z %.2f; water %s "
                    "(%s, %d cells ignored)" % (k, kind, fx, fy, sz, tx, ty, gz, os.path.basename(self.water_src),
                                                self.water_rule, self.water_ignored),
                    "grid: %s; closures: %s; warn: %s" % (self.grid_name, ",".join(notes) or "-", row["warn"]),
                    "the menu walks it with hand_1126/h.sh route only when the character stands within 2 yd of the "
                    "first point"]
        summ, pts, pinfo = self.pace.write_route_paced(proxy, S, out, comments, mode="new", npc_route=False)
        fix_ends(out, (fx, fy), (tx, ty))
        row.update(ok="1", why="-", points=str(len(pts)), run_yd="%.1f" % pinfo["run_yd"],
                   walk_yd="%.1f" % pinfo["walk_yd"], route=os.path.abspath(out).replace("\\", "/"))
        return self.gate(row, k, fx, fy, tx, ty, out, ex)

    def gate(self, row, k, fx, fy, tx, ty, out, ex):
        """(rule1_planners2) the safety gate on a written route (forward, as the menu walks it); re-plan with the
        failing places closed, at most plangate.TRIES times; still failing: ok=0 why=gate_<why> (PLAN_GATE=on)."""
        pg = self.plangate
        if pg.mode() == "off":
            row["gate"] = "off"
            return row
        t = int(ex.get("_gate_try", 0))
        g = pg.check([(out, False)])
        if g.state == "fail" and g.blocks and t < pg.TRIES:
            ex2 = dict(ex)
            ex2["_gate_blocks"] = list(ex.get("_gate_blocks") or []) + pg.learned_blocks(g, t)
            ex2["_gate_try"] = t + 1
            row2 = self.plan(k, fx, fy, tx, ty, out, ex2)
            if row2.get("gate"):
                return row2
            # the re-plan was refused before it wrote a route (its discs closed the way): out is still this route
        at = "" if g.at is None else "@%.4f,%.4f" % g.at
        row["gate"] = ("%s/%d" % (g.state, t)) + ((":" + word(g.why) + at) if not g.ok else "")
        if g.refuse():
            row.update(ok="0", why="gate_%s%s" % (word(g.why), ("_at_%.4f_%.4f" % g.at) if g.at else ""))
        return row


def main(argv=None):
    ap = argparse.ArgumentParser(description="3D map routes between the start points of a --hand-round --fast")
    ap.add_argument("--code")
    ap.add_argument("--grid")
    ap.add_argument("--wowhelper")
    ap.add_argument("--jobs")
    ap.add_argument("--out")
    ap.add_argument("--routes")
    ap.add_argument("--navdir", help="data/nav/1453 folder (default <wowhelper>/data/nav/1453)")
    ap.add_argument("--water-src", help="(b10) water cells, columns x y (default <navdir>/mmwater.tsv)")
    ap.add_argument("--water-ignore", help="(b10) cells to drop from the water source, columns x y reason")
    ap.add_argument("--water-rule", default="all3", choices=("all3", "low"), help="(b10) default all3")
    ap.add_argument("--proven", help="(b10) exit_points_1453.tsv: rows of kind proven")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    for k in ("code", "grid", "wowhelper", "jobs", "out", "routes"):
        if not getattr(a, k):
            print("mesh_transfer: --%s is required" % k)
            return 9
    set_idle_priority()
    t0 = time.time()
    jobs = read_jobs(a.jobs, extra=True)
    os.makedirs(a.routes, exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(TRANSFER_COLUMNS) + "\n")
        f.flush()
        try:
            pl = Planner(a.code, a.grid, a.wowhelper, a.navdir, a.water_src, a.water_ignore, a.water_rule, a.proven)
        except Exception as e:
            f.write("#failed load %s\n" % word(repr(e))[:300])
            print("mesh_transfer: could not load the 3D map: %r" % (e,))
            return 2
        print("mesh_transfer: grid %s loaded in %.1f s; %d job(s); nogo shapes %d, learned blocks %d, water points %d "
              "(%s, rule %s, %d ignore cells), walked cells %d, levels zones %d, proven points %d" % (
                  pl.grid_name, time.time() - t0, len(jobs), len(pl.shapes), len(pl.blocks), pl.water.n,
                  pl.water_src, pl.water_rule, pl.water_ignored, len(pl.known.cells), len(pl.levels), len(pl.proven)))
        sys.stdout.flush()
        for k, fx, fy, tx, ty, ex in jobs:
            t1 = time.time()
            out = os.path.join(a.routes, "%s_%s.txt" % (ex["kind"] if ex["kind"] in JOB_KINDS else "job", word(k)))
            try:
                row = pl.plan(k, fx, fy, tx, ty, out, ex)
            except Exception as e:
                row = dict((c, "") for c in TRANSFER_COLUMNS)
                row.update(k=k, ok="0", why="error_" + word(repr(e))[:120], from_x="%.4f" % fx, from_y="%.4f" % fy,
                           to_x="%.4f" % tx, to_y="%.4f" % ty, warn="-")
            f.write("\t".join(str(row.get(c, "")) for c in TRANSFER_COLUMNS) + "\n")
            f.flush()
            print("mesh_transfer: job %s ok=%s why=%s len=%s (%.1f s)" % (k, row["ok"], row["why"], row["len_yd"],
                                                                          time.time() - t1))
            sys.stdout.flush()
        f.write("#done %d %.1f\n" % (len(jobs), time.time() - t0))
    print("mesh_transfer: done in %.1f s, peak memory %s MB" % (time.time() - t0, peak_mb()))
    return 0


def peak_mb():
    """Peak working set of this process in MB (Windows), or '?'."""
    try:
        class PMC(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        c = PMC()
        c.cb = ctypes.sizeof(c)
        f = ctypes.windll.kernel32.K32GetProcessMemoryInfo
        f.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        if not f(ctypes.c_void_p(-1), ctypes.byref(c), c.cb):        # -1 = this process
            return "?"
        return "%.0f" % (c.PeakWorkingSetSize / 1048576.0)
    except Exception:
        return "?"


def selftest():
    bad = []

    def check(name, cond):
        print("%s %s" % ("ok  " if cond else "FAIL", name))
        if not cond:
            bad.append(name)
    check("clusters: one floor", len(clusters([92.1, 92.4, 93.0])) == 1)
    check("clusters: bridge over a street", len(clusters([88.0, 88.3, 95.2])) == 2)
    check("clusters: steps of a stair join", len(clusters([90.0, 90.9, 91.8, 92.7])) == 1)
    w = WaterIndex([(50.0, 50.0), (60.0, 60.0)])
    check("water: 1.0 yd away is near", w.near(50.0 + 1.0 / YD_X, 50.0, 1.5))
    check("water: 2.0 yd away is not near", not w.near(50.0, 50.0 + 2.0 / YD_Y, 1.5))
    check("water: far", not w.near(55.0, 55.0, 1.5))
    import tempfile
    d = tempfile.mkdtemp(prefix="mesh_transfer_selftest_")
    try:
        p = os.path.join(d, "r.txt")
        with open(p, "w", encoding="ascii", newline="\n") as f:
            f.write("# c\nmap 1453\np 1.0000 2.0000 run\np 3.0 4.0 run\np 5.0000 6.0000 walk narrow noedge stop\n")
        fix_ends(p, (1.1, 2.2), (5.5, 6.6))
        with open(p, encoding="ascii") as f:
            t = f.read()
        check("fix_ends: first and last replaced, flags kept",
              "p 1.1000 2.2000 run\np 3.0 4.0 run\np 5.5000 6.6000 walk narrow noedge stop" in t)
        j = os.path.join(d, "j.tsv")
        with open(j, "w", encoding="utf-8", newline="\n") as f:
            f.write("k\tfrom_x\tfrom_y\tto_x\tto_y\n1\t50.1\t60.2\t51.3\t62.4\n")
        check("read_jobs", read_jobs(j) == [("1", 50.1, 60.2, 51.3, 62.4)])
        kg = KnownGround(set([(int(50.0 * YD_X) + i, int(60.0 * YD_Y)) for i in range(0, 10)]))
        xs = [50.0 + i * 0.5 / YD_X for i in range(0, 41)]
        ys = [60.0 + 0.5 / YD_Y] * 41
        check("known ground: on the walked cells", kg.near(50.0 + 3.0 / YD_X, 60.0 + 0.5 / YD_Y, 2.0))
        check("known ground: 5 yd off is not near", not kg.near(50.0 + 3.0 / YD_X, 60.0 + 5.5 / YD_Y, 2.0))
        uw = unwalked_max(xs, ys, kg, 2.0)
        check("unwalked_max: about 8 yd beyond the 10 walked cells (%.1f)" % uw, 6.5 <= uw <= 9.5)
        lo, mid = longest_off(xs, ys, kg, 2.0)
        check("longest_off: the middle of the stretch lies in it (index %d)" % mid, 28 <= mid <= 38)
        check("longest_off: all on known ground", longest_off(xs[:15], ys[:15], kg, 2.0) == (0.0, 0))
        # (b10) water distance, ignore cells, nogo rows, proven points, keep-away and levels helpers
        check("water dist: 1.0 yd", abs((w.dist(50.0 + 1.0 / YD_X, 50.0, 3.0) or 0) - 1.0) < 1e-6)
        check("water dist: none within r", w.dist(55.0, 55.0, 3.0) is None)
        wf = os.path.join(d, "w.tsv")
        with open(wf, "w", encoding="utf-8", newline="\n") as f:
            f.write("map\tx\ty\n1453\t50.0000\t50.0000\n1453\t60.0000\t60.0000\n")
        ig = os.path.join(d, "ig.tsv")
        with open(ig, "w", encoding="utf-8", newline="\n") as f:
            f.write("x\ty\treason\n60.0000\t60.0000\tpurple roof, picture walk2_2882_mm.png\n")
        wi = read_water(wf, read_cells(ig))
        check("water ignore: one cell dropped", wi.n == 1 and wi.near(50.0, 50.0, 0.1) and not wi.near(60.0, 60.0, 0.1))
        bad_ig = os.path.join(d, "bad.tsv")
        with open(bad_ig, "w", encoding="utf-8", newline="\n") as f:
            f.write("cx\tcy\tr\n48.2\t84.5\t20\n")
        check("water ignore: a file without x / y is refused", read_cells(bad_ig) is None)
        check("water ignore: a missing file is refused", read_cells(os.path.join(d, "none.tsv")) is None)
        ng = os.path.join(d, "nogo.tsv")
        with open(ng, "w", encoding="utf-8", newline="\n") as f:
            f.write("kind\tcoords\treason\nwcircle\t56.9 73.7 1.5\tw\navoid\t74.26 59.17 20\ta\n"
                    "levels\t48.80 86.70 38\tmage tower\npoly\t1 1 2 2 3 1\tp\n")
        keep, lev = read_nogo_rows(ng)
        check("nogo rows: two keep-away circles, one levels zone", len(keep) == 2 and lev == [(48.8, 86.7, 38.0)])
        check("levels: 1308's start 48.1604,84.5640 is inside", in_levels(lev, 48.1604, 84.5640) is not None)
        check("levels: the tour start 51.3464,86.8108 is outside", in_levels(lev, 51.3464, 86.8108) is None)
        check("keep-away: 3.4 yd from a 1.5 yd wcircle hits (r + 2)",
              keepaway_hit(keep, [56.9 + 3.4 / YD_X], [73.7]) is not None)
        check("keep-away: 3.6 yd does not", keepaway_hit(keep, [56.9 + 3.6 / YD_X], [73.7]) is None)
        pv = os.path.join(d, "ex.tsv")
        with open(pv, "w", encoding="utf-8", newline="\n") as f:
            f.write("kind\tzone\tx\ty\tz\tevidence\nexit\tmage\t51.3464\t86.8108\t105.8\te\n"
                    "proven\tmage\t48.1604\t84.5640\t-\te\n")
        check("proven points", read_proven(pv) == [(48.1604, 84.564)])
        j2 = os.path.join(d, "j2.tsv")
        with open(j2, "w", encoding="utf-8", newline="\n") as f:
            f.write("k\tfrom_x\tfrom_y\tto_x\tto_y\tkind\tbx\tby\tbr\n"
                    "7\t50.1\t60.2\t51.3\t62.4\thome\t50.2\t60.3\t1.0\n"
                    "8\t50.1\t60.2\t\t\tprobe\t\t\t\n")
        jj = read_jobs(j2, extra=True)
        check("read_jobs extra: home with a block, probe without a goal",
              jj[0][5] == {"kind": "home", "bx": 50.2, "by": 60.3, "br": 1.0} and jj[1][3:5] == (50.1, 60.2)
              and jj[1][5]["kind"] == "probe")
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)
    print("selftest: %d failed" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
