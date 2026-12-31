# -*- coding: ascii -*-
"""Pytest wrapper for lightweight offline legacy test groups of navdrive.py."""
import os
import sys
import pytest

_WOWHELPER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _WOWHELPER_DIR not in sys.path:
    sys.path.insert(0, _WOWHELPER_DIR)

import navdrive  # noqa: E402


# Fast synthetic-world test groups (no full Stormwind map load).
FAST_LEGACY_GROUPS = ("r1", "x25", "47", "46", "46b", "45", "44", "41", "36", "31")


@pytest.mark.parametrize("group", FAST_LEGACY_GROUPS)
def test_navdrive_legacy_group(group):
    rc = navdrive.run_tests(only=group)
    assert rc == 0, "navdrive legacy test group %s failed" % group
