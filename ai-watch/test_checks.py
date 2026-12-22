"""Tests of the program that refuses a finding, a record or a verdict an agent wrote wrongly (checks.py).

Each test is named by the rule it holds. The pages, rule files and versions below are made up for the tests.
Run: python3 -m unittest ai-watch/test_checks.py
"""
import copy
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("checks", os.path.join(HERE, "checks.py"))
checks = importlib.util.module_from_spec(spec)
sys.modules["checks"] = checks
spec.loader.exec_module(checks)

RULE = ("- **Run the tool before a release.** Use `tool check` on every branch before it merges, "
        "because a release once went out unchecked (the owner, 1 December 2026).")
NESTED = "  - **A nested rule.** The second reviewer runs `tool check --strict` on the branch it reads."
APP = "- **The app's own rule.** The app runs `tool check` in its build script before a release goes out."
MAC = "- The tool on the Mac: version 3.0, seen on 18 December 2026."
PAGE_1 = ("# The tool needs a newer version\n\nDec 1, 2026\n\nFrom March 1, 2027, `tool check` needs version 3.2 "
          "or later.\n\nRun `tool check --all` before **every** release, it\u2019s what we recommend.\n")
PAGE_2 = "# Sheets for everyone\n\nSheets are now available on every plan.\n\n- Account type: Team\n"
INVENTORY = ("# Every place\n\n## A. The master\n\n### A1. Shared working rules\n\nThe rules every project reads.\n\n"
             "## B. Each repository\n\n### B2. The app\n\nIts settings file is not a file of the snapshot.\n\n"
             "#### B3. Not a place\n\nA heading of another depth names no place.\n\n"
             "## More of the master\n\n### A2. Review standard\n\n### A3. Set-up steps\n\n### A5. Starting text\n")
FILES = {
    "day/index.json": json.dumps({"day": "2026-12-21", "items": [
        {"item": "01", "file": "day/items/01-tool.md", "url": "https://example.com/tool", "page_date": "Dec 1, 2026"},
        {"item": "02", "file": "day/items/02-sheets.md", "url": "https://example.com/sheets",
         "page_date": "Dec 2, 2026"}]}),
    "day/items/01-tool.md": "Item: 01\nURL: https://example.com/tool\n\n----\n\n" + PAGE_1,
    "day/items/02-sheets.md": "Item: 02\nURL: https://example.com/sheets\n\n----\n\n" + PAGE_2,
    "places/master/working-rules.md": "# Working rules\n\n" + RULE + "\n" + NESTED + "\nShort line.\n",
    "places/master/CLAUDE.md": "# The master's own file\n",
    "places/projects/app/CLAUDE.md": APP + "\n",
    "places/facts/mac.md": MAC + "\n",
    "places/facts/inventory.md": INVENTORY,
    "places/master/code-review.md": "# Code review\n",
    "places/master/project-setup.md": "# Set-up steps\n",
    "places/master/project-instructions-starter.md": "# Starting text\n",
}
WR = "places/master/working-rules.md"
WHOLE = {"A1": [WR], "A2": ["places/master/code-review.md"], "A3": ["places/master/project-setup.md"],
         "A5": ["places/master/project-instructions-starter.md"]}
FILES["places/facts/whole-files.json"] = json.dumps(WHOLE)


def good_findings():
    return {"day": "2026-12-21",
            "items": [{"item": "01", "main_point": "The tool needs version 3.2 from March."},
                      {"item": "02", "main_point": "Sheets are open to every plan."}],
            "findings": [
                {"id": "F01", "item": "01", "url": "https://example.com/tool", "page_date": "Dec 1, 2026",
                 "heading": "The tool needs a newer version", "kind": "fact",
                 "what_changed": "From 1 March 2027 the check command needs version 3.2 or later.",
                 "page_words": ["From March 1, 2027, `tool check` needs version 3.2 or later."],
                 "details": ["3.2", "March 1, 2027", "tool check"]},
                {"id": "F02", "item": "02", "url": "https://example.com/sheets", "page_date": "Dec 2, 2026",
                 "heading": "Sheets for everyone", "kind": "fact", "what_changed": "Sheets are on every plan.",
                 "page_words": ["Sheets are now available on every plan."], "details": []}]}


def unused(outcome):
    return "not used: the outcome is not " + outcome


def good_record():
    """A fix_now record: the page states a fact, and line 3 of the rules gets the version added."""
    return {"finding": "F01",
            "page_words": ["From March 1, 2027, `tool check` needs version 3.2 or later."],
            "url": "https://example.com/tool", "page_date": "Dec 1, 2026", "kind": "fact",
            "today": [{"file": WR, "line": 3, "words": "Use `tool check` on every branch before it merges"}],
            "today_note": "The rule names the command and no version.", "gap": "line_wrong",
            "places": [{"file": "places/projects/app/CLAUDE.md", "line": 1,
                        "words": "The app runs `tool check` in its build script", "why": "The same command."},
                       {"file": "places/facts/mac.md", "line": 1, "words": MAC, "why": "The Mac has 3.0."}],
            "places_note": "none", "whose": "workflow",
            "changes": [{"file": WR, "line": 3, "old": RULE, "new": RULE + " It needs version 3.2 or later.",
                         "route": "master"}],
            "instead": "nothing", "proof": "Run `tool --version` on each machine.",
            "reason": "A fact from the tool's own page makes the line incomplete.", "outcome": "fix_now",
            "by_date": unused("do_by_a_date"), "look_again_on": unused("look_again_later"),
            "settles": unused("look_again_later"), "line_for_owner": "The check command needs version 3.2 from March."}


def by_thread(**other):
    """A change in a place that is not a file of the snapshot: the place's id, and what a thread changes there."""
    return dict({"action": "by_thread", "place": "B2", "route": "thread",
                 "do": "Add the six deny rules to the app's settings file."}, **other)


def quiet_record():
    """A not_for_us record for the second finding."""
    r = good_record()
    r.update(finding="F02", page_words=["Sheets are now available on every plan."],
             url="https://example.com/sheets", page_date="Dec 2, 2026", today=[],
             today_note="Nothing in the places names a spreadsheet; searched for sheet and spreadsheet.",
             gap="not_ours", places=[], places_note="none", changes=[], instead="nothing",
             proof="A search of places/ for sheet finds nothing.", reason="No place of the owner's is touched.",
             outcome="not_for_us", line_for_owner="Sheets are open to every plan; nothing changes for us.")
    return r


def good_verdicts():
    return {"verdicts": [
        {"finding": "F01", "verdict": "stands", "checked": "Opened line 3 and searched for the command.",
         "what_is_wrong": "none", "should_be": "fix_now",
         "evidence": [{"file": WR, "line": 4,
                       "words": "The second reviewer runs `tool check --strict` on the branch it reads."}]},
        {"finding": "F02", "verdict": "wrong", "checked": "Searched the places for sheet.",
         "what_is_wrong": "The page is about every plan, and the record leaves that out.",
         "evidence": [{"file": "day/items/02-sheets.md", "line": 7, "words": "Sheets are now available on every plan."}],
         "should_be": "told_to_you"}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        for path, text in FILES.items():
            full = os.path.join(self.tmp.name, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
        self.snap = checks.Snapshot(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def codes(self, result, kind="problems"):
        return sorted({p["code"] for p in result[kind]})

    def findings(self, change=None):
        doc = good_findings()
        if change:
            change(doc)
        return checks.check_findings(doc, self.snap)

    def records(self, change=None, both=True):
        recs = [good_record(), quiet_record()] if both else [good_record()]
        if change:
            change(recs[0])
        return checks.check_records(recs, good_findings(), self.snap)

    def verdicts(self, change=None):
        doc = good_verdicts()
        if change:
            change(doc)
        return checks.check_verdicts(doc, [good_record(), quiet_record()], self.snap)


class Findings(Base):
    def test_a_well_formed_set_of_findings_is_accepted_whole(self):
        r = self.findings()
        self.assertEqual(r["problems"], [])
        self.assertEqual(r["accepted"], ["F01", "F02"])
        self.assertEqual(r["refused"], [])

    def test_a_quote_that_is_not_on_the_page_refuses_the_finding(self):
        r = self.findings(lambda d: d["findings"][0]["page_words"].append("The tool needs version 4 or later."))
        self.assertEqual(self.codes(r), ["quote_not_on_page"])
        self.assertEqual(r["refused"], ["F01"])

    def test_a_quote_split_over_lines_differently_from_the_page_still_counts(self):
        r = self.findings(lambda d: d["findings"][0].update(
            page_words=["From March 1, 2027,\n`tool check` needs  version 3.2 or later."]))
        self.assertEqual(r["problems"], [])

    def test_a_quote_that_differs_only_in_markdown_marks_or_curly_quotes_is_accepted_with_a_note(self):
        r = self.findings(lambda d: d["findings"][0].update(
            page_words=["Run tool check --all before every release, it's what we recommend."]))
        self.assertEqual(r["problems"], [])
        self.assertEqual(self.codes(r, "notes"), ["quote_inexact"])

    def test_two_quotes_joined_by_dots_are_refused(self):
        r = self.findings(lambda d: d["findings"][0].update(
            page_words=["From March 1, 2027 ... it\u2019s what we recommend."]))
        self.assertEqual(self.codes(r), ["quote_not_on_page"])

    def test_a_quote_much_longer_than_600_characters_is_refused(self):
        long_page = "word " * 200
        with open(os.path.join(self.tmp.name, "day/items/02-sheets.md"), "a", encoding="utf-8") as f:
            f.write(long_page)
        self.snap = checks.Snapshot(self.tmp.name)
        r = self.findings(lambda d: d["findings"][1].update(page_words=[long_page.strip()]))
        self.assertEqual(self.codes(r), ["quote_too_long"])

    def test_a_finding_with_a_missing_or_empty_line_is_refused(self):
        def change(d):
            del d["findings"][0]["details"]
            d["findings"][1]["what_changed"] = "  "
        r = self.findings(change)
        self.assertEqual(self.codes(r), ["empty_line", "missing_line"])
        self.assertEqual(r["refused"], ["F01", "F02"])

    def test_kind_is_fact_or_advice_and_nothing_else(self):
        r = self.findings(lambda d: d["findings"][0].update(kind="news"))
        self.assertEqual(self.codes(r), ["bad_value"])

    def test_a_finding_names_an_item_of_the_day_and_its_own_address(self):
        def change(d):
            d["findings"][0]["url"] = "https://example.com/other"
            d["findings"][1]["item"] = "09"
        r = self.findings(change)
        self.assertEqual(self.codes(r), ["item_unknown", "item_without_finding", "url_differs"])

    def test_every_item_of_the_day_has_a_finding_and_a_main_point(self):
        def change(d):
            d["findings"].pop()
            d["items"].pop()
        r = self.findings(change)
        self.assertEqual(self.codes(r), ["item_without_finding", "item_without_main_point"])

    def test_finding_ids_are_F01_F02_in_order_and_never_repeat(self):
        r = self.findings(lambda d: d["findings"][1].update(id="F01"))
        self.assertIn("id_twice", self.codes(r))
        r = self.findings(lambda d: d["findings"][1].update(id="F07"))
        self.assertEqual(self.codes(r), ["id_not_in_order"])

    def test_a_file_that_is_not_the_agreed_shape_is_refused_as_a_whole(self):
        self.assertEqual(self.codes(checks.check_findings(["F01"], self.snap)), ["not_the_shape"])
        self.assertEqual(self.codes(checks.check_findings({"findings": "none"}, self.snap)), ["not_the_shape"])


    def test_a_value_of_the_wrong_kind_refuses_that_finding_and_not_the_whole_file(self):
        r = self.findings(lambda d: d["findings"][0].update(item=["01"]))
        self.assertEqual(self.codes(r), ["item_without_finding", "not_the_shape"])
        self.assertEqual(r["accepted"], ["F02"])
        r = self.findings(lambda d: d["findings"][0].update(id=["F01"]))
        self.assertIn("id_not_in_order", self.codes(r))

    def test_an_item_that_gives_no_date_takes_the_word_none(self):
        index = json.loads(FILES["day/index.json"])
        del index["items"][1]["page_date"]
        with open(os.path.join(self.tmp.name, "day", "index.json"), "w", encoding="utf-8") as f:
            json.dump(index, f)
        self.snap = checks.Snapshot(self.tmp.name)
        r = self.findings(lambda d: d["findings"][1].update(page_date="none"))
        self.assertEqual((r["problems"], r["notes"]), ([], []))
        r = self.findings(lambda d: d["findings"][1].update(page_date=""))
        self.assertEqual(self.codes(r), ["empty_line"])

    def test_a_page_whose_text_cannot_be_opened_refuses_what_quotes_it(self):
        with open(os.path.join(self.tmp.name, "day", "items", "01-tool.md"), "wb") as f:
            f.write(b"Item: 01\n\n----\n\ncaf\xe9 is not text this program can read\n")
        self.snap = checks.Snapshot(self.tmp.name)
        r = self.findings()
        self.assertEqual(self.codes(r), ["page_not_readable"])
        self.assertEqual((r["refused"], r["accepted"]), (["F01"], ["F02"]))
        r = self.records()
        self.assertIn("page_not_readable", self.codes(r))
        self.assertIn("F01", r["refused"])


class Records(Base):
    def test_a_complete_fix_now_record_and_a_quiet_record_are_accepted(self):
        r = self.records()
        self.assertEqual(r["problems"], [])
        self.assertEqual(r["accepted"], ["F01", "F02"])

    def test_a_record_with_a_missing_line_is_refused(self):
        r = self.records(lambda x: x.pop("proof"))
        self.assertEqual(self.codes(r), ["missing_line"])
        self.assertEqual(r["refused"], ["F01"])

    def test_a_record_with_an_empty_line_is_refused(self):
        r = self.records(lambda x: x.update(reason=""))
        self.assertEqual(self.codes(r), ["empty_line"])

    def test_gap_whose_outcome_and_kind_take_only_their_listed_values(self):
        r = self.records(lambda x: x.update(gap="unclear", whose="everyone", outcome="maybe", kind="news"))
        self.assertEqual(self.codes(r), ["bad_value"])
        self.assertEqual(len(r["problems"]), 4)

    def test_a_page_quote_that_is_not_on_the_page_refuses_the_record(self):
        r = self.records(lambda x: x.update(page_words=["The tool needs version 9."]))
        self.assertEqual(self.codes(r), ["quote_not_on_page"])

    def test_a_quoted_line_must_hold_those_words_at_that_line_number(self):
        r = self.records(lambda x: x["today"][0].update(line=4))
        self.assertEqual(self.codes(r), ["words_not_on_line"])

    def test_a_quoted_file_must_be_in_the_snapshot(self):
        r = self.records(lambda x: x["today"][0].update(file="places/master/nowhere.md"))
        self.assertEqual(self.codes(r), ["file_not_in_snapshot"])

    def test_a_path_without_the_places_folder_in_front_is_refused_with_its_whole_path(self):
        result = self.records(lambda x: x["today"][0].update(file="master/working-rules.md"))
        self.assertEqual(result["refused"], ["F01"])
        self.assertIn("its whole path is 'places/master/working-rules.md'", result["problems"][0]["say"])

    def test_a_line_number_written_as_text_is_refused_with_what_is_wrong(self):
        result = self.records(lambda x: x["today"][0].update(line="3"))
        self.assertEqual(self.codes(result), ["line_not_in_file"])
        self.assertIn("one whole number", result["problems"][0]["say"])

    def test_a_path_that_leaves_the_snapshot_is_refused_without_being_opened(self):
        for path in ("../outside.md", "/etc/hostname", "places/../../outside.md", "notes/x.md"):
            r = self.records(lambda x, p=path: x["today"][0].update(file=p))
            self.assertEqual(self.codes(r), ["file_not_in_snapshot"], path)

    def test_a_line_number_past_the_end_of_the_file_is_refused(self):
        r = self.records(lambda x: x["today"][0].update(line=99))
        self.assertEqual(self.codes(r), ["line_not_in_file"])

    def test_a_quote_of_a_few_words_from_a_long_line_is_refused(self):
        r = self.records(lambda x: x["today"][0].update(words="`tool check`"))
        self.assertEqual(self.codes(r), ["quote_too_short"])

    def test_a_short_line_may_be_quoted_whole(self):
        r = self.records(lambda x: x["today"].append({"file": WR, "line": 5, "words": "Short line."}))
        self.assertEqual(r["problems"], [])

    def test_today_may_be_empty_only_with_a_note_that_says_what_was_searched(self):
        r = self.records(lambda x: x.update(today=[], today_note=""))
        self.assertIn("empty_line", self.codes(r))

    def test_each_place_says_why_it_is_listed(self):
        r = self.records(lambda x: x["places"][0].pop("why"))
        self.assertEqual(self.codes(r), ["missing_line"])

    def test_the_old_line_of_a_change_is_the_whole_line_as_it_stands(self):
        r = self.records(lambda x: x["changes"][0].update(old="Use `tool check` on every branch before it merges"))
        self.assertEqual(self.codes(r), ["old_not_the_line"])

    def test_the_old_line_keeps_the_spaces_a_nested_line_begins_with(self):
        def change(x):
            x["changes"][0].update(line=4, old=NESTED.strip(), new=NESTED.strip() + " More.")
        self.assertEqual(self.codes(self.records(change)), ["old_not_the_line"])

    def test_the_new_line_differs_from_the_old_and_stays_one_line(self):
        r = self.records(lambda x: x["changes"][0].update(new=RULE))
        self.assertEqual(self.codes(r), ["new_same_as_old"])
        r = self.records(lambda x: x["changes"][0].update(new=RULE + "\n- A second rule."))
        self.assertEqual(self.codes(r), ["new_not_one_line"])

    def test_a_shared_rule_file_is_changed_by_the_route_master_and_no_other_file_is(self):
        r = self.records(lambda x: x["changes"][0].update(route="thread"))
        self.assertEqual(self.codes(r), ["route_wrong"])

        def change(x):
            x["changes"].append({"file": "places/projects/app/CLAUDE.md", "line": 1, "old": APP,
                                 "new": APP + " It needs 3.2.", "route": "master"})
        self.assertEqual(self.codes(self.records(change)), ["route_wrong"])

    def test_the_masters_own_file_is_never_changed_by_the_route_master(self):
        def change(x):
            x["changes"][0].update(file="places/master/CLAUDE.md", line=1, old="# The master's own file",
                                   new="# Another title")
        self.assertEqual(self.codes(self.records(change)), ["route_wrong"])

    def test_a_file_of_facts_is_never_changed(self):
        def change(x):
            x["changes"][0].update(file="places/facts/mac.md", line=1, old=MAC, new=MAC + " Now 3.2.", route="thread")
        self.assertEqual(self.codes(self.records(change)), ["file_not_changeable"])

    def test_one_line_is_changed_once_in_a_record(self):
        r = self.records(lambda x: x["changes"].append(dict(x["changes"][0], new=RULE + " Twice.")))
        self.assertEqual(self.codes(r), ["line_changed_twice"])

    def test_a_path_written_another_way_than_the_snapshot_names_it_is_refused(self):
        for odd in ("places/master/./working-rules.md", "places/./master/working-rules.md",
                    "places//master/working-rules.md", "./places/master/working-rules.md",
                    "places/master/working-rules.md/", "places\\master\\working-rules.md"):
            r = self.records(lambda x: x["changes"][0].update(file=odd, route="thread"))
            self.assertEqual(self.codes(r), ["file_not_in_snapshot"], odd)
            r = self.records(lambda x: x["today"][0].update(file=odd))
            self.assertEqual(self.codes(r), ["file_not_in_snapshot"], odd)

    def test_a_path_with_a_character_no_file_name_holds_is_refused_and_stops_nothing(self):
        r = self.records(lambda x: x["today"][0].update(file="places/master/\u0000rules.md"))
        self.assertEqual(self.codes(r), ["file_not_in_snapshot"])
        self.assertEqual(r["accepted"], ["F02"])

    def test_what_we_do_today_is_shown_from_the_owner_s_files_and_never_from_the_page(self):
        page = {"file": "day/items/01-tool.md", "line": 1, "words": "From March 1, 2027, `tool check` needs version 3.2"}
        r = self.records(lambda x: x.update(today=[page]))
        self.assertEqual(self.codes(r), ["not_a_place"])
        r = self.records(lambda x: x["places"].append(dict(page, why="The page says so.")))
        self.assertEqual(self.codes(r), ["not_a_place"])

    def test_a_change_takes_away_a_line_only_when_it_says_remove(self):
        def remove(x):
            x["changes"][0].pop("new")
            x["changes"][0]["action"] = "remove"
        self.assertEqual(self.records(remove)["problems"], [])
        r = self.records(lambda x: x["changes"][0].update(new=""))
        self.assertEqual(self.codes(r), ["missing_line"])
        r = self.records(lambda x: x["changes"][0].update(action="remove"))
        self.assertEqual(self.codes(r), ["remove_with_a_new_line"])

    def test_a_change_can_add_a_line_after_a_line_that_stays(self):
        added = "- **A new rule.** It says one thing, covers one case and gives its one reason (the page, 1 December 2026)."
        r = self.records(lambda x: x["changes"][0].update(action="add_after", new=added))
        self.assertEqual(r["problems"], [])
        r = self.records(lambda x: x["changes"][0].update(action="add_after", new=added, old="Another line."))
        self.assertEqual(self.codes(r), ["old_not_the_line"])
        r = self.records(lambda x: x["changes"][0].update(action="add_after", new=""))
        self.assertEqual(self.codes(r), ["missing_line"])

    def test_a_line_can_be_replaced_and_have_a_line_added_after_it_in_one_record(self):
        def both(x):
            x["changes"].append(dict(x["changes"][0], action="add_after", new="- **One more rule.** With its reason."))
        self.assertEqual(self.records(both)["problems"], [])

        def twice(x):
            both(x)
            x["changes"].append(dict(x["changes"][1], new="- **And another.** With its reason."))
        self.assertEqual(self.codes(self.records(twice)), ["line_changed_twice"])

    def test_the_action_of_a_change_is_replace_remove_or_add_after(self):
        r = self.records(lambda x: x["changes"][0].update(action="rewrite"))
        self.assertEqual(self.codes(r), ["bad_value"])
        self.assertEqual(self.records(lambda x: x["changes"][0].update(action="replace"))["problems"], [])

    def test_findings_that_are_not_the_agreed_shape_stop_no_record_check(self):
        doc = good_findings()
        doc["findings"].append("not a finding")
        doc["findings"].append({"id": ["F04"]})
        r = checks.check_records([good_record(), quiet_record()], doc, self.snap)
        self.assertEqual(r["accepted"], ["F01", "F02"])
        records, problems = checks.join_record_files({"record-F01.json": good_record()}, doc)
        self.assertEqual((len(records), problems), (1, []))

    def test_fix_now_needs_a_change(self):
        r = self.records(lambda x: x.update(changes=[]))
        self.assertEqual(self.codes(r), ["outcome_rule"])

    def test_fix_now_may_hand_a_place_that_is_not_a_file_to_a_thread_by_its_id_in_the_inventory(self):
        base = dict(kind="advice", gap="rule_not_followed", changes=[by_thread()], instead="nothing")
        r = self.records(lambda x: x.update(base))
        self.assertEqual(r["problems"], [])
        self.assertEqual(r["accepted"], ["F01", "F02"])
        both = [good_record()["changes"][0], by_thread()]
        self.assertEqual(self.records(lambda x: x.update(changes=both))["problems"], [])

    def test_fix_now_with_no_change_is_refused_whatever_instead_says(self):
        base = dict(kind="advice", gap="rule_not_followed", changes=[])
        for said in ("nothing", "None, with the reason: no line changes.", "A line to the owner.",
                     "A thread adds the six deny rules to the app's settings file, which is not a file here.",
                     "No file here holds the settings; a thread adds the six deny rules to the app's settings file.",
                     "A Mac session edits the settings file of the app.",
                     "Not needed: no thread changes anything.",
                     "Already done last week: there is nothing left for a thread to change.",
                     "This is not work for a thread, so nothing is done.", "- nothing for a thread"):
            r = self.records(lambda x, s=said: x.update(base, instead=s))
            self.assertEqual(self.codes(r), ["outcome_rule"], said)

    def test_a_change_by_a_thread_names_a_place_by_its_id_in_the_inventory(self):
        base = dict(kind="advice", gap="rule_not_followed", instead="nothing")
        for place in ("B9", "Z1", "b2", "B2.", "B3", "The app", "places/projects/app/CLAUDE.md", 2, ["B2"]):
            r = self.records(lambda x, p=place: x.update(base, changes=[by_thread(place=p)]))
            self.assertEqual(self.codes(r), ["place_unknown"], place)
            self.assertEqual(r["refused"], ["F01"])
        for name in ("place", "do", "route"):
            entry = by_thread()
            entry.pop(name)
            r = self.records(lambda x, e=entry: x.update(base, changes=[e]))
            self.assertEqual(self.codes(r), ["missing_line"], name)
            r = self.records(lambda x, n=name: x.update(base, changes=[by_thread(**{n: ""})]))
            self.assertEqual(self.codes(r), ["missing_line"], name)

    def test_a_change_by_a_thread_says_in_a_sentence_what_the_thread_changes_there(self):
        base = dict(kind="advice", gap="rule_not_followed", instead="nothing")
        for do in ("nothing", "Fix it.", "none: no change", "x" * 19, "n o t h i n g" + " " * 20):
            r = self.records(lambda x, d=do: x.update(base, changes=[by_thread(do=d)]))
            self.assertEqual(self.codes(r), ["do_too_short"], do)
        for do in (["Add the six deny rules to the app's settings file."], 6, {"add": "six deny rules"}):
            r = self.records(lambda x, d=do: x.update(base, changes=[by_thread(do=d)]))
            self.assertEqual(self.codes(r), ["not_the_shape"], str(do))

    def test_a_program_holds_the_length_of_what_a_thread_is_told_and_the_second_reader_its_sense(self):
        # No program can tell a sentence that names work from one that names none without matching words,
        # which refused real hand-overs. The second reader's instructions give it this to prove wrong.
        base = dict(kind="advice", gap="rule_not_followed", instead="nothing")
        r = self.records(lambda x: x.update(base, changes=[by_thread(do="Nothing has to be done here.")]))
        self.assertEqual(r["problems"], [])
        with open(os.path.join(HERE, "agents", "second-reader.md"), encoding="utf-8") as f:
            self.assertIn("that its `do` names no work a thread can do", f.read())

    def test_a_change_by_a_thread_goes_by_the_route_thread_and_names_no_line_of_a_file(self):
        base = dict(kind="advice", gap="rule_not_followed", instead="nothing")
        r = self.records(lambda x: x.update(base, changes=[by_thread(route="master")]))
        self.assertEqual(self.codes(r), ["route_wrong"])
        for name, value in (("file", WR), ("line", 3), ("old", RULE), ("new", RULE + " More.")):
            r = self.records(lambda x, n=name, v=value: x.update(base, changes=[by_thread(**{n: v})]))
            self.assertEqual(self.codes(r), ["not_the_shape"], name)

    def test_a_place_that_is_a_file_of_the_snapshot_is_never_handed_to_a_thread(self):
        fix = dict(kind="advice", gap="rule_not_followed", instead="nothing", changes=[by_thread(place="A1")])
        r = self.records(lambda x: x.update(fix))
        self.assertEqual(self.codes(r), ["place_is_a_file"])
        self.assertEqual(r["refused"], ["F01"])
        trial = dict(outcome="try_first", gap="nothing_and_should", kind="advice", changes=[by_thread(place="A1")])
        self.assertEqual(self.codes(self.records(lambda x: x.update(trial))), ["place_is_a_file"])

    def test_a_place_is_handed_to_a_thread_only_when_the_snapshot_says_which_places_are_files(self):
        base = dict(kind="advice", gap="rule_not_followed", instead="nothing", changes=[by_thread()])
        path = os.path.join(self.tmp.name, "places", "facts", "whole-files.json")
        def without(place, **more):
            return json.dumps(dict({k: v for k, v in WHOLE.items() if k != place}, **more))
        both = [WR, "places/master/code-review.md"]
        for text in (None, "", "not json", "[]", '["A1"]', json.dumps(dict(WHOLE, A1=WR)),
                     json.dumps(dict(WHOLE, A1=[])), json.dumps(dict(WHOLE, B2=["places/master/nowhere.md"])),
                     json.dumps(dict(WHOLE, B2=["day/items/01-tool.md"])), json.dumps(dict(WHOLE, B2=["../outside.md"])),
                     json.dumps(dict(WHOLE, Z9=[WR])), json.dumps(dict(WHOLE, B2=[3])),
                     # a list with no row of its own for a shared rule file has lost that row, also when a
                     # row of two files still names the file
                     "{}", without("A1"), without("A2"), without("A3"), without("A5"),
                     without("A1", A1=["places/master/CLAUDE.md"]), without("A1", B2=both), without("A2", B2=both)):
            if text is None:
                os.remove(path)
            else:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
            records = [dict(good_record(), **base), quiet_record()]
            r = checks.check_records(records, good_findings(), checks.Snapshot(self.tmp.name))
            self.assertEqual(self.codes(r), ["place_unknown"], text)
            self.assertEqual(r["refused"], ["F01"], text)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(WHOLE, A1=[WR], A2=["places/master/code-review.md"]), f)
        records = [dict(good_record(), **base), quiet_record()]
        self.assertEqual(checks.check_records(records, good_findings(), checks.Snapshot(self.tmp.name))["problems"], [])

    def test_no_place_is_handed_to_a_thread_from_a_snapshot_that_lacks_a_shared_rule_file(self):
        base = dict(kind="advice", gap="rule_not_followed", instead="nothing", changes=[by_thread()])
        os.remove(os.path.join(self.tmp.name, "places", "master", "project-setup.md"))
        with open(os.path.join(self.tmp.name, "places", "facts", "whole-files.json"), "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in WHOLE.items() if k != "A3"}, f)
        records = [dict(good_record(), **base), quiet_record()]
        r = checks.check_records(records, good_findings(), checks.Snapshot(self.tmp.name))
        self.assertEqual(self.codes(r), ["place_unknown"])
        self.assertEqual(r["refused"], ["F01"])

    def test_a_place_is_handed_to_a_thread_only_when_the_snapshot_holds_the_inventory(self):
        os.remove(os.path.join(self.tmp.name, "places", "facts", "inventory.md"))
        base = dict(kind="advice", gap="rule_not_followed", instead="nothing", changes=[by_thread()])
        records = [dict(good_record(), **base), quiet_record()]
        r = checks.check_records(records, good_findings(), checks.Snapshot(self.tmp.name))
        self.assertEqual(self.codes(r), ["place_unknown"])
        self.assertEqual(r["refused"], ["F01"])

    def test_a_record_that_changes_nothing_hands_no_place_to_a_thread(self):
        for outcome, gap in (("already_followed", "already_do"), ("not_for_us", "not_ours"),
                             ("told_to_you", "nothing_and_should")):
            r = self.records(lambda x, o=outcome, g=gap: x.update(outcome=o, gap=g, changes=[by_thread()]))
            self.assertEqual(self.codes(r), ["outcome_rule"], outcome)
        r = self.records(lambda x: x.update(whose="product", outcome="told_to_you", changes=[by_thread()]))
        self.assertEqual(self.codes(r), ["outcome_rule"])

    def test_try_first_and_do_by_a_date_may_hand_a_place_to_a_thread(self):
        trial = dict(outcome="try_first", gap="nothing_and_should", kind="advice", changes=[by_thread()])
        self.assertEqual(self.records(lambda x: x.update(trial))["problems"], [])
        dated = dict(outcome="do_by_a_date", gap="nothing_and_should", by_date="2027-03-01", changes=[by_thread()])
        self.assertEqual(self.records(lambda x: x.update(dated))["problems"], [])

    def test_fix_now_is_refused_for_advice(self):
        r = self.records(lambda x: x.update(kind="advice"))
        self.assertEqual(self.codes(r), ["outcome_rule"])

    def test_fix_now_is_allowed_for_advice_when_a_file_does_not_follow_a_rule_the_owner_has(self):
        def change(x):
            x.update(kind="advice", gap="rule_not_followed")
            x["changes"][0].update(file="places/projects/app/CLAUDE.md", line=1, old=APP, new=APP + " Shorter.",
                                   route="thread")
        self.assertEqual(self.records(change)["problems"], [])

    def test_fix_now_needs_a_wrong_line_or_a_rule_not_followed(self):
        r = self.records(lambda x: x.update(gap="nothing_and_should"))
        self.assertEqual(self.codes(r), ["outcome_rule"])

    def test_only_fix_now_carries_a_change_to_a_shared_rule_file(self):
        r = self.records(lambda x: x.update(outcome="try_first", gap="nothing_and_should"))
        self.assertEqual(self.codes(r), ["outcome_rule"])

    def test_try_first_may_carry_the_change_of_the_one_place_it_is_tried_in(self):
        def change(x):
            x.update(outcome="try_first", gap="nothing_and_should", kind="advice")
            x["changes"][0].update(file="places/projects/app/CLAUDE.md", line=1, old=APP, new=APP + " Tried.",
                                   route="thread")
        self.assertEqual(self.records(change)["problems"], [])

    def test_do_by_a_date_needs_a_real_day(self):
        base = dict(outcome="do_by_a_date", gap="nothing_and_should", changes=[], instead="An item on the open list.")
        r = self.records(lambda x: x.update(base, by_date="2027-03-01"))
        self.assertEqual(r["problems"], [])
        for bad in ("March 1, 2027", "2027-02-30", unused("do_by_a_date")):
            r = self.records(lambda x, b=bad: x.update(base, by_date=b))
            self.assertEqual(self.codes(r), ["date_not_a_day"], bad)

    def test_look_again_later_needs_a_day_and_what_would_settle_it(self):
        base = dict(outcome="look_again_later", gap="nothing_and_should", changes=[], instead="Look again.")
        r = self.records(lambda x: x.update(base, look_again_on="2027-01-15", settles="The feature leaves preview."))
        self.assertEqual(r["problems"], [])
        r = self.records(lambda x: x.update(base, look_again_on="soon", settles="The feature leaves preview."))
        self.assertEqual(self.codes(r), ["date_not_a_day"])
        r = self.records(lambda x: x.update(base, look_again_on="2027-01-15"))
        self.assertEqual(self.codes(r), ["outcome_rule"])

    def test_the_three_lines_of_one_outcome_may_be_left_out_of_a_record_with_another_outcome(self):
        def leave_out(x):
            for name in ("by_date", "look_again_on", "settles"):
                x.pop(name)
        r = self.records(leave_out)
        self.assertEqual(r["problems"], [])
        self.assertEqual(r["accepted"], ["F01", "F02"])
        r = self.records(lambda x: x.update(by_date="", look_again_on="", settles=""))
        self.assertEqual(r["problems"], [])

    def test_do_by_a_date_without_its_date_is_refused(self):
        base = dict(outcome="do_by_a_date", gap="nothing_and_should", changes=[], instead="An item on the open list.")

        def leave_out(x):
            x.update(base)
            x.pop("by_date")
        r = self.records(leave_out)
        self.assertEqual(self.codes(r), ["missing_line"])
        self.assertEqual(r["refused"], ["F01"])

    def test_look_again_later_without_its_day_or_what_would_settle_it_is_refused(self):
        base = dict(outcome="look_again_later", gap="nothing_and_should", changes=[], instead="Look again.",
                    look_again_on="2027-01-15", settles="The feature leaves preview.")
        for name in ("look_again_on", "settles"):
            def leave_out(x, n=name):
                x.update(base)
                x.pop(n)
            r = self.records(leave_out)
            self.assertEqual(self.codes(r), ["missing_line"], name)
            r = self.records(lambda x, n=name: x.update(base, **{n: ""}))
            self.assertEqual(self.codes(r), ["empty_line"], name)

    def test_a_line_of_one_outcome_that_is_there_is_text(self):
        r = self.records(lambda x: x.update(by_date=20270216))
        self.assertEqual(self.codes(r), ["not_the_shape"])
        self.assertEqual(r["refused"], ["F01"])

    def test_a_record_that_changes_nothing_carries_no_change(self):
        for outcome, gap in (("already_followed", "already_do"), ("not_for_us", "not_ours"),
                             ("told_to_you", "nothing_and_should")):
            r = self.records(lambda x, o=outcome, g=gap: x.update(outcome=o, gap=g))
            self.assertEqual(self.codes(r), ["outcome_rule"], outcome)

    def test_already_followed_needs_a_line_of_the_files_as_proof(self):
        r = self.records(lambda x: x.update(outcome="already_followed", gap="already_do", changes=[], today=[]))
        self.assertEqual(self.codes(r), ["outcome_rule"])
        r = self.records(lambda x: x.update(outcome="already_followed", gap="already_do", changes=[]))
        self.assertEqual(r["problems"], [])

    def test_the_gap_and_the_outcome_agree(self):
        r = self.records(lambda x: x.update(outcome="already_followed", gap="line_wrong", changes=[]))
        self.assertEqual(self.codes(r), ["outcome_rule"])
        r = self.records(lambda x: x.update(outcome="not_for_us", gap="already_do", changes=[]))
        self.assertEqual(self.codes(r), ["outcome_rule"])

    def test_what_belongs_to_a_product_is_told_to_the_owner_and_changes_nothing(self):
        r = self.records(lambda x: x.update(whose="product"))
        self.assertEqual(self.codes(r), ["outcome_rule"])
        r = self.records(lambda x: x.update(whose="product", outcome="told_to_you", changes=[]))
        self.assertEqual(r["problems"], [])

    def test_every_finding_has_one_record_and_no_record_is_for_a_finding_that_does_not_exist(self):
        self.assertEqual(self.codes(self.records(both=False)), ["finding_without_record"])
        self.assertEqual(self.codes(self.records(lambda x: x.update(finding="F09"))),
                         ["finding_unknown", "finding_without_record"])
        r = checks.check_records([good_record(), good_record(), quiet_record()], good_findings(), self.snap)
        self.assertEqual(self.codes(r), ["finding_twice"])

    def test_a_record_that_is_not_a_set_of_named_lines_is_refused(self):
        r = checks.check_records(["F01", quiet_record()], good_findings(), self.snap)
        self.assertIn("not_the_shape", self.codes(r))

    def test_the_files_of_one_day_are_joined_in_the_findings_order(self):
        docs = {"record-F02.json": quiet_record(), "record-F01.json": good_record()}
        recs, problems = checks.join_record_files(docs, good_findings())
        self.assertEqual([r["finding"] for r in recs], ["F01", "F02"])
        self.assertEqual(problems, [])

    def test_a_record_in_a_file_named_for_another_finding_is_reported(self):
        docs = {"record-F01.json": quiet_record(), "record-F03.json": good_record(), "notes.json": ["a list"]}
        recs, problems = checks.join_record_files(docs, good_findings())
        self.assertEqual([r["finding"] for r in recs], ["F01", "F02"])
        self.assertEqual(sorted(p["code"] for p in problems),
                         ["not_the_shape", "record_in_wrong_file", "record_in_wrong_file"])


class Verdicts(Base):
    def test_a_verdict_for_every_record_is_accepted(self):
        r = self.verdicts()
        self.assertEqual(r["problems"], [])
        self.assertEqual(r["accepted"], ["F01", "F02"])

    def test_a_verdict_against_a_place_handed_to_a_thread_quotes_the_places_line_in_the_inventory(self):
        # What a thread is told to do stands in the record, which no evidence can quote. The place's own
        # line in the inventory can be opened, so a verdict that calls such a hand-over wrong is not refused.
        def change(doc):
            doc["verdicts"][0].update(verdict="wrong", what_is_wrong="Its `do` names no work a thread can do.",
                                      evidence=[{"file": "places/facts/inventory.md", "line": 11,
                                                 "words": "### B2. The app"}], should_be="told_to_you")
        self.assertEqual(self.verdicts(change)["problems"], [])
        self.assertEqual(self.verdicts(lambda d: (change(d), d["verdicts"][0]["evidence"][0].update(
            words="B2. The app")))["problems"], [])
        r = self.verdicts(lambda d: (change(d), d["verdicts"][0]["evidence"][0].update(words="### B2.")))
        self.assertEqual(self.codes(r), ["quote_too_short"])
        with open(os.path.join(HERE, "agents", "second-reader.md"), encoding="utf-8") as f:
            self.assertIn("quote the place's whole heading line in `places/facts/inventory.md` as the evidence",
                          f.read())

    def test_a_heading_may_be_quoted_whole_without_its_mark(self):
        r = self.records(lambda x: x["today"].append({"file": WR, "line": 1, "words": "Working rules"}))
        self.assertEqual(r["problems"], [])

    def test_a_verdict_is_stands_or_wrong(self):
        r = self.verdicts(lambda d: d["verdicts"][0].update(verdict="mostly right"))
        self.assertEqual(self.codes(r), ["bad_value"])

    def test_wrong_needs_evidence_that_can_be_opened(self):
        r = self.verdicts(lambda d: d["verdicts"][1].update(evidence=[]))
        self.assertEqual(self.codes(r), ["wrong_without_evidence"])
        r = self.verdicts(lambda d: d["verdicts"][1]["evidence"][0].update(words="Sheets cost more on every plan."))
        self.assertEqual(self.codes(r), ["quote_not_on_page"])

    def test_a_record_stands_only_on_a_line_that_can_be_opened(self):
        r = self.verdicts(lambda d: d["verdicts"][0].update(evidence=[]))
        self.assertEqual((self.codes(r), r["accepted"]), (["stands_without_evidence"], ["F02"]))

    def test_a_record_that_changes_a_file_stands_on_a_line_of_our_files(self):
        page = {"file": "day/items/01-tool.md", "words": "From March 1, 2027, `tool check` needs version 3.2"}
        r = self.verdicts(lambda d: d["verdicts"][0].update(evidence=[page]))
        self.assertEqual(self.codes(r), ["change_without_our_line"])

    def test_two_verdicts_with_the_same_words_checked_nothing(self):
        def change(doc):
            doc["verdicts"][0]["checked"] = "F01: read the page and searched the places."
            doc["verdicts"][1]["checked"] = "F02: Read the page and searched the places."
        r = self.verdicts(change)
        self.assertEqual((self.codes(r), r["accepted"]), (["checked_copied"], []))

    def test_verdicts_of_different_sessions_may_share_their_words(self):
        doc = good_verdicts()
        for v in doc["verdicts"]:
            v["checked"] = "Read the page and searched the places."
        r = checks.check_verdicts(doc, [good_record(), quiet_record()], self.snap, one_session=False)
        self.assertEqual(r["accepted"], ["F01", "F02"])

    def test_a_verdict_on_a_page_that_was_never_opened_is_refused(self):
        r = checks.check_verdicts(good_verdicts(), [good_record(), quiet_record()], self.snap, unopened={"F02"})
        self.assertEqual((self.codes(r), r["accepted"]), (["page_not_opened"], ["F01"]))

    def test_evidence_from_a_rule_file_is_checked_at_its_line(self):
        ev = {"file": WR, "line": 4, "words": "The second reviewer runs `tool check --strict` on the branch it reads."}
        r = self.verdicts(lambda d: d["verdicts"][1].update(evidence=[ev]))
        self.assertEqual(r["problems"], [])
        r = self.verdicts(lambda d: d["verdicts"][1].update(evidence=[dict(ev, line=3)]))
        self.assertEqual(self.codes(r), ["words_not_on_line"])

    def test_a_quote_from_a_page_as_evidence_needs_no_line_number(self):
        r = self.verdicts(lambda d: d["verdicts"][1]["evidence"][0].pop("line"))
        self.assertEqual(r["problems"], [])
        ev = {"file": WR, "words": "The second reviewer runs `tool check --strict` on the branch it reads."}
        r = self.verdicts(lambda d: d["verdicts"][1].update(evidence=[ev]))
        self.assertEqual(self.codes(r), ["missing_line"])

    def test_a_quote_from_a_page_as_evidence_is_a_whole_line_or_at_least_30_characters(self):
        r = self.verdicts(lambda d: d["verdicts"][1]["evidence"][0].update(words="every plan"))
        self.assertEqual(self.codes(r), ["quote_too_short"])
        long = "From March 1, 2027, `tool check` needs version 3.2"
        r = self.verdicts(lambda d: d["verdicts"][1].update(evidence=[{"file": "day/items/01-tool.md", "words": long}]))
        self.assertEqual(r["problems"], [])

    def test_a_rules_bold_title_of_33_characters_is_quote_enough(self):
        # A trial of 22 December 2026 refused right verdicts over titles such as "**Effort never goes above high.**".
        for words, codes in (("From March 1, 2027, `tool check` ", []), ("From March 1, 2027, `tool", ["quote_too_short"])):
            r = self.verdicts(lambda d: d["verdicts"][1].update(
                evidence=[{"file": "day/items/01-tool.md", "words": words.strip()}]))
            self.assertEqual(self.codes(r), codes, words)

    def test_a_whole_entry_of_a_list_on_a_page_may_be_quoted_without_its_mark(self):
        def quote(words):
            def change(doc):
                doc["verdicts"][1]["evidence"] = [{"file": "day/items/02-sheets.md", "words": words}]
            return self.verdicts(change)
        for whole in ("- Account type: Team", "Account type: Team"):
            self.assertEqual(quote(whole)["problems"], [], whole)
        self.assertEqual(self.codes(quote("type: Team")), ["quote_too_short"])

    def test_records_that_are_not_the_agreed_shape_stop_no_verdict_check(self):
        odd = dict(good_record(), finding=["F01"])
        r = checks.check_verdicts(good_verdicts(), [odd, "not a record", quiet_record()], self.snap)
        self.assertEqual(self.codes(r), ["finding_unknown"])
        self.assertEqual(r["accepted"], ["F02"])

    def test_should_be_is_one_of_the_seven_outcomes(self):
        r = self.verdicts(lambda d: d["verdicts"][1].update(should_be="something else"))
        self.assertEqual(self.codes(r), ["bad_value"])

    def test_a_record_that_stands_keeps_its_own_outcome(self):
        r = self.verdicts(lambda d: d["verdicts"][0].update(should_be="not_for_us"))
        self.assertEqual(self.codes(r), ["stands_with_another_outcome"])

    def test_every_record_has_one_verdict(self):
        r = self.verdicts(lambda d: d["verdicts"].pop())
        self.assertEqual(self.codes(r), ["record_without_verdict"])
        r = self.verdicts(lambda d: d["verdicts"].append(copy.deepcopy(d["verdicts"][0])))
        self.assertEqual(self.codes(r), ["finding_twice"])
        r = self.verdicts(lambda d: d["verdicts"][0].update(finding="F09"))
        self.assertEqual(self.codes(r), ["finding_unknown", "record_without_verdict"])

    def test_a_verdict_with_an_empty_line_is_refused(self):
        r = self.verdicts(lambda d: d["verdicts"][0].update(checked=""))
        self.assertEqual(self.codes(r), ["empty_line"])


if __name__ == "__main__":
    unittest.main()
