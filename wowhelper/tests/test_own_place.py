"""The programs that go with the menu work on any computer and for any player: none of them names a folder of the computer
it was written on, or somebody's character, or starts one particular old build of the executor. (What they use instead
is in navhome.sh and navhome.py.)"""
import csv
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[2]
NOBODY = {"12345", "1234567890"}        # the characters of the examples and tests

# what the menu can reach, folder by folder; the launchers of the recorded ways come from hand_routes.tsv
PROGRAMS = {
    ".": """
        setup.bat""",
    "wowhelper": """
        WowHelper.cs WowHelperNav.cs build_nav.py check_env.py corridor_map.py corridor_smooth.py
        darkshore_trip.py hopsmooth.py menu_map_wait.py menu_round_batch.sh mesh_connector.py
        mesh_transfer.py nav_planner_v2.py nav_supervisor.py navarrival.py navbends.py navbw_owner.py
        navclosewalk.py navdense.py navdrive.py navexitcut.py navfloor.py navgap.py navgo.sh
        navgo_capture.py navgo_menu_stop.sh navgo_wait.sh navhome.py navhome.sh navhud_probe_r2.py
        navhud_samples.py navlastwalk.py navleg_read.py navleg_road.py navlocalturn.py navlock.py navmap.py
        navmenu.bat navmenu.py navmenu_dry.bat navmenu_report.py navmenu_test.py navmenustop.py navpause.py
        navpausetram.py navportalstep.py navprime.py navready.py navrisk.py navroute_rows.py navrunbend.py
        navshape_delta.py navsim.py navsmallreach.py navsnap.py navsnap_cold.py navsnap_delta.py
        navsnap_floor.py navsnap_jobs.py navstage.py navstandrank.py navstandretry.py navstandtail.py
        navstreetview.py navthrough.py navtowerentry.py navwalkout.py navwatergate.py npcmenu_build.py
        npcmenu_store.py npcmenu_wdb.py prepare_plans.py questdb.py questtrace.py safety_latch.py servicenpc.py
        setup_all.py stand_canonical.py street_continuation.py tower_corner.py walk_dedup.py""",
    "wowhelper/addon/NavHud": """
        NavHud.lua""",
    "wowhelper/addon": """
        navhud_ref.py""",
    "wowhelper/doorprobe": """
        doorprobe.py mmpath.py""",
    "wowhelper/elwynn_hand": """
        to_goldshire.sh to_goldshire_r28.sh to_stormwind_r28.sh""",
    "wowhelper/hand_1126": """
        add_route.py approach.py approach_core.py approach_lib.sh bw_guard.sh chase.sh chase_launch.sh
        chase_lib.py chase_reroute.py clickpick.py clickpick.sh clickpick_core.py clickpick_lib.sh h.sh
        jennea_5497.py jennea_5497.sh jennea_exit.sh
        mage_tower_exit.sh mage_tower_tour_b5.sh meshgo.sh mmgo.sh mt_portal.py patrol.sh patrol_b5.sh
        pick_lib.sh planner_reply.sh rev_route.py route_talk.sh seek.sh seek_launch.sh standtalk_lib.sh
        step.sh""",
    "wowhelper/tests": """
        ownplace.py""",
    "wowhelper/tram_hand": """
        cyan2.py cyan3.py menu_tram_ride_to_stormwind.sh menu_tram_to_ironforge.sh stop_guard.py
        tram_ourcar.py tram_to_ironforge.sh tram_to_ironforge_car700.sh tram_to_ironforge_car700_v2.sh""",
    "wowhelper_dev/mesh3d": """
        build_mesh3d.py""",
    "wowhelper_dev/mesh3d/code": """
        casc_read.py collide.py doodad_collision.py meshnav.py meshnav_loop.py pace.py plangate.py
        seek_ready.py seekplan.py stand.py walkmesh.py wmo_geom.py""",
    "wowhelper_dev/rules_check": """
        rules_check.py""",
}


def launchers():
    with open(ROOT / "wowhelper/data/npcmenu/hand_routes.tsv", encoding="utf-8", newline="") as f:
        rows = [ln for ln in f if not ln.startswith("#")]
    return {"wowhelper/" + r["script"] for r in csv.DictReader(rows, delimiter="\t", quoting=csv.QUOTE_NONE) if r["script"]}


# a copy of the project may leave parts of it out: what is not there is not looked at
FILES = sorted(n for n in {f + "/" + n for f, names in PROGRAMS.items() for n in names.split()} | launchers()
               if (ROOT / n).is_file())


def own_folder():
    """This project's folder as the programs could have it written in them: E:\\x\\y, E:\\\\x\\\\y, E:/x/y and /e/x/y."""
    parts = [re.escape(p) for p in ROOT.parts[1:]]
    drive = re.escape(ROOT.drive[:1])
    return r"(?:%s:|/%s)[\\/]+%s(?![\w-])" % (drive, drive, r"[\\/]+".join(parts))


RULES = [
    ("the folder of this project", own_folder()),
    ("somebody's own folder", r"(?:[a-z]:|/[a-z])[\\/]+users[\\/]+\w"),
    ("a folder with the game in it", r"(?:[a-z]:|/[a-z])[\\/]+(?:[^\\/\n\"']+[\\/]+)*world of warcraft"),
    ("a fixed folder to go to", r"^\s*(?:CDPATH= *)?cd +[\"']?(?:[a-z]:|/[a-z]/)"),
]


def test_the_list_is_the_project():
    assert {"wowhelper/navmenu.py", "wowhelper/navdrive.py", "wowhelper/navgo.sh", "wowhelper/hand_1126/h.sh",
            "wowhelper/navhome.sh"} <= set(FILES)


@pytest.mark.parametrize("what,rule", RULES, ids=[w.replace(" ", "_") for w, _ in RULES])
def test_no_program_names(what, rule):
    rx = re.compile(rule, re.I | re.M)
    found = []
    for name in FILES:
        text = (ROOT / name).read_text("utf-8")
        found += ["%s:%d" % (name, text.count("\n", 0, m.start()) + 1) for m in rx.finditer(text)]
    assert not found, "%s: %s" % (what, found)


def test_no_program_names_a_character():
    """The number belongs in data/nav/config.json alone. (WowHelperNav.cs checks its own reading with made-up ones.)"""
    rx = re.compile(r"(?:navchar:|\bhash *= *[\"']?|\bhash[\"'] *[,:] *[\"']?)(\d{4,})", re.I)
    found = [(name, m.group(1)) for name in FILES if not name.endswith(".cs")
             for m in rx.finditer((ROOT / name).read_text("utf-8")) if m.group(1) not in NOBODY]
    assert not found


def test_no_script_starts_an_old_build_itself():
    """nav_rec.exe is always there (build_nav.py makes it); every other name goes through nh_exe of navhome.sh."""
    found = [(name, m.group(0)) for name in FILES if name.endswith(".sh")
             for ln in (ROOT / name).read_text("utf-8").split("\n") if not ln.lstrip().startswith("#")
             for m in re.finditer(r"\./(?!nav_rec\.exe)\w+\.exe", ln)]
    assert not found


def test_no_program_starts_a_plain_bash():
    """Windows looks in System32 before PATH, and with WSL a bash.exe is there that is not Git's (check_env.BASH)."""
    rx = re.compile(r"""(?:\[|(?:run|[Pp]open|call|output|system|start)\(\(?)\s*["'](?:ba)?sh(?:\.exe)?["' ]""")
    assert rx.search('run(["bash", "x.sh"], cwd=ROOT)') and rx.search("os.system('bash x.sh')")
    found = [p.name for folder in PROGRAMS if folder != "wowhelper/tests" for p in (ROOT / folder).glob("*.py")
             if p.name != "navmenu_test.py" and rx.search(p.read_text("utf-8"))]
    assert not found


def test_a_script_calls_the_monitor_only_when_it_is_there():
    """barwatch.sh belongs to another program: the walking scripts must work without it, and without an error line."""
    found = [(name, ln.strip()) for name in FILES if name.endswith(".sh")
             for ln in (ROOT / name).read_text("utf-8").split("\n") if re.match(r"[^#]*\bbash +[^ ]*barwatch\.sh", ln)
             and not ln.lstrip().startswith("[ ! -f barwatch.sh ] || bash barwatch.sh ")]
    assert not found


def test_the_rules_find_what_they_are_for():
    mine = str(ROOT)
    posix = "/" + mine[0].lower() + mine[2:].replace("\\", "/")
    samples = [mine, mine.replace("\\", "\\\\"), mine.replace("\\", "/"), posix + "/wowhelper", mine.upper()] if ROOT.drive else []
    for text in samples:
        assert re.search(RULES[0][1], "x=%s\n" % text, re.I), text
    for i, text in [(1, "C:" + "\\Users\\somebody\\x"), (1, "/c/" + "Users/x"), (2, "D:" + "\\World of Warcraft\\_x_"),
                    (2, "C:/Program Files (x86)/" + "World of Warcraft"), (3, 'cd "/d/' + 'x" || exit 9'), (3, "  cd D:" + "/x")]:
        assert re.search(RULES[i][1], text, re.I | re.M), text
    assert not re.search(RULES[2][1], 'FindWindow("World of Warcraft")', re.I)
