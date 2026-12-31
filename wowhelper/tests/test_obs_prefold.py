"""2026-12-23: with the corridor_v1 map a thread reads mmwater.tsv / void.tsv / open.tsv while the character walks its
first leg (Driver._obs_prefold_*), not the first write after it. Whole legs over a tiny map with a fake executor. What
is written must be the same bytes as without the thread, no leg may take longer than without it, and a walk that is
stopped or fails must end as without it. No game, no lock, no process."""
import os
import signal
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import corridor_map as cm  # noqa: E402
import nav_planner_v2 as planner  # noqa: E402
import navdrive as nd  # noqa: E402
import navmap  # noqa: E402

MID, YD = 9981, 12.0                                    # one map unit is 12 yd
LOGS = ("mmwater.tsv", "void.tsv", "open.tsv")          # in the order in which a record writes them
ALL = ("water", "void", "ground")                       # the executor's cell files for them
BY_THREAD, BY_RECORD = [(n, True) for n in LOGS], [(n, False) for n in LOGS]
THREAD = "navdrive-obs-prefold"
OLD, KEPT, GONE = "exec:old:1:out", "compact:1127", "compact:gone"      # sources; retract.tsv names the last one
SLACK = .2                                              # seconds that a slow machine may add in the time tests
CLOCK = .05                                             # and that a wait may seem shorter: Windows counts in steps of 16 ms


@pytest.fixture(autouse=True)
def quiet(monkeypatch, tmp_path):
    monkeypatch.setitem(cm.MAPS, MID, cm.MapSpec((YD, YD), None, None, None, None, None))
    monkeypatch.setattr(navmap, "NAVROOT", str(tmp_path))
    monkeypatch.setattr(navmap, "now_s", lambda: 5000.0)
    monkeypatch.setattr(navmap, "stamp", lambda: "2026-12-23 00:00:00")
    monkeypatch.delenv("NAVDRIVE_MENU_HANDOFF", raising=False)
    yield
    for t in threading.enumerate():
        if t.name == THREAD:
            t.join(20)
            assert not t.is_alive()


def pt(i, j):
    """The middle of the 1 yd cell i, j yards from the start of the street (50,50)."""
    return 50.0 + (i + .5) / YD, 50.0 + (j + .5) / YD


def lines(rows):
    return "".join("\t".join(str(c) for c in r) + "\n" for r in rows)


def old_rows(name):
    """A log with everything the filter looks at: an ordinary, a permanent and a retracted source, close and far water,
    vetoes, ground seen again after a veto."""
    out = []
    for src, i0 in ((OLD, 0), (KEPT, 6), (GONE, 12)):
        for i in range(i0, i0 + 6):
            xy = ["100.000", "%.4f" % pt(i, 3)[0], "%.4f" % pt(i, 3)[1]]
            if name == "void.tsv":
                out.append(xy + ["0.60", src])
            elif name == "mmwater.tsv":
                out.append(xy + ["%.1f" % (4 if i % 2 else 40), src])
            else:
                out.append(xy + ["G", "%.1f" % (2 + i % 3), "%.1f" % (3 + i), src])
                if i % 5 == 4:
                    out.append(xy + ["WVXE"[i % 4], "", "", src])
                if i % 10 == 9:
                    out.append(xy + ["G", "3.0", "9.0", src])
    return out


HEAD = {"void.tsv": "t\tx\ty\tr_yd\tsrc\n", "open.tsv": "t\tx\ty\tcls\tclear_yd\tseen_yd\tsrc\n",
        "mmwater.tsv": "t\tx\ty\tseen_yd\tsrc\n"}


def world(top, without=()):
    d = Path(top) / str(MID)
    d.mkdir(parents=True)
    walk = [["1", "%.3f" % (100 + k / 10.), "%.4f" % (50 + k * .04), "50.0000", "exec:1:1", "0x1"] for k in range(51)]
    (d / "walked.tsv").write_bytes(("seg\tt\tx\ty\tsrc\tflags\n" + lines(walk)).encode())
    (d / "seed.tsv").write_bytes(b"seg\tt\tx\ty\tsrc\tflags\n")
    (d / "nogo.tsv").write_bytes(b"kind\tcoords\treason\n")
    (d / "retract.tsv").write_bytes(("t\tsrc\treason\n1.000\t%s\ttest\n" % GONE).encode())
    for name in LOGS:
        if name not in without:
            (d / name).write_bytes((HEAD[name] + lines(old_rows(name))).encode())
    return d


class Walker(object):
    """The executor. during(self) is what happens in the seconds of the walk; cells = the cell files that it leaves."""
    kind = "sim"

    def __init__(self, top):
        self.top, self.during, self.result, self.cells, self.xs = Path(top), None, "arrived", ALL, (50.0, 52.0)
        self.walk_before_once, self.walks, self.back, self.t = None, 0, None, 100.0

    def clock(self):
        self.t += .001
        return self.t

    def route_path(self, n):
        return str(self.top / ("route_%d.txt" % n))

    def hud(self):
        return {"ok": True, "x": self.xs[0], "y": 50.0, "facing": 0.0, "flags1": "0x20007"}

    def walkmode(self, mode):
        return {"result": "ok", "state": mode}

    def walk(self, rp, max_s=60.0, shot=None, fall_ms=None):
        self.walks += 1
        csv = self.top / ("walk2_%d.csv" % self.walks)
        x0, x1 = self.xs
        with csv.open("w", newline="\n") as f:
            f.write("ms,x,y,facing,speed,flags1,flags2,idx,cross_yd,keys\n")
            for k in range(61):
                f.write("%d,%.4f,50.0000,0.0,7.0,0x20007,0x04000,1,0.0,W\n" % (k * 60, x0 + (x1 - x0) * k / 60.))
        # cells that the old, the permanent and the retracted source hold, and new ones; some of them twice
        seen = [pt(i, j) for j in (3, 4) for i in range(-2, 22)] + [pt(i, 3) for i in range(4)]
        form = {"void": "%.4f %.4f\n", "water": "%.4f %.4f 6.0\n", "ground": "%.4f %.4f 2.5 7.0\n"}
        for kind in self.cells:
            (self.top / ("walk2_%d_%s.txt" % (self.walks, kind))).write_text("".join(form[kind] % p for p in seen))
        if self.during is not None:
            self.during(self)
        self.back = time.monotonic()
        return {"result": self.result, "pos": "%.4f,50.0000" % x1, "facing": "0.0",
                "dist_yd": "%.1f" % ((x1 - x0) * YD), "flags1": "0x20007", "flags2": "0x04000", "csv": str(csv),
                "mmzoom": "5", "mmset": "out", "mm_src": "table", "mm_out": "21.30", "mm_in": "-", "mm_mode": "out",
                "walkmode": "run_verified", "line": "walk2 result=%s" % self.result}


def order(top, engine=True, **cfg):
    """A driver as main() makes it, before its first leg."""
    m = navmap.NavMap(MID, mapdir=str(Path(top) / str(MID)), scale=(YD, YD))
    m.build_cache_autosave = False
    logs = []
    settings = dict(nd.default_config(), map_engine="corridor_v1", explore_enabled=False,
                    corridor_skip_redundant_walk_ingest=False, connector_mesh3d=False)
    settings.update(cfg)
    if engine:
        planner.enable(m, log=logs.append, cfg=settings)
    d = nd.Driver(m, Walker(top), logs.append, settings)
    d.session, d.pos, d.logs = "T", (50.0, 50.0, 0.0), logs
    m.ensure()
    return d


def go(d, **walker):
    """One leg to the end of the street. Returns (status, seconds from the end of the walk to the end of the leg, does
    the thread still run at the end?)."""
    for k, x in walker.items():
        setattr(d.ex, k, x)
    d.pos = (50.0, 50.0, 0.0)
    try:
        status = d.go_to((52.0, 50.0), d.new_budget(), "test", final_walk=False)[0]
    except nd.Stopped:
        status = "stopped"
    return status, time.monotonic() - d.ex.back, thread_of(d) is not None and thread_of(d).is_alive()


def thread_of(d):
    rec = getattr(d, "_obs_prefold", None)
    return rec and rec["thread"]


def wait_for_thread(d):
    """As a walk that lasts until the thread has read everything."""
    if thread_of(d) is not None:
        thread_of(d).join(20)
        assert not thread_of(d).is_alive()


def until(test):
    t0 = time.monotonic()
    while not test():
        assert time.monotonic() - t0 < 5, "the thread does not read"
        time.sleep(.001)


def content(d):
    return {p.name: p.read_bytes() for p in sorted(Path(d.m.dir).glob("*.tsv"))}


def told(d):
    return [s for s in d.logs if s.startswith("observation logs")]


@pytest.fixture
def folds(monkeypatch):
    """Every read of a whole log for the writers: calls = [(log, by the thread?)]. row: seconds for each of its rows (18
    to 22 a log); hook(log, by the thread?) runs before its first row."""
    real, calls = navmap.NavMap._tsv_fold, []
    box = SimpleNamespace(calls=calls, row=0.0, hook=None)

    def fold(self, name, init, fn, cache=None):
        if name not in LOGS or cache is None or name in cache:
            return real(self, name, init, fn, cache)
        mine, rows = threading.current_thread().name == THREAD, []
        calls.append((name, mine))

        def step(st, r):
            if not rows and box.hook is not None:
                box.hook(name, mine)
            rows.append(1)
            if box.row:
                time.sleep(box.row)
            fn(st, r)
        return real(self, name, init, step, cache)
    monkeypatch.setattr(navmap.NavMap, "_tsv_fold", fold)
    return box


@pytest.fixture
def twice(tmp_path, folds):
    """The same order without and with the thread: (driver without, driver with). Both must have written the same bytes,
    and the thread must have ended with the walk."""
    runs = []

    def run(during=None, setup=None, legs=1, without=(), hangs=False, **walker):
        out = []
        runs.append(1)
        for on in (False, True):
            top = tmp_path / ("%s%d" % ("on" if on else "off", len(runs)))
            world(top, without)
            d = order(top, obs_prefold_enabled=on)
            if setup is not None:
                setup(d)
            del folds.calls[:]
            d.legs = [go(d, during=None if during is None else lambda ex, d_=d: during(d_), **walker)
                      for _ in range(legs)]
            d.calls = list(folds.calls)
            assert hangs or not any(alive for _s, _t, alive in d.legs)
            out.append(d)
        off, on = out
        assert [x[0] for x in off.legs] == [x[0] for x in on.legs] and thread_of(off) is None and told(off) == []
        a, b = content(off), content(on)
        assert sorted(a) == sorted(b) and [k for k in a if a[k] != b[k]] == []
        return off, on
    return run


# ---------------------------------------------------------------- the same bytes, read by the thread
def test_the_record_writes_the_same_and_reads_no_whole_log(twice):
    off, on = twice(wait_for_thread)
    assert off.legs[0][0] == "arrived" and off.calls == BY_RECORD and on.calls == BY_THREAD
    # the filter had something to do: rows were left out and rows were written, in every log
    line, same = ([s for s in d.logs if s.startswith("leg 1: observation rows written")][0] for d in (on, off))
    assert line == same
    for part in line.split("(")[1].rstrip(")").split(", "):
        wrote, offered = map(int, part.split()[1].split("/"))
        assert 0 < wrote < offered
    assert [s.split(" in ")[0] for s in told(on)] == ["observation logs read"]


def test_a_second_leg_starts_no_second_thread(twice):
    seen = []

    def during(d):
        wait_for_thread(d)
        seen.append(thread_of(d))
    off, on = twice(during, legs=2)
    assert seen[2] is seen[3] is not None and on.calls == BY_THREAD and len(told(on)) == 1


@pytest.mark.parametrize("without", [("void.tsv",), LOGS], ids=["one log missing", "no log yet"])
def test_a_log_that_does_not_exist_yet(twice, without):
    off, on = twice(wait_for_thread, without=without)
    assert [n for n, mine in on.calls if mine] == [n for n in LOGS if n not in without]
    assert all((Path(on.m.dir) / n).is_file() for n in LOGS)
    assert [s.split(" in ")[0] for s in told(on)] == ["observation logs read"]


# ---------------------------------------------------------------- when it starts
def test_when_the_thread_starts(tmp_path):
    world(tmp_path)

    def started(engine=True, change=None, **cfg):
        """The logs that the thread has read; None: no thread."""
        d = order(tmp_path, engine, **cfg)
        if change:
            change(d)
        before = set(vars(d.m).get("_obs_dedup") or ())
        d._obs_prefold_start()
        if thread_of(d) is None:
            assert d._obs_prefold_end() is None
            return None
        wait_for_thread(d)
        assert thread_of(d).daemon and d._obs_prefold["error"] is None
        return [n for n in d.m._obs_dedup if n not in before]

    def hold(d):
        d.m.built = False
        assert d.m.hold_build()
    assert started() == list(LOGS)
    assert started(obs_prefold_enabled=False) is None
    assert started(obs_dedup_enabled=False) is None
    assert started(engine=False) is None                                # the old engine: _obs_prime after its build
    assert started(engine=False, change=lambda d: d.m._obs_drop()) is None
    assert started(change=hold) is None                                 # the build worker may run beside this walk
    assert started(change=lambda d: setattr(d.ex, "dry_run", True)) is None
    assert started(change=lambda d: vars(d.m).update(_obs_dedup=dict.fromkeys(LOGS))) is None
    assert started(change=lambda d: vars(d.m).update(_obs_dedup=dict.fromkeys(LOGS[1:]))) == [LOGS[0]]
    assert nd.DEFAULT_CONFIG["obs_prefold_enabled"] is True
    assert started(change=lambda d: d.cfg.pop("obs_prefold_enabled")) == list(LOGS)


def test_the_old_engine_leaves_the_state_itself(tmp_path):
    world(tmp_path)
    d = order(tmp_path, engine=False)
    assert sorted(d.m._obs_dedup) == sorted(LOGS)                       # _obs_prime
    assert go(d)[0] == "arrived" and thread_of(d) is None and told(d) == []


def test_a_dry_run_reads_nothing(tmp_path, folds):
    world(tmp_path)
    d = order(tmp_path)
    ex = nd.LiveExecutor(d.cfg, d.logs.append, dry_run=True, dry_pos=(50.0, 50.0), mapid=MID)
    ex.outdir = str(tmp_path)
    d.ex = ex
    assert d.go_to((52.0, 50.0), d.new_budget(), "test", final_walk=False)[0] == "dryrun"
    assert folds.calls == [] and thread_of(d) is None and told(d) == []


def test_no_thread_to_be_had(twice, monkeypatch):
    real = threading.Thread.start

    def start(self):
        if self.name == THREAD:
            raise RuntimeError("can't start new thread")
        real(self)
    monkeypatch.setattr(threading.Thread, "start", start)
    off, on = twice(legs=2)
    assert on.calls == BY_RECORD and thread_of(on) is None and told(on) == []


@pytest.fixture
def street(tmp_path, monkeypatch):
    """A street of more than one leg on which navthrough joins the legs and watches the walk (or not)."""
    import navthrough
    world(tmp_path)
    d = order(tmp_path, leg_max_yd=14.0)
    d.menu_handoff, watched = True, []
    monkeypatch.setattr(navthrough, "outdoor", lambda m, leg: True)

    def monitor(driver, signature, stopped):
        watched.append(signature)
        return nd.nullcontext(threading.Event())
    monkeypatch.setattr(navthrough, "monitor", monitor)
    joined = [True]

    def try_join(driver, plan, leg, limit, budget):
        return (plan.points, 600, "signature") if joined[0] else None
    monkeypatch.setattr(navthrough, "try_join", try_join)
    return SimpleNamespace(d=d, watched=watched, joined=joined)


def test_no_thread_beside_the_street_monitor(street, folds):
    d, seen = street.d, []

    def during(ex):
        seen.append(thread_of(d))
        wait_for_thread(d)
    d.ex.during = during
    assert d.go_to((52.0, 50.0), d.new_budget(), "npc 1 test", final_walk=True)[0] == "arrived"
    assert street.watched == ["signature"] and seen == [None] and told(d) == []
    assert folds.calls == BY_RECORD                                     # as before


def test_the_thread_on_the_same_street_without_the_monitor(street, folds):
    d, seen = street.d, []
    street.joined[0] = False
    halves = [(50.0, 51.1667), (51.1667, 52.0)]

    def during(ex):
        seen.append(thread_of(d))
        wait_for_thread(d)
    d.ex.during = during
    walk = d.ex.walk

    def step(*a, **k):
        d.ex.xs = halves[d.ex.walks]
        return walk(*a, **k)
    d.ex.walk = step
    assert d.go_to((52.0, 50.0), d.new_budget(), "npc 1 test", final_walk=True)[0] == "arrived"
    assert street.watched == [] and len(seen) == 2 and seen[0] is seen[1] is not None
    assert folds.calls == BY_THREAD


def test_not_beside_the_build_worker(tmp_path, monkeypatch, folds):
    """The held map build of a kept plan runs in its own worker during the walk (Driver._defer_start): the thread takes
    the next walk."""
    world(tmp_path)
    d = order(tmp_path, deferred_ingest_enabled=True)
    built, seen, build = [], [], d.m.build
    d.m.build = lambda *a, **k: (built.append(threading.current_thread().name), build(*a, **k))[1]
    d._defer_active, d.ex = True, nd._TimedExec(d.ex, lambda *a: None, d)

    def hold(self, *a):                                                 # called right before the walk
        if not seen:
            self.m.built = False
            assert self.m.hold_build()
            self._defer_rec = {"leg": 0, "label": "test", "kind": "kept"}
    monkeypatch.setattr(nd.Driver, "_confirm_reserved_start", hold)

    def during(_ex):
        seen.append(thread_of(d))
        wait_for_thread(d)
    assert go(d, during=during, cells=())[0] == "arrived"
    assert built == ["navdrive-deferred-build"] and seen == [None] and folds.calls == []
    assert go(d, during=during, cells=ALL)[0] == "arrived"
    assert seen[1] is not None and folds.calls == BY_THREAD


# ---------------------------------------------------------------- a walk shorter than the reading (4 s live)
SHORT = [("arrived", ALL, 1), ("arrived", ALL, 3), ("arrived", ("void", "ground"), 2), ("arrived", ("water",), 2),
         ("stopped", ALL, 1), ("stopped", ALL, 3), ("stopped", ("water",), 1), ("stopped", ("ground",), 2),
         ("stopped", (), 1), ("stopped", (), 3)]


def ends_in(folds, k, drivers):
    """The walk ends while the thread reads log number k; returns the walk."""
    reached = threading.Event()

    def hook(name, mine):
        if mine and name == LOGS[k - 1] and not reached.is_set():
            reached.set()
            drivers[-1]._obs_prefold["stop"].wait(5)
    folds.hook = hook

    def during(d):
        assert thread_of(d) is None or reached.wait(5)
    return during


@pytest.mark.parametrize("result,cells,k", SHORT,
                         ids=["%s, %s, in %s" % (r, "+".join(c) or "no rows", LOGS[k - 1]) for r, c, k in SHORT])
def test_a_walk_too_short_for_all_logs(twice, folds, result, cells, k):
    """Whatever the walk or the stopped walk leaves to write: what was read stays known, the record reads the rest, and
    it takes no longer than without the thread."""
    drivers, folds.row = [], .015
    off, on = twice(ends_in(folds, k, drivers), setup=drivers.append, result=result, cells=cells)
    names = [n for n, kind in zip(LOGS, ALL) if kind in cells]
    assert off.legs[0][0] == result and off.calls == [(n, False) for n in names]
    assert on.calls == BY_THREAD[:k] + [(n, False) for n in names if n in LOGS[k - 1:]]
    won = .3 if (cells, k) == (ALL, 3) else 0.                          # two logs of 18 rows need .54 s
    assert on.legs[0][1] < off.legs[0][1] - won + (0. if won else SLACK)
    assert cells or on.legs[0][1] < SLACK
    assert told(on) == ["observation logs: the walk was too short to read " + ", ".join(LOGS[k - 1:])]


def test_the_next_walk_reads_the_rest(tmp_path, folds):
    world(tmp_path)
    d, seen = order(tmp_path), []
    walk = ends_in(folds, 2, [d])
    assert go(d, during=lambda ex: walk(d), cells=())[0] == "arrived"
    first = thread_of(d)
    assert not first.is_alive() and folds.calls == BY_THREAD[:2] and list(d.m._obs_dedup) == [LOGS[0]]

    def during(ex):
        seen.append(thread_of(d))
        wait_for_thread(d)
    assert go(d, during=during, cells=ALL)[0] == "arrived"
    assert seen[0] is not first and folds.calls == BY_THREAD[:2] + BY_THREAD[1:]
    assert told(d)[0] == "observation logs: the walk was too short to read void.tsv, open.tsv"
    assert told(d)[1].startswith("observation logs read in ") and len(told(d)) == 2


def test_a_stop_file_is_seen_with_the_thread_running(tmp_path, folds):
    from navmenustop import MenuStop
    world(tmp_path)
    folds.row = .03
    d = order(tmp_path)
    d.ex.menu_stop = MenuStop(str(tmp_path / "nav_stop.flag"), nd.Stopped)

    def during(ex):
        until(lambda: folds.calls)
        (tmp_path / "nav_stop.flag").write_bytes(b"x")
    status, late, alive = go(d, result="stopped", during=during, cells=())
    assert status == "stopped" and late < SLACK and not alive
    with pytest.raises(nd.Stopped):
        d.check_stop()
    assert folds.calls == BY_THREAD[:1]                                 # it ended inside the first log


# ---------------------------------------------------------------- the executor fails, Ctrl+C
def ctrl_c(ex=None):
    signal.raise_signal(signal.SIGINT)
    time.sleep(5)
    raise AssertionError("no KeyboardInterrupt")


ERRORS = {"hard stop": lambda: nd.HardStop("exectimeout", "test"), "stopped": lambda: nd.Stopped("test"),
          "system error": lambda: OSError(5, "test"), "ctrl+c": lambda: None}


@pytest.mark.parametrize("what", list(ERRORS))
def test_what_the_walk_raises_goes_on_unchanged(tmp_path, folds, what):
    """The same exception object, nothing chained to it, no line in the log, and the thread is gone."""
    folds.row, got = .03, []
    old = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        for on in (False, True):
            top = tmp_path / str(on)
            world(top)
            d, error = order(top, obs_prefold_enabled=on), ERRORS[what]()
            at = []

            def during(ex):
                until(lambda: not on or BY_THREAD[0] in folds.calls)
                at.append(len(d.logs))
                if error is None:
                    ctrl_c()
                raise error
            d.ex.during = during
            with pytest.raises(BaseException) as e:
                d.go_to((52.0, 50.0), d.new_budget(), "test", final_walk=False)
            assert e.value is error or error is None and type(e.value) is KeyboardInterrupt
            assert (thread_of(d) is not None) is on and not (on and thread_of(d).is_alive())
            got.append((type(e.value), e.value.args, e.value.__context__, e.value.__cause__, d.logs[at[0]:]))
    finally:
        signal.signal(signal.SIGINT, old)
    assert got[0] == got[1] and got[1][2:] == (None, None, [])


@pytest.mark.parametrize("started", [False, True], ids=["before it runs", "when it runs"])
def test_ctrl_c_in_the_start_of_the_thread(tmp_path, monkeypatch, folds, started):
    world(tmp_path)
    folds.row, d = .03, order(tmp_path)
    real = threading.Thread.start

    def start(self):
        if self.name == THREAD:
            if started:
                real(self)
            raise KeyboardInterrupt
        real(self)
    monkeypatch.setattr(threading.Thread, "start", start)
    with pytest.raises(KeyboardInterrupt):
        d.go_to((52.0, 50.0), d.new_budget(), "test", final_walk=False)
    assert d.ex.walks == 0 and not thread_of(d).is_alive() and folds.calls in ([], BY_THREAD[:1])


# ---------------------------------------------------------------- the thread hangs or fails, the files change
@pytest.mark.parametrize("where", ["in the rows", "in the checksum"])
def test_a_thread_that_hangs(twice, folds, monkeypatch, where):
    """The disk does not answer: the driver goes on after OBS_PREFOLD_JOIN_S as without the thread, and starts no second
    one. What comes too late is thrown away."""
    go_on, hangs, real = threading.Event(), threading.Event(), navmap.NavMap._prefix_crc

    def hang(name, mine):
        if mine and name == "void.tsv":
            hangs.set()
            go_on.wait(20)

    def crc(path, off):
        hang(os.path.basename(path), threading.current_thread().name == THREAD)
        return real(path, off)
    if where == "in the rows":
        folds.hook = hang
    else:
        monkeypatch.setattr(navmap.NavMap, "_prefix_crc", staticmethod(crc))
    try:
        off, on = twice(lambda d: thread_of(d) is None or hangs.wait(5), legs=2, hangs=True)
        assert on.calls == BY_THREAD[:2] + BY_RECORD[1:]
        assert [x[2] for x in on.legs] == [True, True]
        assert nd.Driver.OBS_PREFOLD_JOIN_S == .3
        assert .3 - CLOCK <= on.legs[0][1] < off.legs[0][1] + .3 + SLACK
        assert on.legs[1][1] < off.legs[1][1] + SLACK
        assert told(on) == ["observation logs: the walk was too short to read void.tsv, open.tsv"]
        known = dict(on.m._obs_dedup)
    finally:
        go_on.set()
    wait_for_thread(on)
    assert sorted(known) == sorted(LOGS) and all(on.m._obs_dedup[n] is known[n] for n in LOGS)


def test_the_thread_dies(twice, monkeypatch):
    real = navmap.NavMap._fold_void

    def fold(self, st, r):
        real(self, st, r)
        if threading.current_thread().name == THREAD and len(st) > 1:
            raise MemoryError("test")
    monkeypatch.setattr(navmap.NavMap, "_fold_void", fold)
    off, on = twice(wait_for_thread, legs=2)
    assert on.calls == BY_THREAD[:2] + BY_RECORD[1:]                    # and no second try in the second leg
    assert told(on) == ["observation logs not read during the walk (MemoryError: test): the record reads them, "
                        "as before"]


@pytest.mark.parametrize("how", ["dies", "hangs"])
def test_no_second_thread_after_one_that_failed(twice, folds, how):
    """The first leg leaves no rows, so the logs are still unknown when the second walk starts: no second thread, the
    record of the second leg reads them itself."""
    go_on, seen = threading.Event(), []

    def hook(name, mine):
        if mine and name == LOGS[1]:
            if how == "dies":
                raise MemoryError("test")
            go_on.wait(20)
    folds.hook = hook

    def during(d):
        t = thread_of(d)
        until(lambda: t is None or BY_THREAD[1] in folds.calls and (how == "hangs" or not t.is_alive()))
        seen.append(t)
        d.ex.cells = ALL                                                # for the second leg
    try:
        off, on = twice(during, setup=lambda d: setattr(d.ex, "cells", ()), legs=2, hangs=how == "hangs")
        assert seen[:2] == [None, None] and seen[2] is seen[3] is not None
        assert off.calls == BY_RECORD and on.calls == BY_THREAD[:2] + BY_RECORD[1:]
        assert [alive for _s, _t, alive in on.legs] == [how == "hangs"] * 2 and len(told(on)) == 1
        assert how == "dies" or on.legs[0][1] >= nd.Driver.OBS_PREFOLD_JOIN_S - CLOCK
    finally:
        go_on.set()


def test_a_state_is_handed_over_under_the_lock_of_the_writers(tmp_path, folds):
    world(tmp_path)
    d = order(tmp_path)
    with d.m._obs_lock():                                               # a writer is at work
        d._obs_prefold_start()
        until(lambda: folds.calls)
        time.sleep(.2)
        assert not vars(d.m).get("_obs_dedup") and thread_of(d).is_alive() and folds.calls == BY_THREAD[:1]
    wait_for_thread(d)
    assert list(d.m._obs_dedup) == list(LOGS) and d._obs_prefold["error"] is None


def rewrite(d, name):
    """Another program puts a new file in the place of the log: no shorter, but without the permanent source's cells."""
    p = Path(d.m.dir) / name
    text = HEAD[name] + lines(r for r in old_rows(name) if r[-1] != KEPT)
    while len(text) < p.stat().st_size:
        text += "9.000\t10.0000\t10.0000\t" + ("G\t1.0\t1.0" if name == "open.tsv" else "0.60") + "\texec:other:1\n"
    tmp = p.with_suffix(".new")
    tmp.write_bytes(text.encode())
    os.replace(str(tmp), str(p))


@pytest.mark.parametrize("name", LOGS)
def test_a_log_is_rewritten_after_it_was_read(twice, name):
    def during(d):
        wait_for_thread(d)
        rewrite(d, name)
    off, on = twice(during)
    assert on.calls == BY_THREAD                                        # the write itself sees that it is another file


@pytest.mark.parametrize("name", LOGS)
def test_a_log_is_rewritten_while_it_is_read(twice, monkeypatch, name):
    """The rows are taken, then the file changes, then _tsv_fold takes its guard bytes from the new file."""
    attr = {"void.tsv": "_fold_void", "open.tsv": "_fold_open", "mmwater.tsv": "_fold_mmwater"}[name]
    real, done, drivers = getattr(navmap.NavMap, attr), [], []

    def fold(self, st, r):
        if threading.current_thread().name == THREAD and not done:
            done.append(1)
            rewrite(drivers[-1], name)
        return real(self, st, r)
    monkeypatch.setattr(navmap.NavMap, attr, fold)

    def during(d):
        wait_for_thread(d)
        if thread_of(d) is None:
            rewrite(d, name)                                            # without the thread: before the record reads it
    off, on = twice(during, setup=drivers.append)
    assert done and (name, False) in on.calls
    assert told(on)[0].startswith("observation logs not read during the walk (ValueError: %s was rewritten" % name)


def test_rows_are_appended_while_and_after_it_reads(twice, folds):
    def append(d, k):
        for name in LOGS:
            row = ["7.000", "%.4f" % pt(k, 4)[0], "%.4f" % pt(k, 4)[1]]
            row += {"void.tsv": ["0.60"], "open.tsv": ["G", "2.0", "2.0"], "mmwater.tsv": ["6.0"]}[name]
            with (Path(d.m.dir) / name).open("ab") as f:
                f.write(lines([row + ["compact:new"]]).encode())
    drivers = []

    def hook(name, mine):
        if mine and name == "void.tsv":
            append(drivers[-1], 1)
    folds.hook = hook

    def during(d):
        wait_for_thread(d)
        if thread_of(d) is None:
            append(d, 1)
        append(d, 2)
    off, on = twice(during, setup=drivers.append)
    assert on.calls == BY_THREAD


# ---------------------------------------------------------------- the first write looks at the file once
PAD = "#" + "p" * 4500 + "\n"                           # longer than the 4,096 bytes at each end that navmap compares
LONG_AGO = 1766400000 * 10 ** 9                         # the logs were last written yesterday


def padded(name, other=False):
    """The log with its rows out of reach of the guard bytes. Some cells need nothing more of the walk: the permanent
    source holds them, for open ground two sources more. other: these rows lie 3 percent further east, all of the same
    length: what the walk sees in those cells is new now."""
    rows = old_rows(name)
    if name == "open.tsv":
        rows += [r[:4] + ["2.0", "3.0", "exec:old:%d" % k] for k in (2, 3) for r in rows if r[3::3] == ["G", KEPT]]
    if other:
        rows = [r if r[-1] in (OLD, GONE) else r[:1] + ["%.4f" % (float(r[1]) + 3)] + r[2:] for r in rows]
    return (HEAD[name] + PAD + lines(rows) + PAD).encode()


def pad(d):
    for name in LOGS:
        p = Path(d.m.dir) / name
        p.write_bytes(padded(name))
        os.utime(str(p), ns=(LONG_AGO, LONG_AGO))


def in_the_middle(p):
    """The reviewer's case: a row in the middle changes, the size and both ends stay."""
    old, new = p.read_bytes(), padded(p.name, other=True)
    assert old != new and len(old) == len(new) and old[:4096] == new[:4096] and old[-4096:] == new[-4096:]
    p.write_bytes(new)


@pytest.mark.parametrize("name", LOGS)
def test_a_row_in_the_middle_changes_after_the_log_was_read(twice, name):
    def during(d):
        wait_for_thread(d)
        in_the_middle(Path(d.m.dir) / name)
    off, on = twice(during, setup=pad)                                  # the same bytes as without the thread
    assert on.calls == BY_THREAD
    changed = content(on)[name]
    off, on = twice(wait_for_thread, setup=pad)
    assert len(content(on)[name]) < len(changed)                        # with the old state rows would have been lost


def another_file(p):
    """A copy takes the place of the log: the same bytes, the same time."""
    copy = p.with_suffix(".new")
    copy.write_bytes(p.read_bytes())
    os.utime(str(copy), ns=(LONG_AGO, LONG_AGO))
    os.replace(str(copy), str(p))


def append(p):
    with p.open("ab") as f:
        f.write(PAD.encode())
    os.utime(str(p), ns=(LONG_AGO, LONG_AGO))


# what happens to the log between the thread and the first write, and whether that write reads all of it again
CHANGES = {"nothing": (lambda p: None, False), "a row in the middle": (in_the_middle, True),
           "rows appended": (append, True), "the time alone": (lambda p: os.utime(str(p)), True),
           "another file": (another_file, True)}


@pytest.fixture
def counted(tmp_path, monkeypatch):
    """A driver, the logs of yesterday. read(): its thread reads them; write(k): one new row for each log; rows(): how
    many old rows of each log were folded since the last call; looks(): how often each file itself was looked at."""
    rows, looks = [], []
    for name, attr in (("void.tsv", "_fold_void"), ("open.tsv", "_fold_open"), ("mmwater.tsv", "_fold_mmwater")):
        def fold(self, st, r, real=getattr(navmap.NavMap, attr), name=name):
            if r.get("src") in (OLD, KEPT, GONE):
                rows.append(name)
            return real(self, st, r)
        monkeypatch.setattr(navmap.NavMap, attr, fold)
    now = nd._ObsReadAhead.now

    def look(path):
        looks.append(os.path.basename(path))
        return now(path)
    monkeypatch.setattr(nd._ObsReadAhead, "now", staticmethod(look))
    world(tmp_path)
    d = order(tmp_path)
    pad(d)

    def taken(log):
        out = {n: log.count(n) for n in LOGS if n in log}
        del log[:]
        return out

    def write(k):
        for name in LOGS:
            row = ["8.000", "%.4f" % pt(k, 30)[0], "%.4f" % pt(k, 30)[1]]
            row += {"void.tsv": ["0.60"], "open.tsv": ["G", "2.0", "2.0"], "mmwater.tsv": ["6.0"]}[name] + ["exec:new"]
            d.m._obs_append(name, HEAD[name].split(), [row])

    def read():
        taken(rows)
        d._obs_prefold_start()
        wait_for_thread(d)
        d._obs_prefold_end()
        assert taken(rows) == ALL_ROWS and d._obs_prefold["error"] is None
    return SimpleNamespace(d=d, read=read, write=write, rows=lambda: taken(rows), looks=lambda: taken(looks))


ALL_ROWS = {n: len(old_rows(n)) for n in LOGS}
ONCE = dict.fromkeys(LOGS, 1)


@pytest.mark.parametrize("what", list(CHANGES))
@pytest.mark.parametrize("name", LOGS)
def test_the_first_write_reads_a_changed_log_again(counted, name, what):
    change, again = CHANGES[what]
    counted.read()
    assert counted.looks() == ONCE
    change(Path(counted.d.m.dir) / name)
    counted.write(1)
    assert counted.looks() == ONCE and counted.rows() == ({name: ALL_ROWS[name]} if again else {})
    # from then on the rows that this process appends cost neither a look nor a full reading
    for k in (2, 3):
        counted.write(k)
    assert counted.looks() == counted.rows() == {}


def test_a_log_changes_while_its_checksum_is_taken(counted, monkeypatch):
    """After the last byte was checked, before the writers get the state: the file is another one than the one read."""
    real, done = navmap.NavMap._prefix_crc, []

    def crc(path, off):
        value = real(path, off)
        if os.path.basename(path) == LOGS[0] and not done:
            done.append(1)
            in_the_middle(Path(path))
        return value
    monkeypatch.setattr(navmap.NavMap, "_prefix_crc", staticmethod(crc))
    counted.read()
    counted.write(1)
    assert done and counted.rows() == {LOGS[0]: ALL_ROWS[LOGS[0]]}


def test_a_log_is_gone_when_the_first_write_comes(twice):
    def during(d):
        wait_for_thread(d)
        for name in LOGS:
            (Path(d.m.dir) / name).unlink()
    off, on = twice(during, legs=2)
    assert all(content(on)[name].startswith(HEAD[name].encode()) for name in LOGS)


def test_a_log_above_the_size_limit(twice, monkeypatch, tmp_path):
    d = world(tmp_path / "size")
    big = max(LOGS, key=lambda n: (d / n).stat().st_size)
    monkeypatch.setattr(navmap, "OBS_DEDUP_MAX_BYTES", (d / big).stat().st_size - 1)
    off, on = twice(wait_for_thread, legs=2)
    assert on.calls == [(n, True) for n in LOGS if n != big]            # and no second thread for the second leg
    assert len(told(on)) == 1 and told(on)[0].startswith("observation logs read in ")


@pytest.mark.parametrize("beside", [False, True], ids=["after the thread", "beside it"])
@pytest.mark.parametrize("write", ["look", "edge rows"])
def test_other_writers(tmp_path, folds, write, beside):
    """Looks and edge rows are written after the walk step, so after the thread. Even beside it: the same bytes as
    without it, nothing lost, nothing twice, also in the next write."""
    got = []
    for on in (False, True):
        top = tmp_path / str(on)
        world(top)
        d, at, go_on = order(top, obs_prefold_enabled=on), threading.Event(), threading.Event()

        def hook(name, mine):
            if mine and name == LOGS[1]:
                at.set()
                (go_on if beside else d._obs_prefold["stop"]).wait(20)
        folds.hook = hook
        scan = top / "mmscan_1.txt"
        scan.write_text("".join("%.4f %.4f %s 3.0\n" % (pt(i, 3) + ("GWX"[i % 3],)) for i in range(-3, 20)))
        d.m.open_seen = set(d.m.grid_cell(*pt(i, 3)) for i in range(20))

        def one(k):
            if write == "look":
                navmap.ingest_mmscan(d.m, {"file": str(scan)}, (50.5, 50.2), "look:T:1:%d" % k)
            else:
                d.m.log_open([pt(i, 3) + ("E", None, None) for i in range(6 + k)] * 2, "edge:T:1")
        d._obs_prefold_start()
        assert not on or at.wait(5)
        if beside:
            one(1)
            go_on.set()
            wait_for_thread(d)
        else:
            d._obs_prefold_end()
            one(1)
        one(2)
        got.append(content(d))
        assert folds.calls.count(("open.tsv", False)) == 1              # no write read it twice
        assert (thread_of(d) is not None) is on
        del folds.calls[:]
    assert got[0] == got[1]
