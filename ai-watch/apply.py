"""Makes the changes carry.py accepted, one commit for each finding, when the owner has switched it on.

daily.py only reports: each run leaves carry.json in the private repository, with the lines carry.py would
change. This program makes them in a checkout of the master, under the same guards again, because the files may
have moved since the day was read:

  - ai-watch/run/apply.json says "on" (it ships "off"; only the owner's yes changes it);
  - the file is one of the shared rule files, and the old line stands there word for word, exactly once;
  - a line with a written date still carries it, the new line passes the public check, and working-rules.md
    stays under its limit of lines;
  - no other place is left contradicting the new line (agree.py), also not a line of the same words;
  - a finding is made whole or not at all, and once: applied.json in the private repository remembers.

It commits and never pushes: the job (.github/workflows/ai-watch-apply.yml) first waits while a project has a
migration ready (migration_wait.py) and pushes only what it has scanned. Undo one change with `git revert`.

  python3 ai-watch/apply.py --master . --data <private checkout>

Tests: ai-watch/test_apply.py.
"""
import argparse
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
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


def places(master):
    """The rule files the master holds, by the names the snapshot gives them."""
    snapshot, texts = _load("snapshot"), {}
    for source, name in snapshot.FROM_MASTER:
        texts[name] = carry._read(master, source)
    projects = os.path.join(master, "projects")
    for name in sorted(os.listdir(projects)) if os.path.isdir(projects) else []:
        texts[f"projects/{name}/CLAUDE.md"] = carry._read(projects, os.path.join(name, "CLAUDE.md"))
    return {name: text for name, text in texts.items() if text is not None}


def waiting(data, today):
    """The changes not yet made or held: [(run, finding, its changes)], oldest run first."""
    seen = {(d["run"], d["finding"]) for d in _json(os.path.join(data, "applied.json"), [])}
    first = (datetime.date.fromisoformat(today) - datetime.timedelta(days=DAYS)).isoformat()
    out, days = [], os.path.join(data, "days")
    for day in sorted(os.listdir(days)) if os.path.isdir(days) else []:
        watch = os.path.join(days, day, "watch")
        for run in sorted(os.listdir(watch)) if day >= first and os.path.isdir(watch) else []:
            if not RUN.fullmatch(run):
                continue
            findings = {}
            for change in _json(os.path.join(watch, run, "carry.json"), {}).get("carried") or []:
                findings.setdefault(change["finding"], []).append(change)
            out += [(run, fid, changes) for fid, changes in findings.items() if (run, fid) not in seen]
    return out


def _attempt(master, changes, table, line_reason, max_lines):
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
        moved[change["file"]].append(change)
    after = {name: "\n".join(carry._apply(texts[name].split("\n"), moved[name])) for name in texts}
    for name, limit in max_lines.items():
        if name in after and after[name].count("\n") > limit and after[name].count("\n") > texts[name].count("\n"):
            return None, f"{name} would grow past its limit of {limit} lines", []
    before = places(master)
    then = dict(before, **{f"master/{name}": text for name, text in after.items()})
    replaced = [c["old"] for c in changes if c.get("action", "replace") != "add_after"]
    left = agree.introduced(before, then, replaced, table)
    if left:
        return None, "another place would then say something else", left
    return after, None, []


def _words(run, changes):
    lines = [f"AI watch: {changes[0]['line_for_owner'] or 'a rule brought up to date'}"[:200].split("\n")[0], "",
             f"From {changes[0]['url']} (run {run}, {changes[0]['finding']}).", ""]
    lines += [f"- {c['file']}: {c.get('action', 'replace')}" for c in changes]
    return "\n".join(lines + ["", "Undo this one alone with git revert."])


def run(master, data, today, table, line_reason=None, max_lines=None):
    max_lines = carry.MAX_LINES if max_lines is None else max_lines
    todo, done = waiting(data, today), []
    too_many = sum(len(changes) for _, _, changes in todo) > carry.MAX_CHANGES
    for stamp, finding, changes in todo:
        entry = {"run": stamp, "finding": finding, "day": today, "url": changes[0].get("url", ""),
                 "line": changes[0].get("line_for_owner", "")}
        if too_many:
            after, why, left = None, f"more changes than the limit of {carry.MAX_CHANGES}, so none is made", []
        else:
            after, why, left = _attempt(master, changes, table, line_reason, max_lines)
        if after is None:
            done.append(dict(entry, state="held", why=why, contradictions=left))
            continue
        # A finding whose owner's line itself is not fit for this public history gets plain words instead.
        if line_reason and any(line_reason(line) for line in _words(stamp, changes).split("\n")):
            changes = [dict(c, line_for_owner="") for c in changes]
        carry.write(master, after)
        subprocess.run(["git", *AUTHOR, "-C", master, "commit", "--quiet", "-m", _words(stamp, changes), "--", *sorted(after)],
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
    mode = _json(args.switch, {}).get("mode")
    if mode not in ("off", "on"):
        raise SystemExit("apply: the switch says neither on nor off")
    if mode == "off":
        print(f"switched off: {len(waiting(args.data, args.day))} findings with changes wait, nothing is changed")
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
