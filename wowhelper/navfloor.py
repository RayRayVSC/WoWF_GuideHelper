"""Fixed 3D grid checks, scoped to a plan or a single driver leg.

The snapshot path prepares a single batch. Corridor slow jumps may share
a worker until the route checks finish. Each query reads current closures.
"""
import json
import os
import subprocess
import threading
import time

import mesh_connector as mesh


def _file(path):
    try:
        s = os.stat(path)
    except FileNotFoundError:
        return (path, None)
    return (path, s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)


def signature(paths, learned=None, fixed=False):
    files = [mesh.__file__, paths["grid"], os.path.join(paths["code"], "walkmesh.py"),
             os.path.join(paths["code"], "meshnav.py")]
    if not fixed:
        files.extend((paths["nogo"], learned or paths["learned"]))
    return tuple(_file(p) for p in files)


def cache(driver, batch):
    """Changes to learned blocks, closures or thresholds invalidate both existing memo tables."""
    paths = mesh.mesh3d_paths()
    override = getattr(driver, "_mesh3d_learned_override", None)
    try:
        version = (driver.m.mapid,signature(paths, override),
                   tuple(driver.cfg.get(k) for k in ("jump_bend_3d_min_clr_yd",
                         "jump_bend_3d_max_step_up_yd","jump_bend_3d_max_rise_yd")))
    except OSError:
        version = object()
    if driver.__dict__.get("_floor_version") != version:
        driver._floor_version = version
        driver._mesh3d_walkable_cache = {}
        driver._mesh3d_walkable_batch_cache = {}
    return driver._mesh3d_walkable_batch_cache if batch else driver._mesh3d_walkable_cache


def _dispose(proc):
    if proc is None:
        return
    try:
        # EOF also releases the interpreter behind the Windows venv launcher.
        proc.communicate(timeout=2.)
    except (OSError, ValueError, subprocess.SubprocessError):
        try:
            proc.kill()
            proc.communicate(timeout=1.)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass


class FirstBatch:
    def __init__(self, paths, log, check_stop):
        self.paths = paths
        self.log = log
        self.check_stop = check_stop
        self.version = signature(paths, fixed=True)
        self._guard = threading.Lock()
        self.began = time.monotonic()
        self._timer = threading.Timer(7., self.close)
        self._timer.daemon = True
        env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1",
                   NUMBA_NUM_THREADS="1")
        flags = getattr(subprocess,"CREATE_NO_WINDOW",0) | getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0)
        self.proc = subprocess.Popen([paths["py"], "-B", os.path.abspath(mesh.__file__),
                                      "--worker", "--prepare-grid", paths["code"], paths["grid"]],
                                     stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                     creationflags=flags,env=env)
        try:
            self._timer.start()
        except BaseException:
            self.close()
            raise

    def _take(self):
        with self._guard:
            proc,self.proc = self.proc,None
            self._timer.cancel()
            return proc

    def close(self):
        _dispose(self._take())

    def query(self, payload, timeout):
        proc = self._take()
        if proc is None:
            return None
        start = time.monotonic()
        sent = False
        try:
            self.check_stop()
            before = signature(self.paths,payload["learned"])
            batch = payload["mode"] == "walkable_segs"
            if (proc.poll() is not None or payload["mode"] not in ("walkable_seg","walkable_segs")
                    or any(payload[k] != self.paths[k] for k in ("code","grid","nogo"))
                    or before[:len(self.version)] != self.version):
                return None
            blob = json.dumps(payload).encode("ascii")
            while True:
                remaining = timeout - (time.monotonic()-start)
                if remaining <= 0:
                    raise subprocess.TimeoutExpired("prepared floor",timeout)
                try:
                    response,_ = proc.communicate(blob, timeout=min(.20,remaining))
                    sent = True
                    break
                except subprocess.TimeoutExpired:
                    blob = None
                    self.check_stop()
            self.check_stop()
            if proc.returncode or before != signature(self.paths,payload["learned"]):
                return None
            # A failed warm import is not a floor decision. Retry the normal worker.
            message = json.loads(response.strip().splitlines()[-1])
            if not isinstance(message,dict) or message.get("why")=="worker_exception":
                return None
            values = message.get("results") if batch else [message]
            if (not isinstance(values,list) or len(values) != (len(payload["segs"]) if batch else 1)
                    or not all(isinstance(r,dict) and type(r.get("ok")) is bool for r in values)):
                return None
            self.log("floor: paths=%d, %.3f s overlap, %.3f s foreground" %
                     (len(values), start-self.began, time.monotonic()-start))
            return subprocess.CompletedProcess([],0,stdout=response)
        except subprocess.TimeoutExpired:
            raise
        except (OSError,ValueError,IndexError,subprocess.SubprocessError):
            self.check_stop()
            return None
        finally:
            if not sent:
                _dispose(proc)


class LegGrid:
    """Lazily load the Stormwind grid for one corridor route check only."""
    def __init__(self, paths, check_stop):
        self.paths = paths
        self.check_stop = check_stop
        self.version = signature(paths, fixed=True)
        self.proc = None
        self.seq = 0
        self.closed = False

    def close(self, abort=False):
        self.closed = True
        proc, self.proc = self.proc, None
        if proc is None:
            return
        if abort and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=.4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=1.)
        finally:
            proc.stdout.close()

    def _exchange(self, request, deadline, timeout):
        proc = self.proc
        received = []
        def exchange():
            try:
                proc.stdin.write(request)
                proc.stdin.flush()
                received.append(proc.stdout.readline())
            except (ValueError, OSError):
                pass
        io = threading.Thread(target=exchange, daemon=True)
        io.start()
        while io.is_alive():
            self.check_stop()
            remain = deadline - time.monotonic()
            if remain <= 0:
                raise subprocess.TimeoutExpired("leg grid", timeout)
            io.join(min(.05, remain))
        self.check_stop()
        if not received or not received[0].endswith(b"\n"):
            raise ValueError("incomplete floor result")
        return json.loads(received[0])

    def query(self, payload, timeout):
        if self.closed:
            return None
        self.check_stop()
        deadline = time.monotonic() + timeout
        okay = False
        try:
            if timeout <= 0:
                raise subprocess.TimeoutExpired("leg grid", timeout)
            batch = payload["mode"] == "walkable_segs"
            before = signature(self.paths, payload["learned"])
            if (payload["mode"] not in ("walkable_seg","walkable_segs")
                    or before[:len(self.version)] != self.version
                    or any(payload[k] != self.paths[k] for k in ("code","grid","nogo"))):
                return None
            if self.proc is None:
                p = self.paths
                self.proc = subprocess.Popen(
                    [p["py"], "-B", os.path.abspath(mesh.__file__), "--worker", "--leg-grid", p["code"], p["grid"]],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            packet = json.dumps({"seq":self.seq,"payload":payload}).encode("ascii") + b"\n"
            response = self._exchange(packet, deadline, timeout)
            if (not isinstance(response, dict) or response.get("seq") != self.seq
                    or before != signature(self.paths, payload["learned"])):
                return None
            result = response.get("result")
            if not isinstance(result, dict) or result.get("why") == "worker_exception":
                return None
            values = result.get("results") if batch else [result]
            if (batch and result.get("ok") is not True or not isinstance(values, list)
                    or len(values) != (len(payload["segs"]) if batch else 1)
                    or not all(isinstance(r,dict) and type(r.get("ok")) is bool for r in values)):
                return None
            self.seq += 1
            okay = True
            return subprocess.CompletedProcess([],0,stdout=json.dumps(result).encode("ascii"))
        except subprocess.TimeoutExpired:
            raise
        except (OSError, ValueError, subprocess.SubprocessError):
            self.check_stop()
            return None
        finally:
            if not okay:
                self.close(abort=True)


def for_slow_jumps(driver, leg):
    """Only the corridor engine lacks the snapshot-based FirstBatch."""
    m = getattr(driver,"m",None)
    if (not hasattr(mesh,"_leg_grid") or getattr(driver,"_first_floor",None) is not None
            or getattr(m,"mapid",None) != 1453
            or getattr(m,"_corridor_engine",None) is None
            or getattr(getattr(driver,"ex",None),"kind",None) != "live"
            or getattr(driver.ex,"ghost",False) or getattr(driver,"_mesh3d_walkable_runner",None) is not None
            or not driver.cfg.get("jump_bend_check") or not driver.cfg.get("jump_bend_drop_proven",True)
            or not driver.cfg.get("jump_bend_drop_3d_walkable",True)
            or not any("jump" in (q.get("flags") or ()) and "slow" in q["flags"] for q in (leg or ()))):
        return None
    try:
        if mesh.available():
            return LegGrid(mesh.mesh3d_paths(),driver.check_stop)
    except OSError:
        pass
    return None


_spare = None


def discard():
    global _spare
    worker, _spare = _spare, None
    if worker is not None:
        worker.close()


def prepare_grid():
    # Read only the fixed grid. Nothing here depends on a HUD or a
    # destination; current closures and learned blocks are applied at query.
    global _spare
    discard()
    if mesh.available():
        _spare = FirstBatch(mesh.mesh3d_paths(), lambda text: None, lambda: None)


def start(driver, alts):
    global _spare
    m = driver.m
    snap = vars(m).get("_snap") or {}
    if (not driver.menu_handoff or m.mapid != 1453 or not snap.get("attached") or snap.get("heavy")
            or not m.built or m.build_held() or not alts or driver.pos is None
            or os.environ.get("NAVDRIVE_MENU_HANDOFF") != "1"
            or os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") != "1"
            or os.environ.get("NAVMAP_FULL_BUILD") == "1"
            or getattr(driver.ex, "kind", None) != "live" or getattr(driver.ex,"ghost",False)
            or getattr(driver, "_mesh3d_walkable_runner", None) is not None
            or not driver.cfg.get("jump_bend_check") or not driver.cfg.get("open_street_relax_enabled", True)
            ):
        return None
    distance = m.yd_dist(*driver.pos[:2],*alts[0][2][:2])
    # Both legs through the Sanctum are short in the plane but still
    # request a complete first batch of 3D segment checks.
    tower_visit = str(getattr(driver.ex,"keep_npc","")) in ("211033","270581")
    if distance < 100. and not (tower_visit and distance >= 20.):
        return None
    import navsnap
    # Do not consume the learner's reserve. A missing or busy grid keeps
    # the standard synchronous path, including all its rejection checks.
    if not navsnap._builder_fits_memory(navsnap.LEARN_ABORT_FREE_GB + 2.) or not mesh.available():
        return None
    driver.check_stop()
    try:
        if _spare is not None:
            worker, _spare = _spare, None
            worker.log, worker.check_stop = driver.log, driver.check_stop
            return worker
        return FirstBatch(mesh.mesh3d_paths(),driver.log,driver.check_stop)
    except (OSError,RuntimeError,subprocess.SubprocessError):
        return None


def finish(driver):
    worker = driver.__dict__.pop("_first_floor", None)
    if worker is not None:
        worker.close()
