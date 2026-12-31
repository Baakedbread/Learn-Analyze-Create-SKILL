# Learn Video Style

The free Claude skill from my YouTube video **Easy VIRAL  Animated Shorts Using Claude FOR FREE**.

It teaches Claude to study any video **one frame at a time** and write its style down as numbers instead of vague words like "energetic" or "vibrant": cuts, camera speed, light, color, captions, pacing and sound. Then Claude measures *your* video the same way, puts the two side by side, and tells you exactly what is off.

It runs on your own computer. No AI video generator.

**Tested on** *The Light That Drove Him Mad*, a 37 s animated Short. Claude measured three reference Shorts (5,420 frames), and the final result was 15 of 25 numbers in range, 9 close and 1 still off.

## What's inside

Everything is in `skills/learn-video-style/`.

| Path | What it is |
|---|---|
| `SKILL.md` | The skill: the full process, how to read the numbers, and the common mistakes |
| `scripts/analyze.py` | Measures every frame of a video file: cuts, camera moves, light, color, speech and sound, plus contact sheets of every frame |
| `scripts/compare.py` | Turns the reference videos into target ranges, then marks each of your numbers as in, near or OFF. Also makes side-by-side pictures |
| `scripts/browser_measure.js` | Measures the picture of a video you can play in a browser but don't have as a file |
| `scripts/measure_file.mjs` | Runs that same browser measurement on your own file, so the two compare fairly |
| `references/style-file-template.md` | The style file Claude fills in: script, captions, shots, camera, characters, lines, light, texture and sound |

## Install

1. Download this page as a ZIP (green **Code** button, then **Download ZIP**) and unzip it.
2. Open a terminal in the unzipped folder and run:

```bash
bash install.sh
```

It copies one folder into `~/.claude/skills`. That's all. You can also copy `skills/learn-video-style` there by hand.

You need [Claude Code](https://claude.com/claude-code), [ffmpeg](https://ffmpeg.org), Python 3.10 or newer, and numpy. If anything is missing, just ask Claude to install it for you. [Node](https://nodejs.org) is only needed for `measure_file.mjs`.

## The prompt

In Claude Code, say:

> Use the learn-video-style skill on these videos: [files or links].
> Go through every frame, one topic at a time, and write a style file in numbers.
> Tell me which lines you measured, and which ones you guessed.

Claude then follows `SKILL.md`: measure every frame, look at every sheet, write the style file, set the targets, build a short test, and compare it with the original.

## Notes

- Use **three or more videos** of the same style. One video only shows you its accidents.
- Video files give the best results. For links, Claude may need to play the video in a browser, or ask you for the file.
- Tested on a Mac.
- Copy the style, not the work. Your characters, story, facts and voice should always be your own.

## License

MIT (see [LICENSE](LICENSE)). No footage from other channels is included.
