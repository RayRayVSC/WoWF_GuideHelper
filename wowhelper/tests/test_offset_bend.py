"""Exercise portal offset recognition and correction only. No game I/O."""
from pathlib import Path
import os
import subprocess

ROUTE="""map 1453
scale 17.7 11.8
p 48.1736 88.1976 run
p 48.2112 88.1414 run narrow
p 48.2484 88.0856 run narrow
p 48.2850 88.0306 run narrow
p 48.3216 87.9756 run narrow
p 48.3588 87.9200 run narrow
p 48.3960 87.8644 run narrow
p 48.4330 87.8088 run narrow
p 48.4700 87.7532 run narrow
p 48.5172 87.7346 run narrow
p 48.5644 87.7160 run narrow
p 48.6028 87.6652 run narrow
p 48.6412 87.6144 run narrow
p 48.6782 87.5588 run narrow
p 48.7152 87.5032 run narrow
p 48.7524 87.4474 run narrow
p 48.7896 87.3916 run narrow
p 48.8266 87.3360 run narrow
p 48.8636 87.2804 run narrow
p 48.9006 87.2250 run narrow
p 48.9376 87.1696 run narrow
p 48.9570 87.1006 run narrow
p 48.9764 87.0316 run narrow
p 48.9768 86.9530 run narrow
p 48.9772 86.8744 run narrow
p 48.9776 86.7954 run narrow
p 48.9780 86.7164 run narrow stop tol=0.20
"""

HARNESS="""
using System;
using System.IO;
static partial class WowHelper
{
    static void CheckOffset(bool ok, int k)
    {
        if (!ok) throw new Exception(k.ToString());
    }
    public static void OffsetTests()
    {
        string[] text=File.ReadAllLines("route.txt");
        NavRoute r=NavRoute.LoadLines(text,"offline");
        r.Prepare();
        TnCalmTolNarrowYd=0.4; TnSteerMsKNarrow=0.60;
        CheckOffset(NavOffset.Find(r)==null,1);
        TnCorridorAim=1;
        NavOffset bend=NavOffset.Find(r);
        CheckOffset(bend!=null,2);
        double e;
        CheckOffset(bend.Aim(r.P[1].Xy,r.P[1].Yy,315,9.1,out e) && Math.Abs(e)<0.2,3);
        CheckOffset(bend.Aim(r.P[6].Xy,r.P[6].Yy,315,9.1,out e) && e>0 && e<=15,4);
        CheckOffset(bend.Aim(r.P[9].Xy,r.P[9].Yy,322,9.1,out e) && e==0,5);
        CheckOffset(!bend.Aim(r.P[18].Xy,r.P[18].Yy,315,9.1,out e),6);
        CheckOffset(!bend.Aim(r.P[7].Xy,r.P[7].Yy,180,9.1,out e),7);
        // A missed one-frame tap should get one bounded correction only
        // after its follow-up sample. Never replace a pending pulse.
        double x=r.P[5].Xy, y=r.P[5].Yy;
        TnFrameMs=16.67; TnFrameRateRun=0.135;
        bend.Remember(100,315,6,1);
        CheckOffset(bend.EntryMs(x,y,6,20,.18,205,315,0,16.67,315)>25,15);
        CheckOffset(bend.EntryMs(x,y,6,20,.18,150,315,0,16.67,315)==20,16);
        CheckOffset(bend.EntryMs(x,y,6,20,.18,350,315,0,16.67,315)==20,17);
        CheckOffset(bend.EntryMs(x,y,6,20,.18,205,315,1,16.67,315)==20,18);
        CheckOffset(bend.EntryMs(x,y,-6,20,.18,205,315,0,16.67,315)==20,19);
        CheckOffset(bend.EntryMs(x,y,6,20,.135,205,315,0,16.67,315)==20,20);
        CheckOffset(bend.EntryMs(x,y,6,20,.18,205,318,0,16.67,318)==20,21);
        bend.Remember(205,315,9,2);
        CheckOffset(bend.EntryMs(x,y,6,20,.18,310,315,0,16.67,315)==20,22);
        x=48.43666*r.SX; y=87.82338*r.SY;
        bend.Remember(668,319.52,4.85,1);
        double retry=bend.EntryMs(x,y,4.71,15.7,.18,765,320.75,0,16.67,319.52);
        CheckOffset(retry>25 && retry<=2*16.67,23);
        CheckOffset(bend.EntryMs(x,y,4.71,15.7,.18,765,320.75,0,16.67,320.75)<25,24);
        CheckOffset(bend.Following(20,-11,34,36,.1) && !bend.Following(20,11,34,36,.1),25);
        CheckOffset(!bend.Following(16,-22,30,40,.1) && !bend.Following(21,-6,20,40,.1),26);
        CheckOffset(bend.Following(21,-21,63,30,.1) && !bend.Following(21,-21,82,60,.1),27);
        CheckOffset(bend.Inside(r,21,r.P[21].Xy-.3,r.P[21].Yy,-17),28);
        CheckOffset(!bend.Inside(r,21,r.P[21].Xy-.1,r.P[21].Yy,-17),29);
        CheckOffset(!bend.Inside(r,19,r.P[21].Xy-.3,r.P[21].Yy,-17),30);
        CheckOffset(!bend.Following(21,-19.76,63,32,.29),31);
        CheckOffset(bend.Following(23,-14,63,32,.25) && !bend.Following(23,-14,63,32,.17),32);
        bend.Remember(1618,317.83,7.13,1);
        retry=bend.EntryMs(48.42612*r.SX,87.83374*r.SY,7.77,25.9,.18,1716,319.18,0,16.67,317.83);
        CheckOffset(retry>2.5*16.67 && retry<=3*16.67,33);
        bend.Remember(734,317.88,12.12,2);
        retry=bend.EntryMs(48.46092*r.SX,87.79079*r.SY,7.02,23.4,.18,774,321.63,0,16.67,321.63);
        CheckOffset(retry==23.4,34);
        // Turn spacing includes the final stationary face adjustment.
        double[] left={2227,2289.5,-1,2227,0,0};
        CheckOffset(NavOffset.WaitForTurn(left,2767.8,38.5),35);
        CheckOffset(!NavOffset.WaitForTurn(left,2767.8,-38.5),36);
        CheckOffset(NavOffset.WaitForTurn(left,2789.49,38.5),37);
        CheckOffset(!NavOffset.WaitForTurn(left,2789.5,38.5),38);
        left[2]=1;
        CheckOffset(NavOffset.WaitForTurn(left,2767.8,-38.5),39);
        CheckOffset(!NavOffset.WaitForTurn(left,2827.1,-38.5),40);
        r.Map=1455;
        CheckOffset(NavOffset.Find(r)==null,8);
        r.Map=1453; r.PortalEnd=true;
        CheckOffset(NavOffset.Find(r)==null,9);
        r.PortalEnd=false; TnSteerMsKNarrow=1;
        CheckOffset(NavOffset.Find(r)==null,10);
        TnSteerMsKNarrow=0.60;
        string save=text[9];
        foreach (string f in new string[]{"jump","stop","explore","curve","door","walk","strafe","noedge"})
        {
            text[9]=save+" "+f;
            r=NavRoute.LoadLines(text,"offline");
            r.Prepare();
            CheckOffset(NavOffset.Find(r)==null,11);
        }
        text[9]=save;
        r=NavRoute.LoadLines(text,"offline"); r.Prepare();
        r.P[26].Stop=false;
        CheckOffset(NavOffset.Find(r)==null,12);
        r.P[26].Stop=true;
        r.P[22].CornerS*=-1;
        CheckOffset(NavOffset.Find(r)==null,13);
        r.P[22].CornerS*=-1;
        r.P[12].Xy+=0.50;
        CheckOffset(NavOffset.Find(r)==null,14);
        // Observed partial pair at the narrow offset. Require a completed
        // pulse, one frame of heading change, and a large projected gap.
        double sx=48.3963*r.SX, sy=87.8696*r.SY;
        bend.Remember(582,315,10.62,2);
        CheckOffset(bend.EntryMs(sx,sy,11,29,.18,751,317.3,0,16.67,317.3)>49,40);
        CheckOffset(bend.EntryMs(sx,sy,11,29,.18,751,319.5,0,16.67,319.5)==29,41);
        CheckOffset(bend.EntryMs(sx,sy,11,29,.18,751,317.3,1,16.67,317.3)==29,42);
        CheckOffset(bend.EntryMs(sx,sy,11,29,.18,800,317.3,0,16.67,317.3)==29,43);
        CheckOffset(bend.EntryMs(sx,sy,11,29,.18,751,317.3,0,16.67,315)==29,44);
        Console.WriteLine("ok");
    }
}
class OffsetCheck
{
    static void Main()
    {
        try { WowHelper.OffsetTests(); }
        catch (Exception e) { Console.Error.WriteLine(e.Message); Environment.ExitCode=1; }
    }
}
"""


def test_offset_bend_math_only(tmp_path):
    root=Path(__file__).resolve().parents[1]
    src=tmp_path/"OffsetCheck.cs"
    src.write_bytes(HARNESS.encode("ascii"))
    (tmp_path/"route.txt").write_bytes(ROUTE.encode("ascii"))
    csc=Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    cmd=[str(csc),"/nologo","/optimize+","/platform:x64","/r:System.Drawing.dll","/main:OffsetCheck",
         "/out:OffsetCheck.exe",str(root/"WowHelper.cs"),str(root/"WowHelperNav.cs"),str(src)]
    subprocess.run(cmd,cwd=tmp_path,check=True,timeout=30)
    result=subprocess.run([str(tmp_path/"OffsetCheck.exe")],cwd=tmp_path,timeout=15,capture_output=True)
    assert result.returncode==0,result.stderr
    assert result.stdout.strip()==b"ok"
