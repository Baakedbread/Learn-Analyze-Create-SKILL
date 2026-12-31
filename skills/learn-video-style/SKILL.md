---
name: learn-video-style
description: Use when the user wants Claude to study, copy, match, reverse-engineer or write down the style of a video or channel (editing, camera, pacing, colour, captions, sound, voice, script), asks for a "style file" or "style bible", wants frame-by-frame analysis, or says a generated video does not look like its reference.
---

# Learn a video's style

A style is a table of numbers plus a few drawings rules, not adjectives. "Punchy camera" cannot be reproduced; "14 to 23 px a frame at the peak, there in 5 frames, still 15 to 28 % of the time" can. Measure every frame, write one style file, build from it, then measure your own output with the same tool until it lands inside the reference's range.

Paths below are relative to this skill's folder.

## Steps

1. **Pick 3 or more videos** of the same style (one video gives you its accidents, three give you a range). Look at each first: a channel often mixes styles. Leave out any that differ and say so.
2. **Measure.** With files: `python3 scripts/analyze.py a.mp4 b.mp4 --out study [--words a.words.json] [--mask 0.64-0.76]`. `--mask` hides burned-in captions from the camera tracker. No file, or the site refuses downloads: play it in a browser the user can already use and run `scripts/browser_measure.js` there (header explains it). Do not get around bot checks; ask the user for the files instead.
3. **Look at every sheet** in `study/<video>/sheets/`: 60 consecutive frames each, 2 seconds a sheet. Go through one topic at a time, in this order, and write numbers in the style file as you go: script, captions, shots and cuts, camera, characters, line work, light, colour, texture, depth, effects, sound. One pass per topic finds what a single general look misses.
4. **Measure drawings in ratios**, never pixels: outline as % of head width, body height in heads, caption width as % of the frame. Zoom into a full-size frame for this.
5. **Write the style file** from `references/style-file-template.md`. Every line is a number, a range, or a rule with a count ("in 14 of 20 videos"). Mark each `measured`, `seen` (read off frames by eye) or `guess`.
6. **Make targets**: `python3 scripts/compare.py --make targets.json study/*/report.json`.
7. **Build a short test**, then measure it with the same script and run `python3 scripts/compare.py study_ours/x/report.json targets.json`. Then view `compare.py --side ours.mp4 ref.mp4 side.jpg`. Fix the biggest gap, render, measure again. Stop when nothing is OFF and the side-by-side shows no difference you can name.

## Reading the numbers

| Number | Trap |
|---|---|
| hold / drift / move % | A slow push of 0.1 % a frame looks still between two frames. The tracker compares frames 5 apart for this. If you write your own tracker and it says "still 80 % of the time", it is missing pushes. |
| cuts | Explosions, flashes and very fast moves look like cuts. Check each time in the list against the sheet. |
| peak speed | px per frame at 720x1280. Double it for 1440 output, x1.5 for 1080. |
| attack / release | Frames from 10 % of the peak speed up, and back down. Equal = symmetric ease. Attack much shorter = snap and settle. |
| browser and file numbers | Different code paths. Compare browser numbers only with `node scripts/measure_file.mjs ours.mp4 .64,.76 ours.json`, which runs the browser code on a file. |
| voice pitch, words per second | Match the narrator to both. Pitch wrong by 30 % is heard at once even if the timbre is right. |

## Common mistakes

- Describing instead of measuring ("warm, cinematic"). Give luma, saturation, the hex of light and of shade.
- Copying a video instead of its style. Take proportions, timing and light. Make your own characters, stories, names and sets, and publish no frames of the reference.
- Judging from stills only. Timing lives between frames: always check a strip of consecutive frames around one camera landing, one cut, one hit and one expression change.
- Changing three things between measurements. Then you do not know which one helped.
- Calling it matched because it looks good alone. Side by side or it does not count.
