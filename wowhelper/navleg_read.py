"""Speculatively decode the immutable builder on long legs before a levels-zone replan."""
from contextlib import contextmanager
import gc
import io
import os
import pickle
import threading
import time

import navmap
import navsnap


START_DELAY = 2.0
MIN_LEG_YD = 400.0
KEY = "walk_builder"


def eligible(m, path, leg, length):
    snap = vars(m).get("_snap") or {}
    if (m.mapid != 1453 or length < MIN_LEG_YD or not path or not snap.get("attached")
            or snap.get("heavy") or KEY in snap or m.build_held() or not m.built
            or os.environ.get("NAVDRIVE_MENU_HANDOFF") != "1"
            or os.environ.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") != "1"
            or os.environ.get("NAVMAP_FULL_BUILD") == "1"):
        return False
    rest = navmap.rest_after_leg(m, path, leg)
    # leg_news also asks for a fresh plan when the completed leg was
    # inside a levels zone, including a departure from a tower onto a
    # plain street. Reading the immutable builder is speculative only.
    if not rest or len(rest) < 2:
        return False
    return any(q.get("zone") for q in rest[1:]) or any(q.get("zone") for q in leg)


class _Reader(io.BufferedReader):
    """Bound an early stop to one pickle frame or checksum block, including an early executor return."""
    def check(self):
        if self.ending.is_set():
            raise InterruptedError()
        if time.monotonic() >= self.next_check:
            self.next_check = time.monotonic() + .1
            if ((self.stop and self.stop.requested()) or
                    not navsnap._builder_fits_memory(navsnap.LEARN_ABORT_FREE_GB)):
                raise InterruptedError()

    def read(self, size=-1):
        self.check()
        return super().read(size)

    def readinto(self, data):
        self.check()
        return super().readinto(data)

    def readline(self, size=-1):
        self.check()
        return super().readline(size)


def _stamp(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _decode(path, size, crc, ending, stop):
    with _Reader(io.FileIO(path, "rb")) as f:
        f.ending, f.stop, f.next_check = ending, stop, 0.
        before = _stamp(os.fstat(f.fileno()))
        if before[2] != size or navsnap._stream_crc(f) != crc:
            return None
        f.seek(0)
        enabled = gc.isenabled()
        try:
            gc.disable()
            payload = pickle.load(f)
            # Use the map's normal collection policy while the external executor
            # is still busy. Otherwise the collector scans this graph again at
            # the boundary, just before the next plan.
            f.next_check = 0.
            f.check()
            navmap.gc_after_build()
            f.next_check = 0.
        finally:
            if enabled:
                gc.enable()
        f.check()
        if _stamp(os.fstat(f.fileno())) == before:
            return (path, size, crc, before), payload
    return None


def _stage(m, ending, result):
    """Never wait for an owner, cancel a learner, call a build or modify map products."""
    import navsnap_delta
    if ending.wait(START_DELAY):
        return
    acquired = False
    try:
        folder, meta, why = navsnap.current(m)
        if why or folder != m._snap["attached"]["folder"] or not navsnap.cache_fits(meta, navsnap.cache_stat(m)):
            return
        required = navsnap._mapped_refresh_budget(m, folder, meta, navsnap.LEARN_MIN_FREE_GB,
                                                   navsnap.LEARN_ABORT_FREE_GB)
        if not navsnap._builder_fits_memory(required) or ending.is_set():
            return
        if not navsnap.take_lock(m, "order"):
            return
        acquired = True
        if (navsnap._exclusive_claims.get(navsnap._lock_path(m)) is not m._snap["_claim_token"]
                # The active executor is ours. Check map processes as in the foreground order.
                or navsnap.rivals((), min_gb=0.)
                or ending.is_set() or not navsnap._builder_fits_memory(required)):
            return
        name = navsnap_delta.FILENAME
        data = _decode(os.path.join(folder, name), meta["files"][name], meta["crc"][name],
                       ending, m._snap.get("menu_stop"))
        if data is not None and not ending.is_set():
            result.append(data)
    except Exception as exc:
        # No new recovery path here. The ordinary loader will perform all checks at the next build.
        result.clear()
        if not isinstance(exc, InterruptedError):
            ending.reason = type(exc).__name__
    finally:
        if acquired and not result:
            navsnap._release_unused_claim(m)


@contextmanager
def during_walk(m, path, leg, length):
    snap = vars(m).get("_snap")
    if snap is not None:
        snap.pop("street_leg", None)
    if not eligible(m, path, leg, length):
        yield
        return
    ending = threading.Event()
    result = []
    worker = threading.Thread(target=_stage, args=(m, ending, result), name="nav-leg-read", daemon=True)
    try:
        worker.start()
    except RuntimeError:
        yield
        return
    ok = False
    try:
        yield
        ok = True
    finally:
        ending.set()
        worker.join()
        # Reuse of an existing street depends on the actual new observations, not
        # on whether the speculative decoder won its race with the executor.
        if ok:
            # Preserve the old scope of the duplicate-street optimization.
            # A departure alone must not authorize omitting parallel edges.
            rest = navmap.rest_after_leg(m, path, leg)
            if rest and any(q.get("zone") for q in rest[1:]):
                m._snap["street_leg"] = True
        if result:
            m._snap[KEY] = result.pop()
            if ok:
                navsnap._say(m, "compact map: decoded builder while walking a route with a levels zone")
            else:
                discard(m)
        elif getattr(ending, "reason", None):
            navsnap._say(m, "compact map: skipped speculative read (%s)" % ending.reason)


@contextmanager
def collect_new_products(m):
    """Trim temporary objects before the ordinary post-build collection check.

    The prefetched graph already passed gc_after_build. The last step of a
    successful build is _obs_prime. Collect just the young generation there so
    that transient tuples do not trigger another scan of the entire city.
    NavMap still applies its normal full collection policy in its finally block.
    """
    prior = vars(m).get("_obs_prime")
    prime = m._obs_prime

    def finish():
        result = prime()
        gc.collect(0)
        return result

    try:
        m._obs_prime = finish
        yield
    finally:
        if prior is None:
            vars(m).pop("_obs_prime", None)
        else:
            m._obs_prime = prior


def discard(m):
    snap = vars(m).get("_snap") or {}
    if KEY in snap:
        del snap[KEY]
        if not snap.get("heavy"):
            navsnap._release_unused_claim(m)


def take(m, path, size, crc):
    # The caller still checks eligibility, memory, live inputs, checkpoint, graph and observation prefixes.
    snap = vars(m).get("_snap") or {}
    saved = snap.pop(KEY, None)
    if saved is not None and snap.get("heavy") and saved[0] == (path, size, crc, _stamp(os.stat(path))):
        navsnap._say(m, "compact map: using builder decoded during walk")
        return saved[1]
    return None
