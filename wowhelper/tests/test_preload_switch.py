"""(2026-12-23) navgo.sh runs its compact pre-read only when NAVGO_MENU_PRELOAD=1 asks for it.

The script is never started: its text is read, the condition of the pre-read block is cut out, and bash evaluates that
condition alone (it comes in through the environment, so no command line names the script)."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "navgo.sh"
ASK = 'if eval "$PRE_READ_IF"; then echo yes; else echo no; fi'


def condition():
    """The text between 'if' and '; then' of the one block that starts the pre-read."""
    text = SCRIPT.read_bytes().decode("ascii")
    assert text.count("--menu-preload") == 1
    block = text[:text.index("--menu-preload")]
    return block[block.rindex("\nif ") + len("\nif "):block.rindex("; then\n")]


def shell():
    """The shell itself, not Git's bin wrapper (which would start it as a second process)."""
    p = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/usr/bin/bash.exe"
    found = str(p) if os.name == "nt" and p.is_file() else shutil.which("bash")
    if not found:
        pytest.skip("no bash")
    return found


@pytest.mark.parametrize("value,runs", [(None, "no"), ("0", "no"), ("1", "yes"), ("2", "no")])
def test_pre_read_runs_only_when_switched_on(tmp_path, value, runs):
    """Everything else the condition asks for is given; 'yes' for 1 shows that only the switch decides."""
    (tmp_path / "navprime.py").touch()
    env = {k: v for k, v in os.environ.items() if not k.startswith("NAV") and k != "BASH_ENV"}
    env.update(PRE_READ_IF=condition(), MAP="1453", NAME="menu_visit_5484_1223_020304.txt", NAVDRIVE_MENU_HANDOFF="1",
               NAVDRIVE_COMPACT_MAP="on", NAVDRIVE_INCREMENTAL_SNAPSHOT="1", NAVGO_MENU_CANCEL_FILE="cancel.txt")
    if value is not None:
        env["NAVGO_MENU_PRELOAD"] = value
    r = subprocess.run([shell(), "--noprofile", "--norc", "-c", ASK, "x", "visit", "5484"], cwd=tmp_path, env=env,
                       capture_output=True, text=True, timeout=30)
    assert (r.returncode, r.stdout.strip(), r.stderr) == (0, runs, "")
