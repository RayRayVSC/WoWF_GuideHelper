"""Preview a reviewed Ironforge route with a simulated HUD and executor."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

if __package__:
    from . import hopsmooth
else:
    import hopsmooth


MAP_ID = 1455
CATALOG = Path(__file__).resolve().parent / "data" / "npcmenu" / "launch_1455.tsv"
FIELDS = ("map_id", "npc_id", "route", "start_x", "start_y", "stand_x", "stand_y",
          "target_x", "target_y", "sha256", "status")


def read_catalog(path):
    """Return the offline-approved routes, keyed by both city and NPC."""
    routes = {}
    path = Path(path)
    if not path.exists():
        return routes
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, delimiter="\t")
        if not set(FIELDS).issubset(rows.fieldnames or ()):
            raise ValueError("invalid_catalog_header")
        for row in rows:
            if row["status"] != "offline_pass":
                continue
            key = (int(row["map_id"]), int(row["npc_id"]))
            if key[0] != MAP_ID or key[1] <= 0 or key in routes:
                raise ValueError("invalid_catalog_key")
            routes[key] = row
    return routes


def coordinate(row, prefix):
    point = tuple(float(row[prefix + suffix]) for suffix in ("_x", "_y"))
    if not all(0 <= value <= 100 for value in point):
        raise ValueError("invalid_coordinate")
    return point


def preview(catalog_path, map_id, npc_id, hud_map=MAP_ID):
    """Replay from the stored start. Requests are data and never sent to a game."""
    result = {"mode": "dry_run", "ok": False, "map_id": map_id, "npc_id": npc_id,
              "hud_map": hud_map, "requests": []}
    if map_id != MAP_ID or hud_map != map_id:
        return dict(result, reason="wrong_map")
    try:
        catalog_path = Path(catalog_path)
        row = read_catalog(catalog_path).get((map_id, npc_id))
        if not row:
            return dict(result, reason="no_approved_route")
        route_name = "routes_1455/route_%d.txt" % npc_id
        if row["route"] != route_name:
            return dict(result, reason="unexpected_route_path")
        path = (catalog_path.parent / route_name).resolve()
        if not path.is_relative_to(catalog_path.parent.resolve()):
            return dict(result, reason="unexpected_route_path")
        route = hopsmooth.parse_route(path)
        if hashlib.sha256(route.raw).hexdigest() != row["sha256"]:
            return dict(result, reason="route_changed")
        if route.map != map_id:
            return dict(result, reason="wrong_route_map")
        if not route.scale or not all(math.isfinite(n) and n > 0 for n in route.scale):
            return dict(result, reason="invalid_route_scale")
        points = [(p["x"], p["y"]) for p in route.pts]
        if not all(0 <= n <= 100 for point in points for n in point):
            return dict(result, reason="invalid_route_point")
        if (points[0], points[-1]) != (coordinate(row, "start"), coordinate(row, "stand")):
            return dict(result, reason="endpoint_mismatch")
        target = coordinate(row, "target")
    except (OSError, ValueError, KeyError, IndexError, TypeError, csv.Error) as exc:
        return dict(result, reason="invalid_route_data", detail=str(exc))
    length = sum(math.hypot((b[0] - a[0]) * route.scale[0], (b[1] - a[1]) * route.scale[1])
                 for a, b in zip(points, points[1:]))
    return dict(result, ok=True, reason="preview_complete", start=points[0], stand=points[-1],
                points=len(points), length_yd=round(length, 2),
                requests=[{"action": "walk2", "map": map_id, "route": route_name},
                          {"action": "interact2", "npc": npc_id, "target": target}])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=CATALOG)
    parser.add_argument("--map", type=int, required=True)
    parser.add_argument("--npc", type=int, required=True)
    parser.add_argument("--hud-map", type=int, default=MAP_ID)
    parser.add_argument("--dry-run", action="store_true", required=True)
    args = parser.parse_args()
    result = preview(args.catalog, args.map, args.npc, args.hud_map)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
