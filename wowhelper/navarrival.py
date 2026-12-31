"""Only a retained final walk of a single menu visit may wait until after talk.

Do not launch a mutable graph build that the executor would have to join at
the stand. This is a short extension of the normal visit hold, not a second
writer or a background thread. Every input row is still ingested as usual.
"""
import csv
import math
import os
from contextlib import contextmanager

import navmap
import street_continuation


def boundary(driver, route, goal):
    """Check the actual post-smoothing route and the full interaction neighbourhood."""
    m = driver.m
    snap = vars(m).get("_snap") or {}
    record = getattr(driver, "_defer_rec", None) or {}
    if (not driver.menu_handoff or m.mapid != 1453 or snap.get("street_order") != "visit"
            or not getattr(driver, "_in_visit", False) or not driver.defer_possible()
            or not driver.cfg.get("visit_talk_before_build", True) or not m.build_held()
            or getattr(driver, "_visit_talk_hold", None) is not None
            or getattr(driver, "_defer_thread", None) is not None or getattr(driver, "_pending_mmfix", None)
            or record.get("kind") != "kept" or record.get("leg") != driver.leg_no - 1
            or "walk_sig" in record or len(route) < 2 or os.environ.get("NAVMAP_FULL_BUILD") == "1"):
        return None
    if any(q.get("zone") or q.get("portal") is not None or "explore" in q.get("flags", ()) for q in route):
        return None
    try:
        observations = (snap.get("attached") or {}).get("observations")
        prior = observations[0] if observations else getattr(m, "_inputs_sig_built", None)
        if not prior:
            return None
        xy = [m.to_yd(q["x"], q["y"]) for q in route]
        target = m.to_yd(*goal[:2])
        if not all(math.isfinite(x) and math.isfinite(y) for x, y in xy + [target]):
            return None
        prefix = "exec:%s:%d" % (driver.session, record["leg"])
        segments = []
        reach = max(6., float(driver.cfg.get("kept_plan_water_yd", 6.)))
        sig = street_continuation.own_appends(m, prior, prefix, xy, reach, segments)
        if not sig or sig == prior:
            return None
        radius = max(25., float(driver.cfg.get("deferred_water_yd", 25.)))
        # Include the gap the driver may still close after reaching the final route point.
        coords = iter(segments)
        if any(navmap.seg_seg_dist(a, b, c, d, *xy[-1], *target) <= radius
               for a, b, c, d in zip(coords, coords, coords, coords)):
            return None
        return sig if m.build_held() and sig == m._input_sig() else None
    except (OSError, KeyError, ValueError, TypeError, IndexError, OverflowError, csv.Error):
        return None


@contextmanager
def during(driver, route, goal, budget):
    expected = boundary(driver, route, goal)
    if not expected:
        yield None
        return
    driver._visit_talk_hold = budget
    try:
        yield expected
    finally:
        driver._visit_talk_hold = None


def arrived(driver, expected, result):
    """A failed leg or any concurrent update must see fresh data before recovery."""
    if not expected:
        return False
    if (result.get("result") == "arrived" and driver.m.build_held()
            and driver.m._input_sig() == expected):
        driver.log("menu arrival: kept final walk; no map worker to join before stand talk")
        return True
    driver.defer_force("final approach failed or inputs changed")
    return False
