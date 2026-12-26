"""Tests of the check that no two places contradict each other (agree.py), on made-up rule files.
Run: python3 -m unittest ai-watch/test_agree.py
"""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("agree", os.path.join(HERE, "agree.py"))
agree = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agree)

MODELS = "- **Choose the model for the job, latest generation only (Opus 5.6, Sonnet 5.6, Haiku 5.5)**, and so on."
WR, MAC, SITE = "master/working-rules.md", "mac/CLAUDE.md", "projects/site/CLAUDE.md"
FACTS = {"dropped": [{"what": "the old memory rule", "since": "2026-12-22", "pattern": "15 to 20 percent"}], "allowed": []}


def found(texts, facts=FACTS):
    return [(c["file"], c["line"], c["what"]) for c in agree.contradictions(dict({WR: MODELS}, **texts), facts)]


class Contradictions(unittest.TestCase):
    def test_places_that_agree_give_nothing(self):
        self.assertEqual(found({SITE: "Build on Opus 5.6.\nRead logs on Haiku 5.5, `claude-opus-5-6`."}), [])

    def test_an_older_model_in_a_projects_file_is_found_with_its_line(self):
        self.assertEqual(found({SITE: "# Site\n\nReview runs on Sonnet 5.5."}),
                         [(SITE, 3, "names Sonnet 5.5, the shared rules name Sonnet 5.6")])

    def test_an_older_model_id_in_a_command_is_found(self):
        self.assertEqual(found({SITE: "run it with --model claude-opus-5-5 --effort high"}),
                         [(SITE, 1, "names Opus 5.5, the shared rules name Opus 5.6")])

    def test_a_line_that_tells_the_history_is_no_contradiction(self):
        self.assertEqual(found({SITE: "Opus 5.6 at high (22 December 2026, in place of Opus 5.5 at high of 27 November 2026)."}), [])

    def test_the_old_model_before_the_history_words_is_still_found(self):
        self.assertEqual(len(found({SITE: "Use Opus 5.5 at high, in place of Opus 5 at high."})), 1)

    def test_an_old_model_later_in_a_line_that_also_tells_the_history_is_still_found(self):
        for line in ("Opus 5.6 (22 December 2026, in place of Opus 5.4): a model weaker than Opus 5.5 never takes its place.",
                     "Every job moved from Opus 5.4 to Opus 5.5."):
            self.assertEqual(len(found({SITE: line})), 1, line)

    def test_a_model_family_the_shared_rules_do_not_name_is_left_alone(self):
        self.assertEqual(found({SITE: "Try Mythos 5 once."}), [])

    def test_a_rule_the_owner_took_back_is_found_wherever_it_still_stands(self):
        self.assertEqual(found({MAC: "- Keep 15 to 20 percent of memory free."}),
                         [(MAC, 1, "still holds a rule dropped on 2026-12-22: the old memory rule")])

    def test_an_allowed_line_is_left_alone_and_the_next_line_is_not(self):
        facts = dict(FACTS, allowed=[{"file": SITE, "contains": "inside the product", "why": "product"}])
        self.assertEqual(found({SITE: "Opus 5.5 inside the product.\nReview on Opus 5.5."}, facts),
                         [(SITE, 2, "names Opus 5.5, the shared rules name Opus 5.6")])

    def test_allowing_a_few_words_leaves_the_rest_of_their_line_checked(self):
        facts = dict(FACTS, allowed=[{"file": SITE, "only_words": "on Opus 5.5 or later it hides", "why": "a fact"}])
        self.assertEqual(found({SITE: "Check it, for on Opus 5.5 or later it hides nits."}, facts), [])
        self.assertEqual(found({SITE: "On a phone, on Opus 5.5 or later it hides nits. Check it on Sonnet 5.5."}, facts),
                         [(SITE, 1, "names Sonnet 5.5, the shared rules name Sonnet 5.6")])

    def test_shared_rules_that_no_longer_name_the_models_stop_the_check(self):
        with self.assertRaises(agree.Broken):
            agree.contradictions({WR: "nothing"}, FACTS)
        with self.assertRaises(agree.Broken):
            agree.contradictions({MAC: "x"}, FACTS)


class Program(unittest.TestCase):
    def test_the_report_holds_the_lines_and_the_public_log_only_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in {WR: MODELS, SITE: "Review on Opus 5.5.", "facts/inventory.md": "Opus 5.5 of old"}.items():
                os.makedirs(os.path.dirname(os.path.join(tmp, "places", name)), exist_ok=True)
                with open(os.path.join(tmp, "places", name), "w") as f:
                    f.write(text)
            out, report = io.StringIO(), os.path.join(tmp, "r.json")
            with contextlib.redirect_stdout(out):
                self.assertEqual(agree.main(["--places", os.path.join(tmp, "places"), "--report", report]), 0)
            with open(report) as f:
                got = json.load(f)["contradictions"]
            self.assertEqual([(c["file"], c["words"]) for c in got], [(SITE, "Review on Opus 5.5.")])
            self.assertEqual(out.getvalue(), "contradictions between places: 1 in 1 files\nnew since the last list: 1\n")

    def test_only_a_contradiction_the_last_list_did_not_hold_counts_as_new(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = os.path.join(tmp, "r.json")

            def run(site):
                for name, text in {WR: MODELS, SITE: site}.items():
                    os.makedirs(os.path.dirname(os.path.join(tmp, "places", name)), exist_ok=True)
                    with open(os.path.join(tmp, "places", name), "w") as f:
                        f.write(text)
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    self.assertEqual(agree.main(["--places", os.path.join(tmp, "places"), "--report", report]), 0)
                return out.getvalue().split("\n")[1]

            self.assertEqual(run("Review on Opus 5.5.\nBuild on Sonnet 5.5."), "new since the last list: 2")
            self.assertEqual(run("A new line above.\nReview on Opus 5.5.\nBuild on Sonnet 5.5."), "new since the last list: 0")
            self.assertEqual(run("Review on Opus 5.5."), "new since the last list: 0")
            self.assertEqual(run("Review on Opus 5.5.\nHelp on Haiku 4.5."), "new since the last list: 1")

    def test_the_real_table_reads_and_every_allowed_line_says_why(self):
        facts = agree.facts()
        self.assertTrue(all(a["why"] and a["file"] and (a.get("contains") or a.get("only_words")) for a in facts["allowed"]))
        self.assertEqual(found({MAC: "effort: xhigh"}, facts), [(MAC, 1, "still holds a rule dropped on 2026-12-08: effort above high")])

    def test_a_line_that_forbids_a_dropped_rule_is_no_contradiction_and_capitals_do_not_hide_one(self):
        self.assertEqual(found({SITE: "Never pass --effort max."}, agree.facts()), [])
        for line in ("Effort: xhigh", "If high is not enough, pass --effort max.", "Keep 15 to 20 percent free and never go below 15 percent."):
            self.assertEqual(len(found({SITE: line}, agree.facts())), 1, line)

    def test_never_above_high_is_not_itself_a_contradiction(self):
        self.assertEqual(found({SITE: "Effort never goes above high; xhigh and max are not used."}, agree.facts()), [])
        self.assertEqual(found({SITE: "Buttons say one word, or two words at max."}, agree.facts()), [])


if __name__ == "__main__":
    unittest.main()
