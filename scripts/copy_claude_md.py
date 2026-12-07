#!/usr/bin/env python3
"""Copies each joined project's CLAUDE.md into projects/<repository>/CLAUDE.md, through the public check.

The master shows in one place how the owner works with Claude: the shared rules, the Mac's own CLAUDE.md
(mac/, copied by the Mac helper) and every project's CLAUDE.md (projects/, copied by this script). The weekly
watch reads them side by side and suggests moving a rule that two or more projects repeat into the master
(the owner, 7 December 2026).

Copies go one way only: a project's CLAUDE.md changes in its own repository, and the copy follows. Never edit
a copy here.

A project joins by its line in projects/projects.json. For each one this script reads CLAUDE.md from the
project's default branch (with the rules robot's key, GH_TOKEN), runs scripts/public_check.py on it, and
writes:
  projects/<name>/CLAUDE.md   the copy, whole, every line as the project holds it
  projects/<name>/check.json  what the check found
The copy goes in whole (the owner, 7 December 2026, 20:38 UTC: no line is left out). Only a file with
anything shaped like a secret or a key is held back: the last copy stays, check.json names the line and
the kind of secret (never the text), and the weekly watch tells the owner. Printed output names
repositories, line numbers and reasons only, because this repository's logs are public. Needs the gh
command. DRY_RUN=1 reads and checks but writes nothing.
"""

import base64
import datetime
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import public_check  # noqa: E402

HEADER = ("<!-- Copy of {file} from {repo} at commit {commit}, copied whole on {date}.\n"
          "     Never edit it here: change the project's own file, and this copy follows within the hour.\n"
          "     scripts/public_check.py holds a copy back only when it holds something shaped like a key. -->\n\n")


def gh(path):
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError("could not read %s (gh exit %d)" % (path.split("?")[0], out.returncode))
    return json.loads(out.stdout)


def copy_one(repo, file, prints, dry):
    name = repo.split("/")[1]
    folder = os.path.join(ROOT, "projects", name)
    default = gh("repos/%s" % repo)["default_branch"]
    meta = gh("repos/%s/contents/%s?ref=%s" % (repo, file, default))
    commits = gh("repos/%s/commits?path=%s&sha=%s&per_page=1" % (repo, file, default))
    commit = commits[0]["sha"][:7] if commits else "unknown"
    text = base64.b64decode(meta["content"]).decode("utf-8", errors="strict")
    status, cleaned, findings = public_check.check_text(text, prints, whole=True)
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    report = {"repository": repo, "file": file, "source_commit": commit, "checked": today, "status": status,
              "left_out": findings}
    if status == "file-left-out":
        report["note"] = ("Not copied: the file holds something shaped like a secret or a key. The last copy "
                          "stays. Remove the key from the project's own file (and replace it), and the next copy follows.")
    print("%s %s at %s: %s%s" % (repo, file, commit, status,
                                 "".join("\n  line %d: %s" % (x["line"], x["reason"]) for x in findings)))
    if dry:
        return
    os.makedirs(folder, exist_ok=True)
    report_path = os.path.join(folder, "check.json")
    old = {}
    if os.path.exists(report_path):
        with open(report_path, encoding="utf-8") as f:
            old = json.load(f)
    # Keep the date of the last real change, so an hourly run with nothing new changes no file.
    if {k: v for k, v in old.items() if k != "checked"} == {k: v for k, v in report.items() if k != "checked"}:
        return
    if cleaned is not None:
        with open(os.path.join(folder, os.path.basename(file)), "w", encoding="utf-8") as f:
            f.write(HEADER.format(file=file, repo=repo, commit=commit, date=today) + cleaned)
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
        f.write("\n")


def main():
    with open(os.path.join(ROOT, "projects", "projects.json"), encoding="utf-8") as f:
        joined = json.load(f)["repositories"]
    prints = public_check.load_fingerprints(public_check.read_words(None))
    dry = os.environ.get("DRY_RUN") == "1"
    failed = 0
    for entry in joined:
        for file in entry.get("files", ["CLAUDE.md"]):
            try:
                copy_one(entry["repo"], file, prints, dry)
            except (RuntimeError, ValueError, KeyError, UnicodeDecodeError) as e:
                print("FAIL %s %s: %s" % (entry["repo"], file, type(e).__name__ if not isinstance(e, RuntimeError) else e))
                failed = 1
    return failed


if __name__ == "__main__":
    sys.exit(main())
