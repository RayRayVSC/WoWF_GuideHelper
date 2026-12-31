"""Gives a test's own folder what the .sh files look for next to themselves: navhome.sh and data/nav/config.json."""
import json
from pathlib import Path
import shutil

WOWHELPER = Path(__file__).resolve().parents[1]
NUMBER = "12345"            # the character of the fixtures, nobody's own


def settle(folder, number=NUMBER, exe="nav_fixture.exe"):
    """folder becomes a wowhelper folder for the scripts copied into it: they find it from their own place, read the
    character's number there and, for a build that is not there, the name exe. No program is made."""
    config = Path(folder) / "data/nav/config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps({"exe": exe, "prefix_steps": ["navchar:%s" % number]}), "ascii")
    shutil.copyfile(WOWHELPER / "navhome.sh", Path(folder) / "navhome.sh")
