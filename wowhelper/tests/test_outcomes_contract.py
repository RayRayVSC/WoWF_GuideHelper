# -*- coding: ascii -*-
"""Cross-layer contract tests between navdrive.py, navmenu.py, and ui_text.tsv.

Catches mismatches like a new HardStop / probe_result / script why= code emitted
by navdrive.py or a helper script that navmenu.py or ui_text.tsv does not map
to plain Traditional Chinese text.
"""
import os
import sys

_WOWHELPER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _WOWHELPER_DIR not in sys.path:
    sys.path.insert(0, _WOWHELPER_DIR)

import navdrive  # noqa: E402
import navmenu  # noqa: E402


UI_TEXT_PATH = os.path.join(_WOWHELPER_DIR, "data", "npcmenu", "ui_text.tsv")


def _load_ui_keys():
    keys = {}
    with open(UI_TEXT_PATH, "r", encoding="utf-8") as f:
        for ln in f:
            ln = ln.rstrip("\n")
            if not ln or ln.startswith("#"):
                continue
            parts = ln.split("\t", 1)
            if len(parts) == 2:
                keys[parts[0].strip()] = parts[1]
    return keys


def _all_plain_keys():
    keys = set()
    keys.update(navmenu.PLAIN_HARD_KEYS.values())
    keys.update(k for _p, k in navmenu.PLAIN_HARD_PREFIXES)
    keys.update(navmenu.PLAIN_CR_VERDICTS.values())
    keys.update(k for _rx, k in navmenu.PLAIN_REFUSED_RULES)
    keys.add(navmenu.PLAIN_REFUSED_OTHER)
    keys.update(navmenu.PLAIN_WHY_KEYS.values())
    keys.update(k for _p, k in navmenu.PLAIN_WHY_PREFIXES)
    keys.update(navmenu.PLAIN_WORD_KEYS.values())
    keys.update(navmenu.PLAIN_MESH_WHY_KEYS.values())
    keys.update(k for _p, k in navmenu.PLAIN_MESH_WHY_PREFIXES)
    keys.update(k for _ph, k in navmenu.PROBE_PHRASE_KEYS)
    keys.add("probe_other")
    keys.add("nogo")
    for _word, place in navmenu.NOGO_PLACES:
        keys.add("nogo_" + place)
    # Direct keys returned by plain_reason / _pass_key
    keys.update([
        "dead", "blindgap", "wrongfloor", "standpocket", "stand_far", "near",
        "skipped", "usage", "waitgaveup", "stopfile", "combat", "notseen",
        "noroute", "noanswer", "needsdemo", "levelsgoal", "wrongwindow",
        "takenover", "leg_notarrived", "clickpick", "modkeys", "execrefused",
        "water",
    ])
    return sorted(keys)


def test_every_plain_reason_key_exists_in_ui_text():
    ui = _load_ui_keys()
    missing = []
    for k in _all_plain_keys():
        what_k = "why_%s_what" % k
        do_k = "why_%s_do" % k
        if not ui.get(what_k, "").strip():
            missing.append(what_k)
        if not ui.get(do_k, "").strip():
            missing.append(do_k)
    assert not missing, "Missing plain UI text entries in ui_text.tsv: %s" % missing


def test_navdrive_hard_results_map_to_plain_reason():
    ui = _load_ui_keys()
    unmapped = []
    for word in navdrive.HARD_RESULTS:
        key = navmenu.plain_reason(verdict="hard_stop", word=word, raw="HARD STOP (%s): test" % word)
        if not key or not ui.get("why_%s_what" % key, "").strip():
            unmapped.append((word, key))
    assert not unmapped, "navdrive.HARD_RESULTS unmapped in navmenu.plain_reason: %s" % unmapped


def test_navdrive_probe_why_phrases_map_specifically():
    assert navdrive.PROBE_WHY_PREFIX == navmenu.PROBE_PREFIX
    ui = _load_ui_keys()
    fallback = []
    for code, phrase in navdrive.PROBE_WHY.items():
        text = navdrive.probe_why_text(code, "detail").lower()
        key = navmenu.probe_key(text)
        if not key or key == "probe_other" or not ui.get("why_%s_what" % key, "").strip():
            fallback.append((code, phrase, key))
    assert not fallback, "navdrive.PROBE_WHY phrases fell through to probe_other: %s" % fallback


def test_core_source_files_ascii_lf_no_tabs():
    targets = [
        "navdrive.py",
        "navmenu.py",
        "navmap.py",
        "navlock.py",
        "walk_dedup.py",
        "WowHelperNav.cs",
        os.path.join("tests", "test_outcomes_contract.py"),
        os.path.join("tests", "test_navdrive_pytest.py"),
        os.path.join("tests", "test_navlock.py"),
        os.path.join("tests", "test_walk_dedup.py"),
        os.path.join("addon", "navhud_ref.py"),
    ]
    problems = []
    for rel in targets:
        p = os.path.join(_WOWHELPER_DIR, rel)
        raw = open(p, "rb").read()
        if b"\r" in raw:
            problems.append("%s: contains CR (CRLF)" % rel)
        if b"\t" in raw:
            problems.append("%s: contains TAB" % rel)
        try:
            raw.decode("ascii")
        except UnicodeDecodeError as e:
            problems.append("%s: non-ASCII byte at %d" % (rel, e.start))
    assert not problems, "Source hygiene violations: %s" % problems
