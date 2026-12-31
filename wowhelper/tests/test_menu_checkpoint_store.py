"""Regression for the selected menu format, first publication and yielding a learner before commit."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navsnap


@pytest.mark.parametrize("choice,override,wanted", [(True, None, "1"), (True, "0", "0"), (False, None, "0")])
def test_manual_checkpoint_respects_same_menu_setting(tmp_path, monkeypatch, choice, override, wanted):
    settings = tmp_path / "data/npcmenu"
    settings.mkdir(parents=True)
    (settings / "menu_config.json").write_text(json.dumps({"compact_incremental_snapshot": choice}))
    monkeypatch.setattr(navsnap, "HERE", str(tmp_path))
    var = "NAVDRIVE_INCREMENTAL_SNAPSHOT"
    monkeypatch.delenv(var, raising=False)
    if override is not None:
        monkeypatch.setenv(var, override)
    calls = []
    monkeypatch.setattr(navsnap, "learn", lambda *a: calls.append(navsnap.os.environ.get(var)) or 0)
    assert navsnap.main(["learn", "--map", "1453", "--no-save"]) == 0
    assert calls == [wanted]
    assert navsnap.os.environ.get(var) == override


def test_status_identifies_unusable_incremental_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1")
    monkeypatch.setattr(navsnap.navmap, "NAVROOT", str(tmp_path))
    monkeypatch.setattr(navsnap, "current", lambda m: (str(tmp_path), {"files": {}}, None))
    monkeypatch.setattr(navsnap, "_why_stale_disk", lambda *a: None)
    monkeypatch.setattr(navsnap, "lock_holder", lambda m: None)
    assert navsnap.main(["status", "--map", "1453", "--verify"]) == 1


def test_verify_declines_legacy_format_with_builder(tmp_path, monkeypatch):
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1")
    monkeypatch.setattr(navsnap.navmap, "NAVROOT", str(tmp_path))
    (tmp_path/"builder.pkl").write_bytes(b"x")
    meta = {"format": 3, "files": {"builder.pkl": 1}}
    monkeypatch.setattr(navsnap, "current", lambda m: (str(tmp_path), meta, None))
    monkeypatch.setattr(navsnap, "_why_stale_disk", lambda *a: None)
    monkeypatch.setattr(navsnap, "lock_holder", lambda m: None)
    assert navsnap.main(["status", "--map", "1453", "--verify"]) == 1


def test_discard_owns_only_its_unpublished_generations(tmp_path, monkeypatch):
    monkeypatch.setattr(navsnap, "cache_dir", lambda m: str(tmp_path))
    new = navsnap.PREFIX + "20261211_190000_000_" + str(navsnap.os.getpid())
    other = new.rsplit("_", 1)[0] + "_0"
    names = [new, new+"x", other]
    for name in names:
        (tmp_path/name).mkdir()
    pointer = tmp_path/navsnap.POINTER
    pointer.write_text(json.dumps({"folder": new+"x"}))
    for name in (new+"x", other, "../"+new):
        navsnap._discard_unpublished(None, name, print)
    assert all((tmp_path/name).is_dir() for name in names)
    pointer.write_text("partial pointer")
    navsnap._discard_unpublished(None, new, print)
    assert (tmp_path/new).is_dir()
    pointer.write_text(json.dumps({"folder": new+"x"}))
    navsnap._discard_unpublished(None, new, print)
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_dir()) == sorted([new+"x", other])


@pytest.mark.parametrize("free", [None, float("nan"), float("inf"), 7.9])
def test_uncertain_or_low_memory_blocks_checkpoint_write(monkeypatch, free):
    monkeypatch.setattr(navsnap, "_free_gb", lambda: free)
    assert not navsnap._room_to_save(8, print, "incremental snapshot write")
