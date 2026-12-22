"""Keeps the owner's list of what the watch found and is not settled yet, and draws the page the owner reads.

Each daily run leaves its accepted records in the private repository. A record is read once and then scrolls
out of sight, so a date to keep or a page to look at again would be forgotten. This program carries them over:

  - a finding that would change a rule, is worth trying, has a date, or must be looked at again goes on the
    list (open-list.json) and stays there until it is closed with the reason;
  - what touches a product is only told: it leaves the list by itself after a week;
  - the same thing found again joins the item already there; it does not become a second one;
  - where the second reader calls a record wrong, it is looked at again later with both reasons, whatever the
    judge said; a date the judge found stays. A record the second reader never judged says so;
  - what is not for us, or already followed, is only counted.

It changes no rule and no model runs here. It also draws findings.html, the page published for the owner.

  python3 ai-watch/open_list.py --data <private checkout>
  python3 ai-watch/open_list.py --data <...> --close <id> --how "<what settled it>" [--answer "<the owner's words>"]
  python3 ai-watch/open_list.py --data <...> --join <id> --into <id>

The public log gets counts only. Tests: ai-watch/test_open_list.py.
"""
import argparse
import datetime
import html
import json
import os
import re
import sys
import urllib.parse

RUN = re.compile(r"\d{4}-\d{2}-\d{2}T\d{6}Z(?:-\d)?")
KEPT = ("fix_now", "try_first", "do_by_a_date", "look_again_later", "told_to_you")
COUNTED = ("already_followed", "not_for_us")
TOLD_DAYS = 7
CHANGED = "the rule was changed"
MAC_READY = "the Mac has what it needs"
MAC_DAYS = 7                                    # a Mac that was shut for a few days is no trouble
AGAIN_DAYS = 7                                  # when two readers disagree, look again after a week
HERE = os.path.dirname(os.path.abspath(__file__))


class Refused(Exception):
    pass


def _json(path, otherwise):
    if not os.path.isfile(path):
        return otherwise
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _runs(data):
    """(run, its folder) of every run, oldest first."""
    out, days = [], os.path.join(data, "days")
    for day in sorted(os.listdir(days)) if os.path.isdir(days) else []:
        watch = os.path.join(days, day, "watch")
        out += [(run, os.path.join(watch, run)) for run in (os.listdir(watch) if os.path.isdir(watch) else [])
                if RUN.fullmatch(run)]
    return sorted(out)


def _found(run, folder):
    """The run's accepted records as items, with what the two readers say together."""
    accepted = os.path.join(folder, "accepted")
    verdicts = {v["finding"]: v for v in _json(os.path.join(folder, "accepted-verdicts.json"), {}).get("verdicts") or []}
    for name in sorted(os.listdir(accepted)) if os.path.isdir(accepted) else []:
        if not (name.startswith(("record-", "misfiled-record-")) and name.endswith(".json")):
            continue
        r = _json(os.path.join(accepted, name), {})
        verdict = verdicts.get(r["finding"])
        wrong = bool(verdict) and verdict["verdict"] != "stands"
        outcome, again, why = r["outcome"], r.get("look_again_on", ""), ""
        if wrong:
            why = f"The judge said \"{outcome.replace('_', ' ')}\": {r.get('reason') or 'no reason given'} The second reader " \
                  f"said \"{str(verdict.get('should_be') or 'wrong').replace('_', ' ')}\": {verdict.get('what_is_wrong', '')}"
            if outcome != "do_by_a_date":
                outcome = "look_again_later"
                again = again or (_day(run[:10]) + datetime.timedelta(days=AGAIN_DAYS)).isoformat()
        yield {"id": f"{run}/{r['finding']}", "what": r.get("line_for_owner", ""),
               "outcome": outcome, "url": r.get("url", ""),
               "by_date": r.get("by_date", ""), "look_again_on": again, "settles": r.get("settles", ""),
               "do": [c.get("do") or c.get("new") or "" for c in r.get("changes") or []],
               "readers_agree": not wrong, "unchecked": verdict is None, "why_not": why}


def _same(a, b):
    """The same thing found twice, as far as a program can tell for certain."""
    if a["outcome"] != b["outcome"]:
        return False
    if a["outcome"] == "look_again_later" and a["settles"]:
        return (a["settles"], a["look_again_on"]) == (b["settles"], b["look_again_on"])
    return (a["url"], a["what"], a["by_date"]) == (b["url"], b["what"], b["by_date"])


def _merge(there, one):
    """What a second item adds to the first: its work, its source and what the second reader said."""
    there["do"] += [w for w in one["do"] if w and w not in there["do"]]
    known = [there["url"], *there.setdefault("sources", [])]
    there["sources"] += [u for u in [one["url"], *one.get("sources", [])] if u and u not in known]
    there["readers_agree"] = there["readers_agree"] and one["readers_agree"]
    there["unchecked"] = bool(there.get("unchecked") and one.get("unchecked"))
    there["why_not"] = there["why_not"] or one["why_not"]


def _left(data, name):
    """What a finding asks of places the watch does not change itself: a project's own file, or the Mac."""
    run, finding = name.split("/", 1)
    report = _json(os.path.join(data, "days", run[:10], "watch", run, "carry.json"), {})
    if not report:                               # a run may stand under the day of the pages it read
        report = next((_json(os.path.join(folder, "carry.json"), {}) for r, folder in _runs(data) if r == run), {})
    return [f"{c.get('place') or c.get('file')}: {c.get('do') or c.get('new') or c.get('action')}"
            for c in report.get("for_threads") or [] if c["finding"] == finding]


def _new_enough(have, need):
    parts = lambda v: [int(n) for n in re.findall(r"\d+", v or "")]
    return bool(parts(have)) and parts(have) >= parts(need)


def _mac_quiet(items, mac, today):
    """One item while the Mac's daily facts say its rules may be old, or stop coming. It closes by itself."""
    if not mac.get("checked"):
        return                                   # the Mac helper has not sent its first facts yet
    why = ""
    if _day(mac["checked"]) + datetime.timedelta(days=MAC_DAYS) < _day(today):
        why = f"Your Mac has not reported since {mac['checked']}, so it may be working with old rules."
    elif not mac.get("rules_updated", True):
        why = "Your Mac could not fetch the latest rules from GitHub, so it may be working with old ones."
    elif mac.get("rule_file") not in ("one line", "put back"):
        why = "The rule file on your Mac does not just load local.md, so a rule change may not reach it."
    there = next((i for i in items if not i["closed"] and i["id"].startswith("mac-helper/")), None)
    if there and not why:
        there.update(closed=today, how=MAC_READY)
    elif there:
        there["what"] = why
    elif why:
        items.append({"id": f"mac-helper/{today}", "what": why, "outcome": "do_by_a_date", "url": "", "by_date": today,
                      "look_again_on": "", "settles": "", "do": ["Ask Claude to look at the Mac helper's log on the Mac."],
                      "readers_agree": True, "unchecked": False, "why_not": "", "from": [f"mac-helper/{today}"],
                      "also": [], "opened": today, "closed": "", "how": "", "answer": ""})


def update(state, data, today):
    """Read the runs not read before, close what was settled by itself, and return the new state."""
    items = state.setdefault("items", [])
    seen, counts = set(state.setdefault("runs", [])), state.setdefault("days", {})
    for run, folder in _runs(data):
        if run in seen or not os.path.isfile(os.path.join(folder, "for-the-owner.json")):
            continue                                  # a run that stopped halfway has nothing accepted to keep
        state["runs"].append(run)
        day = counts.setdefault(run[:10], {"findings": 0, "kept": 0, "already_followed": 0, "not_for_us": 0})
        for one in _found(run, folder):
            day["findings"] += 1
            if one["outcome"] in COUNTED:
                day[one["outcome"]] += 1
                continue
            if one["outcome"] not in KEPT:
                raise Refused("a record has an outcome this list does not know")
            day["kept"] += 1
            there = next((i for i in items if not i["closed"] and _same(i, one)), None)
            if there:
                there["from"].append(one["id"])
                if one["what"] != there["what"] and one["what"] not in there["also"]:
                    there["also"].append(one["what"])
                _merge(there, one)
            else:
                items.append(dict(one, **{"from": [one["id"]], "also": [], "opened": run[:10], "closed": "",
                                          "how": "", "answer": ""}))
    made = {f"{a['run']}/{a['finding']}": a for a in _json(os.path.join(data, "applied.json"), [])
            if a["state"] == "changed"}
    held = {f"{a['run']}/{a['finding']}": a["why"] for a in _json(os.path.join(data, "applied.json"), [])
            if a["state"] == "held"}
    mac = _json(os.path.join(data, "places-kept", "facts", "mac-today.json"), {})
    _mac_quiet(items, mac, today)
    for item in items:
        if item["closed"]:
            continue
        needs = item.get("mac_needs")            # versions the Mac has to have; the Mac's own daily facts show them
        if needs and all(_new_enough(mac.get(tool), version) for tool, version in needs.items()):
            item.update(closed=today, how=MAC_READY)
            continue
        item["held"] = next((held[i] for i in item["from"] if i in held), "")
        if item["outcome"] == "fix_now" and any(i in made for i in item["from"]) and not item.get("part_done"):
            left = [w for i in item["from"] for w in _left(data, i)]
            if left:
                item.update(part_done=today, do=left)
            else:
                item.update(closed=today, how=CHANGED)
        if item["outcome"] == "told_to_you" and _day(item["opened"]) + datetime.timedelta(days=TOLD_DAYS) < _day(today):
            item.update(closed=today, how="told")
    state["updated"] = today
    return state


def _one(state, name):
    for item in state.get("items", []):
        if item["id"] == name and not item["closed"]:
            return item
    raise Refused(f"no open item is called {name}")


def close(state, name, how, answer, today):
    if not (how or "").strip():
        raise Refused("say how it was settled")
    _one(state, name).update(closed=today, how=how.strip(), answer=(answer or "").strip())


def join(state, name, into, today):
    one, other = _one(state, name), _one(state, into)
    if one is other:
        raise Refused("an item cannot join itself")
    if [one[k] for k in ("outcome", "by_date", "look_again_on")] != [other[k] for k in ("outcome", "by_date", "look_again_on")]:
        raise Refused("the two have another date or another kind, so joining would lose one; close one with its reason")
    if one.get("mac_needs") != other.get("mac_needs"):
        raise Refused("one of the two closes by itself when the Mac has a version, so the other's work would go with it")
    other["from"] += [i for i in one["from"] if i not in other["from"]]
    other["also"] += [w for w in [one["what"], *one["also"]] if w != other["what"] and w not in other["also"]]
    if one["settles"] and one["settles"] != other["settles"]:
        other["settles"] = " ".join(w for w in (other["settles"], one["settles"]) if w)
    _merge(other, one)
    one.update(closed=today, how=f"the same as {into}")


# ---------- the page ----------

GROUPS = (("do_by_a_date", "By a date", "Something to do before a day the page names."),
          ("fix_now", "Would change a rule", "{fix_note}"),
          ("try_first", "Worth a trial", "Tried in one place first, then kept everywhere or dropped."),
          ("look_again_later", "Look again later", "Not clear or not ready yet. Each has a day to come back to it."),
          ("told_to_you", "Only your call", "It touches a product, or a rule you made for your own reason. Leaves this page after a week."))


def _day(text):
    return datetime.date.fromisoformat(text)


def _said(text):
    day = _day(text)
    return f"{day.day} {day:%B}"


def _is_day(text):
    try:
        return bool(_day(text))
    except (TypeError, ValueError):
        return False


def _source(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.netloc:
        return ""
    return f'<a href="{html.escape(url, quote=True)}">{html.escape(parts.netloc.removeprefix("www."))}</a>'


def _card(item, today, newest):
    tags = []
    if item["opened"] == newest:
        tags.append('<b class="new">new</b>')
    when = item["by_date"] if item["outcome"] == "do_by_a_date" else item["look_again_on"] if item["outcome"] == "look_again_later" else ""
    if _is_day(when):
        left = (_day(when) - _day(today)).days
        words = "by " if item["outcome"] == "do_by_a_date" else "on "
        late = left < 0 if item["outcome"] == "do_by_a_date" else left <= 0
        tags.append(f'<b class="{"late" if late else "when"}">{words}{_said(when)}{", now due" if late else ""}</b>')
    if not item["readers_agree"]:
        tags.append('<b class="late">the two readers disagree</b>')
    if item.get("unchecked"):
        tags.append("<b>not checked by the second reader</b>")
    if item.get("part_done"):
        tags.append('<b class="when">shared rule changed, the rest is still to do</b>')
    if len(item["from"]) > 1:
        tags.append(f'<b>found {len(item["from"])} times</b>')
    tags += [_source(u) for u in [item["url"], *item.get("sources", [])]]
    more = [("What would be done", w) for w in item["do"] if w] + [("Settled when", item["settles"])] \
        + [("Not made because", item.get("held", ""))] \
        + [("Why they disagree", item["why_not"])] + [("Also", w) for w in item["also"]]
    more = "".join(f"<p><i>{html.escape(k)}:</i> {html.escape(w)}</p>" for k, w in more if w)
    more = f'<details><summary aria-label="More about this">?</summary>{more}</details>' if more else ""
    return f'<li><p>{html.escape(item["what"])}</p><div class="tags">{"".join(t for t in tags if t)}</div>{more}</li>'


def page(state, today, changes=False):
    items = [i for i in state.get("items", []) if not i["closed"]]
    days = state.get("days", {})
    newest = max(days) if days else ""
    last = days.get(newest, {"findings": 0, "kept": 0, "already_followed": 0, "not_for_us": 0})
    order = lambda i: (i["by_date"] or i["look_again_on"] or "9999", i["opened"], i["id"])
    parts, tiles = [], []
    for outcome, title, note in GROUPS:
        group = sorted((i for i in items if i["outcome"] == outcome), key=order)
        tiles.append(f'<a href="#{outcome.replace("_", "-")}"><strong>{len(group)}</strong>{title}</a>')
        if group:
            note = note.format(fix_note="The watch makes these in the shared rules itself; what stays here is held or waits."
                               if changes else "Shown only: while we build and test, the watch changes nothing.")
            shown = "".join(_card(i, today, newest) for i in group)
            body = f"<ul>{shown}</ul>"
            if outcome in ("told_to_you", "look_again_later"):
                body = f'<details class="all"><summary>Show {len(group)}</summary>{body}</details>'
            parts.append(f'<section id="{outcome.replace("_", "-")}"><h2>{title}</h2><p class="soft">{note}</p>{body}</section>')
    lately = [i for i in state.get("items", []) if i["how"] == CHANGED
              and _day(i["closed"]) + datetime.timedelta(days=TOLD_DAYS) >= _day(today)]
    if lately:
        parts.insert(0, '<section id="changed"><h2>Rules it changed</h2><p class="soft">In the last week. Each can be undone alone.</p>'
                     f'<ul>{"".join(_card(i, today, "") for i in lately)}</ul></section>')
    if not parts:
        parts.append("<section><h2>Nothing is open</h2></section>")
    total = max(last["findings"], 1)
    bar = "".join(f'<span class="{c}" style="flex:{n}"></span>' for c, n in
                  (("k", last["kept"]), ("f", last["already_followed"]), ("n", last["not_for_us"])) if n)
    head = f"Read on {_said(newest)}" if newest else "Nothing read yet"
    return PAGE.format(head=head, tiles="".join(tiles), bar=bar, found=last["findings"], kept=last["kept"],
                       followed=last["already_followed"], notus=last["not_for_us"], share=round(100 * last["kept"] / total),
                       sections="".join(parts), updated=_said(today),
                       does="It may change a shared rule by itself, and shows each one here." if changes
                       else "The watch only shows; it changes no rule.")


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>What the AI watch found</title>
<meta name="claude:search" content="A daily page of what an AI news watch found and has not settled yet: items with a date, suggested rule changes, trials, things to look at again and things only the owner can decide. Dark blue cyanotype page with big counts, a split bar and short cards with tap-open notes.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Lexend:wght@400;500;600&family=Newsreader:opsz,wght@6..72,500;6..72,600&display=swap" rel="stylesheet">
<style>
:root{{color-scheme:dark;--bg:#143C7D;--deep:#0D2A5C;--up:#2558A8;--ink:#EAF0F8;--soft:#93AEDA;--leak:#9EE6FF;--thin:rgba(234,240,248,.14);--line:rgba(234,240,248,.3)}}
*{{box-sizing:border-box;min-width:0}}
body{{margin:0;color:var(--ink);font:16px/1.55 Lexend,system-ui,sans-serif;overflow-x:clip;background:linear-gradient(rgba(158,230,255,.07) 1px,transparent 1px) 0 0/32px 32px,linear-gradient(90deg,rgba(158,230,255,.07) 1px,transparent 1px) 0 0/32px 32px,var(--bg)}}
main{{max-width:1080px;margin:0 auto;padding:40px 20px 64px}}
h1,h2,strong{{font-family:Newsreader,Georgia,serif;font-weight:600;line-height:1.08;margin:0}}
h1{{font-size:clamp(32px,6vw,50px)}}h2{{font-size:28px}}
.soft{{color:var(--soft);margin:4px 0 14px}}a{{color:var(--leak)}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:28px 0}}
.tiles a{{background:var(--deep);border:1px solid var(--thin);border-radius:6px;padding:14px 16px;color:var(--ink);text-decoration:none;font-size:14px}}
.tiles a:hover,.tiles a:focus-visible{{background:var(--up)}}
.tiles strong{{display:block;font-size:44px;color:var(--leak)}}
.bar{{display:flex;gap:2px;height:18px}}.bar .k{{background:var(--leak)}}.bar .f{{background:var(--soft)}}.bar .n{{background:var(--deep);border:1px solid var(--line)}}
section{{padding-top:40px}}
ul{{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr));gap:12px}}
li{{position:relative;background:var(--deep);border:1px solid var(--thin);border-radius:6px;padding:16px}}
li>p{{margin:0 40px 10px 0}}.tags{{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;font-size:13px}}
.tags b{{font-weight:500;color:var(--soft)}}.tags .when,.tags .new{{color:var(--leak)}}.tags .late{{background:var(--leak);color:var(--deep);border-radius:4px;padding:1px 7px}}
li summary{{position:absolute;top:14px;right:14px;list-style:none;cursor:pointer;width:32px;height:32px;border:1px solid var(--line);border-radius:50%;display:grid;place-items:center;color:var(--leak)}}
summary::-webkit-details-marker{{display:none}}li details p{{margin:8px 0;font-size:14px;overflow-wrap:anywhere}}i{{color:var(--soft);font-style:normal}}
.all>summary{{list-style:none;display:inline-block;cursor:pointer;background:var(--up);border:1px solid var(--line);border-radius:4px;padding:10px 16px;margin-bottom:14px}}
:focus-visible{{outline:2px solid var(--leak);outline-offset:2px}}
</style></head><body><main>
<h1>What the AI watch found</h1><p class="soft">{head}. {does}</p>
<nav class="tiles" aria-label="Open items">{tiles}</nav>
<div class="bar" role="img" aria-label="{kept} of {found} findings matter to us">{bar}</div>
<p class="soft">Last day read: {found} findings. {kept} matter to us, {followed} we already follow, {notus} are not for us.</p>
{sections}
<p class="soft" style="margin-top:44px">Updated {updated}.</p>
</main></body></html>
"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--day", default=datetime.datetime.now(datetime.timezone.utc).date().isoformat())
    ap.add_argument("--switch", default=os.path.join(HERE, "run", "apply.json"))
    ap.add_argument("--close")
    ap.add_argument("--how")
    ap.add_argument("--answer")
    ap.add_argument("--join")
    ap.add_argument("--into")
    args = ap.parse_args(argv)
    path = os.path.join(args.data, "open-list.json")
    state = _json(path, {})
    before = {i["id"] for i in state.get("items", [])}
    try:
        if args.close:
            close(state, args.close, args.how, args.answer, args.day)
        elif args.join:
            join(state, args.join, args.into, args.day)
        update(state, args.data, args.day)
    except Refused as error:
        print(f"open list: refused: {error}", file=sys.stderr)
        return 2
    _write(path, json.dumps(state, indent=1, ensure_ascii=False) + "\n")
    _write(os.path.join(args.data, "findings.html"), page(state, args.day, _json(args.switch, {}).get("mode") == "on"))
    items = [i for i in state["items"] if not i["closed"]]
    print(f"open list: {len(items)} open, {len([i for i in items if i['id'] not in before])} new")
    return 0


if __name__ == "__main__":
    sys.exit(main())
