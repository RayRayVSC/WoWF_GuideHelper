"""Publish a group of flat files and let one menu load a consistent set."""
from contextlib import contextmanager
from pathlib import Path
import os
import shutil
import tempfile

FILES = ("npcs.tsv", "quests.tsv", "maps.tsv", "change_report.txt", "npcs_prev.tsv", "build_info.txt")
LOCK = ".npcmenu-publish.lock"
PREVIOUS = ".npcmenu-publishing"


@contextmanager
def locked(stream):
    # Both OSes release the byte/file lock when the process exits.
    if os.name == "nt":
        import msvcrt
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
    else:
        import fcntl
        fcntl.flock(stream, fcntl.LOCK_EX)
    try:
        yield
    finally:
        if os.name == "nt":
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(stream, fcntl.LOCK_UN)


def read_set(directory, load):
    """Existing read-only installations need no lock file until their first rebuild."""
    root = Path(directory)
    lock = root / LOCK
    if not lock.exists():
        try:
            result = load(root)
        except OSError:
            if not lock.exists():
                raise
        else:
            if not lock.exists():
                return result
        # Publication began during the first unguarded read; discard it.
    with lock.open("rb") as stream, locked(stream):
        previous = root / PREVIOUS
        return load(previous if previous.exists() else root)


def restore(root, stage):
    previous = root / PREVIOUS
    for name in FILES:
        src, target = previous / name, root / name
        if src.is_file():
            if not target.is_file() or target.read_bytes() != src.read_bytes():
                copy = stage / "restore.tmp"
                shutil.copy2(src, copy)
                os.replace(copy, target)
        elif target.exists():
            target.unlink()
    # An interrupted restore remains repeatable until this atomic rename.
    os.replace(previous, stage / "restored")


@contextmanager
def publication(directory):
    """Serialize writers. Publish only after all staging and validation succeed."""
    root = Path(directory)
    with tempfile.TemporaryDirectory(prefix=".npcmenu-", dir=root) as folder:
        stage = Path(folder)
        with (root / LOCK).open("a+b") as stream, locked(stream):
            if (root / PREVIOUS).exists():
                restore(root, stage)
            yield stage
            previous = stage / "old"
            previous.mkdir()
            for name in FILES:
                if (root / name).is_file():
                    shutil.copy2(root / name, previous / name)
            os.replace(previous, root / PREVIOUS)
            try:
                for name in FILES:
                    if (stage / name).is_file():
                        os.replace(stage / name, root / name)
                # A reader sees the new set only after this commit point.
                os.replace(root / PREVIOUS, stage / "committed")
            except BaseException:
                # An earlier interrupted build could already have used "restored".
                recovery = stage / "recovery"
                recovery.mkdir()
                restore(root, recovery)
                raise
