# -*- coding: ascii -*-
"""Multi-process tests for wowhelper/navlock.py and navmenu busy/lock integration."""
import os
import subprocess
import sys
import time
import uuid

import pytest

_WOWHELPER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _WOWHELPER_DIR not in sys.path:
    sys.path.insert(0, _WOWHELPER_DIR)

import navlock  # noqa: E402
import navmenu  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_names(monkeypatch):
    prefix = "Local\\WoWF_TEST_" + uuid.uuid4().hex
    for attr in ("MENU_MUTEX", "DRIVER_MUTEX", "EXEC_MUTEX"):
        monkeypatch.setattr(navlock, attr, prefix + "_" + attr)
    if navlock._IS_WIN:
        # Catch even an accidental literal production name before reaching Windows.
        for attr in ("CreateMutexW", "OpenMutexW"):
            original = getattr(navlock._k32, attr)

            def checked(first, second, name, call=original):
                assert name.startswith(prefix), name
                return call(first, second, name)

            monkeypatch.setattr(navlock._k32, attr, checked)
    return prefix


def _hold_mutex_in_child(name):
    assert name.startswith("Local\\WoWF_TEST_"), name
    code = (
        "import sys, time; sys.path.insert(0, %r); import navlock; "
        "m = navlock.NamedMutex(%r); assert m.try_acquire(0); "
        "print('HELD', flush=True); time.sleep(30)"
    ) % (_WOWHELPER_DIR, name)
    p = subprocess.Popen(
        [sys.executable, "-u", "-B", "-c", code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    line = p.stdout.readline().strip()
    assert line == "HELD", "child failed to hold mutex: %r / %r" % (line, p.stderr.read())
    return p


def test_named_mutex_acquire_release_and_reentrancy_guard(isolated_names):
    name = isolated_names + "_basic"
    assert not navlock.is_held_by_other(name)
    m1 = navlock.NamedMutex(name)
    assert m1.try_acquire(0) is True
    # Current process owns it: is_held_by_other must return False
    assert navlock.is_held_by_other(name) is False
    # Second handle in same process must not silently double-acquire
    m2 = navlock.NamedMutex(name)
    assert m2.try_acquire(0) is False
    m1.release()
    assert m2.try_acquire(0) is True
    m2.release()


def test_named_mutex_cross_process_and_crash_auto_release(isolated_names):
    name = isolated_names + "_xproc"
    p = _hold_mutex_in_child(name)
    try:
        assert navlock.is_held_by_other(name) is True
        m = navlock.NamedMutex(name)
        assert m.try_acquire(0) is False
        # Hard-kill child process (simulates crash / Ctrl+C / power loss)
        p.kill()
        p.wait(timeout=5)
        # OS kernel must immediately release the abandoned mutex
        deadline = time.time() + 3.0
        while navlock.is_held_by_other(name) and time.time() < deadline:
            time.sleep(0.05)
        assert navlock.is_held_by_other(name) is False
        assert m.try_acquire(0) is True
        m.release()
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=5)


@pytest.mark.skipif(not navlock._IS_WIN, reason="Windows mutex semantics")
def test_idle_probe_never_waits(monkeypatch, isolated_names):
    name = isolated_names + "_idle"
    handle = navlock._k32.CreateMutexW(None, 0, name)
    assert handle
    try:
        def unexpected_wait(*args):
            pytest.fail("a status probe must not acquire the executor mutex")

        monkeypatch.setattr(navlock._k32, "WaitForSingleObject", unexpected_wait)
        assert not navlock.is_held_by_other(name)
    finally:
        navlock._k32.CloseHandle(handle)


@pytest.mark.skipif(not navlock._IS_WIN, reason="Windows mutex semantics")
def test_probe_preserves_abandonment(isolated_names):
    name = isolated_names + "_abandoned"
    p = _hold_mutex_in_child(name)
    pin = None
    try:
        pin = navlock._k32.OpenMutexW(0x00100000, 0, name)
        assert pin  # Keep the kernel object alive across the child's exit.
        p.kill()
        p.wait(timeout=5)
        end = time.monotonic() + 5      # in a venv python.exe is only a launcher: the real process ends a moment later
        while navlock.is_held_by_other(name) and time.monotonic() < end:
            time.sleep(0.02)
        assert not navlock.is_held_by_other(name)
        with navlock.NamedMutex(name) as owner:
            assert owner.was_abandoned
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=5)
        if pin:
            navlock._k32.CloseHandle(pin)


def test_dry_menu_with_default_process_list_does_not_use_live_mutexes():
    from types import SimpleNamespace
    data = SimpleNamespace(config={})
    assert not navmenu.Menu(data, None, None, live=False)._use_os_mutex
    assert navmenu.Menu(data, None, None, live=True)._use_os_mutex


@pytest.mark.skipif(not navlock._IS_WIN, reason="Windows mutex semantics")
def test_unknown_mutex_state_is_busy(monkeypatch, isolated_names):
    import ctypes
    name = isolated_names + "_unknown"
    handle = navlock._k32.CreateMutexW(None, 0, name)
    assert handle
    try:
        monkeypatch.setattr(navlock, "_query_mutant", None)
        assert navlock.is_held_by_other(name)
        monkeypatch.setattr(navlock, "_query_mutant", lambda *args: -1)
        assert navlock.is_held_by_other(name)
    finally:
        navlock._k32.CloseHandle(handle)
    assert not navlock.is_held_by_other(name)

    def denied(*args):
        ctypes.set_last_error(5)
        return None

    monkeypatch.setattr(navlock._k32, "OpenMutexW", denied)
    assert navlock.is_held_by_other(name)


def test_busy_mutexes_detects_child_holding_driver_mutex():
    p = _hold_mutex_in_child(navlock.DRIVER_MUTEX)
    try:
        got = navlock.busy_mutexes()
        assert "mutex:navdrive" in got, got
        assert "mutex:navdrive" not in navlock.busy_mutexes(exclude=(navlock.DRIVER_MUTEX,))
    finally:
        p.kill()
        p.wait(timeout=5)


def test_busy_names_ignores_offline_tests_but_catches_live():
    bn = navmenu.busy_names
    # Offline test / simulator invocations must NOT trigger busy_names
    assert bn([("python.exe", "python -B navdrive.py tests --only r1")]) == []
    assert bn([("python.exe", "python -B navdrive.py --sim uwall visit 5")]) == []
    assert bn([("python.exe", "python -B navdrive.py --dry-run --from 60 70 visit 5")]) == []
    assert bn([("python.exe", "python -m pytest wowhelper/tests/test_navdrive_pytest.py")]) == []
    assert bn([("python.exe", "python wowhelper_dev/compactmap2/tools/navdrive.py --dry-run visit 5")]) == []
    # Real live invocations (including dev copies without offline flags) MUST be caught
    assert bn([("python.exe", "python -B navdrive.py --map 1453 visit 6740 --shot")]) == ["navdrive.py"]
    assert bn([("python.exe", "python wowhelper_dev/compactmap2/tools/navdrive.py --map 1453 visit 5")]) == [
        "navdrive.py"
    ]
    assert bn([("nav_r32.exe", "nav_r32.exe logs walk2:r.txt")]) == ["nav_r32.exe"]


def test_preflight_excludes_exec_mutex_when_barwatch_running():
    import shutil
    import navmenu_test

    root, paths = navmenu_test.make_fixture()
    p = _hold_mutex_in_child(navlock.EXEC_MUTEX)
    try:
        # 1. With barwatch.exe in procs, EXEC_MUTEX (held by barwatch) must NOT block preflight
        m, _buf, _T = navmenu_test.make_menu(
            paths, [], live=True, proc_lister=lambda: [("barwatch.exe", "barwatch.exe logs")]
        )
        m._use_os_mutex = True
        errs, _warns = m.preflight(1453, plain=False)
        assert errs == [], "barwatch holding EXEC_MUTEX should not block preflight: %r" % (errs,)

        # 2. Without barwatch.exe in procs, EXEC_MUTEX held by another process MUST block preflight
        m.proc_lister = lambda: []
        errs2, _warns2 = m.preflight(1453, plain=False)
        assert any("mutex:executor" in e for e in errs2), "expected mutex:executor error, got: %r" % (errs2,)
    finally:
        p.kill()
        p.wait(timeout=5)
        shutil.rmtree(root, ignore_errors=True)


def test_menu_consecutive_take_and_unlock_does_not_leak_mutex():
    import shutil
    import navmenu_test

    root, paths = navmenu_test.make_fixture()
    try:
        m, _buf, _T = navmenu_test.make_menu(paths, [], live=True, proc_lister=lambda: [])
        m._use_os_mutex = True
        lock1 = m._take_lock()
        assert lock1 is not None and os.path.exists(lock1)
        m._unlock_file(lock1)
        assert not os.path.exists(lock1)

        # Second acquire after _unlock_file must succeed (no leaked MENU_MUTEX)
        lock2 = m._take_lock()
        assert lock2 is not None and os.path.exists(lock2)
        m._action_ended(lock2, {})
        assert not os.path.exists(lock2)

        # Third acquire after _action_ended must also succeed
        lock3 = m._take_lock()
        assert lock3 is not None and os.path.exists(lock3)
        m._unlock_file(lock3)
        assert not os.path.exists(lock3)
    finally:
        shutil.rmtree(root, ignore_errors=True)
