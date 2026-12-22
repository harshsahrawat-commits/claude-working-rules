"""What the watch remembers between its runs: two memory stores on Anthropic's managed agents.

  answers   the owner's answers to what the watch proposed. The judge, the second reader and the stronger look
            read it, so nothing the owner refused is proposed again.
  pages     for each page, what the watch already found on it. The reader and the judge read it, so a fact
            already told is not told as new. The second reader never sees it: it judges on its own.

The agents can only read them. This program writes them, from the private repository, before each run, so the
repository stays the whole and only record: a store that is lost is written again from it.

  answers/*.json                 one answer a file: {date, about, words, means, url or none}, and
                                 `item`, the open list's id, when it tells that item's answer more exactly
  open-list.json                 items closed with an `answer` in the owner's words (open_list.py writes it)
  days/<day>/watch/<run>/        the findings and records the second reader let stand

Only runs whose second reader had to prove every verdict count for `pages` (their plan has the stronger look):
an unchecked verdict must not become a memory. A note is a pointer, never proof, and the prompts say so.
Nothing here prints a page's words, an answer or a store's id. Tests: ai-watch/test_remember.py.
"""
import hashlib
import json
import os
import re
import urllib.parse

ANSWERS, PAGES = "AI watch: the owner's answers", "AI watch: what was found on each page"
ABOUT = {ANSWERS: "What the owner answered to the watch's proposals, newest first. Written by a program; read only.",
         PAGES: "For each page the watch follows, what was already found on it and what came of it. Written by a "
                "program; read only."}
HOW = {ANSWERS: "Read answers.md before you decide anything. An answer of the owner binds: what it refuses is not "
                "proposed again unless the page shows something the answer did not know, and the record then names "
                "the answer and says what is new.",
       PAGES: "One file for each page, named after its address; index.md lists them. A note says what was already "
              "found there. It points, it proves nothing: quote the page and the files, never a note."}
FOR = {"reader": (PAGES,), "judge": (ANSWERS, PAGES), "second": (ANSWERS,)}      # the look runs as "second"
LIMIT = 90_000            # Anthropic keeps at most 100 kB in one memory
PER_PAGE = 20             # the newest notes kept for one page


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _line(text, most=400):
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " [...]"


def answers(data):
    """The one file of the answers store."""
    found, home = [], os.path.join(data, "answers")
    for name in sorted(os.listdir(home)) if os.path.isdir(home) else []:
        doc = _load(os.path.join(home, name)) if name.endswith(".json") else None
        if isinstance(doc, dict) and doc.get("words") and doc.get("date"):
            found.append(doc)
    told = {doc["item"] for doc in found if isinstance(doc.get("item"), str)}
    listed = _load(os.path.join(data, "open-list.json"))
    for item in (listed or {}).get("items", []) if isinstance(listed, dict) else []:
        if isinstance(item, dict) and item.get("answer") and item.get("id") not in told:
            found.append({"date": item.get("closed_on") or item.get("closed") or "no date", "about": item.get("what"),
                          "words": item["answer"], "means": item.get("how"), "url": item.get("url")})
    found.sort(key=lambda a: str(a["date"]), reverse=True)
    text = "# The owner's answers, newest first\n"
    for a in found:
        entry = f"\n## {_line(a.get('about'), 200)}\n- Date: {_line(a['date'], 40)}\n- The owner's words: \"{_line(a['words'], 800)}\"\n"
        entry += f"- What it means here: {_line(a['means'], 800)}\n" if a.get("means") else ""
        entry += f"- Page: {a['url']}\n" if a.get("url") else ""
        if len((text + entry).encode("utf-8")) > LIMIT:
            break
        text += entry
    return {"/answers.md": text}


def note_name(url):
    parts = urllib.parse.urlsplit(url)
    name = re.sub(r"[^a-z0-9]+", "-", (parts.netloc + parts.path + "-" + parts.query).lower()).strip("-")
    return f"/{name[-120:].strip('-') or 'page'}.md"


def page_notes(data):
    """The files of the pages store: one for each page with a finding the second reader let stand."""
    pages, days = {}, os.path.join(data, "days")
    for day in sorted(os.listdir(days)) if os.path.isdir(days) else []:
        watch = os.path.join(days, day, "watch")
        for run in sorted(os.listdir(watch)) if os.path.isdir(watch) else []:
            home = os.path.join(watch, run)
            started = _load(os.path.join(home, "started.json"))
            lines, found = _load(os.path.join(home, "for-the-owner.json")), _load(os.path.join(home, "accepted-findings.json"))
            if not isinstance(started, dict) or "look" not in (started.get("caps") or {}) \
                    or not isinstance(lines, list) or not isinstance(found, dict):
                continue
            stands = {x.get("finding"): x for x in lines if isinstance(x, dict) and x.get("second_reader") == "stands"}
            for f in found.get("findings", []):
                if f.get("id") in stands and f.get("url"):
                    pages.setdefault(f["url"], []).append(
                        f"- {run[:10]}: {_line(f.get('what_changed'))} Outcome: {_line(stands[f['id']].get('outcome'), 40)}.")
    out = {note_name(url): f"# {url}\n\nAlready found on this page, newest first:\n\n" + "\n".join(notes[::-1][:PER_PAGE]) + "\n"
           for url, notes in pages.items()}
    index = "# The pages with a note\n\n" + ("" if out else "None yet.\n")
    for url in sorted(pages):
        line = f"- {url}: {note_name(url)[1:]}\n"
        if len((index + line).encode("utf-8")) > LIMIT:
            break
        index += line
    out["/index.md"] = index
    return out


def store_of(client, name, label=""):
    """The store of this name, made when there is none. Found by its name, so no id is kept anywhere."""
    for store in client.beta.memory_stores.list():
        if store.name == name + label and not getattr(store, "archived_at", None):
            return store.id
    return client.beta.memory_stores.create(name=name + label, description=ABOUT[name], metadata={"part": "ai-watch"}).id


def write(client, store, wanted):
    """Make the store hold what the repository says. Returns how many files were written; nothing is deleted."""
    there = {}
    for m in client.beta.memory_stores.memories.list(store):
        if getattr(m, "path", None) and getattr(m, "id", None):
            there[m.path] = m
    written = 0
    for path, text in sorted(wanted.items()):
        have = there.get(path)
        if have is None:
            client.beta.memory_stores.memories.create(store, path=path, content=text)
        elif have.content_sha256 != hashlib.sha256(text.encode("utf-8")).hexdigest():
            client.beta.memory_stores.memories.update(have.id, memory_store_id=store, content=text)
        else:
            continue
        written += 1
    return written


def prepare(client, data, label=""):
    """Bring both stores up to date (a trial names its own with `label`, so it never touches the mornings'). Returns ({role: what its session is given}, {store: files, written})."""
    ids, counts = {}, {}
    for name, wanted in ((ANSWERS, answers(data)), (PAGES, page_notes(data))):
        ids[name] = store_of(client, name, label)
        counts["answers" if name == ANSWERS else "pages"] = [len(wanted), write(client, ids[name], wanted)]
    return {role: [{"type": "memory_store", "memory_store_id": ids[n], "access": "read_only", "instructions": HOW[n]}
                   for n in names] for role, names in FOR.items()}, counts
