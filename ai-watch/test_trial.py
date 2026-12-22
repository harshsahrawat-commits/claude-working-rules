"""Tests of trial.py with a made-up trial."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("trial", os.path.join(HERE, "trial.py"))
trial = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trial)
ROLE = {"model": "claude-sonnet-5-6", "effort": "medium", "cap_cents": 50, "minutes": 20, "batch": 2}
ARM = {"name": "after", "kind": "second", "roles": {"second": ROLE}}
PLAN = {"trial": "second-1", "ceiling_cents": 120, "arms": [ARM, dict(ARM, name="before")]}


class Plan(unittest.TestCase):
    def test_the_trial_in_the_repository_is_valid(self):
        with open(os.path.join(HERE, "run", "trial.json"), encoding="utf-8") as f:
            self.assertTrue(trial.read_plan(json.load(f)))

    def test_a_trial_above_ten_dollars_or_its_own_ceiling_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "owner's word"):
            trial.read_plan(dict(PLAN, ceiling_cents=1001))
        with self.assertRaisesRegex(SystemExit, "ceiling"):
            trial.read_plan(dict(PLAN, ceiling_cents=99))

    def test_effort_above_high_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "effort"):
            trial.read_plan(dict(PLAN, arms=[dict(ARM, roles={"second": dict(ROLE, effort="xhigh")})]))

    def test_the_months_limit_holds_for_a_trial_too(self):
        with tempfile.TemporaryDirectory() as data:
            out = os.path.join(data, "runs", "second-1", "2026-12-22T200000Z")
            with self.assertRaisesRegex(SystemExit, "month"):
                trial.reserve(PLAN, PLAN["arms"], data, out, 99)
            self.assertIn("caps of 100", trial.reserve(PLAN, PLAN["arms"], data, out, 100))
            later = os.path.join(data, "runs", "second-1", "2026-12-22T210000Z")
            with self.assertRaisesRegex(SystemExit, "trial's runs cost 100"):
                trial.reserve(PLAN, PLAN["arms"], data, later, 7500)

    def test_an_agents_instructions_are_its_file_without_the_settings(self):
        with open(os.path.join(HERE, "agents", "second-reader.md"), encoding="utf-8") as f:
            text = trial.instructions(f.read())
        self.assertTrue(text.startswith("You are the second reader"))


class Marks(unittest.TestCase):
    KEY = {"F01": {"expected": "wrong"}, "F02": {"expected": "wrong"}, "F03": {"expected": "stands"},
           "F04": {"expected": "stands"}, "F05": {"expected": "stands"}}

    def test_each_verdict_is_marked_against_the_key(self):
        verdicts = [{"finding": f, "verdict": v} for f, v in
                    (("F01", "wrong"), ("F02", "stands"), ("F03", "stands"), ("F04", "wrong"))]
        self.assertEqual(trial.mark(self.KEY, verdicts), {"caught": ["F01"], "let_through": ["F02"], "no_verdict": ["F05"],
                                                          "right_stands": ["F03"], "false_alarm": ["F04"]})

    def test_an_arm_runs_the_mornings_own_second_reading_and_is_marked(self):
        with tempfile.TemporaryDirectory() as tmp:
            put = lambda path, doc: trial.daily._dump(os.path.join(tmp, path), doc)   # noqa: E731
            put("records.json", {"records": [{"finding": "F01", "outcome": "not_for_us"},
                                             {"finding": "F03", "outcome": "not_for_us"}]})
            put("findings.json", {"findings": [{"id": "F01", "item": "001"}, {"id": "F03", "item": "001"}]})
            put("key.json", {k: self.KEY[k] for k in ("F01", "F03")})
            put("day/index.json", {"items": [{"item": "001", "file": "day/items/001.json"}]})
            put("day/items/001.json", "A line of the page that is long enough to be quoted as evidence.")
            put("places/README.md", "places")

            def run_role(entry, folder, home, again):
                self.assertIsNone(again)
                words = "A line of the page that is long enough to be quoted as evidence."
                trial.daily._dump(os.path.join(home, "outputs", "verdicts.json"), {"verdicts": [
                    {"finding": f, "verdict": v, "checked": f"Opened the page for {v}.", "what_is_wrong": "none",
                     "evidence": e, "should_be": "not_for_us"} for f, v, e in
                    (("F01", "wrong", [{"file": "day/items/001.json", "words": words}]), ("F03", "stands", []))]})
                return {"end": "end_turn", "cost_cents": 7}
            arm = dict(ARM, send_back=False)
            report = trial.run_second(arm, trial.entries_of(arm, tmp), tmp, os.path.join(tmp, "out"), tmp, run_role)
        self.assertEqual((report["marks"]["held"]["caught"], report["marks"]["held"]["no_verdict"]), (["F01"], ["F03"]))
        self.assertEqual(report["marks"]["written"]["right_stands"], ["F03"])
        self.assertEqual(trial.summary_of(arm, report)["cost_cents"], 7)


if __name__ == "__main__":
    unittest.main()
