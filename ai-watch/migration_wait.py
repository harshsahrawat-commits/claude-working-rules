"""Says whether the watch must wait before it changes a shared rule, because a project has a database change ready.

The robot copies every change of the shared rules into each project and merges it there. If a project's main
moved while its database change (a migration) was ready or being pushed to production, that change's checks
would have to run again. So a change of the watch waits (the plan the owner approved on 21 December 2026):

  - while an open pull request into the project's default branch adds or touches a file under
    supabase/migrations/ and is not a draft (a thread that sets its migration aside makes it a draft);
  - while a draft's migration has begun its push to production, as the project's own job says in a comment;
  - while the project cannot be read: not knowing is a reason to wait.

The projects are those the robot copies into (scripts/sync.sh): every repository its GitHub App reaches that
holds docs/working-rules.md, and those projects/projects.json names.

A pull request from someone else's copy of the repository never counts, so a stranger cannot hold the watch.

  GH_TOKEN=... python3 ai-watch/migration_wait.py [--repos owner/name ...]

With no --repos it asks GitHub which projects those are. Exit code 0: clear. 3: wait. The log is public, so it prints
counts and reasons, never a repository's or a migration's name. Tests: ai-watch/test_migration_wait.py.
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = "supabase/migrations/"
JOB = "github-actions[bot]"
# The words the project's "Promote migration" job begins its comment with once production was touched
# (pushStarted in its scripts/promote-migration-lib.mjs).
PUSH_BEGAN = ("Promote migration: `", "Promote migration pushed", "Promote migration failed during")


class NotThere(RuntimeError):
    pass


def github(path):
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    if out.returncode != 0:
        raise (NotThere if "HTTP 404" in out.stderr else RuntimeError)("GitHub did not answer")
    return json.loads(out.stdout)


def _all(get, path):
    """Every item of a list GitHub gives a hundred at a time."""
    items, page = [], 1
    while True:
        got = get(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        if not isinstance(got, list):
            raise RuntimeError("GitHub's answer is not a list")
        items += got
        if len(got) < 100:
            return items
        page += 1


def waits(repo, get=github):
    """The reasons to wait for this repository, empty when it is clear."""
    default = get(f"repos/{repo}")["default_branch"]
    reasons = []
    for pull in _all(get, f"repos/{repo}/pulls?state=open"):
        if pull["base"]["ref"] != default or ((pull["head"].get("repo") or {}).get("full_name") != repo):
            continue
        number = pull["number"]
        files = _all(get, f"repos/{repo}/pulls/{number}/files")
        if not any((name or "").startswith(FOLDER) for f in files for name in (f["filename"], f.get("previous_filename"))):
            continue
        if not pull.get("draft"):
            reasons.append("a migration is open and not a draft")
        elif any((c.get("user") or {}).get("login") == JOB and (c.get("body") or "").startswith(PUSH_BEGAN)
                 for c in _all(get, f"repos/{repo}/issues/{number}/comments")):
            reasons.append("a migration's push began and its pull request has not merged")
    return reasons


def joined(get=github):
    """Every project a changed rule reaches."""
    with open(os.path.join(ROOT, "projects", "projects.json"), encoding="utf-8") as f:
        repos = {p["repo"] for p in json.load(f)["repositories"]}
    reached = _all(lambda path: get(path)["repositories"], "installation/repositories")
    for repo in (r["full_name"] for r in reached if not r.get("archived")):
        try:
            get(f"repos/{repo}/contents/docs/working-rules.md")
            repos.add(repo)
        except NotThere:
            pass
    return sorted(repos)


def main(argv=None, get=github):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repos", nargs="+")
    repos, reasons = ap.parse_args(argv).repos, []
    unread = (RuntimeError, KeyError, TypeError, AttributeError, ValueError, OSError)
    if not repos:
        try:
            repos = joined(get)
        except unread:
            print("wait: the list of projects could not be read")
            return 3
    for repo in repos:
        try:
            reasons += waits(repo, get)
        except unread:
            reasons.append("a project could not be read")
    if reasons:
        print(f"wait: {len(reasons)} reasons in {len(repos)} projects: " + "; ".join(sorted(set(reasons))))
        return 3
    print(f"clear: no migration is ready in {len(repos)} projects")
    return 0


if __name__ == "__main__":
    sys.exit(main())
