// node measure_file.mjs video.mp4 [maskTop,maskBottom] [out.json]   runs browser_measure.js on a file, so a file and a video measured in the browser compare like for like
import fs from 'node:fs'; import { spawnSync } from 'node:child_process';
const [f, mask, out] = process.argv.slice(2); globalThis.window = {}; globalThis.document = { querySelectorAll: () => [] }; (0, eval)(fs.readFileSync(new URL('./browser_measure.js', import.meta.url), 'utf8')); const V = window.VS;
const p = JSON.parse(spawnSync('ffprobe', ['-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'json', f]).stdout).streams[0], k = 160 / Math.max(p.width, p.height), W = Math.round(p.width * k), H = Math.round(p.height * k);
const r = spawnSync('ffmpeg', ['-v', 'error', '-i', f, '-vf', `fps=30,scale=${W}:${H}:flags=area`, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], { maxBuffer: 2 ** 31 }).stdout, n = Math.floor(r.length / (W * H * 3)); Object.assign(V.S, { W, H, n, fps: 30, g: [], st: [] });
for (let i = 0; i < n; i++) V.push(r.subarray(i * W * H * 3, (i + 1) * W * H * 3), 3);
const R = V.report(mask && mask !== '-' ? mask.split(',').map(Number) : null); if (out) fs.writeFileSync(out, JSON.stringify(R, null, 1)); console.log(JSON.stringify({ ...R, moves: R.moves.length }));
