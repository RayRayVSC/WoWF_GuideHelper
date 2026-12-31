"""Bind a reusable seek plan to the NPC and the files judged by the planner.

Only an explicit SEEK_PLAN_DIR needs a second check: that directory can
outlive the process or its map. The normal immediate planner already checks.
"""
import hashlib
import os
import sys
import tempfile
from pathlib import Path


def mark(folder, value="pending"):
    folder = Path(folder)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
        temp = f.name
        f.write((value + "\n").encode("ascii"))
    try:
        os.replace(temp, folder / "plan.ready")
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def snapshot(folder, npc):
    folder = Path(folder)
    h = hashlib.sha256()

    def read(name):
        data = (folder / name).read_bytes()
        if not data:
            raise ValueError("empty file")
        h.update(("%s:%d:" % (name, len(data))).encode("ascii"))
        h.update(data)
        return data

    env = {}
    for line in read("plan.env").decode("ascii").splitlines():
        k, sep, v = line.partition("=")
        if not sep or k in env:
            raise ValueError("invalid plan.env")
        env[k] = v
    if env["NPC"] != str(npc) or env["MODE"] not in ("loop", "line", "area"):
        raise ValueError("wrong NPC or mode")
    rows = read("plan.tsv").decode("ascii").splitlines()
    if len(rows) <= 1 or str(len(rows)-1) != env["NCHUNK"]:
        raise ValueError("chunk count")
    files = []
    if env["APPROACH"] != "-":
        if env["APPROACH"] != "approach.txt":
            raise ValueError("bad approach")
        files.append(("approach.txt", True))
    for i, line in enumerate(rows[1:], 1):
        f, rev = "chunk_%02d.txt" % i, "chunk_%02d_rev.txt" % i
        if line.split("\t")[:3] != [str(i), f, rev]:
            raise ValueError("bad route list")
        files.extend([(f, False), (rev, False)])
    for name, both in files:
        read(name)
        read(name + ".z.tsv")
    return h.hexdigest(), [(str(folder / f), both) for f, both in files]


def publish(folder, npc, before, items, result):
    current, files = snapshot(folder, npc)
    if current != before or files != [(str(Path(p)), both) for p, both in items]:
        raise ValueError("plan changed during safety check")
    if result.ok and result.state == "pass":
        mark(folder, "passed " + current)


def check(folder, npc):
    try:
        ready = Path(folder) / "plan.ready"
        status = ready.read_bytes()
        if not status.startswith(b"passed "):
            return False
        signature, files = snapshot(folder, npc)
        if status != ("passed " + signature + "\n").encode("ascii"):
            return False
        # Rejudge the supplied plan against current terrain, including the
        # reverse traversal and both directions of any approach.
        import plangate
        result = plangate.check(files)
        return (result.ok and result.state == "pass" and snapshot(folder, npc)[0] == signature
                and ready.read_bytes() == status)
    except (ImportError, OSError, KeyError, ValueError):
        return False


if __name__ == "__main__":
    sys.exit(0 if len(sys.argv) == 3 and check(sys.argv[1], sys.argv[2]) else 2)
