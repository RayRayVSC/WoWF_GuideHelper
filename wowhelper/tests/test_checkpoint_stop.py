"""Stop a menu trip during the two-recording replay, before another chunk or build."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import zlib

import pytest
import navdrive
import navsnap_delta as delta
from navmenustop import MenuStop


@pytest.mark.parametrize("kind", ["copy", "crc_only", "last_chunk", "before_first", "damaged_last_chunk"])
def test_stop_during_checkpoint_preparation(tmp_path, monkeypatch, kind):
    flag = tmp_path/"stop.flag"
    monkeypatch.delenv("NAVGO_MENU_CANCEL_FILE", raising=False)
    stop = MenuStop(str(flag), navdrive.Stopped)
    m = SimpleNamespace(path=lambda n: str(tmp_path/n), _snap={"menu_stop": stop})
    name = "walked.tsv"
    source = tmp_path/name
    contents = (b"a"*(2**20-1) + b"\n")*(1 if kind in ("last_chunk", "damaged_last_chunk") else 5)
    source.write_bytes(contents)
    cuts = {} if kind == "crc_only" else {name: (len(contents), source.stat().st_mtime_ns)}
    guards = {name: (len(contents), zlib.crc32(contents))}
    if kind == "damaged_last_chunk":
        guards[name] = (len(contents), zlib.crc32(contents) ^ 1)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    reads = []
    original_open = open

    class Source:
        def __enter__(self):
            self.stream = original_open(source, "rb")
            return self

        def read(self, n):
            reads.append(n)
            chunk = self.stream.read(n)
            if len(reads) == 1:
                flag.touch()
            return chunk

        def __exit__(self, *exc):
            self.stream.close()

    def watch(path, mode):
        if Path(path) == source and mode == "rb":
            return Source()
        return original_open(path, mode)
    monkeypatch.setattr(delta, "open", watch, raising=False)
    if kind == "before_first":
        flag.touch()
    entered = []
    with pytest.raises(navdrive.Stopped, match="menu stop"):
        with delta.checkpoint_inputs(m, ((), cuts, guards)):
            entered.append(True)
            # This is the next observer in the previous release.
            stop.check()
    assert not entered
    assert len(reads) == (0 if kind == "before_first" else 1)
    assert stop.latched and source.read_bytes() == contents
    assert not list(tmp_path.glob("navsnap-*")) and m.path(name) == str(source)


def test_checkpoint_verification_without_an_active_order(tmp_path):
    # The learner's NavMap inherits a grid snapping method with the same name
    # as the foreground order's per-instance state dictionary.
    class LearnerMap:
        def _snap(self, *args):
            pytest.fail("grid snapping during prefix verification")
        def path(self, name):
            return str(tmp_path/name)
    m = LearnerMap()
    source = tmp_path/"walked.tsv"
    source.write_bytes(b"A\nB\n")
    cut = {"walked.tsv": (2, source.stat().st_mtime_ns)}
    plan = ((), cut, {"walked.tsv": (2, zlib.crc32(b"A\n"))})
    with delta.checkpoint_inputs(m, plan):
        assert Path(m.path("walked.tsv")).read_bytes() == b"A\n"
    source.write_bytes(b"X\nB\n")
    with pytest.raises(ValueError, match="prefix changed"):
        with delta.checkpoint_inputs(m, plan):
            pytest.fail("invalid old prefix accepted")
