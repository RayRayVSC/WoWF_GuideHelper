"""Keep a blocked terminal out of the walker's exit and flag handling path."""
from queue import SimpleQueue
from threading import Event, Thread


class WalkOutput:
    """Only the owner thread touches a launcher, collects results or handles keys."""
    def __init__(self, menu):
        self.menu = menu
        cw = getattr(menu, "_capwait", None)
        self.capture = cw if cw is not None and cw.get("buffer") is not None else None
        self.write = self.capture["real"] if self.capture is not None else menu._out
        self.queue = SimpleQueue()
        self.warning = getattr(menu, "T", None)
        self.interactive = False
        self.closed = Event()
        self.worker = Thread(target=self._deliver, name="walk-display", daemon=True)
        self.worker.start()
        if self.capture is not None:
            self.capture["real"] = self
        else:
            menu._out = self

    def __call__(self, message):
        if self.interactive:
            self._result_write(message)
            return
        # Only called for an active trip or its finite result. While blocked,
        # never accumulate an unbounded history of progress lines or interrupts.
        if getattr(self.menu, "_in_watch", False) and self.queue.qsize() >= 16:
            return
        self.queue.put(message)

    def before_input(self):
        self.interactive = True
        self._result_write(None)

    def _result_write(self, message):
        # A background walk can finish during the *next* prompt. Preserve
        # synchronous prompt visibility while collecting it on the owner.
        receipt = dict(done=Event(), ok=False, cancelled=False)
        self.queue.put((message, receipt))
        while not receipt["done"].wait(.05):
            if self.closed.is_set():
                raise OSError("display is closed")
            self.menu._bg_poll()
        if message is not None and not receipt["ok"]:
            raise OSError("could not display menu prompt")

    def _deliver(self):
        ok = True
        try:
            while True:
                item = self.queue.get()
                if item is None:
                    return
                receipt = None
                if isinstance(item, tuple):
                    item, receipt = item
                    if receipt["cancelled"]:
                        continue
                try:
                    if item is not None:
                        self.write(item)
                        ok = True
                except Exception as exc:
                    ok = False
                    # One best-effort notice, on the same output thread. A
                    # delivered warning cannot stand in for a failed prompt.
                    if self.warning is not None:
                        notice, self.warning = self.warning, None
                        try:
                            self.write("\n" + notice("live_watch_error", err=type(exc).__name__) + "\n")
                        except Exception:
                            pass
                if receipt is not None:
                    receipt["ok"] = ok
                    receipt["done"].set()
        finally:
            self.closed.set()

    def visible(self, proc, question=None):
        """Do not read confirmation for an unseen question or an ended launcher."""
        if self.closed.is_set() or proc.poll() is not None or self.queue.qsize() > 16:
            return False
        receipt = dict(done=Event(), ok=False, cancelled=False)
        self.queue.put((question, receipt))
        try:
            while not receipt["done"].wait(.05):
                if self.closed.is_set() or proc.poll() is not None:
                    return False
            return receipt["ok"] and proc.poll() is None
        finally:
            receipt["cancelled"] = True

    def finish(self, menu):
        # Walk result and ownership are settled first. If it was an early
        # result, keep collecting on the *owning* thread during a stuck write.
        if self.capture is not None and self.capture.get("real") is self:
            self.capture["real"] = self.write
        if menu._out is self:
            menu._out = self.write
        self.queue.put(None)
        while not self.closed.wait(.05):
            menu._bg_poll()
        self.worker.join()
