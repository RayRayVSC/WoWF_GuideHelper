"""Connect reviewed map-1455 route endpoints. NPC zero is the tram arrival stand."""
import csv
import hashlib
import heapq
import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

if __package__:
    from . import ironforge_preview
else:
    import ironforge_preview


PORTAL_STAND = 900002
PORTAL_STAND_XY = (76.9275, 51.2806)
REVIEWED = {"live_arrived", "live_arrived_rule_issues", "offline_forward", "offline_checked_reverse",
            "offline_checked_junction", "offline_checked_room"}


def read_graph(catalog_path):
    catalog_path = Path(catalog_path).resolve()
    source = catalog_path.with_name("links_1455.tsv")
    stamps = [(p.stat().st_mtime_ns, p.stat().st_size) for p in (catalog_path, source)]
    return _read_graph(catalog_path, tuple(stamps))


@lru_cache(maxsize=8)
def _read_graph(catalog_path, stamps):
    catalog = ironforge_preview.read_catalog(catalog_path)
    source = catalog_path.with_name("links_1455.tsv")
    graph = defaultdict(list)
    stands = {}
    with source.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            def endpoint(prefix):
                xyz = tuple(float(row[prefix + a]) for a in ("_x", "_y", "_z"))
                if not (all(math.isfinite(v) for v in xyz) and all(0 <= v <= 100 for v in xyz[:2])):
                    raise ValueError("invalid_endpoint")
                return xyz

            start, end = endpoint("start"), endpoint("end")
            rel = Path(row["route"])
            routes_dir = (source.parent / "routes_1455").resolve()
            path = (source.parent / rel).resolve()
            if rel.is_absolute() or ".." in rel.parts or not path.is_relative_to(routes_dir):
                raise ValueError("unexpected_route_path")
            length = float(row["length_yd"])
            checksum = row["sha256"]
            if (int(row["map_id"]) != 1455 or row["evidence"] not in REVIEWED
                    or not math.isfinite(length) or length <= 0 or
                    len(checksum) != 64 or any(c not in "0123456789abcdef" for c in checksum)):
                raise ValueError("invalid_link")
            dest = row["outbound_npc"]
            if dest:
                npc = int(dest)
                approved = catalog.get((1455, npc))
                if (not approved or approved["route"] != rel.as_posix() or approved["sha256"] != checksum or
                        start[:2] != ironforge_preview.coordinate(approved, "start") or
                        end[:2] != ironforge_preview.coordinate(approved, "stand") or
                        stands.setdefault(0, start) != start or npc in stands):
                    raise ValueError("catalog_link_mismatch")
                stands[npc] = end
            if start[:2] == PORTAL_STAND_XY and row["source"] == "travel/route_tram_to_tram_portal.txt" and row["evidence"] == "live_arrived":
                if end[:2] != (76.4140, 51.2256) or stands.setdefault(PORTAL_STAND, start) != start:
                    raise ValueError("invalid_portal_departure")
            if end[:2] == PORTAL_STAND_XY:
                continue
            graph[start].append((end, length, dict(path=str(path), sha256=checksum, start=start[:2],
                    end=end[:2], start_z=start[2], end_z=end[2], evidence=row["evidence"])))
    if set(stands).difference({PORTAL_STAND}) != {0, *(npc for _, npc in catalog)}:
        raise ValueError("incomplete_link_catalog")
    return graph, stands


def available_npcs(catalog_path):
    """NPCs with an approved departure and a checked path back to the arrival."""
    try:
        graph, stands = read_graph(catalog_path)
    except (OSError, KeyError, TypeError, IndexError, ValueError, csv.Error):
        return set()
    reverse = defaultdict(list)
    for start, links in graph.items():
        for end, _, _ in links:
            reverse[end].append(start)
    seen = {stands[0]}
    pending = [stands[0]]
    while pending:
        for prev in reverse[pending.pop()]:
            if prev not in seen:
                seen.add(prev)
                pending.append(prev)
    return {npc for npc, stand in stands.items() if npc not in (0, PORTAL_STAND) and stand in seen}


def plan(catalog_path, map_id, current_npc, target_npc):
    """Return an ordered sequence of directed walk2 legs. Includes no inferred straight connectors."""
    if map_id != 1455:
        raise ValueError("wrong_map")
    graph, stands = read_graph(catalog_path)
    if current_npc not in stands or target_npc not in stands or target_npc == PORTAL_STAND:
        raise ValueError("unknown_ironforge_stand")
    if target_npc and target_npc not in available_npcs(catalog_path):
        raise ValueError("no_checked_ironforge_return")
    start, goal = stands[current_npc], stands[target_npc]
    previous, cost = {}, {start: 0.0}
    pending = [(0.0, start)]
    while pending:
        walked, here = heapq.heappop(pending)
        if here == goal:
            legs = []
            while here != start:
                here, leg = previous[here]
                if hashlib.sha256(Path(leg["path"]).read_bytes()).hexdigest() != leg["sha256"]:
                    raise ValueError("ironforge_link_changed")
                legs.append(leg.copy())
            return legs[::-1]
        if walked != cost[here]:
            continue
        for end, length, leg in graph[here]:
            total = walked + length
            if total < cost.get(end, math.inf):
                cost[end] = total
                previous[end] = here, leg
                heapq.heappush(pending, (total, end))
    raise ValueError("no_checked_ironforge_connection")
