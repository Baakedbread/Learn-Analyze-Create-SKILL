#!/usr/bin/env python3
"""Measure a video's style at its native frame rate. Every frame, numbers only.

    analyze.py VIDEO [VIDEO ...] --out DIR [--words W.json] [--mask 0.64-0.76] [--no-sheets]

Needs ffmpeg/ffprobe on PATH and numpy. Writes, per video, DIR/<name>/:
    report.json   every number            frames.csv   per-frame camera + colour
    REPORT.md     the numbers, readable   sheets/      overview.jpg + every-frame sheets (60 frames each)
and, over all videos, DIR/STYLE_NUMBERS.md (median and range of each metric).

--mask  band of the height (fractions) hidden from the camera tracker, for burned-in captions.
--words word timings: [{"w","s","e"}], YouTube json3, or .vtt/.srt. <video>.words.json is picked up by itself.
"""
import argparse, csv, json, math, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np

REF_H = 1280.0   # speeds are reported in px at 720x1280 (or 1280 on the long side) so videos compare


# ------------------------------------------------------------------ decode
def probe(p):
    j = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', p],
                                  capture_output=True, check=True).stdout)
    v = next(s for s in j['streams'] if s['codec_type'] == 'video')
    n, d = v['avg_frame_rate'].split('/')
    fps = float(n) / max(1.0, float(d))
    w, h = int(v['width']), int(v['height'])
    rot = next((abs(int(s.get('rotation', 0))) for s in v.get('side_data_list', []) if 'rotation' in s), 0)
    if rot in (90, 270):
        w, h = h, w
    return dict(w=w, h=h, fps=fps, dur=float(j['format']['duration']),
                audio=any(s['codec_type'] == 'audio' for s in j['streams']))


def frames(p, w, h, fps, pix='gray'):
    """yield every frame, scaled, as uint8"""
    ch = 1 if pix == 'gray' else 3
    pr = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', p, '-an', '-vf', f'fps={fps:.6f},scale={w}:{h}:flags=area',
                           '-f', 'rawvideo', '-pix_fmt', pix, '-'], stdout=subprocess.PIPE, bufsize=w * h * ch * 8)
    size = w * h * ch
    while True:
        b = pr.stdout.read(size)
        if len(b) < size:
            break
        a = np.frombuffer(b, np.uint8)
        yield a.reshape(h, w) if ch == 1 else a.reshape(h, w, 3)
    pr.stdout.close(); pr.wait()


# ------------------------------------------------------------------ camera: tiled sub-pixel phase correlation
class Cam:
    """similarity fit (tx, ty, zoom, roll) between two frames from a grid of phase-correlated tiles.
    One global integer correlation misses anything under ~1 px and every zoom: that is how slow push-ins
    get reported as 'the camera is still'. Tiles + sub-pixel peaks + a 5-frame baseline catch them."""

    def __init__(self, w, h, mask):
        self.T = T = 64
        xs = np.linspace(0, w - T, 4 if w < h else 6).round().astype(int)
        ys = np.linspace(0, h - T, 6 if w < h else 4).round().astype(int)
        self.t = [(x, y) for y in ys for x in xs
                  if not (mask and (y + T / 2) / h > mask[0] - .02 and (y + T / 2) / h < mask[1] + .02)]
        win = np.hanning(T); self.win = np.outer(win, win).astype(np.float32)
        self.c = np.array([(x + T / 2 - w / 2, y + T / 2 - h / 2) for x, y in self.t])
        self.R = math.hypot(w, h) / 2

    def spec(self, f):
        T = self.T
        a = np.stack([f[y:y + T, x:x + T] for x, y in self.t]).astype(np.float32)
        a -= a.mean((1, 2), keepdims=True)
        self.tex = a.std((1, 2))
        return np.fft.rfft2(a * self.win), self.tex

    def fit(self, A, B):
        (Fa, ta), (Fb, tb) = A, B
        T = self.T
        X = Fb * np.conj(Fa)
        r = np.fft.irfft2(X / (np.abs(X) + 1e-3 * np.abs(X).max((1, 2), keepdims=True) + 1e-9), s=(T, T))
        k = r.reshape(len(r), -1).argmax(1); py, px = k // T, k % T
        i = np.arange(len(r)); pk = r[i, py, px]

        def sub(m1, c, p1):
            d = m1 - 2 * c + p1
            return np.where(np.abs(d) > 1e-9, .5 * (m1 - p1) / np.where(np.abs(d) > 1e-9, d, 1), 0).clip(-.5, .5)
        dx = px + sub(r[i, py, (px - 1) % T], pk, r[i, py, (px + 1) % T]); dx = np.where(dx > T / 2, dx - T, dx)
        dy = py + sub(r[i, (py - 1) % T, px], pk, r[i, (py + 1) % T, px]); dy = np.where(dy > T / 2, dy - T, dy)
        ok = (ta > 3) & (tb > 3) & (pk > .06)
        if ok.sum() < 5:
            return None
        c, d = self.c[ok], np.stack([dx, dy], 1)[ok]
        M = np.zeros((2 * len(c), 4)); M[0::2, 0] = 1; M[1::2, 1] = 1
        M[0::2, 2] = c[:, 0]; M[1::2, 2] = c[:, 1]; M[0::2, 3] = -c[:, 1]; M[1::2, 3] = c[:, 0]
        y = d.reshape(-1); w = np.ones(len(c))
        for _ in range(8):
            W = np.repeat(np.sqrt(w), 2)
            s = np.linalg.lstsq(M * W[:, None], y * W, rcond=None)[0]
            e = np.hypot(*(d - (M @ s).reshape(-1, 2)).T)
            w = 1 / (1 + (e / max(.25, np.median(e))) ** 2)
        inl = (e < max(.6, 2.5 * np.median(e))).mean()
        return s[0], s[1], s[2], math.degrees(s[3]), inl     # px, px, zoom fraction, deg, inlier share


def gauss(x, s):
    k = np.arange(-int(4 * s) - 1, int(4 * s) + 2); g = np.exp(-k ** 2 / (2 * s * s)); g /= g.sum()
    return np.convolve(np.pad(x, len(k) // 2, mode='edge'), g, 'valid')


# ------------------------------------------------------------------ timestamps on sheets without a font library
DIG = {c: [int(b, 2) for b in r.split()] for c, r in {
    '0': '111 101 101 101 111', '1': '010 110 010 010 111', '2': '111 001 111 100 111', '3': '111 001 111 001 111',
    '4': '101 101 111 001 001', '5': '111 100 111 001 111', '6': '111 100 111 101 111', '7': '111 001 001 010 010',
    '8': '111 101 111 101 111', '9': '111 101 111 001 111', '.': '000 000 000 000 010'}.items()}


def stamp(im, s, k=2):
    im[0:7 * k, 0:(4 * len(s) + 1) * k] = 0
    for i, ch in enumerate(s):
        for r, bits in enumerate(DIG[ch]):
            for b in range(3):
                if bits >> (2 - b) & 1:
                    y, x = (r + 1) * k, (4 * i + b + 1) * k
                    im[y:y + k, x:x + k] = (0, 255, 0)


def write_jpg(path, im):
    h, w = im.shape[:2]
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-i', '-',
                    '-q:v', '3', path], input=im.tobytes(), check=True)


def sheets(p, info, out):
    os.makedirs(out, exist_ok=True)
    tall = info['h'] >= info['w']
    tw = 160 if tall else 256; th = int(round(tw * info['h'] / info['w'] / 2) * 2)
    cols = 12 if tall else 8
    per = 60; rows = math.ceil(per / cols)
    step = max(1, int(round(info['fps'] * max(1, info['dur'] / 60))))      # overview: ~60 tiles for the whole video
    ov, buf, n, jobs = [], [], 0, ThreadPoolExecutor(3)

    def grid(tiles):
        g = np.zeros((math.ceil(len(tiles) / cols) * th, cols * tw, 3), np.uint8)
        for i, a in enumerate(tiles):
            g[i // cols * th:(i // cols + 1) * th, i % cols * tw:(i % cols + 1) * tw] = a
        return g
    for i, f in enumerate(frames(p, tw, th, info['fps'], 'rgb24')):
        f = f.copy(); stamp(f, f'{i / info["fps"]:.2f}')
        if i % step == 0:
            ov.append(f)
        buf.append(f)
        if len(buf) == per:
            jobs.submit(write_jpg, f'{out}/s{n:03d}_{(i - per + 1) / info["fps"]:06.2f}s.jpg', grid(buf)); n += 1; buf = []
    if buf:
        jobs.submit(write_jpg, f'{out}/s{n:03d}_{(i - len(buf) + 1) / info["fps"]:06.2f}s.jpg', grid(buf)); n += 1
    write_jpg(f'{out}/overview.jpg', grid(ov)); jobs.shutdown()
    return n


# ------------------------------------------------------------------ picture
def picture(p, info, mask):
    fps = info['fps']; tall = info['h'] >= info['w']
    long = 320; k = long / max(info['w'], info['h'])
    w, h = int(round(info['w'] * k / 2) * 2), int(round(info['h'] * k / 2) * 2)
    px = REF_H / long                                           # tracker px -> report px
    cam = Cam(w, h, mask); R = cam.R * px
    prev, hist, rows, specs, zero = None, None, [], [], (0, 0, 0, 0, 0)
    pal = []
    for i, f in enumerate(frames(p, w, h, fps, 'rgb24')):
        g = f @ np.array([.2126, .7152, .0722], np.float32)
        s = cam.spec(g)
        hh = np.stack([np.histogram(f[..., c], 16, (0, 256))[0] for c in range(3)]).ravel() / (w * h * 3)
        fit = cam.fit(specs[-1], s) if specs else None
        far = cam.fit(specs[-5], s) if len(specs) >= 5 else None
        small = g[::4, ::4]
        diff = float(np.abs(small - prev).mean()) if prev is not None else 0.
        hd = float(np.abs(hh - hist).sum() / 2) if hist is not None else 0.
        mx, mn = f.max(2).astype(float), f.min(2).astype(float)
        lu = np.percentile(g, [2, 50, 98]) / 255
        rows.append(dict(t=i / fps, diff=diff, hist=hd, fit=fit, far=far, lum=float(g.mean() / 255), std=float(g.std() / 255),
                         p2=lu[0], p50=lu[1], p98=lu[2], sat=float(((mx - mn) / np.maximum(mx, 1)).mean())))
        if i % max(1, int(fps / 2)) == 0:
            pal.append((i / fps, f[::4, ::4].reshape(-1, 3)))
        prev, hist = small, hh; specs = (specs + [s])[-5:]
    n = len(rows)
    diff = np.array([r['diff'] for r in rows]); hd = np.array([r['hist'] for r in rows])
    # a cut: a spike in both picture and histogram, that the camera tracker cannot explain, and that does not flip back
    med = np.array([np.median(np.r_[diff[max(0, i - 8):i], diff[i + 1:i + 9]]) if n > 9 else 0 for i in range(n)])
    lost = np.array([r['fit'] is None or r['fit'][4] < .55 for r in rows])
    cuts = [i for i in range(1, n) if diff[i] > max(9, 3.2 * med[i]) and (hd[i] > .10 and lost[i] or hd[i] > .28)
            and diff[i] == diff[max(0, i - 3):i + 4].max()]
    flash = [i for i in range(2, n - 2) if rows[i]['lum'] > .82 and rows[i]['lum'] - min(rows[i - 2]['lum'], rows[min(n - 1, i + 6)]['lum']) > .2]
    # camera path: 1-frame fits, falling back to the 5-frame baseline when the move is under the 1-frame noise floor
    v = np.zeros((n, 4)); seen = np.zeros(n, bool); cutset = set(cuts)
    for i, r in enumerate(rows):
        if i in cutset:
            continue
        a, b = r['fit'], r['far']
        if b and b[4] > .5 and math.hypot(b[0], b[1]) / 5 < 1 and not cutset & set(range(i - 3, i + 1)):
            v[i] = [b[0] / 5, b[1] / 5, b[2] / 5, b[3] / 5]; seen[i] = True
        elif a and a[4] > .45:
            v[i] = a[:4]; seen[i] = True
    v[:, :2] *= px
    shots = [0] + cuts + [n]
    sm = np.concatenate([np.stack([gauss(v[a:b, c], 1.2) for c in range(4)], 1) for a, b in zip(shots, shots[1:]) if b > a])
    tr = np.hypot(sm[:, 0], sm[:, 1]); speed = np.hypot(tr, np.abs(sm[:, 2]) * R)
    ok = seen.copy()
    # moves: peaks >= 6 px/f, attack and release measured to 10 % of the peak
    mv, i = [], 0
    while i < n:
        if speed[i] >= 6 and speed[i] == speed[max(0, i - 6):i + 7].max():
            a = i
            while a > 0 and a not in cutset and speed[a - 1] > .1 * speed[i] and (speed[a - 1] <= speed[a] * 1.15): a -= 1
            b = i
            while b < n - 1 and b + 1 not in cutset and speed[b + 1] > .1 * speed[i] and speed[b + 1] <= speed[b] * 1.15: b += 1
            z, ro = float(np.expm1(np.log1p(sm[a:b + 1, 2]).sum())), float(sm[a:b + 1, 3].sum())
            dx, dy = float(sm[a:b + 1, 0].sum()), float(sm[a:b + 1, 1].sum())
            kind = 'whip' if tr[i] > 45 else 'zoom' if abs(z) * R > math.hypot(dx, dy) else 'pan' if abs(dx) > abs(dy) else 'tilt'
            mv.append(dict(t=i / fps, peak=float(speed[i]), attack=i - a, release=b - i, dx=dx, dy=dy, zoom=z, roll=ro, kind=kind))
            i = b + 1
        else:
            i += 1
    # impact shake: translation that flips sign on consecutive frames
    hf = v[:, 1] - gauss(v[:, 1], 1.5); shake = [i for i in range(2, n - 2) if abs(hf[i]) > 2.5 and hf[i] * hf[i - 1] < 0 and hf[i] * hf[i + 1] < 0]
    quiet = ok & (tr < 2)
    zq = sm[quiet, 2]
    L = np.diff(shots) / fps
    q = lambda a, *p: [round(float(x), 3) for x in np.percentile(a, p)] if len(a) else None
    rep = dict(
        cuts=dict(n=len(cuts), times=[round(c / fps, 2) for c in cuts], per_min=round(len(cuts) / (n / fps) * 60, 1),
                  shot_len_p10_50_90=q(L, 10, 50, 90), flash_frames=len(flash)),
        camera=dict(hold_pct=round(100 * float((speed[ok] < .3).mean()), 1), drift_pct=round(100 * float(((speed[ok] >= .3) & (speed[ok] < 2)).mean()), 1),
                    move_pct=round(100 * float((speed[ok] >= 2).mean()), 1), tracked_pct=round(100 * float(ok.mean()), 1),
                    speed_p50_p90=q(speed[ok], 50, 90), moves_per_10s=round(len(mv) / (n / fps) * 10, 2),
                    peak_p25_50_75=q([m['peak'] for m in mv], 25, 50, 75), attack_f=q([m['attack'] for m in mv], 25, 50, 75),
                    release_f=q([m['release'] for m in mv], 25, 50, 75), kinds={k: sum(m['kind'] == k for m in mv) for k in ('zoom', 'pan', 'tilt', 'whip')},
                    quiet_push_pct_per_f=round(100 * float(np.median(zq[zq > .0002])), 3) if (zq > .0002).any() else 0,
                    quiet_push_in_share=round(float((zq > .0005).mean()), 2) if len(zq) else 0, shake_frames=len(shake)),
        colour=dict(lum=q([r['lum'] for r in rows], 10, 50, 90), contrast_std=q([r['std'] for r in rows], 50), p2=q([r['p2'] for r in rows], 50),
                    p98=q([r['p98'] for r in rows], 50), sat=q([r['sat'] for r in rows], 10, 50, 90)),
        palette=palette(pal), shots=shot_table(rows, shots, sm, fps, R), moves=[{k: round(x, 3) if isinstance(x, float) else x for k, x in m.items()} for m in mv])
    return rep, rows, sm, speed


def palette(pal, k=8):
    X = np.concatenate([a for _, a in pal]).astype(np.float32)
    rng = np.random.default_rng(0); X = X[rng.choice(len(X), min(20000, len(X)), False)]
    C = X[rng.choice(len(X), k, False)]
    for _ in range(18):
        d = ((X[:, None] - C[None]) ** 2).sum(2).argmin(1)
        C = np.stack([X[d == j].mean(0) if (d == j).any() else C[j] for j in range(k)])
    n = np.bincount(d, minlength=k) / len(d)
    return [dict(hex='#%02x%02x%02x' % tuple(int(x) for x in C[j]), share=round(float(n[j]), 3)) for j in np.argsort(-n)]


def shot_table(rows, shots, sm, fps, R):
    out = []
    for a, b in zip(shots, shots[1:]):
        if b <= a: continue
        z = float(np.expm1(np.log1p(sm[a:b, 2]).sum())); r = rows[a:b]
        out.append(dict(start=round(a / fps, 2), len=round((b - a) / fps, 2), dx=round(float(sm[a:b, 0].sum())), dy=round(float(sm[a:b, 1].sum())),
                        zoom_pct=round(100 * z), roll=round(float(sm[a:b, 3].sum()), 1), lum=round(float(np.mean([x['lum'] for x in r])), 2),
                        sat=round(float(np.mean([x['sat'] for x in r])), 2)))
    return out


# ------------------------------------------------------------------ sound
def sound(p, cuts, words):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', p, '-ac', '1', '-ar', '32000', '-f', 'f32le', '-'], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.float32); sr, hop, N = 32000, 320, 1024                                  # 10 ms hops
    if len(a) < sr // 2: return None
    F = np.lib.stride_tricks.sliding_window_view(np.pad(a, (N // 2, N)), N)[::hop][:len(a) // hop]
    S = np.concatenate([np.abs(np.fft.rfft(F[i:i + 2000] * np.hanning(N))) ** 2 for i in range(0, len(F), 2000)])
    fr = np.fft.rfftfreq(N, 1 / sr); B = {'sub': (30, 110), 'low': (110, 400), 'mid': (400, 3000), 'high': (3000, 8000), 'air': (8000, 15000)}
    E = {k: 10 * np.log10(S[:, (fr >= x) & (fr < y)].sum(1) + 1e-9) for k, (x, y) in B.items()}
    rms = 10 * np.log10((F ** 2).mean(1) + 1e-12)
    loud = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', p, '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
    g = lambda k: (re.findall(rf'{k}:\s+(-?[\d.]+)', loud) or [None])[-1]
    out = dict(lufs=float(g('I') or 0), lra=float(g('LRA') or 0), peak=float(g('Peak') or 0), silence_over_0_5s=runs(rms < -50, 50))
    flux = np.maximum(0, np.diff(np.sqrt(S), axis=0)).sum(1); flux = np.r_[0, flux]
    th = np.array([np.median(flux[max(0, i - 40):i + 41]) for i in range(len(flux))])
    on = np.array([i for i in range(3, len(flux) - 3) if flux[i] > 2.6 * th[i] and flux[i] == flux[i - 3:i + 4].max()])
    out['onsets_per_s'] = round(len(on) / (len(a) / sr), 2)
    sub = E['sub'] - np.median(E['sub']); hits = [i for i in range(5, len(sub) - 5) if sub[i] > 14 and sub[i] == sub[i - 5:i + 6].max()]
    out['sub_hits_per_min'] = round(len(hits) / (len(a) / sr) * 60, 1)
    if cuts:
        w = [E['high'][max(0, int(c * 100) - 12):int(c * 100) + 1].mean() - E['high'][max(0, int(c * 100) - 45):max(1, int(c * 100) - 25)].mean() for c in cuts]
        out['cuts_with_whoosh_pct'] = round(100 * float(np.mean(np.array(w) > 4)))
        out['cuts_with_hit_pct'] = round(100 * float(np.mean([len(on) and np.abs(on - c * 100).min() < 6 for c in cuts])))
    if words:
        T = np.arange(len(rms)) / 100; sp = np.zeros(len(rms), bool)
        for w in words: sp |= (T >= w['s']) & (T < w['e'])
        if (~sp).sum() > 20: out['bed_vs_voice_db'] = round(float(np.median(rms[~sp]) - np.median(rms[sp])), 1)
    else:
        out['bed_vs_voice_db'] = round(float(np.percentile(rms, 8) - np.percentile(rms, 75)), 1); out['bed_note'] = 'no word timings: p8 minus p75 of level'
    return out


def runs(m, k):
    c = n = 0
    for x in m:
        n = n + 1 if x else 0
        c += n == k
    return c


# ------------------------------------------------------------------ words
def load_words(p):
    s = open(p, encoding='utf8').read()
    if p.endswith(('.vtt', '.srt')):
        out = []
        ts = lambda x: sum(float(v) * 60 ** i for i, v in enumerate(reversed(x.replace(',', '.').split(':'))))
        for m in re.finditer(r'([\d:.,]+) --> ([\d:.,]+)[^\n]*\n(.+?)(?:\n\n|\Z)', s, re.S):
            a, b, ws = ts(m[1]), ts(m[2]), re.sub(r'<[^>]+>', '', m[3]).split()
            out += [dict(w=w, s=a + (b - a) * i / len(ws), e=a + (b - a) * (i + 1) / len(ws)) for i, w in enumerate(ws)]
        return out
    j = json.loads(s)
    if isinstance(j, dict):                                                                           # YouTube json3
        w = [((e['tStartMs'] + g.get('tOffsetMs', 0)) / 1000, g['utf8'].strip()) for e in j['events'] for g in e.get('segs', []) if g['utf8'].strip()]
        w = [x for x in w if not x[1].startswith('[')]
        return [dict(w=x, s=t, e=min(t + .09 + .055 * len(x), w[i + 1][0] if i + 1 < len(w) else t + .5)) for i, (t, x) in enumerate(w)]
    return j


def speech(ws):
    n, d = len(ws), ws[-1]['e'] - ws[0]['s']
    gaps = np.array([b['s'] - a['e'] for a, b in zip(ws, ws[1:])]); txt = ' '.join(w['w'] for w in ws)
    sent = [x for x in re.split(r'(?<=[.!?])\s+', txt) if x]
    return dict(words=n, wpm=round(n / d * 60), words_per_s=round(n / d, 2), first_word_s=round(ws[0]['s'], 2), gaps_over_0_25s=int((gaps > .25).sum()),
                longest_gap_s=round(float(gaps.max()), 2), words_per_sentence=round(float(np.median([len(s.split()) for s in sent])), 1), hook=sent[0], last_line=sent[-1])


# ------------------------------------------------------------------ run
def flat(d, pre=''):
    for k, v in d.items():
        if isinstance(v, dict): yield from flat(v, f'{pre}{k}.')
        elif isinstance(v, (int, float)): yield pre + k, v
        elif isinstance(v, list) and v and all(isinstance(x, (int, float)) for x in v) and len(v) <= 3: yield pre + k, v


def one(p, a):
    name = re.sub(r'[^\w-]+', '_', os.path.splitext(os.path.basename(p))[0])[:60]; out = f'{a.out}/{name}'; os.makedirs(out, exist_ok=True)
    info = probe(p); mask = tuple(float(x) for x in a.mask.split('-')) if a.mask else None
    wp = a.words or next((q for q in (os.path.splitext(p)[0] + e for e in ('.words.json', '.json3', '.en.json3', '.en.vtt', '.vtt', '.srt')) if os.path.exists(q)), None)
    ws = load_words(wp) if wp else None
    with ThreadPoolExecutor(2) as ex:
        sh = None if a.no_sheets else ex.submit(sheets, p, info, out + '/sheets')
        rep, rows, sm, speed = picture(p, info, mask)
        rep = dict(file=os.path.basename(p), video=info, **rep)
        if info['audio']: rep['sound'] = sound(p, rep['cuts']['times'], ws)
        if ws: rep['speech'] = speech(ws)
        rep['sheets'] = sh.result() if sh else 0
    json.dump(rep, open(out + '/report.json', 'w'), indent=1)
    with open(out + '/frames.csv', 'w', newline='') as f:
        c = csv.writer(f); c.writerow('frame t dx dy zoom_pct roll_deg speed lum sat p2 p98 diff'.split())
        for i, r in enumerate(rows):
            c.writerow([i, round(r['t'], 3), *(round(float(x), 3) for x in (sm[i, 0], sm[i, 1], 100 * sm[i, 2], sm[i, 3], speed[i], r['lum'], r['sat'], r['p2'], r['p98'], r['diff']))])
    with open(out + '/REPORT.md', 'w') as f:
        f.write(f'# {rep["file"]}\n\n{info["w"]}x{info["h"]}, {info["fps"]:.2f} fps, {info["dur"]:.1f} s, {len(rows)} frames measured. Speeds are px per frame at 720x1280.\n\n| metric | value |\n|---|---|\n')
        for k, v in flat({k: v for k, v in rep.items() if k in ('cuts', 'camera', 'colour', 'sound', 'speech') and v}): f.write(f'| {k} | {v} |\n')
        f.write('\nPalette: ' + ', '.join(f'{c["hex"]} {c["share"]:.0%}' for c in rep['palette']) + '\n\n| shot start | length | pan x | pan y | zoom % | roll | luma | sat |\n|---|---|---|---|---|---|---|---|\n')
        for s in rep['shots']: f.write('| ' + ' | '.join(str(s[k]) for k in ('start', 'len', 'dx', 'dy', 'zoom_pct', 'roll', 'lum', 'sat')) + ' |\n')
    print(f'{name}: {len(rows)} frames, {rep["cuts"]["n"]} cuts, {rep["sheets"]} sheets -> {out}/REPORT.md', flush=True)
    return rep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('videos', nargs='+'); ap.add_argument('--out', default='style'); ap.add_argument('--words'); ap.add_argument('--mask'); ap.add_argument('--no-sheets', action='store_true')
    a = ap.parse_args()
    if a.words and len(a.videos) > 1: sys.exit('--words is for one video; for several, put <video>.words.json next to each')
    os.makedirs(a.out, exist_ok=True)
    reps = [one(p, a) for p in a.videos]
    tab = {}
    for r in reps:
        for k, v in flat({k: v for k, v in r.items() if k in ('cuts', 'camera', 'colour', 'sound', 'speech') and v}):
            tab.setdefault(k, []).append(v[len(v) // 2] if isinstance(v, list) else v)
    with open(a.out + '/STYLE_NUMBERS.md', 'w') as f:
        f.write(f'# Style numbers from {len(reps)} videos\n\n| metric | median | min | max |\n|---|---|---|---|\n')
        for k, v in tab.items(): f.write(f'| {k} | {np.median(v):.3g} | {min(v):.3g} | {max(v):.3g} |\n')
    print(a.out + '/STYLE_NUMBERS.md')


if __name__ == '__main__':
    main()
