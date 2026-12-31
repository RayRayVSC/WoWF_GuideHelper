# -*- coding: ascii -*-
"""Unit tests for wowhelper/walk_dedup.py (redundant walk ingest skip gate)."""
import os
import sys

_WOWHELPER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _WOWHELPER_DIR not in sys.path:
    sys.path.insert(0, _WOWHELPER_DIR)

import navdrive  # noqa: E402
import navmap  # noqa: E402
import walk_dedup  # noqa: E402


def _make_verified_map(tmp_path):
    """Build a tiny synthetic map with a verified horizontal road x=50..70, y=50 (scale 2x2 yd/pct)."""
    d = str(tmp_path / "map9950")
    os.makedirs(d, exist_ok=True)
    m = navmap.NavMap(9950, mapdir=d, scale=(2.0, 2.0))
    rows = [(1000.0 + i * 0.1, 50.0 + i * 0.5, 50.0, "0x20007") for i in range(41)]
    m.log_walked("exec:init:1", rows)
    m.log_walked("exec:init:2", [(1010.0 + i * 0.1, 70.0 - i * 0.5, 50.0, "0x20007") for i in range(41)])
    m.log_cover([(50.0 + i * 2.0, 50.0) for i in range(11)], "exec:init:1:out")
    m.build()
    m.build_cache_autosave = True
    m.save_build_cache()
    return m


def _write_csv(path, pts, facing=0.0, keys="W", flags1="0x20007"):
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys\n")
        for i, (x, y) in enumerate(pts):
            fl = flags1(i) if callable(flags1) else flags1
            fc = facing(i) if callable(facing) else facing
            f.write("%d,%.4f,%.4f,%.1f,7.0,%s,0x0,1,0.0,%s\n" % (i * 100, x, y, fc, fl, keys))
    return path


class _DummyDrv(object):
    def __init__(self, m, cfg):
        self.m = m
        self.cfg = cfg


def test_clean_repeat_leg_skips_write_and_keeps_cache_valid(tmp_path):
    m = _make_verified_map(tmp_path)
    walked_sz0 = os.path.getsize(m.path("walked.tsv"))
    cache_mtime0 = os.path.getmtime(m.cache_path())
    gen0 = m._build_gen
    csv_p = _write_csv(str(tmp_path / "leg1.csv"), [(51.0 + i * 0.4, 50.1) for i in range(35)])
    res = {"result": "arrived", "csv": csv_p, "contact": "-", "stall": "-", "mm_mode": "out"}
    drv = _DummyDrv(m, {"skip_redundant_walk_ingest": True})

    skipped, info, detail = walk_dedup.try_skip_redundant_ingest(
        drv, res, "exec:test:1", "known ground", False, False, None, False, 1000.0, True
    )
    assert skipped is True, detail
    assert info["skipped_redundant"] is True
    assert info["clean"] == 35
    assert m.built is True
    assert m._build_gen == gen0
    assert os.path.getsize(m.path("walked.tsv")) == walked_sz0
    assert os.path.isfile(m.path("last_track.json"))
    # save_build_cache_quietly must be a no-op since _build_gen == _cache_saved_gen
    m.save_build_cache_quietly()
    assert os.path.getmtime(m.cache_path()) == cache_mtime0


def test_switch_off_never_skips(tmp_path):
    m = _make_verified_map(tmp_path)
    csv_p = _write_csv(str(tmp_path / "leg_off.csv"), [(52.0 + i * 0.4, 50.0) for i in range(10)])
    res = {"result": "arrived", "csv": csv_p, "contact": "-", "stall": "-"}
    drv = _DummyDrv(m, {"skip_redundant_walk_ingest": False})
    skipped, info, why = walk_dedup.try_skip_redundant_ingest(
        drv, res, "exec:test:2", "known ground", False, False, None, False, 1000.0, True
    )
    assert skipped is False and info is None and why == "switch off"


def test_fails_open_on_slide_contact_unseen_water_offtrack_and_swim(tmp_path):
    m = _make_verified_map(tmp_path)
    drv = _DummyDrv(m, {"skip_redundant_walk_ingest": True})

    # 1. Inferred slide contact: moving east (+x) while facing north (90 deg) with W held
    csv_slide = _write_csv(str(tmp_path / "slide.csv"), [(52.0 + i * 0.3, 50.0) for i in range(10)], facing=90.0)
    ok, _, why = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_slide}, "exec:t:s", "known ground", False, False, None, False, 1000.0, True
    )
    assert not ok and "slide" in why

    # 2. Unseen minimap water cell
    csv_wat = _write_csv(str(tmp_path / "wat.csv"), [(52.0 + i * 0.3, 50.0) for i in range(10)])
    wf = str(tmp_path / "wat_water.txt")
    with open(wf, "w", encoding="ascii", newline="\n") as f:
        f.write("60.0 55.0 5.0\n")
    ok, _, why = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_wat, "waterfile": wf}, "exec:t:w", "known ground",
        False, False, None, False, 1000.0, True
    )
    assert not ok and "water" in why

    # 3. Point off known ground (y=55 is UNKNOWN, 10 yd away from y=50 road)
    csv_off = _write_csv(str(tmp_path / "off.csv"), [(52.0 + i * 0.3, 55.0) for i in range(10)])
    ok, _, why = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_off}, "exec:t:o", "known ground", False, False, None, False, 1000.0, True
    )
    assert not ok and "cell class UNKNOWN" in why

    # 4. Swim flag present
    csv_swim = _write_csv(str(tmp_path / "swim.csv"), [(52.0 + i * 0.3, 50.0) for i in range(10)],
                          flags1=lambda i: "0x20087" if i == 5 else "0x20007")
    ok, _, why = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_swim}, "exec:t:sw", "known ground", False, False, None, False, 1000.0, True
    )
    assert not ok and "hazard" in why


def test_fails_open_on_seed_only_ground(tmp_path):
    """Unverified SEED-only ground must NOT skip ingest so it gets promoted to VERIFIED."""
    d = str(tmp_path / "map9951")
    os.makedirs(d, exist_ok=True)
    m = navmap.NavMap(9951, mapdir=d, scale=(2.0, 2.0))
    # Seed line only (no exec walked.tsv)
    navmap.append_tsv(
        m.path("seed.tsv"),
        ["seg", "t", "x", "y", "src", "flags"],
        [["seed:1", "%.3f" % (1000.0 + i * 0.1), "%.4f" % (50.0 + i * 0.5), "50.0000", "demo", "0x20007"]
         for i in range(41)],
    )
    m.build()
    csv_p = _write_csv(str(tmp_path / "seed_walk.csv"), [(52.0 + i * 0.4, 50.0) for i in range(20)])
    drv = _DummyDrv(m, {"skip_redundant_walk_ingest": True})
    ok, _, why = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_p}, "exec:t:seed", "known ground", False, False, None, False, 1000.0, True
    )
    assert not ok and "verified share" in why


def test_fails_open_on_new_stepdown_and_drop_not_masked_by_stairs(tmp_path):
    m = _make_verified_map(tmp_path)
    drv = _DummyDrv(m, {"skip_redundant_walk_ingest": True})
    # Falling bit = 1 << 9 = 0x200, POS_VALID|... = 0x20007 -> 0x20207
    # 4 falling rows at 100 ms spacing = 400 ms >= DROP_MS (300 ms) => kind="drop"
    csv_sd = _write_csv(
        str(tmp_path / "sd.csv"),
        [(52.0 + i * 0.4, 50.0) for i in range(15)],
        flags1=lambda i: "0x20207" if 4 <= i <= 7 else "0x20007",
    )
    # 1. First time seeing drop: must NOT skip
    ok1, _, why1 = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_sd}, "exec:t:sd1", "known ground", False, False, None, False, 1000.0, True
    )
    assert not ok1 and "drop" in why1, why1

    # 2. Recording 'stairs' (500 ms) at the same spot must NOT mask a real 'drop'
    m.log_stepdown(53.6, 50.0, 54.8, 50.0, 500.0, 0.0, "exec:init:st", "stairs", 500.0)
    m.build()
    ok_st, _, why_st = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_sd}, "exec:t:sd_st", "known ground", False, False, None, False, 1000.0, True
    )
    assert not ok_st and "drop" in why_st, why_st

    # 3. Recording an actual 'drop' (>= 400 ms) at the same spot makes repeat traversal safe to skip
    m.log_stepdown(53.6, 50.0, 54.8, 50.0, 500.0, 0.0, "exec:init:dr", "drop", 500.0)
    m.build()
    ok2, info2, why2 = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_sd}, "exec:t:sd2", "known ground", False, False, None, False, 1000.0, True
    )
    assert ok2 is True, why2
    assert info2["stepdowns"] >= 1


def test_fails_open_on_closeup_water_over_far_only_water(tmp_path):
    m = _make_verified_map(tmp_path)
    drv = _DummyDrv(m, {"skip_redundant_walk_ingest": True})
    # Record a FAR-ONLY minimap water cell (sn=40 > MM_NEAR_YD=25)
    m.log_mmwater([(60.0, 55.0, 40.0)], "exec:init:farw")
    m.build()
    c_far = m.grid_cell(60.0, 55.0)
    assert c_far in m.water_src and c_far in m.mm_far

    csv_p = _write_csv(str(tmp_path / "w_near.csv"), [(52.0 + i * 0.4, 50.0) for i in range(15)])
    wf = str(tmp_path / "near_water.txt")
    with open(wf, "w", encoding="ascii", newline="\n") as f:
        f.write("60.0 55.0 10.0\n")

    # Close-up sighting upgrades far-only water to buffered 4-cell near water -> MUST NOT skip
    ok1, _, why1 = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_p, "waterfile": wf}, "exec:t:wn1", "known ground",
        False, False, None, False, 1000.0, True
    )
    assert not ok1 and "water" in why1, why1

    # Once the close-up sighting is already ingested, repeating the same close-up water is safe to skip
    m.log_mmwater([(60.0, 55.0, 10.0)], "exec:init:nearw")
    m.build()
    ok2, _, why2 = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_p, "waterfile": wf}, "exec:t:wn2", "known ground",
        False, False, None, False, 1000.0, True
    )
    assert ok2 is True, why2


def test_fails_open_on_leg_edges_reflex_jump_combat_and_adjacent_unknown_cell(tmp_path):
    m = _make_verified_map(tmp_path)
    drv = _DummyDrv(m, {"skip_redundant_walk_ingest": True})
    csv_ok = _write_csv(str(tmp_path / "clean_leg.csv"), [(52.0 + i * 0.4, 50.0) for i in range(15)])

    # 1. Planned leg containing reverse_unverified ('ru'), connector ('c'), seed-only ('fs'), or explore
    for bad_leg in (
        [{"x": 52.0, "y": 50.0}, {"x": 58.0, "y": 50.0, "edges": ["ru"]}],
        [{"x": 52.0, "y": 50.0}, {"x": 58.0, "y": 50.0, "edges": ["c"]}],
        [{"x": 52.0, "y": 50.0}, {"x": 58.0, "y": 50.0, "edges": ["fs"]}],
        [{"x": 52.0, "y": 50.0}, {"x": 58.0, "y": 50.0, "flags": ["explore"], "edges": ["fx"]}],
    ):
        ok, _, why = walk_dedup.try_skip_redundant_ingest(
            drv, {"result": "arrived", "csv": csv_ok}, "exec:t:leg", "known ground",
            False, False, None, False, 1000.0, True, leg=bad_leg
        )
        assert not ok and "leg has" in why, (bad_leg, why)

    # Pure verified leg ('fx') still skips cleanly
    good_leg = [{"x": 52.0, "y": 50.0}, {"x": 58.0, "y": 50.0, "edges": ["fx"]}]
    ok_g, _, why_g = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_ok}, "exec:t:legok", "known ground",
        False, False, None, False, 1000.0, True, leg=good_leg
    )
    assert ok_g is True, why_g

    # 2. Reflex jump (stall_jumps > 0) must NOT skip
    ok_rj, _, why_rj = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_ok, "stall_jumps": "1"}, "exec:t:rj", "known ground",
        False, False, None, False, 1000.0, True
    )
    assert not ok_rj and "reflex jump" in why_rj, why_rj

    # 3. Combat in summary or F1_COMBAT in CSV must NOT skip
    ok_cm, _, why_cm = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_ok, "combat_ms": "400"}, "exec:t:cm", "known ground",
        False, False, None, False, 1000.0, True
    )
    assert not ok_cm and "combat" in why_cm, why_cm

    combat_f1 = "0x%x" % (0x20007 | (1 << navmap.F1_COMBAT))
    csv_cm = _write_csv(
        str(tmp_path / "combat.csv"),
        [(52.0 + i * 0.4, 50.0) for i in range(12)],
        flags1=lambda i: combat_f1 if i == 4 else "0x20007",
    )
    ok_cf, _, why_cf = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_cm}, "exec:t:cf", "known ground",
        False, False, None, False, 1000.0, True
    )
    assert not ok_cf and "combat" in why_cf, why_cf

    # 4. Point 1.4 yd (y=50.7) beside verified road: within 1.5 yd radius, yet own cell is UNKNOWN -> MUST NOT skip
    wx, wy = m.to_yd(54.0, 50.7)
    assert m.cls.get(m.cell_of_yd(wx, wy), navmap.UNKNOWN) == navmap.UNKNOWN
    csv_adj = _write_csv(str(tmp_path / "adj.csv"), [(52.0 + i * 0.4, 50.7) for i in range(12)])
    ok_adj, _, why_adj = walk_dedup.try_skip_redundant_ingest(
        drv, {"result": "arrived", "csv": csv_adj}, "exec:t:adj", "known ground",
        False, False, None, False, 1000.0, True
    )
    assert not ok_adj and "cell class UNKNOWN" in why_adj, why_adj


def test_evaluate_jumps_skips_redundant_ok_rewrite(tmp_path):
    m = _make_verified_map(tmp_path)
    m.log_jump(55.0, 50.0, 0.0, "ok", "exec:init:j1", "jumps=1 result=arrived attempt=replay pace=run")
    m.build()
    jsz0 = os.path.getsize(m.path("jumps.tsv"))
    log = navdrive.Log(str(tmp_path / "drv.log"), echo=False)
    cfg = navdrive.default_config()
    cfg["skip_redundant_walk_ingest"] = True
    drv = navdrive.Driver(m, None, log, cfg, m.dir)
    csv_p = _write_csv(str(tmp_path / "j.csv"), [(53.0 + i * 0.5, 50.0) for i in range(15)])
    # Jump point 0.25 pct (= 0.5 yd > 0.3 yd, <= 1.2 yd) from existing ok jump
    leg = [
        {"x": 53.0, "y": 50.0, "flags": []},
        {"x": 55.25, "y": 50.0, "flags": ["jump"]},
        {"x": 58.0, "y": 50.0, "flags": []},
    ]
    drv.evaluate_jumps(leg, {"result": "arrived", "csv": csv_p, "jumps": "1"}, "test")
    assert os.path.getsize(m.path("jumps.tsv")) == jsz0
    assert m.built is True
