"""tram_ourcar.py - (2026-11-26, wowhelper_dev/tram_fix; updated 2026-12-03 round 6) the ONE car decision every
tram script calls. Reads a poll picture (or, for log replay, a logged "count row" pair) and prints whether a car
stands on OUR track, the track right in front of the platform edge, with the numbers it used. It sends nothing and
never decides alone to board: the scripts still want two polls in a row that say OURCAR and agree (count within
15 %, row within 40 px), plus check 2 on a fresh picture.

  python tram_ourcar.py poll  <png> <CAR_MIN> <EMPTY_MAX>
  python tram_ourcar.py pair  <count> <row> <CAR_MIN> <EMPTY_MAX>      (log replay fallback, numbers only)
  python tram_ourcar.py floor <png>                                    (check 2, see below)

Camera-invariant design (2026-12-03 round 6):
  Both the crystal count and the median row shift with camera zoom and camera pitch (e.g. far zoom downward pitch:
  our car n=740-1041 at row=618-626; normal playing zoom horizontal pitch: our car n=9982-9993 at row=276, where
  row < 460 broke the old absolute row threshold). What stays invariant across ALL camera zooms, pitches and both
  stations is the doorway crystal blob geometry:
  - Every real far-track car crystal ever photographed (11-25, 11-26 worst-case n=644, 12-03 10:55 far zoom,
    12-03 15:08 normal zoom) has single-blob area <= 307 px (never >= FLOOR_AREA=350).
  - Every parked car on our track shows a left and right doorway crystal flanking screen centre (MID_X=1182) inside
    rows FLOOR_ROW_MIN..FLOOR_ROW_MAX (150..800, above lower HUD/chat at yc >= 820), each with area >= 350 px and
    height >= 18 px, on overlapping rows at the same vertical level (|ly - ry| <= max(60, 0.5*max(lh, rh))), with doorway span in
    [FLOOR_MIN_SPAN=220, FLOOR_MAX_SPAN=1200] (rejects on-player spell buffs like Fortitude span=86 px),
    scale-invariant doorway aspect ratio span / mean_h <= FLOOR_MAX_SPAN_H (19.0: standing cars 6.3-18.4, shrinks
    6.5-9.6; rejects inter-car empty pits P138=19.9, P156=20.6, P376=23.2), and centering asymmetry
    |(MID_X - lx) - (rx - MID_X)| / span <= FLOOR_MAX_ASYM (0.65: standing edge cars 0.04-0.06, off-centre waiting
    spot 0.60; rejects lopsided moving cars P182=0.85, P138=0.70).

poll / pair print one line:  <VERDICT> n=<count> row=<median row> [nlow=<n>] car_min=.. empty_max=.. row_min=460
  OURCAR   poll (with image blobs): n >= CAR_MIN and floor_verdict(blobs) is FLOOR.
           pair (numbers-only log replay): n >= CAR_MIN and (row >= ROW_MIN or n >= HIGH_CAR_MIN).
  EMPTY    no car on our track (nothing, or only a far-track car).
  PARTIAL  in between (e.g. car arriving/leaving, coupling wheel, or inter-car gap).
  ERR      picture unreadable / wrong size / bad numbers (the menu stops before boarding).

floor prints:  FLOOR|NOFLOOR left=<area>x<height>@<x> right=<area>x<height>@<x> big=<count> largest=<area>x<height>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cyan3  # noqa: E402

ROW_MIN = cyan3.ROW_MIN          # 460 (kept for numbers-only log replay)
HIGH_CAR_MIN = 1500              # numbers-only fallback at horizontal/close zoom (>2.2x worst far car 683)
FLOOR_AREA = 350                 # all real far-track crystals <= 307 px; our-track standing >= 531 px (shrink >= 396)
FLOOR_H = 18
FLOOR_ROW_MIN = 150              # covers horizontal/close zoom (yc=259-301) through far zoom (yc=627-634)
FLOOR_ROW_MAX = 800              # above lower HUD / action bars / chat (yc >= 820)
MID_X = 1182
FLOOR_MIN_SPAN = 220             # real doorways 458-972 px (shrink 282-320); rejects spell buffs (Fortitude 86 px)
FLOOR_MAX_SPAN = 1200            # rejects extreme opposite-edge pairings
FLOOR_MAX_SPAN_H = 19.0          # scale-invariant span/h: standing 6.3-18.4; inter-car empty pits 19.9-23.2
FLOOR_MAX_ASYM = 0.65            # doorway centring: standing edge 0.04-0.06, wait spot 0.60; moving P182 0.85


def _in_floor_band(bl):
    return [
        b for b in bl
        if b[0] >= FLOOR_AREA
        and (b[2] - b[1]) >= FLOOR_H
        and FLOOR_ROW_MIN <= (b[1] + b[2]) / 2.0 <= FLOOR_ROW_MAX
    ]


def _best_doorway_pair(in_band):
    left = [b for b in in_band if (b[3] + b[4]) / 2.0 < MID_X]
    right = [b for b in in_band if (b[3] + b[4]) / 2.0 >= MID_X]
    best = None
    best_key = None
    for lb in left:
        lx = (lb[3] + lb[4]) / 2.0
        ly = (lb[1] + lb[2]) / 2.0
        lh = lb[2] - lb[1]
        for rb in right:
            rx = (rb[3] + rb[4]) / 2.0
            ry = (rb[1] + rb[2]) / 2.0
            rh = rb[2] - rb[1]
            span = rx - lx
            if span < FLOOR_MIN_SPAN or span > FLOOR_MAX_SPAN:
                continue
            if abs(ly - ry) > max(60.0, 0.5 * max(lh, rh)):
                continue
            # Both sides of a doorway must share at least one scanline.
            # In a moving gap, crystals from two different heights can
            # pass the 60-pixel tolerance and the span test after scaling.
            # Bottom rows in cyan3.blobs are exclusive.
            if max(lb[1], rb[1]) >= min(lb[2], rb[2]):
                continue
            h_mean = 0.5 * (lh + rh)
            span_h = span / max(1.0, h_mean)
            if span_h > FLOOR_MAX_SPAN_H:
                continue
            asym = abs((MID_X - lx) - (rx - MID_X)) / span
            if asym > FLOOR_MAX_ASYM:
                continue
            key = (span_h, asym, -min(lb[0], rb[0]))
            if best_key is None or key < best_key:
                best_key = key
                best = (lb, rb)
    return best, left, right


def verdict(n, row, car_min, empty_max, blobs=None):
    if blobs is not None:
        in_band = _in_floor_band(blobs)
        best, _l, _r = _best_doorway_pair(in_band)
        if n >= car_min and best is not None:
            return 'OURCAR'
        if n < empty_max or (not in_band and row < ROW_MIN):
            return 'EMPTY'
        return 'PARTIAL'
    near_ok = (row >= ROW_MIN) or (n >= HIGH_CAR_MIN)
    if n >= car_min and near_ok:
        return 'OURCAR'
    if n < empty_max or not near_ok:
        return 'EMPTY'
    return 'PARTIAL'


def _ints(*a):
    return [int(x) for x in a]


def _measure_and_blobs(png):
    orig = cyan3._load
    cache = {}

    def _once(path):
        if path not in cache:
            cache[path] = orig(path)
        return cache[path]

    cyan3._load = _once
    try:
        d = cyan3.measure(png)
        bl = cyan3.blobs(png)
        return d, bl
    finally:
        cyan3._load = orig


def cmd_poll(png, car_min, empty_max):
    car_min, empty_max = _ints(car_min, empty_max)
    if car_min <= empty_max:
        raise ValueError('CAR_MIN_must_be_larger_than_EMPTY_MAX')
    d, bl = _measure_and_blobs(png)
    v = verdict(d['n'], d['med'], car_min, empty_max, blobs=bl)
    return '%s n=%d row=%d nlow=%d car_min=%d empty_max=%d row_min=%d' % (
        v, d['n'], d['med'], d['nlow'], car_min, empty_max, ROW_MIN)


def cmd_pair(n, row, car_min, empty_max):
    n, row, car_min, empty_max = _ints(n, row, car_min, empty_max)
    if car_min <= empty_max:
        raise ValueError('CAR_MIN_must_be_larger_than_EMPTY_MAX')
    v = verdict(n, row, car_min, empty_max)
    return '%s n=%d row=%d car_min=%d empty_max=%d row_min=%d' % (v, n, row, car_min, empty_max, ROW_MIN)


def floor_verdict(bl):
    in_band = _in_floor_band(bl)
    best, left, right = _best_doorway_pair(in_band)

    def fmt(b):
        if b is None:
            return '-'
        return '%dx%d@%d' % (b[0], b[2] - b[1], (b[3] + b[4]) // 2)

    if best is not None:
        v, lb, rb = 'FLOOR', best[0], best[1]
    else:
        v = 'NOFLOOR'
        lb = left[0] if left else None
        rb = right[0] if right else None
    top = bl[0] if bl else None
    tops = ('%dx%d' % (top[0], top[2] - top[1])) if top else '-'
    return '%s left=%s right=%s big=%d largest=%s' % (v, fmt(lb), fmt(rb), len(in_band), tops)


def cmd_floor(png):
    return floor_verdict(cyan3.blobs(png))


def main():
    a = sys.argv[1:]
    try:
        if len(a) == 4 and a[0] == 'poll':
            print(cmd_poll(a[1], a[2], a[3]))
        elif len(a) == 5 and a[0] == 'pair':
            print(cmd_pair(a[1], a[2], a[3], a[4]))
        elif len(a) == 2 and a[0] == 'floor':
            print(cmd_floor(a[1]))
        else:
            print('ERR usage')
            return 2
    except Exception as e:
        print('ERR %s' % str(e).replace(' ', '_')[:80])
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
