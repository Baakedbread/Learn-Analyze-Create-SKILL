#!/bin/bash
# copies the skill into Claude's skills folder (an older copy is kept as a backup)
set -e; cd "$(dirname "$0")"; D="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"; mkdir -p "$D"; s=learn-video-style
[ -e "$D/$s" ] && mv "$D/$s" "$D/$s.bak-$(date +%s)"
cp -R "skills/$s" "$D/$s"; echo "installed $D/$s"
