"""Compile the production matcher with a file-only entry point and replay nameplates."""
import os
from pathlib import Path
import subprocess

import pytest

from PIL import Image


BASE = Path(__file__).resolve().parents[1]
ROOT = next(p for p in BASE.parents if (p / "wowhelper" / "WowHelper.cs").is_file())
CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
HARNESS = """
using System;
static partial class WowHelper
{
    public static int ReplayLabel(string[] args)
    {
        if (args[0] == "hud")
        {
            NavHud hud = new NavHud { InteractType=int.Parse(args[1]), NpcId=long.Parse(args[2]),
                                      TargetId=long.Parse(args[3]) };
            Console.WriteLine(NavSelectEvidence(hud, 211033, args[4] == "1"));
            return 0;
        }
        int w, h, tw, th;
        int[] px = LoadPng(args[0], out w, out h);
        int[] tpl = LoadPng(args[1], out tw, out th);
        NavLabelSelection o = new NavLabelSelection();
        string r = NavSelectLabelMatch(new Frame { W=w, H=h, Px=px }, tpl, tw, th, o);
        Console.WriteLine("{0} {1} {2} {3:F3}", r ?? "match", o.X, o.Y, o.Score);
        return 0;
    }
}
class LabelReplay { static int Main(string[] args) { return WowHelper.ReplayLabel(args); } }
"""


@pytest.fixture(scope="module")
def matcher(tmp_path_factory):
    if not CSC.is_file():
        pytest.skip("Windows C# 5 compiler required")
    tmp = tmp_path_factory.mktemp("label_replay")
    src = tmp / "LabelReplay.cs"
    src.write_bytes(HARNESS.encode("ascii"))
    exe = tmp / "LabelReplay.exe"
    subprocess.run([str(CSC), "/nologo", "/platform:x64", "/optimize+", "/r:System.Drawing.dll",
                    "/main:LabelReplay", "/out:" + str(exe), str(ROOT / "wowhelper/WowHelper.cs"),
                    str(BASE / "WowHelperNav.cs"), str(src)], check=True)

    def replay(frame, npc):
        template = BASE / "data" / "npc_labels" / ("%d.png" % npc)
        return subprocess.check_output([str(exe), str(frame), str(template)], text=True).split()
    replay.hud = lambda args: subprocess.check_output([str(exe), "hud"] + args.split(), text=True).strip()
    return replay


@pytest.mark.parametrize("frame,expected", [
    ("1 211033 999 1", "window"), ("1 999 211033 1", "wrongwindow"),
    ("1 0 211033 1", "pending_window"), ("1 211033 211033 0", "leftover"),
    ("0 0 211033 1", "target"), ("0 0 111 1", "pending"),
])
def test_hud_owner_independent_of_selected_target(matcher, frame, expected):
    assert matcher.hud(frame) == expected


@pytest.mark.parametrize("size,copies,expected", [
    ((2370, 1333), 1, "match"), ((2364, 1330), 1, "match"),
    ((2370, 1333), 2, "ambiguous"), ((2370, 1333), 0, "none"),
])
def test_unique_nameplate(matcher, tmp_path, size, copies, expected):
    with Image.open(BASE / "data/npc_labels/211033.png") as tpl:
        frame = Image.new("RGB", size)
        for x in (1000, 1400)[:copies]:
            frame.paste(tpl, (x, 570))
        png = tmp_path / "frame.png"
        frame.save(png)
    result, x, y, score = matcher(png, 211033)
    assert result == expected, (x, y, score)
    if result == "match":
        assert 1020 <= int(x) <= 1050 and 620 <= int(y) <= 675


@pytest.mark.parametrize("name,npc,expected", [
    ("miss_211033_034832.png", 211033, "match"),
    ("shot_20261201195432_0001_interact.png", 270581, "match"),
    ("miss_211033_034832.png", 270581, "none"),
    ("miss_270581_035215.png", 270581, "none"),
])
def test_recorded_stands(matcher, name, npc, expected):
    frame = ROOT / "logs/nav2" / name
    if not frame.is_file():
        pytest.skip("local game capture unavailable")
    assert matcher(frame, npc)[0] == expected
