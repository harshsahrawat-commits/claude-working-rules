"""Tests of the program that makes the watch's changes one by one (apply.py), on a made-up master.
Run: python3 -m unittest ai-watch/test_apply.py
"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("apply_changes", os.path.join(HERE, "apply.py"))
apply = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apply)

MODELS = "- **Choose the model for the job, latest generation only (Opus 5.6, Sonnet 5.6)**, and so on."
WARN = "- **Warn before a sign-in window opens, and say which browser is used.**"
DATED = "- **Small pull requests, one goal each** (the owner, 7 December 2026)."
RULES = "\n".join(["# Working rules", "", MODELS, WARN, DATED, ""])
NEW = "- **Warn before a sign-in window opens, and name the browser and the page.**"
FACTS = {"dropped": [], "allowed": []}


def change(finding="F01", old=WARN, new=NEW, line=4, file="working-rules.md", action="replace"):
    return {"finding": finding, "file": file, "line": line, "action": action, "old": old, "new": new,
            "url": "https://example.com/page", "line_for_owner": "The sign-in warning now names the page."}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.master = os.path.join(self.tmp.name, "master")
        self.data = os.path.join(self.tmp.name, "data")
        self.put(self.master, "working-rules.md", RULES)
        self.put(self.master, "code-review.md", "# Code review\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "start")

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", self.master, *args],
                              capture_output=True, text=True, check=True).stdout

    def put(self, root, name, text):
        path = os.path.join(root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def rules(self):
        with open(os.path.join(self.master, "working-rules.md"), encoding="utf-8") as f:
            return f.read()

    def day(self, *changes, run="2026-12-23T020000Z"):
        self.put(self.data, f"days/{run[:10]}/watch/{run}/carry.json", json.dumps({"carried": list(changes)}))

    def run_it(self, line_reason=None, max_lines=None):
        return apply.run(self.master, self.data, "2026-12-23", FACTS, line_reason, max_lines)


class Applied(Base):
    def test_each_finding_becomes_one_commit_that_names_its_page_and_can_be_undone_alone(self):
        self.day(change(), change("F02", old=MODELS, new=NEW + " More.", line=3, action="add_after"))
        done = self.run_it()
        self.assertEqual([d["state"] for d in done], ["changed", "changed"])
        log = self.git("log", "--format=%s%n%b", "-2")
        self.assertIn("https://example.com/page", log)
        self.assertEqual(self.git("rev-list", "--count", "HEAD").strip(), "3")
        self.git("revert", "--no-edit", "HEAD")
        self.assertIn(WARN, self.rules())
        self.assertIn(" More.", self.rules())

    def test_a_line_that_moved_since_the_day_was_read_is_found_by_its_words(self):
        self.day(change(line=2))
        self.assertEqual(self.run_it()[0]["state"], "changed")
        self.assertIn(NEW, self.rules())

    def test_a_line_that_is_gone_or_stands_twice_is_held(self):
        self.day(change(old="- **Some other line that nobody holds any more.**"))
        self.assertEqual(self.run_it()[0]["state"], "held")
        self.put(self.master, "working-rules.md", RULES + WARN + "\n")
        self.day(change(), run="2026-12-23T030000Z")
        self.assertEqual(self.run_it()[-1]["state"], "held")
        self.assertNotIn(NEW, self.rules())

    def test_a_finding_with_two_lines_is_made_whole_or_not_at_all(self):
        self.day(change(), change(old="gone", new="x", line=9))
        self.assertEqual(self.run_it()[0]["state"], "held")
        self.assertEqual(self.rules(), RULES)

    def test_a_change_that_drops_the_owners_date_is_held(self):
        self.day(change(old=DATED, new="- **Small pull requests, one goal each.**", line=5))
        self.assertIn("date", self.run_it()[0]["why"])
        self.assertEqual(self.rules(), RULES)

    def test_a_change_that_would_leave_a_contradiction_behind_is_held(self):
        self.put(self.master, "code-review.md", "# Code review\n" + WARN + "\n")
        self.day(change())
        done = self.run_it()
        self.assertEqual((done[0]["state"], done[0]["contradictions"][0]["file"]), ("held", "master/code-review.md"))
        self.assertEqual(self.rules(), RULES)

    def test_a_file_that_is_not_a_shared_rule_file_is_never_touched(self):
        self.put(self.master, "README.md", WARN + "\n")
        self.day(change(file="README.md", line=1), change("F02", file="../data/x", line=1))
        self.assertEqual({d["state"] for d in self.run_it()}, {"held"})

    def test_a_line_that_does_not_pass_the_public_check_is_held(self):
        self.day(change())
        self.assertEqual(self.run_it(line_reason=lambda line: "a name" if "page" in line else None)[0]["state"], "held")

    def test_a_file_never_grows_past_its_limit_of_lines(self):
        self.day(change(action="add_after"))
        self.assertIn("limit", self.run_it(max_lines={"working-rules.md": 5})[0]["why"])

    def test_more_changes_than_the_days_limit_makes_none(self):
        self.day(*[change(f"F{n:02d}") for n in range(1, 14)])
        self.assertEqual({d["state"] for d in self.run_it()}, {"held"})
        self.assertEqual(self.rules(), RULES)

    def test_a_backlog_of_quiet_days_is_made_the_limit_counts_one_run(self):
        lines = [f"- **Rule number {n} of the made-up list, long enough to count.**" for n in range(14)]
        self.put(self.master, "working-rules.md", RULES + "\n".join(lines) + "\n")
        self.git("commit", "-qam", "more rules")
        for part, run in ((lines[:7], "2026-12-22T020000Z"), (lines[7:], "2026-12-23T020000Z")):
            self.day(*[change(f"F{n:02d}", old=line, new=line + " Now.") for n, line in enumerate(part)], run=run)
        self.assertEqual([d["state"] for d in self.run_it()], ["changed"] * 14)

    def test_a_change_after_which_the_models_can_no_longer_be_read_is_held_and_the_rest_goes_on(self):
        self.day(change(old=MODELS, new="- **Choose the model for the job.**", line=3), change("F02"))
        self.assertEqual([d["state"] for d in self.run_it()], ["held", "changed"])

    def test_a_project_the_master_keeps_no_copy_of_counts_as_a_place_too(self):
        self.put(self.data, "places-kept/projects/school/CLAUDE.md", WARN + "\n")
        self.day(change())
        done = self.run_it()
        self.assertEqual((done[0]["state"], done[0]["contradictions"][0]["file"]), ("held", "projects/school/CLAUDE.md"))


    def test_a_line_added_after_one_that_another_finding_replaces_is_made_too(self):
        self.day(change(), change("F02", new="- **A new line that follows the warning.**", action="add_after"))
        self.assertEqual([d["state"] for d in self.run_it()], ["changed", "changed"])
        self.assertIn(NEW + "\n- **A new line that follows the warning.**", self.rules())

    def test_exactly_as_many_changes_as_the_limit_are_made(self):
        most = apply.carry.MAX_CHANGES
        self.day(*(change(f"F{n:02}", new=f"- **Added line number {n} of this day.**", action="add_after") for n in range(most)))
        self.assertEqual([d["state"] for d in self.run_it()], ["changed"] * most)

    def test_an_address_that_does_not_pass_the_public_check_never_reaches_the_history(self):
        self.day(dict(change(), url="https://files.example.com/not-for-the-public"))
        self.assertEqual(self.run_it(lambda line: "a secret" if "not-for-the-public" in line else None)[0]["state"], "changed")
        self.assertNotIn("not-for-the-public", self.git("log", "--format=%B"))

    def test_a_change_whose_words_can_never_pass_the_public_check_is_held(self):
        self.day(change())
        done = self.run_it(lambda line: "a secret" if line.startswith("Undo") else None)
        self.assertEqual((done[0]["state"], self.rules()), ("held", RULES))


class OnceOnly(Base):
    def test_a_change_already_here_whose_note_was_lost_is_noted_as_made(self):
        self.day(change())
        first = self.run_it()
        again = self.run_it()
        self.assertEqual((again[0]["state"], again[0]["commit"]), ("changed", first[0]["commit"]))
        self.assertEqual(self.git("rev-list", "--count", "HEAD").strip(), "2")

    def test_a_run_exactly_a_week_old_is_still_made_and_one_a_day_older_is_not(self):
        self.day(change(), run="2026-12-16T020000Z")
        self.day(change(old=MODELS, new=MODELS + " More.", line=3), run="2026-12-15T020000Z")
        self.assertEqual([d["state"] for d in self.run_it()], ["held", "changed"])

    def test_a_change_the_owner_refused_is_never_made_and_one_joined_to_an_open_item_still_is(self):
        self.day(change(), change("F02", old=MODELS, new=MODELS + " More.", line=3))
        item = lambda closed, name, how="": {"closed": closed, "how": how, "from": [f"2026-12-23T020000Z/{name}"]}
        self.put(self.data, "open-list.json", json.dumps({"items": [item("2026-12-23", "F01", "the owner said no"),
                 item("2026-12-23", "F02", "the same as 2026-12-22T010000Z/F03"), item("", "F02")]}))
        self.assertEqual([d["finding"] for d in self.run_it()], ["F02"])
        self.assertIn(WARN, self.rules())

    def test_a_change_the_owner_refused_is_held_when_a_later_run_finds_it_again_under_another_id(self):
        self.day(change(), run="2026-12-22T020000Z")
        self.day(change("F09", new=NEW + " Again."), change("F10", old=MODELS, new=MODELS + " More.", line=3))
        item = {"closed": "2026-12-22", "outcome": "fix_now", "from": ["2026-12-22T020000Z/F01"], "how": "the owner said no"}
        self.put(self.data, "open-list.json", json.dumps({"items": [item]}))
        done = {d["finding"]: d for d in self.run_it()}
        self.assertEqual((done["F09"]["state"], done["F10"]["state"]), ("held", "changed"))
        self.assertIn("the owner said no", done["F09"]["why"])
        self.assertIn(WARN, self.rules())

    def test_a_refused_added_line_is_held_in_other_words_and_places_but_another_line_after_the_same_one_is_made(self):
        add = lambda finding, new: change(finding, new=new, action="add_after")
        self.day(add("F01", "- **Close the sign-in window when the check is done.**"), run="2026-12-22T020000Z")
        self.day(dict(add("F08", "- **Always close the sign-in window once the check is done.**"), old=MODELS, line=3), add("F09", "- **Keep one browser tab for each project.**"))
        item = {"closed": "2026-12-22", "from": ["2026-12-22T020000Z/F01"], "how": "the owner said no"}
        self.put(self.data, "open-list.json", json.dumps({"items": [item]}))
        self.assertEqual({d["finding"]: d["state"] for d in self.run_it()}, {"F08": "held", "F09": "changed"})

    def test_a_line_this_program_changed_or_whose_item_was_joined_may_change_again(self):
        self.day(change(), run="2026-12-22T020000Z")
        self.day(change("F09"))
        for how in (apply._load("open_list").CHANGED, apply._load("open_list").MAC_READY, "the same as 2026-12-22T010000Z/F02"):
            item = {"closed": "2026-12-22", "outcome": "fix_now", "from": ["2026-12-22T020000Z/F01"], "how": how}
            self.put(self.data, "open-list.json", json.dumps({"items": [item]}))
            self.assertEqual(apply.settled(self.data), [], how)

    def test_a_finding_already_made_or_held_is_never_tried_again(self):
        self.day(change())
        first = self.run_it()
        self.put(self.data, "applied.json", json.dumps(first))
        self.assertEqual(self.run_it(), [])

    def test_a_run_older_than_a_week_is_held_and_noted_never_made(self):
        self.day(change(), run="2026-12-10T020000Z")
        done = self.run_it()
        self.assertEqual(done[0]["state"], "held")
        self.assertIn("week", done[0]["why"])
        self.assertEqual(self.rules(), RULES)

    def test_a_fresh_run_that_read_an_old_day_is_not_old(self):
        self.put(self.data, "days/2026-12-01/watch/2026-12-23T020000Z/carry.json", json.dumps({"carried": [change()]}))
        self.assertEqual(self.run_it()[0]["state"], "changed")

    def test_a_line_somebody_added_already_is_not_added_twice(self):
        self.put(self.master, "working-rules.md", RULES.replace(WARN, WARN + "\n" + NEW))
        self.git("commit", "-q", "-am", "added by hand")
        self.day(change(action="add_after"))
        self.assertEqual(self.run_it()[0]["state"], "held")
        self.assertEqual(self.rules().count(NEW), 1)


class Switch(Base):
    def main(self, mode, said="the owner, in a made-up test"):
        self.day(change())
        switch = os.path.join(self.tmp.name, "apply.json")
        self.put(self.tmp.name, "apply.json", json.dumps({"mode": mode, "said": said}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = apply.main(["--master", self.master, "--data", self.data, "--switch", switch, "--day", "2026-12-23"])
        return code, out.getvalue()

    def test_switched_off_it_changes_nothing_and_says_so(self):
        code, said = self.main("off")
        self.assertEqual((code, self.rules()), (0, RULES))
        self.assertIn("switched off", said)

    def test_a_word_it_does_not_know_stops_it(self):
        with self.assertRaises(SystemExit):
            self.main("yes")
        self.assertEqual(self.rules(), RULES)

    def test_switched_on_it_writes_what_it_did_and_the_public_log_only_counts(self):
        code, said = self.main("on")
        self.assertEqual(code, 0)
        self.assertIn(NEW, self.rules())
        with open(os.path.join(self.data, "applied.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)[0]["state"], "changed")
        self.assertEqual(said, "changed: 1 findings; held: 0 findings\n")

    def test_it_is_only_ever_on_with_the_owners_answer_written_beside_it(self):
        with open(os.path.join(HERE, "run", "apply.json"), encoding="utf-8") as f:
            switch = json.load(f)
        self.assertIn(switch["mode"], ("off", "on"))
        self.assertTrue(switch["mode"] == "off" or switch["said"].strip())

    def test_switched_on_without_the_owners_answer_it_stops(self):
        with self.assertRaises(SystemExit):
            self.main("on", said=" ")
        self.assertEqual(self.rules(), RULES)


if __name__ == "__main__":
    unittest.main()
