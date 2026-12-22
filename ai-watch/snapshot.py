"""Builds the day's `places/` folder: the snapshot of the owner's rule files that the judge and the second reader read.

The judge quotes a line of a file under `places/` and checks.py opens that line again, so the snapshot must be
whole and must say which places are files of it. No model is involved. The snapshot is built from:

  - this repository (the master) at the commit the daily job runs on: its shared rule files, its own CLAUDE.md,
    the copies of each project's CLAUDE.md it keeps under `projects/`, and the Mac's rule file under `mac/`;
  - the folder `places-kept/` of the private repository `ai-watch`: the facts no rule file shows (the
    inventory, the Mac's tools, what a search of each repository found) and the rule files of repositories the
    master keeps no copy of. A file that comes from the master is never taken from there.

`facts/whole-files.json` is written from the fixed table WHOLE below, never from the files that happen to be
present: a place missing from the snapshot must stop the day, not quietly become a place "a thread changes".
The build stops (exit code 2) when a file the table names is missing or empty, or when the inventory has no
heading for a place the table names.

    python3 ai-watch/snapshot.py --master . --kept <ai-watch>/places-kept --out <folder>/places [--day 2026-12-22]

Tests: ai-watch/test_snapshot.py.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

# The inventory's places that are files of the snapshot, each with its files. Changing this table is a change
# to what the watch may quote, so it is made here, in a reviewed commit, and nowhere else.
WHOLE = {
    "A1": ["places/master/working-rules.md"],
    "A2": ["places/master/code-review.md"],
    "A3": ["places/master/project-setup.md"],
    "A4": ["places/master/template-CLAUDE.md"],
    "A5": ["places/master/project-instructions-starter.md"],
    "B1": ["places/projects/rahat-app/CLAUDE.md"],
    "B2": ["places/master/working-rules.md", "places/master/code-review.md"],
    "F1": ["places/master/local.md"],
    "I1": ["places/master/working-rules.md", "places/master/project-instructions-starter.md"],
}
# Files taken from the master: path in the master, then path in the snapshot.
FROM_MASTER = [
    ("working-rules.md", "master/working-rules.md"),
    ("code-review.md", "master/code-review.md"),
    ("project-setup.md", "master/project-setup.md"),
    ("project-instructions-starter.md", "master/project-instructions-starter.md"),
    ("template-CLAUDE.md", "master/template-CLAUDE.md"),
    ("CLAUDE.md", "master/CLAUDE.md"),
    ("local.md", "master/local.md"),
]
INVENTORY = "facts/inventory.md"
HEADING = re.compile(r"^### ([A-Z][0-9]+)\. ", re.M)


class Broken(Exception):
    pass


def _copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)


def _commit(master):
    try:
        return subprocess.run(["git", "-C", master, "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def build(master, kept, out, day):
    """Write the snapshot into `out` (which must not exist yet). Returns the list of files written."""
    if os.path.exists(out):
        raise Broken(f"{out} exists already")
    taken = set()
    # Every path the master is the source of is reserved, whether or not the master holds it today: a rule
    # file gone from the master must stop the day, never be filled in from an old kept copy.
    reserved = {dst for _, dst in FROM_MASTER}
    for src, dst in FROM_MASTER:
        path = os.path.join(master, src)
        if os.path.isfile(path):
            _copy(path, os.path.join(out, dst))
            taken.add(dst)
    projects = os.path.join(master, "projects")
    if os.path.isdir(projects):
        for name in sorted(os.listdir(projects)):
            path = os.path.join(projects, name, "CLAUDE.md")
            if os.path.isfile(path):
                dst = f"projects/{name}/CLAUDE.md"
                _copy(path, os.path.join(out, dst))
                taken.add(dst)
        reserved |= {f"projects/{name}/CLAUDE.md" for name in os.listdir(projects)}
    if not os.path.isdir(kept):
        raise Broken(f"the kept folder {kept} is missing")
    for root, dirs, files in os.walk(kept):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            rel = os.path.relpath(os.path.join(root, name), kept).replace(os.sep, "/")
            if rel in taken or rel in reserved or rel == "README.md" or rel == "facts/whole-files.json":
                continue
            _copy(os.path.join(root, name), os.path.join(out, rel))
            taken.add(rel)
    _prove(out)
    _write(os.path.join(out, "facts/whole-files.json"), json.dumps(WHOLE, indent=1) + "\n")
    _write(os.path.join(out, "README.md"), _readme(day, _commit(master)))
    return sorted(taken | {"facts/whole-files.json", "README.md"})


def _prove(out):
    missing = sorted({f for files in WHOLE.values() for f in files
                      if not os.path.isfile(os.path.join(out, f[len("places/"):]))
                      or os.path.getsize(os.path.join(out, f[len("places/"):])) == 0})
    if missing:
        raise Broken("files the table names are missing or empty: " + ", ".join(missing))
    inv = os.path.join(out, INVENTORY)
    if not os.path.isfile(inv):
        raise Broken("the inventory is missing")
    with open(inv, encoding="utf-8") as f:
        ids = set(HEADING.findall(f.read()))
    unknown = sorted(set(WHOLE) - ids)
    if unknown:
        raise Broken("the inventory has no heading for: " + ", ".join(unknown))


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _readme(day, commit):
    return f"""# Places

A snapshot of the places the owner's way of working lives in, taken on {day}.

- `master/`: the master repository `claude-working-rules` at commit {commit}. `working-rules.md` and
  `code-review.md` are the shared rules for every project, `local.md` the rules for the owner's Mac alone, and
  `CLAUDE.md` is the master's own.
- `projects/<repository>/`: each repository's own rule files. In rahat-app, `docs/working-rules.md` and
  `docs/code-review.md` are word-for-word copies of the two files in `master/`, so they are not repeated here.
- `facts/`: what no rule file shows. `inventory.md` lists every place by id, `mac.md` and `mac-today.json` the
  tools on the Mac, `repositories.md` what a search of each repository found.

Quote a line of a file here by its whole path, its line number and its words. The whole path begins with
`places/`: the first file above is `places/master/working-rules.md`, not `master/working-rules.md`.

A place of the inventory that `facts/whole-files.json` lists is a file here: a change there quotes a line of
that file. Every other place has parts that are not files here, and a thread changes those from the watch's list.
"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--master", required=True)
    ap.add_argument("--kept", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--day", default=datetime.datetime.now(datetime.timezone.utc).date().isoformat())
    args = ap.parse_args(argv)
    try:
        files = build(args.master, args.kept, args.out, args.day)
    except Broken as error:
        print(f"snapshot: stopped: {error}")
        return 2
    print(f"snapshot: {len(files)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
