import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navdrive
import navmenu
import navsnap
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_compact_integration import tiny_context


@pytest.mark.parametrize("live,setting,inherited,want", [
    (True, True, None, "on"), (True, False, None, "off"),
    (True, None, None, None), (False, True, None, None),
    (True, True, "off", "off")])
def test_menu_compact_setting(monkeypatch, live, setting, inherited, want):
    monkeypatch.delenv("NAVDRIVE_COMPACT_MAP", raising=False)
    if inherited is not None:
        monkeypatch.setenv("NAVDRIVE_COMPACT_MAP", inherited)
    config = {} if setting is None else {"compact_map": setting}
    menu = navmenu.Menu(SimpleNamespace(config=config), None, None, live=live)
    assert menu._env().get("NAVDRIVE_COMPACT_MAP") == want


def test_status_matches_learner_in_new_process(tmp_path, monkeypatch):
    root = tmp_path / "nav"
    args = tiny_context(root, monkeypatch)
    monkeypatch.delenv("NAVDRIVE_COMPACT_MAP", raising=False)
    folder = root / "9922"
    for name in ("label_probe.tsv", "rule_conflicts.tsv"):
        (folder / name).write_bytes(b"header\n")
    full = navdrive.make_context(args, need_exec=False)[0]
    full.build_cache_autosave = False
    keys, attrs, stat = set(vars(full)), navsnap.pre_attrs(full), navsnap.cache_stat(full)
    full.ensure()
    navsnap.write_snapshot(full, keys, attrs, stat, say=lambda message: None)
    script = ("import navmap, navsnap, sys; navmap.NAVROOT=sys.argv[1]; "
              "sys.exit(navsnap.main(['status','--map','9922','--verify']))")
    def status():
        return subprocess.run([sys.executable, "-B", "-c", script, str(root)],
                              cwd=Path(navsnap.__file__).parent, capture_output=True, text=True)
    fresh = status()
    assert fresh.returncode == 0, fresh.stdout + fresh.stderr
    with (folder / "seed.tsv").open("ab") as file:
        file.write(b"\n")
    stale = status()
    assert stale.returncode == 1 and "seed.tsv" in stale.stdout
