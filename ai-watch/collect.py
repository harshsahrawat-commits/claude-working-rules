"""The AI watch's collector. No model is involved.

Each morning it opens every page under the links of the owner's reading list (sources.json), compares each page,
paragraph by paragraph, with the text it kept from the last time, and writes the day's items: a new page whole, a
changed page as the places that changed, the old wording beside the new, with the unchanged paragraph above and
below, each under the heading it sits under. The reader agent is given
those items and nothing else, so a day on which nothing changed costs nothing.

What it keeps is in the owner's private repository, never in this one:

  pages/<link>/<page>.md   the last text of every page, one file a page
  pages/<link>/_link.json  the kept pages the link no longer lists, the pages its first run did not read, and
                           the changelog entries that have stood under one of the owner's labels
  <day folder>/index.json  the day's items, what was read under each link, and the pages kept without being sent
  <day folder>/items/      one file an item, in the form the reader was tested with

Rules it keeps:

  - a link's first run only keeps its pages (its first read is a job of its own, in parts);
  - text that already stood, word for word, on any page the watch follows is not new;
  - one changed row of a table comes with the table's header, never with the whole table;
  - a changed code sample or long list comes as its changed lines with the line above and below, and the same
    edit made to many code samples, or the same model added to the header of many pages, is sent once;
  - text that left a page and stands on no other page is sent as removed;
  - a link that only leads somewhere else, and a listing's card of another page or its counter, is not a change;
  - a page that could not be opened today is left as it was: it is not gone, and it is not new tomorrow;
  - a link that suddenly lists far fewer pages than it did is left alone for the day and reported, and so is
    the changelog on a day when none of its entries shows one of the owner's labels;
  - a page that only moved to another address says nothing new, and its old address stops counting;
  - a page the link's first run listed and did not read is old: when it first opens with text it is kept,
    not sent. One empty answer proves nothing; a page that opened with no text on two runs hides nothing
    old, so it is new on the day it is written;
  - a changelog entry is followed while its page shows one of the owner's labels. One that first gets such a
    label after it was kept is sent whole on that day, and only then. On a day an entry that has stood under
    one shows none, it is left as it was kept: when the label is back it is compared with that text, so an
    edit made meanwhile is sent then and nothing goes whole twice, and an entry that left the owner's labels
    for good is no longer followed;
  - when no entry read today shows the label of one of the owner's links, where the same entries kept do, the
    other links are compared and that link is named in the problem report: the site may have renamed the label;
  - a page that is kept without ever being sent (first read on a later day than its link's first run, or an
    entry kept under a label that is new to the reading list) is counted on its link's line and listed in the
    day's index, so that nothing old is lost without a word and a link's first read can take it;
  - the changelog is collected under all of the owner's labels whenever one of its links is asked for;
  - a page is fetched only over https from the site its link names, on every hop when the site sends the
    request on, and a download that broke off is not a page.

  python3 ai-watch/collect.py --sources ai-watch/sources.json --pages <private>/pages --out <private>/days/<day>/day \\
      --day 2026-12-22 --earlier <private>/days [--only S6,S7]

It prints counts only, and its last line is the run's problem report. It ends with 0 when that report is none,
3 when a link was not compared today or no entry showed a link's label, and 4 when the same was true of the same
link on the day before as well.
Tests: ai-watch/test_collector.py.
"""
import argparse
import concurrent.futures
import difflib
import hashlib
import html
import html.parser
import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

AGENT = "ai-watch-collector"
ONE_FILE_LIMIT = 300_000_000      # bytes; the largest such file was about 80 million characters in December 2026
PAGE_LIMIT = 8_000_000
FEWER_PAGES = 0.6                 # under this share of the pages kept, a link is taken to be broken today
MOSTLY_KNOWN = 0.5                # a new page with more than this share of known text comes as its unseen part
MONTH_DATE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{1,2}, \d{4}$")
SAFE_URL = re.compile(r"^https://[A-Za-z0-9.-]+/[A-Za-z0-9._~/%-]*$")


def stop(sentence):
    raise SystemExit("collect: " + sentence)


def fingerprint(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- a page's text as blocks

_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_HEADING = re.compile(r"^#{1,6} +\S")
_RULE = re.compile(r"^\|\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?$")       # the line under a table's header: | - | :- | --- |


def blocks_of(text):
    """The blocks of a page, in order, each a dict: kind (heading, text, code, row), text, heading, table.

    A paragraph is one block, a fenced code sample is one block, and every row of a table is a block of its own
    that remembers its table's header row. `heading` is the nearest heading above the block.
    """
    out, para, fence, mark = [], [], None, ""
    heading, table = "", None

    def flush():
        if para:
            out.append({"kind": "text", "text": "\n".join(para), "heading": heading, "table": None})
            para.clear()

    for raw in text.replace("\r", "").split("\n"):
        line = raw.rstrip()
        if fence is not None:
            fence.append(line)
            closing = _FENCE.match(line)
            if closing and closing.group(1)[0] == mark[0] and len(closing.group(1)) >= len(mark) \
                    and not line.strip()[len(closing.group(1)):].strip():
                out.append({"kind": "code", "text": "\n".join(fence), "heading": heading, "table": None})
                fence = None
            continue
        opening = _FENCE.match(line)
        if opening:
            flush()
            table, fence, mark = None, [line], opening.group(1)
            continue
        flat = re.sub(r"[ \t]+", " ", line.strip())
        if not flat:
            flush()
            table = None
        elif _HEADING.match(flat):
            flush()
            table, heading = None, flat
            out.append({"kind": "heading", "text": flat, "heading": flat, "table": None})
        elif flat.startswith("|"):
            flush()
            if table is None:
                table = [flat]
                out.append({"kind": "row", "text": flat, "heading": heading, "table": None})
            elif len(table) == 1 and _RULE.match(flat):
                table.append(flat)
            else:
                out.append({"kind": "row", "text": flat, "heading": heading, "table": "\n".join(table)})
        else:
            table = None
            para.append(flat)
    flush()
    if fence is not None:                                  # a code sample that is never closed stays whole
        out.append({"kind": "code", "text": "\n".join(fence), "heading": heading, "table": None})
    return out


THIS_PAGE = "(this page's address)"


def print_of(block, url):
    """The fingerprint of one block of the page at `url`. Where the block names the page's own address (the
    line that opens a page in a site's all-pages file does), the address does not count: a page that only
    moved says nothing new."""
    return fingerprint(block["text"].replace(url, THIS_PAGE) if url else block["text"])


def prints_of(text, url=""):
    """The fingerprints of everything a page says: its paragraphs, code samples and table rows, not its headings."""
    return {print_of(b, url) for b in blocks_of(text) if b["kind"] != "heading"}


# ---------------------------------------------------------------- a web page's main text

_BLOCK = {"p", "div", "section", "article", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "table",
          "thead", "tbody", "br", "hr", "blockquote", "pre", "figure", "figcaption", "header", "aside", "dl", "dt",
          "dd", "details", "summary", "time", "main", "body", "td", "th"}
_SKIP = {"script", "style", "noscript", "svg", "template", "nav", "footer", "head"}
_VOID = {"br", "hr", "img", "input", "meta", "link", "source", "wbr", "area", "base", "col", "embed", "track"}


class _MainText(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.links, self.title = [], [], ""
        self._skip, self._buffer, self._prefix = 0, [], ""
        self._pre, self._row, self._cell, self._link, self._h1 = None, None, None, None, None
        self._closed = False        # an inline element has just ended and nothing was written since

    def _end_block(self):
        text = re.sub(r"\s+", " ", "".join(self._buffer)).strip()
        self._buffer = []
        if text:
            self.lines.append(("line", self._prefix + text))
        self._prefix = ""

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self._skip += 1
            return
        if self._skip:
            return
        if self._pre is not None:                          # inside a code sample only its line breaks count
            if tag == "br":
                self._pre.append("\n")
            return
        if tag not in _BLOCK and tag not in _VOID and self._closed:
            self.handle_data(" ")                          # two labels side by side are two words, not one
        self._closed = False
        if tag == "a":
            self._link = [dict(attrs).get("href") or "", []]
        if tag == "code":
            self.handle_data("`")
        if tag in ("td", "th") and self._row is not None:
            self._cell = []
            return
        if tag not in _BLOCK or self._cell is not None:
            return
        self._end_block()
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._prefix = "#" * int(tag[1]) + " "
            if tag == "h1" and self._h1 is None:
                self._h1 = []
        elif tag == "li":
            self._prefix = "- "
        elif tag == "pre":
            self._pre = []
        elif tag == "tr":
            self._row = []

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip or tag in _VOID:
            return
        if self._pre is not None and tag != "pre":
            if tag in ("div", "p", "li", "tr") and self._pre and not self._pre[-1].endswith("\n"):
                self._pre.append("\n")
            return
        if tag == "a" and self._link is not None:
            self.links.append((self._link[0], re.sub(r"\s+", " ", "".join(self._link[1])).strip(), len(self.lines)))
            self._link = None
        if tag == "code":
            self.handle_data("`")
        self._closed = tag not in _BLOCK
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(re.sub(r"\s+", " ", "".join(self._cell)).strip().replace("|", "\\|"))
            self._cell = None
            return
        if tag == "tr" and self._row is not None:
            if any(self._row):
                self.lines.append(("row", "| " + " | ".join(self._row) + " |"))
            self._row, self._cell = None, None
            return
        if tag == "pre" and self._pre is not None:
            code = "".join(self._pre).strip("\n")
            self._pre = None
            if code.strip():
                self.lines.append(("code", "```\n" + code + "\n```"))
            return
        if tag == "h1" and self._h1 is not None and not self.title:
            self.title = re.sub(r"\s+", " ", "".join(self._h1)).strip()
        if tag in _BLOCK and self._cell is None:
            self._end_block()

    def handle_data(self, data):
        if self._skip:
            return
        if data.strip():
            self._closed = False
        if self._link is not None:
            self._link[1].append(data)
        if self._h1 is not None and not self.title:
            self._h1.append(data)
        if self._pre is not None:
            self._pre.append(data)
        elif self._cell is not None:
            self._cell.append(data)
        else:
            self._buffer.append(data)


def main_text(raw):
    """A saved web page as plain text: (title, text, links, lines). Only the page's main part when it has one.

    Scripts, styles, the navigation and the footer are left out, so a page whose every download carries a new
    security code still reads the same. `links` are (address, words, number of lines written before it), and
    `lines` are the text's paragraphs, rows and code samples one by one.
    """
    found = re.search(r"(?is)<main\b[^>]*>(.*)</main>", raw)
    parser = _MainText()
    parser.feed(found.group(1) if found else raw)
    parser.close()
    parser._end_block()
    if not parser.title:
        named = re.search(r"(?is)<title\b[^>]*>(.*?)</title>", raw)
        parser.title = re.sub(r"\s+", " ", html.unescape(named.group(1))).strip() if named else ""
    parts, last = [], None
    for kind, line in parser.lines:
        parts.append(("\n" if kind == "row" and last == "row" else "\n\n") + line)
        last = kind
    return parser.title, "".join(parts).strip("\n") + "\n", parser.links, [line for _, line in parser.lines]


def changelog_entry(raw):
    """One entry of Claude's changelog: its title, its date, its labels and its own text.

    An entry's page also lists the earlier updates, each with its own labels. Those are not this entry's.
    """
    title, _, links, lines = main_text(raw)
    end = next((i for i, line in enumerate(lines) if line.lstrip("# ").strip() == "Earlier updates"), len(lines))
    own = lines[:end]
    labels = []
    for address, _, at in links:
        query = urllib.parse.urlsplit(address)
        if at < end and query.path.rstrip("/").endswith("/changelog") and re.fullmatch(r"[a-z-]+=[a-z0-9-]+", query.query):
            if query.query not in labels:
                labels.append(query.query)
    dated = next((MONTH_DATE.search(line) for line in own[:3] if MONTH_DATE.search(line)), None)
    date = dated.group(0) if dated else ""
    parts, last = [], None
    for line in own:
        row = line.startswith("|")
        parts.append(("\n" if row and last else "\n\n") + line)
        last = row
    return {"title": title, "date": date, "labels": labels, "text": "".join(parts).strip("\n") + "\n"}


# ---------------------------------------------------------------- the pages under a link

def sitemap_pages(xml, pattern):
    """The pages a sitemap lists that match the pattern: {address: its date in the sitemap, or ''}."""
    out = {}
    for entry in re.findall(r"(?is)<url\b[^>]*>(.*?)</url>", xml):
        address = re.search(r"(?is)<loc>\s*([^<\s]+)\s*</loc>", entry)
        if not address:
            continue
        url = html.unescape(address.group(1))
        if SAFE_URL.match(url) and re.search(pattern, url):
            date = re.search(r"(?is)<lastmod>\s*(\d{4}-\d{2}-\d{2})", entry)
            out[url] = date.group(1) if date else ""
    return out


_STARTS = {
    # the Claude Code docs: a page opens with its title and, on the next line, where it lives
    "title_source": re.compile(r"(?m)^# (?P<title>[^\n]*)\nSource: (?P<url>https://\S+)[ \t]*$"),
    # the platform docs: a page opens with a short header block that names its title and its address
    "front_matter": re.compile(r"(?m)^---\ntitle: (?P<title>[^\n]*)\n(?:[^\n]*\n){0,3}?url: (?P<url>https://\S+)[ \t]*$"),
}


def one_file_pages(text, form, pattern):
    """A site's all-pages file cut into its pages: {address: (title, text)}. Pages outside the pattern are left out."""
    if form not in _STARTS:
        stop(f"sources.json names a format this program does not know: {form!r}")
    text = text.replace("\r", "")
    starts = list(_STARTS[form].finditer(text))
    out = {}
    for i, start in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        url = start.group("url")
        if not (SAFE_URL.match(url) and re.search(pattern, url)):
            continue
        body = text[start.start():end]
        if form == "front_matter":                       # the menu headings before the next page are not this page
            body = re.sub(r"(?:\n[ \t]*|\n#{1,4} [^\n]*)+\Z", "\n", body)
        title = start.group("title").strip().strip("\"'")
        out[url] = (title, body.strip("\n") + "\n")
    return out


class _NamedHostsOnly(urllib.request.HTTPRedirectHandler):
    """A site may send a request on to another address. Every such hop must be https on one of the hosts named,
    not only the last one: a hop over plain http would let whoever sits on it choose the page that comes back."""

    def __init__(self, allowed_hosts):
        self.allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        to = urllib.parse.urlsplit(newurl)
        if to.scheme != "https" or to.hostname not in self.allowed_hosts:
            return None                                          # the opener then answers with the 3xx as an error
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit, allowed_hosts):
    """A page's bytes, or None. Only https, only from the hosts named, on every hop when the site sends the
    request on, never more than `limit` bytes, and never a download that broke off: that one is asked for again,
    three times in all."""
    if urllib.parse.urlsplit(url).scheme != "https" or urllib.parse.urlsplit(url).hostname not in allowed_hosts:
        return None
    opener = urllib.request.build_opener(_NamedHostsOnly(allowed_hosts))
    for _ in range(3):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "*/*"})
            with opener.open(request, timeout=120) as answer:
                end = urllib.parse.urlsplit(answer.geturl())     # where the answer came from, after being sent on
                if end.scheme != "https" or end.hostname not in allowed_hosts or answer.status != 200:
                    return None
                data = answer.read(limit + 1)
                if len(data) > limit:
                    return None
                stated = str(answer.headers.get("Content-Length") or "").strip()
                if stated.isdigit() and len(data) < int(stated):
                    continue                                     # the site said more bytes than came
                return data
        except urllib.error.HTTPError as error:
            if error.code in (400, 401, 403, 404, 410) or 300 <= error.code < 400:   # 3xx: a hop that was refused
                return None
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
            pass
    return None


def _text(data):
    return data.decode("utf-8", errors="replace") if data is not None else None


# ---------------------------------------------------------------- what the watch kept

def page_file(folder, url):
    path = urllib.parse.urlsplit(url).path.strip("/")
    name = re.sub(r"[^a-z0-9]+", "-", path.lower()).strip("-")[-70:].strip("-") or "index"
    return f"{folder}/{name}--{hashlib.sha256(url.encode('utf-8')).hexdigest()[:10]}.md"


def write_page(root, folder, url, page):
    path = os.path.join(root, page_file(folder, url))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    head = [f"URL: {url}", f"Title: {page['title']}"]
    if page.get("date"):
        head.append(f"Date: {page['date']}")
    if page.get("labels") is not None:
        head.append("Labels: " + (", ".join(page["labels"]) or "(none)"))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(head) + "\n----\n" + page["text"])


LINK_FILE = "_link.json"
LINK_LISTS = ("gone", "not_yet_read", "empty_once", "labelled")
NOT_OPENED, NO_TEXT = "not opened", "no text"     # why a listed page was not read today
LATE = "listed on its link's first run and first read today"          # why a page was kept without being sent
NEW_LABEL = "kept under a label that is new to the owner's reading list"


def read_link(root, folder):
    """What the watch remembers about a link beside its pages: {"gone": [...], "not_yet_read": [...],
    "empty_once": [...], "labelled": [...]}.

    `gone` holds the kept pages the link no longer lists. They stay kept, so a page that is listed again is
    compared with its last text, but they no longer count when the link is checked for listing far fewer pages
    than before. `not_yet_read` holds the pages the link's first run listed and did not read: they are taken as
    old, so when one first opens with text it is kept without being sent. `empty_once` holds those of them
    that have opened with no text once. One empty answer proves nothing, so such a page is still waited for;
    when it opens with no text a second time it leaves both lists, and what is written there later is new.
    `labelled` holds the changelog entries that have at some time stood under one of the owner's labels: each
    was sent then, or was old. Such an entry never goes whole again when a label comes and goes, and on a day
    its page shows none of the owner's labels its kept text is left as it is."""
    try:
        with open(os.path.join(root, folder, LINK_FILE), encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = {}
    out = {}
    for name in LINK_LISTS:
        value = doc.get(name) if isinstance(doc, dict) else None
        out[name] = sorted(u for u in value if isinstance(u, str)) if isinstance(value, list) else []
    return out


def write_link(root, folder, state):
    os.makedirs(os.path.join(root, folder), exist_ok=True)
    with open(os.path.join(root, folder, LINK_FILE), "w", encoding="utf-8") as f:
        json.dump({name: sorted(state[name]) for name in LINK_LISTS}, f, indent=1)
        f.write("\n")


def read_pages(root, folder):
    """The pages kept under one link: {address: {title, date, labels, text}}."""
    out, top = {}, os.path.join(root, folder)
    if not os.path.isdir(top):
        return out
    for name in sorted(os.listdir(top)):
        if not name.endswith(".md"):
            continue
        with open(os.path.join(top, name), encoding="utf-8", errors="replace") as f:
            whole = f.read()
        head, sep, text = whole.partition("\n----\n")
        if not sep:
            continue
        fields = dict(line.split(": ", 1) for line in head.split("\n") if ": " in line)
        if fields.get("URL"):
            labels = None
            if "Labels" in fields:
                labels = [x for x in fields["Labels"].split(", ") if x and x != "(none)"]
            out[fields["URL"]] = {"title": fields.get("Title", ""), "date": fields.get("Date", ""),
                                  "labels": labels, "text": text}
    return out


# ---------------------------------------------------------------- one link, one day

def gather(source, changelog, get):
    """Today's pages under one link: ({address: {title, date, labels, text}}, {address not read: why}, problem
    or None). A listed page is not read when it could not be opened (NOT_OPENED) or opened with no text (NO_TEXT).

    `get(url, limit)` returns a page's text or None. For the changelog `source` is the shared block of sources.json.
    """
    pattern = source["pages"]
    if source.get("kind") == "one_file":
        whole = get(source["file"], ONE_FILE_LIMIT)
        if whole is None:
            return {}, {}, "its all-pages file could not be opened"
        pages = one_file_pages(whole, source["format"], pattern)
        return {u: {"title": t, "date": "", "labels": None, "text": x} for u, (t, x) in pages.items()}, {}, None
    listing = get(source["sitemap"], PAGE_LIMIT)
    if listing is None:
        return {}, {}, "its sitemap could not be opened"
    listed = sitemap_pages(listing, pattern)

    def one(url):
        if changelog:
            raw = get(url, PAGE_LIMIT)
            if raw is None:
                return url, None
            entry = changelog_entry(raw)
            return url, {"title": entry["title"], "date": entry["date"], "labels": entry["labels"], "text": entry["text"]}
        if source.get("text") == "markdown_twin":          # the site offers each article as plain text beside the page
            raw = get(url.rstrip("/") + ".md", PAGE_LIMIT)
            if raw is None:
                return url, None
            raw = raw.replace("\r", "")
            named = re.search(r"(?m)^# +(.+)$", raw)
            return url, {"title": named.group(1).strip() if named else "", "date": listed[url], "labels": None,
                         "text": raw.strip("\n") + "\n"}
        raw = get(url, PAGE_LIMIT)
        if raw is None:
            return url, None
        title, text, _, _ = main_text(raw)
        return url, {"title": title, "date": listed[url], "labels": None, "text": text}

    pages, missed = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for url, page in pool.map(one, sorted(listed)):
            if page is None:
                missed[url] = NOT_OPENED
            elif not page["text"].strip():
                missed[url] = NO_TEXT
            else:
                pages[url] = page
    return pages, missed, None


LINK_TARGET = re.compile(r"\]\([^)\s]*(?:\s+\"[^\"]*\")?\)")
COUNTER = re.compile(r"^(?:Showing \d+ of \d+ resources|Featured resource \d+ of \d+: .*)$")
CARD = 600                        # a listing shows another page as a card: its title, then at most this much text
NEAR = 300                        # how much of the unchanged paragraph beside a change is shown
MODEL = re.compile(r"^- claude-[a-z0-9-]+$")                # a line of the models a platform page says it works with
MANY_LINES = 8                    # a block of this many lines comes as the lines that changed
OLD = 1500                        # an old paragraph longer than this comes as the parts of it that are gone
ALIKE = 0.4                       # an old paragraph this close to a new one is its old wording

# The parts of a changed page, each under a line of its own. checks.py reads the same lines: what stands under
# BEFORE is no longer true, so no finding may quote it.
UNCHANGED = "=== UNCHANGED, beside the change ==="
BEFORE = "=== BEFORE, the old wording ==="
NOW = "=== NOW, new or changed ==="
REMOVED = "=== REMOVED, no longer on the page ==="


def without_targets(text):
    """A paragraph without the addresses its links lead to: a link that only points elsewhere says nothing new."""
    return LINK_TARGET.sub("]", text)


def listing_lines(blocks, title, titles):
    """The numbers of the blocks that only show another page on a listing: a card (the title of another page as
    a heading, with a little text), and the counters a listing carries."""
    out, sections = set(), []
    for n, block in enumerate(blocks):
        if block["kind"] == "heading" or not sections:
            sections.append([])
        if block["kind"] != "heading":
            sections[-1].append(n)
            if COUNTER.match(block["text"]):
                out.add(n)
    for section in sections:
        if not section:
            continue
        named = blocks[section[0]]["heading"].lstrip("# ").strip()
        if named and named != title and named in titles and sum(len(blocks[n]["text"]) for n in section) <= CARD:
            out.update(section)
    return out


def alike(old, new):
    a, b = old.split(), new.split()
    match = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return match.ratio() if match.real_quick_ratio() >= ALIKE and match.quick_ratio() >= ALIKE else 0.0


def shorter(text, end):
    """The part of an unchanged paragraph that lies next to the change: its end, or its beginning."""
    if len(text) <= NEAR:
        return text
    return "[...] " + text[-NEAR:].split(" ", 1)[-1] if end else text[:NEAR].rsplit(" ", 1)[0] + " [...]"


def gone_parts(old, new):
    """A long old paragraph as the sentences or lines of it that the new one no longer has."""
    if len(old) <= OLD:
        return old
    cut = r"\n" if "\n" in old else r"(?<=[.!?]) "
    stays = set(re.split(cut, new))
    parts, skipped = [], False
    for piece in re.split(cut, old):
        if piece in stays:
            skipped = True
            continue
        parts.append(("[...]\n" if skipped else "") + piece)
        skipped = False
    text = "\n".join(parts)
    return text if len(text) <= 2 * OLD else text[:2 * OLD].rsplit(" ", 1)[0] + " [...]"


def changed_lines(text, other):
    """The numbers of the lines of a code sample or a list that the other wording does not have in that place."""
    a, b = [x.strip() for x in text.split("\n")], [x.strip() for x in other.split("\n")]
    steps = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return [n for step, i1, i2, _, _ in steps if step != "equal" for n in range(i1, i2) if a[n]]


def line_edits(old, new):
    """The edits between two wordings of a code sample: for each, the lines taken out and the lines put in. The two
    stay together, so that putting a line in is never taken for taking it out."""
    a, b = [x.strip() for x in old.split("\n")], [x.strip() for x in new.split("\n")]
    steps = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    pairs = {(tuple(x for x in a[i1:i2] if x), tuple(x for x in b[j1:j2] if x))
             for step, i1, i2, j1, j2 in steps if step != "equal"}
    return pairs - {((), ())}


def is_labels(text, labels):
    """Whether a block of a changelog entry only shows the entry's labels ("Product", "Claude Code"), whose names
    the page's address gives as product=claude-code."""
    if not labels:
        return False
    def plain(x):
        return re.sub(r"[^a-z0-9]+", " ", x.lower().replace("&", " and ")).strip()
    keys = {plain(x.split("=", 1)[0]) for x in labels} | {"account type"}
    names = sorted({plain(x.split("=", 1)[-1]) for x in labels} - {""}, key=len, reverse=True)
    left = plain(text)
    if left in keys:
        return True
    while left:
        name = next((x for x in names if left == x or left.startswith(x + " ")), None)
        if name is None:
            return False
        left = left[len(name):].strip()
    return bool(plain(text))


def cut(text, other):
    """A block of many lines as the lines that differ from its other wording, each with the line above and below
    it. "" when every line of it stands in the other wording. A short block stays whole."""
    lines = text.split("\n")
    changed = changed_lines(text, other)
    if len(lines) < MANY_LINES:
        return text
    show = sorted({m for n in changed for m in (n - 1, n, n + 1) if 0 <= m < len(lines)})
    out, last = [], -1
    for n in show:
        if n != last + 1:
            out.append("[...]")
        out.append(lines[n])
        last = n
    return "\n".join(out + (["[...]"] if show and last != len(lines) - 1 else []))


def hunks_of(old_page, page, url, fresh, standing, gone, titles, edits, sent):
    """What changed on a page, place by place: a list of {before, now, removed, above, below, heading}.

    `fresh` holds the numbers of today's blocks that are new to the watch, `standing` the fingerprints of all
    that stands on a page today, and `gone` those already sent as removed. Text that left this page and stands
    on another one was moved, not taken back. `edits` holds the lines changed inside code samples this day already
    sends, old beside new: a new model name in the same line of a hundred samples is said once. `sent` holds
    the fingerprints of what this day already sends."""
    was = [b for b in blocks_of(old_page["text"])]
    skip = listing_lines(was, old_page["title"], titles)
    was = [(n, b, print_of(b, url)) for n, b in enumerate(was) if b["kind"] != "heading"]
    now = [(n, b, print_of(b, url)) for n, b in enumerate(blocks_of(page["text"])) if b["kind"] != "heading"]
    plain = {without_targets(b["text"]) for _, b, _ in now}
    out, had = [], {m for _, _, m in was}
    steps = difflib.SequenceMatcher(None, [m for _, _, m in was], [m for _, _, m in now], autojunk=False).get_opcodes()
    for step, i1, i2, j1, j2 in steps:
        if step == "equal":
            continue
        new = [(n, b) for n, b, _ in now[j1:j2] if n in fresh]
        left = [(b, mark) for n, b, mark in was[i1:i2]
                if mark not in standing and n not in skip and without_targets(b["text"]) not in plain
                and not is_labels(b["text"], old_page.get("labels"))]
        # New wording that another page already carries hides neither what this page said before nor what it really
        # took away: it stands for the one old paragraph closest to it. When this day already sends that wording,
        # the old paragraph was edited the same way and nothing more is said; otherwise the two are sent together.
        for n, block, mark in now[j1:j2]:
            if n in fresh or mark in had:
                continue
            like = [alike(o["text"], block["text"]) if o["kind"] == block["kind"] else 0.0 for o, _ in left]
            best = max(range(len(left)), key=lambda o: like[o], default=None)
            if best is None or like[best] < ALIKE or any(
                    b["kind"] == left[best][0]["kind"] and alike(left[best][0]["text"], b["text"]) > like[best] for _, b in new):
                continue
            if mark in sent:
                left.pop(best)
            else:
                sent.add(mark)
                new.append((n, block))
        new = [b for _, b in sorted(new, key=lambda x: x[0])]
        close = [[alike(o["text"], b["text"]) if o["kind"] == b["kind"] else 0.0 for b in new] for o, _ in left]
        before, removed, shown, said = [], [], [], set()
        for n, block in enumerate(new):
            best = max(range(len(left)), key=lambda o: close[o][n], default=None)
            if best is None or close[best][n] < ALIKE:
                shown.append(block)
                continue
            other = left[best][0]["text"]
            head = block["text"].startswith("---\n")          # the header block of a platform page, with its models
            if block["kind"] == "code" or head:
                lines = line_edits(other, block["text"])
                if lines and lines <= edits and (not head or all(MODEL.match(x) for pair in lines for part in pair for x in part)):
                    said.add(best)
                    continue
                edits |= lines
            part = cut(block["text"], other)
            if part:
                shown.append(dict(block, text=part))
        for o, (block, mark) in enumerate(left):
            best = max(range(len(new)), key=lambda n: close[o][n], default=None)
            if o in said:
                continue
            if best is not None and close[o][best] >= ALIKE:
                part = cut(block["text"], new[best]["text"])
                if part and not cut(new[best]["text"], block["text"]):
                    removed.append(dict(block, text=part))   # lines taken out, and none put in
                elif part:
                    before.append(dict(block, text=gone_parts(part, new[best]["text"])))
            elif mark not in gone:
                gone.add(mark)
                removed.append(dict(block, text=gone_parts(block["text"], "")))
        new = shown
        if not new and not removed:
            continue
        heading = (new or removed)[0]["heading"]
        last = new[-1]["heading"] if new else heading

        def beside(at, under):
            if 0 <= at < len(now) and now[at][1]["heading"] == under and now[at][1]["kind"] != "row" \
                    and now[at][0] not in fresh:
                return now[at][1]
            return None
        out.append({"heading": heading, "above": beside(j1 - 1, heading), "before": before, "now": new,
                    "removed": removed, "below": beside(j2 if new else j1, last)})
    return out


def compare(kept, today, known, sent, elsewhere=frozenset(), titles=frozenset(), gone=None, edits=None):
    """What is new on today's pages against the pages kept.

    `known` holds the fingerprints of everything that stood on any kept page of any link; `sent` collects what
    this day already sends, so the same new paragraph on two pages is sent once. `elsewhere` holds the
    fingerprints of the pages kept under the other links, `titles` the title of every page, for a link whose
    pages show others as cards. `gone` collects what this day already sends as removed, and `edits` the lines it sends as changed inside code samples.
    Returns a list of (address, change, what to send, characters),
    smallest page first so that a large page which repeats its smaller neighbours adds little. What to send is
    None for a whole page, a list of blocks for a new page that mostly repeats others, and a list of places
    (hunks_of) for a changed page.
    """
    out, gone, edits = [], set() if gone is None else gone, set() if edits is None else edits
    standing = set(elsewhere)
    for url, page in today.items():
        standing |= prints_of(page["text"], url)
    for url, page in kept.items():
        if url not in today:                                 # not opened today, so taken to stand as it was kept
            standing |= prints_of(page["text"], url)
    for url in sorted(today, key=lambda u: (len(today[u]["text"]), u)):
        page, old = today[url], kept.get(url)
        if old is not None and old["text"] == page["text"]:
            continue
        blocks = blocks_of(page["text"])
        skip, plain = set(), set()
        if old is not None:
            skip = listing_lines(blocks, page["title"], titles)
            plain = {without_targets(b["text"]) for b in blocks_of(old["text"]) if "](" in b["text"]}
        fresh, seen_here = [], set()
        for n, block in enumerate(blocks):
            if block["kind"] == "heading" or n in skip:
                continue
            mark = print_of(block, url)
            if mark in known or mark in sent or mark in seen_here:
                continue
            if "](" in block["text"] and without_targets(block["text"]) in plain:
                continue
            seen_here.add(mark)
            fresh.append((n, block))
        sent.update(seen_here)
        if old is not None:
            places = hunks_of(old, page, url, {n for n, _ in fresh}, standing, gone, titles, edits, sent)
            if places:
                size = sum(len(b["text"]) for p in places for b in p["before"] + p["now"] + p["removed"])
                out.append((url, "changed page", places, size))
            continue
        if not fresh:
            continue
        fresh = [b for _, b in fresh]
        size = sum(len(b["text"]) for b in fresh)
        said = sum(len(b["text"]) for b in blocks if b["kind"] != "heading")
        if size >= said * (1 - MOSTLY_KNOWN):
            out.append((url, "new page", None, len(page["text"])))
        else:
            out.append((url, "new page", fresh, size))
    return out


def changed_text(page, places):
    """A changed page as the reader gets it: each place that changed, the old wording above the new."""
    parts = [f"# {page['title']}" if page["title"] else "",
             "Only what changed on this page follows, place by place, each under the heading it sits under."]
    own, heading, shown, below, last = f"# {page['title']}", None, None, None, None
    today = set(page["text"].split("\n"))

    def put(mark, blocks, tables=True):
        nonlocal heading, shown, last
        lines, table = [], None
        for block in blocks:
            if block["heading"] != heading:
                heading, shown, table = block["heading"], None, None
                if lines:
                    parts.append(mark + "\n" + "\n\n".join(lines))
                    lines, last = [], mark
                if heading and heading != own:
                    # What stands under BEFORE ends only at the next mark. So a heading of today goes under its own
                    # mark there, and a heading the page no longer has goes under BEFORE.
                    under = heading not in today if mark == BEFORE else last == BEFORE
                    (lines if under else parts).append(heading)
            if block["kind"] == "row" and block["table"]:
                if tables and block["table"] != shown:
                    lines.append(block["table"] + "\n" + block["text"])
                    shown = table = block["table"]
                elif table == block["table"]:
                    lines[-1] += "\n" + block["text"]
                else:
                    lines.append(block["text"])
                    table = block["table"]
            else:
                table = None
                lines.append(block["text"])
        if lines:
            parts.append(mark + "\n" + "\n\n".join(lines))
            last = mark

    for place in places:
        if place["above"] is not None and place["above"] is not below:
            put(UNCHANGED, [dict(place["above"], text=shorter(place["above"]["text"], True))])
        named = {b["table"] for b in place["now"]}
        put(BEFORE, place["before"], tables=any(b["table"] not in named for b in place["before"]))
        put(NOW, place["now"])
        put(REMOVED, place["removed"])
        if place["below"] is not None:
            put(UNCHANGED, [dict(place["below"], text=shorter(place["below"]["text"], False))])
        below = place["below"]
    return "\n\n".join(p for p in parts if p) + "\n"


def item_text(page, change, blocks):
    """The text of one item, as the reader gets it."""
    if blocks is None:
        return page["text"]
    if change == "changed page":
        return changed_text(page, blocks)
    lead = ("This page is new. Most of it stands word for word on other pages the watch follows, so only the "
            "paragraphs that are new follow, each under the heading it sits under on the page.")
    parts = [f"# {page['title']}" if page["title"] else "", lead]
    heading, table = None, None
    for block in blocks:
        if block["heading"] != heading:
            heading, table = block["heading"], None
            if heading and heading != f"# {page['title']}":
                parts.append(heading)
        if block["kind"] == "row" and block["table"]:
            if block["table"] != table:
                table = block["table"]
                parts.append(table + "\n" + block["text"])
            else:
                parts[-1] += "\n" + block["text"]
        else:
            table = None
            parts.append(block["text"])
    return "\n\n".join(p for p in parts if p) + "\n"


def run(sources, pages_root, out_dir, day, get, only=None):
    """One day's collection. Returns the index it wrote. `get(url, limit)` gives a page's text or None."""
    unknown = sorted(set(only or ()) - {s["id"] for s in sources["sources"]})
    if unknown:
        stop("the reading list does not hold a link named " + ", ".join(u[:20] for u in unknown))
    rows = [s for s in sources["sources"] if not only or s["id"] in only]
    groups = []                                             # (folder, name, short, ids, source block, changelog?)
    # The changelog is one place read under several of the owner's links, and its entries are kept in one
    # folder. So when any of those links is asked for, it is compared under all of them: an entry kept today
    # is not new tomorrow, and would never reach the reader under a label that was left out.
    watched = [s for s in sources["sources"] if s["kind"] == "changelog"]
    if any(s["kind"] == "changelog" for s in rows):
        block = dict(sources["changelog"], kind="changelog")
        groups.append(("changelog", block["name"], block["short"], [s["id"] for s in watched], block, True))
    for s in rows:
        if s["kind"] != "changelog":
            groups.append((s["id"], s["name"], s["short"], [s["id"]], s, False))
    labels = {s["label"] for s in watched}

    def ours(page):
        return any(label in labels for label in page.get("labels") or ())

    every = {}                                              # every folder of pages kept, also those not read today
    if os.path.isdir(pages_root):
        for folder in sorted(os.listdir(pages_root)):
            every[folder] = read_pages(pages_root, folder)
    prints = {}                                             # each folder's own, to tell what stands elsewhere
    for folder, kept in every.items():
        prints[folder] = set()
        for url, page in kept.items():
            prints[folder] |= prints_of(page["text"], url)
    known = set().union(*prints.values())
    titles = {page["title"] for kept in every.values() for page in kept.values()} - {""}

    report, found, sent, to_keep, links, held = {}, [], set(), [], [], []
    removed, edits = set(), set()                           # what this day already sends as removed, and as
                                                            # changed lines of code samples
    for folder, name, short, ids, block, is_changelog in groups:
        kept = every.get(folder, {})
        state = read_link(pages_root, folder)
        listed_before = len(set(kept) - set(state["gone"]))  # the pages the link listed when it was last compared
        today, missed, problem = gather(block, is_changelog, get)
        line = {"links": ids, "name": name, "pages_kept_before": len(kept), "pages_read": len(today),
                "not_read": len(missed), "new": 0, "changed": 0, "no_longer_listed": 0, "kept_unsent": 0,
                "first_run": False}
        report[folder] = line
        if problem is None and not today:
            problem = "none of its pages could be opened" if missed else "it listed no pages"
        if problem is None and is_changelog and any(ours(p) for p in kept.values()) \
                and not any(ours(p) for p in today.values()):
            # The site, or the way its labels are read, broke. Going on would keep every entry without its
            # labels, and no new entry would ever be the owner's again, without a word.
            problem = "none of its entries showed one of the owner's labels, where entries kept do, so it was left alone today"
        if problem is None and listed_before and len(today) < listed_before * FEWER_PAGES:
            problem = f"it gave {len(today)} pages where {listed_before} were listed before, so it was left alone today"
        if problem is not None:
            line["problem"] = problem
            continue
        gone = set(kept) - set(today) - set(missed)
        line["no_longer_listed"] = len(gone)
        waited = set(state["not_yet_read"])                  # listed on the first run and not read since
        empty_once = set(state["empty_once"]) & waited       # those of them that have opened with no text once
        empty_now = {u for u, why in missed.items() if why == NO_TEXT}
        labelled = set(state["labelled"])                    # changelog entries that stood under an owner's label
        unsent = {}                                          # kept without ever being sent: {address: why}
        if is_changelog:
            # A link the reading list did not name the last time (a new link, or a label the site renamed and
            # the list now follows) brings entries that are kept under its label already. They are old to the
            # watch, as on a link's first run, and they are listed, because the reader never had them.
            under_new = {u for u, p in kept.items() if ours(p)} - labelled
            unsent.update((u, NEW_LABEL) for u in under_new)
            labelled |= under_new
            # Judged only by entries that were read today: one that could not be opened says nothing.
            quiet = [s["id"] for s in watched
                     if any(s["label"] in (kept[u].get("labels") or ()) for u in today if u in kept)
                     and not any(s["label"] in (p.get("labels") or ()) for p in today.values())]
            if quiet:
                line["label_not_seen"] = quiet
        if not kept:
            line["first_run"] = True                         # its first read is a job of its own
            waited, empty_once = set(missed), empty_now
        else:
            unsent.update((u, LATE) for u in waited & set(today) if not is_changelog or ours(today[u]))
            mine = {u: p for u, p in today.items() if u in kept or u not in waited}
            if is_changelog:                                 # of the changelog, the entries under the owner's links
                mine = {u: p for u, p in mine.items() if ours(p)}
                for url in sorted(u for u in mine if u in kept and u not in labelled):
                    page = mine.pop(url)                     # it was kept unsent, so every word of it is known: the
                    line["new"] += 1                         # day it first gets one of the owner's labels it goes whole
                    found.append({"folder": folder, "name": name, "short": short, "url": url, "change": "new page",
                                  "page": page, "text": item_text(page, "new page", None)})
            elsewhere = set().union(*(p for f, p in prints.items() if f != folder))
            for url, page in today.items():
                if url not in mine:
                    elsewhere |= prints_of(page["text"], url)
            named = titles | {p["title"] for p in today.values()} - {""}
            cards = named if block.get("cards") else frozenset()
            for url, change, blocks, size in compare(kept, mine, known, sent, elsewhere, cards, removed,
                                                     edits):
                page = today[url]
                line["new" if change == "new page" else "changed"] += 1
                found.append({"folder": folder, "name": name, "short": short, "url": url, "change": change,
                              "page": page, "text": item_text(page, change, blocks)})
            # A page stops being waited for when it has opened with text (it was kept just now, unsent) or
            # with no text on two runs (nothing old is hidden there). One empty answer proves nothing, and a
            # page the link does not list today is still waited for.
            empty_now &= waited
            waited -= set(today) | (empty_now & empty_once)
            empty_once = (empty_once | empty_now) & waited
        if is_changelog:
            labelled |= {u for u, p in today.items() if ours(p)}
        line["kept_unsent"] = len(unsent)
        held.extend({"link": folder, "url": u, "why": unsent[u]} for u in sorted(unsent))
        for url, page in today.items():
            if is_changelog and url in kept and url in labelled and not ours(page):
                continue                                     # under none of the owner's labels today: left as it was
            if kept.get(url) is None or kept[url]["text"] != page["text"] or kept[url].get("labels") != page.get("labels") \
                    or kept[url].get("date", "") != (page.get("date") or "") or kept[url]["title"] != page["title"]:
                to_keep.append((folder, url, page))
        after = {"gone": sorted(gone), "not_yet_read": sorted(waited), "empty_once": sorted(empty_once),
                 "labelled": sorted(labelled)}
        if after != state:
            links.append((folder, after))

    os.makedirs(os.path.join(out_dir, "items"), exist_ok=True)
    width = max(2, len(str(len(found))))
    items = []
    for n, f in enumerate(found, 1):
        number = str(n).zfill(width)
        tail = re.sub(r"[^a-z0-9]+", "-", urllib.parse.urlsplit(f["url"]).path.strip("/").split("/")[-1].lower()).strip("-")
        file = f"items/{number}-{f['short']}--{tail[:60] or 'page'}.md"
        date = f["page"].get("date") or "none"
        head = [f"Item: {number}", f"Source: {f['name']}", f"URL: {f['url']}", f"Title: {f['page']['title']}",
                f"Page date: {date}", f"Change: {f['change']}"]
        if f["page"].get("labels"):
            head.append("Labels: " + ", ".join(f["page"]["labels"]))
        with open(os.path.join(out_dir, file), "w", encoding="utf-8") as out:
            out.write("\n".join(head) + "\n\n----\n\n" + f["text"])
        items.append({"item": number, "file": "day/" + file, "source": f["name"], "url": f["url"],
                      "title": f["page"]["title"], "page_date": date, "change": f["change"],
                      "characters": len(f["text"])})
    index = {"day": day, "items": items, "links": report, "kept_unsent": held}
    with open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8") as out:
        json.dump(index, out, indent=1, ensure_ascii=False)
        out.write("\n")
    for folder, url, page in to_keep:                        # the day's items are on disk before a page moves on
        write_page(pages_root, folder, url, page)
    for folder, state in links:
        write_link(pages_root, folder, state)
    return index


def public_lines(index):
    """What a public log may show: counts for each link and for the day, never an address or a page's words."""
    out = []
    for folder, line in index["links"].items():
        who = "links " + ", ".join(line["links"])
        if line.get("problem"):
            out.append(f"{who}: NOT COMPARED, {line['problem']}")
        elif line["first_run"]:
            out.append(f"{who}: first run, {line['pages_read']} pages kept, {line['not_read']} not read; nothing sent to the reader")
        else:
            unsent = f", {line['kept_unsent']} kept without being sent" if line.get("kept_unsent") else ""
            out.append(f"{who}: {line['pages_read']} pages read, {line['new']} new, {line['changed']} changed, "
                       f"{line['not_read']} not read, {line['no_longer_listed']} no longer listed{unsent}")
    size = sum(i["characters"] for i in index["items"])
    out.append(f"collected: {len(index['items'])} items for the reader, {size} characters")
    return out


def last_index(days_root, day):
    """The index of the newest day collected before `day` (day folders are named by their date), or None."""
    if not days_root or not os.path.isdir(days_root):
        return None
    names = [n for n in os.listdir(days_root) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", n) and n < day]
    for name in sorted(names, reverse=True):
        try:
            with open(os.path.join(days_root, name, "day", "index.json"), encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("links"), dict):
            return doc
    return None


def problem_report(index, before):
    """The run's last line, and whether the same went wrong for the same link on two collected days running.

    A link that could not be compared once is said and compared again the next day: a site is sometimes down.
    So is a link whose label no changelog entry showed. The same link on the day before as well is not chance,
    so the run then fails where it is seen."""
    def unseen(doc):
        return {i for line in doc.values() if isinstance(line, dict) for i in line.get("label_not_seen") or ()}

    today = {folder: line for folder, line in index["links"].items() if line.get("problem")}
    quiet = sorted(unseen(index["links"]))
    if not today and not quiet:
        return "Problem report: none", False
    earlier = (before or {}).get("links", {})
    again = [folder for folder in today if isinstance(earlier.get(folder), dict) and earlier[folder].get("problem")]
    quiet_again = sorted(set(quiet) & unseen(earlier))
    parts = []
    if today:
        said = "; ".join(f"links {', '.join(line['links'])}: not compared, {line['problem']}" for line in today.values())
        parts.append(f"{said}. Their kept pages are untouched, and they are compared again on the next run.")
    if quiet:
        said = "; ".join(f"links {i}: no changelog entry showed its label today, where entries kept do" for i in quiet)
        parts.append(f"{said}. Nothing new reaches the reader under such a link until the reading list names the "
                     "label the site shows.")
    if again:
        parts.append("Not compared on two days running: links " + ", ".join(i for f in again for i in today[f]["links"]) + ".")
    if quiet_again:
        parts.append("No entry under its label on two days running: links " + ", ".join(quiet_again) + ".")
    return "Problem report: " + " ".join(parts), bool(again or quiet_again)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Collect what is new under the owner's links. No model is involved.")
    parser.add_argument("--sources", required=True)
    parser.add_argument("--pages", required=True, help="the folder of kept pages, in the private repository")
    parser.add_argument("--out", required=True, help="the day's folder to write, which must not exist yet")
    parser.add_argument("--day", required=True)
    parser.add_argument("--only", default="", help="link ids, separated by commas")
    parser.add_argument("--earlier", default="", help="the folder that holds the earlier days, for the problem report")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.day):
        stop("--day is a date such as 2026-12-22")
    if os.path.exists(os.path.join(args.out, "index.json")):
        stop("this day was already collected; a day is collected once")
    with open(args.sources, encoding="utf-8") as f:
        sources = json.load(f)
    hosts = set()
    for block in sources["sources"] + [sources["changelog"]]:
        for key in ("file", "sitemap"):
            if block.get(key):
                host = urllib.parse.urlsplit(block[key]).hostname
                hosts.update({host, "www." + host})        # a site may answer under either name
    only = {x.strip() for x in args.only.split(",") if x.strip()} or None
    index = run(sources, args.pages, args.out, args.day, lambda url, limit: _text(fetch(url, limit, hosts)), only)
    for line in public_lines(index):
        print(line)
    report, twice = problem_report(index, last_index(args.earlier, args.day))
    print(report)
    if twice:
        return 4                                             # the same link, on two days running
    return 3 if report != "Problem report: none" else 0      # 3: collected, and the report names a link


if __name__ == "__main__":
    sys.exit(main())
