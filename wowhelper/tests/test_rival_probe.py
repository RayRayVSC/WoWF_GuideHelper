import ctypes
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import psutil
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navsnap
import safety_latch


class Process:
    def __init__(self, pid, name, rss=16, words=()):
        self.pid = pid
        self.info = {"name": name}
        self.name = Mock(return_value=name)
        self.memory_info = Mock(return_value=SimpleNamespace(rss=rss * 2**30))
        self.cmdline = Mock(return_value=["python", *words])


@pytest.fixture
def census(monkeypatch):
    processes = [
        Process(100, "browser.exe"),
        Process(101, "PYTHON.EXE", words=["E:\\data\\NAVMAP.PY", "stats"]),
        Process(102, "pythonw.exe", words=["/dir/navdrive.py", "go", "123"]),
        Process(103, "my-python.exe", words=["/dir/navsnap.py", "learn"]),
        Process(104, "python.exe", rss=1, words=["navmap.py"]),
        Process(105, "NAV_R32b.exe"),
        Process(106, "nav_r33_ext.exe"),
        Process(107, "nav_rec.exe"),
        Process(108, "python.exe", words=["unrelated", "--argument=navmap.py"]),
    ]
    by_pid = {p.pid:p for p in processes}
    opened = []
    def create(pid):
        opened.append(pid)
        return by_pid[pid]
    original = Mock(return_value=processes)
    monkeypatch.setattr(psutil, "Process", create)
    monkeypatch.setattr(psutil, "process_iter", original)
    monkeypatch.setattr(navsnap.os, "getpid", lambda: 999)
    entries = [(p.pid, p.info["name"].lower()) for p in reversed(processes)]
    return by_pid, opened, original, entries


@pytest.mark.parametrize("walkers", [False, True])
def test_same_two_inventories_same_outputs(census, monkeypatch, walkers):
    by_pid, opened, original, entries = census
    monkeypatch.setattr(safety_latch, "complete_process_snapshot", lambda: None)
    legacy = navsnap.rivals(include_walkers=walkers)
    monkeypatch.setattr(safety_latch, "complete_process_snapshot", lambda: entries)
    assert navsnap.rivals(include_walkers=walkers) == legacy
    expected = [101, 102, 105, 106] if walkers else [101, 102]
    assert [p for p, _, _ in legacy] == expected
    assert original.call_count == 1
    assert 100 not in opened and 107 not in opened
    assert sorted(opened) == ([101, 102, 103, 104, 105, 106, 108] if walkers else [101, 102, 103, 104, 108])
    assert not by_pid[104].cmdline.called
    assert by_pid[102].name.called and by_pid[102].memory_info.called and by_pid[102].cmdline.called
    assert navsnap.rivals(exclude=(101, 105), include_walkers=walkers) == [r for r in legacy if r[0] not in (101, 105)]


@pytest.mark.parametrize("failure", [None, [], OSError("cannot snapshot")])
def test_unavailable_snapshot_uses_full_scan(census, monkeypatch, failure):
    by_pid, opened, original, entries = census
    getter = Mock(side_effect=failure) if isinstance(failure, OSError) else Mock(return_value=failure)
    monkeypatch.setattr(safety_latch, "complete_process_snapshot", getter)
    assert [p for p, _, _ in navsnap.rivals()] == [101, 102]
    assert not opened and original.call_count == 1


def test_denied_live_name_falls_back_once_without_duplicate_owners(census, monkeypatch):
    by_pid, opened, original, entries = census
    by_pid[102].name.side_effect = psutil.AccessDenied(102)
    monkeypatch.setattr(safety_latch, "complete_process_snapshot", lambda: entries)
    assert [p for p, _, _ in navsnap.rivals()] == [101, 102]
    assert original.call_count == 1 and opened == [101, 102]


def test_exited_reused_and_protected_candidate(census, monkeypatch):
    by_pid, opened, original, entries = census
    by_pid[101].name.side_effect = psutil.NoSuchProcess(101)
    by_pid[102].memory_info.side_effect = psutil.AccessDenied(102)
    by_pid[105].name.return_value = "new-unrelated.exe"
    by_pid[106].name.return_value = "nav_r91b.exe"
    monkeypatch.setattr(safety_latch, "complete_process_snapshot", lambda: entries)
    assert navsnap.rivals(include_walkers=True) == [(106, 0., "nav_r91b.exe")]
    assert not original.called


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Toolhelp contract")
@pytest.mark.parametrize("end_error,second_name,valid", [(18, "other.exe", True), (5, "other.exe", False),
                                                        (18, "", False)])
def test_only_complete_named_toolhelp_results_can_filter(census, monkeypatch, end_error, second_name, valid):
    by_pid, opened, original, entries = census
    kernel = Mock()
    kernel.CreateToolhelp32Snapshot.return_value = 111
    def first(handle, pe):
        pe._obj.th32ProcessID, pe._obj.szExeFile = 101, "python.exe"
        return 1
    remaining = [True]
    def next_entry(handle, pe):
        if remaining:
            remaining.pop()
            pe._obj.th32ProcessID, pe._obj.szExeFile = 100, second_name
            return 1
        return 0
    kernel.Process32FirstW.side_effect = first
    kernel.Process32NextW.side_effect = next_entry
    kernel.GetLastError.return_value = end_error
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(kernel32=kernel))
    result = navsnap.rivals()
    assert [p for p, _, _ in result] == ([101] if valid else [101, 102])
    assert original.call_count == int(not valid)
    kernel.CloseHandle.assert_called_once()
