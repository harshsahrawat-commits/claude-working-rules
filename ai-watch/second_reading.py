"""Has the judge's records read a second time, a small batch to a session, and keeps only the verdicts that hold.

One session with 93 records said "stands" to all of them in two sentences and opened 9 of 123 pages (22 December
2026); one with 20 records checked each. So the records go in batches, each session gets only its own records'
pages, and checks.py refuses a verdict that quotes nothing, repeats another's words or is about a page the session
never opened. What it refuses is told to the session once, inside the same cap, as with the judge's records.

A record that would change a shared rule file and stands may be read once more by a stronger model (`look` in
run/daily.json). Used by daily.py for the morning's run and by trial.py. Tests: ai-watch/test_second_reading.py.
"""
import json
import os
import shutil

VERDICTS, CORRECTED = "verdicts.json", "again-verdicts.json"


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


def batches(records, item_of, size):
    """The records in groups of at most `size`, with the records of one page side by side."""
    order = {}
    for r in records:
        order.setdefault(item_of.get(r["finding"]), []).append(r)
    ordered = [r for group in order.values() for r in group]
    # Even groups: 21 records are 11 and 10, not 20 and 1.
    count = max(1, -(-len(ordered) // size))
    share, more = divmod(len(ordered), count)
    out, at = [], 0
    for n in range(count):
        end = at + share + (n < more)
        out.append(ordered[at:end])
        at = end
    return out


def batch_folder(part, folder, records, item_of):
    """What one session sees: its records, their pages and the places."""
    shutil.rmtree(folder, ignore_errors=True)
    index = _load(os.path.join(part, "day", "index.json")) or {}
    wanted = {item_of.get(r["finding"]) for r in records}
    items = [i for i in index.get("items") or [] if isinstance(i, dict) and i.get("item") in wanted]
    for i in items:
        os.makedirs(os.path.dirname(os.path.join(folder, i["file"])), exist_ok=True)
        shutil.copyfile(os.path.join(part, i["file"]), os.path.join(folder, i["file"]))
    _dump(os.path.join(folder, "day", "index.json"), dict(index, items=items))
    shutil.copytree(os.path.join(part, "places"), os.path.join(folder, "places"))
    _dump(os.path.join(folder, "records", "records.json"), {"records": records})
    return folder


def unopened(events_path, records, item_of, file_of):
    """The findings whose page the session never opened, from what it did. Without that list nothing is said."""
    try:
        with open(events_path, encoding="utf-8") as f:
            events = [json.loads(line) for line in f if line.strip()]
    except (OSError, ValueError):
        return set()
    if not events:                  # the list could not be fetched: not known, which is not "opened nothing"
        return set()
    opened = [str((e.get("input") or {}).get(k) or "") for e in events
              if e.get("type") == "agent.tool_use" and e.get("name") in ("read", "grep") for k in ("file_path", "path")]
    out = set()
    for r in records:
        file = file_of.get(item_of.get(r["finding"]))
        if file and not any(p == file or p.endswith("/" + file) for p in opened):
            out.add(r["finding"])
    return out


def held(folder, records, item_of, file_of, snap, checks):
    """The verdicts of one session that hold, and what checks.py says of the others.

    A corrected verdict counts only for a record whose first verdict was refused or missing, and it can never cost
    a verdict that held its place."""
    outputs, mine = os.path.join(folder, "outputs"), {r["finding"] for r in records}
    missed = unopened(os.path.join(folder, "events.jsonl"), records, item_of, file_of)

    def read(name):
        doc = _load(os.path.join(outputs, name))
        said = doc.get("verdicts") if isinstance(doc, dict) else None
        return [v for v in said if isinstance(v, dict) and isinstance(v.get("finding"), str)] if isinstance(said, list) else []

    def check(verdicts):
        found = checks.check_verdicts({"verdicts": verdicts}, records, snap, unopened=missed)
        return found, [v for v in verdicts if v.get("finding") in mine & set(found["accepted"])]

    first = read(VERDICTS)
    found, good = check(first)
    have = {v["finding"] for v in good}
    later = [v for v in read(CORRECTED) if v["finding"] not in have]
    if later:
        again = {v["finding"] for v in later}
        found, both = check([v for v in first if v["finding"] not in again] + later)
        good += [v for v in both if v["finding"] not in have]
        found = dict(found, accepted=[v["finding"] for v in good],
                     problems=[p for p in found.get("problems") or [] if p.get("id") not in have],
                     refused=[i for i in found.get("refused") or [] if i not in have])
    return good, found


def what_was_refused(folder, records, item_of, file_of, snap, checks, outputs_name):
    """The function that returns the one more message for a session whose verdicts did not all hold."""
    def again(_):
        good, found = held(folder, records, item_of, file_of, snap, checks)
        have = {v["finding"] for v in good}
        open_ids = [r["finding"] for r in records if r["finding"] not in have]
        if not open_ids:
            return None
        said = {i: [] for i in open_ids}
        for p in found.get("problems") or []:
            if p.get("id") in said:
                line = f"  - {p.get('line')}: {p.get('say', p.get('code'))}"
                if line not in said[p["id"]]:
                    said[p["id"]].append(line)
        parts = [f"- {i}\n" + ("\n".join(said[i]) or "  - it has no verdict that could be read") for i in open_ids]
        return ("A program checked your verdicts. It refused the ones below, or found none for the record, and what it "
                f"refuses is lost. Do the check of each of these records now: open its page and the files, then write "
                f"these verdicts, and no others, whole, in a new file {outputs_name}/{CORRECTED} with the same shape. "
                "Leave the file you wrote before as it is. A verdict may change when what you open says so; never pick "
                "one only to pass the program.\n\n" + "\n".join(parts))
    return again


def read_again(part, out, records, findings, entry, run_role, snap, checks, size, outputs_name, name="second"):
    """Run the sessions. Returns (verdicts that hold, {end, cost_cents, sessions, asked_again}, problems)."""
    item_of = {f.get("id"): f.get("item") for f in findings}
    index = _load(os.path.join(part, "day", "index.json")) or {}
    file_of = {i.get("item"): i.get("file") for i in index.get("items") or [] if isinstance(i, dict)}
    groups = batches(records, item_of, size)
    left, verdicts, checked, facts_of, problems = entry["cap_cents"], [], [], [], []
    for n, group in enumerate(groups, 1):
        cap = left // (len(groups) - n + 1)
        if cap < 1:
            problems.append(f"the {name} reading's cap was used up before batch {n} of {len(groups)}")
            break
        home = os.path.join(out, name, f"batch-{n:02d}")
        folder = batch_folder(part, os.path.join(part, f"for-{name}"), group, item_of)
        facts = run_role(dict(entry, name=f"{name}-{n:02d}", cap_cents=cap), folder, home,
                         what_was_refused(home, group, item_of, file_of, snap, checks, outputs_name))
        cost = facts.get("cost_cents")
        left -= cap if cost is None else cost
        good, found = held(home, group, item_of, file_of, snap, checks)
        _dump(os.path.join(home, "checked.json"), found)
        verdicts += good
        facts_of.append(facts)
        checked.append({"batch": n, "records": len(group), "held": len(good), "end": facts.get("end")})
        if facts.get("end") != "end_turn":
            problems.append(f"batch {n} of the {name} reading ended {facts.get('end')}")
    order = {r["finding"]: n for n, r in enumerate(records)}
    verdicts.sort(key=lambda v: order[v["finding"]])
    _dump(os.path.join(out, name, "checked.json"), {"batches": checked, "accepted": [v["finding"] for v in verdicts]})
    bad = [f.get("end") for f in facts_of if f.get("end") != "end_turn"]
    return verdicts, {"end": bad[0] if bad else "end_turn", "cost_cents": entry["cap_cents"] - left,
                      "sessions": len(facts_of), "asked_again": sum(bool(f.get("asked_again")) for f in facts_of)}, problems


def for_the_look(records, verdicts):
    """The records a stronger model reads before anything of them may be carried: they change a shared rule file
    and the second reader let them stand."""
    stands = {v["finding"] for v in verdicts if v["verdict"] == "stands"}
    return [r for r in records if r["finding"] in stands
            and any(isinstance(c, dict) and c.get("route") == "master" for c in r.get("changes") or [])]


def after_the_look(verdicts, looked_at, look_verdicts):
    """The verdicts once the stronger model has spoken: its word replaces the second reader's on what it read, and a
    record it gave no word on has no verdict any more, so nothing of it is carried."""
    seen = {r["finding"] for r in looked_at}
    says = {v["finding"]: v for v in look_verdicts}
    return [v if v["finding"] not in seen else says[v["finding"]] for v in verdicts
            if v["finding"] not in seen or v["finding"] in says]
