#!/usr/bin/env python3
# -*- coding: ascii -*-
"""nav_supervisor.py - Pure-Python replacement for navgo_wait.sh + navgo.sh.

Eliminates Git Bash / coproc / grep subshell chains between navmenu.py and
navdrive.py while preserving 100% of the safety gates, exit codes, log format,
and BARWATCH_STOP protocol:
  - Exit 0:   driver ran (its own exit code written as 'exit=<rc> HH:MM:SS' in log)
  - Exit 2:   HUD strip unreadable / wrong char / wrong map / moving / focus / expired
  - Exit 3:   nav_blind.flag / safety_latch.json / HUMAN_NEEDED.txt / pre-existing nav_stop.flag
  - Exit 4:   barwatch.exe did not stop within timeout
  - Exit 5:   capture rate below minimum FPS (12/s)
  - Exit 6:   old nav_rec.exe did not stop within timeout
  - Exit 9:   usage or process-check failure
  - Exit 130: cancelled by menu cancel file or SIGINT

Core Phase 2 fixes built in:
  1. Disk-log-first & non-blocking console output (NonBlockingConsoleWriter):
     even if Windows QuickEdit or a saturated stdout pipe freezes console writes,
     nav_supervisor finishes writing 'exit=<rc>', releasing BARWATCH_STOP, and
     exiting in < 0.3 s (fixes A05-352 2,042 s finish hang).
  2. 100 ms cancel-file polling across all preflight and driver stages (fixes A04
     77 s abort lag).
  3. Direct Python subprocess launch of navdrive.py with optional corridor_v1
     map engine propagation.

Pure ASCII, LF line endings, no tabs.
"""
from __future__ import print_function

import ctypes
import os
import navbw_owner as bw_file
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import navhome  # noqa: E402
import safety_latch  # noqa: E402

DEFAULT_MAP = 1453
MIN_CAPTURE_FPS = 12
REC_STOP_TIMEOUT_S = 11.0
BW_STOP_TIMEOUT_S = 17.0
WAIT_FOCUS_TIMEOUT_S = 180.0
STRIP_EXPIRE_MS = 5000
CANCEL_POLL_S = 0.05
CANCEL_GRACE_S = 0.55
CANCEL_KILL_S = 1.10
CANCEL_REAP_S = 0.45
EXIT_CANCEL_UNVERIFIED = 131

RX_POS = re.compile(r"^-?[0-9]+(?:\.[0-9]+)?,-?[0-9]+(?:\.[0-9]+)?$")
RX_CAPTURE_RATE = re.compile(r"captures=(\d+)\s+\((\d+)(?:\.\d+)?/s\)")


# ---------------------------------------------------------------------------
# Non-blocking console writer (immune to Windows QuickEdit / full pipe freeze)
# ---------------------------------------------------------------------------

class NonBlockingConsoleWriter(object):
    """Writes console lines on a daemon thread with bounded queue; never blocks caller."""

    def __init__(self, stream=None, max_queue=64):
        self._stream = stream if stream is not None else sys.stdout
        self._q = queue.Queue(maxsize=max_queue)
        self._closed = False
        self.blocked = False
        self._thread = threading.Thread(target=self._run, name="navsup-stdout", daemon=True)
        self._thread.start()

    def _run(self):
        while True:
            item = self._q.get()
            if item is None:
                return
            try:
                self._stream.write(item)
                self._stream.flush()
            except Exception:
                # Never crash supervisor if stdout pipe broke or closed
                return

    def write_line(self, text):
        if self._closed:
            return
        line = str(text) + "\n"
        try:
            self._q.put_nowait(line)
        except queue.Full:
            # Drop oldest queued progress line to keep caller strictly non-blocking
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass
            try:
                self._q.put_nowait(line)
            except queue.Full:
                pass

    def close(self, timeout_s=0.15):
        """Best-effort short flush; NEVER hangs if stdout is frozen."""
        if self._closed:
            return
        self._closed = True
        try:
            self._q.put_nowait(None)
        except queue.Full:
            pass
        self._thread.join(timeout=timeout_s)
        self.blocked = self._thread.is_alive()


# ---------------------------------------------------------------------------
# HUD line parsing helpers (matches navgo.sh section 2 exactly)
# ---------------------------------------------------------------------------

def frame_refusal(output):
    """Use the captured client size, never the desktop, window border or a previous shot."""
    lines = [ln.strip() for ln in (output or "").splitlines() if ln.strip().startswith("hudcal ")]
    missing = "frame size unavailable"
    if len(lines) != 1 or not lines[0].startswith("hudcal result=ok "):
        return missing
    sizes = [s for s in lines[0].split() if s.startswith("capture=")]
    if len(sizes) != 1:
        return missing
    match = re.fullmatch(r"capture=([1-9][0-9]{0,4})x([1-9][0-9]{0,4})", sizes[0])
    if not match:
        return missing
    w, h = map(int, match.groups())
    # Exactly one percent either side of RefW / RefH is allowed.
    if 100 * abs(w * 1333 - h * 2370) > h * 2370:
        return "frame aspect %dx%d outside 1%% of 2370x1333" % (w, h)
    return ""


def parse_hud_line(output):
    """Extract single 'hud result=...' line from capture exe output, or None."""
    found = None
    for raw in (output or "").splitlines():
        ln = raw.rstrip("\r")
        if "hud result" not in ln:
            continue
        if found is not None:
            return None  # ambiguous duplicate hud lines
        found = ln
    return found


def hud_fields(line):
    """Parse key=value tokens from a single-line HUD output; detect duplicate keys."""
    if not line or "\n" in line or not line.startswith("hud result=ok "):
        return None, "the strip is not readable: %s" % (line or "no hud line")
    toks = line.split()[1:]
    data = {}
    for tok in toks:
        if "=" not in tok:
            continue
        k, v = tok.split("=", 1)
        if k in ("result", "hash", "map", "pos", "speed", "focus") and k in data:
            return None, "repeated strip field %s" % k
        data[k] = v
    return data, None


def validate_hud_sample(line, expected_hash, expected_map, require_still=True):
    """Validate one HUD line against navgo.sh rules. Returns (fields, err_msg)."""
    d, err = hud_fields(line)
    if err:
        return None, err
    pos = d.get("pos", "")
    if not RX_POS.match(pos):
        return None, "invalid position"
    if d.get("hash", "") != str(expected_hash):
        return None, "character hash %s, not %s" % (d.get("hash", ""), expected_hash)
    if d.get("map", "") != str(expected_map):
        return None, "map %s, not %s" % (d.get("map", ""), expected_map)
    if require_still and d.get("speed", "") != "0.000":
        return None, "speed %s" % d.get("speed", "")
    if d.get("focus", "") != "-":
        return None, "an edit box has the keyboard focus (focus=%s)" % d.get("focus", "")
    return d, None


def _default_is_running(image_name):
    """Check if Windows image_name is running using safety_latch.process_image_running."""
    target = str(image_name or "").lower()
    if not target:
        return False
    try:
        res = safety_latch.process_image_running({target})
        if res is True:
            return True
        if res is False:
            return False
    except Exception:
        pass
    try:
        import psutil
        for p in psutil.process_iter(["name"]):
            nm = (p.info.get("name") or "").lower()
            if nm == target:
                return True
        return False
    except Exception:
        return None


# ---------------------------------------------------------------------------
# OS-level Windows Job Object tracker (survives fast parent exit)
# ---------------------------------------------------------------------------

class _WinProcessJob(object):
    """Tracks a driver process and every descendant via a Windows Job Object.

    Unlike psutil.Process(parent).children(), a Windows Job Object continues
    reporting surviving child/grandchild PIDs even after the parent driver exits
    between polls. Intentionally does NOT set JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    so closing the handle never kills a child still releasing keys.
    """

    _JOB_BASIC_PID_LIST = 3
    _ERR_MORE_DATA = 234
    _PROC_ASSIGN_ACCESS = 0x00000100 | 0x00000001 | 0x00001000  # SET_QUOTA | TERMINATE | QUERY_LIMITED

    def __init__(self):
        self.handle = None
        self.attached = False
        self._k32 = None

    def _init_k32(self):
        if self._k32 is not None:
            return self._k32
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
        k32.CreateJobObjectW.restype = ctypes.c_void_p
        k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        k32.OpenProcess.restype = ctypes.c_void_p
        k32.AssignProcessToJobObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        k32.AssignProcessToJobObject.restype = ctypes.c_int
        k32.QueryInformationJobObject.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        k32.QueryInformationJobObject.restype = ctypes.c_int
        k32.TerminateJobObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k32.TerminateJobObject.restype = ctypes.c_int
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.restype = ctypes.c_int
        self._k32 = k32
        return k32

    def assign_proc(self, proc):
        if sys.platform != "win32":
            return False
        pid = getattr(proc, "pid", None)
        if not isinstance(pid, int) or pid <= 0:
            return False
        try:
            k32 = self._init_k32()
            h_job = k32.CreateJobObjectW(None, None)
            if not h_job:
                return False
            h_proc = None
            opened = False
            raw_h = getattr(proc, "_handle", None)
            if raw_h is not None:
                try:
                    hv = int(raw_h)
                    if hv > 0:
                        h_proc = ctypes.c_void_p(hv)
                except Exception:
                    h_proc = None
            if not h_proc:
                h_proc = k32.OpenProcess(self._PROC_ASSIGN_ACCESS, 0, int(pid))
                opened = bool(h_proc)
            if not h_proc:
                k32.CloseHandle(h_job)
                return False
            ok = False
            try:
                ok = bool(k32.AssignProcessToJobObject(h_job, h_proc))
            finally:
                if opened:
                    k32.CloseHandle(h_proc)
            if not ok:
                k32.CloseHandle(h_job)
                return False
            self.handle = h_job
            self.attached = True
            return True
        except Exception:
            self.close()
            return False

    def live_pids(self, exclude_pid=None):
        """Return set of live PIDs currently in this job, or None if query failed."""
        if not self.attached or not self.handle:
            return set()
        try:
            k32 = self._init_k32()
            ptr_sz = ctypes.sizeof(ctypes.c_size_t)
            cap = 128
            for _ in range(3):
                buf_sz = 8 + cap * ptr_sz
                buf = ctypes.create_string_buffer(buf_sz)
                ret_len = ctypes.c_uint32(0)
                ok = k32.QueryInformationJobObject(
                    self.handle,
                    self._JOB_BASIC_PID_LIST,
                    ctypes.byref(buf),
                    buf_sz,
                    ctypes.byref(ret_len),
                )
                if not ok:
                    err = ctypes.get_last_error()
                    if err == self._ERR_MORE_DATA:
                        assigned = ctypes.c_uint32.from_buffer(buf, 0).value
                        cap = max(cap * 2, int(assigned) + 16)
                        continue
                    return None
                n_list = ctypes.c_uint32.from_buffer(buf, 4).value
                out = set()
                for idx in range(int(n_list)):
                    p = int(ctypes.c_size_t.from_buffer(buf, 8 + idx * ptr_sz).value)
                    if p > 0 and p != exclude_pid:
                        out.add(p)
                return out
            return None
        except Exception:
            return None

    def terminate(self, exit_code=130):
        if not self.attached or not self.handle:
            return False
        try:
            return bool(self._init_k32().TerminateJobObject(self.handle, int(exit_code)))
        except Exception:
            return False

    def close(self):
        if self.handle:
            try:
                self._init_k32().CloseHandle(self.handle)
            except Exception:
                pass
        self.handle = None
        self.attached = False


# ---------------------------------------------------------------------------
# Supervisor
# ---------------------------------------------------------------------------

class NavSupervisor(object):
    """Pure-Python supervisor replacing navgo_wait.sh + navgo.sh."""

    def __init__(
        self,
        wowhelper_dir=None,
        outdir=None,
        map_id=DEFAULT_MAP,
        char_hash=None,
        env=None,
        console=None,
        is_running_fn=None,
        capture_fn=None,
        launch_driver_fn=None,
        launch_rec_fn=None,
        clock_fn=None,
        sleep_fn=None,
    ):
        self.wh = os.path.abspath(wowhelper_dir or HERE)
        self.outdir = os.path.abspath(outdir or os.path.normpath(os.path.join(self.wh, "..", "logs", "nav2")))
        self.map_id = int(map_id)
        self.char_hash = None if char_hash is None else str(char_hash)     # None: run() reads the settings
        self.env = dict(os.environ if env is None else env)
        self.console = console if console is not None else NonBlockingConsoleWriter()
        self._owns_console = console is None
        self.is_running = is_running_fn or _default_is_running
        self.capture_fn = capture_fn or self._default_capture
        self.launch_driver_fn = launch_driver_fn or self._default_launch_driver
        self.launch_rec_fn = launch_rec_fn or self._default_launch_rec
        self.clock = clock_fn or time.monotonic
        self.sleep = sleep_fn or time.sleep

        self._owned_stop = None
        self._menu_made_bw = False
        self._last_descendant_state = "exited"
        self._collect_unverified = False
        self._stop_flag = os.path.join(self.outdir, "nav_stop.flag")
        self._bw_stop = os.path.join(self.wh, "BARWATCH_STOP")
        self._cancel_file = self.env.get("NAVGO_MENU_CANCEL_FILE", "").strip()
        self._cancel_seen = False
        self._pending_probe = None

    def _say(self, msg):
        self.console.write_line(msg)

    def _cancelled(self):
        if self._cancel_file and os.path.exists(self._cancel_file):
            self._cancel_seen = True
        return self._cancel_seen

    def _signal_stop(self):
        """Create exclusively. Neither the menu's signed flag nor an owner's stop is ours."""
        if os.path.isfile(self._stop_flag):
            return True
        self._owned_stop = None
        try:
            with open(self._stop_flag, "xb") as f:
                self._owned_stop = os.fstat(f.fileno())
            return True
        except FileExistsError:
            return os.path.isfile(self._stop_flag)
        except OSError:
            return False

    def _cleanup_rec_flag(self):
        owned, self._owned_stop = self._owned_stop, None
        if owned is None:
            return
        try:
            bw_file.remove_stop(self._stop_flag, owned, b"")
        except OSError:
            pass

    def _bw_identity(self):
        try:
            s = os.stat(self._bw_stop, follow_symlinks=False)
            return bw_file.identity(s)
        except OSError:
            return None

    def _write_bw_receipt(self):
        """Only an exclusive creator may authorize this menu to release the hold."""
        token = self.env.get("NAVGO_MENU_BW_TOKEN", "")
        if (not self._menu_made_bw or self.env.get("NAVGO_KEEP_BWSTOP") != "1"
                or not re.fullmatch("[0-9a-f]{32}", token)):
            return
        path = os.path.join(self.outdir, "menu_bw_" + token + ".owner")
        try:
            prior = getattr(self, "_bw_receipt", None)
            if prior and prior[0] == path and os.path.lexists(path):
                bw_file.remove_owned(path, prior[1])
            with open(path, "xb") as f:
                f.write((token + " %d-%d-%d-%d\n" % self._made_bw_id).encode("ascii"))
                f.flush()
                self._bw_receipt = (path, bw_file.as_text(bw_file.opened_id(f)))
        except OSError:
            self._say("navgo: no ownership receipt; menu must retain BARWATCH_STOP")

    def _ensure_bw_stop(self, first=False):
        """Only the initial exclusive create can grant ownership. A repair cannot acquire it."""
        try:
            with open(self._bw_stop, "xb") as f:
                created = bw_file.opened_id(f)
        except FileExistsError:
            if not os.path.isfile(self._bw_stop):
                raise
            if not first and self._menu_made_bw and self._made_bw_id == self._bw_identity():
                return
            self._menu_made_bw = False
            self._made_bw_id = None
            self._say("navgo: BARWATCH_STOP kept (pre-existing)")
            return
        if first or self._menu_made_bw:
            self._made_bw_id = created if created and created == self._bw_identity() else None
            self._menu_made_bw = bool(self._made_bw_id)
            self._write_bw_receipt()
        if not first:
            self._say("navgo: barwatch.exe deleted BARWATCH_STOP at its start; created again")
            if not self._menu_made_bw:
                self._say("navgo: BARWATCH_STOP kept (pre-existing)")

    def _release_bw_if_made(self):
        if not self._menu_made_bw:
            return "kept (pre-existing)" if os.path.exists(self._bw_stop) else "absent"
        if self._bw_identity() != self._made_bw_id or not self._made_bw_id:
            return "kept (pre-existing)" if os.path.exists(self._bw_stop) else "absent"
        if self.env.get("NAVGO_KEEP_BWSTOP") == "1":
            return "kept (NAVGO_KEEP_BWSTOP=1)"
        try:
            if os.path.isfile(self._bw_stop):
                bw_file.remove_owned(self._bw_stop, bw_file.as_text(self._made_bw_id))
                self._menu_made_bw = False
        except OSError:
            return "kept (remove failed)"
        return "removed"

    def _default_capture(self, step_cmd, timeout_s=15.0):
        if self._cancelled():
            return 130, ""
        if self._pending_probe is not None:
            if self._pending_probe.poll() is None:
                return 6, ""
            self._pending_probe = None
        exe = os.path.join(self.wh, "nav_rec.exe")
        proc = subprocess.Popen(
            [exe, self.outdir, step_cmd],
            cwd=self.wh,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        # Drain during capture. Waiting for exit before draining can stall a full
        # pipe. A second handle can also keep stdout open after the reader exits.
        deadline = self.clock() + timeout_s
        while True:
            if self._cancelled():
                rc = 130
                break
            left = deadline - self.clock()
            if left <= 0:
                rc = 124
                break
            try:
                out, _ = proc.communicate(timeout=min(left, CANCEL_POLL_S))
            except subprocess.TimeoutExpired:
                continue
            if self._cancelled():
                return 130, ""
            return proc.returncode, out or ""
        # Stop only our read-only probe. Never interpret a partial HUD or FPS line.
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
            try:
                proc.wait(timeout=0.2)
            except (OSError, subprocess.TimeoutExpired):
                self._pending_probe = proc
                self._say("navgo: capture exit could not be verified")
        return rc, ""

    def _default_launch_driver(self, log_path, drive_args, run_env):
        cmd = [sys.executable, "-B", os.path.join(self.wh, "navdrive.py"), "--map", str(self.map_id)] + list(drive_args)
        f = open(log_path, "a", encoding="utf-8", errors="replace", buffering=1)
        proc = subprocess.Popen(
            cmd,
            cwd=self.wh,
            env=run_env,
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.STDOUT,
        )
        proc._navsup_log_fh = f
        return proc

    def _default_launch_rec(self, stamp, log_path):
        exe = os.path.join(self.wh, "nav_rec.exe")
        rec_out = os.path.join(self.outdir, "rec_%s_after.txt" % stamp)
        try:
            with open(rec_out, "wb") as rf:
                subprocess.Popen(
                    [exe, self.outdir, "navchar:%s;hudlog:900:demo_%s_after.csv" % (self.char_hash, stamp)],
                    cwd=self.wh,
                    stdin=subprocess.DEVNULL,
                    stdout=rf,
                    stderr=subprocess.STDOUT,
                )
            with open(log_path + ".rec", "a", encoding="utf-8", newline="\n") as lf:
                lf.write("navgo: recorder started %s -> demo_%s_after.csv\n" % (time.strftime("%H:%M:%S"), stamp))
        except OSError:
            pass

    def _check_running(self, image_name):
        st = self.is_running(image_name)
        if st is None:
            self._say("navgo: REFUSED: could not check whether %s is running" % image_name)
            return None
        return bool(st)

    def _collect_child_pids(self, proc):
        """Return set of descendant PIDs of a real subprocess.Popen, else empty set."""
        pid = getattr(proc, "pid", None)
        if not isinstance(pid, int) or pid <= 0:
            return set()
        try:
            import psutil
        except Exception:
            self._collect_unverified = True
            return set()
        no_such_cls = getattr(psutil, "NoSuchProcess", None)
        try:
            p = psutil.Process(pid)
            return set(c.pid for c in p.children(recursive=True))
        except Exception as e:
            if no_such_cls is not None and isinstance(e, no_such_cls):
                return set()
            self._collect_unverified = True
            return set()

    def _terminate_tree(self, proc, tracked_pids, force=False, job=None):
        """Terminate/kill driver proc and every descendant process so no executor survives."""
        pid = getattr(proc, "pid", None)
        if job is not None and job.attached:
            jpids = job.live_pids(exclude_pid=pid)
            if jpids:
                tracked_pids.update(jpids)
        used_psutil = False
        if isinstance(pid, int) and pid > 0:
            try:
                import psutil
                used_psutil = True
                procs = []
                try:
                    root = psutil.Process(pid)
                    kids = root.children(recursive=True)
                    for k in kids:
                        tracked_pids.add(k.pid)
                    procs.extend(kids)
                except Exception:
                    pass
                for kpid in list(tracked_pids):
                    if kpid == pid:
                        continue
                    try:
                        kp = psutil.Process(kpid)
                        if kp.is_running():
                            procs.append(kp)
                    except Exception:
                        pass
                seen_p = set()
                for kp in procs:
                    if kp.pid in seen_p:
                        continue
                    seen_p.add(kp.pid)
                    try:
                        if force:
                            kp.kill()
                        else:
                            kp.terminate()
                    except Exception:
                        pass
            except Exception:
                pass
        if force and job is not None and job.attached:
            job.terminate(130)
        if (force or not used_psutil) and sys.platform == "win32" and isinstance(pid, int) and pid > 0:
            try:
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=1.5,
                    creationflags=flags,
                )
            except Exception:
                pass
        try:
            if force and hasattr(proc, "kill"):
                proc.kill()
            elif hasattr(proc, "terminate"):
                proc.terminate()
        except OSError:
            pass

    def _wait_descendants_gone(self, tracked_pids, force_kill=False, timeout_s=0.45, job=None, exclude_pid=None):
        """Verify every tracked descendant exited; distinguish exited vs still_alive vs unverified.

        Returns True ONLY when every PID (including any surviving Windows Job Object
        descendants) is proven exited. Returns False when any PID is still alive OR
        cannot be verified (e.g. AccessDenied / PermissionError / missing psutil).
        """
        tracked = set(tracked_pids or ())
        job_ok = bool(job is not None and job.attached)
        if job_ok:
            jpids = job.live_pids(exclude_pid=exclude_pid)
            if jpids is None:
                self._last_descendant_state = "unverified"
                return False
            tracked.update(jpids)
        if not tracked:
            self._last_descendant_state = "exited"
            return True
        try:
            import psutil
        except Exception:
            self._last_descendant_state = "unverified"
            return False
        no_such_cls = getattr(psutil, "NoSuchProcess", None)
        zombie_val = getattr(psutil, "STATUS_ZOMBIE", "zombie")
        t_end = self.clock() + timeout_s
        while True:
            if self._cancelled():
                self._signal_stop()
            alive = []
            unverified = []
            if job_ok:
                jpids = job.live_pids(exclude_pid=exclude_pid)
                if jpids is None:
                    unverified.append("job")
                else:
                    tracked.update(jpids)
            for kpid in list(tracked):
                try:
                    kp = psutil.Process(kpid)
                    if not kp.is_running():
                        continue
                    if kp.status() == zombie_val:
                        continue
                    alive.append(kp)
                except Exception as e:
                    if no_such_cls is not None and isinstance(e, no_such_cls):
                        continue
                    unverified.append(kpid)
            if not alive and not unverified:
                self._last_descendant_state = "exited"
                return True
            if force_kill and alive:
                for kp in alive:
                    try:
                        kp.kill()
                    except Exception:
                        pass
            if self.clock() >= t_end:
                self._last_descendant_state = "still_alive" if alive else "unverified"
                return False
            self.sleep(min(0.05, max(0.01, t_end - self.clock())))

    def _wait_focus_clear(self):
        """Replaces navgo_wait.sh: wait until focus=='-' & still at same pos for N reads."""
        n_reads = 5
        raw_r = str(self.env.get("NAVGO_WAIT_READS", "") or "").strip()
        if raw_r.isdigit():
            rv = int(raw_r)
            if 2 <= rv <= 30:
                n_reads = rv
        gap_s = 1.0
        raw_g = str(self.env.get("NAVGO_WAIT_GAP", "") or "").strip()
        if raw_g:
            try:
                gv = float(raw_g)
                if 0.5 <= gv <= 5.0:
                    gap_s = gv
            except ValueError:
                pass
        mw_note = str(self.env.get("NAVGO_MENU_WAIT", "") or "").strip()
        if mw_note:
            self._say("navgo_wait: %s; %d stationary samples, %.3f s apart" % (mw_note, n_reads, gap_s))
        deadline = self.clock() + WAIT_FOCUS_TIMEOUT_S
        streak = 0
        last_pos = None
        last_line = None
        last_begin = None
        last_err = None
        while True:
            if self._cancelled():
                return 130, None, None
            if self.clock() >= deadline:
                self._say("navgo: REFUSED: %s" % (last_err or "character did not become still within 180 s"))
                return 2, None, None
            t_b = self.clock()
            rc, out = self.capture_fn("navchar:%s;hud" % self.char_hash)
            if rc == 130 or self._cancelled():
                return 130, None, None
            if self._pending_probe is not None:
                return 6, None, None
            hl = parse_hud_line(out) if rc == 0 else None
            d, err = validate_hud_sample(hl, self.char_hash, self.map_id, require_still=True)
            if d is not None:
                cur_pos = d["pos"]
                if last_pos is None or cur_pos == last_pos:
                    streak += 1
                    last_err = None
                else:
                    streak = 1
                    last_err = "the character is moving (%s -> %s)" % (last_pos, cur_pos)
                last_pos = cur_pos
                last_line = hl
                last_begin = t_b
                if streak >= n_reads:
                    return 0, last_line, last_begin
            else:
                streak = 0
                last_pos = None
                last_err = err or "strip not ready"
            if self.clock() >= deadline:
                self._say("navgo: REFUSED: %s" % (last_err or "character did not become still within 180 s"))
                return 2, None, None
            # Sleep in short slices so cancel and deadline are both honored promptly
            rem = min(gap_s, max(0.0, deadline - self.clock()))
            while rem > 1e-9:
                if self._cancelled():
                    return 130, None, None
                if self.clock() >= deadline:
                    self._say("navgo: REFUSED: %s" % (last_err or "character did not become still within 180 s"))
                    return 2, None, None
                sl = min(CANCEL_POLL_S, rem)
                self.sleep(sl)
                rem -= sl

    def _abort_with_log(self, log_path, stamp_str):
        """Record exit=130 cleanly in log if log exists and release flags."""
        self._cleanup_rec_flag()
        if os.path.exists(self._bw_stop):
            self._say("navgo: cancelled; BARWATCH_STOP " + self._release_bw_if_made())
        if log_path and os.path.isfile(log_path):
            try:
                with open(log_path, "a", encoding="utf-8", newline="\n") as f:
                    f.write("exit=130 %s\n" % time.strftime("%H:%M:%S"))
            except OSError:
                pass
        return 130

    def run(self, log_name, drive_args, skip_wait=False, start_recorder=True):
        """Execute full supervised preflight + navdrive run. Returns navgo-compatible exit code."""
        # A stop left for manual inspection by a prior STOP_PENDING must survive reuse.
        self._owned_stop = None
        self._cancel_seen = False
        self._menu_made_bw = False
        self._made_bw_id = None
        if not log_name or not drive_args:
            self._say("usage: nav_supervisor.py <log_name> <navdrive args...>")
            return 9

        os.makedirs(self.outdir, exist_ok=True)
        log_path = os.path.join(self.outdir, log_name)
        t0 = self.clock()
        stamp = time.strftime("%m%d_%H%M%S")
        proc = None
        job = None
        proc_safe_gone = True

        try:
            if self._cancelled():
                return self._abort_with_log(None, stamp)

            if self.char_hash is None:
                try:
                    self.char_hash = navhome.char_number(self.wh)
                except navhome.NotSet as e:
                    self._say("navgo: REFUSED: %s; nothing was sent" % e)
                    return 9

            # 0. Blindgap watchdog flag check (exit 3)
            bf = os.path.join(self.outdir, "nav_blind.flag")
            if os.path.isfile(bf):
                self._say("navgo: REFUSED: %s exists (blindgap); nothing was sent" % bf)
                return 3

            # 1. Stop any running read-only recorder nav_rec.exe (exit 6 / 3)
            rec_st = self._check_running("nav_rec.exe")
            if rec_st is None:
                return 9
            if rec_st:
                if not self._signal_stop():
                    self._say("navgo: REFUSED: could not signal the recorder to stop")
                    return 6
                deadline = self.clock() + REC_STOP_TIMEOUT_S
                rec_gone = False
                while True:
                    if self._cancelled():
                        return self._abort_with_log(None, stamp)
                    self.sleep(0.25)
                    st_now = self._check_running("nav_rec.exe")
                    if st_now is None:
                        return 9
                    if not st_now:
                        rec_gone = True
                        break
                    if self.clock() >= deadline:
                        break
                self._cleanup_rec_flag()
                if not rec_gone:
                    self._say("navgo: REFUSED: an old recorder (nav_rec.exe) did not end")
                    return 6

            if os.path.exists(self._stop_flag):
                self._say("navgo: REFUSED: %s exists; nothing sent" % self._stop_flag)
                return 3

            # 2. Wait for focus clear & read HUD strip twice (exit 2)
            h1 = None
            h_begin = None
            if not skip_wait:
                w_rc, h1, h_begin = self._wait_focus_clear()
                if w_rc != 0:
                    return self._abort_with_log(None, stamp) if w_rc == 130 else w_rc

            if h1 is None:
                h_begin = self.clock()
                rc1, out1 = self.capture_fn("navchar:%s;hud" % self.char_hash)
                if rc1 == 130 or self._cancelled():
                    return self._abort_with_log(None, stamp)
                h1 = parse_hud_line(out1) if rc1 == 0 else None
                rem_gap = 0.5
                while rem_gap > 0:
                    if self._cancelled():
                        return self._abort_with_log(None, stamp)
                    sl = min(CANCEL_POLL_S, rem_gap)
                    self.sleep(sl)
                    rem_gap -= sl

            # Same read-only process, before even requesting barwatch shutdown
            # (that shutdown can restore its action bar). No additional process.
            rc2, out2 = self.capture_fn("navchar:%s;hudcal;hud" % self.char_hash)
            if rc2 == 130 or self._cancelled():
                return self._abort_with_log(None, stamp)
            h2 = parse_hud_line(out2) if rc2 == 0 else None

            if h_begin is not None and (self.clock() - h_begin) * 1000.0 > STRIP_EXPIRE_MS:
                self._say("navgo: REFUSED: strip samples expired before confirmation; nothing sent")
                return 2

            d1, e1 = validate_hud_sample(h1, self.char_hash, self.map_id, require_still=True)
            if e1:
                self._say("navgo: REFUSED: %s" % e1)
                return 2
            d2, e2 = validate_hud_sample(h2, self.char_hash, self.map_id, require_still=True)
            if e2:
                self._say("navgo: REFUSED: %s" % e2)
                return 2
            if d1["pos"] != d2["pos"]:
                self._say("navgo: REFUSED: the character is moving (%s -> %s)" % (d1["pos"], d2["pos"]))
                return 2

            refusal = frame_refusal(out2)
            if refusal:
                self._say("navgo: REFUSED: %s; nothing sent" % refusal)
                return 2
            self._say("navgo: strip ok: pos %s runspeed %s mmzoom %s mmset %s target %s (python supervisor)" % (
                d2["pos"], d2.get("runspeed", ""), d2.get("mmzoom", ""), d2.get("mmset", ""), d2.get("target", "")
            ))

            # 3. Structured safety latch + legacy HUMAN_NEEDED.txt (exit 3)
            map_dir = os.path.join(self.wh, "data", "nav", str(self.map_id))
            ev = safety_latch.evaluate(
                mode="interactive",
                map_id=self.map_id,
                pos=d2["pos"],
                logs_dir=self.outdir,
                mapdir=map_dir,
            )
            if ev.get("blocked"):
                self._say("navgo: REFUSED: %s" % (ev.get("message") or ev.get("reason") or "safety latch active"))
                return 3
            if ev.get("auto_cleared") and ev.get("message"):
                self._say("navgo: %s" % ev["message"])
            hn = os.path.join(map_dir, "HUMAN_NEEDED.txt")
            if os.path.isfile(hn):
                self._say("navgo: REFUSED: legacy %s exists" % hn)
                return 3

            # 4. Stop barwatch.exe via BARWATCH_STOP (exit 4)
            self._ensure_bw_stop(first=True)
            bw_deadline = self.clock() + BW_STOP_TIMEOUT_S
            bw_gone = False
            while True:
                if self._cancelled():
                    return self._abort_with_log(None, stamp)
                bw_st = self._check_running("barwatch.exe")
                if bw_st is None:
                    return 9
                if not bw_st:
                    bw_gone = True
                    break
                if not os.path.exists(self._bw_stop):
                    self._ensure_bw_stop()
                if self.clock() >= bw_deadline:
                    break
                self.sleep(0.25)
            if not bw_gone:
                self._say("navgo: REFUSED: barwatch.exe did not end (BARWATCH_STOP left in place)")
                return 4

            # 5. Capture FPS check >= 12/s (exit 5)
            rc_fps, out_fps = self.capture_fn("navchar:%s;fpstest:1" % self.char_hash)
            if rc_fps == 130 or self._cancelled():
                return self._abort_with_log(None, stamp)
            matches = RX_CAPTURE_RATE.findall(out_fps or "")
            fps_ok = False
            fps_text = "not read"
            if rc_fps == 0 and len(matches) == 1:
                m0 = RX_CAPTURE_RATE.search(out_fps or "")
                fps_text = m0.group(0) if m0 else "ok"
                fps_int = int(matches[0][1])
                fps_ok = fps_int >= MIN_CAPTURE_FPS
            if not fps_ok:
                bwr = self._release_bw_if_made()
                self._say("navgo: REFUSED: capture rate %s (BARWATCH_STOP %s)" % (fps_text, bwr))
                return 5

            # 6. Backup targets.tsv + second bwrace check
            tgt_p = os.path.join(self.wh, "data", "nav", str(self.map_id), "targets.tsv")
            if os.path.isfile(tgt_p):
                bak_p = os.path.join(self.wh, "data", "nav", str(self.map_id), "targets_before_%s.bak" % stamp)
                try:
                    shutil.copy2(tgt_p, bak_p)
                except OSError:
                    pass

            bw2_st = self._check_running("barwatch.exe")
            if bw2_st is None:
                return 9
            if not os.path.exists(self._bw_stop) or bw2_st:
                self._ensure_bw_stop()
                bw2_deadline = self.clock() + BW_STOP_TIMEOUT_S
                bw2_gone = False
                while True:
                    if self._cancelled():
                        return self._abort_with_log(None, stamp)
                    if not os.path.exists(self._bw_stop):
                        self._ensure_bw_stop()
                    st2 = self._check_running("barwatch.exe")
                    if st2 is None:
                        return 9
                    if not st2:
                        bw2_gone = True
                        break
                    if self.clock() >= bw2_deadline:
                        break
                    self.sleep(0.25)
                if not bw2_gone:
                    self._say("navgo: REFUSED: barwatch.exe did not end (BARWATCH_STOP left in place)")
                    return 4

            if self._cancelled():
                return self._abort_with_log(None, stamp)

            # A manual stop may have been placed during the capture checks.
            if os.path.exists(self._stop_flag):
                self._say("navgo: REFUSED: %s exists; nothing sent" % self._stop_flag)
                self._release_bw_if_made()
                return 3

            # 7. Launch navdrive.py directly (NO Git Bash!) with 50 ms cancel watch
            if not self._bw_identity():
                self._say("navgo: REFUSED: BARWATCH_STOP missing or invalid after monitor check")
                return 4
            checks_s = int(round(self.clock() - t0))
            launch_ts = time.strftime("%Y-%m-%d %H:%M:%S")
            with open(log_path, "w", encoding="utf-8", newline="\n") as lf:
                lf.write("start %s navdrive %s (navgo: checks took %d s; %s)\n" % (
                    launch_ts, " ".join(str(a) for a in drive_args), checks_s, fps_text
                ))
            self._say("navgo: checks took %d s (%s); starting: navdrive.py --map %d %s" % (
                checks_s, fps_text, self.map_id, " ".join(str(a) for a in drive_args)
            ))

            drv_env = dict(self.env)
            drv_env.pop("NAVGO_MENU_BW_TOKEN", None)
            self._collect_unverified = False
            self._last_descendant_state = "exited"
            if self._cancelled():
                return self._abort_with_log(log_path, stamp)
            if os.path.exists(self._stop_flag):
                self._say("navgo: REFUSED: %s exists; nothing sent" % self._stop_flag)
                self._release_bw_if_made()
                return 3
            if not self._bw_identity():
                self._say("navgo: REFUSED: BARWATCH_STOP lost during launch logging")
                with open(log_path, "a", encoding="utf-8", newline="\n") as lf:
                    lf.write("navgo: REFUSED: BARWATCH_STOP lost before launch\n")
                    lf.write("exit=4 %s\n" % time.strftime("%H:%M:%S"))
                return 4
            proc = self.launch_driver_fn(log_path, drive_args, drv_env)
            proc_pid = getattr(proc, "pid", None)
            if sys.platform == "win32" and isinstance(proc_pid, int) and proc_pid > 0:
                job = _WinProcessJob()
                job.assign_proc(proc)
            proc_safe_gone = False
            # Publish the stop before potentially slow descendant enumeration.
            cancel_sent = self._cancelled()
            cancel_sent_at = self.clock() if cancel_sent else None
            if cancel_sent:
                self._signal_stop()
            tracked_kids = self._collect_child_pids(proc)
            if job is not None and job.attached:
                jp0 = job.live_pids(exclude_pid=proc_pid)
                if jp0 is None:
                    self._collect_unverified = True
                else:
                    tracked_kids |= jp0
            term_sent = False
            kill_sent = False
            reap_until = None

            while proc.poll() is None:
                if not cancel_sent and self._cancelled():
                    cancel_sent = True
                    cancel_sent_at = self.clock()
                if cancel_sent:
                    # Retry a transient failure or disappearance, even if the first
                    # stop came from the menu. Never truncate another writer's flag.
                    self._signal_stop()
                    if reap_until is not None and self.clock() >= reap_until:
                        break
                    tracked_kids |= self._collect_child_pids(proc)
                    if job is not None and job.attached:
                        jp_l = job.live_pids(exclude_pid=proc_pid)
                        if jp_l is None:
                            self._collect_unverified = True
                        else:
                            tracked_kids |= jp_l
                    elapsed_c = self.clock() - cancel_sent_at
                    # The driver can exit while its children are being enumerated.
                    if proc.poll() is not None:
                        break
                    if not term_sent and elapsed_c >= CANCEL_GRACE_S:
                        term_sent = True
                        self._terminate_tree(proc, tracked_kids, force=False, job=job)
                        if proc.poll() is not None:
                            break
                    elif not kill_sent and elapsed_c >= CANCEL_KILL_S:
                        kill_sent = True
                        self._terminate_tree(proc, tracked_kids, force=True, job=job)
                        reap_until = self.clock() + CANCEL_REAP_S
                        if proc.poll() is not None:
                            break
                self.sleep(CANCEL_POLL_S)

            # Fast parent exit between polls: re-check cancel signal & collect late-spawned
            # children (including orphaned real processes still tracked by the Windows Job Object).
            if not cancel_sent and self._cancelled():
                cancel_sent = True
            if cancel_sent:
                # The parent can finish between polls while an executor still needs
                # the stop request. Keep it in place through the final verification.
                self._signal_stop()
            tracked_kids |= self._collect_child_pids(proc)
            if job is not None:
                if job.attached:
                    jp_end = job.live_pids(exclude_pid=proc_pid)
                    if jp_end is None:
                        self._collect_unverified = True
                    else:
                        tracked_kids |= jp_end
                elif cancel_sent or os.path.exists(self._stop_flag):
                    # Real Windows driver could not be placed in a Job Object and stop/cancel
                    # occurred: cannot prove no orphaned child survived after parent exit.
                    self._collect_unverified = True

            # Ensure all descendant executors are PROVEN exited BEFORE clearing stop/BARWATCH flags.
            # Only force-kill if we already escalated past CANCEL_GRACE_S / CANCEL_KILL_S; if the
            # parent exited early on its own, wait gracefully so a child releasing keys isn't killed
            # mid-cleanup, and fail closed (131) if it is still running after timeout_s.
            kids_gone = proc.poll() is not None and self._wait_descendants_gone(
                tracked_kids,
                force_kill=(term_sent or kill_sent),
                timeout_s=0.45,
                job=job,
                exclude_pid=proc_pid,
            )
            cancel_sent = cancel_sent or self._cancelled()
            proc_safe_gone = (
                (proc.poll() is not None)
                and bool(kids_gone)
                and (not self._collect_unverified)
            )

            rc = proc.returncode
            fh = getattr(proc, "_navsup_log_fh", None)
            if fh is not None:
                try:
                    fh.close()
                except Exception:
                    pass

            if not proc_safe_gone:
                # Fail closed: retain nav_stop.flag AND BARWATCH_STOP, do NOT emit clean exit=,
                # and return EXIT_CANCEL_UNVERIFIED (131) so navmenu keeps shared stop protection.
                pending_state = (
                    "driver_alive" if proc.poll() is None
                    else (
                        self._last_descendant_state
                        if self._last_descendant_state != "exited"
                        else "unverified"
                    )
                )
                held = self._signal_stop()
                if not os.path.isfile(self._bw_stop):
                    try:
                        self._ensure_bw_stop()
                    except OSError:
                        pass
                details = "nav_stop.flag %s, BARWATCH_STOP %s" % (
                    "retained" if held else "unavailable",
                    "retained" if os.path.isfile(self._bw_stop) else "unavailable",
                )
                pending_line = "navgo: STOP_PENDING state=%s (%s)" % (pending_state, details)
                try:
                    with open(log_path, "a", encoding="utf-8", newline="\n") as lf:
                        lf.write(pending_line + "\n")
                        lf.flush()
                except OSError:
                    pass
                self._say(pending_line)
                return EXIT_CANCEL_UNVERIFIED

            # Disk-log-first & lock/flag release BEFORE any console output!
            self._cleanup_rec_flag()
            with open(log_path, "a", encoding="utf-8", newline="\n") as lf:
                lf.write("exit=%d %s\n" % (rc, time.strftime("%H:%M:%S")))
                lf.flush()

            bww = self._release_bw_if_made()

            # Optional post-walk read-only recorder when not cancelled
            if start_recorder and rc != 130 and not cancel_sent and not os.path.exists(self._stop_flag):
                self.launch_rec_fn(stamp, log_path)

            whole_s = int(round(self.clock() - t0))
            self._say("navgo: driver exit %d; BARWATCH_STOP %s; whole run %d s" % (rc, bww, whole_s))
            return 130 if (rc == 130 or cancel_sent) else 0
        finally:
            if job is not None:
                job.close()
            if proc_safe_gone:
                self._cleanup_rec_flag()
            if self._owns_console:
                self.console.close(timeout_s=0.15)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2:
        sys.stderr.write("usage: nav_supervisor.py <log_name> <navdrive args...>\n")
        return 9
    log_name = args[0]
    drive_args = args[1:]
    sup = NavSupervisor()
    rc = sup.run(log_name, drive_args)
    if getattr(sup.console, "blocked", False):
        # Avoid CPython Py_FinalizeEx deadlocking on a frozen sys.stdout pipe
        os._exit(rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
