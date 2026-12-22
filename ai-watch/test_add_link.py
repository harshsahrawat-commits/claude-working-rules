"""Tests of add_link.py: what the owner hands over lands where the daily run reads it, once."""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("add_link", os.path.join(HERE, "add_link.py"))
add_link = importlib.util.module_from_spec(spec)
spec.loader.exec_module(add_link)
spec = importlib.util.spec_from_file_location("daily", os.path.join(HERE, "daily.py"))
daily = importlib.util.module_from_spec(spec)
spec.loader.exec_module(daily)

NOW = datetime.datetime(2026, 12, 22, 14, 30, tzinfo=datetime.timezone.utc)
PAGE = "A long article about prompt caching and effort. " * 20


class AddLink(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.data)
        os.makedirs(os.path.join(self.data, "days"))

    def add(self, **kw):
        data = kw.pop("data", self.data)
        args = dict(kind="page", link="https://claude.com/blog/caching", text=PAGE, why="the owner sent it",
                    now=NOW)
        args.update(kw)
        with contextlib.redirect_stderr(io.StringIO()):
            return add_link.add(data, **args)

    def refused(self, code=2, **kw):
        with self.assertRaises(SystemExit) as e:
            self.add(**kw)
        self.assertEqual(e.exception.code, code)

    def test_a_page_the_owner_sends_waits_for_the_next_daily_read(self):
        where = self.add(title="Prompt caching, explained", via="Claude Duet channel")
        self.assertEqual(where, "2026-12-22/prompt-caching-explained")
        waiting = daily.waiting_links(self.data, set())
        self.assertEqual([n for n, _ in waiting], [where])
        record = waiting[0][1]
        self.assertEqual((record["kind"], record["given_via"], record["given_at"]),
                         ("page", "Claude Duet channel", "2026-12-22T14:30:00Z"))
        with open(os.path.join(self.data, "links", where, "page.md"), encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), PAGE.strip())

    def test_the_same_link_given_twice_is_read_once(self):
        first = self.add()
        self.refused(code=4, link="http://www.claude.com/blog/caching/?utm_source=duet")
        self.assertEqual([n for n, _ in daily.waiting_links(self.data, set())], [first])

    def test_every_address_of_one_youtube_video_counts_as_the_same_video(self):
        self.add(kind="video", link="https://www.youtube.com/watch?v=K9nH5k7y8SY&si=abc")
        for other in ("https://youtu.be/K9nH5k7y8SY", "https://m.youtube.com/watch?v=K9nH5k7y8SY",
                      "https://www.youtube.com/shorts/K9nH5k7y8SY"):
            self.refused(code=4, kind="video", link=other)

    def test_a_sign_in_page_instead_of_the_article_is_refused(self):
        self.refused(text="Please sign in to continue.")
        self.assertEqual(daily.waiting_links(self.data, set()), [])

    def test_a_note_in_the_owners_words_needs_no_link(self):
        where = self.add(kind="note", link="", text="Try asking the judge to group findings with one cause.")
        self.assertEqual(where, "2026-12-22/note")
        self.assertEqual(len(daily.waiting_links(self.data, set())), 1)

    def test_a_note_with_a_link_or_a_page_without_one_is_refused(self):
        self.refused(kind="note", text="Some words of the owner, long enough.")
        self.refused(link="")
        self.refused(link="claude.com/blog")

    def test_two_notes_on_one_day_keep_both(self):
        a = self.add(kind="note", link="", text="The first thought, long enough to keep.")
        b = self.add(kind="note", link="", text="The second thought, long enough to keep.")
        self.assertEqual((a, b), ("2026-12-22/note", "2026-12-22/note-2"))

    def test_nothing_is_written_without_a_reason(self):
        self.refused(why="  ")
        self.assertFalse(os.path.exists(os.path.join(self.data, "links")))

    def test_a_link_the_daily_run_gave_up_on_can_be_given_again(self):
        first = self.add()
        path = os.path.join(self.data, "links", first, "link.json")
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(record, state="given_up"), f)
        again = self.add(title="Caching, second try")
        self.assertEqual([n for n, _ in daily.waiting_links(self.data, set())], [again])

    def test_a_link_already_read_is_not_paid_for_twice(self):
        first = self.add()
        path = os.path.join(self.data, "links", first, "link.json")
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(record, state="read"), f)
        self.refused(code=4)

    def test_a_text_longer_than_one_daily_run_reads_is_refused(self):
        self.refused(text="x" * 1000, most=900)
        self.refused(text="é" * 600, most=1000)     # 1,201 bytes: the run counts bytes, not characters
        self.assertEqual(daily.waiting_links(self.data, set()), [])

    def test_a_long_page_split_into_parts_queues_every_part_once(self):
        one = self.add(title="Long guide", part=1)
        two = self.add(title="Long guide", part=2)
        self.assertEqual((one, two), ("2026-12-22/long-guide-part-1", "2026-12-22/long-guide-part-2"))
        self.refused(code=4, title="Long guide", part=2)
        self.assertEqual(len(daily.waiting_links(self.data, set())), 2)

    def test_a_folder_that_is_not_the_ai_watch_checkout_is_refused(self):
        self.refused(data=os.path.join(self.data, "missing"))
        self.assertFalse(os.path.exists(os.path.join(self.data, "missing")))

    def test_a_missing_text_file_is_refused_plainly(self):
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stderr(io.StringIO()):
            add_link.main(["--data", self.data, "--kind", "page", "--link", "https://a.example/b",
                           "--text", os.path.join(self.data, "none.md"), "--why", "test"])
        self.assertEqual(e.exception.code, 2)

    def test_the_reader_sees_the_owners_reason_and_title(self):
        where = self.add(title="Prompt caching, explained", why="see how they cut cost on long prompts")
        part = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, part)
        link = daily.waiting_links(self.data, set())[0][1]
        listed = daily.build_day(part, None, [], [(where, link)], self.data, "2026-12-22")
        with open(os.path.join(part, "day", "items", os.listdir(os.path.join(part, "day", "items"))[0]),
                  encoding="utf-8") as f:
            head = f.read().split("----")[0]
        self.assertIn("Title: Prompt caching, explained", head)
        self.assertIn("Why the owner gave it: see how they cut cost on long prompts", head)

    def test_the_limit_is_the_daily_runs_own(self):
        with open(os.path.join(HERE, "run", "daily.json"), encoding="utf-8") as f:
            self.assertEqual(add_link.most_bytes(), json.load(f)["max_characters"])

    def test_every_folder_name_is_one_the_daily_run_accepts(self):
        where = self.add(link="https://docs.claude.com/en/docs/Build_With_Claude/Prompt-Caching#effort")
        self.assertTrue(daily.LINK_NAME.fullmatch(where.split("/")[1]))
        with open(os.path.join(self.data, "links", where, "link.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["state"], daily.WAITING)


if __name__ == "__main__":
    unittest.main()
