"""Read-only Stormwind startup estimate for the menu confirmation page."""
import datetime as dt
import io
import math
from pathlib import Path
import pickle
import re


MAP = 1453
TRAVEL_GO = {"tram_hand/menu_tram_to_ironforge.sh", "elwynn_hand/to_goldshire_r28.sh",
             "darkshore_trip.py"}
GO_BUILD = re.compile(r"first: cache load ([\d.]+) s \([^\n]*?\), graph \w+, build ([\d.]+) s, other ([\d.]+) s")
STAMP = r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)"
REJECTED = re.compile(r"^" + STAMP + r" compact map: not used \(", re.M)
TARGET = re.compile(r"^" + STAMP + r" next target \d+ ", re.M)


def changed_small_prefix(m, original, changed):
    """Use CRCs from the same saved inputs as this snapshot. Never scan a large log in the menu."""
    import navsnap_delta
    watch = {"walked.tsv", "open.tsv", "mmwater.tsv", "void.tsv"} & changed
    budget = 65536
    watch = sorted(n for n in watch if n in original and 0 < original[n][0] <= budget)
    if not watch:
        return False
    try:
        with open(m.cache_path(), "rb") as f:
            header = navsnap_delta.CacheHeaderReader(io.BytesIO(f.read(budget))).load()
        saved = {name: (size, stamp) for name, size, stamp in header["inputs"]}
        if header["key"] != m._cache_key() or saved != original:
            return False
        for name in watch:
            size, crc = header["guards"].get(name, (None, None))
            if size == original[name][0] and size <= budget and type(crc) is int:
                budget -= size
                if m._prefix_crc(m.path(name), size) != crc:
                    return True
    except (OSError, EOFError, AttributeError, KeyError, IndexError, TypeError, ValueError,
            OverflowError, pickle.PickleError):
        pass
    return False


def full_map_expected(navroot, env):
    return full_map_for_notice(navroot, env) is not None


def full_map_for_notice(navroot, env):
    """Return the same unbuilt map inspected for the ETA when fallback is expected."""
    # Importing the driver registers the same non-map input exclusions used by the planner.
    import navdrive
    import navmap

    root = Path(navroot)
    folder = root / str(MAP)
    if not folder.is_dir() or root.resolve() != Path(navmap.NAVROOT).resolve():
        return None
    setting = env.get("NAVDRIVE_COMPACT_MAP", "").strip().lower()
    if setting in ("0", "off", "false", "no") or (
            setting not in ("1", "on", "true", "yes") and not navmap.nav_config_flag("compact_map", False)):
        return None
    m = navmap.NavMap(MAP, mapdir=str(folder), create=False)
    m.build_cache_autosave = False
    return m if _needs_full_map(m, env) else None


def _needs_full_map(m, env):
    import navsnap
    directory, meta, stale = navsnap._snapshot_for_order(m, None)
    if stale is None:
        return False
    if env.get("NAVDRIVE_INCREMENTAL_SNAPSHOT") == "1" and meta:
        import navsnap_delta
        # An incremental reader can use a stale base even when the canonical checkpoint
        # changed. Its admission check can read large prefixes. Leave that to departure.
        if (navsnap_delta.FILENAME in meta.get("files", {}) and
                navsnap.why_stale(m, directory, meta, check_inputs=False, verified_cache=navsnap.cache_stat(m)) is None):
            original = {name: (size, stamp) for name, size, stamp in meta["inputs"]}
            signature = m._input_sig()
            inputs = {name: (size, stamp) for name, size, stamp in signature}
            changed = {name for name in original.keys() | inputs.keys() if original.get(name) != inputs.get(name)}
            if "nogo.tsv" in changed:
                from navshape_delta import expected
                if not expected(m, meta):
                    return True
            if changed and changed <= navsnap_delta.LOCAL_INPUTS and all(
                    name in inputs and inputs[name][0] >= original.get(name, (0, None))[0] for name in changed):
                cache = navsnap.cache_stat(m)
                if not navsnap.cache_fits(meta, cache):
                    # The actual reader examines only a restricted 64 KiB header here.
                    plan = navsnap_delta.checkpoint_plan(m, original, signature) if cache else None
                    if plan is None:
                        return True
                    minimum = (navsnap_delta.INTERMEDIATE_SMALL_CACHE_BYTES if plan
                               else navsnap_delta.MATCHED_SMALL_CACHE_BYTES)
                    return cache[0] <= minimum
                return changed_small_prefix(m, original, changed)
    return True


def memory_estimate(m):
    """Advisory only. Use file sizes and the OS available-memory counter, without opening the checkpoint."""
    import navsnap
    signature = m._input_sig()
    if not signature or any(size is None for _, size, _ in signature):
        return None
    cache = navsnap.cache_stat(m)
    scale = max(sum(size for _, size, _ in signature) / navsnap.STORMWIND_INPUT_BYTES,
                cache[0] / navsnap.STORMWIND_CACHE_BYTES if cache else 0.)
    if scale <= 0:
        return None
    free = navsnap._free_gb()
    if free is None or not math.isfinite(free) or free < 0:
        return None
    # The 12/11 Karrina foreground visit peaked at 36.59 GiB. This estimate belongs
    # to the confirmation page; the driver's admission policy is independent.
    peak = 37.0 * scale
    reserve = navsnap.LEARN_ABORT_FREE_GB
    return dict(peak=peak, available=free, reserve=reserve, total=peak + reserve)


def recent_rows(ledger):
    # The ledger is append-only. Bound preview reads even after years of walks.
    with Path(ledger).open("rb") as stream:
        header = stream.readline(4096).decode("utf-8-sig").rstrip().split("\t")
        start = stream.tell()
        stream.seek(0, 2)
        size = stream.tell()
        if size - start > 65536:
            stream.seek(size - 65536)
            stream.readline(65536)
        else:
            stream.seek(start)
        tail = stream.read(65536).splitlines()
    # navmenu.append_tsv replaces embedded tabs and newlines before writing each row.
    for raw in reversed(tail):
        yield dict(zip(header, raw.decode("utf-8", errors="replace").split("\t")))


def driver_sample(path):
    with path.open("rb") as stream:
        head = stream.read(32768).decode("utf-8", errors="replace")
        rejected = REJECTED.search(head)
        if not rejected or ";walk2:" in head[:rejected.start()]:
            return None
        first_target = TARGET.search(head, rejected.end())
        if first_target:
            return (dt.datetime.fromisoformat(first_target[1]) - dt.datetime.fromisoformat(rejected[1])).total_seconds()
        stream.seek(max(0, stream.seek(0, 2) - 32768))
        timing = GO_BUILD.search(stream.read(32768).decode("utf-8", errors="replace"))
        return sum(map(float, timing.groups())) if timing else None


def recent_seconds(paths, now):
    logs = Path(paths.logs)
    checks = 0
    for row in recent_rows(paths.runs_file(False)):
        if row.get("map_id") != "1453" or row.get("action") not in ("go", "visit", "travel"):
            continue
        label = row.get("log_name") or ""
        try:
            end = dt.datetime.fromisoformat(row["t_end"])
            date = dt.datetime.fromisoformat(row["t_start"])
        except (TypeError, ValueError, KeyError):
            continue
        if not dt.timedelta() <= now - end <= dt.timedelta(days=7):
            continue
        if checks >= 8:
            break
        if re.fullmatch(r"menu_(?:visit|go|handgo)_\d+_\d{4}_\d{6}\.txt", label):
            path = logs / label
            checks += 1
        elif re.fullmatch(r"menu_travel_tram_\d{4}_\d{6}\.txt", label):
            # The wrapper names its actual child at the script's start, after confirmation.
            checks += 1
            try:
                with (logs / label).open("rb") as stream:
                    start = re.search(rb"(?m)^(\d\d:\d\d:\d\d) start: tram to Ironforge", stream.read(2048))
            except OSError:
                continue
            if not start:
                continue
            try:
                clock = dt.time.fromisoformat(start[1].decode("ascii"))
            except ValueError:
                continue
            started = dt.datetime.combine(date.date(), clock)
            if started < date:
                started += dt.timedelta(days=1)
            if not date <= started <= min(end, date + dt.timedelta(minutes=2)):
                continue
            path = logs / ("tramtrip_go_" + started.strftime("%m%d_%H%M%S") + ".txt")
        else:
            continue
        try:
            seconds = driver_sample(path)
        except (OSError, ValueError):
            seconds = None
        if seconds is not None and 0 < seconds < 86400:
            return max(1, round(seconds))
    return None
