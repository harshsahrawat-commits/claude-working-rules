#!/bin/bash
# Sets up the Mac helper (mac/copy.sh) once: macOS then runs it whenever ~/.claude/CLAUDE.md changes, once a
# night at 02:30, and at log-in. Safe to run again: it replaces its own set-up and nothing else.
# From a new Mac, in Terminal: [ -d ~/.claude-master-copy ] || git clone https://github.com/harshsahrawat-commits/claude-working-rules.git ~/.claude-master-copy; bash ~/.claude-master-copy/mac/install.sh
# Undo: launchctl bootout gui/$(id -u)/com.claude.mac-claude-md-copy; rm ~/Library/LaunchAgents/com.claude.mac-claude-md-copy.plist
set -euo pipefail
label=com.claude.mac-claude-md-copy
dir="$(cd "$(dirname "$0")/.." && pwd)"
plist="$HOME/Library/LaunchAgents/$label.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$dir/mac/copy.sh</string></array>
  <key>WatchPaths</key><array><string>$HOME/.claude/CLAUDE.md</string></array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>2</integer><key>Minute</key><integer>30</integer></dict>
  <key>RunAtLoad</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string></dict>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/claude-mac-copy.log</string>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/claude-mac-copy.log</string>
</dict>
</plist>
PLIST
# The first run is here, in Terminal, so a GitHub sign-in prompt (if any) can appear once.
echo "First run:"
bash "$dir/mac/copy.sh" || true
launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$plist"
echo "The Mac helper is set up: it brings the rules in local.md to this Mac at log-in and once a night."
