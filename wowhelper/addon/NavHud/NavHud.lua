-- NavHud.lua - NavHud addon for WoW Forever (retail engine, Interface 16001).
--
-- DISPLAY ONLY. This addon draws the player's state as one row of 45 colour
-- cells (6 x 6 physical pixels each) at the top left of the game window, so
-- that an outside program can read it from a screenshot. It never moves the
-- character, never targets, interacts, casts or writes to chat (apart from one
-- line at load). No slash commands, no saved variables, no libraries.
--
-- The strip format (cell order, bit packing, colours, checksum) is the
-- contract in wowhelper/NAV2_SPEC.md, section 3 ("HUD strip format, version
-- 1"). Change nothing here without changing that file and both readers
-- (wowhelper/WowHelperNav.cs and wowhelper/addon/navhud_ref.py).
--
-- Version 1.2.0 (2026-11-17): cell 41 bits 15..17 = MMSET, which of the
-- game's two minimap zoom memories Minimap:GetZoom() shows (compared with the
-- CVars minimapZoom / minimapInsideZoom): 0 not reported (zoom not valid),
-- 1 OUT, 2 IN, 3 EQUAL (both CVars hold the zoom), 4 NONE (neither does),
-- 5 ERR (a CVar missing / not a number / the call failed). Bits that were 0
-- in 1.1, so the format VERSION stays 1. Still display only: no SetZoom, no
-- SetCVar.
--
-- Version 2.0.0 (2026-12-01): Row 1 (cells 0..44) is 100% unchanged (v1).
-- Adds an optional Row 2 extension strip (24 cells, 6 x 6 physical px each,
-- placed 24 px below Row 1's top = y 26..31, leaving an 8 px gap below
-- BarWatchHud at y 12..17) carrying:
--   * mouseover unit existence / flags / CheckInteractDistance / creatureId
--   * up to 4 nearest visible NPC nameplates with valid screen coordinates:
--     creatureId + normalised screen centre (nx 0..511 left->right, ny 0..511
--     top->bottom)
--   * API / secret-value diagnostic flags + NavHud_Probe() chat diagnostic.
-- Still strictly display-only. Row 2 runs inside its own pcall so any client
-- API quirk can never break Row 1.
--
-- Robustness rules followed throughout:
--  * Every API call that may be missing on this client is looked up once and
--    called through pcall (helpers C0 / C1 / C2).
--  * Every returned value is checked with issecretvalue (Midnight "secret
--    values") BEFORE it is compared, tested or used in arithmetic, because
--    those operations raise errors on secrets in addon code.
--  * A failure clears the matching VALID bit and writes 0; the strip keeps
--    updating and COUNTER keeps counting.
--  * The per-frame path allocates no tables, closures or strings of its own.
--    API-forced garbage: the Vector2D table of C_Map.GetPlayerMapPosition.
--    GUID strings are interned by Lua 5.1, so an unchanged GUID costs nothing.
--  * Lua 5.1 allows at most 60 upvalues per function, so the frame update is
--    split into several small functions that write into the table V.

local floor = math.floor
local pcall = pcall
local type = type
local strbyte = string.byte
local strfind = string.find
local tonumber = tonumber

local NCELLS = 45
local M18 = 262144            -- 2^18
local M36 = 68719476736       -- 2^36

local issecret = issecretvalue   -- nil on clients without secret values
local canAccessTbl = canaccesstable  -- nil on clients without table-access guard

----------------------------------------------------------------------------
-- Small helpers (no allocation)
----------------------------------------------------------------------------

-- true when v is a secret value (must be checked before any other use of v)
local function IsSecret(v)
  if issecret ~= nil and issecret(v) then return true end
  return false
end

-- Safe table/field/method accessors for potentially secret or forbidden frames
local function CanReadTbl(t)
  if IsSecret(t) or t == nil or type(t) ~= "table" then return false end
  if canAccessTbl ~= nil then
    local ok, yes = pcall(canAccessTbl, t)
    if not ok or IsSecret(yes) or not yes then return false end
  end
  return true
end
local function SafeGetField(t, k)
  -- Zero-closure table index via pcall index helper
  return t[k]
end
local function ReadField(t, k)
  if not CanReadTbl(t) then return false, nil end
  return pcall(SafeGetField, t, k)
end
local function CallMethod0(t, m)
  local okF, fn = ReadField(t, m)
  if not okF or IsSecret(fn) or type(fn) ~= "function" then return false end
  return pcall(fn, t)
end

-- plain finite number or nil
local function Num(v)
  if issecret ~= nil and issecret(v) then return nil end
  if type(v) ~= "number" then return nil end
  if v ~= v or v == math.huge or v == -math.huge then return nil end
  return v
end

-- 1 / 0 from a boolean-ish API return (old APIs return 1 / nil)
local function Bit(v)
  if issecret ~= nil and issecret(v) then return 0 end
  if v then return 1 end
  return 0
end

-- usable string or nil
local function Str(v)
  if issecret ~= nil and issecret(v) then return nil end
  if type(v) ~= "string" then return nil end
  return v
end

-- usable table or nil
local function Tbl(v)
  if issecret ~= nil and issecret(v) then return nil end
  if type(v) ~= "table" then return nil end
  return v
end

-- guarded calls: return false when fn is missing or raised an error,
-- otherwise true followed by all return values
local function C0(fn)
  if type(fn) ~= "function" then return false end
  return pcall(fn)
end
local function C1(fn, a)
  if type(fn) ~= "function" then return false end
  return pcall(fn, a)
end
local function C2(fn, a, b)
  if type(fn) ~= "function" then return false end
  return pcall(fn, a, b)
end

-- boolean API -> 1 / 0 (0 on any failure)
local function B0(fn)
  local ok, v = C0(fn)
  if not ok then return 0 end
  return Bit(v)
end
local function B1(fn, a)
  local ok, v = C1(fn, a)
  if not ok then return 0 end
  return Bit(v)
end
local function B2(fn, a, b)
  local ok, v = C2(fn, a, b)
  if not ok then return 0 end
  return Bit(v)
end

-- clamp to an 18-bit cell value; R18 rounds, F18 floors
local function R18(x)
  x = floor(x + 0.5)
  if x < 0 then return 0 end
  if x > M18 - 1 then return M18 - 1 end
  return x
end
local function F18(x)
  x = floor(x)
  if x < 0 then return 0 end
  if x > M18 - 1 then return M18 - 1 end
  return x
end

-- powers of two for the flag bits (FLAGS1, FLAGS2, RANGE_BITS)
local P2 = {}
do
  local p = 1
  for i = 0, 17 do P2[i] = p; p = p * 2 end
end

----------------------------------------------------------------------------
-- API references, looked up once at load (any of them may be nil)
----------------------------------------------------------------------------

local API = {
  GetBestMapForUnit = C_Map and C_Map.GetBestMapForUnit,
  GetPlayerMapPosition = C_Map and C_Map.GetPlayerMapPosition,
  GetPlayerFacing = GetPlayerFacing,
  GetUnitSpeed = GetUnitSpeed,
  UnitHealth = UnitHealth,
  UnitHealthMax = UnitHealthMax,
  GetMirrorTimerInfo = GetMirrorTimerInfo,
  GetMirrorTimerProgress = GetMirrorTimerProgress,
  UnitGUID = UnitGUID,
  UnitExists = UnitExists,
  UnitCanAttack = UnitCanAttack,
  UnitIsDead = UnitIsDead,
  UnitPosition = UnitPosition,
  CheckInteractDistance = CheckInteractDistance,
  InCombatLockdown = InCombatLockdown,
  UnitAffectingCombat = UnitAffectingCombat,
  UnitIsDeadOrGhost = UnitIsDeadOrGhost,
  UnitIsGhost = UnitIsGhost,
  IsSwimming = IsSwimming,
  IsSubmerged = IsSubmerged,
  IsFalling = IsFalling,
  IsIndoors = IsIndoors,
  IsMounted = IsMounted,
  UnitOnTaxi = UnitOnTaxi,
  IsFlying = IsFlying,
  IsInInstance = IsInInstance,
  HasFullControl = HasFullControl,
  IsResting = IsResting,
  IsStealthed = IsStealthed,
  GetTime = GetTime,
  GetFramerate = GetFramerate,
  GetNetStats = GetNetStats,
  UnitLevel = UnitLevel,
  UnitClass = UnitClass,
  GetPhysicalScreenSize = GetPhysicalScreenSize,
  GetCurrentKeyBoardFocus = GetCurrentKeyBoardFocus,
  CCVarGetCVar = C_CVar and C_CVar.GetCVar,
  GetCVar = GetCVar,
  GetNamePlates = C_NamePlate and C_NamePlate.GetNamePlates,
  UnitIsPlayer = UnitIsPlayer,
}

----------------------------------------------------------------------------
-- Strip state
----------------------------------------------------------------------------

local V = {}         -- V[0..44]: cell values (18-bit)
local lastV = {}     -- last painted value per cell (paint only on change)
local tex = {}       -- tex[0..44]: the cell textures
for i = 0, NCELLS - 1 do V[i] = 0; lastV[i] = -1 end

local counter = 0
local errType = 0      -- messageType + 1 of the last UI_ERROR_MESSAGE
local errCount = 0
local itype = 0        -- INTERACT_TYPE
local npcExists = 0    -- written by UpdateUnits, read by the window watchdog
local breathActive = 0 -- written by UpdateBreath, read by UpdateFlags1
local speedNow = 0     -- written by UpdateMotion, read by UpdateFlags1

-- window flags, indexed by their FLAGS2 bit number (5..13)
local WIN = {}
for b = 5, 13 do WIN[b] = false end
local BIT_GOSSIP, BIT_MERCHANT, BIT_QUEST, BIT_TRAINER = 5, 6, 7, 8
local BIT_TAXI, BIT_BANK, BIT_MAIL, BIT_AUCTION, BIT_OTHER = 9, 10, 11, 12, 13

----------------------------------------------------------------------------
-- Creature id from a GUID, without creating substrings.
-- GUID "Creature-0-3110-0-12345-257036-0000ABCDEF": for the types Creature,
-- Vehicle and Pet the id is the 6th "-" separated field; anything else -> 0.
----------------------------------------------------------------------------

local function CreatureIdFromGUID(g)
  if not (strfind(g, "^Creature%-") or strfind(g, "^Vehicle%-") or strfind(g, "^Pet%-")) then
    return 0
  end
  local n = #g
  local dashes = 0
  local id = 0
  local digits = 0
  for i = 1, n do
    local c = strbyte(g, i)
    if c == 45 then                         -- "-"
      dashes = dashes + 1
      if dashes == 6 then break end         -- end of the 6th field
    elseif dashes == 5 then
      if c < 48 or c > 57 then return 0 end -- not a decimal number
      id = id * 10 + (c - 48)
      digits = digits + 1
      if digits > 11 then return 0 end      -- would not fit 36 bits anyway
    end
  end
  if digits == 0 then return 0 end
  if id >= M36 then return 0 end
  return id
end

-- one cache slot per unit token (no tables: plain upvalues)
local tgGuid, tgId = nil, 0
local npGuid, npId = nil, 0
local sfGuid, sfId = nil, 0
local plGuid, plHash = nil, 0

-- returns exists(0/1), creature id
local function UnitInfo(unit, slot)
  local exists = B1(API.UnitExists, unit)
  if exists == 0 then return 0, 0 end
  local ok, g = C1(API.UnitGUID, unit)
  if not ok then return exists, 0 end
  g = Str(g)
  if g == nil then return exists, 0 end
  if slot == 1 then
    if g ~= tgGuid then tgGuid = g; tgId = CreatureIdFromGUID(g) end
    return exists, tgId
  elseif slot == 2 then
    if g ~= npGuid then npGuid = g; npId = CreatureIdFromGUID(g) end
    return exists, npId
  else
    if g ~= sfGuid then sfGuid = g; sfId = CreatureIdFromGUID(g) end
    return exists, sfId
  end
end

local function Put36(i, v)
  if v < 0 or v >= M36 then v = 0 end
  v = floor(v)
  V[i] = v % M18
  V[i + 1] = floor(v / M18)
end

----------------------------------------------------------------------------
-- Field updates (each writes its cells into V and returns its VALID bits)
----------------------------------------------------------------------------

-- cells 14..16, returns POS_VALID (1/0)
local function UpdatePosition()
  V[14], V[15], V[16] = 0, 0, 0
  local ok, m = C1(API.GetBestMapForUnit, "player")
  if not ok then return 0 end
  m = Num(m)
  if m == nil or m <= 0 then return 0 end
  V[14] = F18(m)
  local ok2, pos = C2(API.GetPlayerMapPosition, m, "player")
  if not ok2 then return 0 end
  pos = Tbl(pos)
  if pos == nil then return 0 end
  local x, y = Num(pos.x), Num(pos.y)
  if x == nil or y == nil then return 0 end
  V[15] = R18(x * 250000)
  V[16] = R18(y * 250000)
  return 1
end

-- cell 17, returns FACING_VALID
local function UpdateFacing()
  V[17] = 0
  local ok, f = C0(API.GetPlayerFacing)
  if not ok then return 0 end
  f = Num(f)
  if f == nil then return 0 end
  V[17] = floor(f / (2 * math.pi) * M18 + 0.5) % M18
  return 1
end

-- cells 18, 19
local function UpdateMotion()
  V[18], V[19] = 0, 0
  speedNow = 0
  local ok, cur, run = C1(API.GetUnitSpeed, "player")
  if not ok then return end
  cur, run = Num(cur), Num(run)
  if cur ~= nil then V[18] = R18(cur * 1000); speedNow = cur end
  if run ~= nil then V[19] = R18(run * 1000) end
end

-- cell 20, returns HEALTH_VALID
local function UpdateHealth()
  V[20] = 0
  local ok, h = C1(API.UnitHealth, "player")
  if not ok then return 0 end
  local ok2, hm = C1(API.UnitHealthMax, "player")
  if not ok2 then return 0 end
  h, hm = Num(h), Num(hm)
  if h == nil or hm == nil or hm <= 0 then return 0 end
  local p = floor(h / hm * 1000 + 0.5)
  if p < 0 then p = 0 elseif p > 1000 then p = 1000 end
  V[20] = p
  return 1
end

-- cell 21; sets breathActive.
-- Polled every frame with GetMirrorTimerInfo(1..3) + GetMirrorTimerProgress,
-- the same pair Blizzard's own MirrorTimer UI uses. Polling needs no event
-- bookkeeping (nothing to miss across a /reload or a loading screen) and the
-- progress has to be polled anyway; the cost is four C calls per frame.
local function UpdateBreath()
  V[21] = 0
  breathActive = 0
  for i = 1, 3 do
    local ok, timer, _, maxv = C1(API.GetMirrorTimerInfo, i)
    if ok then
      timer = Str(timer)
      if timer == "BREATH" then
        breathActive = 1
        maxv = Num(maxv)
        local ok2, prog = C1(API.GetMirrorTimerProgress, "BREATH")
        if ok2 then
          prog = Num(prog)
          if prog ~= nil and maxv ~= nil and maxv > 0 then
            local p = floor(prog / maxv * 1000 + 0.5)
            if p < 0 then p = 0 elseif p > 1000 then p = 1000 end
            V[21] = p
          end
        end
        return
      end
    end
  end
end

-- cells 22..27; returns the FLAGS2 bits 0..4 as a number
local function UpdateUnits()
  local f2 = 0
  local te, tid = UnitInfo("target", 1)
  Put36(22, tid)
  if te == 1 then
    f2 = f2 + P2[0]
    if B2(API.UnitCanAttack, "player", "target") == 1 then f2 = f2 + P2[1] end
    if B1(API.UnitIsDead, "target") == 1 then f2 = f2 + P2[2] end
  end
  local ne, nid = UnitInfo("npc", 2)
  Put36(24, nid)
  npcExists = ne
  if ne == 1 then f2 = f2 + P2[3] end
  local se, sid = UnitInfo("softinteract", 3)
  Put36(26, sid)
  if se == 1 then f2 = f2 + P2[4] end
  return f2
end

-- cells 32..37, returns WORLD_VALID
local function UpdateWorld()
  V[32], V[33], V[34], V[35], V[36], V[37] = 0, 0, 0, 0, 0, 0
  local ok, a, b, z, inst = C1(API.UnitPosition, "player")
  if not ok then return 0 end
  a, b, z, inst = Num(a), Num(b), Num(z), Num(inst)
  if inst ~= nil then V[37] = F18(inst + 1) end
  if z ~= nil then V[36] = R18((z + 5000) * 10) end
  if a == nil or b == nil then return 0 end
  local va = floor((a + 32768) * 1000 + 0.5)
  local vb = floor((b + 32768) * 1000 + 0.5)
  if va < 0 or va >= M36 or vb < 0 or vb >= M36 then return 0 end
  Put36(32, va)
  Put36(34, vb)
  return 1
end

-- five CheckInteractDistance results for unit -> bits 0..4 plus valid bit 5.
-- CheckInteractDistance is protected in combat for insecure code since
-- 10.2.0 (a blocked protected call is NOT a Lua error, pcall cannot catch it
-- and it would log ADDON_ACTION_BLOCKED every frame), so it is not called at
-- all while InCombatLockdown() is true, or when that cannot be asked.
local function RangeFor(unit)
  if B1(API.UnitExists, unit) == 0 then return 0 end
  local r = 0
  for i = 1, 5 do
    local ok, v = C2(API.CheckInteractDistance, unit, i)
    if not ok or IsSecret(v) then return 0 end
    if v then r = r + P2[i - 1] end
  end
  return r + P2[5]
end

local function UpdateRange()
  V[38] = 0
  local okL, lock = C0(API.InCombatLockdown)
  if not okL or IsSecret(lock) or lock then return end
  if B1(API.UnitAffectingCombat, "player") == 1 then return end
  V[38] = RangeFor("target") + RangeFor("softinteract") * 64
end

-- One minimap zoom CVar as an integer, nil on any failure. C_CVar.GetCVar is
-- tried first when it exists, then the global GetCVar.
local function CVarInt(name)
  local ok, s = C1(API.CCVarGetCVar, name)
  s = ok and Str(s) or nil
  if s == nil then
    ok, s = C1(API.GetCVar, name)
    s = ok and Str(s) or nil
  end
  if s == nil then return nil end
  local n = Num(tonumber(s))
  if n == nil then return nil end
  return floor(n + 0.5)
end

-- MMSET (cell 41 bits 15..17) for a valid zoom value z (integer):
-- 1 OUT, 2 IN, 3 EQUAL, 4 NONE, 5 ERR
local function MmSetFor(z)
  local cvo = CVarInt("minimapZoom")
  local cvi = CVarInt("minimapInsideZoom")
  if cvo == nil or cvi == nil then return 5 end
  local eo = (z == cvo)
  local ei = (z == cvi)
  if eo and ei then return 3 end
  if eo then return 1 end
  if ei then return 2 end
  return 4
end

-- cells 31, 39, 40, 41
local function UpdateMisc()
  -- PLAYER_HASH: h = (h * 33 + byte) mod 2^18 over UnitGUID("player")
  local ok, g = C1(API.UnitGUID, "player")
  g = ok and Str(g) or nil
  if g == nil then
    V[31] = 0
  else
    if g ~= plGuid then
      plGuid = g
      local h = 0
      for i = 1, #g do h = (h * 33 + strbyte(g, i)) % M18 end
      plHash = h
    end
    V[31] = plHash
  end

  V[39] = 0
  local okT, t = C0(API.GetTime)
  t = okT and Num(t) or nil
  if t ~= nil and t >= 0 then V[39] = floor(t * 1000) % M18 end

  local fps, lat = 0, 0
  local okF, fr = C0(API.GetFramerate)
  fr = okF and Num(fr) or nil
  if fr ~= nil then
    fps = floor(fr + 0.5)
    if fps < 0 then fps = 0 elseif fps > 1023 then fps = 1023 end
  end
  local okN, _, _, home = C0(API.GetNetStats)
  home = okN and Num(home) or nil
  if home ~= nil then
    lat = floor(home / 4 + 0.5)
    if lat < 0 then lat = 0 elseif lat > 255 then lat = 255 end
  end
  V[40] = fps + lat * 1024

  local lvl, cls = 0, 0
  local okLv, l = C1(API.UnitLevel, "player")
  l = okLv and Num(l) or nil
  if l ~= nil and l > 0 then lvl = floor(l) % 128 end
  local okC, _, _, cid = C1(API.UnitClass, "player")
  cid = okC and Num(cid) or nil
  -- class ids are 1..13 (wiki ClassId); a value that does not fit the 4
  -- bits 7..10 is written as 0 rather than spilling into the zoom bits
  if cid ~= nil and cid > 0 and cid < 16 then cls = floor(cid) end

  -- bits 11..13: minimap zoom (Minimap:GetZoom(), 0..5), bit 14: zoom valid,
  -- bits 15..17: MMSET (0 whenever the zoom is not valid)
  local zoom, zvalid, mset = 0, 0, 0
  local mm = Tbl(Minimap)
  if mm ~= nil then
    local okZ, z = C1(mm.GetZoom, mm)
    z = okZ and Num(z) or nil
    if z ~= nil and z >= 0 and z <= 7 then zoom = floor(z); zvalid = 1 end
  end
  if zvalid == 1 then
    local okS, ms = pcall(MmSetFor, zoom)
    if okS and type(ms) == "number" and ms >= 1 and ms <= 5 then mset = ms else mset = 5 end
  end
  V[41] = lvl + cls * 128 + zoom * 2048 + zvalid * 16384 + mset * 32768
end

-- CHAT_EDIT: the chat edit box is open for typing. ChatFrameUtil.GetActiveWindow
-- is the newer retail name, ChatEdit_GetActiveWindow the older one (Questie
-- calls the latter on this client). Looked up at call time; missing -> 0.
local function ChatEditOpen()
  local cfu = Tbl(ChatFrameUtil)
  if cfu ~= nil and type(cfu.GetActiveWindow) == "function" then
    return B0(cfu.GetActiveWindow)
  end
  return B0(ChatEdit_GetActiveWindow)
end

-- FLAGS1 without the VALID bits 0..3
local function Flags1Rest()
  local f = 0
  if B1(API.UnitAffectingCombat, "player") == 1 then f = f + P2[4] end
  if B1(API.UnitIsDeadOrGhost, "player") == 1 then f = f + P2[5] end
  if B1(API.UnitIsGhost, "player") == 1 then f = f + P2[6] end
  if B0(API.IsSwimming) == 1 then f = f + P2[7] end
  if B0(API.IsSubmerged) == 1 then f = f + P2[8] end
  if B0(API.IsFalling) == 1 then f = f + P2[9] end
  if B0(API.IsIndoors) == 1 then f = f + P2[10] end
  if B0(API.IsMounted) == 1 then f = f + P2[11] end
  if B1(API.UnitOnTaxi, "player") == 1 then f = f + P2[12] end
  if B0(API.IsFlying) == 1 then f = f + P2[13] end
  if speedNow > 0 then f = f + P2[14] end
  if breathActive == 1 then f = f + P2[15] end
  if B0(API.IsInInstance) == 1 then f = f + P2[16] end
  if B0(API.HasFullControl) == 1 then f = f + P2[17] end
  return f
end

-- FLAGS2 bits 5..17 (window bits, resting, stealthed, keyboard focus, chat edit)
local function Flags2Rest()
  local f = 0
  for b = 5, 13 do
    if WIN[b] then f = f + P2[b] end
  end
  if B0(API.IsResting) == 1 then f = f + P2[14] end
  if B0(API.IsStealthed) == 1 then f = f + P2[15] end
  -- KEYBOARD_FOCUS: GetCurrentKeyBoardFocus() returns the EditBox that has
  -- the keyboard focus, nil when none
  if B0(API.GetCurrentKeyBoardFocus) == 1 then f = f + P2[16] end
  if ChatEditOpen() == 1 then f = f + P2[17] end
  return f
end

----------------------------------------------------------------------------
-- Window tracking (WIN_* bits and INTERACT_TYPE)
----------------------------------------------------------------------------

local EV_OPEN = {
  GOSSIP_SHOW = BIT_GOSSIP,
  MERCHANT_SHOW = BIT_MERCHANT,
  QUEST_GREETING = BIT_QUEST,
  QUEST_DETAIL = BIT_QUEST,
  QUEST_PROGRESS = BIT_QUEST,
  QUEST_COMPLETE = BIT_QUEST,
  TRAINER_SHOW = BIT_TRAINER,
  TAXIMAP_OPENED = BIT_TAXI,
  BANKFRAME_OPENED = BIT_BANK,
  MAIL_SHOW = BIT_MAIL,
  AUCTION_HOUSE_SHOW = BIT_AUCTION,
}
local EV_CLOSE = {
  GOSSIP_CLOSED = BIT_GOSSIP,
  MERCHANT_CLOSED = BIT_MERCHANT,
  QUEST_FINISHED = BIT_QUEST,
  TRAINER_CLOSED = BIT_TRAINER,
  TAXIMAP_CLOSED = BIT_TAXI,
  BANKFRAME_CLOSED = BIT_BANK,
  MAIL_CLOSED = BIT_MAIL,
  AUCTION_HOUSE_CLOSED = BIT_AUCTION,
}

-- Enum.PlayerInteractionType -> WIN bit; anything not listed -> WIN_OTHER.
-- Numbers are the documented enum values, used when Enum is missing.
local PIT_BIT = {}
do
  local E = Enum and Enum.PlayerInteractionType
  local function T(name, fallback)
    local v = E and E[name]
    if type(v) == "number" then return v end
    return fallback
  end
  PIT_BIT[T("Gossip", 3)] = BIT_GOSSIP
  PIT_BIT[T("QuestGiver", 4)] = BIT_QUEST
  PIT_BIT[T("Merchant", 5)] = BIT_MERCHANT
  PIT_BIT[T("Vendor", 12)] = BIT_MERCHANT
  PIT_BIT[T("TaxiNode", 6)] = BIT_TAXI
  PIT_BIT[T("Trainer", 7)] = BIT_TRAINER
  PIT_BIT[T("Banker", 8)] = BIT_BANK
  PIT_BIT[T("MailInfo", 17)] = BIT_MAIL
  PIT_BIT[T("Auctioneer", 21)] = BIT_AUCTION
end

local function ClearWindows()
  for b = 5, 13 do WIN[b] = false end
  itype = 0
end

-- Missed close events: the bits are cleared when, for WATCH_CLEAR seconds,
-- BOTH (a) the unit "npc" does not exist and (b) none of the Blizzard
-- windows below is shown. (a) alone is not sound: a mailbox, an item-started
-- quest or a trade has no "npc" unit while the window is open. (b) alone is
-- not sound either: another addon may replace a Blizzard window. Requiring
-- both makes a false clear need a replaced window AND no npc unit.
local WATCH_FRAMES = {
  "GossipFrame", "MerchantFrame", "QuestFrame", "ClassTrainerFrame",
  "TaxiFrame", "FlightMapFrame", "BankFrame", "MailFrame",
  "AuctionHouseFrame", "AuctionFrame", "TradeFrame",
}
local WATCH_CLEAR = 1.0
local staleSince = nil

local function AnyWatchedFrameShown()
  for i = 1, #WATCH_FRAMES do
    local f = _G[WATCH_FRAMES[i]]
    if type(f) == "table" and type(f.IsShown) == "function" then
      local ok, shown = pcall(f.IsShown, f)
      if ok and not IsSecret(shown) and shown then return true end
    end
  end
  return false
end

local function WindowWatchdog(now)
  local any = itype ~= 0
  if not any then
    for b = 5, 13 do
      if WIN[b] then any = true; break end
    end
  end
  if not any then staleSince = nil; return end
  if npcExists == 1 or AnyWatchedFrameShown() then staleSince = nil; return end
  if staleSince == nil then staleSince = now; return end
  if now - staleSince >= WATCH_CLEAR then
    ClearWindows()
    staleSince = nil
  end
end

----------------------------------------------------------------------------
-- Frame, textures and pixel-exact layout
----------------------------------------------------------------------------
--
-- How the cells come out as exact physical pixels:
--  * The UI coordinate system is 768 units high at effective scale 1, for
--    every resolution and aspect ratio (Blizzard's
--    PixelUtil.GetPixelToUIUnitFactor() returns 768 / physicalHeight).
--    One physical pixel is therefore 768 / physH / effectiveScale units.
--  * The frame has NO parent (so UIParent's scale, alpha fading by other
--    addons, and Alt+Z hiding the UI do not touch it), SetScale(1) and
--    SetIgnoreParentScale(true) as a second guard, so its effective scale is
--    1 regardless of the "UI Scale" setting. It is nevertheless read back
--    with GetEffectiveScale() and divided out, in case something differs.
--  * It is anchored TOPLEFT to UIParent's TOPLEFT (UIParent always spans the
--    whole render area; scaling UIParent does not move its top-left corner),
--    with offsets of 2 pixels; anchor offsets are in the anchored frame's own
--    units. Every cell is 6 pixels wide, placed at 6 * i pixels.
--  * Textures have SetSnapToPixelGrid(true), so vertex positions are rounded
--    to whole pixels (removing floating point residue), SetTexelSnappingBias
--    (1) for the sharpest sampling, and SetBlendMode("DISABLE"), so the
--    colour is written as is, never blended with what is behind it. A solid
--    SetColorTexture quad has no texels to filter between neighbours, and
--    the UI is not anti-aliased, so edges are hard.
--  * Layout is redone on DISPLAY_SIZE_CHANGED, UI_SCALE_CHANGED and
--    PLAYER_ENTERING_WORLD, and in addition checked twice a second against
--    GetPhysicalScreenSize() and GetEffectiveScale() (a window drag-resize
--    may not fire an event on every client).
--  * Render scale (renderScale / resolution scale) only changes the 3-D
--    scene buffer; the UI is drawn at the window's physical resolution.

-- Row 2 extension strip state (24 cells, pre-allocated, zero per-frame alloc)
local NEXTCELLS = 24
local EXT_VERSION_V = 2 * 4096 + 19 * 64 + 37   -- 9445
local E = {}
local lastE = {}
local texE = {}
for i = 0, NEXTCELLS - 1 do E[i] = 0; lastE[i] = -1 end
local moGuid, moId = nil, 0
-- Fixed 4-slot top-K buffers for visible NPC nameplates (no tables allocated in OnUpdate)
local npId = { 0, 0, 0, 0 }
local npXY = { 0, 0, 0, 0 }
local npSc = { 999, 999, 999, 999 }

-- Pack normalised screen centre (u in [0..1] left->right, vTop in [0..1] top->bottom)
-- into 18 bits: (nx << 9) | ny, each 0..511.
local function PackXY(u, vTop)
  local nx = floor(u * 511 + 0.5)
  local ny = floor(vTop * 511 + 0.5)
  if nx < 0 then nx = 0 elseif nx > 511 then nx = 511 end
  if ny < 0 then ny = 0 elseif ny > 511 then ny = 511 end
  return nx * 512 + ny
end

local function PutExt36(i, v)
  if v < 0 or v >= M36 then v = 0 end
  v = floor(v)
  E[i] = v % M18
  E[i + 1] = floor(v / M18)
end

-- Update Row 2 extension cells E[3..20] (called inside pcall from OnUpdate).
local function UpdateExt()
  E[3] = counter
  local ef = 0
  local mId = 0

  -- 1. Mouseover unit (display-only: never clicks or targets)
  local mExists = B1(API.UnitExists, "mouseover")
  if mExists == 1 then
    ef = ef + P2[0]
    if B2(API.UnitCanAttack, "player", "mouseover") == 1 then ef = ef + P2[1] end
    if B1(API.UnitIsDead, "mouseover") == 1 then ef = ef + P2[2] end
    if B1(API.UnitIsPlayer, "mouseover") == 1 then ef = ef + P2[16] end
    local okG, g = C1(API.UnitGUID, "mouseover")
    if okG then
      if IsSecret(g) then
        ef = ef + P2[3]
      else
        g = Str(g)
        if g ~= nil then
          if g ~= moGuid then moGuid = g; moId = CreatureIdFromGUID(g) end
          mId = moId
        end
      end
    end
    local okL, lock = C0(API.InCombatLockdown)
    if okL and not IsSecret(lock) and not lock and B1(API.UnitAffectingCombat, "player") == 0 then
      local mr = RangeFor("mouseover")
      ef = ef + (mr % 64) * P2[4]
    end
  end
  PutExt36(5, mId)

  -- 2. Visible NPC nameplates via C_NamePlate.GetNamePlates()
  for s = 1, 4 do npId[s] = 0; npXY[s] = 0; npSc[s] = 999 end
  local npCount = 0
  local totalPlates = 0
  local totalNpcPlates = 0
  local anySecret = 0
  local rectOk = 0

  local uiW, uiH = 0, 0
  local up = Tbl(UIParent)
  if up ~= nil then
    local okW, uw = pcall(up.GetWidth, up)
    local okH, uh = pcall(up.GetHeight, up)
    local okS, us = pcall(up.GetEffectiveScale, up)
    uw = okW and Num(uw) or nil
    uh = okH and Num(uh) or nil
    us = okS and Num(us) or nil
    if uw ~= nil and uh ~= nil and us ~= nil and uw > 0 and uh > 0 and us > 0 then
      uiW = uw * us
      uiH = uh * us
    end
  end

  local okP, plates = C1(API.GetNamePlates, false)
  if not okP or plates == nil then
    okP, plates = C0(API.GetNamePlates)
  end
  if okP and not IsSecret(plates) and CanReadTbl(plates) then
    ef = ef + P2[10]
    local n = #plates
    totalPlates = n
    for idx = 1, n do
      local np = plates[idx]
      if IsSecret(np) then
        anySecret = 1
      elseif CanReadTbl(np) then
        local okTok, tok = ReadField(np, "namePlateUnitToken")
        if okTok and IsSecret(tok) then
          anySecret = 1
        elseif okTok and type(tok) == "string" then
          local okG, g = C1(API.UnitGUID, tok)
          if okG and IsSecret(g) then
            anySecret = 1
          elseif okG then
            g = Str(g)
            local cid = g ~= nil and CreatureIdFromGUID(g) or 0
            if cid > 0 then
              totalNpcPlates = totalNpcPlates + 1
              if uiW > 0 and uiH > 0 then
                local okC, cx, cy = CallMethod0(np, "GetCenter")
                local okFS, fs = CallMethod0(np, "GetEffectiveScale")
                if (okC and (IsSecret(cx) or IsSecret(cy))) or (okFS and IsSecret(fs)) then
                  anySecret = 1
                elseif okC and okFS then
                  cx = Num(cx); cy = Num(cy); fs = Num(fs)
                  if cx ~= nil and cy ~= nil and fs ~= nil and fs > 0 then
                    local u = (cx * fs) / uiW
                    local vTop = 1 - (cy * fs) / uiH
                    if u >= 0 and u <= 1 and vTop >= 0 and vTop <= 1 then
                      rectOk = 1
                      local packed = PackXY(u, vTop)
                      local du = u - 0.5
                      local dv = vTop - 0.5
                      local score = du * du + dv * dv
                      if B2(API.UnitCanAttack, "player", tok) == 1 or B1(API.UnitIsDead, tok) == 1 then
                        score = score + 2.0
                      end
                      -- Only insert nameplates with valid on-screen coordinates into clickable slots
                      if npCount < 4 or score < npSc[4] then
                        local pos = npCount < 4 and (npCount + 1) or 4
                        while pos > 1 and score < npSc[pos - 1] do
                          npId[pos] = npId[pos - 1]
                          npXY[pos] = npXY[pos - 1]
                          npSc[pos] = npSc[pos - 1]
                          pos = pos - 1
                        end
                        npId[pos] = cid
                        npXY[pos] = packed
                        npSc[pos] = score
                        if npCount < 4 then npCount = npCount + 1 end
                      end
                    end
                  end
                end
              end
            end
          end
        end
      end
    end
  elseif okP and IsSecret(plates) then
    anySecret = 1
  end

  if anySecret == 1 then ef = ef + P2[11] end
  if rectOk == 1 then ef = ef + P2[12] end
  ef = ef + (npCount % 8) * P2[13]
  E[4] = ef

  for s = 1, 4 do
    local base = 7 + (s - 1) * 3
    PutExt36(base, npId[s])
    E[base + 2] = npXY[s]
  end

  local tp = totalPlates > 511 and 511 or totalPlates
  local tn = totalNpcPlates > 511 and 511 or totalNpcPlates
  E[19] = tp + tn * 512

  local esum = 0
  for i = 3, 19 do esum = (esum + E[i] * (i + 1)) % M18 end
  E[20] = esum
end

-- Interactive one-shot chat diagnostic for the account owner: /run NavHud_Probe()
function NavHud_Probe()
  print("=== NavHud 2.0 Probe (display-only) ===")
  local me = B1(API.UnitExists, "mouseover")
  local okG, mg = C1(API.UnitGUID, "mouseover")
  local mSec = okG and IsSecret(mg) and "SECRET" or "plain"
  local mId = (okG and not IsSecret(mg) and Str(mg) ~= nil) and CreatureIdFromGUID(mg) or 0
  print("mouseover: exists=" .. me .. " guid_kind=" .. mSec .. " cid=" .. mId)
  local okP, plates = C1(API.GetNamePlates, false)
  if not okP or plates == nil then okP, plates = C0(API.GetNamePlates) end
  if not okP then
    print("C_NamePlate.GetNamePlates: pcall failed")
    return
  end
  if IsSecret(plates) then
    print("C_NamePlate.GetNamePlates: SECRET table")
    return
  end
  if type(plates) ~= "table" then
    print("C_NamePlate.GetNamePlates: non-table (" .. type(plates) .. ")")
    return
  end
  local up = Tbl(UIParent)
  local uiW, uiH = 1, 1
  if up ~= nil then
    local ow, uw = pcall(up.GetWidth, up)
    local oh, uh = pcall(up.GetHeight, up)
    local os1, us = pcall(up.GetEffectiveScale, up)
    if ow and oh and os1 and Num(uw) and Num(uh) and Num(us) and uw > 0 and uh > 0 and us > 0 then
      uiW = uw * us
      uiH = uh * us
    end
  end
  print("nameplates total=" .. #plates .. " (showing up to 6):")
  for i = 1, (#plates < 6 and #plates or 6) do
    local np = plates[i]
    if IsSecret(np) then
      print("  [" .. i .. "] frame=SECRET")
    elseif not CanReadTbl(np) then
      print("  [" .. i .. "] frame=inaccessible")
    else
      local okTok, tok = ReadField(np, "namePlateUnitToken")
      if not okTok then
        print("  [" .. i .. "] token=ERR")
      elseif IsSecret(tok) then
        print("  [" .. i .. "] token=SECRET")
      elseif type(tok) ~= "string" then
        print("  [" .. i .. "] token=" .. tostring(tok))
      else
        local og, g = C1(API.UnitGUID, tok)
        local gStr = (og and IsSecret(g)) and "SECRET" or tostring(g)
        local cid = (og and not IsSecret(g) and Str(g) ~= nil) and CreatureIdFromGUID(g) or 0
        local oc, cx, cy = CallMethod0(np, "GetCenter")
        local os2, fs = CallMethod0(np, "GetEffectiveScale")
        local cStr = "none"
        if (oc and (IsSecret(cx) or IsSecret(cy))) or (os2 and IsSecret(fs)) then
          cStr = "SECRET"
        elseif oc and os2 and Num(cx) and Num(cy) and Num(fs) and fs > 0 then
          local u = (cx * fs) / uiW
          local vTop = 1 - (cy * fs) / uiH
          cStr = string.format("u=%.3f,v=%.3f", u, vTop)
        end
        print("  [" .. i .. "] tok=" .. tok .. " cid=" .. cid .. " pos=" .. cStr .. " guid=" .. gStr)
      end
    end
  end
end

local frame = CreateFrame("Frame", "NavHudFrame", nil)
pcall(frame.SetIgnoreParentScale, frame, true)
pcall(frame.SetIgnoreParentAlpha, frame, true)
frame:SetScale(1)
frame:SetAlpha(1)
frame:SetFrameStrata("TOOLTIP")
pcall(frame.SetFixedFrameStrata, frame, true)
if not pcall(frame.SetFrameLevel, frame, 10000) then
  pcall(frame.SetFrameLevel, frame, 9000)
end
pcall(frame.SetFixedFrameLevel, frame, true)
frame:EnableMouse(false)
pcall(frame.EnableMouseWheel, frame, false)
pcall(frame.SetMouseClickEnabled, frame, false)
pcall(frame.SetMouseMotionEnabled, frame, false)
frame:SetMovable(false)
pcall(frame.SetToplevel, frame, false)
pcall(frame.SetClampedToScreen, frame, false)

for i = 0, NCELLS - 1 do
  local t = frame:CreateTexture(nil, "OVERLAY", nil, 7)
  pcall(t.SetSnapToPixelGrid, t, true)
  pcall(t.SetTexelSnappingBias, t, 1)
  pcall(t.SetBlendMode, t, "DISABLE")
  t:SetColorTexture(0, 0, 0, 1)
  tex[i] = t
end
for i = 0, NEXTCELLS - 1 do
  local t = frame:CreateTexture(nil, "OVERLAY", nil, 7)
  pcall(t.SetSnapToPixelGrid, t, true)
  pcall(t.SetTexelSnappingBias, t, 1)
  pcall(t.SetBlendMode, t, "DISABLE")
  t:SetColorTexture(0, 0, 0, 1)
  texE[i] = t
end

local layoutPhysH, layoutEff = -1, -1

local function Layout()
  local physH = 768
  local ok, _, h = C0(API.GetPhysicalScreenSize)
  h = ok and Num(h) or nil
  if h ~= nil and h > 0 then physH = h end
  local eff = 1
  local okE, e = pcall(frame.GetEffectiveScale, frame)
  e = okE and Num(e) or nil
  if e ~= nil and e > 0 then eff = e end
  layoutPhysH, layoutEff = physH, eff

  local px = 768 / physH / eff     -- one physical pixel in frame units
  local cell = 6 * px
  -- diagnosis global, rebuilt only when Layout runs
  NavHud_Layout = physH .. " " .. eff .. " " .. px
  frame:ClearAllPoints()
  frame:SetPoint("TOPLEFT", UIParent, "TOPLEFT", 2 * px, -2 * px)
  frame:SetSize(NCELLS * cell, 5 * cell)
  for i = 0, NCELLS - 1 do
    local t = tex[i]
    t:ClearAllPoints()
    t:SetPoint("TOPLEFT", frame, "TOPLEFT", i * cell, 0)
    t:SetSize(cell, cell)
  end
  -- Row 2: 4 * cell (24 px) below Row 1 top = y 26..31 (8 px gap below BarWatchHud at y 12..17)
  for i = 0, NEXTCELLS - 1 do
    local t = texE[i]
    t:ClearAllPoints()
    t:SetPoint("TOPLEFT", frame, "TOPLEFT", i * cell, -4 * cell)
    t:SetSize(cell, cell)
  end
end

local function LayoutCheck()
  local ok, _, h = C0(API.GetPhysicalScreenSize)
  h = ok and Num(h) or nil
  local okE, e = pcall(frame.GetEffectiveScale, frame)
  e = okE and Num(e) or nil
  if (h ~= nil and h > 0 and h ~= layoutPhysH) or (e ~= nil and e > 0 and e ~= layoutEff) then
    Layout()
  end
  -- keep it visible and opaque even if something touched it
  local okA, a = pcall(frame.GetAlpha, frame)
  if okA and Num(a) ~= nil and a ~= 1 then frame:SetAlpha(1) end
end

----------------------------------------------------------------------------
-- Painting
----------------------------------------------------------------------------

local function PaintValue(i, v)
  if lastV[i] == v then return end
  lastV[i] = v
  local r = 2 + 4 * (floor(v / 4096) % 64)
  local g = 2 + 4 * (floor(v / 64) % 64)
  local b = 2 + 4 * (v % 64)
  tex[i]:SetColorTexture(r / 255, g / 255, b / 255, 1)
end

local function PaintExtValue(i, v)
  if lastE[i] == v then return end
  lastE[i] = v
  local r = 2 + 4 * (floor(v / 4096) % 64)
  local g = 2 + 4 * (floor(v / 64) % 64)
  local b = 2 + 4 * (v % 64)
  texE[i]:SetColorTexture(r / 255, g / 255, b / 255, 1)
end

-- constant cells: anchors exact colours, VERSION and CAL as values
tex[0]:SetColorTexture(1, 0, 1, 1)
tex[1]:SetColorTexture(0, 1, 0, 1)
tex[43]:SetColorTexture(0, 1, 1, 1)
tex[44]:SetColorTexture(1, 1, 0, 1)
texE[0]:SetColorTexture(1, 0, 0, 1)
texE[1]:SetColorTexture(0, 0, 1, 1)
texE[21]:SetColorTexture(1, 1, 1, 1)
texE[22]:SetColorTexture(1, 1, 0, 1)
texE[23]:SetColorTexture(1, 0, 1, 1)
E[2] = EXT_VERSION_V
PaintExtValue(2, E[2])
V[2] = 1 * 4096 + 21 * 64 + 42
do
  local levels = { 0, 9, 18, 27, 36, 45, 54, 63 }
  for k = 1, 8 do
    local l = levels[k]
    V[2 + k] = l * 4096 + l * 64 + l
  end
end
for i = 2, 10 do PaintValue(i, V[i]) end

----------------------------------------------------------------------------
-- Per-frame update
----------------------------------------------------------------------------

local sinceLayout = 0
local sinceWatch = 0

local function OnUpdate(self, elapsed)
  counter = (counter + 1) % M18
  V[11] = counter

  local posValid = UpdatePosition()
  local facValid = UpdateFacing()
  UpdateMotion()
  local hpValid = UpdateHealth()
  UpdateBreath()
  local f2 = UpdateUnits()
  local worldValid = UpdateWorld()
  UpdateRange()
  UpdateMisc()

  V[12] = posValid * P2[0] + facValid * P2[1] + worldValid * P2[2] + hpValid * P2[3] + Flags1Rest()

  local dt = Num(elapsed) or 0
  sinceWatch = sinceWatch + dt
  if sinceWatch >= 0.1 then
    sinceWatch = 0
    local okT, now = C0(API.GetTime)
    now = okT and Num(now) or nil
    if now ~= nil then WindowWatchdog(now) end
  end
  V[13] = f2 + Flags2Rest()

  V[28] = F18(itype)
  V[29] = errType
  V[30] = errCount

  local sum = 0
  for i = 11, 41 do sum = (sum + V[i] * (i + 1)) % M18 end
  V[42] = sum

  for i = 11, 42 do PaintValue(i, V[i]) end

  -- Row 2 runs in its own pcall so any API quirk never affects Row 1
  local okExt = pcall(UpdateExt)
  if okExt then
    for i = 3, 20 do PaintExtValue(i, E[i]) end
  end

  sinceLayout = sinceLayout + dt
  if sinceLayout >= 0.5 then
    sinceLayout = 0
    LayoutCheck()
  end
end

-- the update must never stop: an unexpected error in one frame is swallowed
-- (the strip then shows the previous values; COUNTER stalls only for that
-- frame and the reader notices a stale frame if it repeats)
-- Diagnosis globals: NavHud_ErrorCount counts swallowed errors, and the
-- first error message is kept in NavHud_LastError and printed once per
-- session (never again, so no chat spam).
NavHud_ErrorCount = 0
NavHud_LastError = nil
local function SafeOnUpdate(self, elapsed)
  local ok, err = pcall(OnUpdate, self, elapsed)
  if not ok then
    NavHud_ErrorCount = NavHud_ErrorCount + 1
    if NavHud_ErrorCount == 1 then
      NavHud_LastError = tostring(err)
      print("NavHud error: " .. NavHud_LastError)
    end
  end
end

----------------------------------------------------------------------------
-- Events
----------------------------------------------------------------------------

local function OnEvent(self, event, arg1)
  if event == "UI_ERROR_MESSAGE" then
    errCount = (errCount + 1) % M18
    local t = Num(arg1)
    if t ~= nil then errType = F18(t + 1) else errType = 0 end
    return
  end
  local b = EV_OPEN[event]
  if b ~= nil then WIN[b] = true; staleSince = nil; return end
  b = EV_CLOSE[event]
  if b ~= nil then WIN[b] = false; return end
  if event == "PLAYER_INTERACTION_MANAGER_FRAME_SHOW" then
    local t = Num(arg1)
    if t ~= nil and t > 0 then
      itype = t
      WIN[PIT_BIT[t] or BIT_OTHER] = true
      staleSince = nil
    end
    return
  end
  if event == "PLAYER_INTERACTION_MANAGER_FRAME_HIDE" then
    local t = Num(arg1)
    if t ~= nil then
      WIN[PIT_BIT[t] or BIT_OTHER] = false
      if t == itype then itype = 0 end
    end
    return
  end
  if event == "PLAYER_ENTERING_WORLD" then
    ClearWindows()
    Layout()
    return
  end
  if event == "DISPLAY_SIZE_CHANGED" or event == "UI_SCALE_CHANGED" then
    Layout()
    return
  end
end

local EVENTS = {
  "UI_ERROR_MESSAGE",
  "GOSSIP_SHOW", "GOSSIP_CLOSED",
  "MERCHANT_SHOW", "MERCHANT_CLOSED",
  "QUEST_GREETING", "QUEST_DETAIL", "QUEST_PROGRESS", "QUEST_COMPLETE", "QUEST_FINISHED",
  "TRAINER_SHOW", "TRAINER_CLOSED",
  "TAXIMAP_OPENED", "TAXIMAP_CLOSED",
  "BANKFRAME_OPENED", "BANKFRAME_CLOSED",
  "MAIL_SHOW", "MAIL_CLOSED",
  "AUCTION_HOUSE_SHOW", "AUCTION_HOUSE_CLOSED",
  "PLAYER_INTERACTION_MANAGER_FRAME_SHOW", "PLAYER_INTERACTION_MANAGER_FRAME_HIDE",
  "PLAYER_ENTERING_WORLD", "DISPLAY_SIZE_CHANGED", "UI_SCALE_CHANGED",
}
for i = 1, #EVENTS do
  pcall(frame.RegisterEvent, frame, EVENTS[i])   -- an unknown event must not break loading
end

frame:SetScript("OnEvent", OnEvent)
frame:SetScript("OnUpdate", SafeOnUpdate)
Layout()
frame:Show()

print("NavHud 2.0.0 loaded: display-only state strip Row 1 (v1) + Row 2 (mouseover/nameplates). Run /run NavHud_Probe() to inspect.")
