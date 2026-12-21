#!/usr/bin/env bash
# Saves what a job of the AI watch has staged in its checkout of the private repository `ai-watch`: one commit,
# pushed to that repository's main. Another job may have pushed in between, so each try first puts this commit
# on top of the latest main. If main still refuses after three tries and a spare branch was named, the commit
# goes there instead, so that what a paid session wrote is never lost with the machine.
#
#   bash ai-watch/save.sh <checkout> <commit message> [<spare branch>]
#
# It prints one plain line for the public log (saved, nothing to save, or where it went) and exits 1 only
# when the commit reached GitHub nowhere. Tried on scratch repositories: ai-watch/test_save.py.
set -euo pipefail
checkout=$1
message=$2
spare=${3:-}
pause=${SAVE_PAUSE_SECONDS:-5}
cd "$checkout"
if git diff --cached --quiet; then
  echo "saved: nothing to save"
  exit 0
fi
git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
  commit --quiet -m "$message"
for try in 1 2 3; do
  if git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
       pull --quiet --rebase --autostash origin main >/dev/null 2>&1 \
     && git push --quiet origin HEAD:main >/dev/null 2>&1; then
    echo "saved: $(git show --format= --name-only HEAD | wc -l) files"
    exit 0
  fi
  git rebase --abort >/dev/null 2>&1 || true
  sleep $((try * pause))
done
if [ -n "$spare" ] && git push --quiet origin "HEAD:refs/heads/$spare" >/dev/null 2>&1; then
  echo "saved on a spare branch, because main refused it three times"
  exit 0
fi
echo "saved: FAILED, the commit reached GitHub nowhere"
exit 1
