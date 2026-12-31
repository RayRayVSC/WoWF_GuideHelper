"""Cancellation of a foreground menu order while it reads or computes map data."""
import _thread
import math
import os
import signal
import threading
import time


class _StopReading(BaseException):
    """Bypass the cache reader's ordinary 'corrupt cache, rebuild' exception handler."""


class MenuStop:
    def __init__(self, flag, stopped):
        self.flag = flag
        self.order_flag = os.environ.get("NAVGO_MENU_CANCEL_FILE")
        self.source = flag
        self.stopped = stopped
        self.latched = False
        self.pressure = None
        self._map_state = None
        self._notified = False
        self._timing = None
        self._unwind = None
        self._reported = False

    def requested(self):
        if not self.latched:
            if self.order_flag and os.path.isfile(self.order_flag):
                self.source = self.order_flag
                self.latched = True
            elif os.path.isfile(self.flag):
                # A slow negative stat may return after a concurrent reader
                # has already seen either marker. Never clear that stop.
                self.latched = True
        return self.latched

    def check(self):
        if self.requested():
            if self.pressure:
                raise self.stopped(self.pressure)
            raise self.stopped("menu stop file (%s)" % self.source)

    def _stop_read(self):
        # Only probe an order that already holds the heavy builder claim.
        # Never interrupt a writer, a lock transfer, or an executor call.
        if self.requested() or self._map_state is None or not self._map_state.get("heavy"):
            return self.latched
        import navsnap
        reserve = navsnap.LEARN_ABORT_FREE_GB
        try:
            free = navsnap._free_gb()
        except (OSError, ValueError, OverflowError, MemoryError):
            free = None
        known = isinstance(free, (int, float)) and math.isfinite(free) and free >= 0.
        if known and free >= reserve:
            return self.latched
        if not self.latched:
            available = "%.2f GiB" % free if known else "unknown"
            self.pressure = ("map memory guard: available %s, reserve %.1f GiB; "
                             "keeping the last checkpoint" % (available, reserve))
            self.latched = True
        return True

    def _halt(self, stage):
        if not self._stop_read():
            return False
        if (self._timing is None and self._map_state is not None and self._map_state.get("heavy")):
            self._timing = (stage, time.monotonic())
        return True

    def read(self, func, *args, _stop_stage="restore", **kwargs):
        """Interrupt only discardable reads/computation. Writers, locks and the executor unwind normally."""
        if self._halt(_stop_stage):
            self.check()
        # Menu navdrive runs its initial build on the main thread. A background
        # build may only observe the marker at a phase boundary.
        if threading.current_thread() is not threading.main_thread():
            result = func(*args, **kwargs)
            if self._halt(_stop_stage):
                self.check()
            return result
        done = threading.Event()
        fired = threading.Event()
        previous = signal.getsignal(signal.SIGINT)

        def reading():
            return func(*args, **kwargs)

        def interrupt(signum, frame):
            if fired.is_set():
                # A delayed delivery must not interrupt cleanup or a subsequent write.
                while frame is not None:
                    if frame.f_code is reading.__code__:
                        self._unwind = time.monotonic()
                        raise _StopReading()
                    frame = frame.f_back
            elif callable(previous):
                previous(signum, frame)
            elif previous != signal.SIG_IGN:
                signal.default_int_handler(signum, frame)

        def watch():
            while not done.wait(.1):
                if self._halt(_stop_stage) and not done.is_set():
                    fired.set()
                    _thread.interrupt_main()
                    return

        watcher = threading.Thread(target=watch, name="menu-map-stop", daemon=True)
        signal.signal(signal.SIGINT, interrupt)
        try:
            watcher.start()
            try:
                result = reading()
            except _StopReading:
                pass
        finally:
            done.set()
            if watcher.ident is not None:
                watcher.join()
            signal.signal(signal.SIGINT, previous)
        if self._halt(_stop_stage):
            self.check()
        return result

    def _prime(self, m, original):
        # NavMap.build copies the deduplication state *after* _build returns.
        # Keep the same non-blocking writer lock and the same observation
        # algorithm. Only a private, discardable copy may be interrupted.
        if self._map_state is None or not self._map_state.get("heavy"):
            return original()
        if self._halt("observations"):
            self.check()
        if not getattr(m, "obs_dedup_enabled", True):
            return
        lock = m._obs_lock()
        if not lock.acquire(False):
            return
        try:
            # There is no executor, I/O, or persistent writer in this pass.
            # The normal _obs_prime reads the fold cache and fills only
            # missing entries. Its lock and destination belong to the copy.
            staged = object.__new__(type(m))
            staged._fold_cache = vars(m).get("_fold_cache")
            staged._obs_dedup = dict(vars(m).get("_obs_dedup") or {})
            self.read(staged._obs_prime, _stop_stage="observations")
            m._obs_dedup = staged._obs_dedup
        finally:
            lock.release()

    def attach(self, m):
        # The compact planner calls its own build/ensure methods, bypassing
        # the legacy instance hooks below. Pass it the same latched order.
        engine = vars(m).get("_corridor_engine")
        if engine is not None:
            engine.menu_stop = self
        # Instance methods are excluded from the compact snapshot signature. No
        # reader may publish the partially loaded/computed graph on interruption.
        read_cache, compute, build = m.load_build_cache, m._build, m.build
        m.load_build_cache = lambda *a, **kw: self.read(read_cache, *a, **kw)
        m._build = lambda *a, **kw: self.read(compute, *a, _stop_stage="compute", **kw)

        def checked_build(*args, **kwargs):
            try:
                self.check()
                result = build(*args, **kwargs)
                if self._halt("return"):
                    self.check()
                return result
            finally:
                if self.latched:
                    m.built = False
                    m._build_incomplete = True
                    m.build_cache_autosave = False
                    if self.pressure and not self._notified:
                        self._notified = True
                        import navsnap
                        navsnap._say(m, "stopped: " + self.pressure)
                    if self._timing is not None and not self._reported:
                        # Only the owner reports, after the build and its
                        # rollback. No logging from the watcher or handler.
                        self._reported = True
                        stage, when = self._timing
                        now = time.monotonic()
                        unwind = "n/a" if self._unwind is None else "%.3f s" % (now-self._unwind)
                        import navsnap
                        navsnap._say(m, "menu map stop: stage=%s reason=%s detected_to_return=%.3f s unwind=%s" %
                                     (stage, "pressure" if self.pressure else "marker", now-when, unwind))

        m.build = checked_build
        snap = m.__dict__.get("_snap")
        if snap is not None:
            snap["menu_stop"] = self
            if getattr(m, "mapid", None) == 1453:
                self._map_state = snap
                import navmap
                if type(m) is navmap.NavMap and "_obs_prime" not in vars(m):
                    prime = m._obs_prime
                    m._obs_prime = lambda: self._prime(m, prime)
