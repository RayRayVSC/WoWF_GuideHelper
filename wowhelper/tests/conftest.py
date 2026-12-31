"""For every test: lock names of its own, so that a test run never meets a real walk on the same computer, and the
folders of the programs and of the test helpers on the import path."""
import sys
import uuid
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import navlock  # noqa: E402


@pytest.fixture(autouse=True)
def own_lock_names(monkeypatch):
    for name in ("MENU_MUTEX", "DRIVER_MUTEX", "EXEC_MUTEX"):
        monkeypatch.setattr(navlock, name, "Local\\WoWF_TEST_" + uuid.uuid4().hex)


@pytest.fixture(autouse=True)
def no_stop_file_left():
    """The menu makes BARWATCH_STOP in the program's folder, in tests too. The test that made it takes it away again; a
    file that was there before stays."""
    stop = HERE.parent / "BARWATCH_STOP"
    there = stop.exists()
    yield
    if not there:
        stop.unlink(missing_ok=True)
