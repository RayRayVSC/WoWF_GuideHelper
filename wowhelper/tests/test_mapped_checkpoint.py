"""Exercise the driver's terminal checkpoint with real mapped, attached and full graph products."""
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navsnap
import navmap
import navdrive


@pytest.mark.parametrize("command,source,expected_writes", [
    ("campaign", "mapped", 0), ("visit", "mapped", 0),
    ("campaign", "attached", 0), ("campaign", "ordinary", 1)])
def test_end_of_command_checkpoint(tmp_path, monkeypatch, command, source, expected_writes):
    monkeypatch.setattr(navmap, "NAVROOT", str(tmp_path))
    monkeypatch.setattr(navsnap, "rivals", lambda *args, **kwargs: [])
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1")
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    log = []
    def fresh():
        return navmap.NavMap(9952, scale=(2.,2.))
    first = fresh()
    first.build_cache_autosave = False
    for y in (50,65):
        first.log_walked("exec:lane%d" % y, [(i,50+i*.5,y,"0x20007") for i in range(44)])
    navdrive.Driver(first, None, log.append, {}, first.dir)
    keys, attrs = set(vars(first)), navsnap.pre_attrs(first)
    first.build()
    first.save_build_cache()
    cache = Path(first.cache_path())
    initial = cache.read_bytes()
    navsnap.write_snapshot(first, keys, attrs, navsnap.cache_stat(first), say=log.append)
    if source != "attached":
        first.log_water([(60,50,2.5)], "swim", "incoming order")
    if source == "ordinary":
        (Path(first.dir)/"fixture_setting.json").write_text("{}")
    m = fresh()
    navsnap.enable(m, log.append, m.dir)
    assert m._snap["autosave0"]
    ex = SimpleNamespace(kind="fixture", clock=time.monotonic)
    monkeypatch.setattr(navdrive, "make_context", lambda *args, **kw: (m, ex, log.append, {}, m.dir, None))
    def plan(driver, *args, **kw):
        driver.m.ensure()
        assert bool(driver.m._snap.get("incremental")) == (source == "mapped"), log
        assert navsnap.attached(driver.m) == (source == "attached")
        assert driver.m.plan((52,50),(69,50), explore=False).ok == (source == "attached")
        assert driver.m.plan((52,65),(69,65), explore=False).ok
        return {}
    monkeypatch.setattr(navdrive.Driver, "campaign", plan)
    writes = []
    original = navmap.NavMap.save_build_cache
    def save(nav):
        writes.append(nav.mapid)
        return original(nav)
    monkeypatch.setattr(navmap.NavMap, "save_build_cache", save)
    args = ["campaign","--ids","1285,1286"] if command == "campaign" else ["visit","1285"]
    assert navdrive.main(["--dry-run", *args]) == 0
    assert len(writes) == expected_writes, (writes, log[-8:])
    assert (cache.read_bytes() != initial) == bool(expected_writes)
    assert not any("cache not written" in line for line in log)
    next_order = fresh()
    next_order.build_cache_autosave = False
    navdrive.Driver(next_order, None, log.append, {}, next_order.dir)
    next_order.build()
    assert next_order.plan((52,50),(69,50), explore=False).ok == (source == "attached")
    assert next_order.plan((52,65),(69,65), explore=False).ok
