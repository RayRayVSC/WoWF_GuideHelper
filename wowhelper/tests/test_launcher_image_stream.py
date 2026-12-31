"""The short-lived query helper never reuses an earlier process list."""
import io
import os
from pathlib import Path
import subprocess
import sys

import pytest

import safety_latch as latch


def test_query_names_and_each_snapshot_are_fresh(monkeypatch):
    snapshots = [[], [(3,"test_b.exe")], [], [(5,"test_b.exe")]]
    checked = []
    def current():
        checked.append(1)
        return snapshots.pop(0)
    monkeypatch.setattr(latch, "_enum_process_pids", current)
    out = io.StringIO()
    requests = "1 test_A.exe\n2 test_b.exe\n3 test_b.exe\n4 test_b.exe\n"
    assert latch._serve_image_checks(io.StringIO(requests),out)==0
    assert out.getvalue().splitlines()==["1 test_A.exe absent", "2 test_b.exe present",
                                         "3 test_b.exe absent","4 test_b.exe present"]
    assert len(checked)==4 and not snapshots


@pytest.mark.parametrize("bad", ["1 x.exe", "3 x.exe", "02 x.exe", "2", "2 x", "2 a.exe y", ""])
def test_repeated_or_bad_serial_refused(monkeypatch, bad):
    monkeypatch.setattr(latch, "_enum_process_pids", lambda: [])
    out = io.StringIO()
    assert latch._serve_image_checks(io.StringIO("1 x.exe\n"+bad+"\n"),out)==2
    assert out.getvalue()=="1 x.exe absent\n"


def test_incomplete_snapshot_never_reports_absence(monkeypatch):
    answers = iter([[],None,[]])
    monkeypatch.setattr(latch, "_enum_process_pids", lambda: next(answers))
    out = io.StringIO()
    assert latch._serve_image_checks(io.StringIO("1 x.exe\n2 x.exe\n3 x.exe\n"),out)==2
    assert out.getvalue()=="1 x.exe absent\n"


@pytest.mark.parametrize("case,code", [("valid",0),("lost",9),("wrong",9),("stale",9),
                                        ("malformed",9),("late_failure",9)])
def test_shell_denies_unverified_process_reply(tmp_path,case,code):
    # Run only the helper and query functions. No HUD, menu, map, latch, driver or game.
    app = Path(latch.__file__).parent
    text = (app/"navgo.sh").read_text(encoding="ascii")
    functions = text[text.index('probe_pid=""'):text.index("field() {")]
    assert "navdrive" not in functions and "nav_rec.exe" not in functions
    script = functions + """
trap 'close_probe' EXIT
if running first_test.exe; then exit 8; fi
if ! running next_test.exe; then exit 7; fi
if running next_test.exe; then exit 6; fi
close_probe || exit 9
echo verified
"""
    fake = """import os,sys
for index,line in enumerate(sys.stdin,1):
    serial,name=line.split()
    assert serial==str(index)
    with open("images.txt","a") as stream:
        print(os.getpid(),name,file=stream)
    case=os.environ["QUERY_TEST"]
    if index==2:
        if case=="lost": sys.exit(1)
        if case=="wrong": name="other_test.exe"
        if case=="stale": serial="1"
    state="present" if index==2 else "absent"
    if index==3 and case=="malformed": state="absent unverified"
    print(serial,name,state,flush=True)
if case=="late_failure": sys.exit(5)
"""
    (tmp_path/"safety_latch.py").write_bytes(fake.encode("ascii"))
    (tmp_path/"check_fixture.sh").write_bytes(script.encode("ascii"))
    bash=Path(os.environ.get("ProgramFiles","C:/Program Files"))/"Git/bin/bash.exe"
    cmd=[str(bash) if os.name=="nt" else "bash","--noprofile","--norc","check_fixture.sh"]
    proc=subprocess.run(cmd,cwd=tmp_path,capture_output=True,timeout=10,text=True,
                        env=dict(os.environ,NAVGO_MENU_CANCEL_FILE="fixture.flag",QUERY_TEST=case))
    assert proc.returncode==code,(proc.stdout,proc.stderr)
    assert ("verified" in proc.stdout)==(code==0)
    rows = [line.split() for line in (tmp_path/"images.txt").read_text().splitlines()]
    assert len({r[0] for r in rows})==1
    assert [r[1] for r in rows]==["first_test.exe","next_test.exe","next_test.exe"][:len(rows)]
