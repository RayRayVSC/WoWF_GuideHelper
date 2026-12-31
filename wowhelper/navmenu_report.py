"""Standard live menu entry with a passive monitor. The pinned menu remains reusable."""
from pathlib import Path
import re
import sys

import navmenu
import navpause

START = re.compile(r"(?:position from hud \([^)\n]*\): |(?:^| )pos[= ])(\d+\.?\d*),(\d+\.?\d*)", re.I)


def target(n):
    return " ".join(str(x) for x in (getattr(n, "name", ""), getattr(n, "npc_id", "")) if x) or "\u884c\u7a0b"


class ReportingMenu(navmenu.Menu):
    reports_pauses = True
    _pauses = None
    _destination = None

    def _begin_reporting(self, key):
        if self._pauses is not None or not self.live:
            return
        try:
            n = self._destination
            self._pauses = navpause.Monitor(
                self.paths.logs, Path(self.paths.wowhelper).parent/navpause.LIST_NAME,
                key, target(n), getattr(n, "map_id", None)).start()
        except Exception:
            # Observation must never affect permission to move or cleanup.
            self._pauses = None

    def _finish_reporting(self):
        reporter, self._pauses = self._pauses, None
        if reporter is not None:
            try:
                reporter.stop()
            except Exception:
                pass

    def _live_gate(self, n):
        self._destination = n
        prior = self._pauses
        lock = None
        try:
            if prior is None and getattr(self, "_owner_key_t", None) is not None:
                self._begin_reporting(self._owner_key_t)
            lock = super()._live_gate(n)
            return lock
        finally:
            if not lock and self._pauses is not prior:
                self._finish_reporting()

    def _take_lock(self):
        lock = super()._take_lock()
        if lock:
            # The last accepted confirmation, not the time the first log appeared.
            self._begin_reporting(getattr(self, "_departure_key_t", None))
        return lock

    def _release_mutex(self):
        try:
            return super()._release_mutex()
        finally:
            self._finish_reporting()

    def _round_target(self, n, ids=()):
        self._destination = n
        if self._pauses is not None:
            name = "NPC " + ", ".join(map(str, ids)) if len(ids) > 1 else target(n)
            self._pauses.next_target(name, getattr(n, "map_id", None), self.T("phase_round_check"))

    def _record_departure(self, n, action, log, approach=""):
        if self._pauses is not None:
            self._pauses.note(target(n), getattr(n, "map_id", None), log=approach or log)
        return super()._record_departure(n, action, log, approach)

    def watch(self, proc, logpath, t0, until=None, script=None):
        if self._pauses is not None:
            self._pauses.note(phase="\u555f\u52d5\u8207\u5b89\u5168\u6aa2\u67e5", log=logpath)
        result = super().watch(proc, logpath, t0, until=until, script=script)
        if self._pauses is not None:
            if result[0] == navmenu.WATCH_EARLY:
                phase = "\u5df2\u6709\u7d50\u679c\uff0c\u6b63\u5728\u6536\u5c3e"
            else:
                phase = "\u7a0b\u5e8f\u7d50\u675f\uff0c\u7b49\u5f85\u6536\u5c3e\u6216\u8f49\u63a5"
                if type(result[0]) is int:
                    phase += "\uff08\u555f\u52d5\u7a0b\u5e8f\u56de\u50b3 %d\uff09" % result[0]
            self._pauses.note(phase=phase)
        return result

    def _show_status(self, text, t0, st, rc=None):
        mon = self._pauses
        if mon is None:
            return super()._show_status(text, t0, st, rc)
        # Time the request itself, including retries of a busy stop file.
        # Capture before rendering, even if the console is blocked.
        if st.get("abort") and isinstance(st.get("abort_t"), (int, float)):
            mon.abort_at = st["abort_t"]
        return mon.call("\u9032\u5ea6\u986f\u793a", self._report_status, text, t0, st, rc)

    def _report_status(self, text, t0, st, rc=None):
        result = super()._show_status(text, t0, st, rc)
        if self._pauses is not None:
            try:
                key = st.get("phase_key") or "phase_checks"
                name = target(self._destination)
                fields = dict(name=name, leg="?", yd="?", total="?", wait="...", n="?", code=rc)
                script = st.get("script")
                if script:
                    _, detail = navmenu.script_phase(text, script.get("names") or [name], script.get("kind", ""))
                    fields.update(detail)
                phase = self.T(key, **fields)
                if key == "phase_loading" and "rebuilding changed observations" in text:
                    phase = "\u8f09\u5165\u5730\u5716\uff0c\u91cd\u7b97\u8def\u7db2"
                elif key in ("phase_walking", "phase_detour", "phase_driver_error", "phase_patrol_wait"):
                    _, fields = navmenu.run_phase(text)
                    phase = self.T(key, **fields)
                match = START.search(text or "")
                self._pauses.note(phase=phase, xy=tuple(map(float, match.groups())) if match else None)
                row = self._pauses.state
                if row.posted and getattr(self, "_pause_notice", None) != (row.ident, row.number):
                    self._pause_notice = row.ident, row.number
                    self.line("\u5df2\u8d85\u904e 20 \u79d2\u672a\u89c0\u6e2c\u5230\u4f4d\u79fb\uff0c\u5df2\u8a18\u5165\u300c\u672a\u4feeBug\u6e05\u55ae.md\u300d\u3002")
            except Exception:
                self._pauses.note(phase=st.get("phase_key"))
        return result


def main():
    # Use the original CLI parser and action dispatch for every menu route.
    original = navmenu.Menu
    navmenu.Menu = ReportingMenu
    try:
        return navmenu.main()
    finally:
        navmenu.Menu = original


if __name__ == "__main__":
    sys.exit(main())
