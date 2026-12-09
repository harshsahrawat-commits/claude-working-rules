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
FIXES = re.compile(r"\bfix(?:es|ed)?\s+#(\d+)", re.I)
# Reviewers report planted faults in prose, so this counts reviews, not faults: reviews that mention planting a
# fault, and of those the ones that say a planted fault passed or was missed by the tests.
PLANT = re.compile(r"\b(?:re)?plant(?:s|ed|ing)?\b", re.I)
PLANT_MISSED = re.compile(r"\b(?:re)?plant\w*\b[^.\n]{0,160}\b(?:passed|passes|green|missed|uncaught|not caught|no test caught|slipped)\b"
                          r"|\b(?:passed|green|missed|uncaught)\b[^.\n]{0,80}\b(?:re)?plant\w*\b", re.I)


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


def fetch(repo, path):
    """A file of the project's default branch as text, or None when it is not there."""
    try:
        got = api(f"repos/{repo}/contents/{path}")
        import base64
        return base64.b64decode(got["content"]).decode("utf-8", "replace")
    except (RuntimeError, KeyError, TypeError):
        return None


COVER = r"cover(s|ed|ing)?"


def cover_lines(repo):
    """Lines in code files (.ts/.tsx, not migrations or docs) that still say cover, from a shallow clone of the
    default branch: the owner's word is substitution. The token is passed as a header and never printed."""
    import base64, tempfile
    token = os.environ.get("GH_TOKEN")
    if not token:
        return None
    auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    with tempfile.TemporaryDirectory() as d:
        git = ["git", "-c", f"http.extraheader=AUTHORIZATION: basic {auth}"]
        got = subprocess.run(git + ["clone", "-q", "--depth", "1", f"https://github.com/{repo}.git", d],
                             capture_output=True, text=True)
        if got.returncode:
            return None
        out = subprocess.run(
            ["git", "-C", d, "grep", "-I", "-i", "-w", "-E", COVER, "--", "*.ts", "*.tsx",
             ":(exclude)supabase/migrations", ":(exclude)docs", ":(exclude)node_modules"],
            capture_output=True, text=True)
        return len(out.stdout.splitlines())  # grep exits 1 with no match: zero lines


def standing(repo):
    """Old wording left (Rahat's screen-words baseline) and the size of the rulebook (CLAUDE.md)."""
    out = {"old_words": None, "rule_words": None, "never": None, "cover": None}
    base = fetch(repo, "lib/screen-words-baseline.json")
    if base:
        try:
            d = json.loads(base)
            out["old_words"] = sum(len(v) for group in d.values() for v in group.values())
        except (ValueError, AttributeError, TypeError):
            pass
    if base:  # a project with the screen-words check also keeps the owner's word "substitution"
        out["cover"] = cover_lines(repo)
    rules = fetch(repo, "CLAUDE.md")
    if rules:
        out["rule_words"] = len(rules.split())
        out["never"] = len(re.findall(r"\bnever\b", rules, re.I))
    return out


def count(repo, start, end):
    q = f"repo:{repo} is:pr is:merged merged:{start:%Y-%m-%d}..{end - dt.timedelta(days=1):%Y-%m-%d}"
    prs = [p for p in pages(f"search/issues?q={q.replace(' ', '+')}", "items")
           if p["user"]["type"] != "Bot"]
    rounds, first_clean, reviewed, carried, hours, reverts, escaped = [], 0, 0, 0, [], [], []
    missed = planted = 0
    merged_at = {p["number"]: when(p["pull_request"]["merged_at"]) for p in prs}
    for p in prs:
        n = p["number"]
        merged = when(p["pull_request"]["merged_at"])
        hours.append((merged - when(p["created_at"])).total_seconds() / 3600)
        if p["title"].lower().startswith("revert"):
            reverts.append(n)
        for m in ESCAPED.finditer(p.get("body") or ""):
            escaped.append((n, int(m.group(1))))
        for m in FIXES.finditer(p.get("body") or ""):
            ref = int(m.group(1))
            if ref != n and ref not in [e[1] for e in escaped if e[0] == n]:
                try:
                    q2 = api(f"repos/{repo}/pulls/{ref}")
                except RuntimeError:
                    continue  # an issue, not a pull request
                if q2.get("merged_at") and 0 < (merged - when(q2["merged_at"])).days < 7:
                    escaped.append((n, ref))
        summaries = [c["body"] for c in pages(f"repos/{repo}/issues/{n}/comments")
                     if REVIEW.match(c["body"] or "")]
        for sm in summaries:
            if PLANT.search(sm):
                planted += 1
                if PLANT_MISSED.search(sm):
                    missed += 1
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
        "reverts": reverts, "escaped": escaped, "missed": missed, "planted": planted,
        **standing(repo),
    }


def previous(path, last, repo):
    """The row of the week before in outcomes/measures.tsv, as a dict, or None."""
    if not os.path.exists(path):
        return None
    rows = [l.rstrip("\n").split("\t") for l in open(path)][1:]
    rows = [r for r in rows if r[1] == repo and r[0] < f"{last:%Y-%m-%d}"]
    if not rows:
        return None
    r = rows[-1]
    return dict(zip(["week", "repo", "missed", "planted", "escaped", "old_words", "rule_words", "never", "cover"], r))


def vs(now, before):
    if now is None:
        return "not counted"
    if before in (None, "", "-"):
        return str(now)
    d = now - int(before)
    return f"{now} ({'+' if d > 0 else ''}{d} on last week)"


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
        prev = previous("outcomes/measures.tsv", last, r["repo"])
        share = f"{round(100 * r['first_clean'] / r['reviewed'])}%" if r["reviewed"] else "none reviewed"
        lines += [f"## {r['repo']}", "",
                  f"- Pull requests merged: {r['merged']} ({r['reviewed']} with a review summary)",
                  f"- Review rounds per pull request: {r['rounds_mean']} on average, {r['rounds_max']} at most",
                  f"- Clean at the first review: {r['first_clean']} ({share})",
                  f"- Reviews carried over because only the default branch moved: {r['carried_over']}",
                  f"- Hours from open to merge: {r['hours_median']} (median)",
                  f"- Reverts: {len(r['reverts'])}" + (f" ({', '.join('#%d' % n for n in r['reverts'])})" if r["reverts"] else ""),
                  f"- Fixes needed after a merge: {vs(len(r['escaped']), (prev or {}).get('escaped'))}"
                  + (f" ({', '.join('#%d fixed what #%d let through' % e for e in r['escaped'])})" if r["escaped"] else ""),
                  "- Reviews that planted faults: " + (f"{r['planted']}, of which {r['missed']} found a fault the tests missed"
                  + (f" (last week {prev['planted']} and {prev['missed']})" if prev and prev.get("planted") not in (None, "", "-") else "")
                  if r["planted"] else "none reported") + " (counted from the reviewers' prose, so approximate)",
                  f"- Old wording left (screen-words baseline entries): {vs(r['old_words'], (prev or {}).get('old_words'))}",
                  f"- Code lines still saying cover (.ts/.tsx, not migrations or docs): {vs(r['cover'], (prev or {}).get('cover'))}",
                  f"- Rulebook size (CLAUDE.md words): {vs(r['rule_words'], (prev or {}).get('rule_words'))}; "
                  f"lines saying never: {vs(r['never'], (prev or {}).get('never'))}",
                  ""]
    text = "\n".join(lines)
    tsv = "".join(
        f"{last:%Y-%m-%d}\t{r['repo']}\t{r['merged']}\t{r['reviewed']}\t{r['rounds_mean']}\t{r['first_clean']}\t"
        f"{r['carried_over']}\t{r['hours_median']}\t{len(r['reverts'])}\t{len(r['escaped'])}\n" for r in rows)
    def dash(v):
        return "-" if v is None else v
    mtsv = "".join(
        f"{last:%Y-%m-%d}\t{r['repo']}\t{r['missed']}\t{r['planted']}\t{len(r['escaped'])}\t{dash(r['old_words'])}\t"
        f"{dash(r['rule_words'])}\t{dash(r['never'])}\t{dash(r['cover'])}\n" for r in rows)
    if os.environ.get("DRY_RUN") == "1":
        print(text)
        print(tsv, end="")
        print(mtsv, end="")
        return
    os.makedirs("outcomes", exist_ok=True)
    with open(f"outcomes/{last:%Y-%m-%d}.md", "w") as f:
        f.write(text)
    path = "outcomes/weekly.tsv"
    head = "" if os.path.exists(path) else (
        "week_ending\trepo\tmerged\treviewed\trounds_mean\tfirst_clean\tcarried_over\thours_median\treverts\tescaped\n")
    with open(path, "a") as f:
        f.write(head + tsv)
    mpath = "outcomes/measures.tsv"
    mhead = "" if os.path.exists(mpath) else "week_ending\trepo\tmissed\tplanted\tescaped\told_words\trule_words\tnever\tcover\n"
    with open(mpath, "a") as f:
        f.write(mhead + mtsv)
    print(text)


if __name__ == "__main__":
    sys.exit(main())
