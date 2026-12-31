"""Read actual menu JSON and exercise the child environment with a private navigation context."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import navmenu


def menu_env(tmp_path, config, live=True):
    settings = tmp_path/"menu"
    settings.mkdir()
    (settings/"npcs.tsv").write_bytes(b"npc_id\tmap_id\n")
    (settings/"menu_config.json").write_text(json.dumps(config), encoding="utf-8")
    data = navmenu.MenuData(str(settings), str(tmp_path/"nav"), None)
    return navmenu.Menu(data, None, None, live=live)._env({"NAVDRIVE_MENU_HANDOFF":"1"})


@pytest.mark.parametrize("value,live,inherited,want", [
    (True,True,None,"1"), (False,True,None,"0"), (None,True,None,None),
    ("false",True,None,None), (True,False,None,None), (True,True,"0","0"), (False,True,"1","1")])
def test_incremental_preference_is_opt_in(tmp_path, monkeypatch, value, live, inherited, want):
    variable = "NAVDRIVE_INCREMENTAL_SNAPSHOT"
    monkeypatch.delenv(variable, raising=False)
    if inherited is not None:
        monkeypatch.setenv(variable,inherited)
    config = {"compact_map":True}
    if value is not None:
        config["compact_incremental_snapshot"] = value
    assert menu_env(tmp_path, config, live).get(variable) == want


def test_normal_menu_settings_reach_private_driver_context(tmp_path, monkeypatch):
    for var in ("NAVDRIVE_INCREMENTAL_SNAPSHOT","NAVDRIVE_COMPACT_MAP","NAVMAP_FULL_BUILD"):
        monkeypatch.delenv(var, raising=False)
    child_env = menu_env(tmp_path, {"compact_map":True,"compact_incremental_snapshot":True})
    root = tmp_path/"nav"
    root.mkdir(exist_ok=True)
    (root/"scales.tsv").write_bytes(b"map\tsx\tsy\tnote\n9922\t2\t2\tfixture\n")
    # The child imports the driver first, as a real departure does. No executor or game input is created.
    script = """
from pathlib import Path
from types import SimpleNamespace
import sys, navdrive, navmap, navsnap
navmap.NAVROOT = sys.argv[1]
args = SimpleNamespace(map=9922,sim=None,cmd="visit",dry_run=True,from_=None,fresh=False)
navsnap.rivals = lambda *args, **kwargs: []
def order():
    m, executor, log, cfg, where, _ = navdrive.make_context(args, need_exec=False)
    assert executor is None and navsnap.mode_on(m)
    navdrive.Driver(m, None, log, cfg, where)
    return m
first = order()
for y in (50,72):
    first.log_walked("exec:lane%d" % y, [(i,50+i*.5,y,"0x20007") for i in range(44)])
initial = navmap.NavMap(9922)
initial.build_cache_autosave = False
navdrive.Driver(initial, None, lambda line: None, navdrive.load_config(), initial.dir)
attrs, keys = navsnap.pre_attrs(initial), set(vars(initial))
initial.build()
initial.save_build_cache()
data = navsnap.write_snapshot(initial,keys,attrs,navsnap.cache_stat(initial),say=lambda line: None)
assert "builder.pkl" in data["files"]
first.log_water([(60,50,2.5)], "swim","latest visit")
next_order = order()
next_order.load_build_cache = lambda *a, **kw: sys.exit("reopened the complete cache")
next_order.ensure()
assert next_order._snap.get("incremental")
assert not next_order.plan((52,50),(69,50),explore=False).ok
assert next_order.plan((52,72),(69,72),explore=False).ok
print("verified private departure")
"""
    candidate = Path(navmenu.__file__).parent
    result = subprocess.run([sys.executable,"-B","-c",script,str(root)], cwd=candidate, env=child_env,
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0 and "verified private departure" in result.stdout, result.stdout + result.stderr


def test_consecutive_menu_confirmations_pass_both_settings(monkeypatch):
    import navmenu_test as fixture
    monkeypatch.delenv("NAVDRIVE_COMPACT_MAP", raising=False)
    monkeypatch.delenv("NAVDRIVE_INCREMENTAL_SNAPSHOT", raising=False)
    root, paths = fixture.make_fixture()
    try:
        config = Path(paths.data)/"menu_config.json"
        settings = json.loads(config.read_text(encoding="utf-8-sig")) if config.exists() else {}
        settings.update(compact_map=True, compact_incremental_snapshot=True)
        config.write_text(json.dumps(settings), encoding="utf-8")
        launcher = fixture.U6eLauncher(paths,[fixture._u6e_visit_spec("1002"),fixture._u6e_go_full("62.1","32.2")])
        menu, _, _ = fixture.make_menu(paths, ["y","ENTER","y","ENTER"], live=True,
                                       launcher=launcher, proc_lister=lambda: [])
        npc = fixture._npc_of(menu,1002)
        menu.confirm_and_run(npc,"visit")
        menu.confirm_and_run(npc,"go")
        keys = ("NAVDRIVE_COMPACT_MAP","NAVDRIVE_INCREMENTAL_SNAPSHOT","NAVDRIVE_MENU_HANDOFF")
        assert [tuple(env[k] for k in keys) for env in launcher.envs] == [("on","1","1")]*2
    finally:
        shutil.rmtree(root)
