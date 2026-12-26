#!/usr/bin/env python3
"""The public check: clears a file before it is saved in this public repository.

This repository is public. Two kinds of file pass this check:

- The copies (projects/<repository>/CLAUDE.md) go in WHOLE, as the owner wrote them: no line
  is left out (the owner, 7 December 2026, 20:38 UTC, in place of leaving private lines out). Only
  something shaped like a secret or a key holds a copy back: the copy is not written, the last one stays,
  and the weekly watch tells the owner. Use --whole for these.
- The master's own text (the rules, the starter, the watch's notes) must also hold no private path, email
  address, phone number, ID number, person's name, school's name, children's data, private host or private
  word. Copying in, such a line is replaced by a marker that names the line and the reason, never the
  text; the scan (--scan) fails on it.

Anything secret-shaped always leaves the WHOLE file out. The report lists only line numbers and reasons, so
it is safe to print in a public log.

Private words that must never appear in the master's own text (a made-up school's name, names from test
data) are kept as sha256 fingerprints in scripts/public-check-words.sha256, so this public repository never
spells them out. Add one with:
  python3 scripts/public_check.py --fingerprint "word or phrase" >> scripts/public-check-words.sha256
Plain extra words can also come from a file named by --words or from the environment variable
PUBLIC_CHECK_PRIVATE_WORDS (one per line), which stay outside the repository.

Usage:
  public_check.py SOURCE --name NAME [--whole] [--out FILE] [--report FILE.json] [--words FILE]
  public_check.py --scan PATH...   (exit 1 on any finding; the copies and the watch's records of Anthropic's
                                    pages, watch/state/*.json and watch/notes/*.jsonl, are scanned for secrets alone)
Exit codes: 0 written (lines may have been left out), 2 whole file left out, 1 error or --scan finding.
Works on the Python that ships with macOS (3.9) and on GitHub's machines; standard library only.
"""

import argparse
import hashlib
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FINGERPRINTS = os.path.join(HERE, "public-check-words.sha256")
# The copies, which go in whole: only a secret holds one back.
COPY_PATH = re.compile(r"^projects/[^/]+/CLAUDE\.md$")
# The weekly watch's records of Anthropic's public pages (addresses, titles, fingerprints and one-line notes):
# nothing private can come into them, and the titles of Anthropic's own news name its people, so they too are
# scanned for secrets alone (the first run, 7 December 2026).
PUBLIC_DATA_PATH = re.compile(r"^watch/(?:state/[^/]+\.json|notes/[^/]+\.jsonl)$")

# The owner's own name and handle are already public (the repository URL and README), so they may stay.
OWNER_WORDS = {"Harsh", "harshsahrawat-commits"}

# ---------- secrets: one of these leaves the whole file out ----------
SECRET_PATTERNS = [
    ("Anthropic key", r"sk-ant-[A-Za-z0-9_\-]{10,}"),
    ("API key", r"\bsk-(?:proj-|live-|test-)?[A-Za-z0-9]{20,}"),
    ("GitHub token", r"\b(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{30,}"),
    ("GitHub token", r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    ("cloud key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("Google key", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("signed token", r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    ("Supabase key", r"\b(?:sbp|sb_secret)_[A-Za-z0-9_\-]{20,}"),
    ("service key", r"\b(?:re|fc|rk|pk|sk)_(?:live_|test_)?[A-Za-z0-9]{24,}\b"),
    ("webhook secret", r"\bwhsec_[A-Za-z0-9+/=]{20,}"),
]
PLACEHOLDER = re.compile(r"[<>${}*]|\.\.\.|xxx|your[-_ ]|example|placeholder|redacted|changeme|dummy|fake", re.I)
SAFE_URL_PASSWORDS = {"postgres", "password", "pass", "secret", "test", "example", "changeme"}
URL_WITH_PASSWORD = re.compile(r"\b[a-z][a-z0-9+.\-]*://([^\s:/@'\"`]+):([^\s@/'\"`]+)@", re.I)
ASSIGNED_SECRET = re.compile(
    r"(?i)\b[\w\-]*?(?:api[_-]?key|secret|token|password|passwd|pwd|private[_-]?key|access[_-]?key)"
    r"\s*[:=]\s*['\"`]?([^\s'\"`,;]{12,})")
LONG_TOKEN = re.compile(r"[A-Za-z0-9_\-+/=]{32,}")


def entropy(s):
    counts = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    return -sum(c / len(s) * math.log2(c / len(s)) for c in counts.values())


def mixed(s):
    return bool(re.search(r"\d", s) and re.search(r"[a-z]", s) and re.search(r"[A-Z]", s))


def looks_random(s):
    """A long run of mixed letters and digits with high entropy, as keys are. Commit ids (hex) stay below
    the bar, and so do file paths, whose parts are words."""
    if len(s) < 32 or not mixed(s) or entropy(s) < 4.3:
        return False
    if "/" in s.strip("/"):
        parts = [x for x in s.split("/") if x]
        return len(s) >= 40 and entropy(s) >= 4.5 and sum(mixed(x) for x in parts) * 2 >= len(parts)
    return True


def secret_in(line):
    for name, pat in SECRET_PATTERNS:
        if re.search(pat, line):
            return name
    for m in URL_WITH_PASSWORD.finditer(line):
        pw = m.group(2)
        if pw.lower() not in SAFE_URL_PASSWORDS and not PLACEHOLDER.search(pw):
            return "address with a password"
    for m in ASSIGNED_SECRET.finditer(line):
        v = m.group(1)
        if PLACEHOLDER.search(v) or re.fullmatch(r"[A-Za-z_./\-]+", v):  # a placeholder, or a setting's name
            continue
        if re.search(r"\d", v) and re.search(r"[A-Za-z]", v) or len(v) >= 20 and entropy(v) >= 4.0:
            return "assigned secret"
    # A web address's path is made of words and ids, so the bare entropy test skips it; a key passed in an
    # address (?token=...) is caught above as an assigned secret.
    no_urls = re.sub(r"\b[a-z][a-z0-9+.\-]*://[^\s)\]>'\"`]+", " ", line, flags=re.I)
    for m in LONG_TOKEN.finditer(no_urls):
        if looks_random(m.group(0)):
            return "random-looking token"
    return None


# ---------- lines: one of these leaves the line out ----------
PRIVATE_PATH = re.compile(
    r"(?:/Users/[^/\s`'\"]+|/home/(?!user\b|runner\b)[a-z][^/\s`'\"]*|[A-Za-z]:\\\\?Users\\|/Volumes/|"
    r"/private/var/|file://|~/(?:Documents|Desktop|Downloads|Pictures|Movies|Music)\b|"
    r"~/Library/(?:Mobile Documents|CloudStorage|Mail|Messages))")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,})\b")
SAFE_EMAIL_DOMAINS = re.compile(r"(?:^|\.)(?:example\.(?:com|org|net)|example|test|invalid|localhost)$", re.I)
SAFE_EMAILS = {"noreply@anthropic.com"}
# A phone number stands on its own: digits glued to letters are part of a fingerprint or an id, not a number.
PHONE = re.compile(r"(?<![\w\-])(?:\+\d{1,3}[\s\-]?)?\(?\d{3,5}\)?[\s\-]\d{3,4}[\s\-]\d{3,4}(?![\w\-])|"
                   r"(?<![\w\-])[6-9]\d{9}(?![\w\-])")
ID_NUMBER = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b|\b\d{4}\s\d{4}\s\d{4}\b|\b\d{3}-\d{2}-\d{4}\b")
PRIVATE_HOST = re.compile(
    r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b|"
    r"(?<![.\w\-])[a-z0-9\-]+\.(?:local|internal|lan|corp)\b|\b[a-z]{20}\.supabase\.(?:co|in)\b|"
    r"\bdb\.[a-z]{20}\.supabase\b")
HONORIFIC_NAME = re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Dr|Shri|Smt|Sri|Kumari|Master)\.?\s+[A-Z][a-z]+")
# Common given names (Indian and English) that are not also everyday English words. A capitalised match is
# taken as a person.
GIVEN_NAMES = set("""
Aarav Aadhya Aanya Abhishek Aditi Aditya Ajay Akash Alok Amit Ananya Anika Anil Anita Anjali Ankit Anushka
Arjun Arnav Arun Aryan Asha Ayaan Bhavna Deepak Deepika Dhruv Diya Divya Gaurav Geeta Gita Ishaan Isha
Ishita Kabir Kavya Kiran Krishna Lakshmi Manish Manoj Meera Mohan Myra Navya Neha Nikhil Nisha Pooja Pranav
Priya Rahul Rajesh Rakesh Ramesh Ravi Rekha Reyansh Riya Rohan Rohit Sachin Saanvi Sanjay Sapna Shreya
Sneha Sunil Sunita Suresh Swati Tanvi Usha Varun Vihaan Vijay Vikram Vivaan Yash
Aisha Amelia Emily Emma Hannah Isabella Jessica Liam Lucas Noah Oliver Olivia Sophia Thomas William
""".split())
SCHOOL_NAME = re.compile(
    r"\b(?:[A-Z][\w'\-]+\s){1,4}(?:Public School|International School|High School|School|Academy|"
    r"Vidyalaya|Vidya Mandir|Convent|Gurukul)\b")
SCHOOL_STOP = {"The", "A", "An", "Each", "Every", "Any", "One", "Your", "Our", "This", "That", "New",
               "Primary", "Secondary", "Senior", "Junior", "Middle", "High", "Main", "First", "Next", "Real",
               "Pilot", "Test", "Demo", "Made", "Seeded", "Sunday", "Summer", "Winter", "Claude", "Anthropic"}
CHILD_WORDS = re.compile(r"\b(?:child|children|student|students|pupil|pupils|son|daughter|kid|kids|ward|"
                         r"guardian|parent)\b", re.I)
CHILD_DATA = re.compile(
    r"\b(?:date of birth|DOB|born on)\b[^.\n]{0,40}\d|\b(?:admission|roll|enrol(?:l)?ment|scholar)\s*"
    r"(?:no|number|#)\.?\s*[:\-]?\s*\d+|\bAadhaar\b[^.\n]{0,30}\d{4}", re.I)
CHILD_AGE = re.compile(r"\b(?:aged?\s+\d{1,2}|\d{1,2}[\s\-]years?[\s\-]old)\b", re.I)
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\-]*")


def load_fingerprints(extra_words):
    prints = set()
    if os.path.exists(FINGERPRINTS):
        with open(FINGERPRINTS, encoding="utf-8") as f:
            prints = {ln.strip() for ln in f if re.fullmatch(r"[0-9a-f]{64}", ln.strip())}
    for w in extra_words:
        prints.add(fingerprint(w))
    return prints


def fingerprint(phrase):
    return hashlib.sha256(" ".join(phrase.lower().split()).encode("utf-8")).hexdigest()


def private_word_in(line, prints):
    if not prints:
        return False
    words = [w.lower().strip("'-") for w in WORD.findall(line)]
    for n in (1, 2, 3):
        for i in range(len(words) - n + 1):
            if fingerprint(" ".join(words[i:i + n])) in prints:
                return True
        # Also try each word with its hyphenated parts split, so "dev-school" finds "school".
    for w in words:
        for part in re.split(r"[-']", w):
            if part and fingerprint(part) in prints:
                return True
    return False


def person_in(line):
    if HONORIFIC_NAME.search(line):
        return True
    for w in re.findall(r"\b[A-Z][a-z]+\b", line):
        if w in GIVEN_NAMES and w not in OWNER_WORDS:
            return True
    return False


def school_in(line):
    for m in SCHOOL_NAME.finditer(line):
        words = m.group(0).split()
        names = [w for w in words[:-1] if w not in SCHOOL_STOP and w not in ("Public", "International", "High")]
        if names:
            return True
    return False


def line_reason(line, prints):
    """The reason a line may not be published, or None."""
    if PRIVATE_PATH.search(line):
        return "private path"
    for m in EMAIL.finditer(line):
        if m.group(0).lower() not in SAFE_EMAILS and not SAFE_EMAIL_DOMAINS.search(m.group(1)):
            return "email address"
    if ID_NUMBER.search(line):
        return "ID number"
    if PHONE.search(line):
        return "phone number"
    if PRIVATE_HOST.search(line):
        return "private host"
    if CHILD_DATA.search(line) or (CHILD_AGE.search(line) and CHILD_WORDS.search(line)):
        return "children's data"
    if person_in(line):
        return "children's data" if CHILD_WORDS.search(line) else "person's name"
    if school_in(line):
        return "school name"
    if private_word_in(line, prints):
        return "private word"
    return None


def is_copy(path):
    """True for a copy of a project's or the Mac's CLAUDE.md, given its path inside this repository."""
    return bool(COPY_PATH.match(path.replace(os.sep, "/")))


def is_public_data(path):
    """True for the watch's records of Anthropic's public pages (watch/state/*.json, watch/notes/*.jsonl)."""
    return bool(PUBLIC_DATA_PATH.match(path.replace(os.sep, "/")))


def whole_file(path):
    """True for a file the scan checks for secrets alone: a copy, or the watch's records of public pages."""
    return is_copy(path) or is_public_data(path)


def check_text(text, prints, whole=False):
    """Returns (status, cleaned_text_or_None, findings). findings: list of {line, reason}.
    whole=True is for the copies: the text stays as it is unless it holds something shaped like a secret."""
    lines = text.split("\n")
    for i, ln in enumerate(lines, 1):
        s = secret_in(ln)
        if s:
            return "file-left-out", None, [{"line": i, "reason": "secret (%s)" % s}]
    if whole:
        return "clean", text, []
    out, findings = [], []
    for i, ln in enumerate(lines, 1):
        r = line_reason(ln, prints)
        if r:
            findings.append({"line": i, "reason": r})
            out.append("<!-- line %d left out by the public check: %s -->" % (i, r))
        else:
            out.append(ln)
    return ("lines-left-out" if findings else "clean"), "\n".join(out), findings


def read_words(path):
    words = []
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            words += [ln.strip() for ln in f if ln.strip() and not ln.startswith("#")]
    env = os.environ.get("PUBLIC_CHECK_PRIVATE_WORDS", "")
    words += [w.strip() for w in re.split(r"[\n,]", env) if w.strip()]
    return words


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("source", nargs="*")
    p.add_argument("--name", help="the name the report uses for the file (never its private path)")
    p.add_argument("--whole", action="store_true",
                   help="a copy of a CLAUDE.md: keep every line, hold the file back only for a secret")
    p.add_argument("--out")
    p.add_argument("--report")
    p.add_argument("--words", help="a file of extra private words, one per line, kept outside this repository")
    p.add_argument("--scan", action="store_true", help="check files already in this repository; exit 1 on a finding")
    p.add_argument("--fingerprint", help="print the fingerprint of a word or phrase for public-check-words.sha256")
    a = p.parse_args(argv)
    if a.fingerprint:
        print(fingerprint(a.fingerprint))
        return 0
    prints = load_fingerprints(read_words(a.words))
    if a.scan:
        bad = 0
        for path in a.source:
            if os.path.abspath(path) == os.path.abspath(__file__):
                continue  # this file holds the check's own patterns, not private data
            rel = os.path.relpath(os.path.abspath(path), ROOT)
            try:
                with open(path, encoding="utf-8") as f:
                    status, _, findings = check_text(f.read(), prints, whole=whole_file(rel))
            except UnicodeDecodeError:
                continue
            for fd in findings:
                print("%s line %d: %s" % (path, fd["line"], fd["reason"]))
                bad = 1
        return bad
    if len(a.source) != 1 or not a.name:
        p.error("give one SOURCE and --name")
    if a.name == "mac/CLAUDE.md":
        # The Mac's helper of 7 December 2026 copied that file here. The night this change reaches the Mac, the old
        # helper is still the one running: given nothing back, it pushes nothing, and the next run is the new one.
        print("mac/CLAUDE.md: no longer copied, the Mac's rules live in local.md")
        return 2
    try:
        with open(a.source[0], encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        status, cleaned, findings = "file-left-out", None, [{"line": 0, "reason": "unreadable or not text"}]
    else:
        status, cleaned, findings = check_text(text, prints, whole=a.whole)
    report = {"file": a.name, "status": status, "left_out": findings}
    if a.report:
        with open(a.report, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
            f.write("\n")
    if cleaned is not None and a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(cleaned)
    # Only names, line numbers and reasons are printed: never a line's text.
    print("%s: %s%s" % (a.name, status, "".join("\n  line %d: %s" % (x["line"], x["reason"]) for x in findings)))
    return 2 if status == "file-left-out" else 0


if __name__ == "__main__":
    sys.exit(main())
