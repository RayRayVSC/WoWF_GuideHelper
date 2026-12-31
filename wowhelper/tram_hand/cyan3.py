"""cyan3.py - (2026-11-26, wowhelper_dev/tram_fix) measures the cyan crystal pixels of Deeprun Tram cars in a
screenshot on the 2364x1330 calibration grid. cyan2.py stays as it is; this file only adds numbers.

measure(path) -> dict
  n, med   exactly the two numbers cyan2.py prints (rows 150-698, every 2nd row and column, same colour test),
           so every "cyan <n> <row>" line in the old logs can be replayed through the new rule unchanged.
  nlow     how many of those sampled pixels lie at row >= ROW_MIN (460) - logged only, not used by the rule.
blobs(path) -> list of (area, top, bottom, left, right), full resolution, 8-connected, area >= 40 px,
  rows 150-999 and columns 0-1989 (the quest list and the minimap on the right are left out).

CLI: python cyan3.py <png>  ->  "<n> <med> nlow=<nlow>"   (or "ERR <reason>")
"""
import sys

ROW_MIN = 460
W_EXP, H_EXP = 2364, 1330


def _calibrated(im):
    from PIL import Image, ImageFilter
    w, h = im.size
    # Restrict recognition to the reference grid and the tested client
    # rounding. Other viewports need their own station evidence.
    if (w, h) not in ((W_EXP, H_EXP), (2370, 1333)):
        raise ValueError('size %dx%d, expected %dx%d or 2370x1333' % (w, h, W_EXP, H_EXP))
    rgb = im.convert('RGB')
    if (w, h) == (W_EXP, H_EXP):
        return rgb
    # The far doorway is only 25 pixels tall. Compensate for subpixel
    # interpolation blur before measuring, keeping the same color, area,
    # span/height, alignment and poll stability checks on the reference grid.
    grid = rgb.resize((W_EXP, H_EXP), getattr(Image, 'Resampling', Image).BICUBIC)
    return grid.filter(ImageFilter.UnsharpMask(radius=0.75, percent=100, threshold=3))


def _load(path):
    from PIL import Image
    with Image.open(path) as im:
        return _calibrated(im)


def _mask(a):
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return (g > 150) & (b > 110) & (r < 130) & (g - r > 70)


def measure(path):
    import numpy as np
    im = _load(path)
    a = np.asarray(im)[150:700:2, 0:im.size[0]:2].astype(int)
    m = _mask(a)
    n = int(m.sum())
    ys = np.nonzero(m)[0]
    med = int(np.median(ys)) * 2 + 150 if n else -1
    nlow = int((ys * 2 + 150 >= ROW_MIN).sum()) if n else 0
    return dict(n=n, med=med, nlow=nlow)


def blobs(path):
    import numpy as np
    im = _load(path)
    a = np.asarray(im)[150:1000, 0:1990].astype(int)
    m = _mask(a)
    ys, xs = np.nonzero(m)
    todo = set(zip(ys.tolist(), xs.tolist()))
    out = []
    while todo:
        seed = todo.pop()
        stack = [seed]
        area = 0
        top = bot = seed[0]
        lef = rig = seed[1]
        while stack:
            y, x = stack.pop()
            area += 1
            if y < top: top = y
            if y > bot: bot = y
            if x < lef: lef = x
            if x > rig: rig = x
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (y + dy, x + dx)
                    if q in todo:
                        todo.remove(q)
                        stack.append(q)
        if area >= 40:
            out.append((area, top + 150, bot + 151, lef, rig + 1))
    out.sort(reverse=True)
    return out


def main():
    if len(sys.argv) != 2:
        print('ERR usage: cyan3.py <png>')
        return 2
    try:
        d = measure(sys.argv[1])
    except Exception as e:
        print('ERR %s' % str(e).replace(' ', '_')[:80])
        return 1
    print('%d %d nlow=%d' % (d['n'], d['med'], d['nlow']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
