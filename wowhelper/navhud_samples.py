"""Serve one fresh read-only HUD capture per request from navgo_wait.sh."""
import os
import subprocess
import sys
import time
from pathlib import Path

import navhome


def serve(reader, writer, gap, capture, clock=time.monotonic, sleep=time.sleep, cancelled=None, stamp=None):
    previous = None
    for request in reader:
        if request != b"read\n":
            return 2
        if previous is not None:
            remaining = previous + gap - clock()
            while remaining > 0:
                if cancelled and cancelled():
                    return 130
                sleep(min(.2, remaining) if cancelled else remaining)
                remaining = previous + gap - clock()
        if cancelled and cancelled():
            return 130
        prefix = ("%d " % stamp()).encode("ascii") if stamp else b""
        text = capture()
        previous = clock()
        lines = [line for line in text.splitlines() if b"hud result" in line]
        sample = lines[0] if len(lines) == 1 else b""
        writer.write(prefix + sample + b"\n")
        writer.flush()
    return 0


def main():
    gap_ms = int(sys.argv[1])
    if not 500 <= gap_ms <= 5000:
        return 2
    try:
        who = navhome.char_number()
    except navhome.NotSet as e:
        print("navhud_samples: %s; nothing was sent" % e, file=sys.stderr)
        return 2
    app = Path(__file__).resolve().parent
    out = sys.argv[2] if len(sys.argv) > 2 else str(app.parent/"logs/nav2")
    args = [str(app/"nav_rec.exe"), out, "navchar:%s;hud" % who]
    flag = os.environ.get("NAVGO_MENU_CANCEL_FILE")
    cancelled = Path(flag).is_file if flag else None
    def capture():
        with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as hud:
            while True:
                try:
                    text = hud.communicate(timeout=.2 if cancelled else None)[0]
                    return text if hud.returncode == 0 else b""
                except subprocess.TimeoutExpired:
                    if cancelled():
                        # This child was started with the fixed read-only HUD command.
                        hud.kill()
                        hud.communicate()
                        return b""
    stamp = (lambda: time.time_ns() // 1000000) if sys.argv[3:] == ["--stamp"] else None
    return serve(sys.stdin.buffer, sys.stdout.buffer, gap_ms/1000.0, capture, cancelled=cancelled, stamp=stamp)


if __name__ == "__main__":
    sys.exit(main())
