"""Tests of the AI watch's collector (collect.py). No model is involved, and nothing here reaches a real site.

Each test is named by the rule it holds. The sites, pages and versions are made up; a "site" is a dictionary
from an address to the text it would answer with, and a missing address is a page that cannot be opened.
Run: python3 -m unittest ai-watch/test_collector.py
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


collect = load("ai_watch_collect", os.path.join(HERE, "collect.py"))
checks = load("checks", os.path.join(HERE, "checks.py"))

DOCS = "https://docs.example.com/docs/en/"
SITE = "https://site.example.com/"
BLOG = "https://blog.example.com/"

SOURCES = {
    "changelog": {"sitemap": SITE + "sitemap.xml", "pages": r"^https://site\.example\.com/changelog/[a-z0-9-]+$",
                  "name": "Example changelog", "short": "changelog"},
    "sources": [
        {"id": "S1", "link": SITE + "changelog?product=the-tool", "kind": "changelog", "label": "product=the-tool"},
        {"id": "S2", "link": SITE + "changelog?account=individual", "kind": "changelog", "label": "account=individual"},
        {"id": "S6", "link": DOCS, "kind": "one_file", "name": "Example docs", "short": "example-docs",
         "file": "https://docs.example.com/docs/all.txt", "format": "title_source",
         "pages": r"^https://docs\.example\.com/docs/en/[a-z0-9/-]+$"},
        {"id": "S7", "link": BLOG, "kind": "sitemap", "name": "Example articles", "short": "example-blog",
         "sitemap": BLOG + "sitemap.xml", "pages": r"^https://blog\.example\.com/blog/[a-z0-9-]+/$",
         "text": "markdown_twin"},
        {"id": "S8", "cards": True, "link": SITE + "resources", "kind": "sitemap", "name": "Example resources", "short": "resources",
         "sitemap": SITE + "sitemap.xml", "pages": r"^https://site\.example\.com/resources(/[a-z0-9/-]*)?$",
         "text": "html"},
    ],
}

TABLE = ["| Setting | What it does |", "| --- | --- |"] + [f"| option{n} | Does thing number {n}. |" for n in range(1, 41)]


def docs_file(pages):
    """An all-pages file in the form of the made-up docs site: {name: (title, body)}."""
    return "".join(f"# {title}\nSource: {DOCS}{name}\n\n{body.strip()}\n\n" for name, (title, body) in pages.items())


def sitemap(entries):
    return "<urlset>" + "".join(
        f"<url><loc>{url}</loc>" + (f"<lastmod>{date}T08:00:00Z</lastmod>" if date else "") + "</url>"
        for url, date in entries.items()) + "</urlset>"


def entry_page(title, date, labels, paragraphs, code="n0nce-1"):
    tags = "".join(f'<a href="/changelog?{label}">{label.split("=")[1]}</a>' for label in labels)
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return (f"<html><head><title>{title} | Example</title><script nonce='{code}'>var a = '{code}';</script></head><body>"
            f"<nav><a href='/changelog?product=other-tool'>All updates</a></nav><main>"
            f"<div><a href='/changelog?stage=ga'><span>Generally available</span></a><span>{date}</span></div>"
            f"<h1>{title}</h1><div>Product</div><div>{tags}</div>{body}"
            f"<h2>Earlier updates</h2><div><a href='/changelog?product=the-tool'>The tool</a>"
            f"<a href='/changelog/older'>An older entry about something else</a></div></main>"
            f"<footer>Copyright, all rights kept</footer></body></html>")


def resource_page(title, paragraphs, code="n0nce-1"):
    return (f"<html><head><script nonce='{code}'>x()</script></head><body><main><h1>{title}</h1>"
            + "".join(f"<p>{p}</p>" for p in paragraphs) + f"</main><div>token {code}</div></body></html>")


class Blocks(unittest.TestCase):
    def test_a_paragraph_is_one_block_and_knows_the_heading_above_it(self):
        blocks = collect.blocks_of("# Page\n\nFirst line\nof one paragraph.\n\n## Part two\n\nSecond paragraph.\n")
        self.assertEqual([(b["kind"], b["text"], b["heading"]) for b in blocks], [
            ("heading", "# Page", "# Page"),
            ("text", "First line\nof one paragraph.", "# Page"),
            ("heading", "## Part two", "## Part two"),
            ("text", "Second paragraph.", "## Part two")])

    def test_every_row_of_a_table_is_a_block_that_remembers_its_tables_header(self):
        blocks = collect.blocks_of("## Settings\n\n" + "\n".join(TABLE[:5]) + "\n\nAfter the table.\n")
        rows = [b for b in blocks if b["kind"] == "row"]
        self.assertEqual([r["text"] for r in rows], [TABLE[0], TABLE[2], TABLE[3], TABLE[4]])
        self.assertIsNone(rows[0]["table"])
        self.assertEqual(rows[2]["table"], TABLE[0] + "\n" + TABLE[1])
        self.assertEqual(blocks[-1]["kind"], "text")

    def test_the_line_under_a_tables_header_is_known_in_every_way_the_docs_write_it(self):
        for rule in ("| --- | --- |", "| :- | :- |", "| - | - |", "|:---:|---:|"):
            blocks = collect.blocks_of("| Flag | Use |\n" + rule + "\n| --fast | Skips checks |\n")
            self.assertEqual([b["text"] for b in blocks], ["| Flag | Use |", "| --fast | Skips checks |"], rule)
            self.assertEqual(blocks[1]["table"], "| Flag | Use |\n" + rule)

    def test_a_code_sample_stays_whole_with_its_empty_lines_and_whatever_it_holds(self):
        code = "```bash\n# not a heading\n\n| not | a table |\necho done\n```"
        blocks = collect.blocks_of("Before.\n\n" + code + "\n\nAfter.\n")
        self.assertEqual([b["kind"] for b in blocks], ["text", "code", "text"])
        self.assertEqual(blocks[1]["text"], code)

    def test_a_code_sample_inside_a_longer_fence_does_not_end_it(self):
        code = "````md\nUse it like this:\n```\nrun\n```\nThat is all.\n````"
        blocks = collect.blocks_of(code + "\n\nAfter.\n")
        self.assertEqual([b["kind"] for b in blocks], ["code", "text"])

    def test_a_code_sample_that_is_never_closed_stays_whole(self):
        blocks = collect.blocks_of("Before.\n\n```\nline one\n\nline two\n")
        self.assertEqual([b["kind"] for b in blocks], ["text", "code"])
        self.assertIn("line two", blocks[1]["text"])


class WebPage(unittest.TestCase):
    def test_only_the_main_part_is_read_and_scripts_navigation_and_footer_are_left_out(self):
        title, text, _, _ = collect.main_text(entry_page("A new command", "Dec 3, 2026", ["product=the-tool"], ["It runs."]))
        self.assertEqual(title, "A new command")
        self.assertIn("It runs.", text)
        for left_out in ("All updates", "Copyright", "n0nce", "var a"):
            self.assertNotIn(left_out, text)

    def test_words_set_off_inside_a_sentence_keep_their_place(self):
        raw = "<main><p>See the <a href='/g'>gateway guide</a>. Use <b>bold</b>, then <code>tool run</code>.</p></main>"
        self.assertEqual(collect.main_text(raw)[1], "See the gateway guide. Use bold, then `tool run`.\n")

    def test_a_page_with_no_main_part_still_leaves_out_scripts_styles_navigation_and_footer(self):
        raw = ("<html><head><title>Plain page | Example</title><style>p { color: red }</style></head><body>"
               "<nav><a href='/'>Home</a></nav><script>track('n0nce')</script><p>The one paragraph.</p>"
               "<footer>Copyright</footer></body></html>")
        title, text, _, _ = collect.main_text(raw)
        self.assertEqual((title, text), ("Plain page | Example", "The one paragraph.\n"))

    def test_a_page_that_carries_a_new_security_code_on_every_download_reads_the_same(self):
        one = collect.main_text(resource_page("A guide", ["Step one.", "Step two."], code="aaa111"))
        two = collect.main_text(resource_page("A guide", ["Step one.", "Step two."], code="zzz999"))
        self.assertEqual(one[1], two[1])

    def test_headings_lists_tables_and_code_samples_keep_their_shape(self):
        raw = ("<main><h1>Guide</h1><h2>Set up</h2><p>Run <code>tool init</code> first.</p><ul><li>One</li><li>Two</li></ul>"
               "<table><tr><th>Flag</th><th>Use</th></tr><tr><td>--fast</td><td>Skips <b>checks</b></td></tr></table>"
               "<pre><code>tool init\n  --fast</code></pre><p>Line one<br>line two</p></main>")
        _, text, _, _ = collect.main_text(raw)
        self.assertEqual(text, "# Guide\n\n## Set up\n\nRun `tool init` first.\n\n- One\n\n- Two\n\n"
                               "| Flag | Use |\n| --fast | Skips checks |\n\n```\ntool init\n  --fast\n```\n\n"
                               "Line one\n\nline two\n")
        kinds = [b["kind"] for b in collect.blocks_of(text)]
        self.assertEqual(kinds, ["heading", "heading", "text", "text", "text", "row", "row", "code", "text", "text"])

    def test_a_changelog_entry_gives_its_title_date_labels_and_own_text_and_nothing_of_the_earlier_updates(self):
        entry = collect.changelog_entry(entry_page("Lock the effort level", "Dec 8, 2026",
                                                   ["product=the-tool", "account=team"], ["Admins can lock it.", "It needs 3.4."]))
        self.assertEqual(entry["title"], "Lock the effort level")
        self.assertEqual(entry["date"], "Dec 8, 2026")
        self.assertEqual(entry["labels"], ["stage=ga", "product=the-tool", "account=team"])
        self.assertIn("Generally available Dec 8, 2026\n", entry["text"])
        self.assertIn("\nthe-tool team\n", entry["text"])                 # two labels side by side stay two words
        self.assertIn("Admins can lock it.", entry["text"])
        self.assertNotIn("Earlier updates", entry["text"])
        self.assertNotIn("An older entry", entry["text"])

    def test_a_label_that_stands_only_under_the_earlier_updates_is_not_the_entrys(self):
        entry = collect.changelog_entry(entry_page("For teams only", "Dec 9, 2026", ["account=team"], ["Teams get it."]))
        self.assertEqual(entry["labels"], ["stage=ga", "account=team"])


class Lists(unittest.TestCase):
    def test_a_sitemap_gives_the_pages_under_the_link_with_their_dates(self):
        xml = sitemap({BLOG + "blog/first-post/": "2026-12-16", BLOG + "blog/second-post/": "", BLOG + "terms/": "2026-01-01",
                       "https://elsewhere.example.org/blog/third-post/": "2026-12-01"})
        pages = collect.sitemap_pages(xml, SOURCES["sources"][3]["pages"])
        self.assertEqual(pages, {BLOG + "blog/first-post/": "2026-12-16", BLOG + "blog/second-post/": ""})

    def test_an_all_pages_file_is_cut_into_its_pages_and_other_languages_are_left_out(self):
        text = docs_file({"hooks": ("Hooks", "A hook runs a command."), "settings": ("Settings", "Settings live in a file.")})
        text += "# Ajustes\nSource: https://docs.example.com/docs/es/settings\n\nEn un archivo.\n"
        pages = collect.one_file_pages(text, "title_source", SOURCES["sources"][2]["pages"])
        self.assertEqual(sorted(pages), [DOCS + "hooks", DOCS + "settings"])
        self.assertEqual(pages[DOCS + "hooks"][0], "Hooks")
        self.assertIn("A hook runs a command.", pages[DOCS + "hooks"][1])
        self.assertNotIn("Settings live", pages[DOCS + "hooks"][1])

    def test_a_file_whose_pages_open_with_a_header_block_is_cut_without_the_next_pages_menu_headings(self):
        text = ("---\ntitle: Thinking\ndescription: How it thinks\nurl: https://docs.example.com/docs/en/thinking\n---\n\n"
                "It thinks before it answers.\n\n# Guides\n\n## Build\n\n"
                "---\ntitle: \"Caching\"\nurl: https://docs.example.com/docs/en/caching\n---\n\nIt keeps a prefix.\n")
        pages = collect.one_file_pages(text, "front_matter", SOURCES["sources"][2]["pages"])
        self.assertEqual(sorted(pages), [DOCS + "caching", DOCS + "thinking"])
        self.assertTrue(pages[DOCS + "thinking"][1].rstrip().endswith("It thinks before it answers."))
        self.assertEqual(pages[DOCS + "caching"][0], "Caching")


class Days(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pages = os.path.join(self.tmp.name, "pages")
        self.docs = {"hooks": ("Hooks", "## What a hook is\n\nA hook runs a command.\n\n## Settings\n\n" + "\n".join(TABLE)),
                     "review": ("Review", "A review reads the change.\n\nIt posts findings.")}
        self.site = {}
        self.put_docs()
        self.site[BLOG + "sitemap.xml"] = sitemap({BLOG + "blog/first-post/": "2026-12-01"})
        self.site[BLOG + "blog/first-post.md"] = "# First post\n\nAn article about the first thing.\n"
        self.entries = {"lock-effort": entry_page("Lock the effort level", "Dec 8, 2026", ["product=the-tool"], ["Admins can lock it."]),
                        "sheets": entry_page("Sheets for everyone", "Dec 9, 2026", ["product=other-tool"], ["Sheets are here."])}
        self.resources = {"resources/guide-one": resource_page("Guide one", ["Step one.", "Step two."])}
        self.put_site()
        self.n = 0

    def put_docs(self):
        self.site["https://docs.example.com/docs/all.txt"] = docs_file(self.docs)

    def put_site(self):
        listed = {SITE + "changelog/" + name: "" for name in self.entries}
        listed.update({SITE + name: "" for name in self.resources})
        self.site[SITE + "sitemap.xml"] = sitemap(listed)
        for name, raw in self.entries.items():
            self.site[SITE + "changelog/" + name] = raw
        for name, raw in self.resources.items():
            self.site[SITE + name] = raw

    def day(self, only=None, sources=None):
        self.n += 1
        self.root = os.path.join(self.tmp.name, f"day-{self.n}")
        return collect.run(sources or SOURCES, self.pages, os.path.join(self.root, "day"), f"2026-12-{20 + self.n}",
                           lambda url, limit: self.site.get(url), only)

    def item(self, index, n=0):
        with open(os.path.join(self.root, index["items"][n]["file"]), encoding="utf-8") as f:
            return f.read()

    def news(self, index, n=0):
        """What an item says is new: its text without the old wording and the unchanged paragraphs beside a change."""
        parts = re.split(r"(?m)^(=== [A-Z]+, .* ===)$", self.item(index, n))
        return "".join(parts[:1] + [t for m, t in zip(parts[1::2], parts[2::2]) if m in (collect.NOW, collect.REMOVED)])

    def test_a_links_first_run_keeps_its_pages_and_sends_nothing(self):
        index = self.day()
        self.assertEqual(index["items"], [])
        self.assertTrue(all(line["first_run"] for line in index["links"].values()))
        self.assertEqual(index["links"]["S6"]["pages_read"], 2)
        kept = collect.read_pages(self.pages, "S6")
        self.assertEqual(kept[DOCS + "hooks"]["title"], "Hooks")
        self.assertIn("A hook runs a command.", kept[DOCS + "hooks"]["text"])

    def test_a_links_first_run_and_a_day_with_no_change_list_no_page_as_kept_unsent(self):
        first = self.day()
        self.assertEqual(first["kept_unsent"], [])
        self.assertEqual({line["kept_unsent"] for line in first["links"].values()}, {0})
        self.assertEqual(self.day()["kept_unsent"], [])

    def test_a_day_with_no_change_sends_nothing(self):
        self.day()
        index = self.day()
        self.assertEqual(index["items"], [])
        self.assertEqual([line["first_run"] for line in index["links"].values()], [False] * 4)
        self.assertEqual(sum(line["new"] + line["changed"] for line in index["links"].values()), 0)

    def test_a_new_page_is_sent_whole(self):
        self.day()
        self.docs["goals"] = ("Goals", "## Set a goal\n\nA goal says when the work is done.\n\nRun `/goal` to set one.")
        self.put_docs()
        index = self.day()
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(DOCS + "goals", "new page")])
        text = self.item(index)
        self.assertIn("# Goals\nSource: " + DOCS + "goals", text)
        self.assertIn("A goal says when the work is done.", text)
        self.assertIn("Run `/goal` to set one.", text)

    def test_a_changed_page_is_sent_as_its_new_paragraphs_under_their_headings(self):
        self.day()
        title, body = self.docs["hooks"]
        self.docs["hooks"] = (title, body.replace("A hook runs a command.", "A hook runs a command.\n\nA hook stops after ten minutes."))
        self.put_docs()
        index = self.day()
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(DOCS + "hooks", "changed page")])
        text = self.item(index).split("\n----\n")[1]
        self.assertIn("Only what changed on this page follows", text)
        self.assertIn(f"## What a hook is\n\n{collect.UNCHANGED}\nA hook runs a command.\n\n{collect.NOW}\n"
                      "A hook stops after ten minutes.", text)
        self.assertNotIn("A hook runs a command.", self.news(index))
        self.assertNotIn("option7", text)
        self.assertEqual(index["links"]["S6"]["changed"], 1)

    def test_one_changed_row_comes_with_its_tables_header_and_not_with_the_whole_table(self):
        self.day()
        title, body = self.docs["hooks"]
        self.docs["hooks"] = (title, body.replace("Does thing number 7.", "Does thing number 7, and since 3.4 also 8."))
        self.put_docs()
        text = self.item(self.day()).split("\n----\n")[1]
        self.assertIn(f"## Settings\n\n{collect.BEFORE}\n| option7 | Does thing number 7. |\n\n{collect.NOW}\n" + TABLE[0] + "\n" + TABLE[1] + "\n| option7 | Does thing number 7, and since 3.4 also 8. |", text)
        self.assertNotIn("option6", text)
        self.assertNotIn("option8 ", text)

    def change(self, name, old, new):
        title, body = self.docs[name]
        self.assertIn(old, body)
        self.docs[name] = (title, body.replace(old, new))
        self.put_docs()

    def test_a_rewritten_paragraph_comes_with_its_old_wording_above_it(self):
        self.day()
        self.change("review", "It posts findings.", "It posts findings and a summary.")
        text = self.item(self.day())
        self.assertIn(f"{collect.UNCHANGED}\nA review reads the change.\n\n{collect.BEFORE}\nIt posts findings.\n\n"
                      f"{collect.NOW}\nIt posts findings and a summary.", text)

    def test_the_line_a_new_list_belongs_to_comes_with_it(self):
        self.docs["review"] = ("Review", "Start a review in one of these ways:\n\nType the command.\n\nThat is all.")
        self.put_docs()
        self.day()
        self.change("review", "Type the command.", "Type the command.\n\nPress the button.")
        text = self.item(self.day())
        self.assertIn(f"{collect.UNCHANGED}\nType the command.\n\n{collect.NOW}\nPress the button.\n\n"
                      f"{collect.UNCHANGED}\nThat is all.", text)

    def test_text_taken_off_a_page_is_sent_as_removed(self):
        self.day()
        self.change("review", "\n\nIt posts findings.", "")
        index = self.day()
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(DOCS + "review", "changed page")])
        self.assertIn(f"{collect.REMOVED}\nIt posts findings.", self.item(index))
        self.assertNotIn(collect.NOW, self.item(index))
        self.assertEqual(self.day()["items"], [])                 # said once

    def test_text_that_moved_to_another_page_is_not_sent_as_removed(self):
        self.day()
        self.change("review", "\n\nIt posts findings.", "")
        self.change("hooks", "A hook runs a command.", "A hook runs a command.\n\nIt posts findings.")
        self.assertEqual(self.day()["items"], [])

    def test_a_row_taken_out_of_a_table_comes_with_the_tables_header(self):
        self.day()
        self.change("hooks", "| option7 | Does thing number 7. |\n", "")
        text = self.item(self.day())
        self.assertIn(f"{collect.REMOVED}\n" + "\n".join(TABLE[:2]) + "\n| option7 | Does thing number 7. |", text)
        self.assertNotIn("option6", text)

    SAMPLE = "```python\n" + "\n".join(f"line_{n} = {n}" for n in range(20)) + "\nmodel = 'old'\nend = 1\n```"

    def test_a_long_code_sample_comes_as_the_lines_that_changed_with_the_line_above_and_below(self):
        self.docs["review"] = ("Review", self.SAMPLE)
        self.put_docs()
        self.day()
        self.change("review", "'old'", "'new'")
        text = self.item(self.day())
        self.assertIn(f"{collect.BEFORE}\n[...]\nline_19 = 19\nmodel = 'old'\nend = 1\n[...]\n\n"
                      f"{collect.NOW}\n[...]\nline_19 = 19\nmodel = 'new'\nend = 1\n[...]", text)
        self.assertNotIn("line_7", text)

    def test_the_same_edit_in_the_code_samples_of_many_pages_is_sent_once_and_another_edit_still_comes(self):
        self.docs["review"] = ("Review", self.SAMPLE)
        self.docs["score"] = ("Score", self.SAMPLE.replace("line_3 = 3", "line_3 = 'three'"))
        self.docs["count"] = ("Count", self.SAMPLE.replace("line_4 = 4", "line_4 = 'four'"))
        self.put_docs()
        self.day()
        for name in ("review", "score", "count"):
            self.change(name, "'old'", "'new'")
        self.change("count", "line_9 = 9", "line_9 = 'nine'")
        index = self.day()
        self.assertEqual(len(index["items"]), 2)
        self.assertIn("line_9 = 'nine'", "".join(self.news(index, n) for n in range(2)))

    def test_a_model_added_to_the_header_of_many_pages_is_said_once_and_a_status_every_time(self):
        head = "---\ntitle: {0}\nstatus: beta\nzdr: yes\nnote: none\nmodels:\n- claude-a-1\n- claude-a-0\n- claude-b-1\n---\n\nPage {0}."
        for name in ("one", "two", "three"):
            self.docs[name] = (name, head.format(name))
        self.put_docs()
        self.day()
        for name in ("one", "two", "three"):
            self.change(name, "models:\n", "models:\n- claude-a-2\n")
        self.assertEqual(len(self.day()["items"]), 1)
        for name in ("one", "two", "three"):
            self.change(name, "status: beta", "status: ga")
        self.assertEqual(len(self.day()["items"]), 3)

    def test_a_line_taken_out_of_a_long_list_is_sent_as_removed(self):
        self.docs["review"] = ("Review", "\n".join(f"- choice {n}" for n in range(12)))
        self.put_docs()
        self.day()
        self.change("review", "- choice 5\n", "")
        text = self.item(self.day())
        self.assertIn(f"{collect.REMOVED}\n[...]\n- choice 4\n- choice 5\n- choice 6\n[...]", text)
        self.assertNotIn(collect.BEFORE, text)

    def test_a_link_that_only_leads_somewhere_else_is_not_a_change(self):
        self.docs["review"] = ("Review", "Read [the guide](https://docs.example.com/a) first.")
        self.put_docs()
        self.day()
        self.change("review", "/a)", "/b)")
        self.assertEqual(self.day()["items"], [])
        self.change("review", "the guide", "the long guide")
        self.assertEqual(len(self.day()["items"]), 1)

    def test_a_listing_that_only_shows_other_pages_is_not_a_change(self):
        page = "<html><body><main><h1>All resources</h1><p>Everything we wrote.</p>{}<p>Showing {} of {} resources</p></main></body></html>"
        self.resources["resources/all"] = page.format("", 1, 1)
        self.put_site()
        self.day()
        self.resources["resources/guide-two"] = resource_page("Guide two for teams", ["Another step."])
        self.resources["resources/all"] = page.format("<h3>Guide two for teams</h3><p>A guide with one more step.</p>", 2, 2)
        self.put_site()
        self.assertEqual([i["url"] for i in self.day()["items"]], [SITE + "resources/guide-two"])

    def test_a_section_that_shares_its_name_with_a_page_is_still_followed_when_it_holds_more_than_a_card(self):
        self.docs["review"] = ("Review", "## Hooks\n\n" + "\n\n".join(f"Sentence {n} says something about it, at some length and in full." for n in range(12)))
        self.put_docs()
        self.day()
        self.change("review", "Sentence 3 says", "Sentence 3 now says")
        self.assertIn("Sentence 3 now says", self.news(self.day()))

    def test_a_short_section_of_a_docs_page_named_after_another_page_is_still_followed(self):
        self.docs["review"] = ("Review", "Intro line.\n\n## Hooks\n\nHooks time out after 10 minutes.")
        self.put_docs()
        self.day()
        self.change("review", "10 minutes", "60 seconds")
        self.assertIn("Hooks time out after 60 seconds.", self.news(self.day()))

    CODE = "```\n" + "\n".join(f"line{n}: {n}" for n in range(12)) + "\n{}\n```"

    def test_the_opposite_edit_of_a_code_sample_is_not_the_same_edit(self):
        self.docs["hooks"] = ("Hooks", "## One\n\n" + self.CODE.format("speed: 10"))
        self.docs["review"] = ("Review", "## Two\n\nOther words here.\n\n" + self.CODE.format("speed: 20\nlast: 1"))
        self.put_docs()
        self.day()
        self.change("hooks", "speed: 10", "speed: 20")
        self.change("review", "speed: 20", "speed: 10")
        index = self.day()
        self.assertEqual(len(index["items"]), 2)
        self.assertEqual({("speed: 10" in self.news(index, n), "speed: 20" in self.news(index, n)) for n in (0, 1)},
                         {(True, False), (False, True)})

    def test_a_paragraph_reworded_the_same_way_on_two_pages_is_not_called_removed_on_the_second(self):
        for name in ("hooks", "review"):
            title, body = self.docs[name]
            self.docs[name] = (title, body + "\n\nEvery hook times out after 10 minutes of work.")
        self.put_docs()
        self.day()
        for name in ("hooks", "review"):
            self.change(name, "10 minutes of work", "60 seconds of work")
        index = self.day()
        texts = [self.item(index, n) for n in range(len(index["items"]))]
        self.assertEqual(sum("60 seconds" in t.split(collect.NOW)[-1] and collect.BEFORE in t for t in texts), 1)
        self.assertFalse([t for t in texts if collect.REMOVED in t])

    ROWS = "| Plan | Time | Price |\n| --- | --- | --- |\n| Pro | {} | $20 |"

    def test_a_row_taken_off_a_page_is_reported_beside_an_edit_another_page_already_told(self):
        self.docs["hooks"] = ("Hooks", "Plans.\n\n" + self.ROWS.format("5 hours"))
        self.docs["review"] = ("Review", "The plans in full, with their prices.\n\n" + self.ROWS.format("5 hours") + "\n| Team | 7 hours | $30 |")
        self.put_docs()
        self.day()
        self.docs["hooks"] = ("Hooks", "Plans.\n\n" + self.ROWS.format("6 hours"))
        self.docs["review"] = ("Review", "The plans in full, with their prices.\n\n" + self.ROWS.format("6 hours"))
        self.put_docs()
        index = self.day()
        texts = "".join(self.item(index, n).split(collect.REMOVED)[-1] for n in range(len(index["items"])) if collect.REMOVED in self.item(index, n))
        self.assertIn("| Team | 7 hours | $30 |", texts)
        self.assertNotIn("| Pro | 5 hours", texts)

    def test_a_page_that_takes_over_wording_another_page_long_had_is_sent_with_its_old_wording(self):
        for name, time in (("hooks", "10 minutes"), ("review", "60 seconds")):
            title, body = self.docs[name]
            self.docs[name] = (title, body + f"\n\nHooks time out after {time} by default.")
        self.put_docs()
        self.day()
        self.change("hooks", "10 minutes", "60 seconds")
        text = self.item(self.day())
        self.assertIn(collect.BEFORE + "\nHooks time out after 10 minutes by default.", text)
        self.assertIn(collect.NOW + "\nHooks time out after 60 seconds by default.", text)

    def test_a_short_line_taken_out_of_a_changelog_entry_is_reported(self):
        def entry(lines):
            return entry_page("Lock the effort level", "Dec 8, 2026", ["product=the-tool"],
                              ["Admins can lock it.", *lines, "It is on for everyone."])
        self.entries["lock-effort"] = entry(["Works on the Pro plan"])
        self.put_site()
        self.day()
        self.entries["lock-effort"] = entry([])
        self.put_site()
        text = self.item(self.day())
        self.assertIn(collect.REMOVED + "\nWorks on the Pro plan", text)

    def test_only_the_names_of_an_entrys_labels_are_its_label_lines(self):
        labels = ["product=claude", "feature=security-and-compliance", "feature=plugins", "account=enterprise"]
        for text in ("Product", "Account type", "Plugins Security and compliance", "Security & compliance", "Enterprise"):
            self.assertTrue(collect.is_labels(text, labels), text)
        for text in ("- Works on the Pro plan", "| Pro | 10 hours |", "Plugins for all"):
            self.assertFalse(collect.is_labels(text, labels), text)

    def test_the_heading_of_today_may_be_quoted_and_the_heading_it_replaced_may_not(self):
        self.docs["review"] = ("Review", "Intro line.\n\n## Two things to know\n\nThe review reads the change and posts two findings.")
        self.put_docs()
        self.day()
        self.change("review", "Two things to know", "Three things to know about it")
        self.change("review", "posts two findings", "posts three findings")
        now, old = checks._still_said(self.item(self.day()))
        self.assertIn("## Three things to know about it", now)
        self.assertNotIn("## Two things to know", now)
        self.assertIn("## Two things to know", old)

    def test_no_finding_may_quote_the_old_wording_and_one_may_quote_what_was_removed(self):
        self.day()
        self.change("review", "It posts findings.", "It posts findings and a summary.")
        self.change("hooks", "\n\n## Settings", "\n\n## Settings\n\nSettings live in a file.")
        self.day()
        self.change("review", "It posts findings and a summary.", "It posts findings, a summary and a score.")
        self.change("hooks", "\n\nSettings live in a file.", "")
        index = self.day()
        snap = checks.Snapshot(self.root)
        for name, words, code in (("review", "It posts findings and a summary.", "quote_old_wording"),
                                  ("review", "It posts findings, a summary and a score.", None),
                                  ("review", "A review reads the change.", None),
                                  ("hooks", "Settings live in a file.", None)):
            item = next(i for i in index["items"] if i["url"] == DOCS + name)
            finding = {"id": "F01", "item": item["item"], "url": item["url"], "page_date": "none", "heading": "x",
                       "kind": "fact", "what_changed": "It changed.", "page_words": [words], "details": ["none"]}
            doc = {"day": index["day"], "items": [{"item": i["item"], "main_point": "A point."} for i in index["items"]], "findings": [finding]}
            codes = {p["code"] for p in checks.check_findings(doc, snap)["problems"]} - {"item_without_finding"}
            self.assertEqual(codes, {code} if code else set(), words)

    def test_text_that_already_stood_on_another_page_is_not_new(self):
        self.day()
        title, body = self.docs["review"]
        self.docs["review"] = (title, body + "\n\nA hook runs a command.")          # it stands on the hooks page
        self.put_docs()
        self.assertEqual(self.day()["items"], [])

    def test_the_same_new_paragraph_on_two_pages_is_sent_once(self):
        self.day()
        for name in ("hooks", "review"):
            title, body = self.docs[name]
            self.docs[name] = (title, body + "\n\nFrom 3.5 on, both need the new sign-in.")
        self.put_docs()
        index = self.day()
        self.assertEqual(len(index["items"]), 1)
        self.assertIn("From 3.5 on, both need the new sign-in.", self.item(index))

    def test_a_new_page_that_mostly_repeats_known_text_is_sent_as_its_unseen_part(self):
        self.day()
        self.docs["hooks-reference"] = ("Hooks reference", "## Settings\n\n" + "\n".join(TABLE) + "\n\nOnly this line is new.")
        self.put_docs()
        index = self.day()
        text = self.item(index).split("\n----\n")[1]
        self.assertEqual(index["items"][0]["change"], "new page")
        self.assertIn("This page is new. Most of it stands word for word on other pages", text)
        self.assertIn("Only this line is new.", text)
        self.assertNotIn("option7", text)

    def test_a_page_that_could_not_be_opened_today_is_not_gone_and_is_not_new_tomorrow(self):
        self.resources["resources/guide-two"] = resource_page("Guide two", ["Another step."])
        self.resources["resources/guide-three"] = resource_page("Guide three", ["A third step."])
        self.put_site()
        self.day()
        kept = self.site.pop(SITE + "resources/guide-two")
        index = self.day()
        self.assertEqual((index["links"]["S8"]["not_read"], index["links"]["S8"]["no_longer_listed"]), (1, 0))
        self.assertEqual(index["items"], [])
        self.site[SITE + "resources/guide-two"] = kept
        self.assertEqual(self.day()["items"], [])

    def test_a_link_that_lists_far_fewer_pages_than_it_did_is_left_alone_and_reported(self):
        for n in range(8):
            self.docs[f"page-{n}"] = (f"Page {n}", f"Paragraph of page {n}.")
        self.put_docs()
        self.day()
        whole = dict(self.docs)
        self.docs = {"hooks": whole["hooks"], "review": (whole["review"][0], "Everything else vanished.")}
        self.put_docs()
        index = self.day()
        self.assertIn("left alone today", index["links"]["S6"]["problem"])
        self.assertEqual(index["items"], [])
        self.docs = whole
        self.put_docs()
        self.assertEqual(self.day()["items"], [])                # nothing was forgotten, so nothing is new

    def test_a_link_that_cannot_be_opened_is_reported_and_the_others_are_still_collected(self):
        self.day()
        del self.site["https://docs.example.com/docs/all.txt"]
        self.resources["resources/guide-one"] = resource_page("Guide one", ["Step one.", "Step two.", "Step three is new."])
        self.put_site()
        index = self.day()
        self.assertIn("could not be opened", index["links"]["S6"]["problem"])
        self.assertEqual([i["url"] for i in index["items"]], [SITE + "resources/guide-one"])
        self.assertIn("NOT COMPARED", "\n".join(collect.public_lines(index)))

    def test_a_changelog_entry_without_one_of_the_owners_labels_is_kept_but_not_sent(self):
        self.day()
        self.entries["slides"] = entry_page("Slides for teams", "Dec 12, 2026", ["product=other-tool", "account=team"], ["Slides are here."])
        self.put_site()
        index = self.day()
        self.assertEqual(index["items"], [])
        self.assertEqual(collect.read_pages(self.pages, "changelog")[SITE + "changelog/slides"]["labels"],
                         ["stage=ga", "product=other-tool", "account=team"])

    def test_a_changelog_entry_with_one_of_the_owners_labels_is_sent_with_its_date_and_labels(self):
        self.day()
        self.entries["new-flag"] = entry_page("A new flag", "Dec 12, 2026", ["product=other-tool", "account=individual"],
                                              ["The flag <code>--fast</code> needs 3.6 or later."])
        self.put_site()
        index = self.day()
        self.assertEqual([(i["url"], i["page_date"], i["source"]) for i in index["items"]],
                         [(SITE + "changelog/new-flag", "Dec 12, 2026", "Example changelog")])
        text = self.item(index)
        self.assertIn("Labels: stage=ga, product=other-tool, account=individual", text)
        self.assertIn("The flag `--fast` needs 3.6 or later.", text)
        self.assertNotIn("Earlier updates", text)

    def test_a_changelog_entry_whose_words_changed_is_sent_as_its_new_paragraph(self):
        self.day()
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", ["product=the-tool"],
                                                 ["Admins can lock it.", "The lock needs 3.4 or later."])
        self.put_site()
        index = self.day()
        self.assertEqual([i["change"] for i in index["items"]], ["changed page"])
        self.assertIn("The lock needs 3.4 or later.", self.item(index))

    def test_an_item_has_the_header_lines_the_reader_was_tested_with_and_the_checks_can_open_it(self):
        self.day()
        self.docs["goals"] = ("Goals", "A goal says when the work is done.")
        self.put_docs()
        index = self.day()
        head = self.item(index).split("\n\n----\n\n")[0].split("\n")
        self.assertEqual(head, ["Item: 01", "Source: Example docs", "URL: " + DOCS + "goals", "Title: Goals",
                                "Page date: none", "Change: new page"])
        self.assertEqual(index["items"][0], {"item": "01", "file": "day/items/01-example-docs--goals.md",
                                             "source": "Example docs", "url": DOCS + "goals", "title": "Goals",
                                             "page_date": "none", "change": "new page",
                                             "characters": index["items"][0]["characters"]})
        snap = checks.Snapshot(self.root)
        self.assertIn("A goal says when the work is done.", snap.page("01"))
        finding = {"id": "F01", "item": "01", "url": DOCS + "goals", "page_date": "none", "heading": "Goals",
                   "kind": "fact", "what_changed": "A goal says when the work is done.",
                   "page_words": ["A goal says when the work is done."], "details": ["/goal"]}
        result = checks.check_findings({"day": index["day"], "items": [{"item": "01", "main_point": "Goals exist."}],
                                        "findings": [finding]}, snap)
        self.assertEqual((result["problems"], result["notes"]), ([], []))

    def test_an_article_is_read_from_its_plain_text_twin_and_dated_by_the_sitemap(self):
        self.day()
        self.site[BLOG + "sitemap.xml"] = sitemap({BLOG + "blog/first-post/": "2026-12-01", BLOG + "blog/second-post/": "2026-12-16"})
        self.site[BLOG + "blog/second-post.md"] = "# Second post\n\nTen practices for long sessions.\n"
        index = self.day()
        self.assertEqual([(i["url"], i["title"], i["page_date"]) for i in index["items"]],
                         [(BLOG + "blog/second-post/", "Second post", "2026-12-16")])

    def test_asking_for_some_links_leaves_the_others_untouched(self):
        self.day(only={"S6"})
        self.assertEqual(sorted(os.listdir(self.pages)), ["S6"])
        index = self.day()
        self.assertFalse(index["links"]["S6"]["first_run"])
        self.assertTrue(index["links"]["S8"]["first_run"])

    def test_a_day_on_which_every_link_was_compared_ends_with_problem_report_none(self):
        self.day()
        self.assertEqual(collect.problem_report(self.day(), None), ("Problem report: none", False))

    def test_a_link_not_compared_today_is_named_in_the_problem_report_by_its_id_and_never_by_its_address(self):
        first = self.day()
        del self.site["https://docs.example.com/docs/all.txt"]
        line, twice = collect.problem_report(self.day(), first)
        self.assertTrue(line.startswith("Problem report: links S6: not compared, its all-pages file could not be opened."))
        self.assertIn("compared again on the next run", line)
        self.assertFalse(twice)
        self.assertNotIn("example.com", line)

    def test_a_link_not_compared_on_two_collected_days_running_is_said_so_and_fails_the_run(self):
        self.day()
        del self.site["https://docs.example.com/docs/all.txt"]
        second = self.day()
        line, twice = collect.problem_report(self.day(), second)
        self.assertTrue(twice)
        self.assertIn("Not compared on two days running: links S6.", line)

    def test_a_link_that_was_not_compared_the_day_before_and_is_compared_today_is_no_problem(self):
        self.day()
        whole = self.site.pop("https://docs.example.com/docs/all.txt")
        second = self.day()
        self.site["https://docs.example.com/docs/all.txt"] = whole
        self.assertEqual(collect.problem_report(self.day(), second), ("Problem report: none", False))

    def test_two_links_not_compared_are_both_named_and_only_the_one_that_repeats_fails_the_run(self):
        self.day()
        del self.site["https://docs.example.com/docs/all.txt"]
        second = self.day()
        del self.site[BLOG + "sitemap.xml"]
        line, twice = collect.problem_report(self.day(), second)
        self.assertIn("links S6: not compared", line)
        self.assertIn("links S7: not compared, its sitemap could not be opened", line)
        self.assertTrue(line.endswith("Not compared on two days running: links S6."))
        self.assertTrue(twice)

    def test_asking_for_one_changelog_link_collects_the_changelog_under_all_the_owners_labels(self):
        self.day()
        self.entries["plans"] = entry_page("A new plan", "Dec 12, 2026", ["account=individual"], ["The plan starts today."])
        self.put_site()
        index = self.day(only={"S1"})                             # the entry carries only the label of S2
        self.assertEqual([i["url"] for i in index["items"]], [SITE + "changelog/plans"])
        self.assertEqual(index["links"]["changelog"]["links"], ["S1", "S2"])
        self.assertEqual(self.day()["items"], [])                 # and it does not come a second time

    def test_asking_for_a_link_the_reading_list_does_not_hold_stops_the_run_and_collects_nothing(self):
        self.day()
        for asked in ({"s6"}, {"S6", "S10"}):
            with self.assertRaises(SystemExit) as stopped:
                self.day(only=asked)
            self.assertIn("the reading list does not hold", str(stopped.exception))
            self.assertFalse(os.path.exists(os.path.join(self.root, "day", "index.json")))

    def test_pages_a_site_moved_do_not_stop_their_link_being_compared_on_later_days(self):
        self.docs = {f"page-{n}": (f"Page {n}", f"Paragraph of page {n}.") for n in range(10)}
        self.put_docs()
        self.day()
        self.docs = {f"moved/page-{n}": (f"Page {n}", f"Paragraph of page {n}.") for n in range(10)}
        self.docs["moved/page-10"] = ("Page 10", "Paragraph of page 10, which is new.")
        self.put_docs()
        index = self.day()                                        # every address changed, and one page was added
        self.assertNotIn("problem", index["links"]["S6"])
        self.assertEqual([i["url"] for i in index["items"]], [DOCS + "moved/page-10"])   # a page that only moved says nothing new
        for _ in range(2):                                        # the ten old addresses are gone, not missing
            index = self.day()
            self.assertNotIn("problem", index["links"]["S6"])
            self.assertEqual(index["links"]["S6"]["no_longer_listed"], 10)
            self.assertEqual(index["items"], [])

    def test_a_page_that_is_listed_again_after_it_was_gone_is_compared_with_its_kept_text(self):
        self.docs["goals"] = ("Goals", "A goal says when the work is done.")
        self.put_docs()
        self.day()
        goals = self.docs.pop("goals")
        self.put_docs()
        self.assertEqual(self.day()["links"]["S6"]["no_longer_listed"], 1)
        self.docs["goals"] = goals
        self.put_docs()
        index = self.day()
        self.assertEqual((index["items"], index["links"]["S6"]["no_longer_listed"]), ([], 0))

    def test_a_link_that_lists_far_fewer_pages_than_it_listed_the_last_time_is_still_left_alone_after_pages_went(self):
        for n in range(8):
            self.docs[f"page-{n}"] = (f"Page {n}", f"Paragraph of page {n}.")
        self.put_docs()
        self.day()
        del self.docs["page-0"]
        self.put_docs()
        self.day()                                                # one page went: nine are listed now
        self.docs = {"hooks": self.docs["hooks"]}
        self.put_docs()
        self.assertIn("left alone today", self.day()["links"]["S6"]["problem"])

    def test_a_page_that_could_not_be_opened_on_its_links_first_run_is_kept_and_not_sent_when_it_first_opens(self):
        self.resources["resources/guide-two"] = resource_page("Guide two", ["An old page.", "It was there all along."])
        self.put_site()
        late = self.site.pop(SITE + "resources/guide-two")        # listed, and not opened on the first run
        first = self.day()
        self.assertEqual((first["links"]["S8"]["pages_read"], first["links"]["S8"]["not_read"]), (1, 1))
        self.assertEqual(self.day()["items"], [])                 # still not opened: still waited for
        self.site[SITE + "resources/guide-two"] = late
        index = self.day()
        self.assertEqual(index["items"], [])
        self.assertIn("It was there all along.", collect.read_pages(self.pages, "S8")[SITE + "resources/guide-two"]["text"])
        # It was kept without being sent, and that is said: counted on the link's line, listed in the private index.
        self.assertEqual(index["links"]["S8"]["kept_unsent"], 1)
        self.assertEqual(index["kept_unsent"], [{"link": "S8", "url": SITE + "resources/guide-two", "why": collect.LATE}])
        lines = "\n".join(collect.public_lines(index))
        self.assertIn("links S8: 2 pages read, 0 new, 0 changed, 0 not read, 0 no longer listed, 1 kept without being sent", lines)
        self.assertNotIn("example.com", lines)
        self.site[SITE + "resources/guide-two"] = resource_page("Guide two", ["An old page.", "It was there all along.", "This line is new."])
        index = self.day()                                        # from then on it is compared like any page
        self.assertEqual([i["change"] for i in index["items"]], ["changed page"])
        self.assertEqual((index["links"]["S8"]["kept_unsent"], index["kept_unsent"]), (0, []))

    def test_a_changelog_entry_that_gets_one_of_the_owners_labels_later_is_sent_whole(self):
        self.day()
        self.entries["slides"] = entry_page("Slides for teams", "Dec 12, 2026", ["account=team"], ["Slides are here.", "They need 4.1 or later."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])                 # kept, and not sent: none of the owner's labels
        self.entries["slides"] = entry_page("Slides for teams", "Dec 12, 2026", ["account=team", "account=individual"],
                                            ["Slides are here.", "They need 4.1 or later."])
        self.put_site()
        index = self.day()
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(SITE + "changelog/slides", "new page")])
        text = self.item(index)
        self.assertIn("Slides are here.", text)
        self.assertIn("They need 4.1 or later.", text)
        self.assertEqual(self.day()["items"], [])

    def test_a_changelog_entry_whose_label_is_missing_for_a_day_is_not_sent_again_when_the_label_is_back(self):
        # Another entry goes on showing the label, so it is this entry's label that is missing and not the link's.
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["product=the-tool"], ["Pins keep a session."])
        self.put_site()
        self.day()                                                # kept under one of the owner's labels: it is old
        with_label = self.entries["lock-effort"]
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", [], ["Admins can lock it."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])                 # the site shows no label on it for one morning
        self.entries["lock-effort"] = with_label
        self.put_site()
        self.assertEqual(self.day()["items"], [])
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", ["product=the-tool"],
                                                 ["Admins can lock it.", "Owners can lock it too."])
        self.put_site()
        index = self.day()                                        # and it is still compared like any entry
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(SITE + "changelog/lock-effort", "changed page")])
        self.assertNotIn("Admins can lock it.", self.news(index))

    def test_an_edit_made_to_a_changelog_entry_while_its_label_was_missing_reaches_the_reader_when_the_label_is_back(self):
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["product=the-tool"], ["Pins keep a session."])
        self.put_site()
        self.day()
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", [],
                                                 ["Admins can lock it.", "From January the lock is on by default."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])                 # under none of the owner's labels today: not followed,
        kept = collect.read_pages(self.pages, "changelog")[SITE + "changelog/lock-effort"]
        self.assertNotIn("From January", kept["text"])            # and left as it was kept, so the edit is not lost
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", ["product=the-tool"],
                                                 ["Admins can lock it.", "From January the lock is on by default."])
        self.put_site()
        index = self.day()                                        # the label is back, and the edit is seen now
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(SITE + "changelog/lock-effort", "changed page")])
        self.assertIn("From January the lock is on by default.", self.item(index))
        self.assertNotIn("Admins can lock it.", self.news(index))
        self.assertEqual(self.day()["items"], [])                 # and nothing is sent twice

    def test_a_changelog_entry_that_left_the_owners_labels_is_not_followed_and_is_compared_with_its_kept_text_if_it_returns(self):
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["product=the-tool"], ["Pins keep a session."])
        self.put_site()
        self.day()
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", ["product=other-tool"], ["Admins can lock it."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])                 # it moved to a product the owner does not follow
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", ["product=other-tool"],
                                                 ["Admins can lock it.", "The other tool locks it too."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])                 # an edit made there is not the owner's to read,
        self.assertEqual(self.day()["items"], [])                 # on no later day either
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", ["product=the-tool"],
                                                 ["Admins can lock it.", "The other tool locks it too."])
        self.put_site()
        index = self.day()                                        # back under the owner's label: what changed since, not the entry whole
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(SITE + "changelog/lock-effort", "changed page")])
        self.assertIn("The other tool locks it too.", self.item(index))
        self.assertNotIn("Admins can lock it.", self.news(index))

    def test_a_changelog_entry_is_not_followed_while_its_link_is_off_the_owners_reading_list(self):
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["account=individual"], ["Pins keep a session."])
        self.put_site()
        self.day()
        fewer = dict(SOURCES, sources=[s for s in SOURCES["sources"] if s["id"] != "S2"])
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["account=individual"],
                                          ["Pins keep a session.", "Pins now last a week."])
        self.put_site()
        index = self.day(sources=fewer)                           # the owner took the link off the list
        self.assertEqual(index["items"], [])
        self.assertEqual(collect.problem_report(index, None), ("Problem report: none", False))
        index = self.day()                                        # and put it back: what changed since is sent, not the entry whole
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(SITE + "changelog/pins", "changed page")])
        self.assertIn("Pins now last a week.", self.item(index))
        self.assertNotIn("Pins keep a session.", self.news(index))

    def test_when_no_entry_shows_the_label_of_one_of_the_owners_links_the_others_are_compared_and_that_link_is_reported(self):
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["product=the-tool"], ["Pins keep a session."])
        self.entries["desk"] = entry_page("A desk for one", "Dec 5, 2026", ["account=individual"], ["The desk is yours."])
        self.put_site()
        first = self.day()
        self.assertNotIn("label_not_seen", first["links"]["changelog"])
        # The site renames the product: every entry of it now shows a label the reading list does not name.
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", ["product=tool-two"], ["Admins can lock it."])
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["product=tool-two"], ["Pins keep a session."])
        self.entries["chairs"] = entry_page("A chair for one", "Dec 22, 2026", ["account=individual"], ["The chair is yours."])
        self.put_site()
        index = self.day()
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(SITE + "changelog/chairs", "new page")])
        self.assertEqual(index["links"]["changelog"]["label_not_seen"], ["S1"])
        line, twice = collect.problem_report(index, first)
        self.assertEqual(line, "Problem report: links S1: no changelog entry showed its label today, where entries kept do. "
                               "Nothing new reaches the reader under such a link until the reading list names the label the site shows.")
        self.assertFalse(twice)
        self.assertNotIn("example.com", line + "\n".join(collect.public_lines(index)))
        again = self.day()                                        # the same on the next morning is not chance
        line, twice = collect.problem_report(again, index)
        self.assertTrue(twice)
        self.assertTrue(line.endswith("No entry under its label on two days running: links S1."))

    def test_an_edit_to_a_changelog_entry_under_none_of_the_owners_labels_is_kept_so_its_words_are_not_new_elsewhere(self):
        self.day()
        self.entries["sheets"] = entry_page("Sheets for everyone", "Dec 9, 2026", ["product=other-tool"],
                                            ["Sheets are here.", "Sheets can be shared by a link."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])                 # not the owner's to read, and kept all the same
        self.assertIn("shared by a link", collect.read_pages(self.pages, "changelog")[SITE + "changelog/sheets"]["text"])
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", ["product=the-tool"],
                                                 ["Admins can lock it.", "Sheets can be shared by a link."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])                 # the same words on an entry of the owner's are known text

    def test_a_changelog_entry_first_read_late_is_listed_as_kept_unsent_only_under_one_of_the_owners_labels(self):
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["product=the-tool"], ["Pins keep a session."])
        self.put_site()
        late = {name: self.site.pop(SITE + "changelog/" + name) for name in ("lock-effort", "sheets")}
        self.day()                                                # two entries are listed and do not open on the first run
        for name, raw in late.items():
            self.site[SITE + "changelog/" + name] = raw
        index = self.day()                                        # both are old and kept; only the owner's is the reader's to miss
        self.assertEqual(index["items"], [])
        self.assertEqual(index["kept_unsent"], [{"link": "changelog", "url": SITE + "changelog/lock-effort", "why": collect.LATE}])
        self.assertIn("Sheets are here.", collect.read_pages(self.pages, "changelog")[SITE + "changelog/sheets"]["text"])

    def test_a_changelog_entry_that_keeps_one_of_the_owners_labels_is_followed_and_a_new_label_on_it_is_a_change(self):
        self.entries["desk"] = entry_page("A desk for one", "Dec 5, 2026", ["product=the-tool", "account=team"], ["The desk is yours."])
        self.put_site()
        self.day()
        self.entries["desk"] = entry_page("A desk for one", "Dec 5, 2026", ["product=the-tool", "account=team", "account=individual"],
                                          ["The desk is yours."])
        self.put_site()
        index = self.day()                                        # the line that shows an entry's labels is text of the page
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(SITE + "changelog/desk", "changed page")])
        self.assertIn("the-tool team individual", self.item(index))
        self.assertNotIn("The desk is yours.", self.news(index))

    def test_a_label_whose_entries_could_not_be_opened_today_is_not_reported_as_not_seen(self):
        self.entries["desk"] = entry_page("A desk for one", "Dec 5, 2026", ["account=individual"], ["The desk is yours."])
        self.put_site()
        self.day()
        del self.site[SITE + "changelog/lock-effort"]             # the one entry under that label does not open today
        index = self.day()
        self.assertNotIn("label_not_seen", index["links"]["changelog"])
        self.assertEqual(collect.problem_report(index, None), ("Problem report: none", False))

    def test_once_the_reading_list_names_a_renamed_label_no_entry_is_sent_whole_and_what_came_meanwhile_is_listed_as_kept_unsent(self):
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["product=the-tool"], ["Pins keep a session."])
        self.entries["desk"] = entry_page("A desk for one", "Dec 5, 2026", ["account=individual"], ["The desk is yours."])
        self.put_site()
        self.day()
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", ["product=tool-two"], ["Admins can lock it."])
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["product=tool-two"], ["Pins keep a session."])
        self.entries["goals"] = entry_page("Set a goal", "Dec 22, 2026", ["product=tool-two"], ["Run the goal command."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])                 # the entry that is new today is under no label of the list
        renamed = dict(SOURCES, sources=[dict(s, label="product=tool-two") if s["id"] == "S1" else s for s in SOURCES["sources"]])
        index = self.day(sources=renamed)
        # The two old entries are compared with their kept text (the new label's line is known from the entry
        # kept the day before), so nothing goes whole; the entry that came meanwhile is old to the watch now,
        # and is listed so that it is not lost without a word.
        self.assertEqual(index["items"], [])
        self.assertNotIn("label_not_seen", index["links"]["changelog"])
        self.assertEqual(index["links"]["changelog"]["kept_unsent"], 1)
        self.assertEqual(index["kept_unsent"], [{"link": "changelog", "url": SITE + "changelog/goals", "why": collect.NEW_LABEL}])
        self.entries["boards"] = entry_page("Boards", "Dec 24, 2026", ["product=tool-two"], ["Boards hold cards."])
        self.put_site()
        index = self.day(sources=renamed)                         # and the link is followed again
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(SITE + "changelog/boards", "new page")])
        self.assertEqual(index["kept_unsent"], [])

    def test_a_changelog_whose_entries_show_none_of_the_owners_labels_one_morning_is_left_alone_and_reported(self):
        self.day()
        with_labels = dict(self.entries)
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", [], ["Admins can lock it."])
        self.entries["sheets"] = entry_page("Sheets for everyone", "Dec 9, 2026", [], ["Sheets are here."])
        self.put_site()
        index = self.day()                                        # the site, or the way its labels are read, broke
        self.assertEqual(index["items"], [])
        self.assertIn("none of its entries showed one of the owner's labels", index["links"]["changelog"]["problem"])
        self.assertIn("product=the-tool", collect.read_pages(self.pages, "changelog")[SITE + "changelog/lock-effort"]["labels"])
        self.assertEqual(collect.problem_report(index, None)[0][:27], "Problem report: links S1, S")
        self.entries = dict(with_labels)
        self.entries["goals"] = entry_page("Set a goal", "Dec 22, 2026", ["product=the-tool"], ["Run the goal command."])
        self.put_site()
        index = self.day()                                        # the labels are back: only the new entry is sent
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(SITE + "changelog/goals", "new page")])

    def test_a_changelog_entry_whose_label_comes_back_is_sent_neither_whole_nor_as_the_line_that_shows_its_label(self):
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["account=individual"], ["Pins keep a session."])
        self.put_site()
        self.day()                                                # here no other entry carries its label
        with_label = self.entries["lock-effort"]
        self.entries["lock-effort"] = entry_page("Lock the effort level", "Dec 8, 2026", [], ["Admins can lock it."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])
        self.entries["lock-effort"] = with_label
        self.put_site()
        self.assertEqual(self.day()["items"], [])                 # it reads as it was kept: nothing in it is new

    def test_a_changelog_entry_that_was_sent_is_not_sent_again_when_its_label_is_taken_off_and_put_back(self):
        self.entries["pins"] = entry_page("Pin a session", "Dec 7, 2026", ["product=the-tool"], ["Pins keep a session."])
        self.put_site()                                           # (another entry goes on showing the label)
        self.day()
        self.entries["goals"] = entry_page("Set a goal", "Dec 22, 2026", ["product=the-tool", "account=team"], ["Run the goal command."])
        self.put_site()
        self.assertEqual([i["change"] for i in self.day()["items"]], ["new page"])
        self.entries["goals"] = entry_page("Set a goal", "Dec 22, 2026", ["account=team"], ["Run the goal command."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])
        self.entries["goals"] = entry_page("Set a goal", "Dec 22, 2026", ["product=the-tool", "account=team"], ["Run the goal command."])
        self.put_site()
        self.assertEqual(self.day()["items"], [])

    def test_a_page_not_opened_on_its_links_first_run_is_still_waited_for_after_a_day_it_was_not_listed(self):
        self.resources["resources/guide-two"] = resource_page("Guide two", ["An old page.", "It was there all along."])
        self.put_site()
        late = self.site.pop(SITE + "resources/guide-two")        # listed, and not opened on the first run
        self.day()
        del self.resources["resources/guide-two"]
        self.put_site()
        self.assertEqual(self.day()["items"], [])                 # one morning the link does not list it
        self.resources["resources/guide-two"] = late
        self.put_site()
        index = self.day()                                        # listed again, and it opens: old, so kept and not sent
        self.assertEqual(index["items"], [])
        self.assertIn("It was there all along.", collect.read_pages(self.pages, "S8")[SITE + "resources/guide-two"]["text"])

    def test_a_page_that_was_empty_on_its_links_first_run_is_sent_when_it_is_written(self):
        self.resources["resources/coming"] = "<html><body><main></main></body></html>"
        self.put_site()
        first = self.day()                                        # it opened, and it said nothing yet
        self.assertEqual((first["links"]["S8"]["pages_read"], first["links"]["S8"]["not_read"]), (1, 1))
        self.assertEqual(self.day()["items"], [])
        self.resources["resources/coming"] = resource_page("A new guide", ["This guide was written after the first run.", "It says something new."])
        self.put_site()
        index = self.day()
        self.assertEqual([(i["url"], i["change"]) for i in index["items"]], [(SITE + "resources/coming", "new page")])
        self.assertIn("It says something new.", self.item(index))

    def test_a_page_not_opened_on_the_first_run_that_then_opens_empty_twice_is_sent_when_it_is_written(self):
        self.resources["resources/coming"] = "<html><body><main></main></body></html>"
        self.put_site()
        empty = self.site.pop(SITE + "resources/coming")          # listed, and not opened on the first run
        self.day()
        self.site[SITE + "resources/coming"] = empty
        self.assertEqual(self.day()["items"], [])                 # now it opens, and it says nothing
        self.assertEqual(self.day()["items"], [])                 # and nothing again: nothing old is hidden there
        self.resources["resources/coming"] = resource_page("A new guide", ["This guide was written later."])
        self.put_site()
        self.assertEqual([i["change"] for i in self.day()["items"]], ["new page"])

    def test_a_page_that_answered_empty_once_on_the_first_run_and_has_text_on_the_next_is_old_and_not_sent(self):
        old = resource_page("Guide two", ["An old page.", "It was there all along."])
        self.resources["resources/guide-two"] = "<html><body><main></main></body></html>"
        self.put_site()
        self.day()                                                # one empty answer proves nothing
        self.resources["resources/guide-two"] = old
        self.put_site()
        index = self.day()
        self.assertEqual(index["items"], [])
        self.assertIn("It was there all along.", collect.read_pages(self.pages, "S8")[SITE + "resources/guide-two"]["text"])
        # The other mistake, a page that was truly written between two runs, is the cheaper one: it is kept
        # and not sent, and it is counted and listed, so it is never lost without a word.
        self.assertEqual(index["kept_unsent"], [{"link": "S8", "url": SITE + "resources/guide-two", "why": collect.LATE}])
        self.assertIn("1 kept without being sent", "\n".join(collect.public_lines(index)))

    def test_a_page_not_opened_on_the_first_run_that_opens_empty_once_and_then_with_text_is_old_and_not_sent(self):
        old = resource_page("Guide two", ["An old page.", "It was there all along."])
        self.resources["resources/guide-two"] = old
        self.put_site()
        del self.site[SITE + "resources/guide-two"]               # listed, and not opened on the first run
        self.day()
        self.site[SITE + "resources/guide-two"] = "<html><body><main></main></body></html>"
        self.assertEqual(self.day()["items"], [])                 # one empty answer
        self.site[SITE + "resources/guide-two"] = old
        index = self.day()
        self.assertEqual(index["items"], [])
        self.assertIn("It was there all along.", collect.read_pages(self.pages, "S8")[SITE + "resources/guide-two"]["text"])

    def test_the_public_lines_hold_counts_and_no_address_and_no_words_of_a_page(self):
        self.day()
        self.docs["goals"] = ("Goals", "A goal says when the work is done.")
        self.put_docs()
        lines = "\n".join(collect.public_lines(self.day()))
        self.assertIn("links S6: 3 pages read, 1 new, 0 changed, 0 not read, 0 no longer listed", lines)
        self.assertIn("collected: 1 items for the reader", lines)
        for hidden in ("example.com", "Goals", "goal says"):
            self.assertNotIn(hidden, lines)


class CommandLine(unittest.TestCase):
    def test_a_day_is_collected_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "day")
            os.makedirs(out)
            with open(os.path.join(out, "index.json"), "w") as f:
                f.write("{}")
            sources = os.path.join(tmp, "sources.json")
            with open(sources, "w") as f:
                json.dump(SOURCES, f)
            with self.assertRaises(SystemExit) as stopped, contextlib.redirect_stdout(io.StringIO()):
                collect.main(["--sources", sources, "--pages", os.path.join(tmp, "pages"), "--out", out, "--day", "2026-12-22"])
            self.assertIn("already collected", str(stopped.exception))

    def collected(self, tmp, site, day):
        """One run of the command, as the daily job starts it. Returns (exit code, the lines it printed)."""
        sources = os.path.join(tmp, "sources.json")
        with open(sources, "w") as f:
            json.dump(SOURCES, f)
        real = collect.fetch
        collect.fetch = lambda url, limit, hosts: site[url].encode("utf-8") if url in site else None
        self.addCleanup(setattr, collect, "fetch", real)
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = collect.main(["--sources", sources, "--pages", os.path.join(tmp, "pages"), "--day", day,
                                 "--out", os.path.join(tmp, "days", day, "day"), "--earlier", os.path.join(tmp, "days")])
        return code, said.getvalue().strip().split("\n")

    def test_the_commands_last_line_is_the_problem_report_and_its_exit_code_says_how_the_day_went(self):
        docs = "https://docs.example.com/docs/all.txt"
        site = {docs: docs_file({"hooks": ("Hooks", "A hook runs a command.")})}
        only_docs = {"sources": [s for s in SOURCES["sources"] if s["id"] == "S6"], "changelog": SOURCES["changelog"]}
        with tempfile.TemporaryDirectory() as tmp:
            real = dict(SOURCES)
            SOURCES.clear()
            SOURCES.update(only_docs)
            self.addCleanup(lambda: (SOURCES.clear(), SOURCES.update(real)))
            code, lines = self.collected(tmp, site, "2026-12-22")
            self.assertEqual((code, lines[-1]), (0, "Problem report: none"))
            del site[docs]
            code, lines = self.collected(tmp, site, "2026-12-23")              # not compared once: said, not failed
            self.assertEqual(code, 3)
            self.assertTrue(lines[-1].startswith("Problem report: links S6: not compared"))
            code, lines = self.collected(tmp, site, "2026-12-24")              # twice running: the run fails
            self.assertEqual(code, 4)
            self.assertIn("two days running", lines[-1])

    def test_the_day_before_is_the_newest_collected_day_before_today(self):
        with tempfile.TemporaryDirectory() as tmp:
            for day, doc in (("2026-12-19", '{"links": {"S6": {"problem": "old"}}}'), ("2026-12-21", '{"links": {}}'),
                             ("2026-12-22", "not json"), ("2026-12-24", '{"links": {"S6": {"problem": "later"}}}'),
                             ("notes", '{"links": {"S6": {"problem": "not a day"}}}')):
                os.makedirs(os.path.join(tmp, day, "day"))
                with open(os.path.join(tmp, day, "day", "index.json"), "w") as f:
                    f.write(doc)
            self.assertEqual(collect.last_index(tmp, "2026-12-23"), {"links": {}})
            self.assertEqual(collect.last_index(tmp, "2026-12-20")["links"]["S6"]["problem"], "old")
            self.assertIsNone(collect.last_index(tmp, "2026-12-19"))
            self.assertIsNone(collect.last_index(os.path.join(tmp, "nowhere"), "2026-12-23"))

    def test_the_owners_reading_list_names_nine_links_and_every_one_can_be_collected(self):
        with open(os.path.join(HERE, "sources.json"), encoding="utf-8") as f:
            sources = json.load(f)
        self.assertEqual([s["id"] for s in sources["sources"]], [f"S{n}" for n in range(1, 10)])
        for s in sources["sources"]:
            self.assertIn(s["kind"], ("changelog", "one_file", "sitemap"))
            if s["kind"] == "one_file":
                self.assertIn(s["format"], collect._STARTS)
            if s["kind"] != "changelog":
                self.assertTrue(s["name"] and s["short"] and s["pages"].startswith("^https://"))



class _Answer:
    def __init__(self, url, data, status=200, length=None, breaks=False):
        self._url, self._data, self.status, self._breaks = url, data, status, breaks
        self.headers = {} if length is None else {"Content-Length": str(length)}

    def geturl(self):
        return self._url

    def read(self, n):
        if self._breaks:
            raise collect.http.client.IncompleteRead(self._data[:10])
        return self._data[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Fetch(unittest.TestCase):
    """The opener is replaced, so no test opens a real address. `hops` are the addresses a site sends the
    request on to, in order; each is put to the collector's own rule for a hop, as the real opener does."""

    def setUp(self):
        self.asked, self.ends_at, self.length, self.breaks, self.hops = [], None, None, 0, []
        real, test = collect.urllib.request.build_opener, self

        class Opener:
            def __init__(self, *handlers):
                self.handlers = handlers

            def open(self, request, timeout=None):
                test.asked.append(request.full_url)
                at = request
                for hop in test.hops:
                    for handler in self.handlers:
                        at = handler.redirect_request(at, None, 302, "Found", {}, hop)
                    if at is None:
                        raise collect.urllib.error.HTTPError(request.full_url, 302, "Found", {}, None)
                test.breaks -= 1
                return _Answer(test.ends_at or at.full_url, b"x" * 500, length=test.length, breaks=test.breaks >= 0)

        collect.urllib.request.build_opener = Opener
        self.addCleanup(setattr, collect.urllib.request, "build_opener", real)

    def test_a_page_from_a_site_named_is_fetched(self):
        self.assertEqual(collect.fetch("https://docs.example.com/docs/all.txt", 1000, {"docs.example.com"}), b"x" * 500)

    def test_a_page_is_fetched_only_over_https(self):
        self.assertIsNone(collect.fetch("http://docs.example.com/docs/all.txt", 1000, {"docs.example.com"}))
        self.assertEqual(self.asked, [])

    def test_a_page_of_another_site_is_never_asked_for(self):
        self.assertIsNone(collect.fetch("https://elsewhere.example.org/docs/all.txt", 1000, {"docs.example.com"}))
        self.assertEqual(self.asked, [])

    def test_an_answer_that_was_sent_on_to_another_site_is_refused(self):
        self.ends_at = "https://elsewhere.example.org/landing"
        self.assertIsNone(collect.fetch("https://docs.example.com/docs/all.txt", 1000, {"docs.example.com"}))

    def test_an_answer_larger_than_the_limit_is_refused(self):
        self.assertIsNone(collect.fetch("https://docs.example.com/docs/all.txt", 499, {"docs.example.com"}))

    def test_an_answer_that_was_sent_on_to_plain_http_is_refused(self):
        self.ends_at = "http://docs.example.com/docs/all.txt"
        self.assertIsNone(collect.fetch("https://docs.example.com/docs/all.txt", 1000, {"docs.example.com"}))

    def test_a_download_that_breaks_off_is_asked_for_again(self):
        self.breaks = 2                                           # the first two tries end midway, the third is whole
        self.assertEqual(collect.fetch("https://docs.example.com/docs/all.txt", 1000, {"docs.example.com"}), b"x" * 500)
        self.assertEqual(len(self.asked), 3)

    def test_a_download_that_breaks_off_every_time_is_a_page_not_opened_and_does_not_stop_the_run(self):
        self.breaks = 99
        self.assertIsNone(collect.fetch("https://docs.example.com/docs/all.txt", 1000, {"docs.example.com"}))

    def test_an_answer_shorter_than_the_length_it_states_is_never_taken_as_the_page(self):
        self.length = 800                                         # the site said 800 bytes and 500 came
        self.assertIsNone(collect.fetch("https://docs.example.com/docs/all.txt", 1000, {"docs.example.com"}))
        self.assertEqual(len(self.asked), 3)
        self.length = 500
        self.assertEqual(collect.fetch("https://docs.example.com/docs/all.txt", 1000, {"docs.example.com"}), b"x" * 500)

    def test_an_answer_that_passed_through_plain_http_on_its_way_is_refused(self):
        self.hops = ["http://docs.example.com/docs/b", "https://docs.example.com/docs/c"]
        self.assertIsNone(collect.fetch("https://docs.example.com/docs/all.txt", 1000, {"docs.example.com"}))
        self.assertEqual(len(self.asked), 1)                      # a refused hop is not asked for again

    def test_an_answer_that_passed_through_another_site_on_its_way_is_refused(self):
        self.hops = ["https://elsewhere.example.org/landing", "https://docs.example.com/docs/c"]
        self.assertIsNone(collect.fetch("https://docs.example.com/docs/all.txt", 1000, {"docs.example.com"}))

    def test_an_answer_sent_on_within_the_sites_named_over_https_is_taken(self):
        self.hops = ["https://docs.example.com/docs/b", "https://site.example.com/c"]
        self.assertEqual(collect.fetch("https://docs.example.com/docs/all.txt", 1000, {"docs.example.com", "site.example.com"}), b"x" * 500)

if __name__ == "__main__":
    unittest.main()
