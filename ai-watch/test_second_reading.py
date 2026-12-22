"""Tests of second_reading.py with made-up records and made-up sessions."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sr = load("second_reading", os.path.join(HERE, "second_reading.py"))
checks = load("checks_for_second", os.path.join(HERE, "checks.py"))
RULE = "The second reviewer runs the tool with the strict word on the branch it reads."
ENTRY = {"role": "second", "name": "second", "model": "m", "effort": "medium", "cap_cents": 100, "minutes": 20}


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


def verdict(n, **over):
    v = {"finding": f"F{n:02d}", "verdict": "stands", "checked": f"Opened page {n} and the rule.", "what_is_wrong": "none",
         "evidence": [{"file": "places/master/working-rules.md", "line": 1, "words": RULE}], "should_be": "not_for_us"}
    return dict(v, **over)


class Reading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.part, self.out = os.path.join(self.tmp.name, "part"), os.path.join(self.tmp.name, "out")
        put(os.path.join(self.part, "places", "master", "working-rules.md"), RULE + "\n")
        items = []
        for n in range(1, 6):
            put(os.path.join(self.part, "day", "items", f"{n:03d}.md"), f"Page {n}\n")
            items.append({"item": f"{n:03d}", "file": f"day/items/{n:03d}.md"})
        put(os.path.join(self.part, "day", "index.json"), {"day": "2026-12-22", "items": items})
        self.findings = [{"id": f"F{n:02d}", "item": f"{n:03d}"} for n in range(1, 6)]
        self.records = [{"finding": f"F{n:02d}", "outcome": "not_for_us"} for n in range(1, 6)]
        self.snap = checks.Snapshot(self.part)
        self.seen, self.told = [], []

    def tearDown(self):
        self.tmp.cleanup()

    def go(self, size=2, first=None, later=None, opens=None, end="end_turn", cost=10):
        """`first` and `later` change a verdict by its number; `opens` says which pages are opened."""
        def run_role(entry, folder, out_dir, again):
            with open(os.path.join(folder, "records", "records.json"), encoding="utf-8") as f:
                mine = [int(r["finding"][1:]) for r in json.load(f)["records"]]
            self.seen.append((entry["name"], entry["cap_cents"], mine, sorted(os.listdir(os.path.join(folder, "day", "items")))))
            put(os.path.join(out_dir, "events.jsonl"), "".join(json.dumps(
                {"type": "agent.tool_use", "name": "read", "input": {"file_path": f"/w/day/items/{n:03d}.md"}}) + "\n"
                for n in mine if opens is None or n in opens))
            put(os.path.join(out_dir, "outputs", "verdicts.json"),
                {"verdicts": [verdict(n, **(first or {}).get(n, {})) for n in mine]})
            words = again(os.path.join(out_dir, "outputs"))
            self.told.append(words)
            if words and later:
                put(os.path.join(out_dir, "outputs", "again-verdicts.json"),
                    {"verdicts": [verdict(n, **later[n]) for n in mine if n in later]})
            return {"end": end, "cost_cents": cost, "asked_again": bool(words)}
        return sr.read_again(self.part, self.out, self.records, self.findings, ENTRY, run_role, self.snap, checks, size, "/o")

    def test_each_session_gets_a_small_batch_and_only_its_own_pages(self):
        verdicts, facts, problems = self.go()
        self.assertEqual([(n, mine, pages) for n, _, mine, pages in self.seen],
                         [("second-01", [1, 2], ["001.md", "002.md"]), ("second-02", [3, 4], ["003.md", "004.md"]),
                          ("second-03", [5], ["005.md"])])
        self.assertEqual([v["finding"] for v in verdicts], ["F01", "F02", "F03", "F04", "F05"])
        self.assertEqual((facts["end"], facts["cost_cents"], facts["sessions"], problems), ("end_turn", 30, 3, []))

    def test_the_sessions_together_stay_under_the_roles_cap(self):
        self.go(cost=30)
        self.assertEqual([cap for _, cap, _, _ in self.seen], [33, 35, 40])
        self.seen.clear()
        _, facts, _ = self.go(cost=None)
        self.assertEqual((sum(cap for _, cap, _, _ in self.seen), facts["cost_cents"]), (100, 100))

    def test_a_verdict_that_quotes_nothing_goes_back_once_and_its_correction_counts(self):
        verdicts, facts, _ = self.go(first={2: {"evidence": []}}, later={2: {}})
        self.assertEqual(len(verdicts), 5)
        self.assertIn("F02", self.told[0])
        self.assertNotIn("F01", self.told[0])
        self.assertIn("/o/again-verdicts.json", self.told[0])
        self.assertEqual((self.told[1], facts["asked_again"]), (None, 1))

    def test_a_correction_never_replaces_a_verdict_that_held(self):
        verdicts, _, _ = self.go(first={2: {"evidence": []}}, later={1: {"checked": "Something else."}, 2: {}})
        self.assertEqual(verdicts[0]["checked"], "Opened page 1 and the rule.")

    def test_a_verdict_on_a_page_the_session_never_opened_does_not_count(self):
        verdicts, _, _ = self.go(opens={1, 3, 4, 5})
        self.assertEqual([v["finding"] for v in verdicts], ["F01", "F03", "F04", "F05"])
        self.assertIn("never opened", self.told[0])

    def test_a_list_of_what_was_done_that_did_not_arrive_refuses_nothing(self):
        path = os.path.join(self.tmp.name, "events.jsonl")
        put(path, "")
        self.assertEqual(sr.unopened(path, self.records, {"F01": "001"}, {"001": "day/items/001.md"}), set())

    def test_a_verdict_of_an_odd_shape_costs_only_itself(self):
        verdicts, _, _ = self.go(first={2: {"finding": ["F02"]}})
        self.assertEqual([v["finding"] for v in verdicts], ["F01", "F03", "F04", "F05"])

    def test_a_correction_that_copies_a_verdict_that_held_costs_only_itself(self):
        verdicts, _, _ = self.go(first={2: {"evidence": []}}, later={2: {"checked": "Opened page 1 and the rule."}})
        self.assertEqual([v["finding"] for v in verdicts], ["F01", "F03", "F04", "F05"])

    def test_a_batch_that_stopped_is_a_problem_and_the_others_still_count(self):
        verdicts, facts, problems = self.go(end="budget_exhausted")
        self.assertEqual((len(verdicts), facts["end"], len(problems)), (5, "budget_exhausted", 3))

    def test_batches_are_even_and_keep_a_pages_records_side_by_side(self):
        records = [{"finding": f"F{n:02d}"} for n in range(1, 22)]
        self.assertEqual([len(b) for b in sr.batches(records, {}, 20)], [11, 10])
        item_of = {"F01": "a", "F02": "b", "F03": "a"}
        self.assertEqual([[r["finding"] for r in b] for b in sr.batches(records[:3], item_of, 2)], [["F01", "F03"], ["F02"]])


class Look(unittest.TestCase):
    def test_only_a_shared_rule_change_that_stands_is_looked_at_again(self):
        records = [{"finding": "F01", "changes": [{"route": "master"}]}, {"finding": "F02", "changes": [{"route": "thread"}]},
                   {"finding": "F03", "changes": [{"route": "master"}]}, {"finding": "F04"}]
        verdicts = [{"finding": f"F0{n}", "verdict": "wrong" if n == 3 else "stands"} for n in range(1, 5)]
        self.assertEqual([r["finding"] for r in sr.for_the_look(records, verdicts)], ["F01"])

    def test_the_stronger_models_word_replaces_the_second_readers(self):
        verdicts = [{"finding": "F01", "verdict": "stands"}, {"finding": "F02", "verdict": "stands"}]
        wrong = {"finding": "F01", "verdict": "wrong"}
        self.assertEqual(sr.after_the_look(verdicts, [{"finding": "F01"}], [wrong]), [wrong, verdicts[1]])
        self.assertEqual(sr.after_the_look(verdicts, [{"finding": "F01"}], []), [verdicts[1]])


if __name__ == "__main__":
    unittest.main()
