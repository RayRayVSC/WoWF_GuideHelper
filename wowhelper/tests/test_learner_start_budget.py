"""Use the recorded size of the Stormwind cache without opening it or starting an executor."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap
import navsnap


@pytest.mark.parametrize("available,should_build", [(2.8, False), (35.3, False), (39.9, False), (40.0, True)])
def test_learner_checks_room_for_build_and_reserve(tmp_path, monkeypatch, available, should_build):
    root = tmp_path / "nav"
    m = navmap.NavMap(1453, mapdir=str(root / "1453"), scale=(17.7, 11.8))
    monkeypatch.setattr(navmap, "NAVROOT", str(root))
    monkeypatch.setattr(navdrive, "make_context", lambda *a, **k: (m, None, print, {}, m.dir, None))
    monkeypatch.setattr(navdrive, "Driver", lambda *a: None)
    monkeypatch.setattr(navsnap, "cache_stat", lambda m: [3062581130, 0])
    monkeypatch.setattr(navsnap, "_free_gb", lambda: available)
    monkeypatch.setattr(navsnap, "_lower_priority", lambda: None)
    monkeypatch.setattr(navsnap, "walk_in_progress", lambda: False)
    monkeypatch.setattr(navsnap.MemWatch, "start", lambda self: self)
    class ReachedBuild(Exception):
        pass
    def probe():
        raise ReachedBuild()
    monkeypatch.setattr(m, "build", probe)
    def learn():
        return navsnap.learn(1453, cfg_over={"compact_learn_mem_wait_s": 0, "_rival_fn": lambda p: []})
    if should_build:
        with pytest.raises(ReachedBuild):
            learn()
    else:
        assert learn() == 3
    assert not (Path(m.cache_path()).parent / navsnap.LOCK).exists()


def test_stricter_configuration_and_small_maps(tmp_path, monkeypatch):
    m = navmap.NavMap(1453, mapdir=str(tmp_path), scale=(17.7, 11.8))
    monkeypatch.setattr(navsnap, "cache_stat", lambda m: [3062581130, 0])
    assert navsnap.learner_start_budget(m, 48, 8) == 48
    assert navsnap.learner_start_budget(m, 26, 12) == 44
    m.mapid = 9922
    assert navsnap.learner_start_budget(m, 26, 8) == 26
