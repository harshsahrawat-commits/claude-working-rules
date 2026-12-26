"""What the Mac helper does after mac/copy.sh has brought the local copy of the master up to date.

It makes the Mac's ~/.claude/CLAUDE.md one line that loads local.md. The first time, that file still holds the
rules of 8 December 2026: it is replaced only when it is exactly the text already carried into local.md, and a
copy stays beside it. A file with any other text is somebody's own words: it is left alone, and the log says so.
It sends nothing off the Mac.

Tests: mac/test_helper.py.
"""
import datetime
import hashlib
import os
import shutil
import sys

ONE_LINE = "@~/.claude-master-copy/local.md\n"
CARRIED = "a7e54a78a79efd4b1f6c30d6a37146fcb113aee8675cace435e78b132578e585"   # the text local.md was made from


def one_line(home):
    """Make ~/.claude/CLAUDE.md the one line. Returns what was found: one line, switched, own text or put back."""
    path = os.path.join(home, ".claude", "CLAUDE.md")
    rules = os.path.join(home, ".claude-master-copy", "local.md")     # the file the line names, wherever this runs
    if not os.path.isfile(rules) or not os.path.getsize(rules):       # missing or empty, it would load no rules
        return "no local.md"
    done = path + ".switched"      # says a switch was finished: the saved copy alone would not (it is made first)
    text = None
    if os.path.exists(path):
        with open(path, "rb") as f:
            text = f.read()
        if text.strip() == ONE_LINE.strip().encode():
            mark(done)
            return "one line"
        if text.strip() and hashlib.sha256(text).hexdigest() != CARRIED:
            return "own text"
        if text.strip() and os.path.exists(done):
            return "put back"                    # switched once, and the owner put the old file back: it stays
        if text.strip():
            shutil.copyfile(path, path + ".before-local-md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:   # written in place, so a link to the file stays a link
        f.write(ONE_LINE)
    mark(done)
    return "switched"


def mark(done):
    if not os.path.exists(done):
        with open(done, "w", encoding="utf-8") as f:
            f.write("The Mac helper made CLAUDE.md the one line that loads local.md. Keep this file: with it, an old "
                    "CLAUDE.md put back here stays.\n")


def main(argv=None):
    updated = (sys.argv[1:] if argv is None else argv) == ["--updated", "yes"]   # said by mac/copy.sh
    rule_file = one_line(os.path.expanduser("~"))
    now = datetime.datetime.now()
    print(f"{now:%Y-%m-%d %H:%M} rule file: {rule_file}{'' if updated else '; the master could not be updated'}.")
    return 1 if not updated or rule_file in ("own text", "no local.md") else 0


if __name__ == "__main__":
    sys.exit(main())
