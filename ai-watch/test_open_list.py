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


spec = importlib.util.spec_from_file_location("daily", os.path.join(HERE, "daily.py"))
daily = importlib.util.module_from_spec(spec)
spec.loader.exec_module(daily)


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

    def a_run(self, *records, run="2026-12-23T020000Z", wrong=None, silent=(), day=None):
        """What daily.py leaves: the accepted records, the second reader's accepted verdicts, the owner's lines."""
        folder = f"days/{day or run[:10]}/watch/{run}"
        for r in records:
            self.put(f"{folder}/accepted/record-{r['finding']}.json", r)
        verdicts = [dict({"finding": r["finding"], "verdict": "stands", "checked": "x", "what_is_wrong": "none", "evidence": [],
                          "should_be": r["outcome"]}, **(wrong or {}).get(r["finding"], {}))
                    for r in records if r["finding"] not in silent]
        self.put(f"{folder}/accepted-verdicts.json", {"verdicts": verdicts})
        self.put(f"{folder}/for-the-owner.json", daily.owner_lines(records, verdicts))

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
                                  {"run": "2026-12-23T020000Z", "finding": "F02", "state": "held", "why": "The old line is gone."}])
        self.main()
        self.assertEqual([i["id"] for i in self.items()], ["2026-12-23T020000Z/F02"])
        self.assertIn("The old line is gone.", self.page())

    def test_a_date_about_the_macs_versions_closes_when_the_mac_shows_them_and_not_before(self):
        self.a_run(record("F01", "do_by_a_date", by_date="2027-02-16"))
        self.main()
        state = self.state()
        state["items"][0]["mac_needs"] = {"claude_code": "2.1.345", "claude_desktop": "19.9903.1"}
        self.put("open-list.json", state)
        for code, desktop, still_open in (("2.1.330", "19.39161.7", 1), ("2.1.356", "", 1), ("2.1.356", "19.39161.7", 0)):
            self.put("places-kept/facts/mac-today.json", {"claude_code": code, "claude_desktop": desktop})
            self.main()
            self.assertEqual(len(self.items()), still_open, code)

    def test_a_mac_that_may_work_with_old_rules_is_one_item_until_it_is_well_again(self):
        well = {"checked": "2026-12-22", "rules_updated": True, "rule_file": "one line"}
        for bad, words in ((dict(well, checked="2026-12-10"), "has not reported since"),
                           (dict(well, rules_updated=False), "could not fetch"),
                           (dict(well, rule_file="own text"), "does not just load local.md"),
                           (dict(well, rule_file="put back"), "does not just load local.md")):
            self.put("places-kept/facts/mac-today.json", bad)
            self.main()
            self.main()
            self.assertEqual(len(self.items()), 1)
            self.assertIn(words, self.items()[0]["what"])
            self.assertIn(words, self.page())
        self.put("places-kept/facts/mac-today.json", well)
        self.main()
        self.assertEqual(self.items(), [])

    def test_an_item_that_closes_by_itself_is_never_joined_with_other_work(self):
        self.a_run(record("F01", "try_first"), record("F02", "try_first", url="https://example.com/other"))
        self.main()
        state = self.state()
        state["items"][0]["mac_needs"] = {"claude_code": "2.1.345"}
        with self.assertRaises(ol.Refused):
            ol.join(state, state["items"][1]["id"], state["items"][0]["id"], "2026-12-23")

    def test_a_record_kept_under_another_name_is_listed_too(self):
        self.a_run(record("F01", "fix_now"))
        self.put("days/2026-12-23/watch/2026-12-23T020000Z/accepted/misfiled-record-F02.json", record("F02", "fix_now"))
        self.main()
        self.assertEqual(len(self.items()), 2)

    def test_when_the_two_readers_disagree_the_page_says_so(self):
        self.a_run(record("F01", "fix_now", reason="A line is wrong."), wrong={"F01": {"verdict": "wrong",
                   "should_be": "not_for_us", "what_is_wrong": "The page says otherwise."}})
        self.main()
        self.assertEqual((self.items()[0]["outcome"], self.items()[0]["look_again_on"]), ("look_again_later", "2026-12-30"))
        self.assertIn("A line is wrong.", self.page())
        self.assertIn("the two readers disagree", self.page())
        self.assertIn("The page says otherwise.", self.page())

    def test_what_the_second_reader_calls_wrong_is_never_only_counted(self):
        self.a_run(record("F01", "already_followed"), wrong={"F01": {"verdict": "wrong", "should_be": "fix_now",
                   "what_is_wrong": "One file still holds the old rule."}})
        self.main()
        self.assertEqual(self.items()[0]["outcome"], "look_again_later")
        self.assertIn("One file still holds the old rule.", self.page())

    def test_a_date_the_judge_found_stays_also_when_the_second_reader_disagrees(self):
        self.a_run(record("F01", "do_by_a_date", by_date="2027-02-16"), wrong={"F01": {"verdict": "wrong",
                   "should_be": "not_for_us", "what_is_wrong": "x"}})
        self.main()
        self.assertEqual((self.items()[0]["outcome"], self.items()[0]["by_date"]), ("do_by_a_date", "2027-02-16"))
        self.assertIn("the two readers disagree", self.page())

    def test_a_record_the_second_reader_never_judged_says_that_and_not_that_they_disagree(self):
        self.a_run(record("F01", "fix_now"), silent=("F01",))
        self.main()
        self.assertIn("not checked by the second reader", self.page())
        self.assertNotIn("the two readers disagree", self.page())

    def test_a_finding_stays_open_while_a_part_of_it_outside_the_shared_rules_is_undone(self):
        self.a_run(record("F01", "fix_now", changes=[{"new": "x"}]))
        self.put("days/2026-12-23/watch/2026-12-23T020000Z/carry.json", {"for_threads": [
            {"finding": "F01", "action": "by_thread", "place": "B6", "do": "Say the same in the website's file."},
            {"finding": "F02", "action": "by_thread", "place": "F2", "do": "Not this one."}]})
        self.put("applied.json", [{"run": "2026-12-23T020000Z", "finding": "F01", "state": "changed"}])
        self.main()
        self.main()
        self.assertEqual(self.items()[0]["do"], ["B6: Say the same in the website's file."])
        self.assertIn("the rest is still to do", self.page())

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

    def test_items_with_different_dates_are_never_joined_and_joined_ones_keep_the_work_and_the_source(self):
        self.a_run(record("F01", "do_by_a_date", by_date="2027-02-16"), record("F02", "do_by_a_date", by_date="2027-03-30"),
                   record("F03", "do_by_a_date", by_date="2027-03-30", changes=[{"do": "Update the Mac."}]))
        self.main()
        one, two, three = (i["id"] for i in self.items())
        self.assertEqual(self.main("--join", one, "--into", two)[0], 2)
        self.assertEqual(len(self.items()), 3)
        self.assertEqual(self.main("--join", three, "--into", two)[0], 0)
        self.assertEqual(self.items()[1]["do"], ["Update the Mac."])
        self.assertIn("https://example.com/F03", self.page())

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

    def test_the_page_says_whether_the_watch_may_change_rules_and_shows_what_it_changed(self):
        self.a_run(record("F01", "fix_now", "The changed rule."), record("F02", "fix_now"))
        self.main()
        self.assertIn("it changes no rule", self.page())
        self.put("on.json", {"mode": "on", "said": "a made-up test"})
        self.put("applied.json", [{"run": "2026-12-23T020000Z", "finding": "F01", "state": "changed"}])
        switch = ("--switch", os.path.join(self.data, "on.json"))
        self.main(*switch)
        self.assertNotIn("changes no rule", self.page())
        self.assertNotIn("changes nothing", self.page())
        self.assertIn("Rules it changed", self.page())
        self.assertIn("The changed rule.", self.page())
        self.main(*switch, day="2026-12-31")
        self.assertNotIn("Rules it changed", self.page())

    def test_the_public_log_only_counts(self):
        self.a_run(record("F01", "fix_now", "A private line."))
        self.assertEqual(self.main()[1], "open list: 1 open, 1 new\n")

    def test_before_anything_was_read_the_page_still_opens(self):
        self.assertEqual(self.main()[0], 0)
        self.assertIn("Nothing is open", self.page())


if __name__ == "__main__":
    unittest.main()
