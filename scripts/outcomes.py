#!/usr/bin/env python3
"""The weekly outcome count (the owner, 9 December 2026): judge the way of working by what happened.

For each joined project (a repository holding docs/working-rules.md) it counts, over the seven days
before the run's day (UTC): pull requests merged, review rounds per pull request, the share clean at
their first review, hours from open to merge, reverts, and fixes of bugs that slipped through a review
("Escaped from #N" in a fix's description). Robot and Dependabot pull requests are left out.
It writes outcomes/<day>.md and one row per project in outcomes/weekly.tsv. This repository is public,
so it saves only numbers and pull request numbers, never a title or a comment's words.
Needs GH_TOKEN that can read the projects' pull requests. REPOS="owner/name ..." limits the projects;
END=YYYY-MM-DD sets the run's day; DRY_RUN=1 prints instead of writing.
"""
import datetime as dt
import json
import os
import re
import statistics
import subprocess
import sys

REVIEW = re.compile(r"^\s*Claude review of [0-9a-f]{7,40}\b")
ESCAPED = re.compile(r"Escaped from #(\d+)", re.I)


def api(path):
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    if out.returncode:
        raise RuntimeError(f"gh api {path.split('?')[0]} failed")
    return json.loads(out.stdout or "null")


def pages(path, key=None):
    sep = "&" if "?" in path else "?"
    n = 1
    while True:
        got = api(f"{path}{sep}per_page=100&page={n}")
        items = got[key] if key else got
        yield from items
        if len(items) < 100:
            return
        n += 1


def when(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def projects():
    if os.environ.get("REPOS"):
        return os.environ["REPOS"].split()
    found = []
    for r in pages("/installation/repositories", "repositories"):
        if r["archived"]:
            continue
        try:
            api(f"repos/{r['full_name']}/contents/docs/working-rules.md?ref={r['default_branch']}")
            found.append(r["full_name"])
        except RuntimeError:
            pass
    return sorted(found)


def count(repo, start, end):
    q = f"repo:{repo} is:pr is:merged merged:{start:%Y-%m-%d}..{end - dt.timedelta(days=1):%Y-%m-%d}"
    prs = [p for p in pages(f"search/issues?q={q.replace(' ', '+')}", "items")
           if p["user"]["type"] != "Bot"]
    rounds, first_clean, reviewed, carried, hours, reverts, escaped = [], 0, 0, 0, [], [], []
    for p in prs:
        n = p["number"]
        merged = when(p["pull_request"]["merged_at"])
        hours.append((merged - when(p["created_at"])).total_seconds() / 3600)
        if p["title"].lower().startswith("revert"):
            reverts.append(n)
        for m in ESCAPED.finditer(p.get("body") or ""):
            escaped.append((n, int(m.group(1))))
        summaries = [c["body"] for c in pages(f"repos/{repo}/issues/{n}/comments")
                     if REVIEW.match(c["body"] or "")]
        own = [s for s in summaries if not re.search(r"^\s*Carried over", s, re.M)]
        carried += len(summaries) - len(own)
        if own:
            reviewed += 1
            rounds.append(len(own))
            if "No findings" in own[0]:
                first_clean += 1
    return {
        "repo": repo, "merged": len(prs), "reviewed": reviewed,
        "rounds_mean": round(statistics.mean(rounds), 1) if rounds else 0,
        "rounds_max": max(rounds) if rounds else 0,
        "first_clean": first_clean, "carried_over": carried,
        "hours_median": round(statistics.median(hours), 1) if hours else 0,
        "reverts": reverts, "escaped": escaped,
    }


def main():
    end = dt.datetime.fromisoformat(os.environ.get("END") or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"))
    end = end.replace(tzinfo=dt.timezone.utc)
    start = end - dt.timedelta(days=7)
    last = end - dt.timedelta(days=1)
    if os.environ.get("DRY_RUN") != "1" and os.path.exists(f"outcomes/{last:%Y-%m-%d}.md"):
        print(f"Already counted: outcomes/{last:%Y-%m-%d}.md")  # the Saturday task and the cron both start it
        return
    rows = [count(r, start, end) for r in projects()]
    lines = [f"# Outcomes, {start:%d %b} to {last:%d %b %Y}", "",
             "Counted by `scripts/outcomes.py` (`working-rules.md`, \"Outcomes are counted every week\"). "
             "Robot and Dependabot pull requests are left out.", ""]
    for r in rows:
        share = f"{round(100 * r['first_clean'] / r['reviewed'])}%" if r["reviewed"] else "none reviewed"
        lines += [f"## {r['repo']}", "",
                  f"- Pull requests merged: {r['merged']} ({r['reviewed']} with a review summary)",
                  f"- Review rounds per pull request: {r['rounds_mean']} on average, {r['rounds_max']} at most",
                  f"- Clean at the first review: {r['first_clean']} ({share})",
                  f"- Reviews carried over because only the default branch moved: {r['carried_over']}",
                  f"- Hours from open to merge: {r['hours_median']} (median)",
                  f"- Reverts: {len(r['reverts'])}" + (f" ({', '.join('#%d' % n for n in r['reverts'])})" if r["reverts"] else ""),
                  f"- Bugs that slipped through a review: {len(r['escaped'])}"
                  + (f" ({', '.join('#%d fixed what #%d let through' % e for e in r['escaped'])})" if r["escaped"] else ""),
                  ""]
    text = "\n".join(lines)
    tsv = "".join(
        f"{last:%Y-%m-%d}\t{r['repo']}\t{r['merged']}\t{r['reviewed']}\t{r['rounds_mean']}\t{r['first_clean']}\t"
        f"{r['carried_over']}\t{r['hours_median']}\t{len(r['reverts'])}\t{len(r['escaped'])}\n" for r in rows)
    if os.environ.get("DRY_RUN") == "1":
        print(text)
        print(tsv, end="")
        return
    os.makedirs("outcomes", exist_ok=True)
    with open(f"outcomes/{last:%Y-%m-%d}.md", "w") as f:
        f.write(text)
    path = "outcomes/weekly.tsv"
    head = "" if os.path.exists(path) else (
        "week_ending\trepo\tmerged\treviewed\trounds_mean\tfirst_clean\tcarried_over\thours_median\treverts\tescaped\n")
    with open(path, "a") as f:
        f.write(head + tsv)
    print(text)


if __name__ == "__main__":
    sys.exit(main())
