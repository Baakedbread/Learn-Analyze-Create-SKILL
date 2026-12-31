#!/usr/bin/env python3
"""Is ours inside the reference's range?
  compare.py --make targets.json ref1.json ref2.json ...     lowest to highest value of every number over the reference videos
  compare.py ours.json targets.json                          table: in / near / OFF, with the direction to change
  compare.py --side ours.mp4 ref.mp4 out.jpg [seconds ...]   ours on the top row, reference below, same moments
Use reports from the SAME tool on both sides (all analyze.py report.json, or all measure_file.mjs / browser_measure.js output)."""
import json, subprocess, sys
SKIP = {'frames', 'file', 'moves', 'shots', 'palette', 'times', 'sheets', 'video', 'hook', 'last_line', 'flash_frames', 'words', 'kinds', 'n', 'dur'}
def flat(d, pre=''):
    o = {}
    for k, v in d.items():
        if k in SKIP: continue
        if k == 'cuts' and isinstance(v, list): o['cuts_per_min'] = len([c for c in v if c > .1]) / (d['frames'] / 30) * 60; continue
        if isinstance(v, dict): o.update(flat(v, pre + k + '.'))
        elif isinstance(v, list) and v and all(isinstance(x, (int, float)) for x in v):
            q = ['p25', 'median', 'p75'] if k in ('peak', 'attack', 'release') or 'p25' in k or k.endswith('_f') else ['low', 'typical', 'high']
            for i, x in enumerate(v): o[f'{pre}{k}.' + (q[i] if len(v) == 3 else ['typical', 'high'][i] if len(v) == 2 else 'value')] = x
        elif isinstance(v, (int, float)) and not isinstance(v, bool): o[pre + k] = v
    return o
load = lambda p: json.load(open(p)); a = sys.argv[1:]
if len(a) < 2: sys.exit(__doc__)
if a[0] == '--make':
    F = [flat(load(p)) for p in a[2:]]; T = {k: [min(f[k] for f in F), max(f[k] for f in F)] for k in F[0] if all(k in f for f in F)}; json.dump(T, open(a[1], 'w'), indent=1); print(f'{len(T)} targets from {len(F)} videos -> {a[1]}')
elif a[0] == '--side':
    ours, ref, out, *ts = a[1:]; dur = min(float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout) for p in (ours, ref)); ts = [float(t) for t in ts] or [dur * (i + .5) / 7 for i in range(7)]
    cmd = ['ffmpeg', '-v', 'error', '-y'] + [x for p in (ours, ref) for t in ts for x in ('-ss', f'{t:.3f}', '-i', p)]; n = len(ts); f = ''.join(f'[{i}:v]trim=end_frame=1,scale=-2:560,setsar=1[v{i}];' for i in range(2 * n)) + ''.join(''.join(f'[v{r * n + i}]' for i in range(n)) + f'hstack=inputs={n}[r{r}];' for r in (0, 1)) + '[r0][r1]vstack=inputs=2'
    subprocess.run(cmd + ['-filter_complex', f, '-frames:v', '1', '-q:v', '3', out], check=True); print(out)
else:
    o, T = flat(load(a[0])), load(a[1]); off = 0; print(f'{"number":26}{"ours":>9}   {"reference":>17}')
    for k, (lo, hi) in T.items():
        if k not in o: continue
        v = o[k]; m = .15 * max(abs(lo), abs(hi), hi - lo); s = 'in' if lo <= v <= hi else ('near' if lo - m <= v <= hi + m else 'OFF: ' + ('raise it' if v < lo else 'lower it')); off += s.startswith('OFF'); print(f'{k:26}{v:9.3g}   {lo:8.3g} .. {hi:<7.3g} {s}')
    print(f'\n{off} numbers off')
