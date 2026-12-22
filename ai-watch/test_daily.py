"""Tests of daily.py with made-up days and made-up sessions: the queue, the caps and the order of the roles."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("daily", os.path.join(HERE, "daily.py"))
daily = importlib.util.module_from_spec(spec)
spec.loader.exec_module(daily)

ROLES = {"reader": {"model": "claude-sonnet-5-5", "effort": "medium", "cap_cents": 100, "minutes": 30},
         "judge": {"model": "claude-sonnet-5-5", "effort": "medium", "cap_cents": 300, "minutes": 60},
         "second": {"model": "claude-sonnet-5-5", "effort": "medium", "cap_cents": 100, "minutes": 30}}
PLAN = {"start_day": "2026-12-22", "max_characters": 1000, "month_cap_cents": 2000, "carry_write": False,
        "roles": ROLES, "look": {"model": "claude-opus-5-6", "effort": "high", "cap_cents": 50, "minutes": 20}}


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text if isinstance(text, str) else json.dumps(text))


class Queue(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.data)

    def day(self, day, sizes):
        items = []
        for n, size in enumerate(sizes, 1):
            file = f"day/items/{n:02d}-x--page.md"
            put(os.path.join(self.data, "days", day, file), "Item: x\n\n----\n\n" + "a" * size)
            items.append({"item": f"{n:02d}", "file": file, "url": f"https://claude.com/p{n}", "characters": size})
        put(os.path.join(self.data, "days", day, "day", "index.json"), {"day": day, "items": items, "links": {}})

    def link(self, name, size, state=daily.WAITING):
        put(os.path.join(self.data, "links", "2026-12-21", name, "page.md"), "b" * size)
        put(os.path.join(self.data, "links", "2026-12-21", name, "link.json"),
            {"link": "https://www.anthropic.com/x", "state": state})

    def run_on(self, day, stamp, items, read, caps=None, costs=None, ends=None, finished=True, links=(),
               covered=None):
        folder = os.path.join(self.data, "days", day, "watch", stamp)
        put(os.path.join(folder, "started.json"), {"day": day, "items": items, "links": list(links),
                                                   "caps": caps or {"reader": 100, "judge": 300, "second": 100}})
        put(os.path.join(folder, "result.json"), {"reader_read": read, "ran_to_end": finished, "costs": costs or {},
                                                  "ends": ends or {}, **({"covered": covered} if covered else {})})

    WORTH = {"pages": [["/p1$", 3], ["/p4$", 1]]}

    def mark(self, day, *numbers):
        path = os.path.join(self.data, "days", day, "day", "index.json")
        with open(path, encoding="utf-8") as f:
            index = json.load(f)
        for item in index["items"]:
            if item["item"] in numbers:
                item["queued"] = True
        put(path, index)

    def numbers(self, *args):
        day, items, _ = daily.next_part(self.data, "2026-12-22", 1000, *args)
        return day, [i["item"] for i in items]

    def test_a_page_set_aside_or_of_the_third_kind_waits_until_nothing_newer_does(self):
        self.day("2026-12-22", [10, 10, 10, 10])
        self.mark("2026-12-22", "02")
        self.day("2026-12-23", [10, 10])                     # its 01 is of the third kind
        self.assertEqual(self.numbers(self.WORTH), ("2026-12-22", ["03", "04"]))
        self.run_on("2026-12-22", "2026-12-22T010000Z", ["03", "04"], True)
        self.assertEqual(self.numbers(self.WORTH), ("2026-12-23", ["02"]))
        self.run_on("2026-12-23", "2026-12-23T010000Z", ["02"], True)
        self.assertEqual(self.numbers(self.WORTH), ("2026-12-23", ["01"]))      # the newest day's queue first
        self.run_on("2026-12-23", "2026-12-23T020000Z", ["01"], True)
        self.assertEqual(self.numbers(self.WORTH), ("2026-12-22", ["01", "02"]))

    def test_the_queue_gives_a_run_only_its_own_small_part_and_the_owners_links_go_before_it(self):
        self.day("2026-12-22", [30, 30, 30])
        self.mark("2026-12-22", "01", "02", "03")
        self.assertEqual(self.numbers(None, 65), ("2026-12-22", ["01", "02"]))
        self.link("one", 10)
        day, items, links = daily.next_part(self.data, "2026-12-22", 1000, None, 65)
        self.assertEqual((day, items, len(links)), (None, [], 1))

    def test_when_a_day_does_not_fit_the_pages_most_likely_to_matter_come_first(self):
        self.day("2026-12-22", [600, 600, 600, 600])
        self.assertEqual(self.numbers(self.WORTH), ("2026-12-22", ["04"]))

    def test_the_queue_keeps_money_for_every_day_of_the_month_still_to_come(self):
        self.assertEqual(daily.keep_for_the_month("2026-12-22T010000Z", 150), 9 * 150)
        self.assertEqual(daily.keep_for_the_month("2026-12-31T010000Z", 150), 0)
        self.assertEqual(daily.keep_for_the_month("2027-02-27T010000Z", 150), 150)

    def test_what_was_given_up_is_told_also_when_only_the_queue_waits(self):
        self.day("2026-12-22", [10])
        self.mark("2026-12-22", "01")
        put(os.path.join(self.data, "plan", "daily.json"), dict(PLAN, queue={"max_characters": 100, "keep_per_day_cents": 7500}))
        put(os.path.join(self.data, "plan", "worth.json"), self.WORTH)
        said = io.StringIO()
        with contextlib.redirect_stdout(said), mock.patch.object(daily, "keep_for_the_month", lambda s, c: c), \
                mock.patch.object(daily, "newly_given_up", lambda d: [("2026-12-22", "07")]):
            code = daily.main(["--plan", os.path.join(self.data, "plan", "daily.json"), "--data", self.data,
                               "--master", ".", "--reserve-only"])
        self.assertEqual(code, 3)
        self.assertIn("Problem report: 1 items and links were given up", said.getvalue())

    def test_pages_about_the_models_the_owner_uses_are_read_first(self):
        with open(os.path.join(HERE, "run", "worth.json"), encoding="utf-8") as f:
            table = json.load(f)
        for name, worth in (("opus-5-6", 1), ("sonnet-5-6", 1), ("haiku-5-5", 1), ("fable-5-2", 1), ("sonnet-5", 3)):
            item = f"https://platform.claude.com/docs/en/models/{name}/overview"
            self.assertEqual(daily.worth_of(item, table), worth, name)

    def test_the_queue_is_left_alone_when_the_months_money_is_needed_for_its_mornings(self):
        self.day("2026-12-22", [10])
        self.mark("2026-12-22", "01")
        for keep, starts in ((0, True), (7500, False)):
            put(os.path.join(self.data, "plan", "daily.json"), dict(PLAN, queue={"max_characters": 100, "keep_per_day_cents": keep}))
            put(os.path.join(self.data, "plan", "worth.json"), self.WORTH)
            said = io.StringIO()
            with contextlib.redirect_stdout(said), mock.patch.object(daily, "keep_for_the_month", lambda s, c: c):
                code = daily.main(["--plan", os.path.join(self.data, "plan", "daily.json"), "--data", self.data,
                                   "--master", ".", "--reserve-only"])
            self.assertEqual(code, 0)
            self.assertEqual("nothing waits" in said.getvalue(), not starts, said.getvalue())
            shutil.rmtree(os.path.join(self.data, "days", "2026-12-22", "watch"), ignore_errors=True)

    def test_a_day_before_the_start_day_is_never_sent(self):
        self.day("2026-12-21", [10])
        self.assertEqual(daily.next_part(self.data, "2026-12-22", 1000), (None, [], []))

    def test_the_oldest_day_with_unread_items_comes_first(self):
        self.day("2026-12-22", [10, 10])
        self.day("2026-12-23", [10])
        day, items, links = daily.next_part(self.data, "2026-12-22", 1000)
        self.assertEqual((day, [i["item"] for i in items]), ("2026-12-22", ["01", "02"]))

    def test_items_a_reader_read_are_not_sent_again(self):
        self.day("2026-12-22", [10, 10])
        self.run_on("2026-12-22", "2026-12-22T020000Z", ["01"], read=True)
        day, items, _ = daily.next_part(self.data, "2026-12-22", 1000)
        self.assertEqual([i["item"] for i in items], ["02"])

    def test_items_of_a_run_whose_reader_failed_come_again(self):
        self.day("2026-12-22", [10])
        self.run_on("2026-12-22", "2026-12-22T020000Z", ["01"], read=False)
        self.assertEqual(len(daily.next_part(self.data, "2026-12-22", 1000)[1]), 1)

    def test_items_of_a_run_stopped_halfway_come_again(self):
        self.day("2026-12-22", [10])
        self.run_on("2026-12-22", "2026-12-22T020000Z", ["01"], read=True, finished=False)
        self.assertEqual(len(daily.next_part(self.data, "2026-12-22", 1000)[1]), 1)

    def test_items_whose_runs_stopped_halfway_twice_are_not_sent_a_third_time(self):
        self.day("2026-12-22", [10])
        self.run_on("2026-12-22", "2026-12-22T020000Z", ["01"], read=True, finished=False)
        self.run_on("2026-12-22", "2026-12-23T020000Z", ["01"], read=True, finished=False)
        self.assertEqual(daily.next_part(self.data, "2026-12-22", 1000), (None, [], []))

    def test_items_a_reader_stopped_before_come_again(self):
        self.day("2026-12-22", [10, 10])
        self.run_on("2026-12-22", "2026-12-22T020000Z", ["01", "02"], read=True, covered=["01"])
        self.assertEqual([i["item"] for i in daily.next_part(self.data, "2026-12-22", 1000)[1]], ["02"])

    def test_a_link_whose_runs_were_stopped_from_outside_twice_is_not_sent_again(self):
        self.link("opus", 10)
        self.run_on("2026-12-22", "2026-12-22T020000Z", [], read=True, finished=False, links=["2026-12-21/opus"])
        self.assertEqual(len(daily.next_part(self.data, "2026-12-22", 1000)[2]), 1)
        self.run_on("2026-12-22", "2026-12-23T020000Z", [], read=True, finished=False, links=["2026-12-21/opus"])
        self.assertEqual(daily.next_part(self.data, "2026-12-22", 1000), (None, [], []))

    def test_a_link_read_to_the_end_is_not_sent_again_whatever_its_file_says(self):
        self.link("opus", 10)
        self.run_on("2026-12-22", "2026-12-22T020000Z", [], read=True, links=["2026-12-21/opus"], covered=["L01"])
        self.assertEqual(daily.next_part(self.data, "2026-12-22", 1000), (None, [], []))

    def test_an_item_with_only_a_main_point_is_not_read(self):
        sys.modules["checks"] = StubChecks()
        tmp = tempfile.mkdtemp()
        try:
            put(os.path.join(tmp, "day", "index.json"), {"day": "2026-12-22", "items": []})
            put(os.path.join(tmp, "places", "README.md"), "places")

            def run_role(entry, folder, out_dir, again=None):
                if entry["role"] == "reader":
                    put(os.path.join(out_dir, "outputs", "findings.json"),
                        {"items": [{"item": "01", "main_point": "x"}, {"item": "02", "main_point": "y"}],
                         "findings": [{"id": "F01", "item": "01"}]})
                return {"end": "end_turn", "cost_cents": 1}
            result = daily.run_part({"part": tmp, "out": os.path.join(tmp, "out"), "entries": daily.read_plan(PLAN),
                                     "carry": lambda *a: {}}, run_role)
            self.assertEqual(result["covered"], ["01"])
        finally:
            shutil.rmtree(tmp)
            sys.modules.pop("checks", None)

    def test_a_run_stopped_during_its_reader_is_a_try(self):
        self.day("2026-12-22", [10])
        for stamp in ("2026-12-22T020000Z", "2026-12-23T020000Z"):
            self.run_on("2026-12-22", stamp, ["01"], read=False, finished=False, ends={"reader": "starting"})
        self.assertEqual(daily.next_part(self.data, "2026-12-22", 1000), (None, [], []))

    def test_a_reader_that_wrote_nothing_reads_nothing_even_when_its_run_went_to_the_end(self):
        self.day("2026-12-22", [10])
        self.link("opus", 10)
        self.run_on("2026-12-22", "2026-12-22T020000Z", ["01"], read=False, finished=True,
                    ends={"reader": "lost_contact"}, links=["2026-12-21/opus"])
        day, items, links = daily.next_part(self.data, "2026-12-22", 1000)
        self.assertEqual((len(items), len(links)), (1, 1))

    def test_what_is_given_up_is_told_once_and_the_link_is_marked(self):
        self.link("opus", 10)
        for stamp in ("2026-12-22T020000Z", "2026-12-23T020000Z"):
            self.run_on("2026-12-22", stamp, [], read=True, finished=False, links=["2026-12-21/opus"])
        self.assertEqual(daily.newly_given_up(self.data), [("link", "2026-12-21/opus")])
        self.assertEqual(daily.newly_given_up(self.data), [])
        with open(os.path.join(self.data, "links", "2026-12-21", "opus", "link.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["state"], "given_up")

    def test_a_heavy_day_is_read_in_parts(self):
        self.day("2026-12-22", [600, 600, 100])
        _, items, _ = daily.next_part(self.data, "2026-12-22", 1000)
        self.assertEqual([i["item"] for i in items], ["01"])

    def test_one_item_larger_than_the_limit_still_goes_alone(self):
        self.day("2026-12-22", [5000])
        self.assertEqual(len(daily.next_part(self.data, "2026-12-22", 1000)[1]), 1)

    def test_the_owners_links_come_first_and_count_toward_the_limit(self):
        self.day("2026-12-22", [500, 100])
        self.link("opus", 600)
        day, items, links = daily.next_part(self.data, "2026-12-22", 1000)
        self.assertEqual([n for n, _ in links], ["2026-12-21/opus"])
        self.assertEqual([i["item"] for i in items], [])
        self.assertIsNone(day)

    def test_a_link_already_read_is_not_sent_again(self):
        self.link("opus", 10, state="read")
        self.assertEqual(daily.next_part(self.data, "2026-12-22", 1000), (None, [], []))

    def test_a_role_that_started_with_no_known_cost_counts_its_whole_cap(self):
        self.run_on("2026-12-22", "2026-12-22T020000Z", ["01"], read=True, costs={"reader": 40},
                    ends={"reader": "end_turn", "judge": "lost_contact"})
        self.run_on("2026-12-22", "2026-11-30T020000Z", ["01"], read=True, costs={"reader": 40},
                    ends={"reader": "end_turn"})
        self.assertEqual(daily.month_spent(self.data, "2026-12"), 40 + 300)

    def test_a_role_that_never_started_costs_nothing(self):
        self.run_on("2026-12-22", "2026-12-22T020000Z", ["01"], read=True, costs={"reader": 40},
                    ends={"reader": "end_turn"})
        self.assertEqual(daily.month_spent(self.data, "2026-12"), 40)

    def test_paid_tests_count_under_the_months_limit(self):
        self.run_on("2026-12-22", "2026-12-22T020000Z", ["01"], read=True, costs={"reader": 7}, ends={"reader": "end_turn"})
        put(os.path.join(self.data, "runs", "t", "2026-12-21T020000Z-a", "summary.json"),
            [{"cost_cents": 30, "cap_cents": 50}, {"cost_cents": None, "cap_cents": 20}])
        put(os.path.join(self.data, "runs", "t", "2026-12-23T020000Z-b", "started.json"), {"caps": 9})
        put(os.path.join(self.data, "runs", "t", "2026-11-23T020000Z-c", "started.json"), {"caps": 900})
        self.assertEqual(daily.month_spent(self.data, "2026-12"), 7 + 30 + 20 + 9)

    def test_a_run_without_a_result_counts_every_cap(self):
        self.run_on("2026-12-22", "2026-12-22T020000Z", ["01"], read=True)
        os.remove(os.path.join(self.data, "days", "2026-12-22", "watch", "2026-12-22T020000Z", "result.json"))
        self.assertEqual(daily.month_spent(self.data, "2026-12"), 500)

    def test_a_link_becomes_an_item_with_the_collectors_header(self):
        self.link("opus", 10)
        part = os.path.join(self.data, "part")
        listed = daily.build_day(part, None, [], daily.waiting_links(self.data), self.data, "2026-12-22")
        self.assertEqual(listed[0]["item"], "L01")
        with open(os.path.join(part, listed[0]["file"]), encoding="utf-8") as f:
            self.assertTrue(f.read().startswith("Item: L01\nSource: a link the owner gave\nURL: https://www.anthropic.com/x"))


class Plan(unittest.TestCase):
    def test_the_daily_plan_in_the_repository_is_valid(self):
        with open(os.path.join(HERE, "run", "daily.json"), encoding="utf-8") as f:
            self.assertEqual([e["name"] for e in daily.read_plan(json.load(f))],
                             ["reader", "judge", "second", "look"])

    def test_carrying_changes_stays_off_until_the_owner_has_seen_runs(self):
        with self.assertRaisesRegex(SystemExit, "carry_write"):
            daily.read_plan(dict(PLAN, carry_write=True))

    def test_effort_above_high_is_refused(self):
        roles = dict(ROLES, judge=dict(ROLES["judge"], effort="xhigh"))
        with self.assertRaisesRegex(SystemExit, "never above high"):
            daily.read_plan(dict(PLAN, roles=roles))

    def test_one_runs_caps_may_not_pass_the_months_cap(self):
        with self.assertRaisesRegex(SystemExit, "month"):
            daily.read_plan(dict(PLAN, month_cap_cents=400))


class StubChecks:
    """Accepts what is listed in `refuse` as refused and everything else, so the run's order can be tested."""
    def __init__(self, refuse=(), refuse_records=()):
        self.refuse, self.refuse_records = set(refuse), set(refuse_records)

    def Snapshot(self, root):
        return None

    def _result(self, ids):
        return {"problems": [], "notes": [], "refused": [i for i in ids if i in self.refuse],
                "accepted": [i for i in ids if i not in self.refuse]}

    def check_findings(self, doc, snap):
        return self._result([f["id"] for f in doc["findings"]])

    def join_record_files(self, docs, findings):
        problems = [{"id": d["finding"], "code": "record_in_wrong_file"} for n, d in docs.items()
                    if d and n != f"record-{d['finding']}.json"]
        return [d for d in docs.values() if d], problems

    def check_records(self, records, findings, snap):
        result = self._result([r["finding"] for r in records])
        bad = [r["finding"] for r in records if r["finding"] in self.refuse_records and not r.get("fixed")]
        result["accepted"] = [i for i in result["accepted"] if i not in bad]
        result["refused"] += bad
        result["problems"] = [{"id": i, "line": "places", "code": "x", "say": "the places entry is wrong"} for i in bad]
        return result

    def check_verdicts(self, doc, records, snap, unopened=()):
        return self._result([v["finding"] for v in doc["verdicts"]])


class RunPart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.part, self.out = os.path.join(self.tmp, "part"), os.path.join(self.tmp, "out")
        put(os.path.join(self.part, "day", "index.json"), {"day": "2026-12-22", "items": []})
        put(os.path.join(self.part, "places", "README.md"), "places")
        self.ran, self.carried, self.told, self.corrects, self.models = [], [], [], {}, []
        self.writes = {
            "reader": {"findings.json": {"day": "2026-12-22", "items": [],
                                         "findings": [{"id": "F01"}, {"id": "F02"}]}},
            "judge": {"record-F01.json": {"finding": "F01", "outcome": "fix_now", "line_for_owner": "One line."},
                      "record-F02.json": {"finding": "F02", "outcome": "not_for_us", "line_for_owner": "Two."}},
            "second": {"verdicts.json": {"verdicts": [{"finding": "F01", "verdict": "stands"},
                                                      {"finding": "F02", "verdict": "stands"}]}},
        }
        self.saved = sys.modules.get("checks")
        self.carry_says = {"carried": 1, "held": 0, "for_threads": 0}

    def tearDown(self):
        shutil.rmtree(self.tmp)
        if self.saved is not None:
            sys.modules["checks"] = self.saved
        else:
            sys.modules.pop("checks", None)

    def go(self, refuse=(), refuse_records=()):
        sys.modules["checks"] = StubChecks(refuse, refuse_records)

        def run_role(entry, folder, out_dir, again=None):
            self.ran.append((entry["role"], sorted(os.listdir(folder))))
            self.models.append((entry["name"], entry["model"]))
            for name, doc in self.writes.get(entry["name"], self.writes.get(entry["role"], {})).items():
                put(os.path.join(out_dir, "outputs", name), doc)
            if again is not None and entry["role"] == "judge":
                self.told.append(again(os.path.join(out_dir, "outputs")))
                for name, doc in self.corrects.items() if self.told[-1] else ():
                    put(os.path.join(out_dir, "outputs", name), doc)
            return {"end": "end_turn", "cost_cents": 10}

        def carry(*args):
            self.carried.append(args)
            return self.carry_says

        ctx = {"part": self.part, "out": self.out, "entries": daily.read_plan(PLAN), "carry": carry,
               "today": "2026-12-22"}
        return daily.run_part(ctx, run_role)

    def test_the_three_roles_run_in_order_each_with_only_its_material(self):
        result = self.go()
        self.assertTrue(result["ran_to_end"])
        self.assertEqual(self.ran, [("reader", ["day"]), ("judge", ["day", "findings", "places"]),
                                    ("second", ["day", "places", "records"])])
        self.assertEqual(result["costs"], {"reader": 10, "judge": 10, "second": 10})
        self.assertEqual(result["outcomes"], {"fix_now": 1, "not_for_us": 1})
        self.assertEqual(len(self.carried), 1)
        self.assertEqual(result["problems"], [])

    def test_the_judge_gets_only_the_findings_that_held(self):
        self.go(refuse=["F02"])
        with open(os.path.join(self.out, "accepted-findings.json"), encoding="utf-8") as f:
            self.assertEqual([x["id"] for x in json.load(f)["findings"]], ["F01"])

    def test_no_finding_that_holds_means_no_judge(self):
        result = self.go(refuse=["F01", "F02"])
        self.assertEqual([r for r, _ in self.ran], ["reader"])
        self.assertTrue(result["reader_read"])
        self.assertIn("no finding of the reader held", result["problems"])

    def test_a_reader_with_no_file_leaves_the_items_for_the_next_run(self):
        self.writes["reader"] = {}
        result = self.go()
        self.assertFalse(result["reader_read"])
        self.assertEqual([r for r, _ in self.ran], ["reader"])

    def test_a_record_in_a_file_named_after_another_finding_is_not_carried(self):
        self.writes["judge"] = {"record-F01.json": self.writes["judge"]["record-F01.json"],
                                "record-F09.json": self.writes["judge"]["record-F02.json"]}
        self.go()
        # carry.py holds a record filed under another finding's name; it must see the judge's own file name.
        self.assertEqual(sorted(os.listdir(os.path.join(self.out, "accepted"))), ["record-F01.json", "record-F09.json"])
        with open(os.path.join(self.out, "for-the-owner.json"), encoding="utf-8") as f:
            self.assertEqual([x["finding"] for x in json.load(f)], ["F01", "F02"])

    def test_a_carry_that_stopped_is_a_problem_of_the_run(self):
        self.carry_says = {"error": "carry.py stopped, so nothing was sorted into carried, held or for threads"}
        result = self.go()
        self.assertIn(self.carry_says["error"], result["problems"])

    def test_a_run_that_stops_halfway_keeps_its_spending_and_is_not_finished(self):
        def broken(*args):
            raise RuntimeError("a later step broke")
        sys.modules["checks"] = StubChecks()
        result = {}
        def run_role(entry, folder, out_dir, again=None):
            for name, doc in self.writes[entry["role"]].items():
                put(os.path.join(out_dir, "outputs", name), doc)
            return {"end": "end_turn", "cost_cents": 5}

        with self.assertRaises(RuntimeError):
            daily.run_part({"part": self.part, "out": self.out, "entries": daily.read_plan(PLAN), "carry": broken},
                           run_role, result)
        with open(os.path.join(self.out, "result.json"), encoding="utf-8") as f:
            saved = json.load(f)
        self.assertTrue(saved["reader_read"])
        self.assertFalse(saved["ran_to_end"])
        self.assertEqual(saved["costs"], {"reader": 5, "judge": 5, "second": 5})

    def test_a_judge_that_ran_out_of_time_says_what_it_left_and_is_not_repeated(self):
        sys.modules["checks"] = StubChecks()

        def run_role(entry, folder, out_dir, again=None):
            for name, doc in self.writes[entry["role"]].items() if entry["role"] == "reader" else ():
                put(os.path.join(out_dir, "outputs", name), doc)
            return {"end": "end_turn" if entry["role"] == "reader" else "ran_out_of_time", "cost_cents": 5}

        result = daily.run_part({"part": self.part, "out": self.out, "entries": daily.read_plan(PLAN),
                                 "carry": lambda *a: {}}, run_role)
        self.assertTrue(result["reader_read"])
        self.assertTrue(result["ran_to_end"])
        self.assertIn("the judge ended ran_out_of_time", result["problems"])
        self.assertIn("2 findings have no record that held; they are in the run's folder and are not judged again",
                      result["problems"])

    def test_the_owners_lines_carry_the_second_readers_word(self):
        self.go()
        with open(os.path.join(self.out, "for-the-owner.json"), encoding="utf-8") as f:
            lines = json.load(f)
        self.assertEqual(lines[0], {"finding": "F01", "outcome": "fix_now", "second_reader": "stands",
                                    "line": "One line."})

    def lines(self):
        with open(os.path.join(self.out, "for-the-owner.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_a_record_the_two_readers_disagree_on_is_looked_at_again_with_both_reasons(self):
        self.writes["judge"]["record-F02.json"]["reason"] = "No place of ours is touched."
        self.writes["second"]["verdicts.json"]["verdicts"][1] = {
            "finding": "F02", "verdict": "wrong", "what_is_wrong": "The Mac's settings are.", "should_be": "fix_now"}
        result = self.go()
        self.assertEqual(self.lines()[1], {
            "finding": "F02", "outcome": "look_again_later", "second_reader": "wrong", "line": "Two.",
            "judge_outcome": "not_for_us", "judge_reason": "No place of ours is touched.",
            "second_outcome": "fix_now", "second_reason": "The Mac's settings are.", "look_again_on": "2026-12-29"})
        self.assertEqual(result["outcomes"], {"fix_now": 1, "look_again_later": 1})
        self.assertIn("records the two readers disagree on 1",
                      daily.public_summary(result, {"items": [], "day": None, "links": []}))

    def test_a_disputed_date_stays_a_date(self):
        record = {"finding": "F01", "outcome": "do_by_a_date", "by_date": "2026-12-26", "line_for_owner": "Do it."}
        said = {"finding": "F01", "verdict": "wrong", "should_be": "not_for_us", "what_is_wrong": "A detail."}
        line = daily.owner_lines([record], [said], "2026-12-22")[0]
        self.assertEqual((line["outcome"], line["by_date"], line["second_reader"]), ("do_by_a_date", "2026-12-26", "wrong"))

    def test_a_change_of_a_shared_rule_is_read_once_more_by_the_stronger_model(self):
        self.writes["judge"]["record-F01.json"]["changes"] = [{"file": "places/master/working-rules.md",
                                                               "route": "master"}]
        self.writes["look-01"] = {"verdicts.json": {"verdicts": [
            {"finding": "F01", "verdict": "wrong", "what_is_wrong": "The page says otherwise.", "should_be": "told_to_you"}]}}
        result = self.go()
        self.assertEqual(self.models[-1], ("look-01", "claude-opus-5-6"))
        self.assertEqual((self.lines()[0]["outcome"], self.lines()[0]["second_reader"]), ("look_again_later", "wrong"))
        self.assertEqual(result["counts"]["look"], [0, 1])
        self.assertEqual(result["costs"]["look"], 10)

    def test_a_change_the_stronger_model_gave_no_word_on_has_no_verdict(self):
        self.writes["judge"]["record-F01.json"]["changes"] = [{"route": "master"}]
        self.writes["look-01"] = {}
        self.go()
        self.assertEqual(self.lines()[0]["second_reader"], "no verdict")

    def test_a_run_without_a_change_of_a_shared_rule_starts_no_stronger_model(self):
        self.writes["judge"]["record-F01.json"]["changes"] = [{"route": "thread"}]
        result = self.go()
        self.assertEqual([n for n, _ in self.models], ["reader", "judge", "second-01"])
        self.assertNotIn("look", result["ends"])

    def test_a_judge_whose_records_are_refused_is_told_why_and_its_corrected_record_counts(self):
        self.corrects = {"again-record-F02.json": {"finding": "F02", "outcome": "told_to_you", "fixed": True}}
        result = self.go(refuse_records=["F02"])
        self.assertEqual(len(self.told), 1)
        self.assertIn("F02", self.told[0])
        self.assertIn("the places entry is wrong", self.told[0])
        self.assertIn("/mnt/session/outputs/again-record-F02.json", self.told[0])
        self.assertNotIn("again-record-F01.json", self.told[0])
        self.assertEqual(result["counts"]["records"], [2, 2])
        self.assertEqual(result["counts"]["corrected"], [1, 1])
        self.assertEqual(result["problems"], [])
        with open(os.path.join(self.out, "accepted", "record-F02.json"), encoding="utf-8") as f:
            self.assertTrue(json.load(f)["fixed"])

    def test_a_judge_whose_records_all_hold_is_asked_nothing_more(self):
        result = self.go()
        self.assertEqual(self.told, [None])
        self.assertNotIn("corrected", result["counts"])

    def test_a_judge_that_left_a_finding_without_a_record_is_asked_for_it(self):
        gone = self.writes["judge"].pop("record-F02.json")
        self.corrects = {"again-record-F02.json": dict(gone, fixed=True)}
        result = self.go()
        self.assertIn("F02", self.told[0])
        self.assertEqual(result["counts"]["records"], [2, 2])

    def test_a_correction_never_replaces_a_record_that_held(self):
        self.corrects = {"again-record-F01.json": {"finding": "F01", "outcome": "not_for_us", "fixed": True},
                         "again-record-F02.json": {"finding": "F02", "outcome": "told_to_you", "fixed": True}}
        self.go(refuse_records=["F02"])
        with open(os.path.join(self.out, "accepted", "record-F01.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["outcome"], "fix_now")

    def test_a_record_that_held_under_another_findings_name_survives_a_correction_of_that_name(self):
        self.writes["judge"] = {"record-F01.json": self.writes["judge"]["record-F02.json"]}
        self.corrects = {"again-record-F01.json": {"finding": "F01", "outcome": "told_to_you"}}
        self.assertEqual(self.go()["counts"]["records"], [2, 2])
        with open(os.path.join(self.out, "accepted", "record-F01.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["finding"], "F01")

    def test_a_judge_whose_file_is_not_valid_json_is_told_so(self):
        self.writes["judge"]["record-F02.json"] = None
        self.go()
        self.assertIn("record-F02.json is not valid JSON", self.told[0])
        self.assertNotIn("it has no record", self.told[0])

    def test_a_correction_filed_under_another_findings_name_changes_nothing(self):
        self.corrects = {"again-record-F02.json": {"finding": "F01", "outcome": "not_for_us", "fixed": True}}
        result = self.go(refuse_records=["F02"])
        self.assertEqual(result["counts"]["records"], [1, 2])
        with open(os.path.join(self.out, "for-the-owner.json"), encoding="utf-8") as f:
            self.assertEqual([(x["finding"], x["outcome"]) for x in json.load(f)], [("F01", "fix_now")])

    def test_a_correction_that_is_refused_too_leaves_the_finding_without_a_record(self):
        self.corrects = {"again-record-F02.json": {"finding": "F02", "outcome": "told_to_you"}}
        result = self.go(refuse_records=["F02"])
        self.assertEqual(result["counts"]["records"], [1, 2])
        self.assertEqual(result["counts"]["corrected"], [0, 1])
        self.assertEqual(sorted(os.listdir(os.path.join(self.out, "accepted"))), ["record-F01.json"])


class Report(unittest.TestCase):
    def test_a_run_that_went_to_its_end_does_not_promise_its_items_again(self):
        said = daily.problem_report({"problems": ["the judge ended ran_out_of_time"], "come_again": 0})
        self.assertNotIn("come again", said)

    def test_a_run_stopped_before_its_end_says_its_items_come_again(self):
        said = daily.problem_report({"problems": ["the run stopped (RuntimeError)"], "come_again": 3})
        self.assertIn("3 of the part's items and links come again next run", said)


class Reserve(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.mkdtemp()
        self.plan = os.path.join(self.data, "plan.json")
        put(self.plan, PLAN)

    def tearDown(self):
        shutil.rmtree(self.data)

    def call(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = daily.main(["--plan", self.plan, "--data", self.data, "--master", HERE, "--reserve-only"])
        return code, out.getvalue()

    def test_nothing_waiting_is_a_quiet_morning(self):
        code, said = self.call()
        self.assertEqual(code, 0)
        self.assertIn("nothing waits", said)
        self.assertTrue(said.strip().endswith("Problem report: none"))

    def test_a_run_sets_its_caps_aside_before_any_session(self):
        put(os.path.join(self.data, "links", "2026-12-21", "opus", "page.md"), "text")
        put(os.path.join(self.data, "links", "2026-12-21", "opus", "link.json"), {"state": daily.WAITING})
        code, said = self.call()
        self.assertEqual(code, 0)
        folder = os.path.join(self.data, said.strip().splitlines()[-1])
        with open(os.path.join(folder, "started.json"), encoding="utf-8") as f:
            started = json.load(f)
        self.assertEqual((started["links"], started["caps"]["judge"]), (["2026-12-21/opus"], 300))

    def test_a_month_at_its_cap_reads_nothing(self):
        put(os.path.join(self.data, "links", "2026-12-21", "opus", "page.md"), "text")
        put(os.path.join(self.data, "links", "2026-12-21", "opus", "link.json"), {"state": daily.WAITING})
        import datetime
        month = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m")
        put(os.path.join(self.data, "days", "2026-12-22", "watch", f"{month}-01T000000Z", "started.json"),
            {"day": "2026-12-22", "items": [], "links": [], "caps": {"judge": 1800}})
        code, said = self.call()
        self.assertEqual(code, 3)
        self.assertIn("month's cap", said)


if __name__ == "__main__":
    unittest.main()
