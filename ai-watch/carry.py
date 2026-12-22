"""Carries the AI watch's accepted changes into the master's shared rule files. No model is involved.

The watch's agents never write to this repository. They hand over findings, records and verdicts; checks.py
refuses what does not hold; and this program decides, by fixed rules, which changes of the day are made here.
A change is carried only when every one of these is true:

  - its record's outcome is fix_now, and checks.py accepted the finding, the record and the verdict;
  - the second reader's verdict on the record is `stands`;
  - the change goes by the route `master` to one of the shared rule files (checks.MASTER_FILES);
  - the old line is, word for word, the line this repository's file holds today;
  - a rule that carries the owner's date still carries it afterwards (the owner, 21 December 2026: such a
    rule is corrected in its facts and added to; removing it or turning it around is the owner's to see);
  - the new line passes the master's public check;
  - the day stays under its limit of changes, and no rule file grows past its limit of lines.

A record is carried whole or not at all, so that two places never say different things halfway. What is not
carried is listed with its reason for the owner's morning message, and a change by the route `thread` is
listed for a thread of the owner's project: a line of a file outside the shared rule files, or a place that
is not a file with what to change there. This program writes nothing but the shared rule files it names.

  python3 ai-watch/carry.py --master . --snapshot <folder with day/ and places/> --findings findings.json \\
      --records <folder of record-*.json> --verdicts verdicts.json --report carried.json [--write]

Tests: ai-watch/test_carry.py.
"""
import argparse
import importlib.util
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PREFIX = "places/master/"
OWNER_DATE = re.compile(r"\(the owner, [^()]*\d{4}[^()]*\)")
# The shared files date the owner's decisions in other forms too ("(27 November 2026, in place of ...)",
# "Approved by the owner, 7 December 2026."), so every written date on the line counts and must stay.
WRITTEN_DATE = re.compile(r"\b\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|"
                          r"November|December) \d{4}\b")
MAX_CHANGES = 12                               # more than this in one day is not routine: none is made
MAX_LINES = {"working-rules.md": 180}          # the master's own rule: "well under 200 lines"
MAX_NEW_LINE = 2000


def stop(sentence):
    raise SystemExit("carry: " + sentence)


def master_name(path, shared=None):
    """`working-rules.md` for `places/master/working-rules.md`; None for every path that is not a shared rule file."""
    if shared is None:
        shared = _checks().MASTER_FILES
    if not isinstance(path, str) or not path.startswith(PREFIX):
        return None
    name = path[len(PREFIX):]
    return name if name in shared else None


def _checks():
    if "checks" not in sys.modules:
        spec = importlib.util.spec_from_file_location("checks", os.path.join(HERE, "checks.py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules["checks"] = module
        spec.loader.exec_module(module)
    return sys.modules["checks"]


def _read(master_root, name):
    try:
        with open(os.path.join(master_root, name), encoding="utf-8") as f:
            return f.read()
    except (OSError, ValueError):
        return None


def _guard(change, name, lines, line_reason):
    """Why one change may not be made to the file as it stands today, or None."""
    number, action = change["line"], change.get("action", "replace")
    where = f"{name} line {number}"
    if lines is None or not 1 <= number <= len(lines) or lines[number - 1].rstrip() != change["old"].rstrip():
        return f"{where} is no longer the line the record read"
    new = change.get("new", "") if action != "remove" else ""
    if action != "add_after":
        dates = OWNER_DATE.findall(lines[number - 1]) + WRITTEN_DATE.findall(lines[number - 1])
        if any(date not in new for date in dates):
            return f"{where} carries the owner's date, and the change drops it"
    if action != "remove":
        if len(new) > MAX_NEW_LINE or any(ord(c) < 32 and c != "\t" for c in new):
            return f"{where}: the new line is too long or holds a character that is not text"
        if line_reason and line_reason(new):
            return f"{where}: the new line does not pass the master's public check"
    return None


def _apply(lines, changes):
    """The file's lines after the changes, worked from the bottom up so that no line number shifts."""
    lines = list(lines)
    order = sorted(changes, key=lambda c: (-c["line"], c.get("action", "replace") != "add_after"))
    for c in order:                                   # at one line: first the line added after it, then the line itself
        at, action = c["line"] - 1, c.get("action", "replace")
        if action == "add_after":
            lines.insert(at + 1, c["new"])
        elif action == "remove":
            del lines[at]
        else:
            lines[at] = c["new"]
    return lines


def carry(master_root, findings_doc, records, verdicts_doc, snap, checks, line_reason=None,
          max_changes=MAX_CHANGES, max_lines=None, misfiled=()):
    """What the day changes in the shared rule files: ({file name: its new text}, a report). Writes nothing.

    misfiled: the findings whose record was handed over in a file that carries another finding's name."""
    max_lines = MAX_LINES if max_lines is None else max_lines
    found = checks.check_findings(findings_doc, snap)
    judged = checks.check_records(records, findings_doc, snap)
    read = checks.check_verdicts(verdicts_doc, records, snap, one_session=False)   # they come from several
    verdicts = {v["finding"]: v for v in (verdicts_doc.get("verdicts") if isinstance(verdicts_doc, dict) else None) or []
                if isinstance(v, dict) and isinstance(v.get("finding"), str)}
    files, held, threads, ready = {}, [], [], []

    def hold(record, why):
        held.append({"finding": record["finding"], "why": why, "line_for_owner": str(record.get("line_for_owner", ""))[:400]})

    for record in records if isinstance(records, list) else []:
        if not isinstance(record, dict) or not isinstance(record.get("finding"), str):
            continue
        fid = record["finding"]
        changes = [c for c in record.get("changes") or [] if isinstance(c, dict)] if fid in judged["accepted"] else []
        mine = [c for c in changes if c.get("route") == "master"]
        if record.get("outcome") != "fix_now" and not mine:
            if fid in misfiled:                   # handed over under another finding's name: nothing goes on
                if changes:
                    hold(record, "the record is not in the file that carries its finding's name")
                continue
            if fid in judged["accepted"] and fid in read["accepted"] and verdicts[fid]["verdict"] == "stands":
                threads += [dict(c, finding=fid) for c in changes]      # a trial's one line, for the project's thread
            continue
        if fid in misfiled:
            hold(record, "the record is not in the file that carries its finding's name")
        elif fid not in found["accepted"]:
            hold(record, "the finding was refused by the checks")
        elif fid not in judged["accepted"]:
            hold(record, "the record was refused by the checks")
        elif fid not in verdicts:
            hold(record, "the record has no verdict")
        elif fid not in read["accepted"]:
            hold(record, "the record's verdict was refused by the checks")
        elif verdicts[fid]["verdict"] != "stands":
            hold(record, "the second reader called the record wrong")
        else:
            problem = None
            for c in mine:
                name = master_name(c.get("file"), checks.MASTER_FILES)
                if name is None:                      # checks.py refuses this already; never trusted to have done so
                    problem = "a change names a file that is not a shared rule file"
                    break
                if name not in files:
                    text = _read(master_root, name)
                    files[name] = None if text is None else text.split("\n")
                problem = _guard(c, name, files[name], line_reason)
                if problem:
                    break
            if problem:
                hold(record, problem)
            else:
                ready.append((record, mine, [c for c in changes if c.get("route") != "master"]))

    # Two records never change the same line, and the day stays under its limits.
    slots = {}
    for record, mine, _ in ready:
        for c in mine:
            slot = (master_name(c["file"], checks.MASTER_FILES), c["line"], c.get("action", "replace") == "add_after")
            slots.setdefault(slot, set()).add(record["finding"])
    clash = {fid: slot for slot, fids in slots.items() if len(fids) > 1 for fid in fids}
    for record, _, _ in ready:
        if record["finding"] in clash:
            name, number, _ = clash[record["finding"]]
            hold(record, f"{name} line {number} is changed by two records")
    ready = [r for r in ready if r[0]["finding"] not in clash]
    if sum(len(mine) for _, mine, _ in ready) > max_changes:
        for record, mine, _ in ready:
            if mine:
                hold(record, f"the day's changes are more than the limit of {max_changes}, so none is made")
        ready = [r for r in ready if not r[1]]
    by_file = {}
    for record, mine, _ in ready:
        for c in mine:
            by_file.setdefault(master_name(c["file"], checks.MASTER_FILES), []).append((record["finding"], c))
    for name in sorted(by_file):
        after = _apply(files[name], [c for _, c in by_file[name]])
        count = "\n".join(after).count("\n")
        if name in max_lines and count > max_lines[name] and count > "\n".join(files[name]).count("\n"):
            grown = {fid for fid, _ in by_file[name]}
            for record, _, _ in ready:
                if record["finding"] in grown:
                    hold(record, f"{name} would grow to {count} lines, past its limit of {max_lines[name]}")
            ready = [r for r in ready if r[0]["finding"] not in grown]
    # A record that was just held may have had lines in another file too: work the files out again from what is left.
    by_file, carried = {}, []
    for record, mine, others in ready:
        threads += [dict(c, finding=record["finding"]) for c in others]
        for c in mine:
            name = master_name(c["file"], checks.MASTER_FILES)
            by_file.setdefault(name, []).append(c)
            carried.append({"finding": record["finding"], "file": name, "line": c["line"],
                            "action": c.get("action", "replace"), "old": c["old"], "new": c.get("new", ""),
                            "url": record.get("url", ""), "line_for_owner": str(record.get("line_for_owner", ""))[:400]})
    texts = {name: "\n".join(_apply(files[name], changes)) for name, changes in sorted(by_file.items())}
    report = {"carried": carried, "held": held,
              "for_threads": [_for_a_thread(c) for c in threads],
              "refused": {"findings": found["refused"], "records": judged["refused"], "verdicts": read["refused"]}}
    return texts, report


def _for_a_thread(change):
    """What a thread of the owner's project is given: a line of a file to change, or a place that is not a
    file with what to change there (the action by_thread)."""
    names = ("finding", "action", "place", "do") if change.get("action") == "by_thread" \
        else ("finding", "file", "line", "action", "old", "new")
    return {k: change.get(k) for k in names}


def write(master_root, texts):
    """Write the new texts: only shared rule files this repository already holds, and nothing else."""
    shared = _checks().MASTER_FILES
    for name in texts:
        if name not in shared or not os.path.isfile(os.path.join(master_root, name)):
            stop(f"{str(name)[:60]!r} is not a shared rule file of this repository")
    for name, text in texts.items():
        with open(os.path.join(master_root, name), "w", encoding="utf-8") as f:
            f.write(text)


def message(report):
    """The words for this repository's history: which lines changed, for which finding, from which page."""
    carried = report["carried"]
    findings = sorted({c["finding"] for c in carried})
    lines = [f"AI watch: {len(carried)} rule line{'' if len(carried) == 1 else 's'} changed "
             f"from {len(findings)} finding{'' if len(findings) == 1 else 's'}", ""]
    lines += [f"- {c['file']} line {c['line']} ({c['finding']}): {c['url']}" for c in carried]
    return "\n".join(lines) + "\n"


def public_line(report):
    """The one line for this repository's public log: counts and nothing else."""
    return (f"carried: {len(report['carried'])} changes from {len({c['finding'] for c in report['carried']})} records; "
            f"held: {len(report['held'])} records; for threads: {len(report['for_threads'])} changes")


def main(argv=None):
    ap = argparse.ArgumentParser()
    for name in ("--master", "--snapshot", "--findings", "--records", "--verdicts", "--report"):
        ap.add_argument(name, required=True)
    ap.add_argument("--message", help="where to write the words for the commit")
    ap.add_argument("--write", action="store_true", help="write the changed rule files; without it nothing changes")
    args = ap.parse_args(argv)
    checks = _checks()

    def load(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    findings_doc = load(args.findings)
    record_docs = {}
    for name in sorted(os.listdir(args.records)):
        if re.fullmatch(r"record-F\d{2,3}\.json", name):
            try:
                record_docs[name] = load(os.path.join(args.records, name))
            except (OSError, ValueError):
                record_docs[name] = None
    records, filing = checks.join_record_files(record_docs, findings_doc)
    # The public check is this program's own repository's, never a file of the folder it is pointed at.
    spec = importlib.util.spec_from_file_location(
        "public_check", os.path.join(os.path.dirname(HERE), "scripts", "public_check.py"))
    public_check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(public_check)
    prints = public_check.load_fingerprints([])
    texts, report = carry(args.master, findings_doc, records, load(args.verdicts), checks.Snapshot(args.snapshot),
                          checks, line_reason=lambda line: public_check.secret_in(line) or public_check.line_reason(line, prints),
                          misfiled={p["id"] for p in filing if p["id"]})
    with open(args.report, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, ensure_ascii=False)
    if args.message and report["carried"]:
        with open(args.message, "w", encoding="utf-8") as f:
            f.write(message(report))
    if args.write:
        write(args.master, texts)
    print(public_line(report), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
