"""Offline, no game client, native executors, or live mutexes."""
from pathlib import Path
import csv
import json
import shutil
import subprocess
import sys
import time
import os

import pytest

WH = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WH), str(WH / "hand_1126")]
import navmenu as nm
import navmenu_test as nt
import jennea_5497 as jt


def hud(point=jt.GARION, inside=True, count=101):
    return ("hud result=ok ok=1 map=1453 pos=%.4f,%.4f heading=293 speed=0.000 "
            "flags1=%s flags2=0x04001 hash=123456 target=0 npc=0 soft=0 itype=0 counter=%s focus=-"
            % (*point, "0x20407" if inside else "0x20007", count))


SUCCESS = ("interact2 result=window npc=5497 win=0x0020 itype=3 stand=49.5232,86.1576,293.0 "
           "how=key presses=1 clicks=0 wrong=0 closed=- press_yards=4.27\n"
           "standtalk result=window npc=5497 st_press=window st_close=0 pos=49.5232,86.1576")
MISS = "standtalk result=nosoft npc=5497 st_press=- st_close=0"


class Replay(jt.Trip):
    def __init__(self, readings, talk=SUCCESS):
        super().__init__({"exe": "nav_r38npc2.exe", "prefix_steps": ["anychar", "navchar:123456"]})
        self.readings = iter(readings)
        self.talk = talk
        self.ops = []

    def invoke(self, op):
        self.ops.append(op)
        if op == "hud":
            return next(self.readings)
        if op.startswith("walk2:"):
            return "walk2 result=arrived"
        assert op == "standtalk:5497:49.5600:85.8000:4.5:2:-:0"
        return self.talk


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv("WOWF_DISABLE_MUTEX", "1")
    monkeypatch.setenv("NAVMENU_NO_POS_READ", "1")


@pytest.fixture
def menu_data():
    root, paths = nt.make_fixture()
    try:
        nt._stay_cfg(paths, True, True)
        for name in ["npcs.tsv", "ui_text.tsv", "hand_routes.tsv", "round_hold_1453.tsv"]:
            shutil.copyfile(WH / "data/npcmenu" / name, Path(paths.data) / name)
        for name in ["mage_tower_tour_b5.sh", "jennea_5497.sh", "jennea_5497.py",
                     "mage_tower_exit.sh", "jennea_exit.sh"]:
            folder = Path(root) / "hand_1126"
            folder.mkdir(exist_ok=True)
            shutil.copyfile(WH / "hand_1126" / name, folder / name)
        with (Path(paths.nav) / "1453" / "nogo.tsv").open("w") as f:
            f.write("kind\tcoords\treason\nlevels\t48.80 86.70 38\tmage tower\n")
        shutil.copyfile(WH / "data/nav/1453/targets.tsv", Path(paths.nav) / "1453/targets.tsv")
        yield paths
    finally:
        shutil.rmtree(root)


def test_real_menu_dispatch_and_window(menu_data, capsys):
    trip = Replay([hud(), hud((49.5232, 86.1576))])
    assert trip.run("inside") == 0 and trip.ops[-1].startswith("standtalk:")
    assert len(trip.ops) == 4 and jt.FILES["there"] in trip.ops[1]
    out = capsys.readouterr().out
    launch = nt.UI6DLauncher(menu_data, outs=[out])
    frame = {"map": "1453", "pos": "48.9832,86.4920", "flags1": "0x20407"}
    m, buf, t = nt._int4_menu(menu_data, ["y", "ENTER"], launcher=launch,
                              reader=nt._int4_reader([frame]))
    assert not m._use_os_mutex
    npc = nt._npc_of(m, 5497)
    assert m.default_way(npc)[0] == "hand"
    m._plain_on = True
    garion = nt._npc_of(m, 211033)
    m.stay_after_visit(garion, "visited", "LEG 2 arrived pos=48.9832,86.4920\n")
    assert m.stay_read()["npc_id"] == "211033"
    m.confirm_and_run(npc, "hand")
    assert len(launch.calls) == 1, buf.getvalue()
    assert launch.calls[0][1].endswith("/jennea_5497.sh") and launch.calls[0][2] == "inside"
    assert t("jennea_local") in buf.getvalue()
    assert m.window_left_read()["npc_id"] == "5497", buf.getvalue()
    st = m.stay_read()
    assert st["npc_id"] == "5497" and st["back"].endswith("jennea_exit.sh")
    m._life = dict(state="ok", life="alive", map=1453, x=49.5232, y=86.1576, flags1="0x20407")
    assert m.stay_info(nt._npc_of(m, 270581), "visit")["script"].endswith("jennea_exit.sh")
    with (Path(menu_data.data) / "menu_runs.tsv").open(encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r["action"] == "hand_route"]
    assert [(r["npc_id"], r["verdict"]) for r in rows] == [("5497", "reached")]


def test_scope(menu_data):
    m, _, _ = nt._int4_menu(menu_data, [])
    n = nt._npc_of(m, 5497)
    m._plain_on = True
    m._life = {"map": 1453, "state": "ok", "life": "alive", "x": 51.34, "y": 86.81, "flags1": "0x20007"}
    cmd, _, script, _ = m.build_hand_commands(n, "T")
    assert "51.3464" in cmd and "86.8108" in cmd and script[-1] == "street"
    assert m.keep_env("hand", n) == {"HAND_KEEP_WINDOW": "5497"}
    assert m.build_hand_commands(nt._npc_of(m, 5498), "T")[2][1].endswith("mage_tower_tour_b5.sh")
    m._plain_on = False
    assert m.build_hand_commands(n, "T")[2][1].endswith("mage_tower_tour_b5.sh")
    assert m.portal_watch(m.d.hand_route(n))


@pytest.mark.parametrize("frame", [
    hud(jt.GARION, False), hud((48.46, 87.45)), hud().replace("1453", "1455"),
    hud().replace("20407", "24407"), hud().replace("focus=-", "focus=chat"),
    hud().replace("speed=0.000", "speed=9.100"), hud().replace("itype=0", "itype=3"),
    hud().replace("123456", "253223"), hud().replace("20407", "20427"), "hud result=bad",
])
def test_reject_unknown_start(frame):
    t = Replay([frame])
    with pytest.raises(jt.Halt):
        t.run("inside")
    assert t.ops == ["hud"]


def test_wrong_floor_at_destination():
    t = Replay([hud(), hud(jt.JENNEA, False)])
    with pytest.raises(jt.Halt):
        t.run("inside")
    assert not any(x.startswith("standtalk") for x in t.ops)


def test_beside_already():
    t = Replay([hud(jt.JENNEA)] * 2)
    assert t.run("inside") == 0
    assert not any(x.startswith("walk2:") for x in t.ops)


@pytest.mark.parametrize("fault", ["presses=2", "wrong=1", "clicks=1", "npc=5498", "press_yards=5.2"])
def test_no_false_success_or_keys_after_answer(fault, capsys):
    good = next(x for x in SUCCESS.split() if x.startswith(fault.split("=")[0]+"="))
    t = Replay([hud(), hud(jt.JENNEA)], SUCCESS.replace(good, fault, 1))
    with pytest.raises(jt.Halt):
        t.run("inside")
    assert t.ops[-1].startswith("standtalk:") and "ROUTE_TALK_KEEP" not in capsys.readouterr().out


def test_clean_miss_returns_once():
    t = Replay([hud(), hud(jt.JENNEA), hud(jt.JENNEA), hud()], MISS)
    assert t.run("inside") == 1
    assert sum("standtalk:" in op for op in t.ops) == 1
    assert jt.FILES["back"] in t.ops[-2]


def test_no_second_attempt_after_unconfirmed_key():
    t = Replay([hud(), hud(jt.JENNEA)], MISS.replace("st_press=-", "st_press=none"))
    with pytest.raises(jt.Halt):
        t.run("inside")
    assert len(t.ops) == 4 and t.ops[-1].startswith("standtalk:")


@pytest.mark.parametrize("path", ["data/nav/STOP", "data/nav/1453/STOP", "data/npcmenu/ROUND_STOP",
                                  "logs/nav_blind.flag"])
def test_stop_prevents_input(path, monkeypatch, tmp_path):
    monkeypatch.setattr(jt, "ROOT", tmp_path)
    monkeypatch.setattr(jt, "LOGS", tmp_path / "logs")
    (tmp_path / "BARWATCH_STOP").touch()
    flag = tmp_path / path
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.touch()
    with pytest.raises(jt.Halt, match="stop|blindgap"):
        Replay([]).guard()


@pytest.mark.parametrize("bad", ["arrived", "nojump", "second_jump", "landfar", "frozen", None])
def test_street_requires_landing(monkeypatch, tmp_path, bad):
    t = Replay([hud(jt.STREET, False)] + [hud(jt.LAND, True, 100 if bad == "frozen" else i)
               for i in range(8)] + [hud(jt.LAND), hud(), hud(jt.JENNEA)])
    original = t.invoke
    def invoke(op):
        if jt.FILES["entry"] in op:
            t.ops.append(op)
            return "walk2 result=%s log=%s" % ("arrived" if bad == "arrived" else "portal_landed",
                                                 tmp_path / "walk2_42.csv")
        return original(op)
    t.invoke = invoke
    monkeypatch.setattr(jt, "LOGS", tmp_path)
    monkeypatch.setattr(jt.mt_portal, "read_csv", lambda p: [])
    monkeypatch.setattr(jt.mt_portal, "judge", lambda rows, dest:
                        {"verdict": bad if bad in ("nojump", "second_jump", "landfar") else "jumped"})
    times = iter(range(8))
    monkeypatch.setattr(jt.time, "sleep", lambda _: None)
    monkeypatch.setattr(jt.time, "monotonic", lambda: next(times))
    if bad:
        with pytest.raises(jt.Halt):
            t.run("street")
        assert not any(jt.FILES["landing"] in a or "standtalk:" in a for a in t.ops)
    else:
        assert t.run("street") == 0 and t.ops[-1].startswith("standtalk:")


@pytest.mark.parametrize("target", [0, 270581])
def test_name_miss_for_first_and_repeat(target):
    text = ("(requested NPC window not confirmed at stand 1 (selectlabel none (target %s, no_match))): "
            "the state stays visited (revisit_failed noted)" % target)
    for v in ("revisit_failed", "unreached"):
        assert nm.plain_reason(v, "", text) == "label_nomatch"
    assert nm.plain_reason("revisit_failed", "", "wrong npc answers " + text) == "wrongwindow"
    assert nm.plain_reason("revisit_failed", "", text.replace("no_match", "similar_labels")) != "label_nomatch"
    assert nm.plain_reason("revisit_failed", "", "no_match") != "label_nomatch"
    assert nm.plain_reason("wrong_floor_suspected", "", text) == "wrongfloor"
    assert nm.plain_reason("visited", "", text) != "label_nomatch"


@pytest.mark.parametrize("origin,mode", [(jt.GARION, "inside"), (jt.JENNEA, "inside"),
                                          (jt.STREET, "street")])
def test_switch_origin_before_launch(menu_data, origin, mode):
    m, _, _ = nt._int4_menu(menu_data, [])
    m._plain_on = True
    npc = nt._npc_of(m, 5497)
    m._life = {"state": "ok", "map": 1453, "x": origin[0], "y": origin[1],
               "life": "alive", "flags1": "0x20407" if mode == "inside" else "0x20007"}
    assert m.build_hand_commands(npc, "T")[2][-1] == mode
    changed = hud(jt.STREET, False) if mode == "inside" else hud(jt.GARION)
    t = Replay([changed])
    with pytest.raises(jt.Halt):
        t.run(mode)
    assert t.ops == ["hud"]


def test_exit_back_to_guarded_ramp(monkeypatch, tmp_path, capsys):
    called = []
    (tmp_path / "BARWATCH_STOP").touch()
    monkeypatch.setattr(jt, "ROOT", tmp_path)
    monkeypatch.setattr(jt, "LOGS", tmp_path)
    from types import SimpleNamespace
    def fake_run(cmd, cwd):
        called.append(cmd)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(jt.subprocess, "run", fake_run)
    monkeypatch.setattr(jt.check_env, "BASH", str(tmp_path / "bash.exe"))
    (tmp_path / "bash.exe").touch()
    t = Replay([hud(jt.JENNEA), hud(), hud(jt.STREET, False)])
    assert t.run("exit") == 0
    assert called == [[str(tmp_path / "bash.exe"), "hand_1126/mage_tower_exit.sh"]]
    assert jt.FILES["back"] in t.ops[1]
    assert "standtalk" not in str(t.ops)
    t = Replay([hud(jt.JENNEA), hud(jt.LAND)])
    with pytest.raises(jt.Halt):
        t.run("exit")
    assert len(called) == 1


def test_the_bash_of_the_way_out_is_git_bash():
    assert jt.check_env.BASH == nm.Paths().bash                 # what the menu starts every script with
    if not os.path.isfile(jt.check_env.BASH):
        pytest.skip("no Git Bash on this computer")
    r = subprocess.run([jt.check_env.BASH, "-c", "uname -o"], capture_output=True, text=True, timeout=20)
    assert (r.returncode, r.stdout) == (0, "Msys\n")


@pytest.mark.parametrize("mode,tag,walked", [("exit", "MAGE_EXIT_END", []),
                                             ("street", "ROUTE_TALK_END", ["entry", "landing", "there"])])
def test_no_step_back_without_git_bash(mode, tag, walked, monkeypatch, tmp_path, capsys):
    t = Replay(([hud(jt.STREET, False), hud(), hud(jt.JENNEA)] if walked else []) + [hud(jt.JENNEA)], MISS)
    legs = []
    monkeypatch.setattr(t, "walk", lambda key, seconds: legs.append(key))
    monkeypatch.setattr(jt, "Trip", lambda config: t)
    monkeypatch.setattr(jt.subprocess, "run", None)
    monkeypatch.setattr(jt.check_env, "BASH", str(tmp_path / "bash.exe"))
    monkeypatch.setenv("HAND_KEEP_WINDOW", "5497")
    assert jt.main(mode) == 4 and legs == walked
    out = capsys.readouterr().out
    assert out.splitlines()[-2:] == ["no Git Bash: " + str(tmp_path / "bash.exe"),
                                     tag + " code=4 why=notback pos=49.5240,86.1248"]
    assert nm.plain_reason("script", "notback", nm.script_raw(out), ["notseen"]) == "notback"   # the menu has words for it


def test_all_ramp_markers_and_return():
    def path(key):
        return [(float(x.split()[1]), float(x.split()[2])) for x in
                (jt.ROOM / jt.FILES[key]).read_text(encoding="ascii").splitlines() if x.startswith("p ")]
    assert path("back") == path("there")[::-1]
    assert path("there")[0] == jt.GARION and path("there")[-1] == jt.JENNEA
    assert path("landing")[0] == jt.LAND and path("landing")[-1] == jt.GARION
    ramp = path("entry")
    assert ramp[0] == jt.STREET
    assert "# portalend 48.1784 88.1904" in (jt.ROOM / jt.FILES["entry"]).read_text()
    cursor = 0
    for xy in [(48.0112,87.1972), (48.9812,85.0540), (49.6232,86.2430), (49.1476,87.6836),
               (48.6568,87.398), (49.1660,86.9992), (49.2682,87.4724), (48.7272,88.1252)]:
        gap, cursor = min((jt.distance(q, xy), i) for i, q in enumerate(ramp) if i >= cursor)
        assert gap <= 2.5
        cursor += 1


def test_abort_when_window_unverified():
    t = Replay([hud(jt.JENNEA), hud(jt.JENNEA)], SUCCESS.replace("npc=5497", "npc=211033"))
    with pytest.raises(jt.Halt, match="wrongwindow"):
        t.run("inside")
    assert t.ops[-1].startswith("standtalk:")


def test_refuse_unrecognized_client():
    with pytest.raises(jt.Halt):
        jt.Trip({"exe": "nav_r21.exe", "prefix_steps": ["anychar", "navchar:123456"]})


def test_the_character_is_the_one_of_the_settings():
    t = Replay([hud().replace("123456", "4711"), hud(jt.JENNEA).replace("123456", "4711")])
    jt.Trip.__init__(t, {"exe": "nav_r38npc2.exe", "prefix_steps": ["anychar", "navchar:4711"]})
    assert t.run("inside") == 0
    t.readings = iter([hud()])                                  # somebody else is logged in
    with pytest.raises(jt.Halt, match="nopos"):
        t.run("inside")


@pytest.mark.parametrize("steps", [["anychar", "navchar:PLAYER_HASH_HERE"], ["anychar"], ["navchar:4711", "anychar"],
                                   ["anychar", "navchar:1", "navchar:2"], ["anychar", "navchar:0"], []])
def test_no_character_in_the_settings(steps, monkeypatch, tmp_path, capsys):
    (tmp_path / "data/nav").mkdir(parents=True)
    (tmp_path / "data/nav/config.json").write_text(json.dumps({"exe": "nav_r38npc2.exe", "prefix_steps": steps}), "ascii")
    monkeypatch.setattr(jt, "ROOT", tmp_path)
    monkeypatch.setattr(jt.subprocess, "run", None)
    monkeypatch.setenv("HAND_KEEP_WINDOW", "5497")
    for mode, tag in (("inside", "ROUTE_TALK_END"), ("exit", "MAGE_EXIT_END")):
        assert jt.main(mode) == 4
        assert capsys.readouterr().out.splitlines()[-1] == tag + " code=4 why=usage pos=-"
    assert nm.plain_reason("script", "usage") == "usage"        # the menu has words for it


STALL = ("walk2 result=stall idx=18/23 pos=48.7568,86.6880 facing=184.1 dist_yd=23.69 "
         "ms=6248 cycles=82 cycle_ms=75/798 cross_max_yd=0.32 reaims=0 "
         "stall=48.7568,86.6880,184.1 flags1=0x20407 flags2=0x04000 arr_err_yd=1.42")
OLD = ("MTPORTAL verdict=jumped\nMTSETTLE verdict=settled\nroute in: route_J_landing.txt\n"
       + STALL + "\nROUTE_TALK_END code=4 why=legstop pos=48.1980,88.1612\n")


def test_bad_bend_and_interaction_margin():
    route = (jt.ROOM / jt.FILES["landing"]).read_text(encoding="ascii").splitlines()
    pts = [tuple(map(float, l.split()[1:3])) for l in route if l.startswith("p ")]
    assert all("stop" not in l for l in route[:-1])
    assert all(b[1] < a[1] and b[0] >= a[0] for a,b in zip(pts, pts[1:]))
    for a,b in zip(pts, pts[1:]):
        for t in range(21):
            p = tuple(x + (y-x)*t/20 for x,y in zip(a,b))
            assert jt.distance(p, jt.REJOIN) > 3.5
    assert jt.distance(jt.JENNEA, jt.NPC) < 4.0
    assert jt.distance((49.5232, 86.1576), jt.JENNEA) <= 0.8
    assert jt.distance((48.1980, 88.1612), pts[0]) <= 1.5


@pytest.mark.parametrize("pos", ["-", "0,0", "bad", "nan,2.0", "43,inf", "1000,10", None])
def test_unknown_walk_end_cannot_reuse_start(pos):
    t = Replay([])
    t.pos = "48.1980,88.1612"
    t.invoke = lambda op: "walk2 result=stall" + (" pos="+pos if pos else "")
    with pytest.raises(jt.Halt, match="jennea_stall"):
        t.walk("landing", 20)
    assert t.pos == "-"


def test_real_stall_end_and_menu(monkeypatch, capsys, menu_data):
    class Blocked(Replay):
        def __init__(self, config):
            super().__init__([hud(jt.STREET, False)])
        def walk(self, key, seconds):
            if key == "entry":
                self.pos = "48.1980,88.1612"
                return
            return super().walk(key, seconds)
        def invoke(self, op):
            if op == "hud":
                return super().invoke(op)
            assert jt.FILES["landing"] in op
            print(STALL)
            return STALL
    monkeypatch.setattr(jt, "Trip", Blocked)
    monkeypatch.setenv("HAND_KEEP_WINDOW", "5497")
    assert jt.main("street") == 4
    out = capsys.readouterr().out
    assert out.endswith("ROUTE_TALK_END code=4 why=jennea_stall pos=48.7568,86.6880\n")
    assert "48.1980" not in out and "interact2" not in out
    assert nm.plain_reason("script", "jennea_stall", nm.script_raw(out)) == "jennea_stall"
    launch = nt.UI6DLauncher(menu_data, outs=[out], rcs=[4])
    frame = {"map": "1453", "pos": "51.3464,86.8108", "flags1": "0x20007"}
    m, buf, tr = nt._int4_menu(menu_data, ["y", "ENTER"], launcher=launch,
                               reader=nt._int4_reader([frame]))
    m._plain_on = True
    m.confirm_and_run(nt._npc_of(m, 5497), "hand")
    rendered = "".join(buf.getvalue().split())
    assert "".join(tr("why_jennea_stall_what").split()) in rendered, rendered[-900:]
    assert "48.7568,86.6880" in rendered and "48.1980,88.1612" not in rendered
    assert "".join(tr("why_legstop_what").split()) not in rendered and "interact2" not in rendered


def prior(tmp_path, monkeypatch, text=OLD, npc="5497"):
    logs = tmp_path / "logs"
    logs.mkdir()
    menu = tmp_path / "data/npcmenu"
    menu.mkdir(parents=True)
    monkeypatch.setattr(jt, "LOGS", logs)
    monkeypatch.setattr(jt, "ROOT", tmp_path)
    name = "menu_hand_5497_1230_181522.txt"
    (menu / "menu_runs.tsv").write_text(
        "map_id\tnpc_id\taction\tverdict\tlog_name\n1453\t"+npc+"\thand_route\tfailed\t"+name+"\n",
        encoding="utf-8")
    (logs / name).write_text(text, encoding="utf-8")
    os.utime(logs / name, (time.time() - 60,) * 2)      # a file written just now can be newer than time.time()
    return logs / name


def stopped():
    return hud(jt.REJOIN).replace("heading=293", "heading=184.1")


def test_resume_verified_start(tmp_path, monkeypatch, menu_data):
    prior(tmp_path, monkeypatch)
    t = Replay([stopped(), hud(), hud(jt.JENNEA)])
    assert t.run("inside") == 0
    assert jt.FILES["rejoin"] in t.ops[1] and jt.FILES["there"] in t.ops[3]
    assert len(t.ops) == 6 and t.ops[-1].startswith("standtalk:")
    m, _, _ = nt._int4_menu(menu_data, [])
    n = nt._npc_of(m, 5497)
    m._plain_on = True
    m._life = dict(map=1453, state="ok", life="alive", x=jt.REJOIN[0], y=jt.REJOIN[1],
                   flags1="0x20407")
    assert m.build_hand_commands(n, "T")[2][-1] == "inside"
    assert not nm.jennea_inside(n, dict(m._life, flags1="0x20007"))
    assert not nm.jennea_inside(n, dict(m._life, life="dead"))
    assert not nm.jennea_inside(n, dict(m._life, x=48.77))
    assert not nm.jennea_inside(nt._npc_of(m, 5498), m._life)


@pytest.mark.parametrize("fault", ["old", "npc", "otherfloor", "unsettled", "rotated", "absent",
                                   "different", "extra", "moved", "unknown", "wrongidx"])
def test_no_blind_rejoin(tmp_path, monkeypatch, fault):
    frame = stopped()
    log = prior(tmp_path, monkeypatch, npc="5498" if fault=="npc" else "5497")
    if fault == "old":
        os.utime(log, (1,1))
    if fault == "absent":
        log.unlink()
    if fault == "rotated":
        frame = frame.replace("heading=184.1", "heading=200")
    if fault == "moved":
        frame = frame.replace("48.7568", "48.7792")
    if fault == "otherfloor":
        frame = frame.replace("20407", "20007")
    if fault == "unsettled":
        log.write_text(OLD.replace("settled", "second_jump"))
    if fault == "different":
        log.write_text(OLD.replace("48.7568", "48.7468"))
    if fault == "wrongidx":
        log.write_text(OLD.replace("18/23", "17/23"))
    if fault == "extra":
        log.write_text(OLD + "walk2 result=arrived\n")
    if fault == "unknown":
        log.write_text("walk2 result=stall\n")
    t = Replay([frame])
    with pytest.raises(jt.Halt):
        t.run("inside")
    assert t.ops == ["hud"]


def test_rejoin_must_reach_garion(tmp_path, monkeypatch):
    prior(tmp_path, monkeypatch)
    t = Replay([stopped(), hud(jt.REJOIN)])
    with pytest.raises(jt.Halt, match="notstart"):
        t.run("inside")
    assert len(t.ops) == 3 and jt.FILES["rejoin"] in t.ops[1]
