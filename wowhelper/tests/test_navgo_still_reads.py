"""The departure wait counts consecutive stationary HUD frames. No game tools run."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from .ownplace import settle


BASE = Path(__file__).resolve().parents[1]
SAME = "hud result=ok focus=- pos=1,2 speed=0.000"
CHANGED = SAME.replace("1,2", "2,2")
MOVING = SAME.replace("0.000", "9.100")
FOCUSED = SAME.replace("focus=-", "focus=chat")


@pytest.mark.parametrize("reads,frames,expected", [
    (2, [SAME, SAME], 2),
    (5, [SAME] * 5, 5),
    (2, [SAME, MOVING, SAME, SAME], 4),
    (2, [SAME, FOCUSED, SAME, SAME], 4),
    (2, [SAME, CHANGED, CHANGED], 3),
    (2, [SAME, "hud result=lost", SAME, SAME], 4),
    (2, [SAME.replace("ok", "lost"), SAME, SAME], 3),
    (2, [SAME.replace("1,2", "-")] * 2 + [SAME, SAME], 4),
])
def test_departure_still_sequence(tmp_path, reads, frames, expected):
    bash = shutil.which("bash") if os.name != "nt" else "C:/Program Files/Git/bin/bash.exe"
    if not bash or not Path(bash).is_file():
        pytest.skip("Bash required")
    # Isolate the production wait loop; the executable paths and final launcher
    # are replaced with file-only fixtures before the copy is run.
    script = (BASE / "navgo_wait.sh").read_text("ascii")
    for old, new in [
        ('CDPATH= cd "$AT" || exit 9\n', 'CDPATH= cd "$AT" || exit 9\nsleep() { :; }\n'),
        ("./nav_rec.exe", "bash ./read-frame"),
        ("./navgo.sh", "bash ./finish"),
    ]:
        assert old in script
        script = script.replace(old, new)
    assert "./nav_rec.exe" not in script and "./navgo.sh" not in script
    settle(tmp_path)
    (tmp_path / "wait-fixture").write_bytes(script.encode("ascii"))
    (tmp_path / "read-frame").write_bytes(
        b'n=0; if test -f count; then read -r n <count; fi\n'
        b'n=$((n+1)); echo "$n" >count; sed -n "${n}p" frames\n')
    (tmp_path / "finish").write_bytes(b'cat count > started\n')
    (tmp_path / "frames").write_bytes(("\n".join(frames) + "\n").encode("ascii"))
    result = subprocess.run([bash, "wait-fixture"], cwd=tmp_path, timeout=12, capture_output=True, text=True,
                            env=dict(os.environ, NAVGO_WAIT_READS=str(reads), NAVGO_WAIT_GAP="0.5"))
    assert (tmp_path / "count").is_file(), (result.returncode, result.stderr)
    assert (tmp_path / "started").is_file(), ("valid frames exhausted before departure", result.stdout)
    assert int((tmp_path / "started").read_text()) == expected
