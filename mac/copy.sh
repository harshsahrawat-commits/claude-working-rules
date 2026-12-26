#!/bin/bash
# The Mac helper. macOS runs it at log-in, each night at 02:30 and whenever ~/.claude/CLAUDE.md changes
# (mac/install.sh sets that up), from a clone of the master kept only for this in ~/.claude-master-copy.
# 1. It brings that clone up to date, so a change to local.md reaches this Mac (the owner, 21 December 2026:
#    the Mac's rules live in local.md here, and ~/.claude/CLAUDE.md is one line that loads it).
# 2. mac/helper.py keeps ~/.claude/CLAUDE.md that one line, and sends the day's facts about this Mac's Claude
#    tools to the owner's private repository ai-watch. Nothing is ever pushed to this public repository.
# The name copy.sh stays because macOS was told to run a file of that name on 7 December 2026.
# The log is ~/Library/Logs/claude-mac-copy.log; it never holds the text of a rule or a setting.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
# Only that clone, which nobody works in, is made equal to GitHub outright: a leftover commit of the old helper
# would otherwise stop every later update. Anywhere else this script changes no file of the checkout.
updated=no
if [ "$(pwd -P)" = "$(cd "$HOME/.claude-master-copy" 2>/dev/null && pwd -P)" ]; then
  git rebase --abort 2>/dev/null
  for wait in 0 60 120 300; do      # a Mac that just woke at 02:30 has no network yet (18 to 20 December 2026)
    sleep "$wait"
    git fetch -q origin main && git checkout -q -f -B main origin/main && updated=yes && break
  done
fi
exec python3 mac/helper.py --updated "$updated"
