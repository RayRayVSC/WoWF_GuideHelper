"""Refresh a stale mapped snapshot during one menu launcher's long stationary check."""
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

APP = Path(__file__).resolve().parent
LOGS = APP.parent / "logs/nav2"
LIMIT = 7.0


def eligible(cmd, env):
    return (len(cmd) >= 5 and Path(cmd[1]).name == "navgo_wait.sh"
            and cmd[3] in ("visit", "go") and re.fullmatch(r"[A-Za-z0-9_]+\.txt", cmd[2])
            and env.get("NAVDRIVE_MENU_HANDOFF") == "1"
            and env.get("NAVDRIVE_COMPACT_MAP") == "on"
            and env.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1"
            and env.get("NAVMAP_FULL_BUILD") != "1"
            and env.get("NAVGO_WAIT_READS", "5") == "5"
            and env.get("NAVGO_WAIT_GAP", "1") == "1"
            and bool(env.get("NAVGO_MENU_CANCEL_FILE")))


def start(launcher, cmd, cwd, env):
    """Called only after the checked menu successfully starts its ordinary shell."""
    if not eligible(cmd, env) or Path(cwd).resolve() != APP or launcher.poll() is not None:
        return None
    cancel = Path(env["NAVGO_MENU_CANCEL_FILE"])
    if (cancel.parent.resolve() != LOGS.resolve()
            or not re.fullmatch(r"menu_cancel_[0-9a-f]{32}\.flag", cancel.name)):
        return None
    with (LOGS / (cmd[2] + ".prepare")).open("ab") as notes:
        return subprocess.Popen(
            [sys.executable, "-B", str(APP / "navstage.py"), str(os.getpid()), str(launcher.pid),
             cmd[2], str(time.monotonic() + LIMIT)], cwd=APP, env=env, stdin=subprocess.DEVNULL,
            stdout=notes, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def active(menu_pid, shell, log, stop, deadline):
    menu = APP / "data/npcmenu"
    try:
        return (time.monotonic() < deadline and shell.is_running() and not log.exists()
                and not stop.exists() and not (LOGS / "nav_blind.flag").exists()
                and not (LOGS / "nav_stop.flag").exists() and not (menu / "ROUND_RUNNING").exists()
                and (menu / "menu_live.lock").read_bytes().split()[0] == str(menu_pid).encode("ascii"))
    except (OSError, IndexError):
        return False


def refresh(m, cfg, allowed, say):
    """Never wait for the map lock, load a native checkpoint, or force a rebuild."""
    import navsnap as ns
    if m.mapid != 1453 or not allowed() or not ns.take_lock(m, "preflight"):
        return "not available"
    try:
        return refresh_locked(m, cfg, allowed, say)
    finally:
        ns.release_lock(ns._lock_path(m))


def refresh_locked(m, cfg, allowed, say):
    import navsnap as ns
    attrs = ns.pre_attrs(m)
    keys = set(vars(m))
    folder, meta, why = ns._snapshot_for_order(m, attrs)
    if not why:
        return "current"
    if not folder or not meta or meta.get("format") != ns.SHARED_GROUND_FORMAT:
        return "no mapped base"
    minimum = float(cfg.get("compact_learn_min_free_gb", ns.LEARN_MIN_FREE_GB))
    reserve = max(ns.LEARN_ABORT_FREE_GB, float(cfg.get("compact_learn_abort_free_gb", ns.LEARN_ABORT_FREE_GB)))
    save = max(reserve, float(cfg.get("compact_learn_save_min_free_gb", ns.SAVE_MIN_FREE_GB)))
    required = ns._mapped_refresh_budget(m, folder, meta, minimum, reserve)
    if not math.isfinite(required) or not ns._room_to_save(required, say, "mapped preparation"):
        return "memory"
    def rivals(exclude):
        return ns.rivals(exclude, min_gb=0, include_walkers=True)
    if not allowed() or rivals(()):
        return "busy"
    checkpoint = ns.cache_stat(m)
    if not checkpoint:
        return "no checkpoint"
    pointer = ns._pointer_contents(m)
    def stop():
        if not allowed():
            return True
        available = ns._free_gb()
        return available is None or not math.isfinite(available) or available < reserve
    watch = ns.MemWatch(say, reserve, period=.1, rival_fn=rivals, walk_check=stop).start()
    written = None
    try:
        if stop():
            return "deferred"
        ns.sweep(m, say)
        ns.set_phase(m, "load")
        before_build = vars(m).copy()
        info = ns._try_incremental_build(m, type(m), True, learner=True, mapped_budget=(minimum, reserve))
        if info is None:
            return "cannot advance"
        def unchanged():
            return (allowed() and ns._pointer_contents(m) == pointer and ns.cache_stat(m) == checkpoint
                    and m._input_sig() == m._inputs_sig_built and m._cell_sig() == m._sig_cells)
        if not unchanged() or not ns._room_to_save(save, say, "mapped write"):
            return "changed before write"
        ns.set_phase(m, "write")
        prior = meta.get("unsaved_snapshots", 0) if meta.get("cache_stat") == checkpoint else 0
        written = ns.write_snapshot(m, keys, attrs, checkpoint, extra={"unsaved_snapshots": prior + 1},
                                    say=say, verify=True, point=False, publish_later=True)
        if not unchanged() or not ns._room_to_save(reserve, say, "mapped publication"):
            return "changed before publish"
        ns._publish_snapshot(m, written, say, discard_build=before_build)
        written = None
        return "published"
    finally:
        watch.close()
        if written is not None:
            ns._discard_unpublished(m, written["_name"], say)


def main(menu_pid, launcher_pid, name, deadline):
    import argparse
    import psutil
    if not re.fullmatch(r"[A-Za-z0-9_]+\.txt", name) or not 0 < deadline - time.monotonic() <= LIMIT:
        return "invalid request"
    shell = psutil.Process(launcher_pid)
    if shell.ppid() != menu_pid or os.getppid() != menu_pid:
        return "not the menu launcher"
    cancel = Path(os.environ["NAVGO_MENU_CANCEL_FILE"])
    def allowed():
        return active(menu_pid, shell, LOGS / name, cancel, deadline)
    if (not allowed() or not (APP / "data/nav/scales.tsv").is_file()
            or not (APP / "data/nav/1453/nogo.tsv").is_file()
            or not (APP / "data/nav/1453/cache/compact.json").is_file()):
        return "inactive"
    import navdrive
    args = argparse.Namespace(map=1453, cmd="learn", dry_run=True, sim=None, fresh=False, from_=None)
    m, executor, log, cfg, folder, _ = navdrive.make_context(args, need_exec=False)
    m.build_cache_autosave = False
    navdrive.Driver(m, None, log, cfg, folder)
    return refresh(m, cfg, allowed, lambda line: print(line, flush=True))


if __name__ == "__main__":
    start_time = time.monotonic()
    try:
        result = main(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], float(sys.argv[4]))
        print("prepare: %s (%.3f s)" % (result, time.monotonic() - start_time))
    except Exception as exc:
        print("prepare: skipped (%s: %s)" % (type(exc).__name__, exc))
        sys.exit(1)
