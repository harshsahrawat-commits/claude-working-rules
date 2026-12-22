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
git pull -q --rebase origin main || printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M')" "Could not update the local copy of the master."
exec python3 mac/helper.py
