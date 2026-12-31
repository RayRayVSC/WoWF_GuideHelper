"""Kill the real learner via MemWatch in private map fixtures at each snapshot rename."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest
import psutil

import navsnap
import navmap
import navdrive


def city(root):
    navmap.NAVROOT = str(root)
    m = navmap.NavMap(1453, mapdir=str(root/"1453"), scale=(2., 2.))
    m.build_cache_autosave = False
    navdrive.Driver(m, None, lambda line: None, {}, m.dir)
    return m


def seed(root):
    m = city(root)
    for lane in range(6):
        m.log_walked("exec:lane%d" % lane, [(i, 45+i*.18, 50+lane*.2, "0x20007") for i in range(100)])
    keys, attrs = set(vars(m)), navsnap.pre_attrs(m)
    m.build()
    m.save_build_cache()
    navsnap.write_snapshot(m, keys, attrs, navsnap.cache_stat(m), say=lambda line: None)
    return m


def child(root, phase, cause):
    print("watchdog source", Path(navsnap.__file__).resolve(), flush=True)
    m = city(root)
    cache = Path(navsnap.cache_dir(m))
    armed = threading.Event()
    def hold():
        print("watchdog rss", psutil.Process().memory_info().rss, flush=True)
        armed.set()
        threading.Event().wait(4)
        raise TimeoutError("MemWatch did not stop the isolated child")
    write = navsnap.write_checked_pickle
    def intercept_pickle(path, value):
        result = write(path, value)
        if phase == "partial" and Path(path).name == "small.pkl":
            hold()
        return result
    navsnap.write_checked_pickle = intercept_pickle
    original = os.replace
    def intercept(src, dst):
        a, b = Path(src), Path(dst)
        generation = a.parent == cache and a.is_dir() and a.name.endswith(".tmp") and b.name == a.name[:-4]
        pointer = b == cache/navsnap.POINTER
        if generation and phase == "tmp" or pointer and phase == "before_pointer":
            hold()
        original(src, dst)
        if generation and phase == "renamed" or pointer and phase == "after_pointer":
            hold()
    os.replace = intercept
    navsnap._free_gb = lambda: 7.9 if armed.is_set() and cause == "memory" else 64.
    navsnap.walk_in_progress = lambda: armed.is_set() and cause == "walk"
    navsnap._lower_priority = lambda: None
    original_watch = navsnap.MemWatch
    def watch(*a, **kw):
        return original_watch(*a, **kw, period=.02, walk_check=navsnap.walk_in_progress)
    navsnap.MemWatch = watch
    cfg = {"compact_learn_mem_wait_s": 0, "_rival_fn": lambda excluded: []}
    navdrive.make_context = lambda *args, **kw: (m, None, lambda s: None, cfg, m.dir, None)
    return navsnap.learn(1453, force=True, no_save=True, say=lambda line: print(line, flush=True))


def contents(cache):
    return {p.name: sum(f.stat().st_size for f in p.iterdir() if f.is_file())
            for p in cache.iterdir() if p.is_dir() and p.name.startswith(navsnap.PREFIX)}


def reap(m, root, normal, republish=False):
    start = time.perf_counter()
    if normal:
        seen = []
        with pytest.MonkeyPatch.context() as patch:
            sweep = navsnap.sweep
            def note(*a, **kw):
                seen.append(1)
                return sweep(*a, **kw)
            patch.setattr(navsnap, "sweep", note)
            patch.setattr(navsnap, "_lower_priority", lambda: None)
            patch.setattr(navsnap, "walk_in_progress", lambda: False)
            patch.setattr(navsnap, "_free_gb", lambda: 64.)
            config = {"compact_learn_mem_wait_s": 0, "_rival_fn": lambda _: []}
            patch.setattr(navdrive, "make_context", lambda *args, **kw: (
                city(root), None, lambda line: None, config, m.dir, None))
            if not republish:
                patch.setattr(navmap.NavMap, "load_build_cache", lambda *a, **kw: pytest.fail("unneeded native load"))
            assert navsnap.learn(1453, force=republish, no_save=True, say=lambda line: None) == 0
        assert seen == [1]
    else:
        assert navsnap.take_lock(m, "learner")
        try:
            navsnap.sweep(m, lambda line: None)
        finally:
            navsnap.release_lock(navsnap._lock_path(m))
    return round((time.perf_counter()-start)*1000, 3)


def departure(root):
    start = time.perf_counter()
    reader = city(root)
    reader.load_build_cache = lambda *a, **kw: pytest.fail("foreground reopened the canonical cache")
    navsnap.enable(reader, lambda line: None, reader.dir)
    reader.ensure()
    assert navsnap.attached(reader)
    assert reader.plan((47, 50), (58, 50), explore=False).ok
    return round((time.perf_counter()-start)*1000, 3)


@pytest.mark.parametrize("phase,cause,count", [("partial","memory",1), ("tmp", "memory", 1), ("renamed", "memory", 2),
                                              ("before_pointer", "walk", 2), ("after_pointer", "walk", 2)])
def test_dead_learner_keeps_the_published_map(tmp_path, monkeypatch, phase, cause, count):
    monkeypatch.setenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", "1")
    old = seed(tmp_path)
    cache = Path(navsnap.cache_dir(old))
    current = (cache/navsnap.POINTER).read_bytes()
    folder = json.loads(current)["folder"]
    committed = {folder}
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(Path(navsnap.__file__).parent),
                                                       str(Path(navmap.__file__).parent)]))
    leaked = []
    for _ in range(count):
        proc = subprocess.run([sys.executable, "-B", __file__, str(tmp_path), phase, cause],
                              cwd=tmp_path, env=env, capture_output=True, text=True, timeout=20)
        assert proc.returncode == (5 if cause == "memory" else 6), proc.stdout+proc.stderr
        assert "watchdog source " + str(Path(navsnap.__file__).resolve()) in proc.stdout
        assert ("free memory fell" if cause == "memory" else "a walk has started") in proc.stdout
        rss = int(next(s.split()[-1] for s in proc.stdout.splitlines() if s.startswith("watchdog rss ")))
        before = contents(cache)
        reader_run = subprocess.run([sys.executable, "-B", __file__, str(tmp_path), "departure", "-"],
                                    cwd=tmp_path, env=env, capture_output=True, text=True, timeout=15, check=True)
        depart_ms = float(reader_run.stdout.strip().splitlines()[-1])
        normal = phase != "renamed"
        elapsed_ms = reap(old, tmp_path, normal)
        after = contents(cache)
        raw = (cache/navsnap.POINTER).read_bytes()
        pointed = json.loads(raw)["folder"]
        if phase == "after_pointer":
            assert pointed not in committed
            committed.add(pointed)
        else:
            assert raw == current
        # A crash after commit may leave the previously published folder, legitimately open by readers.
        orphan = {k:v for k,v in after.items() if k not in committed}
        leaked.append(sum(orphan.values()))
        print(json.dumps(dict(phase=phase, cause=cause, before_bytes=sum(before.values()),
                              after_bytes=sum(after.values()), dirs_after=len(after), orphan_bytes=leaked[-1],
                              janitor="learn" if normal else "sweep", cleanup_ms=elapsed_ms,
                              departure_ms=depart_ms, rss_at_fault=rss)), flush=True)
        reader = city(tmp_path)
        snap, meta, why = navsnap.current(reader)
        assert not why and navsnap.verify_all(snap, meta) is None
        assert not list(cache.glob("*.publish"))
    assert leaked == [0]*count
    if phase == "after_pointer":
        reap(old, tmp_path, normal=True, republish=True)
        now = json.loads((cache/navsnap.POINTER).read_text())["folder"]
        assert set(contents(cache)) == {now}


def test_recovery_skips_an_active_writer_and_retries_a_sharing_violation(tmp_path, monkeypatch):
    m = city(tmp_path)
    cache = Path(navsnap.cache_dir(m))
    cache.mkdir(exist_ok=True)
    with subprocess.Popen([sys.executable, "-B", "-c", "import sys; sys.stdin.read()"],
                          stdin=subprocess.PIPE) as writer:
        name = navsnap.PREFIX+"20261211_193000_123_"+str(writer.pid)
        folder = cache/name
        folder.mkdir()
        ticket = cache/(name+".publish")
        ticket.write_text("{}")
        try:
            reap(m, tmp_path, False)
            assert folder.is_dir() and ticket.exists()
        finally:
            writer.communicate(timeout=5)
    pointer = cache/navsnap.POINTER
    pointer.write_text("broken")
    reap(m, tmp_path, False)
    assert folder.is_dir() and ticket.exists()
    pointer.write_text(json.dumps({"folder": "other"}))
    with monkeypatch.context() as guard:
        rename = os.rename
        def denied(src, dst):
            if Path(src) == folder:
                raise PermissionError("test lock")
            return rename(src, dst)
        guard.setattr(os, "rename", denied)
        reap(m, tmp_path, False)
    assert folder.is_dir() and ticket.exists()
    reap(m, tmp_path, False)
    assert not folder.exists() and not ticket.exists()


if __name__ == "__main__":
    if sys.argv[2] == "departure":
        print(departure(Path(sys.argv[1])))
    else:
        raise SystemExit(child(Path(sys.argv[1]), *sys.argv[2:]))
