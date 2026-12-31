"""bugprobe_1210 - offline probes for bugs found by the 2026-12-09 code review (the account owner's request of
2026-12-10: "design at least 3 tests that show which bugs the current program still has"; results and method:
wowhelper_dev/bugprobe_1210/RESULTS.md). Test 6 (barwatch, compiles WowHelper.cs, about 40 s) is in
test_bugprobe_1210_barwatch.py. test_bug_hunt_audit.py covers part of the same ground; these are the behavioural
gaps it leaves: 7 (one-way 3D plan and the menu's walk-out), 1c / 1d / 1e (safety_latch), 2 (a confirmed start
through the stop-note wait), 3 (navgo.sh and a signal during its checks).

Unfixed bug cases remain xfail(strict=True, raises=AssertionError). Fixed cases have their markers removed.
Preconditions use need() (pytest.fail), so a broken probe is reported as a failure and is never masked as an expected
xfail. `pytest --runxfail` shows each remaining bug's own assertion.
7a (the menu's own environment) is a control case without a marker: it passes.

Strictly offline: no game, no key to the game, no live lock (navmenu with a fake process lister never touches the OS
mutexes; WOWF_DISABLE_MUTEX=1 for these tests on top), no full map; every file goes to pytest's temp folders.
Test 7 runs a renamed copy of hand_1126/meshgo.sh in a temp tree with stub h.sh / planner / libraries (it ends right
after its first planner call); test 3 runs the trap block of navgo.sh in a small script of its own (navgo.sh itself
is never run). ASCII, LF, no TAB.
"""
import collections
import ctypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import pytest

HERE = Path(__file__).resolve().parent          # wowhelper/tests
WOWHELPER = HERE.parent
ROOT = WOWHELPER.parent
if str(WOWHELPER) not in sys.path:
    sys.path.insert(0, str(WOWHELPER))

import navmenu as nm  # noqa: E402
import navmenu_test as nt  # noqa: E402  (sets NAVMENU_NO_POS_READ=1)
import safety_latch as sl  # noqa: E402
from .ownplace import settle  # noqa: E402

BASH = Path(r"C:\Program Files\Git\bin\bash.exe")
WOW_PROCS = [("WowClassic.exe", "WowClassic.exe")]
SIX_YD_X = 6.0 / sl.DEFAULT_SCALE[0]        # map units in x for 6 yd


@pytest.fixture(autouse=True)
def _no_named_mutex(monkeypatch):
    monkeypatch.setenv("WOWF_DISABLE_MUTEX", "1")   # navlock never opens a named mutex during these tests


def need(cond, msg):
    """A precondition of the probe (not the bug): fails loudly, never counts as the expected xfail."""
    if not cond:
        pytest.fail("precondition: " + msg, pytrace=False)


# ================================================================================ test 7: one-way plan, walk-out
WALK_NPC = "1009"
WALK_STAND = ("70.5000", "60.1000")
MG_PLANNER_STUB = """#!/bin/bash
# bugprobe_1210 stub planner: keeps its arguments, answers ok=0 (meshgo.sh then ends with code 2, nothing walked)
printf '%s\\n' "$*" >> "$PROBE_PLAN_ARGS"
echo "MESHPLAN npc=0 ok=0 why=probe_stub grid=- warn=- note=-"
exit 2
"""
MG_HSH_STUB = """#!/bin/bash
# bugprobe_1210 stub of hand_1126/h.sh: a hud line only, and the lines that navhome.sh takes from it
EXE=mgprobe_rec.exe
B="navchar:$HASH"
P="$B;navset:dummy:1"
case "$1" in
 hud) echo "hud result=ok map=1453 pos=70.5000,60.1000 flags1=0x20007";;
 keeptalk) echo "interact2 result=none (probe stub)";;
 *) echo "probe_stub result=none";;
esac
"""
MG_LIBS = {
    "bw_guard.sh": "bw_guard() { return 0; }\n",
    "pick_lib.sh": ("hexflags() { echo 20007; }\nflagsbad() { return 1; }\nseenface() { return 1; }\n"
                    "openedid() { echo; }\npick_talk() { return 1; }\n"),
    "standtalk_lib.sh": "st_judge_keep() { :; }\n",
}


def _meshgo_planner_args(tmp, env_from_menu):
    """Run a renamed copy of the real hand_1126/meshgo.sh (stubs for h.sh, the planner and its libraries; never the
    real planner, executor or game) with the environment the menu gave the 3D-map walk, plus the sandbox paths. Returns
    (planner argument lines, meshgo output)."""
    if os.name != "nt" or not BASH.is_file():
        pytest.skip("Git Bash not found")
    sb = Path(tmp) / "mgsandbox"
    wh = sb / "wh"
    (wh / "hand_1126").mkdir(parents=True)
    (sb / "logs" / "nav2").mkdir(parents=True)
    src = (WOWHELPER / "hand_1126" / "meshgo.sh").read_text(encoding="ascii")
    need(src.count("hand_1126/h.sh") >= 3, "meshgo.sh no longer calls hand_1126/h.sh: adapt the stub")
    # the copy is not named meshgo.sh and calls a stub not named h.sh, and neither sits in a hand_1126 folder of its
    # command line (CLAUDE.md: test copies never run under a live script name; navmenu's busy_names)
    (wh / "mgprobe_copy.sh").write_text(src.replace("hand_1126/h.sh", "hand_1126/hprobe_stub.sh"),
                                        encoding="ascii", newline="\n")
    (wh / "hand_1126" / "hprobe_stub.sh").write_text(MG_HSH_STUB, encoding="ascii", newline="\n")
    settle(wh)
    home = (wh / "navhome.sh").read_text(encoding="ascii")
    need("$(<hand_1126/h.sh)" in home, "navhome.sh no longer reads hand_1126/h.sh: adapt the stub")
    (wh / "navhome.sh").write_text(home.replace("hand_1126/h.sh", "hand_1126/hprobe_stub.sh"),
                                   encoding="ascii", newline="\n")
    (wh / "mgprobe_rec.exe").touch()            # asked for by name, never run
    for name, body in MG_LIBS.items():
        (wh / "hand_1126" / name).write_text(body, encoding="ascii", newline="\n")
    planner = sb / "probe_planner_stub.sh"
    planner.write_text(MG_PLANNER_STUB, encoding="ascii", newline="\n")
    (sb / "probe_meshnav_dummy.py").write_text("# not run\n", encoding="ascii", newline="\n")
    args_file = sb / "planner_args.txt"
    env = dict(env_from_menu)
    env.pop("MESHGO_NAMED_ENTRY", None)
    env.update({"MESHGO_HOME": nm.to_posix(str(wh)), "MESHNAV_PY": nm.to_posix(str(planner)),
                "MESHNAV": nm.to_posix(str(sb / "probe_meshnav_dummy.py")),
                "MESHGO_LOGDIR": nm.to_posix(str(sb / "logs" / "nav2")),
                "PROBE_PLAN_ARGS": nm.to_posix(str(args_file))})
    cp = subprocess.run([str(BASH), nm.to_posix(str(wh / "mgprobe_copy.sh")), WALK_NPC, "--from-here"],
                        capture_output=True, text=True, timeout=60, cwd=str(wh), env=env)
    out = cp.stdout + cp.stderr
    need("MESHGO_END code=2 why=probe_stub" in out and args_file.is_file(),
         "the meshgo copy did not reach its planner:\n" + out[-2000:])
    return args_file.read_text(encoding="ascii").splitlines(), out


@pytest.mark.parametrize("inherited_back", [
    pytest.param(False, id="menu_env_clean"),
    pytest.param(True, id="menu_env_has_MESHGO_BACK_0"),
])
def test_7_one_way_3d_plan_never_gets_a_reverse_walk_out(tmp_path, monkeypatch, inherited_back):
    """meshgo.sh plans with --one-way when MESHGO_BACK=0 (hand_1126/meshgo.sh 195; meshnav.py 871: the plan gate then
    skips the reversed direction, plangate.py 368). The menu walks a 3D-map stay out along the walked route REVERSED
    (navmenu.py _mesh_core_run 11777 writes back_kind reverse; stay_info 8221 -> stay_walk_out 8434 _route_walk).
    Correct: a one-way plan never gets that reverse walk-out (refused), unless the reversed line was gate-checked too.
    Chain, all behavioural: the env the real menu gives the owner's 3D-map start (_mesh_core_run, keep word on, the
    defaults) -> the real meshgo.sh decision on --one-way (sandboxed copy, stub planner) -> the stay the menu records
    -> the next start's plan (stay_info). menu_env_clean (control, passes): the keep start carries no MESHGO_BACK, the
    plan is two-way. menu_env_has_MESHGO_BACK_0: a MESHGO_BACK=0 left in the menu's own environment (Menu._env scrubs
    the keep / named words but not MESHGO_BACK) reaches meshgo.sh beside the keep word: one-way plan, and the menu
    still plans the walk-out."""
    if inherited_back:
        monkeypatch.setenv("MESHGO_BACK", "0")
    else:
        monkeypatch.delenv("MESHGO_BACK", raising=False)
    root, paths = nt._b7_fixture()
    try:
        nt._sw_keep_files(paths, route=False, seek=False)
        os.makedirs(paths.logs, exist_ok=True)
        wf = os.path.join(paths.logs, "mesh_%s_1210_120000_walked.txt" % WALK_NPC)
        with open(wf, "w", encoding="utf-8", newline="\n") as f:
            f.write("# npc %s: walked by meshgo.sh (probe)\nmap 1453\nscale 17.7 11.8\n"
                    "p 69.6000 59.7000 run\np 70.1000 59.9000 run\np %s %s walk stop\n" % ((WALK_NPC,) + WALK_STAND))
        seen = []

        class EnvLauncher(object):
            """The meshgo.sh start: keeps the env the menu gives it, writes the end of a keep run that reached him."""

            def start(self, cmd, stdout_path, cwd, env):
                seen.append((list(cmd), dict(env or {})))
                with open(stdout_path, "w", encoding="utf-8") as f:
                    f.write("12:01:00 walked route: %s (3 points, stand %s,%s)\n"
                            "12:01:01 MESHGO_KEEP npc=%s: his window is left open\n"
                            "MESHGO_END code=0 why=done npc=%s result=window pos=%s,%s replans=0 stand_far=-\n"
                            % ((wf.replace("\\", "/"),) + WALK_STAND + (WALK_NPC, WALK_NPC) + WALK_STAND))
                return nt.FakeProc(0, 0)

        m, buf, T = nt.make_menu(paths, ["ENTER"] * 6, live=True, launcher=EnvLauncher(), proc_lister=lambda: [])
        m._plain_on = True
        n = nt._npc_of(m, WALK_NPC)
        cmds = m.build_mesh_here_commands(n, "1210_120000")
        m._mesh_core_run(n, {"start_text": "here", "len_yd": "", "doors": "", "here": True}, cmds, None)
        need(bool(seen), "the menu started no 3D-map walk")
        env = seen[0][1]
        need(env.get(nm.KEEP_ENV) == WALK_NPC, "the owner's start carries the keep word (env %r)" % sorted(env)[:5])
        plan_args, mg_out = _meshgo_planner_args(tmp_path, env)
        need(len(plan_args) == 1, "one planner call (got %r)" % plan_args)
        one_way = "--one-way" in plan_args[0].split()
        st = m.stay_read()
        m._life = {"state": "ok", "life": "alive", "map": "1453", "x": float(WALK_STAND[0]), "y": float(WALK_STAND[1]),
                   "flags1": "0x20007"}
        plan = m.stay_info(nt._npc_of(m, 1002), "visit")
        kind = (plan or {}).get("kind")
        assert not (one_way and kind == "out"), (
            "meshgo.sh planned ONE-WAY (planner args: %s; env MESHGO_BACK=%r, %s=%r), yet the menu recorded the walked "
            "route as a reverse way out (stay: way=%s back_kind=%s) and the next start plans to walk it reversed at run "
            "speed (stay_info kind=%r) with no reverse gate check" % (
                plan_args[0], env.get("MESHGO_BACK"), nm.KEEP_ENV, env.get(nm.KEEP_ENV),
                (st or {}).get("way"), (st or {}).get("back_kind"), kind))
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ============================================================================ test 1: safety_latch (short cases)
class _FailingSnapshot(object):
    """kernel32.CreateToolhelp32Snapshot that fails (returns INVALID_HANDLE_VALUE)."""
    restype = None
    argtypes = None

    def __call__(self, *a):
        return ctypes.c_void_p(-1).value


class _Kernel32FailSnap(object):
    def __init__(self, real):
        self._real = real
        self.CreateToolhelp32Snapshot = _FailingSnapshot()

    def __getattr__(self, name):
        return getattr(self._real, name)


class _WindllFailSnap(object):
    def __init__(self):
        self.kernel32 = _Kernel32FailSnap(ctypes.windll.kernel32)

    def __getattr__(self, name):
        return getattr(ctypes.windll, name)


class _CtypesFailSnap(object):
    """ctypes as safety_latch sees it, with a process snapshot that fails; everything else is the real ctypes."""

    def __init__(self):
        self.windll = _WindllFailSnap()

    def __getattr__(self, name):
        return getattr(ctypes, name)


def test_1c_failed_process_snapshot_is_not_a_wow_restart(tmp_path, monkeypatch):
    """safety_latch.py 166-169: when the process snapshot fails, _enum_process_pids returns [] and pid_alive says the
    recorded WoW pid is gone, so evaluate (473-476) auto-clears the latch as 'wow_restarted'. Correct: an unknown
    process list never clears a latch (fail closed). The recorded pid is this test's own process (surely alive)."""
    if os.name != "nt":
        pytest.skip("Windows only")
    me = os.getpid()
    sl.record_hard_stop("level_unknown", "probe 1c", map_id=1453, pos=(50.0, 50.0), logs_dir=tmp_path, now=1000.0,
                        wow_pid=me, detect_wow_pid=False)
    ev0 = sl.evaluate(logs_dir=tmp_path, map_id=1453, pos=(50.0, 50.0), now=1010.0, auto_clear=False)
    need(ev0["blocked"] is True, "control (snapshot works, pid alive) blocks: %r" % ev0)
    monkeypatch.setattr(sl, "ctypes", _CtypesFailSnap())
    ev = sl.evaluate(logs_dir=tmp_path, map_id=1453, pos=(50.0, 50.0), now=1020.0, auto_clear=True)
    assert ev["blocked"] is True, "a failed process snapshot cleared the latch: auto_cleared=%r, latch file %s" % (
        ev["auto_cleared"], "kept" if (tmp_path / sl.LATCH_FILE).exists() else "DELETED")


def test_1d_later_weaker_stop_does_not_shorten_a_capture_gap_latch(tmp_path):
    """safety_latch.py 313-314: record_hard_stop overwrites the active latch with whatever comes next. A blindgap latch
    (no TTL, no pid clear, no movement clear) followed by an off_graph stop at the same place becomes a position latch
    that clears after 5 yd. Correct: a weaker stop never replaces a stricter active latch. (test_bug_hunt_audit checks
    the policy field after key_stuck -> off_graph; this checks what the owner gets: the latch still blocks after 6 yd.)"""
    sl.record_hard_stop("blindgap", "probe 1d: capture gap", map_id=1453, pos=(50.0, 50.0), logs_dir=tmp_path,
                        now=1000.0, wow_pid=None, detect_wow_pid=False)
    ev0 = sl.evaluate(logs_dir=tmp_path, map_id=1453, pos=(50.0 + SIX_YD_X, 50.0), now=1010.0, auto_clear=False)
    need(ev0["blocked"] is True, "control: the blindgap latch alone holds after 6 yd: %r" % ev0)
    sl.record_hard_stop("off_graph", "probe 1d: later stop", map_id=1453, pos=(50.0, 50.0), logs_dir=tmp_path,
                        now=1020.0, wow_pid=None, detect_wow_pid=False)
    act = sl.read_active(logs_dir=tmp_path) or {}
    ev = sl.evaluate(logs_dir=tmp_path, map_id=1453, pos=(50.0 + SIX_YD_X, 50.0), now=1030.0, auto_clear=True)
    assert ev["blocked"] is True, "the blindgap latch was replaced by %s (%s) and cleared after 6 yd (%r)" % (
        act.get("code"), act.get("policy"), ev["auto_cleared"])


def _audit_lines(folder):
    out = []
    for p in sorted(Path(folder).iterdir()):
        if p.is_file() and p.name != sl.LATCH_FILE and not p.name.startswith(".latch_"):
            out += [ln for ln in p.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    return out


def test_1e_every_latch_clear_leaves_an_audit_row(tmp_path):
    """safety_latch.py 492-494 (evaluate's auto-clear) and 387-413 (clear) delete safety_latch.json and write nothing:
    hard_stops.tsv says the stop happened but never that it was lifted, by whom or why. Correct: every clear, automatic
    or by clear(), leaves a row (hard_stops.tsv or another log file of the module) that names the clear."""
    sl.record_hard_stop("off_graph", "probe 1e boxed in", map_id=1453, pos=(50.0, 50.0), logs_dir=tmp_path,
                        now=1000.0, detect_wow_pid=False)
    before = _audit_lines(tmp_path)
    ev = sl.evaluate(logs_dir=tmp_path, map_id=1453, pos=(50.0 + SIX_YD_X, 50.0), now=1010.0, auto_clear=True)
    added_auto = list((collections.Counter(_audit_lines(tmp_path)) - collections.Counter(before)).elements())
    sl.record_hard_stop("level_unknown", "probe 1e mage tower", map_id=1453, pos=(49.1, 84.4), logs_dir=tmp_path,
                        now=2000.0, detect_wow_pid=False)
    before2 = _audit_lines(tmp_path)
    removed = sl.clear(logs_dir=tmp_path)
    added_manual = list((collections.Counter(_audit_lines(tmp_path)) - collections.Counter(before2)).elements())
    problems = []
    if ev["auto_cleared"] and not any("clear" in ln.lower() for ln in added_auto):
        problems.append("auto-clear (%s) left no audit row (new lines: %r)" % (ev["auto_cleared"], added_auto))
    if removed and not any("clear" in ln.lower() for ln in added_manual):
        problems.append("clear() removed %s and left no audit row (new lines: %r)" % (
            [os.path.basename(r) for r in removed], added_manual))
    assert not problems, "\n".join(problems)


# =========================================================== test 3: navgo.sh and a signal during its checks
@pytest.mark.parametrize("sig", ["INT", "TERM"])
def test_3_navgo_stops_on_a_signal_during_its_checks(tmp_path, sig):
    """navgo.sh 67-70: `trap _cleanup_rec_flag EXIT INT TERM` runs the cleanup and RETURNS, so bash goes on with the
    script: Ctrl+C / TERM during the checks does not stop it, the driver is started anyway. (test_bug_hunt_audit covers
    TERM during `wait $DRV`; this is the checks phase.) Correct: on INT or TERM the script exits at once with a non-zero
    code and starts nothing. Method: the block of navgo.sh from `STOPF=` up to `recgone=` (the cleanup function and the
    trap, verbatim) in a small script whose stand-in for the checks polls `sleep 0.1` (navgo polls `sleep 0.25`) for
    about 2.5 s, then marks "driver started"; the signal comes from a separate Git Bash `kill` 0.5 s into the checks.
    Never runs navgo.sh itself (it cds into the live wowhelper folder)."""
    if os.name != "nt" or not BASH.is_file():
        pytest.skip("Git Bash not found")
    src = (WOWHELPER / "navgo.sh").read_text(encoding="ascii")
    m = re.search(r"^STOPF=.*?(?=^recgone=)", src, re.M | re.S)
    need(bool(m) and "trap" in m.group(0), "navgo.sh still has its STOPF= ... trap ... recgone= block (adapt if not)")
    pidf, drv = tmp_path / "sim.pid", tmp_path / "driver_started"
    sim = tmp_path / "navgo_trap_probe.sh"      # not named navgo.sh (navmenu's busy_names)
    sim.write_text("#!/bin/bash\nOUTD=%s\necho $$ > %s\n%s"
                   "echo CHECKS_START\ni=0; while [ $i -lt 25 ]; do sleep 0.1; i=$((i+1)); done\n"
                   "echo CHECKS_DONE\ntouch %s\nexit 0\n" % (nm.to_posix(str(tmp_path)), nm.to_posix(str(pidf)),
                                                            m.group(0), nm.to_posix(str(drv))),
                   encoding="ascii", newline="\n")
    p = subprocess.Popen([str(BASH), nm.to_posix(str(sim))], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True)
    try:
        t0 = time.time()
        while not (pidf.exists() and pidf.read_text().strip()) and time.time() - t0 < 15 and p.poll() is None:
            time.sleep(0.05)
        need(pidf.exists(), "the probe script started")
        time.sleep(0.5)
        t_sig = time.time()
        subprocess.run([str(BASH), "-c", "kill -%s %s" % (sig, pidf.read_text().strip())], capture_output=True,
                       text=True, timeout=30)
        out, _ = p.communicate(timeout=30)
        dt = time.time() - t_sig
    finally:
        if p.poll() is None:
            p.kill()
    assert p.returncode != 0 and "CHECKS_DONE" not in out and not drv.exists() and dt < 1.5, (
        "SIG%s during the checks: the script went on (exit %s after %.1f s; output %r; driver started: %s)" % (
            sig, p.returncode, dt, out.strip().replace("\n", " | "), drv.exists()))


# =============================================================== test 2: a confirmed start through the note wait
@pytest.mark.parametrize("how", ["waited_past_queue_limit", "game_closed_during_wait"])
def test_2_confirmed_retry_does_not_start_late_through_the_note_wait(how):
    """navmenu.py note_ok_to_start (12767) -> _note_wait_bg -> _bg_wait(NOTE_WAIT_TEXTS) (10309): for these texts
    is_start_queue is false (10232), so the wait has no QUEUE_WAIT_MAX_S limit and no game check; with confirmed=True
    (the retry line / a capture-wait try, confirm_and_run 7100) the start follows without a fresh key (7527), and
    _live_gate's own queue checks do not run because the walk has already been collected (9041-9047).
    Path: the owner's visit ends early (its walk still builds the map in the background), it left a stop latch, the
    owner presses Enter on the retry line. Correct: after waiting longer than QUEUE_WAIT_MAX_S, or when the game has
    closed meanwhile, the start is voided and nothing is launched."""
    root, paths = nt.make_fixture()
    try:
        clk = {"t": 1700000000.0}
        game = {"open": True}
        idle = 200 if how == "waited_past_queue_limit" else 20
        L = nt.U6eLauncher(paths, [nt._u6e_visit_spec("1002", idle=idle), nt._u6e_visit_spec("1002", idle=0)])
        m, buf, T = nt.make_menu(paths, ["y", "ENTER"], live=True, launcher=L, proc_lister=lambda: list(WOW_PROCS))
        m.clock = lambda: clk["t"]
        m.game_checker = lambda: game["open"]
        step = 30.0 if how == "waited_past_queue_limit" else 1.0

        def fake_sleep(s):
            clk["t"] += step
            if how == "game_closed_during_wait" and getattr(m, "_in_note_wait", False):
                game["open"] = False        # the owner closes WoW while the confirmed start waits

        m.sleep = fake_sleep
        n = nt._npc_of(m, 1002)
        orig = m._confirm_once
        st = {"calls": 0, "t_retry": None, "bg": None}

        def confirm_once(n_, action_, confirmed=False):
            st["calls"] += 1
            r = orig(n_, action_, confirmed=confirmed)
            if st["calls"] == 1:
                # the walk ended with a HARD STOP (its latch) while its process still finishes in the background, and
                # the owner pressed Enter on the retry line (offer_retry): confirm_and_run's loop starts it again
                st["bg"] = getattr(m, "_bg_walk", None) is not None
                sl.record_hard_stop("level_unknown", "probe 2", map_id=1453, pos=(62.1, 32.2), logs_dir=paths.logs,
                                    now=clk["t"], detect_wow_pid=False)
                st["t_retry"] = clk["t"]
                m._retry_wanted = True
            return r

        m._confirm_once = confirm_once
        try:
            m.confirm_and_run(n, "visit")
        except (nm.InputEnded, nm.QuitMenu):
            pass
        need(st["bg"] is True and len(L.calls) >= 1, "the first visit still finishes in the background")
        need(st["calls"] >= 2, "the retry ran (confirmed=True)")
        waited = clk["t"] - st["t_retry"]
        if how == "waited_past_queue_limit":
            # by construction (not by the measured wait, which a fix ends early): the background walk runs on for
            # idle polls of `step` s each, far beyond the queue limit
            need(idle * step > 3 * nm.QUEUE_WAIT_MAX_S, "the background walk outlasts the queue limit")
        else:
            need(game["open"] is False, "the game was closed during the wait")
        assert len(L.calls) == 1, (
            "the confirmed retry was LAUNCHED (%s) after a stop-note wait of about %.0f s (queue limit %d s), without "
            "a fresh key: %r" % (how, waited, nm.QUEUE_WAIT_MAX_S, [c[1].rsplit("/", 1)[-1] for c in L.calls[1:]]))
    finally:
        shutil.rmtree(root, ignore_errors=True)
