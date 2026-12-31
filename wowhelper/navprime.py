"""Single-order read-ahead during menu preflight. No map build, attachment or game I/O."""
import gc
import math
import os
import re
import time

_pending = None
MAX_SIZE = 384 << 20


def consume(path, size, crc):
    """Called only after the normal reader checks its own current file and CRC."""
    global _pending
    if _pending is None:
        return None
    if os.path.basename(path) not in ("small.pkl", "walk_ready.pkl"):
        return None
    key, value, when = _pending
    _pending = None
    if (os.path.abspath(path), size, crc) != key or not 0 <= time.monotonic()-when <= 20:
        return None
    return value


def prepare(m, early_grid=False):
    """Retain only an object whose generation the normal reader must still select."""
    global _pending
    _pending = None
    import navsnap as ns
    import navready
    free = ns._free_gb()
    if m.mapid != 1453 or free is None or not math.isfinite(free) or free < ns.LEARN_ABORT_FREE_GB+2:
        return
    folder, meta, reason = ns.current(m)
    if reason or meta.get("format") != ns.SHARED_GROUND_FORMAT:
        return
    if not ns.why_stale(m, folder, meta, include_builder=False):
        path = os.path.join(folder, "small.pkl")
        size, crc = meta["files"]["small.pkl"], meta["crc"]["small.pkl"]
    else:
        try:
            marker = navready.read_marker(m)
        except (OSError, ValueError):
            marker = None
        if marker and navready.validate(m, marker, None):
            path = os.path.join(ns.cache_dir(m), navready.SMALL)
            size, crc = marker["small"]
        else:
            import navstreetview
            if free < ns.LEARN_ABORT_FREE_GB + 4 or not navstreetview.can_prime(m, folder, meta):
                return
            path = os.path.join(folder, "small.pkl")
            size, crc = meta["files"]["small.pkl"], meta["crc"]["small.pkl"]
    if not 0 < size <= MAX_SIZE:
        return
    # Import the mapping backend before the larger Python containers exist.
    # The compact graph will need NumPy after the stationary checks.
    if meta.get("adj_entries", 0) > ns.SMALL_REACH_EDGES:
        import numpy
        try:
            import scipy.sparse.csgraph
        except ImportError:
            pass
    if early_grid:
        import navfloor
        try:
            navfloor.prepare_grid()
        except (OSError, RuntimeError):
            pass
    restore = gc.isenabled()
    gc.disable()
    try:
        data = ns.read_checked_pickle(path, size, crc)
        if isinstance(data, dict):
            _pending = (os.path.abspath(path), size, crc), data, time.monotonic()
    finally:
        if restore:
            gc.enable()


def fresh(stamp):
    # Windows Python and Git Bash can report the same instant one clock
    # tick apart. Wait for the local clock to catch up, never accept a
    # future stamp or extend the original deadline.
    age = int(time.time()*1000)-stamp
    if -20 <= age < 0:
        time.sleep(0.021)
        age = int(time.time()*1000)-stamp
    return 0 <= age <= 2000


def wait_for_release(args, pipe):
    # Log name and arguments are fixed before checking the HUD. The pipe
    # authorizes this invocation only and cannot supply any driver arguments.
    global _pending
    _pending = None
    if len(args) < 5 or args[1:4] != ["--map", "1453", "visit"] or not re.fullmatch("[0-9]+", args[4]):
        return False
    name = args[0]
    stop = os.environ.get("NAVGO_MENU_CANCEL_FILE")
    if (not re.fullmatch(r"menu_visit_"+args[4]+r"_[0-9]+_[0-9]+\.txt", name)
            or not stop or os.path.exists(stop)):
        return False
    began = time.monotonic()
    try:
        import navmap
        model = navmap.NavMap(1453, create=False)
        if args[4] in ("211033","270581") and args[5:] == ["--shot","--keep-window"]:
            prepare(model, early_grid=True)
        else:
            prepare(model)
    except Exception:
        # A failed pre-read must not replace any normal reader or live check.
        _pending = None
    prepared = time.monotonic()-began
    expected = ("start "+name+" ").encode("ascii")
    message = pipe.readline(256)
    payload = message[len(expected):]
    # Git Bash can inherit an append handle with the file position it had
    # when the reader was first launched. Section 7 has since written the
    # launch record via a separate handle. Seek past it before any output.
    import sys, stat
    try:
        fd = sys.stdout.fileno()
        if stat.S_ISREG(os.fstat(fd).st_mode):
            sys.stdout.flush()
            os.lseek(fd, 0, os.SEEK_END)
    except (OSError, ValueError, AttributeError):
        pass
    if (not message.startswith(expected) or not re.fullmatch(rb"[0-9]{13}\n", payload)
            or not fresh(int(payload))
            or os.path.exists(stop) or time.monotonic()-began > 30):
        _pending = None
        if "navfloor" in sys.modules:
            sys.modules["navfloor"].discard()
        if message:
            print("stopped: preflight cancelled or release no longer current; no driver commands sent", flush=True)
        return False
    if _pending is not None:
        print("menu preflight: compact data prepared in %.3f s; released after %.3f s; validation pending" %
              (prepared, time.monotonic()-began), flush=True)
    return True
