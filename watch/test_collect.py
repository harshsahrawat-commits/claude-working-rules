#!/usr/bin/env python3
"""Tests for the watch's chunked first pass. Run: python3 -m unittest watch/test_collect.py

The owner, 8 December 2026: the first pass studies about 1,200 pages a run and reports, and the next run
carries on where the last one stopped once he says go. These tests hold the reader to that: which pages a run
studies, how the place is kept, and that Saturday's run without a go studies only what is new or changed.
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect as c  # noqa: E402

STARTED = "2026-12-08T03:00:00Z"
TODAY = "2026-12-08T03:30:00Z"
LAST_WEEK = "2026-12-01T03:00:00Z"
KINDS = {"claude-code-docs": "llms", "help-center": "sitemap", "claude-code-changelog": "changelog",
         "model-retirements": "changelog", "webinars": "titles", "claude-code-action": "tags"}


def page(source, sha="a", read=TODAY, sections=None):
    e = {"source": source, "title": "T", "sha": sha, "last_read": read, "method": "direct",
         "first_seen": LAST_WEEK, "last_changed": LAST_WEEK}
    if sections is not None:
        e["sections"] = sections
    return e


def docs(n, source="claude-code-docs", prefix="https://code.claude.com/docs/en/p"):
    return {"%s%04d" % (prefix, i): page(source) for i in range(n)}


def studied(nxt, urls=None):
    """Notes that say these pages were studied at the fingerprint they have now."""
    return {u: {"url": u, "source": e["source"], "sha": e["sha"], "items": [],
                **({"sections": [k[:12] for k in e["sections"]]} if "sections" in e else {})}
            for u, e in nxt.items() if urls is None or u in urls}


def plan(nxt, prev=None, notes=None, go=False, status="in progress", limit=1200):
    fp = {"status": status, "go": go, "chunk_limit": limit, "chunks": []}
    return c.plan_todo(nxt, prev or {}, notes or {}, KINDS, fp, STARTED)


class WhichPagesARunStudies(unittest.TestCase):
    def test_the_first_chunk_studies_1200_pages_and_leaves_the_rest_for_the_next_go(self):
        nxt = docs(3000)
        p = plan(nxt, go=True)
        self.assertEqual(len(p["study"]), 1200)
        self.assertEqual(p["left"], {"new_or_changed": 0, "never_studied": 1800})
        self.assertTrue(all(x["why"] == c.FIRST_PASS_WHY for x in p["study"]))

    def test_the_next_chunk_carries_on_where_the_last_one_stopped(self):
        nxt = docs(3000)
        first = plan(nxt, go=True)["study"]
        notes = studied(nxt, {x["url"] for x in first})
        second = plan(nxt, prev=nxt, notes=notes, go=True)["study"]
        self.assertEqual(len(second), 1200)
        self.assertFalse({x["url"] for x in first} & {x["url"] for x in second})

    def test_without_the_owners_go_saturday_studies_no_page_of_the_first_pass(self):
        nxt = docs(3000)
        p = plan(nxt, prev=nxt, go=False)
        self.assertEqual(p["study"], [])
        self.assertEqual(p["left"]["never_studied"], 3000)

    def test_a_page_new_this_week_is_studied_even_without_the_go(self):
        nxt = docs(10)
        prev = dict(nxt)
        new = "https://code.claude.com/docs/en/brand-new"
        nxt[new] = page("claude-code-docs")
        p = plan(nxt, prev=prev, go=False)
        self.assertEqual([(x["url"], x["why"]) for x in p["study"]], [(new, c.NEW_WHY)])

    def test_on_the_very_first_run_no_page_counts_as_new_this_week(self):
        p = plan(docs(5), prev={}, go=False)
        self.assertEqual(p["study"], [])
        self.assertEqual(p["left"]["never_studied"], 5)

    def test_a_studied_page_whose_text_changed_is_studied_again_and_an_unchanged_one_is_not(self):
        nxt = docs(3)
        notes = studied(nxt)
        urls = sorted(nxt)
        nxt[urls[1]] = page("claude-code-docs", sha="b")
        p = plan(nxt, prev=nxt, notes=notes, go=False)
        self.assertEqual([(x["url"], x["why"]) for x in p["study"]], [(urls[1], c.CHANGED_WHY)])

    def test_a_changelog_studied_before_gives_only_its_new_sections(self):
        url = "https://code.claude.com/docs/en/changelog.md"
        old = {"1" * 64: "2.1.0", "2" * 64: "2.0.9"}
        notes = studied({url: page("claude-code-changelog", sha="a", sections=old)})
        now = dict(old, **{"3" * 64: "2.1.1"})
        nxt = {url: page("claude-code-changelog", sha="b", sections=now)}
        p = plan(nxt, prev=nxt, notes=notes)
        self.assertEqual(len(p["study"]), 1)
        self.assertEqual(p["study"][0]["why"], c.NEW_SECTIONS_WHY)
        self.assertEqual(p["study"][0]["sections"], ["2.1.1"])
        self.assertEqual(p["study"][0]["keys"], ["3" * 12])

    def test_new_and_changed_pages_come_first_and_the_first_pass_fills_the_rest(self):
        nxt = docs(20)
        prev = dict(nxt)
        notes = studied(nxt, set(sorted(nxt)[:5]))
        changed = sorted(nxt)[0]
        nxt[changed] = page("claude-code-docs", sha="b")
        new = "https://code.claude.com/docs/en/zz-new"
        nxt[new] = page("claude-code-docs")
        p = plan(nxt, prev=prev, notes=notes, go=True, limit=6)
        whys = [x["why"] for x in p["study"]]
        self.assertEqual(whys[:2], [c.NEW_WHY, c.CHANGED_WHY] if p["study"][0]["url"] == new else [c.CHANGED_WHY, c.NEW_WHY])
        self.assertEqual(whys[2:], [c.FIRST_PASS_WHY] * 4)
        self.assertEqual(p["left"], {"new_or_changed": 0, "never_studied": 11})

    def test_the_first_pass_goes_in_the_owners_order_changelogs_before_docs_and_help_center_last(self):
        nxt = docs(2, "help-center", "https://support.claude.com/en/articles/")
        nxt.update(docs(2))
        nxt["https://platform.claude.com/docs/en/about-claude/model-deprecations.md"] = page("model-retirements", sections={})
        p = plan(nxt, go=True, limit=3)
        self.assertEqual([x["source"] for x in p["study"]], ["model-retirements", "claude-code-docs", "claude-code-docs"])

    def test_once_the_first_pass_is_done_a_page_never_studied_is_studied_without_a_go(self):
        nxt = docs(4)
        notes = studied(nxt, set(sorted(nxt)[:3]))
        p = plan(nxt, prev=nxt, notes=notes, go=False, status="done")
        self.assertEqual([x["url"] for x in p["study"]], [sorted(nxt)[3]])

    def test_a_page_not_read_today_is_never_put_in_a_batch(self):
        nxt = docs(2)
        kept = sorted(nxt)[1]
        nxt[kept] = page("claude-code-docs", read=LAST_WEEK)
        p = plan(nxt, go=True)
        self.assertEqual([x["url"] for x in p["study"]], [sorted(nxt)[0]])

    def test_talk_titles_and_release_tags_are_never_studied_as_pages(self):
        nxt = {"https://claude.com/webinars/x": page("webinars"),
               "https://github.com/anthropics/claude-code-action/releases/tag/v1": page("claude-code-action")}
        p = plan(nxt, go=True)
        self.assertEqual(p["study"], [])
        self.assertEqual(p["left"]["never_studied"], 0)


class ChangelogSections(unittest.TestCase):
    def test_a_changelog_whose_versions_are_bold_lines_is_split_by_version(self):
        text = "# Claude Code changelog\nIntro.\n**2.1.339**\nDecember 7, 2026\n* Added a thing\n**2.1.338**\n* Fixed a thing\n"
        _, _, sections = c.page_text(text, "https://code.claude.com/docs/en/changelog.md")
        self.assertEqual([h for h, _ in sections], ["Claude Code changelog", "2.1.339", "2.1.338"])

    def test_a_bold_word_that_is_not_a_version_does_not_start_a_section(self):
        _, _, sections = c.page_text("## 2.1.0\n**Added**\n* A\n**Fixed**\n* B\n", "u")
        self.assertEqual([h for h, _ in sections], ["2.1.0"])


class Batches(unittest.TestCase):
    def test_a_batch_holds_at_most_25_pages_and_a_very_long_page_goes_alone(self):
        pages = [{"url": "u%d" % i, "file": "f%d" % i} for i in range(30)]
        sizes = {"f%d" % i: 1000 for i in range(30)}
        sizes["f3"] = c.BATCH_CHARS + 1
        batches = c.make_batches(pages, lambda p: sizes[p["file"]])
        self.assertTrue(all(len(b) <= 25 for b in batches))
        self.assertIn([pages[3]], batches)
        self.assertEqual(sum(len(b) for b in batches), 30)
        self.assertEqual(len(batches), 3)  # the long page does not cut the batch it interrupts short

    def test_a_long_changelog_is_split_into_parts_a_helper_can_read(self):
        sections = [("k%d" % i, "v%d" % i, "x" * 40000) for i in range(10)]
        parts = c.split_parts(sections, 150000)
        self.assertEqual([len(p) for p in parts], [3, 3, 3, 1])
        self.assertEqual([s for p in parts for s in p], sections)

    def test_a_helpers_batch_stays_under_haikus_higher_price_for_prompts_over_100000_tokens(self):
        # Haiku 5.5 costs five times more per request once its prompt passes 100,000 tokens (Anthropic's
        # pricing docs, read 8 December 2026). Chunk 1's helpers started at about 57,000 tokens before any
        # page, and a page runs about 4 characters a token, so a batch leaves room for the helper's answers.
        self.assertLess(57000 + c.BATCH_CHARS / 4, 90000)
        self.assertLessEqual(c.PART_CHARS, c.BATCH_CHARS)

    def test_an_unread_part_of_a_changelog_comes_back_in_the_next_run(self):
        url = "https://code.claude.com/docs/en/changelog.md"
        nxt = {url: page("claude-code-changelog", sections={"a" * 64: "2.1.0", "b" * 64: "2.0.9"})}
        todo = [{"url": url, "address": url + "#part-1", "source": "claude-code-changelog", "title": "T",
                 "why": c.FIRST_PASS_WHY, "sections": None, "keys": ["a" * 12]},
                {"url": url, "address": url + "#part-2", "source": "claude-code-changelog", "title": "T",
                 "why": c.FIRST_PASS_WHY, "sections": None, "keys": ["b" * 12]}]
        notes, rep = c.merge_notes(todo, [json.dumps({"url": url + "#part-1", "label": "read"})], nxt, {}, TODAY)
        self.assertEqual(notes[url]["sections"], ["a" * 12])
        self.assertEqual(rep["unread"], [url + "#part-2"])
        p = plan(nxt, prev=nxt, notes=notes)
        self.assertEqual([(x["why"], x["keys"]) for x in p["study"]], [(c.NEW_SECTIONS_WHY, ["b" * 12])])


class KeepingThePlace(unittest.TestCase):
    def setUp(self):
        self.nxt = docs(3)
        self.urls = sorted(self.nxt)
        self.todo = [{"url": u, "source": "claude-code-docs", "title": "T", "why": c.FIRST_PASS_WHY,
                      "sections": None, "keys": None} for u in self.urls]

    def lines(self, *objs):
        return [json.dumps(o) for o in objs]

    def test_a_page_with_a_read_mark_or_an_item_is_saved_as_studied_and_the_rest_stay_in_the_queue(self):
        out = self.lines({"url": self.urls[0], "label": "read"},
                         {"url": self.urls[1], "section": "S", "date": "", "item": "A thing.", "label": "worth knowing"})
        notes, rep = c.merge_notes(self.todo, out, self.nxt, {}, TODAY)
        self.assertEqual(sorted(notes), self.urls[:2])
        self.assertEqual(notes[self.urls[0]]["sha"], "a")
        self.assertEqual(rep["read"], 2)
        self.assertEqual(rep["unread"], [self.urls[2]])

    def test_an_address_no_batch_asked_for_is_ignored_and_a_broken_line_is_counted(self):
        out = self.lines({"url": "https://example.org/made-up", "label": "read"}) + ["not json"]
        notes, rep = c.merge_notes(self.todo, out, self.nxt, {}, TODAY)
        self.assertEqual(notes, {})
        self.assertEqual(rep["stray"], ["https://example.org/made-up"])
        self.assertEqual(rep["bad_lines"], 1)

    def test_items_the_helper_would_drop_are_not_kept(self):
        out = self.lines({"url": self.urls[0], "item": "Marketing.", "label": "drop"},
                         {"url": self.urls[0], "item": "Hooks run in order.", "label": "might change a rule"})
        notes, _ = c.merge_notes(self.todo, out, self.nxt, {}, TODAY)
        self.assertEqual([i["item"] for i in notes[self.urls[0]]["items"]], ["Hooks run in order."])

    def test_a_changelogs_new_sections_are_added_to_what_was_studied_before(self):
        url = "https://code.claude.com/docs/en/changelog.md"
        nxt = {url: page("claude-code-changelog", sha="b", sections={"1" * 64: "a", "3" * 64: "c"})}
        old = {url: {"url": url, "sha": "a", "sections": ["1" * 12], "items": [{"item": "Old.", "label": "worth knowing"}]}}
        todo = [{"url": url, "source": "claude-code-changelog", "title": "T", "why": c.NEW_SECTIONS_WHY,
                 "sections": ["c"], "keys": ["3" * 12]}]
        out = self.lines({"url": url, "item": "New.", "label": "worth knowing"})
        notes, _ = c.merge_notes(todo, out, nxt, old, TODAY)
        self.assertEqual(notes[url]["sections"], ["1" * 12, "3" * 12])
        self.assertEqual([i["item"] for i in notes[url]["items"]], ["Old.", "New."])
        self.assertEqual(notes[url]["sha"], "b")

    def test_after_a_chunk_with_the_go_the_go_is_used_up_and_the_chunk_is_recorded(self):
        fp = {"status": "in progress", "go": True, "chunk_limit": 1200, "chunks": []}
        fp = c.update_first_pass(fp, "stamp-1", True, 1200, 3000, 1800, TODAY)
        self.assertFalse(fp["go"])
        self.assertEqual(fp["status"], "in progress")
        self.assertEqual(fp["chunks"], [{"date": TODAY, "todo": "stamp-1", "studied": 1200, "left": 1800}])
        self.assertEqual((fp["pages"], fp["studied"], fp["left"]), (3000, 1200, 1800))

    def test_recording_the_same_chunk_twice_keeps_one_line(self):
        fp = {"status": "in progress", "go": True, "chunk_limit": 1200, "chunks": []}
        fp = c.update_first_pass(fp, "stamp-1", True, 1200, 3000, 1800, TODAY)
        fp = c.update_first_pass(fp, "stamp-1", True, 1200, 3000, 1800, TODAY)
        self.assertEqual(len(fp["chunks"]), 1)

    def test_a_run_without_the_go_records_no_chunk(self):
        fp = {"status": "in progress", "go": False, "chunk_limit": 1200, "chunks": []}
        fp = c.update_first_pass(fp, "stamp-2", False, 4, 3000, 1800, TODAY)
        self.assertEqual(fp["chunks"], [])
        self.assertFalse(fp["go"])

    def test_the_first_pass_is_done_when_no_page_is_left(self):
        fp = {"status": "in progress", "go": True, "chunk_limit": 1200, "chunks": []}
        fp = c.update_first_pass(fp, "stamp-3", True, 600, 3000, 0, TODAY)
        self.assertEqual(fp["status"], "done")
        self.assertEqual(fp["finished"], TODAY)


class TheWholeRoundOnDisk(unittest.TestCase):
    """todo, then the helpers' answers, then notes: the place is kept in watch/notes/ and first-pass.json."""

    def test_two_chunks_study_every_page_once_and_close_the_first_pass(self):
        with tempfile.TemporaryDirectory() as d:
            saved = (c.STATE, c.WORK, c.NOTES, c.FIRST_PASS, c.OUT, c.ROOT)
            c.STATE, c.WORK = os.path.join(d, "state", "pages.json"), os.path.join(d, "work", "latest")
            c.NOTES, c.FIRST_PASS = os.path.join(d, "notes"), os.path.join(d, "state", "first-pass.json")
            c.OUT, c.ROOT = os.path.join(d, "work", "out"), d
            try:
                os.makedirs(os.path.join(c.WORK, "pages"))
                os.makedirs(os.path.dirname(c.STATE))
                nxt = docs(5)
                for u in nxt:
                    with open(c.page_file(u), "w") as f:
                        f.write("URL: %s\n\ntext\n" % u)
                with open(os.path.join(c.WORK, "state-next.json"), "w") as f:
                    json.dump(nxt, f)
                with open(os.path.join(c.WORK, "changes.json"), "w") as f:
                    json.dump({"started": STARTED, "new": []}, f)
                with open(c.FIRST_PASS, "w") as f:
                    json.dump({"status": "in progress", "go": True, "chunk_limit": 3, "chunks": []}, f)

                def round_trip():
                    c.cmd_todo(None)
                    with open(os.path.join(c.WORK, "todo.json")) as f:
                        todo = json.load(f)
                    os.makedirs(c.OUT, exist_ok=True)
                    for b in todo["batches"]:
                        with open(os.path.join(d, b["out"]), "w") as f:
                            f.writelines(json.dumps({"url": p["url"], "label": "read"}) + "\n" for p in b["pages"])
                        with open(os.path.join(d, b["brief"])) as f:
                            self.assertIn(b["out"], f.read())
                    c.cmd_notes(None)
                    with open(c.FIRST_PASS) as f:
                        return json.load(f)

                fp = round_trip()
                self.assertEqual((fp["status"], fp["go"], fp["studied"], fp["left"]), ("in progress", False, 3, 2))
                fp["go"] = True
                with open(c.FIRST_PASS, "w") as f:
                    json.dump(fp, f)
                fp = round_trip()
                self.assertEqual((fp["status"], fp["studied"], fp["left"]), ("done", 5, 0))
                self.assertEqual([x["studied"] for x in fp["chunks"]], [3, 2])
                with open(os.path.join(c.NOTES, "claude-code-docs.jsonl")) as f:
                    self.assertEqual(sorted(json.loads(ln)["url"] for ln in f), sorted(nxt))
            finally:
                c.STATE, c.WORK, c.NOTES, c.FIRST_PASS, c.OUT, c.ROOT = saved


if __name__ == "__main__":
    unittest.main()
