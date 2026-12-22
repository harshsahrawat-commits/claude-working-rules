"""Tests of the program that carries the watch's accepted changes into the shared rule files (carry.py).

Each test is named by the rule it holds. The pages, rule files and versions are the made-up ones of
test_checks.py; the "master" is a folder in a temporary place. Nothing here reaches GitHub or Anthropic.
Run: python3 -m unittest ai-watch/test_carry.py
"""
import contextlib
import importlib.util
import io
import json
import os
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


t = load("test_checks_for_carry", os.path.join(HERE, "test_checks.py"))
checks = t.checks
carry = load("carry", os.path.join(HERE, "carry.py"))
public_check = load("public_check", os.path.join(os.path.dirname(HERE), "scripts", "public_check.py"))

RULES = t.FILES[t.WR]                       # "# Working rules", an empty line, RULE, NESTED, "Short line."
WITH_VERSION = t.RULE + " It needs version 3.2 or later."


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        snap_root = os.path.join(self.tmp.name, "snapshot")
        for path, text in t.FILES.items():
            full = os.path.join(snap_root, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
        self.snap = checks.Snapshot(snap_root)
        self.master = os.path.join(self.tmp.name, "master")
        os.makedirs(self.master)
        self.put("working-rules.md", RULES)
        self.put("CLAUDE.md", t.FILES["places/master/CLAUDE.md"])

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, text):
        with open(os.path.join(self.master, name), "w", encoding="utf-8") as f:
            f.write(text)

    def run_it(self, record=None, verdicts=None, **how):
        """One day: the fix_now record F01 (changed by `record`) and the quiet record F02."""
        records = [t.good_record(), t.quiet_record()]
        if record:
            record(records[0])
        doc = t.good_verdicts()
        doc["verdicts"][1] = dict(doc["verdicts"][0], finding="F02", should_be="not_for_us",
                                  checked="Opened the sheets page.")   # both stand
        if verdicts:
            verdicts(doc)
        return carry.carry(self.master, t.good_findings(), records, doc, self.snap, checks, **how)

    def why(self, report, finding="F01"):
        return [h["why"] for h in report["held"] if h["finding"] == finding]


class Carried(Base):
    def test_a_fix_now_record_that_holds_and_that_the_second_reader_lets_stand_changes_the_rule_file(self):
        texts, report = self.run_it()
        self.assertEqual(texts, {"working-rules.md": RULES.replace(t.RULE, WITH_VERSION)})
        self.assertEqual([(c["finding"], c["file"], c["line"], c["action"]) for c in report["carried"]],
                         [("F01", "working-rules.md", 3, "replace")])
        self.assertEqual(report["held"], [])

    def test_a_record_with_another_outcome_changes_nothing(self):
        texts, report = self.run_it()
        self.assertNotIn("F02", [c["finding"] for c in report["carried"]])
        self.assertEqual(report["held"], [])            # not_for_us is nothing to carry and nothing held back

    def test_a_line_can_be_added_after_another_and_a_line_can_be_taken_out(self):
        def two(r):
            r["changes"] = [
                {"file": t.WR, "line": 5, "action": "remove", "old": "Short line.", "route": "master"},
                {"file": t.WR, "line": 3, "action": "add_after", "old": t.RULE,
                 "new": "- **A new rule.** It follows the first.", "route": "master"},
                {"file": t.WR, "line": 3, "old": t.RULE, "new": WITH_VERSION, "route": "master"}]
        texts, report = self.run_it(two)
        self.assertEqual(texts["working-rules.md"].split("\n"),
                         ["# Working rules", "", WITH_VERSION, "- **A new rule.** It follows the first.", t.NESTED, ""])
        self.assertEqual(len(report["carried"]), 3)

    def test_a_change_for_a_thread_is_never_written_and_is_listed_for_the_thread(self):
        def with_thread(r):
            r["changes"].append({"file": "places/projects/app/CLAUDE.md", "line": 1, "old": t.APP,
                                 "new": t.APP + " It needs version 3.2 or later.", "route": "thread"})
        texts, report = self.run_it(with_thread)
        self.assertEqual(list(texts), ["working-rules.md"])
        self.assertEqual([(c["finding"], c["file"], c["line"]) for c in report["for_threads"]],
                         [("F01", "places/projects/app/CLAUDE.md", 1)])
        self.assertFalse(os.path.exists(os.path.join(self.master, "projects")))

    def test_a_place_handed_to_a_thread_is_listed_for_the_thread_with_what_to_change_there(self):
        texts, report = self.run_it(lambda r: r["changes"].append(t.by_thread()))
        self.assertEqual(list(texts), ["working-rules.md"])
        self.assertEqual(report["for_threads"],
                         [{"finding": "F01", "action": "by_thread", "place": "B2", "do": t.by_thread()["do"]}])

    def test_a_fix_that_only_hands_a_place_to_a_thread_writes_nothing_and_is_listed(self):
        only = dict(kind="advice", gap="rule_not_followed", changes=[t.by_thread()])
        texts, report = self.run_it(lambda r: r.update(only))
        self.assertEqual((texts, report["carried"], report["held"]), ({}, [], []))
        self.assertEqual([(c["finding"], c["place"]) for c in report["for_threads"]], [("F01", "B2")])

    def test_a_trial_filed_under_another_findings_name_goes_to_no_thread(self):
        trial = dict(kind="advice", gap="rule_not_followed", outcome="try_first", changes=[t.by_thread()])

        def verdict(doc):
            doc["verdicts"][0]["should_be"] = "try_first"
        texts, report = self.run_it(lambda r: r.update(trial), verdict)
        self.assertEqual([(c["finding"], c["place"]) for c in report["for_threads"]], [("F01", "B2")])
        texts, report = self.run_it(lambda r: r.update(trial), verdict, misfiled={"F01"})
        self.assertEqual(report["for_threads"], [])
        self.assertEqual(self.why(report), ["the record is not in the file that carries its finding's name"])

    def test_a_place_is_handed_to_no_thread_when_the_second_reader_calls_the_record_wrong(self):
        def wrong(doc):
            doc["verdicts"][0].update(verdict="wrong", should_be="told_to_you", what_is_wrong="Its `do` names no work.",
                                      evidence=[{"file": "places/facts/inventory.md", "line": 11,
                                                 "words": "### B2. The app"}])
        only = dict(kind="advice", gap="rule_not_followed", changes=[t.by_thread()])
        texts, report = self.run_it(lambda r: r.update(only), verdicts=wrong)
        self.assertEqual((texts, report["carried"], report["for_threads"]), ({}, [], []))
        self.assertEqual(self.why(report), ["the second reader called the record wrong"])


class Held(Base):
    def nothing(self, texts, report, reason):
        self.assertEqual((texts, report["carried"]), ({}, []))
        self.assertEqual(self.why(report), [reason])

    def test_a_record_the_second_reader_calls_wrong_is_not_carried(self):
        def wrong(doc):
            doc["verdicts"][0].update(verdict="wrong", should_be="told_to_you", what_is_wrong="The rule is the owner's.",
                                      evidence=[{"file": t.WR, "line": 3, "words": t.RULE}])
        self.nothing(*self.run_it(verdicts=wrong), "the second reader called the record wrong")

    def test_a_record_with_no_verdict_is_not_carried(self):
        self.nothing(*self.run_it(verdicts=lambda doc: doc["verdicts"].pop(0)), "the record has no verdict")

    def test_a_record_whose_verdict_was_refused_is_not_carried(self):
        self.nothing(*self.run_it(verdicts=lambda doc: doc["verdicts"][0].update(should_be="not_for_us")),
                     "the record's verdict was refused by the checks")

    def test_a_record_the_checks_refuse_is_not_carried(self):
        self.nothing(*self.run_it(lambda r: r["page_words"].append("The tool needs version 4 or later.")),
                     "the record was refused by the checks")

    def test_a_record_whose_finding_was_refused_is_not_carried(self):
        findings = t.good_findings()
        findings["findings"][0]["page_words"] = ["Words the page never said at all, made up here."]
        doc = t.good_verdicts()
        doc["verdicts"][1] = dict(doc["verdicts"][0], finding="F02", should_be="not_for_us")
        texts, report = carry.carry(self.master, findings, [t.good_record(), t.quiet_record()], doc, self.snap, checks)
        self.nothing(texts, report, "the finding was refused by the checks")

    def test_the_old_line_has_to_be_the_master_s_line_today(self):
        self.put("working-rules.md", RULES.replace("every branch", "each branch"))
        self.nothing(*self.run_it(), "working-rules.md line 3 is no longer the line the record read")

    def test_a_file_the_master_does_not_hold_is_not_made(self):
        os.remove(os.path.join(self.master, "working-rules.md"))
        self.nothing(*self.run_it(), "working-rules.md line 3 is no longer the line the record read")

    def test_a_rule_that_carries_the_owner_s_date_keeps_it(self):
        self.nothing(*self.run_it(lambda r: r["changes"][0].update(
            new="- **Run the tool before a release.** Use `tool check --all` on every branch.")),
            "working-rules.md line 3 carries the owner's date, and the change drops it")
        self.nothing(*self.run_it(lambda r: r["changes"][0].update(action="remove") or r["changes"][0].pop("new")),
                     "working-rules.md line 3 carries the owner's date, and the change drops it")

    def test_a_date_written_without_the_owners_marker_is_kept_too(self):
        line = ("The owner asks for a second reviewer on Opus 5.5 at high effort (27 November 2026, in place of "
                "Fable 5.2 at high of 20 November 2026).")
        change = {"line": 1, "old": line, "new": line.replace(" (27 November 2026, in place of Fable 5.2 at high of "
                                                              "20 November 2026)", "").replace("5.5", "5.6")}
        self.assertEqual(carry._guard(change, "code-review.md", [line], None),
                         "code-review.md line 1 carries the owner's date, and the change drops it")
        change["new"] = line.replace("Opus 5.5", "Opus 5.6")
        self.assertIsNone(carry._guard(change, "code-review.md", [line], None))

    def test_a_new_line_shaped_like_a_secret_or_naming_a_person_is_held(self):
        prints = public_check.load_fingerprints([])
        reason = lambda line: public_check.secret_in(line) or public_check.line_reason(line, prints)
        token = "sk-" + "ant-" + "a1B2c3D4" * 6             # built here, so this file holds nothing secret-shaped
        self.assertTrue(public_check.secret_in("the key is " + token))
        texts, report = self.run_it(lambda r: r["changes"][0].update(new=t.RULE + " The key is " + token + "."),
                                    line_reason=reason)
        self.nothing(texts, report, "working-rules.md line 3: the new line does not pass the master's public check")
        texts, report = self.run_it(line_reason=reason)     # the plain change passes the same check
        self.assertEqual(len(report["carried"]), 1)

    def test_a_record_is_carried_whole_or_not_at_all(self):
        self.put("working-rules.md", RULES.replace("Short line.", "A short line."))   # line 3 is as the record read it

        def two(r):
            r["changes"].append({"file": t.WR, "line": 5, "action": "remove", "old": "Short line.", "route": "master"})
        self.nothing(*self.run_it(two), "working-rules.md line 5 is no longer the line the record read")

    def test_two_records_that_change_the_same_line_are_both_held(self):
        findings = t.good_findings()
        findings["findings"].append(dict(findings["findings"][0], id="F03", item="02", url="https://example.com/sheets",
                                         page_date="Dec 2, 2026", page_words=["Sheets are now available on every plan."]))
        second = dict(t.good_record(), finding="F03", url="https://example.com/sheets", page_date="Dec 2, 2026",
                      page_words=["Sheets are now available on every plan."])
        doc = {"verdicts": [dict(t.good_verdicts()["verdicts"][0], finding=f, checked=f"Opened line {f[1:]}.")
                            for f in ("F01", "F03")]}
        texts, report = carry.carry(self.master, findings, [t.good_record(), second], doc, self.snap, checks)
        self.assertEqual((texts, report["carried"]), ({}, []))
        for finding in ("F01", "F03"):
            self.assertEqual(self.why(report, finding), ["working-rules.md line 3 is changed by two records"])

    def test_more_changes_than_a_day_s_limit_are_all_held(self):
        texts, report = self.run_it(max_changes=0)
        self.nothing(texts, report, "the day's changes are more than the limit of 0, so none is made")

    def test_a_rule_file_does_not_grow_past_its_limit_of_lines(self):
        def add(r):
            r["changes"][0].update(action="add_after", new="- **A new rule.** It follows the first.")
        texts, report = self.run_it(add, max_lines={"working-rules.md": 5})
        self.nothing(texts, report, "working-rules.md would grow to 6 lines, past its limit of 5")
        texts, report = self.run_it(add, max_lines={"working-rules.md": 6})
        self.assertEqual(len(report["carried"]), 1)


class Paths(Base):
    def test_only_the_shared_rule_files_are_ever_written(self):
        def other(r):
            r["changes"][0].update(file="places/master/CLAUDE.md", line=1, old="# The master's own file",
                                   new="# Another heading")
        texts, report = self.run_it(other)
        self.assertEqual((texts, report["carried"]), ({}, []))
        self.assertEqual(self.why(report), ["the record was refused by the checks"])
        self.assertEqual(carry.master_name("places/master/working-rules.md"), "working-rules.md")
        for path in ("places/master/CLAUDE.md", "places/master/../working-rules.md", "places/master/scripts/sync.sh",
                     "places/projects/app/CLAUDE.md", "working-rules.md", "places/master/working-rules.md/", 7, None):
            self.assertIsNone(carry.master_name(path), path)

    def test_the_files_are_written_only_when_asked_and_only_inside_the_master(self):
        texts, report = self.run_it()
        with open(os.path.join(self.master, "working-rules.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), RULES)           # carry() itself writes nothing
        carry.write(self.master, texts)
        with open(os.path.join(self.master, "working-rules.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), RULES.replace(t.RULE, WITH_VERSION))
        with self.assertRaises(SystemExit):
            carry.write(self.master, {"../outside.md": "x"})
        with self.assertRaises(SystemExit):
            carry.write(self.master, {"CLAUDE.md": "x"})

    def test_the_message_for_the_master_s_history_names_each_finding_and_its_page(self):
        texts, report = self.run_it()
        message = carry.message(report)
        self.assertTrue(message.startswith("AI watch: 1 rule line changed from 1 finding\n"))
        self.assertIn("working-rules.md line 3 (F01): https://example.com/tool", message)
        self.assertEqual(carry.public_line(report), "carried: 1 changes from 1 records; held: 0 records; for threads: 0 changes")


class CommandLine(Base):
    def day(self, files):
        folder = os.path.join(self.tmp.name, "handed-over")
        for name, data in files.items():
            os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
            with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                json.dump(data, f)
        verdicts = t.good_verdicts()
        verdicts["verdicts"][1] = dict(verdicts["verdicts"][0], finding="F02", should_be="not_for_us",
                                       checked="Opened the sheets page.")
        with open(os.path.join(folder, "verdicts.json"), "w", encoding="utf-8") as f:
            json.dump(verdicts, f)
        with open(os.path.join(folder, "findings.json"), "w", encoding="utf-8") as f:
            json.dump(t.good_findings(), f)
        return ["--master", self.master, "--snapshot", self.snap.root, "--findings", os.path.join(folder, "findings.json"),
                "--records", os.path.join(folder, "records"), "--verdicts", os.path.join(folder, "verdicts.json"),
                "--report", os.path.join(folder, "carried.json"), "--message", os.path.join(folder, "message.txt")]

    def call(self, args):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertEqual(carry.main(args), 0)
        with open(args[args.index("--report") + 1], encoding="utf-8") as f:
            return said.getvalue().strip(), json.load(f)

    def rules(self):
        with open(os.path.join(self.master, "working-rules.md"), encoding="utf-8") as f:
            return f.read()

    def test_the_command_changes_the_rule_file_only_when_told_to_write(self):
        args = self.day({"records/record-F01.json": t.good_record(), "records/record-F02.json": t.quiet_record(),
                         "records/notes.txt": "not a record"})
        said, report = self.call(args)
        self.assertEqual(said, "carried: 1 changes from 1 records; held: 0 records; for threads: 0 changes")
        self.assertEqual(self.rules(), RULES)
        said, report = self.call(args + ["--write"])
        self.assertEqual(self.rules(), RULES.replace(t.RULE, WITH_VERSION))
        self.assertEqual([c["finding"] for c in report["carried"]], ["F01"])
        with open(args[args.index("--message") + 1], encoding="utf-8") as f:
            self.assertIn("working-rules.md line 3 (F01): https://example.com/tool", f.read())

    def test_a_record_kept_in_a_file_with_another_finding_s_name_is_held(self):
        args = self.day({"records/record-F02.json": t.good_record(), "records/record-F01.json": t.quiet_record()})
        said, report = self.call(args + ["--write"])
        self.assertEqual(said, "carried: 0 changes from 0 records; held: 1 records; for threads: 0 changes")
        self.assertEqual(self.rules(), RULES)
        self.assertEqual(self.why(report), ["the record is not in the file that carries its finding's name"])


if __name__ == "__main__":
    unittest.main()
