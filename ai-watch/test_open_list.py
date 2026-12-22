"""Tests of the owner's open list and its page (open_list.py), on made-up runs.
Run: python3 -m unittest ai-watch/test_open_list.py
"""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("open_list", os.path.join(HERE, "open_list.py"))
ol = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ol)


def record(finding, outcome, line=None, **more):
    return dict({"finding": finding, "outcome": outcome, "url": f"https://example.com/{finding}", "changes": [],
                 "line_for_owner": line or f"Line of {finding}."}, **more)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = self.tmp.name

    def put(self, name, value):
        path = os.path.join(self.data, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(value, f)

    def a_run(self, *records, run="2026-12-23T020000Z", told=None, day=None):
        folder = f"days/{day or run[:10]}/watch/{run}"
        for r in records:
            self.put(f"{folder}/accepted/record-{r['finding']}.json", r)
        self.put(f"{folder}/for-the-owner.json", [dict({"finding": r["finding"], "outcome": r["outcome"],
                 "second_reader": "stands", "line": r["line_for_owner"]}, **(told or {}).get(r["finding"], {})) for r in records])

    def main(self, *args, day="2026-12-23"):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ol.main(["--data", self.data, "--day", day, *args])
        return code, out.getvalue() + err.getvalue()

    def state(self):
        with open(os.path.join(self.data, "open-list.json"), encoding="utf-8") as f:
            return json.load(f)

    def items(self):
        return [i for i in self.state()["items"] if not i["closed"]]

    def page(self):
        with open(os.path.join(self.data, "findings.html"), encoding="utf-8") as f:
            return f.read()


class TheList(Base):
    def test_a_finding_with_a_date_stays_until_it_is_closed_also_after_its_day(self):
        self.a_run(record("F01", "do_by_a_date", by_date="2027-02-16"))
        self.main()
        self.main(day="2027-02-20")
        self.assertEqual(self.items()[0]["by_date"], "2027-02-16")
        self.assertIn("now due", self.page())
        self.assertEqual(self.main("--close", "2026-12-23T020000Z/F01", "--how", "done on the Mac")[0], 0)
        self.main()
        self.assertEqual(self.items(), [])

    def test_the_day_itself_is_not_late_for_a_date_and_is_the_day_to_look_again(self):
        self.a_run(record("F01", "do_by_a_date", by_date="2026-12-24"))
        self.main(day="2026-12-24")
        self.assertNotIn("now due", self.page())
        self.a_run(record("F02", "look_again_later", look_again_on="2026-12-24", settles="x"), run="2026-12-24T020000Z")
        self.main(day="2026-12-24")
        self.assertIn("on 24 December, now due", self.page())

    def test_what_is_not_for_us_or_already_followed_is_only_counted(self):
        self.a_run(record("F01", "not_for_us"), record("F02", "already_followed"), record("F03", "fix_now"))
        self.main()
        self.assertEqual([i["outcome"] for i in self.items()], ["fix_now"])
        self.assertIn("3 findings. 1 matter to us, 1 we already follow, 1 are not for us", self.page())
        self.assertNotIn("Line of F01", self.page())

    def test_a_run_is_read_once(self):
        self.a_run(record("F01", "try_first"))
        self.main()
        self.assertEqual(self.main()[1], "open list: 1 open, 0 new\n")
        self.assertEqual(self.items()[0]["from"], ["2026-12-23T020000Z/F01"])

    def test_the_same_thing_to_look_at_again_found_twice_is_one_item(self):
        again = dict(settles="The new model is chosen.", look_again_on="2027-01-12")
        self.a_run(record("F01", "look_again_later", **again), record("F02", "look_again_later", **again))
        self.a_run(record("F01", "look_again_later", "Another line.", **again), run="2026-12-24T020000Z")
        self.main(day="2026-12-24")
        self.assertEqual(len(self.items()), 1)
        self.assertEqual(self.items()[0]["also"], ["Line of F02.", "Another line."])
        self.assertIn("found 3 times", self.page())

    def test_what_only_the_owner_decides_leaves_after_a_week(self):
        self.a_run(record("F01", "told_to_you"))
        self.main(day="2026-12-30")
        self.assertEqual(len(self.items()), 1)
        self.main(day="2026-12-31")
        self.assertEqual(self.items(), [])

    def test_a_rule_the_watch_changed_is_closed_and_one_it_held_stays(self):
        self.a_run(record("F01", "fix_now"), record("F02", "fix_now"))
        self.put("applied.json", [{"run": "2026-12-23T020000Z", "finding": "F01", "state": "changed"},
                                  {"run": "2026-12-23T020000Z", "finding": "F02", "state": "held"}])
        self.main()
        self.assertEqual([i["id"] for i in self.items()], ["2026-12-23T020000Z/F02"])

    def test_when_the_two_readers_disagree_the_page_says_so(self):
        self.a_run(record("F01", "fix_now"), told={"F01": {"second_reader": "wrong", "outcome": "look_again_later",
                   "judge_outcome": "fix_now", "second_reason": "The page says otherwise.", "look_again_on": "2027-01-05"}})
        self.main()
        self.assertEqual((self.items()[0]["outcome"], self.items()[0]["look_again_on"]), ("look_again_later", "2027-01-05"))
        self.assertIn("the two readers disagree", self.page())
        self.assertIn("The page says otherwise.", self.page())

    def test_a_run_that_stopped_halfway_is_read_when_it_is_whole(self):
        os.makedirs(os.path.join(self.data, "days/2026-12-23/watch/2026-12-23T020000Z"))
        self.main()
        self.assertEqual(self.items(), [])
        self.a_run(record("F01", "fix_now"))
        self.main()
        self.assertEqual(len(self.items()), 1)

    def test_two_items_that_say_the_same_in_other_words_can_be_joined_by_hand(self):
        self.a_run(record("F01", "fix_now"), record("F02", "fix_now", "The same, said otherwise."))
        self.main()
        one, two = (i["id"] for i in self.items())
        self.assertEqual(self.main("--join", two, "--into", one)[0], 0)
        self.assertEqual((len(self.items()), self.items()[0]["also"]), (1, ["The same, said otherwise."]))

    def test_closing_needs_a_reason_and_an_item_that_is_there(self):
        self.a_run(record("F01", "fix_now"))
        self.main()
        self.assertEqual(self.main("--close", "2026-12-23T020000Z/F01")[0], 2)
        self.assertEqual(self.main("--close", "nothing", "--how", "x")[0], 2)
        self.assertEqual(self.main("--join", "2026-12-23T020000Z/F01", "--into", "2026-12-23T020000Z/F01")[0], 2)
        self.assertEqual(len(self.items()), 1)


class ThePage(Base):
    def test_words_from_a_page_never_become_part_of_the_page(self):
        self.a_run(record("F01", "fix_now", "<script>alert(1)</script>", url="javascript:alert(1)",
                          changes=[{"do": "<img src=x>"}]))
        self.main()
        for bad in ("<script", "<img", "javascript:"):
            self.assertNotIn(bad, self.page())

    def test_the_public_log_only_counts(self):
        self.a_run(record("F01", "fix_now", "A private line."))
        self.assertEqual(self.main()[1], "open list: 1 open, 1 new\n")

    def test_before_anything_was_read_the_page_still_opens(self):
        self.assertEqual(self.main()[0], 0)
        self.assertIn("Nothing is open", self.page())


if __name__ == "__main__":
    unittest.main()
