"""Offline tests for offroute mid-walk rebuild deferral (Item #4)."""
import os
import sys

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
WOWHELPER_DIR = os.path.dirname(TESTS_DIR)
if WOWHELPER_DIR not in sys.path:
    sys.path.insert(0, WOWHELPER_DIR)

import navdrive as nd  # noqa: E402


class _StubMap:
    def __init__(self):
        self.built = False
        self._held = False
        self.stepdowns = []
        self.jumps = []
        self.ensure_calls = 0

    def to_yd(self, x, y):
        return x * 17.374999, y * 11.583333

    def hold_build(self):
        self._held = True
        return True

    def build_held(self):
        return self._held

    def release_hold(self):
        was = self._held
        self._held = False
        return was

    def ensure(self):
        self.ensure_calls += 1
        if not self._held:
            self.built = True


def _make_driver(cfg=None, water_contacts=None, news=None):
    drv = object.__new__(nd.Driver)
    drv.m = _StubMap()
    drv.cfg = dict(cfg or {})
    drv.pos = (54.2384, 53.2892, 0.0)
    drv.leg_no = 1
    drv.stats = {}
    drv._logs = []
    drv.log = drv._logs.append
    drv._defer_active = False
    drv._defer_rec = None
    drv._defer_thread = None
    drv._pending_mmfix = None
    drv._pending_hard = None
    drv.leg_news = lambda *a, **k: (list(news or ()), {})
    drv.leg_new_water_contacts = lambda *a, **k: list(water_contacts or ())
    return drv


def test_replan_wants_defaults_on_and_works_with_deferred_ingest():
    drv = _make_driver({"deferred_ingest_enabled": True})
    drv._defer_active = True
    assert drv.defer_possible() is True
    assert drv.drv48_replan_wants("offroute", False, "known ground", False) is True
    assert drv.drv48_replan_wants("toofar", False, "known ground", False) is True
    assert drv.drv48_replan_wants("arrived", False, "known ground", False) is False
    assert drv.drv48_replan_wants("stall", False, "known ground", False) is False
    drv.cfg["replan_first"] = False
    assert drv.drv48_replan_wants("offroute", False, "known ground", False) is False


def test_offroute_holds_build_when_new_water_is_far_and_sends_immediately():
    # New minimap water 180 yd back along leg 1 (near 60.0, 65.0)
    far_wx, far_wy = 60.0 * 17.374999, 65.0 * 11.583333
    drv = _make_driver(water_contacts=[("new water", (far_wx, far_wy))])
    leg1 = [{"x": 60.0, "y": 65.0}, {"x": 54.2384, "y": 53.2892}]
    held = drv.drv48_replan_hold(
        {"result": "offroute"}, {}, set(), "go 52.15,45.62", True, leg1, "known ground", False, False
    )
    assert held is True
    assert drv.m.build_held() is True
    assert drv.defer_end_waits() is True
    assert drv.stats.get("replan_first_holds") == 1

    # Replanned leg 2 runs north from 54.24,53.29 to 52.15,45.62 -- nowhere near (60.0, 65.0)
    leg2 = [{"x": 54.2384, "y": 53.2892}, {"x": 53.0, "y": 49.0}, {"x": 52.1540, "y": 45.6204}]
    assert drv.drv48_check_held_water(leg2, "go 52.15,45.62") is True
    assert drv.m.build_held() is True
    assert drv.m.ensure_calls == 0

    # After leg 2 finishes, drv48_after_walk releases the hold so arrival folds both legs
    drv.leg_no = 2
    drv.drv48_after_walk({"result": "arrived"}, "arrived", "go 52.15,45.62")
    assert drv.m.build_held() is False


def test_offroute_forces_rebuild_if_new_water_is_near_replanned_leg():
    # New minimap water right next to the replanned leg 2 (within 2 yd of 53.5, 50.0)
    near_wx, near_wy = 53.5 * 17.374999 + 1.5, 50.0 * 11.583333
    drv = _make_driver(water_contacts=[("new water", (near_wx, near_wy))])
    leg1 = [{"x": 58.0, "y": 60.0}, {"x": 54.2384, "y": 53.2892}]
    held = drv.drv48_replan_hold(
        {"result": "offroute"}, {}, set(), "go 52.15,45.62", True, leg1, "known ground", False, False
    )
    assert held is True
    leg2 = [{"x": 54.2384, "y": 53.2892}, {"x": 53.5, "y": 50.0}, {"x": 52.1540, "y": 45.6204}]
    assert drv.drv48_check_held_water(leg2, "go 52.15,45.62") is False
    assert drv.m.build_held() is False
    assert drv.m.ensure_calls == 1
    assert drv.stats.get("replan_first_water_forced") == 1


def test_offroute_refuses_hold_on_wall_contact_or_news():
    drv = _make_driver(water_contacts=[("wall contact", (900.0, 600.0))])
    leg1 = [{"x": 58.0, "y": 60.0}, {"x": 54.2384, "y": 53.2892}]
    assert drv.drv48_replan_hold(
        {"result": "offroute"}, {}, set(), "go", True, leg1, "known ground", False, False
    ) is False
    assert drv.m.build_held() is False

    drv2 = _make_driver(news=["stall_jumps=1"])
    assert drv2.drv48_replan_hold(
        {"result": "offroute"}, {}, set(), "go", True, leg1, "known ground", False, False
    ) is False
    assert drv2.m.build_held() is False
