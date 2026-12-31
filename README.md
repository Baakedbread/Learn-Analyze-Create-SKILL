# learn-video-style

A free skill for [Claude Code](https://claude.com/claude-code). Claude goes through a video one frame at a time and writes its style down as numbers: cuts, camera, light, color, captions, pacing and sound. Then it measures your own video the same way and tells you what is off.

## Install

```bash
bash install.sh
```

It copies one folder into `~/.claude/skills`. That's all.

## What it needs

Claude Code, plus tools that are all free:
ffmpeg, Python 3.10 or newer, and numpy.

## The prompt

> Use the learn-video-style skill on these videos: [files or links].
> Go through every frame, one topic at a time, and write a style file in numbers.
> Tell me which lines you measured, and which ones you guessed.

Copy the style, not the work: your own characters, your own story, your own facts.

MIT.
