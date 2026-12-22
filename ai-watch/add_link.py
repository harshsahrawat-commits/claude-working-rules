"""Puts something the owner wants studied into the AI watch's queue: a page, a video's transcript or a plain note.

The owner hands the watch links outside the reading list, for example by texting them to a Claude Duet channel
that passes them on to a Claude session (`ai-watch/LINKS.md` says how that session works). The session reads
the page whole, or a video's transcript, and calls this program, which writes the folder the daily run reads
(daily.py, `links/<day>/<name>/`): `link.json`, which says what it is, who gave it, when and why, and
`page.md`, the whole text. The daily run then reads it first, before any collected day.

It refuses what would only cost money for nothing: the same link already waiting or read (it names the folder
and which; a link the daily run gave up on may be given again), a text longer than one daily run reads, a page
with too little text to be the page itself (a sign-in wall or an error page), and a name or kind
it cannot keep. No model is involved, and nothing here reaches the network.

    python3 ai-watch/add_link.py --data <ai-watch checkout> --kind page --link <address> --text page.md \\
        --why "<the owner's words, or what the session understood>" [--title "<title>"] [--via "<how it came>"]

A page longer than one daily run reads is given in parts, each with --part 1, 2, ... and the same --link.
Kinds: `page` (an article or a documentation page), `video` (a video's transcript; --link is the video) and
`note` (the owner's own words, with no link). Exit codes: 0 written (the last line names the folder); 4
already waiting or read; 2 refused. Tests: ai-watch/test_add_link.py.
"""
import argparse
import datetime
import json
import os
import re
import sys
import urllib.parse

KINDS = ("page", "video", "note")
LEAST = {"page": 400, "video": 400, "note": 20}   # characters; less is not the thing itself
PLAN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run", "daily.json")
WAITING = "waiting_for_reader"                     # the state daily.py reads
COUNTS = (WAITING, "read")                         # an earlier link in another state (given_up) may come again
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,80}")      # the names daily.py accepts
TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|si$|ref$|ref_src$|feature$)")


def refuse(sentence):
    print("add_link: " + sentence, file=sys.stderr)
    raise SystemExit(2)


def same_link(address):
    """The form two links are compared in: no scheme, no www., no tracking, no trailing slash, and one form for
    every YouTube address of a video (watch?v=, youtu.be/, shorts/)."""
    parts = urllib.parse.urlsplit(address.strip())
    host = parts.netloc.lower().removeprefix("www.").removeprefix("m.")
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query) if not TRACKING.match(k)]
    video = None
    if host in ("youtube.com", "music.youtube.com"):
        video = dict(query).get("v") or (parts.path.split("/")[2] if parts.path.startswith(("/shorts/", "/live/"))
                                         and len(parts.path.split("/")) > 2 else None)
    elif host == "youtu.be":
        video = parts.path.strip("/") or None
    if video:
        return "youtube/" + video
    path = parts.path.rstrip("/")
    return host + path + ("?" + urllib.parse.urlencode(sorted(query)) if query else "")


def slug(text):
    words = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return words[:60].rstrip("-") or "item"


def name_for(kind, link, title):
    if title:
        return slug(title)
    if kind == "note" or not link:
        return "note"
    key = same_link(link)
    return slug(key.replace("/", " ").replace("youtube ", "video "))


def most_bytes(plan=PLAN):
    """The most one daily run sends to the reader (run/daily.json's max_characters), which daily.py measures in
    bytes: a longer text would be sent whole and over the run's limit, since a run always takes its first link."""
    with open(plan, encoding="utf-8") as f:
        return int(json.load(f)["max_characters"])


def given_before(data, key, part=0):
    """(day/name, state) of an earlier link with the same address that is waiting or was read, or None. A link the
    daily run gave up on may be given again."""
    root = os.path.join(data, "links")
    if not os.path.isdir(root):
        return None
    for day in sorted(os.listdir(root)):
        folder = os.path.join(root, day)
        if not os.path.isdir(folder):
            continue
        for name in sorted(os.listdir(folder)):
            try:
                with open(os.path.join(folder, name, "link.json"), encoding="utf-8") as f:
                    old = json.load(f)
            except (OSError, ValueError):
                continue
            if isinstance(old, dict) and old.get("link") and same_link(old["link"]) == key \
                    and int(old.get("part") or 0) == part and old.get("state") in COUNTS:
                return f"{day}/{name}", old["state"]
    return None


def add(data, kind, link, text, why, title=None, via=None, given_by="the owner", now=None, most=None, part=0):
    """Writes links/<day>/<name>/ and returns 'day/name'. Raises SystemExit(4) when the link (the same part of it,
    for a page too long for one run that was split into parts 1, 2, ...) was given before."""
    if not any(os.path.isdir(os.path.join(data, d)) for d in ("days", "pages", "links")):
        refuse(f"{data} is not a checkout of the private repository ai-watch (it has no days/, pages/ or links/)")
    if not isinstance(part, int) or part < 0:
        refuse("a part is a whole number, 1 for the first part")
    if kind not in KINDS:
        refuse(f"the kind must be one of {', '.join(KINDS)}")
    link = (link or "").strip()
    if kind == "note":
        if link:
            refuse("a note has no link; give a link as a page or a video")
    else:
        parts = urllib.parse.urlsplit(link)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            refuse("the link must be a whole http or https address")
    text = (text or "").strip()
    if len(text) < LEAST[kind]:
        refuse(f"the text has {len(text)} characters, fewer than the {LEAST[kind]} a {kind} needs: "
               "read the page whole (a sign-in or error page is not the page)")
    most = most_bytes() if most is None else most
    size = len((text + "\n").encode("utf-8"))
    if size > most:
        refuse(f"the text is {size} bytes, more than the {most} one daily run reads; give the part the owner meant, "
               "or split it by its headings and give each part with the same --link and --part 1, --part 2, ...")
    if not (why or "").strip():
        refuse("say why it is given: the owner's words, or what you understood from them")
    if link:
        earlier = given_before(data, same_link(link), part)
        if earlier:
            state = "already read" if earlier[1] == "read" else "already waiting for the reader"
            print(f"add_link: {state}, in links/{earlier[0]}", file=sys.stderr)
            raise SystemExit(4)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    day = now.strftime("%Y-%m-%d")
    base = name_for(kind, link, title)
    if part:
        base = f"{base[:52]}-part-{part}"
    name, n = base, 2
    while os.path.exists(os.path.join(data, "links", day, name)):
        name, n = f"{base[:56]}-{n}", n + 1
    if not NAME.fullmatch(name):
        refuse(f"cannot make a folder name from {base!r}")
    folder = os.path.join(data, "links", day, name)
    os.makedirs(folder)
    record = {"link": link, "kind": kind, "title": title or "", "given_by": given_by, "given_via": via or "",
              "given_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "why": why.strip(), "in_reading_list": False,
              "characters": len(text), "state": WAITING}
    if part:
        record["part"] = part
    with open(os.path.join(folder, "page.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    with open(os.path.join(folder, "link.json"), "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return f"{day}/{name}"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--data", required=True, help="a checkout of the private repository ai-watch")
    p.add_argument("--kind", required=True, choices=KINDS)
    p.add_argument("--link", default="")
    p.add_argument("--text", required=True, help="a file holding the whole text, or - for standard input")
    p.add_argument("--why", required=True)
    p.add_argument("--title")
    p.add_argument("--via")
    p.add_argument("--given-by", default="the owner")
    p.add_argument("--part", type=int, default=0, help="for a page split into parts: 1, 2, ...")
    a = p.parse_args(argv)
    if a.text == "-":
        text = sys.stdin.read()
    else:
        try:
            with open(a.text, encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            refuse(f"cannot read the text file: {e.strerror}")
    where = add(a.data, a.kind, a.link, text, a.why, a.title, a.via, a.given_by, part=a.part)
    print(f"add_link: written links/{where}/ ({len(text.strip())} characters, waiting for the reader)")


if __name__ == "__main__":
    main()
