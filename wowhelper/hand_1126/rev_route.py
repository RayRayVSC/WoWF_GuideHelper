# rev_route.py <in> <out> - (2026-11-26, main session) write a route file with the same points in reverse order.
# Point flags are kept per point except "stop", which moves to the new last point; the first point loses narrow/noedge.
import sys
src, dst = sys.argv[1], sys.argv[2]
head, pts = [], []
for l in open(src, encoding='utf-8'):
    s = l.strip()
    if s.startswith('p '):
        a = s.split()
        pts.append((a[1], a[2], [f for f in a[3:] if f != 'stop']))
    elif s and not s.startswith('#'):
        head.append(s)
pts.reverse()
# 2026-11-27 (main session): the leading walk points of the reversed route (the last yards before the NPC on
# the way in) become run. Leaving the stand at walk pace stalled on a door sill (5500, 00:13): the executor jumps
# over a sill only in run mode. Walk points further along (steep stretches) keep their pace.
for k in range(len(pts)):
    if pts[k][2] and pts[k][2][0] == 'walk':
        pts[k] = (pts[k][0], pts[k][1], ['run'] + pts[k][2][1:])
    else:
        break
# 2026-11-27 (rule1_run, wowhelper_dev/rule1_run): the owner's rule 1 (only running; walking pace only within 3 yd
# of the target NPC). The way back leaves the NPC, so every point of it runs, not only the leading ones: a walk
# point further along (a stair, a door, a ledge of the way in) runs too, keeping its other words (narrow, noedge).
# Switch: environment RULE1_RUN=0 gives back the behaviour above (only the leading walk points run).
import os
if os.environ.get('RULE1_RUN', '1') != '0':
    pts = [(x, y, ['run' if w == 'walk' else w for w in fl]) for (x, y, fl) in pts]
with open(dst, 'w', newline='\n', encoding='utf-8') as f:
    f.write('\n'.join(head) + '\n')
    for k, (x, y, fl) in enumerate(pts):
        if k == 0: fl = [fl[0]] if fl else ['run']
        if k == len(pts) - 1 and 'stop' not in fl: fl = fl + ['stop']
        f.write('p %s %s %s\n' % (x, y, ' '.join(fl)))
print(dst, len(pts), 'points')
