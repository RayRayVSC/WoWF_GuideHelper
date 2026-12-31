import sys
from PIL import Image
# count the cyan-green crystal pixels of a Deeprun Tram car in a 2364x1330 screenshot (rows 150-700, every 2nd px)
im = Image.open(sys.argv[1]).convert('RGB')
try:
    import numpy as np
    a = np.asarray(im)[150:700:2, 0:im.size[0]:2].astype(int)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    m = (g > 150) & (b > 110) & (r < 130) & (g - r > 70)
    n = int(m.sum())
    ys = np.nonzero(m)[0]
    med = int(np.median(ys)) * 2 + 150 if n else -1
    print(n, med)
except ImportError:
    px = im.load(); n = 0; ys = []
    for y in range(150, 700, 2):
        for x in range(0, im.size[0], 2):
            r, g, b = px[x, y]
            if g > 150 and b > 110 and r < 130 and g - r > 70:
                n += 1; ys.append(y)
    ys.sort()
    print(n, ys[len(ys) // 2] if ys else -1)
