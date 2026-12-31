"""Foreground cancellation at the menu's actual go/visit entry points, on a private map."""
import builtins
import contextlib
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
import weakref
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmap
import navmenu
import navsnap


@pytest.fixture
def trip(tmp_path, monkeypatch):
    root = tmp_path / "map"
    out = tmp_path / "out"
    flag = out / "nav_stop.flag"
    seed = navmap.NavMap(9952, str(root), (2., 2.))
    seed.log_walked("first", [(i, 50 + i / 4, 50, "0x20007") for i in range(70)])
    seed.build()
    seed.save_build_cache()
    m = navmap.NavMap(9952, str(root), (2., 2.))
    logs, sent, jobs = [], [], []
    cfg = {"exe": "no-such-executor", "outdir": str(out)}
    ex = navdrive.LiveExecutor(cfg, logs.append, mapid=9952)
    ex.blind_here = str(tmp_path)
    monkeypatch.setattr(ex, "_run_once", lambda cmd, *_: sent.append(cmd[-1]) or "")
    monkeypatch.setattr(navsnap, "spawn_learner", lambda *_: jobs.append(1) or 123)
    monkeypatch.setattr(navsnap, "rivals", lambda *_: [])
    navsnap.enable(m, logs.append, str(out), cfg, stopped=navdrive.Stopped)
    monkeypatch.setattr(navdrive, "make_context", lambda *_, **kw: (m, ex, logs.append, cfg, str(root), None))
    monkeypatch.setattr(navdrive.navlock, "DRIVER_MUTEX", "Local\\WoWF_TEST_" + uuid.uuid4().hex)
    monkeypatch.setenv(navdrive.safety_latch.ENV_LATCH_DIR, str(tmp_path / "latch"))
    monkeypatch.setenv("NAVDRIVE_MENU_HANDOFF", "1")
    monkeypatch.delenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", raising=False)
    monkeypatch.setattr(navdrive.Driver, "refresh_pos", lambda drv, why: setattr(drv, "pos", (50., 50., 0.)))
    monkeypatch.setattr(navdrive.Driver, "check_start_inside", lambda *a: None)
    monkeypatch.setattr(navdrive.Driver, "lower_own_priority", lambda *a: None)
    monkeypatch.setattr(navdrive.Driver, "restore_run", lambda *a: None)
    return m, ex, flag, logs, sent, jobs


def launch(cmd, trip, monkeypatch, phase):
    m, ex, flag, logs, sent, jobs = trip

    def walk(*args, **kwargs):
        m.ensure()
        if phase == "predispatch":
            flag.touch()
        ex._run(["walk2:fixture"], 1)
        return ("arrived", "fixture") if cmd == "go" else {}

    monkeypatch.setattr(navdrive.Driver, "go_to" if cmd == "go" else "_campaign", walk)
    return navdrive.main(["go", "51", "50"] if cmd == "go" else ["visit", "2879"])


@pytest.mark.parametrize("cmd,phase", [("visit", "compute"), ("go", "cache")])
def test_real_build_interrupts_before_the_slow_phase_finishes(trip, monkeypatch, cmd, phase):
    m, ex, flag, logs, sent, jobs = trip
    path = Path(m.cache_path())
    cache = path.read_bytes()
    previous = signal.getsignal(signal.SIGINT)
    entered = threading.Event()
    observed = []
    finished = []

    def slow_phase():
        entered.set()
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            time.sleep(.01)
        finished.append(phase)

    if phase == "compute":
        original = m._build_graph

        def graph(info):
            slow_phase()
            original(info)

        monkeypatch.setattr(m, "_build_graph", graph)
    else:
        # Slow only the first actual read of the cache; pickle and its malformed-cache
        # fallback run unmodified. All other descriptors go through builtins.open.
        class SlowReader:
            def __init__(self, f):
                self.f = f

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.f.close()

            def __getattr__(self, name):
                return getattr(self.f, name)

            def read(self, size=-1):
                if not entered.is_set():
                    slow_phase()
                return self.f.read(size)

        def slow_open(name, mode="r", *args, **kwargs):
            f = builtins.open(name, mode, *args, **kwargs)
            return SlowReader(f) if Path(name) == path and mode == "rb" else f

        monkeypatch.setattr(navmap, "open", slow_open, raising=False)

    def stop():
        if entered.wait(5):
            observed.append(time.monotonic())
            flag.touch()

    writer = threading.Thread(target=stop)
    writer.start()
    try:
        rc = launch(cmd, trip, monkeypatch, phase)
    finally:
        writer.join(6)
    assert observed
    delay = time.monotonic() - observed[0]
    print("menu-stop %s/%s flag-to-return=%.3f s rc=%s sends=%d jobs=%d" %
          (cmd, phase, delay, rc, len(sent), len(jobs)))
    assert rc == 130 and not sent and not jobs
    assert not finished and delay < 1.25
    assert signal.getsignal(signal.SIGINT) is previous
    assert not m.built and m._build_incomplete and not m.build_cache_autosave
    navmap._save_at_exit(weakref.ref(m))
    assert path.read_bytes() == cache
    assert navmenu.RX_STOPPED.search("\n".join(logs))


def test_stop_immediately_before_native_dispatch_and_explicit_key_up(trip, monkeypatch):
    m, ex, flag, logs, sent, jobs = trip
    assert launch("go", trip, monkeypatch, "predispatch") == 130
    assert not sent and not jobs
    flag.unlink()
    with pytest.raises(navdrive.Stopped):
        ex._run(["walk2:late"], 1)
    ex._run(["ku:W"], 1)
    assert sent == ["ku:W"]
    ex.prefix = ["tap:F"]
    with pytest.raises(navdrive.Stopped):
        ex._run(["ku:W"], 1)
    assert sent == ["ku:W"]


def test_precancel_does_not_start_a_read_or_schedule(trip, monkeypatch):
    m, ex, flag, logs, sent, jobs = trip
    flag.touch()
    monkeypatch.setattr(m, "load_build_cache", lambda **kw: pytest.fail("started reading"))
    assert launch("visit", trip, monkeypatch, "early") == 130
    assert not sent and not jobs


def test_cancel_during_final_freshness_check_skips_job(trip, monkeypatch):
    m, ex, flag, logs, sent, jobs = trip
    original = navsnap.current
    def stop_on_final_read(obj):
        if sent:
            flag.touch()
        return original(obj)
    monkeypatch.setattr(navsnap, "current", stop_on_final_read)
    assert launch("visit", trip, monkeypatch, "tail") == 130
    assert sent == ["walk2:fixture"] and not jobs


def test_no_stop_success_still_reads_cache_and_schedules(trip, monkeypatch):
    m, ex, flag, logs, sent, jobs = trip
    assert launch("visit", trip, monkeypatch, "pass") == 0
    assert m.build_info.get("cache_loaded")
    assert sent == ["walk2:fixture"] and jobs == [1]


def test_cancellation_while_waiting_for_another_map_holder(trip, monkeypatch):
    m, ex, flag, logs, sent, jobs = trip
    m._snap["wait_left"] = .5
    def occupied(*unused):
        flag.touch()
        return False
    monkeypatch.setattr(navsnap, "take_lock", occupied)
    monkeypatch.setattr(navsnap, "lock_holder", lambda *_: None)
    assert launch("visit", trip, monkeypatch, "busy") == 130
    assert not sent and not jobs and not m._snap.get("heavy")


def test_cancel_after_queue_lock_neither_starts_nor_updates_a_job(tmp_path, monkeypatch):
    import navsnap_jobs
    from navmenustop import MenuStop
    stop = MenuStop(str(tmp_path / "nav_stop.flag"), navdrive.Stopped)
    original = navsnap_jobs._transaction
    @contextlib.contextmanager
    def transaction(cache, check=None):
        with original(cache, check) as db:
            Path(stop.flag).touch()
            yield db
    monkeypatch.setattr(navsnap_jobs, "_transaction", transaction)
    with pytest.raises(navdrive.Stopped):
        navsnap_jobs.request(str(tmp_path), lambda token: pytest.fail("new job"), check=stop.check)
    with original(str(tmp_path)) as db:
        assert not db.execute("SELECT * FROM job").fetchall()


def test_previous_signal_handler_and_reader_error_restored(tmp_path):
    from navmenustop import MenuStop
    stop = MenuStop(str(tmp_path / "nav_stop.flag"), navdrive.Stopped)
    prior = signal.getsignal(signal.SIGINT)
    received = []
    def handler(signum, frame):
        received.append(signum)
    def reader():
        import _thread
        _thread.interrupt_main()
        raise ValueError("bad file")
    signal.signal(signal.SIGINT, handler)
    try:
        with pytest.raises(ValueError, match="bad file"):
            stop.read(reader)
        assert received == [signal.SIGINT]
        assert signal.getsignal(signal.SIGINT) is handler
    finally:
        signal.signal(signal.SIGINT, prior)


@pytest.mark.parametrize("cancel", [False, True])
def test_valid_snapshot_still_attaches_and_cancel_preserves_its_generation(trip, monkeypatch, cancel):
    import hashlib
    m, ex, flag, logs, sent, jobs = trip
    base = navmap.NavMap(m.mapid, m.dir, (m.sx, m.sy))
    navdrive.Driver(base, ex, logs.append, ex.cfg)
    keys, attrs = set(vars(base)), navsnap.pre_attrs(base)
    base.build()
    navsnap.write_snapshot(base, keys, attrs, navsnap.cache_stat(base), say=lambda _: None)
    folder = Path(navsnap.current(base)[0])
    original = navsnap.load
    def opening(*args, **kwargs):
        if cancel:
            flag.touch()
        return original(*args, **kwargs)
    monkeypatch.setattr(navsnap, "load", opening)
    def contents():
        return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in folder.iterdir() if f.is_file()}
    before = contents()
    assert launch("visit", trip, monkeypatch, "ready") == (130 if cancel else 0)
    assert bool(navsnap.attached(m)) == (not cancel)
    assert sent == ([] if cancel else ["walk2:fixture"])
    assert not jobs and contents() == before


@pytest.mark.parametrize("driver_code,message,expected,record", [
    (130, "2026-12-11 22:47:55 stopped: menu stop: order cancelled", 130, False),
    (0, "go: arrived", 0, True),
    (3, "HARD STOP (fixture)", 0, True),
])
def test_actual_launcher_tail_after_marker_was_removed(tmp_path, driver_code, message, expected, record):
    git_bash = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe"
    bash = str(git_bash) if os.name == "nt" and git_bash.is_file() else shutil.which("bash")
    assert bash, "Git Bash or Bash on PATH is required for the launcher tail test"
    source = (Path(navdrive.__file__).parent / "navgo.sh").read_text(encoding="utf-8")
    start = source.index("printf -v launch_time ")
    # Exercise the real launcher wait/recorder/tail. All paths are temporary,
    # its monitor flag belongs to the fake menu, and nohup only writes a marker.
    prefix = """NAVGO_KEEP_BWSTOP=1
t0=$(date +%s)
F=fixture LOG=order.log MAP=9952 STOPF=nav_stop.flag OUTD=. OUT=. HASH=0 STAMP=fixture HN=fixture.hn
navgo_menu_stop() { :; }
nohup() { echo fake > would-record; }
"""
    (tmp_path / "tail.sh").write_bytes((prefix + source[start:]).encode("utf-8"))
    (tmp_path / "navdrive.py").write_text("import sys\nprint(%r, flush=True)\nsys.exit(%d)\n" %
                                          (message, driver_code), encoding="utf-8")
    proc = subprocess.run([str(bash), "tail.sh"], cwd=tmp_path, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, timeout=10)
    assert "command not found" not in proc.stdout, proc.stdout
    assert proc.returncode == expected, proc.stdout
    assert "exit=%d " % driver_code in (tmp_path / "order.log").read_text()
    assert (tmp_path / "would-record").exists() == record
