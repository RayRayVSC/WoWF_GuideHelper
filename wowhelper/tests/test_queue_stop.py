"""Use SQLite's real write lock at the point the menu requests a background refresh."""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import sqlite3
import sys
import threading
import time
import uuid

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap
import navsnap
import navsnap_jobs as jobs
from navmenustop import MenuStop


@contextmanager
def hold_writer(cache, monkeypatch):
    # Trace fires when this request starts its actual BEGIN IMMEDIATE. Keep
    # the other connection open until after the caller has observed its result.
    path = cache / "refresh_jobs.sqlite3"
    started = threading.Event()
    connect = sqlite3.connect
    def traced(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(lambda sql: started.set() if sql == "BEGIN IMMEDIATE" else None)
        return db
    with closing(connect(path)) as holder, monkeypatch.context() as scope:
        holder.execute("BEGIN IMMEDIATE")
        scope.setattr(sqlite3, "connect", traced)
        yield started, holder


def cancel_at_begin(started, flag, observed):
    if started.wait(5):
        flag.touch()
        observed.append(time.perf_counter())


def queue_row(cache):
    with closing(sqlite3.connect(cache / "refresh_jobs.sqlite3")) as db:
        return db.execute("SELECT * FROM job").fetchall()


def test_menu_finish_can_stop_before_the_writer_unlocks(tmp_path, monkeypatch):
    # Exercise the driver's final after_order -> spawn_learner -> request,
    # with a private map and an intercepted executor. No game or live lock.
    from test_menu_worker_stop import launch
    logs, sent = [], []
    out = tmp_path / "out"
    out.mkdir()
    flag = out / "nav_stop.flag"
    cfg = {"exe": "no-such-executor", "outdir": str(out)}
    monkeypatch.setattr(navmap, "NAVROOT", str(tmp_path))
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    monkeypatch.setenv(navdrive.safety_latch.ENV_LATCH_DIR, str(tmp_path / "latch"))
    monkeypatch.setattr(navdrive.navlock, "DRIVER_MUTEX", "Local\\WoWF_TEST_" + uuid.uuid4().hex)
    monkeypatch.setattr(navsnap, "rivals", lambda *_: [])
    monkeypatch.setattr(navsnap, "_launch_learner", lambda *args: pytest.fail("duplicate worker"))
    monkeypatch.setattr(navdrive.Driver, "refresh_pos", lambda d, why: setattr(d, "pos", (50., 50., 0.)))
    monkeypatch.setattr(navdrive.Driver, "check_start_inside", lambda *_: None)
    def order():
        m = navmap.NavMap(9952, scale=(2., 2.))
        ex = navdrive.LiveExecutor(cfg, logs.append, mapid=9952)
        ex.blind_here = str(tmp_path)
        monkeypatch.setattr(ex, "_run_once", lambda cmd, *_: sent.append(cmd[-1]) or "")
        navsnap.enable(m, logs.append, str(out), cfg, stopped=navdrive.Stopped)
        monkeypatch.setattr(navdrive, "make_context", lambda *a, **kw: (m, ex, logs.append, cfg, m.dir, None))
        return (m, ex, flag, logs, sent, [])
    first = order()
    first[0].log_walked("street", [(i, 50 + i/4, 50, "0x20007") for i in range(70)])
    cache = Path(navsnap.cache_dir(first[0]))
    assert jobs.request(cache, lambda token: os.getpid()) == os.getpid()
    previous = queue_row(cache)
    observed = []
    with hold_writer(cache, monkeypatch) as (began, holder):
        writer = threading.Thread(target=cancel_at_begin, args=(began, flag, observed))
        writer.start()
        try:
            rc = launch("visit", first, monkeypatch, "pass")
            returned = time.perf_counter()
        finally:
            writer.join(6)
        assert rc == 130 and observed and holder.in_transaction
        elapsed = returned - observed[0]
        print("stop_to_driver_return_s=%.4f" % elapsed)
        assert sent == ["walk2:fixture"]
        assert any("stopped: menu stop:" in line for line in logs)
        assert queue_row(cache) == previous
        flag.unlink()
        second = order()
        send = second[1]._run_once
        dispatched = []
        def dispatch(cmd, *args):
            assert holder.in_transaction
            result = send(cmd, *args)
            dispatched.append(time.perf_counter())
            holder.rollback()
            return result
        monkeypatch.setattr(second[1], "_run_once", dispatch)
        next_start = time.perf_counter()
        assert launch("visit", second, monkeypatch, "pass") == 0
        assert len(dispatched) == 1
        print("next_driver_to_dispatch_s=%.4f queue_still_locked_at_dispatch=yes" % (dispatched[0] - next_start))
    assert sent == ["walk2:fixture", "walk2:fixture"]
    next_row, = queue_row(cache)
    assert next_row[1] == previous[0][1] and next_row[4] == previous[0][4] + 1
    assert elapsed < 1, "driver remained inside SQLite after the order was cancelled"


def test_short_write_contention_still_coalesces(tmp_path, monkeypatch):
    jobs.request(tmp_path, lambda token: os.getpid())
    stop = MenuStop(str(tmp_path/"not-cancelled"), navdrive.Stopped)
    replies = []
    with hold_writer(tmp_path, monkeypatch) as (began, holder):
        def request():
            replies.append(jobs.request(tmp_path, lambda _: pytest.fail("duplicate worker"), check=stop.check))
        thread = threading.Thread(target=request)
        thread.start()
        try:
            assert began.wait(2)
            time.sleep(.3)
            holder.rollback()
        finally:
            thread.join(6)
    assert replies == [None] and queue_row(tmp_path)[0][4] == 2


def test_busy_without_stop_retains_the_existing_timeout(tmp_path, monkeypatch):
    jobs.request(tmp_path, lambda token: os.getpid())
    with hold_writer(tmp_path, monkeypatch):
        start = time.monotonic()
        with pytest.raises(sqlite3.OperationalError, match="database is locked"):
            jobs.request(tmp_path, lambda _: pytest.fail("duplicate worker"), check=lambda: None)
        waited = time.monotonic() - start
    print("noncancelled_busy_wait_s=%.4f" % waited)
    assert 4.7 <= waited < 7 and queue_row(tmp_path)[0][4] == 1


def test_bad_database_fails_without_busy_retries(tmp_path):
    (tmp_path/"refresh_jobs.sqlite3").write_bytes(b"invalid sqlite header" * 100)
    start = time.monotonic()
    with pytest.raises(sqlite3.DatabaseError, match="not a database"):
        jobs.request(tmp_path, lambda _: pytest.fail("launched on corrupt queue"), check=lambda: None)
    assert time.monotonic() - start < 1
