"""Offline replay of the 5484 arrival and its two stand adjustments."""
from .test_round7_fixes import _make_stub_driver


def test_keep_short_adjustments_until_summary():
    drv = _make_stub_driver()
    budget = {"legs": 1}
    drv._in_visit = True
    drv._visit_talk_hold = budget
    drv._defer_rec = {"leg": 1, "kind": "end"}
    assert drv.m.hold_build()
    for distance in (1.43, 1.8):
        drv.prepare_stand_leg(budget, distance)
        assert drv.defer_end_waits()
        assert not drv._defer_start("walk")
        drv.m.ensure()
        assert drv.m.ensure_calls == 0
    assert drv.defer_force("the end of the campaign")
    assert drv.m.ensure_calls == 1


def test_new_visit_or_distant_stand_drops_talk_hold():
    for other_visit, distance in ((True, 1.43), (False, 20)):
        drv = _make_stub_driver()
        budget = {"legs": 1}
        drv._visit_talk_hold = budget
        drv._in_visit = True
        drv._defer_rec = {"leg": 1, "kind": "visit_talk"}
        assert drv.m.hold_build()
        drv.prepare_stand_leg(dict(budget) if other_visit else budget, distance)
        assert getattr(drv, "_visit_talk_hold", None) is None
        assert drv.m.ensure_calls == 1
