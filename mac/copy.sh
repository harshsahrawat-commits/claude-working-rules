#!/bin/bash
# The Mac helper: copies the Mac's ~/.claude/CLAUDE.md into this repository's mac/CLAUDE.md and pushes it
# with the Mac's own GitHub sign-in (the owner, 7 December 2026). macOS runs it whenever the file changes and
# once a night (mac/install.sh sets that up), from a clone kept only for this in ~/.claude-master-copy.
# Copies go one way: change ~/.claude/CLAUDE.md itself, never mac/CLAUDE.md.
# The copy goes in whole, every line as written (the owner, 7 December 2026, 20:38 UTC). Only a file with
# anything shaped like a secret or a key is held back: the last copy stays, mac/check.json names the line
# and the kind of secret, and the weekly watch tells the owner. The log (~/Library/Logs/claude-mac-copy.log)
# holds line numbers and reasons, never the text.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
src="$HOME/.claude/CLAUDE.md"
say() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M')" "$*"; }
[ -f "$src" ] || { say "No ~/.claude/CLAUDE.md: nothing to copy."; exit 0; }
git pull -q --rebase origin main || { say "Could not update the local copy of the master."; exit 1; }
tmp=$(mktemp -d)
python3 scripts/public_check.py "$src" --name mac/CLAUDE.md --whole --out "$tmp/out.md" --report "$tmp/check.json" \
  | while read -r line; do say "$line"; done
python3 - "$tmp" <<'PY'
# Writes mac/CLAUDE.md and mac/check.json only when the checked text or the findings changed.
import json, os, sys, datetime
tmp = sys.argv[1]
with open(os.path.join(tmp, "check.json")) as f:
    report = json.load(f)
report["checked"] = datetime.date.today().isoformat()
old = {}
if os.path.exists("mac/check.json"):
    with open("mac/check.json") as f:
        old = json.load(f)
header = ("<!-- Copy of ~/.claude/CLAUDE.md from the owner's Mac, copied whole.\n"
          "     Never edit it here: change the Mac's own file, and this copy follows within a minute.\n"
          "     scripts/public_check.py holds a copy back only when it holds something shaped like a key. -->\n\n")
new_text = None
if os.path.exists(os.path.join(tmp, "out.md")):
    with open(os.path.join(tmp, "out.md")) as f:
        new_text = header + f.read()
old_text = open("mac/CLAUDE.md").read() if os.path.exists("mac/CLAUDE.md") else None
same_report = {k: v for k, v in old.items() if k != "checked"} == {k: v for k, v in report.items() if k != "checked"}
if new_text is not None and new_text != old_text:
    with open("mac/CLAUDE.md", "w") as f:
        f.write(new_text)
if new_text is not None and new_text != old_text or not same_report:
    if report["status"] == "file-left-out":
        report["note"] = ("Not copied: the file holds something shaped like a secret or a key. The last copy stays. "
                          "Remove the key from ~/.claude/CLAUDE.md (and replace it), and the next copy follows.")
    with open("mac/check.json", "w") as f:
        json.dump(report, f, indent=1)
        f.write("\n")
PY
rm -rf "$tmp"
git add mac/CLAUDE.md mac/check.json 2>/dev/null
if git diff --cached --quiet; then say "No change."; exit 0; fi
git commit -q -m "Copy the Mac's CLAUDE.md, checked" && git push -q origin HEAD:main \
  && say "Copied and pushed." || { say "Saved locally; the push failed (GitHub sign-in?). The next run tries again."; exit 1; }
