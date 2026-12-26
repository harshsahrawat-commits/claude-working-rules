#!/bin/bash
# Brings the owner's shared files in every project up to date with the master, through one pull request
# per project on the branch shared-rules-copy:
#   working-rules.md -> docs/working-rules.md   (the working rules)
#   code-review.md   -> docs/code-review.md     (the review standard; the project's own review lines
#                                                stay in its CLAUDE.md, "Code review in this project")
# The pull request changes only these files and merges itself once the project's required checks pass
# (the owner, 7 December 2026: no review, checks on GitHub's machines). A newer master replaces a pending
# copy on the same branch, so a project never has more than one, and a pending copy is closed once the
# default branch already holds the master (the master moved back). A repository joins by holding
# docs/working-rules.md once (the project-setup skill adds it).
# DRY_RUN=1 only reports; REPOS="owner/name ..." limits the run to those repositories.
set -uo pipefail
BR=shared-rules-copy
short=${MASTER_SHA:0:7}
work=$(mktemp -d)
header() { # purpose read_when
  printf -- '---\npurpose: %s\nread_when: %s\nkind: living\nverified: %s at %s\n---\n\n' "$1" "$2" "$(date -u +%Y-%m-%d)" "$short"
  printf '<!-- COPY: never edit here. Change it in the master repository claude-working-rules;\n     its robot copies it into every project. -->\n\n'
}
build() { # default-branch -> writes $work/docs/working-rules.md and $work/docs/code-review.md for that repository
  mkdir -p "$work/docs"
  { header "The owner's working rules for every project, copied word for word from the master" \
           "Always; CLAUDE.md imports it"; cat working-rules.md; } > "$work/docs/working-rules.md"
  { header "How every change is reviewed before it merges, the owner's standard for every repository, copied from the master" \
           "Before opening, reviewing, answering or merging a pull request; CLAUDE.md imports it"
    sed "s#origin/main#origin/$1#g; s#fetch origin main#fetch origin $1#g" code-review.md; } > "$work/docs/code-review.md"
}
FILES="docs/working-rules.md docs/code-review.md"
# Compare without the header, whose date changes every day.
body() { awk 'n>=2{print;next} /^---$/{n++}' "$1"; }
same_at() { # repo ref file -> 0 when the file at that ref already holds this copy
  local f; f=$(mktemp)
  gh api "repos/$1/contents/$3?ref=$2" --jq .content 2>/dev/null | base64 -d > "$f" 2>/dev/null
  [ -s "$f" ] && [ "$(body "$f")" = "$(body "$work/$3")" ]
}
all_same_at() { local x; for x in $FILES; do same_at "$1" "$2" "$x" || return 1; done; }
merge_or_queue() { # repo number: let GitHub merge when the checks pass; where it can't, merge only a copy whose checks passed
  local pull id sha
  outcome=waiting state= age=0
  pull=$(gh api "repos/$1/pulls/$2" --jq '[.node_id, .mergeable_state, .head.sha] | join(" ")')
  read -r id state sha <<<"$pull"
  gh api graphql -f query='mutation($id:ID!){enablePullRequestAutoMerge(input:{pullRequestId:$id,mergeMethod:SQUASH}){clientMutationId}}' -f id="$id" >/dev/null 2>&1 \
    && { outcome=queued; return; }
  # "clean" means every check GitHub knows of has passed ("unstable": one is running or failed). In a
  # commit's first ten minutes its checks may not have started, so that copy waits for the next round;
  # so does one whose age can't be read.
  age=$(gh api "repos/$1/commits/$sha" --jq 'now - (.commit.committer.date | fromdateiso8601) | floor' 2>/dev/null)
  [[ "$age" =~ ^[0-9]+$ ]] || age=0
  if [ "$state" = clean ] && [ "$age" -ge 600 ]; then
    gh api -X PUT "repos/$1/pulls/$2/merge" -f merge_method=squash -f sha="$sha" >/dev/null 2>&1 \
      && { outcome=merged; return; }
  fi
  echo "  note $1#$2: waiting (GitHub says '$state'; the next round looks again)"
}
next_round() { # repo number: a copy that already waits
  merge_or_queue "$1" "$2"
  # Bringing the branch up to date makes a new commit, whose checks and ten minutes start again. So where
  # the robot merges the copy itself, that happens only when GitHub refuses a branch that is behind, or
  # after an hour without passing: a check may have failed on something the project has fixed since.
  # GitHub makes no commit when the branch already holds the project's latest.
  if [ $outcome = queued ] || { [ $outcome = waiting ] && { [ "$state" = behind ] || { [ "$state" != clean ] && [ "$age" -ge 3600 ]; }; }; }; then
    gh api -X PUT "repos/$1/pulls/$2/update-branch" >/dev/null 2>&1
  fi
}
repos=${REPOS:-$(gh api --paginate /installation/repositories --jq '.repositories[] | select(.archived|not) | .full_name')}
fail=0
for r in $repos; do
  def=$(gh api "repos/$r" --jq .default_branch) || { echo "FAIL  $r (unreadable)"; fail=1; continue; }
  if ! gh api "repos/$r/contents/docs/working-rules.md?ref=$def" >/dev/null 2>&1; then echo "skip  $r (not joined: no docs/working-rules.md)"; continue; fi
  build "$def"
  pr=$(gh api "repos/$r/pulls?head=${r%%/*}:$BR&state=open" --jq '.[0].number // empty')
  if all_same_at "$r" "$def"; then
    # Already current. A copy still waiting holds an older master (the master moved on, or back),
    # so close it and delete its branch before it can merge stale rules.
    if [ -n "$pr" ]; then
      if [ "${DRY_RUN:-}" = 1 ]; then echo "would close $r#$pr (already current)"; continue; fi
      gh api -X PATCH "repos/$r/pulls/$pr" -f state=closed >/dev/null || { echo "FAIL  $r#$pr (close)"; fail=1; continue; }
      gh api -X DELETE "repos/$r/git/refs/heads/$BR" >/dev/null 2>&1
      echo "close $r#$pr (already current)"
    else echo "same  $r"; fi
    continue
  fi
  if [ -n "$pr" ] && all_same_at "$r" "$BR"; then
    # This copy is already waiting.
    echo "wait  $r#$pr"; [ "${DRY_RUN:-}" = 1 ] || next_round "$r" "$pr"; continue
  fi
  if [ "${DRY_RUN:-}" = 1 ]; then echo "would $r"; continue; fi
  # Build one commit on top of the default branch that holds both copies, then move the branch to it in
  # a single step. Never reset the branch to the default branch first: a waiting pull request with no
  # changes for that moment is closed by GitHub and stays closed (7 December 2026, Rahat #1209).
  head=$(gh api "repos/$r/git/ref/heads/$def" --jq .object.sha) &&
  tree=$(gh api "repos/$r/git/commits/$head" --jq .tree.sha) || { echo "FAIL  $r (read $def)"; fail=1; continue; }
  entries='[]'; ok=1
  for x in $FILES; do
    blob=$(jq -n --rawfile c <(base64 -w0 "$work/$x") '{content:$c, encoding:"base64"}' \
           | gh api -X POST "repos/$r/git/blobs" --input - --jq .sha) || { ok=0; break; }
    entries=$(jq -c --arg p "$x" --arg s "$blob" '. + [{path:$p, mode:"100644", type:"blob", sha:$s}]' <<<"$entries")
  done
  [ $ok = 1 ] &&
  newtree=$(jq -n --arg b "$tree" --argjson t "$entries" '{base_tree:$b, tree:$t}' \
            | gh api -X POST "repos/$r/git/trees" --input - --jq .sha) &&
  commit=$(jq -n --arg m "Copy the shared rules (master $short)" --arg t "$newtree" --arg p "$head" \
            '{message:$m, tree:$t, parents:[$p]}' | gh api -X POST "repos/$r/git/commits" --input - --jq .sha) \
    || { echo "FAIL  $r (commit)"; fail=1; continue; }
  gh api -X PATCH "repos/$r/git/refs/heads/$BR" -f sha="$commit" -F force=true >/dev/null 2>&1 \
    || gh api -X POST "repos/$r/git/refs" -f ref="refs/heads/$BR" -f sha="$commit" >/dev/null || { echo "FAIL  $r (branch)"; fail=1; continue; }
  if [ -n "$pr" ] && [ "$(gh api "repos/$r/pulls/$pr" --jq .state)" != open ]; then
    # Closed under us anyway: reopen it, or open a new one below.
    gh api -X PATCH "repos/$r/pulls/$pr" -f state=open >/dev/null 2>&1 && echo "  reopened $r#$pr" || pr=
  fi
  if [ -z "$pr" ]; then
    pr=$(gh api -X POST "repos/$r/pulls" -f head="$BR" -f base="$def" \
      -f title="Copy the shared working rules" \
      -f body="The owner's shared rules changed in the master (claude-working-rules at $short). This pull request changes only docs/working-rules.md and docs/code-review.md, runs the project's checks on GitHub's machines and merges itself when they pass, with no review (the owner's rule of 7 December 2026)." \
      --jq .number) || { echo "FAIL  $r (pull request)"; fail=1; continue; }
  fi
  echo "wrote $r#$pr"; merge_or_queue "$r" "$pr"
done
exit $fail
