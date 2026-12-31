"""Run just the menu launcher's synchronous, read-only capture until exit or its own cancellation."""
import os
import subprocess
import sys

import navhome


def main(args):
    try:
        who = "navchar:%s;" % navhome.char_number()
    except navhome.NotSet as e:
        print("navgo: REFUSED: %s; nothing was sent" % e)
        return 9
    if len(args) != 2 or args[1] not in (who + "hud", who + "fpstest:1"):
        return 9
    marker = os.environ.get("NAVGO_MENU_CANCEL_FILE")
    if not marker:
        return 9
    if os.path.isfile(marker):
        return 130
    exe = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nav_rec.exe")
    # Keep the original shell output pipe and its existing grep/head filters. Only
    # the Popen handle of this one newly created read-only child is ever stopped.
    with subprocess.Popen([exe, *args], stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT) as capture:
        while True:
            try:
                return capture.wait(timeout=.1)
            except subprocess.TimeoutExpired:
                if os.path.isfile(marker):
                    capture.kill()
                    capture.wait()
                    return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
