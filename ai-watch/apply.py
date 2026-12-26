"""Makes the changes carry.py accepted, one commit for each finding, when the owner has switched it on.

daily.py only reports: each run leaves carry.json in the private repository, with the lines carry.py would
change. This program makes them in a checkout of the master, under the same guards again, because the files may
have moved since the day was read:

  - ai-watch/run/apply.json says "on" and holds the owner's yes (it ships "off");
  - the file is one of the shared rule files, and the old line stands there word for word, exactly once;
  - a line with a written date still carries it, the new line passes the public check, and working-rules.md
    stays under its limit of lines;
  - no other place is left contradicting the new line (agree.py), also not a line of the same words;
  - a finding whose item on the owner's open list was closed, by a no or otherwise, is never made, and a later
    finding that asks for the same change again is held;
  - a finding is made whole or not at all, and once: applied.json in the private repository remembers, and a
    commit already here that names the finding counts too, in case that note was lost;
  - the commit's own words pass the public check: what does not (a line for the owner, an address) is left out.

It commits and never pushes: the job (.github/workflows/ai-watch-apply.yml) first waits while a project has a
migration ready (migration_wait.py) and pushes only what it has scanned. Undo one change with `git revert`.

  python3 ai-watch/apply.py --master . --data <private checkout>

Tests: ai-watch/test_apply.py.
"""
import argparse
import datetime
import difflib
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ALIKE = 0.5                                     # two added lines this alike ask for the same thing
DAYS = 7                                        # a run older than this is no longer today's news
RUN = re.compile(r"\d{4}-\d{2}-\d{2}T\d{6}Z(?:-\d)?")
AUTHOR = ("-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com")


def _load(name, folder=HERE):
    if name not in sys.modules:
        found = importlib.util.spec_from_file_location(name, os.path.join(folder, name + ".py"))
        module = importlib.util.module_from_spec(found)
        sys.modules[name] = module
        found.loader.exec_module(module)
    return sys.modules[name]


carry, agree = _load("carry"), _load("agree")


def _json(path, otherwise):
    if not os.path.isfile(path):
        return otherwise
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def places(master, data):
    """The rule files the snapshot would hold, by its names: the master's, and the kept ones it has no copy of."""
    snapshot, texts = _load("snapshot"), {}
    kept = agree.read(os.path.join(data, "places-kept"))
    for source, name in snapshot.FROM_MASTER:
        texts[name] = carry._read(master, source)
    projects = os.path.join(master, "projects")
    for name in sorted(os.listdir(projects)) if os.path.isdir(projects) else []:
        texts[f"projects/{name}/CLAUDE.md"] = carry._read(projects, os.path.join(name, "CLAUDE.md"))
    held = {name: text for name, text in texts.items() if text is not None}
    return dict({name: text for name, text in kept.items() if name not in texts}, **held)


def _old(run, today):
    """A run's age counts from the day it ran, not from the day of the pages it read."""
    return datetime.date.fromisoformat(run[:10]) < datetime.date.fromisoformat(today) - datetime.timedelta(days=DAYS)


def waiting(data):
    """The changes not yet made or held: [(run, finding, its changes)], oldest run first. What was closed on the
    owner's list (the owner said no, or it was settled another way) is never made."""
    seen = {(d["run"], d["finding"]) for d in _json(os.path.join(data, "applied.json"), [])}
    items = _json(os.path.join(data, "open-list.json"), {}).get("items") or []
    still = {name for i in items if not i["closed"] for name in i["from"]}
    seen |= {tuple(name.split("/", 1)) for i in items if i["closed"] for name in i["from"] if name not in still}
    out, days = [], os.path.join(data, "days")
    for day in sorted(os.listdir(days)) if os.path.isdir(days) else []:
        watch = os.path.join(days, day, "watch")
        for run in sorted(os.listdir(watch)) if os.path.isdir(watch) else []:
            if not RUN.fullmatch(run):
                continue
            findings = {}
            for change in _json(os.path.join(watch, run, "carry.json"), {}).get("carried") or []:
                findings.setdefault(change["finding"], []).append(change)
            out += [(run, fid, changes) for fid, changes in findings.items() if (run, fid) not in seen]
    # Within a run the findings that only add lines go first: another finding of the run may replace the line
    # they follow, and both were worked out on the same old file.
    return sorted(out, key=lambda one: (one[0], any(c.get("action") != "add_after" for c in one[2])))


def _again(change, refused):
    """True when a change asks again for what was refused: the same line replaced, whatever the new words; or
    much the same line added, wherever in the file. Another addition in that place is a change of its own."""
    adds = [c.get("action") == "add_after" for c in (change, refused)]
    if change["file"] != refused["file"] or adds[0] != adds[1]:
        return False
    if not adds[0]:
        return change["old"].rstrip() == refused["old"].rstrip()
    words = [re.findall(r"\w+", c["new"].lower()) for c in (change, refused)]
    return difflib.SequenceMatcher(None, *words, autojunk=False).ratio() >= ALIKE


def settled(data):
    """The changes the owner refused or settled another way: [(change, how)]. A later finding that asks for one of
    them again is held with that reason, whatever its id. An item this program closed, or one joined into
    another, says no such thing."""
    items = _json(os.path.join(data, "open-list.json"), {}).get("items") or []
    how = {name: i["how"] for i in items if i["closed"]
           and i["how"] not in (_load("open_list").CHANGED, _load("open_list").MAC_READY) and not i["how"].startswith("the same as ")
           for name in i["from"]}
    out, days = [], os.path.join(data, "days")
    for day in sorted(os.listdir(days)) if os.path.isdir(days) else []:
        for run in {name.split("/", 1)[0] for name in how}:
            for change in _json(os.path.join(days, day, "watch", run, "carry.json"), {}).get("carried") or []:
                if f"{run}/{change['finding']}" in how:
                    out.append((change, how[f"{run}/{change['finding']}"]))
    return out


def _attempt(master, data, changes, table, line_reason, max_lines):
    """({file: new text}, why not, contradictions). Nothing is written."""
    texts = {}
    for change in changes:
        name = change["file"]
        if name not in carry._checks().MASTER_FILES or (name not in texts and carry._read(master, name) is None):
            return None, "a change names a file that is not a shared rule file", []
        texts.setdefault(name, carry._read(master, name))
    moved = {name: [] for name in texts}
    for change in changes:
        lines = texts[change["file"]].split("\n")
        at = [n for n, line in enumerate(lines, 1) if line.rstrip() == change["old"].rstrip()]
        if len(at) != 1:
            return None, f"the old line stands {len(at)} times in {change['file']}, not once", []
        change = dict(change, line=at[0])
        why = carry._guard(change, change["file"], lines, line_reason)
        if why:
            return None, why, []
        if change.get("action") == "add_after" and [x.rstrip() for x in lines[at[0]:at[0] + 1]] == [change["new"].rstrip()]:
            return None, f"the new line already stands in {change['file']}", []
        moved[change["file"]].append(change)
    after = {name: "\n".join(carry._apply(texts[name].split("\n"), moved[name])) for name in texts}
    for name, limit in max_lines.items():
        if name in after and after[name].count("\n") > limit and after[name].count("\n") > texts[name].count("\n"):
            return None, f"{name} would grow past its limit of {limit} lines", []
    before = places(master, data)
    then = dict(before, **{f"master/{name}": text for name, text in after.items()})
    replaced = [c["old"] for c in changes if c.get("action", "replace") != "add_after"]
    try:
        left = agree.introduced(before, then, replaced, table)
    except agree.Broken as error:
        return None, str(error), []
    if left:
        return None, "another place would then say something else", left
    return after, None, []


def _made(master, run, finding):
    """The commit that made this finding, when it is here already."""
    log = subprocess.run(["git", "-C", master, "log", "-1", "--format=%H", "--fixed-strings", f"--grep=(run {run}, {finding})"],
                         check=True, capture_output=True, text=True)
    return log.stdout.strip()


def _fit_words(run, changes, line_reason):
    """The commit's message, fit for this public history: without the owner's line, then also without the
    address, when they do not pass. None when it still does not pass."""
    for without in ({}, {"line_for_owner": ""}, {"line_for_owner": "", "url": ""}):
        text = _words(run, [dict(c, **without) for c in changes])
        if not line_reason or not any(line_reason(line) for line in text.split("\n")):
            return text
    return None


def _words(run, changes):
    lines = [f"AI watch: {changes[0]['line_for_owner'] or 'a rule brought up to date'}"[:200].split("\n")[0], "",
             f"From {changes[0]['url'] or 'a page the owner gave'} (run {run}, {changes[0]['finding']}).", ""]
    lines += [f"- {c['file']}: {c.get('action', 'replace')}" for c in changes]
    return "\n".join(lines + ["", "Undo this one alone with git revert."])


def run(master, data, today, table, line_reason=None, max_lines=None):
    max_lines = carry.MAX_LINES if max_lines is None else max_lines
    todo, done, closed = waiting(data), [], settled(data)
    many = {}
    for stamp, _, changes in todo:
        many[stamp] = many.get(stamp, 0) + len(changes)
    for stamp, finding, changes in todo:
        entry = {"run": stamp, "finding": finding, "day": today, "url": changes[0].get("url", ""),
                 "line": changes[0].get("line_for_owner", "")}
        there = _made(master, stamp, finding)
        if there:
            done.append(dict(entry, state="changed", commit=there, files=sorted({c["file"] for c in changes})))
            continue
        before = next((how for old, how in closed if any(_again(c, old) for c in changes)), None)
        if before is not None:
            after, why, left = None, f"the same change was settled before: {before}", []
        elif _old(stamp, today):
            after, why, left = None, "it waited more than a week, so the page has to be read again", []
        elif many[stamp] > carry.MAX_CHANGES:
            after, why, left = None, f"more changes in one run than the limit of {carry.MAX_CHANGES}, so none is made", []
        else:
            after, why, left = _attempt(master, data, changes, table, line_reason, max_lines)
        words = _fit_words(stamp, changes, line_reason)
        if after is not None and words is None:
            after, why = None, "the words of its commit do not pass the public check"
        if after is None:
            done.append(dict(entry, state="held", why=why, contradictions=left))
            continue
        carry.write(master, after)
        subprocess.run(["git", *AUTHOR, "-C", master, "commit", "--quiet", "-m", words, "--", *sorted(after)],
                       check=True, capture_output=True)
        commit = subprocess.run(["git", "-C", master, "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
        done.append(dict(entry, state="changed", commit=commit.stdout.strip(), files=sorted(after)))
    return done


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--master", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--switch", default=os.path.join(HERE, "run", "apply.json"))
    ap.add_argument("--day", default=datetime.datetime.now(datetime.timezone.utc).date().isoformat())
    args = ap.parse_args(argv)
    switch = _json(args.switch, {})
    mode = switch.get("mode")
    if mode not in ("off", "on"):
        raise SystemExit("apply: the switch says neither on nor off")
    if mode == "on" and not str(switch.get("said") or "").strip():
        raise SystemExit("apply: the switch is on without the owner's answer beside it")
    if mode == "off":
        print(f"switched off: {len(waiting(args.data))} findings with changes wait, nothing is changed")
        return 0
    public = _load("public_check", os.path.join(os.path.dirname(HERE), "scripts"))
    prints = public.load_fingerprints([])
    done = run(args.master, args.data, args.day, agree.facts(),
               lambda line: public.secret_in(line) or public.line_reason(line, prints))
    path = os.path.join(args.data, "applied.json")
    _write(path, json.dumps(_json(path, []) + done, indent=1, ensure_ascii=False) + "\n")
    changed = sum(d["state"] == "changed" for d in done)
    print(f"changed: {changed} findings; held: {len(done) - changed} findings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
