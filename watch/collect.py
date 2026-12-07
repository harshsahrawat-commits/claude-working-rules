#!/usr/bin/env python3
"""The weekly Anthropic watch's reader: a plain download of every page on the watch list, no AI and no search.

The owner wants the watch to compare only the right and latest text (7 December 2026), so every page is
downloaded live from Anthropic's own sites on the day of the run, asking every cache on the way for a fresh
copy. Nothing comes from a stored copy or a search index. A page this reader cannot reach is listed, and the
run reads it with Firecrawl (maxAge 0) instead, then hands the text back with `add`.

Only fingerprints are kept in this public repository (watch/state/pages.json: address, title, a sha256 of
the text, and when it was first seen, last changed and last read). The texts themselves stay in watch/work/,
which git ignores, because they are Anthropic's pages, not ours.

  python3 watch/collect.py read [--only ID ...] [--limit N] [--index-file ID=FILE ...]
                                                               download, compare, write watch/work/latest/
  python3 watch/collect.py add URL FILE [--source ID] [--title T]   add a page read another way (Firecrawl)
  python3 watch/collect.py save                                save the fingerprints once the run is done

`read` writes watch/work/latest/changes.json (new, changed, removed and unreachable pages, and new sections
of changelogs) and one text file per page in watch/work/latest/pages/. Standard library only.
"""

import argparse
import datetime
import gzip
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state", "pages.json")
WORK = os.path.join(HERE, "work", "latest")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; personal-docs-watch/1.0)",
           "Cache-Control": "no-cache", "Pragma": "no-cache", "Accept-Encoding": "gzip"}
SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "header", "footer", "form", "button", "template"}
BLOCK_TAGS = {"p", "div", "li", "br", "tr", "section", "article", "main", "pre", "table", "ul", "ol", "dd", "dt",
              "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"}


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch(url, tries=3):
    """Returns (text, final_url). Raises urllib.error.HTTPError or OSError after the last try."""
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=40) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip" or body[:2] == b"\x1f\x8b":
                    body = gzip.decompress(body)
                charset = r.headers.get_content_charset() or "utf-8"
                return body.decode(charset, errors="replace"), r.geturl()
        except urllib.error.HTTPError as e:
            if e.code in (404, 410, 403, 401, 451):
                raise
            last = e
        except OSError as e:
            last = e
        time.sleep(2 * (i + 1))
    raise last


class Text(HTMLParser):
    """Pulls readable text, the title and heading-led sections out of a page, preferring <main>/<article>."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.main = 0
        self.title = ""
        self.in_title = False
        self.all, self.main_text = [], []
        self.sections = [["", []]]
        self.heading = None

    def handle_starttag(self, tag, attrs):
        if tag in SKIP_TAGS:
            self.skip += 1
        elif tag in ("main", "article"):
            self.main += 1
        elif tag == "title":
            self.in_title = True
        if tag in BLOCK_TAGS:
            self._add("\n")
        if tag in ("h1", "h2", "h3") and not self.skip:
            self.heading = []

    def handle_endtag(self, tag):
        if tag in SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
        elif tag in ("main", "article"):
            self.main = max(0, self.main - 1)
        elif tag == "title":
            self.in_title = False
        if tag in ("h1", "h2", "h3") and self.heading is not None:
            self.sections.append([" ".join("".join(self.heading).split()), []])
            self.heading = None
        if tag in BLOCK_TAGS:
            self._add("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.skip:
            return
        if self.heading is not None:
            self.heading.append(data)
        self._add(data)

    def _add(self, s):
        if self.skip:
            return
        self.all.append(s)
        if self.main:
            self.main_text.append(s)
        self.sections[-1][1].append(s)


def normalise(text):
    lines = [" ".join(ln.split()) for ln in text.replace("\r", "").split("\n")]
    return "\n".join(ln for ln in lines if ln)


def page_text(raw, url):
    """Returns (title, text, sections) where sections is [(heading, text)]."""
    if raw.lstrip()[:1] in ("<",) and re.search(r"<html|<!doctype html", raw[:2000], re.I):
        p = Text()
        p.feed(raw)
        main = normalise("".join(p.main_text))
        text = main if len(main) > 300 else normalise("".join(p.all))
        sections = [(h, normalise("".join(t))) for h, t in p.sections if normalise("".join(t))]
        return html.unescape(" ".join(p.title.split())), text, sections
    text = normalise(raw)
    sections, current = [], ["", []]
    for ln in text.split("\n"):
        m = re.match(r"^#{1,3}\s+(.*)", ln)
        if m:
            sections.append((current[0], "\n".join(current[1])))
            current = [m.group(1).strip(), []]
        current[1].append(ln)
    sections.append((current[0], "\n".join(current[1])))
    fm = re.match(r"---\ntitle: *(.+)", text)  # the platform docs open with a front matter title
    title = fm.group(1).strip() if fm else next((h for h, _ in sections if h), url.rsplit("/", 1)[-1])
    return title, text, [s for s in sections if s[1]]


def sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


INDEX_CACHE = {}
INDEX_FILES = {}


def index_urls(src):
    """The page addresses a source lists today."""
    kind, idx = src["kind"], src["index"]
    if kind in ("page", "changelog"):
        return [idx]
    if kind == "tags":
        out = subprocess.run(["git", "ls-remote", "--tags", idx], capture_output=True, text=True, timeout=60)
        if out.returncode:
            raise OSError("git ls-remote failed")
        return ["%s/releases/tag/%s" % (idx, ln.split("refs/tags/")[1]) for ln in out.stdout.splitlines()
                if "refs/tags/" in ln and not ln.endswith("^{}")]
    if src["id"] in INDEX_FILES:  # an index the run read another way (Firecrawl), handed in with --index-file
        with open(INDEX_FILES[src["id"]], encoding="utf-8") as f:
            INDEX_CACHE[idx] = f.read()
    if idx not in INDEX_CACHE:  # several sources share one sitemap: download it once per run
        INDEX_CACHE[idx] = fetch(idx)[0]
    raw = INDEX_CACHE[idx]
    if kind == "llms":
        urls = re.findall(r"\]\((https?://[^)\s]+)\)", raw)
    elif kind in ("sitemap", "titles"):
        urls = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", raw)
        if "<sitemapindex" in raw[:3000]:
            subs, urls = urls, []
            for sub in subs:
                urls += re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", fetch(sub)[0])
    elif kind == "rss":
        urls = re.findall(r"<link>\s*([^<\s]+)\s*</link>", raw)
    elif kind == "links":
        urls = [h if h.startswith("http") else src.get("base", "") + h
                for h in re.findall(r'href="([^"#?]+)"', raw)]
    else:
        raise ValueError("unknown kind " + kind)
    urls = [html.unescape(u).rstrip("/") for u in urls]
    inc = re.compile(src.get("include", ".")) if src.get("include") else None
    exc = re.compile(src["exclude"]) if src.get("exclude") else None
    seen, out = set(), []
    for u in urls:
        if (not inc or inc.search(u)) and not (exc and exc.search(u)) and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def load_state():
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    return {}


def page_file(url):
    return os.path.join(WORK, "pages", hashlib.sha1(url.encode()).hexdigest()[:16] + ".md")


def record(state, nxt, changes, src, url, title, text, sections, method):
    today = now()
    path = page_file(url)
    with open(path, "w", encoding="utf-8") as f:
        f.write("URL: %s\nTitle: %s\nRead: %s (%s)\nSource: %s\n\n%s\n" % (url, title, today, method, src["id"], text))
    rel = os.path.relpath(path, HERE)
    h = sha(text)
    old = state.get(url)
    entry = {"source": src["id"], "title": title[:200], "sha": h, "last_read": today, "method": method,
             "first_seen": old["first_seen"] if old else today,
             "last_changed": today if not old or old["sha"] != h else old.get("last_changed", today)}
    item = {"url": url, "source": src["id"], "title": title[:200], "file": rel}
    if src["kind"] == "changelog":
        entry["sections"] = {sha(t): hd[:120] for hd, t in sections}
        if old and old.get("sections"):
            for hd, t in sections:
                if sha(t) not in old["sections"]:
                    changes["new_sections"].append(dict(item, heading=hd[:200]))
    if not old:
        changes["new"].append(item)
    elif old["sha"] != h:
        changes["changed"].append(item)
    nxt[url] = entry


def cmd_read(args):
    with open(os.path.join(HERE, "sources.json"), encoding="utf-8") as f:
        sources = json.load(f)["sources"]
    if args.only:
        sources = [s for s in sources if s["id"] in args.only]
    for pair in args.index_file or []:
        sid, _, path = pair.partition("=")
        INDEX_FILES[sid] = path
    state = load_state()
    nxt = {}
    os.makedirs(os.path.join(WORK, "pages"), exist_ok=True)
    changes = {"started": now(), "new": [], "changed": [], "removed": [], "unreachable": [], "new_sections": [],
               "index_failed": [], "counts": {}}
    for src in sources:
        try:
            urls = index_urls(src)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            changes["index_failed"].append({"source": src["id"], "index": src["index"], "error": str(e)[:200],
                                            "allow": bool(src.get("allow"))})
            for u, e2 in state.items():  # keep last week's fingerprints so nothing reads as removed
                if e2["source"] == src["id"]:
                    nxt[u] = e2
            print("index failed: %s (%s)" % (src["id"], str(e)[:80]))
            continue
        if args.limit:
            urls = urls[:args.limit]
        if src["kind"] in ("titles", "tags"):
            for u in urls:
                old = state.get(u)
                title = u.rsplit("/", 1)[-1].replace("-", " ")
                nxt[u] = old or {"source": src["id"], "title": title, "sha": sha(u), "first_seen": now(),
                                 "last_changed": now(), "last_read": now(), "method": "index"}
                if not old:
                    changes["new"].append({"url": u, "source": src["id"], "title": title, "file": None})
        else:
            def one(u):
                try:
                    raw, _ = fetch(u)
                    return u, page_text(raw, u), None
                except urllib.error.HTTPError as e:
                    return u, None, "HTTP %d" % e.code
                except Exception as e:  # noqa: BLE001 - any failure means "read it another way"
                    return u, None, type(e).__name__ + ": " + str(e)[:120]
            with ThreadPoolExecutor(max_workers=8) as pool:
                for u, got, err in pool.map(one, urls):
                    if got:
                        record(state, nxt, changes, src, u, got[0], got[1], got[2], "direct")
                    elif err in ("HTTP 404", "HTTP 410"):
                        pass  # gone: reported below as removed
                    else:
                        changes["unreachable"].append({"url": u, "source": src["id"], "error": err,
                                                       "allow": bool(src.get("allow"))})
                        if u in state:
                            nxt[u] = state[u]
        for u, e in state.items():
            if e["source"] == src["id"] and u not in nxt:
                if args.limit:  # a quick test read only some pages: keep the rest as they were
                    nxt[u] = e
                else:
                    changes["removed"].append({"url": u, "source": src["id"], "title": e.get("title", "")})
        changes["counts"][src["id"]] = len(urls)
        print("%-28s %4d pages" % (src["id"], len(urls)))
    if args.only:  # a partial run keeps every other source's fingerprints
        for u, e in state.items():
            if e["source"] not in args.only:
                nxt.setdefault(u, e)
    changes["finished"] = now()
    with open(os.path.join(WORK, "changes.json"), "w", encoding="utf-8") as f:
        json.dump(changes, f, indent=1)
    with open(os.path.join(WORK, "state-next.json"), "w", encoding="utf-8") as f:
        json.dump(nxt, f, indent=0, sort_keys=True)
    print("new %d, changed %d, new changelog sections %d, removed %d, unreachable %d, index failed %d" % (
        len(changes["new"]), len(changes["changed"]), len(changes["new_sections"]), len(changes["removed"]),
        len(changes["unreachable"]), len(changes["index_failed"])))
    print("Details: watch/work/latest/changes.json")


def cmd_add(args):
    """Adds a page read another way (Firecrawl with maxAge 0) to this run, as if downloaded."""
    with open(os.path.join(WORK, "state-next.json"), encoding="utf-8") as f:
        nxt = json.load(f)
    with open(os.path.join(WORK, "changes.json"), encoding="utf-8") as f:
        changes = json.load(f)
    with open(args.file, encoding="utf-8") as f:
        raw = f.read()
    sources = {s["id"]: s for s in json.load(open(os.path.join(HERE, "sources.json"), encoding="utf-8"))["sources"]}
    src = sources[args.source] if args.source else next(
        (sources[x["source"]] for x in changes["unreachable"] if x["url"] == args.url), None)
    if not src:
        sys.exit("Name the page's source with --source.")
    title, text, sections = page_text(raw, args.url)
    record(load_state(), nxt, changes, src, args.url, args.title or title, text, sections, "firecrawl")
    changes["unreachable"] = [x for x in changes["unreachable"] if x["url"] != args.url]
    for name, data in (("state-next.json", nxt), ("changes.json", changes)):
        with open(os.path.join(WORK, name), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=0 if name.startswith("state") else 1, sort_keys=name.startswith("state"))
    print("added %s" % args.url)


def cmd_save(args):
    with open(os.path.join(WORK, "state-next.json"), encoding="utf-8") as f:
        nxt = json.load(f)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(nxt, f, indent=0, sort_keys=True)
        f.write("\n")
    print("saved %d fingerprints to watch/state/pages.json" % len(nxt))


def main():
    p = argparse.ArgumentParser(description="The weekly Anthropic watch's plain reader.")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read")
    r.add_argument("--only", nargs="*")
    r.add_argument("--limit", type=int, help="read at most N pages of each source (a quick test)")
    r.add_argument("--index-file", nargs="*", metavar="ID=FILE",
                   help="use this file as the source's index (a sitemap read with Firecrawl when the site is blocked)")
    a = sub.add_parser("add")
    a.add_argument("url")
    a.add_argument("file")
    a.add_argument("--source")
    a.add_argument("--title")
    sub.add_parser("save")
    args = p.parse_args()
    {"read": cmd_read, "add": cmd_add, "save": cmd_save}[args.cmd](args)


if __name__ == "__main__":
    main()
