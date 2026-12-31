// WowHelper.cs - background helper for the World of Warcraft client window.
//
// - Never changes the foreground window and never moves the real mouse cursor.
// - Screenshots come from PrintWindow; input goes through PostMessage.
// - There is deliberately NO command that types text into chat.
//
// Build:  bash build.sh
// Usage:  wowhelper.exe <outdir> "<step;step;...>"      (or "@steps.txt", one step per line)
//
// Steps
//   key:<k>:<ms>        hold a key            tap:<k>            press a key
//   kd:<k> / ku:<k>     key down / key up     wait:<ms>
//   bmove:<fx>:<fy>     hover   (fx, fy = fraction of the client area, 0..1)
//   blclick:<fx>:<fy>   left click            brclick:<fx>:<fy>  right click
//   shot:<file>         full screenshot (downscaled to 1280 wide)
//   crop:<file>:<fx>,<fy>,<fw>,<fh>[:<maxw>]
//   state               print player hp, target hp, range flags (no image needed)
//   kill[:<timeoutMs>]  attack the current target until it is gone; see Kill()
//   cleartarget         press ESC only if a target is selected
//   savetpl:<name>      save the name strip of the current target as an allowed-mob template
//   nametest            print how closely the current target matches each saved template
//   loot:<key>[:near]   loot with the interact key of the game; turns once round to find a corpse beside
//                       or behind the character, and without "near" also runs forward first
//   plates / face       list the nameplates seen in the 3D view / turn to face the target by its nameplate
//   hunt:<n>:<key>[:<maxSeconds>[:roam]]   kill and loot up to n template-matched mobs, no model in the
//                       loop; with "roam" it walks a round inside the allowed area to find them
//   pos                 print the map coordinates shown under the minimap
//   goto:<x>:<y>[:<tol>[:<maxSeconds>]]    run to map coordinates
//   coordgrab / coordteach / coorddump     teach and check the digit shapes used by pos
//   eat                 press the food key and wait for health to recover (out of combat only)
//   sell:<key>          at a vendor: open the merchant window (grey items sell by themselves), close it
//   selltrip:<key>      walk the recorded route to the vendor, sell, walk back
//   row / col / zcrop   calibration probes (client pixels)
//   usefile:<png>       offline: read pixels from a saved full-size screenshot; no input is sent all run
//   marks               list the yellow quest marks (? and !) on the minimap, with bearing from the centre
//   places / route:<id> show the places file and the nearest places / the planned route to a place
//   zone:<id> / offroad:<factor>           current zone of places.txt / cost factor of unwalked lines
//   addplace:<id>[:npc] / addlink:<a>:<b>  append the current position / a walked line to places.txt
//   walkto:<id>[:<key>] walk the planned route to a place, fighting back with <key> when attacked
//   trail:<s>[:<shotMs>]  read-only: record where the owner walks (trail.csv) and NPC windows (PNGs)
//   trailroute:<csv>[:<tol>]  offline: turn a trail.csv / observe.csv into place and link lines
//   gomark[:<?|!|any>[:<s>]]  walk toward the nearest quest mark on the minimap
//   talk[:<key>[:close|keep[:merchant|any]]]  open an NPC window: key once, right click below a green label,
//                       then a turning scan; with "merchant" other windows are closed and the search goes on
//   closewin            close an NPC window
//   dlglook             read-only: which quest dialog panel is open (list/progress/reward), buttons, yellow rows
//   questdlg[:<n>]      work through an open quest dialog: yellow ? / ! row, then the left button (continue,
//                       accept, complete) until the window closes; at most <n> clicks (default 8); never closes it
//   baglook             print the bag slots per row (. empty, # item, q quiver, space = no slot), save bag.png;
//                       presses B to open the bag when it is closed, and again afterwards
//   bagsnap             as baglook, and store a picture signature of every slot in bag_snap.txt (next to the exe)
//   equip:<r>,<c>|new|all[:dry|force]  hover bag slots and wear (right click) an item whose comparison tooltip
//                       shows green +N lines and no red -N line; new = changed since bagsnap; dry = click nothing;
//                       force = wear <r>,<c> without a comparison; refuses with an NPC window open or in combat
//   npclabels           read-only: list the green NPC name labels in the 3D view and where clicknpc would click
//   clicknpc            right-click below the nearest green NPC labels until an NPC window opens (left open)
//   finepos:<s>         read-only: fine position from the scrolling minimap picture, logged to finepos.csv
//   mmscale:<px>        minimap pixels per y map unit used by finepos / follow (default 19.5)
//   mapyards:<yd>       yards per y map unit of the current map for follow (default 39 = Zephras Isle; Stormwind about 11.6)
//   gemheading:on|off   follow: when the arrow test refuses, take the heading from the arrow's blue gem alone (city)
//   fineset:<x>:<y>     read-only: store a known true position in fine_state.txt for the next finepos / follow
//   follow:<file>[:<s>[:<look>[:<duty>]]]  walk a recorded "x y" trail with the fine position (follow.csv)
//                       <look> is in walk units (map units * mapyards/39, i.e. island map units; default 0.05)
//   bdrag:<fx0>:<fy0>:<fx1>:<fy1>[:<ms>[:left|right]]  mouse drag as background messages (test: mouse steering)
//
// Keys: letters, digits, F1..F12, ESC TAB SPACE ENTER BACK LEFT UP RIGHT DOWN
//
// The pixel positions in the "Calibration" block match one specific UI layout at a
// 2370x1333 client area. They are scaled for other window sizes, but a different UI
// layout needs new numbers (use the row / col / zcrop probes).

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

static partial class WowHelper
{
    // Hooks for WowHelperNav.cs (nav_test.exe). Partial methods: without that file they vanish entirely.
    static partial void NavStep(string s, string[] a, ref bool handled);
    static partial void NavReadOnly(string name, ref bool readOnly);
    [StructLayout(LayoutKind.Sequential)] struct RECT { public int L, T, R, B; }
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool GetClientRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern bool PostMessageW(IntPtr h, uint msg, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] static extern uint MapVirtualKey(uint code, uint mapType);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int vk);
    [StructLayout(LayoutKind.Sequential)] struct POINT { public int X, Y; }
    [DllImport("user32.dll")] static extern bool ClientToScreen(IntPtr h, ref POINT p);

    static IntPtr H;
    static string OutDir = ".";
    const int MaxW = 1280;
    static readonly List<string> Held = new List<string>();
    static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
    static readonly Stopwatch Clock = Stopwatch.StartNew();

    // ---------------------------------------------------------------- Calibration
    // Reference client size the numbers below were measured at.
    const int RefW = 2370, RefH = 1333;
    // Health bars: one pixel row through the middle of the bar, from X0 to X1.
    const int PlayerHpY = 961, PlayerHpX0 = 636, PlayerHpX1 = 777;
    const int TargetHpY = 958, TargetHpX0 = 1592, TargetHpX1 = 1736;
    // Gold border line between the health and mana bars of the target frame: only there when a target frame is shown.
    const int TargetBorderY = 968, TargetBorderX0 = 1600, TargetBorderX1 = 1730;
    const int BorderR = 152, BorderG = 124, BorderB = 85, BorderTol = 30;
    // Target name strip: a green background means a friendly unit.
    const int TargetNameY = 945, TargetNameX0 = 1595, TargetNameX1 = 1735;
    // Swing-timer labels (red text = current target is out of range for that weapon).
    static readonly Rectangle MeleeLabel = new Rectangle(938, 1162, 42, 18);
    static readonly Rectangle RangedLabel = new Rectangle(938, 1205, 42, 18);
    // Combat keys on the action bar of this character.
    const string KeyMelee = "2", KeyRanged = "3", KeyForward = "W";
    // The plain attack button (slot 1): what the account owner presses when a creature arrives (FightSimple).
    const string KeyAttack = "1";
    // Kill() stops if the health of the player drops below this percentage.
    const int LowHpPct = 35;
    // Hunt() will not start another fight below this percentage.
    static int HuntMinHpPct = 60;
    // Below this, and with a way out known (step "safe:"), Hunt() walks out of the field before resting.
    // Step "resthp:<pct>" sets it.
    static int RetreatHpPct = 62;
    // Step "noapproach:1": never walk toward a creature the bow cannot reach. PickHostile does not take a
    // far one out of bow range and Kill() gives up instead of running. Walking 23 yards toward a far bear
    // led the character into the middle of the field, where two others noticed it and attacked together;
    // and at the edge of bow range the run steps cancelled every shot (2026-11-12).
    static bool NoApproach;
    // Step "simplefight:1": Kill() hands the fight to FightSimple, which imitates the account owner's way of
    // fighting (one bow press, wait, melee only when the creature has arrived). The old Kill body stays.
    static bool SimpleFight;
    // Step "blind:<0|1>" (default 1): FightSimple's blind mode (built for melee attackers in a cave). With 0
    // blind mode is never entered; where it would have been, one backface instead (at most once per 6 s).
    // (2026-11-13, open forest: blind mode turned 70 deg at a time away from a creature already in front.)
    static bool BlindModeOn = true;
    // Step "potion:<key|->[:<pct>]" (default off): in a fight, own health above 0 and below pct (default 30)
    // -> press the key, at most once per 125 s (shared across fights). No rise of 5 points or more within
    // 2.5 s (looked at every 250 ms; empty key, potion on cool-down): try again after 20 s, and after 3 such misses not at all
    // for the rest of the run. (2026-11-13: a creature given up at 15% by the time limit, the next one at
    // 100% with the character at 24% -> dead; later three in a row took it to 4%.)
    static string PotionKey = null;
    static int PotionPct = 30, PotionTick, PotionCoolMs = 125000, PotionNoEffect;
    static bool PotionUsed, PotionGaveUp;
    // Pressed within the cool-down (125 s, or 20 s after a miss) or given up: not ready.
    static bool PotionReady() { return PotionKey != null && !PotionGaveUp && (!PotionUsed || unchecked(Environment.TickCount - PotionTick) >= PotionCoolMs); }
    // For the low-health retreat: "available" = set, not given up, not pressed within the last 125 s.
    static bool PotionAvailable() { return PotionKey != null && !PotionGaveUp && (!PotionUsed || unchecked(Environment.TickCount - PotionTick) >= 125000); }
    // Drinks when ready and 0 < php < PotionPct. True when the key went out.
    static bool TryPotion(int php)
    {
        if (!PotionReady() || php <= 0 || php >= PotionPct) return false;
        int sk = SkippedKeys;
        Tap(PotionKey);
        if (SkippedKeys != sk) return false;        // a modifier is held on the keyboard: not sent (Down logs it)
        PotionUsed = true; PotionTick = Environment.TickCount; if (PotionTick == 0) PotionTick = 1;
        PotionCoolMs = 125000;
        Console.WriteLine("  potion: health " + php + "%, drank (key " + PotionKey + ")");
        // Look every 250 ms for up to 2500 ms; stop at a rise of 5 points. (One look after 750 ms said "no
        // effect" for a potion that took the health 21 -> 63 within 4.5 s, G7_c02 2026-11-14.)
        int after = php;
        for (int w = 0; w < 10; w++)
        {
            Thread.Sleep(250);
            int hp = Read(Grab()).Php;
            if (hp > after) after = hp;
            if (after >= php + 5) break;
        }
        if (after < php + 5)
        {
            PotionNoEffect++;
            PotionCoolMs = 20000;
            Console.WriteLine("  potion: no effect seen (health " + php + " -> " + after + ")");
            if (PotionNoEffect >= 3) { PotionGaveUp = true; Console.WriteLine("  potion: giving up (no effect 3 times)"); }
        }
        return true;
    }
    // Step "gearcheck:0": skip the broken-gear check in Preflight and at the top of Hunt's loop (the game's
    // own "noweapon" message inside a fight still counts).
    static bool GearCheck = true;
    // The owner's order: "shoot with the bow, not the dagger". In the cave on 2026-11-12, 32 of 43 fights
    // had no arrow at all: the creature was on the character before a shot (the bow cannot fire inside
    // about 8 yd, creatures run about 7 yd/s). The only arrows a fight gets are those fired before the
    // creature arrives, so every fight must open at the FAR edge of bow range. Three settings, all off by
    // default:
    // Step "creep:<ms>": with "noapproach", a creature the bow cannot reach yet may be crept toward (forward
    // key, at most this long per fight) until the bow's number turns white, instead of being dropped.
    static int CreepMs;
    static bool CreepTarget;            // the selected creature was picked to be crept toward
    static bool TooCloseTarget;         // the selected creature was picked inside the bow's 8 yd: back away first
    static bool ArmLengthTarget;        // ... picked under 6 yd: melee at once, no walking
    static int CreepBanTick;            // a creep ended "outofrange": no creeping for 60 s or until a kill
    static int CreepBanMs = 60000;      // how long the current ban lasts (60 s; 15 s when another creature was near)
    static bool CreepBanned() { return CreepBanTick != 0 && unchecked(Environment.TickCount - CreepBanTick) < CreepBanMs; }
    static void SetCreepBan(int ms) { CreepBanTick = Environment.TickCount; if (CreepBanTick == 0) CreepBanTick = 1; CreepBanMs = ms; }
    // Creep only toward a creature whose flat-ground estimate is at most this (step "creep:<ms>:<yd>"). The
    // estimate is compressed far away: about 24 yd at the real edge of bow range (35 yd). Two creeps toward
    // ones estimated at 27 and 32 yd (across the cave, behind a wall) walked 3-4 s into the middle of the
    // cave without the bow ever reaching, and two other creatures attacked on the way back.
    static double CreepMaxEstYd = 26.5;
    // Step "standoff:<yards>": before the first arrow, a creature nearer than this is backed away from
    // (a creature picked at 12-15 yd arrives after one arrow; from 25-30 yd it takes two or three).
    static double StandOffYd;
    // Step "post:<x>:<y>:<heading>[:<radius>]": a fixed place to stand and direction to look (0 = east,
    // 90 = south, as FaceBearing), for spots like a cave passage where creatures are pulled to the
    // character. (All roam points at one spot made the character turn in circles; the owner asked why.)
    static bool PostSet;
    static double PostX, PostY, PostHeading, PostRadius = 0.6;
    static long PostLogMs = -999999;
    // True when post mode is on and the character is farther than PostRadius from the post (unreadable: false).
    static bool BeyondPost() { return BeyondPost(0); }
    static bool BeyondPost(double extra)
    {
        if (!PostSet) return false;
        double x, y;
        return ReadPos(out x, out y) && MapDist(x, y, PostX, PostY) > PostRadius + extra;
    }
    // Step "skills:<arcane>:<sting>:<mark>" ("-" = not used): the hunter's instants, used only in
    // FightSimple, to put more bow damage into the seconds before the creature arrives (the owner's order:
    // damage with the bow, not the dagger). Read from the tooltips on 2026-11-12: Arcane Shot 18 mana,
    // 8-35 yd, 6 s cooldown, 25 damage; Serpent Sting 15 mana, 8-35 yd, 15 damage over 15 s; Hunter's Mark
    // 15 mana, 100 yd, +26 ranged attack power for 2 min, does not start combat. Mana pool 291.
    static string KeyArcane, KeySting, KeyMark;
    // Player's mana, 0..100 (-1: picture not at the reference size). The mana bar spans x 632..778 on rows
    // 974..982 (measured on a full bar, 281/291). White digits may be drawn over it while the mouse hovers,
    // so the best of three rows counts.
    static int PlayerMana(Frame f)
    {
        if (f.W != RefW || f.H != RefH) return -1;
        int best = 0;
        for (int y = 976; y <= 980; y += 2)
        {
            int n = 0;
            for (int x = 632; x <= 778; x++)
            {
                int c = f.At(x, y), r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                if (b >= 120 && b >= 2 * r && b * 10 >= 13 * g) n++;
            }
            if (n > best) best = n;
        }
        return Math.Min(100, 100 * best / 147);
    }
    // Step "fullbag:<stop|skip>[:<reserve>]": the bag counts as full when the bag button shows free <=
    // BagReserve (default 1, both modes; "fullbag:stop:0" stops only at 0 free) or the "inventory is full"
    // message is seen. With stop, a full bag stops the hunt (or starts a vendor trip when one is known).
    // With skip, a full bag neither stops the hunt nor starts a vendor trip; kills are then
    // left unlooted (the way to the quest boss leads through a cave whose creatures come back quickly, and
    // the bag fills every ~55 kills). Step "lootalways:<prefix>[,...]": creatures whose name template starts
    // with one of these are always looted, and tried once more if the first loot is not confirmed (the
    // quest item must not be left on the corpse).
    static bool FullBagSkip; static int BagReserve = 1;
    static string[] LootAlways;
    static bool HuntNoLoot;             // Hunt is in the "full bag, not looting" state (FightBack obeys it too)
    static int FightBackKills;          // kills made inside FightBack since the hunt started
    static bool MustLoot(string who)
    {
        if (LootAlways == null || who == null) return false;
        foreach (string p in LootAlways) if (p.Length > 0 && who.StartsWith(p, StringComparison.OrdinalIgnoreCase)) return true;
        return false;
    }
    // One driver at a time: a named mutex held by every run that may send input (see Main).
    static System.Threading.Mutex DriverMutex;
    // Action bar key holding food that restores health out of combat (slot 12 on this character).
    const string KeyFood = "EQUALS";
    // The numbers under the minimap, for example "44.6 , 26.0" (client pixels at the reference size).
    static readonly Rectangle CoordRect = new Rectangle(2130, 331, 160, 14);
    // One x unit of the zone map is 1.5 times as long on the ground as one y unit (maps are 3:2).
    const double MapAspect = 1.5;
    // Character turn speed with the LEFT/RIGHT keys.
    // Measured with the minimap arrow on 2026-11-12: 1000 ms = 180-184 degrees, 500 ms = 89-91 degrees
    // (short presses turn a little more per ms: 250 ms = 44-51, 120 ms = 23-30). The earlier value, 0.15,
    // came from two noisy measurements and made every timed turn come out a fifth too long.
    const double TurnDegPerMs = 0.18;
    // Area the batch routine may move around in by itself, and the points it visits when no enemy is near.
    // (Defaults: the fox and bee grove. The step "area:..." replaces them for one run.)
    static double BoxX0 = 43.9, BoxX1 = 45.35, BoxY0 = 25.4, BoxY1 = 27.2;
    static double[][] RoamPts = new double[][] {
        new double[] { 44.4, 26.0 }, new double[] { 45.0, 25.8 }, new double[] { 45.1, 26.7 }, new double[] { 44.4, 26.8 } };
    // False after "area:...": the vendor route is only known from the default area.
    static bool SellRouteKnown = true;
    // Only creatures whose template name starts with one of these are attacked (null = every saved template).
    static string[] TargetFilter = null;
    // Text part of the target name strip, compared with saved templates to recognise a mob by name.
    // Templates are raw pixels, so they only match at the client size they were saved at.
    static readonly Rectangle TargetNameRect = new Rectangle(1590, 931, 148, 16);
    // The same name measured 0-13 apart on different occasions (its background shifts), two different
    // names about 40 apart. Several templates per mob are allowed (name_fox.png, name_fox2.png, ...).
    const int NameTplMaxDiff = 16;
    // The last three lines of the chat log (bottom-left). A new green loot line here means something was looted.
    static readonly Rectangle ChatBottomRect = new Rectangle(40, 1077, 540, 73);
    // Number of melee hits in the last Kill(): above zero means the corpse is next to the character.
    static int LastKillMelee, LastKillShots, LastKillMs, LastKillStartHp;
    static bool LastFightRangedOpen;    // the last fight's first key was the bow (FightSimple; Kill: shots and no melee)
    // Where the nameplate of the target was last seen (pixels right of the screen centre), and when.
    static int LastPlateDx, LastPlateTick = -100000;
    // Where the game shows red error text (top centre), and the chat lines kept as proof of each loot.
    static readonly Rectangle ErrorRect = new Rectangle(885, 135, 600, 85);
    static readonly Rectangle ChatEvidenceRect = new Rectangle(40, 1008, 600, 144);

    // ---------------------------------------------------------------- Frame grab
    sealed class Frame
    {
        public int W, H; public int[] Px;
        public int At(int x, int y) { return Px[y * W + x] & 0xFFFFFF; }
        public int R(int x, int y) { return (Px[y * W + x] >> 16) & 255; }
        public int G(int x, int y) { return (Px[y * W + x] >> 8) & 255; }
        public int B(int x, int y) { return Px[y * W + x] & 255; }
        public int SX(int refX) { return Math.Min(W - 1, refX * W / RefW); }
        public int SY(int refY) { return Math.Min(H - 1, refY * H / RefH); }
    }

    // Step "usefile:<png>": pictures come from this saved screenshot instead of the game window, so the pixel
    // readers can be tried without touching the game. Offline: no key or mouse message is posted at all.
    static string FramePath = null;
    static bool Offline;

    static Bitmap GrabBitmap()
    {
        if (FramePath != null)
        {
            // Copy the pixels and let go of the file at once (a locked file could not be replaced meanwhile).
            int fw, fh; int[] fpx = LoadPng(FramePath, out fw, out fh);
            Bitmap o = new Bitmap(fw, fh, PixelFormat.Format32bppArgb);
            BitmapData od = o.LockBits(new Rectangle(0, 0, fw, fh), ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb);
            try { Marshal.Copy(fpx, 0, od.Scan0, fpx.Length); } finally { o.UnlockBits(od); }
            return o;
        }
        RECT r; GetClientRect(H, out r);
        int w = r.R - r.L, h = r.B - r.T;
        if (w <= 0 || h <= 0) throw new Exception("window has no client area");
        Bitmap bmp = new Bitmap(w, h, PixelFormat.Format32bppArgb);
        using (Graphics g = Graphics.FromImage(bmp))
        {
            IntPtr hdc = g.GetHdc();
            try { PrintWindow(H, hdc, 3); } finally { g.ReleaseHdc(hdc); }
        }
        return bmp;
    }

    static Frame Grab()
    {
        Stopwatch gs = Stopwatch.StartNew();
        using (Bitmap bmp = GrabBitmap())
        {
            Frame f = new Frame(); f.W = bmp.Width; f.H = bmp.Height; f.Px = new int[f.W * f.H];
            BitmapData d = bmp.LockBits(new Rectangle(0, 0, f.W, f.H), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
            try { Marshal.Copy(d.Scan0, f.Px, 0, f.Px.Length); } finally { bmp.UnlockBits(d); }
            NoteGrab((int)gs.ElapsedMilliseconds);
            return f;
        }
    }

    // How long one Grab() takes. With the display asleep (owner away) PrintWindow took 350-530 ms per picture
    // on 2026-11-14 against a fraction of that earlier the same night, so every reading is up to half a
    // second old. GrabMs = median of the last 5 grabs; waits, windows and "stuck" times that depend on how
    // old a picture is are sized from it. GrabMsSince gives the median over the grabs since a sequence number
    // (at most the last 64).
    static readonly int[] GrabRing = new int[64];
    static long GrabSeq;
    static int GrabMs;
    static void NoteGrab(int ms)
    {
        lock (GrabRing)
        {
            GrabRing[(int)(GrabSeq % GrabRing.Length)] = ms; GrabSeq++;
            GrabMs = GrabMedian(Math.Max(0, GrabSeq - 5));
        }
    }
    static int GrabMedian(long seq0)
    {
        long from = Math.Max(seq0, Math.Max(0, GrabSeq - GrabRing.Length));
        int n = (int)(GrabSeq - from);
        if (n <= 0) return GrabMs;
        int[] v = new int[n];
        for (int i = 0; i < n; i++) v[i] = GrabRing[(int)((from + i) % GrabRing.Length)];
        Array.Sort(v);
        return n % 2 == 1 ? v[n / 2] : (v[n / 2 - 1] + v[n / 2]) / 2;
    }
    static int GrabMsSince(long seq0) { lock (GrabRing) return GrabMedian(seq0); }

    // A Frame back to a bitmap (to save exactly the picture that was judged, not a new grab).
    static Bitmap FrameBitmap(Frame f)
    {
        Bitmap o = new Bitmap(f.W, f.H, PixelFormat.Format32bppArgb);
        BitmapData od = o.LockBits(new Rectangle(0, 0, f.W, f.H), ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb);
        try { Marshal.Copy(f.Px, 0, od.Scan0, f.Px.Length); } finally { o.UnlockBits(od); }
        return o;
    }

    // Hash of every 7th pixel (in reading order) inside a rectangle given at the reference size.
    static long FpsRegionHash(Frame f, int rx0, int ry0, int rx1, int ry1)
    {
        int x0 = f.SX(rx0), y0 = f.SY(ry0), x1 = f.SX(rx1), y1 = f.SY(ry1);
        long h = 1469598103934665603L; int k = 0;
        unchecked
        {
            for (int y = y0; y <= y1; y++)
            {
                int row = y * f.W;
                for (int x = x0 + (k % 7 == 0 ? 0 : 7 - k % 7); x <= x1; x += 7) h = (h ^ (f.Px[row + x] & 0xFFFFFF)) * 1099511628211L;
                k += x1 - x0 + 1;
            }
        }
        return h;
    }

    // Step "fpstest[:<seconds>]": grab in a tight loop and count how often the picture actually changes.
    static void FpsTest(double secs)
    {
        if (secs <= 0) secs = 3.0;
        long[] prev = null; int caps = 0; int[] ch = new int[3];
        List<double> gaps = new List<double>(); double lastChange = -1;
        System.Diagnostics.Stopwatch sw = System.Diagnostics.Stopwatch.StartNew();
        while (sw.Elapsed.TotalSeconds < secs)
        {
            Frame f = Grab();
            double t = sw.Elapsed.TotalMilliseconds;
            caps++;
            long[] cur = {
                FpsRegionHash(f, 0, 0, RefW - 1, RefH - 1),
                FpsRegionHash(f, 1000, 500, 1370, 900),
                FpsRegionHash(f, 2100, 60, 2369, 330) };
            if (prev != null)
            {
                for (int i = 0; i < 3; i++) if (cur[i] != prev[i]) ch[i]++;
                if (cur[0] != prev[0])
                {
                    if (lastChange >= 0) gaps.Add(t - lastChange);
                    lastChange = t;
                }
            }
            prev = cur;
        }
        double el = sw.Elapsed.TotalSeconds;
        gaps.Sort();
        string med = gaps.Count > 0 ? (gaps.Count % 2 == 1 ? gaps[gaps.Count / 2] : (gaps[gaps.Count / 2 - 1] + gaps[gaps.Count / 2]) / 2).ToString("0", Inv) : "-";
        string mx = gaps.Count > 0 ? gaps[gaps.Count - 1].ToString("0", Inv) : "-";
        Console.WriteLine(string.Format(Inv, "fpstest {0:0.0} s: captures={1} ({2:0.0}/s) changes whole={3} ({4:0.0}/s) centre={5} ({6:0.0}/s) minimap={7} ({8:0.0}/s) gap median={9} ms max={10} ms",
            el, caps, caps / el, ch[0], ch[0] / el, ch[1], ch[1] / el, ch[2], ch[2] / el, med, mx));
    }

    static string PathOf(string file) { return Path.IsPathRooted(file) ? file : Path.Combine(OutDir, file); }

    static void SaveRegion(Bitmap full, Rectangle rc, string file, int outW, int outH, bool nearest)
    {
        rc.Intersect(new Rectangle(0, 0, full.Width, full.Height));
        using (Bitmap o = new Bitmap(outW, outH, PixelFormat.Format24bppRgb))
        {
            using (Graphics g = Graphics.FromImage(o))
            {
                g.InterpolationMode = nearest ? InterpolationMode.NearestNeighbor : InterpolationMode.HighQualityBicubic;
                g.PixelOffsetMode = PixelOffsetMode.Half;
                g.DrawImage(full, new Rectangle(0, 0, outW, outH), rc, GraphicsUnit.Pixel);
            }
            string path = PathOf(file);
            if (path.EndsWith(".png", StringComparison.OrdinalIgnoreCase)) { o.Save(path, ImageFormat.Png); return; }
            ImageCodecInfo codec = null;
            foreach (ImageCodecInfo c in ImageCodecInfo.GetImageEncoders()) if (c.MimeType == "image/jpeg") codec = c;
            EncoderParameters ep = new EncoderParameters(1);
            ep.Param[0] = new EncoderParameter(System.Drawing.Imaging.Encoder.Quality, 85L);
            o.Save(path, codec, ep);
        }
    }

    static void Shot(string file, double fx, double fy, double fw, double fh, int maxW)
    {
        using (Bitmap full = GrabBitmap())
        {
            Rectangle rc = new Rectangle((int)(fx * full.Width), (int)(fy * full.Height),
                                         Math.Max(1, (int)(fw * full.Width)), Math.Max(1, (int)(fh * full.Height)));
            int ow = rc.Width, oh = rc.Height;
            if (ow > maxW) { oh = (int)((long)oh * maxW / ow); ow = maxW; }
            SaveRegion(full, rc, file, ow, oh, false);
        }
    }

    // ---------------------------------------------------------------- Input
    static readonly Dictionary<string, uint> VkMap = new Dictionary<string, uint> {
        { "ESC", 0x1B }, { "TAB", 0x09 }, { "CTRL", 0x11 }, { "SPACE", 0x20 }, { "ENTER", 0x0D }, { "BACK", 0x08 },
        { "LEFT", 0x25 }, { "UP", 0x26 }, { "RIGHT", 0x27 }, { "DOWN", 0x28 },
        { "EQUALS", 0xBB }, { "MINUS", 0xBD },
        { "HOME", 0x24 }, { "END", 0x23 }, { "INSERT", 0x2D }, { "DELETE", 0x2E }, { "PGUP", 0x21 }, { "PGDN", 0x22 } };

    static uint Vk(string name)
    {
        string n = name.ToUpperInvariant(); uint v;
        if (VkMap.TryGetValue(n, out v)) return v;
        if (n.Length >= 2 && n[0] == 'F') { int k; if (int.TryParse(n.Substring(1), out k) && k >= 1 && k <= 12) return (uint)(0x6F + k); }
        if (n.Length == 1 && ((n[0] >= 'A' && n[0] <= 'Z') || (n[0] >= '0' && n[0] <= '9'))) return n[0];
        throw new Exception("unknown key " + name);
    }

    static bool Ext(string name) { string n = name.ToUpperInvariant(); return n == "LEFT" || n == "UP" || n == "RIGHT" || n == "DOWN" || n == "HOME" || n == "END" || n == "INSERT" || n == "DELETE" || n == "PGUP" || n == "PGDN"; }

    static void KeyMsg(string name, bool up)
    {
        if (Offline) return;
        uint vk = Vk(name);
        long lp = 1L | ((long)MapVirtualKey(vk, 0) << 16) | (Ext(name) ? (1L << 24) : 0L);
        if (up) lp |= (1L << 30) | (1L << 31);
        PostMessageW(H, up ? 0x0101u : 0x0100u, (IntPtr)(long)vk, (IntPtr)lp);
    }

    // Heading of the character in degrees (0 = east, 90 = south). Measured from movement in GoTo and then
    // kept up to date from the length of every LEFT/RIGHT key press.
    static double HeadingDeg, HeadingDrift;
    static bool HeadingKnown;
    static long TurnStart;

    static bool IsTurnKey(string k) { string n = k.ToUpperInvariant(); return n == "LEFT" || n == "RIGHT"; }

    // Posted keys combine with Shift/Ctrl/Alt held on the REAL keyboard: Shift+2 is "action bar page 2"
    // (seen twice on 2026-11-12 and again on 2026-11-13, when the character died pressing keys on the wrong
    // page). The owner uses the computer for other things while the helper runs. So an action key (0-9, -,
    // =) is not pressed while a modifier is held: wait up to 400 ms, then skip that press (down AND up).
    // Movement and other keys go out as before; key-ups of keys that are down always go out.
    static readonly HashSet<string> SkippedDown = new HashSet<string>();
    static int SkippedKeys; static long SkipLogMs = -99999;
    static readonly string[] RecentKeys = new string[6]; static readonly long[] RecentKeyMs = new long[6]; static int RecentKeyIdx;
    static bool IsActionKey(string k) { string n = k.ToUpperInvariant(); return (n.Length == 1 && n[0] >= '0' && n[0] <= '9') || n == "-" || n == "=" || n == "EQUALS" || n == "MINUS"; }
    static bool ModifierHeld() { return (GetAsyncKeyState(0x10) & 0x8000) != 0 || (GetAsyncKeyState(0x11) & 0x8000) != 0 || (GetAsyncKeyState(0x12) & 0x8000) != 0; }
    static string ModifierState()
    {
        return "shift=" + ((GetAsyncKeyState(0x10) & 0x8000) != 0 ? 1 : 0) + " ctrl=" + ((GetAsyncKeyState(0x11) & 0x8000) != 0 ? 1 : 0) + " alt=" + ((GetAsyncKeyState(0x12) & 0x8000) != 0 ? 1 : 0);
    }
    // The last six keys pressed, newest first, with their age in ms (for the wrong-page log line).
    static string RecentKeyList()
    {
        long now = Clock.ElapsedMilliseconds; StringBuilder sb = new StringBuilder();
        for (int i = 0; i < 6; i++)
        {
            int j = ((RecentKeyIdx - 1 - i) % 6 + 6) % 6;
            if (RecentKeys[j] == null) continue;
            sb.Append(sb.Length > 0 ? " " : "").Append(RecentKeys[j]).Append('@').Append(now - RecentKeyMs[j]).Append("ms");
        }
        return sb.ToString();
    }
    static void Down(string k)
    {
        if (IsActionKey(k) && !Offline)
        {
            for (int w = 0; w < 20 && ModifierHeld(); w++) Thread.Sleep(20);
            if (ModifierHeld())
            {
                SkippedDown.Add(k); SkippedKeys++;
                if (Clock.ElapsedMilliseconds - SkipLogMs >= 10000) { SkipLogMs = Clock.ElapsedMilliseconds; Console.WriteLine("  key " + k + " not sent: Shift/Ctrl/Alt is held on the keyboard"); }
                return;
            }
        }
        KeyMsg(k, false); Held.Add(k);
        if (k.ToUpperInvariant() == "TAB") TabPresses++;
        RecentKeys[RecentKeyIdx] = k; RecentKeyMs[RecentKeyIdx] = Clock.ElapsedMilliseconds; RecentKeyIdx = (RecentKeyIdx + 1) % 6;
        if (IsTurnKey(k)) TurnStart = Stopwatch.GetTimestamp();
    }
    static void Up(string k)
    {
        if (SkippedDown.Remove(k) && !Held.Contains(k)) return;      // its press was skipped: no key-up either
        KeyMsg(k, true); Held.Remove(k);
        if (IsTurnKey(k) && TurnStart != 0)
        {
            double ms = (Stopwatch.GetTimestamp() - TurnStart) * 1000.0 / Stopwatch.Frequency;
            HeadingDeg += (k.ToUpperInvariant() == "RIGHT" ? 1 : -1) * ms * TurnDegPerMs;
            HeadingDrift += ms * TurnDegPerMs;
            TurnStart = 0;
        }
    }
    static void Hold(string k, int ms) { Down(k); Thread.Sleep(ms); Up(k); Thread.Sleep(40); }
    static void Tap(string k) { Hold(k, 60); Thread.Sleep(20); }
    static void ReleaseAll() { foreach (string k in Held.ToArray()) { try { KeyMsg(k, true); } catch { } } Held.Clear(); }

    static void MouseMsg(uint msg, double fx, double fy, int wp)
    {
        if (Offline) return;
        RECT r; GetClientRect(H, out r);
        int x = (int)(fx * (r.R - r.L)), y = (int)(fy * (r.B - r.T));
        uint lp = (((uint)y & 0xFFFFu) << 16) | ((uint)x & 0xFFFFu);
        PostMessageW(H, msg, (IntPtr)wp, (IntPtr)(long)lp);
    }

    // Mouse wheel over a point of the client area (positive = wheel up = zoom in). The message carries
    // screen coordinates.
    static void Wheel(double fx, double fy, int notches)
    {
        if (Offline) return;
        RECT r; GetClientRect(H, out r);
        POINT p; p.X = (int)(fx * (r.R - r.L)); p.Y = (int)(fy * (r.B - r.T));
        ClientToScreen(H, ref p);
        int step = notches > 0 ? 120 : -120;
        for (int i = 0; i < Math.Abs(notches); i++)
        {
            long wp = (long)(int)((uint)(ushort)(short)step << 16);
            uint lp = (((uint)p.Y & 0xFFFFu) << 16) | ((uint)p.X & 0xFFFFu);
            PostMessageW(H, 0x020A, (IntPtr)wp, (IntPtr)(long)lp);
            Thread.Sleep(60);
        }
    }

    static void Click(double fx, double fy, bool right)
    {
        MouseMsg(0x0200, fx, fy, 0); Thread.Sleep(150);
        MouseMsg(right ? 0x0204u : 0x0201u, fx, fy, right ? 2 : 1); Thread.Sleep(70);
        MouseMsg(right ? 0x0205u : 0x0202u, fx, fy, 0); Thread.Sleep(80);
    }

    // ---------------------------------------------------------------- State reading
    sealed class St
    {
        public int Php, Thp; public bool Target, Friendly, MeleeFar, RangedFar;
        public override string ToString()
        {
            if (!Target) return "php=" + Php + " target=none";
            return "php=" + Php + " target=" + (Friendly ? "friendly" : "attackable") + " thp=" + Thp +
                   " melee=" + (MeleeFar ? "far" : "ok") + " ranged=" + (RangedFar ? "far" : "ok");
        }
    }

    static bool IsBarGreen(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        return g >= 95 && g > r + 40 && g > b + 55;
    }

    static int BarPct(Frame f, int y, int x0, int x1)
    {
        int yy = f.SY(y), a = f.SX(x0), b = f.SX(x1), n = 0, t = 0;
        for (int x = a; x <= b; x++) { t++; if (IsBarGreen(f.At(x, yy))) n++; }
        return (n * 100 + t / 2) / t;
    }

    static bool TargetPresent(Frame f)
    {
        int yy = f.SY(TargetBorderY), ok = 0, t = 0;
        for (int x = TargetBorderX0; x <= TargetBorderX1; x += 10)
        {
            t++;
            int xx = f.SX(x), r = f.R(xx, yy), g = f.G(xx, yy), b = f.B(xx, yy);
            if (Math.Abs(r - BorderR) <= BorderTol && Math.Abs(g - BorderG) <= BorderTol && Math.Abs(b - BorderB) <= BorderTol && r > g && g > b) ok++;
        }
        return ok * 10 >= t * 8;
    }

    // Friendly units have a green name strip. Look only at background pixels: the yellow name text and its
    // dark outline cover a lot of the strip when the name is long (a vendor was misread as attackable).
    static bool TargetFriendly(Frame f)
    {
        int green = 0, other = 0;
        for (int row = 0; row < 2; row++)
        {
            int yy = f.SY(TargetNameY - 5 * row);
            for (int x = TargetNameX0; x <= TargetNameX1; x += 2)
            {
                int xx = f.SX(x), r = f.R(xx, yy), g = f.G(xx, yy), b = f.B(xx, yy);
                if (r >= 140 && g >= 140) continue;     // name text
                if (r + g + b < 60) continue;           // text outline
                if (g >= 60 && g >= 2 * r && g >= 2 * b) green++; else other++;
            }
        }
        return green > other;
    }

    // A swing-timer label is white on an opaque bar when the target is in range. Out of range the
    // text turns red and the whole bar fades, so the red can be as dim as (56,17,15).
    // "Far" = dim-or-bright red text is present, or no white text is present.
    static bool LabelRed(Frame f, Rectangle rc)
    {
        int red = 0, white = 0;
        for (int y = rc.Top; y < rc.Bottom; y++)
            for (int x = rc.Left; x < rc.Right; x++)
            {
                int xx = f.SX(x), yy = f.SY(y), r = f.R(xx, yy), g = f.G(xx, yy), b = f.B(xx, yy);
                if (r >= 50 && r >= 2 * g + 8 && r >= 2 * b + 8) red++;
                else if (r >= 150 && g >= 150 && b >= 150 && Math.Max(r, Math.Max(g, b)) - Math.Min(r, Math.Min(g, b)) <= 30) white++;
            }
        return red >= 12 || white < 12;
    }

    static St Read(Frame f)
    {
        St s = new St();
        s.Php = BarPct(f, PlayerHpY, PlayerHpX0, PlayerHpX1);
        s.Target = TargetPresent(f);
        if (s.Target)
        {
            s.Thp = BarPct(f, TargetHpY, TargetHpX0, TargetHpX1);
            s.Friendly = TargetFriendly(f);
            s.MeleeFar = LabelRed(f, MeleeLabel);
            s.RangedFar = LabelRed(f, RangedLabel);
        }
        return s;
    }

    // ---------------------------------------------------------------- Nameplates and facing
    // The selected creature has a thin bright-yellow outline round its health bar, whatever the bar colour
    // (yellow while neutral, red once it fights back) and however little health is left. The bottom edge
    // of that outline is a straight yellow line about 186 px long and 2-3 px thick; that line is what is
    // looked for. The camera sits behind the character, so a plate left or right of the screen centre
    // means the creature is off to that side.
    sealed class Plate
    {
        public int X0, X1, Y0, Y1;
        public int Width { get { return X1 - X0 + 1; } }
        public int Cx { get { return (X0 + X1) / 2; } }
    }

    static bool IsOutlineYellow(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        return r >= 0xA8 && g >= 0xA8 && b <= 0x80 && Math.Abs(r - g) <= 0x20 && r - b >= 0x50;
    }

    static bool PlateDebug;

    static Plate SelectedPlate(Frame f)
    {
        int minLen = 150 * f.W / RefW, maxLen = 215 * f.W / RefW;
        int yMax = f.SY(895), mmX = f.SX(2080), mmY = f.SY(430);
        List<Plate> runs = new List<Plate>();       // long yellow runs, joined across adjacent rows
        for (int y = f.SY(30); y < yMax; y++)
        {
            int row = y * f.W, start = -1, last = -1;
            for (int x = 0; x <= f.W; x++)
            {
                bool yel = x < f.W && !(x >= mmX && y <= mmY) && IsOutlineYellow(f.Px[row + x]);
                if (yel) { if (start < 0) start = x; last = x; }
                else if (start >= 0 && (x - last > 6 || x == f.W))
                {
                    int len = last - start + 1;
                    if (len >= minLen && len <= maxLen)
                    {
                        Plate hit = null;
                        foreach (Plate p in runs)
                            if (y - p.Y1 <= 1 && Math.Abs(p.X0 - start) <= 12 && Math.Abs(p.X1 - last) <= 12) { hit = p; break; }
                        if (hit != null) hit.Y1 = y;
                        else { Plate n = new Plate(); n.X0 = start; n.X1 = last; n.Y0 = y; n.Y1 = y; runs.Add(n); }
                    }
                    start = -1;
                }
            }
        }
        Plate best = null;
        foreach (Plate p in runs)
        {
            if (p.Y1 - p.Y0 + 1 > 5) { if (PlateDebug) Console.WriteLine("  thick x=" + p.X0 + ".." + p.X1 + " y=" + p.Y0 + ".." + p.Y1); continue; }
            // Just above the yellow line comes the frame of the bar itself: a dark row, then a light-brown
            // row. Both are opaque parts of the interface, so they look the same by day and by night.
            // (The first version checked that the INSIDE of the bar was dark; the inside is see-through,
            // so at dawn the check failed, the target was no longer found and the fights fell apart.)
            if (p.Y0 < 4) continue;
            int dark = 0, brown = 0, all = 0;
            for (int x = p.X0 + 10; x <= p.X1 - 10; x += 4)
            {
                all++;
                int c = f.Px[(p.Y0 - 2) * f.W + x];
                if (Math.Max((c >> 16) & 255, Math.Max((c >> 8) & 255, c & 255)) < 0x38) dark++;
                c = f.Px[(p.Y0 - 3) * f.W + x];
                int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                if (r >= 0x88 && r > g && g > b && b >= 0x38 && r - b >= 0x28) brown++;
            }
            if (PlateDebug) Console.WriteLine("  cand x=" + p.X0 + ".." + p.X1 + " y=" + p.Y0 + ".." + p.Y1 + " dark=" + (all > 0 ? dark * 100 / all : 0) + "% brown=" + (all > 0 ? brown * 100 / all : 0) + "%");
            if (all == 0 || dark * 100 < all * 75 || brown * 100 < all * 55) continue;
            if (best == null || p.Y1 > best.Y1) best = p;
        }
        return best;
    }

    const bool AdvanceAfterPull = false;
    // Bottom edge of the plate of a creature in melee range, in reference pixels: below PlateBehindY it is
    // behind the character, between PlateSideY and PlateBehindY it is beside the character.
    const int PlateSideY = 570, PlateBehindY = 700;
    // A creature in melee range is in front of the character when the bottom edge of its plate is above this.
    const int PlateFrontY = 640;

    // Milliseconds of LEFT/RIGHT needed to move something one pixel sideways at the reference width.
    const double TurnMsPerPx = 0.26;

    // Turn until the plate of the target is near the middle of the screen. False if no plate is visible.
    static bool FaceTarget()
    {
        for (int i = 0; i < 3; i++)
        {
            Frame f = Grab();
            Plate p = SelectedPlate(f);
            if (p == null) return false;
            int dx = p.Cx - f.W / 2;
            if (Math.Abs(dx) <= f.W / 16) return true;
            int ms = (int)Math.Min(330, Math.Abs(dx) * TurnMsPerPx * RefW / f.W * 0.85);
            if (ms < 25) return true;
            Hold(dx > 0 ? "RIGHT" : "LEFT", ms);
            Thread.Sleep(50);
        }
        return true;
    }

    // The target is not in view (it ran past, or it is behind): turn round in one smooth movement until
    // its plate shows up roughly ahead, then line up on it. False if a whole turn found nothing.
    static bool SpinToTarget(int maxMs)
    {
        if (SelectedPlate(Grab()) != null) return FaceTarget();
        bool found = false;
        Down("RIGHT");
        try
        {
            Stopwatch w = Stopwatch.StartNew();
            while (w.ElapsedMilliseconds < maxMs)
            {
                Thread.Sleep(25);
                Frame f = Grab();
                Plate p = SelectedPlate(f);
                if (p != null && Math.Abs(p.Cx - f.W / 2) < f.W / 4) { found = true; break; }
            }
        }
        finally { Up("RIGHT"); }
        if (found) { Thread.Sleep(40); FaceTarget(); }
        return found;
    }

    // For a creature in melee range: turn, in one smooth movement, until its plate is in front of the
    // character (near the middle of the screen and high on it). Turns toward the side the plate is on.
    static bool FaceClose(int maxMs)
    {
        Frame f = Grab();
        Plate p = SelectedPlate(f);
        string key = "RIGHT";
        if (p != null)
        {
            int dx = (p.Cx - f.W / 2) * RefW / f.W, y1 = p.Y1 * RefH / f.H;
            if (y1 < PlateFrontY && Math.Abs(dx) < RefW / 7) return true;
            if (dx < 0) key = "LEFT";
        }
        bool ok = false;
        Down(key);
        try
        {
            Stopwatch w = Stopwatch.StartNew();
            while (w.ElapsedMilliseconds < maxMs)
            {
                Thread.Sleep(25);
                f = Grab(); p = SelectedPlate(f);
                if (p == null) continue;
                int dx = (p.Cx - f.W / 2) * RefW / f.W, y1 = p.Y1 * RefH / f.H;
                if (y1 < PlateFrontY && Math.Abs(dx) < RefW / 6) { ok = true; break; }
            }
        }
        finally { Up(key); }
        return ok;
    }

    // A small steering correction while running (the forward key stays down, so the path curves).
    static void Steer(Frame f)
    {
        Plate p = SelectedPlate(f);
        if (p == null) return;
        int dx = p.Cx - f.W / 2;
        if (Math.Abs(dx) <= f.W / 12) return;
        int ms = (int)Math.Min(150, Math.Abs(dx) * TurnMsPerPx * RefW / f.W * 0.6);
        if (ms >= 25) Hold(dx > 0 ? "RIGHT" : "LEFT", ms);
    }

    // ---------------------------------------------------------------- Standard camera and ground positions
    // The helper puts the camera into the game's saved view 4 before every run (Next View key END five
    // times = last view, Previous View key HOME once). Measured 2026-11-12: that view is about 13.9 yards
    // behind the character and 30 degrees above the horizon, and it looks at the top of the character's
    // head, which is then the centre of the picture (the feet are 146 px lower). With the camera known, a
    // point of the picture can be turned into a place on the ground: so many yards ahead of the character
    // and so many to its right. The ground is taken as flat. Near the character (under about 10 yards)
    // that is good to a yard or so; far away, and on slopes, the distance can be off by half, the
    // direction much less.
    const double CamPitchDeg = 30, CamDistYd = 13.88, CamPivotYd = 2.05;
    // Height above the ground of the bottom edge of a creature's nameplate, and of the grey name over a
    // corpse. Fitted to the bears: while they hit the character their plate's bottom edge sits at y
    // 487-528, and a bear in melee stands about 4 yards off. (The first value, 2.9, made everything near
    // look a yard and a half nearer than it was, and a creature 30 degrees off the front look 53 degrees
    // off: the character over-turned, then over-turned back, 17 times in one fight.)
    static double PlateHeightYd = 2.35, LabelHeightYd = 2.35;
    // Reach of the melee weapon and of the interact key, and the bow's dead zone, in yards on the ground.
    const double MeleeYd = 6.5, BowMinYd = 8.5, BowMaxFlatYd = 34, InteractYd = 3.8;

    static bool GroundAt(double refX, double refY, double heightYd, out double fwd, out double right)
    {
        double th = CamPitchDeg * Math.PI / 180, hh = CamPivotYd - heightYd;
        double v = (RefH / 2.0 - refY) / ViewFocalPx;
        double den = Math.Sin(th) - v * Math.Cos(th);
        bool ok = den >= 0.05;
        if (!ok) den = 0.05;        // at or above the flat model's horizon: just "very far"
        fwd = (v * (CamDistYd + hh * Math.Sin(th)) + hh * Math.Cos(th)) / den;
        double z = fwd * Math.Cos(th) + CamDistYd + hh * Math.Sin(th);
        right = (refX - RefW / 2.0) / ViewFocalPx * z;
        return ok;
    }

    // Ground position of the selected creature from its nameplate. Distance in yards, bearing in degrees
    // (0 = straight ahead, positive = to the right, +-180 = behind).
    static void PlateGround(Frame f, Plate p, out double dist, out double bearing)
    {
        double gf, gr;
        GroundAt(p.Cx * (double)RefW / f.W, p.Y1 * (double)RefH / f.H, PlateHeightYd, out gf, out gr);
        dist = Math.Sqrt(gf * gf + gr * gr);
        bearing = Math.Atan2(gr, gf) * 180 / Math.PI;
    }

    // Turn toward the selected creature: by its true bearing when it is near, by centring its plate when far.
    static bool FaceByGround()
    {
        Frame f = Grab();
        Plate p = SelectedPlate(f);
        if (p == null) return false;
        double d, b;
        PlateGround(f, p, out d, out b);
        if (d > 14) return FaceTarget();
        if (Math.Abs(b) > 12) TurnBy(b);
        return true;
    }

    // How different two pictures are in the part that shows the world (mean brightness difference, 0-255).
    static double ViewDiff(Frame a, Frame b)
    {
        long sum = 0; int cnt = 0;
        for (int y = a.SY(120); y < a.SY(880); y += 12)
            for (int x = a.SX(300); x < a.SX(2050); x += 12)
            {
                int ca = a.Px[y * a.W + x], cb = b.Px[y * b.W + x];
                sum += Math.Abs((((ca >> 16) & 255) + ((ca >> 8) & 255) + (ca & 255)) - (((cb >> 16) & 255) + ((cb >> 8) & 255) + (cb & 255))) / 3;
                cnt++;
            }
        return cnt == 0 ? 0 : (double)sum / cnt;
    }

    // Put the camera into saved view 4. The view keys do nothing visible when the camera is already in the
    // view asked for, so "the picture changed between view 5 and view 4" is the proof that the keys work.
    static bool SetCamera()
    {
        for (int i = 0; i < 5; i++) { Tap("END"); Thread.Sleep(140); }
        Thread.Sleep(1500);
        Frame v5 = Grab();
        Tap("HOME");
        Thread.Sleep(1700);
        Frame v4 = Grab();
        double d = ViewDiff(v5, v4);
        Console.WriteLine("  camera: saved view 4 selected (picture changed by " + d.ToString("0.0", Inv) + " between view 5 and view 4" + (d < 6 ? "; SMALL - are the view keys END/HOME bound?" : "") + ")");
        return d >= 6;
    }

    // ---- The game's own range mark for the bow
    // The key number in the corner of an action button is drawn in red while the selected creature is out
    // of that action's range (for the bow: too far away, or nearer than its minimum range) and in white
    // while it is in range. Button 3 is the bow; its digit sits at x 592-598, y 1279-1291. Seen on
    // 2026-11-12: white with a bear 25 yards off, red with the bear in melee, white again under the red
    // glow the button gets while auto shot is switched on.
    // Returns 1 = in range, 0 = out of range, -1 = cannot tell. Only means something with a target selected.
    static int BowRange(Frame f)
    {
        if (f.W != RefW || f.H != RefH) return -1;
        int red = 0, white = 0;
        for (int y = 1279; y <= 1291; y++)
            for (int x = 592; x <= 598; x++)
            {
                int c = f.At(x, y), r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                if (r >= 150 && g <= 100 && b <= 100) red++;
                else if (Math.Min(r, Math.Min(g, b)) >= 150) white++;
            }
        if (red >= 6 && red > white) return 0;
        if (white >= 4 && red < 3) return 1;
        return -1;
    }

    // ---- Worn and broken gear
    // When equipment is damaged the game draws a small armoured figure under the minimap (x 2230-2365,
    // y 330-440): damaged pieces in yellow, BROKEN pieces in red (the main-hand weapon is a thin red sword
    // at x 2263). A broken weapon does nothing: on 2026-11-12 the character fought on bare-handed after its
    // sword broke (two deaths cost 10% of every piece each), did no damage and died again.
    // Returns 2 = something is broken, 1 = something is damaged, 0 = no figure.
    static int GearState(Frame f)
    {
        int n, x0, y0, x1, y1;
        return GearState(f, out n, out x0, out y0, out x1, out y1);
    }
    // The same, also giving the counted red pixels and their bounding box (for GearStateStable).
    static int GearState(Frame f, out int red, out int rx0, out int ry0, out int rx1, out int ry1)
    {
        red = 0; rx0 = 9999; ry0 = 9999; rx1 = -1; ry1 = -1;
        if (f.W != RefW || f.H != RefH) return 0;
        int yellow = 0;
        for (int y = 330; y < 440; y++)
        {
            int run = 0;
            for (int x = 2230; x <= 2365; x++)
            {
                int c = f.At(x, y), r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                bool isRed = x < 2365 && r >= 150 && g <= 70 && b <= 70;
                if (isRed) { run++; continue; }
                if (run > 0 && run <= 8)        // a long red run is a creature's health bar behind it
                {
                    red += run; if (y < ry0) ry0 = y; if (y > ry1) ry1 = y;
                    if (x - run < rx0) rx0 = x - run; if (x - 1 > rx1) rx1 = x - 1;
                }
                run = 0;
                if (r >= 170 && g >= 130 && b <= 80 && r - b >= 110) yellow++;
            }
        }
        // A broken piece is drawn upright (the sword is a line 20 px tall). The edge of a hostile creature's
        // health bar showing through this corner is at most ten rows high: on 2026-11-12 such a bar was read
        // as "broken gear" and a batch refused to start.
        bool broken = red >= 10 && ry1 - ry0 + 1 >= 14;
        return broken ? 2 : yellow >= 25 ? 1 : 0;
    }

    // "Broken" only when the red does not move: three looks 350 ms apart must all say broken, with the same
    // red box (within 1 px on every side) and nearly the same red count (within 10%). A broken piece is part
    // of the interface and stands still; red-winged hostile bees hovering in this corner flap and drift
    // (one was read as broken gear: the hunt stopped and the next start was refused, nothing was broken).
    // Otherwise 1 when all three say at least damaged, else 0.
    static int GearStateStable()
    {
        int[] st = new int[3], n = new int[3], x0 = new int[3], y0 = new int[3], x1 = new int[3], y1 = new int[3];
        for (int i = 0; i < 3; i++)
        {
            if (i > 0) Thread.Sleep(350);
            st[i] = GearState(Grab(), out n[i], out x0[i], out y0[i], out x1[i], out y1[i]);
        }
        if (st[0] == 2 && st[1] == 2 && st[2] == 2)
        {
            bool same = true;
            int maxN = Math.Max(n[0], Math.Max(n[1], n[2])), minN = Math.Min(n[0], Math.Min(n[1], n[2]));
            for (int i = 1; i < 3; i++)
                if (Math.Abs(x0[i] - x0[0]) > 1 || Math.Abs(y0[i] - y0[0]) > 1 || Math.Abs(x1[i] - x1[0]) > 1 || Math.Abs(y1[i] - y1[0]) > 1) same = false;
            if (maxN - minN > maxN * 0.10) same = false;
            if (same) return 2;
        }
        return st[0] >= 1 && st[1] >= 1 && st[2] >= 1 ? 1 : 0;
    }

    // Way out of the hunting area to a place where nothing attacks (step "safe:..."); walked when the
    // hunt has to give up there (broken weapon), so the character is not left standing among the creatures.
    static double[][] SafeRoute = null;
    // Step "fightwalk:<x>:<y>[:<tol>[:<seconds>[:<interact key>]]]": walk to a point and deal with anything
    // that attacks on the way. (The plain "goto" step neither stops nor fights when hit: a leg blocked by a
    // ledge wandered among three creatures for 25 s, health 100 -> 57, and the character died.)
    // Health below the threshold (HuntMinHpPct when a "minhp:" step set it, else 70) and out of combat: stand
    // and recover before walking on (2026-11-13, death: after a 21 s melee fight at 36% the walk simply went
    // on, the next bear took it to 9%, a third killed it). The rest time is added to the step's time (at
    // most +120 s). Step "walkpull:<0|1>" (default on): before each leg, one TAB scan; a creature the bow
    // reaches whose name is on the hunt's list (targets:) is shot first and looted, at most once per 6 s of
    // walking; legs are then walked in 6 s pieces so the scan comes round.
    static bool WalkPull = true;
    static int WalkUnknownShots;
    static bool MinHpSet;
    static string FightWalk(double tx, double ty, double tol, int maxMs, string key)
    {
        Stopwatch sw = Stopwatch.StartNew();
        string result = "timeout", oldKey = FightKey;
        int fights = 0, fails = 0, rests = 0, pulls = 0;
        long bonus = 0, lastPull = -99999;
        int thr = MinHpSet ? HuntMinHpPct : 70;
        List<Tpl> names = null;
        if (WalkPull && TargetFilter != null)
        {
            names = LoadNameTpls().FindAll(delegate(Tpl t) { foreach (string p in TargetFilter) if (t.Name.StartsWith(p, StringComparison.OrdinalIgnoreCase)) return true; return false; });
            if (names.Count == 0) names = null;
        }
        FightKey = key;
        try
        {
            while (sw.ElapsedMilliseconds < maxMs + bonus)
            {
                Frame f = Grab(); St fs = Read(f);
                if (fs.Php == 0 && ReleaseDialogShown(f)) { result = "dead"; break; }
                if (InCombat(f))
                {
                    fights++;
                    if (!FightBack(key)) { result = "dead"; break; }
                    continue;
                }
                // Recover first.
                if (fs.Php > 0 && fs.Php < thr)
                {
                    rests++;
                    Console.WriteLine("  fightwalk: health " + fs.Php + "%, resting before walking on");
                    long rs = sw.ElapsedMilliseconds;
                    if (!EatToRecover()) Rest(thr + 10, 60000);
                    bonus = Math.Min(120000, bonus + sw.ElapsedMilliseconds - rs);
                    continue;       // combat during the rest: the loop's top fights back
                }
                // Shoot what stands ahead first.
                if (names != null && sw.ElapsedMilliseconds - lastPull >= 6000)
                {
                    lastPull = sw.ElapsedMilliseconds;
                    // Up to 4 TABs per look: after a creature skipped as not listed or not in bow range, TAB on
                    // (it moves to the next one) until a listed creature in bow range is selected. Stops at
                    // once when a TAB selects nothing at all.
                    string who = null;
                    int tabs = 0; bool skipped = false, seen = false;
                    while (tabs < 4 && who == null)
                    {
                        CreepTarget = false; TooCloseTarget = false; ArmLengthTarget = false;
                        bool got = TabScan();
                        if (TabScanWhy == "ban") break;         // no TAB sent
                        tabs++;
                        if (!got)
                        {
                            if (TabScanWhy == "none") break;
                            seen = true;                        // out of bow range or a "noshot" place: dropped
                            continue;
                        }
                        seen = true;
                        Frame nf = Grab(); int diff = -1;
                        bool notInRange = CreepTarget || TooCloseTarget || ArmLengthTarget;
                        who = notInRange ? null : MatchName(nf, names, out diff);
                        CreepTarget = false; TooCloseTarget = false; ArmLengthTarget = false;
                        if (who == null && !skipped)
                        {
                            // Say why, and keep the strip (at most 6 per run) to see why a listed creature was not
                            // recognised. (The first skip of a look only.)
                            if (notInRange) Console.WriteLine("  fightwalk: TAB target skipped (not in bow range)");
                            else
                            {
                                Console.WriteLine("  fightwalk: TAB target skipped (name diff=" + diff + ", strip=" + NameStripKind(nf) + ", list: " + string.Join(",", TargetFilter) + ")");
                                if (WalkUnknownShots < 6)
                                {
                                    WalkUnknownShots++;
                                    using (Bitmap full = GrabBitmap())
                                        SaveRegion(full, TargetNameRect, "walk_unknown_" + WalkUnknownShots + ".png", TargetNameRect.Width, TargetNameRect.Height, true);
                                }
                            }
                        }
                        if (who == null) skipped = true;
                    }
                    if (who == null)
                    {
                        if (seen) Console.WriteLine("  fightwalk: " + tabs + " TAB(s), none listed in bow range");
                        if (skipped) { Deselect(); PauseTabScan(10000); }     // foreign, grey or not on the list
                    }
                    else
                    {
                        pulls++;
                        Console.WriteLine("  fightwalk: " + who + " in bow range ahead: shooting it first");
                        string kr = Kill(40000);
                        if (kr == "playerdead" || kr == "notexpected") { result = kr == "playerdead" ? "dead" : kr; break; }
                        // Nothing fired (behind rocks): drop it, no TAB for 10 s; walking on changes the angle.
                        if (kr == "noshot") { Deselect(); PauseTabScan(10000); continue; }
                        if (kr == "gone" || kr == "dead")
                        {
                            Frame lf = Grab();
                            if (NextAttackerSelected || (InCombat(lf) && IsLive(Read(lf)))) { NextAttackerSelected = false; continue; }
                            if (!HuntNoLoot || MustLoot(who))
                            {
                                string how = Loot(key, true);
                                Console.WriteLine("  fightwalk: " + who + " killed, loot=" + (how == null ? "NOT CONFIRMED" : how));
                            }
                        }
                        else if (!InCombat(Grab())) Deselect();
                        continue;
                    }
                }
                string r;
                long legMs = (long)Math.Max(2000, maxMs + bonus - sw.ElapsedMilliseconds);
                bool piece = names != null && legMs > 6000;
                if (piece) legMs = 6000;
                GoToStopWhenHit = true;
                try { r = GoTo(tx, ty, tol, (int)legMs); }
                finally { GoToStopWhenHit = false; }
                if (r == "arrived") { result = "arrived"; break; }
                if (r == "attacked")
                {
                    fights++;
                    if (!FightBack(key)) { result = "dead"; break; }
                    continue;
                }
                result = r;
                if (piece && r == "timeout") continue;      // a 6 s piece, not a failure
                // "nopos" is not a failed try when the position becomes readable again within 5 s.
                if (r == "nopos")
                {
                    bool again = false;
                    for (int i = 0; i < 10 && !again; i++) { double rx, ry; if (ReadPos(out rx, out ry)) again = true; else Thread.Sleep(500); }
                    if (again) { Console.WriteLine("  fightwalk: position readable again, walking on"); continue; }
                }
                if (r == "notexpected" || r == "zonechange") break;
                if (++fails >= 2) break;        // one more try after a failed walk, then give up
            }
        }
        finally { FightKey = oldKey; }
        double px = -1, py = -1;
        ReadPos(out px, out py);
        if (result == "dead") Console.WriteLine("  fightwalk: the character is dead");
        Console.WriteLine("fightwalk result=" + result + " target=" + tx.ToString(Inv) + "," + ty.ToString(Inv) + " pos=" + px.ToString(Inv) + "," + py.ToString(Inv) +
                          " ms=" + sw.ElapsedMilliseconds + " fights=" + fights + " rests=" + rests + " pulls=" + pulls);
        return result;
    }

    static void Retreat(string why)
    {
        if (SafeRoute == null) return;
        // A retreat that ended with the creature still on the character is not walked again within 20 s
        // (2026-11-13: the safe route was walked back and forth with the creature following).
        if (RetreatInCombatTick != 0 && unchecked(Environment.TickCount - RetreatInCombatTick) < 20000)
        {
            Console.WriteLine("  retreat skipped (" + why + "): the last one ended in combat less than 20 s ago");
            return;
        }
        Console.WriteLine("  retreating to the safe spot (" + why + ")");
        foreach (double[] p in SafeRoute)
            if (!GoLeg(p[0], p[1], 0.25)) break;
        if (InCombat(Grab())) { RetreatInCombatTick = Environment.TickCount; if (RetreatInCombatTick == 0) RetreatInCombatTick = 1; }
    }
    static int RetreatInCombatTick;

    // Several hostile creatures near: the account owner's rule is "first go back to a safe area where the
    // character cannot be surrounded". The way it has just walked (Crumbs) is passable and was free of
    // creatures a moment ago, so it walks a few steps back along its own track, about 14 yards (far enough
    // that the nearest creature is no longer on top of it, near enough for the bow), then faces the way it
    // came so the creatures are in view again. True when it moved.
    static bool BackOffFromCrowd()
    {
        double x, y;
        if (!ReadPos(out x, out y)) return false;
        int near = 0;
        foreach (Bar b in FindHostilePlates(Grab()))
        {
            double gf, gr;
            GroundAt(b.Cx, b.Y1, PlateHeightYd, out gf, out gr);
            if (Math.Sqrt(gf * gf + gr * gr) < 15) near++;
        }
        List<double[]> snap = new List<double[]>(Crumbs);   // GoTo drops new crumbs while walking back
        int target = -1;
        for (int i = snap.Count - 1; i >= 0; i--)
            if (MapDist(x, y, snap[i][0], snap[i][1]) >= 0.35) { target = i; break; }
        if (target < 0)
        {
            // Track too short: turn away from the nearest creature in view and run, then turn back.
            Bar nb = NearestHostile(Grab(), 20, null);
            double turn = 180;
            if (nb != null) turn = NormDeg(Math.Atan2(nb.Gr, nb.Gf) * 180 / Math.PI + 180);
            TurnBy(turn);
            RunFor(2000);
            TurnBy(180);
            Console.WriteLine("  several hostile creatures near (" + near + " within 15 yd): turned away and ran");
            return true;
        }
        int reached = -1;
        bool attacked = false;
        for (int i = snap.Count - 1; i >= target; i--)
        {
            string r;
            GoToStopWhenHit = true;
            try { r = GoTo(snap[i][0], snap[i][1], 0.12, 12000); }
            finally { GoToStopWhenHit = false; }
            if (r == "arrived") { reached = i; continue; }
            if (r == "attacked") attacked = true;
            break;
        }
        // Forget the crumbs walked back over (no ping-pong over the same points next time), keep the one
        // it stands on.
        Crumbs = reached >= 0 ? snap.GetRange(0, reached + 1) : snap;
        if (reached < 0 && !attacked) return false;
        double nx, ny;
        if (!attacked && ReadPos(out nx, out ny))
        {
            FaceBearing(BearingDeg(nx, ny, x, y));
            Console.WriteLine("  several hostile creatures near (" + near + " within 15 yd): backed off " + MapDist(x, y, nx, ny).ToString("0.00", Inv) + " map units along the track");
        }
        else Console.WriteLine("  several hostile creatures near (" + near + " within 15 yd): backing off along the track" + (attacked ? ", attacked on the way" : ""));
        return true;
    }

    // ---- Death and the walk back
    // After a death the game shows a dark box at the top of the screen with a red button "release spirit"
    // (and "recap" beside it); as a ghost within about 40 yards of the body the box asks "resurrect now?"
    // with one red button "accept" in the middle. Both are recognised by their red buttons.
    // The coordinates are reference pixels (RefW x RefH). A frame within 1.5 % of that size is read at the same
    // relative place, with the same nearest-pixel mapping as NavRefFrame in WowHelperNav.cs. Before 2026-11-21 any
    // other size gave 0, which is why the release / accept boxes went unseen on the 2364 x 1330 client (hunter's
    // death of 2026-11-21).
    const double RedShareSizeTolPct = 1.5;
    static double RedShare(Frame f, int x0, int x1, int y0, int y1)
    {
        if (f == null || f.Px == null) return 0;
        bool exact = f.W == RefW && f.H == RefH;
        if (!exact && (Math.Abs(f.W - RefW) > RefW * RedShareSizeTolPct / 100.0
                       || Math.Abs(f.H - RefH) > RefH * RedShareSizeTolPct / 100.0)) return 0;
        int red = 0, all = 0;
        for (int y = y0; y <= y1; y += 2)
            for (int x = x0; x <= x1; x += 2)
            {
                int sx = exact ? x : Math.Min(f.W - 1, (int)((x + 0.5) * f.W / RefW));
                int sy = exact ? y : Math.Min(f.H - 1, (int)((y + 0.5) * f.H / RefH));
                int c = f.At(sx, sy), r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                all++;
                if (r >= 90 && g <= 45 && b <= 45) red++;
            }
        return (double)red / all;
    }
    static bool ReleaseDialogShown(Frame f) { return RedShare(f, 1035, 1100, 218, 244) >= 0.12; }
    // The game's "in combat" mark: the player's portrait frame turns red while the character is in combat.
    // Measured at the reference size: centre (585, 957), ring 30..52 px from the centre (5,688 pixels);
    // pixels with r >= 170, g <= 60, b <= 60 numbered 1,157 and 1,279 in combat and 0 out of combat
    // (5 screenshots). An arrow just fired does not count until it lands.
    // Used to fight one creature at a time: every two-bear fight of 2026-11-12 came from the helper itself
    // giving up on a bear it had hit ("nodamage") and shooting a second one while the first was coming.
    static int LastCombatTick = Environment.TickCount - 3600000;
    static bool InCombat(Frame f)
    {
        if (f.W != RefW || f.H != RefH) return false;
        int n = 0;
        for (int y = 957 - 52; y <= 957 + 52; y++)
            for (int x = 585 - 52; x <= 585 + 52; x++)
            {
                int dx = x - 585, dy = y - 957, d2 = dx * dx + dy * dy;
                if (d2 < 900 || d2 > 2704) continue;
                int c = f.At(x, y), r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                if (r >= 170 && g <= 60 && b <= 60) n++;
            }
        if (n < 300) return false;
        LastCombatTick = Environment.TickCount;
        return true;
    }
    // The glow may pulse: where one dim frame must not count as peace, ask whether combat was seen lately.
    static bool CombatRecently(int ms) { return unchecked(Environment.TickCount - LastCombatTick) < ms; }
    static bool AcceptDialogShown(Frame f) { return RedShare(f, 1120, 1250, 218, 244) >= 0.15 && RedShare(f, 1035, 1100, 218, 244) < 0.05; }

    // Way of the ghost from the graveyard to the edge of the hunting area (step "ghost:..."), and where
    // the character was when it was last seen alive.
    static double[][] GhostRoute = null;
    static double LastPosX = -1, LastPosY = -1;
    // Corpse run with a safe route: the ghost accepts the resurrection this many yards from the body on the
    // line toward the first safe-route point (inside the game's offer range of about 35-40 yd, away from
    // the creatures the ghost came through).
    const double ReviveOffsetYd = 28;
    // Corpse run: limits of the short legs toward the body while no resurrection is offered.
    const int CorpseMaxLegs = 40, CorpseLegsMaxMs = 120000;
    // The character's recent track (map positions, oldest first). The way it has just walked is passable
    // and was free of creatures a moment ago: BackOffFromCrowd walks back along it. Not recorded in combat
    // (a fight drags the character about) or as a ghost.
    static List<double[]> Crumbs = new List<double[]>();
    static void DropCrumb(double x, double y)
    {
        if (Crumbs.Count > 0)
        {
            double[] last = Crumbs[Crumbs.Count - 1];
            if (MapDist(x, y, last[0], last[1]) < 0.15) return;
        }
        Crumbs.Add(new double[] { x, y });
        while (Crumbs.Count > 60) Crumbs.RemoveAt(0);
    }

    // Release the spirit, run the ghost back along GhostRoute, go toward the body until the game offers to
    // resurrect, accept, walk out to the safe spot and wait for health to come back.
    // True when the character is alive again.
    static bool CorpseRun()
    {
        if (GhostRoute == null) return false;
        Frame f = Grab();
        if (!ReleaseDialogShown(f)) { Console.WriteLine("  corpse run: no 'release spirit' box on screen, nothing done"); return false; }
        double bx = LastPosX, by = LastPosY;
        Click(0.465, 0.172, false);
        double x = 0, y = 0; bool atGrave = false;
        for (int i = 0; i < 25 && !atGrave; i++)
        {
            Thread.Sleep(1000);
            f = Grab();
            atGrave = !ReleaseDialogShown(f) && ReadPos(f, out x, out y);
        }
        if (!atGrave) { Console.WriteLine("  corpse run: the graveyard did not come up"); return false; }
        Thread.Sleep(1500);
        Console.WriteLine("  corpse run: released, ghost at " + x.ToString(Inv) + "," + y.ToString(Inv) + ", body near " + bx.ToString(Inv) + "," + by.ToString(Inv));
        // Start at the route point nearest to the ghost and follow the route from there (one long route can
        // then cover more than one possible graveyard).
        int k0 = 0;
        for (int k = 1; k < GhostRoute.Length; k++)
            if (MapDist(x, y, GhostRoute[k][0], GhostRoute[k][1]) < MapDist(x, y, GhostRoute[k0][0], GhostRoute[k0][1])) k0 = k;
        if (k0 > 0) Console.WriteLine("  corpse run: starting the ghost route at point " + (k0 + 1) + " of " + GhostRoute.Length + " (the nearest)");
        for (int k = k0; k < GhostRoute.Length; k++)
        {
            double[] p = GhostRoute[k];
            if (GoTo(p[0], p[1], 0.22, 60000) == "arrived") continue;
            Hold("S", 700);
            if (GoTo(p[0], p[1], 0.22, 60000) != "arrived") { Console.WriteLine("  corpse run: could not follow the ghost route"); return false; }
        }
        bool offer = false;
        // With a safe route: revive on the safe side of the body. The ghost came through the creatures and
        // the offer appears as soon as it is within about 35-40 yd, i.e. with the creatures between the
        // character and the way out; twice on 2026-11-13 it died again within 30 s of such a revival. A
        // ghost is not attacked, so it walks past the body to a point toward the first safe-route point and
        // only accepts there.
        if (SafeRoute != null && SafeRoute.Length > 0 && bx > 0)
        {
            double sx = SafeRoute[0][0], sy = SafeRoute[0][1];
            // MapDist is in y map units; yards per y unit = 39 * FollowUnit (step "mapyards", see FollowUnit).
            double ydPerUnit = 39.0 * FollowUnit;
            double dSafeYd = MapDist(bx, by, sx, sy) * ydPerUnit;
            double rx = sx, ry = sy;
            if (dSafeYd > ReviveOffsetYd)
            {
                double t = ReviveOffsetYd / dSafeYd;
                rx = bx + (sx - bx) * t; ry = by + (sy - by) * t;
            }
            double rYd = MapDist(bx, by, rx, ry) * ydPerUnit;
            string gr = GoTo(rx, ry, 0.1, 40000);
            if (gr != "arrived") { Hold("S", 700); gr = GoTo(rx, ry, 0.1, 40000); }
            if (gr != "arrived")
            {
                double fx, fy;
                string at = ReadPos(out fx, out fy) ? fx.ToString("0.0", Inv) + "," + fy.ToString("0.0", Inv) : "unknown";
                Console.WriteLine("  corpse run: could not reach the revive point (" + gr + "), ghost at " + at + ", going on toward the body");
            }
            for (int w = 0; w < 5 && !offer; w++)
            {
                offer = AcceptDialogShown(Grab());
                if (!offer) Thread.Sleep(400);
            }
            Console.WriteLine("  corpse run: revive point " + rx.ToString("0.0", Inv) + "," + ry.ToString("0.0", Inv) + " (" + rYd.ToString("0", Inv) +
                              " yd from the body, toward the safe route)" + (gr == "arrived" ? "" : " not reached") + ", offer " + (offer ? "shown there" : "not shown"));
        }
        // Toward the body in short legs, until the game offers the resurrection or the ghost stands on the
        // body (2026-11-13: the old cap of 8 legs gave up 46 yd short of the body).
        if (!offer) offer = AcceptDialogShown(Grab());
        Stopwatch legSw = Stopwatch.StartNew();
        for (int i = 0; i < CorpseMaxLegs && legSw.ElapsedMilliseconds < CorpseLegsMaxMs && !offer && bx > 0; i++)
        {
            if (!ReadPos(out x, out y)) break;
            double dx = bx - x, dy = by - y, d = MapDist(x, y, bx, by);
            if (d < 0.12) break;
            double step = Math.Min(1.0, 0.3 / d);
            GoTo(x + dx * step, y + dy * step, 0.1, 12000);
            Thread.Sleep(400);
            offer = AcceptDialogShown(Grab());
        }
        if (!offer) { Thread.Sleep(1500); offer = AcceptDialogShown(Grab()); }
        if (!offer) { Console.WriteLine("  corpse run: the game did not offer to resurrect"); Shot("corpse_run_no_offer.jpg", 0, 0, 1, 1, MaxW); return false; }
        Click(0.5, 0.172, false);
        Thread.Sleep(2500);
        St s = Read(Grab());
        if (s.Php == 0) { Thread.Sleep(2000); s = Read(Grab()); }
        Console.WriteLine("  corpse run: " + (s.Php > 0 ? "alive again, health " + s.Php : "NOT alive after accepting"));
        if (s.Php == 0) return false;
        Retreat("just resurrected");
        Rest(95, 90000);
        return true;
    }

    // An action button glows red while its attack is switched on (button 1 = melee auto attack, button 3 = auto shot).
    static bool ButtonGlow(Frame f, int x0)
    {
        if (f.W != RefW || f.H != RefH) return false;
        long r = 0, g = 0; int cnt = 0;
        for (int y = 1288; y < 1318; y += 2)
            for (int x = x0; x < x0 + 38; x += 2)
            {
                int c = f.At(x, y);
                r += (c >> 16) & 255; g += (c >> 8) & 255; cnt++;
            }
        return r / cnt >= 95 && r / cnt >= g / cnt + 35;
    }
    static bool AutoAttackOn(Frame f) { return ButtonGlow(f, 432); }
    static bool AutoShotOn(Frame f) { return ButtonGlow(f, 545); }

    // ---- Hostile creatures in view: their red health bars
    // Creatures that attack on sight have a red bar on their nameplate (neutral ones a yellow bar). The
    // plates shrink with distance: about 150 px wide next to the character, 16 px wide and one or two
    // rows high 30 yards off. A background left click on the plate selects that creature, which TAB
    // cannot be made to do (TAB takes the nearest enemy, and that was usually a neutral fox).
    sealed class Bar { public double Dist, Gf, Gr; public int X0, X1, Y0, Y1; public int W { get { return X1 - X0 + 1; } } public int Cx { get { return (X0 + X1) / 2; } } public int Cy { get { return (Y0 + Y1) / 2; } } }

    static bool IsBarRed(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        if (r >= 150 && g <= 48 && b <= 48) return true;     // red; the colour test per bar is in FindHostilePlates
        // Dark red: a far plate in daylight (a level-5 creature at about 27 yd: its bar ran from (66, 8, 7) to
        // (134, 21, 22), mean (93..98, 9..11, 8..11), 7 rows) and the dark far plates in the cave.
        return r >= 60 && g <= 24 && b <= 24 && r >= 4 * Math.Max(1, Math.Max(g, b));
    }

    static List<Bar> FindHostilePlates(Frame f)
    {
        List<Bar> bars = new List<Bar>();
        if (f.W != RefW || f.H != RefH) return bars;
        bool redText = ErrorTextShown(f);
        for (int y = 40; y < 895; y++)
        {
            int row = y * f.W, start = -1;
            int xMax = y >= 430 ? 2020 : 2075;      // quest tracker below the minimap, minimap above
            for (int x = 60; x <= xMax; x++)
            {
                bool red = x < xMax && IsBarRed(f.Px[row + x] & 0xFFFFFF);
                if (red) { if (start < 0) start = x; continue; }
                if (start < 0) continue;
                int len = x - start, x0 = start;
                start = -1;
                if (len < 12 || len > 230) continue;
                Bar hit = null;
                foreach (Bar b in bars)
                    if (y - b.Y1 <= 1 && x0 <= b.X1 + 4 && x0 + len - 1 >= b.X0 - 4) { hit = b; break; }
                if (hit != null) { hit.Y1 = y; if (x0 < hit.X0) hit.X0 = x0; if (x0 + len - 1 > hit.X1) hit.X1 = x0 + len - 1; }
                else { Bar b = new Bar(); b.X0 = x0; b.X1 = x0 + len - 1; b.Y0 = y; b.Y1 = y; bars.Add(b); }
            }
        }
        // One plate split in two (a creature's bright wing drawn across its bar): join bars on the same rows
        // with a gap of at most 12 px.
        for (int i = 0; i < bars.Count; i++)
            for (int j = bars.Count - 1; j > i; j--)
            {
                Bar a = bars[i], c = bars[j];
                bool rows = a.Y0 <= c.Y1 && c.Y0 <= a.Y1;
                int gap = Math.Max(a.X0, c.X0) - Math.Min(a.X1, c.X1);
                if (rows && gap <= 12)
                {
                    a.X0 = Math.Min(a.X0, c.X0); a.X1 = Math.Max(a.X1, c.X1); a.Y0 = Math.Min(a.Y0, c.Y0); a.Y1 = Math.Max(a.Y1, c.Y1);
                    bars.RemoveAt(j);
                }
            }
        List<Bar> good = new List<Bar>();
        foreach (Bar b in bars)
        {
            int h = b.Y1 - b.Y0 + 1;
            if (h > 16 || h > b.W / 2 + 2) continue;
            // red message text is on screen: nothing in its area is trusted
            if (redText && b.Cx >= ErrLinesRect.Left - 20 && b.Cx <= ErrLinesRect.Right + 20 && b.Cy >= ErrLinesRect.Top - 10 && b.Cy <= ErrLinesRect.Bottom + 10) continue;
            // Red-bodied bees (alive or dead) were counted as plate bars ("22 within 15 yd") and set off the
            // back-off rule again and again. Mean colour of the red pixels (IsBarRed), measured:
            //   kind                                       rows    R         G       B
            //   mid/near plate bars, selected or not       3+      159..194  0       0
            //   far plate bars, dusk over dark ground      1-2     217..229  3..9    3..5
            //   far plate bars, daylight over grass        1-2     212..216  14..19  12..15
            //   red bee bodies and corpses (NOT plates)    1-14    179..195  20..57  26..56
            // So the test is on colour only, by height. (Shape tests failed: mid-range plates have a slanted
            // left end, 9-10 px between rows, and the row under a plate was dark over 100% on one picture and
            // 3% on another.)
            if (!PlateBarColour(f, b)) continue;
            good.Add(b);
        }
        good.Sort(delegate(Bar a, Bar b) { return b.W.CompareTo(a.W); });      // widest = nearest first
        return good;
    }

    // Colour test for a candidate plate bar, on the mean colour of its red pixels, by height (numbers in
    // FindHostilePlates): 3 or more rows: G and B at most 8; 1-2 rows: R at least 205, G at most 22, B at
    // most 20.
    static bool PlateBarColour(Frame f, Bar b)
    {
        long sr = 0, sg = 0, sb = 0; int n = 0;
        for (int y = b.Y0; y <= b.Y1; y++)
            for (int x = b.X0; x <= b.X1; x++)
            {
                int c = f.Px[y * f.W + x] & 0xFFFFFF;
                if (!IsBarRed(c)) continue;
                sr += (c >> 16) & 255; sg += (c >> 8) & 255; sb += c & 255; n++;
            }
        if (n == 0) return false;
        double mr = (double)sr / n, mg = (double)sg / n, mb = (double)sb / n;
        // (A dark bar, mean red under 150: green and blue up to 14 and red at least 5 times either; the red
        // bee bodies have green 20..57, so they stay out.)
        if (b.Y1 - b.Y0 + 1 >= 3) return mr >= 150 ? mg <= 8 && mb <= 8 : mg <= 14 && mb <= 14 && mr >= 5 * Math.Max(1, Math.Max(mg, mb));
        return mr >= 205 && mg <= 22 && mb <= 20;
    }

    // The hostile creature nearest to the character among those in view, within maxYd, leaving out the
    // one whose plate is selected (pass null to leave none out). Null when there is none.
    static Bar NearestHostile(Frame f, double maxYd, Plate selected)
    {
        Bar best = null;
        foreach (Bar b in FindHostilePlates(f))
        {
            if (selected != null && b.Cx >= selected.X0 - 12 && b.Cx <= selected.X1 + 12 && b.Cy >= selected.Y0 - 32 && b.Cy <= selected.Y1 + 10) continue;
            double gf, gr;
            GroundAt(b.Cx, b.Y1, PlateHeightYd, out gf, out gr);
            b.Gf = gf; b.Gr = gr; b.Dist = Math.Sqrt(gf * gf + gr * gr);
            if (b.Dist <= maxYd && (best == null || b.Dist < best.Dist)) best = b;
        }
        return best;
    }

    // Click a plate and make sure the selection really went there (the selected plate, the one with the
    // yellow outline, has to appear where the click was).
    static bool ClickPlate(Bar b)
    {
        for (int attempt = 0; attempt < 2; attempt++)
        {
            // (The body sits below the plate: 1.9 x the width the bright part of an unselected bar used to
            // have, about 35 px; since dark red counts too the bar is found at its full width.)
            Click(b.Cx / (double)RefW, (attempt == 0 ? b.Cy : b.Cy + 1.9 * Math.Min(b.W, 40)) / RefH, false);
            // Poll every 60 ms up to the old limit (4 x 110 ms) instead of fixed 110 ms steps.
            for (int w = 0; w < 7; w++)
            {
                Thread.Sleep(60);
                Frame pf = Grab(); St s = Read(pf);
                if (!(s.Target && s.Thp > 0 && !s.Friendly)) continue;
                Plate sp = SelectedPlate(pf);
                if (sp != null && Math.Abs(sp.Cx - b.Cx) <= 110 && Math.Abs(sp.Y1 - b.Cy) <= 70) return true;
            }
        }
        return false;
    }

    // Something is hitting the character while it is walking somewhere or resting: kill it, and whatever
    // else joins in, before doing anything else. (All four deaths of 2026-11-12 and every close call had
    // one thing in common: the character was being hit and the helper was busy with something other than
    // the creature doing the hitting. The bears themselves are weak: a normal fight leaves 88% health.)
    // True when nothing is attacking any more; false when the character is dead.
    static bool IsLive(St s) { return s.Target && s.Thp > 0 && !s.Friendly; }   // a living attackable target

    // A creature standing on top of the character cannot be clicked: its plate sits over the character and
    // neither the plate nor the body click selects it (logged as "could NOT select ... 2.2 yd away"). TAB
    // then; accepted when a living attackable target is selected whose plate is out of view or within 9 yd.
    static bool TabToNear()
    {
        Tap("TAB"); Thread.Sleep(350);
        Frame f = Grab();
        if (!IsLive(Read(f))) return false;
        Plate sp = SelectedPlate(f);
        if (sp == null) return true;
        double d, b;
        PlateGround(f, sp, out d, out b);
        return d <= 9;
    }
    static string FightKey = null;      // interact key while a hunt is running: walking then fights back
    static int FightBacks;

    // Diagnostic only: which creature started a fight. Runs the name match against ALL name templates once
    // and logs "  attacker: name=<name|none> diff=<n> strip=<kind>"; when no template is accepted the name
    // strip is kept as attacker_N.png (at most 10 per run) and the whole frame as attacker_full_N.png (at
    // most 3 per run). (2026-11-14: "claw" was on the target list for three hours and never logged as a
    // kill, while many fights began with a creature attacking first.)
    static int AttackerStrips, AttackerFulls;
    static void LogAttacker(Frame f)
    {
        try
        {
            St s = Read(f);
            if (!IsLive(s)) return;
            List<Tpl> all = LoadNameTpls();
            int bd; string who = MatchName(f, all, out bd);
            string kind = NameStripKind(f);
            string closest = null; int cd = 255;
            if (who == null) foreach (Tpl t in all) { int d = TplDiff(f, t); if (d < cd) { cd = d; closest = t.Name; } }
            Console.WriteLine("  attacker: name=" + (who ?? "none") + " diff=" + bd + " strip=" + kind + (who == null && closest != null ? " closest=" + closest : ""));
            if (who != null || (AttackerStrips >= 10 && AttackerFulls >= 3)) return;
            using (Bitmap full = FrameBitmap(f))
            {
                if (AttackerStrips < 10) { AttackerStrips++; SaveRegion(full, TargetNameRect, "attacker_" + AttackerStrips + ".png", TargetNameRect.Width, TargetNameRect.Height, true); }
                if (AttackerFulls < 3) { AttackerFulls++; full.Save(PathOf("attacker_full_" + AttackerFulls + ".png"), ImageFormat.Png); }
            }
        }
        catch (Exception e) { Console.WriteLine("  attacker: not logged (" + e.Message + ")"); }
    }
    static bool FightBack(string interactKey)
    {
        // The game's "in combat" mark decides when it is over: health that stopped falling for a moment
        // or no plate in view proved nothing (a bear that was shot may still be on its way).
        for (int round = 0; round < 6; round++)
        {
            // 1. Wait for the fight to be over (three polls out of combat in a row) or to show itself.
            int calm = 0, hp0 = -1; bool act = false, lastFight = true;
            Stopwatch ws = Stopwatch.StartNew();
            while (ws.ElapsedMilliseconds < 6000)
            {
                Frame f = Grab(); St s = Read(f);
                if (s.Php == 0) return false;
                if (hp0 < 0) hp0 = s.Php;
                lastFight = InCombat(f);
                if (!lastFight) { if (++calm >= 3) return true; } else calm = 0;
                if (s.Php <= hp0 - 2 || (s.Target && s.Thp > 0 && !s.Friendly) || NearestHostile(f, 9, null) != null) { act = true; break; }
                Thread.Sleep(400);
            }
            if (!act && !lastFight) return true;
            // 2. Choose the creature: the one selected (unless it stands off while another is right here),
            // the nearest one in view, the last one shot, then a look round.
            bool live = false;
            {
                Frame f = Grab(); St s = Read(f);
                if (s.Target && s.Thp > 0 && !s.Friendly)
                {
                    live = true;
                    Plate sel = SelectedPlate(f);
                    if (sel != null)
                    {
                        double sd, sb;
                        PlateGround(f, sel, out sd, out sb);
                        Bar near = sd > 9 ? NearestHostile(f, 9, sel) : null;
                        if (near != null) live = ClickPlate(near) || IsLive(Read(Grab()));
                    }
                }
            }
            if (!live) { Bar nb = NearestHostile(Grab(), 14, null); if (nb != null) { live = ClickPlate(nb); if (!live && nb.Dist < 6) live = TabToNear(); } }
            // A caster hitting from 10-25 yd: the nearest plate within 30 yd that the bow reaches, or TAB.
            if (!live) { double re; if (FindRangedAttacker(Grab(), null, 3, out re) > 0) live = IsLive(Read(Grab())); }
            if (!live) { Tap(KeyLastHostile); Thread.Sleep(300); live = IsLive(Read(Grab())); }
            for (int i = 0; i < 3 && !live; i++)
            {
                Hold("RIGHT", 480);
                Bar nb = NearestHostile(Grab(), 14, null);
                if (nb != null) live = ClickPlate(nb);
                if (!live) { Tap("TAB"); Thread.Sleep(350); live = IsLive(Read(Grab())); }
            }
            if (!live) { Thread.Sleep(600); continue; }
            // 3. Fight it.
            FightBacks++;
            LogAttacker(Grab());
            string r = Kill(45000);
            if (r == "playerdead" || r == "notexpected") return false;
            if (r == "nobar") return true;      // action bar on an empty page: the caller's next pass handles it
            if (r == "noshot") { Deselect(); PauseTabScan(10000); Console.WriteLine("  fought back: noshot"); continue; }
            if (r == "retreat" && SafeRoute != null && !RetreatRunning)
            {
                Console.WriteLine("  fought back: retreat (nothing lands, health low)");
                RetreatRunning = true;
                try { Retreat("nothing lands"); } finally { RetreatRunning = false; }
                continue;
            }
            if (r == "gone" || r == "dead") FightBackKills++;
            // fullbag:skip with the bag full: no loot here either.
            if ((r == "gone" || r == "dead") && interactKey != null && HuntNoLoot)
            {
                Console.WriteLine("  fought back: " + r + ", bag full: not looted");
                continue;
            }
            // The next attacker is already selected and fighting: fight it first, loot later.
            if ((r == "gone" || r == "dead") && interactKey != null)
            {
                Frame nf = Grab();
                if (NextAttackerSelected || (InCombat(nf) && IsLive(Read(nf))))
                {
                    NextAttackerSelected = false;
                    Console.WriteLine("  fought back: " + r + ", the next attacker is on the character: fighting it first, corpse left");
                    continue;
                }
            }
            if ((r == "gone" || r == "dead") && interactKey != null)
            {
                string how = Loot(interactKey, true);
                Console.WriteLine("  fought back: " + r + ", loot=" + (how == null ? "NOT CONFIRMED" : how));
            }
            else Console.WriteLine("  fought back: " + r);
            // Given up and out of combat: clear the target so auto shot does not hit the next one selected.
            if (r != "gone" && r != "dead" && !InCombat(Grab())) Deselect();
            // Out of combat with health under 35%: leave along the safe route once, then let the caller rest.
            {
                Frame lf = Grab();
                if (!InCombat(lf) && Read(lf).Php > 0 && Read(lf).Php < 35 && SafeRoute != null && !RetreatRunning)
                {
                    RetreatRunning = true;
                    try { Retreat("low health after a fight"); } finally { RetreatRunning = false; }
                    return Read(Grab()).Php > 0;
                }
            }
        }
        return Read(Grab()).Php > 0;
    }

    // Select a hostile creature by clicking its plate: the nearest one in view; if none is in view, look
    // round in quarter turns. True when a living, attackable creature is selected.
    static int PickClicks, PickHits, PickLog, PickShots, BowShots, QuietShots, TraceFiles;
    static int BackOffRun;      // back-offs from a crowd since the last kill (Hunt resets it)
    // Time accounting between fights (Hunt's "fight N start" line): looks of PickHostile, TAB presses,
    // ms walked in GoTo, ms in Rest/EatToRecover.
    static int PickLooks, TabPresses; static long WalkMsTotal, RestMsTotal;
    // Plates that were clicked and read "bow OUT of range" (x, y, tick): not clicked again for 6 s
    // (22 such clicks for 9 kills in one run). Cleared when the character turns for another look or walks.
    // Entries: x, y, tick, how long it holds (ms), sticky (1 = a "noshot" target: kept 25 s and not
    // cleared by the side looks; walking clears everything).
    static readonly List<int[]> FarClicked = new List<int[]>();
    static void ClearFarClicked(bool keepSticky) { if (keepSticky) FarClicked.RemoveAll(delegate(int[] m) { return m[4] == 0; }); else FarClicked.Clear(); }
    static bool NearFarClicked(int x, int y, bool stickyOnly)
    {
        foreach (int[] m in FarClicked)
            if ((!stickyOnly || m[4] == 1) && unchecked(Environment.TickCount - m[2]) < m[3] && Math.Abs(m[0] - x) <= 40 && Math.Abs(m[1] - y) <= 40) return true;
        return false;
    }
    // Post mode TAB scan: the last pick came from it; and no scan until this tick after its target was
    // skipped by name.
    static bool LastPickByTab; static int TabScanBanTick;
    // No TAB scan for a while: after its target was dropped by name (foreign, grey or not on the list) or a
    // fight on it ended "noshot" (no line of sight), so the same creature is not selected again at once.
    static void PauseTabScan(int ms) { TabScanBanTick = Environment.TickCount + ms; if (TabScanBanTick == 0) TabScanBanTick = 1; }
    // True when the last PickHostile() returned false because it backed off from a crowd (not because
    // nothing was in view): Hunt then picks again from the new place instead of roaming, which once
    // walked the character straight back to the patrol point among the creatures it had just left.
    static bool JustBackedOff;
    // Time spent choosing (Hunt's "fight N start ... pick_ms="), and post mode's run of empty picks (every
    // second empty pass looks ahead and TABs only: turning left and right is most of the cost when the cave
    // is momentarily empty).
    static long PickMsTotal; static int PostEmpty;
    static bool PickHostile()
    {
        Stopwatch pw = Stopwatch.StartNew();
        bool got = PickHostileCore();
        PickMsTotal += pw.ElapsedMilliseconds;
        if (PostSet) PostEmpty = got ? 0 : PostEmpty + 1;
        return got;
    }
    // Clear a selection that PickHostile itself has just made and confirmed alive (so ESC cannot open the
    // game menu, unless the creature died meanwhile: then the menu is closed again). Much quicker than
    // Deselect (whose two looks 600 ms apart and 700 ms wait cost 1.4 s per far candidate).
    static void QuickDeselect()
    {
        Tap("ESC"); Thread.Sleep(150);
        if (GameMenuShown(Grab())) { Click(0.5, 0.668, false); Thread.Sleep(500); Console.WriteLine("  deselect: the game menu had opened; closed it"); }
    }
    static bool PickHostileCore()
    {
        JustBackedOff = false;
        CreepTarget = false;
        TooCloseTarget = false; ArmLengthTarget = false; LastPickByTab = false;
        // In combat nothing new is pulled: callers deal with whatever is fighting (FightBack).
        if (InCombat(Grab())) return false;
        int farSkipped = 0, tabScans = 0;
        bool quickPost = PostSet && PostEmpty % 2 == 1;     // ahead + TAB only on every second empty pass
        bool leftSelected = false;      // an out-of-range candidate of ours is still selected
        for (int q = 0; q < 4; q++)
        {
            PickLooks++;
            // Post mode: a side look starts with a TAB scan right after its turn (TAB takes the nearest
            // enemy in the front arc, so after a turn it can find a different one). At most 3 per call.
            if (PostSet && q > 0 && tabScans < 3)
            {
                tabScans++; leftSelected = false;
                if (TabScan()) return true;
            }
            Bar creepB = null;      // "creep": the nearest candidate of this look the bow cannot reach yet
            Frame f = Grab();
            St s0 = Read(f);
            if (s0.Target && s0.Thp > 0 && !s0.Friendly) return true;
            List<Bar> bars = FindHostilePlates(f);
            // Order: a creature right next to the character first (a wide plate: it is attacking or about
            // to). Otherwise the FARTHEST one that the bow can still reach: pulled from far away it takes two
            // or three arrows on its way in instead of one, so the melee part of the fight is shorter and
            // costs less health. A far one that turns out to be out of bow range is kept only if nothing
            // better is in view (Kill then walks toward it).
            // (Near and far are told apart by where the plate is in the picture, turned into a place on the
            // ground. The plate's width does not tell: unselected plates are about 35 px wide from 5 to 25
            // yards and only shrink beyond that.)
            // Two bears at once cost more health than one fight leaves (the character died that way on
            // 2026-11-12: one pulled from 31 yards, a second one joined from behind). So:
            //   - a hostile creature within 15 yards is always dealt with first, nearest first: shooting
            //     at a far one while another stands that close brings both;
            //   - two or more within 15 yards: first back off along the character's own track (the account
            //     owner's rule: go back to a safe area where it cannot be surrounded), at most three times
            //     between kills; after that, fight the nearest as before;
            //   - among far ones, those with no other hostile creature within 12 yards of them come first
            //     (farthest first); the crowded ones are tried last, NEAREST first (the edge of the group
            //     that faces the character), under the same bow-range rule.
            List<Bar> order = new List<Bar>(), nearB = new List<Bar>(), farB = new List<Bar>(), crowdB = new List<Bar>();
            foreach (Bar b in bars)
            {
                double gf, gr;
                GroundAt(b.Cx, b.Y1, PlateHeightYd, out gf, out gr);
                b.Gf = gf; b.Gr = gr;
                b.Dist = Math.Sqrt(gf * gf + gr * gr);
            }
            int crowded = 0;
            foreach (Bar b in bars)
            {
                if (b.W < 13) continue;
                if (b.Dist < 15) { nearB.Add(b); continue; }
                bool alone = true;
                foreach (Bar o in bars)
                    if (o != b && Math.Sqrt((o.Gf - b.Gf) * (o.Gf - b.Gf) + (o.Gr - b.Gr) * (o.Gr - b.Gr)) < 12) { alone = false; break; }
                if (alone) farB.Add(b); else { crowded++; crowdB.Add(b); }
            }
            // Several near: back off first (before any click). True = it moved: pick afresh from there.
            if (nearB.Count >= 2 && BackOffRun < 3)
            {
                BackOffRun++;
                if (BackOffFromCrowd()) { JustBackedOff = true; return false; }
            }
            if (crowded > 0 && PickLog < 60) Console.WriteLine("  pick: " + crowded + " far creature(s) with another one close to them: tried last");
            nearB.Sort(delegate(Bar a, Bar b) { return a.Dist.CompareTo(b.Dist); });
            farB.Sort(delegate(Bar a, Bar b) { return b.Dist.CompareTo(a.Dist); });
            crowdB.Sort(delegate(Bar a, Bar b) { return a.Dist.CompareTo(b.Dist); });
            order.AddRange(nearB);
            if (nearB.Count == 0) { order.AddRange(farB); order.AddRange(crowdB); }
            bool scannedHere = false;
            for (int i = 0; i < order.Count && i < 6; i++)
            {
                Bar b = order[i];
                // Post mode, look 1: TAB first, before clicking any far plate (choosing cost more time than
                // fighting: 2.4 s per look, 5.6 looks per fight). Near ones (within 15 yd) still come first.
                if (PostSet && q == 0 && !scannedHere && i >= nearB.Count && tabScans < 3)
                {
                    scannedHere = true; tabScans++; leftSelected = false;
                    if (TabScan()) return true;
                }
                // Clicked moments ago and out of bow range: not again for 6 s.
                bool recent = false;
                if (NearFarClicked(b.Cx, b.Cy, false)) recent = true;
                if (recent) { farSkipped++; continue; }
                // ClickPlate tries the plate, then the body, and is true only when the selected plate shows
                // up where the click went (so a selection left over from an earlier candidate cannot count).
                PickClicks++;
                bool got = ClickPlate(b);
                int bow = -1;
                if (got) { Frame pf = Grab(); bow = BowRange(pf); }
                // With "noapproach" a creature is taken only when the bow reaches it (or its mark cannot be
                // read), whatever the flat-ground distance says: walking toward a far creature leads into the
                // middle of the field, where others join in (2026-11-12), and a creature up a slope read as
                // "near" although the bow could not reach it; it was picked, given up and picked again 33
                // times in four minutes. One truly on top of the character attacks by itself (combat is
                // handled elsewhere). Without "noapproach" near ones are always taken, as before.
                bool accept = got && (NoApproach ? bow != 0 : true);
                if (PickLog < 60) { PickLog++; Console.WriteLine("  pick: bar x=" + b.X0 + ".." + b.X1 + " y=" + b.Y0 + ".." + b.Y1 + " w=" + b.W + " ~" + b.Dist.ToString("0", Inv) + "yd -> " + (got ? "selected, bow " + (bow == 1 ? "in range" : bow == 0 ? "OUT of range" : "?") + (accept ? "" : ", bow cannot reach it: not taken") : "nothing")); }
                if (!got) { if (PickShots < 4) { PickShots++; Shot("pick_miss_" + PickShots + "_x" + b.Cx + "_y" + b.Cy + ".jpg", 0, 0, 1, 1, MaxW); } continue; }
                if (bow == 0 && b.Dist >= 10 && b.Dist <= 30 && BowShots < 6)
                {
                    BowShots++;
                    using (Bitmap full = GrabBitmap())
                    {
                        SaveRegion(full, new Rectangle(535, 1268, 75, 62), "bow_out_" + BowShots + "_button.png", 75 * 8, 62 * 8, true);
                    }
                    Shot("bow_out_" + BowShots + "_d" + (int)b.Dist + ".jpg", 0, 0, 1, 1, MaxW);
                }
                if (!accept)
                {
                    // Out of range and NEAR (estimate under 14 yd, which is good near the character): it is
                    // inside the bow's 8 yd, too close, not too far. A creep toward one at ~11 yd walked into
                    // it. With "standoff" take it at once and back away first (FightSimple); never creep.
                    if (bow == 0 && b.Dist < 14)
                    {
                        if (StandOffYd > 0 && !InCombat(Grab()))
                        {
                            PickHits++;
                            // Under 6 yd it is at arm's length: no walking backwards (3 s lost backing into
                            // two more creatures, 2026-11-13); melee at once.
                            if (b.Dist < 6) { ArmLengthTarget = true; Console.WriteLine("  pick: the one at ~" + b.Dist.ToString("0", Inv) + " yd is at arm's length: melee at once"); }
                            else { TooCloseTarget = true; Console.WriteLine("  pick: the one at ~" + b.Dist.ToString("0", Inv) + " yd is too close for the bow: backing away first"); }
                            return true;
                        }
                        leftSelected = true; continue;
                    }
                    if (bow == 0 && CreepMs > 0 && !CreepBanned() && b.Dist <= CreepMaxEstYd && (creepB == null || b.Dist < creepB.Dist)) creepB = b;
                    if (bow == 0) FarClicked.Add(new int[] { b.Cx, b.Cy, Environment.TickCount, 6000, 0 });
                    // (No Deselect per candidate: the next click replaces the selection, and ClickPlate checks
                    // that the selected plate is where it clicked. One quick clear at the end of the look.)
                    leftSelected = true; continue;
                }
                PickHits++;
                return true;
            }
            if (PostSet && q == 0 && !scannedHere && tabScans < 3)
            {
                scannedHere = true; tabScans++; leftSelected = false;
                if (TabScan()) return true;
            }
            // "creep": nothing the bow reaches in this look, but one that may be crept toward.
            if (creepB != null && ClickPlate(creepB))
            {
                CreepTarget = true; PickHits++;
                Console.WriteLine("  pick: creeping toward the one at ~" + creepB.Dist.ToString("0", Inv) + " yd until the bow reaches");
                return true;
            }
            if (farSkipped > 0 && PickLog < 60) { PickLog++; Console.WriteLine("  pick: " + farSkipped + " far plate(s) skipped, clicked moments ago"); }
            farSkipped = 0;
            // Nothing taken in this look: clear our out-of-range selection before the next look (its first
            // check would otherwise take it as a target).
            if (leftSelected) { QuickDeselect(); leftSelected = false; }
            // Post mode: look ahead, 50 degrees right, 50 degrees left, then face the post heading again.
            // No full circle.
            if (PostSet)
            {
                if (quickPost) return false;     // every second empty pass: ahead + TAB only, no side looks
                if (q == 0) { ClearFarClicked(true); TurnBy(50); Thread.Sleep(80); }
                else if (q == 1) { ClearFarClicked(true); TurnBy(-100); Thread.Sleep(80); }
                else { ClearFarClicked(true); FaceBearing(PostHeading); return false; }
                continue;
            }
            if (q < 3) { ClearFarClicked(false); Hold("RIGHT", 480); Thread.Sleep(160); }
        }
        return false;
    }

    // Post mode, after the looks found nothing: one TAB. Far unselected plates are drawn dark in the cave
    // and FindHostilePlates does not see them (at the boss pool it found none with three creatures in plain
    // view 25-35 yd away), but TAB selects them. True when a creature was taken (the same rules as a plate
    // pick: in bow range; out of range and far -> creep; out of range and near -> too close / arm's length).
    // Why the last TabScan returned what it did: "ban" (no TAB sent), "none" (nothing attackable selected),
    // "noshot" (a creature that could not be shot a moment ago), "range" (out of bow range, dropped) or "ok".
    static string TabScanWhy = "";
    static bool TabScan()
    {
        TabScanWhy = "ban";
        if (TabScanBanTick != 0 && unchecked(Environment.TickCount - TabScanBanTick) < 0) return false;
        Tap("TAB");
        TabScanWhy = "none";
        // Poll every 60 ms (up to the old 350 ms) for the selection instead of one fixed wait.
        Frame f = null; St s = new St();
        for (int w = 0; w < 6; w++) { Thread.Sleep(60); f = Grab(); s = Read(f); if (s.Target && s.Thp > 0 && !s.Friendly) break; }
        if (!(s.Target && s.Thp > 0 && !s.Friendly)) return false;
        TabScanWhy = "ok";
        Thread.Sleep(60); f = Grab();       // the bow's number and the plate a moment after the selection
        int bow = BowRange(f);
        Plate sp = SelectedPlate(f);
        double d = -1, b;
        if (sp != null) PlateGround(f, sp, out d, out b);
        // The one that could not be shot from here a moment ago ("noshot"): not again.
        if (sp != null && NearFarClicked(sp.Cx * RefW / f.W, sp.Y1 * RefH / f.H - 8, true)) { TabScanWhy = "noshot"; QuickDeselect(); return false; }
        if (bow == 1) { LastPickByTab = true; Console.WriteLine("  pick: TAB found one in bow range"); return true; }
        if (bow == 0 && (sp == null || d >= 14))
        {
            if (CreepMs > 0 && !CreepBanned()) { CreepTarget = true; LastPickByTab = true; Console.WriteLine("  pick: TAB found one out of range: creeping"); return true; }
        }
        else if (bow == 0 && StandOffYd > 0 && !InCombat(Grab()))
        {
            LastPickByTab = true;
            if (d < 6) { ArmLengthTarget = true; Console.WriteLine("  pick: TAB found one at ~" + d.ToString("0", Inv) + " yd, at arm's length: melee at once"); }
            else { TooCloseTarget = true; Console.WriteLine("  pick: TAB found one at ~" + d.ToString("0", Inv) + " yd, too close for the bow: backing away first"); }
            return true;
        }
        TabScanWhy = "range";
        QuickDeselect();
        return false;
    }

    // ---------------------------------------------------------------- Packaged routines
    // Attack the current target until its frame disappears (it died or was lost), with no model
    // in the loop. The caller is responsible for choosing the target.
    //   always             -> keep the target in front: turn to its plate, or turn round until it shows
    //   out of both ranges -> run toward it in one continuous movement, steering as it goes
    //   ranged ok          -> ranged key (once, retried sparingly)
    //   melee ok           -> melee key every 1.5 s
    // Stops with: gone | dead | lost | lowhp | nodamage | outofrange | blocked | timeout | notarget | friendly
    static string Kill(int timeoutMs)
    {
        Stopwatch sw = Stopwatch.StartNew();
        if (SimpleFight) return FightSimple(timeoutMs);
        St s = Read(Grab());
        if (!s.Target) { Console.WriteLine("kill result=notarget | " + s); return "notarget"; }
        if (s.Friendly) { Console.WriteLine("kill result=friendly | " + s); return "friendly"; }
        int startHp = s.Thp, lastHp = s.Thp, shots = 0, melees = 0, missing = 0, turns = 0, spins = 0, farReads = 0, noPlate = 0;
        long lastDrop = 0, lastShot = -99999, lastMelee = -99999, lastSteer = 0, runStart = 0, ranMs = 0, lastPlate = 0, lastPosMove = 0, lastSpin = -99999;
        long lastFaceAct = -99999, meleeSince = -1, firstHitMs = -1, firstPlateMs = -1, firstFrameMs = -1, minRangeMs = -1;
        long lastGeoMs = -99999, farUntil = -1, lastErrNote = -99999, hpMarkMs = 0, lastSwitch = -99999;
        long farSince = -1;     // with NoApproach: since when the target has been out of both ranges
        long notMineSince = -1; // since when the picture has not shown the expected character
        int hpMark = s.Php, switches = 0, php0 = s.Php;
        bool quietNoted = false;
        StringBuilder trace = new StringBuilder("ms,php,thp,plate,dist,bearing,bow,autoattack,autoshot,melee_ok,ranged_ok,dead_zone,red_text,in_combat\n");
        long lastTrace = -999;
        double geoD = -1, geoB = 0, hitDMin = 999, hitDMax = -1;
        bool wasRangedOk = false, geoMelee = false;
        LastGeoD = -1; LastGeoAgeAtDeath = -1;
        LastPlateY = -1; LastPlateMs = -1; LastAliveMs = 0;
        int hitYMin = 9999, hitYMax = -1, hitDxMax = -1;
        double px = -1, py = -1;
        bool running = false, dealt = false, noAdvance = false, noted = false;
        int backs = 0;
        string result = "timeout";
        // A target picked with TAB is somewhere ahead. Line up on it if its plate is in view; if it is not,
        // just start (the game's own red messages say when the character has to turn or go nearer).
        FaceByGround();
        try
        {
            while (sw.ElapsedMilliseconds < timeoutMs)
            {
                Frame f = Grab(); s = Read(f);
                bool inFight = InCombat(f);     // also keeps LastCombatTick current
                long now = sw.ElapsedMilliseconds;
                if (s.Php == 0 && ReleaseDialogShown(f)) { result = "playerdead"; break; }
                // Not the expected character or interface: send nothing while it lasts; stop only when it has
                // lasted 800 ms (one odd frame must not end a fight). The finally releases the forward key.
                if (!ExpectedCharacter(f))
                {
                    if (notMineSince < 0) notMineSince = now;
                    if (now - notMineSince >= 800) { result = "notexpected"; break; }
                    Thread.Sleep(150); continue;
                }
                notMineSince = -1;
                if (!s.Target || s.Thp == 0)
                {
                    if (++missing >= 2)
                    {
                        // Only a kill if we attacked it. A target that vanishes untouched was lost
                        // (someone else killed it, or it went out of reach), and there is nothing to loot.
                        // (Health that drops while we only watch or run is someone else's damage. Counting
                        // that as our kill cost 26 seconds of looking for loot that was not ours.)
                        bool ours = shots > 0 || melees > 0;
                        result = !ours ? "lost" : s.Target ? "dead" : "gone";
                        break;
                    }
                    Thread.Sleep(150); continue;
                }
                missing = 0;
                if (s.Friendly) { result = "friendly"; break; }
                // Potion (step "potion"), as in FightSimple (no counter in this routine's result line).
                if (inFight && TryPotion(s.Php)) continue;
                // The selection changed to another creature (health jumped UP by 15 or more): carry on with it.
                if (s.Thp >= lastHp + 15)
                {
                    Console.WriteLine("  target changed during the fight (health " + lastHp + " -> " + s.Thp + "): carrying on with the new one");
                    startHp = lastHp = s.Thp; lastDrop = now;
                }
                bool hitNow = s.Thp < lastHp;
                if (hitNow) { lastHp = s.Thp; lastDrop = now; dealt = true; }
                // In combat the limit is 30 s: a creature that is fighting us is coming, fleeing or behind us,
                // and dropping it after 8 s to shoot another one is how every two-bear fight began (one of
                // them a death: the first bear, left at 67%, killed the character while the second came).
                if (now - lastDrop > (CombatRecently(2000) ? 30000 : dealt ? 12000 : 8000)) { if (ErrorTextShown(f)) NoteUnknownErrors(f); result = "nodamage"; break; }
                Plate plate = SelectedPlate(f);
                if (dealt && !quietNoted && now - lastDrop > 6000 && QuietShots < 5)
                {
                    quietNoted = true; QuietShots++;
                    Console.WriteLine("  no damage for 6 s (target at " + lastHp + "%): red text=[" + string.Join(",", ErrorNames(f).ToArray()) + "] autoattack=" + AutoAttackOn(f) + " autoshot=" + AutoShotOn(f) +
                                      " bow=" + BowRange(f) + " ground=" + geoD.ToString("0.0", Inv) + "yd/" + geoB.ToString("0", Inv) + "deg plate=" + (plate != null) + " -> quiet_" + QuietShots + ".jpg");
                    Shot("quiet_" + QuietShots + ".jpg", 0, 0, 1, 1, MaxW);
                }
                if (hitNow) quietNoted = false;
                // "Must have a melee weapon equipped": the weapon is broken. Fighting on is hopeless.
                if (now - lastDrop > 2000 && ErrorTextShown(f) && ErrorShown(f, "noweapon")) { result = "noweapon"; break; }
                // Health going down while the target takes no damage: something ELSE is doing the hitting
                // (a second creature joined in, or the selected one is not the one that is here). Select the
                // nearest hostile plate that is not the current target and fight that.
                if (now - hpMarkMs > 5000) { hpMark = s.Php; hpMarkMs = now; }
                // (The first version of this rule looked for a WIDE plate, on the wrong belief that near
                // plates are wide. Unselected plates are all about 35 px wide, so it never fired, and the
                // character stood for up to 31 seconds hitting nothing while a second bear killed it.)
                // Two cases:
                //   - the selected creature is not within reach (far away, or not in view) and another
                //     hostile one is right here: that one is the attacker, take it at once;
                //   - the selected one is in reach but has taken nothing for 4 seconds while health drops:
                //     try the other one that is right here.
                // Also without the health condition while in combat: the selected one is not in reach and
                // another one is right here, so that one is in the fight too (the health bar may lag).
                bool hpFall = s.Php <= hpMark - 4;
                if ((hpFall || inFight) && now - lastSwitch > 3500 && switches < 6)
                {
                    double selD = 99, selB = 0;
                    if (plate != null) PlateGround(f, plate, out selD, out selB);
                    Bar other = NearestHostile(f, 8.5, plate);
                    bool selFar = plate == null || selD > 9;
                    if (other != null && (hpFall || selFar) && (selFar ?now - lastDrop > 1200 : now - lastDrop > 4000))
                    {
                        lastSwitch = now;
                        bool went = ClickPlate(other), byTab = false;
                        if (!went && other.Dist < 6) { went = TabToNear(); byTab = went; }
                        St ns = Read(Grab());
                        Console.WriteLine("  health " + hpMark + " -> " + s.Php + ", target " + (selFar ? "not in reach" : "in reach but undamaged for " + (now - lastDrop) + " ms") +
                                          ": " + (went ? "switched (" + (byTab ? "TAB" : "click") + ") to" : "could NOT select") + " the hostile creature " + other.Dist.ToString("0.0", Inv) + " yd away");
                        if (went)
                        {
                            switches++;
                            lastHp = ns.Thp; lastDrop = sw.ElapsedMilliseconds; hpMark = ns.Php; hpMarkMs = lastDrop; startHp = ns.Thp;
                            continue;
                        }
                    }
                }
                if (hitNow && plate != null && !s.MeleeFar)
                {
                    int hy = plate.Y1 * RefH / f.H, hx = Math.Abs((plate.Cx - f.W / 2) * RefW / f.W);
                    if (hy < hitYMin) hitYMin = hy; if (hy > hitYMax) hitYMax = hy; if (hx > hitDxMax) hitDxMax = hx;
                }
                if (plate != null)
                {
                    LastPlateDx = (plate.Cx - f.W / 2) * RefW / f.W; LastPlateTick = Environment.TickCount; noPlate = 0;
                    LastPlateY = plate.Y1 * RefH / f.H; LastPlateMs = now;
                    if (firstPlateMs < 0) firstPlateMs = now;
                }
                else noPlate++;
                if (firstFrameMs < 0) firstFrameMs = now;
                // Where the creature is. Until 2026-11-12 the swing-timer labels told this (red = out of
                // range); that afternoon they stayed white at any distance, so the range now comes from the
                // creature's place on the ground, worked out from its nameplate (see GroundAt). The labels
                // are still believed while they are seen working (RangeLabelsAlive).
                // (They are only used after the step "labels:1". Switching them on automatically the first
                // time one read as red went wrong on 2026-11-12: a label that was merely hidden for a moment
                // counts as red, and from then on every creature read as "in melee reach" at any distance;
                // seven fights in a row stood still pressing the melee key at a bear 38 yards away.)
                if (plate != null)
                {
                    PlateGround(f, plate, out geoD, out geoB);
                    lastGeoMs = now; geoMelee = geoD <= MeleeYd;
                    LastGeoD = geoD; LastGeoB = geoB; LastGeoMs = now;
                    if (hitNow && geoD < 12) { if (geoD < hitDMin) hitDMin = geoD; if (geoD > hitDMax) hitDMax = geoD; }
                }
                bool geoFresh = now - lastGeoMs < 1200;
                bool meleeOk, rangedOk;
                int bow = -1;
                if (RangeLabelsAlive) { meleeOk = !s.MeleeFar; rangedOk = !s.RangedFar; }
                else
                {
                    // Melee reach from the ground position; bow range from the game's own mark on the bow
                    // button (exact, at any distance and on any slope); the flat-ground estimate only when
                    // that mark cannot be read.
                    bow = BowRange(f);
                    meleeOk = plate != null ? geoMelee : (geoFresh && geoMelee);
                    if (bow == 1) rangedOk = !meleeOk;
                    else if (bow == 0) rangedOk = false;
                    else if (plate != null) rangedOk = geoD >= BowMinYd && geoD <= BowMaxFlatYd && now >= farUntil;
                    else rangedOk = !meleeOk && now >= farUntil && !(geoFresh && geoD < BowMinYd);
                }
                // Too near for the bow and not yet in melee reach: nothing to do but wait for it to arrive.
                bool deadZone = !RangeLabelsAlive && !meleeOk && !rangedOk && geoFresh && geoD < 14;
                if (shots > 0 && wasRangedOk && !rangedOk && !meleeOk && minRangeMs < 0) minRangeMs = now;
                if (rangedOk) wasRangedOk = true;
                LastRangedOk = rangedOk; LastMeleeOk = meleeOk; LastAliveMs = now;
                if (hitNow && firstHitMs < 0) firstHitMs = now;
                // A shot that brings red text instead of damage (not one of the known harmless messages):
                // taken as "too far away", go nearer for a moment. Unknown messages are saved for naming.
                if (!RangeLabelsAlive && bow < 0 && !meleeOk && shots > 0 && now - lastShot > 500 && now - lastShot < 2500 && now - lastDrop > 2500 && now >= farUntil && ErrorTextShown(f))
                {
                    List<string> en = ErrorNames(f);
                    bool known = en.Contains("tooclose") || en.Contains("wrongway") || en.Contains("facing") || en.Contains("notready") || en.Contains("interrupted") || en.Contains("targetdead") || en.Contains("bagfull");
                    if (en.Contains("outofrange") || !known)
                    {
                        if (now - lastErrNote > 4000) { NoteUnknownErrors(f); lastErrNote = now; }
                        farUntil = now + 1300; rangedOk = false;
                    }
                }
                // Pulled with the bow and it is on its way: go and meet it (as long as it is in view), so the
                // fight and the corpse end up next to us instead of somewhere out in the field.
                // (Tried on 2026-11-12 and switched off: the character ran past the creature, which then stood
                // behind it and could not be hit. The character died in that test. Standing still lets it come
                // to the front.)
                if (now - lastTrace >= 300)
                {
                    lastTrace = now;
                    trace.Append(now).Append(',').Append(s.Php).Append(',').Append(s.Thp).Append(',').Append(plate != null ? 1 : 0).Append(',')
                         .Append(plate != null ? geoD.ToString("0.0", Inv) : "").Append(',').Append(plate != null ? geoB.ToString("0", Inv) : "").Append(',')
                         .Append(bow).Append(',').Append(AutoAttackOn(f) ? 1 : 0).Append(',').Append(AutoShotOn(f) ? 1 : 0).Append(',')
                         .Append(meleeOk ? 1 : 0).Append(',').Append(rangedOk ? 1 : 0).Append(',').Append(deadZone ? 1 : 0).Append(',')
                         .Append(ErrorTextShown(f) ? string.Join("+", ErrorNames(f).ToArray()) : "").Append(',').Append(inFight ? 1 : 0).Append('\n');
                }
                bool advance = AdvanceAfterPull && !meleeOk && rangedOk && dealt && shots > 0 && now - lastShot > 700 && ranMs < 5000 && !noAdvance;
                if (meleeOk || deadZone || (rangedOk && !advance))
                {
                    farReads = 0; farSince = -1;
                    if (running) { Up(KeyForward); running = false; ranMs += now - runStart; }
                    // Keep it in front. With its plate in view, turn to the plate. With no plate and no damage
                    // going out, it is beside or behind us: turn round until the plate shows.
                    // The camera is behind the character, so a creature standing BEHIND the character is still on
                    // screen, between camera and character, and its plate even looks centred. How low the plate
                    // sits tells the three cases apart for a creature in melee range:
                    //   high (above the character's head)  -> in front: line up on it sideways
                    //   level with the character           -> beside us: quarter turn toward it
                    //   low (below the character's head)   -> behind us: turn right round
                    if (meleeOk && meleeSince < 0) meleeSince = now;
                    if (!meleeOk) meleeSince = -1;
                    int py1 = plate != null ? plate.Y1 * RefH / f.H : -1;
                    int pdx = plate != null ? (plate.Cx - f.W / 2) * RefW / f.W : 0;
                    // How long we have been in reach without doing any damage.
                    long quiet = meleeOk ? now - Math.Max(lastDrop, meleeSince) : 0;
                    // Facing, kept deliberately simple (this is what worked in the first unattended batches):
                    //   plate in view and well off to one side  -> turn to it
                    //   plate not in view and nothing landing   -> turn round until it shows
                    // Melee swings are seconds apart and often miss at low weapon skill, so "no damage for a
                    // few seconds" is NOT a sign of bad facing; every attempt to correct on that basis turned the
                    // character away from a creature it could hit and made the fights twice as long. Hits were
                    // logged landing with the plate anywhere from y 450 to 657 and up to 470 px off centre.
                    // The one case handled separately is a creature standing behind the character: its plate
                    // is then low on the screen (below y 700, where no hit was ever logged) and looks centred.
                    // The game's own red message "you must face the target" is the one sure sign of bad facing.
                    // Which way to turn cannot be seen (the plate of a creature beside or behind the character
                    // looks centred), but stepping BACK always helps: a creature behind ends up in front, and
                    // one at the side ends up ahead and to the side, inside the arc that can be hit.
                    bool errNow = meleeOk && now - Math.Max(lastDrop, lastFaceAct) > 1800 && ErrorTextShown(f);
                    if (errNow && !noted && quiet > 2500) { NoteUnknownErrors(f); noted = true; }
                    if (errNow && ErrorShown(f, "facing"))
                    {
                        Hold("S", 800); backs++; lastFaceAct = sw.ElapsedMilliseconds;
                    }
                    else if (!meleeOk && now - lastFaceAct > 2000 && now - lastDrop > 1500 && now - lastSpin > 2600 && ErrorShown(f, "wrongway"))
                    {
                        // Shooting says "you are facing the wrong way": turn round to the target now.
                        SpinToTarget(2300); spins++; lastSpin = sw.ElapsedMilliseconds; noPlate = 0; lastFaceAct = lastSpin;
                    }
                    else if (plate == null)
                    {
                        if (noPlate >= 3 && now - lastDrop > 1500 && now - lastSpin > 2600)
                        {
                            SpinToTarget(2300); spins++; lastSpin = sw.ElapsedMilliseconds; noPlate = 0; lastFaceAct = lastSpin;
                        }
                    }
                    else if (geoD <= 14)
                    {
                        // Near: its true direction is known from its place on the ground (ahead, beside or
                        // behind), so turn to it in one move when it is well off the front.
                        // Not the whole angle at once (0.75 of it) and not too often: at two or three yards a
                        // small error in the position is a large error in the angle. Right next to the
                        // character (under 2 yards) the angle means little; then only a creature that is
                        // clearly behind makes the character turn.
                        if (Math.Abs(geoB) > (geoD < 2.0 ? 80 : 40) && now - lastFaceAct > 800)
                        {
                            TurnBy(geoB * 0.75); turns++; lastFaceAct = sw.ElapsedMilliseconds;
                        }
                    }
                    else if (Math.Abs(pdx) > RefW / 8 && now - lastFaceAct > 300)
                    {
                        FaceTarget(); turns++; lastFaceAct = sw.ElapsedMilliseconds;
                    }
                    if (meleeOk)
                    {
                        if (now - lastMelee >= 1500) { Tap(KeyMelee); melees++; lastMelee = now; }
                    }
                    // The bow: once to start auto shot; again whenever the creature is in bow range and auto
                    // shot is not running (its button does not glow). That is the case when a bear runs away
                    // at low health: on 2026-11-12 one fled to 22 yards with 2% left, the bow was in range,
                    // nothing was shot and the fight was given up as "no damage".
                    else if (rangedOk && (shots == 0 || (now - lastShot >= 1500 && !AutoShotOn(f)) || (now - lastShot >= 4000 && now - lastDrop >= 4000))) { Tap(KeyRanged); shots++; lastShot = now; }
                }
                else
                {
                    // Out of both ranges (approach it), or advancing to meet a pulled creature.
                    // With "noapproach" the character never runs here: running toward a far creature took it
                    // into the middle of the field among other bears, and at the edge of bow range each run
                    // step cancelled the shot. Wait a moment (it may come into range), then give up.
                    if (NoApproach)
                    {
                        // In combat it is coming (or fleeing): keep waiting; the 30 s no-damage limit ends it.
                        if (farSince < 0) farSince = now;
                        if (now - farSince > 1500 && !CombatRecently(2000)) { result = "outofrange"; break; }
                        Thread.Sleep(120); continue;
                    }
                    // The range labels lag for a moment after selecting, so wait for a second read.
                    if (!advance && ++farReads < 2) { Thread.Sleep(120); continue; }
                    bool seen = plate != null;
                    if (!running)
                    {
                        if (!advance && ranMs > 6000) { result = "outofrange"; break; }
                        if (advance && !seen) { Thread.Sleep(120); continue; }      // cannot see it: let it come
                        if (seen) FaceTarget();
                        Down(KeyForward); running = true; runStart = sw.ElapsedMilliseconds;
                        lastSteer = runStart; lastPlate = runStart; lastPosMove = runStart; px = -1;
                    }
                    else
                    {
                        if (seen) lastPlate = now;
                        // Plates appear at about 20 yards, so a far target gets at most 2 seconds of running
                        // straight ahead for its plate to come into view; no long blind runs.
                        if (!advance && (now - runStart + ranMs > 6000 || now - lastPlate > 2000)) { result = "outofrange"; break; }
                        // Going nearer because a shot was refused: a second or so is enough, then try again.
                        if (!RangeLabelsAlive && bow < 0 && farUntil > 0 && now >= farUntil) { Up(KeyForward); running = false; ranMs += now - runStart; continue; }
                        if (advance && now - lastPlate > 600) { Up(KeyForward); running = false; ranMs += now - runStart; continue; }
                        // Running but the map position does not change: a tree or a rock is in the way.
                        double cx, cy;
                        if (ReadPos(f, out cx, out cy))
                        {
                            if (cx != px || cy != py) { px = cx; py = cy; lastPosMove = now; }
                            else if (now - lastPosMove > 1500)
                            {
                                if (!advance) { result = "blocked"; break; }
                                Up(KeyForward); running = false; ranMs += now - runStart; noAdvance = true; continue;
                            }
                        }
                        if (seen && now - lastSteer > 300) { Steer(f); lastSteer = sw.ElapsedMilliseconds; }
                    }
                    Thread.Sleep(40); continue;
                }
                Thread.Sleep(150);
            }
        }
        finally { if (running) { Up(KeyForward); ranMs += sw.ElapsedMilliseconds - runStart; } }
        s = Read(Grab());
        Console.WriteLine("kill result=" + result + " ms=" + sw.ElapsedMilliseconds + " shots=" + shots + " melee=" + melees +
                          " ran_ms=" + ranMs + " turns=" + turns + " spins=" + spins + (backs > 0 ? " backs=" + backs : "") + (switches > 0 ? " switches=" + switches : "") + (hitYMax >= 0 ? " hitY=" + hitYMin + "-" + hitYMax + " hitDx<=" + hitDxMax : "") +
                          (hitDMax >= 0 ? " hitDist=" + hitDMin.ToString("0.0", Inv) + "-" + hitDMax.ToString("0.0", Inv) : "") + " thp " + startHp + "->" + (s.Target ? s.Thp : 0) + " | " + s);
        LastFightRangedOpen = shots > 0 && melees == 0;     // (Kill does not record which key went first)
        LastKillMelee = melees; LastKillShots = shots; LastKillMs = (int)sw.ElapsedMilliseconds; LastKillStartHp = startHp;
        // Keep the whole course of every fight that went badly (no kill, over 20 s, or more than a third of
        // the health gone), for review: one line every 0.3 s.
        bool bad = (result != "gone" && result != "dead") || sw.ElapsedMilliseconds > 20000 || s.Php < php0 - 33;
        if (bad && TraceFiles < 40)
        {
            TraceFiles++;
            string tn = "fight_trace_" + TraceFiles + "_" + result + ".csv";
            try { File.WriteAllText(Path.Combine(OutDir, tn), trace.ToString()); Console.WriteLine("  fight went badly (health " + php0 + " -> " + s.Php + "): course saved in " + tn); } catch { }
        }
        // Where the creature was when last seen alive: used to judge how far away the corpse lies.
        DeathPlateY = LastPlateY; DeathPlateAgeMs = LastPlateMs < 0 ? -1 : (int)(LastAliveMs - LastPlateMs);
        DeathRangedOk = LastRangedOk; DeathMeleeOk = LastMeleeOk;
        DeathSinceFirstHitMs = firstHitMs < 0 ? -1 : (int)(LastAliveMs - firstHitMs);
        // Time from the plate coming into view to death; -1 if it was in view from the start (then the
        // creature was already inside plate range and this ruler says nothing) or was never seen.
        DeathSincePlateMs = firstPlateMs < 0 || firstPlateMs - firstFrameMs < 500 ? -1 : (int)(LastAliveMs - firstPlateMs);
        DeathSinceMinRangeMs = minRangeMs < 0 ? -1 : (int)(LastAliveMs - minRangeMs);
        // Where it stood when last seen alive, from its plate.
        LastGeoAgeAtDeath = LastGeoD < 0 ? -1 : (int)(LastAliveMs - LastGeoMs);
        DeathGeoD = LastGeoD; DeathGeoB = LastGeoB; DeathTick = Environment.TickCount;
        if (result == "gone" || result == "dead")
            Console.WriteLine("  death place: dist=" + DeathGeoD.ToString("0.0", Inv) + " yd bearing=" + DeathGeoB.ToString("0", Inv) + " deg, seen " + LastGeoAgeAtDeath + " ms before death");
        if (result == "gone" || result == "dead")
            Console.WriteLine("  death: plateY=" + DeathPlateY + " plateAge=" + DeathPlateAgeMs + " ranged=" + (DeathRangedOk ? "ok" : "far") + " melee=" + (DeathMeleeOk ? "ok" : "far") + " sinceFirstHit=" + DeathSinceFirstHitMs + " ran_ms=" + ranMs +
                              " sincePlate=" + DeathSincePlateMs + " sinceMinRange=" + DeathSinceMinRangeMs + " shotAt=" + (lastShot < 0 ? -1 : lastShot));
        return result;
    }

    // Step "simplefight:1": fight the way the account owner does by hand (recorded with "observe" on
    // 2026-11-12: ten fights in three minutes against level 2-3 creatures, lowest health afterwards 85%):
    //   - select it, press the bow key ONCE, then wait: auto shot fires by itself every 1.7-2.0 s, 25-37% of
    //     the creature's health per arrow; most were dead after three arrows (5.6-7 s) before they arrived;
    //   - out of bow range at the start: one short step forward until the bow's key number turns white;
    //   - only when it has arrived ("target too close", the bow's number red while in combat) does melee
    //     start: the attack key (1), and three hits finish it;
    //   - no turning to and fro, no second target, no key pressed again and again.
    // The bow button's glow FLASHES while auto shot is on (lit about 0.3 s, dark about 0.5 s): one dark
    // frame does not mean auto shot is off. The old Kill() read exactly that as "off" and pressed the bow
    // key again (8 presses in one fight), judged melee reach from the flat-ground position (wrong on a
    // hillside) and changed target with TAB up to six times; it took 19-34 s and 15-32% health on the
    // same creatures. Same results and bookkeeping as Kill(), so the rest of the program is unchanged.
    // Hold the forward key, looking every 60 ms, until the bow reaches the selected creature. Returns why it
    // stopped: "bow", "combat" (something noticed the character), "notmine" (not the expected character),
    // "gone" (selected plate out of view for 3 looks), "post" (left the post's radius), "near" (watchNear:
    // another hostile creature within 14 yd, checked every third look) or "time". The key is always released.
    static string ForwardUntilBow(long maxMs, bool watchNear, out long tookMs)
    {
        Stopwatch w = Stopwatch.StartNew();
        string why = "time"; int gone = 0, looks = 0; long lastPost = 0;
        Down(KeyForward);
        try
        {
            while (w.ElapsedMilliseconds < maxMs)
            {
                Thread.Sleep(60);
                Frame sf = Grab(); looks++;
                if (!ExpectedCharacter(sf)) { why = "notmine"; break; }
                if (BowRange(sf) == 1) { why = "bow"; break; }
                if (InCombat(sf)) { why = "combat"; break; }
                Plate sp = SelectedPlate(sf);
                if (sp == null) { if (++gone >= 3) { why = "gone"; break; } } else gone = 0;
                // (Only with the selected plate in view, so the selected creature itself is left out.)
                if (watchNear && sp != null && looks % 3 == 0 && NearestHostile(sf, 14, sp) != null) { why = "near"; break; }
                if (PostSet && w.ElapsedMilliseconds - lastPost >= 300) { lastPost = w.ElapsedMilliseconds; if (BeyondPost()) { why = "post"; break; } }
            }
        }
        finally { Up(KeyForward); }
        tookMs = w.ElapsedMilliseconds;
        return why;
    }

    // Walk backwards (S) away from the selected creature before the first arrow (both stand-offs), looking
    // every 120 ms. tooClose = it started inside the bow's 8 yd (bow out of range because too NEAR).
    // Only when it started too close (the creature is about to attack anyway): as soon as the bow reaches,
    // the opening instant goes out once without stopping (instants work while moving): Arcane Shot when set
    // (mana >= 7), else Serpent Sting (mana >= 25). early = "arcane", "sting" or null. A stand-off that
    // starts with the bow already reaching fires nothing on the way: the creature has not noticed the
    // character yet, and the point is to gain distance first (fights opened near 35 yd were the ones with
    // four arrows and no melee). Returns why it ended (also the result line's so_stop):
    //   "est"    the estimate reached StandOffYd + 4 (not too close);
    //   "range"  too close: bow in range on two looks AND (estimate >= StandOffYd + 4 or 1200 ms since it
    //            first read 1); or 900 ms after the early instant;
    //   "edge"   not too close: the bow went out of range (backed past the far edge; the caller steps
    //            forward until it reaches on two looks);
    //   "wall"   no ground gained: the estimate grew by less than 1.5 yd over 900 ms and the bow reading
    //            did not change (against a wall; the estimate is used only for this relative comparison);
    //   "combat", "gone" (plate out of view 3 looks), "notmine", "post" (PostRadius + 0.4), "time" (StandOffMaxMs).
    static int StandOffMaxMs = 3500;
    static string BackAway(bool tooClose, int mana, out long tookMs, out string early)
    {
        Stopwatch w = Stopwatch.StartNew();
        string why = "time"; int gone = 0, okLooks = 0; long firstOk = -1, stingAt = -1, lastPost = -999;
        early = null;
        bool stung = false;
        List<double[]> hist = new List<double[]>();     // (time, estimate, bow reading) for the wall test
        Down("S");
        try
        {
            while (w.ElapsedMilliseconds < StandOffMaxMs)
            {
                Thread.Sleep(120);
                Frame sf = Grab();
                long t = w.ElapsedMilliseconds;
                if (!ExpectedCharacter(sf)) { why = "notmine"; break; }
                if (InCombat(sf)) { why = "combat"; break; }
                int bw = BowRange(sf);
                Plate sp = SelectedPlate(sf);
                double sd = -1;
                if (sp == null) { if (++gone >= 3) { why = "gone"; break; } }
                else { gone = 0; double sb; PlateGround(sf, sp, out sd, out sb); }
                if (bw == 1)
                {
                    okLooks++;
                    if (firstOk < 0) firstOk = t;
                    if (tooClose && !stung)
                    {
                        if (KeyArcane != null && mana >= 7) { Tap(KeyArcane); early = "arcane"; }
                        else if (KeySting != null && mana >= 25) { Tap(KeySting); early = "sting"; }
                        if (early != null) { stung = true; stingAt = w.ElapsedMilliseconds; }
                    }
                }
                else
                {
                    okLooks = 0;
                    if (bw == 0 && !tooClose) { why = "edge"; break; }
                }
                bool far = sd >= StandOffYd + 4;
                if (stung) { if (t - stingAt >= 900 || far) { why = "range"; break; } }
                else if (tooClose) { if (okLooks >= 2 && (far || t - firstOk >= 1200)) { why = "range"; break; } }
                else if (far) { why = "est"; break; }
                // No progress = against a wall.
                if (sd >= 0)
                {
                    hist.Add(new double[] { t, sd, bw });
                    while (hist.Count > 1 && t - hist[1][0] >= 900) hist.RemoveAt(0);
                    double[] o = hist[0];
                    if (t - o[0] >= 900 && sd - o[1] < 1.5 && (int)o[2] == bw)
                    {
                        bool same = true;
                        foreach (double[] hh in hist) if ((int)hh[2] != bw) { same = false; break; }
                        if (same) { why = "wall"; StandOffWalls++; Console.WriteLine("  stand-off: no ground gained, stopping"); break; }
                    }
                }
                // In post mode the back-away may go up to 0.4 map units beyond the post radius.
                if (PostSet && t - lastPost >= 300) { lastPost = t; if (BeyondPost(0.4)) { why = "post"; break; } }
            }
        }
        finally { Up("S"); }
        tookMs = w.ElapsedMilliseconds;
        return why;
    }
    static int StandOffWalls;

    // Turn toward the selected creature. With its plate in view, by the plate's ground bearing (good within
    // about 10 yd). SpinToTarget is no use there: with the plate in view it only calls FaceTarget, which
    // centres the plate ON SCREEN, and a creature standing beside the character (bearing -90 at 3-5 yd)
    // already shows near the middle of the picture, because the camera sits behind the character; so it
    // turned little or not at all (six "spins" against a creature on the left, 2026-11-13, death). Without a
    // plate in view: SpinToTarget, as before.
    static void TurnToSelected(Plate plate, double geoB, string why)
    {
        if (plate != null)
        {
            double b = Math.Max(-170, Math.Min(170, geoB));
            Console.WriteLine("  turning " + b.ToString("0", Inv) + " deg toward the target (" + why + ")");
            TurnBy(b);
        }
        else SpinToTarget(2300);
    }

    // Set by FightSimple when the target's health jumped up after the old one was nearly dead: the old one
    // died and the GAME selected the next attacker by itself. Hunt and FightBack then fight on at once and
    // leave the corpse for later.
    static bool NextAttackerSelected;
    // Blind mode carried to the next FightSimple call (FightBack calls Kill again after a timeout).
    static bool BlindCarry; static int BlindCarryTick; static int BlindEntries;
    // A "retreat" walk is under way (GoLeg may call FightBack on the way: no second retreat from inside it).
    static bool RetreatRunning;

    // RANGED ATTACKERS. The seers at 39.4,47.6 are casters: they stand 10-25 yd away and throw lightning,
    // they do not come into melee. Two deaths on 2026-11-13: a far creature was selected (bow out of range)
    // while another one cast at the character from about 12 yd; the fight took "out of range + in combat"
    // as "it has arrived", pressed the melee key at nothing, stepped back, went blind and turned in circles.
    // This finds the one the bow can reach: the visible hostile plates other than the selected one within
    // 30 yd (estimate), nearest first, clicked and checked with the bow's range mark; then up to tabs TABs
    // (TAB picks the nearest enemy in front). Returns 1 = a creature the bow reaches is selected, 2 = one at
    // 8 yd or less (melee reach) is selected, 0 = none. est = its estimate (-1 when taken by TAB).
    static int FindRangedAttacker(Frame f, Plate sel, int tabs, out double est)
    {
        est = -1;
        List<Bar> cands = new List<Bar>();
        foreach (Bar b in FindHostilePlates(f))
        {
            if (sel != null && b.Cx >= sel.X0 - 12 && b.Cx <= sel.X1 + 12 && b.Cy >= sel.Y0 - 32 && b.Cy <= sel.Y1 + 10) continue;
            double gf, gr;
            GroundAt(b.Cx, b.Y1, PlateHeightYd, out gf, out gr);
            b.Dist = Math.Sqrt(gf * gf + gr * gr);
            if (b.Dist <= 30) cands.Add(b);
        }
        cands.Sort(delegate(Bar a, Bar c) { return a.Dist.CompareTo(c.Dist); });
        for (int i = 0; i < cands.Count && i < 3; i++)
        {
            if (!ClickPlate(cands[i])) continue;
            Thread.Sleep(60);
            int bw = BowRange(Grab());
            if (bw == 1) { est = cands[i].Dist; return 1; }
            if (bw == 0 && cands[i].Dist <= 8) { est = cands[i].Dist; return 2; }
        }
        for (int t = 0; t < tabs; t++)
        {
            Tap("TAB"); Thread.Sleep(300);
            Frame g = Grab();
            if (IsLive(Read(g)) && BowRange(g) == 1) return 1;
        }
        return 0;
    }

    static string FightSimple(int timeoutMs)
    {
        NextAttackerSelected = false;
        Stopwatch sw = Stopwatch.StartNew();
        St s = Read(Grab());
        if (!s.Target) { Console.WriteLine("kill result=notarget | " + s); return "notarget"; }
        if (s.Friendly) { Console.WriteLine("kill result=friendly | " + s); return "friendly"; }
        // The keys do nothing while the action bar is on an empty page (see ActionBarReady).
        if (!ActionBarReady(Grab()) && !FixActionBarPage())
        {
            Console.WriteLine("kill result=nobar ms=" + sw.ElapsedMilliseconds + " shots=0 melee=0 ran_ms=0 turns=0 spins=0 simple=1 thp " + s.Thp + "->" + s.Thp + " | " + s);
            return "nobar";
        }
        long lastBarCheck = 0;
        // Measuring: arrows used (AmmoCount is exact) and the distance at the first arrow.
        int ammo0, mana0;
        // The hunter's instants (step "skills"): counters and timers.
        int marks = 0, stings = 0, arcanes = 0;
        long lastSting = -99999, lastArcane = -99999, lastInstant = -99999;
        bool markDone = false;
        {
            Frame f0 = Grab();
            ammo0 = AmmoCount(f0);
            mana0 = PlayerMana(f0);
            if (BowRange(f0) == 1) CreepTarget = false;     // already in reach: nothing to creep toward
        }
        long creepMs = 0, standoffMs = 0, edgeMs = 0, edgeSince = -1;
        int edgeWalks = 0, firstKey = 0;
        // No-effect guard: per pass (time, bow/skill presses, arrows, target health) over the last 6 s.
        List<long[]> effHist = new List<long[]>();
        long ammoNow = ammo0, ammoChangedMs = -1, firstPressMs = -1, lastFightMs = -1;
        bool ammoSeen = ammo0 >= 0;
        bool forceMelee = false, deadKeys = false;
        int switchedN = 0, hpAtHit = s.Php;
        bool stoodOff = false, openedSet = false;
        string soStop = null;     // why the stand-off ended (result line so_stop)
        double openedAt = -1;
        int startHp = s.Thp, lastHp = s.Thp, shots = 0, melees = 0, missing = 0, turns = 0, spins = 0, php0 = s.Php, pass = 0;
        long lastDrop = 0, lastShot = -99999, lastSpin = -99999, ranMs = 0, stepMs = 0;
        long arrivedSince = -1, lastMove = -99999, lastStrike = -99999;
        int backOffs = 0, closeSteps = 0;
        bool closeIn = false, turnedEpisode = false, bowFree = false;
        long shotGlow = -99999, attackGlow = -99999, lastTooClose = -99999, unreadSince = -1, notMineSince = -1;
        long firstHitMs = -1, firstPlateMs = -1, firstFrameMs = -1, minRangeMs = -1, lastTrace = -999;
        bool startMelee = false, arrived = false, faced = false, armLen = false;
        // Blind mode (see below); carried over from the last call when it ended without a kill in combat.
        bool blind = false, blindEnter = BlindModeOn && BlindCarry && unchecked(Environment.TickCount - BlindCarryTick) < 5000;
        BlindCarry = false;
        long blindStart = -1, lastReset = -99999, lastBlindPress = -99999, lastBlindTurn = -99999, lastBlindTab = -99999;
        int blindTurns = 0;
        // Facing search (step 10).
        bool searchOn = false, silentSearch = false;
        int searches = 0, searchTurns = 0;
        long searchStart = -1, lastSearchTurn = -99999, lastBearingTurn = -99999, spinFacingAt = -1, lastFacingMsg = -99999;
        string searchEst = "";
        int lastBow = -1, noPlateRun = 0, lookSpins = 0;
        string errStr = "";
        StringBuilder trace = new StringBuilder("ms,php,thp,plate,dist,bearing,bow,autoattack,autoshot,melee_ok,ranged_ok,dead_zone,red_text,in_combat\n");
        double geoD = -1, geoB = 0;
        LastGeoD = -1; LastGeoAgeAtDeath = -1;
        LastPlateY = -1; LastPlateMs = -1; LastAliveMs = 0;
        string result = "timeout";
        bool floorLogged = false;       // the melee floor (see below) logs once per fight
        // A new opponent that the bow reaches (ranged attacker, or found by TAB in blind mode): the fight
        // state starts again as for a changed target, and the opening goes out at once (Arcane if it is
        // ready, then the bow key).
        int rangedSwitches = 0; long lastRangedTry = -99999;
        // FINISHING (2026-11-13: a creature at 15% given up because the time was up, the next one at 100%
        // killed the character). a. At the time limit with the target alive at 30% or under and something of
        // ours landed in the last 8 s: the limit once moves 30 s on. b. No deliberate switch to another
        // creature while the target is alive at 30% or under and something landed in the last 5 s.
        long limitMs = timeoutMs; bool finishExtended = false, finishHoldLogged = false;
        int finishHolds = 0;
        Func<St, long, bool> keepTarget = delegate(St cs, long tn)
        {
            if (!(IsLive(cs) && cs.Thp <= 30 && (shots > 0 || melees > 0) && tn - lastDrop < 5000)) return false;
            finishHolds++;
            if (!finishHoldLogged) { finishHoldLogged = true; Console.WriteLine("  finishing: not switching, target at " + cs.Thp + "%"); }
            return true;
        };
        // Potion (step "potion") and the low-health retreat from a fresh attacker (once per fight).
        int potions = 0; bool lowRetreat = false;
        int escapes = 0; long lastEscape = -99999; bool escapeFollowed = false;     // dead-zone escape
        // BACKFACE (2026-11-13, open forest): a melee attacker follows the character, so walking backwards
        // for a second or two puts it in front, whatever side it started on. The first answer to a facing
        // message near the character (before the 80 deg search). Holds the back key up to 1600 ms; every
        // ~400 ms the melee key and a look: stops as soon as the target lost health or the facing message is
        // gone. At most 3 per fight, 2500 ms apart. Returns "landed", "message gone", "still wrong way",
        // "target gone" or "stopped" (the character check failed).
        int backfaces = 0; long lastBackface = -99999, lastBlindBackface = -99999; string lastBfOutcome = "";
        Func<string, string> backFace = delegate(string why)
        {
            backfaces++;
            long bt = sw.ElapsedMilliseconds;
            int hp0 = lastHp;
            string outcome = "still wrong way";
            Down("S");
            try
            {
                Tap(KeyMelee); melees++; lastStrike = sw.ElapsedMilliseconds;
                while (sw.ElapsedMilliseconds - bt < 1600)
                {
                    long sl = sw.ElapsedMilliseconds;
                    while (sw.ElapsedMilliseconds - sl < 400 && sw.ElapsedMilliseconds - bt < 1600) Thread.Sleep(50);
                    Frame bf = Grab();
                    if (!ExpectedCharacter(bf)) { outcome = "stopped"; break; }
                    St bs = Read(bf);
                    long tb = sw.ElapsedMilliseconds;
                    if (!IsLive(bs)) { outcome = "target gone"; break; }
                    if (bs.Thp < hp0) { lastHp = bs.Thp; lastDrop = tb; hpAtHit = bs.Php; outcome = "landed"; break; }
                    bool msg = false;
                    if (ErrorTextShown(bf)) { List<string> en = ErrorNames(bf); msg = en.Contains("facing") || en.Contains("wrongway"); }
                    if (msg) lastFacingMsg = tb;
                    else { outcome = "message gone"; break; }
                    if (sw.ElapsedMilliseconds - bt < 1600) { Tap(KeyMelee); melees++; lastStrike = sw.ElapsedMilliseconds; }
                }
            }
            finally { Up("S"); }
            long took = sw.ElapsedMilliseconds - bt;
            ranMs += took; lastBackface = sw.ElapsedMilliseconds;
            lastBfOutcome = outcome;
            Console.WriteLine("  backface: backed " + took + " ms (" + why + "): " + outcome);
            return outcome;
        };
        Action<int> openOnNew = delegate(int manaNow)
        {
            St ns = Read(Grab());
            startHp = lastHp = ns.Thp; lastDrop = sw.ElapsedMilliseconds; hpAtHit = ns.Php;
            arrivedSince = -1; backOffs = 0; closeIn = false; closeSteps = 0; turnedEpisode = false; effHist.Clear();
            startMelee = false; armLen = false; forceMelee = false; blind = false; lastTooClose = -99999;
            long tn = sw.ElapsedMilliseconds;
            if (KeyArcane != null && manaNow >= 7 && tn - lastArcane >= 6300) { Tap(KeyArcane); arcanes++; lastArcane = lastInstant = tn; Thread.Sleep(120); }
            Tap(KeyRanged); shots++; lastShot = sw.ElapsedMilliseconds;
        };
        // (No outer finally sending a key-up: the forward key is only ever held inside the step below,
        // which releases it in its own finally; nothing is sent when the name check fails.)
        {
            while (true)
            {
                long t0 = sw.ElapsedMilliseconds;
                // The time limit (s = the last pass's reading). Finishing a nearly dead target: once, +30 s.
                if (t0 >= limitMs)
                {
                    if (!finishExtended && IsLive(s) && s.Thp <= 30 && (shots > 0 || melees > 0) && t0 - lastDrop <= 8000)
                    {
                        finishExtended = true; limitMs = (long)timeoutMs + 30000;
                        Console.WriteLine("  finishing: target at " + s.Thp + "%, time extended");
                    }
                    else break;
                }
                // Which key went out first in this fight: 1 = the bow, 2 = melee (for "ranged_open").
                if (firstKey == 0) { if (shots > 0 && melees == 0) firstKey = 1; else if (melees > 0) firstKey = 2; }
                Frame f = Grab(); s = Read(f);
                bool fight = InCombat(f);
                int bow = BowRange(f);
                int mana = PlayerMana(f);       // -1 = unreadable: the skills are then not used
                long now = sw.ElapsedMilliseconds;
                pass++;
                // 1. Death, and the name-strip check (as in Kill: send nothing while it lasts, stop at 800 ms).
                if (s.Php == 0 && ReleaseDialogShown(f)) { result = "playerdead"; break; }
                if (!ExpectedCharacter(f))
                {
                    if (notMineSince < 0) notMineSince = now;
                    if (now - notMineSince >= 800) { result = "notexpected"; break; }
                    Thread.Sleep(150); continue;
                }
                notMineSince = -1;
                // Blind mode in combat with NO target (after its reset): not a kill; select again (TAB at most
                // once a second) instead of counting the empty selection as "gone".
                if (blind && !s.Target && fight)
                {
                    if (now - lastBlindTab >= 1000) { Tap("TAB"); lastBlindTab = sw.ElapsedMilliseconds; }
                    Thread.Sleep(150); continue;
                }
                // 2. Target gone or dead on two passes in a row. Only ours if one of our keys was pressed.
                if (!s.Target || s.Thp == 0)
                {
                    if (++missing >= 2)
                    {
                        bool ours = shots > 0 || melees > 0;
                        result = !ours ? "lost" : s.Target ? "dead" : "gone";
                        break;
                    }
                    Thread.Sleep(150); continue;
                }
                missing = 0;
                // 3. Friendly.
                if (s.Friendly) { result = "friendly"; break; }
                // 3b. The target changed during the fight: its health jumped UP by 15 or more. (2026-11-13: A
                // was shot down to 4%, died, the game selected the next attacker B at 100%; lastHp stayed 4,
                // B's losses never counted as landing, B was dropped at 64% for a fresh C, and the character
                // died.) Checked before the plate is tracked, so the death place stays the old one's.
                if (s.Thp >= lastHp + 15)
                {
                    if (lastHp <= 35 && (shots > 0 || melees > 0))
                    {
                        // The old one was nearly dead: it died, and the game moved on to the next attacker.
                        NextAttackerSelected = true;
                        Console.WriteLine("  target health jumped " + lastHp + " -> " + s.Thp + ": the old one died, the game selected the next attacker");
                        result = "gone"; break;
                    }
                    Console.WriteLine("  target changed during the fight (health " + lastHp + " -> " + s.Thp + "): carrying on with the new one");
                    startHp = lastHp = s.Thp; lastDrop = now; hpAtHit = s.Php;
                    arrivedSince = -1; backOffs = 0; closeIn = false; closeSteps = 0; turnedEpisode = false;
                    effHist.Clear();
                }
                // 4. Damage landing.
                if (s.Thp < lastHp) { lastHp = s.Thp; lastDrop = now; hpAtHit = s.Php; if (firstHitMs < 0) firstHitMs = now; }
                // 4b. POTION (step "potion"): own health above 0 and under the step's percentage.
                if (TryPotion(s.Php)) { potions++; continue; }
                // 4c. LOW HEALTH AGAINST A FRESH ATTACKER: own health under 35%, the target alive at 70% or more,
                // 3 s into the fight, a safe route set and no potion available: give the fight up ("retreat",
                // the callers walk the safe route). Also with a hostile in bow range (it would not die in time).
                // Not inside a retreat walk, nor while the last retreat ended in combat less than 20 s ago
                // (Retreat would skip it).
                if (!lowRetreat && s.Php > 0 && s.Php < 35 && IsLive(s) && s.Thp >= 70 && now >= 3000 && SafeRoute != null && !RetreatRunning &&
                    !(RetreatInCombatTick != 0 && unchecked(Environment.TickCount - RetreatInCombatTick) < 20000) && !PotionAvailable())
                {
                    lowRetreat = true;
                    Console.WriteLine("  low health " + s.Php + "% against a target at " + s.Thp + "%: retreating");
                    result = "retreat"; break;
                }
                if (bow >= 0) { lastBow = bow; unreadSince = -1; }
                // Glows: the bow's flashes, so "on" means lit within the last 1.5 s; the same for attack.
                bool shotLit = AutoShotOn(f), attackLit = AutoAttackOn(f);
                if (shotLit) shotGlow = now;
                if (attackLit) attackGlow = now;
                bool autoShot = now - shotGlow < 1500, autoAttack = now - attackGlow < 1500;
                // The red messages, every second pass (reading them is not free); every pass while arrived with
                // nothing landing for 1.5 s, so the facing search reacts quickly.
                bool noWeapon = false, facing = false;
                if (pass % 2 == 0 || (arrived && now - lastDrop >= 1500))
                {
                    errStr = "";
                    if (ErrorTextShown(f))
                    {
                        List<string> en = ErrorNames(f);
                        errStr = string.Join("+", en.ToArray());
                        if (en.Contains("tooclose")) lastTooClose = now;
                        noWeapon = en.Contains("noweapon");
                        facing = en.Contains("facing") || en.Contains("wrongway");
                        if (facing) lastFacingMsg = now;
                    }
                }
                // The selected plate: tracked exactly as in Kill (Loot uses the last place to find the corpse).
                Plate plate = SelectedPlate(f);
                if (firstFrameMs < 0) firstFrameMs = now;
                if (plate == null) noPlateRun++; else noPlateRun = 0;
                if (plate != null)
                {
                    LastPlateDx = (plate.Cx - f.W / 2) * RefW / f.W; LastPlateTick = Environment.TickCount;
                    LastPlateY = plate.Y1 * RefH / f.H; LastPlateMs = now;
                    if (firstPlateMs < 0) firstPlateMs = now;
                    PlateGround(f, plate, out geoD, out geoB);
                    LastGeoD = geoD; LastGeoB = geoB; LastGeoMs = now;
                }
                // 9 (condition). Arrived: the game says "too close", or the bow cannot reach while in combat
                // after we shot (or it was on top of us from the start).
                // ("Out of bow range" while in combat counts as arrived only when it is really close: plate
                // not in view or at most 9 yd. A selected creature far away with the bow out of range while
                // something hits the character is a ranged attacker elsewhere, see below.)
                bool closeOk = plate == null || geoD <= 9;
                arrived = forceMelee || armLen || now - lastTooClose < 2500 || (bow == 0 && fight && (shots > 0 || startMelee) && closeOk);
                if (arrived && shots > 0 && minRangeMs < 0) minRangeMs = now;
                LastRangedOk = bow == 1; LastMeleeOk = arrived; LastAliveMs = now;
                if (now - lastTrace >= 300)
                {
                    lastTrace = now;
                    trace.Append(now).Append(',').Append(s.Php).Append(',').Append(s.Thp).Append(',').Append(plate != null ? 1 : 0).Append(',')
                         .Append(plate != null ? geoD.ToString("0.0", Inv) : "").Append(',').Append(plate != null ? geoB.ToString("0", Inv) : "").Append(',')
                         .Append(bow).Append(',').Append(attackLit ? 1 : 0).Append(',').Append(shotLit ? 1 : 0).Append(',')
                         .Append(arrived ? 1 : 0).Append(',').Append(bow == 1 ? 1 : 0).Append(',').Append(0).Append(',')
                         .Append(errStr).Append(',').Append(fight ? 1 : 0).Append('\n');
                }
                // MELEE FLOOR. Whatever the state flags say: in combat, the target alive and hostile, in melee
                // reach (arrived, as the trace's melee_ok, or its plate under 6 yd) and no attack key of ours
                // (melee, bow, instant) for 2.5 s -> the melee key. (G7_c02, 2026-11-14: 14.8 s with a creature
                // at 3.8-4.9 yd in front, not one key pressed, steps back and a dead-zone escape instead; the
                // fight was given up and the next one killed the character.)
                if (fight && IsLive(s) && (arrived || (plate != null && geoD > 0 && geoD < 6)) &&
                    now - Math.Max(0L, Math.Max(lastStrike, Math.Max(lastShot, lastInstant))) >= 2500)
                {
                    Tap(KeyMelee); melees++; lastStrike = now;
                    if (!floorLogged) { floorLogged = true; Console.WriteLine("  floor: nothing pressed for 2.5 s with the target in melee reach: melee"); }
                }
                // 5. A broken weapon: fighting on is hopeless.
                if (noWeapon && now - lastDrop > 2000) { result = "noweapon"; break; }
                // 6. Giving up: 20 s without damage, 45 s while in combat (it is coming, fleeing or behind us).
                if (now - lastDrop > (CombatRecently(2000) ? 45000 : 20000)) { result = shots == 0 && melees == 0 && lastBow == 0 ? "outofrange" : "nodamage"; break; }
                // Hopeless: in combat, own health under 45%, nothing of ours landed for 12 s (despite the facing
                // search). The caller retreats along the safe route if there is one.
                // (Not before blind mode has made a full round of turns: running from a creature that follows
                // only turns the back to it.)
                // Running from a caster does not help (it keeps casting): with a hostile in bow range keep
                // shooting it; "retreat" only when none is.
                if (fight && s.Php < 45 && now - lastDrop >= 12000 && (!blind || blindTurns >= 6) && bow != 1 && !keepTarget(s, now))
                {
                    double re;
                    if (FindRangedAttacker(f, plate, 3, out re) == 1)
                    {
                        Console.WriteLine("  health " + s.Php + "%: a hostile is in bow range, shooting it instead of retreating");
                        openOnNew(mana); continue;
                    }
                }
                if (fight && s.Php < 45 && now - lastDrop >= 12000 && (!blind || blindTurns >= 6) && bow != 1)
                {
                    Console.WriteLine("  health " + s.Php + "% and nothing of ours has landed for " + ((now - lastDrop) / 1000) + " s: giving this fight up");
                    result = "retreat"; break;
                }
                // Keys pressed but nothing landing for 4 s: is the action bar still on its first page? (Checked
                // once per 4 s.) Put back: the bow key may be pressed again at once. Not put back: the keys
                // do nothing, so the fight ends ("nobar").
                if ((shots > 0 || melees > 0) && now - lastDrop >= 4000 && now - lastBarCheck >= 4000)
                {
                    lastBarCheck = now;
                    if (!ActionBarReady(f))
                    {
                        if (!FixActionBarPage()) { result = "nobar"; break; }
                        lastShot = -99999;
                        continue;
                    }
                }
                // NO-EFFECT GUARD. On 2026-11-13 the character died pressing keys that did nothing (bar on the
                // wrong page) for 85 s: 10 bow and 10 skill presses, not one arrow, the target at 100%, while a
                // creature in melee took the character from 70% to 0. Whatever the cause:
                // a. Dead keys: 2 or more bow/skill presses in the last 6 s, in combat, arrows and target health
                //    unchanged over those 6 s: check the page at once, and fight in melee from now on.
                if (pass % 3 == 0) { int am = AmmoCount(f); if (am >= 0) { if (am != ammoNow) ammoChangedMs = now; ammoNow = am; ammoSeen = true; } }
                // SHOTS THAT DO NOT LEAVE. A creature behind rocks: the bow's number is white (range only), but
                // nothing fires without line of sight and it never notices (four 20 s "nodamage" fights in a
                // row, arrows=0). After 2 or more presses, out of combat (also for 1.5 s), arrows and target
                // health unchanged for 3.5 s (5 s when the arrow count cannot be read): end "noshot".
                if (fight) lastFightMs = now;
                int presses = shots + arcanes + stings + marks;
                if (presses > 0 && firstPressMs < 0) firstPressMs = now;
                if (presses >= 2 && !fight && !CombatRecently(1500))
                {
                    // (Counted from the latest bow press too: the edge-keeping walk presses again after moving.)
                    long since = Math.Max(Math.Max(Math.Max(firstPressMs, lastFightMs), Math.Max(ammoChangedMs, lastDrop)), lastShot);
                    if (now - since >= (ammoSeen ? 3500 : 5000))
                    {
                        Console.WriteLine("  nothing fired in " + ((now - since) / 100 / 10.0).ToString("0.0", Inv) + " s (no line of sight?)");
                        // Remember where its plate is for 25 s: not picked there again, by click or TAB
                        // (one creature behind stones was picked nine times in a row).
                        if (LastPlateMs >= 0 && now - LastPlateMs < 2000)
                            FarClicked.Add(new int[] { RefW / 2 + LastPlateDx, LastPlateY - 8, Environment.TickCount, 25000, 1 });
                        result = "noshot"; break;
                    }
                }
                effHist.Add(new long[] { now, shots + arcanes + stings + marks, ammoNow, s.Thp });
                while (effHist.Count > 1 && now - effHist[1][0] >= 6000) effHist.RemoveAt(0);
                if (!forceMelee && fight && effHist.Count > 1 && now - effHist[0][0] >= 6000)
                {
                    long[] old = effHist[0];
                    if (shots + arcanes + stings + marks - old[1] >= 2 && ammoNow == old[2] && s.Thp == old[3])
                    {
                        forceMelee = true; deadKeys = true;
                        Console.WriteLine("  keys have no effect (no arrow, no damage for 6 s in combat): checking the bar, melee from now on");
                        if (!ActionBarReady(Grab()) && !FixActionBarPage()) { result = "nobar"; break; }
                    }
                }
                // BLIND MODE. Under a low rock roof the camera is pushed in and every plate estimate is rubbish
                // (2026-11-13, death at the cave mouth: 85 s of melee presses, target at 100% throughout,
                // estimates jumping from 0.3 to 23.9 yd, the red text unknown, the facing search stopped after
                // one turn; steps back, closing in, a switch and bearing turns all driven by wrong estimates).
                // Certain is only this: a creature hitting the character in melee is within reach. So either
                // the selection is wrong or the facing is. Entered when, in combat, own health is down 5 or more
                // since the start / our last landing, nothing of ours landed for 6 s, and the melee key went
                // out twice (or the creature counts as arrived). Then for the rest of the fight: no estimate-
                // driven move at all; every 12 s while nothing lands the target is reset (clear, let the game
                // select the attacker, else TAB); every 1.1 s the melee key and, 1 s after the last one, a
                // +70 deg turn (same direction, no limit) until something lands; then no turns unless nothing
                // lands again for 5 s.
                // RANGED FIRST WHEN BEING HIT: in combat, own health down since the start / our last landing,
                // nothing of ours landed for 2.5 s, and the selected one is out of bow range far away (plate
                // at more than 10 yd) or has not lost health: find the one the bow reaches (at most 3
                // switches per fight, one try per 2.5 s).
                if (fight && s.Php < hpAtHit && now - lastDrop >= 2500 && rangedSwitches < 3 && now - lastRangedTry >= 2500 &&
                    ((bow == 0 && plate != null && geoD > 10) || lastHp == startHp) && !(plate != null && geoD > 0 && geoD <= 9))
                {
                    lastRangedTry = now;
                    double re = -1;
                    // Finishing: no switch away from a nearly dead target (the try counts for the 2.5 s spacing).
                    int found = keepTarget(s, now) ? 0 : FindRangedAttacker(f, plate, 3, out re);
                    if (found == 1)
                    {
                        rangedSwitches++;
                        Console.WriteLine("  ranged attacker: switched to the one at ~" + (re >= 0 ? re.ToString("0", Inv) : "?") + " yd (bow in range)");
                        openOnNew(mana); continue;
                    }
                    if (found == 2)
                    {
                        rangedSwitches++;
                        Console.WriteLine("  attacker at ~" + re.ToString("0", Inv) + " yd, in melee reach: melee");
                        St ns = Read(Grab()); startHp = lastHp = ns.Thp; lastDrop = sw.ElapsedMilliseconds; hpAtHit = ns.Php;
                        startMelee = true; armLen = true; continue;
                    }
                }
                if (!blind && fight && s.Php <= hpAtHit - 5 && now - lastDrop >= 6000 && (melees >= 2 || startMelee || arrived))
                {
                    if (BlindModeOn) blindEnter = true;
                    // Step "blind:0": one backface instead (same limits as below, at most once per 6 s).
                    else if (backfaces < 3 && now - lastBackface >= 2500 && now - lastBlindBackface >= 6000 && !(s.Php <= 35 && RetreatRunning))
                    {
                        lastBlindBackface = now;
                        backFace("nothing landing for 6 s");
                        continue;
                    }
                }
                if (blindEnter)
                {
                    blindEnter = false; blind = true; blindStart = now;
                    BlindEntries++;
                    Console.WriteLine("  blind mode: health " + hpAtHit + " -> " + s.Php + " with nothing landing for " + ((now - lastDrop) / 1000) + " s: no estimates from now on");
                    if (BlindEntries <= 2)
                    {
                        Shot("blind_" + BlindEntries + ".jpg", 0, 0, 1, 1, MaxW);
                        using (Bitmap full = GrabBitmap()) SaveRegion(full, ErrLinesRect, "blind_" + BlindEntries + "_err.png", ErrLinesRect.Width * 2, ErrLinesRect.Height * 2, true);
                    }
                    lastReset = -99999;
                }
                if (blind)
                {
                    // Step A: reset the target (at entry, then every 12 s while nothing lands).
                    // (Finishing: not while the target is nearly dead and being hit; the next reset 12 s later.)
                    if ((now - lastDrop >= 12000 && now - lastReset >= 12000 || lastReset < -9999) && keepTarget(s, now)) lastReset = now;
                    if (now - lastDrop >= 12000 && now - lastReset >= 12000 || lastReset < -9999)
                    {
                        lastReset = sw.ElapsedMilliseconds;
                        QuickDeselect();
                        bool self = false;
                        for (int w = 0; w < 25 && !self; w++) { Thread.Sleep(100); self = IsLive(Read(Grab())); }
                        if (!self) { Tap("TAB"); Thread.Sleep(300); }
                        St ns = Read(Grab());
                        Console.WriteLine("  blind: target reset: " + (self ? "the game selected the attacker" : "TAB") + (IsLive(ns) ? " (target at " + ns.Thp + "%)" : " (nothing selected)"));
                        if (IsLive(ns)) { lastHp = ns.Thp; startHp = Math.Max(startHp, ns.Thp); }
                        // Blind mode tries the bow first (it was built for melee attackers in a cave and must
                        // not trap a fight against casters).
                        if (IsLive(ns) && BowRange(Grab()) == 1) { Console.WriteLine("  blind: the target is in bow range: shooting it"); openOnNew(mana); continue; }
                        Tap("TAB"); Thread.Sleep(300);
                        { Frame tg = Grab(); if (IsLive(Read(tg)) && BowRange(tg) == 1) { Console.WriteLine("  blind: TAB found one in bow range: shooting it"); openOnNew(mana); continue; } }
                        continue;
                    }
                    bool landing = lastDrop > blindStart && now - lastDrop < 5000;
                    if (landing) { if (now - lastStrike >= 2500) { Tap(KeyMelee); melees++; lastStrike = now; } }
                    else if (now - lastBlindPress >= 1100)
                    {
                        // Step B: the search.
                        Tap(KeyMelee); melees++; lastStrike = lastBlindPress = sw.ElapsedMilliseconds;
                        if (sw.ElapsedMilliseconds - lastBlindTurn >= 1000)
                        {
                            blindTurns++;
                            Console.WriteLine("  blind: turn " + blindTurns);
                            TurnBy(70); spins++; lastBlindTurn = lastSpin = sw.ElapsedMilliseconds;
                            if (!keepTarget(s, now))
                            {
                                Tap("TAB"); Thread.Sleep(300);
                                Frame tg = Grab();
                                if (IsLive(Read(tg)) && BowRange(tg) == 1) { Console.WriteLine("  blind: TAB found one in bow range: shooting it"); openOnNew(mana); continue; }
                            }
                        }
                    }
                    long leftB = 150 - (sw.ElapsedMilliseconds - t0);
                    if (leftB > 0) Thread.Sleep((int)leftB);
                    continue;
                }
                // b. Wrong creature: in combat, own health down 8 or more since our last hit, nothing of ours
                //    landed for 10 s, and another hostile creature within 9 yd (or the selected plate not in
                //    view): select the near one, at most twice per fight. (The one exception to "no change of
                //    target": a fight kept a creature selected that never lost a point in 85 s.)
                if (fight && switchedN < 2 && s.Php <= hpAtHit - 8 && now - lastDrop >= 10000 && !keepTarget(s, now))
                {
                    Bar other = NearestHostile(f, 9, plate);
                    if (other != null || plate == null)
                    {
                        bool went = other != null && ClickPlate(other);
                        if (!went && (other == null || other.Dist < 6)) went = TabToNear();
                        switchedN++;
                        Console.WriteLine("  health " + hpAtHit + " -> " + s.Php + " with nothing landing for " + ((now - lastDrop) / 1000) + " s: " + (went ? "switched to the creature " + (other != null ? other.Dist.ToString("0.0", Inv) + " yd away" : "next to the character (TAB)") : "could NOT select a nearer creature"));
                        if (went)
                        {
                            St ns = Read(Grab());
                            lastHp = ns.Thp; startHp = ns.Thp; lastDrop = sw.ElapsedMilliseconds; hpAtHit = ns.Php;
                            effHist.Clear();
                            continue;
                        }
                    }
                }
                // 7. START: the bow key once.
                if (shots == 0 && !startMelee)
                {
                    // Once per fight, before the first arrow: face it when its plate is well off the middle.
                    // It then runs straight at the character and dies straight ahead, so the walk to the
                    // corpse is a straight line and needs no angle worked out from the picture (unreliable
                    // on slopes).
                    if (!faced && plate != null)
                    {
                        faced = true;
                        if (Math.Abs(plate.Cx * RefW / f.W - RefW / 2) > RefW / 12) { FaceTarget(); turns++; continue; }
                    }
                    // A target selected with TAB may stand beside or behind the character, its plate never in
                    // view: auto shot then flashes but cannot fire at something the character does not face,
                    // and the game shows no message the routine knows (one such fight ended "nodamage" after
                    // 20 s with plate=0 on every row). Turn to it once before the first arrow.
                    if (!faced && noPlateRun >= 2)
                    {
                        faced = true;
                        SpinToTarget(2300); spins++; lastSpin = sw.ElapsedMilliseconds;
                        continue;
                    }
                    // "standoff": a creature nearer than StandOffYd is backed away from before the first
                    // arrow (picked at 12-15 yd it arrives after one arrow; from 25-30 yd after two or three).
                    // Once per fight, only while nothing is fighting us and the plate is in view.
                    // TOO CLOSE IS NOT TOO FAR: bow out of range with the creature near (picked as too close, or
                    // its estimate under 14 yd, which is good near the character) means inside the bow's 8 yd.
                    // Never step forward then (a creep toward one at ~11 yd walked into it): back away until
                    // the bow reaches, then the normal opening. Counts as the once-per-fight stand-off.
                    // At arm's length (picked so, or estimate under 6 yd): no walking, melee at once.
                    if (bow == 0 && (ArmLengthTarget || (plate != null && geoD > 0 && geoD < 6)))
                    {
                        startMelee = true; arrived = true; armLen = true;
                        continue;
                    }
                    else if (bow == 0 && !fight && (TooCloseTarget || (plate != null && geoD >= 6 && geoD < 14)))
                    {
                        if (stoodOff) { Thread.Sleep(150); continue; }     // backed away once already: let it come
                        stoodOff = true;
                        long tookT; string earlyT;
                        string whyT = BackAway(true, mana, out tookT, out earlyT);
                        soStop = whyT;
                        bool stungT = earlyT != null;
                        standoffMs += tookT; ranMs += tookT;
                        if (earlyT == "arcane") { arcanes++; lastArcane = sw.ElapsedMilliseconds; lastInstant = lastArcane; }
                        else if (earlyT == "sting") { stings++; lastSting = sw.ElapsedMilliseconds; lastInstant = lastSting; }
                        if (whyT == "combat")
                        {
                            // It came: go on with it (startMelee as usual) when its plate is within 9 yd;
                            // otherwise something else noticed the character.
                            Frame cf = Grab(); Plate cp = SelectedPlate(cf); double cd = 99, cb;
                            if (cp != null) PlateGround(cf, cp, out cd, out cb);
                            if (cp == null || cd > 9) { result = "attacked"; break; }
                            continue;
                        }
                        if (stungT && BowRange(Grab()) == 1) { Thread.Sleep(200); Tap(KeyRanged); shots++; lastShot = sw.ElapsedMilliseconds; continue; }
                        Thread.Sleep(250);
                        continue;
                    }
                    if (bow == 1 && StandOffYd > 0 && !stoodOff && !fight && !CombatRecently(1500) && plate != null && geoD > 0 && geoD < StandOffYd)
                    {
                        stoodOff = true;
                        long st = sw.ElapsedMilliseconds;
                        long tookB; string earlyB;
                        string whyB = BackAway(false, mana, out tookB, out earlyB);
                        soStop = whyB;
                        bool stungB = earlyB != null;
                        if (earlyB == "arcane") { arcanes++; lastArcane = sw.ElapsedMilliseconds; lastInstant = lastArcane; }
                        else if (earlyB == "sting") { stings++; lastSting = sw.ElapsedMilliseconds; lastInstant = lastSting; }
                        bool needFwd = whyB == "edge";
                        if (needFwd)
                        {
                            // Backed out of bow range: step forward until it reaches on TWO looks 120 ms apart
                            // (at most 0.9 s), so it does not stop right on the flickering edge.
                            long ft = sw.ElapsedMilliseconds;
                            int okLooks = 0;
                            Down(KeyForward);
                            try { while (sw.ElapsedMilliseconds - ft < 900) { Thread.Sleep(120); if (BowRange(Grab()) == 1) { if (++okLooks >= 2) break; } else okLooks = 0; } }
                            finally { Up(KeyForward); }
                        }
                        long tookS = sw.ElapsedMilliseconds - st;
                        standoffMs += tookS; ranMs += tookS;
                        // (No instant goes out on this kind of stand-off any more; kept for safety.)
                        if (stungB && whyB != "combat" && BowRange(Grab()) == 1) { Thread.Sleep(200); Tap(KeyRanged); shots++; lastShot = sw.ElapsedMilliseconds; continue; }
                        Thread.Sleep(250);
                        continue;
                    }
                    if (bow == 1)
                    {
                        // Hunter's Mark first (does not start combat): then hold the opening for the global
                        // cooldown (1.5 s) or until something starts a fight.
                        if (KeyMark != null && !markDone && mana >= 12 && !fight)
                        {
                            markDone = true;
                            Tap(KeyMark); marks++; lastInstant = now;
                            long mt = sw.ElapsedMilliseconds;
                            while (sw.ElapsedMilliseconds - mt < 1500) { Thread.Sleep(100); if (InCombat(Grab())) break; }
                            continue;
                        }
                        // The opening instant, then the bow key (auto shot) in the same pass. ARCANE FIRST: opened
                        // at 14-23 yd the sting went out and the creature was in melee before the global cooldown
                        // ended, so the 25-damage Arcane never fired, and a 15 s poison is mostly wasted on a
                        // creature that dies in 6-10 s. Serpent Sting only when Arcane is not set. (Not when an
                        // instant already went out while backing away.)
                        if (arcanes == 0 && stings == 0)
                        {
                            if (KeyArcane != null && mana >= 7) { Tap(KeyArcane); arcanes++; lastArcane = now; lastInstant = now; Thread.Sleep(120); }
                            else if (KeyArcane == null && KeySting != null && mana >= 25) { Tap(KeySting); stings++; lastSting = now; lastInstant = now; Thread.Sleep(120); }
                        }
                        Tap(KeyRanged); shots++; lastShot = now;
                    }
                    else if (bow == 0 && (now - lastTooClose < 2000 || (fight && (plate == null || geoD <= 9)))) { startMelee = true; arrived = true; }
                    // In combat with the selected one far off and out of range: someone else is attacking. No
                    // walking toward this one; the ranged-attacker check above finds the attacker.
                    else if (bow == 0 && fight) { }
                    else if (bow == 0)
                    {
                        // Too far: the owner's short step, until the bow's number turns white. With "creep" and
                        // a creature picked for it, a longer creep; it stops when something notices the character
                        // (combat), when it leaves the post's radius, or when the plate is gone for 3 looks.
                        bool creeping = CreepMs > 0 && CreepTarget;
                        long budget = creeping ? CreepMs : (NoApproach ? 700 : 3000);
                        if (stepMs >= budget || (creeping && BeyondPost()))
                        {
                            if (creeping) SetCreepBan(60000);
                            result = "outofrange"; break;
                        }
                        if (creeping)
                        {
                            long tookC;
                            string why = ForwardUntilBow(budget - stepMs, true, out tookC);
                            stepMs += tookC; ranMs += tookC; creepMs += tookC;
                            // Something noticed the character on the way: do not go on with the far one (the
                            // next pass would treat it as arrived). Hunt's in-combat branch takes over.
                            if (why == "combat") { result = "attacked"; break; }
                            // Another creature near: stop; the next pick takes the near one first. Short ban.
                            if (why == "near") { Console.WriteLine("  creep: another creature is near, stopping"); SetCreepBan(15000); result = "outofrange"; break; }
                            Thread.Sleep(200);
                            if (why != "bow" && stepMs >= budget && BowRange(Grab()) != 1) { SetCreepBan(60000); result = "outofrange"; break; }
                            continue;
                        }
                        int b2 = 0;
                        long st = sw.ElapsedMilliseconds;
                        Down(KeyForward);
                        try
                        {
                            while (stepMs + (sw.ElapsedMilliseconds - st) < budget)
                            {
                                Thread.Sleep(60);
                                Frame sf = Grab();
                                if (!ExpectedCharacter(sf)) break;
                                b2 = BowRange(sf);
                                if (b2 == 1) break;
                            }
                        }
                        finally { Up(KeyForward); }
                        long took = sw.ElapsedMilliseconds - st;
                        stepMs += took; ranMs += took;
                        Thread.Sleep(200);
                        if (b2 != 1 && stepMs >= budget && BowRange(Grab()) != 1) { result = "outofrange"; break; }
                        continue;
                    }
                    else
                    {
                        // Unreadable: wait up to 1.5 s for a reading, then press it once anyway.
                        if (unreadSince < 0) unreadSince = now;
                        if (now - unreadSince >= 1500) { Tap(KeyRanged); shots++; lastShot = now; }
                    }
                }
                // After a step back: ONE press as soon as the bow reaches again, without the usual waits.
                else if (bowFree && bow == 1 && !autoShot && now - lastTooClose >= 600)
                {
                    Tap(KeyRanged); shots++; lastShot = now; bowFree = false;
                    // Arcane Shot as well when it is ready (it does not stop auto shot).
                    if (KeyArcane != null && now - lastInstant >= 1600 && now - lastArcane >= 6300 && mana >= 7)
                    {
                        Thread.Sleep(120); Tap(KeyArcane); arcanes++; lastArcane = now; lastInstant = now;
                    }
                }
                // 8. RANGED after the first press: again only when auto shot has really stopped.
                else if (shots > 0 && bow == 1 && !autoShot && now - lastDrop >= 3500 && now - lastShot >= 4000 && now - lastTooClose >= 2500)
                {
                    Tap(KeyRanged); shots++; lastShot = now;
                }
                // EDGE KEEPING. A creature standing at the very edge of bow range: the first arrow went out with
                // the number white, a second later it was red again and stayed red for 9 s; auto shot armed,
                // nothing fired, the character just stood. So: bow out of range, nothing has landed yet,
                // nothing fighting us, no "too close": after 0.7 s walk forward until the bow reaches (at most
                // 1.5 s per episode, 3 episodes per fight), then press the bow key again at once.
                if (shots > 0 && bow == 0 && !fight && !CombatRecently(1500) && now - lastTooClose >= 2500 && lastHp == startHp && edgeWalks < 3)
                {
                    if (edgeSince < 0) edgeSince = now;
                    if (now - edgeSince >= 700)
                    {
                        edgeSince = -1; edgeWalks++;
                        long tookE;
                        string why = ForwardUntilBow(1500, false, out tookE);
                        edgeMs += tookE; ranMs += tookE;
                        if (why == "combat") { result = "attacked"; break; }
                        Thread.Sleep(150);
                        if (arcanes == 0 && stings == 0)
                        {
                            if (KeyArcane != null && mana >= 7) { Tap(KeyArcane); arcanes++; lastArcane = now; lastInstant = now; Thread.Sleep(120); }
                            else if (KeyArcane == null && KeySting != null && mana >= 25) { Tap(KeySting); stings++; lastSting = now; lastInstant = now; Thread.Sleep(120); }
                        }
                        Tap(KeyRanged); shots++; lastShot = sw.ElapsedMilliseconds;
                        continue;
                    }
                }
                else edgeSince = -1;
                // Measuring: the distance at the first arrow (this pass's plate).
                if (shots > 0 && !openedSet) { openedSet = true; openedAt = plate != null ? geoD : -1; }
                // The instants on a later pass (not the pass of a bow press), while the bow reaches and the
                // creature has not arrived: Arcane Shot every 6.3 s; Serpent Sting as described below (Arcane
                // first when both are ready). 1.6 s after the previous instant (global cooldown).
                if (shots > 0 && lastShot != now && bow == 1 && !arrived && s.Thp > 0 && now - lastInstant >= 1600)
                {
                    if (KeyArcane != null && now - lastArcane >= 6300 && mana >= 7) { Tap(KeyArcane); arcanes++; lastArcane = now; lastInstant = now; }
                    // With Arcane set the sting is a follow-up: once per fight, and only on a creature with more
                    // than 40% health left. Without Arcane: again every 15.5 s, as before.
                    else if (KeySting != null && mana >= 25 && (KeyArcane != null ? stings == 0 && s.Thp > 40 : now - lastSting >= 15500)) { Tap(KeySting); stings++; lastSting = now; lastInstant = now; }
                }
                // 9. MELEE once it has arrived. The routine was first written for a creature that walks right up
                // to the character (what the recording of the owner showed). On 2026-11-12 a caster stopped
                // 5-7 yards away after the first arrow: too near for the bow, too far for melee, its plate out
                // of view (beside or behind). "Target too close" showed for 36 s, the attack key was pressed
                // 15 times, its glow never seen, nothing landed and 39% health went while the character stood
                // still (the owner asked why it did not move). So, agreed with the owner: when "too close"
                // lasts and nothing of ours lands, MOVE: turn to it if it is out of view, step back to where
                // the bow works again; if it just follows, close in and fight it in melee.
                // The melee key (2) is used, not the attack key: "2" reliably started the melee attack in the
                // helper's earlier fights and pressing it again never switched it off; the attack key is a
                // toggle, and its glow was never seen in the failed fight.
                if (arrived) { if (arrivedSince < 0) arrivedSince = now; }
                else { arrivedSince = -1; turnedEpisode = false; }
                // 10. FACING, driven by the game's message, before anything else. In the cave the ceiling
                // pushes the camera in close behind the character; a creature BEHIND or beside it then has its
                // plate near the middle of the picture, and the flat-ground estimate reads "a few yards ahead"
                // (2026-11-13, death: six turns of -3..-7 deg while the game kept saying "wrong way", 40 s of
                // melee presses, nothing landed). So near the character the plate bearing is trusted only when
                // it is large and has not just failed; otherwise a blind search: 80 deg turns, same direction,
                // one per message (at least 900 ms apart), up to 6, until something lands or the message has
                // been gone for 2 s. At most 3 searches per fight.
                if (searchOn && (lastDrop > searchStart || now - lastFacingMsg >= 2000 || searchTurns >= 6)) searchOn = false;
                if (searchOn)
                {
                    if (facing && now - lastSearchTurn >= 900)
                    {
                        searchTurns++;
                        Console.WriteLine("  facing search: turn " + searchTurns + " (the estimate said " + searchEst + ", the game still says wrong way)");
                        TurnBy(80); spins++; lastSearchTurn = lastSpin = sw.ElapsedMilliseconds;
                        continue;
                    }
                }
                else if (facing)
                {
                    bool startSearch = false;
                    if (plate != null)
                    {
                        if (Math.Abs(geoB) < 25 || now - lastBearingTurn < 4000) startSearch = true;
                        else if (now - lastSpin >= 2500)
                        {
                            TurnToSelected(plate, geoB, "the game says facing/wrongway"); spins++;
                            lastSpin = lastBearingTurn = sw.ElapsedMilliseconds;
                            continue;
                        }
                    }
                    else
                    {
                        if (spinFacingAt >= 0 && now - spinFacingAt >= 1500 && now - spinFacingAt < 5000) startSearch = true;
                        else if (now - lastSpin >= 2500)
                        {
                            SpinToTarget(2300); spins++; lastSpin = spinFacingAt = sw.ElapsedMilliseconds;
                            continue;
                        }
                    }
                    // Backface first (melee fight: arrived / melee start / plate under 10 yd or not in view).
                    // The 80 deg search only after a backface ended "still wrong way" or the 3 are used up;
                    // inside the 2500 ms spacing after another outcome: wait. Not while a retreat walk runs
                    // with health at 35% or under.
                    bool bfNear = arrived || startMelee || plate == null || (geoD > 0 && geoD < 10);
                    bool bfAllowed = startSearch && bfNear && backfaces < 3 && !(s.Php <= 35 && RetreatRunning);
                    if (bfAllowed && now - lastBackface >= 2500)
                    {
                        string bfEst = plate != null ? geoB.ToString("0", Inv) + " deg" : "nothing (plate not in view)";
                        if (backFace("the estimate said " + bfEst) != "still wrong way") continue;
                        now = sw.ElapsedMilliseconds;
                    }
                    else if (bfAllowed && lastBfOutcome != "still wrong way") startSearch = false;
                    if (startSearch && searches < 3)
                    {
                        searchOn = true; searches++; searchTurns = 1; searchStart = now;
                        searchEst = plate != null ? geoB.ToString("0", Inv) + " deg" : "nothing (plate not in view)";
                        Console.WriteLine("  facing search: turn 1 (the estimate said " + searchEst + ", the game still says wrong way)");
                        TurnBy(80); spins++; lastSearchTurn = lastSpin = sw.ElapsedMilliseconds;
                        continue;
                    }
                }
                // The message can be missed: arrived, in combat, own health down 6 or more since our last hit,
                // nothing landed for 6 s, no search running: one blind search.
                else if (arrived && fight && !silentSearch && searches < 3 && s.Php <= hpAtHit - 6 && now - lastDrop >= 6000)
                {
                    silentSearch = true; searchOn = true; searches++; searchTurns = 1; searchStart = now; lastFacingMsg = now;
                    searchEst = "no message seen";
                    Console.WriteLine("  facing search: turn 1 (health falling, nothing landing, no message seen)");
                    TurnBy(80); spins++; lastSearchTurn = lastSpin = sw.ElapsedMilliseconds;
                    continue;
                }
                bool facingBusy = searchOn || now - lastFacingMsg < 2000;
                // DEAD-ZONE ESCAPE. Seers that attack first stop at 6-8 yd: inside the bow's dead zone (under 8
                // yd), not hugging the character (melee attackers stand at 2-4.5 yd). Melee there took 20-24 s
                // and 30-35% health; opened with the bow, the same fights took 5-9 s with no health lost. So:
                // melee, plate in view at 5.5 yd or more, bow out of range: walk backwards (at most 1.5 s)
                // until the bow reaches on two looks, then the opening. If it followed (still under 8 yd and
                // out of range), melee as before and no further try this fight. At most 2 per fight, 4 s apart.
                if (arrived && plate != null && geoD >= 5.5 && bow == 0 && escapes < 2 && !escapeFollowed && now - lastEscape >= 4000)
                {
                    escapes++;
                    long et = sw.ElapsedMilliseconds;
                    int okLooks = 0, gone = 0;
                    Down("S");
                    try
                    {
                        while (sw.ElapsedMilliseconds - et < 1500)
                        {
                            Thread.Sleep(120);
                            Frame ef = Grab();
                            if (!ExpectedCharacter(ef)) break;
                            if (SelectedPlate(ef) == null) { if (++gone >= 3) break; } else gone = 0;
                            if (BowRange(ef) == 1) { if (++okLooks >= 2) break; } else okLooks = 0;
                        }
                    }
                    finally { Up("S"); }
                    long took = sw.ElapsedMilliseconds - et;
                    ranMs += took; lastEscape = sw.ElapsedMilliseconds;
                    Frame af = Grab();
                    if (BowRange(af) == 1)
                    {
                        Console.WriteLine("  dead zone: stepped back " + took + " ms, bow in range");
                        // Leave the melee state (as after a back-away) and open with the bow.
                        startMelee = false; armLen = false; forceMelee = false; closeIn = false; arrivedSince = -1; lastTooClose = -99999;
                        long tn = sw.ElapsedMilliseconds;
                        if (KeyArcane != null && mana >= 7 && tn - lastArcane >= 6300) { Tap(KeyArcane); arcanes++; lastArcane = lastInstant = tn; Thread.Sleep(120); }
                        Tap(KeyRanged); shots++; lastShot = sw.ElapsedMilliseconds;
                        continue;
                    }
                    Plate ep = SelectedPlate(af); double ed = -1, eb;
                    if (ep != null) PlateGround(af, ep, out ed, out eb);
                    if (ep == null || ed < 8) escapeFollowed = true;
                    Console.WriteLine("  dead zone: stepped back " + took + " ms, it followed");
                    continue;
                }
                if (arrived)
                {
                    // The first melee press of this arrival. (The branch below presses only while something
                    // lands within 3 s, counted from the fight's start before the first landing; a fight that
                    // spent its first 3 s on a potion and a turn arrived with that window gone and never
                    // pressed the key at all.)
                    if (lastStrike < arrivedSince && now - lastStrike >= 2500) { Tap(KeyMelee); melees++; lastStrike = now; }
                    // Proactive turn: the plate is in view but well to the side (|bearing| > 60) and nothing of
                    // ours has landed for 1.5 s: turn by its ground bearing without waiting for the red text.
                    if (!searchOn && plate != null && Math.Abs(geoB) > 60 && now - lastDrop >= 1500 && now - lastSpin >= 2500)
                    {
                        TurnToSelected(plate, geoB, "beside the character"); spins++; lastSpin = sw.ElapsedMilliseconds;
                        continue;
                    }
                    if (now - lastDrop < 3000)
                    {
                        // Something of ours is landing: just keep the melee going.
                        if (now - lastStrike >= 2500) { Tap(KeyMelee); melees++; lastStrike = now; }
                    }
                    // (Not while a facing search runs or the facing message was seen in the last 2 s: stepping
                    // back from a creature that is merely behind the character only wastes time.)
                    else if (!facingBusy && now - lastDrop >= 1500 && now - arrivedSince >= 1500 && now - lastMove >= 1200)
                    {
                        Plate tp = plate;
                        bool offView = tp == null || Math.Abs(tp.Cx * RefW / f.W - RefW / 2) > RefW / 6 || Math.Abs(geoB) > 60;
                        if (offView && !turnedEpisode && now - lastSpin >= 3000)
                        {
                            // a. Turn to it first: the turn alone may be all that was missing.
                            turnedEpisode = true;
                            TurnToSelected(tp, geoB, "nothing landing"); spins++; lastSpin = sw.ElapsedMilliseconds;
                            continue;
                        }
                        if (backOffs < 2 && !closeIn)
                        {
                            // b. Step back (the character keeps facing it) to where the bow works again.
                            long mt = sw.ElapsedMilliseconds;
                            Hold("S", 900); backOffs++;
                            Thread.Sleep(250);
                            ranMs += sw.ElapsedMilliseconds - mt; lastMove = sw.ElapsedMilliseconds;
                            bowFree = true;
                            Console.WriteLine("  too close and nothing landing: stepped back (" + backOffs + ")");
                            continue;
                        }
                        // c. Two steps back did not help: it follows. Close in and fight it in melee.
                        if (!closeIn) { closeIn = true; Console.WriteLine("  it follows: closing in for melee"); }
                        if (now - lastStrike >= 2500) { Tap(KeyMelee); melees++; lastStrike = now; }
                        if (now - lastDrop >= 2500 && closeSteps < 6)
                        {
                            long mt = sw.ElapsedMilliseconds;
                            Hold(KeyForward, 300); closeSteps++;
                            ranMs += sw.ElapsedMilliseconds - mt; lastMove = sw.ElapsedMilliseconds;
                        }
                    }
                }
                // After the first arrow: nothing landing, not arrived, plate out of view: it is beside or
                // behind the character, where auto shot cannot fire and no red message says so (same reason
                // as the turn before the first arrow). Turn to it, at most 3 times per fight.
                if (!facing && !searchOn && shots > 0 && now - lastDrop >= 3000 && !arrived && plate == null && now - lastSpin >= 3000 && lookSpins < 3)
                {
                    SpinToTarget(2300); spins++; lookSpins++; lastSpin = sw.ElapsedMilliseconds;
                    continue;
                }
                // 11. No change of target here, ever. 12. Pace: about 150 ms per pass.
                long left = 150 - (sw.ElapsedMilliseconds - t0);
                if (left > 0) Thread.Sleep((int)left);
            }
        }
        Frame fEnd = Grab();
        s = Read(fEnd);
        int ammo1 = AmmoCount(fEnd);
        // (The new fields go before " thp": the statistics scripts expect "thp A->B | php=" at the end.)
        string extra = (creepMs > 0 ? " creep_ms=" + creepMs : "") + (edgeMs > 0 ? " edge_ms=" + edgeMs : "") +
                       (deadKeys ? " deadkeys=1" : "") + (switchedN > 0 ? " switched=" + switchedN : "") + (standoffMs > 0 ? " standoff_ms=" + standoffMs : "") + (soStop != null ? " so_stop=" + soStop : "") +
                       " opened=" + (openedAt > 0 ? openedAt.ToString("0.0", Inv) : "?") + " arrows=" + (ammo0 >= 0 && ammo1 >= 0 ? (ammo0 - ammo1).ToString(Inv) : "?") +
                       (KeyArcane != null || KeySting != null || KeyMark != null ? " arcane=" + arcanes + " sting=" + stings + " mark=" + marks : "") +
                       " mana=" + mana0 + "->" + PlayerMana(fEnd);
        Console.WriteLine("kill result=" + result + " ms=" + sw.ElapsedMilliseconds + " shots=" + shots + " melee=" + melees +
                          " ran_ms=" + ranMs + " turns=" + turns + " spins=" + spins + " simple=1" + (backOffs > 0 ? " backoffs=" + backOffs : "") + (closeIn ? " closein=1" : "") + extra + (blind ? " blind=1" : "") + (escapes > 0 ? " escape=" + escapes : "") + (backfaces > 0 ? " backface=" + backfaces : "") + (potions > 0 ? " potions=" + potions : "") +
                          (finishExtended ? " finish_ext=1" : "") + (finishHolds > 0 ? " finish_hold=" + finishHolds : "") + (lowRetreat ? " lowhp_retreat=1" : "") + " thp " + startHp + "->" + (s.Target ? s.Thp : 0) + " | " + s);
        // Blind mode goes on in the next call when this one ended without a kill while still in combat.
        if (blind && result != "gone" && result != "dead" && CombatRecently(1500)) { BlindCarry = true; BlindCarryTick = Environment.TickCount; }
        TooCloseTarget = false; ArmLengthTarget = false;     // belongs to this pick only (a later TAB or fight-back target is not one)
        if (firstKey == 0) { if (shots > 0 && melees == 0) firstKey = 1; else if (melees > 0) firstKey = 2; }
        LastFightRangedOpen = firstKey == 1;
        LastKillMelee = melees; LastKillShots = shots; LastKillMs = (int)sw.ElapsedMilliseconds; LastKillStartHp = startHp;
        // Keep the course of every fight that went badly, as Kill does.
        bool bad = (result != "gone" && result != "dead") || sw.ElapsedMilliseconds > 20000 || s.Php < php0 - 33;
        if (bad && TraceFiles < 40)
        {
            TraceFiles++;
            string tn = "fight_trace_" + TraceFiles + "_" + result + ".csv";
            try { File.WriteAllText(Path.Combine(OutDir, tn), trace.ToString()); Console.WriteLine("  fight went badly (health " + php0 + " -> " + s.Php + "): course saved in " + tn); } catch { }
        }
        DeathPlateY = LastPlateY; DeathPlateAgeMs = LastPlateMs < 0 ? -1 : (int)(LastAliveMs - LastPlateMs);
        DeathRangedOk = LastRangedOk; DeathMeleeOk = LastMeleeOk;
        DeathSinceFirstHitMs = firstHitMs < 0 ? -1 : (int)(LastAliveMs - firstHitMs);
        DeathSincePlateMs = firstPlateMs < 0 || firstPlateMs - firstFrameMs < 500 ? -1 : (int)(LastAliveMs - firstPlateMs);
        DeathSinceMinRangeMs = minRangeMs < 0 ? -1 : (int)(LastAliveMs - minRangeMs);
        LastGeoAgeAtDeath = LastGeoD < 0 ? -1 : (int)(LastAliveMs - LastGeoMs);
        DeathGeoD = LastGeoD; DeathGeoB = LastGeoB; DeathTick = Environment.TickCount;
        if (result == "gone" || result == "dead")
            Console.WriteLine("  death place: dist=" + DeathGeoD.ToString("0.0", Inv) + " yd bearing=" + DeathGeoB.ToString("0", Inv) + " deg, seen " + LastGeoAgeAtDeath + " ms before death");
        if (result == "gone" || result == "dead")
            Console.WriteLine("  death: plateY=" + DeathPlateY + " plateAge=" + DeathPlateAgeMs + " ranged=" + (DeathRangedOk ? "ok" : "far") + " melee=" + (DeathMeleeOk ? "ok" : "far") + " sinceFirstHit=" + DeathSinceFirstHitMs + " ran_ms=" + ranMs +
                              " sincePlate=" + DeathSincePlateMs + " sinceMinRange=" + DeathSinceMinRangeMs + " shotAt=" + (lastShot < 0 ? -1 : lastShot));
        return result;
    }

    // ESC clears the target, but with nothing left to close it opens the game menu. The target frame keeps
    // fading for a moment after it is cleared, so require it on two reads apart before pressing ESC.
    // Note: if a loot window is open, ESC closes that window first and the target stays.
    static bool ClearTarget()
    {
        if (!TargetPresent(Grab())) return false;
        Thread.Sleep(600);
        if (!TargetPresent(Grab())) return false;
        Tap("ESC"); Thread.Sleep(700);
        return true;
    }

    // Drop the current selection (a creature that is not going to be fought) without leaving the game menu
    // open: ClearTarget guards against it, but if the frame faded just as ESC went out the menu opens, and
    // with the menu up every later key and click goes to it. So check for it and close it.
    static void Deselect()
    {
        ClearTarget();
        Frame f = Grab();
        if (GameMenuShown(f))
        {
            Click(0.5, 0.668, false); Thread.Sleep(700);
            Console.WriteLine("  deselect: the game menu had opened; closed it");
        }
    }

    // ---------------------------------------------------------------- Name templates
    sealed class Tpl { public string Name; public int W, H; public int[] Px; }

    static string TplDir() { return Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "templates"); }

    static void SaveNameTpl(string name)
    {
        Directory.CreateDirectory(TplDir());
        using (Bitmap full = GrabBitmap())
            SaveRegion(full, TargetNameRect, Path.Combine(TplDir(), "name_" + name + ".png"), TargetNameRect.Width, TargetNameRect.Height, true);
        Console.WriteLine("savetpl name_" + name + ".png");
    }

    static List<Tpl> LoadNameTpls()
    {
        List<Tpl> list = new List<Tpl>();
        if (!Directory.Exists(TplDir())) return list;
        foreach (string p in Directory.GetFiles(TplDir(), "name_*.png"))
        {
            using (Bitmap b = new Bitmap(p))
            using (Bitmap c = b.Clone(new Rectangle(0, 0, b.Width, b.Height), PixelFormat.Format32bppArgb))
            {
                Tpl t = new Tpl();
                t.Name = Path.GetFileNameWithoutExtension(p).Substring(5);
                t.W = c.Width; t.H = c.Height; t.Px = new int[t.W * t.H];
                BitmapData d = c.LockBits(new Rectangle(0, 0, t.W, t.H), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                try { Marshal.Copy(d.Scan0, t.Px, 0, t.Px.Length); } finally { c.UnlockBits(d); }
                list.Add(t);
            }
        }
        return list;
    }

    // Name check by the GLYPHS (step "nameink:1", default). The strip behind the name is see-through: the
    // old whole-strip colour difference was constant in the dark cave but came out at 17 (limit 16) in
    // daylight at the temple ruins, and listed creatures were skipped five times in 7 minutes. Now only the
    // name's yellow ink is compared (r >= 190, g >= 150, b <= 110, r >= g; outline and shadow are dark):
    // distance = 100 * (1 - |A and B| / |A or B|), best of +-1 px shifts; under 40 ink pixels = 255.
    // Measured on all templates and the saved unknown strips: the same name 0-12, different names 55-90;
    // but a near twin came later: ambusher and convert (seven characters, five the same, centred alike)
    // are 33 apart, and an ambusher was taken for a convert under the first limit, 35. Limit now 22: above
    // the worst same-name pair (12, a daylight brute against the cave template), below the twins (33).
    // Two templates of different names both under the limit: refused as ambiguous.
    // The strip's colour is a separate test (NameStripKind): only red (hostile) and yellow (neutral) count.
    static bool NameByInk = true;
    const int NameInkMaxDist = 22;
    static bool TargetInk(int c) { int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255; return r >= 190 && g >= 150 && b <= 110 && r >= g; }
    // The live strip as pixels (reference size only; null otherwise).
    static int[] StripPixels(Frame f, int w, int h)
    {
        int x0 = TargetNameRect.X, y0 = TargetNameRect.Y;
        if (f.W != RefW || f.H != RefH || x0 + w > f.W || y0 + h > f.H) return null;
        int[] p = new int[w * h];
        for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) p[y * w + x] = f.Px[(y0 + y) * f.W + x0 + x];
        return p;
    }
    static int InkDist(int[] live, int lw, int lh, Tpl t)
    {
        int na = 0, nb = 0;
        bool[] a = new bool[lw * lh], b = new bool[t.W * t.H];
        for (int i = 0; i < a.Length; i++) if (a[i] = TargetInk(live[i])) na++;
        for (int i = 0; i < b.Length; i++) if (b[i] = TargetInk(t.Px[i])) nb++;
        if (na < 40 || nb < 40) return 255;
        double best = 100;
        for (int dy = -1; dy <= 1; dy++)
            for (int dx = -1; dx <= 1; dx++)
            {
                int both = 0, either = 0;
                for (int y = 0; y < lh; y++)
                    for (int x = 0; x < lw; x++)
                    {
                        int yy = y + dy, xx = x + dx;
                        bool av = a[y * lw + x], bv = yy >= 0 && yy < t.H && xx >= 0 && xx < t.W && b[yy * t.W + xx];
                        if (av || bv) either++; if (av && bv) both++;
                    }
                // (Template ink that falls outside the live strip after the shift counts as not matched.)
                if (either > 0) best = Math.Min(best, 100.0 * (1 - (double)both / Math.Max(either, Math.Max(na, nb))));
            }
        return (int)Math.Round(best);
    }
    // Colour of the strip behind the name, from the median of its non-ink, non-dark pixels:
    //   red    = hostile        (templates (72..118, 15..57, 13..32); daylight unknown strips up to (131, 65, 39))
    //   yellow = neutral        (bee/fox templates (68..101, 67..95, 12..15))
    //   grey   = tapped by another player ((53..88, 53..81, 43..56))
    //   blue   = friendly / a player ((14..39, 13..31, 58..74))
    static string StripKind(int[] px)
    {
        List<int> rs = new List<int>(), gs = new List<int>(), bs = new List<int>();
        foreach (int c in px)
        {
            if (TargetInk(c)) continue;
            int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
            if (Math.Max(r, Math.Max(g, b)) < 40) continue;      // outline and shadow
            rs.Add(r); gs.Add(g); bs.Add(b);
        }
        if (rs.Count < 50) return "other";
        rs.Sort(); gs.Sort(); bs.Sort();
        int mr = rs[rs.Count / 2], mg = gs[gs.Count / 2], mb = bs[bs.Count / 2];
        if (mr >= mg + 30 && mr >= mb + 40) return "red";
        if (Math.Abs(mr - mg) <= 20 && mr >= mb + 40) return "yellow";
        if (mb >= mr + 15 && mb >= mg + 10) return "blue";
        if (Math.Max(mr, Math.Max(mg, mb)) - Math.Min(mr, Math.Min(mg, mb)) <= 40) return "grey";
        if (mg >= mr + 20 && mg >= mb + 20) return "green";
        return "other";
    }
    // Title of an open NPC window (merchant): the yellow name in the window's title bar at the top left,
    // about x 193..311, y 156..169 for the weapon merchant at 44.8,44.3. The box leaves room for longer names. Compared by the
    // yellow ink like the target name: 1.00 = the same title, 0 = nothing in common; -1 = no template or
    // not the reference size.
    static readonly Rectangle WinTitleRect = new Rectangle(130, 150, 260, 24);
    static double WinTitleMatch(Frame f, string tplPath)
    {
        if (f.W != RefW || f.H != RefH || !File.Exists(tplPath)) return -1;
        int tw, th; int[] tp = LoadPng(tplPath, out tw, out th);
        if (tw != WinTitleRect.Width || th != WinTitleRect.Height) return -1;
        double best = 0;
        for (int dy = -1; dy <= 1; dy++)
            for (int dx = -1; dx <= 1; dx++)
            {
                int both = 0, either = 0;
                for (int y = 0; y < th; y++)
                    for (int x = 0; x < tw; x++)
                    {
                        int lx = WinTitleRect.X + x + dx, ly = WinTitleRect.Y + y + dy;
                        bool l = TargetInk(f.At(lx, ly)), t = TargetInk(tp[y * tw + x]);
                        if (l || t) either++; if (l && t) both++;
                    }
                if (either > 0) best = Math.Max(best, (double)both / either);
            }
        return best;
    }
    static string NameFamily(string n) { return n.TrimEnd('0', '1', '2', '3', '4', '5', '6', '7', '8', '9'); }
    static string NameStripKind(Frame f)
    {
        int[] p = StripPixels(f, TargetNameRect.Width, TargetNameRect.Height);
        return p == null ? "other" : StripKind(p);
    }

    // Distance between the live name strip and a template: glyph distance (NameByInk), else the old mean
    // absolute colour difference per channel (0 = identical).
    static int TplDiff(Frame f, Tpl t)
    {
        int x0 = TargetNameRect.X, y0 = TargetNameRect.Y;
        if (x0 + t.W > f.W || y0 + t.H > f.H) return 255;
        if (NameByInk)
        {
            int[] live = StripPixels(f, t.W, t.H);
            return live == null ? 255 : InkDist(live, t.W, t.H, t);
        }
        long sum = 0;
        for (int y = 0; y < t.H; y++)
            for (int x = 0; x < t.W; x++)
            {
                int a = f.Px[(y0 + y) * f.W + x0 + x], b = t.Px[y * t.W + x];
                sum += Math.Abs(((a >> 16) & 255) - ((b >> 16) & 255)) + Math.Abs(((a >> 8) & 255) - ((b >> 8) & 255)) + Math.Abs((a & 255) - (b & 255));
            }
        return (int)(sum / (3L * t.W * t.H));
    }

    static string MatchName(Frame f, List<Tpl> tpls, out int best)
    {
        best = 255; string who = null;
        int second = 255; string secondWho = null;
        foreach (Tpl t in tpls)
        {
            int d = TplDiff(f, t);
            if (d < best) { second = best; secondWho = who; best = d; who = t.Name; }
            else if (d < second) { second = d; secondWho = t.Name; }
        }
        if (!NameByInk) return best <= NameTplMaxDiff ? who : null;
        // A grey (tapped) or blue (friendly/player) strip is never taken, whatever the glyphs say.
        string kind = NameStripKind(f);
        if (kind != "red" && kind != "yellow") return null;
        if (best > NameInkMaxDist) return null;
        // Two different names both under the limit (name family = template name without a trailing digit).
        if (second <= NameInkMaxDist && secondWho != null && NameFamily(secondWho) != NameFamily(who))
        {
            Console.WriteLine("  name ambiguous: " + who + " " + best + " and " + secondWho + " " + second + ": not taken");
            return null;
        }
        return who;
    }

    // ---------------------------------------------------------------- Loot and hunt
    // Signature of the bottom three chat lines: where loot text is, and how much loot-green there is at
    // the start of those lines. Only the exact text colours count. The chat background is see-through,
    // and "any bright pixel" changed whenever the character ran or turned, which was read as a new
    // loot line (a kill was reported looted when it was not).
    sealed class ChatSig { public bool[] Mask; public int Count; public int Green; public int GreenBottom; }

    const int LootGreen = 0x00AA00;     // "You receive loot" text

    // Item name colours by quality: poor, common, uncommon, rare, epic.
    static bool IsItemNameColour(int c)
    {
        return c == 0x9D9D9D || c == 0xFFFFFF || c == 0x1EFF00 || c == 0x0070DD || c == 0xA335EE;
    }

    static ChatSig ReadChat(Frame f)
    {
        Rectangle rc = ChatBottomRect;
        ChatSig sig = new ChatSig(); sig.Mask = new bool[rc.Width * rc.Height];
        for (int y = 0; y < rc.Height; y++)
            for (int x = 0; x < rc.Width; x++)
            {
                int c = f.At(f.SX(rc.Left + x), f.SY(rc.Top + y));
                bool green = c == LootGreen;
                if (green || IsItemNameColour(c)) { sig.Mask[y * rc.Width + x] = true; sig.Count++; }
                if (green && x < 260)
                {
                    sig.Green++;
                    if (y >= rc.Height - 25) sig.GreenBottom++;    // the newest (bottom) line only
                }
            }
        return sig;
    }

    // ---- Loot lines in the chat log
    // A loot message ("You receive loot: ..." or "You receive item: ...") starts with loot-green text at the
    // left edge of a chat line. Chat lines sit on a fixed pitch, so each loot line is described by its slot
    // (0 = newest line, at the bottom) and a hash of its text pixels. New messages push every line up by
    // one slot. Comparing the lines before and after pressing the interact key therefore shows whether a
    // NEW loot line arrived, even if a skill-up or channel message arrived after it.
    sealed class LootLine { public int Slot, Sig, Top; }

    const double ChatPitch = 23.0;      // client pixels between chat lines
    const int ChatSlots = 8;            // how many lines up from the bottom are examined
    const int ChatNewestTop = 1129;     // top text row of the newest line
    static readonly Rectangle ChatLinesRect = new Rectangle(40, 952, 600, 200);

    static List<LootLine> ReadLootLines(Frame f)
    {
        List<LootLine> list = new List<LootLine>();
        Rectangle rc = ChatLinesRect;
        if (f.W < rc.Right || f.H < rc.Bottom) return list;
        bool[] rowHas = new bool[rc.Height];
        for (int r = 0; r < rc.Height; r++)
        {
            int n = 0;
            for (int x = 0; x < 260 && n < 3; x++) if (f.At(rc.Left + x, rc.Top + r) == LootGreen) n++;
            rowHas[r] = n >= 3;
        }
        int r0 = 0;
        while (r0 < rc.Height)
        {
            if (!rowHas[r0]) { r0++; continue; }
            int r1 = r0;
            for (int r = r0 + 1; r < rc.Height && r - r1 <= 3; r++) if (rowHas[r]) r1 = r;
            if (r1 - r0 + 1 >= 8 && r0 >= 2)        // a whole text line, not one cut off by the top edge
            {
                int sig = 17;
                for (int r = r0; r <= r1; r++)
                    for (int x = 0; x < rc.Width; x++)
                    {
                        int c = f.At(rc.Left + x, rc.Top + r);
                        if (c == LootGreen || IsItemNameColour(c)) sig = unchecked(sig * 31 + x * 64 + (r - r0));
                    }
                LootLine l = new LootLine();
                l.Top = rc.Top + r0;
                l.Slot = (int)Math.Round((ChatNewestTop - l.Top) / ChatPitch);
                l.Sig = sig;
                list.Add(l);
            }
            r0 = r1 + 1;
        }
        return list;
    }

    static bool HasLootLine(List<LootLine> ls, int slot, int sig)
    {
        foreach (LootLine l in ls) if (l.Slot == slot && l.Sig == sig) return true;
        return false;
    }

    // True if `after` holds a loot line that was not there in `before`.
    static bool NewLootLine(List<LootLine> before, List<LootLine> after)
    {
        // Find by how many lines the chat scrolled: old lines must reappear s slots higher, and nothing
        // above the new lines may be unexplained.
        for (int s = 0; s <= 5; s++)
        {
            bool ok = true;
            foreach (LootLine b in before) if (b.Slot + s < ChatSlots - 1 && !HasLootLine(after, b.Slot + s, b.Sig)) { ok = false; break; }
            if (ok) foreach (LootLine a in after) if (a.Slot >= s && a.Slot < ChatSlots - 1 && !HasLootLine(before, a.Slot - s, a.Sig)) { ok = false; break; }
            if (!ok) continue;
            foreach (LootLine a in after) if (a.Slot < s) return true;
            return false;
        }
        // No consistent scroll (lines fading out, for example): look at the two newest lines only.
        foreach (LootLine a in after) if (a.Slot <= 1 && !HasLootLine(before, a.Slot, a.Sig)) return true;
        return false;
    }

    static bool WaitNewLoot(List<LootLine> before, int waitMs)
    {
        Stopwatch w = Stopwatch.StartNew();
        do
        {
            if (NewLootLine(before, ReadLootLines(Grab()))) return true;
            Thread.Sleep(40);
        } while (w.ElapsedMilliseconds < waitMs);
        return false;
    }

    // Loot with the interact key of the game (no clicking, no vision). The key only reaches a corpse that
    // is close and in front, and looting needs the character to stand still, so:
    //   1. turn to where the creature was last seen (its nameplate), then try
    //   2. killed at range: the corpse lies ahead, so approach in short runs and try after each
    //   3. otherwise it died beside or behind us: turn round in eighths and try after each
    // Returns how it was looted ("ahead", "run", "turn") or null if no new loot line was seen.
    static int LastPlateY = -1, DeathPlateY = -1, DeathPlateAgeMs = -1, DeathSinceFirstHitMs = -1, DeathSincePlateMs = -1, DeathSinceMinRangeMs = -1;
    static long LastPlateMs = -1, LastAliveMs;
    static bool LastRangedOk, LastMeleeOk, DeathRangedOk, DeathMeleeOk;
    // True once a swing-timer label has been seen red in this run: the labels work and are used for range.
    static bool RangeLabelsAlive;
    // Ground position of the target from its plate: the last one seen, and the one at its death.
    static double LastGeoD = -1, LastGeoB, DeathGeoD = -1, DeathGeoB;
    static long LastGeoMs;
    static int LastGeoAgeAtDeath = -1, DeathTick;
    static int LastLootStep;
    static double LootRunBias;      // seconds added to the estimated run to a corpse, learned during a run
    static string LootTrace = "";
    // True when the game option "click-to-move" is on (step "ctm:1" before "hunt"): the interact key then
    // walks the character to its target.
    static bool ClickToMove;
    // Key of the game's "target last hostile" binding: selects the creature that was just killed again.
    const string KeyLastHostile = "G";

    // ---- Where is the corpse? The grey name over it.
    // When a dead creature is the target, the game draws its name over the corpse in dim grey (smaller the
    // further away it is, and hidden where the character's own body is in front of it). Grey things are
    // everywhere in the scenery, so the name is found by comparing the picture just BEFORE the corpse was
    // targeted with the picture just AFTER: the name is the cluster of grey pixels that were not there.
    sealed class CorpseLabel { public int X0, Y0, X1, Y1, N; public int Cx { get { return (X0 + X1) / 2; } } public int W { get { return X1 - X0 + 1; } } public int H { get { return Y1 - Y0 + 1; } } }

    static CorpseLabel FindCorpseLabel(Frame a, Frame b)
    {
        if (a.W != RefW || a.H != RefH || b.W != RefW || b.H != RefH) return null;
        const int X0 = 250, X1 = 2080, Y0 = 110, Y1 = 900, CW = 16, CH = 8;
        int w = X1 - X0, h = Y1 - Y0;
        bool[] m = new bool[w * h];
        int gw = w / CW + 1, gh = h / CH + 1;
        int[] cell = new int[gw * gh];
        for (int y = 0; y < h; y++)
            for (int x = 0; x < w; x++)
            {
                int cb = b.Px[(Y0 + y) * b.W + X0 + x];
                int rb = (cb >> 16) & 255, gb = (cb >> 8) & 255, bb = cb & 255;
                int mn = Math.Min(rb, Math.Min(gb, bb)), mx = Math.Max(rb, Math.Max(gb, bb));
                if (mx - mn > 20 || mn < 80 || mn > 215) continue;
                int ca = a.Px[(Y0 + y) * a.W + X0 + x];
                int la = (((ca >> 16) & 255) + ((ca >> 8) & 255) + (ca & 255)) / 3;
                if (Math.Abs((rb + gb + bb) / 3 - la) < 18) continue;
                m[y * w + x] = true; cell[(y / CH) * gw + x / CW]++;
            }
        // Take the densest cluster of new grey pixels. If it turns out to be the nameplate of a LIVING
        // creature that moved between the two pictures (white name with a health bar under it; three of the
        // first six finds were such plates), wipe it out and take the next densest.
        for (int attempt = 0; attempt < 4; attempt++)
        {
            int best = 0, bi = -1;
            for (int i = 0; i < cell.Length; i++)
            {
                int v = cell[i] + ((i + 1) % gw != 0 && i + 1 < cell.Length ? cell[i + 1] : 0);
                if (v > best) { best = v; bi = i; }
            }
            if (best < 14) return null;
            int x0 = (bi % gw) * CW, x1 = Math.Min(w - 1, x0 + 2 * CW - 1), y0 = (bi / gw) * CH, y1 = Math.Min(h - 1, y0 + CH - 1);
            bool tooBig = false;
            for (int it = 0; it < 60; it++)
            {
                bool grew = false;
                int ya = Math.Max(0, y0 - 2), yb = Math.Min(h - 1, y1 + 2);
                // to the left and to the right, across gaps of up to 12 pixels (the spaces between characters)
                int nl = -1;
                for (int x = Math.Max(0, x0 - 12); x < x0 && nl < 0; x++)
                    for (int y = ya; y <= yb; y++) if (m[y * w + x]) { nl = x; break; }
                if (nl >= 0) { x0 = nl; grew = true; }
                int nr = -1;
                for (int x = Math.Min(w - 1, x1 + 12); x > x1 && nr < 0; x--)
                    for (int y = ya; y <= yb; y++) if (m[y * w + x]) { nr = x; break; }
                if (nr >= 0) { x1 = nr; grew = true; }
                // up and down by at most two rows at a time
                for (int y = Math.Max(0, y0 - 2); y < y0; y++)
                {
                    bool any = false;
                    for (int x = x0; x <= x1 && !any; x++) any = m[y * w + x];
                    if (any) { y0 = y; grew = true; break; }
                }
                for (int y = Math.Min(h - 1, y1 + 2); y > y1; y--)
                {
                    bool any = false;
                    for (int x = x0; x <= x1 && !any; x++) any = m[y * w + x];
                    if (any) { y1 = y; grew = true; break; }
                }
                if (!grew) break;
                if (x1 - x0 > 320 || y1 - y0 > 22) { tooBig = true; break; }       // not a line of text
            }
            // tighten to the pixels actually inside
            int tx0 = x1, tx1 = x0, ty0 = y1, ty1 = y0, n = 0;
            for (int y = y0; y <= y1; y++)
                for (int x = x0; x <= x1; x++)
                    if (m[y * w + x]) { n++; if (x < tx0) tx0 = x; if (x > tx1) tx1 = x; if (y < ty0) ty0 = y; if (y > ty1) ty1 = y; }
            CorpseLabel l = new CorpseLabel();
            l.X0 = X0 + tx0; l.X1 = X0 + tx1; l.Y0 = Y0 + ty0; l.Y1 = Y0 + ty1; l.N = n;
            bool ok = !tooBig && n >= 30 && l.W >= 28 && l.W <= 300 && l.H >= 4 && l.H <= 16;
            if (ok) { double fill = (double)n / (l.W * l.H); ok = fill >= 0.10 && fill <= 0.75; }
            if (ok)
            {
                // A living creature's plate: bright white name, and a yellow-olive bar a little below it.
                int white = 0, bar = 0;
                for (int y = l.Y0; y <= l.Y1; y++)
                    for (int x = l.X0; x <= l.X1; x++)
                    {
                        int c = b.Px[y * b.W + x];
                        if (Math.Min((c >> 16) & 255, Math.Min((c >> 8) & 255, c & 255)) >= 222) white++;
                    }
                for (int y = l.Y1 + 3; y <= Math.Min(b.H - 1, l.Y1 + 24); y++)
                    for (int x = l.X0; x <= l.X1; x++)
                    {
                        int c = b.Px[y * b.W + x];
                        int r = (c >> 16) & 255, g = (c >> 8) & 255, bl = c & 255;
                        if (r >= 80 && g >= 80 && bl * 100 <= g * 62 && Math.Abs(r - g) <= 45) bar++;
                    }
                if (white < 12 && bar < l.W * 3) return l;
            }
            // not the corpse's name: remove this cluster and look again
            for (int y = Math.Max(0, y0 - 2); y <= Math.Min(h - 1, y1 + 2); y++)
                for (int x = Math.Max(0, x0 - 2); x <= Math.Min(w - 1, x1 + 2); x++)
                    if (m[y * w + x]) { m[y * w + x] = false; cell[(y / CH) * gw + x / CW]--; }
        }
        return null;
    }

    // Sideways angle of a point of the picture from straight ahead, in degrees. The view is about 88
    // degrees wide (worked out from the turn rate and the pixels a turn moves things by).
    const double ViewFocalPx = 1224;
    static double ScreenBearing(int refX) { return Math.Atan((refX - RefW / 2) / ViewFocalPx) * 180 / Math.PI; }

    // Turn on the spot by an angle (timed from the measured turn rate; a press turns a little longer than it lasts).
    static void TurnBy(double deg)
    {
        if (Math.Abs(deg) < 3) return;
        Hold(deg > 0 ? "RIGHT" : "LEFT", (int)Math.Max(15, Math.Abs(deg) / TurnDegPerMs - 22));
    }

    static int LabelShots;

    // Run straight ahead for a given time in one movement; gives up early if the map position stops changing.
    static void RunFor(int ms)
    {
        double bx = -1, by = -1; long lastPosChange = 0;
        Stopwatch w = Stopwatch.StartNew();
        Down(KeyForward);
        try
        {
            while (w.ElapsedMilliseconds < ms)
            {
                double cx, cy;
                if (ms > 1200 && ReadPos(out cx, out cy))
                {
                    if (cx != bx || cy != by) { bx = cx; by = cy; lastPosChange = w.ElapsedMilliseconds; }
                    else if (w.ElapsedMilliseconds - lastPosChange > 1500) break;
                }
                else Thread.Sleep((int)Math.Max(1, Math.Min(25, ms - w.ElapsedMilliseconds)));
            }
        }
        finally { Up(KeyForward); }
    }

    // Turn right round in ONE smooth movement, pressing the interact key as the view sweeps, and stop the
    // moment the loot arrives.
    static bool SweepLoot(string key, List<LootLine> b0)
    {
        long lastTap = -1000;
        Stopwatch w = Stopwatch.StartNew();
        Down("RIGHT");
        try
        {
            while (w.ElapsedMilliseconds < 2300)
            {
                if (w.ElapsedMilliseconds - lastTap >= 240) { Tap(key); LastLootStep++; lastTap = w.ElapsedMilliseconds; }
                if (NewLootLine(b0, ReadLootLines(Grab()))) { Up("RIGHT"); Thread.Sleep(250); return true; }
                Thread.Sleep(30);
            }
        }
        finally { Up("RIGHT"); }
        Thread.Sleep(200);
        Tap(key);
        return WaitNewLoot(b0, 800);
    }

    static string Loot(string key, bool corpseNear)
    {
        if (SimpleFight) return LootSimple(key, corpseNear);
        Thread.Sleep(350);
        Frame before = Grab();
        List<LootLine> b0 = ReadLootLines(before);
        LastLootStep = 0; LootTrace = "";
        // Select the dead creature again (the game drops the target when it dies). With the corpse as the
        // target, the interact key acts on THAT corpse: not on an older one lying nearer, and without having
        // to face it. Measured 2026-11-12: G then the interact key looted a corpse at the character's feet
        // at once, three items.
        St s = Read(before);
        bool hadTarget = s.Target;
        Frame after = before;
        if (!hadTarget) { Tap(KeyLastHostile); Thread.Sleep(260); after = Grab(); s = Read(after); }
        bool hard = s.Target && s.Thp == 0;
        LootTrace = hard ? "corpse targeted" : "corpse NOT targeted";
        // The grey name that appeared over the corpse shows where it lies.
        CorpseLabel lab = hard && !hadTarget ? FindCorpseLabel(before, after) : null;
        double labBearing = 0;
        if (lab != null)
        {
            labBearing = ScreenBearing(lab.Cx);
            LootTrace += string.Format(Inv, " label x={0} y={1} w={2} h={3} n={4} bearing={5:0}", lab.Cx, (lab.Y0 + lab.Y1) / 2, lab.W, lab.H, lab.N, labBearing);
            if (LabelShots < 6)
            {
                LabelShots++;
                Rectangle rc = new Rectangle(lab.X0 - 60, lab.Y0 - 40, lab.W + 120, lab.H + 80);
                using (Bitmap full = GrabBitmap()) SaveRegion(full, rc, "label_" + LabelShots + ".png", rc.Width * 2, rc.Height * 2, true);
            }
        }
        else if (hard && !hadTarget) LootTrace += " label not found";
        // Where does the corpse lie? Two sources, both as a place on the ground (yards, bearing):
        //   the creature's nameplate when it was last seen alive (reliable to find, a moment old)
        //   the grey name over the corpse, when it could be found (the corpse itself, but sometimes misread)
        double cD = -1, cB = 0; string cSrc = "";
        if (DeathGeoD >= 0 && LastGeoAgeAtDeath >= 0 && LastGeoAgeAtDeath < 900 && Environment.TickCount - DeathTick < 3000) { cD = DeathGeoD; cB = DeathGeoB; cSrc = "plate"; }
        if (lab != null)
        {
            double lf, lr;
            GroundAt(lab.Cx, (lab.Y0 + lab.Y1) / 2.0, LabelHeightYd, out lf, out lr);
            double lD = Math.Sqrt(lf * lf + lr * lr), lB = Math.Atan2(lr, lf) * 180 / Math.PI;
            LootTrace += string.Format(Inv, " label_ground={0:0.0}yd/{1:0}deg", lD, lB);
            // The name is believed when there is no plate reading, or when the two roughly agree.
            if (cD < 0 || (Math.Abs(lD - cD) < Math.Max(4, cD * 0.5) && Math.Abs(lB - cB) < 40)) { cD = lD; cB = lB; cSrc = cSrc == "" ? "label" : "plate+label"; }
        }
        if (cD >= 0 && hard)
        {
            // One turn, one run to just short of the corpse, one stop, one press.
            LootTrace += string.Format(Inv, " corpse({0})={1:0.0}yd/{2:0}deg", cSrc, cD, cB);
            // A full-health creature that died far away within a few seconds, without a single melee hit of
            // ours: somebody else killed it. Its corpse is theirs; do not walk 30 yards to find that out.
            if (cD > 15 && LastKillMelee == 0 && LastKillMs < 6500 && LastKillStartHp >= 90)
            {
                LootTrace += " -> died far away in " + LastKillMs + " ms with no melee of ours: somebody else's kill, left alone";
                return "notours";
            }
            double go = cD - 2.4;
            // Face it when it has to be walked to, and also when it lies beside or behind the character: a
            // corpse 2 yards off at 104 degrees to the left was not looted by two presses (2026-11-12), all
            // the ones within 45 degrees of straight ahead were.
            if (cD > InteractYd || Math.Abs(cB) > 60) TurnBy(cB);
            if (cD > InteractYd && go > 0.3) { RunFor((int)Math.Min(4500, go / 7.0 * 1000)); Thread.Sleep(130); }
            // A corpse cannot be looted in the first moment after the death: presses that came about half
            // a second after it did nothing, the same press a second later worked.
            // (2026-11-12, 8 loots: with 0.65 s of waiting after the first press every one was only seen
            // after the second press. The chat line needs most of a second to arrive.)
            int sinceDeath = Environment.TickCount - DeathTick;
            if (sinceDeath >= 0 && sinceDeath < 1100) Thread.Sleep(1100 - sinceDeath);
            for (int press = 1; press <= 3; press++)
            {
                LastLootStep = press; Tap(key);
                if (WaitNewLoot(b0, press == 1 ? 1200 : 800)) { LootTrace += press == 1 ? " -> first stop" : " -> press " + press; return cD > InteractYd ? "run" : "ahead"; }
                if (ErrorShown(Grab(), "bagfull")) return "bagfull";
            }
            // A corpse that should be right here: its direction was probably misjudged. Turn round once,
            // smoothly, pressing the key on the way.
            if (cD <= 7)
            {
                if (SweepLoot(key, b0)) { LootTrace += " -> sweep"; return "turn"; }
                if (ErrorShown(Grab(), "bagfull")) return "bagfull";
                // Right here, pressed from every side, and nothing: the corpse is empty or belongs to
                // another player who hit the creature first. Hopping about would not change that.
                LootTrace += " -> nothing to loot here (empty corpse, or another player's)";
                return null;
            }
            // Still nothing: short hops on, then turn round and hop back (the estimate was off).
            int ahead = cD > 12 ? 3 : 2;
            for (int i = 0; i < ahead; i++)
            {
                RunFor(cD > 12 ? 600 : 300); Thread.Sleep(130);
                LastLootStep = 2 + i; Tap(key);
                if (WaitNewLoot(b0, 600)) { LootTrace += " -> short, " + (i + 1) + " more hop(s)"; return "run"; }
                if (ErrorShown(Grab(), "bagfull")) return "bagfull";
            }
            Hold("RIGHT", 1000);
            for (int i = 0; i < (cD > 12 ? 7 : 4); i++)
            {
                RunFor(cD > 12 ? 600 : 300); Thread.Sleep(130);
                LastLootStep = 6 + i; Tap(key);
                if (WaitNewLoot(b0, 600)) { LootTrace += " -> past it, " + (i + 1) + " hop(s) back"; return "run"; }
                if (ErrorShown(Grab(), "bagfull")) return "bagfull";
            }
            LootTrace += " -> not found";
            return null;
        }
        // No ground position: the older ways below.
        // Face the corpse: by its name if that was found, otherwise toward where the creature's plate was last seen.
        if (lab != null) TurnBy(labBearing);
        else if (Environment.TickCount - LastPlateTick < 1500 && Math.Abs(LastPlateDx) > 40)
            Hold(LastPlateDx > 0 ? "RIGHT" : "LEFT", (int)Math.Min(400, Math.Abs(LastPlateDx) * TurnMsPerPx));
        // A creature that died while still in bow range lies at least the bow's minimum range away: the key
        // cannot reach it from here, so no time is spent standing and waiting first.
        bool farCorpse = !corpseNear && hard && DeathRangedOk;
        if (!farCorpse)
        {
            Tap(key);
            if (WaitNewLoot(b0, corpseNear ? 900 : 500)) return "ahead";
            if (ErrorShown(Grab(), "bagfull")) return "bagfull";
        }
        if (corpseNear)
        {
            // The corpse is not always lootable the instant the creature dies: try once more.
            Thread.Sleep(250);
            Tap(key);
            if (WaitNewLoot(b0, 800)) return "ahead";
            if (ErrorShown(Grab(), "bagfull")) return "bagfull";
        }
        if (corpseNear && hard && lab != null && Math.Abs(lab.Cx - RefW / 2) > 110)
        {
            // Thought to be at the character's feet, but it is not within reach and its name is off to one
            // side (a bee's corpse drifted eight yards away; a creature fled and was shot at range). The
            // character has turned toward the name; go there in short hops.
            for (int i = 0; i < 6; i++)
            {
                RunFor(i == 0 ? 800 : 600); Thread.Sleep(130);
                LastLootStep = 10 + i; Tap(key);
                if (WaitNewLoot(b0, 600)) { LootTrace += " -> went to the name, " + (i + 1) + " hop(s)"; return "run"; }
                if (ErrorShown(Grab(), "bagfull")) return "bagfull";
            }
            LootTrace += " -> went toward the name, not found";
            return null;
        }
        if (!corpseNear && hard && ClickToMove)
        {
            // With the game's click-to-move option on, the interact key makes the character walk to its
            // target by itself and loot on arrival: one movement, no stops. The key was pressed above; wait
            // for the loot, and press again if the character stops without having looted.
            double bx = -1, by = -1; long lastPosChange = 0; int again = 0;
            Stopwatch w = Stopwatch.StartNew();
            while (w.ElapsedMilliseconds < 8000)
            {
                Frame f = Grab();
                if (NewLootLine(b0, ReadLootLines(f))) { Thread.Sleep(300); LootTrace += " walked by itself " + w.ElapsedMilliseconds + " ms"; return "run"; }
                if (ErrorShown(f, "bagfull")) return "bagfull";
                double cx, cy;
                if (ReadPos(f, out cx, out cy))
                {
                    if (cx != bx || cy != by) { bx = cx; by = cy; lastPosChange = w.ElapsedMilliseconds; }
                    else if (w.ElapsedMilliseconds - lastPosChange > 1600)
                    {
                        if (++again > 2) break;
                        Tap(key); LastLootStep++; lastPosChange = w.ElapsedMilliseconds;
                    }
                }
                Thread.Sleep(60);
            }
            return null;
        }
        // (Tried 2026-11-12: one continuous run with the interact key pressed every 0.3-0.5 s on the way, with
        // and without the corpse targeted. Nothing was looted in six tries and no red message appeared: the
        // key does nothing while the character is moving, and there is no "too far" message to steer by.)
        if (!corpseNear && hard && !ClickToMove)
        {
            // Killed at range, corpse targeted: ONE run to where the corpse should be, ONE stop, press.
            // (The account owner asked for the walking not to keep stopping, and chose distance estimation
            // over the game's click-to-move option.) How far: the creature runs at the character from the
            // first hit until it dies, so the longer that took, the nearer it lies. Fitted to 15 kills on
            // 2026-11-12 (died 1.6 s after the first hit: reached after 1.4-3.0 s of running; 3.4 s after:
            // 0.8-1.4 s), aiming for the middle of the stretch from which the corpse can be reached.
            // LootRunBias corrects the estimate from what the earlier loots of this run showed.
            double since = DeathSinceFirstHitMs < 0 ? 1.6 : DeathSinceFirstHitMs / 1000.0;
            double run = DeathRangedOk ? 3.35 - 0.5 * since + LootRunBias : 0.35;
            run = Math.Max(0.3, Math.Min(3.8, run));
            LootTrace += string.Format(Inv, " est_run={0:0.00}s (first hit to death {1:0.0}s, bias {2:0.00})", run, since, LootRunBias);
            RunFor((int)(run * 1000));
            Thread.Sleep(130);
            LastLootStep = 1; Tap(key);
            if (WaitNewLoot(b0, 700)) { LootTrace += " -> first stop"; return "run"; }
            if (ErrorShown(Grab(), "bagfull")) return "bagfull";
            // Not reached: stopped short? Two more hops ahead.
            for (int i = 0; i < 2; i++)
            {
                RunFor(700); Thread.Sleep(130);
                LastLootStep = 2 + i; Tap(key);
                if (WaitNewLoot(b0, 600))
                {
                    LootRunBias = Math.Min(0.9, LootRunBias + 0.3 * (i + 1));
                    LootTrace += " -> short, " + (i + 1) + " more hop(s)";
                    return "run";
                }
                if (ErrorShown(Grab(), "bagfull")) return "bagfull";
            }
            // Still nothing: ran past it? Turn round and come back in hops.
            Hold("RIGHT", 1000);
            for (int i = 0; i < 6; i++)
            {
                RunFor(700); Thread.Sleep(130);
                LastLootStep = 4 + i; Tap(key);
                if (WaitNewLoot(b0, 600))
                {
                    // Found one or two hops back = the two extra hops ahead overshot it, the estimate was
                    // about right; further back = the estimate itself was too long.
                    if (i >= 2) LootRunBias = Math.Max(-0.9, LootRunBias - 0.3);
                    LootTrace += " -> past it, " + (i + 1) + " hop(s) back";
                    return "run";
                }
                if (ErrorShown(Grab(), "bagfull")) return "bagfull";
            }
            LootTrace += " -> not found";
            return null;
        }
        if (!corpseNear)
        {
            // Killed at range: short runs with a stop and a key press after each (the key only works
            // while the character stands still). With the corpse targeted the key refers to that corpse.
            double bx = -1, by = -1; int still = 0;
            for (int i = 0; i < 7; i++)
            {
                Hold(KeyForward, 550); Thread.Sleep(120);
                LastLootStep = i + 1;
                Tap(key);
                if (WaitNewLoot(b0, 450)) return "run";
                if (ErrorShown(Grab(), "bagfull")) return "bagfull";
                double cx, cy;
                if (ReadPos(out cx, out cy))
                {
                    if (cx == bx && cy == by) { if (++still >= 2) break; }
                    else { still = 0; bx = cx; by = cy; }
                }
            }
            return null;
        }
        // It died beside or behind the character and the key did not reach it: turn round in ONE smooth
        // movement, pressing the interact key as the view sweeps round, and stop the moment the loot arrives.
        {
            long lastTap = -1000;
            Stopwatch w = Stopwatch.StartNew();
            Down("RIGHT");
            try
            {
                while (w.ElapsedMilliseconds < 2300)
                {
                    if (w.ElapsedMilliseconds - lastTap >= 240) { Tap(key); LastLootStep++; lastTap = w.ElapsedMilliseconds; }
                    Frame f = Grab();
                    if (NewLootLine(b0, ReadLootLines(f))) { Up("RIGHT"); Thread.Sleep(250); return "turn"; }
                    if (ErrorShown(f, "bagfull")) return "bagfull";
                    Thread.Sleep(30);
                }
            }
            finally { Up("RIGHT"); }
        }
        Thread.Sleep(200);
        Tap(key);
        if (WaitNewLoot(b0, 700)) return "turn";
        return null;
    }

    // Looting for "simplefight:1". Loot() failed on all six corpses of the first live test on a hillside:
    //   - it decides how far to walk from the creature's place on FLAT ground: a corpse 5-6 yards off was
    //     computed as 1.6 yards, the key was pressed out of reach, and after one turn round it gave up
    //     (a screenshot showed that corpse sparkling a few yards to the left);
    //   - its rule "full health, died far away within 6.5 s, no melee of ours = somebody else's kill" is
    //     wrong for the owner's way of fighting: three arrows kill in 5-6 s with no melee at all.
    // Distances from the picture cannot be trusted on slopes; directions can. So: turn toward the corpse,
    // then walk toward it in short hops, pressing the interact key after each hop until the loot arrives
    // (the key does nothing while the character moves, so each hop ends with a short stop).
    // Returns "ahead", "run", "bagfull" or null; never "notours".
    static string LootSimple(string key, bool corpseNear)
    {
        Thread.Sleep(350);
        Frame before = Grab();
        List<LootLine> b0 = ReadLootLines(before);
        LastLootStep = 0; LootTrace = "";
        // Make the corpse the target, as Loot() does.
        St s = Read(before);
        bool hadTarget = s.Target;
        Frame after = before;
        bool lateSel = false;
        if (!hadTarget)
        {
            Tap(KeyLastHostile); Thread.Sleep(260); after = Grab(); s = Read(after);
            // One more look 300 ms later when the dead target is not shown yet. (2026-11-14, G8/G10/G11: the
            // trace said "corpse NOT targeted" while the picture saved after the loot showed the dead creature
            // selected; without the selection the walk had no label to aim by and no re-select.)
            if (!(s.Target && s.Thp == 0))
            {
                Console.WriteLine("  loot: after G at 260 ms: " + (s.Target ? "target thp=" + s.Thp : "no target") + ", looking again");
                Thread.Sleep(300);
                Frame a2 = Grab(); St s2 = Read(a2);
                if (s2.Target && s2.Thp == 0) { after = a2; s = s2; lateSel = true; }
            }
        }
        bool hard = s.Target && s.Thp == 0;
        LootTrace = hard ? (lateSel ? "corpse targeted (late)" : "corpse targeted") : "corpse NOT targeted (" + (s.Target ? "target thp=" + s.Thp : "no target") + ")";
        // Direction to the corpse (+ = right) from a point of the picture: the grey name over the corpse,
        // else the creature's plate when last seen alive.
        double px = -1, py = -1, ph = 0; string src = null;
        if (!hadTarget && hard)
        {
            CorpseLabel lab = FindCorpseLabel(before, after);
            if (lab != null) { px = lab.Cx; py = (lab.Y0 + lab.Y1) / 2.0; ph = LabelHeightYd; src = "label"; }
        }
        if (src == null && Environment.TickCount - DeathTick < 4000 && DeathPlateY >= 0)
        {
            px = RefW / 2 + LastPlateDx; py = DeathPlateY; ph = PlateHeightYd; src = "plate";
        }
        double dir = 0;
        if (src != null)
        {
            // High in the picture: the screen angle. Lower down, a corpse near the character: the flat ground
            // model is good enough for a direction, though not for a distance. A creature that died out at
            // bow range: not that model (it gave 68 degrees for one on a slope); a point 12-20 yards off
            // shows nearer the middle of the picture than its true bearing, because the camera sits about
            // 14 yards behind the character, so the screen angle is widened by k = 1.6 (the factor for
            // about 18 yards).
            // (The widened angle is used for a far corpse wherever it shows in the picture.)
            if (!corpseNear) dir = Math.Atan(1.6 * (px - RefW / 2.0) / ViewFocalPx) * 180 / Math.PI;
            else if (py < 430) dir = ScreenBearing((int)px);
            else { double fwd, right; GroundAt(px, py, ph, out fwd, out right); dir = Math.Atan2(right, fwd) * 180 / Math.PI; }
            dir = Math.Max(-170, Math.Min(170, dir));
            LootTrace += string.Format(Inv, ", direction {0:0} deg from the {1} at x={2:0} y={3:0}", dir, src, px, py);
        }
        else LootTrace += ", direction unknown (straight ahead)";
        // A corpse cannot be looted in the first moment after the death (as in Loot()).
        int sinceDeath = Environment.TickCount - DeathTick;
        if (sinceDeath >= 0 && sinceDeath < 1100) Thread.Sleep(1100 - sinceDeath);
        if (src != null && Math.Abs(dir) > 10) TurnBy(dir);
        // On the spot first.
        Tap(key); LastLootStep++;
        if (WaitNewLoot(b0, 900)) { LootTrace += " -> looted on the spot"; return "ahead"; }
        if (ErrorShown(Grab(), "bagfull")) return "bagfull";
        if (corpseNear)
        {
            Thread.Sleep(250);
            Tap(key); LastLootStep++;
            if (WaitNewLoot(b0, 700)) { LootTrace += " -> looted on the spot (second press)"; return "ahead"; }
            if (ErrorShown(Grab(), "bagfull")) return "bagfull";
        }
        // Then short hops toward it. A creature that died at bow range lies at least the bow's minimum range
        // away, so the first hop is longer then.
        // The corpse's place relative to the character is kept as (forward, right) in yards, dead-reckoned
        // from the turns and the hops (7 yd/s): after the first turn it lies straight ahead, at the
        // estimated distance (near: from the label or plate; far: 15 yd). It gives the way back after a
        // detour when no label is in view. (2026-11-13 at the temple ruins: 4 of 12 corpses lost, three
        // "blocked" against a fallen column with the corpse 4-6 yd away round its end.)
        double cF = 15, cR = 0;
        if (src != null && corpseNear)
        {
            double gf0, gr0; GroundAt(px, py, ph, out gf0, out gr0);
            cF = Math.Max(2, Math.Min(30, Math.Sqrt(gf0 * gf0 + gr0 * gr0)));
        }
        int detours = 0, reaims = 0;
        // FAR CORPSE: walk up to it in legs of at most 10 yd, re-aiming and re-measuring by its label before
        // each leg, until the estimate says 3 yd; then the short hops below. (A corpse 35 yd off was "not
        // found after 15 hops": the hops walked blind on one look. The same lesson as with the NPCs: an
        // eyeballed distance is not close enough; measure, and close to about 3 yd.)
        bool approached = false;
        if (!corpseNear && hard)
        {
            double est = 15;
            if (src != null) { double gf1, gr1; GroundAt(px, py, ph, out gf1, out gr1); est = LootRealYd(Math.Sqrt(gf1 * gf1 + gr1 * gr1)); }
            double est0 = est;
            Stopwatch aw = Stopwatch.StartNew();
            long cap = (long)(1.5 * est0 / 7 * 1000) + 6000;
            double ax0 = -999, ay0 = -999;
            for (int leg = 1; est > 3 && aw.ElapsedMilliseconds < cap && leg <= 12; leg++)
            {
                double lb, le;
                bool legLab = LootLabelFix(out lb, out le);
                if (legLab)
                {
                    est = le;
                    if (Math.Abs(lb) > 10) { reaims++; TurnBy(Math.Max(-170, Math.Min(170, lb))); }
                }
                else lb = 0;
                Console.WriteLine("  loot: leg " + leg + " est " + est.ToString("0", Inv) + " yd bearing " + lb.ToString("0", Inv) + (legLab ? " (label)" : " (no label: dead reckoning)"));
                if (est <= 3) break;
                double legYd = Math.Min(10, Math.Max(1.5, est - 2));
                { double q1, q2; if (ReadPos(out q1, out q2)) { ax0 = q1; ay0 = q2; } }
                RunFor((int)(legYd / 7 * 1000));
                Thread.Sleep(120);
                est -= legYd;
                Tap(key); LastLootStep++;
                if (WaitNewLoot(b0, 450)) { LootTrace += " -> looted after " + leg + " leg(s), " + reaims + " re-aim(s)"; return "run"; }
                Frame lf2 = Grab();
                if (ErrorShown(lf2, "bagfull")) return "bagfull";
                if (InCombat(lf2)) { LootTrace += " -> attacked on the way to the corpse after " + leg + " leg(s)"; return null; }
                double q3, q4;
                if (ReadPos(lf2, out q3, out q4) && q3 == ax0 && q4 == ay0) { Console.WriteLine("  loot: leg " + leg + " did not move: short hops from here"); break; }
                if (!Read(lf2).Target) { Tap(KeyLastHostile); Thread.Sleep(260); }
            }
            approached = true;
            cF = Math.Max(1, est); cR = 0;
        }
        int maxHops = corpseNear ? 5 : 12, still = 0, hops = 0, lostSel = 0, pastHops = 0, searches = 0;
        Stopwatch searchSw = null;
        double lx = -999, ly = -999;
        { double cx, cy; if (ReadPos(out cx, out cy)) { lx = cx; ly = cy; } }
        Console.WriteLine(string.Format(Inv, "  loot: hops start pos={0},{1} near={2} hard={3} src={4} corpse est {5:0.0} yd bearing {6:0}",
            lx, ly, corpseNear ? 1 : 0, hard ? 1 : 0, src ?? "none", Math.Sqrt(cF * cF + cR * cR), Math.Atan2(cR, cF) * 180 / Math.PI));
        for (int hop = 1; hop <= maxHops; hop++)
        {
            int runMs = !corpseNear && hop == 1 && !approached ? 700 : 330;
            RunFor(runMs);
            hops = hop;
            Thread.Sleep(120);
            Tap(key); LastLootStep++;
            string tail = " -> looted after " + hop + " hop(s), " + detours + " detour(s), " + reaims + " re-aim(s)";
            if (WaitNewLoot(b0, 450)) { LootTrace += tail; return "run"; }
            Frame hf = Grab();
            if (ErrorShown(hf, "bagfull")) return "bagfull";
            if (InCombat(hf)) { LootTrace += " -> attacked on the way to the corpse after " + hop + " hop(s)"; return null; }
            if (!ExpectedCharacter(hf)) { LootTrace += " -> not the expected character, stopped after " + hop + " hop(s)"; return null; }
            double cx, cy;
            bool moved = true;
            if (ReadPos(hf, out cx, out cy))
            {
                moved = !(cx == lx && cy == ly);
                if (!moved) still++; else still = 0;
                lx = cx; ly = cy;
            }
            if (moved) cF -= 7.0 * runMs / 1000;
            {
                St hs = Read(hf);
                Console.WriteLine(string.Format(Inv, "  loot: hop {0} pos={1},{2} moved={3} still={4} corpse est {5:0.0} yd bearing {6:0} (dead reckoning) sel={7}",
                    hop, lx, ly, moved ? 1 : 0, still, Math.Sqrt(cF * cF + cR * cR), Math.Atan2(cR, cF) * 180 / Math.PI,
                    !hs.Target ? "none" : hs.Thp == 0 ? "dead" : "live thp=" + hs.Thp));
            }
            // AT THE SPOT OR PAST IT: the dead reckoning says the corpse is within 1.5 yd or behind
            // (|bearing| >= 90) on two hops in a row: stop hopping on and search by turning (LootSearch).
            {
                double dNow = Math.Sqrt(cF * cF + cR * cR), bAbs = Math.Abs(Math.Atan2(cR, cF) * 180 / Math.PI);
                if (dNow <= 1.5 || bAbs >= 90) pastHops++; else pastHops = 0;
                if (pastHops >= 2 && searches < 2)
                {
                    searches++; pastHops = 0; still = 0;
                    if (searchSw == null) searchSw = Stopwatch.StartNew();
                    Console.WriteLine(string.Format(Inv, "  loot: corpse est {0:0.0} yd bearing {1:0} on two hops: at or past the spot, search by turning ({2})", dNow, Math.Atan2(cR, cF) * 180 / Math.PI, searches));
                    string sr = LootSearch(key, b0, hard, ref cF, ref cR, searchSw, ref reaims);
                    if (sr == "looted") { LootTrace += " -> looted in the search by turning after " + hop + " hop(s), " + detours + " detour(s), " + reaims + " re-aim(s)"; return "turn"; }
                    if (sr == "bagfull") return "bagfull";
                    if (sr == "attacked") { LootTrace += " -> attacked during the search by turning after " + hop + " hop(s)"; return null; }
                    if (sr == "label") { maxHops = Math.Max(maxHops, hop + 6); continue; }
                    LootTrace += " -> not found after " + hop + " hop(s) and a search by turning, " + detours + " detour(s), " + reaims + " re-aim(s)";
                    return null;
                }
            }
            // GO ROUND WHEN BLOCKED (up to 3 detours): sideways toward the corpse's side (right first when it
            // is about straight ahead), 0.7 s; the other side when that is blocked too; then turn back
            // toward the corpse (label when in view, else the dead-reckoned place) and go on.
            // Blocked = the printed position unchanged for 3 hops. (Was 2: the position has one decimal, and on
            // this island 0.1 x unit is about 5.7 yd while two 330 ms hops cover about 4.6 yd, so walking east or
            // west read as "blocked" while moving; G11 mob 1 went round twice and ended 40 yd off.)
            if (still >= 3)
            {
                if (detours >= 3) { LootTrace += " -> blocked after " + hop + " hop(s), " + detours + " detour(s), " + reaims + " re-aim(s)"; return null; }
                detours++; still = 0;
                if (detours == 1) maxHops += 3;       // about 6 s more for the way round
                double bNow = Math.Atan2(cR, cF) * 180 / Math.PI;
                int side = bNow < -10 ? -1 : 1;
                bool round = false;
                for (int t = 0; t < 2 && !round; t++, side = -side)
                {
                    Console.WriteLine("  loot: blocked (pos " + lx.ToString("0.0", Inv) + "," + ly.ToString("0.0", Inv) + " unchanged for 3 hops), going round on the " + (side > 0 ? "right" : "left") + " (" + detours + ")");
                    double turnA = side * 70;
                    if (t == 1) turnA = side * 140;     // from the first side over to the other
                    TurnBy(turnA); LootRotate(ref cF, ref cR, turnA);
                    double bx0 = lx, by0 = ly;
                    RunFor(700); Thread.Sleep(100);
                    double qx, qy;
                    if (ReadPos(out qx, out qy)) { round = !(qx == bx0 && qy == by0); lx = qx; ly = qy; }
                    if (round) cF -= 7.0 * 0.7;
                    if (InCombat(Grab())) { LootTrace += " -> attacked on the way to the corpse after " + hop + " hop(s)"; return null; }
                }
                // Back toward the corpse: by its label when in view, else by the dead-reckoned place.
                double back;
                if (!LootLabelBearing(hard, out back)) back = Math.Atan2(cR, cF) * 180 / Math.PI;
                else reaims++;
                back = Math.Max(-170, Math.Min(170, back));
                TurnBy(back); LootRotate(ref cF, ref cR, back);
                continue;
            }
            // RE-AIM every second hop by the corpse's label (when in view): correct the heading when it is
            // more than 10 degrees off.
            if (hop % 2 == 0 && hard)
            {
                double lb;
                if (LootLabelBearing(true, out lb))
                {
                    double dist = Math.Sqrt(cF * cF + cR * cR);
                    cF = dist * Math.Cos(lb * Math.PI / 180); cR = dist * Math.Sin(lb * Math.PI / 180);
                    if (Math.Abs(lb) > 10) { reaims++; lb = Math.Max(-170, Math.Min(170, lb)); TurnBy(lb); LootRotate(ref cF, ref cR, lb); }
                }
                hf = Grab();    // (the selection was renewed by the label search)
            }
            // The game sometimes drops a dead target by itself after a few seconds (one corpse was lost that
            // way after 3 hops): select it again; stop only when that fails on two hops in a row. A corpse
            // that could not be selected at the start is handled as before (checked every third hop).
            if (hard)
            {
                if (!Read(hf).Target)
                {
                    Tap(KeyLastHostile); Thread.Sleep(260);
                    if (!Read(Grab()).Target) { if (++lostSel >= 2) { LootTrace += " -> corpse could not be selected again after " + hop + " hop(s)"; return null; } }
                    else lostSel = 0;
                }
                else lostSel = 0;
            }
            else if (hop % 3 == 0 && !Read(hf).Target) { LootTrace += " -> corpse no longer selected after " + hop + " hop(s)"; return null; }
        }
        LootTrace += " -> not found after " + hops + " hop(s), " + detours + " detour(s), " + reaims + " re-aim(s)";
        return null;
    }

    // The flat-ground estimate is compressed far away (an estimate of 24 yd was the real edge of bow range,
    // about 35 yd): beyond 12 yd the excess is stretched by 1.9.
    // (At most 45 yd: a label near the top edge can read as "very far" in the flat model.)
    static double LootRealYd(double est) { return est <= 12 ? est : Math.Min(45, 12 + (est - 12) * 1.9); }
    // Bearing (+ = right) and corrected distance of the selected corpse from its grey name label (see
    // LootLabelBearing); far away the screen angle is widened by 1.6 as at the start of LootSimple.
    static bool LootLabelFix(out double bearing, out double distYd)
    {
        Frame a, b;
        return LootLabelFix(true, out bearing, out distYd, out a, out b);
    }
    static bool LootLabelFix(bool corpseSelected, out double bearing, out double distYd, out Frame a, out Frame b)
    {
        bearing = 0; distYd = -1;
        if (!LootLabelLook(corpseSelected, out a, out b)) return false;
        CorpseLabel lab = FindCorpseLabel(a, b);
        if (lab == null) return false;
        double lx = lab.Cx, ly = (lab.Y0 + lab.Y1) / 2.0, gf, gr;
        GroundAt(lx, ly, LabelHeightYd, out gf, out gr);
        double est = Math.Sqrt(gf * gf + gr * gr);
        distYd = LootRealYd(est);
        bearing = est > 10 ? Math.Atan(1.6 * (lx - RefW / 2.0) / ViewFocalPx) * 180 / Math.PI : Math.Atan2(gr, gf) * 180 / Math.PI;
        return true;
    }

    // The corpse's place (forward, right) after the character turned by deg (+ = right).
    static void LootRotate(ref double f, ref double r, double deg)
    {
        double d = Math.Sqrt(f * f + r * r), b = Math.Atan2(r, f) * 180 / Math.PI - deg;
        f = d * Math.Cos(b * Math.PI / 180); r = d * Math.Sin(b * Math.PI / 180);
    }

    // Bearing of the selected corpse from its grey name label (+ = right). The label is found by comparing
    // a picture without the selection with one with it (FindCorpseLabel), so the selection is cleared and
    // made again (G): about 0.5 s. True when a label was found; the corpse stays selected either way.
    static bool LootLabelBearing(bool corpseSelected, out double bearing)
    {
        bearing = 0;
        Frame a, b;
        if (!LootLabelLook(corpseSelected, out a, out b)) return false;
        CorpseLabel lab = FindCorpseLabel(a, b);
        if (lab == null) return false;
        double lx = lab.Cx, ly = (lab.Y0 + lab.Y1) / 2.0;
        if (ly < 430) bearing = ScreenBearing((int)lx);
        else { double gf, gr; GroundAt(lx, ly, LabelHeightYd, out gf, out gr); bearing = Math.Atan2(gr, gf) * 180 / Math.PI; }
        return true;
    }

    // The two pictures for the label search: one without the selection (a) and one with the dead creature
    // selected again by G (b). Both changes are WAITED FOR instead of the fixed 150 ms / 260 ms used before:
    // on 2026-11-14 (G11_c02, G11_c02_in, G11_c01_out) the game showed a new target only 300-600 ms after G
    // ("after G at 260 ms: no target, looking again" on every kill), and no leg or hop of those runs found
    // the label although the corpse stayed selected the whole time (sel=dead). With a slow game the old
    // timing fails both ways: picture a, grabbed before the deselection shows, still holds the grey name, so
    // the difference a/b is empty; picture b, grabbed before the selection shows, has no dead target and the
    // look gave up at once. With a quick game the timing is as before plus 60 ms.
    // True when the dead creature is selected in b (whether or not a label is then found in a/b).
    static bool LootLabelLook(bool corpseSelected, out Frame a, out Frame b)
    {
        Frame f = Grab();
        if (corpseSelected && Read(f).Target)
        {
            QuickDeselect();
            Stopwatch dw = Stopwatch.StartNew();
            f = Grab();
            while (Read(f).Target && dw.ElapsedMilliseconds < 600) { Thread.Sleep(50); f = Grab(); }
            Thread.Sleep(60); f = Grab();       // the name goes with the selection a moment later
        }
        a = f;
        Tap(KeyLastHostile); Thread.Sleep(260);
        b = Grab();
        St s = Read(b);
        if (!(s.Target && s.Thp == 0))
        {
            Stopwatch sw = Stopwatch.StartNew();
            while (sw.ElapsedMilliseconds < 600)
            {
                Thread.Sleep(60); b = Grab(); s = Read(b);
                if (s.Target && s.Thp == 0) break;
            }
            if (!(s.Target && s.Thp == 0)) return false;
            Thread.Sleep(60); b = Grab();       // the name is drawn a moment after the target frame
        }
        return true;
    }

    // ---- Search on the spot by turning (2026-11-14, task 50). In G11_c02 the hops went on 10 more times,
    // 16 yards past the place where the dead reckoning itself put the corpse ("est 0.3 yd bearing 180", then
    // the estimate grew behind the character every hop). Now, when the estimate says "here" or "behind" on
    // two hops in a row, the character stops and turns in place in eighths: after each eighth it looks for
    // the selected corpse's grey name (re-aim and go on from there when found) and presses the interact key.
    // After a full turn without anything, two hops back the way it came and half a turn of looks more.
    // Returns "looted", "bagfull", "attacked", "label" (found, re-aimed: cF/cR hold the fresh estimate) or
    // "none". Bounded by the stopwatch: the full turn starts its eighths before 11 s, the way back starts
    // before 12 s, its looks before 14 s.
    static int LootSearchShots;
    static string LootSearch(string key, List<LootLine> b0, bool hard, ref double cF, ref double cR, Stopwatch sw, ref int reaims)
    {
        Tap(key); LastLootStep++;
        if (WaitNewLoot(b0, 450)) return "looted";
        Frame f0 = Grab();
        if (ErrorShown(f0, "bagfull")) return "bagfull";
        if (InCombat(f0)) return "attacked";
        bool saved = false;
        string r;
        for (int t = 1; t <= 8; t++)
        {
            if (sw.ElapsedMilliseconds >= 11000) { Console.WriteLine("  loot: search: time is up after " + (t - 1) + " turn(s)"); return "none"; }
            r = LootSearchStep(key, b0, hard, t, "search turn", ref cF, ref cR, ref saved, ref reaims);
            if (r != null) return r;
        }
        if (sw.ElapsedMilliseconds >= 12000) { Console.WriteLine("  loot: search: time is up after the full turn"); return "none"; }
        // Facing the way it went again after 8 eighths: turn round and take two hops back.
        Console.WriteLine("  loot: search: nothing in a full turn, two hops back");
        TurnBy(180); LootRotate(ref cF, ref cR, 180);
        for (int k = 1; k <= 2; k++)
        {
            double x0, y0;
            bool had = ReadPos(out x0, out y0);
            RunFor(330); Thread.Sleep(120);
            Frame hf = Grab();
            double x1, y1;
            bool moved = !(had && ReadPos(hf, out x1, out y1) && x1 == x0 && y1 == y0);
            if (moved) cF -= 7.0 * 0.33;
            Tap(key); LastLootStep++;
            if (WaitNewLoot(b0, 450)) return "looted";
            hf = Grab();
            if (ErrorShown(hf, "bagfull")) return "bagfull";
            if (InCombat(hf)) return "attacked";
        }
        for (int t = 1; t <= 4; t++)
        {
            if (sw.ElapsedMilliseconds >= 14000) { Console.WriteLine("  loot: search: time is up after " + (t - 1) + " look(s) on the way back"); return "none"; }
            r = LootSearchStep(key, b0, hard, t, "search back turn", ref cF, ref cR, ref saved, ref reaims);
            if (r != null) return r;
        }
        return "none";
    }

    // One eighth of the search: turn 45 degrees right, look for the label, press the interact key.
    // The pictures of the first look are saved full size (loot_search_N.png with the corpse selected,
    // loot_search_N_nosel.png without; at most 3 pairs a run) so a miss can be checked offline.
    static string LootSearchStep(string key, List<LootLine> b0, bool hard, int n, string what, ref double cF, ref double cR, ref bool saved, ref int reaims)
    {
        TurnBy(45); LootRotate(ref cF, ref cR, 45);
        double lb, le; Frame a, b;
        bool got = LootLabelFix(hard, out lb, out le, out a, out b);
        if (!saved && LootSearchShots < 3 && a != null && b != null)
        {
            saved = true; LootSearchShots++;
            try
            {
                string nm = "loot_search_" + LootSearchShots;
                using (Bitmap ba = EqFrameBitmap(a)) ba.Save(PathOf(nm + "_nosel.png"), ImageFormat.Png);
                using (Bitmap bb = EqFrameBitmap(b)) bb.Save(PathOf(nm + ".png"), ImageFormat.Png);
                Console.WriteLine("  loot: saved " + nm + ".png and " + nm + "_nosel.png (" + b.W + "x" + b.H + ")");
            }
            catch (Exception e) { Console.WriteLine("  loot: could not save the search pictures: " + e.Message); }
        }
        if (got)
        {
            Console.WriteLine(string.Format(Inv, "  loot: {0} {1}: label found at bearing {2:0} est {3:0.0} yd", what, n, lb, le));
            lb = Math.Max(-170, Math.Min(170, lb));
            if (Math.Abs(lb) > 10) { reaims++; TurnBy(lb); }
            cF = Math.Max(1, le); cR = 0;
            Tap(key); LastLootStep++;
            if (WaitNewLoot(b0, 350)) return "looted";
            return "label";
        }
        Console.WriteLine("  loot: " + what + " " + n + ": no label");
        Tap(key); LastLootStep++;
        if (WaitNewLoot(b0, 350)) return "looted";
        Frame f = Grab();
        if (ErrorShown(f, "bagfull")) return "bagfull";
        if (InCombat(f)) return "attacked";
        return null;
    }

    // Red error text at the top of the screen (for example "inventory is full").
    // Shown = at least one line of red text with a real width. (Counting red pixels was not enough: a red
    // bee in the message area, a blob 24 x 18 px, counted as a message.)
    static bool ErrorTextShown(Frame f)
    {
        return ReadErrLines(f).Count > 0;
    }

    // The red pixels of a rectangle (reference pixels) that can be text: horizontal runs longer than 22
    // pixels are left out. The strokes of the message font are short; the red health bars on the
    // nameplates of hostile creatures are long, and with the camera looking over the field they drift
    // right through the place where the messages appear (2026-11-12: a bear's plate was taken for a red
    // message and the pre-run check reported a broken interact key).
    static bool[] RedTextMask(Frame f, Rectangle rc, out int count)
    {
        int w = rc.Width, h = rc.Height, pad = 60;
        bool[] m = new bool[w * h];
        count = 0;
        for (int y = 0; y < h; y++)
        {
            int yy = f.SY(rc.Top + y), run = 0;
            for (int x = -pad; x <= w + pad; x++)
            {
                int rx = rc.Left + x;
                bool red = x < w + pad && rx >= 0 && rx < RefW && IsErrRed(f.At(f.SX(rx), yy));
                if (red) { run++; continue; }
                if (run > 0 && run <= 22)
                    for (int k = x - run; k < x; k++)
                        if (k >= 0 && k < w) { m[y * w + k] = true; count++; }
                run = 0;
            }
        }
        return m;
    }

    // ---- Which red message is it?
    // The words cannot be read, but a message always draws the same pixels, so every known message is kept
    // as a picture of its red pixels in templates\err_<name>.txt ('#' = red). Known so far:
    //   bagfull = "inventory is full", notarget = "you have no target", tooclose = "target too close",
    //   interrupted = "interrupted", facing = "you must face the target" (once it has been captured),
    //   toofar_npc = "you must be closer to that character to interact" (clicklabel logs it).
    // A message that matches nothing is saved as err_new<N>.txt with a picture next to it; renaming the
    // file to err_<name>.txt teaches it. "err_<name>-2.txt" is a second picture of the same message.
    sealed class ErrLine { public int X0, Y0, W, H, Set; public bool[] Bits; }
    static List<KeyValuePair<string, ErrLine>> ErrTpls;
    static readonly Rectangle ErrLinesRect = new Rectangle(885, 135, 600, 115);

    static bool IsErrRed(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        return r >= 190 && g <= 80 && b <= 80;
    }

    // The lines of red text in the error area, top to bottom (the newest is the lowest).
    static List<ErrLine> ReadErrLines(Frame f)
    {
        List<ErrLine> list = new List<ErrLine>();
        if (f.W != RefW || f.H != RefH) return list;        // the pictures only fit the reference size
        int x0 = ErrLinesRect.Left, y0 = ErrLinesRect.Top, w = ErrLinesRect.Width, h = ErrLinesRect.Height;
        int total;
        bool[] m = RedTextMask(f, ErrLinesRect, out total); int[] rowN = new int[h];
        for (int y = 0; y < h; y++)
            for (int x = 0; x < w; x++)
                if (m[y * w + x]) rowN[y]++;
        int r0 = 0;
        while (r0 < h)
        {
            if (rowN[r0] < 2) { r0++; continue; }
            int r1 = r0;
            for (int r = r0 + 1; r < h && r - r1 <= 2; r++) if (rowN[r] >= 2) r1 = r;
            if (r1 - r0 + 1 >= 10 && r0 > 0 && r1 < h - 1)
            {
                // Columns with red in this band; pieces separated by 28 or more empty columns are separate
                // things (the message, and for instance part of the red ring the game draws under the
                // selected hostile creature, which made "interrupted" unrecognisable on 2026-11-12).
                bool[] col = new bool[w];
                for (int y = r0; y <= r1; y++)
                    for (int x = 0; x < w; x++)
                        if (m[y * w + x]) col[x] = true;
                int cs = -1, last = -1;
                for (int x = 0; x <= w; x++)
                {
                    bool on = x < w && col[x];
                    if (on) { if (cs < 0) cs = x; last = x; continue; }
                    if (cs >= 0 && (x == w || x - last >= 28))
                    {
                        int cx0 = cs, cx1 = last;
                        cs = -1;
                        if (cx1 - cx0 + 1 < 40) continue;      // the shortest message (3 characters) is about 60 px wide
                        ErrLine l = new ErrLine();
                        l.X0 = x0 + cx0; l.Y0 = y0 + r0; l.W = cx1 - cx0 + 1; l.H = r1 - r0 + 1; l.Bits = new bool[l.W * l.H];
                        for (int y = 0; y < l.H; y++)
                            for (int xx = 0; xx < l.W; xx++)
                                if (m[(r0 + y) * w + cx0 + xx]) { l.Bits[y * l.W + xx] = true; l.Set++; }
                        list.Add(l);
                    }
                }
            }
            r0 = r1 + 1;
        }
        return list;
    }

    // How alike two lines are: 1 = the same pixels, 0 = nothing in common.
    static double ErrMatch(ErrLine a, ErrLine t)
    {
        if (Math.Abs(a.W - t.W) > 4 || Math.Abs(a.H - t.H) > 3 || a.Set + t.Set == 0) return 0;
        double best = 0;
        for (int dy = -2; dy <= 2; dy++)
            for (int dx = -3; dx <= 3; dx++)
            {
                int both = 0;
                for (int y = 0; y < t.H; y++)
                {
                    int ay = y + dy; if (ay < 0 || ay >= a.H) continue;
                    for (int x = 0; x < t.W; x++)
                    {
                        int ax = x + dx; if (ax < 0 || ax >= a.W) continue;
                        if (t.Bits[y * t.W + x] && a.Bits[ay * a.W + ax]) both++;
                    }
                }
                double d = 2.0 * both / (a.Set + t.Set);
                if (d > best) best = d;
            }
        return best;
    }

    static List<KeyValuePair<string, ErrLine>> LoadErrTpls()
    {
        if (ErrTpls != null) return ErrTpls;
        ErrTpls = new List<KeyValuePair<string, ErrLine>>();
        if (!Directory.Exists(TplDir())) return ErrTpls;
        foreach (string p in Directory.GetFiles(TplDir(), "err_*.txt"))
        {
            string[] rows = File.ReadAllLines(p);
            ErrLine l = new ErrLine(); l.H = rows.Length; l.W = rows.Length > 0 ? rows[0].Length : 0;
            if (l.W == 0) continue;
            l.Bits = new bool[l.W * l.H];
            for (int y = 0; y < l.H; y++)
                for (int x = 0; x < l.W && x < rows[y].Length; x++)
                    if (rows[y][x] == '#') { l.Bits[y * l.W + x] = true; l.Set++; }
            string name = Path.GetFileNameWithoutExtension(p).Substring(4);
            int dash = name.IndexOf('-'); if (dash > 0) name = name.Substring(0, dash);
            ErrTpls.Add(new KeyValuePair<string, ErrLine>(name, l));
        }
        return ErrTpls;
    }

    static void SaveErrTpl(string name, ErrLine l)
    {
        Directory.CreateDirectory(TplDir());
        StringBuilder sb = new StringBuilder();
        for (int y = 0; y < l.H; y++) { for (int x = 0; x < l.W; x++) sb.Append(l.Bits[y * l.W + x] ? '#' : '.'); sb.Append('\n'); }
        File.WriteAllText(Path.Combine(TplDir(), "err_" + name + ".txt"), sb.ToString());
        ErrTpls = null;
    }

    static string ErrNameOf(ErrLine l)
    {
        string best = "?"; double bd = 0.7;
        foreach (KeyValuePair<string, ErrLine> t in LoadErrTpls()) { double d = ErrMatch(l, t.Value); if (d >= bd) { bd = d; best = t.Key; } }
        return best;
    }

    // Names of the red messages now on screen, top to bottom ("?" = not a known one, or fading out).
    static List<string> ErrorNames(Frame f)
    {
        List<string> names = new List<string>();
        foreach (ErrLine l in ReadErrLines(f)) names.Add(ErrNameOf(l));
        return names;
    }

    static bool ErrorShown(Frame f, string name) { return ErrorNames(f).Contains(name); }

    // Keep a picture of every red message that is not known yet, so that it can be named afterwards.
    static void NoteUnknownErrors(Frame f)
    {
        foreach (ErrLine l in ReadErrLines(f))
        {
            if (l.W < 40 || l.Set < 150 || ErrNameOf(l) != "?") continue;
            int n = 1; while (File.Exists(Path.Combine(TplDir(), "err_new" + n + ".txt"))) n++;
            if (n > 20) return;
            SaveErrTpl("new" + n, l);
            Rectangle rc = new Rectangle(l.X0 - 6, l.Y0 - 6, l.W + 12, l.H + 12);
            using (Bitmap full = GrabBitmap()) SaveRegion(full, rc, Path.Combine(TplDir(), "err_new" + n + ".png"), rc.Width * 3, rc.Height * 3, true);
            Console.WriteLine("  unknown red message saved as templates\\err_new" + n + ".txt and .png");
        }
    }

    // Proof for later review: the last chat lines after each loot, and the error text if any was shown.
    static void SaveEvidence(int k, bool err)
    {
        using (Bitmap full = GrabBitmap())
        {
            SaveRegion(full, ChatEvidenceRect, "hunt_mob" + k + "_chat.png", ChatEvidenceRect.Width * 2, ChatEvidenceRect.Height * 2, true);
            if (err) SaveRegion(full, ErrorRect, "hunt_mob" + k + "_err.png", ErrorRect.Width * 2, ErrorRect.Height * 2, true);
        }
    }

    // A target worth going for: already in range, or near enough that its nameplate is visible.
    static bool TargetReachable(Frame f)
    {
        St s = Read(f);
        // (Without working range labels both read "in range" for anything, so then only a visible plate counts.)
        if (!(s.Target && s.Thp > 0 && !s.Friendly)) return false;
        if (SelectedPlate(f) != null) return true;
        return RangeLabelsAlive && (!s.MeleeFar || !s.RangedFar);
    }

    // Turn smoothly while pressing TAB until the game selects an enemy that is near; one full turn at most.
    // If the turn only ever found far targets, keep the last of them (Kill gives a far one a short try).
    static bool ScanForTarget()
    {
        Tap("TAB"); Thread.Sleep(300);
        if (TargetReachable(Grab())) return true;
        Down("RIGHT");
        try
        {
            Stopwatch w = Stopwatch.StartNew();
            while (w.ElapsedMilliseconds < 1700)
            {
                Tap("TAB"); Thread.Sleep(70);
                if (TargetReachable(Grab())) return true;
            }
        }
        finally { Up("RIGHT"); }
        Thread.Sleep(250);
        St e = Read(Grab());
        return e.Target && e.Thp > 0;
    }

    // ---------------------------------------------------------------- Map coordinates
    // White text on a see-through background: glyphs are runs of near-white columns, matched against
    // bitmaps saved with coordteach (templates\coord_glyphs.txt).
    sealed class Glyph { public int X, W, H, Top; public string Bits; }
    static List<KeyValuePair<string, Glyph>> CoordTpls;

    static bool IsCoordInk(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        int mx = Math.Max(r, Math.Max(g, b)), mn = Math.Min(r, Math.Min(g, b));
        return mn >= 150 && mx - mn <= 40;
    }

    static bool ColHasInk(bool[] ink, int w, int h, int x)
    {
        for (int y = 0; y < h; y++) if (ink[y * w + x]) return true;
        return false;
    }

    static List<Glyph> SegmentCoord(int[] px, int w, int h)
    {
        // Text is white with a dark shadow down and to the right. By day the background can be nearly white too
        // (a pale roof behind the minimap text made the position unreadable), so a pixel only counts as ink
        // if it is white AND a dark pixel lies within two pixels below or to the right of it.
        // The edge pixels of a glyph are a blend of white and whatever is behind, so one fixed brightness
        // limit gives thin glyphs on a dark background and fat ones on a pale background. The limit is
        // therefore set from the local background: a pixel is white when it is at least 55% of the way
        // from the background level to full white (on a night-dark background that is the old limit, 150).
        bool[] white = new bool[w * h], dark = new bool[w * h];
        int[] mnv = new int[w * h];
        for (int i = 0; i < white.Length; i++)
        {
            int c = px[i] & 0xFFFFFF;
            int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
            mnv[i] = Math.Min(r, Math.Min(g, b));
            dark[i] = Math.Max(r, Math.Max(g, b)) <= 90;
        }
        int[] hist = new int[256];
        for (int xx = 0; xx < w; xx++)
        {
            Array.Clear(hist, 0, 256); int n = 0;
            for (int x2 = Math.Max(0, xx - 8); x2 <= Math.Min(w - 1, xx + 8); x2++)
                for (int yy = 0; yy < h; yy++)
                {
                    int i = yy * w + x2;
                    if (mnv[i] >= 240) continue;                // text is not background
                    hist[mnv[i]]++; n++;
                }
            int bg = 20;
            if (n > 0) { int acc = 0; for (int v = 0; v < 256; v++) { acc += hist[v]; if (acc * 2 >= n) { bg = v; break; } } }
            int limit = Math.Max(150, bg + (255 - bg) * 52 / 100);
            for (int yy = 0; yy < h; yy++)
            {
                int i = yy * w + xx, c = px[i] & 0xFFFFFF;
                int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                white[i] = mnv[i] >= limit && Math.Max(r, Math.Max(g, b)) - mnv[i] <= 40;
            }
        }
        bool[] ink = new bool[w * h];
        for (int yy = 0; yy < h; yy++)
            for (int xx = 0; xx < w; xx++)
            {
                if (!white[yy * w + xx]) continue;
                bool near = false;
                for (int dy = 0; dy <= 2 && !near; dy++)
                    for (int dx = 0; dx <= 2 && !near; dx++)
                        if ((dx != 0 || dy != 0) && xx + dx < w && yy + dy < h && dark[(yy + dy) * w + xx + dx]) near = true;
                ink[yy * w + xx] = near;
            }
        List<Glyph> list = new List<Glyph>();
        int x = 0;
        while (x < w)
        {
            if (!ColHasInk(ink, w, h, x)) { x++; continue; }
            int x0 = x;
            while (x < w && ColHasInk(ink, w, h, x)) x++;
            int x1 = x - 1, y0 = h, y1 = -1;
            for (int yy = 0; yy < h; yy++)
                for (int xx = x0; xx <= x1; xx++)
                    if (ink[yy * w + xx]) { if (yy < y0) y0 = yy; if (yy > y1) y1 = yy; }
            if (x1 == x0 && y1 == y0) continue;     // a single pixel is a speck, not a character
            Glyph g = new Glyph(); g.X = x0; g.W = x1 - x0 + 1; g.H = y1 - y0 + 1; g.Top = y0;
            StringBuilder sb = new StringBuilder();
            for (int yy = y0; yy <= y1; yy++) for (int xx = x0; xx <= x1; xx++) sb.Append(ink[yy * w + xx] ? '#' : '.');
            g.Bits = sb.ToString();
            list.Add(g);
        }
        return list;
    }

    static string CoordTplPath() { return Path.Combine(TplDir(), "coord_glyphs.txt"); }

    static void LoadCoordTpls()
    {
        CoordTpls = new List<KeyValuePair<string, Glyph>>();
        if (!File.Exists(CoordTplPath())) return;
        foreach (string line in File.ReadAllLines(CoordTplPath()))
        {
            string[] p = line.Split('\t');
            if (p.Length != 5) continue;
            Glyph g = new Glyph(); g.W = int.Parse(p[1]); g.H = int.Parse(p[2]); g.Top = int.Parse(p[3]); g.Bits = p[4];
            CoordTpls.Add(new KeyValuePair<string, Glyph>(p[0], g));
        }
    }

    static char Classify(Glyph g)
    {
        if (CoordTpls == null) LoadCoordTpls();
        // Punctuation is recognised by size and place, not by shape: the decimal point is a tiny blob on
        // the baseline, the comma a small mark in the middle of the line. Digits are 10 rows tall.
        if (g.H <= 3 && g.W <= 3 && g.Top >= 9) return '.';
        if (g.H >= 3 && g.H <= 8 && g.W <= 4 && g.Top <= 8) return ',';
        int best = int.MaxValue; char who = '?';
        foreach (KeyValuePair<string, Glyph> t in CoordTpls)
        {
            Glyph q = t.Value;
            if (t.Key[0] < '0' || t.Key[0] > '9') continue;
            if (Math.Abs(q.W - g.W) > 1 || q.H != g.H || Math.Abs(q.Top - g.Top) > 1) continue;
            // The same digit can come out one column wider or narrower (anti-aliasing), so compare with
            // the template shifted by -1, 0 and +1 columns and keep the best fit.
            for (int dx = -1; dx <= 1; dx++)
            {
                int d = 0;
                for (int y = 0; y < g.H; y++)
                    for (int x = -1; x <= g.W; x++)
                    {
                        bool a = x >= 0 && x < g.W && g.Bits[y * g.W + x] == '#';
                        int qx = x + dx;
                        bool b = qx >= 0 && qx < q.W && q.Bits[y * q.W + qx] == '#';
                        if (a != b) d++;
                    }
                if (d < best) { best = d; who = t.Key[0]; }
            }
        }
        return best != int.MaxValue && best * 100 <= 18 * g.W * g.H ? who : '?';
    }

    static string ReadCoordText(int[] px, int w, int h)
    {
        StringBuilder sb = new StringBuilder();
        foreach (Glyph g in SegmentCoord(px, w, h)) sb.Append(g.W > 14 ? '?' : Classify(g));
        return sb.ToString();
    }

    static int[] CoordPixels(Frame f)
    {
        Rectangle rc = CoordRect; int[] px = new int[rc.Width * rc.Height];
        for (int y = 0; y < rc.Height; y++)
            for (int x = 0; x < rc.Width; x++) px[y * rc.Width + x] = f.Px[(rc.Top + y) * f.W + rc.Left + x];
        return px;
    }

    static bool ReadPos(Frame f, out double x, out double y)
    {
        x = 0; y = 0;
        if (f.W < CoordRect.Right || f.H < CoordRect.Bottom) return false;
        string t = ReadCoordText(CoordPixels(f), CoordRect.Width, CoordRect.Height);
        string[] p = t.Split(',');
        if (p.Length != 2) return false;
        // A partial read ("40.2,4?.9": pink flowers behind the digits in sunny grass) is completed from the
        // last good position when the readable digits agree with a value within 0.3 of it (last 10 s only).
        if (t.IndexOf('?') >= 0)
        {
            if (LastGoodPosTick == 0 || unchecked(Environment.TickCount - LastGoodPosTick) > 10000) return false;
            string px = FillCoord(p[0], LastGoodPosX), py = FillCoord(p[1], LastGoodPosY);
            if (px == null || py == null) return false;
            p[0] = px; p[1] = py;
        }
        bool ok = double.TryParse(p[0], NumberStyles.Float, Inv, out x) && double.TryParse(p[1], NumberStyles.Float, Inv, out y)
               && x > 0 && x < 100 && y > 0 && y < 100;
        if (ok && t.IndexOf('?') < 0) { LastGoodPosX = x; LastGoodPosY = y; LastGoodPosTick = Environment.TickCount; if (LastGoodPosTick == 0) LastGoodPosTick = 1; }
        return ok;
    }
    static double LastGoodPosX, LastGoodPosY; static int LastGoodPosTick;
    // The value within 0.3 of the last good one (nearest first) whose digits match the pattern ('?' = any).
    static string FillCoord(string pat, double last)
    {
        if (pat.IndexOf('?') < 0) return pat;
        for (int k = 0; k <= 3; k++)
            for (int sgn = 1; sgn >= -1; sgn -= 2)
            {
                if (k == 0 && sgn < 0) continue;
                string c = (last + sgn * k * 0.1).ToString("0.0", Inv);
                if (c.Length != pat.Length) continue;
                bool m = true;
                for (int i = 0; i < c.Length && m; i++) if (pat[i] != '?' && pat[i] != c[i]) m = false;
                if (m) return c;
            }
        return null;
    }
    static int CoordFailShots;
    static void SaveCoordFail(Frame f)
    {
        if (CoordFailShots >= 5) return;
        CoordFailShots++;
        using (Bitmap full = GrabBitmap()) SaveRegion(full, new Rectangle(2100, 315, 270, 45), "coord_fail_" + CoordFailShots + ".png", 270, 45, true);
    }

    static bool ReadPos(out double x, out double y) { return ReadPos(Grab(), out x, out y); }

    // ---- Small white numbers on the bag buttons (bottom right of the action bar)
    // With the game option "show free bag space" the backpack button shows the free slots as "(N)", and the
    // quiver button shows how many arrows the quiver holds. Both use the same font, 11 rows tall. Glyphs are
    // kept in templates\num_glyphs.txt (taught with numteach / numteachfile).
    static readonly Rectangle BagFreeRect = new Rectangle(1866, 1307, 48, 16);
    static readonly Rectangle AmmoRect = new Rectangle(1812, 1311, 50, 16);
    static List<KeyValuePair<string, Glyph>> NumTpls;

    static string NumTplPath() { return Path.Combine(TplDir(), "num_glyphs.txt"); }

    static void LoadNumTpls()
    {
        NumTpls = new List<KeyValuePair<string, Glyph>>();
        if (!File.Exists(NumTplPath())) return;
        foreach (string line in File.ReadAllLines(NumTplPath()))
        {
            string[] q = line.Split('\t');
            if (q.Length != 4) continue;
            Glyph g = new Glyph(); g.W = int.Parse(q[1]); g.H = int.Parse(q[2]); g.Bits = q[3];
            NumTpls.Add(new KeyValuePair<string, Glyph>(q[0], g));
        }
    }

    static char ClassifyNum(Glyph g)
    {
        if (NumTpls == null) LoadNumTpls();
        int best = int.MaxValue; char who = '?';
        foreach (KeyValuePair<string, Glyph> t in NumTpls)
        {
            Glyph q = t.Value;
            if (Math.Abs(q.W - g.W) > 1 || Math.Abs(q.H - g.H) > 1) continue;
            for (int dy = -1; dy <= 1; dy++)
                for (int dx = -1; dx <= 1; dx++)
                {
                    int d = 0;
                    for (int y = -1; y <= g.H; y++)
                        for (int x = -1; x <= g.W; x++)
                        {
                            bool a = x >= 0 && x < g.W && y >= 0 && y < g.H && g.Bits[y * g.W + x] == '#';
                            int qx = x + dx, qy = y + dy;
                            bool b = qx >= 0 && qx < q.W && qy >= 0 && qy < q.H && q.Bits[qy * q.W + qx] == '#';
                            if (a != b) d++;
                        }
                    if (d < best) { best = d; who = t.Key[0]; }
                }
        }
        return best != int.MaxValue && best * 100 <= 14 * g.W * g.H ? who : '?';
    }

    static int[] RectPixels(Frame f, Rectangle rc)
    {
        int[] px = new int[rc.Width * rc.Height];
        for (int y = 0; y < rc.Height; y++)
            for (int x = 0; x < rc.Width; x++) px[y * rc.Width + x] = f.Px[(rc.Top + y) * f.W + rc.Left + x];
        return px;
    }

    // Glyphs of a number: runs of near-white columns at least 8 rows tall (smaller specks are not text).
    static List<Glyph> NumGlyphs(int[] px, int w, int h)
    {
        List<Glyph> list = new List<Glyph>();
        foreach (Glyph g in SegmentCoord(px, w, h)) if (g.H >= 8 && g.W <= 9) list.Add(g);
        return list;
    }

    static string ReadNumText(Frame f, Rectangle rc)
    {
        if (f.W != RefW || f.H != RefH) return "";
        StringBuilder sb = new StringBuilder();
        foreach (Glyph g in NumGlyphs(RectPixels(f, rc), rc.Width, rc.Height)) sb.Append(ClassifyNum(g));
        return sb.ToString();
    }

    // Free bag slots from the "(N)" on the backpack button, or -1 if it cannot be read.
    static int BagFree(Frame f)
    {
        string t = ReadNumText(f, BagFreeRect);
        int n;
        if (t.Length >= 3 && t[0] == '(' && t[t.Length - 1] == ')' && int.TryParse(t.Substring(1, t.Length - 2), out n)) return n;
        return -1;
    }

    // Arrows in the quiver from the number on the quiver button, or -1 if it cannot be read.
    // The account owner rearranges the bags (a new pouch was added and the quiver moved three slots to the
    // left in the middle of a run), so the number is looked for along the whole row of bag buttons: the
    // one group of digits that is not in brackets.
    static readonly Rectangle AmmoStripRect = new Rectangle(1560, 1311, 300, 16);
    static int AmmoCount(Frame f)
    {
        if (f.W != RefW || f.H != RefH) return -1;
        Rectangle rc = AmmoStripRect;
        List<Glyph> gs = NumGlyphs(RectPixels(f, rc), rc.Width, rc.Height);
        int found = -1, groups = 0, i = 0;
        while (i < gs.Count)
        {
            int j = i; StringBuilder sb = new StringBuilder();
            sb.Append(ClassifyNum(gs[i]));
            while (j + 1 < gs.Count && gs[j + 1].X - (gs[j].X + gs[j].W) <= 5) { j++; sb.Append(ClassifyNum(gs[j])); }
            string t = sb.ToString(); int n;
            if (t.Length <= 4 && t.IndexOf('?') < 0 && t.IndexOf('(') < 0 && t.IndexOf(')') < 0 && int.TryParse(t, out n)) { found = n; groups++; }
            i = j + 1;
        }
        if (groups == 1) return found;
        // Over 999 the button shows a lone "*" (about 5 x 4 px, too small for the number glyphs): 1000, plenty.
        if (groups == 0 && gs.Count == 0)
        {
            int stars = 0;
            foreach (Glyph g in SegmentCoord(RectPixels(f, rc), rc.Width, rc.Height))
                if (g.H >= 3 && g.H <= 6 && g.W >= 3 && g.W <= 7) stars++;
            if (stars == 1) return 1000;
        }
        return -1;
    }

    static void NumTeach(int[] px, int w, int h, string chars)
    {
        List<Glyph> gs = NumGlyphs(px, w, h);
        if (gs.Count != chars.Length) { Console.WriteLine("numteach: " + gs.Count + " glyphs found but " + chars.Length + " characters given"); return; }
        if (NumTpls == null) LoadNumTpls();
        int added = 0;
        for (int i = 0; i < gs.Count; i++)
        {
            if (ClassifyNum(gs[i]) == chars[i]) continue;
            File.AppendAllText(NumTplPath(), chars[i] + "\t" + gs[i].W + "\t" + gs[i].H + "\t" + gs[i].Bits + "\n");
            NumTpls = null; LoadNumTpls(); added++;
        }
        Console.WriteLine("numteach: " + added + " new glyph(s) saved for \"" + chars + "\"");
    }

    // Keep a picture of a number that could not be read, to teach from afterwards (numteachfile).
    static int NumUnknownSaved;
    static void SaveUnknownNum(Rectangle rc, string tag)
    {
        if (NumUnknownSaved >= 15) return;
        NumUnknownSaved++;
        using (Bitmap full = GrabBitmap())
        {
            SaveRegion(full, rc, "numunknown_" + tag + NumUnknownSaved + ".png", rc.Width, rc.Height, true);
            SaveRegion(full, rc, "numunknown_" + tag + NumUnknownSaved + "_x8.png", rc.Width * 8, rc.Height * 8, true);
        }
    }

    // The options panel of the game is open (its red close button with the yellow X at the top right).
    // The account owner is then using the game: send nothing.
    static bool OptionsOpen(Frame f)
    {
        if (f.W != RefW || f.H != RefH) return false;
        int red = 0, yellow = 0, y = 157;
        for (int x = 1728; x <= 1739; x++) if (f.R(x, y) >= 80 && f.G(x, y) <= 30 && f.B(x, y) <= 30) red++;
        for (int x = 1738; x <= 1747; x++) if (f.R(x, y) >= 200 && f.G(x, y) >= 150 && f.B(x, y) <= 60) yellow++;
        return red >= 5 && yellow >= 3;
    }

    static int[] LoadPng(string path, out int w, out int h)
    {
        using (Bitmap b = new Bitmap(path))
        using (Bitmap c = b.Clone(new Rectangle(0, 0, b.Width, b.Height), PixelFormat.Format32bppArgb))
        {
            w = c.Width; h = c.Height; int[] px = new int[w * h];
            BitmapData d = c.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
            try { Marshal.Copy(d.Scan0, px, 0, px.Length); } finally { c.UnlockBits(d); }
            return px;
        }
    }

    // Save n raw crops of the coordinate text (prefix0.png ...) plus one enlarged sheet for a person to read.
    static void CoordGrab(string prefix, int n, int intervalMs)
    {
        Rectangle rc = CoordRect; const int Z = 4;
        using (Bitmap sheet = new Bitmap(rc.Width * Z, rc.Height * Z * n, PixelFormat.Format24bppRgb))
        using (Graphics g = Graphics.FromImage(sheet))
        {
            g.InterpolationMode = InterpolationMode.NearestNeighbor; g.PixelOffsetMode = PixelOffsetMode.Half;
            for (int i = 0; i < n; i++)
            {
                using (Bitmap full = GrabBitmap())
                {
                    SaveRegion(full, rc, prefix + i + ".png", rc.Width, rc.Height, true);
                    g.DrawImage(full, new Rectangle(0, i * rc.Height * Z, rc.Width * Z, rc.Height * Z), rc, GraphicsUnit.Pixel);
                }
                Thread.Sleep(intervalMs);
            }
            sheet.Save(PathOf(prefix + "_sheet.png"), ImageFormat.Png);
        }
        for (int i = 0; i < n; i++)
        {
            int w, h; int[] px = LoadPng(PathOf(prefix + i + ".png"), out w, out h);
            Console.WriteLine("coordgrab " + prefix + i + ".png glyphs=" + SegmentCoord(px, w, h).Count + " read=" + ReadCoordText(px, w, h));
        }
    }

    // spec: file=text|file=text ... The text is what a person read in that crop, for example 44.6,26.0
    static void CoordTeach(string spec)
    {
        if (CoordTpls == null) LoadCoordTpls();
        Directory.CreateDirectory(TplDir());
        foreach (string item in spec.Split('|'))
        {
            int eq = item.IndexOf('=');
            string file = item.Substring(0, eq), text = item.Substring(eq + 1).Replace(" ", "");
            int w, h; int[] px = LoadPng(PathOf(file), out w, out h);
            List<Glyph> gs = SegmentCoord(px, w, h);
            if (gs.Count != text.Length) { Console.WriteLine("coordteach " + file + ": found " + gs.Count + " glyphs, text has " + text.Length + " - skipped"); continue; }
            int added = 0;
            for (int i = 0; i < gs.Count; i++)
            {
                Glyph g = gs[i]; bool known = false;
                foreach (KeyValuePair<string, Glyph> t in CoordTpls)
                    if (t.Key[0] == text[i] && t.Value.W == g.W && t.Value.H == g.H && t.Value.Top == g.Top && t.Value.Bits == g.Bits) { known = true; break; }
                if (known) continue;
                CoordTpls.Add(new KeyValuePair<string, Glyph>(text[i].ToString(), g));
                File.AppendAllText(CoordTplPath(), text[i] + "\t" + g.W + "\t" + g.H + "\t" + g.Top + "\t" + g.Bits + "\n");
                added++;
            }
            Console.WriteLine("coordteach " + file + ": " + text + " added " + added);
        }
    }

    // ---------------------------------------------------------------- Walking to map coordinates
    static double MapDist(double x0, double y0, double x1, double y1)
    {
        double dx = (x1 - x0) * MapAspect, dy = y1 - y0;
        return Math.Sqrt(dx * dx + dy * dy);
    }

    static double NormDeg(double d)
    {
        while (d > 180) d -= 360;
        while (d < -180) d += 360;
        return d;
    }

    // Bearing from one map position to another, in degrees: 0 = east, 90 = south (map y grows southward),
    // so turning RIGHT makes the heading larger.
    static double BearingDeg(double x0, double y0, double x1, double y1)
    {
        return Math.Atan2(y1 - y0, (x1 - x0) * MapAspect) * 180 / Math.PI;
    }

    // ---- Heading from the player arrow on the minimap
    // The arrow in the middle of the minimap turns with the character: a silver arrowhead with a small blue
    // gem at its back end. It turns about (2212, 195); the gem sits about 5 px behind that point and the tip
    // about 8 px ahead of it. Heading = direction from the gem to the tip, refined by the long axis of the
    // silver pixels. Checked against headings measured from movement: within a few degrees.
    // Other minimap icons (quest marks in the village) can cover the arrow; then this returns false.
    const int ArrowCx = 2212, ArrowCy = 195;
    const double ArrowPivotX = 2211.7, ArrowPivotY = 195.0;

    static bool ReadHeading(Frame f, out double deg)
    {
        deg = 0;
        if (f.W != RefW || f.H != RefH) return false;
        double gx = 0, gy = 0; int gn = 0;
        for (int y = ArrowCy - 9; y <= ArrowCy + 9; y++)
            for (int x = ArrowCx - 9; x <= ArrowCx + 9; x++)
            {
                int r = f.R(x, y), g = f.G(x, y), b = f.B(x, y);
                if (b >= 100 && b - r >= 50 && b - g >= 30) { gx += x; gy += y; gn++; }
            }
        if (gn < 3 || gn > 24) return false;
        gx /= gn; gy /= gn;
        // In the village, quest marks and other icons sit on top of the arrow; their silver parts were once
        // taken for the arrow and the character was steered into a building. So: no yellow icon may touch
        // the arrow, and the gem must be where the arrow's geometry puts it (about 4.7 px behind the pivot).
        int yellow = 0;
        for (int y = ArrowCy - 13; y <= ArrowCy + 13; y++)
            for (int x = ArrowCx - 13; x <= ArrowCx + 13; x++)
                if (f.R(x, y) >= 180 && f.G(x, y) >= 140 && f.B(x, y) <= 90) yellow++;
        if (yellow >= 5) return false;
        // Icons a little further out (white roofs and yellow quest marks around the village) also end up in
        // the "silver" pixels and bend the reading: after selling, a bent reading sent the character 80
        // yards the wrong way. In the grove the ring round the arrow is empty; anything in it = do not trust.
        int ringWhite = 0, ringYellow = 0;
        for (int y = ArrowCy - 27; y <= ArrowCy + 27; y++)
            for (int x = ArrowCx - 27; x <= ArrowCx + 27; x++)
            {
                double d2 = (x - ArrowPivotX) * (x - ArrowPivotX) + (y - ArrowPivotY) * (y - ArrowPivotY);
                if (d2 < 13.5 * 13.5 || d2 > 26 * 26) continue;
                int r = f.R(x, y), g = f.G(x, y), b = f.B(x, y);
                int mn = Math.Min(r, Math.Min(g, b)), mx = Math.Max(r, Math.Max(g, b));
                if (mn >= 170 && mx - mn <= 45) ringWhite++;
                if (r >= 180 && g >= 140 && b <= 90) ringYellow++;
            }
        if (ringWhite >= 6 || ringYellow >= 8) return false;
        double gdx = ArrowPivotX - gx, gdy = ArrowPivotY - gy, gl = Math.Sqrt(gdx * gdx + gdy * gdy);
        if (gl < 3.0 || gl > 6.5) return false;
        List<int> sx = new List<int>(), sy = new List<int>();
        for (int y = (int)gy - 17; y <= (int)gy + 17; y++)
            for (int x = (int)gx - 17; x <= (int)gx + 17; x++)
            {
                int r = f.R(x, y), g = f.G(x, y), b = f.B(x, y);
                int mn = Math.Min(r, Math.Min(g, b)), mx = Math.Max(r, Math.Max(g, b));
                if (mn >= 150 && mx - mn <= 40 && (x - gx) * (x - gx) + (y - gy) * (y - gy) <= 256) { sx.Add(x); sy.Add(y); }
            }
        int n = sx.Count;
        if (n < 18 || n > 48) return false;
        // The tip: the three silver pixels farthest from the gem.
        double[] best = new double[] { -1, -1, -1 }; int[] bi = new int[] { -1, -1, -1 };
        for (int i = 0; i < n; i++)
        {
            double d = (sx[i] - gx) * (sx[i] - gx) + (sy[i] - gy) * (sy[i] - gy);
            for (int k = 0; k < 3; k++)
                if (d > best[k])
                {
                    for (int j = 2; j > k; j--) { best[j] = best[j - 1]; bi[j] = bi[j - 1]; }
                    best[k] = d; bi[k] = i; break;
                }
        }
        double tx = (sx[bi[0]] + sx[bi[1]] + sx[bi[2]]) / 3.0 - gx, ty = (sy[bi[0]] + sy[bi[1]] + sy[bi[2]]) / 3.0 - gy;
        double tl = Math.Sqrt(tx * tx + ty * ty);
        if (tl < 9.3 || tl > 13.2) return false;
        // The tip must lie on the far side of the pivot from the gem.
        if (Math.Abs(NormDeg(Math.Atan2(ty, tx) * 180 / Math.PI - Math.Atan2(gdy, gdx) * 180 / Math.PI)) > 28) return false;
        // The long axis of the silver pixels, pointed the same way as the tip.
        double mx0 = 0, my0 = 0;
        for (int i = 0; i < n; i++) { mx0 += sx[i]; my0 += sy[i]; }
        mx0 /= n; my0 /= n;
        double sxx = 0, syy = 0, sxy = 0;
        for (int i = 0; i < n; i++) { double dx = sx[i] - mx0, dy = sy[i] - my0; sxx += dx * dx; syy += dy * dy; sxy += dx * dy; }
        double th = 0.5 * Math.Atan2(2 * sxy, sxx - syy), ax = Math.Cos(th), ay = Math.Sin(th);
        if (ax * tx + ay * ty < 0) { ax = -ax; ay = -ay; }
        double tip = Math.Atan2(ty, tx) * 180 / Math.PI, pca = Math.Atan2(ay, ax) * 180 / Math.PI;
        deg = Math.Abs(NormDeg(pca - tip)) <= 25 ? NormDeg(tip + NormDeg(pca - tip) / 2) : tip;
        return true;
    }

    // Heading from the arrow's blue gem ALONE (no silver tip, no white-ring test): for the city, where stone
    // bridges and walls make the minimap round the arrow bright and ReadHeading refuses on purpose.
    // Heading = direction from the gem centroid to the pivot (0 = east, 90 = south).
    // Offline test on 11 saved 2370x1333 frames: 55.5 (known 55), 142.1 (known 142), 116.6 (arrow 115),
    // 98.1 (arrow 98), 125.1 (arrow 127), 119.9 (arrow 125). Gem centroid 4.18..4.64 px from the pivot,
    // 5..9 pixels. One frame had another blue blob touching the arrow: 22 pixels, centroid 5.86 px away,
    // heading off by 80 degrees; its blue was e.g. RGB (39,73,113) against gem pixels (38,51,134),
    // (45,57,145), (74,87,177), (100,115,204). Hence the tighter colour test, the 4..14 count, the
    // 3.6..5.4 px distance and the limit of 16 pixels passing ReadHeading's looser blue test.
    static bool ReadHeadingGem(Frame f, out double deg)
    {
        deg = 0;
        if (f.W != RefW || f.H != RefH) return false;
        double gx = 0, gy = 0; int gn = 0, loose = 0;
        for (int y = ArrowCy - 9; y <= ArrowCy + 9; y++)
            for (int x = ArrowCx - 9; x <= ArrowCx + 9; x++)
            {
                int r = f.R(x, y), g = f.G(x, y), b = f.B(x, y);
                if (b >= 100 && b - r >= 50 && b - g >= 30) loose++;
                if (b >= 100 && b - r >= 70 && b - g >= 60) { gx += x; gy += y; gn++; }
            }
        if (gn < 4 || gn > 14) return false;
        if (loose > 16) return false;   // something else blue is touching the arrow
        gx /= gn; gy /= gn;
        double dx = ArrowPivotX - gx, dy = ArrowPivotY - gy, d = Math.Sqrt(dx * dx + dy * dy);
        if (d < 3.6 || d > 5.4) return false;
        deg = Math.Atan2(dy, dx) * 180 / Math.PI;
        return true;
    }

    // Take the heading from the minimap arrow if it can be read. Returns false if not (heading unchanged).
    static bool SyncHeading() { return SyncHeading(Grab()); }
    // The same from a frame already grabbed (GoTo reads the heading from the frame it read the position
    // from: a second grab per pass doubled the pass time with slow captures).
    static bool SyncHeading(Frame f)
    {
        double d;
        // Not in the village: quest marks and trainer icons crowd the middle of the minimap there, and
        // readings bent by them passed every check three times (into a building, 80 yards the wrong way,
        // and short of the vendor). In the village the heading comes from movement, as it did before.
        double px, py;
        // The boxes come from the "noarrow" lines of places.txt for the current zone; without any, the
        // village box measured before the file existed.
        if (ReadPos(f, out px, out py) && InNoArrowBox(px, py)) return false;
        if (!ReadHeading(f, out d)) return false;
        HeadingDeg = d; HeadingKnown = true; HeadingDrift = 0;
        return true;
    }

    // Turn on the spot to a bearing. With the minimap arrow readable this is a closed loop: turn, look at
    // the arrow, turn the rest. Without it, one timed turn from the tracked heading (only if that is fresh).
    static void FaceBearing(double want)
    {
        for (int i = 0; i < 5; i++)
        {
            if (!SyncHeading())
            {
                if (i > 0 || !HeadingKnown || HeadingDrift > 200) return;
                double e0 = NormDeg(want - HeadingDeg);
                if (Math.Abs(e0) >= 12) Hold(e0 > 0 ? "RIGHT" : "LEFT", (int)Math.Min(1050, Math.Abs(e0) / TurnDegPerMs));
                return;
            }
            double err = NormDeg(want - HeadingDeg);
            if (Math.Abs(err) < 8) return;
            Hold(err > 0 ? "RIGHT" : "LEFT", (int)Math.Max(25, Math.Min(1300, Math.Abs(err) / TurnDegPerMs * 0.92)));
            // The arrow is redrawn a moment after the turn ends. With slow captures (350-530 ms a picture) the
            // next look after 90 ms could still show the old heading and the rest was turned a second time:
            // wait about one capture time.
            Thread.Sleep(Math.Max(90, Math.Min(800, GrabMs)));
        }
    }

    // Run to a map position. The game shows no heading, so the heading is measured from how the position
    // changes while running, and corrected with the turn keys without stopping. If the position stops
    // changing the character is stuck: back off and try to pass the obstacle on one side, then the other,
    // at a wider angle each time.
    // Returns: arrived | stuck | nopos | timeout | attacked | notexpected | zonechange
    static int StuckShots;
    // Running speed and yards per map unit (39 yd per y unit on Zephras Isle, scaled by "mapyards").
    const double RunYdPerS = 7.0;
    static double YdPerMapUnit() { return 39.0 * FollowUnit; }
    // How long the position may stay the same before GoTo calls it stuck: the time to run across two
    // coordinate steps of 0.1 along x (the coarser axis) plus two capture times, at least the old 1.8 s.
    // (2026-11-14, captures of about 500 ms: 1.8 s was shorter than one pass plus the age of the
    // picture, and legs in the open ended in "stuck" detours again and again.)
    static long StuckWindowMs()
    {
        double stepMs = 2 * 0.1 * MapAspect * YdPerMapUnit() / RunYdPerS * 1000;
        return (long)Math.Max(1800, stepMs + 2 * GrabMs);
    }
    static string GoTo(double tx, double ty, double tol, int maxMs)
    {
        double x, y;
        long grabSeq0 = GrabSeq;
        // The position text is sometimes unreadable for a moment (a bright object behind it): try a few times.
        bool posOk = ReadPos(out x, out y);
        int noposReads = posOk ? 0 : 1;
        for (int i = 1; i < 11 && !posOk; i++) { Thread.Sleep(300); posOk = ReadPos(out x, out y); if (!posOk) noposReads++; }
        if (!posOk) { Console.WriteLine("goto result=nopos nopos_reads=" + noposReads + " grab_ms=" + GrabMsSince(grabSeq0)); LastGoToResult = "nopos"; return "nopos"; }
        Stopwatch sw = Stopwatch.StartNew();
        double ax = x, ay = y, lx = x, ly = y, bx = x, by = y;
        bool arrowBad = false;
        long lastMove = 0, lastSteer = -1000, lastTurnEnd = 0, lastReadAt = -1;
        double passMs = 0;          // smoothed time between two position reads while running
        bool nearSaid = false;
        int stuck = 0, unread = 0, turns = 0;
        long unreadSince = -1;
        double[] detour = new double[] { 70, -70, 115, -115, 155, -155 };
        int goHp = -1;
        int farRun = 0; double farX = 0, farY = 0, farPx = 0, farPy = 0;     // zone change: see the position check below
        string result = "timeout";
        if (MapDist(x, y, tx, ty) <= tol) result = "arrived";
        else
        {
            FaceBearing(BearingDeg(x, y, tx, ty));
            Down(KeyForward);
            // The "no position change" clock starts here, not before FaceBearing: FaceBearing turns on the spot,
            // and with slow captures its looks took longer than the stuck window, so the first pass found the
            // start position unchanged and called it stuck (G10_in, 2026-11-14: "stuck=1" in nearly every
            // 6 s piece, the detours took the character 70 yd off the route).
            lastMove = sw.ElapsedMilliseconds; lastTurnEnd = lastMove;
            int combatPasses = 0;
            try
            {
                while (sw.ElapsedMilliseconds < maxMs)
                {
                    Thread.Sleep(100);
                    long now = sw.ElapsedMilliseconds;
                    double cx, cy;
                    Frame gf = Grab();
                    // Not the expected character or interface: stop walking at once and send nothing; give up
                    // when it has lasted 800 ms, walk on if it was one odd frame. (The options panel dims the
                    // name too; that pause is handled below, so it is left out here.)
                    if (!OptionsOpen(gf) && !ExpectedCharacter(gf))
                    {
                        Up(KeyForward);
                        bool back = false;
                        while (sw.ElapsedMilliseconds - now < 800)
                        {
                            Thread.Sleep(150);
                            if (ExpectedCharacter(Grab())) { back = true; break; }
                        }
                        if (!back) { result = "notexpected"; break; }
                        Down(KeyForward);
                        lastMove = sw.ElapsedMilliseconds; maxMs += (int)(sw.ElapsedMilliseconds - now);
                        continue;
                    }
                    if (GoToStopWhenHit)
                    {
                        // Walking does not fight back. On 2026-11-12 a bear followed the character for 13
                        // seconds of walking and took it from 51% to 28%; the fight after that ended at 1%.
                        int hpNow = Read(gf).Php;
                        if (goHp < 0 || hpNow > goHp) goHp = hpNow;
                        if (hpNow > 0 && hpNow < goHp - 4) { result = "attacked"; break; }
                        // The in-combat mark shows it before the first hit lands (two passes in a row, so
                        // that one stray frame does not stop the walk).
                        if (InCombat(gf)) { if (++combatPasses >= 2) { result = "attacked"; break; } } else combatPasses = 0;
                    }
                    if (OptionsOpen(gf))
                    {
                        // The account owner has opened the options panel: stand still and send nothing.
                        Up(KeyForward);
                        Console.WriteLine("  options panel is open: standing still");
                        for (int w = 0; w < 600 && OptionsOpen(Grab()); w++) Thread.Sleep(1000);
                        Down(KeyForward);
                        lastMove = sw.ElapsedMilliseconds; maxMs += (int)(sw.ElapsedMilliseconds - now);
                        continue;
                    }
                    if (!Held.Contains(KeyForward)) Down(KeyForward);     // after a short-step close-in left by an odd frame
                    bool gotPos = ReadPos(gf, out cx, out cy);
                    if (!gotPos || MapDist(cx, cy, lx, ly) > 1.5)
                    {
                        // A far reading is normally a misread. Five far readings in a row that agree with each
                        // other mean the character is on another map (zone border, portal, graveyard): the
                        // target coordinates mean nothing there, so stop. Unreadable frames in between (a
                        // loading screen) neither count nor break the row.
                        if (gotPos)
                        {
                            if (farRun > 0 && MapDist(cx, cy, farX, farY) <= 0.4 && MapDist(cx, cy, farPx, farPy) <= 0.4) farRun++;
                            else { farRun = 1; farX = cx; farY = cy; }
                            farPx = cx; farPy = cy;
                            if (farRun >= 5) { x = cx; y = cy; result = "zonechange"; break; }
                        }
                        // Unreadable (or a misread far away): keep walking the same course (dead reckoning) for
                        // up to 3 s; then stand, and try 10 more reads over 3 s before giving up. (Pink flowers
                        // behind the digits made every leg end "nopos" within 4 s in sunny grass.)
                        noposReads++; unread++;
                        if (!gotPos) SaveCoordFail(gf);
                        if (unreadSince < 0) unreadSince = now;
                        if (now - unreadSince >= 3000)
                        {
                            Up(KeyForward); Thread.Sleep(300);
                            bool back = false;
                            for (int i = 0; i < 10 && !back; i++) { double rx, ry; if (ReadPos(out rx, out ry) && MapDist(rx, ry, lx, ly) <= 1.5) back = true; else { noposReads++; Thread.Sleep(300); } }
                            if (!back) { result = "nopos"; break; }
                            Down(KeyForward);
                            unreadSince = -1; unread = 0; lastMove = sw.ElapsedMilliseconds;
                        }
                        continue;
                    }
                    unread = 0; farRun = 0; unreadSince = -1;
                    x = cx; y = cy;
                    // Remember where the body is, for CorpseRun (a death during a vendor trip once sent the
                    // ghost to the place recorded before the trip). A ghost reads 0 health: not stored then.
                    if (Read(gf).Php > 0) { LastPosX = cx; LastPosY = cy; if (!InCombat(gf)) DropCrumb(cx, cy); }
                    if (MapDist(cx, cy, tx, ty) <= tol) { result = "arrived"; break; }
                    if (lastReadAt >= 0)
                    {
                        double gap = Math.Min(3000, now - lastReadAt);
                        passMs = passMs <= 0 ? gap : (2 * passMs + gap) / 3;
                    }
                    lastReadAt = now;
                    // Close in with short presses when the next read would come after running further than the
                    // target zone is wide (or than one coordinate step). With slow captures a pass took over a
                    // second, about 8 yd of running, against a zone of a few yards: the reads jumped over it and
                    // the walk ran past, turned, and ran past again. With fast captures this does not trigger.
                    {
                        double ydU = YdPerMapUnit();
                        double runYd = RunYdPerS * passMs / 1000, tolYd = tol * ydU, distYd = MapDist(cx, cy, tx, ty) * ydU;
                        if (passMs > 0 && runYd > Math.Max(tolYd, 0.1 * ydU) && distYd <= 1.5 * runYd + tolYd)
                        {
                            if (!nearSaid) { nearSaid = true; Console.WriteLine("  goto: closing in with short steps (" + Math.Round(distYd) + " yd left, " + Math.Round(passMs) + " ms between reads)"); }
                            Up(KeyForward);
                            bool nearHit = false, nearDone = false, nearOdd = false; int nearCombat = 0;
                            double sx0 = cx, sy0 = cy; bool pulsed = false;
                            for (int k = 0; k < 6 && sw.ElapsedMilliseconds < maxMs; k++)
                            {
                                Thread.Sleep(Math.Max(100, Math.Min(800, GrabMs)));     // the picture catches up with the stop
                                Frame nf = Grab();
                                // Not the expected character, or the options panel: leave it to the checks at
                                // the top of the main loop (the forward key stays up).
                                if (OptionsOpen(nf) || !ExpectedCharacter(nf)) { nearOdd = true; break; }
                                if (GoToStopWhenHit)
                                {
                                    int hpN = Read(nf).Php;
                                    if (hpN > 0 && goHp >= 0 && hpN < goHp - 4) { nearHit = true; break; }
                                    if (InCombat(nf)) { if (++nearCombat >= 2) { nearHit = true; break; } } else nearCombat = 0;
                                }
                                double nx, ny;
                                if (!ReadPos(nf, out nx, out ny) || MapDist(nx, ny, lx, ly) > 1.5) { noposReads++; continue; }
                                x = nx; y = ny; lx = nx; ly = ny;
                                if (MapDist(nx, ny, tx, ty) <= tol) { nearDone = true; break; }
                                // The heading from the last short run when it went far enough (FaceBearing then
                                // takes the minimap arrow instead where that is readable).
                                if (pulsed && MapDist(sx0, sy0, nx, ny) >= 0.25)
                                {
                                    HeadingDeg = BearingDeg(sx0, sy0, nx, ny); HeadingKnown = true; HeadingDrift = 0;
                                }
                                FaceBearing(BearingDeg(nx, ny, tx, ty));
                                double dYd = MapDist(nx, ny, tx, ty) * ydU;
                                sx0 = nx; sy0 = ny; pulsed = true;
                                Hold(KeyForward, (int)Math.Max(150, Math.Min(1500, dYd / RunYdPerS * 1000)));
                            }
                            if (nearHit) { result = "attacked"; break; }
                            if (nearDone) { result = "arrived"; break; }
                            if (!nearOdd) Down(KeyForward);
                            ax = x; ay = y; lx = x; ly = y; bx = x; by = y;
                            lastMove = sw.ElapsedMilliseconds; lastTurnEnd = lastMove; lastReadAt = -1; passMs = 0;
                            continue;
                        }
                    }
                    if (cx != lx || cy != ly) { lx = cx; ly = cy; lastMove = now; }
                    else if (now - lastMove > StuckWindowMs())
                    {
                        if (++stuck > detour.Length) { result = "stuck"; break; }
                        Up(KeyForward);
                        // A picture of what is in the way, for improving the routes afterwards (a few per run).
                        if (stuck == 1 && StuckShots < 8)
                        {
                            StuckShots++;
                            Shot("goto_stuck_" + StuckShots + "_at_" + cx.ToString(Inv) + "_" + cy.ToString(Inv) + ".jpg", 0, 0, 1, 1, MaxW);
                        }
                        Hold("S", 800);
                        // FaceBearing does nothing when the heading is only a stale guess, and then the detour
                        // would push into the same obstacle again; in that case just turn a quarter.
                        if (SyncHeading() || (HeadingKnown && HeadingDrift <= 200)) FaceBearing(BearingDeg(cx, cy, tx, ty) + detour[stuck - 1]);
                        // Heading unknown (nothing has moved yet, so it could not be measured): keep turning the
                        // SAME way, a quarter turn at a time, until some direction is open. (Alternating right
                        // and left came back to the blocked direction every second try and never got away
                        // from the vendor's tent.)
                        else Hold("RIGHT", 500);
                        Down(KeyForward);
                        // The detour run used to be one blind sleep of 1.7-3.7 s: under GoToStopWhenHit an
                        // attack went unnoticed for the whole unstick manoeuvre (2026-11-13: 25 s of detours
                        // among three creatures, health 100 -> 57, death). Look every 100 ms instead.
                        bool hitInDetour = false; int detourCombat = 0;
                        long detourEnd = sw.ElapsedMilliseconds + 1300 + 400 * stuck;
                        while (sw.ElapsedMilliseconds < detourEnd)
                        {
                            Thread.Sleep(100);
                            if (!GoToStopWhenHit) continue;
                            Frame df = Grab();
                            int hpD = Read(df).Php;
                            if (hpD > 0 && goHp >= 0 && hpD < goHp - 4) { hitInDetour = true; break; }
                            if (InCombat(df)) { if (++detourCombat >= 2) { hitInDetour = true; break; } } else detourCombat = 0;
                        }
                        if (hitInDetour) { result = "attacked"; break; }
                        if (ReadPos(out cx, out cy)) { x = cx; y = cy; }
                        ax = x; ay = y; lx = x; ly = y; lastMove = sw.ElapsedMilliseconds;
                        bx = x; by = y; lastReadAt = -1;
                        continue;
                    }
                    // After a turn the next picture may still show the old heading (captures of 350-530 ms on
                    // 2026-11-14): judge the heading only from a frame grabbed at least one capture time after
                    // the turn ended. So at most one steering correction per fresh reading.
                    if (now - lastTurnEnd < Math.Max(100, GrabMs)) continue;
                    double mx = (cx - ax) * MapAspect, my = cy - ay;
                    // Heading: from the minimap arrow when it can be read (at once, every pass, from the same
                    // frame as the position); otherwise from how the position changed, which needs some
                    // distance first.
                    bool arrowOk = !arrowBad && SyncHeading(gf), fromMove = false;
                    if (arrowOk)
                    {
                        // Cross-check: over a stretch run without turning, the direction actually travelled
                        // must agree with the arrow. If it does not, the arrow is not used again on this leg.
                        double qx = (cx - bx) * MapAspect, qy = cy - by;
                        if (Math.Sqrt(qx * qx + qy * qy) >= 0.35)
                        {
                            double mh = Math.Atan2(qy, qx) * 180 / Math.PI;
                            if (Math.Abs(NormDeg(mh - HeadingDeg)) > 60)
                            {
                                Console.WriteLine("  minimap arrow says " + Math.Round(HeadingDeg) + " but the movement says " + Math.Round(mh) + ": arrow ignored for this leg");
                                arrowBad = true; arrowOk = false; fromMove = true;
                                HeadingDeg = mh; HeadingKnown = true; HeadingDrift = 0;
                            }
                            bx = cx; by = cy;
                        }
                    }
                    if (arrowOk)
                    {
                        if (now - lastSteer < 250) continue;
                        lastSteer = now;
                    }
                    else if (!fromMove)
                    {
                        if (Math.Sqrt(mx * mx + my * my) < 0.42) continue;
                        HeadingDeg = Math.Atan2(my, mx) * 180 / Math.PI; HeadingKnown = true; HeadingDrift = 0;
                    }
                    // Close to the target the bearing jumps about (the position has one decimal): steer less.
                    if (MapDist(cx, cy, tx, ty) < 0.15) continue;
                    double err = NormDeg(BearingDeg(cx, cy, tx, ty) - HeadingDeg);
                    if (Math.Abs(err) > 12)
                    {
                        int ms = (int)Math.Min(1000, Math.Abs(err) / TurnDegPerMs);
                        bool big = Math.Abs(err) > 100;
                        if (big) Up(KeyForward);            // do not run further the wrong way while turning round
                        Hold(err > 0 ? "RIGHT" : "LEFT", ms);
                        if (big) Down(KeyForward);
                        lastTurnEnd = sw.ElapsedMilliseconds;
                        turns++;
                        if (ReadPos(out cx, out cy)) { x = cx; y = cy; }
                        lx = x; ly = y; lastMove = sw.ElapsedMilliseconds;
                        bx = x; by = y;
                    }
                    ax = x; ay = y;
                }
            }
            finally { Up(KeyForward); }
        }
        WalkMsTotal += sw.ElapsedMilliseconds; FarClicked.Clear();     // (the plates seen before have moved)
        Console.WriteLine("goto result=" + result + " target=" + tx.ToString(Inv) + "," + ty.ToString(Inv) + " pos=" + x.ToString(Inv) + "," + y.ToString(Inv) +
                          " ms=" + sw.ElapsedMilliseconds + " turns=" + turns + " stuck=" + stuck +
                          " heading=" + (HeadingKnown ? Math.Round(NormDeg(HeadingDeg)).ToString(Inv) : "unknown") + (noposReads > 0 ? " nopos_reads=" + noposReads : "") +
                          " grab_ms=" + GrabMsSince(grabSeq0));
        LastGoToResult = result;
        return result;
    }

    // True while Hunt() is walking between its points or out to the resting place: GoTo then gives up with
    // "attacked" as soon as health drops, so that the hunt can turn round and fight.
    static bool GoToStopWhenHit;

    static bool OutsideBox(double x, double y) { return x < BoxX0 || x > BoxX1 || y < BoxY0 || y > BoxY1; }

    static int RoamIdx = -1;

    static int NearestRoamPt(double x, double y)
    {
        int best = 0; double bd = 1e9;
        for (int i = 0; i < RoamPts.Length; i++) { double d = MapDist(x, y, RoamPts[i][0], RoamPts[i][1]); if (d < bd) { bd = d; best = i; } }
        return best;
    }

    // Move to the next point of the round (or to the nearest one when coming back from outside the area).
    static string Roam(bool nearest)
    {
        double x, y;
        if (!ReadPos(out x, out y)) return "nopos";
        if (nearest || RoamIdx < 0)
        {
            RoamIdx = NearestRoamPt(x, y);
            if (!nearest && MapDist(x, y, RoamPts[RoamIdx][0], RoamPts[RoamIdx][1]) < 0.35) RoamIdx = (RoamIdx + 1) % RoamPts.Length;
        }
        else RoamIdx = (RoamIdx + 1) % RoamPts.Length;
        GoToStopWhenHit = true;
        try { return GoTo(RoamPts[RoamIdx][0], RoamPts[RoamIdx][1], 0.22, 25000); }
        finally { GoToStopWhenHit = false; }
    }

    // ---------------------------------------------------------------- Bag contents
    // The combined bag window (key B) at the bottom right: 3 rows of 10 slot positions, 52.5 px apart.
    // The account owner changes bags, so the number of rows changes (3 rows on the morning of 2026-11-12,
    // 4 in the afternoon). The bottom row always sits at the same height and the window grows upward, so
    // the rows are counted from where the red close button is (BagRowsOpen).
    const int BagCols = 10;
    const double BagX0 = 1852.5, BagBottomY = 1171.5, BagPitch = 52.5;
    static int BagRows = 3;
    static double BagY0 = 1066.5;

    // ---- Bag items by their icon (steps saveicon, bagicons, sellicons)
    // The combined bag window: 10 columns, rows 52.5 px apart in both directions (the bottom row's centre at
    // y 1171.5, so with 5 rows the top row is at 961.5; BagOpen finds the number of rows). The icon is
    // compared WITHOUT its lower part, where the stack count is drawn: the 38 px wide band from 19 px above
    // the centre to 1 px below it, best of +-2 px shifts, mean absolute difference per channel (0 = the
    // same picture). Measured on baglist\bag0.png: the same item in different slots 0.0-0.5; different
    // items 7.2 and more, except boar meat and the drumstick, whose icons are identical (0.0) and cannot be
    // told apart. Templates named empty* are empty-slot pictures.
    const double IconMaxDiff = 4.0;
    static int[] IconCentre(int r, int c)
    {
        return new int[] { (int)Math.Round(BagX0 + c * BagPitch), (int)Math.Round(BagY0 + r * BagPitch) };
    }
    sealed class IconTpl { public string Name; public int[] Px; public int W, H; }
    static List<IconTpl> LoadIconTpls()
    {
        List<IconTpl> list = new List<IconTpl>();
        if (!Directory.Exists(TplDir())) return list;
        foreach (string p in Directory.GetFiles(TplDir(), "icon_*.png"))
        {
            IconTpl t = new IconTpl(); t.Name = Path.GetFileNameWithoutExtension(p).Substring(5);
            t.Px = LoadPng(p, out t.W, out t.H);
            if (t.W == 38 && t.H == 38) list.Add(t);
        }
        return list;
    }
    static double IconDiff(Frame f, int r, int c, IconTpl t)
    {
        int[] ce = IconCentre(r, c);
        double best = 255;
        for (int dy = -2; dy <= 2; dy++)
            for (int dx = -2; dx <= 2; dx++)
            {
                long sum = 0; int n = 0;
                for (int y = 0; y < 21; y++)
                    for (int x = 0; x < 38; x++)
                    {
                        int fx = ce[0] - 19 + x + dx, fy = ce[1] - 19 + y + dy;
                        if (fx < 0 || fy < 0 || fx >= f.W || fy >= f.H) continue;
                        int a = f.Px[fy * f.W + fx], b = t.Px[y * 38 + x];
                        sum += Math.Abs(((a >> 16) & 255) - ((b >> 16) & 255)) + Math.Abs(((a >> 8) & 255) - ((b >> 8) & 255)) + Math.Abs((a & 255) - (b & 255));
                        n += 3;
                    }
                if (n > 0) best = Math.Min(best, (double)sum / n);
            }
        return best;
    }
    // The best and second best template of a slot.
    static string SlotItem(Frame f, int r, int c, List<IconTpl> tpls, out double best, out string second, out double sbest)
    {
        best = 255; sbest = 255; string who = null; second = null;
        foreach (IconTpl t in tpls)
        {
            double d = IconDiff(f, r, c, t);
            if (d < best) { sbest = best; second = who; best = d; who = t.Name; }
            else if (d < sbest) { sbest = d; second = t.Name; }
        }
        return who;
    }
    static readonly string[] NeverSell = { "hearth", "heirloom", "wolfmeat", "windstone", "arrows" };
    static string SellIcons(string[] wanted, out int sold)
    {
        sold = 0;
        List<string> want = new List<string>();
        foreach (string w in wanted)
        {
            if (Array.IndexOf(NeverSell, w) >= 0) { Console.WriteLine("  sellicons: " + w + " is never sold"); continue; }
            want.Add(w);
        }
        if (want.Count == 0) return "nothing";
        Frame f = Grab();
        if (!MerchantOpen(f)) { Console.WriteLine("  sellicons: no merchant window open"); return "nomerchant"; }
        bool opened = false;
        if (!BagOpen(f))
        {
            Tap("B"); Thread.Sleep(700); opened = true;
            if (!BagOpen(Grab())) { Console.WriteLine("  sellicons: the bag window did not open"); return "nobag"; }
        }
        List<IconTpl> tpls = LoadIconTpls();
        string result = "done";
        for (int click = 0; click < 50; click++)
        {
            f = Grab(); BagOpen(f);
            int fr = -1, fc = -1; string fn = null;
            for (int r = 0; r < BagRows && fr < 0; r++)
                for (int c = 0; c < BagCols && fr < 0; c++)
                {
                    double b, sb; string sn;
                    string who = SlotItem(f, r, c, tpls, out b, out sn, out sb);
                    // (Two different items that both match, like boar meat and the drumstick: not sold.)
                    if (who != null && b <= IconMaxDiff && want.Contains(who) && !(sn != null && sb <= IconMaxDiff)) { fr = r; fc = c; fn = who; }
                }
            if (fr < 0) break;
            int[] ce = IconCentre(fr, fc);
            Click((double)ce[0] / RefW, (double)ce[1] / RefH, true);
            Thread.Sleep(400);
            Frame g = Grab();
            double b2, sb2; string sn2;
            string now = SlotItem(g, fr, fc, tpls, out b2, out sn2, out sb2);
            if (now == fn && b2 <= IconMaxDiff) { Console.WriteLine("  sellicons: the click on " + fn + " at " + fr + "," + fc + " changed nothing: stopping"); result = "nochange"; break; }
            sold++;
            Console.WriteLine("  sold " + fn + " at " + fr + "," + fc);
        }
        MouseMsg(0x0200, 0.5, 0.3, 0);
        if (opened) { Tap("B"); Thread.Sleep(400); }
        return result;
    }

    // Average colour of the upper-left part of a slot (the stack count sits at the lower right).
    static int[] SlotColour(Frame f, int row, int col)
    {
        int cx = (int)(BagX0 + col * BagPitch), cy = (int)(BagY0 + row * BagPitch);
        long r = 0, g = 0, b = 0; int n = 0;
        for (int y = cy - 14; y <= cy + 2; y++)
            for (int x = cx - 14; x <= cx + 4; x++)
            {
                int xx = f.SX(x), yy = f.SY(y);
                r += f.R(xx, yy); g += f.G(xx, yy); b += f.B(xx, yy); n++;
            }
        return new int[] { (int)(r / n), (int)(g / n), (int)(b / n) };
    }

    // How uneven the same part of a slot is (standard deviation of brightness). An empty slot is flat.
    static int SlotSpread(Frame f, int row, int col)
    {
        int cx = (int)(BagX0 + col * BagPitch), cy = (int)(BagY0 + row * BagPitch);
        double sum = 0, sq = 0; int n = 0;
        for (int y = cy - 14; y <= cy + 2; y++)
            for (int x = cx - 14; x <= cx + 4; x++)
            {
                int xx = f.SX(x), yy = f.SY(y);
                double v = (f.R(xx, yy) + f.G(xx, yy) + f.B(xx, yy)) / 3.0;
                sum += v; sq += v * v; n++;
            }
        double mean = sum / n;
        return (int)Math.Sqrt(Math.Max(0, sq / n - mean * mean));
    }

    // The window holds 26 slots: the first row has only six, at the right. The last six slots (the right
    // part of the bottom row) are the quiver; an empty quiver slot takes arrows only, so it is not room
    // for loot. (Both were counted as free on 2026-11-12: "7 free" was read with the bag full.)
    // (That was the 3-row layout with a quiver. With any other number of rows the layout is not known:
    // the empty-slot count is then not trusted, only the count of arrow stacks is.)
    static bool SlotExists(int row, int col) { return !(BagRows == 3 && row == 0 && col < 4); }
    static bool QuiverSlot(int row, int col) { return BagRows == 3 && row == 2 && col >= 4; }

    // The red close button of the bag window sits 104 px above the middle of the first row of slots.
    // Returns the number of rows of the open window (2-6), or 0 when the window is not open.
    static int BagRowsOpen(Frame f)
    {
        for (int rows = 2; rows <= 6; rows++)
        {
            int yc = (int)(BagBottomY - (rows - 1) * BagPitch - 104), hits = 0;
            for (int dy = -6; dy <= 6; dy += 6)
            {
                int n = 0, y = f.SY(yc + dy);
                for (int x = 2327; x <= 2351; x += 3)
                {
                    int xx = f.SX(x);
                    if (f.R(xx, y) >= 0x28 && f.G(xx, y) <= 0x12 && f.B(xx, y) <= 0x12) n++;
                }
                if (n >= 4) hits++;
            }
            if (hits >= 2) return rows;
        }
        return 0;
    }

    static bool BagOpen(Frame f)
    {
        int rows = BagRowsOpen(f);
        if (rows > 0) { BagRows = rows; BagY0 = BagBottomY - (rows - 1) * BagPitch; }
        return rows > 0;
    }

    // Open the bag (if it is not open), count the empty slots and the stacks of arrows, and close it again.
    static bool BagInfo(out int free, out int arrows)
    {
        free = -1; arrows = -1;
        bool wasOpen = BagOpen(Grab());
        if (!wasOpen) { Tap("B"); Thread.Sleep(450); }
        // The window fades in, and colours read during the fade are wrong (arrows were once counted as 5
        // instead of 8). Read until two readings in a row agree.
        int lastFree = -2, lastArrows = -2;
        bool stable = false;
        for (int attempt = 0; attempt < 8 && !stable; attempt++)
        {
            // A hover tooltip (experience bar, a creature under the cursor) is drawn at the bottom right, on
            // top of the bag window, and hides slots: free slots were once read as 12 instead of 3. Put the
            // game's idea of the cursor on the bag's title bar, which has no tooltip.
            MouseMsg(0x0200, 0.881, 0.725, 0);
            Thread.Sleep(250);
            Frame f = Grab();
            if (!BagOpen(f)) continue;
            int fr = 0, ar = 0;
            for (int r = 0; r < BagRows; r++)
                for (int c = 0; c < BagCols; c++)
                {
                    if (!SlotExists(r, c)) continue;
                    int[] v = SlotColour(f, r, c);
                    // Empty slots are see-through, so their colour shifts a little with what is behind the window.
                    if (Math.Abs(v[0] - 0x30) <= 14 && Math.Abs(v[1] - 0x2D) <= 14 && Math.Abs(v[2] - 0x2A) <= 14 && Math.Abs(v[0] - v[2]) <= 12) { if (!QuiverSlot(r, c)) fr++; }
                    else if (v[0] >= 125 && v[0] <= 165 && v[1] >= 130 && v[1] <= 170 && v[2] >= 108 && v[2] <= 145 && v[1] >= v[0]) ar++;
                }
            if (fr == lastFree && ar == lastArrows) { stable = true; free = fr; arrows = ar; }
            lastFree = fr; lastArrows = ar;
        }
        if (!stable) { if (!wasOpen && BagOpen(Grab())) { Tap("B"); Thread.Sleep(900); } free = -1; arrows = -1; return false; }
        if (BagRows != 3) free = -1;        // layout unknown: positions that do not exist look like empty slots
        if (!wasOpen)
        {
            Tap("B"); Thread.Sleep(900);
            if (BagOpen(Grab())) { Thread.Sleep(600); if (BagOpen(Grab())) { Tap("B"); Thread.Sleep(900); } }
        }
        return true;
    }

    // ---------------------------------------------------------------- Wearing better gear (steps baglook, bagsnap, equip)
    // baglook prints the slot grid of the combined bag window, bagsnap also stores a small picture signature
    // of every slot in bag_snap.txt (next to the executable), and equip hovers bag slots, reads the game's
    // comparison tooltip and right-clicks an item only when the comparison shows green "+N" lines and no red
    // "-N" line. The comparison block: a wide gold-yellow line ("if you replace this item, the following stats
    // will change:") and directly under it, left-aligned with it, one line per stat that STARTS with a green
    // "+N" (or a red "-N") followed by the stat name in white.
    // Measured in Python on 2026-11-12 on logs\mission1\rw1.png, rw2.png, rw3.png (quest reward tooltips,
    // one "+N armour" line each); negatives: all 104 other full-size PNGs under logs\ give no block (24 of
    // them have a wide yellow line: chat, quest tracker, options window; none has the stat lines under it).
    // Bag slot grid and signatures measured on logs\bear008\bagA.png, bear1\bag1.png, check_now\finalbag.png,
    // death3\m1.png, m2.png, rep1.png (4 rows) and navtest2\merchant_3.png, merchant_try2.png, talk_1.png (5 rows).
    // Gold-yellow text of the comparison header: (255,210,0), (240,197,2), (224,184,4) on rw1/rw2/rw3; the
    // ratio G/R 0.70..0.92 keeps out the pure yellow (255,255,0) of chat system lines.
    const int EqYelRMin = 170, EqYelGMin = 120, EqYelBMax = 80, EqYelRBMin = 140, EqYelGRMinPct = 70, EqYelGRMaxPct = 92;
    // Green "+N": (12,196,10), (2,223,3) ... on rw1/rw3; anti-aliased edges down to G 110.
    const int EqGrnGMin = 110, EqGrnDiff = 60;
    // Red text: the red armour type of rw3.png, core colours (203,36,35) .. (242,33,33); the digit of the
    // first real red stat line (logs\mission1\equip_2_8.png, "-5 armour") (157,24,29) .. (240,31,32), 26 pixels.
    const int EqRedRMin = 150, EqRedGBMax = 90, EqRedRGMin = 100;
    // The "-" of a red stat line is a thin 2-pixel bar drawn at about half strength: (93,19,28), edges
    // (77,18,28) on equip_2_8.png, so EqRed missed it, the coloured run started at the digit 10 px right of
    // the header edge and the line was not taken. Inside the sign window of a stat line only, a dimmer red
    // also counts (EqSignRed).
    const int EqSignRedRMin = 80, EqSignRedRGMin = 55, EqSignRedRBMin = 50;
    // White stat name after the number (rw1/rw3: about 156 white pixels per line).
    const int EqWhiteMin = 150;
    // Yellow pixels are joined into lines on a grid of 4 x 2 pixel cells; a yellow pixel marks the cells from
    // 10 pixels left to 6 right of it, which bridges the gaps between characters (and a full-width comma).
    const int EqCellW = 4, EqCellH = 2, EqBridgeL = 6, EqBridgeR = 10;
    // Header line size: rw1/rw2/rw3 x 377..656 (280 wide), 14 high, 815..840 yellow pixels.
    const int EqLineHMin = 9, EqLineHMax = 22, EqLineWMin = 180, EqLineNMin = 250;
    // Stat lines: header bottom 388, first stat line ink 393..406, header top 375 -> line pitch 18 (rw1). A
    // stat line k is looked for in rows [bottom+2+18k, bottom+20+18k). Lines after the first: assumption.
    const int EqPitch = 18, EqStatDy0 = 2, EqMaxLines = 8;
    // The "+N" starts at the header's left edge (rw1: header x 377, "+" 377..379; equip_2_8: header x 934,
    // "-" 934..941, digit 944..951): allowed 6 left .. 12 right (12 so that a missed sign still lets the
    // digit, 10 px right, start the line).
    // The coloured run (gaps up to 6 px) is at most 50 wide ("+36" is 22 wide on rw3) and has 8+ coloured
    // pixels (rw1 41, rw3 65); it is followed within 40 px by 12+ white pixels (rw1 156).
    const int EqLeftTolL = 6, EqLeftTolR = 12, EqSignWin = 60, EqColGap = 6, EqColWMax = 50, EqColNMin = 8, EqWhiteWin = 40, EqWhiteNMin = 12;
    // Tooltip borders: a pixel of mean brightness 85+ (tan border 8B6A3D / A6845A; tooltip inside 16121C).
    const int EqBorderLum = 85;
    // Red text in the item's own tooltip (beside the compared one) = the character cannot use it: rw3.png
    // (mail, printed in red) 150 red pixels, rw1/rw2 0. Runs longer than 22 px are not text.
    const int EqUnusableRed = 30;
    // The header line can run on into yellow pixels of a bag icon seen through the see-through tooltips:
    // logs\mission9\equip_2_8.png and logs\mission10\equip_3_8.png (slot in bag column 8), header ink x
    // 1803..2082, then 18 empty columns, then yellow 2101..2104 of an icon under the item's own tooltip. The
    // line came out 1803..2104, the right border was looked for from 2105 on (inside the item's tooltip, it
    // took an icon pixel at 2115), no box was found and the red "mail" was not counted. Inside the header the
    // gaps between yellow columns are at most 9 (comma and colon; every equip_*.png of logs\mission3..10),
    // so for the border search the line ends before the first gap of more than 12 empty columns.
    const int EqHdrGapMax = 12;
    // Search region around a hovered bag slot (reference pixels): the tooltips of a bag slot are drawn up and
    // to the left of it. Assumption (no picture of a bag slot tooltip): generous, x from 1400 left of the
    // slot centre to 80 right of it, y from the top of the screen to 80 below the slot centre.
    const int EqRegLeft = 1400, EqRegRight = 80, EqRegBelow = 80;
    // Slot signature: mean colour of a 4 x 4 grid of 6 x 6 cells over the icon, x and y from 18 before to 6
    // after the slot centre (the stack count at the lower right stays out). Mean absolute difference of the
    // 48 values: same item in the same slot 0.0-0.8 in different pictures, empty slots up to 4.8 (the window
    // is see-through), the same item at a neighbouring column 3.7 (meat) and 10.0 (arrows: half-pixel
    // shift, never compared), different item or item vs empty 19.8 and more, but the same item once lit by
    // the game's highlight frame 13.4 (bear1\bag1.png). Above 9 counts as a different content.
    // Not every swap changes the icon: slot 2,8 on logs\mission1\vendor1.png (new cloth trousers, before)
    // and equip_2_8_nochange.png (old worn shorts, after the swap): distance 0.0, the two items use the
    // same icon. No threshold can see that, so Equip hovers the slot again and reads the comparison
    // (EqRecheck) before it concludes "nochange". (The dagger swap at 2,1 in the same pictures: 87.5.)
    const double EqSigDiff = 9.0;
    // A position in the top row is not a slot when its upper part is flat: 0-4 on the 4/5-row pictures,
    // empty slots 12-19.
    const int EqNoSlotSpread = 8;

    sealed class EqBag { public int Rows; public char[,] Kind; public double[,][] Sig; }
    sealed class EqBlock { public int X0, Y0, X1, Y1, Plus, Minus, ItemRed; }

    static bool EqYellow(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        return r >= EqYelRMin && g >= EqYelGMin && b <= EqYelBMax && r - b >= EqYelRBMin && g * 100 <= r * EqYelGRMaxPct && g * 100 >= r * EqYelGRMinPct;
    }
    static bool EqGreen(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        return g >= EqGrnGMin && g - r >= EqGrnDiff && g - b >= EqGrnDiff;
    }
    static bool EqRed(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        return r >= EqRedRMin && g <= EqRedGBMax && b <= EqRedGBMax && r - g >= EqRedRGMin;
    }
    static bool EqSignRed(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        return EqRed(c) || (r >= EqSignRedRMin && g <= EqRedGBMax && b <= EqRedGBMax && r - g >= EqSignRedRGMin && r - b >= EqSignRedRBMin);
    }
    static bool EqWhite(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        return r >= EqWhiteMin && g >= EqWhiteMin && b >= EqWhiteMin;
    }
    static int EqLum(Frame f, int x, int y)
    {
        int c = f.At(x, y);
        return (((c >> 16) & 255) + ((c >> 8) & 255) + (c & 255)) / 3;
    }

    // Wide yellow text lines inside rc (frame pixels): {x0, y0, x1, y1, yellowPixels} each.
    static List<int[]> EqYellowLines(Frame f, Rectangle rc)
    {
        List<int[]> res = new List<int[]>();
        int x0 = rc.Left, y0 = rc.Top;
        int cw = rc.Width / EqCellW, ch = rc.Height / EqCellH;
        if (cw <= 0 || ch <= 0) return res;
        bool[] cell = new bool[cw * ch];
        for (int cy = 0; cy < ch; cy++)
            for (int x = 0; x < rc.Width; x++)
            {
                bool any = false;
                for (int k = 0; k < EqCellH && !any; k++) if (EqYellow(f.Px[(y0 + cy * EqCellH + k) * f.W + x0 + x])) any = true;
                if (!any) continue;
                int c0 = Math.Max(0, (x - EqBridgeR) / EqCellW), c1 = Math.Min(cw - 1, (x + EqBridgeL) / EqCellW);
                for (int c = c0; c <= c1; c++) cell[cy * cw + c] = true;
            }
        bool[] seen = new bool[cw * ch];
        Stack<int> st = new Stack<int>();
        for (int i = 0; i < cw * ch; i++)
        {
            if (!cell[i] || seen[i]) continue;
            seen[i] = true; st.Push(i);
            int mnx = i % cw, mxx = mnx, mny = i / cw, mxy = mny;
            while (st.Count > 0)
            {
                int j = st.Pop(), jx = j % cw, jy = j / cw;
                if (jx < mnx) mnx = jx; if (jx > mxx) mxx = jx; if (jy < mny) mny = jy; if (jy > mxy) mxy = jy;
                for (int dy = -1; dy <= 1; dy++)
                    for (int dx = -1; dx <= 1; dx++)
                    {
                        int nx = jx + dx, ny = jy + dy;
                        if (nx < 0 || ny < 0 || nx >= cw || ny >= ch) continue;
                        int q = ny * cw + nx;
                        if (cell[q] && !seen[q]) { seen[q] = true; st.Push(q); }
                    }
            }
            int bx0 = x0 + mnx * EqCellW, bx1 = x0 + (mxx + 1) * EqCellW, by0 = y0 + mny * EqCellH, by1 = y0 + (mxy + 1) * EqCellH;
            int lx0 = int.MaxValue, lx1 = -1, ly0 = int.MaxValue, ly1 = -1, n = 0;
            for (int y = by0; y < by1; y++)
                for (int x = bx0; x < bx1; x++)
                    if (EqYellow(f.Px[y * f.W + x]))
                    {
                        n++;
                        if (x < lx0) lx0 = x; if (x > lx1) lx1 = x; if (y < ly0) ly0 = y; if (y > ly1) ly1 = y;
                    }
            if (n > 0) res.Add(new int[] { lx0, ly0, lx1, ly1, n });
        }
        return res;
    }

    // The stat lines under a header line whose left edge is lx0 and bottom row ly1: +1 = green, -1 = red.
    static List<int> EqStatLines(Frame f, int lx0, int ly1)
    {
        List<int> res = new List<int>();
        for (int k = 0; k < EqMaxLines; k++)
        {
            int ya = ly1 + EqStatDy0 + EqPitch * k, yb = ya + EqPitch;
            if (yb > f.H) break;
            int xa = Math.Max(0, lx0 - EqLeftTolL), xb = Math.Min(f.W, lx0 + EqSignWin);
            int cl = -1, cr = -1;
            for (int x = xa; x < xb; x++)
            {
                bool col = false;
                for (int y = ya; y < yb && !col; y++) { int c = f.Px[y * f.W + x]; if (EqGreen(c) || EqSignRed(c)) col = true; }
                if (!col) continue;
                if (cl < 0) { cl = x; cr = x; continue; }
                if (x - cr <= EqColGap) cr = x; else break;
            }
            if (cl < 0 || cl > lx0 + EqLeftTolR) break;
            if (cr - cl + 1 > EqColWMax) break;
            int ng = 0, nr = 0, nw = 0;
            for (int y = ya; y < yb; y++)
            {
                for (int x = cl; x <= cr; x++) { int c = f.Px[y * f.W + x]; if (EqGreen(c)) ng++; if (EqSignRed(c)) nr++; }
                for (int x = cr + 1; x < Math.Min(f.W, cr + 1 + EqWhiteWin); x++) if (EqWhite(f.Px[y * f.W + x])) nw++;
            }
            if (ng + nr < EqColNMin) break;
            if (nw < EqWhiteNMin) break;
            res.Add(ng >= nr ? 1 : -1);
        }
        return res;
    }

    // Red text pixels (runs of at most 22) in the rectangle x0..x1-1, y0..y1-1 (frame pixels, clipped).
    static int EqRedText(Frame f, int x0, int x1, int y0, int y1)
    {
        x0 = Math.Max(0, x0); y0 = Math.Max(0, y0); x1 = Math.Min(f.W, x1); y1 = Math.Min(f.H, y1);
        int n = 0;
        for (int y = y0; y < y1; y++)
        {
            int run = 0;
            for (int x = x0; x <= x1; x++)
            {
                if (x < x1 && EqRed(f.Px[y * f.W + x])) { run++; continue; }
                if (run > 0 && run <= 22) n += run;
                run = 0;
            }
        }
        return n;
    }

    // The tooltip beside the compared one (side -1 = left of L, +1 = right of R): found by its border within
    // 14 px at row T+10, its top and bottom along a column 5 px inside that border, and its far edge along a
    // row 3 px above its bottom. Returns {x0, y0, x1, y1} or null.
    static int[] EqOtherBox(Frame f, int L, int R, int T, int side)
    {
        int y = T + 10;
        if (T < 0 || y >= f.H) return null;
        if (side < 0 && L < 0) return null;
        if (side > 0 && R < 0) return null;
        int xb = -1;
        if (side < 0) { for (int x = L - 1; x > Math.Max(-1, L - 15); x--) if (EqLum(f, x, y) >= EqBorderLum) { xb = x; break; } }
        else { for (int x = R + 1; x < Math.Min(f.W, R + 15); x++) if (EqLum(f, x, y) >= EqBorderLum) { xb = x; break; } }
        if (xb < 0) return null;
        int xi = side < 0 ? xb - 5 : xb + 5;
        if (xi < 0 || xi >= f.W) return null;
        int ti = -1, bi = -1;
        for (int yy = y; yy > Math.Max(-1, y - 300); yy--) if (EqLum(f, xi, yy) >= EqBorderLum) { ti = yy; break; }
        for (int yy = y; yy < Math.Min(f.H, y + 800); yy++) if (EqLum(f, xi, yy) >= EqBorderLum) { bi = yy; break; }
        if (ti < 0 || bi < 0) return null;
        int yr = bi - 3, xf = -1;
        if (yr < 0) return null;
        if (side < 0) { for (int x = xi; x > Math.Max(-1, xi - 700); x--) if (EqLum(f, x, yr) >= EqBorderLum) { xf = x; break; } }
        else { for (int x = xi; x < Math.Min(f.W, xi + 700); x++) if (EqLum(f, x, yr) >= EqBorderLum) { xf = x; break; } }
        if (xf < 0) return null;
        return new int[] { Math.Min(xf, xb), ti, Math.Max(xf, xb), bi };
    }

    // Red text in the item's own tooltip, next to the compared tooltip whose header line is given.
    static int EqItemRed(Frame f, int lx0, int ly0, int lx1, int ly1)
    {
        int last = lx0;
        for (int x = lx0 + 1; x <= lx1 && x - last - 1 <= EqHdrGapMax; x++)
        {
            bool yel = false;
            for (int y = ly0; y <= ly1 && !yel; y++) if (EqYellow(f.Px[y * f.W + x])) yel = true;
            if (yel) last = x;
        }
        lx1 = last;
        int gy = ly1 + 2;
        if (gy >= f.H) return 0;
        int L = -1, R = -1, T = -1;
        for (int x = lx0 - 1; x > Math.Max(-1, lx0 - 41); x--) if (EqLum(f, x, gy) >= EqBorderLum) { L = x; break; }
        for (int x = lx1 + 1; x < Math.Min(f.W, lx1 + 401); x++) if (EqLum(f, x, gy) >= EqBorderLum) { R = x; break; }
        if (L >= 0 && L + 5 < f.W)
            for (int y = ly0; y > Math.Max(-1, ly0 - 701); y--) if (EqLum(f, L + 5, y) >= EqBorderLum) { T = y; break; }
        int red = 0;
        for (int side = -1; side <= 1; side += 2)
        {
            int[] b = EqOtherBox(f, L, R, T, side);
            if (b != null) red += EqRedText(f, b[0] + 1, b[2], b[1] + 1, b[3]);
        }
        return red;
    }

    // Comparison blocks inside rc (frame pixels). Pictures that are not 2370x1333 give none.
    static List<EqBlock> EqFindBlocks(Frame f, Rectangle rc)
    {
        List<EqBlock> res = new List<EqBlock>();
        if (f.W != RefW || f.H != RefH) return res;
        rc.Intersect(new Rectangle(0, 0, f.W, f.H));
        foreach (int[] l in EqYellowLines(f, rc))
        {
            int h = l[3] - l[1] + 1, w = l[2] - l[0] + 1;
            if (h < EqLineHMin || h > EqLineHMax || w < EqLineWMin || l[4] < EqLineNMin) continue;
            List<int> st = EqStatLines(f, l[0], l[3]);
            if (st.Count == 0) continue;
            EqBlock b = new EqBlock();
            b.X0 = l[0]; b.Y0 = l[1]; b.X1 = l[2]; b.Y1 = l[3];
            foreach (int s in st) { if (s > 0) b.Plus++; else b.Minus++; }
            b.ItemRed = EqItemRed(f, l[0], l[1], l[2], l[3]);
            res.Add(b);
        }
        return res;
    }

    static double EqSlotFx(int col) { return (BagX0 + col * BagPitch) / RefW; }
    static double EqSlotFy(int row) { return (BagY0 + row * BagPitch) / RefH; }

    static double[] EqSlotSig(Frame f, int row, int col)
    {
        int cx = (int)(BagX0 + col * BagPitch), cy = (int)(BagY0 + row * BagPitch);
        double[] s = new double[48];
        for (int gy = 0; gy < 4; gy++)
            for (int gx = 0; gx < 4; gx++)
            {
                long r = 0, g = 0, b = 0; int n = 0;
                for (int y = cy - 18 + gy * 6; y < cy - 12 + gy * 6; y++)
                    for (int x = cx - 18 + gx * 6; x < cx - 12 + gx * 6; x++)
                    {
                        int xx = f.SX(x), yy = f.SY(y);
                        r += f.R(xx, yy); g += f.G(xx, yy); b += f.B(xx, yy); n++;
                    }
                int i = (gy * 4 + gx) * 3;
                s[i] = (double)r / n; s[i + 1] = (double)g / n; s[i + 2] = (double)b / n;
            }
        return s;
    }

    static double EqSigDist(double[] a, double[] b)
    {
        if (a == null || b == null || a.Length != b.Length || a.Length == 0) return 999;
        double d = 0;
        for (int i = 0; i < a.Length; i++) d += Math.Abs(a[i] - b[i]);
        return d / a.Length;
    }

    // ' ' no slot here, 'q' quiver slot, '.' empty, '#' item. The empty test is the one of BagInfo. The top
    // row of a 4- or 5-row window starts with positions that are not slots (read from the picture); which
    // slots are the quiver is only known for the 3-row layout (QuiverSlot).
    static char EqSlotKind(Frame f, int row, int col)
    {
        if (!SlotExists(row, col)) return ' ';
        if (row == 0 && SlotSpread(f, row, col) <= EqNoSlotSpread) return ' ';
        if (QuiverSlot(row, col)) return 'q';
        return EqEmptyColour(f, row, col) ? '.' : '#';
    }

    static bool EqEmptyColour(Frame f, int row, int col)
    {
        int[] v = SlotColour(f, row, col);
        return Math.Abs(v[0] - 0x30) <= 14 && Math.Abs(v[1] - 0x2D) <= 14 && Math.Abs(v[2] - 0x2A) <= 14 && Math.Abs(v[0] - v[2]) <= 12;
    }

    static EqBag EqScan(Frame f)
    {
        EqBag b = new EqBag();
        b.Rows = BagRows; b.Kind = new char[BagRows, BagCols]; b.Sig = new double[BagRows, BagCols][];
        for (int r = 0; r < BagRows; r++)
            for (int c = 0; c < BagCols; c++) { b.Kind[r, c] = EqSlotKind(f, r, c); b.Sig[r, c] = EqSlotSig(f, r, c); }
        return b;
    }

    static bool EqSameBag(EqBag a, EqBag b)
    {
        if (a == null || b == null || a.Rows != b.Rows) return false;
        for (int r = 0; r < a.Rows; r++)
            for (int c = 0; c < BagCols; c++)
                if (a.Kind[r, c] != b.Kind[r, c] || EqSigDist(a.Sig[r, c], b.Sig[r, c]) > EqSigDiff) return false;
        return true;
    }

    // The pointer rests on the bag's title bar (no tooltip there): the row of the red close button.
    static void EqPark(bool bagKnown)
    {
        if (bagKnown) MouseMsg(0x0200, 0.881, (BagY0 - 104) / RefH, 0);
        else MouseMsg(0x0200, 0.881, 0.725, 0);
    }

    // Open the bag if needed and read it until two readings in a row agree (the window fades in).
    static EqBag EqReadBag(out bool wasOpen)
    {
        wasOpen = BagOpen(Grab());
        if (!wasOpen) { Tap("B"); Thread.Sleep(450); }
        EqBag last = null;
        for (int attempt = 0; attempt < 8; attempt++)
        {
            EqPark(last != null || wasOpen);
            Thread.Sleep(250);
            Frame f = Grab();
            if (!BagOpen(f)) continue;
            EqBag b = EqScan(f);
            if (EqSameBag(last, b)) return b;
            last = b;
            if (Offline) return b;      // a saved picture does not change
        }
        if (!wasOpen && BagOpen(Grab())) EqCloseBag();
        return null;
    }

    static void EqCloseBag()
    {
        Tap("B"); Thread.Sleep(900);
        if (BagOpen(Grab())) { Thread.Sleep(600); if (BagOpen(Grab())) { Tap("B"); Thread.Sleep(900); } }
    }

    static string EqSnapPath() { return Offline ? PathOf("bag_snap.txt") : Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "bag_snap.txt"); }

    static void EqWriteSnap(EqBag b)
    {
        StringBuilder sb = new StringBuilder();
        long now = (long)(DateTime.UtcNow - new DateTime(1970, 1, 1)).TotalSeconds;
        sb.Append("bagsnap rows=" + b.Rows + " time=" + now + "\n");
        for (int r = 0; r < b.Rows; r++)
            for (int c = 0; c < BagCols; c++)
            {
                char k = b.Kind[r, c] == ' ' ? 'x' : b.Kind[r, c];
                sb.Append(r).Append(' ').Append(c).Append(' ').Append(k);
                foreach (double v in b.Sig[r, c]) sb.Append(' ').Append(((int)Math.Round(v)).ToString(Inv));
                sb.Append('\n');
            }
        File.WriteAllText(EqSnapPath(), sb.ToString());
        Console.WriteLine("  bag snapshot written: " + EqSnapPath());
    }

    static EqBag EqReadSnap()
    {
        string p = EqSnapPath();
        if (!File.Exists(p)) return null;
        string[] ls = File.ReadAllText(p).Replace("\r", "").Split('\n');
        if (ls.Length < 1 || !ls[0].StartsWith("bagsnap rows=")) return null;
        EqBag b = new EqBag();
        b.Rows = int.Parse(ls[0].Substring(13).Split(' ')[0], Inv);
        b.Kind = new char[b.Rows, BagCols]; b.Sig = new double[b.Rows, BagCols][];
        for (int i = 1; i < ls.Length; i++)
        {
            string[] t = ls[i].Trim().Split(' ');
            if (t.Length != 51) continue;
            int r = int.Parse(t[0], Inv), c = int.Parse(t[1], Inv);
            if (r < 0 || r >= b.Rows || c < 0 || c >= BagCols) continue;
            b.Kind[r, c] = t[2][0] == 'x' ? ' ' : t[2][0];
            double[] s = new double[48];
            for (int k = 0; k < 48; k++) s[k] = double.Parse(t[3 + k], Inv);
            b.Sig[r, c] = s;
        }
        return b;
    }

    static Bitmap EqFrameBitmap(Frame f)
    {
        Bitmap o = new Bitmap(f.W, f.H, PixelFormat.Format32bppArgb);
        BitmapData od = o.LockBits(new Rectangle(0, 0, f.W, f.H), ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb);
        try { Marshal.Copy(f.Px, 0, od.Scan0, f.Px.Length); } finally { o.UnlockBits(od); }
        return o;
    }

    // baglook / bagsnap: print the slot grid, save bag.png (x2), close the bag if it was closed before.
    static void BagLook(bool snap)
    {
        string name = snap ? "bagsnap" : "baglook";
        bool wasOpen;
        EqBag b = EqReadBag(out wasOpen);
        if (b == null) { Console.WriteLine(name + " result=nobag"); return; }
        int items = 0, empty = 0;
        for (int r = 0; r < b.Rows; r++)
            for (int c = 0; c < BagCols; c++) { if (b.Kind[r, c] == '#') items++; else if (b.Kind[r, c] == '.') empty++; }
        Console.WriteLine(name + " rows=" + b.Rows + " items=" + items + " empty=" + empty + " open_before=" + wasOpen);
        for (int r = 0; r < b.Rows; r++)
        {
            StringBuilder sb = new StringBuilder("  row " + r + ": ");
            for (int c = 0; c < BagCols; c++) sb.Append(b.Kind[r, c]);
            Console.WriteLine(sb.ToString());
        }
        using (Bitmap full = GrabBitmap())
        {
            int y0 = (int)(BagY0 - 135), y1 = (int)(BagBottomY + 70), x0 = 1815;
            Rectangle rc = new Rectangle(x0 * full.Width / RefW, y0 * full.Height / RefH, (RefW - x0) * full.Width / RefW, (y1 - y0) * full.Height / RefH);
            SaveRegion(full, rc, "bag.png", rc.Width * 2, rc.Height * 2, true);
        }
        Console.WriteLine("  saved bag.png");
        if (snap) EqWriteSnap(b);
        if (!wasOpen) EqCloseBag();
    }

    static bool EqInCombat()
    {
        for (int i = 0; i < 3; i++) { if (InCombat(Grab())) return true; if (i < 2) Thread.Sleep(150); }
        return false;
    }

    // After a click whose slot icon did not change: park the pointer, hover the slot again and read the
    // comparison in reg (frame pixels). Returns null while it still shows a pure upgrade (plus >= 1, no red
    // line) or more than one block (unclear: treated as not swapped), else what it shows now: "none",
    // "worse" or "mixed". Saves the region as equip_<r>_<c>_recheck.png.
    static string EqRecheck(int r, int c, Rectangle reg)
    {
        double fx = EqSlotFx(c), fy = EqSlotFy(r);
        EqPark(true); Thread.Sleep(250);
        MouseMsg(0x0200, fx, fy, 0); Thread.Sleep(450);
        Frame f = Grab();
        Rectangle rg = reg;
        rg.Intersect(new Rectangle(0, 0, f.W, f.H));
        List<EqBlock> bl = EqFindBlocks(f, rg);
        if (rg.Width > 0 && rg.Height > 0)
            using (Bitmap full = EqFrameBitmap(f)) SaveRegion(full, rg, "equip_" + r + "_" + c + "_recheck.png", rg.Width, rg.Height, true);
        string desc = bl.Count == 0 ? "none" : bl.Count > 1 ? "ambiguous" : "shown plus=" + bl[0].Plus + " minus=" + bl[0].Minus;
        Console.WriteLine("  equip " + r + "," + c + ": icon unchanged, hovered again: compare=" + desc);
        if (bl.Count == 0) return "none";
        if (bl.Count > 1) return null;
        EqBlock b = bl[0];
        if (b.Minus > 0) return b.Plus == 0 ? "worse" : "mixed";
        if (b.Plus >= 1) return null;
        return "none";
    }

    // equip:<row>,<col>|new|all[:dry|force]  (see the block comment above). Never presses ESC, never clicks a
    // confirmation box, refuses with an NPC or merchant window open (a right-click there would sell the item).
    // Returns: done | window | incombat | nosnapshot | nobag | nochange | offline
    static string Equip(string target, string mode)
    {
        Stopwatch sw = Stopwatch.StartNew();
        bool dry = mode == "dry", force = mode == "force";
        if (mode != "" && !dry && !force) throw new Exception("equip: mode must be dry or force");
        int tr = -1, tc = -1;
        if (target != "new" && target != "all")
        {
            string[] rc = target.Split(',');
            if (rc.Length != 2 || !int.TryParse(rc[0], out tr) || !int.TryParse(rc[1], out tc)) throw new Exception("equip: target must be <row>,<col>, new or all");
        }
        else if (force) throw new Exception("equip: force only with a single <row>,<col>");
        if (Offline)
        {
            Frame of = Grab();
            List<EqBlock> ob = EqFindBlocks(of, new Rectangle(0, 0, of.W, of.H));
            EqBlock o1 = ob.Count > 0 ? ob[0] : null;
            Console.WriteLine("equip offline: compare=" + (ob.Count == 0 ? "none" : ob.Count > 1 ? "ambiguous" : "shown") +
                              " plus=" + (o1 == null ? 0 : o1.Plus) + " minus=" + (o1 == null ? 0 : o1.Minus) +
                              " at x=" + (o1 == null ? -1 : o1.X0) + " y=" + (o1 == null ? -1 : o1.Y0) +
                              " item_red=" + (o1 == null ? 0 : o1.ItemRed) + (o1 != null && o1.ItemRed >= EqUnusableRed ? " (unusable)" : "") +
                              (of.W != RefW || of.H != RefH ? " (picture is not " + RefW + "x" + RefH + ", not read)" : ""));
            for (int i = 1; i < ob.Count; i++)
                Console.WriteLine("  block " + i + ": plus=" + ob[i].Plus + " minus=" + ob[i].Minus + " at x=" + ob[i].X0 + " y=" + ob[i].Y0);
            return "offline";
        }
        int examined = 0, equipped = 0, kept = 0;
        string result = "done";
        Frame f0 = Grab();
        if (CloseButtonShown(f0)) result = "window";
        else if (EqInCombat()) result = "incombat";
        EqBag snap = null;
        if (result == "done" && target == "new")
        {
            snap = EqReadSnap();
            if (snap == null) result = "nosnapshot";
        }
        bool wasOpen = true, opened = false;
        EqBag bag = null;
        if (result == "done")
        {
            bag = EqReadBag(out wasOpen);
            opened = !wasOpen;
            if (bag == null) { result = "nobag"; opened = false; }
        }
        List<int[]> slots = new List<int[]>();
        if (result == "done")
        {
            if (target == "new" && snap.Rows != bag.Rows)
            {
                Console.WriteLine("  equip: the snapshot has " + snap.Rows + " rows, the bag now " + bag.Rows + " (bags changed: run bagsnap again)");
                result = "nosnapshot";
            }
            else if (tr >= 0)
            {
                if (tr >= bag.Rows || tc < 0 || tc >= BagCols || bag.Kind[tr, tc] == ' ') Console.WriteLine("  equip " + tr + "," + tc + ": no slot there -> kept");
                else if (bag.Kind[tr, tc] == '.' || (bag.Kind[tr, tc] == 'q' && EqEmptyColour(Grab(), tr, tc))) Console.WriteLine("  equip " + tr + "," + tc + ": empty -> kept");
                else slots.Add(new int[] { tr, tc });
            }
            else
                for (int r = 0; r < bag.Rows; r++)
                    for (int c = 0; c < BagCols; c++)
                    {
                        if (bag.Kind[r, c] != '#') continue;
                        if (target == "new" && snap.Kind[r, c] == '#' && EqSigDist(snap.Sig[r, c], bag.Sig[r, c]) <= EqSigDiff) continue;
                        slots.Add(new int[] { r, c });
                    }
            if (target != "all" && tr < 0 && result == "done") Console.WriteLine("  equip: " + slots.Count + " new item(s) since the snapshot");
        }
        bool single = tr >= 0;
        foreach (int[] sl in slots)
        {
            int r = sl[0], c = sl[1];
            double fx = EqSlotFx(c), fy = EqSlotFy(r);
            EqPark(true); Thread.Sleep(150);
            MouseMsg(0x0200, fx, fy, 0); Thread.Sleep(450);
            // Reference signature with the pointer resting on the slot (its highlight frame included). A glow
            // that fades while hovered changes the slot: wait until two pictures in a row agree.
            Frame f = Grab();
            double[] sig = EqSlotSig(f, r, c);
            double noise = 0;
            for (int k = 0; k < 4; k++)
            {
                Thread.Sleep(200);
                Frame f2 = Grab(); double[] s2 = EqSlotSig(f2, r, c);
                noise = EqSigDist(sig, s2);
                f = f2; sig = s2;
                if (noise <= EqSigDiff) break;
            }
            examined++;
            int cx = (int)(BagX0 + c * BagPitch) * f.W / RefW, cy = (int)(BagY0 + r * BagPitch) * f.H / RefH;
            Rectangle reg = new Rectangle(cx - EqRegLeft * f.W / RefW, 0, (EqRegLeft + EqRegRight) * f.W / RefW, cy + EqRegBelow * f.H / RefH);
            reg.Intersect(new Rectangle(0, 0, f.W, f.H));
            List<EqBlock> bl = EqFindBlocks(f, reg);
            EqBlock b1 = bl.Count > 0 ? bl[0] : null;
            string cmp = bl.Count == 0 ? "none" : bl.Count > 1 ? "ambiguous" : "shown";
            string decision;
            if (force) decision = "wear";
            else if (bl.Count == 0) decision = "nocompare";
            else if (bl.Count > 1) decision = "ambiguous";
            else if (b1.Minus > 0) decision = b1.Plus == 0 ? "worse" : "mixed";
            else if (b1.ItemRed >= EqUnusableRed) decision = "unusable";
            else if (b1.Plus >= 1) decision = "wear";
            else decision = "nocompare";
            if (bl.Count > 0 || single)
                using (Bitmap full = EqFrameBitmap(f)) SaveRegion(full, reg, "equip_" + r + "_" + c + ".png", reg.Width, reg.Height, true);
            string head = "  equip " + r + "," + c + ": compare=" + cmp + " plus=" + (b1 == null ? 0 : b1.Plus) + " minus=" + (b1 == null ? 0 : b1.Minus) +
                          (b1 != null && b1.ItemRed > 0 ? " item_red=" + b1.ItemRed : "") + (force ? " (force)" : "");
            if (decision != "wear")
            {
                kept++;
                if (bl.Count > 0 || single) Console.WriteLine(head + " -> kept (" + decision + ")");
                continue;
            }
            if (dry)
            {
                kept++;
                Console.WriteLine(head + " -> would wear (dry, not clicked)");
                continue;
            }
            // Last look before the click: a window that opened meanwhile, or a fight, stops everything.
            if (CloseButtonShown(f)) { kept++; Console.WriteLine(head + " -> kept (a window opened)"); result = "window"; break; }
            if (InCombat(f)) { kept++; Console.WriteLine(head + " -> kept (in combat)"); result = "incombat"; break; }
            Click(fx, fy, true);
            double thr = Math.Max(EqSigDiff, 3 * noise);
            bool changed = false;
            Stopwatch ws = Stopwatch.StartNew();
            while (ws.ElapsedMilliseconds < 2000)
            {
                Thread.Sleep(200);
                if (EqSigDist(sig, EqSlotSig(Grab(), r, c)) > thr) { changed = true; break; }
            }
            if (changed) { equipped++; Console.WriteLine(head + " -> equipped"); continue; }
            // The icon may look the same after a swap (see EqSigDiff). When the comparison before the click
            // was a pure upgrade, hover the slot again: no longer a pure upgrade = the item was swapped.
            // (force without such a comparison: nothing to go by, "nochange" as before.)
            bool pureBefore = bl.Count == 1 && b1.Minus == 0 && b1.Plus >= 1;
            if (pureBefore)
            {
                string now = EqRecheck(r, c, reg);
                if (now != null) { equipped++; Console.WriteLine(head + " -> equipped (icon looks the same; comparison now " + now + ")"); continue; }
            }
            kept++;
            Console.WriteLine(head + " -> nochange");
            EqPark(true); Thread.Sleep(300);
            Frame nf = Grab();
            using (Bitmap full = EqFrameBitmap(nf)) full.Save(PathOf("equip_" + r + "_" + c + "_nochange.png"), ImageFormat.Png);
            Console.WriteLine("  equip: saved equip_" + r + "_" + c + "_nochange.png (a confirmation box may be open: it is left alone)");
            if (ErrorTextShown(nf)) Console.WriteLine("  equip: red error text: " + string.Join("+", ErrorNames(nf).ToArray()));
            result = "nochange";
            break;
        }
        if (examined > 0) { EqPark(true); Thread.Sleep(200); }
        // After new / all the snapshot is rewritten, so the worn items now in the bag do not count as new.
        // Not after a stop (nochange, window, incombat): then nothing more is done.
        if (equipped > 0 && (target == "new" || target == "all") && result == "done")
        {
            bool wo;
            EqBag nb = EqReadBag(out wo);
            if (nb != null) EqWriteSnap(nb); else Console.WriteLine("  equip: bag not readable, snapshot not rewritten");
        }
        if (opened && result != "nochange") EqCloseBag();
        Console.WriteLine("equip result=" + result + " examined=" + examined + " equipped=" + equipped + " kept=" + kept + " ms=" + sw.ElapsedMilliseconds);
        return result;
    }

    // ---------------------------------------------------------------- Selling at the vendor
    // Walkable route from the hunting area to the vendor (found by trial on 2026-11-12), and the spot in
    // front of the vendor that the account owner recorded.
    static double[][] VendorRoute = new double[][] {
        // 2026-11-12: the old leg (42.4,24.8) -> (42.8,24.3) cut across the grocer's crates in front of the
        // wagon at (42.7, 24.6) and got stuck there about every third trip. The road itself runs just east
        // of the crates, so the route now follows it north.
        new double[] { 43.7, 26.0, 0.25 }, new double[] { 42.8, 25.2, 0.2 }, new double[] { 42.85, 24.7, 0.12 },
        new double[] { 42.85, 24.35, 0.12 }, new double[] { 43.15, 24.05, 0.16 }, new double[] { 43.5, 23.75, 0.16 } };
    static readonly double[] VendorSpot = new double[] { 43.5, 23.6 };

    // The red close button with a yellow X at the top right of an NPC window (merchant, quest, gossip).
    static bool CloseButtonShown(Frame f)
    {
        bool red = false, yellow = false;
        int y = f.SY(157);
        for (int x = 409; x <= 417; x++) { int xx = f.SX(x); if (f.R(xx, y) >= 80 && f.G(xx, y) <= 30 && f.B(xx, y) <= 30) red = true; }
        for (int x = 418; x <= 425; x++) { int xx = f.SX(x); if (f.R(xx, y) >= 200 && f.G(xx, y) >= 150 && f.B(xx, y) <= 60) yellow = true; }
        return red && yellow;
    }

    // A merchant window also has the selected "merchant" tab below it (a flat brown strip).
    static bool MerchantOpen(Frame f)
    {
        if (!CloseButtonShown(f)) return false;
        int n = 0, y = f.SY(717);
        for (int x = 66; x <= 114; x += 12)
        {
            int xx = f.SX(x);
            if (Math.Abs(f.R(xx, y) - 0x3C) <= 16 && Math.Abs(f.G(xx, y) - 0x2A) <= 16 && Math.Abs(f.B(xx, y) - 0x18) <= 16) n++;
        }
        return n >= 4;
    }

    // Standing at a vendor: open a merchant window with the interact key and close it again. The game sells
    // grey items by itself when the window opens. The key only reaches what is in front, so turn round in
    // steps. Any other window that opens (quest, gossip) is closed untouched. Never presses ESC.
    // Returns: sold | novendor
    static bool LastRepairOk = true;
    static string SellJunk(string key)
    {
        for (int i = 0; i < 19; i++)
        {
            Tap(key);
            bool open = false, merchant = false;
            Stopwatch w = Stopwatch.StartNew();
            while (w.ElapsedMilliseconds < 800)
            {
                Thread.Sleep(120);
                if (CloseButtonShown(Grab())) { open = true; Thread.Sleep(350); merchant = MerchantOpen(Grab()); break; }
            }
            if (open)
            {
                if (merchant) WaitBagSettled(20000);    // let the automatic sale finish: several seconds for a full bag
                // Repair everything while the window is open, when the figure under the minimap shows damaged
                // or broken gear. (The account owner said on 2026-11-12, asked about a 63 copper repair:
                // repair, and from now on repair without asking.) The button is the anvil at the bottom left
                // of the merchant window; it is only there on vendors that repair.
                if (merchant)
                {
                    int g0 = GearState(Grab());
                    if (g0 >= 1)
                    {
                        Click(0.0609, 0.477, false); Thread.Sleep(900);
                        int g1 = GearState(Grab());
                        Console.WriteLine("  repair: gear was " + (g0 == 2 ? "BROKEN" : "damaged") + ", after the Repair All button: " + (g1 == 0 ? "ok" : g1 == 2 ? "STILL BROKEN" : "still damaged"));
                        LastRepairOk = g1 == 0;
                    }
                }
                for (int k = 0; k < 3 && CloseButtonShown(Grab()); k++) { Click(0.178, 0.118, false); Thread.Sleep(500); }
                MouseMsg(0x0200, 0.5, 0.3, 0);
                if (merchant) return "sold";
            }
            if (i == 0) Shot("sell_first_try.jpg", 0, 0, 1, 1, MaxW);
            Hold("RIGHT", 111);     // about 20 degrees
        }
        Shot("sell_novendor.jpg", 0, 0, 1, 1, MaxW);
        return "novendor";
    }

    // The way back from the vendor. It first gets onto the track that worked on the way out (the grocery
    // wagon stands just north-west of that track and blocked a more direct line), then follows it.
    static double[][] VendorRouteBack = new double[][] {
        new double[] { 43.15, 24.05, 0.16 }, new double[] { 42.85, 24.35, 0.12 }, new double[] { 42.85, 24.7, 0.12 },
        new double[] { 42.8, 25.2, 0.2 }, new double[] { 43.7, 26.0, 0.25 } };

    // One leg of a route, with one more try after backing off if the first try does not arrive.
    static bool GoLeg(double x, double y, double tol) { return GoLegEx(x, y, tol, 45000, 1); }

    // GoLeg with a time limit per GoTo try and a number of back-off retries. maxBacks = 0 gives up at the
    // first failed GoTo without the back-off key press: WalkTo then plans around the leg instead of
    // spending another long try on it (on 2026-11-12 a stuck leg at the foot of a rock cost 2 x 45 s and
    // the detours led into a dead end).
    static bool GoLegEx(double x, double y, double tol, int maxMs, int maxBacks)
    {
        int backs = 0;
        for (int attempt = 0; attempt < 8; attempt++)
        {
            // During a hunt the walk stops the moment the character is hit, the attacker is killed, and
            // the walk goes on. (On 2026-11-12 a bear followed the character from the field to the vendor,
            // hitting it all the way, and killed it in front of the vendor's tent.)
            GoToStopWhenHit = FightKey != null;
            string r;
            try { r = GoTo(x, y, tol, maxMs); } finally { GoToStopWhenHit = false; }
            if (r == "arrived") return true;
            if (r == "attacked")
            {
                Console.WriteLine("  attacked on the way: fighting back");
                if (!FightBack(FightKey)) return false;
                continue;
            }
            if (++backs > maxBacks) return false;
            Hold("S", 700);
        }
        return false;
    }

    // Walk from the hunting area to the vendor, sell, walk back.
    // Returns: sold | novendor | route_failed_out | sold+route_failed_back | novendor+route_failed_back
    static string SellTrip(string key)
    {
        // Start from the route point nearest to where the character stands (a trip that was interrupted in
        // the village must not walk back to the grove first).
        int first = 0; double px, py;
        if (ReadPos(out px, out py))
        {
            double bestD = 1e9;
            for (int i = 0; i < VendorRoute.Length; i++)
            {
                double dx = (VendorRoute[i][0] - px) * MapAspect, dy = VendorRoute[i][1] - py, d = dx * dx + dy * dy;
                if (d < bestD) { bestD = d; first = i; }
            }
        }
        for (int i = first; i < VendorRoute.Length; i++)
            if (!GoLeg(VendorRoute[i][0], VendorRoute[i][1], VendorRoute[i][2])) return "route_failed_out";
        GoTo(VendorSpot[0], VendorSpot[1], 0.05, 6000);     // right up to the vendor; ending "stuck" against the tent is fine
        string r = SellJunk(key);
        Console.WriteLine("  sell: " + r);
        for (int i = 0; i < VendorRouteBack.Length; i++)
            if (!GoLeg(VendorRouteBack[i][0], VendorRouteBack[i][1], VendorRouteBack[i][2])) return r + "+route_failed_back";
        return r;
    }

    // Only the way back, for when a trip was interrupted in the village.
    static string WalkBack()
    {
        // Start from the route point nearest to the character, not from the vendor's end of the route.
        int first = 0; double px, py;
        if (ReadPos(out px, out py))
        {
            double bestD = 1e9;
            for (int i = 0; i < VendorRouteBack.Length; i++)
            {
                double d = MapDist(px, py, VendorRouteBack[i][0], VendorRouteBack[i][1]);
                if (d < bestD) { bestD = d; first = i; }
            }
        }
        for (int i = first; i < VendorRouteBack.Length; i++)
            if (!GoLeg(VendorRouteBack[i][0], VendorRouteBack[i][1], VendorRouteBack[i][2])) return "route_failed_back";
        return "back";
    }

    // Out of combat and hurt: eat, then wait for health to come back. True if it is safe to fight again.
    static bool EatToRecover()
    {
        // Health does not come back in combat (and eating is not possible): leave it to the fight.
        Frame f0 = Grab();
        if (InCombat(f0)) { Console.WriteLine("  eat: in combat, not eating"); return false; }
        St s = Read(f0);
        if (s.Target || s.Php == 0) return false;
        int start = s.Php, best = s.Php;
        Tap(KeyFood);
        Stopwatch w = Stopwatch.StartNew();
        while (w.ElapsedMilliseconds < 24000)
        {
            Thread.Sleep(500);
            Frame f = Grab();
            if (InCombat(f)) break;                                         // something has started a fight
            s = Read(f);
            if (s.Php >= 95) break;
            if (s.Php < best - 3) break;                                    // losing health: something is attacking
            if (s.Php > best) best = s.Php;
            if (w.ElapsedMilliseconds > 5000 && best <= start) break;       // the food did nothing
        }
        s = Read(Grab());
        RestMsTotal += w.ElapsedMilliseconds;
        Console.WriteLine("  ate food: health " + start + " -> " + s.Php + " in " + w.ElapsedMilliseconds + " ms");
        return s.Php >= HuntMinHpPct;
    }

    // No food, or it did nothing: stand still and let health come back by itself (it does, quickly, out of
    // combat). Stops at once when health drops (something is attacking) or an enemy is selected.
    static bool Rest(int untilPct, int maxMs)
    {
        // Health does not come back in combat: leave it to the fight.
        Frame f0 = Grab();
        if (InCombat(f0)) { Console.WriteLine("  rest: in combat, not resting"); return false; }
        St s = Read(f0);
        int start = s.Php, best = s.Php;
        Stopwatch w = Stopwatch.StartNew();
        while (w.ElapsedMilliseconds < maxMs)
        {
            Thread.Sleep(500);
            Frame f = Grab();
            if (InCombat(f)) break;                                         // something has started a fight
            s = Read(f);
            if (s.Php == 0 || s.Php >= untilPct) break;
            if (s.Php < best - 3) break;
            if (s.Php > best) best = s.Php;
            if (w.ElapsedMilliseconds > 12000 && best <= start) break;      // not recovering at all
        }
        RestMsTotal += w.ElapsedMilliseconds;
        Console.WriteLine("  rested: health " + start + " -> " + s.Php + " in " + w.ElapsedMilliseconds + " ms");
        return s.Php >= HuntMinHpPct;
    }

    // A screenshot for later review when something went wrong (a few per batch at most).
    static void Diag(string tag, ref int diags)
    {
        if (diags >= 6) return;
        diags++;
        Shot("diag_" + diags + "_" + tag + ".jpg", 0, 0, 1, 1, MaxW);
        Console.WriteLine("  saved diag_" + diags + "_" + tag + ".jpg");
    }

    // ---- Putting the interact key back (Options > Controls)
    // After a new login the game forgets "enable interact key" and the key's binding (seen 2026-11-12), and
    // then nothing can be looted. The account owner said: set the interact key yourself and make it part of
    // the pre-run check. The way through the windows, all by background clicks, each step checked on the
    // picture before the next one:
    //   ESC (only with nothing selected: it then opens the game menu) -> "Options" -> category "Controls"
    //   -> tick the box in the row "enable interact key" -> click the first binding button of "interact
    //   with target" and press the key -> "Close" -> "Return to game" if the menu is still there.
    // The row and the button showing "F" are recognised by small saved pictures (templates\opt_*.png), so
    // a differently laid out options window makes the routine give up instead of clicking blindly.
    static int RegionDiff(Frame f, string tplName, int x0, int y0)
    {
        string p = Path.Combine(TplDir(), tplName);
        if (!File.Exists(p) || f.W != RefW || f.H != RefH) return 255;
        using (Bitmap b = new Bitmap(p))
        {
            long sum = 0; int cnt = 0;
            for (int y = 0; y < b.Height; y++)
                for (int x = 0; x < b.Width; x++)
                {
                    Color c = b.GetPixel(x, y); int a = f.At(x0 + x, y0 + y);
                    sum += Math.Abs(((a >> 16) & 255) - c.R) + Math.Abs(((a >> 8) & 255) - c.G) + Math.Abs((a & 255) - c.B);
                    cnt += 3;
                }
            return (int)(sum / cnt);
        }
    }

    static bool GameMenuShown(Frame f) { return RedShare(f, 1075, 1295, 446, 466) >= 0.5 && RedShare(f, 1075, 1295, 880, 900) >= 0.5; }

    // Yellow pixels of a tick mark in a check box centred on (cx, cy): about 100 when ticked, none when not.
    static int TickYellow(Frame f, int cx, int cy)
    {
        if (f.W != RefW || f.H != RefH) return 0;
        int cnt = 0;
        for (int y = cy - 16; y < cy + 16; y++)
            for (int x = cx - 16; x < cx + 16; x++)
            {
                int c = f.At(x, y), r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                if (r >= 190 && g >= 150 && b <= 90) cnt++;
            }
        return cnt;
    }

    // Does the first binding button of "interact with target" show the key of the saved picture (F)?
    // Only the bright white pixels of the key name are compared: the button is see-through, and "not
    // set" is written in dim grey with no bright pixel at all (a whole-picture comparison called the two
    // "the same" on 2026-11-12, because most of the button is background either way).
    static bool BindShowsKey(Frame f)
    {
        string p = Path.Combine(TplDir(), "opt_bind_F.png");
        if (!File.Exists(p) || f.W != RefW || f.H != RefH) return false;
        using (Bitmap b = new Bitmap(p))
        {
            int both = 0, tpl = 0, live = 0;
            for (int y = 0; y < b.Height; y++)
                for (int x = 0; x < b.Width; x++)
                {
                    Color c = b.GetPixel(x, y);
                    bool t = Math.Min(c.R, Math.Min(c.G, c.B)) >= 200;
                    int a = f.At(1215 + x, 626 + y);
                    bool l = Math.Min((a >> 16) & 255, Math.Min((a >> 8) & 255, a & 255)) >= 200;
                    if (t) tpl++; if (l) live++; if (t && l) both++;
                }
            return tpl > 0 && live > 0 && 2.0 * both / (tpl + live) >= 0.75;
        }
    }

    // Safety gate: is the game showing the expected character and interface? The account owner plays on
    // the same client; on 2026-11-12 they logged in another character (other layout, chat box open for
    // typing) while a helper was still around, and any key sent then would have gone into their chat or
    // moved the wrong character. The player frame shows the character's name in yellow at a fixed place
    // (x 632..779, y 931..950 at the reference size); templates\player_name.png holds it for the expected
    // character. Compared by name ink only, like BindShowsKey: 0.98-0.99 on eight screenshots of the right
    // character (in and out of combat, two levels), near 0 for any other character.
    // The ink rule looks at the colour (yellow: red high, green a little lower, blue at most half of red)
    // rather than the brightness: the name seems to be drawn about 10% darker when the character is dead,
    // a ghost or at 1% health. With the first rule (r >= 200, g >= 160, b <= 90) simulated dimming took the
    // match from 0.99 to 0.90 at 10% darker, 0.63 at 20% and 0.00 at 30%, which would have stopped a fight
    // at the worst moment and ended a batch instead of starting the corpse run. With this rule it stays at
    // 0.83-0.99 down to 30% darker, and the options window dimming the interface still gives 0.16.
    // Hence the threshold of 0.70.
    static readonly Rectangle PlayerNameRect = new Rectangle(632, 931, 148, 20);
    static bool[] PlayerInk; static int PlayerInkW, PlayerInkH, PlayerInkN;     // the template's ink, loaded once
    static string PlayerTplPath() { return Path.Combine(TplDir(), "player_name.png"); }
    static bool NameInk(int r, int g, int b) { return r >= 130 && g >= 100 && b * 2 <= r && r >= g; }
    // Similarity 0..1; -1 when there is no template; 0 when the picture is not at the reference size.
    static double PlayerNameMatch(Frame f)
    {
        if (PlayerInk == null)
        {
            string p = PlayerTplPath();
            if (!File.Exists(p)) return -1;
            using (Bitmap b = new Bitmap(p))
            {
                bool[] ink = new bool[b.Width * b.Height]; int n = 0;
                for (int y = 0; y < b.Height; y++)
                    for (int x = 0; x < b.Width; x++)
                    {
                        Color c = b.GetPixel(x, y);
                        if (NameInk(c.R, c.G, c.B)) { ink[y * b.Width + x] = true; n++; }
                    }
                PlayerInkW = b.Width; PlayerInkH = b.Height; PlayerInkN = n; PlayerInk = ink;
            }
        }
        if (f.W != RefW || f.H != RefH) return 0;
        int both = 0, live = 0;
        int w = Math.Min(PlayerInkW, RefW - PlayerNameRect.X), h = Math.Min(PlayerInkH, RefH - PlayerNameRect.Y);
        for (int y = 0; y < h; y++)
            for (int x = 0; x < w; x++)
            {
                int a = f.At(PlayerNameRect.X + x, PlayerNameRect.Y + y);
                bool l = NameInk((a >> 16) & 255, (a >> 8) & 255, a & 255);
                if (l) { live++; if (PlayerInk[y * PlayerInkW + x]) both++; }
            }
        if (PlayerInkN + live == 0) return 0;
        return 2.0 * both / (PlayerInkN + live);
    }
    // Set by Main when the FIRST step is "anychar": then every character check of this process passes.
    static bool AnyChar = false;
    // True for the expected character, and also when there is no template (a fresh checkout is not locked out).
    static bool ExpectedCharacter(Frame f)
    {
        if (AnyChar) return true;
        double m = PlayerNameMatch(f);
        return m < 0 || m >= 0.7;
    }

    static Frame OptPark() { MouseMsg(0x0200, 0.1, 0.5, 0); Thread.Sleep(350); return Grab(); }    // pointer off the window: no tooltip over the rows

    static bool FixInteractKey(string key)
    {
        Frame f = Grab();
        if (Read(f).Target) { Console.WriteLine("  interact key fix: something is selected, the options are not opened"); return false; }
        if (!OptionsOpen(f))
        {
            if (!GameMenuShown(f)) { Tap("ESC"); Thread.Sleep(900); f = Grab(); }
            if (!GameMenuShown(f)) { Console.WriteLine("  interact key fix: the game menu did not open"); return false; }
            Click(0.5, 0.342, false); Thread.Sleep(1500); f = Grab();
            if (!OptionsOpen(f))
            {
                Console.WriteLine("  interact key fix: the options window did not open");
                if (GameMenuShown(f)) { Click(0.5, 0.668, false); Thread.Sleep(700); }
                return false;
            }
        }
        Click(0.2937, 0.2184, false); Thread.Sleep(600);       // category "Controls"
        f = OptPark();
        bool ok = false; string did = "";
        int ld = RegionDiff(f, "opt_interact_label.png", 940, 575);
        if (ld > 22) did = "the Controls page does not look as expected (row picture differs by " + ld + "), nothing changed";
        else
        {
            if (TickYellow(f, 1230, 595) < 30)
            {
                Click(0.5188, 0.4465, false); Thread.Sleep(500); f = OptPark();
                did += "ticked 'enable interact key'; ";
            }
            bool ticked = TickYellow(f, 1230, 595) >= 30;
            bool bound = BindShowsKey(f);
            if (ticked && !bound)
            {
                Click(0.552, 0.480, false); Thread.Sleep(500);
                Tap(key); Thread.Sleep(800);
                f = OptPark();
                bound = BindShowsKey(f);
                did += "bound 'interact with target' to " + key.ToUpperInvariant() + (bound ? "" : " (but the button does not show it)") + "; ";
            }
            ok = ticked && bound;
            if (did == "") did = "box ticked and key bound already; ";
        }
        for (int i = 0; i < 3 && OptionsOpen(Grab()); i++) { Click(0.7086, 0.7611, false); Thread.Sleep(900); }
        if (GameMenuShown(Grab())) { Click(0.5, 0.668, false); Thread.Sleep(800); }
        MouseMsg(0x0200, 0.5, 0.3, 0);
        Frame e = Grab();
        bool closed = !OptionsOpen(e) && !GameMenuShown(e);
        Console.WriteLine("  interact key fix: " + did + (ok ? "setting is in place" : "NOT fixed") + (closed ? "" : "; WARNING a window is still open"));
        return ok && closed;
    }

    // Checks made before every run; what the helper can put right itself, it does (the account owner said
    // on 2026-11-12: set the interact key and the camera the way that suits the helper, and make that
    // part of the checks before a run).
    //   window size, HUD visible, options panel closed, chat scrolled to its newest line, bag window closed,
    //   camera in saved view 4, interact key answering
    // Returns false when the run must not start. bagFull is set when the key test showed "inventory is full".
    static bool Preflight(string interactKey, out bool bagFull)
    {
        bagFull = false;
        Frame f = Grab();
        if (f.W != RefW || f.H != RefH) Console.WriteLine("  preflight: WARNING the game picture is " + f.W + "x" + f.H + ", the helper is calibrated for " + RefW + "x" + RefH);
        for (int i = 0; i < 90 && OptionsOpen(f); i++)
        {
            if (i == 0) Console.WriteLine("  preflight: options panel is open, waiting for it to be closed");
            Thread.Sleep(1000); f = Grab();
        }
        if (OptionsOpen(f)) { Console.WriteLine("preflight result=options_panel_open"); return false; }
        St s = Read(f);
        if (s.Php == 0) { Console.WriteLine("preflight result=hud_hidden_or_dead (login screen, loading screen, or the character is dead)"); return false; }
        if (!ActionBarReady(f))
        {
            if (!FixActionBarPage()) { Console.WriteLine("preflight result=action_bar_wrong_page (buttons 1 and 2 are empty: the bar is not on its first page)"); return false; }
        }
        bool fight = s.Target && s.Thp > 0 && !s.Friendly;
        int gear = GearCheck ? GearStateStable() : 0;     // step "gearcheck:0" skips the gear lines
        if (gear == 2) { Console.WriteLine("preflight result=gear_broken (a piece of equipment is shown in red under the minimap: repair it at a vendor first)"); return false; }
        if (gear == 1) Console.WriteLine("  preflight: some equipment is damaged (yellow on the figure under the minimap)");
        // PAGE UP scrolls the chat log back (it did so by accident during a camera test) and the loot check
        // reads the newest lines, so make sure the log is at its end.
        Tap("PGDN"); Thread.Sleep(60); Tap("PGDN"); Thread.Sleep(60); Tap("PGDN"); Thread.Sleep(60);
        if (BagOpen(Grab())) { Tap("B"); Thread.Sleep(900); Console.WriteLine("  preflight: closed the bag window"); }
        if (!fight) SetCamera();
        else Console.WriteLine("  preflight: an enemy is selected, camera left as it is");
        s = Read(Grab());
        if (!s.Target)
        {
            // The interact key's binding was lost once after a server restart: the key went back to "assist
            // target", which only answers "you have no target" in red, and nothing was looted. So only THAT
            // message means a broken key; other red text (a creature drifting through the message area was
            // once taken for one) is ignored.
            for (int i = 0; i < 12 && ErrorTextShown(Grab()); i++) Thread.Sleep(300);
            Tap(interactKey); Thread.Sleep(500);
            Frame tf = Grab();
            // A corpse may lie right here with the bag full: that red message is not a broken key.
            if (ErrorShown(tf, "bagfull")) bagFull = true;
            else if (ErrorTextShown(tf) && !ErrorShown(tf, "notarget"))
                Console.WriteLine("  preflight: red text after the interact key that is not 'you have no target' (" + string.Join(",", ErrorNames(tf).ToArray()) + "): ignored");
            else if (ErrorShown(tf, "notarget"))
            {
                Console.WriteLine("  preflight: red text after pressing the interact key with no target (" + string.Join(",", ErrorNames(tf).ToArray()) + "): setting it again in the options");
                bool fixedNow = FixInteractKey(interactKey);
                if (fixedNow)
                {
                    for (int i = 0; i < 12 && ErrorTextShown(Grab()); i++) Thread.Sleep(300);
                    Tap(interactKey); Thread.Sleep(500);
                    tf = Grab();
                    fixedNow = !ErrorShown(tf, "notarget");
                }
                if (!fixedNow)
                {
                    Console.WriteLine("preflight result=interact_key_not_working (check Options > Controls > Enable Interact Key and its binding)");
                    return false;
                }
            }
            Console.WriteLine("  preflight: interact key answers normally");
        }
        else Console.WriteLine("  preflight: something is selected, interact key not tested");
        return true;
    }

    // Kill and loot up to n mobs with no model in the loop.
    //   target with TAB -> only attack if the name strip matches a saved template -> Kill() -> Loot()
    // Stops with: done | timeout | no_arrows | lowhp | hud_hidden_or_dead | notargets | unknowntargets |
    //             killfailures | lootfailing | bagsfull | selltrip_* | cannot_return | notemplates
    // Without roam it stays put: when nothing is in Tab range after a full turn it stops with notargets.
    // With roam it walks a round of fixed points inside the allowed area to find enemies, walks back into
    // the area if a fight took it outside, and goes to sell when the bags are full.
    // Do not run it near NPCs, because the interact key also talks to them.
    static void Hunt(int n, string interactKey, int maxMs, bool roam)
    {
        List<Tpl> allNames = LoadNameTpls();
        List<Tpl> names = allNames;
        if (TargetFilter != null)
            names = names.FindAll(delegate(Tpl t) { foreach (string p in TargetFilter) if (t.Name.StartsWith(p, StringComparison.OrdinalIgnoreCase)) return true; return false; });
        int skipRun = 0;
        if (names.Count == 0) { Console.WriteLine("hunt result=notemplates (target an allowed mob and run savetpl:<name> first)"); return; }
        {
            List<string> nn = new List<string>(); foreach (Tpl t in names) nn.Add(t.Name);
            Console.WriteLine("  hunting: " + string.Join(",", nn.ToArray()) + "  area x " + BoxX0.ToString(Inv) + "-" + BoxX1.ToString(Inv) + " y " + BoxY0.ToString(Inv) + "-" + BoxY1.ToString(Inv) + "  min health " + HuntMinHpPct);
        }
        Vk(interactKey);    // fail early on an unsupported key
        Stopwatch sw = Stopwatch.StartNew();
        int kills = 0, looted = 0, turns = 0, skipped = 0, fails = 0, lootMisses = 0, deadWait = 0, meals = 0, roams = 0, redErrors = 0, sellTrips = 0, diags = 0;
        int lootAhead = 0, lootRun = 0, lootTurn = 0, lootMiss = 0, kfNoDamage = 0, kfRange = 0, kfBlocked = 0, kfLost = 0, kfOther = 0, roamTotal = 0;
        long killMs = 0, lootMs = 0;
        int free = -1, arrows = -1;
        bool bagDue = true, bagFull = false;
        int optWait = 0, lastAmmo = -1, lastFree = -1, zeroAmmo = 0, notMine = 0, rangeRun = 0, barFails = 0, ammoStart = -1, rangedOpen = 0, killsSincePost = 0, leftUnlooted = 0, postFails = 0, noshotCount = 0, fightNo = 0, clicks0 = PickClicks, looks0 = PickLooks, tab0 = TabPresses;
        long idleMark = 0, idleTotal = 0, fightTotal = 0, walk0 = WalkMsTotal, rest0 = RestMsTotal, pick0 = PickMsTotal;
        bool noLootLogged = false, lowHpLogged = false;
        long lowWaitMs = -1, lastNoshotMs = -1;
        bool noshotPostLogged = false;
        FightBackKills = 0; HuntNoLoot = false;
        string stop = "done";
        FightKey = interactKey;
        int prevHp = -1, noArrowReads = 0, deaths = 0, retreats = 0; long hpDropMs = -99999;
        bool interactChecked = false;
        {
            bool pfFull;
            if (!Preflight(interactKey, out pfFull)) { Console.WriteLine("hunt result=preflight_failed"); return; }
            if (pfFull) bagFull = true;
        }
        while (kills < n)
        {
            if (sw.ElapsedMilliseconds > maxMs) { stop = "timeout"; break; }
            // The last fight (and its loot) is over: idle time and the counters start from here.
            if (idleMark < 0)
            {
                idleMark = sw.ElapsedMilliseconds;
                clicks0 = PickClicks; looks0 = PickLooks; tab0 = TabPresses; walk0 = WalkMsTotal; rest0 = RestMsTotal; pick0 = PickMsTotal;
            }
            Frame f = Grab(); St s = Read(f);
            if (OptionsOpen(f))
            {
                if (optWait == 0) Console.WriteLine("  options panel is open: waiting, sending nothing");
                if (++optWait > 600) { stop = "options_panel_open"; break; }
                Thread.Sleep(1000); continue;
            }
            optWait = 0;
            // Not the expected character or interface (the account owner may have logged in another one):
            // send nothing; three looks in a row end the batch.
            if (!ExpectedCharacter(f))
            {
                if (++notMine >= 3) { stop = "not_expected_character"; break; }
                Thread.Sleep(700); continue;
            }
            notMine = 0;
            if (s.Php == 0)
            {
                Thread.Sleep(1200);
                Frame df = Grab();
                if (Read(df).Php == 0 && ReleaseDialogShown(df) && GhostRoute != null && deaths < 2)
                {
                    deaths++;
                    Console.WriteLine("  THE CHARACTER DIED (death " + deaths + " in this batch, after " + kills + " kills, " + sw.ElapsedMilliseconds / 1000 + " s)");
                    if (CorpseRun()) { prevHp = -1; hpDropMs = -99999; continue; }
                    stop = "dead_corpse_run_failed"; break;
                }
                stop = "hud_hidden_or_dead"; break;
            }
            {
                double lx, ly;
                if (ReadPos(f, out lx, out ly)) { LastPosX = lx; LastPosY = ly; if (!InCombat(f)) DropCrumb(lx, ly); }
            }
            // One creature at a time: once the character is in combat nothing new is pulled, no bag check,
            // rest, gear check, roaming or vendor trip; whatever is fighting is finished first. (Every
            // two-bear fight of 2026-11-12 began with the helper shooting a second bear while the first,
            // already hit, was still coming.)
            // Action bar on an empty page (see ActionBarReady): put it back; three failures in a row end it.
            if (!ActionBarReady(f))
            {
                if (!FixActionBarPage())
                {
                    if (++barFails >= 3) { stop = "action_bar_wrong_page"; break; }
                    Thread.Sleep(500); continue;
                }
            }
            barFails = 0;
            bool fight = InCombat(f);
            if (fight && !(s.Target && s.Thp > 0 && !s.Friendly))
            {
                if (!FightBack(interactKey)) continue;      // the next pass handles the death
                prevHp = -1; continue;
            }
            if (GearCheck && !(s.Target && s.Thp > 0) && GearState(f) == 2)
            {
                // Cheap test on this frame first; then three looks: the red must stand still (not a bee).
                if (GearStateStable() == 2)
                {
                    if (!roam || !SellRouteKnown || ++sellTrips > 12) { stop = "gear_broken"; break; }
                    string trip = SellTrip(interactKey);
                    Console.WriteLine("  broken gear -> vendor trip: " + trip);
                    if (trip != "sold" || GearStateStable() == 2) { stop = "gear_broken"; break; }
                    prevHp = -1; continue;
                }
            }
            // Health falling between fights = something is attacking.
            if (prevHp >= 0 && s.Php < prevHp - 1) hpDropMs = sw.ElapsedMilliseconds;
            prevHp = s.Php;
            // The numbers on the bag buttons: free slots "(N)" and arrows in the quiver.
            int qFree = BagFree(f), qAmmo = AmmoCount(f);
            if (qFree < 0 && !s.Target) SaveUnknownNum(BagFreeRect, "bag");
            if (qAmmo < 0 && !s.Target && lastAmmo >= 0) SaveUnknownNum(AmmoRect, "ammo");     // only while a quiver number has been seen
            if (qAmmo >= 0) lastAmmo = qAmmo;
            if (qAmmo >= 0 && ammoStart < 0) ammoStart = qAmmo;     // for arrows_used in the summary
            // The goal of the whole exercise: stop when the quiver is empty (read as 0 three times running).
            if (qAmmo == 0)
            {
                if (++zeroAmmo >= 3)
                {
                    // The quiver number does not count arrows lying in other bags: look into the bags too.
                    int wf, wa;
                    if (!s.Target && BagInfo(out wf, out wa) && wa > 0)
                    {
                        Console.WriteLine("  quiver shows 0 but " + wa + " stack(s) of arrows lie in the bags: not finished");
                        zeroAmmo = -200;
                    }
                    else if (!s.Target) { stop = "no_arrows"; break; }
                }
            }
            else if (qAmmo > 0) zeroAmmo = 0;
            if (qFree >= 0) { lastFree = qFree; if (qFree <= BagReserve && !bagFull) { bagFull = true; bagDue = true; Console.WriteLine("  bag button shows (" + qFree + ") free"); } }
            // fullbag:skip - room again (the owner sold or dropped something): looting resumes.
            if (FullBagSkip && bagFull && qFree > BagReserve) bagFull = false;
            HuntNoLoot = FullBagSkip && (bagFull || (lastFree >= 0 && lastFree <= BagReserve));
            if (HuntNoLoot != noLootLogged) { noLootLogged = HuntNoLoot; Console.WriteLine(HuntNoLoot ? "  bag has " + lastFree + " free: fighting on without looting" : "  bag has " + lastFree + " free: looting again"); }
            // NO NEW PULLS BELOW THE MINIMUM. (2026-11-13, death: after two bears at 54% the hunt went on
            // opening fights itself at 55 -> 48 -> 32 -> 15%, and the next bear killed the character.) Below
            // HuntMinHpPct only defence is fought: a selected creature that has already taken damage from us
            // or is attacking. Otherwise wait (a creature near or combat recent: FightBack takes over the
            // moment combat starts) up to 6 s, then eat / rest; never fall through to choosing a target.
            bool defence = s.Target && s.Thp > 0 && !s.Friendly && (s.Thp < 100 || fight || CombatRecently(1500));
            if (s.Php >= HuntMinHpPct) { lowHpLogged = false; lowWaitMs = -1; }
            if (s.Php < HuntMinHpPct && !defence)
            {
                if (!lowHpLogged) { lowHpLogged = true; Console.WriteLine("  health " + s.Php + "% below the minimum: no new fights until it is back"); }
                if (s.Target && s.Thp > 0 && !s.Friendly) Deselect();      // a full-health one left selected: not ours to pull
                meals++;
                // Well down and nothing attacking right now: leave the field before resting. The creatures
                // come back to life in the middle of it, and three times on 2026-11-12 the next bear arrived
                // while the character stood there at 55-65% (those fights ended at 34-45%).
                bool hostileNear = false;
                foreach (Bar hb in FindHostilePlates(f))
                {
                    double hf, hr;
                    GroundAt(hb.Cx, hb.Y1, PlateHeightYd, out hf, out hr);
                    if (Math.Sqrt(hf * hf + hr * hr) < 22) { hostileNear = true; break; }
                }
                // (Needs only a safe route, also in post mode: the post walk-back brings it back afterwards.)
                if (s.Php < RetreatHpPct && SafeRoute != null && sw.ElapsedMilliseconds - hpDropMs > 2500 && !hostileNear)
                {
                    Console.WriteLine("  health " + s.Php + "%: leaving the field to rest");
                    retreats++;
                    GoToStopWhenHit = true;
                    string rr;
                    try { rr = GoTo(SafeRoute[0][0], SafeRoute[0][1], 0.25, 30000); }
                    finally { GoToStopWhenHit = false; }
                    if (rr == "attacked") { Console.WriteLine("  attacked on the way out: fighting back"); FightBack(interactKey); prevHp = -1; continue; }
                }
                // A creature near, combat recent or health just dropped: wait (400 ms steps, up to 6 s); the
                // in-combat branch above takes over the moment something attacks. Then rest anyway.
                if (hostileNear || CombatRecently(2000) || sw.ElapsedMilliseconds - hpDropMs < 2500)
                {
                    if (lowWaitMs < 0) lowWaitMs = sw.ElapsedMilliseconds;
                    if (sw.ElapsedMilliseconds - lowWaitMs < 6000) { Thread.Sleep(400); continue; }
                }
                lowWaitMs = -1;
                if (EatToRecover()) { prevHp = -1; continue; }
                Rest(HuntMinHpPct + 10, 70000);
                prevHp = -1;
                continue;       // back to the top: still low -> this block again; combat -> fight back
            }
            // A corpse can stay targeted for a moment after a kill; it must not be counted twice. Hunt never
            // presses ESC (ESC with nothing left to close opens the game menu): wait for the frame to
            // clear by itself, and if it does not, Tab on to the next enemy.
            // A corpse that still holds loot (bag full) stays targeted for good, and TAB changes nothing when
            // no enemy is in front: that once stalled a batch for two minutes without a word in the log.
            // So after the short wait a dead target counts as no target, and the search turns round.
            bool deadTarget = s.Target && s.Thp == 0;
            if (deadTarget && ++deadWait <= 3) { Thread.Sleep(200); continue; }     // (was 400 ms x3)
            if (!deadTarget) deadWait = 0;
            if (!s.Target || deadTarget)
            {
                // Between fights: look into the bag now and then (arrows left, free slots).
                if (bagDue)
                {
                    bagDue = false;
                    // The numbers on the bag buttons are exact. The bag window itself is only opened and its
                    // slots counted by colour when the button number cannot be read (that count depends on
                    // the bag layout, which the account owner changes).
                    bool read = lastFree >= 0;
                    free = lastFree; arrows = -1;
                    // With no quiver on the bag bar (the arrows lie in an ordinary bag since the afternoon of
                    // 2026-11-12) the arrows are counted as stacks in the bag window.
                    if (!read || lastAmmo < 0)
                    {
                        int wFree;
                        bool wRead = BagInfo(out wFree, out arrows);
                        if (!wRead) Console.WriteLine("  bag: window could not be read");
                        if (!read) { read = wRead && wFree >= 0; free = wFree; }
                        if (wRead && lastAmmo < 0)
                        {
                            if (arrows == 0) { if (++noArrowReads >= 2) { stop = "no_arrows"; break; } bagDue = true; }
                            else noArrowReads = 0;
                        }
                    }
                    Console.WriteLine("  bag: free=" + free + " quiver_arrows=" + lastAmmo + " arrow_stacks=" + arrows + " (after " + kills + " kills)");
                    // Go and sell when the bag is nearly full, or when looting has just shown the red message
                    // "inventory is full" (recognised by its picture, see ErrorNames).
                    // fullbag:skip: no stop and no vendor trip; bagFull stays set, so this check is not started
                    // again every pass (it may open the bag window).
                    if (FullBagSkip && ((read && free <= BagReserve) || bagFull)) { bagFull = true; }
                    else if ((read && free <= BagReserve) || bagFull)
                    {
                        bagFull = false;
                        if (!roam || !SellRouteKnown || ++sellTrips > 12) { stop = "bagsfull"; break; }
                        // Not with something on the character's heels.
                        if (NearestHostile(Grab(), 14, null) != null || sw.ElapsedMilliseconds - hpDropMs < 4000 || CombatRecently(2000))
                        {
                            Console.WriteLine("  a hostile creature is close: dealing with it before the vendor trip");
                            sellTrips--; bagFull = true; bagDue = true;
                            if (!FightBack(interactKey)) continue;
                            if (NearestHostile(Grab(), 14, null) != null) { prevHp = -1; }
                        }
                        string trip = SellTrip(interactKey);
                        Console.WriteLine("  bags full -> sell trip: " + trip);
                        if (trip != "sold") { stop = "selltrip_" + trip; break; }
                    }
                    redErrors = 0;
                    continue;
                }
                double px, py;
                if (roam && !PostSet && ReadPos(f, out px, out py) && OutsideBox(px, py))
                {
                    Console.WriteLine("  outside the area at " + px.ToString(Inv) + "," + py.ToString(Inv) + ", walking back");
                    if (Roam(true) != "arrived") { stop = "cannot_return"; break; }
                    continue;
                }
                // Never pick a new one in combat, not even on a frame where the pulsing glow looks dim.
                if (CombatRecently(1500)) { Thread.Sleep(200); continue; }
                // Post mode: back to the post and its heading before looking. Not while a hostile creature is
                // within 22 yd: deal with it from here first (once the character walked 4 s back to the post
                // with two creatures on its heels, and both fights were melee only; PickHostile takes near
                // ones first).
                if (PostSet && !CombatRecently(2000) && NearestHostile(Grab(), 22, null) == null && ReadPos(f, out px, out py))
                {
                    // Within half the post radius: shoot the next one from here (faster between fights); walk
                    // back only when farther, or after 3 kills without returning.
                    double pd = MapDist(px, py, PostX, PostY);
                    if (pd <= 0.12) killsSincePost = 0;
                    if (pd > PostRadius / 2 || (killsSincePost >= 3 && pd > 0.12))
                    {
                        killsSincePost = 0;
                        if (pd > PostRadius) Console.WriteLine("  post: " + pd.ToString("0.00", Inv) + " map units away, walking there");
                        string pr;
                        GoToStopWhenHit = true;
                        try { pr = GoTo(PostX, PostY, 0.1, 15000); }
                        finally { GoToStopWhenHit = false; }
                        if (pr == "attacked") { FightBack(interactKey); prevHp = -1; continue; }
                        // Two walks that did not arrive (stuck, timeout): stand the post where the character
                        // is, instead of trying again every pass.
                        if (pr == "arrived") postFails = 0;
                        else if (++postFails >= 2)
                        {
                            double qx, qy;
                            if (ReadPos(out qx, out qy))
                            {
                                PostX = qx; PostY = qy; postFails = 0;
                                Console.WriteLine("  post: could not reach it twice (" + pr + "): the post is now here, " + qx.ToString(Inv) + "," + qy.ToString(Inv));
                            }
                        }
                        FaceBearing(PostHeading);
                    }
                    else if (SyncHeading() && Math.Abs(NormDeg(HeadingDeg - PostHeading)) > 15) FaceBearing(PostHeading);
                }
                if (!PickHostile() && (roam || JustBackedOff || PostSet || !ScanForTarget()))
                {
                    // It backed off from a crowd (not an empty look): no roaming back into the crowd and no
                    // count toward "no targets"; choose again from here. At most three back-offs between
                    // kills (BackOffRun in PickHostile), then the nearest is taken as before.
                    if (JustBackedOff) { Console.WriteLine("  backed off from a crowd: choosing again from here"); continue; }
                    // Post mode: nothing in view is no reason to walk or turn; wait for creatures to come.
                    if (PostSet)
                    {
                        if (sw.ElapsedMilliseconds - PostLogMs >= 60000) { PostLogMs = sw.ElapsedMilliseconds; Console.WriteLine("  post: nothing in view, waiting"); }
                        Thread.Sleep(800); continue;      // (was 2 s: arrows per minute is the goal)
                    }
                    if (!roam)
                    {
                        if (++turns >= 2) { stop = "notargets"; break; }
                        Thread.Sleep(400); continue;
                    }
                    // Nothing in view: go on round the points. The field is hunted empty quickly (by this
                    // helper and by other players) and fills up again by itself, so this never ends the batch;
                    // after two empty rounds the walking just slows down.
                    if (++roams == 12) Console.WriteLine("  nothing to hunt for " + roams + " legs: waiting for creatures to come back");
                    if (roams >= 12) Thread.Sleep(2500);
                    roamTotal++;
                    if (Roam(false) == "nopos") { roam = false; Console.WriteLine("  position unreadable: staying where we are from now on"); }
                    continue;
                }
                // Let the name in the target frame finish drawing: poll until two reads of the name strip
                // agree (60 ms apart, up to the old 250 ms) instead of one fixed wait.
                f = Grab();
                for (int w = 0; w < 4; w++)
                {
                    Thread.Sleep(60);
                    Frame f2 = Grab();
                    bool same = true;
                    for (int ny = TargetNameRect.Top; ny < TargetNameRect.Bottom && same; ny += 2)
                        for (int nx = TargetNameRect.Left; nx < TargetNameRect.Right; nx += 2)
                            if (f.SX(nx) < f.W && f2.SX(nx) < f2.W && f.At(f.SX(nx), f.SY(ny)) != f2.At(f2.SX(nx), f2.SY(ny))) { same = false; break; }
                    f = f2;
                    if (same) break;
                }
                s = Read(f);
                if (!s.Target || s.Thp == 0) continue;
            }
            int diff = 255; string who = null;
            if (!s.Friendly) who = MatchName(f, names, out diff);
            if (who == null && !s.Friendly && sw.ElapsedMilliseconds - hpDropMs < 5000)
            {
                // Not on the list, but health is dropping and it is right here: it is attacking. Fight back
                // (walking on would only drag it along).
                Plate ap = SelectedPlate(f); double ad = -1, ab = 0;
                if (ap != null) PlateGround(f, ap, out ad, out ab);
                if (ap == null || ad <= 10)
                {
                    who = "attacker";
                    Console.WriteLine("  health is dropping and an unlisted creature is at " + ad.ToString("0.0", Inv) + " yd: fighting back (name diff=" + diff + ")");
                    LogAttacker(f);
                }
            }
            if (who == null && !s.Friendly && fight)
            {
                // Not on the list, but the character is in combat and it is right here (or out of view):
                // it is the one fighting us. TAB on to another would only pull a second creature.
                Plate ap = SelectedPlate(f); double ad = -1, ab = 0;
                if (ap != null) PlateGround(f, ap, out ad, out ab);
                if (ap == null || ad <= 10)
                {
                    who = "attacker";
                    Console.WriteLine("  in combat and an unlisted creature is at " + ad.ToString("0.0", Inv) + " yd: fighting back (name diff=" + diff + ")");
                    LogAttacker(f);
                }
            }
            if (who == null)
            {
                // A creature the helper knows by name but is not hunting this time (another template)?
                int odiff = 255; string other = s.Friendly ? null : MatchName(f, allNames, out odiff);
                string stripKind = NameStripKind(f);
                if (other != null) Console.WriteLine("  skipped a target (" + other + ", not hunted in this run) strip=" + stripKind);
                // A tapped (grey) or friendly (blue) strip: not an unknown name, nothing to save or count.
                else if (NameByInk && !s.Friendly && (stripKind == "grey" || stripKind == "blue"))
                    Console.WriteLine("  skipped a target (name diff=" + diff + ") strip=" + stripKind + (stripKind == "grey" ? ": another player's" : ": friendly or a player"));
                else
                {
                    Console.WriteLine("  skipped a target (" + (s.Friendly ? "friendly" : "name not recognised, diff=" + diff + ", saved unknown_" + skipped + ".png") + ") strip=" + NameStripKind(f));
                    // Keep the unrecognised name strip so it can be reviewed and added as a template later.
                    if (!s.Friendly)
                        using (Bitmap full = GrabBitmap())
                            SaveRegion(full, TargetNameRect, "unknown_" + skipped + ".png", TargetNameRect.Width, TargetNameRect.Height, true);
                    skipped++;
                }
                if (skipped > 30) { stop = "unknowntargets"; break; }
                // Auto shot or auto attack still on (the glow flashes, so a second look): TAB would hand the
                // next creature an arrow. Clear the target first.
                bool autoOn = AutoShotOn(f) || AutoAttackOn(f);
                if (!autoOn) { Thread.Sleep(300); Frame af = Grab(); autoOn = AutoShotOn(af) || AutoAttackOn(af); }
                if (autoOn) { Deselect(); Console.WriteLine("  auto attack was still on: target cleared before looking further"); }
                // Post mode: no TAB loop here. Drop it and wait; a TAB-scan target skipped by name stops the
                // TAB scan for 8 s (it would select the same one again).
                if (PostSet)
                {
                    if (LastPickByTab) { PauseTabScan(10000); LastPickByTab = false; }
                    Deselect(); Thread.Sleep(300); continue;
                }
                // TAB keeps coming back to the same few creatures when nothing wanted is near: after three
                // skips in a row treat it as "nothing here" and move on (or stop, when staying put).
                if (++skipRun >= 3)
                {
                    skipRun = 0;
                    // Post mode: no turning, no roaming, no "notargets" stop: drop it and wait at the post.
                    if (PostSet) { Deselect(); Thread.Sleep(800); continue; }
                    if (!roam) { if (++turns >= 3) { stop = "notargets"; break; } Hold("RIGHT", 700); Tap("TAB"); Thread.Sleep(400); continue; }
                    if (++roams > 12) { stop = "notargets"; break; }
                    roamTotal++;
                    if (Roam(false) == "nopos") { roam = false; Console.WriteLine("  position unreadable: staying where we are from now on"); }
                    Tap("TAB"); Thread.Sleep(400); continue;
                }
                // Switch to another enemy instead of clearing the target (no ESC). The new one is name-checked again.
                Hold("RIGHT", 200); Tap("TAB"); Thread.Sleep(400); continue;
            }
            turns = 0; skipRun = 0;
            long t0 = sw.ElapsedMilliseconds;
            // Time accounting: where the time between fights went.
            fightNo++;
            long idleNow = idleMark >= 0 ? t0 - idleMark : 0; idleTotal += idleNow;
            Console.WriteLine("  fight " + fightNo + " start t=" + (t0 / 1000) + " idle_ms=" + idleNow + " clicks=" + (PickClicks - clicks0) + " looks=" + (PickLooks - looks0) +
                              " tab=" + (TabPresses - tab0) + " walk_ms=" + (WalkMsTotal - walk0) + " rest_ms=" + (RestMsTotal - rest0) + " pick_ms=" + (PickMsTotal - pick0));
            string r = Kill(40000);
            long t1 = sw.ElapsedMilliseconds;
            fightTotal += t1 - t0; idleMark = -1;
            prevHp = -1;
            if (r != "outofrange") rangeRun = 0;
            if (r == "gone" || r == "dead")
            {
                kills++; fails = 0; roams = 0; killMs += t1 - t0; BackOffRun = 0; CreepBanTick = 0; killsSincePost++;
                if (LastFightRangedOpen) rangedOpen++;
                // The next attacker is already selected and fighting: fight it now, the corpse stays for
                // later (the normal loop takes the live target: name check / attacker rule -> Kill).
                {
                    Frame nf = Grab();
                    if (NextAttackerSelected || (InCombat(nf) && IsLive(Read(nf))))
                    {
                        leftUnlooted++;
                        Console.WriteLine("  mob " + kills + ": " + who + " killed; the next attacker is on the character: fighting it first, corpse left (" + leftUnlooted + " so far)");
                        NextAttackerSelected = false;
                        continue;
                    }
                }
                // fullbag:skip with the bag full: not looted, unless it is a must-loot creature.
                bool must = MustLoot(who);
                if (HuntNoLoot && !must)
                {
                    leftUnlooted++;
                    Console.WriteLine("  mob " + kills + ": " + who + " killed; bag full: not looted (" + leftUnlooted + " so far)");
                    continue;
                }
                // Near = it died within melee reach. (Not "the fight had melee hits": a creature that
                // fled and was shot down at range has melee hits too, and its corpse lies far away.)
                string how = Loot(interactKey, DeathMeleeOk || (LastKillMelee > 0 && !DeathRangedOk));
                if (must)
                {
                    // The quest item must not be left on the corpse: once more after 1.5 s.
                    if (how == null) { Thread.Sleep(1500); how = Loot(interactKey, true); }
                    Console.WriteLine("  must-loot creature " + who + ": loot=" + (how == null ? "NOT CONFIRMED" : how));
                }
                Thread.Sleep(300);
                prevHp = -1;
                Frame ef = Grab();
                bool err = ErrorTextShown(ef);
                string errNames = err ? string.Join(",", ErrorNames(ef).ToArray()) : "";
                if (err) NoteUnknownErrors(ef);
                if (how == "bagfull" || errNames.Contains("bagfull")) { bagFull = true; bagDue = true; }
                SaveEvidence(kills, err);
                lootMs += sw.ElapsedMilliseconds - t1;
                Console.WriteLine("  mob " + kills + ": " + who + " loot=" + (how == null ? "NOT CONFIRMED" : how) + (how != null && how != "bagfull" ? "(step " + LastLootStep + ")" : "") +
                                  (err ? " RED_ERROR_TEXT(" + errNames + ")" : "") +
                                  " total_ms=" + (sw.ElapsedMilliseconds - t0) + " proof=hunt_mob" + kills + "_chat.png");
                if (LootTrace.Length > 0) Console.WriteLine("    loot trace: " + LootTrace);
                if (how == "bagfull" || how == "notours") { }
                else if (how == null)
                {
                    lootMiss++; if (++lootMisses == 2) bagDue = true; Diag("noloot", ref diags);
                    // Two corpses in a row that did not open: the interact key may have lost its binding
                    // without the game saying so (an unbound key gives no red text). Look once.
                    if (lootMisses == 2 && !interactChecked && !Read(Grab()).Target)
                    {
                        interactChecked = true;
                        Console.WriteLine("  two loots in a row failed: checking the interact key in the options");
                        FixInteractKey(interactKey);
                    }
                }
                else
                {
                    looted++; lootMisses = 0;
                    if (how == "ahead") lootAhead++; else if (how == "run") lootRun++; else lootTurn++;
                }
                if (err) { if (++redErrors == 2) bagDue = true; } else redErrors = 0;
                if (kills % 10 == 0) bagDue = true;
                if (lootMisses >= 6) { stop = "lootfailing"; break; }
            }
            else if (r == "notexpected") { stop = "not_expected_character"; break; }
            else if (r == "nobar") { stop = "action_bar_wrong_page"; break; }
            else if (r == "noshot")
            {
                // Nothing fired and nothing noticed us (no line of sight): drop it, no TAB pick for 10 s.
                noshotCount++; Deselect(); PauseTabScan(10000);
                if (PostSet)
                {
                    if (lastNoshotMs >= 0 && sw.ElapsedMilliseconds - lastNoshotMs < 30000 && !noshotPostLogged) { noshotPostLogged = true; Console.WriteLine("  post: two targets could not be shot from here"); }
                    lastNoshotMs = sw.ElapsedMilliseconds;
                }
                continue;
            }
            else if (r == "retreat" && SafeRoute != null && !RetreatRunning)
            {
                // Nothing lands and health is low: walk out along the safe route (GoLeg fights back on the way).
                RetreatRunning = true;
                try { Retreat("nothing lands"); } finally { RetreatRunning = false; }
                prevHp = -1; continue;
            }
            else if (r != "playerdead" && r != "noweapon" && CombatRecently(2500))
            {
                // Not a kill, but still in combat: the creature that was hit is coming, fleeing or behind
                // us. Stay with this fight; TAB or roaming now is how a second bear got pulled.
                Console.WriteLine("  still in combat after '" + r + "': staying with this fight");
                FightBack(interactKey);
                prevHp = -1; continue;
            }
            // From here on (a fight given up, not in combat): Deselect() first. Auto shot stays on while
            // the target is kept, so the next creature TAB selected got an arrow: twice a neutral bee was
            // shot that way, fought back and was killed. Clearing the target switches auto shot and auto
            // attack off.
            else if (r == "lowhp") { Deselect(); stop = "lowhp"; break; }
            else if (r == "playerdead") { continue; }
            else if (r == "noweapon")
            {
                Deselect();
                // In a fight with a broken weapon: staying means dying. Leave for the vendor at once.
                if (roam && SellRouteKnown && ++sellTrips <= 12)
                {
                    string trip = SellTrip(interactKey);
                    Console.WriteLine("  no usable weapon -> vendor trip: " + trip);
                    if (trip == "sold" && GearStateStable() != 2) { prevHp = -1; continue; }
                }
                stop = "gear_broken"; break;
            }
            else if (r == "outofrange" && NoApproach)
            {
                // Kill() did not walk toward it (noapproach): nothing went wrong, so it is not a failure and
                // there is no roaming or TAB (TAB may pick that same far one again). Drop it and go on.
                kfRange++;
                Deselect();
                Console.WriteLine("  target out of bow range and not approached: left alone");
                // A creep target that ended out of range (also when the old Kill() fought it): creep ban.
                if (CreepTarget && !CreepBanned()) SetCreepBan(60000);
                // Twice in a row: the creatures in view here cannot be reached from this spot (the same one
                // was otherwise picked again and again); walk on to the next point of the round.
                if (++rangeRun >= 2 && roam && !PostSet)
                {
                    rangeRun = 0;
                    roamTotal++;
                    if (Roam(false) == "nopos") { roam = false; Console.WriteLine("  position unreadable: staying where we are from now on"); }
                }
                continue;
            }
            else
            {
                // Not a kill, nothing to loot. Clear the target (auto shot off, see above), then try a
                // different enemy.
                Deselect();
                if (r == "nodamage" || r == "retreat") { kfNoDamage++; Diag("nodamage", ref diags); }
                else if (r == "outofrange") kfRange++;
                else if (r == "blocked") kfBlocked++;
                else if (r == "lost") kfLost++;
                else kfOther++;
                if (++fails >= 8) { stop = "killfailures"; break; }
                if (r == "outofrange" && roam && !PostSet) { roamTotal++; if (Roam(false) == "nopos") roam = false; Tap("TAB"); Thread.Sleep(400); }
                else { Hold("RIGHT", 260); Tap("TAB"); Thread.Sleep(400); }
            }
        }
        if (stop == "gear_broken")
        {
            Console.WriteLine("  a piece of gear is BROKEN (red on the figure under the minimap, or the game said no melee weapon is equipped): it has to be repaired at a vendor before hunting again");
            Retreat("broken gear");
        }
        // Do not walk away from a fight: the in-combat mark says whether one is still going on. (A creature
        // that is merely still selected is left alone: on 2026-11-12 a fox that was not on the list was
        // killed here just because it was selected.)
        if (stop != "hud_hidden_or_dead" && stop != "gear_broken" && stop != "not_expected_character" && InCombat(Grab()))
        {
            Console.WriteLine("  still in combat at the end of the batch: finishing the fight");
            FightBack(interactKey);
        }
        // Do not leave a living creature selected with auto shot running (it would get the next arrow).
        if (stop != "hud_hidden_or_dead" && stop != "not_expected_character")
        {
            Frame ef = Grab();
            if (!InCombat(ef) && IsLive(Read(ef))) Deselect();
        }
        FightKey = null;
        Console.WriteLine("  fought back while walking or resting: " + FightBacks + " time(s)");
        Console.WriteLine("hunt result=" + stop + " kills=" + kills + " looted=" + looted + " ms=" + sw.ElapsedMilliseconds + " | " + Read(Grab()));
        Console.WriteLine("  plate picks: " + PickHits + " selected of " + PickClicks + " clicks");
        int ammoEnd = AmmoCount(Grab());
        if (ammoEnd < 0) ammoEnd = lastAmmo;
        Console.WriteLine("summary kills=" + kills + " looted=" + looted + " (ahead=" + lootAhead + " run=" + lootRun + " turn=" + lootTurn + ") missed=" + lootMiss +
                          " killfail(nodamage=" + kfNoDamage + " outofrange=" + kfRange + " blocked=" + kfBlocked + " lost=" + kfLost + " other=" + kfOther + ")" +
                          " roams=" + roamTotal + " deaths=" + deaths + " retreats=" + retreats + " meals=" + meals + " selltrips=" + sellTrips + " button_free=" + lastFree + " quiver_arrows=" + lastAmmo +
                          " avg_kill_ms=" + (kills > 0 ? killMs / kills : 0) + " avg_loot_ms=" + (kills > 0 ? lootMs / kills : 0) +
                          " s_per_kill=" + (kills > 0 ? (sw.ElapsedMilliseconds / kills / 100) / 10.0 : 0).ToString(Inv) +
                          " free_slots=" + free + " arrow_stacks=" + arrows +
                          " arrows_used=" + (ammoStart >= 0 && ammoEnd >= 0 ? (ammoStart - ammoEnd).ToString(Inv) : "?") + " ranged_open=" + rangedOpen + " left_unlooted=" + leftUnlooted + " fb_kills=" + FightBackKills +
                          " idle_ms_total=" + idleTotal + " fight_ms_total=" + fightTotal + " loot_ms_total=" + lootMs + " noshot=" + noshotCount);
    }

    // Stand still and watch: when health drops (something is attacking), select the attacker, fight it
    // and loot it; eat when hurt and nothing is attacking. Starts no fight of its own. Used to keep the
    // character alive among aggressive creatures while nobody is steering it.
    static void Guard(int secs, string interactKey)
    {
        Stopwatch sw = Stopwatch.StartNew();
        int last = Read(Grab()).Php, fights = 0, meals = 0, notMine = 0;
        Console.WriteLine("guard started for " + secs + " s, health " + last);
        while (sw.ElapsedMilliseconds < secs * 1000L)
        {
            Frame f = Grab(); St s = Read(f);
            if (OptionsOpen(f)) { Thread.Sleep(1000); continue; }
            // Not the expected character or interface: send nothing; three looks in a row end the guard.
            if (!ExpectedCharacter(f))
            {
                if (++notMine >= 3) { Console.WriteLine("guard: not the expected character or interface, stopping"); break; }
                Thread.Sleep(700); continue;
            }
            notMine = 0;
            if (s.Php == 0)
            {
                Thread.Sleep(1200);
                Frame df = Grab();
                if (Read(df).Php == 0 && ReleaseDialogShown(df) && GhostRoute != null)
                {
                    Console.WriteLine("  guard: THE CHARACTER DIED");
                    Console.WriteLine("  guard: corpse run " + (CorpseRun() ? "done, standing at the safe spot" : "FAILED"));
                }
                else Console.WriteLine("guard: hud hidden or dead");
                break;
            }
            {
                double lx, ly;
                if (ReadPos(f, out lx, out ly)) { LastPosX = lx; LastPosY = ly; if (!InCombat(f)) DropCrumb(lx, ly); }
            }
            bool live = s.Target && s.Thp > 0 && !s.Friendly;
            // Health dropping, or the in-combat mark (it shows before the first hit lands).
            bool inFight = InCombat(f);
            if (s.Php < last - 1 || inFight)
            {
                Console.WriteLine("  guard: " + (s.Php < last - 1 ? "health " + last + " -> " + s.Php : "in combat") + " at " + sw.ElapsedMilliseconds / 1000 + " s, fighting back");
                fights++;
                FightBack(interactKey);
                last = Read(Grab()).Php;
                continue;
            }
            if (s.Php > last) last = s.Php;
            if (s.Php < 70 && !live && meals < 6) { meals++; EatToRecover(); last = Read(Grab()).Php; }
            Thread.Sleep(600);
        }
        Console.WriteLine("guard ended after " + sw.ElapsedMilliseconds / 1000 + " s, fights=" + fights + " meals=" + meals + " | " + Read(Grab()));
    }

    // ---- Action bar page guard
    // In the middle of a hunt the main action bar was suddenly on page 2, which is empty: keys 1/2/3/= did
    // nothing, the bow key was pressed five times and the fight ended "nodamage". Nobody switched it on
    // purpose; most likely the helper's own "2" arrived while Shift was physically held on the account
    // owner's keyboard (typing in another window): Shift+2 is "action bar page 2". The helper cannot see
    // the keyboard, so it notices the result and puts it right.
    // Average colour of a button's inner area (ObsButton geometry): button 1 with its sword icon
    // (67,69,77), glowing (132,63,59); button 2 with its icon (52,56,63); an EMPTY slot (41,34,25). The
    // blue channel tells: icon about 59..77, empty about 25.
    static int[] ButtonAvg(Frame f, int k)
    {
        int x0 = (int)Math.Round(432 + (k - 1) * 56.5);
        long r = 0, g = 0, b = 0; int cnt = 0;
        for (int y = 1288; y <= 1317; y += 2)
            for (int x = x0; x < x0 + 38; x += 2)
            {
                int c = f.At(x, y);
                r += (c >> 16) & 255; g += (c >> 8) & 255; b += c & 255; cnt++;
            }
        return new int[] { (int)(r / cnt), (int)(g / cnt), (int)(b / cnt) };
    }
    // True when button 1 or 2 shows an icon (or the picture is not at the reference size: cannot tell).
    // By the PAGE NUMBER, drawn in yellow between the two arrows at the left end of the bar. (Empty-button
    // colours stopped working on 2026-11-13: the owner put two icons on page 2, the test passed on the wrong
    // page and the character died pressing dead keys for 85 s.) The digit lies at x 411..417, y 1295..1304;
    // the region leaves out the arrows above (rows 1286-1288) and below (1306-1311). templates\barpage1.png
    // holds it for page 1 (step "savebarpage"). Without the template: the old colour test.
    static readonly Rectangle BarPageRect = new Rectangle(406, 1293, 17, 13);
    static bool[] BarPageTpl;
    static bool BarInk(int r, int g, int b) { return r >= 170 && g >= 130 && b <= 110; }
    static string BarPageTplPath() { return Path.Combine(TplDir(), "barpage1.png"); }
    // Agreement of the yellow ink with the page-1 template: pixels ink in both / ink in either, 0..1;
    // -1 without a template or off the reference size.
    static double BarPageMatch(Frame f)
    {
        if (f.W != RefW || f.H != RefH) return -1;
        if (BarPageTpl == null)
        {
            string p = BarPageTplPath();
            if (!File.Exists(p)) return -1;
            using (Bitmap b = new Bitmap(p))
            {
                if (b.Width != BarPageRect.Width || b.Height != BarPageRect.Height) return -1;
                bool[] m = new bool[b.Width * b.Height];
                for (int y = 0; y < b.Height; y++)
                    for (int x = 0; x < b.Width; x++) { Color c = b.GetPixel(x, y); m[y * b.Width + x] = BarInk(c.R, c.G, c.B); }
                BarPageTpl = m;
            }
        }
        int both = 0, either = 0;
        for (int y = 0; y < BarPageRect.Height; y++)
            for (int x = 0; x < BarPageRect.Width; x++)
            {
                int c = f.At(BarPageRect.X + x, BarPageRect.Y + y);
                bool l = BarInk((c >> 16) & 255, (c >> 8) & 255, c & 255), t = BarPageTpl[y * BarPageRect.Width + x];
                if (l || t) either++; if (l && t) both++;
            }
        return either == 0 ? 0 : (double)both / either;
    }
    static bool ActionBarReady(Frame f)
    {
        if (f.W != RefW || f.H != RefH) return true;
        double m = BarPageMatch(f);
        if (m >= 0) return m >= 0.75;
        return ButtonAvg(f, 1)[2] >= 45 || ButtonAvg(f, 2)[2] >= 45;
    }
    // Back to page 1: the DOWN arrow first (from page 2 one click), then the UP arrow (pages go round).
    static bool FixActionBarPage()
    {
        Frame f0 = Grab();
        if (ActionBarReady(f0)) return true;
        // Why did it change? The physical modifier keys now, and the last keys the helper sent.
        Console.WriteLine("  action bar on the wrong page (match " + BarPageMatch(f0).ToString("0.00", Inv) + "): " + ModifierState() + ", last keys sent: " + RecentKeyList());
        bool ok = false; int down = 0, up = 0;
        for (int i = 0; i < 6 && !ok; i++)
        {
            Click(414.0 / RefW, 1310.0 / RefH, false); down++;
            Thread.Sleep(250);
            ok = ActionBarReady(Grab());
        }
        for (int i = 0; i < 6 && !ok; i++)
        {
            Click(414.0 / RefW, 1286.0 / RefH, false); up++;
            Thread.Sleep(250);
            ok = ActionBarReady(Grab());
        }
        MouseMsg(0x0200, 0.5, 0.45, 0);
        Console.WriteLine(ok ? "  action bar put back on page 1 after " + down + " click(s) of the down arrow and " + up + " of the up arrow" : "  action bar is on the wrong page and could not be put back (" + down + " down, " + up + " up)");
        return ok;
    }

    // Town points: map id -> list of {x, y} (map percent), from dataarwatch_towns.tsv (RlLoadTowns).
    static Dictionary<int, List<double[]>> RlTowns = new Dictionary<int, List<double[]>>();

    // Icon templates of the hawk rule (2026-11-19): templates\rlicon_<W>x<H>_<name>.png, an inner crop of a
    // game-drawn icon (hawk / cheetah / monkey: the aspect buff, 26x26; mark: Hunter's Mark on the target,
    // 20x20 at 2364x1330). A missing file leaves that template null. Colours are 0xRRGGBB.
    static readonly string[] RlIconNames = { "hawk", "cheetah", "monkey", "mark", "wingclip" };
    // Template variants (2026-11-20): the game's buff row has a pitch of 43.5 px, so every second slot sits
    // on a half pixel and the icon there is resampled. The aspect icon is in the rightmost slot when no
    // tracking buff is active, and the base templates then score 10-22 instead of 0. Extra templates
    // templates\rlicon_<W>x<H>_<name>_<anything>.png are loaded as variants of icon <name>; the score of an
    // icon is the best of its base and its variants. Have-template checks look at the base only.
    static readonly List<int[]>[] RlIconVarPx = Array.ConvertAll(RlIconNames, name => new List<int[]>());
    static readonly List<int>[] RlIconVarW = Array.ConvertAll(RlIconNames, name => new List<int>());
    static readonly List<int>[] RlIconVarH = Array.ConvertAll(RlIconNames, name => new List<int>());
    static readonly List<string>[] RlIconVarName = Array.ConvertAll(RlIconNames, name => new List<string>());

    // Step "observe": a READ-ONLY recorder. Watches the account owner fight by hand and writes down what the
    // screen shows (observe.csv plus screenshots), so their way of fighting can be studied and imitated.
    // It sends NOTHING to the game: only Grab / GrabBitmap and file writes.
    static string ObsButton(Frame f, int k)
    {
        if (f.W != RefW || f.H != RefH) return "";
        int x0 = (int)Math.Round(432 + (k - 1) * 56.5);     // k=1 -> 432, k=3 -> 545 (as in ButtonGlow)
        long r = 0, g = 0, b = 0; int cnt = 0;
        for (int y = 1288; y <= 1317; y += 2)
            for (int x = x0; x < x0 + 38; x += 2)
            {
                int c = f.At(x, y);
                r += (c >> 16) & 255; g += (c >> 8) & 255; b += c & 255; cnt++;
            }
        return ((int)(r / cnt)).ToString("X2") + ((int)(g / cnt)).ToString("X2") + ((int)(b / cnt)).ToString("X2");
    }
    // Swing-timer bar fill, 0..100: share of the row that is grey (filled) rather than nearly black (empty).
    static string ObsSwing(Frame f, int y)
    {
        if (f.W != RefW || f.H != RefH) return "";
        int lit = 0, all = 0;
        for (int x = 936; x <= 1462; x += 4)
        {
            int c = f.At(x, y);
            int m = Math.Max((c >> 16) & 255, Math.Max((c >> 8) & 255, c & 255));
            all++; if (m >= 90) lit++;
        }
        return (lit * 100 / all).ToString(Inv);
    }
    static void Observe(int secs, int shotMs)
    {
        List<Tpl> tpls = LoadNameTpls();
        string path = Path.Combine(OutDir, "observe.csv");
        Stopwatch sw = Stopwatch.StartNew();
        int passes = 0, shots = 0;
        long nextShot = 0, lastExtra = -99999;
        int pCombat = -1, pTarget = -1, pShot = -1, pAttack = -1, pThp = -1;
        StreamWriter w = new StreamWriter(path, false);
        try
        {
            StringBuilder h = new StringBuilder("ms,php,target,thp,friendly,melee_label_far,ranged_label_far,bow,autoattack,autoshot,in_combat,plate,plate_x,plate_y,ground_dist,ground_bearing,pos_x,pos_y,heading,who,red_text");
            for (int k = 1; k <= 12; k++) h.Append(",b").Append(k);
            h.Append(",swing_main,swing_ranged");
            w.WriteLine(h.ToString());
            while (sw.ElapsedMilliseconds < secs * 1000L)
            {
                long t0 = sw.ElapsedMilliseconds;
                Frame f = Grab(); St s = Read(f);
                long ms = sw.ElapsedMilliseconds;
                bool tgt = s.Target;
                int thp = tgt ? s.Thp : 0;
                int auto1 = AutoAttackOn(f) ? 1 : 0, auto3 = AutoShotOn(f) ? 1 : 0, comb = InCombat(f) ? 1 : 0;
                StringBuilder l = new StringBuilder();
                l.Append(ms).Append(',').Append(s.Php).Append(',').Append(tgt ? 1 : 0).Append(',').Append(thp).Append(',')
                 .Append(tgt && s.Friendly ? 1 : 0).Append(',').Append(tgt && s.MeleeFar ? 1 : 0).Append(',').Append(tgt && s.RangedFar ? 1 : 0).Append(',')
                 .Append(BowRange(f)).Append(',').Append(auto1).Append(',').Append(auto3).Append(',').Append(comb).Append(',');
                Plate p = SelectedPlate(f);
                if (p != null)
                {
                    double gd, gb;
                    PlateGround(f, p, out gd, out gb);
                    l.Append("1,").Append(p.Cx * RefW / f.W).Append(',').Append(p.Y1 * RefH / f.H).Append(',')
                     .Append(gd.ToString("0.0", Inv)).Append(',').Append(gb.ToString("0", Inv)).Append(',');
                }
                else l.Append("0,,,,,");
                double px, py;
                if (ReadPos(f, out px, out py)) l.Append(px.ToString(Inv)).Append(',').Append(py.ToString(Inv)).Append(',');
                else l.Append(",,");
                double hd;
                if (ReadHeading(f, out hd)) l.Append(hd.ToString("0", Inv));
                l.Append(',');
                string who = null;
                if (tgt && s.Thp > 0 && !s.Friendly) { int diff; who = MatchName(f, tpls, out diff); }
                l.Append(who ?? "").Append(',');
                l.Append(ErrorTextShown(f) ? string.Join("+", ErrorNames(f).ToArray()) : "");
                for (int k = 1; k <= 12; k++) l.Append(',').Append(ObsButton(f, k));
                l.Append(',').Append(ObsSwing(f, 1171)).Append(',').Append(ObsSwing(f, 1214));
                w.WriteLine(l.ToString());
                passes++;
                if (passes % 10 == 0) w.Flush();
                // Screenshots: one every shotMs, and one at once (at most one extra per 300 ms) at the moments
                // worth looking at: combat, target, auto shot or auto attack changing, or the target dying.
                bool changed = passes > 1 && (comb != pCombat || (tgt ? 1 : 0) != pTarget || auto3 != pShot || auto1 != pAttack || (thp == 0 && pThp > 0));
                bool extra = changed && ms - lastExtra >= 300;
                if (ms >= nextShot || extra)
                {
                    Shot("obs_" + ms.ToString("000000", Inv) + ".jpg", 0, 0, 1, 1, MaxW); shots++;
                    if (extra) lastExtra = ms;
                    if (ms >= nextShot) nextShot = ms + shotMs;
                }
                pCombat = comb; pTarget = tgt ? 1 : 0; pShot = auto3; pAttack = auto1; pThp = thp;
                long left = 150 - (sw.ElapsedMilliseconds - t0);
                if (left > 0) Thread.Sleep((int)left);
            }
        }
        finally { w.Close(); }
        Console.WriteLine("observe: " + passes + " passes, " + shots + " screenshots, " + (passes > 0 ? sw.ElapsedMilliseconds / passes : 0) + " ms per pass, " + path);
    }

    // ---------------------------------------------------------------- Quest marks on the minimap
    // The Questie addon draws a yellow "?" (a quest can be handed in) or "!" (a quest is offered) on the
    // minimap where the NPC stands. The minimap does not rotate (north is up), so the offset of a mark from
    // the minimap centre is the true direction to the NPC, with no map coordinates needed.
    // Measured on two screenshots of 2026-11-12 at the reference size: centre (2212, 197); two round buttons
    // with yellow parts sit on the rim about 129 px out, so only 114 px count. Core ink: FFD01E, FFEA32,
    // FDBF0D, FAA21C. A "?" is an upper part (about 8x9 px, 26-35 ink pixels) plus a dot (2-3 px square,
    // 3-9 ink pixels) two rows below it. The gold arrow toward a far quest area breaks into fragments of at
    // most about 14 pixels with no dot below, so it never passes.
    const int MiniCx = 2212, MiniCy = 197, MarkRadius = 114;
    const int MarkArrivePx = 5;     // gomark: arrived when the mark is this close to the centre

    sealed class Mark { public char Kind; public int X0, Y0, X1, Y1; public double Cx, Cy, Dx, Dy; public string Note; }
    sealed class Blob { public int X0, Y0, X1, Y1, N; }

    static bool IsMarkInk(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        return r >= 200 && g >= 130 && b <= 75 && r >= g;
    }

    // 8-connected pieces of mark ink inside the minimap circle.
    static List<Blob> MarkBlobs(Frame f)
    {
        int side = 2 * MarkRadius + 1, x0 = MiniCx - MarkRadius, y0 = MiniCy - MarkRadius;
        bool[] ink = new bool[side * side];
        for (int j = 0; j < side; j++)
            for (int i = 0; i < side; i++)
            {
                int dx = i - MarkRadius, dy = j - MarkRadius;
                if (dx * dx + dy * dy > MarkRadius * MarkRadius) continue;
                ink[j * side + i] = IsMarkInk(f.At(x0 + i, y0 + j));
            }
        List<Blob> blobs = new List<Blob>();
        bool[] seen = new bool[side * side];
        Stack<int> st = new Stack<int>();
        for (int k = 0; k < ink.Length; k++)
        {
            if (!ink[k] || seen[k]) continue;
            Blob b = new Blob(); b.X0 = int.MaxValue; b.Y0 = int.MaxValue; b.X1 = int.MinValue; b.Y1 = int.MinValue;
            seen[k] = true; st.Push(k);
            while (st.Count > 0)
            {
                int q = st.Pop(), qi = q % side, qj = q / side;
                b.N++;
                b.X0 = Math.Min(b.X0, x0 + qi); b.X1 = Math.Max(b.X1, x0 + qi);
                b.Y0 = Math.Min(b.Y0, y0 + qj); b.Y1 = Math.Max(b.Y1, y0 + qj);
                for (int ny = qj - 1; ny <= qj + 1; ny++)
                    for (int nx = qi - 1; nx <= qi + 1; nx++)
                    {
                        if (nx < 0 || ny < 0 || nx >= side || ny >= side) continue;
                        int n = ny * side + nx;
                        if (ink[n] && !seen[n]) { seen[n] = true; st.Push(n); }
                    }
            }
            blobs.Add(b);
        }
        return blobs;
    }

    // Quest marks on the minimap: an upper part of 16+ ink pixels, 2-9 wide and 6-11 tall, with a dot of
    // 3-10 pixels 1-3 rows below it whose x-centre is within 2 px of the upper part's.
    static List<Mark> FindMarks(Frame f)
    {
        List<Mark> marks = new List<Mark>();
        if (f.W != RefW || f.H != RefH) return marks;
        List<Blob> blobs = MarkBlobs(f);
        foreach (Blob u in blobs)
        {
            int uw = u.X1 - u.X0 + 1, uh = u.Y1 - u.Y0 + 1;
            if (u.N < 16 || uw < 2 || uw > 9 || uh < 6 || uh > 11) continue;
            double ucx = (u.X0 + u.X1) / 2.0;
            Blob dot = null; double bestOff = 99;
            foreach (Blob d in blobs)
            {
                if (d == u || d.N < 3 || d.N > 10) continue;
                int gap = d.Y0 - u.Y1 - 1;
                if (gap < 1 || gap > 3) continue;
                double off = Math.Abs((d.X0 + d.X1) / 2.0 - ucx);
                if (off <= 2 && off < bestOff) { bestOff = off; dot = d; }
            }
            if (dot == null) continue;
            Mark m = new Mark();
            m.Kind = uw >= 6 ? '?' : uw <= 4 ? '!' : '?';
            if (uw == 5) m.Note = "width 5, taken as ?";
            m.X0 = Math.Min(u.X0, dot.X0); m.X1 = Math.Max(u.X1, dot.X1); m.Y0 = u.Y0; m.Y1 = dot.Y1;
            m.Cx = (m.X0 + m.X1) / 2.0; m.Cy = (m.Y0 + m.Y1) / 2.0;
            m.Dx = m.Cx - MiniCx; m.Dy = m.Cy - MiniCy;
            marks.Add(m);
        }
        return marks;
    }

    static double MarkDist(Mark m) { return Math.Sqrt(m.Dx * m.Dx + m.Dy * m.Dy); }
    // Bearing of the mark from the player, in the program's convention (0 = east, 90 = south).
    static double MarkBearing(Mark m) { return Math.Atan2(m.Dy, m.Dx) * 180 / Math.PI; }
    static bool MarkKindOk(Mark m, char kind) { return kind == 'a' || m.Kind == kind; }

    static void PrintMarks(Frame f)
    {
        List<Mark> ms = FindMarks(f);
        Console.WriteLine("marks count=" + ms.Count + (f.W != RefW || f.H != RefH ? " (picture is not " + RefW + "x" + RefH + ")" : ""));
        foreach (Mark m in ms)
            Console.WriteLine(string.Format(Inv, "  mark {0} box={1},{2}..{3},{4} dx={5:0.#} dy={6:0.#} dist={7:0.0} bearing={8:0}{9}",
                m.Kind, m.X0, m.Y0, m.X1, m.Y1, m.Dx, m.Dy, MarkDist(m), MarkBearing(m), m.Note == null ? "" : " (" + m.Note + ")"));
    }

    // ---------------------------------------------------------------- Known places and walked lines
    // places.txt next to the exe: named points, the straight lines between them that have been walked
    // without trouble, and boxes no straight line may cross. Routes are planned over the walked lines, since
    // a straight line nobody has walked may run into a wagon, a cliff or a fallen tree.
    sealed class Place { public string Id, Zone; public double X, Y, Tol; public bool Npc; }
    sealed class Link { public string A, B; public bool OneWay; }
    sealed class MapBox { public string Zone; public double X0, Y0, X1, Y1; }

    static Dictionary<string, Place> Places;
    static List<Place> PlaceOrder;
    static List<Link> Links;
    static List<MapBox> Blocks, NoArrows;
    static List<string> Zones;
    static Dictionary<string, string> ZoneText;
    static string CurZone;
    static double OffRoad = 3.0;    // cost factor of a straight line nobody has walked (step "offroad:")

    static string PlacesPath() { return Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "places.txt"); }

    static bool IdOk(string id)
    {
        if (id.Length == 0) return false;
        foreach (char c in id) if (c <= ' ' || c > '~' || c == '#' || c == '|' || c == ':' || c == ';') return false;
        return true;
    }

    static void LoadPlaces()
    {
        if (Places != null) return;
        Places = new Dictionary<string, Place>(); PlaceOrder = new List<Place>(); Links = new List<Link>();
        Blocks = new List<MapBox>(); NoArrows = new List<MapBox>(); Zones = new List<string>(); ZoneText = new Dictionary<string, string>();
        string path = PlacesPath();
        if (!File.Exists(path)) { Console.WriteLine("places: " + path + " not found"); return; }
        string[] lines = File.ReadAllLines(path, Encoding.UTF8);
        for (int ln = 0; ln < lines.Length; ln++)
        {
            string s = lines[ln];
            int hash = s.IndexOf('#'); if (hash >= 0) s = s.Substring(0, hash);
            string[] t = s.Split(new char[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
            if (t.Length == 0) continue;
            string why = ParsePlaceLine(t);
            if (why != null) Console.WriteLine("places: line " + (ln + 1) + " skipped: " + why);
        }
        // Links may name places defined further down, so they are checked once everything is read.
        for (int i = Links.Count - 1; i >= 0; i--)
        {
            Link k = Links[i];
            if (!Places.ContainsKey(k.A) || !Places.ContainsKey(k.B)) { Console.WriteLine("places: link " + k.A + " " + k.B + " skipped: unknown place"); Links.RemoveAt(i); }
        }
        // A badlink line may come before or after the link it cancels, so links are dropped only now.
        DropBadLinks();
    }

    // Links a walk failed on (records "badlink <a> <b> ..."); either direction. PlanRoute never sees them.
    static List<Link> BadLinks = new List<Link>();

    static bool IsBadLink(string a, string b)
    {
        foreach (Link k in BadLinks) if ((k.A == a && k.B == b) || (k.A == b && k.B == a)) return true;
        return false;
    }

    static void DropBadLinks()
    {
        for (int i = Links.Count - 1; i >= 0; i--)
            if (IsBadLink(Links[i].A, Links[i].B)) { Console.WriteLine("places: link " + Links[i].A + " " + Links[i].B + " not used: marked bad"); Links.RemoveAt(i); }
    }

    static bool TryNum(string s, out double v) { return double.TryParse(s, NumberStyles.Float, Inv, out v); }

    // One record of places.txt. Returns null when taken, else the reason it was skipped.
    static string ParsePlaceLine(string[] t)
    {
        string kw = t[0].ToLowerInvariant();
        if (kw == "zone")
        {
            if (t.Length < 2 || !IdOk(t[1])) return "zone needs an id";
            if (!Zones.Contains(t[1])) Zones.Add(t[1]);
            ZoneText[t[1]] = t.Length > 2 ? string.Join(" ", t, 2, t.Length - 2) : "";
            if (CurZone == null) CurZone = t[1];
            return null;
        }
        if (kw == "place" || kw == "npc")
        {
            Place p = new Place(); double x, y, tol = kw == "npc" ? 0.12 : 0.2;
            if (t.Length < 5 || t.Length > 6) return kw + " needs <id> <zone> <x> <y> [tol]";
            if (!IdOk(t[1]) || !IdOk(t[2])) return "bad id";
            if (!TryNum(t[3], out x) || !TryNum(t[4], out y) || (t.Length == 6 && !TryNum(t[5], out tol))) return "bad number";
            if (Places.ContainsKey(t[1])) return "duplicate id " + t[1];
            p.Id = t[1]; p.Zone = t[2]; p.X = x; p.Y = y; p.Tol = tol; p.Npc = kw == "npc";
            Places[p.Id] = p; PlaceOrder.Add(p);
            return null;
        }
        if (kw == "link")
        {
            if (t.Length < 3 || t.Length > 4 || (t.Length == 4 && t[3].ToLowerInvariant() != "oneway")) return "link needs <a> <b> [oneway]";
            Link k = new Link(); k.A = t[1]; k.B = t[2]; k.OneWay = t.Length == 4;
            Links.Add(k);
            return null;
        }
        if (kw == "badlink")
        {
            // badlink <a> <b> [date x y result ...]: the rest is only a note of when and where it failed.
            if (t.Length < 3) return "badlink needs <a> <b>";
            Link k = new Link(); k.A = t[1]; k.B = t[2];
            BadLinks.Add(k);
            return null;
        }
        if (kw == "block" || kw == "noarrow")
        {
            double a, b, c, d;
            if (t.Length != 6) return kw + " needs <zone> <x0> <y0> <x1> <y1>";
            if (!TryNum(t[2], out a) || !TryNum(t[3], out b) || !TryNum(t[4], out c) || !TryNum(t[5], out d)) return "bad number";
            MapBox m = new MapBox(); m.Zone = t[1];
            m.X0 = Math.Min(a, c); m.X1 = Math.Max(a, c); m.Y0 = Math.Min(b, d); m.Y1 = Math.Max(b, d);
            (kw == "block" ? Blocks : NoArrows).Add(m);
            return null;
        }
        return "unknown record " + t[0];
    }

    // SyncHeading: is the minimap arrow untrusted here? Boxes from places.txt for the current zone, or the
    // village box measured on 2026-11-12 when the file has none.
    static bool InNoArrowBox(double x, double y)
    {
        LoadPlaces();
        bool any = false;
        foreach (MapBox b in NoArrows)
        {
            if (b.Zone != CurZone) continue;
            any = true;
            if (x >= b.X0 && x <= b.X1 && y >= b.Y0 && y <= b.Y1) return true;
        }
        if (any) return false;
        return x >= 42.0 && x <= 44.3 && y >= 23.0 && y <= 25.0;
    }

    // Does the straight segment cross the box (Liang-Barsky clipping)? Scaling x does not change the answer,
    // so plain map numbers are used.
    static bool SegHitsBox(double x0, double y0, double x1, double y1, MapBox b)
    {
        double t0 = 0, t1 = 1, dx = x1 - x0, dy = y1 - y0;
        double[] p = new double[] { -dx, dx, -dy, dy };
        double[] q = new double[] { x0 - b.X0, b.X1 - x0, y0 - b.Y0, b.Y1 - y0 };
        for (int i = 0; i < 4; i++)
        {
            if (p[i] == 0) { if (q[i] < 0) return false; continue; }
            double r = q[i] / p[i];
            if (p[i] < 0) { if (r > t1) return false; if (r > t0) t0 = r; }
            else { if (r < t0) return false; if (r < t1) t1 = r; }
        }
        return true;
    }

    static bool SegBlocked(double x0, double y0, double x1, double y1)
    {
        foreach (MapBox b in Blocks) if (b.Zone == CurZone && SegHitsBox(x0, y0, x1, y1, b)) return true;
        return false;
    }

    // Distance (MapDist units) from a point to a segment.
    static double SegDist(double px, double py, double ax, double ay, double bx, double by)
    {
        double vx = (bx - ax) * MapAspect, vy = by - ay, wx = (px - ax) * MapAspect, wy = py - ay;
        double l2 = vx * vx + vy * vy, t = l2 > 0 ? (vx * wx + vy * wy) / l2 : 0;
        t = Math.Max(0, Math.Min(1, t));
        double ex = wx - t * vx, ey = wy - t * vy;
        return Math.Sqrt(ex * ex + ey * ey);
    }

    static bool LinkBlocked(HashSet<string> blocked, string a, string b)
    {
        return blocked != null && (blocked.Contains(a + "|" + b) || blocked.Contains(b + "|" + a));
    }

    // The places to walk through, in order, ending with the target; null when there is no way. Dijkstra from
    // the target over the walked lines, then the cheapest way onto that network from where the character
    // stands (an unwalked straight line costs OffRoad times its length). A key "*|<id>" in blockedLinks
    // forbids the straight off-road line to that place (WalkTo adds it when such a leg failed).
    static List<Place> PlanRoute(double px, double py, Place target, HashSet<string> blockedLinks, out string how)
    {
        how = "";
        LoadPlaces();
        if (target.Zone != CurZone) { how = "other zone: crossing is not implemented"; return null; }
        List<Place> nodes = new List<Place>();
        foreach (Place p in PlaceOrder) if (p.Zone == CurZone) nodes.Add(p);
        Dictionary<string, double> dist = new Dictionary<string, double>();
        Dictionary<string, string> next = new Dictionary<string, string>();
        HashSet<string> done = new HashSet<string>();
        dist[target.Id] = 0;
        while (true)
        {
            string u = null; double du = double.MaxValue;
            foreach (KeyValuePair<string, double> kv in dist) if (!done.Contains(kv.Key) && kv.Value < du) { du = kv.Value; u = kv.Key; }
            if (u == null) break;
            done.Add(u);
            Place pu = Places[u];
            foreach (Link k in Links)
            {
                // Walking v -> u along the link: allowed when the link is two-way or runs v -> u.
                string v = null;
                if (k.B == u) v = k.A;
                else if (k.A == u && !k.OneWay) v = k.B;
                if (v == null || done.Contains(v) || LinkBlocked(blockedLinks, k.A, k.B)) continue;
                Place pv = Places[v];
                if (pv.Zone != CurZone) continue;
                double nd = du + MapDist(pv.X, pv.Y, pu.X, pu.Y);
                double old;
                if (!dist.TryGetValue(v, out old) || nd < old) { dist[v] = nd; next[v] = u; }
            }
        }
        // Entry onto the network.
        string bestId = null; double bestCost = double.MaxValue; string bestHow = null;
        foreach (Place n in nodes)
        {
            double dn;
            if (!dist.TryGetValue(n.Id, out dn)) continue;
            if (blockedLinks != null && blockedLinks.Contains("*|" + n.Id)) continue;
            if (SegBlocked(px, py, n.X, n.Y)) continue;
            double c = OffRoad * MapDist(px, py, n.X, n.Y) + dn;
            if (c < bestCost) { bestCost = c; bestId = n.Id; bestHow = n.Id == target.Id ? "direct" : "enter at " + n.Id; }
        }
        // Already standing on a walked line: its two ends cost only their plain distance.
        foreach (Link k in Links)
        {
            if (LinkBlocked(blockedLinks, k.A, k.B)) continue;
            Place a = Places[k.A], b = Places[k.B];
            if (a.Zone != CurZone || b.Zone != CurZone) continue;
            if (SegDist(px, py, a.X, a.Y, b.X, b.Y) > 0.15) continue;
            foreach (Place n in new Place[] { a, b })
            {
                if (k.OneWay && n == a) continue;       // a one-way line is not walked backwards
                double dn;
                if (!dist.TryGetValue(n.Id, out dn)) continue;
                double c = MapDist(px, py, n.X, n.Y) + dn;
                if (c < bestCost) { bestCost = c; bestId = n.Id; bestHow = "on link " + k.A + "-" + k.B; }
            }
        }
        // (The direct line pos -> target is the entry candidate n = target above, with dist 0: "direct".)
        if (bestId == null) { how = "no way onto the walked lines (blocked or unconnected)"; return null; }
        how = bestHow;
        List<Place> route = new List<Place>();
        string cur = bestId;
        route.Add(Places[cur]);
        while (cur != target.Id) { cur = next[cur]; route.Add(Places[cur]); }
        return route;
    }

    static void PrintPlaces()
    {
        LoadPlaces();
        int np = 0, nn = 0;
        foreach (Place p in PlaceOrder) { if (p.Npc) nn++; else np++; }
        Console.WriteLine("places file=" + PlacesPath() + " zones=" + Zones.Count + " places=" + np + " npcs=" + nn + " links=" + Links.Count + " badlinks=" + BadLinks.Count + " blocks=" + Blocks.Count + " noarrow=" + NoArrows.Count);
        foreach (string z in Zones) Console.WriteLine("  zone " + z + (z == CurZone ? " (current)" : "") + " " + ZoneText[z]);
        if (CurZone == null) Console.WriteLine("  no current zone");
        double x, y;
        if (!ReadPos(out x, out y)) { Console.WriteLine("  pos unreadable"); return; }
        Console.WriteLine("  pos " + x.ToString(Inv) + "," + y.ToString(Inv));
        List<Place> near = new List<Place>();
        foreach (Place p in PlaceOrder) if (p.Zone == CurZone) near.Add(p);
        near.Sort(delegate(Place a, Place b) { return MapDist(x, y, a.X, a.Y).CompareTo(MapDist(x, y, b.X, b.Y)); });
        for (int i = 0; i < near.Count && i < 5; i++)
            Console.WriteLine(string.Format(Inv, "  near {0} {1} {2},{3} dist={4:0.00}", near[i].Npc ? "npc" : "place", near[i].Id, near[i].X, near[i].Y, MapDist(x, y, near[i].X, near[i].Y)));
    }

    static void PrintRoute(string id)
    {
        LoadPlaces();
        Place t;
        if (!Places.TryGetValue(id, out t)) { Console.WriteLine("route: unknown place " + id); return; }
        double x, y;
        if (!ReadPos(out x, out y)) { Console.WriteLine("route: position unreadable"); return; }
        string how;
        List<Place> r = PlanRoute(x, y, t, null, out how);
        if (r == null) { Console.WriteLine("route to " + id + ": none (" + how + ")"); return; }
        Console.WriteLine("route to " + id + " from " + x.ToString(Inv) + "," + y.ToString(Inv) + ": " + how + ", " + r.Count + " legs");
        double total = 0, lx = x, ly = y;
        foreach (Place p in r)
        {
            total += MapDist(lx, ly, p.X, p.Y); lx = p.X; ly = p.Y;
            Console.WriteLine(string.Format(Inv, "  leg {0} {1},{2} tol={3} total={4:0.00}", p.Id, p.X, p.Y, p.Tol, total));
        }
    }

    // Append one line to places.txt, starting on a fresh line.
    static void AppendPlacesLine(string line)
    {
        string path = PlacesPath();
        string pre = "";
        if (File.Exists(path))
        {
            byte[] all = File.ReadAllBytes(path);
            if (all.Length > 0 && all[all.Length - 1] != (byte)'\n') pre = "\n";
        }
        File.AppendAllText(path, pre + line + "\n", new UTF8Encoding(false));
    }

    static void AddPlace(string id, bool npc)
    {
        LoadPlaces();
        if (!IdOk(id)) { Console.WriteLine("addplace: bad id " + id); return; }
        if (Places.ContainsKey(id)) { Console.WriteLine("addplace: " + id + " already exists"); return; }
        if (CurZone == null) { Console.WriteLine("addplace: no zone in places.txt"); return; }
        double x, y;
        if (!ReadPos(out x, out y)) { Console.WriteLine("addplace: position unreadable"); return; }
        Place p = new Place(); p.Id = id; p.Zone = CurZone; p.X = x; p.Y = y; p.Tol = npc ? 0.12 : 0.2; p.Npc = npc;
        string line = (npc ? "npc " : "place ") + id + " " + CurZone + " " + x.ToString(Inv) + " " + y.ToString(Inv) + " " + p.Tol.ToString(Inv);
        AppendPlacesLine(line);
        Places[id] = p; PlaceOrder.Add(p);
        Console.WriteLine("addplace: " + line);
    }

    static void AddLink(string a, string b)
    {
        LoadPlaces();
        if (!Places.ContainsKey(a) || !Places.ContainsKey(b)) { Console.WriteLine("addlink: unknown place " + (Places.ContainsKey(a) ? b : a)); return; }
        AppendPlacesLine("link " + a + " " + b);
        Link k = new Link(); k.A = a; k.B = b; Links.Add(k);
        Console.WriteLine("addlink: link " + a + " " + b);
    }

    // Result of the last GoTo, so that WalkTo can tell why GoLeg gave up.
    static string LastGoToResult = "";

    // Walk the planned route to a named place. A leg that fails is taken out and the route planned again
    // from where the character stands (at most 3 times).
    static string WalkTo(string id, string key)
    {
        Stopwatch sw = Stopwatch.StartNew();
        LoadPlaces();
        int legs = 0, replans = 0;
        string result;
        double px = 0, py = 0;
        Place t;
        if (!Places.TryGetValue(id, out t)) result = "unknown_place";
        else if (!ReadPos(out px, out py)) result = "nopos";
        else
        {
            HashSet<string> blocked = new HashSet<string>();
            Place lastReached = null;       // last place of the route arrived at in this run
            string oldFight = FightKey;
            if (FightKey == null) FightKey = key;     // GoLeg fights back when attacked, as in a hunt
            result = "route_failed";
            try
            {
                while (true)
                {
                    string how;
                    List<Place> plan = PlanRoute(px, py, t, blocked, out how);
                    if (plan == null) { Console.WriteLine("  walkto: no route (" + how + ")"); result = replans == 0 ? "no_route" : "route_failed"; break; }
                    StringBuilder sb = new StringBuilder();
                    foreach (Place p in plan) sb.Append(' ').Append(p.Id);
                    Console.WriteLine("  walkto plan " + how + ":" + sb.ToString());
                    // When on a walked line the first leg follows that line; else it is an off-road line.
                    string from = how.StartsWith("on link ") ? "?" : null;
                    string failFrom = null, failTo = null;
                    double lx = px, ly = py;    // where the next leg starts (last read position, else the last leg's end)
                    for (int i = 0; i < plan.Count; i++)
                    {
                        Place p = plan[i];
                        double cx, cy;
                        if (ReadPos(out cx, out cy)) { lx = cx; ly = cy; }
                        // Time budget from the leg length: 0.14 map units per second is a slow run; allow 2.5
                        // times that plus 6 s. A leg that takes much longer is stuck, and a second long try only
                        // wanders further (2026-11-12: 45 s on a 0.5 leg, then a dead end).
                        int budget = Math.Min(45000, 6000 + (int)(MapDist(lx, ly, p.X, p.Y) / 0.14 * 2500));
                        if (GoLegEx(p.X, p.Y, p.Tol, budget, 0)) { legs++; from = p.Id; lastReached = p; lx = p.X; ly = p.Y; continue; }
                        failFrom = from; failTo = p.Id; break;
                    }
                    if (failTo == null) { result = "arrived"; break; }
                    if (Read(Grab()).Php == 0) { result = "dead"; break; }
                    if (LastGoToResult == "notexpected") { result = "notexpected"; break; }
                    {
                        double fx, fy;
                        bool fok = ReadPos(out fx, out fy);
                        string fpos = fok ? fx.ToString(Inv) + "," + fy.ToString(Inv) : "?,?";
                        Console.WriteLine("  walkto: leg " + (failFrom == null ? "start" : failFrom == "?" ? "onlink" : failFrom) + " -> " + failTo + " failed (" + LastGoToResult + ") at " + fpos);
                        // A real link between two places (not the off-road first leg, not the leg along the link
                        // the character happened to stand on): never plan over it again, in this run or later.
                        if (failFrom != null && failFrom != "?")
                        {
                            Link bad = new Link(); bad.A = failFrom; bad.B = failTo;
                            BadLinks.Add(bad); DropBadLinks();
                            string bl = "badlink " + failFrom + " " + failTo + " " + DateTime.Now.ToString("yyyy-MM-dd", Inv) + " " +
                                        (fok ? fx.ToString(Inv) + " " + fy.ToString(Inv) : "? ?") + " " + (LastGoToResult.Length > 0 ? LastGoToResult : "?");
                            try { AppendPlacesLine(bl); Console.WriteLine("  walkto: appended \"" + bl + "\" to places.txt"); }
                            catch (Exception e) { Console.WriteLine("  walkto: could not append to places.txt: " + e.Message); }
                        }
                    }
                    if (++replans > 3) { replans--; result = "route_failed"; break; }
                    // Back to the last place reached in this run: a known spot on the walked lines, instead of
                    // wherever the detours of the failed leg ended (a dead end on 2026-11-12).
                    if (lastReached != null)
                    {
                        Console.WriteLine("  walkto: back to " + lastReached.Id);
                        GoLegEx(lastReached.X, lastReached.Y, Math.Max(lastReached.Tol, 0.2), 15000, 0);
                        if (Read(Grab()).Php == 0) { result = "dead"; break; }
                    }
                    // Leave out what was just tried: the link, or the straight line to the entry place.
                    string key2 = failFrom == null || failFrom == "?" ? "*|" + failTo : failFrom + "|" + failTo;
                    if (failFrom == "?")
                    {
                        // Entered on a link: block the link the character stood on toward that end as well.
                        string lk = how.Substring("on link ".Length);
                        foreach (Link k in Links) if (k.A + "-" + k.B == lk) { blocked.Add(k.A + "|" + k.B); break; }
                    }
                    blocked.Add(key2);
                    Console.WriteLine("  walkto: leg to " + failTo + " failed, planning again without " + key2);
                    if (!ReadPos(out px, out py)) { result = "nopos"; break; }
                }
            }
            finally { FightKey = oldFight; }
            double qx, qy;
            if (ReadPos(out qx, out qy)) { px = qx; py = qy; }
        }
        Console.WriteLine("walkto result=" + result + " place=" + id + " pos=" + px.ToString(Inv) + "," + py.ToString(Inv) + " legs=" + legs + " replans=" + replans + " ms=" + sw.ElapsedMilliseconds);
        return result;
    }

    // ---------------------------------------------------------------- Trail recorder (sends nothing)
    // Records where the account owner walks (trail.csv, to learn walkable routes) and saves full-size
    // pictures of the NPC windows they open by hand (to calibrate quest dialog handling later). Like Observe
    // it only takes screenshots and writes files.
    static Frame ToFrame(Bitmap bmp)
    {
        Frame f = new Frame(); f.W = bmp.Width; f.H = bmp.Height; f.Px = new int[f.W * f.H];
        BitmapData d = bmp.LockBits(new Rectangle(0, 0, f.W, f.H), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
        try { Marshal.Copy(d.Scan0, f.Px, 0, f.Px.Length); } finally { bmp.UnlockBits(d); }
        return f;
    }

    // Coarse sample of the NPC window area (every 6th reference pixel), to see when its content changed.
    static int[] WinGrid(Frame f)
    {
        List<int> v = new List<int>();
        for (int y = 150; y <= 770; y += 6)
            for (int x = 20; x <= 440; x += 6)
            {
                int c = f.At(f.SX(x), f.SY(y));
                v.Add((c >> 16) & 255); v.Add((c >> 8) & 255); v.Add(c & 255);
            }
        return v.ToArray();
    }

    static double GridDiff(int[] a, int[] b)
    {
        if (a == null || b == null || a.Length != b.Length) return 999;
        long s = 0;
        for (int i = 0; i < a.Length; i++) s += Math.Abs(a[i] - b[i]);
        return (double)s / a.Length;
    }

    static string MarksText(Frame f)
    {
        StringBuilder sb = new StringBuilder();
        foreach (Mark m in FindMarks(f))
        {
            if (sb.Length > 0) sb.Append('|');
            sb.Append(m.Kind).Append('@').Append(m.Dx.ToString("0.#", Inv)).Append('/').Append(m.Dy.ToString("0.#", Inv));
        }
        return sb.ToString();
    }

    static void Trail(int secs, int shotMs)
    {
        string path = Path.Combine(OutDir, "trail.csv");
        Stopwatch sw = Stopwatch.StartNew();
        int passes = 0, rows = 0, pngs = 0, jpgs = 0;
        long lastRow = -99999, lastPng = -99999, nextShot = 0;
        string lastPos = null; int lastComb = -1; bool lastWin = false;
        int[] savedGrid = null;
        StreamWriter w = new StreamWriter(path, false);
        try
        {
            w.WriteLine("ms,x,y,heading,php,combat,window,merchant,marks");
            while (sw.ElapsedMilliseconds < secs * 1000L)
            {
                long t0 = sw.ElapsedMilliseconds;
                Frame f = Grab();
                long ms = sw.ElapsedMilliseconds;
                passes++;
                double px, py, hd;
                string pos = ReadPos(f, out px, out py) ? px.ToString(Inv) + "," + py.ToString(Inv) : ",";
                int comb = InCombat(f) ? 1 : 0;
                bool win = CloseButtonShown(f);
                if (rows == 0 || pos != lastPos || comb != lastComb || win != lastWin || ms - lastRow >= 5000)
                {
                    StringBuilder l = new StringBuilder();
                    l.Append(ms).Append(',').Append(pos).Append(',');
                    if (ReadHeading(f, out hd)) l.Append(hd.ToString("0", Inv));
                    l.Append(',').Append(Read(f).Php).Append(',').Append(comb).Append(',').Append(win ? 1 : 0).Append(',')
                     .Append(MerchantOpen(f) ? 1 : 0).Append(',').Append(MarksText(f));
                    w.WriteLine(l.ToString());
                    rows++; lastRow = ms; lastPos = pos; lastComb = comb;
                    if (rows % 5 == 0) w.Flush();
                }
                if (win && pngs < 60)
                {
                    bool save = false; string why = "";
                    if (!lastWin) { Thread.Sleep(300); save = true; why = "opened"; }      // let the window finish drawing
                    else if (ms - lastPng >= 600)
                    {
                        double dd = GridDiff(WinGrid(f), savedGrid);
                        if (dd > 6) { save = true; why = "changed diff=" + dd.ToString("0.0", Inv); }
                    }
                    if (save)
                    {
                        long sms = sw.ElapsedMilliseconds;
                        string file = "trail_win_" + sms.ToString("000000", Inv) + ".png";
                        using (Bitmap full = GrabBitmap())
                        {
                            full.Save(PathOf(file), ImageFormat.Png);
                            savedGrid = WinGrid(ToFrame(full));
                        }
                        pngs++; lastPng = sw.ElapsedMilliseconds;
                        Console.WriteLine("trail: saved " + file + " (" + why + ")");
                    }
                }
                lastWin = win;
                if (shotMs > 0 && ms >= nextShot)
                {
                    Shot("trail_" + ms.ToString("000000", Inv) + ".jpg", 0, 0, 1, 1, MaxW); jpgs++;
                    nextShot = ms + shotMs;
                }
                long left = 150 - (sw.ElapsedMilliseconds - t0);
                if (left > 0) Thread.Sleep((int)left);
            }
        }
        finally { w.Close(); }
        Console.WriteLine("trail: passes=" + passes + " rows=" + rows + " pngs=" + pngs + " jpgs=" + jpgs + " " + path);
    }

    // ---------------------------------------------------------------- Trail to route (offline)
    // Turns a recorded trail into place and link lines for places.txt: drop repeats, split at jumps (a
    // misread or another map), and keep only the corners (Douglas-Peucker in MapDist space).
    static void TrailRoute(string file, double tol)
    {
        LoadPlaces();
        string zone = CurZone ?? "zone_unknown";
        string[] lines = File.ReadAllLines(PathOf(file));
        if (lines.Length == 0) { Console.WriteLine("trailroute: " + file + " is empty"); return; }
        string[] head = lines[0].Split(',');
        int ix = Array.IndexOf(head, "x"), iy = Array.IndexOf(head, "y");
        if (ix < 0 || iy < 0) { ix = Array.IndexOf(head, "pos_x"); iy = Array.IndexOf(head, "pos_y"); }
        if (ix < 0 || iy < 0) { Console.WriteLine("trailroute: no x,y or pos_x,pos_y columns in " + file); return; }
        int raw = 0;
        List<List<double[]>> pieces = new List<List<double[]>>();
        List<double[]> cur = null;
        for (int i = 1; i < lines.Length; i++)
        {
            string[] c = lines[i].Split(',');
            if (c.Length <= Math.Max(ix, iy)) continue;
            double x, y;
            if (!TryNum(c[ix], out x) || !TryNum(c[iy], out y)) continue;
            raw++;
            if (cur != null && cur.Count > 0)
            {
                double[] last = cur[cur.Count - 1];
                if (last[0] == x && last[1] == y) continue;
                if (MapDist(last[0], last[1], x, y) > 1.5) cur = null;
            }
            if (cur == null) { cur = new List<double[]>(); pieces.Add(cur); }
            cur.Add(new double[] { x, y });
        }
        StringBuilder sb = new StringBuilder();
        sb.Append("# from ").Append(file).Append(", tolerance ").Append(tol.ToString(Inv)).Append('\n');
        int n = 0;
        foreach (List<double[]> pc in pieces)
        {
            List<double[]> keep = Simplify(pc, tol);
            int first = n + 1;
            foreach (double[] p in keep)
            {
                n++;
                sb.Append("place t").Append(n).Append(' ').Append(zone).Append(' ').Append(p[0].ToString(Inv)).Append(' ').Append(p[1].ToString(Inv)).Append(" 0.2\n");
            }
            for (int k = first; k < n; k++) sb.Append("link t").Append(k).Append(" t").Append(k + 1).Append('\n');
        }
        string outPath = Path.Combine(OutDir, "trail_route.txt");
        File.WriteAllText(outPath, sb.ToString(), new UTF8Encoding(false));
        Console.WriteLine("trailroute: raw_points=" + raw + " pieces=" + pieces.Count + " places=" + n + " -> " + outPath);
    }

    // Douglas-Peucker without recursion (a long trail would nest deep).
    static List<double[]> Simplify(List<double[]> pts, double tol)
    {
        int n = pts.Count;
        if (n <= 2) return new List<double[]>(pts);
        bool[] keep = new bool[n]; keep[0] = true; keep[n - 1] = true;
        Stack<int[]> st = new Stack<int[]>();
        st.Push(new int[] { 0, n - 1 });
        while (st.Count > 0)
        {
            int[] r = st.Pop();
            int a = r[0], b = r[1], bi = -1; double bd = -1;
            for (int i = a + 1; i < b; i++)
            {
                double d = SegDist(pts[i][0], pts[i][1], pts[a][0], pts[a][1], pts[b][0], pts[b][1]);
                if (d > bd) { bd = d; bi = i; }
            }
            if (bi >= 0 && bd > tol) { keep[bi] = true; st.Push(new int[] { a, bi }); st.Push(new int[] { bi, b }); }
        }
        List<double[]> o = new List<double[]>();
        for (int i = 0; i < n; i++) if (keep[i]) o.Add(pts[i]);
        return o;
    }

    // ---------------------------------------------------------------- Walk toward a minimap mark
    // Closed loop on the picture: run, and turn so that the mark moves toward the minimap centre. Needs no
    // map coordinates, so it also works where places.txt knows nothing.
    // kind: '?', '!' or 'a' (any). Returns: arrived | nomark | lost | stuck | attacked | notexpected | timeout
    static Mark NearestMark(List<Mark> ms, char kind, double fx, double fy, double maxPx)
    {
        Mark best = null; double bd = maxPx;
        foreach (Mark m in ms)
        {
            if (!MarkKindOk(m, kind)) continue;
            double d = Math.Sqrt((m.Dx - fx) * (m.Dx - fx) + (m.Dy - fy) * (m.Dy - fy));
            if (d <= bd) { bd = d; best = m; }
        }
        return best;
    }

    static string GoMark(char kind, int maxMs)
    {
        Stopwatch sw = Stopwatch.StartNew();
        string result = "timeout";
        int turns = 0, stuck = 0, miss = 0, combatPasses = 0, goHp = -1;
        Mark m0 = NearestMark(FindMarks(Grab()), kind, 0, 0, 1e9);
        double lastDx = 0, lastDy = 0, lastDist = -1;
        if (m0 == null) result = "nomark";
        else
        {
            lastDx = m0.Dx; lastDy = m0.Dy; lastDist = MarkDist(m0);
            double[] detour = new double[] { 70, -70, 115, -115, 155, -155 };
            bool headingOk = false, anchorSet = false, reacquire = false;
            double ancDx = 0, ancDy = 0, sDx = lastDx, sDy = lastDy;
            long lastMove = 0, lastSteer = -1000;
            if (lastDist <= MarkArrivePx) result = "arrived";
            else
            {
                Down(KeyForward);
                try
                {
                    while (sw.ElapsedMilliseconds < maxMs)
                    {
                        Thread.Sleep(100);
                        long now = sw.ElapsedMilliseconds;
                        Frame gf = Grab();
                        // The same guards as GoTo: another character or interface stops the walk; the options
                        // panel means the account owner is using the game.
                        if (!OptionsOpen(gf) && !ExpectedCharacter(gf))
                        {
                            Up(KeyForward);
                            bool back = false;
                            while (sw.ElapsedMilliseconds - now < 800)
                            {
                                Thread.Sleep(150);
                                if (ExpectedCharacter(Grab())) { back = true; break; }
                            }
                            if (!back) { result = "notexpected"; break; }
                            Down(KeyForward);
                            lastMove = sw.ElapsedMilliseconds; maxMs += (int)(sw.ElapsedMilliseconds - now);
                            continue;
                        }
                        // Walking does not fight back: stop at the first hit or when the combat mark shows.
                        int hpNow = Read(gf).Php;
                        if (goHp < 0 || hpNow > goHp) goHp = hpNow;
                        if (hpNow > 0 && hpNow < goHp - 4) { result = "attacked"; break; }
                        if (InCombat(gf)) { if (++combatPasses >= 2) { result = "attacked"; break; } } else combatPasses = 0;
                        if (OptionsOpen(gf))
                        {
                            Up(KeyForward);
                            Console.WriteLine("  options panel is open: standing still");
                            for (int w = 0; w < 600 && OptionsOpen(Grab()); w++) Thread.Sleep(1000);
                            Down(KeyForward);
                            lastMove = sw.ElapsedMilliseconds; maxMs += (int)(sw.ElapsedMilliseconds - now);
                            continue;
                        }
                        // Follow the mark nearest to where it was last seen, so that another mark cannot take over.
                        Mark m = NearestMark(FindMarks(gf), kind, lastDx, lastDy, reacquire ? 1e9 : 14);
                        if (m == null)
                        {
                            // The player arrow covers a mark right at the centre.
                            if (++miss >= 10) { result = lastDist <= 12 ? "arrived" : "lost"; break; }
                            continue;
                        }
                        miss = 0; reacquire = false;
                        double dx = m.Dx, dy = m.Dy, dist = MarkDist(m);
                        lastDx = dx; lastDy = dy; lastDist = dist;
                        if (dist <= MarkArrivePx) { result = "arrived"; break; }
                        if (Math.Abs(dx - sDx) >= 1 || Math.Abs(dy - sDy) >= 1) { sDx = dx; sDy = dy; lastMove = now; }
                        else if (now - lastMove > 1800)
                        {
                            if (++stuck > detour.Length) { result = "stuck"; break; }
                            Up(KeyForward);
                            Hold("S", 800);
                            double brg = Math.Atan2(dy, dx) * 180 / Math.PI;
                            if (SyncHeading() || (headingOk && HeadingKnown && HeadingDrift <= 200)) FaceBearing(brg + detour[stuck - 1]);
                            else Hold("RIGHT", 500);
                            Down(KeyForward);
                            Thread.Sleep(1300 + 400 * stuck);
                            anchorSet = false; reacquire = true;    // the mark may have moved far during the detour
                            lastMove = sw.ElapsedMilliseconds;
                            continue;
                        }
                        // Heading: the minimap arrow when it can be read; else from the way the mark moved (it
                        // moves opposite to the character). Turns made since then are already in HeadingDeg (Up()).
                        if (SyncHeading()) { headingOk = true; ancDx = dx; ancDy = dy; anchorSet = true; }
                        else if (!anchorSet) { ancDx = dx; ancDy = dy; anchorSet = true; }
                        else
                        {
                            double mx = dx - ancDx, my = dy - ancDy;
                            if (Math.Sqrt(mx * mx + my * my) >= 6)
                            {
                                HeadingDeg = Math.Atan2(-my, -mx) * 180 / Math.PI; HeadingKnown = true; HeadingDrift = 0;
                                headingOk = true; ancDx = dx; ancDy = dy;
                            }
                        }
                        // Close to the centre the bearing jumps about (whole pixels): no steering there.
                        if (!headingOk || dist <= 10 || now - lastSteer < 250) continue;
                        double err = NormDeg(Math.Atan2(dy, dx) * 180 / Math.PI - HeadingDeg);
                        if (Math.Abs(err) > 12)
                        {
                            int ms = (int)Math.Min(1000, Math.Abs(err) / TurnDegPerMs);
                            bool big = Math.Abs(err) > 100;
                            if (big) Up(KeyForward);
                            Hold(err > 0 ? "RIGHT" : "LEFT", ms);
                            if (big) Down(KeyForward);
                            turns++; lastSteer = sw.ElapsedMilliseconds;
                            anchorSet = false;      // the next motion fix starts after the turn
                            lastMove = sw.ElapsedMilliseconds;
                        }
                    }
                }
                finally { Up(KeyForward); }
            }
        }
        double px, py;
        string pos = ReadPos(out px, out py) ? px.ToString(Inv) + "," + py.ToString(Inv) : "?";
        Console.WriteLine("gomark result=" + result + " dist_px=" + (lastDist < 0 ? "?" : lastDist.ToString("0.0", Inv)) + " pos=" + pos + " ms=" + sw.ElapsedMilliseconds + " turns=" + turns);
        return result;
    }

    // ---------------------------------------------------------------- Opening an NPC's window
    // The scan of SellJunk, without the selling: press the interact key, turning about 20 degrees between
    // tries, until an NPC window shows. The window is left open for what comes next (quest dialogs) unless
    // asked to close it. Never presses ESC.
    static int TalkShots;

    static bool CloseNpcWindow()
    {
        for (int k = 0; k < 3 && CloseButtonShown(Grab()); k++) { Click(0.178, 0.118, false); Thread.Sleep(500); }
        MouseMsg(0x0200, 0.5, 0.3, 0);
        return !CloseButtonShown(Grab());
    }

    // An addon sells the grey items one after another when a merchant window opens: on 2026-11-12, 11 bag
    // slots were free after 1.2 s and the other 14 only seconds later, so a window closed after a fixed
    // second cut the sale short. Wait until the free-slot number on the bag button stops changing.
    static void WaitBagSettled(int maxMs)
    {
        Stopwatch sw = Stopwatch.StartNew();
        int first = BagFree(Grab()), last = first;
        long lastChange = 0;
        while (sw.ElapsedMilliseconds < maxMs)
        {
            Thread.Sleep(300);
            int v = BagFree(Grab());
            // An unreadable reading (negative) is not a change.
            if (v >= 0)
            {
                if (first < 0) { first = v; last = v; lastChange = sw.ElapsedMilliseconds; }
                else if (v != last) { last = v; lastChange = sw.ElapsedMilliseconds; }
            }
            // With no readable number at all, give the sale a fixed 5 s instead of 1.5 s of "no change".
            if (first >= 0 ? sw.ElapsedMilliseconds - lastChange >= 1500 : sw.ElapsedMilliseconds >= Math.Min(maxMs, 5000)) break;
        }
        Console.WriteLine("  bag free " + (first < 0 ? "?" : first.ToString(Inv)) + " -> " + (last < 0 ? "?" : last.ToString(Inv)) + " after " + sw.ElapsedMilliseconds + " ms");
    }

    // Friendly NPCs in the 3D view, found by their green name label (pure green text, 00FF00 at the core,
    // anti-aliased edges down to about 099B0D). Measured on merchant_open.png (2026-11-12): the vendor's
    // two-line label is one cluster of 793 pixels at x 918..1010, y 526..553, and a right click 80 px below
    // the label's bottom edge hit her body.
    sealed class NpcLabel { public int X0, Y0, X1, Y1, N; public double Cx; }

    static List<NpcLabel> FindNpcLabels(Frame f)
    {
        List<NpcLabel> res = new List<NpcLabel>();
        if (f.W != RefW || f.H != RefH) return res;
        // The 3D view without the quest tracker (right), chat (bottom left), unit frames and action bar; the
        // minimap (radius 135 round 2212, 197) is right of this box.
        const int SX0 = 300, SX1 = 2040, SY0 = 100, SY1 = 830;
        int w = SX1 - SX0 + 1, h = SY1 - SY0 + 1;
        int[] id = new int[w * h];      // 0 = no hit, else hit index + 1
        List<int> hx = new List<int>(), hy = new List<int>();
        for (int y = SY0; y <= SY1; y++)
            for (int x = SX0; x <= SX1; x++)
            {
                int c = f.Px[y * f.W + x];
                int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                if (g >= 170 && r <= 110 && b <= 110 && g - Math.Max(r, b) >= 90)
                {
                    hx.Add(x); hy.Add(y); id[(y - SY0) * w + (x - SX0)] = hx.Count;
                }
            }
        // A view flooded with bright green (not labels) would only make the clustering slow.
        if (hx.Count == 0 || hx.Count > 150000) return res;
        // Pixels within 7 px horizontally and 5 px vertically belong together (union-find).
        int[] par = new int[hx.Count];
        for (int i = 0; i < par.Length; i++) par[i] = i;
        for (int i = 0; i < hx.Count; i++)
            for (int dy = 0; dy <= 5; dy++)
            {
                int yy = hy[i] + dy;
                if (yy > SY1) break;
                for (int dx = -7; dx <= 7; dx++)
                {
                    if (dy == 0 && dx <= 0) continue;
                    int xx = hx[i] + dx;
                    if (xx < SX0 || xx > SX1) continue;
                    int j = id[(yy - SY0) * w + (xx - SX0)] - 1;
                    if (j < 0) continue;
                    int ra = LabelRoot(par, i), rb = LabelRoot(par, j);
                    if (ra != rb) par[ra] = rb;
                }
            }
        Dictionary<int, NpcLabel> byRoot = new Dictionary<int, NpcLabel>();
        List<NpcLabel> cl = new List<NpcLabel>();
        for (int i = 0; i < hx.Count; i++)
        {
            int rt = LabelRoot(par, i);
            NpcLabel l;
            if (!byRoot.TryGetValue(rt, out l))
            {
                l = new NpcLabel(); l.X0 = l.X1 = hx[i]; l.Y0 = l.Y1 = hy[i];
                byRoot[rt] = l; cl.Add(l);
            }
            l.X0 = Math.Min(l.X0, hx[i]); l.X1 = Math.Max(l.X1, hx[i]);
            l.Y0 = Math.Min(l.Y0, hy[i]); l.Y1 = Math.Max(l.Y1, hy[i]);
            l.N++; l.Cx += hx[i];       // sum for now, mean below
        }
        // Words of one name can be further apart than 7 px: the second NPC of merchant_open.png came out as
        // three pieces (gaps of 10 and 12 px in its name line). Join boxes that nearly touch.
        bool merged = true;
        while (merged)
        {
            merged = false;
            for (int i = 0; i < cl.Count && !merged; i++)
                for (int j = i + 1; j < cl.Count && !merged; j++)
                {
                    NpcLabel a = cl[i], b = cl[j];
                    int hgap = Math.Max(a.X0, b.X0) - Math.Min(a.X1, b.X1) - 1;
                    int vgap = Math.Max(a.Y0, b.Y0) - Math.Min(a.Y1, b.Y1) - 1;
                    if (hgap > 16 || vgap > 5) continue;
                    a.X0 = Math.Min(a.X0, b.X0); a.X1 = Math.Max(a.X1, b.X1);
                    a.Y0 = Math.Min(a.Y0, b.Y0); a.Y1 = Math.Max(a.Y1, b.Y1);
                    a.N += b.N; a.Cx += b.Cx;
                    cl.RemoveAt(j); merged = true;
                }
        }
        foreach (NpcLabel l in cl)
        {
            int lw = l.X1 - l.X0 + 1, lh = l.Y1 - l.Y0 + 1;
            if (l.N < 120 || lw < 40 || lw > 420 || lh < 8 || lh > 60) continue;
            l.Cx = l.Cx / l.N;
            res.Add(l);
        }
        // Nearest first: the character stands at about (1185, 740) with the camera behind it, and an NPC
        // next to it has its label about 100 px above that.
        res.Sort(delegate(NpcLabel a, NpcLabel b) { return LabelDist(a).CompareTo(LabelDist(b)); });
        return res;
    }

    static int LabelRoot(int[] par, int i)
    {
        while (par[i] != i) { par[i] = par[par[i]]; i = par[i]; }
        return i;
    }

    static double LabelDist(NpcLabel l) { double dx = l.Cx - 1185, dy = l.Y1 - 640; return Math.Sqrt(dx * dx + dy * dy); }

    // Where ClickNpc right-clicks, below the label's bottom edge, in the order tried.
    static readonly int[] NpcClickOffsets = new int[] { 80, 50, 120 };

    static void PrintNpcLabels(Frame f)
    {
        List<NpcLabel> ls = FindNpcLabels(f);
        Console.WriteLine("npclabels count=" + ls.Count + (f.W != RefW || f.H != RefH ? " (picture is not " + RefW + "x" + RefH + ")" : ""));
        for (int i = 0; i < ls.Count; i++)
        {
            NpcLabel l = ls[i];
            StringBuilder sb = new StringBuilder();
            foreach (int off in NpcClickOffsets)
            {
                int cy = l.Y1 + off;
                sb.Append(' ').Append((int)Math.Round(l.Cx)).Append(',').Append(cy);
                if (cy < 100 || cy > 900) sb.Append("(skipped)");
            }
            Console.WriteLine(string.Format(Inv, "  label {0} box={1},{2}..{3},{4} n={5} cx={6:0} click:{7}", i, l.X0, l.Y0, l.X1, l.Y1, l.N, l.Cx, sb.ToString()));
        }
    }

    // ---- One NPC by its label (steps savenpclabel, clicklabel). Five vendors stand together in the
    // village; the interact key does nothing on one who is not targeted, and the nearest label is not
    // always his. The label is drawn smaller further away (99x30 px at the counter, 85x26 a few yards
    // further), so its green ink (both lines) is compared after scaling: the ink's tight box is divided into
    // a 48 x 16 grid, each cell holding its share of ink, and score = sum of min / sum of max over the cells
    // (1.00 = the same). Measured: the weapon merchant 0.70-1.00 on four frames; the four other labels in
    // the village 0.09-0.38; another weapon merchant in another village (same surname and title, four of
    // seven characters the same) 0.64.
    static bool NpcInk(int c) { int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255; return g >= 170 && r <= 110 && b <= 110 && g - Math.Max(r, b) >= 90; }
    const int NpcLabelPad = 3, LabGW = 48, LabGH = 16;
    // The ink grid of a region of pixels (row length w): null when there is no ink.
    static double[] LabelGrid(int[] px, int w, int x0, int y0, int x1, int y1)
    {
        int bx0 = int.MaxValue, by0 = int.MaxValue, bx1 = -1, by1 = -1;
        for (int y = y0; y <= y1; y++)
            for (int x = x0; x <= x1; x++)
                if (NpcInk(px[y * w + x])) { bx0 = Math.Min(bx0, x); bx1 = Math.Max(bx1, x); by0 = Math.Min(by0, y); by1 = Math.Max(by1, y); }
        if (bx1 < 0) return null;
        int bw = bx1 - bx0 + 1, bh = by1 - by0 + 1;
        double[] g = new double[LabGW * LabGH]; int[] cnt = new int[LabGW * LabGH];
        for (int y = by0; y <= by1; y++)
            for (int x = bx0; x <= bx1; x++)
            {
                int gx = Math.Min(LabGW - 1, (x - bx0) * LabGW / bw), gy = Math.Min(LabGH - 1, (y - by0) * LabGH / bh);
                cnt[gy * LabGW + gx]++;
                if (NpcInk(px[y * w + x])) g[gy * LabGW + gx]++;
            }
        for (int i = 0; i < g.Length; i++) g[i] = cnt[i] > 0 ? g[i] / cnt[i] : 0;
        return g;
    }
    static double NpcLabelScore(Frame f, NpcLabel l, int[] tp, int tw, int th)
    {
        double[] t = LabelGrid(tp, tw, 0, 0, tw - 1, th - 1);
        double[] g = LabelGrid(f.Px, f.W, Math.Max(0, l.X0 - NpcLabelPad), Math.Max(0, l.Y0 - NpcLabelPad), Math.Min(f.W - 1, l.X1 + NpcLabelPad), Math.Min(f.H - 1, l.Y1 + NpcLabelPad));
        if (t == null || g == null) return 0;
        double mn = 0, mx = 0;
        for (int i = 0; i < t.Length; i++) { mn += Math.Min(t[i], g[i]); mx += Math.Max(t[i], g[i]); }
        return mx > 0 ? mn / mx : 0;
    }
    // Accept limit for clicklabel (see the scores reported with the step).
    // (Halfway between the other labels in the village, at most 0.38, and his, at least 0.70; the title
    // check after the click guards against a look-alike elsewhere.)
    const double NpcLabelMin = 0.55;
    static string NpcLabelPath(string name) { return Path.Combine(TplDir(), "npclabel_" + name + ".png"); }
    // Safety limit for clicklabel's "closer" rounds: when a confident label was clicked and no window opened
    // (2026-11-13, twice: "you must be closer" with the merchant about 3 yards too far), the character turns
    // to the label and steps forward this many times at most, about 1.75 yards each (about 7 yards in all).
    const int ClickLabelMaxCloser = 4;
    const int ClickLabelStepMs = 250;       // W held per closer step

    // The best label against the template: null when none reaches NpcLabelMin. sb gets the scores.
    static NpcLabel BestNpcLabel(Frame f, int[] tp, int tw, int th, StringBuilder sb, out int count, out double bs)
    {
        List<NpcLabel> ls = FindNpcLabels(f);
        count = ls.Count;
        NpcLabel best = null; bs = 0;
        for (int i = 0; i < ls.Count; i++)
        {
            double sc = NpcLabelScore(f, ls[i], tp, tw, th);
            sb.Append(" ").Append(i).Append('=').Append(sc.ToString("0.00", Inv));
            if (sc > bs) { bs = sc; best = ls[i]; }
        }
        return best != null && bs >= NpcLabelMin ? best : null;
    }

    // Right-click below a label at each offset: "opened" (the right window is open), "wrong" (a window with
    // another title opened and was closed, or a window is open that was not seen opening), "none" (no window).
    static string ClickLabelOffsets(NpcLabel best, string titlePath)
    {
        bool wrong = false;
        foreach (int off in NpcClickOffsets)
        {
            int cy = best.Y1 + off;
            if (cy < 100 || cy > 900) continue;
            Click(best.Cx / RefW, (double)cy / RefH, true);
            if (!WaitNpcWindow(1200)) continue;
            Thread.Sleep(350);
            if (titlePath != null && WinTitleMatch(Grab(), titlePath) < 0.5)
            {
                Console.WriteLine("  clicklabel: +" + off + " opened another window: closing it");
                CloseNpcWindow();
                wrong = true;
                continue;
            }
            MouseMsg(0x0200, 0.5, 0.3, 0);
            return "opened";
        }
        MouseMsg(0x0200, 0.5, 0.3, 0);
        return wrong || CloseButtonShown(Grab()) ? "wrong" : "none";
    }

    static string ClickLabel(string name, string title, out double score) { int steps; return ClickLabel(name, title, out score, out steps); }

    static string ClickLabel(string name, string title, out double score, out int steps)
    {
        score = 0; steps = 0;
        string tpPath = NpcLabelPath(name);
        if (!File.Exists(tpPath)) { Console.WriteLine("  clicklabel: no template " + tpPath); return "nolabel"; }
        int tw, th; int[] tp = LoadPng(tpPath, out tw, out th);
        string titlePath = title == null ? null : Path.Combine(TplDir(), "title_" + title + ".png");
        for (int look = 0; look < 7; look++)
        {
            if (look > 0) { TurnBy(60); Thread.Sleep(300); }
            Frame f = Grab();
            StringBuilder sb = new StringBuilder();
            int n; double bs;
            NpcLabel best = BestNpcLabel(f, tp, tw, th, sb, out n, out bs);
            Console.WriteLine("  clicklabel: look " + (look + 1) + ", " + n + " label(s):" + sb);
            if (best == null) continue;
            score = bs;
            string r = ClickLabelOffsets(best, titlePath);
            if (r == "opened") return "opened";
            if (r == "wrong") return "wrongwindow";
            // Clicked a confident label and no window opened: probably too far away. Turn to it, step closer, again.
            while (steps < ClickLabelMaxCloser)
            {
                List<string> en = ErrorNames(Grab());
                string err = en.Count > 0 ? en[en.Count - 1] : "-";
                steps++;
                double deg = 0;
                if (Math.Abs(best.Cx - RefW / 2.0) > 60) { deg = ScreenBearing((int)Math.Round(best.Cx)); TurnBy(deg); }
                Console.WriteLine(string.Format(Inv, "  clicklabel: no window, closer step {0} (label cx={1:0}, turned {2:0.0} deg, err={3})", steps, best.Cx, deg, err));
                Hold(KeyForward, ClickLabelStepMs);
                Thread.Sleep(350);
                StringBuilder sb2 = new StringBuilder();
                best = BestNpcLabel(Grab(), tp, tw, th, sb2, out n, out bs);
                Console.WriteLine("  clicklabel: after step " + steps + ", " + n + " label(s):" + sb2);
                if (best == null) { Console.WriteLine("  clicklabel: label lost after step " + steps + ": stopping"); return "nowindow"; }
                score = bs;
                r = ClickLabelOffsets(best, titlePath);
                if (r == "opened") return "opened";
                if (r == "wrong") return "wrongwindow";
            }
            return "nowindow";
        }
        return "nolabel";
    }

    static bool WaitNpcWindow(int ms)
    {
        Stopwatch w = Stopwatch.StartNew();
        while (w.ElapsedMilliseconds < ms)
        {
            Thread.Sleep(120);
            if (CloseButtonShown(Grab())) return true;
        }
        return false;
    }

    // Right-click the body of a friendly NPC below its green label. On 2026-11-12 the interact key did not
    // reach the vendor 4-5 yards away (a full turn of presses), while a background right click on her opened
    // the merchant window at once. A right click also selects the NPC; the caller may leave it selected.
    // merchantOnly: a window that is not a merchant window is closed and the next label is tried.
    // Never presses ESC.
    static bool ClickNpc(out string how) { return ClickNpc(false, out how); }

    static bool ClickNpc(bool merchantOnly, out string how)
    {
        how = "none";
        List<NpcLabel> ls = FindNpcLabels(Grab());
        for (int i = 0; i < ls.Count && i < 3; i++)
        {
            NpcLabel l = ls[i];
            foreach (int off in NpcClickOffsets)
            {
                int cy = l.Y1 + off;
                if (cy < 100 || cy > 900) continue;
                Click(l.Cx / RefW, (double)cy / RefH, true);
                if (!WaitNpcWindow(1200)) continue;
                if (merchantOnly)
                {
                    Thread.Sleep(350);      // the merchant tab is drawn a moment after the close button
                    if (!MerchantOpen(Grab()))
                    {
                        Console.WriteLine("  clicknpc: label " + i + " +" + off + " opened a window that is not a merchant: closing it");
                        CloseNpcWindow();
                        break;      // next label
                    }
                }
                how = "click label " + i + " +" + off;
                return true;
            }
        }
        MouseMsg(0x0200, 0.5, 0.3, 0);
        return false;
    }

    // A window just showed: let it finish drawing, let the automatic sale finish, save it, print the result.
    // Returns false when only a merchant was wanted and this is something else (it is closed again then).
    static bool TalkWindow(string how, int turns, bool close, bool merchantOnly)
    {
        Thread.Sleep(350);
        bool merchant = MerchantOpen(Grab());
        if (merchantOnly && !merchant)
        {
            Console.WriteLine("  talk: " + how + " opened a window that is not a merchant: closing it");
            CloseNpcWindow();
            return false;
        }
        if (merchant) WaitBagSettled(20000);
        TalkShots++;
        string file = "talk_" + TalkShots + ".png";
        using (Bitmap full = GrabBitmap()) full.Save(PathOf(file), ImageFormat.Png);
        Console.WriteLine("talk result=window kind=" + (merchant ? "merchant" : "other") + " turns=" + turns + " how=" + how + " (" + file + ")");
        if (close) Console.WriteLine("  talk: window " + (CloseNpcWindow() ? "closed" : "STILL OPEN"));
        return true;
    }

    static string Talk(string key, bool close) { return Talk(key, close, false); }

    // Order: the window may be open already; one press of the interact key without turning; a right click
    // below the nearest green NPC labels; only then the turning scan with the interact key.
    static string Talk(string key, bool close, bool merchantOnly)
    {
        Frame f = Grab();
        if (CloseButtonShown(f))
        {
            bool m = MerchantOpen(f);
            if (merchantOnly && !m)
            {
                Console.WriteLine("  talk: the open window is not a merchant: closing it");
                CloseNpcWindow();
            }
            else
            {
                if (m) WaitBagSettled(20000);
                Console.WriteLine("talk result=window kind=" + (m ? "merchant" : "other") + " turns=0 how=open (already open)");
                if (close) Console.WriteLine("  talk: window " + (CloseNpcWindow() ? "closed" : "STILL OPEN"));
                return "window";
            }
        }
        Tap(key);
        if (WaitNpcWindow(800) && TalkWindow("key", 0, close, merchantOnly)) return "window";
        string chow;
        if (ClickNpc(merchantOnly, out chow) && TalkWindow(chow, 0, close, merchantOnly)) return "window";
        for (int i = 0; i <= 18; i++)
        {
            Tap(key);
            if (WaitNpcWindow(800) && TalkWindow("scan", i, close, merchantOnly)) return "window";
            if (i < 18) Hold("RIGHT", 111);     // about 20 degrees
        }
        Shot("talk_nowindow.jpg", 0, 0, 1, 1, MaxW);
        Console.WriteLine("talk result=nowindow how=none");
        return "nowindow";
    }

    // ---------------------------------------------------------------- Quest dialog (steps dlglook, questdlg)
    // Reads the NPC quest window at the top left and works through it: hand in a finished quest, accept an
    // offered one. No text is read; the kind of panel follows from the two red buttons at its bottom:
    //   left absent, right present = list (or a progress panel whose left button is disabled)
    //   left and right present     = progress or offer (press left)
    //   left only                  = reward (press left)
    // "A window is open" is CloseButtonShown (red close button with the yellow X, also used by talk); a
    // merchant window (MerchantOpen) is reported as panel=merchant and never clicked.
    // Measured in Python on 2026-11-12 on logs\navtest3\talk_1.png (list), rorian_step2.png (reward),
    // logs\navtest5\talk_1.png (list with a quest row and a gossip row), logs\mission1\dalia4.png (progress),
    // dalia5.png / dalia6.png (reward with a choice), and windows-closed / merchant negatives.
    // Sampled part of the bottom-left red button (whole button about x 32..173, y 737..756), dalia4.png.
    static readonly Rectangle DlgLeftBtn = new Rectangle(40, 740, 126, 14);
    // Sampled part of the bottom-right red button (whole button about x 342..430, y 737..756), dalia4.png.
    static readonly Rectangle DlgRightBtn = new Rectangle(350, 740, 73, 14);
    // Share of red pixels (R >= 70, G and B below half of R) in a button box: present 0.70-0.81, absent 0.00.
    const double DlgBtnRedShare = 0.35;
    // Centre of the bottom-left button (reference pixels 102, 746).
    const double DlgLeftFx = 102.0 / 2370, DlgLeftFy = 746.0 / 1333;
    // Icon column of the list rows: the yellow "?" of talk_1.png is at x 40..48, y 285..300.
    const int DlgIconX0 = 34, DlgIconX1 = 60, DlgRowY0 = 205, DlgRowY1 = 725;
    // A row is clicked this far right of its icon centre, on the row text (owner's click 0.039 = x 92).
    const int DlgRowTextDx = 48;
    // Parchment area for the change signature: cells of 10 x 20 reference pixels.
    static readonly Rectangle DlgSigArea = new Rectangle(30, 225, 370, 500);
    const int DlgSigCellW = 10, DlgSigCellH = 20;
    // Mean cell difference that counts as a new panel. Measured: rorian_step2 vs step3 (same panel) 0.00,
    // dalia5 vs dalia6 (reward item chosen) 1.10, two different list panels 1.37, list -> reward 2.75 and 5.18,
    // progress -> reward 18.4. A change of the button flags always counts as a change.
    const double DlgSigChange = 2.0;

    sealed class DlgRow { public char Kind; public double Cx, Cy, Fx, Fy; public int N, W, H; }
    sealed class DlgState
    {
        public bool Window, Merchant, Left, Right;
        public string Panel;
        public List<DlgRow> Rows = new List<DlgRow>();
        public double[] Sig;
    }

    // Yellow quest icon ink: pure yellow with almost no blue. The parchment (e.g. C88C45, E8B873) fails it.
    static bool DlgYellow(int c)
    {
        int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
        return r >= 220 && g >= 150 && b <= 45 && r - b >= 180;
    }

    static double DlgRedShare(Frame f, Rectangle rc)
    {
        int n = 0, t = 0;
        for (int y = rc.Top; y < rc.Bottom; y++)
            for (int x = rc.Left; x < rc.Right; x += 2)
            {
                int c = f.At(f.SX(x), f.SY(y));
                int r = (c >> 16) & 255, g = (c >> 8) & 255, b = c & 255;
                t++;
                if (r >= 70 && 2 * g < r && 2 * b < r) n++;
            }
        return t == 0 ? 0 : (double)n / t;
    }

    // Rows with a yellow icon, top to bottom. Ink rows less than 3 rows apart form one icon (the dot of a "?"
    // is 1 row below its hook). An icon has 25+ ink pixels, is 8..26 tall and 3..16 wide; 7+ wide is "?",
    // narrower is "!" (no "!" was captured yet: assumption). Grey "?" (not finished) fails the colour test.
    static List<DlgRow> DlgRows(Frame f)
    {
        List<DlgRow> res = new List<DlgRow>();
        if (f.W != RefW || f.H != RefH) return res;
        int gy0 = -1, gy1 = -1, gx0 = 0, gx1 = 0, gn = 0;
        for (int y = DlgRowY0; y <= DlgRowY1 + 1; y++)
        {
            int rx0 = 9999, rx1 = -1, rn = 0;
            if (y <= DlgRowY1)
                for (int x = DlgIconX0; x <= DlgIconX1; x++)
                    if (DlgYellow(f.Px[y * f.W + x])) { rn++; rx0 = Math.Min(rx0, x); rx1 = Math.Max(rx1, x); }
            if (rn > 0 && gy0 >= 0 && y - gy1 <= 3)
            {
                gy1 = y; gx0 = Math.Min(gx0, rx0); gx1 = Math.Max(gx1, rx1); gn += rn;
                continue;
            }
            if (gy0 >= 0 && (rn > 0 || y - gy1 > 3 || y > DlgRowY1))
            {
                int w = gx1 - gx0 + 1, h = gy1 - gy0 + 1;
                if (gn >= 25 && h >= 8 && h <= 26 && w >= 3 && w <= 16)
                {
                    DlgRow r = new DlgRow();
                    r.Kind = w >= 7 ? '?' : '!';
                    r.Cx = (gx0 + gx1) / 2.0; r.Cy = (gy0 + gy1) / 2.0; r.N = gn; r.W = w; r.H = h;
                    r.Fx = (r.Cx + DlgRowTextDx) / RefW; r.Fy = r.Cy / RefH;
                    res.Add(r);
                }
                gy0 = -1;
            }
            if (rn > 0 && gy0 < 0) { gy0 = gy1 = y; gx0 = rx0; gx1 = rx1; gn = rn; }
        }
        return res;
    }

    static double[] DlgSig(Frame f)
    {
        int cw = DlgSigArea.Width / DlgSigCellW, ch = DlgSigArea.Height / DlgSigCellH;
        double[] s = new double[cw * ch];
        for (int cy = 0; cy < ch; cy++)
            for (int cx = 0; cx < cw; cx++)
            {
                double sum = 0; int n = 0;
                for (int y = 0; y < DlgSigCellH; y++)
                    for (int x = 0; x < DlgSigCellW; x++)
                    {
                        int c = f.At(f.SX(DlgSigArea.X + cx * DlgSigCellW + x), f.SY(DlgSigArea.Y + cy * DlgSigCellH + y));
                        sum += (((c >> 16) & 255) + ((c >> 8) & 255) + (c & 255)) / 3.0; n++;
                    }
                s[cy * cw + cx] = sum / n;
            }
        return s;
    }

    static double DlgSigDiff(double[] a, double[] b)
    {
        if (a == null || b == null || a.Length != b.Length || a.Length == 0) return 999;
        double d = 0;
        for (int i = 0; i < a.Length; i++) d += Math.Abs(a[i] - b[i]);
        return d / a.Length;
    }

    static DlgState ReadDlg(Frame f)
    {
        DlgState s = new DlgState();
        s.Window = CloseButtonShown(f);
        if (!s.Window) { s.Panel = "none"; return s; }
        s.Merchant = MerchantOpen(f);
        s.Left = DlgRedShare(f, DlgLeftBtn) >= DlgBtnRedShare;
        s.Right = DlgRedShare(f, DlgRightBtn) >= DlgBtnRedShare;
        if (s.Merchant) s.Panel = "merchant";
        else if (s.Left && s.Right) s.Panel = "progress";
        else if (s.Left) s.Panel = "reward";
        else if (s.Right) s.Panel = "list";
        else s.Panel = "unknown";
        if (s.Panel == "list") s.Rows = DlgRows(f);
        s.Sig = DlgSig(f);
        return s;
    }

    static void PrintDlgLook(Frame f)
    {
        DlgState s = ReadDlg(f);
        Console.WriteLine("dlglook window=" + s.Window + " left=" + s.Left + " right=" + s.Right + " panel=" + s.Panel + " rows=" + s.Rows.Count +
                          (f.W != RefW || f.H != RefH ? " (picture is not " + RefW + "x" + RefH + ", rows not read)" : ""));
        foreach (DlgRow r in s.Rows)
            Console.WriteLine(string.Format(Inv, "  row kind={0} x={1:0} y={2:0} fx={3:0.0000} fy={4:0.0000}", r.Kind, r.Cx, r.Cy, r.Fx, r.Fy));
    }

    // Has the dialog changed from "before" (window gone, other buttons, or other parchment content)?
    static bool DlgChanged(DlgState before, DlgState now)
    {
        if (!now.Window) return true;
        if (now.Left != before.Left || now.Right != before.Right || now.Merchant != before.Merchant) return true;
        return DlgSigDiff(before.Sig, now.Sig) >= DlgSigChange;
    }

    static bool DlgWaitChange(DlgState before, int ms, out DlgState now)
    {
        Stopwatch w = Stopwatch.StartNew();
        now = before;
        while (w.ElapsedMilliseconds < ms)
        {
            Thread.Sleep(150);
            now = ReadDlg(Grab());
            if (DlgChanged(before, now)) return true;
        }
        return false;
    }

    static void DlgSave(string file)
    {
        using (Bitmap full = GrabBitmap()) full.Save(PathOf(file), ImageFormat.Png);
        Console.WriteLine("  questdlg: saved " + file);
    }

    // questdlg[:<maxclicks>]: press the left button of progress / offer / reward panels and, in a list, the
    // first row with a yellow "?" (else the first with a yellow "!"). A click registers only after the pointer
    // has rested on the spot, so the pointer moves there and waits first. Never presses ESC, never closes the
    // window, never types, never clicks a reward item (a reward choice ends as "blocked").
    // Returns: nowindow | closed | nothing | blocked | unknown | limit (offline: what dlglook prints, "offline").
    static string QuestDlg(int maxClicks)
    {
        Stopwatch sw = Stopwatch.StartNew();
        if (Offline) { PrintDlgLook(Grab()); return "offline"; }
        int clicks = 0;
        StringBuilder panels = new StringBuilder();
        string result;
        bool waitedNew = false;
        DlgState s = ReadDlg(Grab());
        while (true)
        {
            if (!s.Window)
            {
                if (clicks == 0 || waitedNew) { result = clicks == 0 ? "nowindow" : "closed"; break; }
                // After a hand-in the window closes and a follow-up offer may open 0.1-0.2 s later: wait for
                // it once per disappearance (waitedNew is cleared by the next click).
                waitedNew = true;
                bool appeared = false;
                Stopwatch ww = Stopwatch.StartNew();
                while (ww.ElapsedMilliseconds < 1500)
                {
                    Thread.Sleep(150);
                    if (CloseButtonShown(Grab())) { appeared = true; break; }
                }
                if (!appeared) { result = "closed"; break; }
                Console.WriteLine("  questdlg: a new window opened (follow-up)");
                Thread.Sleep(350);
                s = ReadDlg(Grab());
                continue;
            }
            if (panels.Length > 0) panels.Append('>');
            panels.Append(s.Panel);
            double fx, fy; string what;
            if (s.Merchant || (!s.Left && !s.Right))
            {
                if (clicks > 0) { MouseMsg(0x0200, 0.5, 0.3, 0); Thread.Sleep(200); }
                DlgSave("questdlg_unknown.png");
                result = "unknown"; break;
            }
            if (s.Left) { fx = DlgLeftFx; fy = DlgLeftFy; what = "left button"; }
            else
            {
                DlgRow pick = null;
                foreach (DlgRow r in s.Rows) if (r.Kind == '?') { pick = r; break; }
                if (pick == null) foreach (DlgRow r in s.Rows) if (r.Kind == '!') { pick = r; break; }
                if (pick == null) { result = "nothing"; break; }
                fx = pick.Fx; fy = pick.Fy;
                what = string.Format(Inv, "row {0} at {1:0},{2:0}", pick.Kind, pick.Cx, pick.Cy);
            }
            if (clicks >= maxClicks) { result = "limit"; break; }
            // Hover first; the reference picture is taken with the pointer already resting there, so a hover
            // highlight on a row does not count as a change.
            MouseMsg(0x0200, fx, fy, 0); Thread.Sleep(450);
            DlgState before = ReadDlg(Grab());
            Click(fx, fy, false); clicks++; waitedNew = false;
            Console.WriteLine("  questdlg: " + s.Panel + ": clicked " + what + string.Format(Inv, " ({0:0.0000}, {1:0.0000})", fx, fy));
            DlgState now;
            bool changed = DlgWaitChange(before, 2500, out now);
            if (!changed)
            {
                if (clicks >= maxClicks) { s = now; result = "limit"; break; }
                MouseMsg(0x0200, fx, fy, 0); Thread.Sleep(700);
                now = ReadDlg(Grab());
                if (DlgChanged(before, now)) changed = true;
                else
                {
                    Click(fx, fy, false); clicks++;
                    Console.WriteLine("  questdlg: no change, clicked again");
                    changed = DlgWaitChange(before, 2500, out now);
                }
            }
            if (!changed)
            {
                MouseMsg(0x0200, 0.5, 0.3, 0); Thread.Sleep(200);
                DlgSave("questdlg_blocked.png");
                result = "blocked"; break;
            }
            s = now;
        }
        if (clicks > 0) MouseMsg(0x0200, 0.5, 0.3, 0);
        Console.WriteLine("questdlg result=" + result + " panels=" + (panels.Length > 0 ? panels.ToString() : "none") + " clicks=" + clicks + " ms=" + sw.ElapsedMilliseconds);
        return result;
    }

    // ---------------------------------------------------------------- Fine position from the minimap picture
    // The coordinates under the minimap have one decimal (0.1 = 4-7 yards): too coarse for a narrow track or
    // the spiral ramp in a tower (radius about 0.1 x units). The minimap is north-up and does not rotate, the
    // player arrow stays in its middle and the picture scrolls under it, so the shift of the picture between
    // two frames is the movement of the character. Block matching finds that shift to a fraction of a pixel
    // (measured in Python on three screenshots of 2026-11-12: best mean grey difference 1.1-2.9 against a
    // median of about 10 over all offsets). Sign: key pixel (x, y) matches current pixel (x + sx, y + sy);
    // walking west moves the picture east (+sx), so the player moved by (-sx / pxPerX, -sy / pxPerY).
    // The printed coordinates still give the absolute position: each time a printed digit flips, the
    // estimate is pinned to the edge of the interval that reading allows.
    static double MiniPxPerY = 19.5;    // step "mmscale:<px>"; depends on the minimap zoom. Per x unit: * MapAspect
    // Matching disc round the minimap centre: inside 20 px the player arrow and the marks under it, beyond
    // 100 px the rim and the icons clamped to it.
    const int MiniHalf = 100, MiniInner = 20, MiniOuter = 100, MiniSearch = 7;
    const double MiniMaxQuality = 0.6;  // best cost / median cost above this: no sharp minimum
    static bool FineValid;
    static double FineX, FineY;
    static int[] FineKeyGrey; static bool[] FineKeyMask;
    static double FineKeyX, FineKeyY; static long FineKeyMs;
    static int FineFails, FineClamps, FineRestarts; static double FineClampMax;
    // What the last FineUpdate saw, for the csv logs.
    static bool FineTxtOk; static double FineTx, FineTy, FineSx, FineSy, FineQ, FineClampDx, FineClampDy;

    // Grey value 0.30 R + 0.59 G + 0.11 B (times 100) of the 201x201 square round the minimap centre, and which
    // pixels may be compared: inside the disc and not quest-mark ink (the marks stay put on the rim or move
    // differently from the ground picture).
    static void MiniGrey(Frame f, out int[] grey, out bool[] mask)
    {
        int side = 2 * MiniHalf + 1;
        grey = new int[side * side]; mask = new bool[side * side];
        for (int j = 0; j < side; j++)
            for (int i = 0; i < side; i++)
            {
                int dx = i - MiniHalf, dy = j - MiniHalf, d2 = dx * dx + dy * dy, k = j * side + i;
                int c = f.At(MiniCx + dx, MiniCy + dy);
                grey[k] = 30 * ((c >> 16) & 255) + 59 * ((c >> 8) & 255) + 11 * (c & 255);
                mask[k] = d2 >= MiniInner * MiniInner && d2 <= MiniOuter * MiniOuter && !IsMarkInk(c);
            }
    }

    // Shift of the picture from the key frame to the current one: key pixel (x, y) against current pixel
    // (x + dx, y + dy), integer search -7..7 on every 2nd pixel, then a parabola through the three costs on
    // each axis. quality = best cost / median cost. False on a minimum at the border of the search range or
    // no sharp minimum (loading screen, minimap covered, a jump).
    static bool MiniShift(int[] keyGrey, bool[] keyMask, int[] curGrey, bool[] curMask, out double sx, out double sy, out double quality)
    {
        int side = 2 * MiniHalf + 1, n = 2 * MiniSearch + 1, best = -1;
        double[] cost = new double[n * n];
        List<double> all = new List<double>();
        for (int oy = 0; oy < n; oy++)
        {
            int dy = oy - MiniSearch;
            int y0 = Math.Max(0, -dy), y1 = Math.Min(side, side - dy);
            if ((y0 & 1) != 0) y0++;    // even rows only: every offset compares the same key pixels
            for (int ox = 0; ox < n; ox++)
            {
                int dx = ox - MiniSearch;
                int x0 = Math.Max(0, -dx), x1 = Math.Min(side, side - dx);
                if ((x0 & 1) != 0) x0++;
                long tot = 0; int cnt = 0;
                for (int y = y0; y < y1; y += 2)
                {
                    int kr = y * side, cr = (y + dy) * side + dx;
                    for (int x = x0; x < x1; x += 2)
                    {
                        if (!keyMask[kr + x] || !curMask[cr + x]) continue;
                        int d = keyGrey[kr + x] - curGrey[cr + x];
                        tot += d < 0 ? -d : d; cnt++;
                    }
                }
                int k = oy * n + ox;
                if (cnt >= 200)
                {
                    cost[k] = (double)tot / cnt; all.Add(cost[k]);
                    if (best < 0 || cost[k] < cost[best]) best = k;
                }
                else cost[k] = double.MaxValue;
            }
        }
        sx = 0; sy = 0; quality = 1;
        if (best < 0) return false;
        all.Sort();
        int m = all.Count;
        double med = (m % 2 == 1) ? all[m / 2] : 0.5 * (all[m / 2 - 1] + all[m / 2]);
        quality = med > 0 ? cost[best] / med : 1;
        int bx = best % n, by = best / n;
        sx = bx - MiniSearch; sy = by - MiniSearch;
        if (bx == 0 || by == 0 || bx == n - 1 || by == n - 1) return false;
        sx += MiniParabola(cost[best - 1], cost[best], cost[best + 1]);
        sy += MiniParabola(cost[best - n], cost[best], cost[best + n]);
        return quality <= MiniMaxQuality;
    }

    // Vertex of the parabola through (-1, cm), (0, c0), (+1, cp): 0.5 (cm - cp) / (cm - 2 c0 + cp), kept in -0.5..0.5.
    static double MiniParabola(double cm, double c0, double cp)
    {
        if (cm == double.MaxValue || cp == double.MaxValue) return 0;
        double den = cm - 2 * c0 + cp;
        if (den <= 0) return 0;
        return Math.Max(-0.5, Math.Min(0.5, 0.5 * (cm - cp) / den));
    }

    static void FineReset()
    {
        FineValid = false; FineX = 0; FineY = 0;
        FineKeyGrey = null; FineKeyMask = null; FineKeyX = 0; FineKeyY = 0; FineKeyMs = 0;
        FineFails = 0; FineClamps = 0; FineRestarts = 0; FineClampMax = 0;
        FineTxtOk = false; FineTx = 0; FineTy = 0; FineSx = 0; FineSy = 0; FineQ = -1; FineClampDx = 0; FineClampDy = 0;
    }

    static void FineStart(int[] grey, bool[] mask, double tx, double ty, long now)
    {
        FineX = tx; FineY = ty; FineValid = true; FineFails = 0;
        FineKeyGrey = grey; FineKeyMask = mask; FineKeyX = tx; FineKeyY = ty; FineKeyMs = now;
    }

    // ---- Fine position kept between runs
    // Starting from the printed reading puts the estimate in the middle of a 0.1-wide interval, up to 0.05 off
    // (3 yards in x) until a digit flips; a run started like that walked beside its trail and stopped "offtrail"
    // when the first flip corrected it. So the last fine position is kept in fine_state.txt ("x y unixSeconds")
    // next to the exe and used again when it is recent and agrees with the printed reading.
    static string FineStatePath() { return Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "fine_state.txt"); }

    static long UnixNow() { return (long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds; }

    static void FineWriteState(double x, double y)
    {
        File.WriteAllText(FineStatePath(), x.ToString("0.0000", Inv) + " " + y.ToString("0.0000", Inv) + " " + UnixNow().ToString(Inv) + "\n");
    }

    static void FineSave()
    {
        if (!FineValid) return;
        try { FineWriteState(FineX, FineY); } catch (Exception ex) { Console.WriteLine("  fine state not saved: " + ex.Message); }
    }

    // After a FineUpdate: a clamp of more than 0.01 means a digit flip pinned the position; keep it at once.
    static void FineSaveIfPinned()
    {
        if (Math.Abs(FineClampDx) > 0.01 || Math.Abs(FineClampDy) > 0.01) FineSave();
    }

    // Start from the stored position when it is younger than 900 s and each axis lies within 0.051 of the
    // printed reading of this frame (key frame = this frame). False: the caller starts from the text as before.
    static bool FineResume(Frame f)
    {
        try
        {
            string p = FineStatePath();
            if (!File.Exists(p) || f.W != RefW || f.H != RefH) return false;
            string[] s = File.ReadAllText(p).Trim().Split(new char[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
            double x, y, t, tx, ty;
            if (s.Length < 3 || !TryNum(s[0], out x) || !TryNum(s[1], out y) || !TryNum(s[2], out t)) return false;
            double age = UnixNow() - t;
            if (age < 0 || age >= 900) return false;
            if (!ReadPos(f, out tx, out ty)) return false;
            if (Math.Abs(x - tx) > 0.051 || Math.Abs(y - ty) > 0.051) return false;
            int[] grey; bool[] mask;
            MiniGrey(f, out grey, out mask);
            FineStart(grey, mask, x, y, Clock.ElapsedMilliseconds);
            return true;
        }
        catch { return false; }
    }

    // Call once per frame. True when this frame gave a fresh estimate (picture shift or a new start from the
    // text); FineValid tells whether FineX / FineY hold a position at all.
    static bool FineUpdate(Frame f)
    {
        FineTxtOk = false; FineSx = 0; FineSy = 0; FineQ = -1; FineClampDx = 0; FineClampDy = 0;
        if (f.W != RefW || f.H != RefH) return false;
        double tx, ty;
        FineTxtOk = ReadPos(f, out tx, out ty);
        FineTx = tx; FineTy = ty;
        long now = Clock.ElapsedMilliseconds;
        int[] grey; bool[] mask;
        MiniGrey(f, out grey, out mask);
        if (!FineValid)
        {
            if (!FineTxtOk) return false;
            FineStart(grey, mask, tx, ty, now);
            return true;
        }
        double sx, sy, q;
        bool ok = MiniShift(FineKeyGrey, FineKeyMask, grey, mask, out sx, out sy, out q);
        FineSx = sx; FineSy = sy; FineQ = q;
        if (ok)
        {
            FineFails = 0;
            FineX = FineKeyX - sx / (MiniPxPerY * MapAspect);
            FineY = FineKeyY - sy / MiniPxPerY;
        }
        else FineFails++;
        // Lost (too many bad frames) or far from the printed position (zone change, graveyard, a bad match
        // that slipped through): start again from the text.
        if (FineTxtOk && (FineFails >= 8 || Math.Abs(FineX - tx) > 0.3 || Math.Abs(FineY - ty) > 0.3))
        {
            FineStart(grey, mask, tx, ty, now); FineRestarts++;
            return true;
        }
        if (FineFails >= 8)
        {
            // Lost and no text to start again from: forget the key frame; the next readable frame starts over.
            FineValid = false; FineKeyGrey = null; FineKeyMask = null;
            return false;
        }
        if (FineTxtOk)
        {
            // A reading t printed with one decimal means the true value is within t - 0.05 .. t + 0.05. Moving the
            // key position too makes the correction last until the next key frame.
            double cdx = 0, cdy = 0;
            if (FineX < tx - 0.05) cdx = tx - 0.05 - FineX; else if (FineX > tx + 0.05) cdx = tx + 0.05 - FineX;
            if (FineY < ty - 0.05) cdy = ty - 0.05 - FineY; else if (FineY > ty + 0.05) cdy = ty + 0.05 - FineY;
            if (cdx != 0 || cdy != 0)
            {
                FineX += cdx; FineKeyX += cdx; FineY += cdy; FineKeyY += cdy;
                FineClampDx = cdx; FineClampDy = cdy; FineClamps++;
                FineClampMax = Math.Max(FineClampMax, Math.Max(Math.Abs(cdx), Math.Abs(cdy)));
            }
        }
        if (ok && (Math.Abs(sx) > 3 || Math.Abs(sy) > 3 || now - FineKeyMs > 3000))
        {
            // New key frame before the shift nears the edge of the search range or the scene changes too much.
            FineKeyGrey = grey; FineKeyMask = mask; FineKeyX = FineX; FineKeyY = FineY; FineKeyMs = now;
        }
        return ok;
    }

    static string Csv3(double v) { return v.ToString("0.000", Inv); }

    // Step "finepos:<seconds>": read-only; logs the fine position every ~100 ms to finepos.csv.
    static void FinePos(double seconds)
    {
        FineReset();
        if (FineResume(Grab())) Console.WriteLine("  fine position resumed from " + Csv3(FineX) + "," + Csv3(FineY));
        int frames = 0, valid = 0;
        Stopwatch sw = Stopwatch.StartNew();
        try
        {
        using (StreamWriter log = new StreamWriter(PathOf("finepos.csv"), false))
        {
            log.WriteLine("ms,tx,ty,fx,fy,sx,sy,quality,valid,clamp_dx,clamp_dy");
            while (sw.ElapsedMilliseconds < seconds * 1000)
            {
                long t = sw.ElapsedMilliseconds;
                bool ok = FineUpdate(Grab());
                FineSaveIfPinned();
                frames++; if (ok) valid++;
                log.WriteLine(t + "," + (FineTxtOk ? FineTx.ToString("0.0", Inv) : "") + "," + (FineTxtOk ? FineTy.ToString("0.0", Inv) : "") + "," +
                              (FineValid ? Csv3(FineX) : "") + "," + (FineValid ? Csv3(FineY) : "") + "," +
                              FineSx.ToString("0.00", Inv) + "," + FineSy.ToString("0.00", Inv) + "," + FineQ.ToString("0.000", Inv) + "," +
                              (ok ? "1" : "0") + "," + Csv3(FineClampDx) + "," + Csv3(FineClampDy));
                log.Flush();
                long rest = t + 100 - sw.ElapsedMilliseconds;
                if (rest > 0) Thread.Sleep((int)rest);
            }
        }
        }
        finally { FineSave(); }
        Console.WriteLine("finepos result=done frames=" + frames + " valid=" + valid + " clamps=" + FineClamps + " clamp_max=" + Csv3(FineClampMax) +
                          " restarts=" + FineRestarts + " pos=" + (FineValid ? Csv3(FineX) + "," + Csv3(FineY) : "none") + " (finepos.csv)");
    }

    // ---- Follow a recorded trail with the fine position
    // A trail file: one "x y" per line in walking order, '#' starts a comment. The same position may occur
    // several times (a spiral ramp passes over itself), so progress is kept as an index into the file and
    // only searched a little way ahead, never as "nearest point of the whole file".
    static List<double[]> LoadTrailPts(string path)
    {
        List<double[]> pts = new List<double[]>();
        if (!File.Exists(path)) return pts;
        foreach (string raw in File.ReadAllLines(path))
        {
            string l = raw; int h = l.IndexOf('#'); if (h >= 0) l = l.Substring(0, h);
            l = l.Trim(); if (l.Length == 0) continue;
            string[] p = l.Split(new char[] { ' ', '\t', ',' }, StringSplitOptions.RemoveEmptyEntries);
            double x, y;
            if (p.Length >= 2 && TryNum(p[0], out x) && TryNum(p[1], out y)) pts.Add(new double[] { x, y });
        }
        return pts;
    }

    // (Cross-track distance uses SegDist of the places block: point to segment in y-units.)

    // The point "look" y-units further along the trail than point idx (the last point if the trail ends first).
    static void TrailAhead(List<double[]> pts, int idx, double look, out double tx, out double ty)
    {
        double rem = look;
        for (int j = idx; j < pts.Count - 1; j++)
        {
            double L = MapDist(pts[j][0], pts[j][1], pts[j + 1][0], pts[j + 1][1]);
            if (L >= rem && L > 0)
            {
                double t = rem / L;
                tx = pts[j][0] + t * (pts[j + 1][0] - pts[j][0]); ty = pts[j][1] + t * (pts[j + 1][1] - pts[j][1]);
                return;
            }
            rem -= L;
        }
        tx = pts[pts.Count - 1][0]; ty = pts[pts.Count - 1][1];
    }

    // Projection parameter of (px, py) on segment seg (point seg to seg + 1) in y-unit space: 0 at point seg,
    // 1 at point seg + 1, not clamped. A zero-length segment gives 1 (it counts as passed at once).
    static double SegT(List<double[]> pts, int seg, double px, double py)
    {
        double ux = (pts[seg + 1][0] - pts[seg][0]) * MapAspect, uy = pts[seg + 1][1] - pts[seg][1];
        double vx = (px - pts[seg][0]) * MapAspect, vy = py - pts[seg][1];
        double l2 = ux * ux + uy * uy;
        return l2 > 1e-12 ? (vx * ux + vy * uy) / l2 : 1;
    }

    // The point "look" y-units along the trail from the projected point (t clamped to 0..1) on segment seg.
    static void TrailAheadFrom(List<double[]> pts, int seg, double t, double look, out double tx, out double ty)
    {
        t = Math.Max(0, Math.Min(1, t));
        double L = MapDist(pts[seg][0], pts[seg][1], pts[seg + 1][0], pts[seg + 1][1]);
        double left = (1 - t) * L;
        if (L > 0 && look <= left)
        {
            double t2 = t + look / L;
            tx = pts[seg][0] + t2 * (pts[seg + 1][0] - pts[seg][0]); ty = pts[seg][1] + t2 * (pts[seg + 1][1] - pts[seg][1]);
            return;
        }
        TrailAhead(pts, seg + 1, look - left, out tx, out ty);
    }

    static void FollowLog(StreamWriter log, long ms, double fx, double fy, int idx, double cross, double tgx, double tgy,
                          bool headKnown, double heading, double brg, double err, int turnMs, int php,
                          bool travelKnown, double travel, int curDuty, bool arrowNow, double la, double tSeg)
    {
        log.WriteLine(ms + "," + (FineTxtOk ? FineTx.ToString("0.0", Inv) : "") + "," + (FineTxtOk ? FineTy.ToString("0.0", Inv) : "") + "," +
                      Csv3(fx / FollowUnit) + "," + Csv3(fy / FollowUnit) + "," + idx + "," + Csv3(cross) + "," + Csv3(tgx / FollowUnit) + "," + Csv3(tgy / FollowUnit) + "," +
                      (headKnown ? NormDeg(heading).ToString("0.0", Inv) : "") + "," + brg.ToString("0.0", Inv) + "," + err.ToString("0.0", Inv) + "," +
                      turnMs + "," + php + "," + FineQ.ToString("0.000", Inv) + "," + Csv3(FineClampDx) + "," + Csv3(FineClampDy) + "," +
                      (travelKnown ? NormDeg(travel).ToString("0.0", Inv) : "") + "," + curDuty + "," + (arrowNow ? "a" : "m") + "," + Csv3(la) + "," + Csv3(tSeg));
        log.Flush();    // read after a fall: every line must be on disk
    }

    // Re-aim: with no turn key, walk 300 ms and take the heading from the displacement; when blocked, back off
    // 300 ms and take the opposite of that displacement; otherwise keep the estimate. Then turn the whole way
    // to the look-ahead target and press forward again. Used at the start and whenever the estimate may have
    // run away (off the trail, sliding along a railing). Returns the signed turn in ms (positive = RIGHT).
    // idx is the trail SEGMENT; the target is "look" along the trail from the projection on it.
    static int FollowReAim(List<double[]> pts, int idx, double look, ref double heading, ref bool headKnown, ref bool fwdDown)
    {
        FollowTurnRelease();
        if (fwdDown) { Up(KeyForward); fwdDown = false; }
        Thread.Sleep(60);
        if (FollowArrowOk)
        {
            // The minimap arrow gives the heading directly: turn to the target standing still, no blind walk
            // (the walk to measure ran the character into walls at every start and re-aim).
            double tgx0, tgy0, got, hn;
            TrailAheadFrom(pts, idx, SegT(pts, idx, FineX * FollowUnit, FineY * FollowUnit), look, out tgx0, out tgy0);
            bool within = FollowFace(BearingDeg(FineX * FollowUnit, FineY * FollowUnit, tgx0, tgy0), out got);
            if (FollowReadHeading(Grab(), out hn))
            {
                heading = hn; headKnown = true;
                Console.WriteLine("  follow: re-aim at idx " + idx + " heading " + Math.Round(NormDeg(heading)).ToString(Inv) + " (arrow" + (within ? "" : ", not within 8 deg") + ")");
                Down(KeyForward); fwdDown = true;
                return 0;
            }
            // Arrow unreadable now: measure by walking as before.
        }
        FineUpdate(Grab());
        double x0 = FineX * FollowUnit, y0 = FineY * FollowUnit;
        Stopwatch t = Stopwatch.StartNew();
        Down(KeyForward); fwdDown = true;
        while (t.ElapsedMilliseconds < 300) { Thread.Sleep(50); FineUpdate(Grab()); }
        Up(KeyForward); fwdDown = false;
        Thread.Sleep(60); FineUpdate(Grab());
        double x1 = FineX * FollowUnit, y1 = FineY * FollowUnit; string how = "kept";
        if (MapDist(x0, y0, x1, y1) >= 0.008)
        {
            heading = Math.Atan2(y1 - y0, (x1 - x0) * MapAspect) * 180 / Math.PI; headKnown = true; how = "walk";
        }
        else
        {
            Hold("S", 300); Thread.Sleep(60); FineUpdate(Grab());
            double x2 = FineX * FollowUnit, y2 = FineY * FollowUnit;
            if (MapDist(x1, y1, x2, y2) >= 0.008)
            {
                heading = Math.Atan2(-(y2 - y1), -(x2 - x1) * MapAspect) * 180 / Math.PI; headKnown = true; how = "back";
            }
        }
        int turnMs = 0;
        double tgx, tgy;
        double wx = FineX * FollowUnit, wy = FineY * FollowUnit;
        TrailAheadFrom(pts, idx, SegT(pts, idx, wx, wy), look, out tgx, out tgy);
        if (headKnown && MapDist(wx, wy, tgx, tgy) >= 0.005)
        {
            double err = NormDeg(BearingDeg(wx, wy, tgx, tgy) - heading);
            int ms = (int)Math.Min(1000, Math.Abs(err) / TurnDegPerMs);
            if (ms >= 15)
            {
                double h0 = HeadingDeg; Hold(err > 0 ? "RIGHT" : "LEFT", ms); heading = NormDeg(heading + (HeadingDeg - h0));
                turnMs = err > 0 ? ms : -ms;
            }
        }
        Console.WriteLine("  follow: re-aim at idx " + idx + " heading " + (headKnown ? Math.Round(NormDeg(heading)).ToString(Inv) : "unknown") + " (" + how + ") turn " + turnMs + " ms");
        Down(KeyForward); fwdDown = true;
        return turnMs;
    }

    // Back off, turn 35 degrees toward the inside of the trail's curve (alternating on straight trail) and walk
    // 450 ms: what freed the character by hand at a tight spot near the top of the tower ramp.
    // Bend of the trail at point i: bearing from point i-1 to i against bearing from i to the point "ahead"
    // y-units further along, as an absolute angle (0 at the ends, where one of the bearings does not exist).
    static double TrailBendAt(List<double[]> pts, int i, double ahead)
    {
        if (i <= 0 || i >= pts.Count - 1) return 0;
        double ax, ay;
        TrailAhead(pts, i, ahead, out ax, out ay);
        if (MapDist(pts[i][0], pts[i][1], ax, ay) < 1e-6 || MapDist(pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1]) < 1e-6) return 0;
        double a0 = BearingDeg(pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1]);
        double a1 = BearingDeg(pts[i][0], pts[i][1], ax, ay);
        return Math.Abs(NormDeg(a1 - a0));
    }

    // stallRun (1..4) picks side and angle on a curve: inside 35, outside 35, inside 55, outside 55. At a
    // right-angle corner in the village the post stood on the INSIDE and five inside sidesteps never freed it;
    // on the tower ramp the inside was right, so the first try stays inside.
    static void FollowSidestep(List<double[]> pts, int idx, string why, int stallRun, ref int altSide, ref double heading, ref bool fwdDown)
    {
        FollowTurnRelease();
        if (fwdDown) { Up(KeyForward); fwdDown = false; }
        Hold("S", 250);
        // Curve of the trail here (idx = segment): bearing of the segment against the bearing from the projected
        // point to the point 0.10 further along the trail.
        double tp = Math.Max(0, Math.Min(1, SegT(pts, idx, FineX * FollowUnit, FineY * FollowUnit)));
        double px = pts[idx][0] + tp * (pts[idx + 1][0] - pts[idx][0]), py = pts[idx][1] + tp * (pts[idx + 1][1] - pts[idx][1]);
        double ax, ay;
        TrailAheadFrom(pts, idx, tp, 0.10, out ax, out ay);
        bool hasA1 = MapDist(px, py, ax, ay) > 1e-6, hasA0 = MapDist(pts[idx][0], pts[idx][1], pts[idx + 1][0], pts[idx + 1][1]) > 1e-6;
        double a1 = hasA1 ? BearingDeg(px, py, ax, ay) : 0;
        double a0 = hasA0 ? BearingDeg(pts[idx][0], pts[idx][1], pts[idx + 1][0], pts[idx + 1][1]) : a1;
        double curve = (hasA0 && hasA1) ? NormDeg(a1 - a0) : 0;    // unknown: treated as straight
        string side, where;
        int angle = stallRun >= 3 ? 55 : 35;
        bool outside = stallRun == 2 || stallRun >= 4;
        if (curve >= 8 || curve <= -8)
        {
            string inside = curve >= 8 ? "RIGHT" : "LEFT";
            side = outside ? (inside == "RIGHT" ? "LEFT" : "RIGHT") : inside;
            where = outside ? "outside" : "inside";
        }
        else { side = (altSide % 2 == 0) ? "RIGHT" : "LEFT"; altSide++; where = "straight"; }   // straight: alternate
        Console.WriteLine("  follow: " + why + ", sidestep " + side + " " + angle + " deg " + where + " (curve " + Math.Round(curve).ToString(Inv) + ")");
        double ha, gotS;
        if (FollowArrowOk && FollowReadHeading(Grab(), out ha))
        {
            FollowFace(ha + (side == "RIGHT" ? angle : -angle), out gotS);
            heading = gotS;
        }
        else
        {
            double h0 = HeadingDeg; Hold(side, (int)(angle / TurnDegPerMs)); heading = NormDeg(heading + (HeadingDeg - h0));
        }
        Down(KeyForward); fwdDown = true;
        Thread.Sleep(450);
    }

    // False once the minimap arrow has disagreed with the direction of travel: then only "motion" is used.
    static bool FollowArrowOk;

    // Follow works in "walk units" = map units * FollowUnit, so its distance literals (tuned on Zephras Isle,
    // 39 yd per y map unit = factor 1) mean the same yards on any map. Stormwind: about 11.6 yd per y unit =
    // factor 0.297. Set by step "mapyards:<yd>". Trail points and FineX / FineY are scaled on the way in;
    // positions printed or logged are divided back to real map units.
    static double FollowUnit = 1.0;

    // Step "gemheading:on|off": when ReadHeading refuses, the Follow family may take the heading from the
    // arrow's blue gem alone (ReadHeadingGem). Per process, off by default; meant for city walking only.
    static bool FollowGemHeading = false;

    // Heading for the Follow family: ReadHeading first; the gem-only reading only when gemheading is on.
    static bool FollowReadHeading(Frame f, out double deg)
    {
        if (ReadHeading(f, out deg)) return true;
        if (FollowGemHeading) return ReadHeadingGem(f, out deg);
        deg = 0;
        return false;
    }

    static bool FollowFace(double wantDeg) { double got; return FollowFace(wantDeg, out got); }

    // Turn in place to a bearing with the minimap arrow (ReadHeading, not SyncHeading: that one refuses inside
    // the village "noarrow" box). Forward released; up to 6 rounds of read, turn 90% of the error, settle.
    // False when the arrow is unreadable or not within 8 degrees after the rounds; got = last arrow reading.
    // Turn key held across cycles while running (arrow steering), so turns are one smooth movement instead of
    // blocking pulses. Start time and error at the press are on Clock.
    static string FollowTurnKey;
    static long FollowTurnStart;
    static double FollowTurnErr0;

    // Let go of a held turn key (Up accounts the turn into HeadingDeg). True when one was down.
    static bool FollowTurnRelease()
    {
        if (FollowTurnKey == null) return false;
        Up(FollowTurnKey); FollowTurnKey = null;
        return true;
    }

    static bool FollowFace(double wantDeg, out double got)
    {
        got = 0;
        FollowTurnRelease();
        if (Held.Contains(KeyForward)) { Up(KeyForward); Thread.Sleep(60); }
        for (int r = 0; r < 6; r++)
        {
            double h;
            if (!FollowReadHeading(Grab(), out h)) return false;
            got = h;
            double err = NormDeg(wantDeg - h);
            if (Math.Abs(err) <= 8) return true;
            Hold(err > 0 ? "RIGHT" : "LEFT", (int)Math.Min(700, Math.Abs(err) / TurnDegPerMs * 0.9));
            Thread.Sleep(90);
        }
        double hf;
        if (!FollowReadHeading(Grab(), out hf)) return false;
        got = hf;
        return Math.Abs(NormDeg(wantDeg - hf)) <= 8;
    }

    // Step "bdrag": a mouse drag sent as background messages (fractions of the client area), to test whether
    // the game turns the view / character the way a person does with W held and the mouse dragged. Unknown
    // whether the game accepts it. Moves are posted every 15 ms along the straight line with the button flag.
    static void MouseDrag(double fx0, double fy0, double fx1, double fy1, int ms, bool right)
    {
        uint down = right ? 0x0204u : 0x0201u, up = right ? 0x0205u : 0x0202u;
        int flag = right ? 0x0002 : 0x0001;
        MouseMsg(0x0200, fx0, fy0, 0); Thread.Sleep(120);
        MouseMsg(down, fx0, fy0, flag); Thread.Sleep(60);
        int steps = Math.Max(1, ms / 15);
        for (int i = 1; i <= steps; i++)
        {
            double t = (double)i / steps;
            MouseMsg(0x0200, fx0 + t * (fx1 - fx0), fy0 + t * (fy1 - fy0), flag);
            Thread.Sleep(15);
        }
        Thread.Sleep(60);
        MouseMsg(up, fx1, fy1, 0); Thread.Sleep(80);
    }

    // Step "follow:<file>[:<seconds>[:<lookahead>[:<duty>]]]". Heading comes from the minimap arrow when it
    // is readable; otherwise from the fine-position displacement while walking straight, plus the length of
    // each turn pulse in between.
    static void Follow(string file, int maxMs, double look, int duty)
    {
        string path = PathOf(file);
        List<double[]> pts = LoadTrailPts(path);
        if (pts.Count < 2) { Console.WriteLine("follow result=nofile file=" + path + " points=" + pts.Count); return; }
        // Walk units from here on (see FollowUnit); only printed / logged positions go back to map units.
        foreach (double[] pt in pts) { pt[0] *= FollowUnit; pt[1] *= FollowUnit; }
        duty = Math.Max(10, Math.Min(100, duty));
        int last = pts.Count - 1;
        FineReset();
        if (FineResume(Grab())) Console.WriteLine("  fine position resumed from " + Csv3(FineX) + "," + Csv3(FineY));
        Stopwatch sw0 = Stopwatch.StartNew();
        while (!FineValid && sw0.ElapsedMilliseconds < 2000) { FineUpdate(Grab()); if (!FineValid) Thread.Sleep(100); }
        if (!FineValid) { Console.WriteLine("follow result=nopos"); return; }
        double fx = FineX * FollowUnit, fy = FineY * FollowUnit;
        // The caller puts the character near the start: only the first 12 points may be the start.
        int idx = 0; double startD = double.MaxValue;
        for (int i = 0; i <= Math.Min(11, last); i++)
        {
            double d = MapDist(fx, fy, pts[i][0], pts[i][1]);
            if (d < startD) { startD = d; idx = i; }
        }
        if (startD > 0.12) { Console.WriteLine("follow result=toofar dist=" + Csv3(startD) + " pos=" + Csv3(fx / FollowUnit) + "," + Csv3(fy / FollowUnit)); return; }
        // From here on idx is the trail SEGMENT (point idx to idx + 1), starting with the one after the start point.
        idx = Math.Min(idx, last - 1);
        double tSeg = SegT(pts, idx, fx, fy);
        string result = "timeout";
        int turns = 0, stalls = 0, skips = 0, reaims = 0, php = 0, prevPhp = -1, arrowCycles = 0, headCycles = 0; long cycles = 0, cycleSum = 0;
        double crossMax = 0, heading = 0;
        bool headKnown = false, fwdDown = false;
        long lastTurnEnd = -100000;
        List<double[]> hist = new List<double[]>();     // { ms, fine x, fine y } of fresh frames
        Stopwatch run = Stopwatch.StartNew();
        StreamWriter log = new StreamWriter(PathOf("follow.csv"), false);
        try
        {
            log.WriteLine("ms,tx,ty,fx,fy,idx,cross,target_x,target_y,heading,bearing,err,turn_ms,php,quality,clamp_dx,clamp_dy,travel,duty,hsrc,la,t");
            log.Flush();
            // Start: re-aim. With a readable minimap arrow that is a turn in place to the target (no blind walk);
            // without it the short straight walk that measures the heading from the displacement.
            FollowArrowOk = true; FollowTurnKey = null;
            Console.WriteLine("  follow: start idx=" + idx + "/" + last + " dist=" + Csv3(startD));
            FollowReAim(pts, idx, look, ref heading, ref headKnown, ref fwdDown);
            if (FineValid) { fx = FineX * FollowUnit; fy = FineY * FollowUnit; }
            lastTurnEnd = run.ElapsedMilliseconds;
            long stallRefMs = run.ElapsedMilliseconds; double stallRefX = fx, stallRefY = fy;
            long idxRefMs = run.ElapsedMilliseconds;    // last time the segment advanced or t grew by 0.05 (or walking resumed)
            double idxRefT = tSeg;
            int stallRun = 0, stallIdx = idx, altSide = 0;  // stalls without progress, index at the last stall, straight-trail sidestep count
            // Off-trail guard: since when the cross-track error has been above 0.06, and re-aims in a row without
            // getting back below it. Heading guard: whether a motion fix came after the last turn pulse, and how
            // many cycles in a row the direction of travel has disagreed with the heading estimate.
            long offSince = -1; int reaimRun = 0, slideRun = 0;
            bool fixSincePulse = true;
            int arrowBad = 0;   // comparable cycles in a row where the arrow and the direction of travel disagree
            while (true)
            {
                long cyc = run.ElapsedMilliseconds;
                if (cyc >= maxMs) { result = "timeout"; break; }
                Frame f = Grab();
                long frameClock = Clock.ElapsedMilliseconds;    // moment of this picture (for the remaining-turn check)
                // Same guards as GoTo: one odd frame is forgiven, 800 ms of it is not; the options panel pauses.
                if (!OptionsOpen(f) && !ExpectedCharacter(f))
                {
                    if (FollowTurnRelease()) lastTurnEnd = run.ElapsedMilliseconds;
                    if (fwdDown) { Up(KeyForward); fwdDown = false; }
                    bool back = false; long g0 = run.ElapsedMilliseconds;
                    while (run.ElapsedMilliseconds - g0 < 800) { Thread.Sleep(150); if (ExpectedCharacter(Grab())) { back = true; break; } }
                    if (!back) { result = "notexpected"; break; }
                    hist.Clear(); stallRefMs = run.ElapsedMilliseconds; idxRefMs = stallRefMs; maxMs += (int)(run.ElapsedMilliseconds - cyc);
                    continue;
                }
                if (OptionsOpen(f))
                {
                    if (FollowTurnRelease()) lastTurnEnd = run.ElapsedMilliseconds;
                    ReleaseAll(); fwdDown = false;
                    Console.WriteLine("  options panel is open: standing still");
                    for (int w = 0; w < 600 && OptionsOpen(Grab()); w++) Thread.Sleep(1000);
                    hist.Clear(); stallRefMs = run.ElapsedMilliseconds; idxRefMs = stallRefMs; maxMs += (int)(run.ElapsedMilliseconds - cyc);
                    continue;
                }
                bool fresh = FineUpdate(f);
                FineSaveIfPinned();
                if (FineValid) { fx = FineX * FollowUnit; fy = FineY * FollowUnit; }
                php = Read(f).Php;
                // Heading source: the minimap arrow when readable ("a"), else motion / dead reckoning ("m").
                double arrowDeg = 0;
                bool arrowNow = FollowArrowOk && FollowReadHeading(f, out arrowDeg);
                if (arrowNow) { heading = arrowDeg; headKnown = true; arrowCycles++; }
                headCycles++;
                long now = run.ElapsedMilliseconds;
                if (fresh) hist.Add(new double[] { now, fx, fy });
                while (hist.Count > 0 && now - hist[0][0] > 1000) hist.RemoveAt(0);
                // Progress by projection on the current segment (idx = segment): move to the next segment when the
                // projection has passed its end (t >= 1) or the end point is within 0.02; at most 3 per cycle, never
                // back. The old rule (advance while the next POINT is at least as near) never advanced on a sparse,
                // hand-made trail (points 0.5-1.0 apart): the character orbited a point for 100 s. Still never a
                // search over the whole file (the spiral ramp passes over itself).
                int idxBefore = idx;
                tSeg = SegT(pts, idx, fx, fy);
                for (int adv = 0; adv < 3 && idx < last - 1; adv++)
                {
                    if (tSeg < 1 && MapDist(fx, fy, pts[idx + 1][0], pts[idx + 1][1]) > 0.02) break;
                    idx++; tSeg = SegT(pts, idx, fx, fy);
                }
                // Hang rule: same segment and t not grown by 0.05 in 2.5 s of walking, end point close by: take it.
                if (idx != idxBefore || tSeg > idxRefT + 0.05) { idxRefMs = now; idxRefT = tSeg; }
                else if (now - idxRefMs >= 2500 && idx < last - 1 && MapDist(fx, fy, pts[idx + 1][0], pts[idx + 1][1]) <= 0.07)
                {
                    idx++; tSeg = SegT(pts, idx, fx, fy); skips++; idxRefMs = now; idxRefT = tSeg;
                    Console.WriteLine("  follow: skipped to segment " + idx + " (no progress for 2.5 s)");
                }
                double cross = SegDist(fx, fy, pts[idx][0], pts[idx][1], pts[idx + 1][0], pts[idx + 1][1]);
                crossMax = Math.Max(crossMax, cross);
                // Short look-ahead (0.02) where the trail bends by 50 degrees or more just ahead: with the normal one
                // the target was already round a right-angle corner, the character cut it and hit a post on the
                // inside. Bends are measured at every trail point within 0.06 along the trail from the projection.
                double laUse = look;
                {
                    double tcl = Math.Max(0, Math.Min(1, tSeg));
                    double along = (1 - tcl) * MapDist(pts[idx][0], pts[idx][1], pts[idx + 1][0], pts[idx + 1][1]);
                    double bend = 0;
                    for (int j = idx + 1; j < last && along <= 0.06 && j <= idx + 30; j++)
                    {
                        bend = Math.Max(bend, TrailBendAt(pts, j, 0.06));
                        along += MapDist(pts[j][0], pts[j][1], pts[j + 1][0], pts[j + 1][1]);
                    }
                    if (bend >= 50) laUse = Math.Min(look, 0.02);
                }
                double tgx, tgy;
                TrailAheadFrom(pts, idx, tSeg, laUse, out tgx, out tgy);
                double brg = BearingDeg(fx, fy, tgx, tgy);
                // Forward duty: only what the caller asked for (default 100 = held the whole run). The automatic
                // slow-down for sharp bends was removed: the owner wants one continuous movement, not a stutter.
                int curDuty = duty;
                // Arrival needs the position near the last point AND the index at the end: the index alone reached
                // the last point once while 0.19 away (after a slide round the deck), and the last point of a
                // spiral lies over a point one turn earlier. Index at the end but still far: steer on to it.
                // (Segments: the last segment and past its end, or within 0.04 of the last point.)
                if (idx == last - 1 && (tSeg >= 1 || MapDist(fx, fy, pts[last][0], pts[last][1]) <= 0.04))
                {
                    FollowLog(log, now, fx, fy, idx, cross, tgx, tgy, headKnown, heading, brg, 0, 0, php, false, 0, curDuty, arrowNow, laUse, tSeg);
                    result = "arrived"; break;
                }
                if (prevPhp > 0 && php > 0 && php <= prevPhp - 3)
                {
                    // Confirm before stopping: one frame once read 70 between two frames of 100 while the character
                    // stood still out of combat. A fall only when 3 more readings, 120 ms apart, are all low too.
                    if (FollowTurnRelease()) lastTurnEnd = run.ElapsedMilliseconds;
                    if (fwdDown) { Up(KeyForward); fwdDown = false; }
                    bool allLow = true; int okVal = 0;
                    for (int r = 0; r < 3; r++)
                    {
                        Thread.Sleep(120);
                        int p2 = Read(Grab()).Php;
                        if (p2 > 0 && p2 <= prevPhp - 3) continue;
                        allLow = false; okVal = p2;
                        if (p2 >= prevPhp - 2) break;     // back within 2: clearly a glitch
                    }
                    if (allLow)
                    {
                        FollowLog(log, now, fx, fy, idx, cross, tgx, tgy, headKnown, heading, brg, 0, 0, php, false, 0, curDuty, arrowNow, laUse, tSeg);
                        result = "fell"; break;
                    }
                    Console.WriteLine("  follow: health reading glitch (" + php + " then " + okVal + ") ignored");
                    php = prevPhp;
                    hist.Clear();
                    Down(KeyForward); fwdDown = true;
                    stallRefMs = run.ElapsedMilliseconds; stallRefX = fx; stallRefY = fy;
                }
                if (php > 0) prevPhp = php;
                // Heading fix from the displacement over the last 250-450 ms, when no turn happened in that window.
                for (int i = hist.Count - 1; i >= 0; i--)
                {
                    double age = now - hist[i][0];
                    if (age < 250) continue;
                    if (age <= 450 && FollowTurnKey == null && hist[i][0] >= lastTurnEnd && MapDist(hist[i][1], hist[i][2], fx, fy) >= 0.012)
                    {
                        if (!arrowNow) { heading = Math.Atan2(fy - hist[i][2], (fx - hist[i][1]) * MapAspect) * 180 / Math.PI; headKnown = true; }
                        fixSincePulse = true;
                    }
                    break;
                }
                // Direction of travel over the last 300-500 ms, turn keys or not (for the sliding check).
                double travel = 0, travelDist = 0, travelT0 = 0; bool travelKnown = false;
                for (int i = hist.Count - 1; i >= 0; i--)
                {
                    double age = now - hist[i][0];
                    if (age < 300) continue;
                    travelDist = MapDist(hist[i][1], hist[i][2], fx, fy);
                    if (age <= 500 && travelDist >= 0.012)
                    {
                        travel = Math.Atan2(fy - hist[i][2], (fx - hist[i][1]) * MapAspect) * 180 / Math.PI;
                        travelKnown = true; travelT0 = hist[i][0];
                    }
                    break;
                }
                // Safety net for the arrow: with no turn key in the travel window and the position clearly moving
                // (0.02 or more), arrow and travel more than 60 degrees apart in 4 comparable cycles running means
                // the arrow is misread (a mark on top of it, as once in the tower): use motion for the rest of the run.
                // The count is not cleared by the sliding handling, so a "slide" that persists after the sidestep
                // and the arrow re-aim also ends up here.
                // "No turn key in the window" includes a turn key held right now.
                bool noTurnInWindow = travelKnown && FollowTurnKey == null && travelT0 >= lastTurnEnd;
                if (arrowNow && noTurnInWindow && travelDist >= 0.02)
                {
                    if (Math.Abs(NormDeg(travel - arrowDeg)) > 60) arrowBad++; else arrowBad = 0;
                    if (arrowBad >= 4)
                    {
                        FollowArrowOk = false; arrowNow = false; arrowCycles--;
                        heading = travel; headKnown = true;
                        Console.WriteLine("  follow: minimap arrow disagrees with travel, not used any more");
                    }
                }
                if (cross > 0.13)
                {
                    FollowLog(log, now, fx, fy, idx, cross, tgx, tgy, headKnown, heading, brg, 0, 0, php, travelKnown, travel, curDuty, arrowNow, laUse, tSeg);
                    FollowTurnRelease();
                    ReleaseAll(); fwdDown = false;
                    Console.WriteLine("  follow: off the trail at idx " + idx + " pos " + Csv3(fx / FollowUnit) + "," + Csv3(fy / FollowUnit) + " cross " + Csv3(cross));
                    result = "offtrail"; break;
                }
                // Steering. After a pulse, no further pulse until a motion fix has come or 450 ms have passed (unless
                // far off): a pulse in nearly every cycle never let a fix happen, and the dead-reckoned heading ran
                // away while the character slid along the railing.
                double err = 0, ae = 0; int turnMs = 0;
                bool steer = headKnown && MapDist(fx, fy, tgx, tgy) >= 0.005;
                if (steer) { err = NormDeg(brg - heading); ae = Math.Abs(err); }
                // Arrow steering keeps a turn key down across cycles. Let go when on target, past it (sign flipped),
                // held longer than the press error needs (x1.5 + 150 ms), or the arrow is not readable now.
                if (FollowTurnKey != null)
                {
                    bool flipped = steer && ((FollowTurnKey == "RIGHT") != (err > 0));
                    bool capped = Clock.ElapsedMilliseconds - FollowTurnStart > FollowTurnErr0 / TurnDegPerMs * 1.5 + 150;
                    if (!arrowNow || !steer || ae <= 5 || flipped || capped)
                    {
                        FollowTurnRelease(); lastTurnEnd = run.ElapsedMilliseconds;
                    }
                }
                if (steer)
                {
                    string dir = err > 0 ? "RIGHT" : "LEFT";
                    bool mayPulse = fixSincePulse || now - lastTurnEnd >= 450 || ae > 60;
                    if (arrowNow && ae > 100)
                    {
                        // Very large error with the arrow: correct standing still, not while running into a wall.
                        if (FollowTurnRelease()) lastTurnEnd = run.ElapsedMilliseconds;
                        if (fwdDown) { Up(KeyForward); fwdDown = false; }
                        double got;
                        FollowFace(brg, out got);
                        double hn;
                        if (FollowReadHeading(Grab(), out hn)) heading = hn;
                        turns++;
                        hist.Clear(); lastTurnEnd = run.ElapsedMilliseconds; fixSincePulse = false;
                        Down(KeyForward); fwdDown = true;
                        stallRefMs = run.ElapsedMilliseconds; stallRefX = fx; stallRefY = fy;
                    }
                    else if (arrowNow)
                    {
                        // 6..100 degrees: keep running and hold the turn key; later cycles (or the short check
                        // below) let go of it.
                        if (FollowTurnKey == null && ae > 6)
                        {
                            Down(dir); FollowTurnKey = dir; FollowTurnStart = Clock.ElapsedMilliseconds; FollowTurnErr0 = ae;
                            turns++;
                        }
                    }
                    else if (ae > 100)
                    {
                        // Far off: stop, turn the whole way, walk on; the old displacements no longer say anything.
                        if (fwdDown) { Up(KeyForward); fwdDown = false; }
                        int ms = (int)Math.Min(1000, ae / TurnDegPerMs);
                        double h0 = HeadingDeg; Hold(dir, ms); heading = NormDeg(heading + (HeadingDeg - h0));
                        turnMs = err > 0 ? ms : -ms; turns++;
                        hist.Clear(); lastTurnEnd = run.ElapsedMilliseconds; fixSincePulse = false;
                        Down(KeyForward); fwdDown = true;
                        stallRefMs = run.ElapsedMilliseconds; stallRefX = fx; stallRefY = fy;
                    }
                    else if (ae > 6 && mayPulse)
                    {
                        // Short pulse, 70% of the error, while still walking (the forward key stays down).
                        int ms = (int)Math.Min(110, ae / TurnDegPerMs * 0.7);
                        double h0 = HeadingDeg; Hold(dir, ms); heading = NormDeg(heading + (HeadingDeg - h0));
                        turnMs = err > 0 ? ms : -ms; turns++;
                        lastTurnEnd = run.ElapsedMilliseconds; fixSincePulse = false;
                    }
                }
                if (FollowTurnKey != null)
                {
                    long downMs = Clock.ElapsedMilliseconds - FollowTurnStart;
                    turnMs = (int)(FollowTurnKey == "RIGHT" ? downMs : -downMs);
                }
                FollowLog(log, now, fx, fy, idx, cross, tgx, tgy, headKnown, heading, brg, err, turnMs, php, travelKnown, travel, curDuty, arrowNow, laUse, tSeg);
                // Sliding: travel and heading estimate disagree by more than 50 degrees three cycles running, so the
                // character is being pushed along something. Handled like a stall (counts toward "stuck"), then re-aim.
                // With the arrow, not while turning or just after (travel then lags the heading through a held turn of
                // up to 100 degrees); with motion as before (short pulses only).
                bool slideComparable = travelKnown && FollowTurnKey == null && (!arrowNow || travelT0 >= lastTurnEnd);
                if (slideComparable && headKnown && Math.Abs(NormDeg(travel - heading)) > 50) slideRun++; else slideRun = 0;
                // Off the trail for more than 600 ms: re-aim; a third re-aim in a row that does not help ends the run.
                if (cross > 0.06) { if (offSince < 0) offSince = now; }
                else { offSince = -1; reaimRun = 0; }
                // Stall: hardly moved for 1.5 s while walking.
                bool moved = MapDist(fx, fy, stallRefX, stallRefY) >= 0.008;
                if (moved) { stallRefMs = now; stallRefX = fx; stallRefY = fy; }
                if (slideRun >= 3 || (!moved && now - stallRefMs >= 1500))
                {
                    // Back off, turn 35 degrees toward the inside of the trail's curve and walk 450 ms: what freed
                    // the character by hand at a tight spot near the top of the tower ramp, where it stood exactly
                    // on the trail (cross-track 0.004) and plain retries failed. Give up after 5 stalls with less
                    // than 3 points of progress between them.
                    bool sliding = slideRun >= 3;
                    stalls++;
                    if (idx - stallIdx >= 3) stallRun = 0;
                    stallRun++; stallIdx = idx;
                    if (stallRun >= 5) { result = "stuck"; break; }
                    string why = sliding
                        ? "sliding at idx " + idx + " (heading " + Math.Round(NormDeg(heading)).ToString(Inv) + ", travel " + Math.Round(NormDeg(travel)).ToString(Inv) + "): backing off"
                        : "stalled at idx " + idx + ": backing off";
                    FollowSidestep(pts, idx, why, stallRun, ref altSide, ref heading, ref fwdDown);
                    if (sliding)
                    {
                        reaims++;
                        FollowReAim(pts, idx, laUse, ref heading, ref headKnown, ref fwdDown);
                    }
                    lastTurnEnd = run.ElapsedMilliseconds; fixSincePulse = false;
                    hist.Clear(); slideRun = 0;
                    if (FineValid) { fx = FineX * FollowUnit; fy = FineY * FollowUnit; }
                    stallRefMs = run.ElapsedMilliseconds; stallRefX = fx; stallRefY = fy;
                }
                else if (offSince >= 0 && now - offSince > 600)
                {
                    if (reaimRun >= 3)
                    {
                        FollowTurnRelease();
                        ReleaseAll(); fwdDown = false;
                        Console.WriteLine("  follow: off the trail at idx " + idx + " pos " + Csv3(fx / FollowUnit) + "," + Csv3(fy / FollowUnit) + " cross " + Csv3(cross) + " after 3 re-aims");
                        result = "offtrail"; break;
                    }
                    reaimRun++; reaims++;
                    FollowReAim(pts, idx, laUse, ref heading, ref headKnown, ref fwdDown);
                    lastTurnEnd = run.ElapsedMilliseconds; fixSincePulse = false;
                    hist.Clear(); slideRun = 0; offSince = run.ElapsedMilliseconds;
                    if (FineValid) { fx = FineX * FollowUnit; fy = FineY * FollowUnit; }
                    stallRefMs = run.ElapsedMilliseconds; stallRefX = fx; stallRefY = fy;
                }
                // Short turn finish: the character turns 18 degrees per 100 ms, so when the error left after the time
                // already turned (since the picture, or since the press if later) is under 20 degrees, wait exactly
                // that long and let go now instead of at the next cycle: exact small turns without a stop.
                if (FollowTurnKey != null && arrowNow && steer)
                {
                    long since = Clock.ElapsedMilliseconds - Math.Max(frameClock, FollowTurnStart);
                    double rem = ae - since * TurnDegPerMs;
                    if (rem < 20)
                    {
                        int ms = (int)Math.Min(100, Math.Max(0, rem / TurnDegPerMs));
                        if (ms > 0) Thread.Sleep(ms);
                        FollowTurnRelease(); lastTurnEnd = run.ElapsedMilliseconds;
                    }
                }
                // Rest of the ~100 ms cycle; with duty < 100 the forward key is up for (100 - duty)% of each 250 ms.
                long until = cyc + 100;
                do
                {
                    bool want = curDuty >= 100 || (run.ElapsedMilliseconds % 250) < curDuty * 250 / 100;
                    if (want && !fwdDown) { Down(KeyForward); fwdDown = true; }
                    else if (!want && fwdDown) { Up(KeyForward); fwdDown = false; }
                    long left = until - run.ElapsedMilliseconds;
                    if (left > 0) Thread.Sleep((int)Math.Min(left, curDuty >= 100 ? left : 10));
                } while (run.ElapsedMilliseconds < until);
                cycles++; cycleSum += run.ElapsedMilliseconds - cyc;
            }
        }
        finally
        {
            try { FollowTurnRelease(); } catch { }
            FollowTurnKey = null;
            ReleaseAll();
            log.Close();
            FineSave();
        }
        Console.WriteLine("follow result=" + result + " idx=" + (idx + 1) + "/" + last +" pos=" + Csv3(fx / FollowUnit) + "," + Csv3(fy / FollowUnit) + " cross_max=" + Csv3(crossMax) +
                          " ms=" + run.ElapsedMilliseconds + " turns=" + turns + " stalls=" + stalls + " skips=" + skips + " reaims=" + reaims + " arrow=" + arrowCycles + "/" + headCycles + " cycle_ms=" + (cycles > 0 ? (cycleSum / cycles).ToString(Inv) : "0"));
    }

    // ---------------------------------------------------------------- Steps
    static double F(string s) { return double.Parse(s, Inv); }

    static void Step(string s)
    {
        string[] a = s.Split(':');
        switch (a[0].ToLowerInvariant())
        {
            case "key": Hold(a[1], int.Parse(a[2])); break;
            case "tap": Tap(a[1]); break;
            case "kd": Down(a[1]); Thread.Sleep(30); break;
            case "ku": Up(a[1]); Thread.Sleep(30); break;
            case "wait": Thread.Sleep(int.Parse(a[1])); break;
            case "bmove": MouseMsg(0x0200, F(a[1]), F(a[2]), 0); Thread.Sleep(120); break;
            case "blclick": Click(F(a[1]), F(a[2]), false); break;
            case "wheel": Wheel(F(a[1]), F(a[2]), int.Parse(a[3])); break;
            case "heading":
                {
                    double d;
                    Console.WriteLine(ReadHeading(Grab(), out d) ? "heading " + Math.Round(d).ToString(Inv) + " (0 = east, 90 = south)" : "heading unreadable");
                    break;
                }
            case "facedeg": FaceBearing(double.Parse(a[1], Inv)); break;      // facedeg:<degrees>
            case "turnrate":    // turnrate:<ms>  measure degrees per millisecond of a RIGHT turn with the minimap arrow
                {
                    double h0, h1; int ms = int.Parse(a[1]);
                    if (!ReadHeading(Grab(), out h0)) { Console.WriteLine("turnrate: heading unreadable"); break; }
                    Hold("RIGHT", ms); Thread.Sleep(200);
                    if (!ReadHeading(Grab(), out h1)) { Console.WriteLine("turnrate: heading unreadable after the turn"); break; }
                    double dd = NormDeg(h1 - h0); if (dd < 0) dd += 360;
                    Console.WriteLine("turnrate " + ms + " ms: " + Math.Round(h0) + " -> " + Math.Round(h1) + " = " + Math.Round(dd) + " deg, " + (dd / ms).ToString("0.000", Inv) + " deg/ms");
                    break;
                }
            case "ctm": ClickToMove = a[1] == "1"; Console.WriteLine("click-to-move mode " + (ClickToMove ? "on" : "off")); break;
            case "numread":
                {
                    Frame f = Grab();
                    Console.WriteLine("numread bag_free=" + BagFree(f) + " (\"" + ReadNumText(f, BagFreeRect) + "\") ammo=" + AmmoCount(f) + " (\"" + ReadNumText(f, AmmoRect) + "\") options_open=" + OptionsOpen(f));
                    break;
                }
            case "numteach":    // numteach:<bag|ammo>:<characters shown now>
                {
                    Rectangle rc = a[1] == "bag" ? BagFreeRect : AmmoRect;
                    NumTeach(RectPixels(Grab(), rc), rc.Width, rc.Height, a[2]);
                    break;
                }
            case "numteachfile":    // numteachfile:<png saved by the helper>:<characters in it>
                {
                    int w, h; int[] px = LoadPng(PathOf(a[1]), out w, out h);
                    NumTeach(px, w, h, a[2]);
                    break;
                }
            case "errread":
                {
                    Frame f = Grab();
                    List<ErrLine> ls = ReadErrLines(f);
                    Console.WriteLine("errread lines=" + ls.Count + " names=" + string.Join(",", ErrorNames(f).ToArray()));
                    foreach (ErrLine l in ls) Console.WriteLine("  line at " + l.X0 + "," + l.Y0 + " size " + l.W + "x" + l.H + " set=" + l.Set);
                    break;
                }
            case "errteach":    // errteach:<name>  save the newest (lowest) red message on screen under this name
                {
                    List<ErrLine> ls = ReadErrLines(Grab());
                    if (ls.Count == 0) { Console.WriteLine("errteach: no red message on screen"); break; }
                    SaveErrTpl(a[1], ls[ls.Count - 1]);
                    Console.WriteLine("errteach saved err_" + a[1] + ".txt size " + ls[ls.Count - 1].W + "x" + ls[ls.Count - 1].H);
                    break;
                }
            case "brclick": Click(F(a[1]), F(a[2]), true); break;
            case "shot": Shot(a[1], 0, 0, 1, 1, MaxW); break;
            case "crop":
                {
                    string[] c = a[2].Split(',');
                    Shot(a[1], F(c[0]), F(c[1]), F(c[2]), F(c[3]), a.Length > 3 ? int.Parse(a[3]) : MaxW);
                    break;
                }
            case "zcrop":   // zcrop:<file>:<x>,<y>,<w>,<h>:<zoom>   client pixels, nearest neighbour
                {
                    string[] c = a[2].Split(','); int z = a.Length > 3 ? int.Parse(a[3]) : 4;
                    Rectangle rc = new Rectangle(int.Parse(c[0]), int.Parse(c[1]), int.Parse(c[2]), int.Parse(c[3]));
                    using (Bitmap full = GrabBitmap()) SaveRegion(full, rc, a[1], rc.Width * z, rc.Height * z, true);
                    break;
                }
            case "row":     // row:<y>:<x0>:<x1>:<step>
                {
                    Frame f = Grab(); int y = int.Parse(a[1]), st = a.Length > 4 ? int.Parse(a[4]) : 1;
                    StringBuilder sb = new StringBuilder("row y=" + y + ":");
                    for (int x = int.Parse(a[2]); x <= int.Parse(a[3]); x += st) sb.Append(" " + x + "=" + f.At(x, y).ToString("X6"));
                    Console.WriteLine(sb.ToString());
                    break;
                }
            case "col":     // col:<x>:<y0>:<y1>:<step>
                {
                    Frame f = Grab(); int x = int.Parse(a[1]), st = a.Length > 4 ? int.Parse(a[4]) : 1;
                    StringBuilder sb = new StringBuilder("col x=" + x + ":");
                    for (int y = int.Parse(a[2]); y <= int.Parse(a[3]); y += st) sb.Append(" " + y + "=" + f.At(x, y).ToString("X6"));
                    Console.WriteLine(sb.ToString());
                    break;
                }
            case "state": Console.WriteLine("state " + Read(Grab())); break;
            case "kill": Kill(a.Length > 1 ? int.Parse(a[1]) : 30000); break;
            case "savetpl": SaveNameTpl(a[1]); break;
            case "nametest":
                {
                    Frame f = Grab();
                    Console.WriteLine("nametest strip=" + NameStripKind(f) + " (by " + (NameByInk ? "ink" : "colour") + ")");
                    foreach (Tpl t in LoadNameTpls()) Console.WriteLine("nametest " + t.Name + " diff=" + TplDiff(f, t));
                    int bd; string bw = MatchName(f, LoadNameTpls(), out bd);
                    Console.WriteLine("nametest result=" + (bw ?? "none") + " best=" + bd);
                    break;
                }
            case "nametestfile":    // nametestfile:<strip png>  a bare name strip (148 x 16) against all templates
                {
                    string sp = s.Substring(s.IndexOf(':') + 1);
                    using (Bitmap b0 = new Bitmap(sp))
                    using (Bitmap c = b0.Clone(new Rectangle(0, 0, b0.Width, b0.Height), PixelFormat.Format32bppArgb))
                    {
                        int w = c.Width, h = c.Height; int[] px = new int[w * h];
                        BitmapData d = c.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                        try { Marshal.Copy(d.Scan0, px, 0, px.Length); } finally { c.UnlockBits(d); }
                        string kind = StripKind(px);
                        string bestN = null; int bestD = 255;
                        StringBuilder sb = new StringBuilder();
                        foreach (Tpl t in LoadNameTpls())
                        {
                            int dist = (t.W == w && t.H == h) ? InkDist(px, w, h, t) : 255;
                            long sum = 0;
                            if (t.W == w && t.H == h)
                                for (int i = 0; i < px.Length; i++)
                                {
                                    int a1 = px[i], b1 = t.Px[i];
                                    sum += Math.Abs(((a1 >> 16) & 255) - ((b1 >> 16) & 255)) + Math.Abs(((a1 >> 8) & 255) - ((b1 >> 8) & 255)) + Math.Abs((a1 & 255) - (b1 & 255));
                                }
                            int old = (t.W == w && t.H == h) ? (int)(sum / (3L * w * h)) : 255;
                            sb.Append(" ").Append(t.Name).Append('=').Append(dist).Append('/').Append(old);
                            if (dist < bestD) { bestD = dist; bestN = t.Name; }
                        }
                        bool acc = (kind == "red" || kind == "yellow") && bestD <= NameInkMaxDist;
                        Console.WriteLine("nametestfile " + Path.GetFileName(sp) + " strip=" + kind + " best=" + (bestN ?? "-") + ":" + bestD + " -> " + (acc ? "ACCEPT " + bestN : "reject") + " | ink/old:" + sb);
                    }
                    break;
                }
            case "savewintitle":    // savewintitle:<name>  the title of the open NPC window -> templates\title_<name>.png
                {
                    Directory.CreateDirectory(TplDir());
                    string tp = Path.Combine(TplDir(), "title_" + a[1] + ".png");
                    using (Bitmap full = GrabBitmap()) SaveRegion(full, WinTitleRect, tp, WinTitleRect.Width, WinTitleRect.Height, true);
                    Console.WriteLine("savewintitle: saved " + tp);
                    break;
                }
            case "wintitle":        // wintitle:<template png or name>  is that NPC's window open? (1.00 = same title)
                {
                    string tp = a[1];
                    if (!tp.Contains(".")) tp = "title_" + tp + ".png";
                    if (!Path.IsPathRooted(tp)) tp = Path.Combine(TplDir(), tp);
                    Console.WriteLine("wintitle match=" + WinTitleMatch(Grab(), tp).ToString("0.00", Inv));
                    break;
                }
            case "nameink": NameByInk = a[1] == "1"; Console.WriteLine("name check by " + (NameByInk ? "ink" : "colour")); break;
            case "loot":
                {
                    string how = Loot(a[1], a.Length > 2 && a[2] == "near");
                    Console.WriteLine("loot " + (how == null ? "NOT CONFIRMED" : how));
                    break;
                }
            case "chatlines":   // calibration: the loot lines found in the chat log
                {
                    foreach (LootLine l in ReadLootLines(Grab())) Console.WriteLine("lootline top=" + l.Top + " slot=" + l.Slot + " sig=" + l.Sig.ToString("X8"));
                    Console.WriteLine("chatlines done");
                    break;
                }
            case "chatsig":     // calibration: how much loot text the bottom chat lines hold right now
                {
                    ChatSig cs = ReadChat(Grab());
                    Console.WriteLine("chatsig text_pixels=" + cs.Count + " green=" + cs.Green + " newest_green=" + cs.GreenBottom);
                    break;
                }
            case "plates":      // where the outline of the selected nameplate is (dx = pixels right of screen centre)
                {
                    Frame f = Grab(); St st = Read(f);
                    Plate t = SelectedPlate(f);
                    Console.WriteLine("plates target=" + (t == null ? "none" : "dx=" + (t.Cx - f.W / 2) + " x=" + t.X0 + ".." + t.X1 + " y=" + t.Y0 + ".." + t.Y1) + " | " + st);
                    break;
                }
            case "face": Console.WriteLine("face " + (FaceTarget() ? "ok" : "no plate")); break;
            case "platedebug":
                {
                    PlateDebug = true;
                    Frame f = Grab(); Plate t = SelectedPlate(f);
                    PlateDebug = false;
                    Console.WriteLine("platedebug -> " + (t == null ? "none" : "x=" + t.X0 + ".." + t.X1 + " y=" + t.Y0 + ".." + t.Y1) + " | " + Read(f));
                    break;
                }
            case "spin": Console.WriteLine("spin " + (SpinToTarget(2300) ? "found" : "not found")); break;
            case "baginfo":
                {
                    int fr, ar;
                    Console.WriteLine(BagInfo(out fr, out ar) ? "baginfo free_slots=" + fr + " arrow_stacks=" + ar : "baginfo unreadable");
                    break;
                }
            case "hunt": Hunt(int.Parse(a[1]), a[2], a.Length > 3 ? int.Parse(a[3]) * 1000 : 180000, a.Length > 4 && a[4] == "roam"); break;
            case "coorddump":   // calibration: show how the coordinate text is cut into glyphs
                {
                    Frame f = Grab(); Rectangle rc = CoordRect;
                    foreach (Glyph g in SegmentCoord(CoordPixels(f), rc.Width, rc.Height))
                    {
                        Console.WriteLine("glyph x=" + g.X + " top=" + g.Top + " w=" + g.W + " h=" + g.H + " -> " + Classify(g));
                        for (int r = 0; r < g.H; r++) Console.WriteLine("   " + g.Bits.Substring(r * g.W, g.W));
                    }
                    break;
                }
            case "coordgrab": CoordGrab(a[1], int.Parse(a[2]), int.Parse(a[3])); break;
            case "coordteach": CoordTeach(a[1]); break;
            case "pos":
                {
                    double x, y; Frame f = Grab();
                    if (ReadPos(f, out x, out y)) Console.WriteLine("pos x=" + x.ToString(Inv) + " y=" + y.ToString(Inv) + (OutsideBox(x, y) ? " (outside the hunting area)" : ""));
                    else Console.WriteLine("pos unreadable: " + ReadCoordText(CoordPixels(f), CoordRect.Width, CoordRect.Height));
                    break;
                }
            case "turncal":     // turncal:<ms>  measure the turn rate: run, turn right for <ms>, run, compare headings
                {
                    double x0, y0, x1, y1, x2, y2, x3, y3;
                    if (!ReadPos(out x0, out y0)) { Console.WriteLine("turncal nopos"); break; }
                    Hold(KeyForward, 3500); Thread.Sleep(300); ReadPos(out x1, out y1);
                    Hold("RIGHT", int.Parse(a[1])); Thread.Sleep(200); ReadPos(out x2, out y2);
                    Hold(KeyForward, 3500); Thread.Sleep(300); ReadPos(out x3, out y3);
                    double h1 = BearingDeg(x0, y0, x1, y1), h2 = BearingDeg(x2, y2, x3, y3);
                    Console.WriteLine("turncal h1=" + h1.ToString("F0", Inv) + " h2=" + h2.ToString("F0", Inv) + " turned=" + NormDeg(h2 - h1).ToString("F0", Inv) +
                                      " deg_per_ms=" + (NormDeg(h2 - h1) / int.Parse(a[1])).ToString("F3", Inv) +
                                      " moved1=" + MapDist(x0, y0, x1, y1).ToString("F2", Inv) + " moved2=" + MapDist(x2, y2, x3, y3).ToString("F2", Inv));
                    break;
                }
            case "waithp":      // waithp:<pct>[:<seconds>]  stand until health is back, fighting back if attacked
                {
                    int want = a.Length > 1 && a[1] != "" ? int.Parse(a[1]) : 90;
                    int maxW = a.Length > 2 && a[2] != "" ? int.Parse(a[2]) * 1000 : 60000;
                    Stopwatch ww = Stopwatch.StartNew();
                    string wr = "timeout"; int wf = 0, php = -1;
                    string oldKey = FightKey; FightKey = "f";
                    try
                    {
                        while (ww.ElapsedMilliseconds < maxW)
                        {
                            Frame hf = Grab(); St hs = Read(hf); php = hs.Php;
                            if (hs.Php == 0 && ReleaseDialogShown(hf)) { wr = "dead"; break; }
                            if (hs.Php >= want) { wr = "ok"; break; }
                            if (InCombat(hf)) { wf++; if (!FightBack("f")) { wr = "dead"; break; } continue; }
                            Thread.Sleep(500);
                        }
                    }
                    finally { FightKey = oldKey; }
                    php = Read(Grab()).Php;
                    Console.WriteLine("waithp result=" + wr + " php=" + php + " ms=" + ww.ElapsedMilliseconds + " fights=" + wf);
                    break;
                }
            case "fightwalk":
                FightWalk(F(a[1]), F(a[2]), a.Length > 3 && a[3] != "" ? F(a[3]) : 0.2, a.Length > 4 && a[4] != "" ? int.Parse(a[4]) * 1000 : 45000, a.Length > 5 && a[5] != "" ? a[5] : "f");
                break;
            case "goto": GoTo(F(a[1]), F(a[2]), a.Length > 3 ? F(a[3]) : 0.2, a.Length > 4 ? int.Parse(a[4]) * 1000 : 30000); break;
            case "eat": Console.WriteLine("eat " + (EatToRecover() ? "ok" : "not recovered")); break;
            case "guard": Guard(int.Parse(a[1]), a.Length > 2 ? a[2] : "f"); break;      // guard:<seconds>[:<interact key>]
            case "area":    // area:<x0>:<y0>:<x1>:<y1>:<x>,<y>/<x>,<y>/...   box the hunt may move in, and its round of points
                {
                    BoxX0 = F(a[1]); BoxY0 = F(a[2]); BoxX1 = F(a[3]); BoxY1 = F(a[4]);
                    List<double[]> pts = new List<double[]>();
                    foreach (string p in a[5].Split('/')) { string[] xy = p.Split(','); pts.Add(new double[] { F(xy[0]), F(xy[1]) }); }
                    RoamPts = pts.ToArray(); RoamIdx = -1; SellRouteKnown = false;
                    Console.WriteLine("area x " + BoxX0.ToString(Inv) + "-" + BoxX1.ToString(Inv) + " y " + BoxY0.ToString(Inv) + "-" + BoxY1.ToString(Inv) + ", " + RoamPts.Length + " points (no vendor route from here)");
                    break;
                }
            case "approach":    // approach:<x>,<y>/<x>,<y>/...   from the hunting area to (42.8, 25.2), where the known vendor route starts
                {
                    List<double[]> outR = new List<double[]>(), backR = new List<double[]>();
                    string[] ps = a[1].Split('/');
                    foreach (string p in ps) { string[] xy = p.Split(','); outR.Add(new double[] { F(xy[0]), F(xy[1]), 0.25 }); }
                    for (int i = 1; i < VendorRoute.Length; i++) outR.Add(VendorRoute[i]);
                    for (int i = 0; i < VendorRouteBack.Length - 1; i++) backR.Add(VendorRouteBack[i]);
                    for (int i = ps.Length - 1; i >= 0; i--) { string[] xy = ps[i].Split(','); backR.Add(new double[] { F(xy[0]), F(xy[1]), 0.25 }); }
                    VendorRoute = outR.ToArray(); VendorRouteBack = backR.ToArray(); SellRouteKnown = true;
                    Console.WriteLine("vendor route: " + VendorRoute.Length + " points out, " + VendorRouteBack.Length + " back");
                    break;
                }
            case "safe":    // safe:<x>,<y>/<x>,<y>/...   way out of the area to a place where nothing attacks
                {
                    List<double[]> pts = new List<double[]>();
                    foreach (string p in a[1].Split('/')) { string[] xy = p.Split(','); pts.Add(new double[] { F(xy[0]), F(xy[1]) }); }
                    SafeRoute = pts.ToArray();
                    Console.WriteLine("safe route with " + SafeRoute.Length + " points");
                    break;
                }
            case "ghost":   // ghost:<x>,<y>/<x>,<y>/...   the ghost's way from the graveyard to the edge of the hunting area
                {
                    List<double[]> pts = new List<double[]>();
                    foreach (string p in a[1].Split('/')) { string[] xy = p.Split(','); pts.Add(new double[] { F(xy[0]), F(xy[1]) }); }
                    GhostRoute = pts.ToArray();
                    Console.WriteLine("ghost route with " + GhostRoute.Length + " points");
                    break;
                }
            case "labels": RangeLabelsAlive = a[1] == "1"; Console.WriteLine("range labels " + (RangeLabelsAlive ? "used" : "ignored")); break;
            case "dialogs": { Frame df = Grab(); Console.WriteLine("dialogs release=" + ReleaseDialogShown(df) + " accept=" + AcceptDialogShown(df)); break; }
            case "fixinteract": Console.WriteLine("fixinteract " + (FixInteractKey(a.Length > 1 ? a[1] : "f") ? "ok" : "FAILED")); break;
            case "combat": Console.WriteLine("combat in_combat=" + InCombat(Grab())); break;
            case "barpage":
                {
                    Frame bf = Grab(); string t1 = "", t2 = "";
                    if (bf.W == RefW && bf.H == RefH) { int[] c1 = ButtonAvg(bf, 1), c2 = ButtonAvg(bf, 2); t1 = c1[0] + "," + c1[1] + "," + c1[2]; t2 = c2[0] + "," + c2[1] + "," + c2[2]; }
                    Console.WriteLine("barpage ready=" + ActionBarReady(bf) + " page1_match=" + BarPageMatch(bf).ToString("0.00", Inv) + " b1=" + t1 + " b2=" + t2);
                    break;
                }
            case "savebarpage":     // the page number of the current picture becomes the page-1 template
                Directory.CreateDirectory(TplDir());
                using (Bitmap full = GrabBitmap())
                    SaveRegion(full, BarPageRect, BarPageTplPath(), BarPageRect.Width, BarPageRect.Height, true);
                BarPageTpl = null;
                Console.WriteLine("savebarpage: saved " + BarPageTplPath());
                break;
            case "observe": Observe(int.Parse(a[1]), a.Length > 2 ? int.Parse(a[2]) : 1000); break;
            case "anychar":Console.WriteLine("anychar: character check skipped"); break;    // as the FIRST step it switches off the gate in Main and all in-loop character checks of this process
            case "player": { Frame pf = Grab(); Console.WriteLine("player match=" + PlayerNameMatch(pf).ToString("0.00", Inv) + " expected=" + ExpectedCharacter(pf)); break; }
            case "saveplayer":
                Directory.CreateDirectory(TplDir());
                using (Bitmap full = GrabBitmap())
                    SaveRegion(full, PlayerNameRect, PlayerTplPath(), PlayerNameRect.Width, PlayerNameRect.Height, true);
                PlayerInk = null;
                Console.WriteLine("saveplayer: saved player_name.png");
                break;
            case "gear": { int gs = GearState(Grab()), gt = GearStateStable(); Console.WriteLine("gear " + (gs == 2 ? "BROKEN" : gs == 1 ? "damaged" : "ok") + " (stable: " + (gt == 2 ? "BROKEN" : gt == 1 ? "damaged" : "ok") + ")"); break; }
            case "targets": TargetFilter = a[1].Split(','); Console.WriteLine("targets " + a[1]); break;     // targets:<name prefix>[,<prefix>...]
            case "minhp": HuntMinHpPct = int.Parse(a[1]); MinHpSet = true; Console.WriteLine("minhp " + HuntMinHpPct); break;
            case "resthp": RetreatHpPct = int.Parse(a[1]); Console.WriteLine("rest retreat below " + RetreatHpPct + "%"); break;     // resthp:<pct>  (Hunt: walk to the safe route's first point before resting)
            case "walkpull": WalkPull = a[1] == "1"; Console.WriteLine("walkpull " + (WalkPull ? "on" : "off")); break;
            case "noapproach": NoApproach = a[1] == "1"; Console.WriteLine("no approach " + (NoApproach ? "on" : "off")); break;
            case "skills":
                KeyArcane = a.Length > 1 && a[1] != "-" && a[1] != "" ? a[1] : null;
                KeySting = a.Length > 2 && a[2] != "-" && a[2] != "" ? a[2] : null;
                KeyMark = a.Length > 3 && a[3] != "-" && a[3] != "" ? a[3] : null;
                Console.WriteLine("skills arcane=" + (KeyArcane ?? "off") + " sting=" + (KeySting ?? "off") + " mark=" + (KeyMark ?? "off"));
                break;
            case "mana": Console.WriteLine("mana pct=" + PlayerMana(Grab())); break;
            case "fullbag":
                FullBagSkip = a.Length > 1 && a[1].ToLowerInvariant() == "skip"; if (a.Length > 2) BagReserve = int.Parse(a[2]);
                Console.WriteLine("fullbag " + (FullBagSkip ? "skip" : "stop") + ", reserve " + BagReserve + " slot(s)");
                break;
            case "lootalways": LootAlways = a.Length > 1 ? a[1].Split(',') : null; Console.WriteLine("lootalways " + (LootAlways == null ? "off" : string.Join(",", LootAlways))); break;
            case "creep":
                CreepMs = int.Parse(a[1]); if (a.Length > 2) CreepMaxEstYd = F(a[2]);
                Console.WriteLine("creep " + (CreepMs > 0 ? CreepMs + " ms, only toward ones estimated at <= " + CreepMaxEstYd.ToString("0.#", Inv) + " yd" : "off"));
                break;
            case "standoff":    // standoff:<yards>[:<max ms>]  (99 = back away until the bow's number turns red)
                StandOffYd = F(a[1]); if (a.Length > 2) StandOffMaxMs = int.Parse(a[2]);
                Console.WriteLine("standoff " + (StandOffYd > 0 ? StandOffYd.ToString("0.#", Inv) + " yd, at most " + StandOffMaxMs + " ms" : "off"));
                break;
            case "post":
                PostX = F(a[1]); PostY = F(a[2]); PostHeading = F(a[3]); PostRadius = a.Length > 4 ? F(a[4]) : 0.6; PostSet = true;
                Console.WriteLine("post " + PostX.ToString(Inv) + "," + PostY.ToString(Inv) + " heading " + PostHeading.ToString("0", Inv) + " radius " + PostRadius.ToString(Inv));
                break;
            case "simplefight": SimpleFight = a[1] == "1"; Console.WriteLine("simple fight " + (SimpleFight ? "on" : "off")); break;
            case "blind": BlindModeOn = a[1] != "0"; Console.WriteLine("blind mode " + (BlindModeOn ? "on" : "off")); break;     // blind:<0|1>  (FightSimple's blind mode; 0 = backface instead)
            case "potion":      // potion:<key|->[:<pct>]  (healing potion in fights; "-" = off)
                PotionKey = a.Length > 1 && a[1].Length > 0 && a[1] != "-" ? a[1] : null;
                if (a.Length > 2) PotionPct = int.Parse(a[2]);
                Console.WriteLine("potion key=" + (PotionKey != null ? PotionKey : "-") + " below=" + PotionPct);
                break;
            case "gearcheck": GearCheck = a[1] == "1"; Console.WriteLine("gear check " + (GearCheck ? "on" : "off")); break;
            case "camera": Console.WriteLine("camera " + (SetCamera() ? "ok" : "not confirmed")); break;
            case "preflight": { bool pf; Console.WriteLine("preflight " + (Preflight(a.Length > 1 ? a[1] : "f", out pf) ? "ok" : "FAILED") + (pf ? " (bag full)" : "")); break; }
            case "ground":      // where the selected creature stands, from its plate
                {
                    Frame gf = Grab(); Plate gp = SelectedPlate(gf);
                    if (gp == null) Console.WriteLine("ground: no plate in view");
                    else { double gd, gb; PlateGround(gf, gp, out gd, out gb); Console.WriteLine(string.Format(Inv, "ground dist={0:0.0} yd bearing={1:0} deg (plate x={2} y={3})", gd, gb, gp.Cx * RefW / gf.W, gp.Y1 * RefH / gf.H)); }
                    break;
                }
            case "bars":        // red nameplate bars in view, and the bow's range mark
                {
                    Frame bf = Grab();
                    List<Bar> bl = FindHostilePlates(bf);
                    Console.WriteLine("bars " + bl.Count + " bow_range=" + BowRange(bf) + " autoshot=" + AutoShotOn(bf) + " autoattack=" + AutoAttackOn(bf));
                    foreach (Bar b in bl) Console.WriteLine("  bar x=" + b.X0 + ".." + b.X1 + " y=" + b.Y0 + ".." + b.Y1 + " w=" + b.W);
                    break;
                }
            case "pick": Console.WriteLine("pick " + (PickHostile() ? "selected" : "nothing") + " | " + Read(Grab())); break;
            case "rest": Console.WriteLine("rest " + (Rest(a.Length > 1 ? int.Parse(a[1]) : 90, 90000) ? "ok" : "not recovered")); break;
            case "fullshot":    // full-resolution PNG of the client area, for looking at details afterwards
                {
                    using (Bitmap full = GrabBitmap()) full.Save(PathOf(a[1]), ImageFormat.Png);
                    break;
                }
            case "fpstest":     // fpstest[:<seconds>]  how often the captured picture really changes (no input sent)
                FpsTest(a.Length > 1 && a[1].Length > 0 ? F(a[1]) : 3.0);
                break;
            case "filecrop":    // filecrop:<src.png>:<dst.png>:<x>,<y>,<w>,<h>:<zoom>  crop a saved fullshot
                {
                    string[] c = a[3].Split(','); int z = a.Length > 4 ? int.Parse(a[4]) : 3;
                    Rectangle rc = new Rectangle(int.Parse(c[0]), int.Parse(c[1]), int.Parse(c[2]), int.Parse(c[3]));
                    using (Bitmap src = new Bitmap(PathOf(a[1]))) SaveRegion(src, rc, a[2], rc.Width * z, rc.Height * z, true);
                    break;
                }
            case "bagstats":    // calibration: average colour of every slot position of the combined bag window
                {
                    Frame f = Grab();
                    for (int r = 0; r < BagRows; r++)
                    {
                        StringBuilder sb = new StringBuilder("bagrow " + r + ":");
                        for (int c = 0; c < BagCols; c++) { int[] v = SlotColour(f, r, c); sb.Append(" " + v[0].ToString("X2") + v[1].ToString("X2") + v[2].ToString("X2") + "/" + SlotSpread(f, r, c)); }
                        Console.WriteLine(sb.ToString());
                    }
                    break;
                }
            case "sell": Console.WriteLine("sell " + SellJunk(a[1])); break;
            case "selltrip": Console.WriteLine("selltrip " + SellTrip(a[1])); break;
            case "walkback": Console.WriteLine("walkback " + WalkBack()); break;
            case "enterarea":   // walk the vendor route's way back, but only when the character is outside the hunting box
                {
                    double ex, ey;
                    if (!ReadPos(out ex, out ey)) Console.WriteLine("enterarea: position unreadable");
                    else if (!OutsideBox(ex, ey)) Console.WriteLine("enterarea: already inside");
                    else Console.WriteLine("enterarea " + WalkBack());
                    break;
                }
            case "windows":     // calibration: is an NPC window open, and is it a merchant window
                {
                    Frame f = Grab();
                    Console.WriteLine("windows close_button=" + CloseButtonShown(f) + " merchant=" + MerchantOpen(f));
                    break;
                }
            case "cleartarget":   // ESC only when a target exists (ESC with nothing to close opens the game menu)
                {
                    Console.WriteLine(ClearTarget() ? "cleartarget done" : "cleartarget skipped (no target)");
                    break;
                }
            case "usefile":     // usefile:<png>  later steps read this saved full-size screenshot (the rest of the step is the path)
                {
                    FramePath = PathOf(string.Join(":", a, 1, a.Length - 1));
                    using (Bitmap ub = GrabBitmap()) Console.WriteLine("usefile " + FramePath + " size " + ub.Width + "x" + ub.Height);
                    break;
                }
            case "marks": PrintMarks(Grab()); break;
            case "places": PrintPlaces(); break;
            case "route": PrintRoute(a[1]); break;
            case "zone":
                LoadPlaces();
                if (!Zones.Contains(a[1])) Console.WriteLine("zone: " + a[1] + " is not in places.txt (set anyway)");
                CurZone = a[1]; Console.WriteLine("zone " + CurZone);
                break;
            case "offroad": OffRoad = F(a[1]); Console.WriteLine("offroad " + OffRoad.ToString(Inv)); break;
            case "addplace": AddPlace(a[1], a.Length > 2 && a[2] == "npc"); break;
            case "addlink": AddLink(a[1], a[2]); break;
            case "walkto": WalkTo(a[1], a.Length > 2 ? a[2] : "f"); break;
            case "trail": Trail(int.Parse(a[1]), a.Length > 2 ? int.Parse(a[2]) : 0); break;
            case "trailroute":  // trailroute:<csv>[:<tolerance>]  (a path with a drive letter keeps its colon)
                {
                    double tol = 0.12; int end = a.Length;
                    if (a.Length > 2 && TryNum(a[a.Length - 1], out tol)) end = a.Length - 1; else tol = 0.12;
                    TrailRoute(string.Join(":", a, 1, end - 1), tol);
                    break;
                }
            case "gomark":      // gomark[:<?|!|any>[:<seconds>]]
                {
                    string k = a.Length > 1 ? a[1] : "any";
                    char kind = k == "?" ? '?' : k == "!" ? '!' : 'a';
                    if (k != "?" && k != "!" && k != "any") throw new Exception("gomark: kind must be ?, ! or any");
                    GoMark(kind, a.Length > 2 ? int.Parse(a[2]) * 1000 : 40000);
                    break;
                }
            case "talk":        // talk[:<key>[:close|keep[:merchant|any]]]
                {
                    string m2 = a.Length > 2 ? a[2] : "keep", m3 = a.Length > 3 ? a[3] : "any";
                    if (m2 != "close" && m2 != "keep" && m2 != "") throw new Exception("talk: third part must be close or keep");
                    if (m3 != "merchant" && m3 != "any" && m3 != "") throw new Exception("talk: fourth part must be merchant or any");
                    Talk(a.Length > 1 && a[1].Length > 0 ? a[1] : "f", m2 == "close", m3 == "merchant");
                    break;
                }
            case "npclabels": PrintNpcLabels(Grab()); break;
            case "savenpclabel":    // savenpclabel:<name>:<index>  label <index> (npclabels order) -> templates\npclabel_<name>.png
                {
                    List<NpcLabel> ls = FindNpcLabels(Grab());
                    int idx = int.Parse(a[2]);
                    if (idx >= ls.Count) { Console.WriteLine("savenpclabel: only " + ls.Count + " label(s)"); break; }
                    NpcLabel l = ls[idx];
                    Rectangle rc = new Rectangle(l.X0 - NpcLabelPad, l.Y0 - NpcLabelPad, l.X1 - l.X0 + 1 + 2 * NpcLabelPad, l.Y1 - l.Y0 + 1 + 2 * NpcLabelPad);
                    Directory.CreateDirectory(TplDir());
                    using (Bitmap full = GrabBitmap()) SaveRegion(full, rc, NpcLabelPath(a[1]), rc.Width, rc.Height, true);
                    Console.WriteLine("savenpclabel: saved " + NpcLabelPath(a[1]) + " (" + rc.Width + "x" + rc.Height + ")");
                    break;
                }
            case "saveicon":        // saveicon:<name>:<row>:<col>  the icon of that bag slot -> templates\icon_<name>.png
                {
                    Frame f = Grab(); if (!BagOpen(f)) Console.WriteLine("  saveicon: the bag window does not look open (5 rows assumed)");
                    int[] ce = IconCentre(int.Parse(a[2]), int.Parse(a[3]));
                    Directory.CreateDirectory(TplDir());
                    string ip = Path.Combine(TplDir(), "icon_" + a[1] + ".png");
                    using (Bitmap full = GrabBitmap()) SaveRegion(full, new Rectangle(ce[0] - 19, ce[1] - 19, 38, 38), ip, 38, 38, true);
                    Console.WriteLine("saveicon: saved " + ip + " (slot " + a[2] + "," + a[3] + " at " + ce[0] + "," + ce[1] + ")");
                    break;
                }
            case "bagicons":
                {
                    Frame f = Grab(); bool open = BagOpen(f);
                    List<IconTpl> tpls = LoadIconTpls();
                    Console.WriteLine("bagicons rows=" + BagRows + " open=" + open + " templates=" + tpls.Count);
                    for (int r = 0; r < BagRows; r++)
                        for (int c = 0; c < BagCols; c++)
                        {
                            double b, sb; string sn;
                            string who = SlotItem(f, r, c, tpls, out b, out sn, out sb);
                            string shown = who == null || b > IconMaxDiff ? "unknown" : who.StartsWith("empty") ? "empty" : (sn != null && sb <= IconMaxDiff && !sn.StartsWith("empty")) ? "ambiguous:" + who + "/" + sn : who;
                            Console.WriteLine(string.Format(Inv, "  {0},{1} {2} ({3} {4:0.0}; second {5} {6:0.0})", r, c, shown, who, b, sn, sb));
                        }
                    break;
                }
            case "sellicons":       // sellicons:<name>[,<name>...]
                {
                    int sold;
                    string r = SellIcons(a[1].Split(','), out sold);
                    Console.WriteLine("sellicons result=" + r + " sold=" + sold);
                    break;
                }
            case "labelscore":      // labelscore:<name>  scores of the labels on screen against templates\npclabel_<name>.png
                {
                    Frame f = Grab(); int tw, th; int[] tp = LoadPng(NpcLabelPath(a[1]), out tw, out th);
                    List<NpcLabel> ls = FindNpcLabels(f);
                    for (int i = 0; i < ls.Count; i++)
                        Console.WriteLine("labelscore " + i + " box=" + ls[i].X0 + "," + ls[i].Y0 + ".." + ls[i].X1 + "," + ls[i].Y1 + " score=" + NpcLabelScore(f, ls[i], tp, tw, th).ToString("0.00", Inv));
                    if (ls.Count == 0) Console.WriteLine("labelscore: no labels");
                    break;
                }
            case "clicklabel":      // clicklabel:<name>[:<title template name>]
                {
                    double sc; int steps;
                    string r = ClickLabel(a[1], a.Length > 2 && a[2] != "" ? a[2] : null, out sc, out steps);
                    Console.WriteLine("clicklabel result=" + r + " score=" + sc.ToString("0.00", Inv) + " steps=" + steps);
                    break;
                }
            case "clicknpc":
                {
                    Frame cf = Grab();
                    if (CloseButtonShown(cf)) { Console.WriteLine("clicknpc result=window how=open kind=" + (MerchantOpen(cf) ? "merchant" : "other") + " (already open, nothing clicked)"); break; }
                    string how;
                    if (ClickNpc(out how))
                    {
                        Thread.Sleep(350);      // the merchant tab is drawn a moment after the close button
                        Console.WriteLine("clicknpc result=window how=" + how + " kind=" + (MerchantOpen(Grab()) ? "merchant" : "other"));
                    }
                    else Console.WriteLine("clicknpc result=nowindow how=" + how);
                    break;
                }
            case "closewin":
                {
                    if (!CloseButtonShown(Grab())) Console.WriteLine("closewin: nothing was open");
                    else Console.WriteLine("closewin: " + (CloseNpcWindow() ? "closed" : "STILL OPEN"));
                    break;
                }
            case "dlglook": PrintDlgLook(Grab()); break;       // read-only: which quest dialog panel is open
            case "questdlg": QuestDlg(a.Length > 1 && a[1].Length > 0 ? int.Parse(a[1]) : 8); break;      // questdlg[:<maxclicks>]
            case "baglook": BagLook(false); break;     // presses B when the bag is closed (and again to close it)
            case "bagsnap": BagLook(true); break;
            case "equip": Equip(a.Length > 1 ? a[1].ToLowerInvariant() : "", a.Length > 2 ? a[2].ToLowerInvariant() : ""); break;      // equip:<row>,<col>|new|all[:dry|force]
            case "bdrag":       // bdrag:<fx0>:<fy0>:<fx1>:<fy1>[:<ms>[:left|right]]
                {
                    int dms = a.Length > 5 && a[5].Length > 0 ? int.Parse(a[5]) : 300;
                    string btn = a.Length > 6 && a[6].Length > 0 ? a[6].ToLowerInvariant() : "right";
                    if (btn != "left" && btn != "right") throw new Exception("bdrag: button must be left or right");
                    MouseDrag(F(a[1]), F(a[2]), F(a[3]), F(a[4]), dms, btn == "right");
                    Console.WriteLine("bdrag " + btn + " " + a[1] + "," + a[2] + " -> " + a[3] + "," + a[4] + " in " + dms + " ms");
                    break;
                }
            case "mmscale":     // mmscale:<minimap px per y map unit>
                MiniPxPerY = F(a[1]);
                Console.WriteLine("mmscale " + MiniPxPerY.ToString(Inv) + " px per y unit, " + (MiniPxPerY * MapAspect).ToString(Inv) + " per x unit");
                break;
            case "mapyards":    // mapyards:<yards per y map unit>  sets FollowUnit = yd / 39 (island = 39 = factor 1); sends nothing
                {
                    double yd = F(a[1]);
                    if (!(yd > 0)) throw new Exception("mapyards needs a value above 0: " + s);
                    FollowUnit = yd / 39.0;
                    Console.WriteLine("mapyards " + yd.ToString(Inv) + " yd per y unit, follow unit factor " + FollowUnit.ToString("0.000", Inv));
                    break;
                }
            case "gemheading":  // gemheading:on|off  Follow may read the heading from the arrow's gem alone; sends nothing
                {
                    string v = a.Length > 1 ? a[1].Trim().ToLowerInvariant() : "";
                    if (v == "on") FollowGemHeading = true;
                    else if (v == "off") FollowGemHeading = false;
                    else throw new Exception("gemheading needs on or off: " + s);
                    Console.WriteLine("gemheading " + v);
                    break;
                }
            case "finepos": FinePos(a.Length > 1 ? F(a[1]) : 10); break;     // finepos:<seconds>
            case "fineset":     // fineset:<x>:<y>  store a known true position as the fine state (used by the next run)
                FineWriteState(F(a[1]), F(a[2]));
                Console.WriteLine("fineset " + FineStatePath() + ": " + File.ReadAllText(FineStatePath()).Trim());
                break;
            // <lookahead> is in walk units (map units * FollowUnit, set by mapyards), not converted.
            case "follow":      // follow:<file>[:<seconds>[:<lookahead>[:<duty>]]]  (a path with a drive letter keeps its colon)
                {
                    int k = 1; string file = a.Length > 1 ? a[1] : "";
                    if (file.Length == 1 && char.IsLetter(file[0]) && a.Length > 2 && (a[2].StartsWith("\\") || a[2].StartsWith("/"))) { file = a[1] + ":" + a[2]; k = 2; }
                    Follow(file,
                           a.Length > k + 1 && a[k + 1].Length > 0 ? (int)(F(a[k + 1]) * 1000) : 60000,
                           a.Length > k + 2 && a[k + 2].Length > 0 ? F(a[k + 2]) : 0.05,
                           a.Length > k + 3 && a[k + 3].Length > 0 ? int.Parse(a[k + 3]) : 100);
                    break;
                }
            default:
                {
                    bool handled = false;
                    NavStep(s, a, ref handled);
                    if (!handled) throw new Exception("unknown step " + s);
                    break;
                }
        }
    }

    static int Main(string[] args)
    {
        if (args.Length < 2) { Console.WriteLine("usage: wowhelper <outdir> <steps|@file>"); return 64; }
        OutDir = args[0];
        string seq = args[1];
        if (seq.StartsWith("@")) seq = File.ReadAllText(seq.Substring(1)).Replace("\r", "").Replace("\n", ";");
        SetProcessDPIAware();
        // Offline run: a list with "usefile", "trailroute", "fishreplay" or "fishsoundreplay" anywhere works on saved files.
        // Then nothing at all is posted to the game for the whole run, and the game may be closed or minimized.
        // 2026-12-09: "fishpendreplay", "fishpagelimit" and "fishpagetry" too (saved files or no picture at all).
        foreach (string raw in seq.Split(';'))
        {
            string nm = raw.Trim().Split(':')[0].ToLowerInvariant();
            if (nm == "usefile" || nm == "trailroute" || nm == "fishreplay" || nm == "fishsoundreplay" || nm == "fishpendreplay" || nm == "fishpagelimit" || nm == "fishpagetry") Offline = true;
        }
        if (Offline) Console.WriteLine("offline: no input will be sent");
        foreach (Process p in Process.GetProcessesByName("Wow")) { if (p.MainWindowHandle != IntPtr.Zero) { H = p.MainWindowHandle; break; } }
        if (H == IntPtr.Zero && !Offline) { Console.WriteLine("ERROR: Wow window not found"); return 1; }
        if (H != IntPtr.Zero && IsIconic(H) && !Offline) { Console.WriteLine("MINIMIZED: Wow window is minimized; cannot capture"); return 4; }
        // Safety gate: a list that can send keys or clicks runs only while the game shows the expected
        // character and interface (see ExpectedCharacter); otherwise nothing at all is sent, not even key-ups.
        {
            string[] ro = { "state", "pos", "numread", "heading", "shot", "fullshot", "filecrop", "crop", "zcrop", "row", "col", "errread", "bars", "ground", "gear", "dialogs", "combat", "windows", "nametest", "plates", "platedebug", "chatlines", "chatsig", "coorddump", "wait", "targets", "minhp", "resthp", "area", "approach", "safe", "ghost", "labels", "noapproach", "ctm", "player", "observe", "simplefight", "gearcheck", "blind", "potion", "fpstest",
                            "marks", "places", "route", "zone", "offroad", "addplace", "addlink", "trail", "trailroute", "usefile", "npclabels", "dlglook", "finepos", "mmscale", "mapyards", "gemheading", "fineset", "barpage", "creep", "standoff", "post", "skills", "mana", "fullbag", "lootalways", "walkpull", "nameink", "nametestfile", "wintitle", "savewintitle", "savenpclabel", "labelscore", "saveicon", "bagicons",
                            "rltext", "rlsave", "rlread", "rlpagesave", "fishreplay", "fishsoundreplay", "fishpageread", "fishpendreplay", "fishpagelimit", "fishpagetry" };
            bool sends = false; string first = null;
            foreach (string raw in seq.Split(';'))
            {
                string st = raw.Trim(); if (st.Length == 0) continue;
                string nm = st.Split(':')[0].ToLowerInvariant();
                if (first == null) first = nm;
                bool isRo = Array.IndexOf(ro, nm) >= 0;
                NavReadOnly(nm, ref isRo);
                if (!isRo) sends = true;
            }
            // Only an explicit leading "anychar" step switches the character check off, for this process only.
            if (first == "anychar") { AnyChar = true; Console.WriteLine("character check OFF for this run (anychar)"); }
            // One driver at a time: on 2026-11-12 two copies (a hunt.exe and a second one started while the
            // first lived on as a guard) sent keys to the character for 2.5 minutes. Every run that may send
            // input holds this mutex until it exits; offline and read-only runs never take it. (It covers
            // nav_test.exe as well, which is built from this source.)
            if (sends && !Offline)
            {
                bool got;
                DriverMutex = new System.Threading.Mutex(false, "Local\\WowHelperDriver");
                try { got = DriverMutex.WaitOne(0); }
                catch (System.Threading.AbandonedMutexException) { got = true; }
                if (!got)
                {
                    Console.WriteLine("another helper process is already driving the character (hunt.exe, guard.exe, nav_test.exe or wowhelper.exe): nothing sent");
                    return 4;
                }
            }
            if (sends && first != "anychar" && !Offline)
            {
                Frame gf = Grab();
                if (!ExpectedCharacter(gf))
                {
                    Console.WriteLine("REFUSED: the game is not showing the expected character or interface (name strip match " + PlayerNameMatch(gf).ToString("0.00", Inv) +
                                      ", needs 0.70). No input was sent. If the layout changed on purpose, save a new picture with the step \"saveplayer\", or start the list with \"anychar\".");
                    return 3;
                }
            }
        }
        int rc = 0;
        try
        {
            foreach (string raw in seq.Split(';')) { string s = raw.Trim(); if (s.Length > 0) Step(s); }
        }
        catch (Exception ex) { Console.WriteLine("ERROR: " + ex.Message); rc = 2; }
        finally { ReleaseAll(); }
        Console.WriteLine("front=" + (GetForegroundWindow() == H) + " ms=" + Clock.ElapsedMilliseconds);
        return rc;
    }
}

static partial class WowHelper
{

}
