"""Passive telemetry for long gaps in the live walking menu. Never touches the game."""
from collections import deque
from contextlib import contextmanager
import datetime
import hashlib
import json
import math
import os
from os.path import normcase
from pathlib import Path
import re
import threading
import time
import uuid

try:
    import navpausetram as tram
except ImportError:
    # Preserve ordinary CSV reporting during a partial install or rollback.
    tram = None

LIMIT = 20.
LIST_NAME = "\u672a\u4feeBug\u6e05\u55ae.md"
HEADER = ("# \u8d70\u8def\u7a0b\u5f0f\u672a\u4fee Bug \u6e05\u55ae\n\n"
          "\u6b63\u5f0f\u9078\u55ae\u57f7\u884c\u4e2d\uff0c\u9023\u7e8c\u8d85\u904e 20 \u79d2\u6c92\u6709\u89c0\u6e2c\u5230\u4f4d\u79fb\u5c31\u5217\u4e00\u7b46\u3002"
          "\u7f3a\u4e4f\u5ea7\u6a19\u6642\u50c5\u4ee3\u8868\u6c92\u6709\u4f4d\u79fb\u8b49\u64da\u3002\u884c\u7a0b\u6062\u5fa9\u4e0d\u4ee3\u8868\u5df2\u4fee\u5fa9\uff0c\u9a57\u6536\u5f8c\u518d\u52fe\u9078\u3002\n\n")
WRITE = threading.Lock()
TRACE = re.compile(r"(?:walk2_\d+|hudlog_.+|tram_instance_.+|taxi_.+)\.csv$", re.I)


EXIT = re.compile(rb"^exit=-?[0-9]{1,10} [0-9]{2}:[0-9]{2}:[0-9]{2}(?=\r?\n)", re.M)

BUILD_NOTE = re.compile(
    rb"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) "
    rb"(?:compact map: street view declined \(changed seed_suspect\)|"
    rb"menu map stop: stage=(compute|observations|restore|return) reason=(marker|pressure) "
    rb"detected_to_return=(\d{1,6}\.\d{3}) s unwind=(?:n/a|\d{1,6}\.\d{3} s))(?=\r?\n)", re.M)
BUILD_STAGE = {b"compute": "\u8a08\u7b97\u8def\u7db2", b"observations": "\u6574\u7406\u89c0\u6e2c",
               b"restore": "\u8b80\u53d6\u5feb\u53d6", b"return": "\u5efa\u5716\u8fd4\u56de"}


def _build_notes(data, s, now):
    # Only timestamped, complete records from the current order. An exit
    # code alone cannot distinguish the memory guard from a stop file.
    events = set(s.build_notes)
    for when, stage, reason, span in BUILD_NOTE.findall(data):
        try:
            at = datetime.datetime.fromisoformat(when.decode("ascii")).timestamp() - s.start
        except (ValueError, OSError, OverflowError):
            continue
        if at < s.since or at > now:
            continue
        if stage:
            why = ("\u89f8\u767c\u8a18\u61b6\u9ad4\u4fdd\u8b77" if reason == b"pressure" else
                   "\u5075\u6e2c\u5230\u4e2d\u6b62\u6a94")
            text = "%s\u6642%s\uff0c%s \u79d2\u5f8c\u7d50\u675f\u5efa\u5716" % (
                BUILD_STAGE[stage], why, span.decode("ascii"))
        else:
            text = "\u8fd1\u6c34\u8b66\u793a\u8b8a\u52d5\uff0c\u672a\u6cbf\u7528\u8857\u9053\u8def\u7db2"
        events.add((at, "stop" if stage else "water", text))
    # A bounded history for delayed movement. Re-reading the same tail
    # must not keep evicting and re-adding notes or rewriting the ledger.
    ordered = sorted(events)
    if len(ordered) > 16:
        ordered = ordered[:4] + ordered[-12:]
    if ordered != s.build_notes:
        s.build_notes = ordered
        s.dirty = True


MAP_CHANGE = re.compile(
    rb"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) HARD STOP \(mapchange\): "
    rb"hud shows map ([1-9]\d{0,6}), the driver works on map ([1-9]\d{0,6})(?=\r?\n)", re.M)


def log_tail(logs, name, confirmed):
    # A diagnostic only. A log can finish long before the launcher does.
    if not name or not re.fullmatch(r"[\w.-]+\.txt", name, re.I):
        return b""
    try:
        with (logs / name).open("rb") as f:
            st = os.fstat(f.fileno())
            # Windows' wall clock and file timestamps can round a simultaneous
            # sample to adjacent floats. Reject anything more than one step old.
            if st.st_mtime < math.nextafter(confirmed, -math.inf):
                return b""
            offset = max(0, st.st_size - 8192)
            f.seek(offset)
            data = f.read(8192)
    except OSError:
        return b""
    if offset:
        data = data.partition(b"\n")[2]
    return data


def log_diagnostics(logs, s, now):
    data = log_tail(logs, s.log, s.start)
    _build_notes(data, s, now)
    found = EXIT.findall(data)
    if found:
        s.detail("exit", "\u65e5\u8a8c\u5df2\u5beb " + found[-1].decode("ascii"))
    # A walk2 CSV supplies coordinates without a map. A later HUD mismatch
    # makes the assumed map uncertain, not proof of a move to the HUD map.
    _, log, trace, zone, _, _ = s.opened or (None, s.log, s.trace, s.zone, None, None)
    if log != s.log or not re.fullmatch(r"walk2_\d+\.csv", trace, re.I):
        return
    for when, observed, planned in reversed(MAP_CHANGE.findall(data)):
        if observed == planned or planned.decode("ascii") != str(zone):
            continue
        try:
            t = datetime.datetime.fromisoformat(when.decode("ascii")).timestamp() - s.start
        except (ValueError, OSError, OverflowError):
            continue
        # Stop timestamps are truncated to whole seconds.
        if t <= now and t + 1 > s.since:
            s.detail("mapchange", "\u898f\u5283 %s\uff0c\u5f8c\u7e8c HUD %s" % (zone, observed.decode("ascii")))
            return


def stamp(ts):
    return datetime.datetime.fromtimestamp(ts).isoformat(" ", timespec="milliseconds")


def clean(value):
    return " ".join(str(value or "?").split())[:160]


def _current(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _writer_name(path):
    # Only the menu's own list uses the production namespace. Isolated test
    # directories have distinct identities and never touch the control mutexes.
    path = path.resolve()
    prefix = "Local\\WoWF_PauseList_" if path == Path(__file__).resolve().parents[1]/LIST_NAME else "Local\\WoWF_TEST_"
    return prefix + hashlib.sha256(os.fsencode(normcase(path))).hexdigest()


@contextmanager
def _writer(path):
    # An observer can outlive the menu lock. A busy writer is retried through
    # the pending queue, never waited on by another observer during shutdown.
    if not WRITE.acquire(blocking=False):
        raise BlockingIOError("another observer is updating the pause list")
    try:
        if os.name != "nt":
            yield
            return
        import navlock
        lock = navlock.NamedMutex(_writer_name(path))
        if not lock.try_acquire(0):
            raise BlockingIOError("another menu is updating the pause list")
        try:
            yield
        finally:
            lock.release()
    finally:
        WRITE.release()


def update_list(path, marker, line, posted):
    # Only replace the exact row we emitted, preserving hand edits and resolved items.
    with _writer(path):
        raw = _current(path)
        old = raw.decode("utf-8").replace("\r\n", "\n") if raw is not None else HEADER
        if posted:
            rows = old.splitlines(True)
            owned = [i for i, row in enumerate(rows) if row.rstrip("\n") == posted]
            if len(owned) != 1:
                return
            i, = owned
            rows[i] = line + rows[i][len(posted):] if line else ""
            new = "".join(rows)
        elif marker not in old:
            new = old + ("" if old.endswith("\n") else "\n") + line + "\n"
        else:
            return
        tmp = path.with_name("." + path.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            tmp.write_bytes(new.encode("utf-8"))
            if _current(path) != raw:
                raise OSError("pause list edited during update")
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def _over_limit(now, start):
    # Remove fractional-nanosecond noise from subtracting elapsed CSV
    # timestamps, including exact 20-second gaps at a nonzero offset.
    return round(now - start, 9) > LIMIT


class Pauses:
    """Timestamps are seconds since confirmation, including gaps between launchers."""
    def __init__(self, output, start, target, zone, ident=None):
        self.output, self.start = Path(output), start
        self.zone, self.target = zone, target
        self.ident = ident or uuid.uuid4().hex[:10]
        self.phase = "\u51fa\u767c\u6aa2\u67e5"
        self.log = self.trace = ""
        self.xy = None
        self.since = 0.
        self.number = 1
        self.opened = self._wanted = None
        self.phases = []
        self.abort_at = None
        self.reported_abort = False
        self.closed = False
        self.last_write = 0.
        self.samples = 0
        self.pending = {}
        self.error = None

        self.details = {}
        self.build_notes = []
        self.dirty = False

    def detail(self, kind, value):
        if value and self.details.get(kind) != value:
            self.details[kind] = value
            self.dirty = True

    def _marker(self):
        return "<!-- P-%s-%02d -->" % (self.ident, self.number)

    @property
    def posted(self):
        # A menu notice may only refer to a line already on disk.
        return self._wanted if self._marker() not in self.pending else None

    def _save(self, line):
        # Keep the first on-disk version and only the latest desired edit.
        # Losing a write must not discard any later frames in the CSV batch.
        marker = self._marker()
        old = self.pending.get(marker, (self._wanted, None))[0]
        self._wanted = line
        if old == line:
            self.pending.pop(marker, None)
        else:
            self.pending[marker] = old, line
            if len(self.pending) == 1 and self.error is None:
                self.flush()

    def flush(self):
        for marker, (old, line) in list(self.pending.items()):
            try:
                update_list(self.output, marker, line, old)
            except (OSError, UnicodeError) as exc:
                self.error = exc
                break
            del self.pending[marker]

    def _emit(self, seconds, end, abort_wait):
        if self.opened is None:
            self.opened = (self.phase, self.log, self.trace, self.zone, self.xy, self.target)
        phase, log, trace, zone, xy, target = self.opened
        if "mapchange" in self.details:
            zone = "\u5f85\u78ba\u8a8d"
        case = "P-%s-%02d" % (self.ident, self.number)
        marker = self._marker()
        pos = "%.4f,%.4f" % xy if xy is not None else "\u672a\u53d6\u5f97\u5ea7\u6a19"
        duration = ("%.3f \u79d2" % seconds) if end else ("\u8d85\u904e 20 \u79d2\uff0c\u5df2\u8a18\u9304\u81f3\u5c11 %.3f \u79d2" % seconds)
        if abort_wait is not None:
            label = "\u7b49\u5f85" if end else "\u5df2\u7b49\u81f3\u5c11"
            duration += "\uff08\u5176\u4e2d\u4e2d\u6b62\u5f8c%s %.3f \u79d2\uff09" % (label, abort_wait)
        self.reported_abort = abort_wait is not None
        steps = [step for at, step in self.phases if at <= self.since + seconds]
        if len(steps) > 8:
            steps[4:-3] = ["\u2026"]
        if steps:
            phase = steps[0]
        where = "".join(" \u2192 " + step for step in steps[1:])
        # A buffered CSV may have shortened an already reported interval.
        # Keep the last observation of each kind that belongs to this gap.
        notes = {key: text for at, key, text in self.build_notes if self.since <= at <= self.since+seconds}
        if self.details or notes:
            where += "\uff08" + "\uff0c".join([*notes.values(), *self.details.values()]) + "\uff09"
        prefix = "S1" if seconds >= 60 else "\u5f85\u5206\u7d1a"
        refs = " ".join("[" + t + "](logs/nav2/" + t + ")" if re.fullmatch(r"[\w.-]+", t)
                        else clean(t) for t in (log or self.log, trace) if t)
        evidence = "\u91cd\u8907\u540c\u5ea7\u6a19" if self.samples > 1 else "\u672a\u89c0\u6e2c\u5230\u4f4d\u79fb"
        line = ("- [ ] **%s** \u00b7 %s \u00b7 %s \u00b7 %s \u00b7 \u5730\u5716 %s\uff0c%s \u00b7 %s%s \u00b7 %s %s \u00b7 %s \u00b7 %s %s" %
                (case, prefix, stamp(self.start + self.since), clean(target), clean(zone), pos,
                 clean(phase), where, evidence, duration, end or "\u7b49\u5f85\u4e2d", refs or "\u5c1a\u7121\u65e5\u8a8c", marker))
        self._save(line)
        self.last_write = seconds
        self.dirty = False

    def check(self, now, end=""):
        elapsed = now - self.since
        refresh = int(elapsed // 60) > int(self.last_write // 60)
        late = _over_limit(now, self.since)
        # Observe transitions even between minute writes. Keep the cause
        # and the latest steps in a bounded row during a long handoff.
        if not self.closed and (not self.phases or now >= self.phases[-1][0]):
            step = clean(self.phase)
            if not self.phases or self.phases[-1][1] != step:
                self.phases.append((now, step))
                if len(self.phases) > 64:
                    del self.phases[4]
        if end and self._wanted and not late and not self.closed:
            # A buffered CSV can arrive after the timer. Its frame timestamp is
            # authoritative. Withdraw only our unedited provisional line.
            self._save(None)
            self.opened = None
            return
        # The accepted stop time uses the menu's wall clock. Compare in
        # that scale so a rounded Unix timestamp at exactly 20 s stays out.
        abort_wait = None
        if (self.abort_at is not None and self.start + self.since <= self.abort_at
                and self.start + now > self.abort_at + LIMIT):
            abort_wait = self.start + now - self.abort_at
            refresh |= not self.reported_abort
        if not self.closed and late and (not self._wanted or end or refresh or self.dirty):
            self._emit(elapsed, end, abort_wait)

    def position(self, now, x, y, zone=None, trace=None):
        world = tram is not None and zone == tram.WORLD
        if self.closed or now < self.since or not (0 < x < 100 and 0 < y < (2600 if world else 100)):
            return
        moved = self.xy is not None and ((x, y) != self.xy or
                 (zone and self.zone and str(zone) != str(self.zone)))
        if moved:
            provisional = self._wanted is not None
            self.check(now, "\u518d\u6709\u4f4d\u79fb\u7d00\u9304")
            # A human may have retained or checked a corrected provisional
            # row. Reusing its marker could suppress a later real pause.
            if provisional or self._wanted:
                self.number += 1
            self._wanted = self.opened = None
            # Buffered movement can predate a status already observed.
            if self.phases and self.phases[-1][0] > now:
                self.phases = [(t, step) for t, step in self.phases if t > now]
            else:
                self.phases.clear()
            self.reported_abort = False
            self.last_write = 0.
            self.since, self.samples = now, 0
            self.details.clear()
            self.build_notes = [entry for entry in self.build_notes if entry[0] >= now]
            self.dirty = False
        self.xy = x, y
        if trace:
            self.trace = trace
        self.samples += 1
        if zone:
            self.zone = zone

    def finish(self, now):
        self.check(now, "\u884c\u7a0b\u76e3\u6e2c\u7d50\u675f")
        self.closed = True


class Traces:
    """Consume complete rows once, including moves away and back between two polls."""
    def __init__(self, logs, start):
        self.logs, self.start = Path(logs), start
        self.readers = {}
        self.directory = None
        self.next_scan = 0.

    def frames(self, now):
        if not self.logs.is_dir():
            return []
        folder = self.logs.stat().st_mtime_ns
        if self.directory != folder or now >= self.next_scan:
            self.next_scan, self.directory = now + 4, folder
            with os.scandir(self.logs) as items:
                for item in items:
                    if item.name in self.readers or not TRACE.fullmatch(item.name):
                        continue
                    try:
                        stat = item.stat()
                    except OSError:
                        continue
                    birth = getattr(stat, "st_birthtime", stat.st_ctime)
                    if math.nextafter(self.start, -math.inf) <= birth <= self.start + now + .5:
                        self.readers[item.name] = [max(self.start, birth), 0, None]
        frames = []
        for name, entry in list(self.readers.items()):
            birth, offset, cols = entry
            try:
                with (self.logs/name).open("rb") as f:
                    f.seek(offset)
                    if cols is None:
                        header = f.readline(1024)
                        if not header.endswith(b"\n"):
                            continue
                        cols = header.strip().lower().split(b",")
                        if not {b"ms", b"x", b"y"}.issubset(cols):
                            continue
                    # Never chase a growing file. Include the whole tail already
                    # on disk, even if the last poll was delayed by a slow scan.
                    end = os.fstat(f.fileno()).st_size
                    pos = f.tell()
                    entry[1:] = [pos, cols]
                    pending = False
                    while pos < end:
                        line = f.readline(min(4096, end-pos))
                        if not line:
                            break
                        pos += len(line)
                        if not line.endswith(b"\n"):
                            # A partial row must be retried. Skip an oversized
                            # one only when its newline has actually arrived.
                            while pos < end and line and not line.endswith(b"\n"):
                                line = f.readline(min(4096, end-pos))
                                pos += len(line)
                            if not line.endswith(b"\n"):
                                break
                            if not pending:
                                entry[1] = pos
                            continue
                        frame = self._parse(line, cols, birth, name)
                        if frame is not None:
                            # A writer can flush during the poll. Do not clip a
                            # later move to the poll's start, or lose it. Each
                            # writer uses elapsed ms in increasing order. A
                            # later valid row can bypass a corrupt high stamp.
                            pending = frame[0] > now
                            if not pending:
                                frames.append(frame)
                        if not pending:
                            entry[1] = pos
            except FileNotFoundError:
                self.readers.pop(name, None)
            except OSError:
                continue
        return sorted(frames)

    def _parse(self, line, cols, birth, name):
        values = line.rstrip(b"\r\n").split(b",")
        if len(values) != len(cols):
            return None
        row = dict(zip(cols, values))
        try:
            if row.get(b"ok", b"1") != b"1":
                return None
            ms = float(row[b"ms"])
            x, y = float(row[b"x"]), float(row[b"y"])
            zone = int(row[b"mapid"]) if row.get(b"mapid") else 0
            if math.isfinite(ms) and ms >= 0 and 0 < x < 100 and 0 < y < 100:
                return (birth - self.start + ms/1000., name, x, y, zone)
        except (ValueError, OverflowError):
            pass
        return None


def _recover(path, output):
    # Never take a destination or arbitrary edits from a saved file. Check
    # every record before modifying any row, including the old comparison.
    with path.open("rb") as f:
        raw = f.read(2**22 + 1)
    if len(raw) > 2**22:
        raise ValueError("oversized pending pause file")
    try:
        obj = json.loads(raw)
    except UnicodeError as exc:
        raise ValueError("invalid pending pause encoding") from exc
    if (not isinstance(obj, dict) or obj.get("v") != 1 or obj.get("list") != str(output.absolute())
            or not isinstance(obj.get("rows"), dict) or not obj["rows"]):
        raise ValueError("unknown pending pause file")
    for marker, pair in obj["rows"].items():
        if (not re.fullmatch(r"<!-- P-" + re.escape(path.stem) + r"-[0-9]{2,6} -->", marker)
                or not isinstance(pair, list) or len(pair) != 2 or not any(pair)):
            raise ValueError("invalid pending marker")
        for row in pair:
            if row is not None and (not isinstance(row, str) or row.splitlines() != [row]
                    or not row.startswith("- [ ] **" + marker[5:-4] + "** \u00b7 ")
                    or not row.endswith(" " + marker)):
                raise ValueError("invalid pending pause row")
    for marker, (old, line) in obj["rows"].items():
        update_list(output, marker, line, old)
    path.unlink(missing_ok=True)


class Monitor:
    """One observer per owned live menu lock, including gaps and early results."""
    def __init__(self, logs, output, confirmed, target, zone):
        wall = time.time()
        age = wall - confirmed if isinstance(confirmed, (int, float)) else 0.
        if not math.isfinite(age) or age < 0:
            age = 0.
        self.origin = time.monotonic() - age
        self.state = Pauses(output, wall-age, target, zone)
        self.traces = Traces(logs, wall-age)
        self.stopping = threading.Event()
        self.ended = None
        self.context = (target, zone, self.state.phase, "", None)
        self.applied = None
        self.warned = False
        self.backlog = deque()
        self.next_recovery_scan = 0.
        self.station = None
        self.station_phase = None
        self.abort_at = None
        self.pending = self.fault = None
        self.worker = threading.Thread(target=self._observe, name="menu-pauses", daemon=True)

    def start(self):
        self.worker.start()
        return self

    def next_target(self, target, zone, phase):
        # A new order needs its own label and log. Do not reset the motion timer,
        # the most recent measured position, or the identity of an open report.
        self.context = (target, zone, phase, "", None)

    def note(self, target=None, zone=None, phase=None, log=None, xy=None):
        a, b, c, d, pos = self.context
        self.context = (target or a, zone or b, phase or c, Path(log).name if log else d, xy or pos)

    def call(self, label, fn, *args):
        # Only the menu thread runs fn. Never read a key or poll a launcher in the observer.
        previous = self.pending
        self.pending = (time.monotonic() - self.origin, label)
        try:
            return fn(*args)
        except Exception as exc:
            self.fault = (time.monotonic() - self.origin, label, type(exc).__name__)
            raise
        finally:
            self.pending = previous

    def tick(self, now, final=False):
        self._resume(now, final)
        ctx = self.context
        a, b, c, d, pos = ctx
        s = self.state
        s.abort_at = self.abort_at
        s.target, s.phase, s.log = a, c, d
        if self.applied is None or b != self.applied[1]:
            s.zone = b
        if pos and s.xy is None:
            s.position(0, *pos)
        self.applied = ctx
        try:
            if final:
                # The last short leg may not have changed a cached directory stamp.
                self.traces.next_scan = 0.
            frames = self.traces.frames(now)
        except OSError as exc:
            self._warn(exc)
            frames = ()
        if self.station is not None and self.station.parent != d:
            self.station = self.station_phase = None
        if self.station is None and tram is not None and tram.PARENT.fullmatch(d):
            self.station = tram.Station(self.traces.logs, d, s.start)
        station = []
        if self.station is not None:
            try:
                station = self.station.frames(now)
            except (OSError, ValueError, OverflowError) as exc:
                self._warn(exc)
        # Apply the next phase only after the prior location's gap is closed.
        # Keep the ordinary CSV reader authoritative on non-station orders.
        s.phase = self.station_phase or c
        events = ((*f, None) for f in frames)
        if station:
            events = sorted([*events, *station], key=lambda f:f[0])
        for t, name, x, y, zone, phase in events:
            if t < s.since:
                continue
            s.position(t, x, y, zone, name)
            if phase:
                self.station_phase = s.phase = phase
        if _over_limit(now, s.since):
            pending, fault = self.pending, self.fault
            if pending and _over_limit(now, pending[0]):
                s.detail(pending[1], pending[1] + "\u8d85\u904e 20 \u79d2\u672a\u8fd4\u56de")
            if fault and fault[0] >= s.since:
                s.detail("error", "%s\u5931\u6557 %s" % fault[1:])
            log_diagnostics(self.traces.logs, s, now)
        if final:
            s.finish(now)
        else:
            s.check(now)
        if s.error is not None:
            self._warn(s.error)
            s.error = None
        if s.pending:
            s.flush()
        if final and s.pending:
            self._save_pending()

    def _save_pending(self):
        # No blocking retry loop at menu exit. Only finalized outstanding
        # edits survive into another trip, never an active observer's state.
        s = self.state
        directory = self.traces.logs / "menu_pause_pending"
        directory.mkdir(parents=True, exist_ok=True)
        dest = directory / (s.ident + ".json")
        tmp = dest.with_suffix("." + uuid.uuid4().hex + ".tmp")
        try:
            data = {"v": 1, "list": str(s.output.absolute()), "rows": s.pending}
            tmp.write_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"))
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)

    def _resume(self, now, final):
        # An earlier observer can finish after this menu acquired its lock.
        # Look again without scanning the directory on every half-second tick.
        if final or now >= self.next_recovery_scan:
            directory = self.traces.logs / "menu_pause_pending"
            self.next_recovery_scan = now + 5.
            try:
                found = {f for f in directory.glob("*.json")
                         if re.fullmatch(r"[0-9a-f]{10}\.json", f.name)}
                self.backlog.extend(sorted(found.difference(self.backlog)))
            except OSError as exc:
                self._warn(exc)
        # Give unrelated orders their turn even if one file remains busy.
        # Do not try the same unavailable item twice in a single tick.
        for _ in range(min(4, len(self.backlog))):
            path = self.backlog.popleft()
            try:
                if path.is_symlink():
                    continue
                _recover(path, self.state.output)
            except FileNotFoundError:
                pass
            except (OSError, UnicodeError) as exc:
                self._warn(exc)
                self.backlog.append(path)
            except (ValueError, RecursionError) as exc:
                self._warn(exc)  # Preserve a malformed file for inspection.

    def _warn(self, exc):
        if self.warned:
            return
        try:
            with (self.traces.logs/"menu_pause_errors.log").open("a", encoding="utf-8", newline="\n") as f:
                f.write("%s %r\n" % (stamp(time.time()), exc))
            self.warned = True
        except OSError:
            pass

    def _observe(self):
        while True:
            final = self.stopping.is_set()
            try:
                self.tick(self.ended if final else time.monotonic() - self.origin, final)
            except Exception as exc:
                self._warn(exc)
            if final:
                return
            self.stopping.wait(.5)

    def stop(self):
        self.ended = time.monotonic() - self.origin
        self.stopping.set()
        self.worker.join(timeout=.25)
