"""Runs the AI watch's agents on what the collector kept: one part of the queue each morning, under caps.

The collector (collect.py) keeps each day's new text in the private repository `ai-watch`, under
`days/<day>/day/`. The links the owner hands over outside the reading list wait under `links/<name>/`. This
program takes the next part of that queue and runs the three agents on it in turn, each in a session of its
own on Anthropic's managed agents, each under the spend cap that run/daily.json gives its role:

  1. the reader turns the part's items into findings; checks.py refuses what does not hold;
  2. the judge writes one record for each accepted finding, against a snapshot of the owner's rule files
     (snapshot.py); checks.py refuses what does not hold, and the judge is told once, in the same session and
     under the same cap, what was refused and why, so that it can hand in a corrected record;
  3. the second reader tries to prove each accepted record wrong, a small batch of records to a session
     (second_reading.py); checks.py refuses what does not hold, and each session is told once as the judge is. A
     record the two disagree on is kept as "look again later" with both reasons. A record that would change a
     shared rule file is read once more by the stronger model the plan names under `look`;
  4. carry.py says which changes of the day would be made in the shared rule files, and what goes to a thread.
     It writes nothing here: run/daily.json keeps `carry_write` false while the first runs are watched.

The day folders are the queue. A part is at most `max_characters` of text; what does not fit stays in its
day and comes first the next morning, so a heavy day is read over several mornings and a run that stopped is
taken up again. Days before `start_day` are never sent: the owner's rule is that weeks of collected text are
not sent to the paid agents without a stated cap.

Money is kept twice. The roles' caps are enforced by Anthropic for each session, and before the first session
the run sets its caps aside in the private repository: it is refused when what this month's earlier runs cost
(their caps, when a cost is not known) plus this run's caps would pass `month_cap_cents`.

This repository's log is public: it gets counts, costs and passed or failed. The agents' words, the pages'
text and the session ids go to the private repository only.

    python3 ai-watch/daily.py --plan ai-watch/run/daily.json --data <ai-watch checkout> --master . \\
        --lock ai-watch/claude-lock.json --repo-url <address> [--reserve-only] [--today 2026-12-22]

Exit codes: 0 the run finished, or there was nothing to read; 3 a session or a check went wrong, and the
problem report says which (what was read is kept); 1 the run could not start. Tests: ai-watch/test_daily.py.
"""
import argparse
import datetime
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROLE_ORDER = ("reader", "judge", "second")
DAY_NAME = re.compile(r"\d{4}-\d{2}-\d{2}")
LINK_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,80}")
WAITING = "waiting_for_reader"
TRIES = 2          # a part whose run was stopped from outside this many times is not sent again
KICKOFF = {
    "reader": "Today's material is in the repository at {mount}: `day/index.json` lists the items and where each "
              "one's text is. Do your work as your instructions say.",
    "judge": "Today's material is in the repository at {mount}: `findings/findings.json`, `day/` and `places/`. "
             "Do your work as your instructions say.",
    "second": "Today's material is in the repository at {mount}: `records/records.json`, `day/` and `places/`. "
              "Do your work as your instructions say.",
}


RECORD_FILE = re.compile(r"record-F\d{2,3}\.json")
AGAIN = "again-"     # what the name of a corrected record's file begins with


def stop(sentence):
    raise SystemExit("daily: " + sentence)


def _module(name):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _dump(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")


# ------------------------------------------------------------------ the plan

def _whole(v, low, high):
    return isinstance(v, int) and not isinstance(v, bool) and low <= v <= high


def read_plan(plan):
    """The roles' sessions and the run's limits, or a refusal that says which line is wrong."""
    mt = _module("model_test")
    if not isinstance(plan, dict):
        stop("the plan is not a set of named lines")
    roles = plan.get("roles")
    if not isinstance(roles, dict) or set(roles) != set(ROLE_ORDER):
        stop("the plan names the roles reader, judge and second, and no others")
    entries = []
    for role in ROLE_ORDER:
        e = dict(roles[role]) if isinstance(roles[role], dict) else stop(f"{role}: not a set of named lines")
        e["role"], e["name"] = role, role
        if e.get("model") not in mt.MODELS:
            stop(f"{role}: the model is not one of {', '.join(mt.MODELS)}")
        if e.get("effort") not in mt.EFFORTS:
            stop(f"{role}: effort is low, medium or high, never above high")
        for name, low, high in (("cap_cents", 1, 2000), ("minutes", 1, 120)):
            v = e.get(name)
            if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
                stop(f"{role}: {name} is a whole number from {low} to {high}")
        entries.append(e)
    size = entries[2].setdefault("batch", 20)
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= 40:
        stop("second: batch, the records one session reads, is a whole number from 1 to 40")
    look = dict(entries[2], name="look", **plan["look"]) if isinstance(plan.get("look"), dict) \
        else stop("the plan names under look the model that reads a change of a shared rule file once more")
    if look["model"] not in mt.MODELS or look["effort"] not in mt.EFFORTS or not _whole(look["cap_cents"], 1, 2000) \
            or not _whole(look["minutes"], 1, 120):
        stop("look: its model, its effort (never above high) or its cap is not one the plan may name")
    entries.append(look)
    for name, low, high in (("max_characters", 1000, 2_000_000), ("month_cap_cents", 1, 100_000)):
        v = plan.get(name)
        if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
            stop(f"{name} is a whole number from {low} to {high}")
    queue = plan.get("queue", {"max_characters": 0, "keep_per_day_cents": 0})
    if not isinstance(queue, dict) or not _whole(queue.get("max_characters"), 0, 2_000_000) \
            or not _whole(queue.get("keep_per_day_cents"), 0, 7500):
        stop("queue: max_characters and keep_per_day_cents are whole numbers")
    if not isinstance(plan.get("start_day"), str) or not DAY_NAME.fullmatch(plan["start_day"]):
        stop("start_day is a date written 2026-12-22")
    if plan.get("carry_write") is not False:
        stop("carry_write stays false until the owner has seen the first runs")
    if sum(e["cap_cents"] for e in entries) > plan["month_cap_cents"]:
        stop("one run's caps pass the month's cap")
    return entries


# ------------------------------------------------------------------ the queue

def runs_of(day_dir):
    """The earlier runs on a day's items, newest last: each run folder's started.json and result.json."""
    root = os.path.join(day_dir, "watch")
    out = []
    if os.path.isdir(root):
        for name in sorted(os.listdir(root)):
            started = _load(os.path.join(root, name, "started.json"))
            if isinstance(started, dict):
                out.append((name, started, _load(os.path.join(root, name, "result.json"))))
    return out


def history(data):
    """What earlier runs did with each item and link: ({key: done}, {key: tries}).

    A key is ("item", day, number) or ("link", name). It is done when a run that went through its steps had a
    reader that wrote about it (a finding, or its main point). Every run whose reader read something and that
    left a key it was sent not done adds one try to that key: a run stopped from outside, or a reader that
    stopped before it reached the item. After TRIES tries a key is not sent again, and the run that reaches
    that says so in its problem report."""
    done, tries = set(), {}
    root = os.path.join(data, "days")
    for day in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        for _, started, result in runs_of(os.path.join(root, day)):
            # A run counts once its reader started: one stopped during the reader is a try too.
            if not isinstance(result, dict) or not (result.get("reader_read") or "reader" in (result.get("ends") or {})):
                continue
            keys = {i: ("item", started.get("day"), i) for i in started.get("items", []) if isinstance(i, str)}
            keys.update({f"L{n:02d}": ("link", name) for n, name in enumerate(started.get("links", []), 1)
                         if isinstance(name, str)})
            covered = result.get("covered")
            if not result.get("reader_read"):        # no findings file: nothing was read, the run is a try only
                covered = set()
            else:
                covered = set(keys) if not isinstance(covered, list) else {c for c in covered if c in keys}
            for number, key in keys.items():
                if result.get("ran_to_end") and number in covered:
                    done.add(key)
                elif key not in done:
                    tries[key] = tries.get(key, 0) + 1
    return done, tries


def finished_keys(data):
    """The keys no run sends again: done, or tried TRIES times."""
    done, tries = history(data)
    return done | {k for k, n in tries.items() if n >= TRIES}


def waiting_links(data, finished=None):
    """The owner's links that wait for the reader, by folder name."""
    finished = finished_keys(data) if finished is None else finished
    root = os.path.join(data, "links")
    out = []
    if os.path.isdir(root):
        for day in sorted(n for n in os.listdir(root) if DAY_NAME.fullmatch(n)):
            for name in sorted(os.listdir(os.path.join(root, day))):
                link = _load(os.path.join(root, day, name, "link.json"))
                if LINK_NAME.fullmatch(name) and isinstance(link, dict) and link.get("state") == WAITING \
                        and ("link", f"{day}/{name}") not in finished \
                        and os.path.isfile(os.path.join(root, day, name, "page.md")):
                    out.append((f"{day}/{name}", link))
    return out


GIVEN_UP = "given-up.json"   # at the private repository's root: every key given up, so each is told once


def newly_given_up(data):
    """Keys that reached TRIES without being read and that no run has told yet. Writes them down as told,
    and marks such a link given_up in its own file."""
    done, tries = history(data)
    told = _load(os.path.join(data, GIVEN_UP)) or []
    new = sorted(k for k, n in tries.items() if n >= TRIES and k not in done and list(k) not in told)
    if new:
        _dump(os.path.join(data, GIVEN_UP), told + [list(k) for k in new])
        for k in new:
            if k[0] == "link":
                path = os.path.join(data, "links", k[1], "link.json")
                link = _load(path)
                if isinstance(link, dict):
                    _dump(path, dict(link, state="given_up"))
    return new


def worth_of(url, table):
    """1, 2 or 3: how likely a page is to touch how the owner builds (run/worth.json). Without a table, 2."""
    for pattern, number in (table or {}).get("pages", []):
        if re.search(pattern, url or ""):
            return number
    return 2


def queued(item, table):
    """An item that waits until nothing newer does: set aside by hand, or a page of the third kind."""
    return bool(item.get("queued")) or worth_of(item.get("url"), table) >= 3


def next_part(data, start_day, max_characters, table=None, queue_characters=None):
    """What the next run reads: the oldest day from start_day with items no reader has read, plus the owner's
    links. Returns (day, [items of that day], [links]); the day is None when only links wait.

    The pages most likely to matter come first. The queue (`queued`) is touched only when no other item and no
    link waits, the newest day's first, and at most queue_characters of it."""
    days_root = os.path.join(data, "days")
    finished = finished_keys(data)
    links = waiting_links(data, finished)
    day_found, items, later = None, [], None
    if os.path.isdir(days_root):
        for day in sorted(n for n in os.listdir(days_root) if DAY_NAME.fullmatch(n) and n >= start_day):
            index = _load(os.path.join(days_root, day, "day", "index.json"))
            if not isinstance(index, dict) or not isinstance(index.get("items"), list):
                continue
            left = [i for i in index["items"] if isinstance(i, dict) and ("item", day, i.get("item")) not in finished]
            now = [i for i in left if not queued(i, table)]
            if now:
                day_found, items = day, now
                break
            if left:
                later = (day, left)                  # the newest such day stays
    room = max_characters
    if not items and not links and later:
        day_found, items = later
        room = max_characters if queue_characters is None else queue_characters
    items = sorted(items, key=lambda i: worth_of(i.get("url"), table))       # equal ones keep the day's order
    chosen_links = []
    for name, link in links:               # the owner's own links come first
        size = os.path.getsize(os.path.join(data, "links", name, "page.md"))
        if chosen_links and size > room:
            break
        chosen_links.append((name, link))
        room -= size
    chosen = []
    for item in items:
        size = int(item.get("characters") or 0)
        if (chosen or chosen_links) and size > room:
            break
        chosen.append(item)
        room -= size
    chosen.sort(key=lambda i: str(i.get("item")))    # the reader's findings follow the items' order
    return (day_found if chosen else None), chosen, chosen_links


# ------------------------------------------------------------------ money

def month_spent(data, month):
    """Cents this month's earlier runs cost. A role that started with no known cost counts its whole cap, and a
    run with no result.json counts every cap; a role that never started counts nothing."""
    total = 0
    root = os.path.join(data, "days")
    folders = [os.path.join(root, d) for d in sorted(os.listdir(root))] if os.path.isdir(root) else []
    for day_dir in folders:
        for name, started, result in runs_of(day_dir):
            if not name.startswith(month):
                continue
            caps = started.get("caps", {}) if isinstance(started.get("caps"), dict) else {}
            if not isinstance(result, dict):        # no result: the run may have spent every cap
                total += sum(c for c in caps.values() if isinstance(c, int))
                continue
            costs = result.get("costs") if isinstance(result.get("costs"), dict) else {}
            ends = result.get("ends") if isinstance(result.get("ends"), dict) else {}
            for role, cap in caps.items():
                if role not in ends:                # the role never started: nothing was spent on it
                    continue
                cost = costs.get(role)
                total += cost if isinstance(cost, int) and not isinstance(cost, bool) else cap
    return total + tests_spent(data, month)


def keep_for_the_month(stamp, per_day):
    """Cents the queue leaves alone: enough for each day of the month still to come."""
    today = datetime.date(int(stamp[:4]), int(stamp[5:7]), int(stamp[8:10]))
    after = (today.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
    return ((after - today).days - 1) * per_day


def tests_spent(data, month):
    """Cents this month's paid tests cost: every run folder under runs/<test>/, counted as the test itself does.
    The owner's monthly limit is for everything together, tests included (22 December 2026)."""
    root, mt, total = os.path.join(data, "runs"), _module("model_test"), 0
    for test in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        home = os.path.join(root, test)
        for name in sorted(os.listdir(home)) if os.path.isdir(home) else []:
            if name.startswith(month):
                total += mt.spent_in(os.path.join(home, name))
    return total


# ------------------------------------------------------------------ the part's folders

def build_day(part, day, items, links, data, part_day):
    """Write part/day/: an index of this part's items and their files. The owner's links become items L01..."""
    out = os.path.join(part, "day")
    os.makedirs(os.path.join(out, "items"), exist_ok=True)
    listed = []
    for n, (name, link) in enumerate(links, 1):
        number = f"L{n:02d}"
        file = f"day/items/{number}-link--{name.split('/')[-1][:60]}.md"
        with open(os.path.join(data, "links", name, "page.md"), encoding="utf-8") as f:
            text = f.read()
        title = " ".join(str(link.get("title") or "").split()) or name.split("/")[-1]
        why = " ".join(str(link.get("why") or "").split())
        head = [f"Item: {number}", "Source: a link the owner gave", f"URL: {link.get('link', '')}",
                f"Title: {title}", "Page date: none", "Change: new page"] + \
               ([f"Why the owner gave it: {why}"] if why else [])
        with open(os.path.join(part, file), "w", encoding="utf-8") as f:
            f.write("\n".join(head) + "\n\n----\n\n" + text)
        listed.append({"item": number, "file": file, "source": "a link the owner gave", "url": link.get("link", ""),
                       "title": title, "why": why, "page_date": "none", "change": "new page",
                       "characters": len(text), "link": name})
    for item in items:
        src = os.path.join(data, "days", day, item["file"])
        shutil.copyfile(src, os.path.join(part, item["file"]))
        listed.append(item)
    _dump(os.path.join(out, "index.json"), {"day": part_day, "items": listed})
    return listed


def role_folder(part, role, extra):
    """The folder whose content becomes the branch day/<role>: only what that role reads."""
    folder = os.path.join(part, "for-" + role)
    shutil.copytree(os.path.join(part, "day"), os.path.join(folder, "day"))
    if role != "reader":
        shutil.copytree(os.path.join(part, "places"), os.path.join(folder, "places"))
    for rel, data in extra.items():
        _dump(os.path.join(folder, rel), data)
    return folder


def accepted_only(listed, check, key):
    accepted = set(check.get("accepted") or [])
    return [x for x in listed if isinstance(x, dict) and x.get(key) in accepted]


# ------------------------------------------------------------------ the judge's records

def judged(outputs, findings_doc, snap, checks):
    """The judge's record files, by the name each finding's record has, and what checks.py says of them.

    A corrected record (again-record-F01.json) takes the place of a record that was refused or never written, and
    never of one that held. Returns (files, records, check, filing, the findings a record was missing for at
    first)"""
    def read(prefix):
        names = sorted(os.listdir(outputs)) if os.path.isdir(outputs) else []
        return {n[len(prefix):]: _load(os.path.join(outputs, n)) for n in names
                if n.startswith(prefix) and RECORD_FILE.fullmatch(n[len(prefix):])}

    def check(docs):
        records, filing = checks.join_record_files(docs, findings_doc)
        return records, checks.check_records(records, findings_doc, snap), filing

    docs, corrected = read(""), read(AGAIN)
    records, found, filing = check(docs)
    held = set(found.get("accepted") or [])
    open_ids = [f["id"] for f in findings_doc["findings"] if f["id"] not in held]
    better = {n: d for n, d in corrected.items() if isinstance(d, dict) and d.get("finding") in open_ids
              and n == f"record-{d['finding']}.json"}
    if better:
        kept = {}
        for name, doc in docs.items():
            whose = doc.get("finding") if isinstance(doc, dict) else None
            if whose in held:       # it held under another finding's name: it stays, and carry.py never reads it
                kept[f"misfiled-{name}" if name in better else name] = doc
            elif name not in better and f"record-{whose}.json" not in better:
                kept[name] = doc
        docs = dict(kept, **better)
        records, found, filing = check(docs)
    return docs, records, found, filing, open_ids


def what_was_refused(findings_doc, snap, checks):
    """The function that reads the judge's files and returns the message that asks for what does not hold."""
    def again(outputs):
        docs, _, found, filing, open_ids = judged(outputs, findings_doc, snap, checks)
        if not open_ids:
            return None
        said = {i: [f"  - record-{i}.json is not valid JSON, so nothing in it could be read (look for a quote mark "
                    "inside a text without a backslash before it)"] if docs.get(f"record-{i}.json", "") is None else []
                for i in open_ids}
        for p in (found.get("problems") or []) + filing:
            if p.get("id") in said:
                line = f"  - {p.get('line', 'file')}: {p.get('say', p.get('code'))}"
                if line not in said[p["id"]]:
                    said[p["id"]].append(line)
        parts = [f"- {i}, to write in {_module('model_test').OUTPUTS}/{AGAIN}record-{i}.json:\n"
                 + ("\n".join(said[i]) or "  - it has no record") for i in open_ids]
        return ("A program checked your records. It refused the ones below, or found none for the finding, and what "
                "it refuses is lost. Write each of them once more, whole, with every line your instructions name, "
                "in a new file under the name given here. Leave the files you wrote before as they are, and write "
                "nothing for the findings that are not listed.\n\nPut right what the program names, and open the "
                "file again where a quote or a line number did not hold. Keep your judgement unless what you find "
                "there changes it: do not pick another outcome only to pass the check.\n\n" + "\n".join(parts))
    return again


# ------------------------------------------------------------------ one run

def run_part(ctx, run_role, result=None):
    """Run the three roles on the part in ctx["part"]. `run_role(entry, folder, out_dir, again)` runs one session
    on the folder's content and returns its facts (files in out_dir/outputs); `again`, for the judge only, reads
    those files and returns the one more message the session is sent, or None. Fills and returns `result`, and
    writes it to out/result.json before and after every session, so that what a run spent is known even when
    it stops. Its items count as read only when the run went through its steps (`ran_to_end`)."""
    checks, carry = _module("checks"), ctx["carry"]
    part, out, entries = ctx["part"], ctx["out"], {e["name"]: e for e in ctx["entries"]}
    if result is None:
        result = {}
    result.update({"costs": {}, "ends": {}, "counts": {}, "problems": list(result.get("problems") or []), "reader_read": False, "ran_to_end": False,
                   "covered": []})
    try:
        _run_roles(ctx, run_role, result, checks, carry, part, out, entries)
        # The run went through its steps: the items its reader wrote about are read (history). A session that ended early is in
        # the problem report with what it left undone; sending the items again would repeat what did hold.
        result["ran_to_end"] = True
    finally:
        _dump(os.path.join(out, "result.json"), result)
    return result


def _run_roles(ctx, run_role, result, checks, carry, part, out, entries):

    def session(role, folder, again=None):
        result["ends"][role] = "starting"        # counted against the month's cap from here on
        _dump(os.path.join(out, "result.json"), result)
        facts = run_role(entries[role], folder, os.path.join(out, role), again)
        result["ends"][role] = facts.get("end")
        if facts.get("cost_cents") is not None:
            result["costs"][role] = facts["cost_cents"]
        if facts.get("end") not in ("end_turn",):
            result["problems"].append(f"the {role} ended {facts.get('end')}")
        _dump(os.path.join(out, "result.json"), result)
        return os.path.join(out, role, "outputs")

    snap = checks.Snapshot(part)
    outputs = session("reader", role_folder(part, "reader", {}))
    findings_doc = _load(os.path.join(outputs, "findings.json"))
    if not isinstance(findings_doc, dict):
        result["problems"].append("the reader wrote no findings file that can be read")
        return result
    result["reader_read"] = True
    # The items the reader wrote a finding for: an item it stopped before is not read, and comes again (history).
    result["covered"] = sorted({f.get("item") for f in findings_doc.get("findings") or [] if isinstance(f, dict)
                                and isinstance(f.get("item"), str)})
    _dump(os.path.join(out, "result.json"), result)
    check = checks.check_findings(findings_doc, snap)
    _dump(os.path.join(out, "reader", "checked.json"), check)
    findings = accepted_only(findings_doc.get("findings") or [], check, "id")
    result["counts"]["findings"] = [len(findings), len(findings_doc.get("findings") or [])]
    if not findings:
        result["problems"].append("no finding of the reader held")
        return result
    judge_findings = {"day": findings_doc.get("day"), "items": findings_doc.get("items", []), "findings": findings}
    outputs = session("judge", role_folder(part, "judge", {"findings/findings.json": judge_findings}),
                      what_was_refused(judge_findings, snap, checks))
    docs, records, check, filing, open_ids = judged(outputs, judge_findings, snap, checks)
    _dump(os.path.join(out, "judge", "checked.json"), dict(check, filing=filing))
    records = accepted_only(records, check, "finding")
    result["counts"]["records"] = [len(records), len(findings)]
    if open_ids:
        result["counts"]["corrected"] = [len({r["finding"] for r in records} & set(open_ids)), len(open_ids)]
    if len(records) < len(findings):
        result["problems"].append(f"{len(findings) - len(records)} findings have no record that held; they are "
                                  "in the run's folder and are not judged again")
    if not records:
        result["problems"].append("no record of the judge held")
        return result
    sr = _module("second_reading")

    def read_again(name, wanted, size):
        result["ends"][name] = "starting"        # its whole cap counts until the last of its sessions has ended
        _dump(os.path.join(out, "result.json"), result)
        good, facts, problems = sr.read_again(part, out, wanted, findings, entries[name], run_role, snap, checks, size,
                                              _module("model_test").OUTPUTS, name)
        result["ends"][name], result["costs"][name] = facts["end"], facts["cost_cents"]
        result["counts"][name + "_sessions"] = [facts["sessions"], facts["asked_again"]]
        result["problems"] += problems
        _dump(os.path.join(out, "result.json"), result)
        return good

    verdicts = read_again("second", records, entries["second"]["batch"])
    result["counts"]["verdicts"] = [len(verdicts), len(records)]
    if len(verdicts) < len(records):
        result["problems"].append(f"{len(records) - len(verdicts)} records have no verdict that held, so carry.py "
                                  "holds them")
    looked_at = sr.for_the_look(records, verdicts)
    if looked_at:
        look = read_again("look", looked_at, entries["second"]["batch"])
        result["counts"]["look"] = [sum(v["verdict"] == "stands" for v in look), len(looked_at)]
        verdicts = sr.after_the_look(verdicts, looked_at, look)
    lines = owner_lines(records, verdicts, ctx.get("today"))
    result["outcomes"] = {}
    for line in lines:
        result["outcomes"][line["outcome"]] = result["outcomes"].get(line["outcome"], 0) + 1
    disagreed = sum(line["second_reader"] == "wrong" for line in lines)
    if disagreed:
        result["counts"]["disagreed"] = disagreed
    # carry.py decides by its fixed rules; with carry_write false it changes nothing.
    # Each accepted record keeps the name of the file the judge wrote it in, so that carry.py sees a record
    # filed under another finding's name and holds it with that reason.
    accepted_dir = os.path.join(out, "accepted")
    for name, doc in docs.items():
        if any(doc is r for r in records):
            _dump(os.path.join(accepted_dir, name), doc)
    _dump(os.path.join(out, "accepted-findings.json"), judge_findings)
    _dump(os.path.join(out, "accepted-verdicts.json"), {"verdicts": verdicts})
    report = carry(part, os.path.join(out, "accepted-findings.json"), accepted_dir,
                   os.path.join(out, "accepted-verdicts.json"), os.path.join(out, "carry.json"))
    result["counts"]["carry"] = report
    if report.get("error"):
        result["problems"].append(report["error"])
    _dump(os.path.join(out, "for-the-owner.json"), lines)
    return result


LOOK_AGAIN_DAYS = 7


def owner_lines(records, verdicts, today=None):
    """The lines for the owner's morning message: each record's own sentence, with the second reader's word.

    When the two disagree neither is taken as right: the line says "look again later", with both reasons, the
    outcome each wanted and the day to look again. A date to act by is kept, disputed or not: it would pass."""
    said = {v["finding"]: v for v in verdicts}
    day = datetime.date.fromisoformat(today) if today else datetime.datetime.now(datetime.timezone.utc).date()
    lines = []
    for r in records:
        v = said.get(r["finding"], {})
        line = {"finding": r["finding"], "outcome": r["outcome"], "second_reader": v.get("verdict", "no verdict"),
                "line": r.get("line_for_owner", "")}
        dated = r["outcome"] == "do_by_a_date"
        if dated:
            line["by_date"] = r.get("by_date", "")
        if v.get("verdict") == "wrong":
            line.update(outcome=r["outcome"] if dated else "look_again_later", judge_outcome=r["outcome"], judge_reason=r.get("reason", ""),
                        second_outcome=v.get("should_be", ""), second_reason=v.get("what_is_wrong", ""),
                        look_again_on=(day + datetime.timedelta(days=LOOK_AGAIN_DAYS)).isoformat())
        lines.append(line)
    return lines


def public_summary(result, started):
    """What the public log may show: counts and cents."""
    c = result.get("counts", {})
    parts = [f"items {len(started['items'])} of day {started['day'] or 'none'}, links {len(started['links'])}"]
    for name in ("findings", "records", "verdicts"):
        if name in c:
            parts.append(f"{name} accepted {c[name][0]} of {c[name][1]}")
    if "corrected" in c:
        parts.append(f"records refused at first and then put right {c['corrected'][0]} of {c['corrected'][1]}")
    if "second_sessions" in c:
        parts.append(f"second readings {c['second_sessions'][0]}, sent back once {c['second_sessions'][1]}")
    if "look" in c:
        parts.append(f"changes of a shared rule let stand by the last look {c['look'][0]} of {c['look'][1]}")
    if "disagreed" in c:
        parts.append(f"records the two readers disagree on {c['disagreed']}")
    if result.get("outcomes"):
        parts.append("outcomes " + ", ".join(f"{k} {v}" for k, v in sorted(result["outcomes"].items())))
    known = sum(result["costs"].values())
    parts.append(f"cost {known} cents known ({len(result['costs'])} of {len(result['ends'])} sessions)")
    return "daily: " + "; ".join(parts)


def problem_report(result):
    if not result["problems"]:
        return "Problem report: none"
    again = result.get("come_again")
    again = f" {again} of the part's items and links come again next run." if again else ""
    return "Problem report: " + "; ".join(result["problems"]) + ". What the run wrote is kept in the private " \
        "repository." + again


# ------------------------------------------------------------------ the real sessions

def push_branch(data, role, folder, prefix="day/"):
    """Make the private repository's branch day/<role> hold exactly the folder's content."""
    env = dict(os.environ, GIT_INDEX_FILE=os.path.join(os.path.dirname(folder), f"index-{role}"))
    git = ["git", "-C", data]
    subprocess.run(git + ["--work-tree", folder, "add", "--all", "."], env=env, check=True, capture_output=True)
    tree = subprocess.run(git + ["write-tree"], env=env, check=True, capture_output=True, text=True).stdout.strip()
    me = ["-c", "user.name=github-actions[bot]", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]
    commit = subprocess.run(git + me + ["commit-tree", tree, "-m", f"AI watch: the {role}'s material"],
                            check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(git + ["push", "--quiet", "--force", "origin", f"{commit}:refs/heads/{prefix}{role}"],
                   check=True, capture_output=True)


def real_runner(client, ids, data, repo_url, token, secrets, prefix="day/", test="daily"):
    mt = _module("model_test")

    def run_role(entry, folder, out_dir, again=None):
        try:
            push_branch(data, entry["role"], folder, prefix)
        except (OSError, subprocess.CalledProcessError) as error:
            return {"end": f"could not run (its branch could not be pushed, {type(error).__name__})",
                    "cost_cents": None, "files": []}
        request = mt.session_request(entry, ids, test, repo_url, token, branch=prefix + entry["role"],
                                     kickoff=KICKOFF[entry["role"]].format(mount=mt.MOUNT))
        try:
            facts = mt.run_session(client, entry, request, out_dir, secrets, again=again)
        except (Exception, SystemExit) as error:
            started = os.path.exists(os.path.join(out_dir, "session-id.txt"))
            facts = {"end": "lost_contact" if started else f"could not run ({type(error).__name__})",
                     "cost_cents": None, "files": []}
        print(mt.public_line(dict(facts, name=entry["name"], cap_cents=entry["cap_cents"])), flush=True)
        return facts
    return run_role


def real_carry(master):
    def carry(snapshot, findings, records, verdicts, report):
        code = subprocess.run([sys.executable, os.path.join(HERE, "carry.py"), "--master", master, "--snapshot",
                               snapshot, "--findings", findings, "--records", records, "--verdicts", verdicts,
                               "--report", report], capture_output=True, text=True)
        doc = _load(report)
        if code.returncode != 0 or not isinstance(doc, dict):
            print("carried: could not be worked out", flush=True)
            _dump(report + ".stopped.json", {"code": code.returncode, "said": code.stderr[-4000:]})
            return {"error": "carry.py stopped, so nothing was sorted into carried, held or for threads"}
        print(code.stdout.strip(), flush=True)
        return {k: len(doc.get(k) or []) for k in ("carried", "held", "for_threads")}
    return carry


def report_given_up(gone):
    """The problem report of a run that starts no session. Returns its exit code."""
    print(f"Problem report: {len(gone)} items and links were given up after {TRIES} runs left them unread "
          f"(listed in {GIVEN_UP})." if gone else "Problem report: none")
    return 3 if gone else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    for name in ("--plan", "--data", "--master"):
        ap.add_argument(name, required=True)
    for name in ("--lock", "--repo-url", "--run"):
        ap.add_argument(name)
    ap.add_argument("--today", default=datetime.datetime.now(datetime.timezone.utc).date().isoformat())
    ap.add_argument("--reserve-only", action="store_true",
                    help="choose the part and set its caps aside; the sessions run in a second call with --run")
    args = ap.parse_args(argv)
    plan = _load(args.plan)
    entries = read_plan(plan)
    caps = {e["name"]: e["cap_cents"] for e in entries}

    if args.reserve_only:
        gone = newly_given_up(args.data)
        if gone:
            print(f"daily: {len(gone)} items and links were left unread by {TRIES} runs and are not sent again "
                  f"(listed in {GIVEN_UP})")
        table = _load(os.path.join(os.path.dirname(os.path.abspath(args.plan)), "worth.json"))
        queue = plan.get("queue") or {"max_characters": 0, "keep_per_day_cents": 0}
        day, items, links = next_part(args.data, plan["start_day"], plan["max_characters"], table,
                                      queue["max_characters"])
        from_queue = bool(items) and not links and all(queued(i, table) for i in items)
        if not items and not links:
            print("daily: nothing waits for the reader")
            return report_given_up(gone)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H%M%SZ")
        spent = month_spent(args.data, stamp[:7])
        if from_queue:
            kept = keep_for_the_month(stamp, queue["keep_per_day_cents"])
            if not queue["max_characters"] or spent + sum(caps.values()) + kept > plan["month_cap_cents"]:
                print(f"daily: nothing waits for the reader but the queue, and {kept} cents of what is left are kept "
                      "for the month's other mornings")
                return report_given_up(gone)
        if spent + sum(caps.values()) > plan["month_cap_cents"]:
            print(f"daily: this month's runs cost {spent} cents; this run's caps would pass the month's cap")
            print("Problem report: the month's cap is reached, so nothing was read; the queue waits for next month "
                  "or a higher cap in run/daily.json.")
            return 3
        home = os.path.join(args.data, "days", day or args.today, "watch", stamp)
        _dump(os.path.join(home, "started.json"), {"day": day, "items": [i["item"] for i in items],
                                                   "links": [n for n, _ in links], "caps": caps,
                                                   "given_up_before": [list(k) for k in gone],
                                                   "month_spent_before": spent})
        print(f"daily: run {stamp}: {len(items)} items of day {day or 'none'}, {len(links)} links; caps "
              f"{sum(caps.values())} cents; this month before it {spent} cents")
        print(os.path.relpath(home, args.data))
        return 0

    if not (args.run and args.lock and args.repo_url):
        stop("a run needs --run (the folder --reserve-only printed), --lock and --repo-url")
    home = os.path.join(args.data, args.run)
    started = _load(os.path.join(home, "started.json"))
    if not isinstance(started, dict):
        stop("the run's started.json is missing")
    token, api_key = os.environ.get("AI_WATCG_GITHUB_TOKEN", ""), os.environ.get("ANTHROPIC_API_KEY", "")
    if not token or not api_key:
        stop("one of the two keys is not in the environment")
    index = _load(os.path.join(args.data, "days", started["day"], "day", "index.json")) if started["day"] else {}
    items = [i for i in (index or {}).get("items", []) if i.get("item") in started["items"]]
    links = [(n, _load(os.path.join(args.data, "links", n, "link.json"))) for n in started["links"]]
    work = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "ai-watch-part")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    build_day(work, started["day"], items, links, args.data, started["day"] or args.today)
    snapshot = _module("snapshot")
    try:
        snapshot.build(args.master, os.path.join(args.data, "places-kept"), os.path.join(work, "places"), args.today)
    except snapshot.Broken as error:
        _dump(os.path.join(home, "result.json"), {"costs": {}, "ends": {}, "problems": [f"snapshot: {error}"]})
        print(f"daily: the snapshot stopped: {error}")
        print("Problem report: the snapshot of the rule files is not whole, so no session started.")
        return 3
    mt = _module("model_test")
    with open(args.lock, encoding="utf-8") as f:
        ids = mt.ids_from_lock(json.load(f))
    import anthropic
    client = anthropic.Anthropic(max_retries=5)
    ctx = {"part": work, "out": home, "entries": entries, "carry": real_carry(args.master),
           "today": args.today}
    result = {}
    try:                            # what the watch remembers, written from the repository before every run
        memory, counts = _module("remember").prepare(client, args.data)
        for entry in entries:
            entry["memory"] = memory.get(entry["role"], [])
        result["memory"] = counts
        print("memory: " + ", ".join(f"{name} {n} files, {w} written" for name, (n, w) in counts.items()), flush=True)
    except Exception as error:      # a morning without its memory is still read, and says so
        result["problems"] = [f"the memory stores could not be brought up to date ({type(error).__name__}), so the "
                              "agents worked without them"]
    try:
        run_part(ctx, real_runner(client, ids, args.data, args.repo_url, token, [token, api_key]), result)
    except Exception as error:      # what was read so far is kept; the stop is said in the problem report
        result.setdefault("problems", []).append(f"the run stopped ({type(error).__name__})")
        result.setdefault("costs", {}), result.setdefault("ends", {}), result.setdefault("reader_read", False)
    _dump(os.path.join(home, "result.json"), result)
    sent = [("item", started["day"], i) for i in started["items"]] + [("link", n) for n in started["links"]]
    if started.get("given_up_before"):
        result["problems"].append(f"{len(started['given_up_before'])} items and links were given up before this "
                                  f"run, after {TRIES} runs left them unread (listed in {GIVEN_UP})")
    done, _ = history(args.data)
    left = [k for k in sent if k not in done]
    gone = newly_given_up(args.data)
    result["come_again"], result["given_up"] = len([k for k in left if k not in gone]), len(gone)
    if result["come_again"]:
        result["problems"].append(f"{result['come_again']} of the part's items and links were not written about")
    if gone:
        result["problems"].append(f"{len(gone)} of the part's items and links were left unread by {TRIES} runs "
                                  f"and are not sent again (listed in {GIVEN_UP})")
    for name, link in links:
        path = os.path.join(args.data, "links", name, "link.json")
        link = _load(path)
        if isinstance(link, dict):
            state = "read" if ("link", name) in done else link.get("state", WAITING)
            _dump(path, dict(link, state=state, last_run=os.path.relpath(home, args.data)))
    _dump(os.path.join(home, "result.json"), result)
    print(public_summary(result, started), flush=True)
    print(problem_report(result), flush=True)
    return 3 if result["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
