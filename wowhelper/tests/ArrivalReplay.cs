using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;

static partial class WowHelper
{
    // File-backed HUD plus an in-memory key recorder. No native game I/O.
    sealed class PortalTrace : INavIo
    {
        public readonly List<NavSense> Frames = new List<NavSense>();
        public readonly List<int> Indices = new List<int>();
        public readonly List<string> Presses = new List<string>();
        readonly HashSet<string> down = new HashSet<string>();
        public int Row = -1;
        double now;
        public PortalTrace(string file)
        {
            string[] lines = File.ReadAllLines(file);
            for (int i = 1; i < lines.Length; ++i)
            {
                string[] t = lines[i].Split(',');
                double time = double.Parse(t[0], Inv);
                NavHud h = new NavHud { MapId = 1453, PlayerHash = 42, Counter = i, Ok = true,
                    MapX = double.Parse(t[1], Inv), MapY = double.Parse(t[2], Inv),
                    Heading = double.Parse(t[3], Inv), SpeedYd = double.Parse(t[4], Inv),
                    Flags1 = Convert.ToInt32(t[5], 16), Flags2 = Convert.ToInt32(t[6], 16) };
                Frames.Add(new NavSense { Ok = true, Hd = h, T0 = time, TFrame = time });
                Indices.Add(int.Parse(t[7], Inv));
            }
        }
        public bool Live { get { return false; } }
        public double Now() { return now; }
        public void Sleep(double ms) { now += ms; }
        public NavSense Sense()
        {
            if (++Row >= Frames.Count) throw new EndOfStreamException();
            now = Math.Max(now, Frames[Row].T0);
            return Frames[Row];
        }
        public bool Key(string key, bool held)
        {
            if (held) { down.Add(key); Presses.Add(Row + "/" + key); } else down.Remove(key);
            return true;
        }
        public bool IsDown(string key) { return down.Contains(key); }
        public bool Pulse(string key, double ms) { Presses.Add(Row + "/" + key); return true; }
        public double PulseLeft(out string key) { key = null; return 0; }
        public void CancelPulse() {}
        public bool Tap(string key) { Presses.Add(Row + "/" + key); return true; }
        public void ReleaseAll() { down.Clear(); }
        public bool StopFlag() { return false; }
        public string Guard(NavSense s) { return null; }
        public void SeeMinimap(NavSense s, NavCtx c) {}
        public bool Foreground() { return true; }
        public NavWd Wd { get { return null; } }
        public void HoldAllow(double ms) {}
        public void WdReopen() {}
    }

    public static void ReplayPortal(string routePath, string csv, string mode)
    {
        Offline = true;
        NavRoute r = NavRoute.Load(routePath);
        r.Prepare();
        PortalTrace io = new PortalTrace(csv);
        NavCtx c = new NavCtx(io, "walk2") { SX = r.SX, SY = r.SY, MapId = r.Map, Hash = 42 };
        c.WatchPortal(r.PortalEnd ? r : null);
        string res = null;
        bool sawRun = true;
        c.ModeRun = c.ModeVerified = true;
        NavWalkOut o = new NavWalkOut();
        io.Key(TnKeyFwd, true);
        io.Presses.Clear();
        for (int i = 0; i < io.Frames.Count; ++i)
        {
            // Only points 310..313 from the recorded 314-point route are needed.
            c.Idx = io.Indices[i] - 310;
            NavSense sample = c.Next(out res);
            if (sample == null) break;
            NavVerifyMode(c, sample, false, ref sawRun);
            NavRequestPace(c, true, o);
        }
        if ((res == "portal_landed" || res == "portal_unexpected") && io.IsDown(TnKeyFwd))
            throw new Exception("forward held after transition");
        Console.WriteLine("{0} row={1} ms={2} presses={3} keys={4}", res ?? "no_transition", io.Row,
            io.Frames[io.Row].T0.ToString(Inv), io.Presses.Count, string.Join(",", io.Presses.ToArray()));
    }
}

class ArrivalReplay
{
    public static void Main(string[] args) { WowHelper.ReplayPortal(args[0], args[1], args[2]); }
}
