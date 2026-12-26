"""Refuses a finding, a record or a verdict that an agent of the AI watch wrote wrongly.

The watch's three agents write JSON: the reader its findings, the judge one record for each finding, the
second reader one verdict for each record (ai-watch/agents/ says what each holds). Nobody reads them one by
one, so this program does, with no model: every line is there and filled in, every quote from a page is on
that page, every quoted line of a rule file holds those words at that number, every change names the whole
old line, and each outcome keeps its own rules. What it refuses is never applied.

It reads only inside the folder it is given, which holds `day/` (the pages' texts) and `places/` (the
snapshot of the owner's rule files). What an agent wrote is untrusted: a path that leaves that folder is
refused without being opened.

Each check returns {"problems", "notes", "refused", "accepted"}. A problem refuses the finding, record or
verdict it names; a note does not. Their sentences can quote a page, so they are saved in the private
repository and never printed in this repository's public log.
"""
import datetime
import json
import os
import re

KINDS = ("fact", "advice")
GAPS = ("line_wrong", "rule_not_followed", "nothing_and_should", "already_do", "not_ours")
WHOSE = ("workflow", "product")
OUTCOMES = ("fix_now", "try_first", "do_by_a_date", "look_again_later", "told_to_you", "already_followed",
            "not_for_us")
NO_CHANGE = ("look_again_later", "told_to_you", "already_followed", "not_for_us")
VERDICTS = ("stands", "wrong")
# What a change does to the line it names: put a new line in its place, take it away, or leave it and add a
# new line after it. A change that names no action replaces the line.
ACTIONS = ("replace", "remove", "add_after", "by_thread")
# The shared rule files the watch changes itself. Every other file is changed by a thread of the project.
MASTER_FILES = ("working-rules.md", "code-review.md", "project-setup.md", "project-instructions-starter.md",
                "local.md")
NOT_YET = ("local.md",)   # snapshots kept from before the master held it (the paid trials) lack it; every new one has it
FINDING_LINES = ("id", "item", "url", "page_date", "heading", "kind", "what_changed", "page_words", "details")
RECORD_LINES = ("finding", "page_words", "url", "page_date", "kind", "today", "today_note", "gap", "places",
                "places_note", "whose", "changes", "instead", "proof", "reason", "outcome", "by_date",
                "look_again_on", "settles", "line_for_owner")
# Three lines of a record belong to one outcome each. A record with another outcome may leave them out.
ONLY_FOR = {"by_date": "do_by_a_date", "look_again_on": "look_again_later", "settles": "look_again_later"}
VERDICT_LINES = ("finding", "verdict", "checked", "what_is_wrong", "evidence", "should_be")
MAY_BE_EMPTY = ("details", "today", "places", "changes", "evidence")
QUOTE_LIMIT = 700   # the agents are told about 600 characters
SHORT_QUOTE = 30    # a quote is at least this long, or the whole line. The agents are asked for 40; a rule's bold title is
                    # often 33 to 39, and a trial of 22 December 2026 refused seven right verdicts over such a title
INVENTORY = "places/facts/inventory.md"   # names every place by an id, the ones that are not files too
WHOLE_FILES = "places/facts/whole-files.json"   # the places that are files of the snapshot: id, then its files
SHORT_DO = 20       # what a thread changes in a place is said in a sentence, at least this long


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def loosen(text):
    """The text without Markdown marks, link addresses and curly quotes, to tell a slip from an invention."""
    for a, b in (("\u2018", "'"), ("\u2019", "'"), ("\u201c", '"'), ("\u201d", '"'), ("\u2013", "-"),
                 ("\u2014", "-"), ("\u00a0", " ")):
        text = text.replace(a, b)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    return squash(re.sub(r"[*_`#>|\\]", "", text))


def unmarked(line):
    """A line without the mark that makes it an entry of a list (`- `, `* `, `3. `) or a heading (`### `)."""
    return re.sub(r"^\s*(?:[-*+]|\d+[.)]|#{1,6})\s+", "", line)


class Snapshot:
    """The folder that holds day/ and places/."""

    def __init__(self, root):
        self.root = os.path.realpath(root)
        with open(os.path.join(self.root, "day", "index.json"), encoding="utf-8") as f:
            self.index = json.load(f)
        self.items = {i["item"]: i for i in self.index["items"]}
        self._texts = {}

    def read(self, path):
        """The text of a file under day/ or places/, or None when the path is anything else.

        A path counts only in the one spelling the snapshot gives it: `places/master/./rules.md` names the
        same file as `places/master/rules.md` and would slip past every rule that compares paths."""
        if not isinstance(path, str):
            return None
        if path not in self._texts:
            text = None
            parts = path.split("/")
            plain = "\\" not in path and "\0" not in path and all(p not in ("", ".", "..") for p in parts)
            if plain and parts[0] in ("day", "places"):
                try:
                    full = os.path.realpath(os.path.join(self.root, *parts))
                    if full.startswith(self.root + os.sep) and os.path.isfile(full):
                        with open(full, encoding="utf-8") as f:
                            text = f.read()
                except (OSError, ValueError):   # a name no file can carry, or a file that is not text
                    text = None
            self._texts[path] = text
        return self._texts[path]

    def page(self, item):
        if not isinstance(item, str) or item not in self.items:
            return None
        return self.read(self.items[item].get("file"))

    def place_ids(self):
        """The ids the inventory gives its places: the `B6` of the heading that starts `### B6. `."""
        return set(re.findall(r"^### ([A-Z]\d{1,2})\. ", self.read(INVENTORY) or "", re.M))

    def whole_files(self):
        """The places of the inventory that are files of this snapshot, each with its files under places/.

        None when the snapshot does not say so in the form WHOLE_FILES has, when a shared rule file is not
        in the snapshot, or when the list has no row of its own for one (a place whose only file it is):
        the snapshot is then not whole, and a place is handed to no thread, because nothing shows that it
        has no line to quote. The list is held complete for the shared rule files only. A place it leaves
        out can hold a file of a project beside what is not a file, and whether a line of that file should
        have been quoted is the second reader's to show."""
        try:
            doc = json.loads(self.read(WHOLE_FILES) or "")
        except ValueError:
            return None
        ids = self.place_ids()
        said = isinstance(doc, dict) and all(
            place in ids and isinstance(files, list) and files
            and all(isinstance(f, str) and f.startswith("places/") and self.read(f) is not None for f in files)
            for place, files in doc.items())
        shared = ["places/master/" + f for f in MASTER_FILES
                  if f not in NOT_YET or self.read("places/master/" + f) is not None]
        whole = said and all(self.read(f) is not None and [f] in doc.values() for f in shared)
        return doc if whole else None


class _Report:
    def __init__(self):
        self.problems, self.notes, self.seen = [], [], []

    def problem(self, who, line, code, say):
        self.problems.append({"id": who, "line": line, "code": code, "say": say})

    def note(self, who, line, code, say):
        self.notes.append({"id": who, "line": line, "code": code, "say": say})

    def result(self):
        refused = sorted({p["id"] for p in self.problems if p["id"] in self.seen})
        return {"problems": self.problems, "notes": self.notes, "refused": refused,
                "accepted": [i for i in self.seen if i not in refused]}


def _empty(value):
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return not value
    return value is None


def _lines(rep, who, thing, names):
    """Every named line is there and filled in. Returns False when one is missing."""
    whole = True
    for name in names:
        if name not in thing:
            rep.problem(who, name, "missing_line", f"the line {name} is missing")
            whole = False
        elif _empty(thing[name]) and name not in MAY_BE_EMPTY:
            rep.problem(who, name, "empty_line", f"the line {name} is empty")
            whole = False
    for name in MAY_BE_EMPTY:
        if name in names and name in thing and not isinstance(thing[name], list):
            rep.problem(who, name, "not_the_shape", f"the line {name} is not a list")
            whole = False
    return whole


def _one_of(rep, who, line, value, allowed):
    if value not in allowed:
        rep.problem(who, line, "bad_value", f"{line} is {str(value)[:40]!r}, not one of: {', '.join(allowed)}")
        return False
    return True


# collect.py puts a line like these above each part of a changed page. What stands under BEFORE is the old
# wording: the reader needs it to say what changed, and nothing may be quoted from it as what the page says.
_PART = re.compile(r"(?m)^=== [A-Z]+, [^\n]* ===$")
_OLD_PART = "=== BEFORE, "


def _still_said(page):
    """(the item's text without its old wording, its old wording). The marks stay in, so no quote runs across one."""
    marks, parts = _PART.findall(page), _PART.split(page)
    now, old = [parts[0]], []
    for mark, part in zip(marks, parts[1:]):
        now.append(mark)
        (old if mark.startswith(_OLD_PART) else now).append(part)
    return "\n".join(now), "\n".join(old)


def _page_quotes(rep, who, line, quotes, page):
    """Every quote is on the page. Returns False when one is not, or is too long."""
    if not isinstance(quotes, list) or not quotes or not all(isinstance(q, str) and q.strip() for q in quotes):
        rep.problem(who, line, "empty_line", f"{line} is not a list of quotes")
        return False
    if page is None:   # a missing page, or one that is not text: nothing it is said to hold can be looked for
        rep.problem(who, line, "page_not_readable", "the page's text cannot be opened, so no quote can be looked for")
        return False
    page, old = _still_said(page)
    strict, loose, found = squash(page), None, True
    for q in quotes:
        if len(q) > QUOTE_LIMIT:
            rep.problem(who, line, "quote_too_long", f"a quote of {len(q)} characters: {q[:50]!r}")
            found = False
        if squash(q) in strict:
            continue
        loose = loose or loosen(page)
        if loosen(q) and loosen(q) in loose:
            rep.note(who, line, "quote_inexact", f"on the page but for its marks or quote signs: {q[:60]!r}")
        elif loosen(q) and loosen(q) in loosen(old):
            rep.problem(who, line, "quote_old_wording",
                        f"this is the old wording, which the page no longer says; quote what stands under NOW: {q[:60]!r}")
            found = False
        else:
            rep.problem(who, line, "quote_not_on_page", f"not on the page: {q[:60]!r}")
            found = False
    return found


def _file_line(snap, path, number):
    """(the line, None) or (None, a problem code)."""
    text = snap.read(path)
    if text is None:
        return None, "file_not_in_snapshot"
    lines = text.split("\n")
    if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= len(lines):
        return None, "line_not_in_file"
    return lines[number - 1], None


def _not_there(snap, path, number, code):
    """What was wrong with a file or a line number, in words the agent that wrote it can act on."""
    if code == "line_not_in_file" and (isinstance(number, bool) or not isinstance(number, int)):
        return f"{str(path)[:80]!r}: line is {str(number)[:20]!r}, and has to be one whole number with no quote marks"
    if code == "line_not_in_file":
        return f"{str(path)[:80]!r} has no line {str(number)[:8]}"
    whole = f"places/{path}"
    named = f"; its whole path is {whole!r}" if snap.read(whole) is not None else ""
    return f"no file here is named {str(path)[:80]!r} (line {str(number)[:8]}){named}"


def _quoted_line(rep, snap, who, line_name, entry, need=("file", "line", "words"), pages=False):
    """One {file, line, words} entry of today, places or evidence.

    `today` and `places` show what the owner's files hold, so they quote files under places/ only. Evidence
    may also quote a page (pages=True): the page's path under day/, with no line number."""
    if not isinstance(entry, dict):
        rep.problem(who, line_name, "not_the_shape", f"an entry of {line_name} is not a set of named lines")
        return
    path = entry.get("file")
    on_page = isinstance(path, str) and path.startswith("day/")
    for name in need:
        if (name not in entry or _empty(entry[name])) and not (name == "line" and on_page):
            rep.problem(who, line_name, "missing_line", f"an entry of {line_name} lacks {name}")
            return
    number, words = entry.get("line"), entry["words"]
    if not isinstance(words, str):
        rep.problem(who, line_name, "not_the_shape", f"the words of an entry of {line_name} are not text")
        return
    if on_page:
        page = snap.read(path)
        if not pages:
            rep.problem(who, line_name, "not_a_place",
                        f"{line_name} quotes the owner's files under places/, and {path[:80]!r} is a page")
        elif page is None:
            rep.problem(who, line_name, "file_not_in_snapshot", f"no such page: {path[:80]!r}")
        else:
            found = _page_quotes(rep, who, line_name, [words], page)
            whole_lines = {form(text) for l in page.split("\n") for text in (l, unmarked(l))
                           for form in (squash, loosen)}
            if found and len(squash(words)) < SHORT_QUOTE and not {squash(words), loosen(words)} & whole_lines:
                rep.problem(who, line_name, "quote_too_short",
                            f"{path}: quote the whole line or at least {SHORT_QUOTE} characters")
        return
    line, code = _file_line(snap, path, number)
    if code:
        rep.problem(who, line_name, code, _not_there(snap, path, number, code))
        return
    if words not in line:
        if loosen(words) and loosen(words) in loosen(line):
            rep.note(who, line_name, "words_inexact", f"{path}:{number} holds them but for marks or spaces")
        else:
            rep.problem(who, line_name, "words_not_on_line", f"{path}:{number} does not hold {words[:60]!r}")
            return
    if len(words.strip()) < SHORT_QUOTE and words.strip() not in (line.strip(), unmarked(line).strip()):
        rep.problem(who, line_name, "quote_too_short",
                    f"{path}:{number}: quote the whole line or at least {SHORT_QUOTE} characters")


def _a_day(text):
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", text)) and bool(datetime.date.fromisoformat(text))
    except (TypeError, ValueError):
        return False


# ------------------------------------------------------------------ the reader's findings

def check_findings(doc, snap):
    rep = _Report()
    if not isinstance(doc, dict) or not isinstance(doc.get("findings"), list) \
            or not isinstance(doc.get("items", []), list):
        rep.problem("", "file", "not_the_shape", "the file is not {day, items, findings}")
        return rep.result()
    if doc.get("day") != snap.index.get("day"):
        rep.note("", "day", "day_differs", "the day is not the day of day/index.json")
    points = {i["item"]: i.get("main_point") for i in doc.get("items", [])
              if isinstance(i, dict) and isinstance(i.get("item"), str)}
    covered, last_item = set(), ""
    for n, f in enumerate(doc["findings"], 1):
        if not isinstance(f, dict):
            rep.problem("", "findings", "not_the_shape", f"finding number {n} is not a set of named lines")
            continue
        who = f.get("id") if isinstance(f.get("id"), str) and f.get("id") else f"number {n}"
        if who in rep.seen:
            rep.problem(who, "id", "id_twice", "two findings carry this id")
        rep.seen.append(who)
        if who != f"F{n:02d}":
            rep.problem(who, "id", "id_not_in_order", f"finding number {n} should be F{n:02d}")
        if not _lines(rep, who, f, FINDING_LINES):
            if isinstance(f.get("item"), str):
                covered.add(f["item"])
            continue
        if not all(isinstance(f[name], str) for name in FINDING_LINES if name not in ("page_words", "details")):
            rep.problem(who, "finding", "not_the_shape", "a line that should be text is not")
            continue
        _one_of(rep, who, "kind", f["kind"], KINDS)
        item = f["item"]
        if item not in snap.items:
            rep.problem(who, "item", "item_unknown", f"no item {str(item)[:20]!r} in day/index.json")
            continue
        covered.add(item)
        if item < last_item:
            rep.note(who, "item", "items_out_of_order", "the findings do not follow the order of the items")
        last_item = max(last_item, item)
        if f["url"] != snap.items[item]["url"]:
            rep.problem(who, "url", "url_differs", "the address is not the item's address")
        given = snap.items[item].get("page_date")
        if f["page_date"] != given and not (_empty(given) and f["page_date"].strip().lower() == "none"):
            rep.note(who, "page_date", "date_differs", "the page's date is not written as the item gives it")
        _page_quotes(rep, who, "page_words", f["page_words"], snap.page(item))
        if not all(isinstance(d, str) for d in f["details"]):
            rep.problem(who, "details", "not_the_shape", "details is not a list of short texts")
    for item in snap.items:
        if item not in covered:
            rep.problem("", "findings", "item_without_finding", f"item {item} has no finding")
        if _empty(points.get(item)):
            rep.problem("", "items", "item_without_main_point", f"item {item} has no main point")
    return rep.result()


# ------------------------------------------------------------------ the judge's records

def _findings_by_id(findings_doc):
    """The findings a record or a file name can point at. What is not the agreed shape is left out."""
    listed = findings_doc.get("findings") if isinstance(findings_doc, dict) else None
    return {f["id"]: f for f in listed or [] if isinstance(f, dict) and isinstance(f.get("id"), str)} \
        if isinstance(listed, list) else {}


def join_record_files(docs, findings_doc):
    """The judge writes one file for each finding. Returns the records in the findings' order, and problems."""
    order = {fid: n for n, fid in enumerate(_findings_by_id(findings_doc))}
    records, problems = [], []
    for name in sorted(docs):
        record = docs[name]
        if not isinstance(record, dict):
            problems.append({"id": "", "line": name, "code": "not_the_shape",
                             "say": f"{name} does not hold one record"})
            continue
        records.append(record)
        fid = record.get("finding")
        if name != f"record-{fid}.json":
            problems.append({"id": fid if isinstance(fid, str) else "", "line": name,
                             "code": "record_in_wrong_file", "say": f"{name} holds the record of {str(fid)[:20]}"})
    records.sort(key=lambda r: order.get(r.get("finding"), len(order)) if isinstance(r.get("finding"), str)
                 else len(order))
    return records, problems


def _change(rep, snap, who, change, outcome, done):
    if not isinstance(change, dict):
        rep.problem(who, "changes", "not_the_shape", "a change is not a set of named lines")
        return
    action = change.get("action", "replace")
    if not _one_of(rep, who, "action", action, ACTIONS):
        return
    if action == "by_thread":
        _by_thread(rep, snap, who, change)
        return
    for name in ("file", "line", "old", "route") + (() if action == "remove" else ("new",)):
        if name not in change or _empty(change[name]):
            rep.problem(who, "changes", "missing_line", f"a change lacks {name}")
            return
    if action == "remove" and not _empty(change.get("new")):
        rep.problem(who, "changes", "remove_with_a_new_line", "a change that removes a line carries a new line")
        return
    path, number, old, route = (change[k] for k in ("file", "line", "old", "route"))
    new = "" if action == "remove" else change["new"]
    if not _one_of(rep, who, "route", route, ("master", "thread")):
        return
    if not isinstance(old, str) or not isinstance(new, str):
        rep.problem(who, "changes", "not_the_shape", "the old or the new line of a change is not text")
        return
    line, code = _file_line(snap, path, number)
    if code:
        rep.problem(who, "changes", code, _not_there(snap, path, number, code))
        return
    where = f"{path}:{number}"
    slot = (path, number, "after" if action == "add_after" else "line")
    if slot in done:
        rep.problem(who, "changes", "line_changed_twice", f"{where} is changed twice")
    done.add(slot)
    if path.startswith(("places/facts/", "day/")):
        rep.problem(who, "changes", "file_not_changeable", f"{path} records facts and is not a place to change")
        return
    shared = path.startswith("places/master/") and path[len("places/master/"):] in MASTER_FILES
    if shared != (route == "master"):
        rep.problem(who, "changes", "route_wrong",
                    f"{where}: the route is master for the shared rule files and thread for every other file")
    if route == "master" and outcome in OUTCOMES and outcome != "fix_now":
        rep.problem(who, "changes", "outcome_rule", "only fix_now changes a shared rule file")
    if old.rstrip() != line.rstrip():
        rep.problem(who, "changes", "old_not_the_line", f"{where}: old is not that whole line as it stands")
    if "\n" in new or "\r" in new:
        rep.problem(who, "changes", "new_not_one_line", f"{where}: the new line is more than one line")
    elif action == "replace" and new.rstrip() == old.rstrip():
        rep.problem(who, "changes", "new_same_as_old", f"{where}: the new line is the old line")


def _by_thread(rep, snap, who, change):
    """A change in a place that is not a file of the snapshot (a settings file, a place on the Mac, a
    project's instructions), which a thread makes from the watch's list.

    No old line can be quoted there, so the place is named by its id in the inventory and `do` says what the
    thread changes. A place the snapshot holds as a file is refused: its change quotes the line, which keeps
    the rule that only fix_now changes a shared rule file. A program can hold the id and that `do` is a
    sentence; whether the sentence names the right work, or any work, is the second reader's to judge, as it
    judges a new line. Matching its words was tried and refused real hand-overs."""
    for name in ("place", "do", "route"):
        if name not in change or _empty(change[name]):
            rep.problem(who, "changes", "missing_line", f"a change by a thread lacks {name}")
            return
    if any(name in change for name in ("file", "line", "old", "new")):
        rep.problem(who, "changes", "not_the_shape", "a change by a thread names a place, and no line of a file")
        return
    place, do, route = change["place"], change["do"], change["route"]
    if not isinstance(do, str):
        rep.problem(who, "changes", "not_the_shape", "what a thread changes in a place is not text")
        return
    files = snap.whole_files()
    if files is None:
        rep.problem(who, "changes", "place_unknown", f"the snapshot does not say which places are files here "
                                                     f"({WHOLE_FILES}), so no place is handed to a thread")
        return
    if not isinstance(place, str) or place not in snap.place_ids():
        rep.problem(who, "changes", "place_unknown", f"{str(place)[:20]!r} is not the id of a place in {INVENTORY}")
        return
    if place in files:
        rep.problem(who, "changes", "place_is_a_file", f"{place} is a file here ({', '.join(files[place])}): a "
                                                       f"change there quotes its line and goes by its route")
        return
    if route != "thread":
        rep.problem(who, "changes", "route_wrong", f"{place}: a place that is not a file changes by the route thread")
    if len(squash(do)) < SHORT_DO:
        rep.problem(who, "changes", "do_too_short", f"{place}: `do` says in a sentence what a thread changes there")


def _outcome_rules(rep, who, r):
    def no(say):
        rep.problem(who, "outcome", "outcome_rule", say)

    outcome, gap, kind, changes = r["outcome"], r["gap"], r["kind"], r["changes"]
    if outcome == "fix_now":
        if not changes:
            no("fix_now changes a line, or hands a place that is not a file here to a thread (a change with "
               "the action by_thread), and this record does neither")
        if gap not in ("line_wrong", "rule_not_followed"):
            no("fix_now needs a line that is wrong or a rule that is not followed")
        elif kind == "advice" and gap != "rule_not_followed":
            no("fix_now is not for advice")
    if outcome in NO_CHANGE and changes:
        no(f"{outcome} changes nothing, and this record carries a change")
    for name, its_outcome in ONLY_FOR.items():
        if outcome == its_outcome and name not in r:
            rep.problem(who, name, "missing_line", f"{outcome} needs the line {name}")
        elif outcome == its_outcome and not r[name].strip():
            rep.problem(who, name, "empty_line", f"{outcome} needs the line {name}, and it is empty")
    if outcome == "do_by_a_date" and r.get("by_date", "").strip() and not _a_day(r["by_date"]):
        rep.problem(who, "by_date", "date_not_a_day", "do_by_a_date needs by_date as a day, like 2027-02-16")
    if outcome == "look_again_later":
        if r.get("look_again_on", "").strip() and not _a_day(r["look_again_on"]):
            rep.problem(who, "look_again_on", "date_not_a_day", "look_again_later needs look_again_on as a day")
        if r.get("settles", "").strip().lower().startswith("not used"):
            no("look_again_later says what would settle it")
    if outcome == "already_followed":
        if gap != "already_do":
            no("already_followed goes with the gap already_do")
        if not r["today"]:
            no("already_followed is shown from a line of the files, and today is empty")
    if outcome == "not_for_us" and gap != "not_ours":
        no("not_for_us goes with the gap not_ours")
    if gap == "already_do" and outcome not in ("already_followed", "told_to_you"):
        no("the gap already_do goes with already_followed")
    if r["whose"] == "product" and (outcome not in ("told_to_you", "not_for_us") or changes):
        no("what belongs to a product is told to the owner and changes nothing")


def check_records(records, findings_doc, snap):
    rep = _Report()
    findings = _findings_by_id(findings_doc)
    if not isinstance(records, list):
        rep.problem("", "file", "not_the_shape", "the records are not a list")
        return rep.result()
    for n, r in enumerate(records, 1):
        if not isinstance(r, dict):
            rep.problem("", "records", "not_the_shape", f"record number {n} is not a set of named lines")
            continue
        who = r.get("finding") if isinstance(r.get("finding"), str) and r.get("finding") else f"number {n}"
        if who in rep.seen:
            rep.problem(who, "finding", "finding_twice", "two records are for this finding")
            continue
        rep.seen.append(who)
        if who not in findings:
            rep.problem(who, "finding", "finding_unknown", "no finding carries this id")
            continue
        if not _lines(rep, who, r, [n for n in RECORD_LINES if n not in ONLY_FOR]):
            continue
        item_id = findings[who].get("item")
        item = snap.items.get(item_id, {}) if isinstance(item_id, str) else {}
        values = [_one_of(rep, who, name, r[name], allowed) for name, allowed in
                  (("kind", KINDS), ("gap", GAPS), ("whose", WHOSE), ("outcome", OUTCOMES))]
        if r["url"] != item.get("url"):
            rep.problem(who, "url", "url_differs", "the address is not the page's address")
        _page_quotes(rep, who, "page_words", r["page_words"], snap.page(item_id))
        for entry in r["today"]:
            _quoted_line(rep, snap, who, "today", entry)
        for entry in r["places"]:
            _quoted_line(rep, snap, who, "places", entry, need=("file", "line", "words", "why"))
        done = set()
        for change in r["changes"]:
            _change(rep, snap, who, change, r["outcome"], done)
        text_lines = [n for n in RECORD_LINES if n not in MAY_BE_EMPTY and n != "page_words" and n in r]
        if not all(isinstance(r[n], str) for n in text_lines):
            rep.problem(who, "record", "not_the_shape", "a line that should be text is not")
        elif all(values):
            _outcome_rules(rep, who, r)
    for fid in findings:
        if fid not in rep.seen:
            rep.problem("", "records", "finding_without_record", f"{fid} has no record")
    return rep.result()


# ------------------------------------------------------------------ the second reader's verdicts

COPIED = re.compile(r"\bF\d{2,3}\b")


def check_verdicts(doc, records, snap, unopened=(), one_session=True):
    """`unopened` holds the findings whose page the session never opened (daily.py reads that from what the session
    did): no verdict on them counts, whatever it says."""
    rep = _Report()
    if not isinstance(doc, dict) or not isinstance(doc.get("verdicts"), list):
        rep.problem("", "file", "not_the_shape", "the file is not {verdicts}")
        return rep.result()
    outcomes = {r["finding"]: r.get("outcome") for r in (records if isinstance(records, list) else [])
                if isinstance(r, dict) and isinstance(r.get("finding"), str)}
    said = {}       # what was checked, without the record's number: the same words for two records checked neither
    for v in doc["verdicts"]:
        if isinstance(v, dict) and isinstance(v.get("checked"), str) and isinstance(v.get("finding"), str):
            said.setdefault(loosen(COPIED.sub("", v["checked"])).lower(), set()).add(v["finding"])
    for n, v in enumerate(doc["verdicts"], 1):
        if not isinstance(v, dict):
            rep.problem("", "verdicts", "not_the_shape", f"verdict number {n} is not a set of named lines")
            continue
        who = v.get("finding") if isinstance(v.get("finding"), str) and v.get("finding") else f"number {n}"
        if who in rep.seen:
            rep.problem(who, "finding", "finding_twice", "two verdicts are for this record")
            continue
        rep.seen.append(who)
        if who not in outcomes:
            rep.problem(who, "finding", "finding_unknown", "no record carries this id")
            continue
        if not _lines(rep, who, v, VERDICT_LINES):
            continue
        known = _one_of(rep, who, "verdict", v["verdict"], VERDICTS)
        named = _one_of(rep, who, "should_be", v["should_be"], OUTCOMES)
        for entry in v["evidence"]:
            _quoted_line(rep, snap, who, "evidence", entry, pages=True)
        if known and v["verdict"] == "wrong" and not v["evidence"]:
            rep.problem(who, "evidence", "wrong_without_evidence", "a record is called wrong with nothing to open")
        elif known and not v["evidence"]:
            rep.problem(who, "evidence", "stands_without_evidence",
                        "a record stands with nothing to open: quote the line you opened that its outcome rests on")
        elif known and v["verdict"] == "stands" and outcomes[who] in ("fix_now", "try_first") and not any(
                isinstance(e, dict) and str(e.get("file")).startswith("places/") for e in v["evidence"]):
            rep.problem(who, "evidence", "change_without_our_line",
                        "a record that changes something stands on a line of a file under places/, and none is quoted")
        if one_session and isinstance(v["checked"], str) and len(said.get(loosen(COPIED.sub("", v["checked"])).lower(), ())) > 1:
            rep.problem(who, "checked", "checked_copied",
                        "another verdict has the same words: say what was opened and searched for this record")
        if who in unopened:
            rep.problem(who, "checked", "page_not_opened", "the page this record quotes was never opened")
        if known and named and v["verdict"] == "stands" and v["should_be"] != outcomes[who]:
            rep.problem(who, "should_be", "stands_with_another_outcome",
                        "the record stands, and should_be names another outcome")
    for fid in outcomes:
        if fid not in rep.seen:
            rep.problem("", "verdicts", "record_without_verdict", f"{fid} has no verdict")
    return rep.result()
