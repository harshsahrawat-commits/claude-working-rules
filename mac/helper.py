"""What the Mac helper does after mac/copy.sh has brought the local copy of the master up to date.

It makes the Mac's ~/.claude/CLAUDE.md one line that loads local.md. The first time, that file still holds the
rules of 8 December 2026: it is replaced only when it is exactly the text already carried into local.md, and a
copy stays beside it. A file with any other text is somebody's own words: it is left alone and reported.

Then it writes a few facts about this Mac's Claude tools to the private repository ai-watch, where the watch
reads them: the versions, the model and effort settings, and whether the rule file is its one line. From
settings.json it reads only the settings whose names say model or effort, never the rest.

Tests: mac/test_helper.py.
"""
import base64
import datetime
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys

ONE_LINE = "@~/.claude-master-copy/local.md\n"
CARRIED = "a7e54a78a79efd4b1f6c30d6a37146fcb113aee8675cace435e78b132578e585"   # the text local.md was made from
FACTS = "repos/harshsahrawat-commits/ai-watch/contents/places-kept/facts/mac-today.json"
SETTING = re.compile(r"model|effort", re.I)
PLAIN = re.compile(r"[\w.\-\[\]]{1,60}")


def one_line(home):
    """Make ~/.claude/CLAUDE.md the one line. Returns what was found: one line, switched, own text or put back."""
    path = os.path.join(home, ".claude", "CLAUDE.md")
    rules = os.path.join(home, ".claude-master-copy", "local.md")     # the file the line names, wherever this runs
    if not os.path.isfile(rules) or not os.path.getsize(rules):       # missing or empty, it would load no rules
        return "no local.md"
    text = None
    if os.path.exists(path):
        with open(path, "rb") as f:
            text = f.read()
        if text.strip() == ONE_LINE.strip().encode():
            return "one line"
        if text.strip() and hashlib.sha256(text).hexdigest() != CARRIED:
            return "own text"
        kept = path + ".before-local-md"
        if text.strip() and os.path.exists(kept):
            return "put back"                    # switched once, and the owner copied the old file back: it stays
        if text.strip():
            shutil.copyfile(path, kept)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:   # written in place, so a link to the file stays a link
        f.write(ONE_LINE)
    return "switched"


def settings(home):
    """The settings whose names say model or effort, with their values. Nothing else of the file is read out."""
    try:
        with open(os.path.join(home, ".claude", "settings.json"), encoding="utf-8") as f:
            whole = json.load(f)
    except (OSError, ValueError):
        return {}
    found = {}

    def take(name, value):
        if isinstance(value, dict):
            for key, inner in value.items():
                if PLAIN.fullmatch(key):
                    take(f"{name}.{key}", inner)
        elif isinstance(value, (bool, int)) or isinstance(value, str) and PLAIN.fullmatch(value):
            found[name] = value

    if isinstance(whole, dict):
        for key, value in whole.items():
            if SETTING.search(key) and PLAIN.fullmatch(key):
                take(key, value)
    return found


def _run(*command):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _version(text):
    found = re.search(r"\d+(?:\.\d+)+", text or "")
    return found.group(0) if found else ""


def claude_code(home):
    for command in (os.path.join(home, ".local", "bin", "claude"),      # the installer's own place comes first:
                    os.path.join(home, ".claude", "local", "claude"), "claude"):   # an old copy may still be about
        version = _version(_run(command, "--version"))
        if version:
            return version
    return ""


def desktop(places=("/Applications/Claude.app", "~/Applications/Claude.app")):
    for place in places:
        try:
            with open(os.path.join(os.path.expanduser(place), "Contents", "Info.plist"), "rb") as f:
                return _version(plistlib.load(f).get("CFBundleShortVersionString", ""))
        except (OSError, ValueError, plistlib.InvalidFileException):
            continue
    return ""


def facts(home, master, rule_file, today, updated=True):
    return {"checked": today, "rules_updated": updated, "claude_code": claude_code(home), "claude_desktop": desktop(),
            "settings": settings(home), "rule_file": rule_file,
            "rules_from_commit": (_run("git", "-C", master, "rev-parse", "HEAD") or "").strip()}


def send(new):
    """Write the facts to the private repository, once a day or when one changed. Returns what happened."""
    old, sha = {}, None
    got = _run("gh", "api", FACTS)
    if got:
        there = json.loads(got)
        sha = there["sha"]
        try:
            old = json.loads(base64.b64decode(there["content"]))
        except ValueError:
            old = {}
    if old == new:
        return "the facts are up to date"
    text = base64.b64encode((json.dumps(new, indent=1) + "\n").encode()).decode()
    command = ["gh", "api", "-X", "PUT", FACTS, "-f", "message=The Mac's facts of " + new["checked"],
               "-f", "content=" + text]
    if sha:
        command += ["-f", "sha=" + sha]
    return "the facts are sent" if _run(*command) is not None else "the facts could not be sent"


def main(argv=None):
    updated = (sys.argv[1:] if argv is None else argv) == ["--updated", "yes"]   # said by mac/copy.sh
    home = os.path.expanduser("~")
    master = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rule_file = one_line(home)
    now = datetime.datetime.now()
    sent = send(facts(home, master, "one line" if rule_file == "switched" else rule_file, now.date().isoformat(), updated))
    print(f"{now:%Y-%m-%d %H:%M} rule file: {rule_file}; {'' if updated else 'the master could not be updated; '}{sent}.")
    return 1 if not updated or "could not" in sent or rule_file in ("own text", "no local.md") else 0


if __name__ == "__main__":
    sys.exit(main())
