"""Read only the station trace paired to this menu order. No process or HUD access."""
import datetime as dt
import math
import os
import re


PARENT = re.compile(r"menu_travel_(tram|tramstormwind)_[0-9]{4}_[0-9]{6}\.txt")
HEADER = re.compile(rb"^(\d\d:\d\d:\d\d\.\d{3}) start: to (Ironforge|Stormwind) "
                    rb"\(tram(?:, v2)?\) map (1453|1455) pos ([0-9.]+),([0-9.]+) focus [^\r\n]*\r?\n", re.M)
STAMP = re.compile(rb"^([0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}) (.+)$")
XY = rb"([0-9]{1,4}\.[0-9]{1,5}),([0-9]{1,4}\.[0-9]{1,5})"
STATION = re.compile(rb"C: in the tram station: world " + XY + rb",[-0-9.]+ heading [0-9.]+")
DIAGONAL = re.compile(rb"D0: after the diagonal: world " + XY + rb" \(expected X .+\)")
EDGE = re.compile(rb"([DG]): at X ([0-9.]+) \(target [0-9.]+\), Y ([0-9.]+)")
BOARD = re.compile(rb"E: after the step: world " + XY + rb",[-0-9.]+")
RIDE = re.compile(XY + rb" still=[0-9]+")
OFF = re.compile(rb"F: after the step back: world " + XY + rb",[-0-9.]+ heading [0-9.]+")
CITY = re.compile(rb"G: (Ironforge|Stormwind): map (1453|1455) pos " + XY + rb" heading [0-9.]+")
WORLD = "0\uff08\u5730\u9435\u4e16\u754c\u5ea7\u6a19\uff09"
ENTER = "\u5730\u9435\u9032\u7ad9"
WAIT = "\u5730\u9435\u7b49\u8eca"
RIDING = "\u5730\u9435\u4e58\u8eca"
EXIT = "\u5730\u9435\u51fa\u7ad9"
ARRIVE = "\u5730\u9435\u62b5\u9054\u5f8c\u6536\u5c3e"


def _clock(when, day):
    time = dt.datetime.strptime(when.decode("ascii"), "%H:%M:%S.%f").time()
    local = dt.datetime.combine(day.date(), time)
    if local < day - dt.timedelta(hours=12):
        local += dt.timedelta(days=1)
    return local


class Station:
    def __init__(self, directory, parent, start):
        self.directory, self.parent, self.start = directory, parent, start
        self.outbound = PARENT.fullmatch(parent)[1] == "tram"
        self.dest, self.src, self.end = ((b"Ironforge", 1453, 1455) if self.outbound
                                         else (b"Stormwind", 1455, 1453))
        self.path = self.phase = None
        self.offset = 0
        self.last = -1.
        self.done = False

    def _pair(self, now):
        # The shell's timestamp is captured before the first HUD read. The
        # identical millisecond start line is written to both streams by tee.
        parent = self.directory / self.parent
        if not parent.is_file() or parent.is_symlink():
            return
        # Match the menu's one-float file time precision without changing
        # station timestamps, start-line matching or the ride sequence.
        earliest = math.nextafter(self.start, -math.inf)
        with parent.open("rb") as f:
            if os.fstat(f.fileno()).st_mtime < earliest:
                return
            data = f.read(65536)
        matches = list(HEADER.finditer(data))
        if len(matches) != 1:
            return
        first, = matches
        if first[2] != self.dest or int(first[3]) != self.src:
            return
        before = data[:first.start()].replace(b"\r\n", b"\n")
        if self.outbound:
            if not re.match(rb"^start \d{4}-\d\d-\d\d \d\d:\d\d:\d\d travel tram ", before):
                return
        elif b"IRONFORGE_TRAM_STAGED" not in before.splitlines():
            return
        began = _clock(first[1], dt.datetime.fromtimestamp(self.start))
        at = began.timestamp() - self.start
        if not 0 <= at <= now:
            return
        prefix = "tram_to_if_" if self.outbound else "tram_to_sw_"
        matched = []
        for delay in range(31):
            label = (began - dt.timedelta(seconds=delay)).strftime("%m%d_%H%M%S")
            path = self.directory / (prefix + label + ".txt")
            if not path.is_file() or path.is_symlink():
                continue
            with path.open("rb") as f:
                st = os.fstat(f.fileno())
                if st.st_mtime >= earliest and f.readline(1024).replace(b"\r\n", b"\n") == first[0].replace(b"\r\n", b"\n"):
                    matched.append((path, st.st_ino))
        if len(matched) == 1:
            self.path, self.inode = matched[0]
            self.began = began
            self.header = first[0].rstrip(b"\r\n")
        elif matched:
            self.done = True  # Never select one of two indistinguishable traces.

    def _sample(self, body):
        # An instruction, heading, detector result or timer is not motion.
        # Gate station coordinates on the entry and boarding observations.
        if self.phase is None:
            found = STATION.fullmatch(body)
            if found:
                return found.groups(), WORLD, ENTER
        if self.phase == ENTER:
            found = DIAGONAL.fullmatch(body)
            if found:
                return found.groups(), WORLD, ENTER
        if self.phase in (ENTER, EXIT):
            found = EDGE.fullmatch(body)
            if found and found[1] == (b"D" if self.phase == ENTER else b"G"):
                return (found[2], found[3]), WORLD, WAIT if self.phase == ENTER else EXIT
        if self.phase == WAIT:
            found = BOARD.fullmatch(body)
            if found:
                return found.groups(), WORLD, RIDING
        if self.phase == RIDING:
            found = RIDE.fullmatch(body)
            if found:
                return found.groups(), WORLD, RIDING
            found = OFF.fullmatch(body)
            if found:
                return found.groups(), WORLD, EXIT
        if self.phase == EXIT:
            found = CITY.fullmatch(body)
            if found and found[1] == self.dest and int(found[2]) == self.end:
                return (found[3], found[4]), self.end, ARRIVE

    def frames(self, now):
        if self.done:
            return []
        if self.path is None:
            self._pair(now)
        if self.path is None:
            return []
        out = []
        with self.path.open("rb") as f:
            st = os.fstat(f.fileno())
            if (st.st_ino != self.inode or st.st_size < self.offset
                    or f.readline(1024).rstrip(b"\r\n") != self.header):
                self.done = True
                return []
            f.seek(self.offset)
            data = f.read(128 * 1024)
        for line in data.splitlines(keepends=True):
            if not line.endswith(b"\n"):
                break
            mark = STAMP.fullmatch(line.rstrip(b"\r\n"))
            if mark:
                try:
                    t = _clock(mark[1], self.began).timestamp() - self.start
                    if t > now:
                        break
                    if self.last <= t and t >= 0:
                        if not self.offset:
                            first = HEADER.fullmatch(line)
                            if first is None:
                                self.done = True
                                return []
                            event = ((first[4], first[5]), self.src, None)
                        else:
                            event = self._sample(mark[2])
                        if event:
                            coords, zone, phase = event
                            x, y = map(float, coords)
                            if 0 < x < 100 and 0 < y < (2600 if zone == WORLD else 100):
                                self.last, self.phase = t, phase
                                out.append((t, self.path.name, x, y, zone, phase))
                                if phase == ARRIVE:
                                    self.done = True
                                    break
                except (ValueError, OverflowError):
                    pass
            self.offset += len(line)
        return out
