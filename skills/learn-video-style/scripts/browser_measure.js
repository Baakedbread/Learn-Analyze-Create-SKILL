// For videos you can play in a browser but have no file for. Paste into the page (or run through a browser tool), then:
//   VS.start()                step through every frame of the page's <video> (muted); poll VS.progress()
//   VS.report([.64,.76])      camera, cuts, colour; the argument is the caption band to ignore
//   VS.sheet(times, cols, w)  draw frames as a stamped grid over the page, then screenshot it
// Same metrics and units as analyze.py (px per frame at 720x1280). Reads only the pixels already on screen; saves nothing.
window.VS = (() => {
  const vid = () => [...document.querySelectorAll('video')].find(v => v.duration > 0), S = { g: [], st: [], i: 0, n: 0 };
  const seek = (v, t) => new Promise(r => { const h = setTimeout(r, 2500); v.addEventListener('seeked', () => { clearTimeout(h); r(); }, { once: true }); v.currentTime = t; });
  // one frame of pixels (nc channels) -> small grey picture + colour statistics
  const push = (d, nc) => { const n = S.W * S.H, g = new Float32Array(n), h = new Uint32Array(256); let r = 0, e = 0, b = 0, s = 0;
    for (let q = 0; q < n; q++) { const R = d[q * nc], G = d[q * nc + 1], B = d[q * nc + 2], mx = Math.max(R, G, B), mn = Math.min(R, G, B), l = .2126 * R + .7152 * G + .0722 * B; r += R; e += G; b += B; s += mx ? (mx - mn) / mx : 0; g[q] = l; h[l | 0]++; }
    const pc = p => { let a = 0; for (let q = 0; q < 256; q++) { a += h[q]; if (a >= p * n) return q; } return 255; }; S.g.push(g); S.st.push([r / n | 0, e / n | 0, b / n | 0, +(s / n).toFixed(3), pc(.02), pc(.5), pc(.98)]); };
  const start = async (fps = 30) => {
    const v = vid(); v.muted = true; v.pause(); const tall = v.videoHeight >= v.videoWidth, L = 160, k = L / Math.max(v.videoWidth, v.videoHeight), W = S.W = Math.round(v.videoWidth * k), H = S.H = Math.round(v.videoHeight * k);
    const c = document.createElement('canvas'); c.width = W; c.height = H; const x = c.getContext('2d', { willReadFrequently: true }); S.fps = fps; S.n = Math.floor(v.duration * fps); S.g = []; S.st = [];
    for (let i = 0; i < S.n; i++) {
      await seek(v, (i + .5) / fps); x.drawImage(v, 0, 0, W, H); push(x.getImageData(0, 0, W, H).data, 4); S.i = i + 1;
    } S.done = true;
  };
  // similarity fit (tx, ty, zoom, roll) by robust Lucas-Kanade from a coarse block-search start
  const fit = (A, B, mask) => {
    const { W, H } = S, cx = W / 2, cy = H / 2, y0 = mask ? mask[0] * H : -1, y1 = mask ? mask[1] * H : -1; let best = 1e9, tx = 0, ty = 0;
    for (let dy = -30; dy <= 30; dy += 3) for (let dx = -24; dx <= 24; dx += 3) { let s = 0, n = 0; for (let y = 32; y < H - 32; y += 6) { if (y > y0 && y < y1) continue; for (let x = 26; x < W - 26; x += 5) { s += Math.abs(A[y * W + x] - B[(y + dy) * W + x + dx]); n++; } } s = s / n + .02 * Math.hypot(dx, dy); if (s < best) { best = s; tx = dx; ty = dy; } }
    let p = [tx, ty, 0, 0], sig = 12, res = 0;
    for (let it = 0; it < 12; it++) {
      const M = Array.from({ length: 4 }, () => new Float64Array(5)); let rs = 0, n = 0;
      for (let y = 3; y < H - 3; y += 2) { if (y > y0 && y < y1) continue; for (let x = 3; x < W - 3; x += 2) {
        const X = x - cx, Y = y - cy, u = x + p[0] + p[2] * X - p[3] * Y, v = y + p[1] + p[2] * Y + p[3] * X; if (u < 1 || v < 1 || u > W - 3 || v > H - 3) continue;
        const iu = u | 0, iv = v | 0, a = u - iu, b = v - iv, q = iv * W + iu, val = (1 - b) * ((1 - a) * B[q] + a * B[q + 1]) + b * ((1 - a) * B[q + W] + a * B[q + W + 1]);
        const gx = (B[q + 1 + (b > .5 ? W : 0)] - B[q - 1 + (b > .5 ? W : 0)]) / 2, gy = (B[q + W + (a > .5 ? 1 : 0)] - B[q - W + (a > .5 ? 1 : 0)]) / 2, e = A[y * W + x] - val, w = 1 / (1 + (e / sig) ** 2) ** 2, J = [gx, gy, gx * X + gy * Y, -gx * Y + gy * X];
        for (let i = 0; i < 4; i++) { for (let j = 0; j < 4; j++) M[i][j] += w * J[i] * J[j]; M[i][4] += w * J[i] * e; } rs += Math.min(60, Math.abs(e)); n++; } }
      if (n < 200) return null; res = rs / n; sig = Math.max(3, res * 1.2); for (let i = 0; i < 4; i++) M[i][i] += 1e-3 + M[i][i] * 1e-4;
      for (let i = 0; i < 4; i++) for (let j = i + 1; j < 4; j++) { const f = M[j][i] / M[i][i]; for (let k = i; k < 5; k++) M[j][k] -= f * M[i][k]; } const d = [0, 0, 0, 0]; for (let i = 3; i >= 0; i--) { d[i] = M[i][4]; for (let j = i + 1; j < 4; j++) d[i] -= M[i][j] * d[j]; d[i] /= M[i][i]; } p = p.map((v, i) => v + d[i]); if (Math.hypot(d[0], d[1]) < .002 && Math.abs(d[2]) < 1e-5) break;
    } return Math.abs(p[2]) > .4 ? null : [...p, res];
  };
  const pct = (a, q) => { a = [...a].sort((x, y) => x - y); return a.length ? +a[Math.min(a.length - 1, Math.floor(q * a.length))].toFixed(3) : null; };
  const report = mask => {
    const { g, st, n, fps, W, H } = S, K = 1280 / Math.max(W, H), RR = Math.hypot(W, H) / 2 * K, one = [], v = []; for (let i = 0; i < n; i++) one.push(i ? fit(g[i - 1], g[i], mask) : null);
    const rs = one.map((f, i) => i ? (f ? f[4] : 60) : 0), cuts = []; for (let i = 1; i < n; i++) { const nb = []; for (let j = Math.max(1, i - 8); j < Math.min(n, i + 9); j++) if (j !== i) nb.push(rs[j]); if (rs[i] > 14 && rs[i] > 2.6 * pct(nb, .5) && rs[i] >= Math.max(...rs.slice(Math.max(1, i - 3), i + 4))) cuts.push(i); } const cs = new Set(cuts);
    for (let i = 0; i < n; i++) { let f = one[i]; if (cs.has(i) || !f) { v.push([0, 0, 0, 0, 0]); continue; } if (Math.hypot(f[0], f[1]) < .8 && i > 4 && ![0, 1, 2, 3].some(k => cs.has(i - k))) { const b = fit(g[i - 5], g[i], mask); if (b && b[4] < 20) f = b.map(z => z / 5); } v.push([f[0] * K, f[1] * K, f[2], f[3] * 57.3, 1]); }
    const sm = v.map((_, i) => { const o = [0, 0, 0, 0]; let w = 0; for (let k = -4; k <= 4; k++) { const j = i + k; if (j < 0 || j >= n || !v[j][4]) continue; if (cuts.some(c => (c > Math.min(i, j)) && c <= Math.max(i, j))) continue; const e = Math.exp(-k * k / 2.88); w += e; for (let c = 0; c < 4; c++) o[c] += e * v[j][c]; } return w ? o.map(z => z / w) : o; });
    const tr = sm.map(z => Math.hypot(z[0], z[1])), sp = sm.map((z, i) => Math.hypot(tr[i], Math.abs(z[2]) * RR)), ok = sp.filter((_, i) => v[i][4]), mv = [];
    for (let i = 1; i < n - 1; i++) if (sp[i] >= 6 && sp[i] === Math.max(...sp.slice(Math.max(0, i - 6), i + 7))) { let a = i, b = i; while (a > 0 && !cs.has(a) && sp[a - 1] > .1 * sp[i] && sp[a - 1] <= sp[a] * 1.15) a--; while (b < n - 1 && !cs.has(b + 1) && sp[b + 1] > .1 * sp[i] && sp[b + 1] <= sp[b] * 1.15) b++; const sum = c => sm.slice(a, b + 1).reduce((s, z) => s + z[c], 0); mv.push({ t: +(i / fps).toFixed(2), pk: +sp[i].toFixed(1), at: i - a, rel: b - i, zoom: +(100 * sum(2)).toFixed(0), dx: sum(0) | 0, dy: sum(1) | 0, roll: +sum(3).toFixed(1) }); i = b; }
    const quiet = sm.filter((z, i) => v[i][4] && tr[i] < 2).map(z => z[2]), L = [0, ...cuts, n].slice(1).map((c, i) => (c - [0, ...cuts][i]) / fps), sh = x => +(100 * ok.filter(x).length / ok.length).toFixed(1);
    return { frames: n, cuts: cuts.map(c => +(c / fps).toFixed(2)), shot: [.1, .5, .9].map(q => pct(L, q)), hold: sh(s => s < .3), drift: sh(s => s >= .3 && s < 2), move: sh(s => s >= 2), speed: [pct(ok, .5), pct(ok, .9)], moves10s: +(mv.length / (n / fps) * 10).toFixed(1), peak: [.25, .5, .75].map(q => pct(mv.map(m => m.pk), q)), attack: [.25, .5, .75].map(q => pct(mv.map(m => m.at), q)), release: [.25, .5, .75].map(q => pct(mv.map(m => m.rel), q)), quietPush: pct(quiet.filter(z => z > .0002).map(z => 100 * z), .5), pushIn: +(quiet.filter(z => z > .0005).length / quiet.length).toFixed(2), pullOut: +(quiet.filter(z => z < -.0005).length / quiet.length).toFixed(2), lum: [.1, .5, .9].map(q => pct(st.map(s => (.2126 * s[0] + .7152 * s[1] + .0722 * s[2]) / 255), q)), sat: [.1, .5, .9].map(q => pct(st.map(s => s[3]), q)), p2: pct(st.map(s => s[4] / 255), .5), p98: pct(st.map(s => s[6] / 255), .5), moves: mv };
  };
  const sheet = async (times, cols = 7, tw = 205) => { const v = vid(); v.pause(); const th = Math.round(tw * v.videoHeight / v.videoWidth), rows = Math.ceil(times.length / cols); document.getElementById('vs')?.remove(); const c = document.createElement('canvas'); c.id = 'vs'; c.width = cols * tw * 2; c.height = rows * th * 2; c.style.cssText = `position:fixed;left:0;top:0;z-index:2147483647;width:${cols * tw}px;height:${rows * th}px`; document.documentElement.appendChild(c); const x = c.getContext('2d'); x.scale(2, 2); for (let i = 0; i < times.length; i++) { await seek(v, times[i]); await new Promise(r => setTimeout(r, 50)); const X = i % cols * tw, Y = Math.floor(i / cols) * th; x.drawImage(v, X, Y, tw, th); x.fillStyle = '#000'; x.fillRect(X, Y, 38, 13); x.fillStyle = '#0f0'; x.font = 'bold 11px monospace'; x.fillText(times[i].toFixed(2), X + 2, Y + 10); } return 'ready'; };
  return { S, start, push, report, sheet, fit, progress: () => [S.i, S.n, !!S.done] };
})();
