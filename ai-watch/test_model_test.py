"""Tests of the program that runs the AI watch's model test (model_test.py), with a stand-in for Anthropic.

No test here reaches Anthropic or GitHub or spends anything. The keys below are made-up words.
Run: python3 -m unittest ai-watch/test_model_test.py
"""
import contextlib
import copy
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("model_test", os.path.join(HERE, "model_test.py"))
mt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mt)

TOKEN = "made-up-github-word"
LOCK = {"version": 1, "origin": {"workspace_id": "made-up-workspace"}, "resources": {
    "./agents/reader.md": {"kind": "agent", "id": "agent_reader"},
    "./agents/judge.md": {"kind": "agent", "id": "agent_judge"},
    "./agents/second-reader.md": {"kind": "agent", "id": "agent_second"},
    "./environments/watch.yaml": {"kind": "environment", "id": "env_watch"}}}


def plan(**change):
    p = {"test": "model-test-1", "inputs_ref": "main", "round": "round-1", "ceiling_cents": 100, "rounds": {
        "round-1": [{"name": "reader-haiku-1", "role": "reader", "model": "claude-haiku-5-5", "effort": "medium",
                     "cap_cents": 10, "minutes": 20},
                    {"name": "judge-opus-high-1", "role": "judge", "model": "claude-opus-5-5", "effort": "high",
                     "cap_cents": 90, "minutes": 60}]}}
    p.update(change)
    return p


def idle(reason, **more):
    return {"type": "session.status_idle", "id": "sevt_idle", "stop_reason": dict({"type": reason}, **more)}


def tool(name, **inputs):
    return {"type": "agent.tool_use", "id": "sevt_" + name, "name": name, "input": inputs,
            "evaluated_permission": "allow"}


class Thing:
    """What the SDK hands back: an object that can turn itself into a dictionary."""

    def __init__(self, **fields):
        self.fields = fields

    def to_dict(self, **_):
        return self.fields


class StandIn:
    """Stands in for anthropic.Anthropic(): client.beta.sessions, .sessions.events and .files."""

    def __init__(self, polls, files=None, cost="37", files_late=0, listings=None, broken=(), refusal=None,
                 lost_answers=0):
        self.refusal = refusal            # the status Anthropic refuses a start with; None: no answer came back
        self.tries, self.started_with = None, []   # how often a call may be tried again, and what each start had
        self.files_late = files_late      # how many times the files are asked for before they are listed
        self.listings = [list(names) for names in listings or []]   # what each look at the files shows, in turn
        self.broken = set(broken)         # the calls that fail every time: create, list, send, download:<name>
        self.polls = list(polls)          # one (status, events) pair for each time the session is asked for
        self.now_events = []
        self.files_held = files if files is not None else {"findings.json": b'{"findings": []}'}
        self.cost = cost
        self.created, self.sent, self.sent_with = [], [], []   # and how often each message may be tried again
        self.lost_answers = lost_answers  # this many messages arrive without their answer coming back
        self.beta = self
        self.sessions = self
        self.events = self
        self.files = self

    def with_options(self, **options):
        one = copy.copy(self)             # shares the lists, so what it starts is seen on the first client too
        one.tries = options.get("max_retries")
        one.beta = one.sessions = one.events = one.files = one
        return one

    def create(self, **request):
        self.started_with.append(self.tries)
        if "create" in self.broken:
            error = RuntimeError("the session could not be started")
            if self.refusal:
                error.status_code = self.refusal
            raise error
        self.created.append(request)
        return Thing(id="sesn_made_up", status="idle")

    def retrieve(self, session_id):
        poll = self.polls.pop(0) if len(self.polls) > 1 else self.polls[0]
        if isinstance(poll, Exception):
            raise poll
        status, self.now_events = poll
        usage = {"input_tokens": 1000, "output_tokens": 200}
        if self.cost is not None:
            usage["list_cost"] = {"amount": self.cost, "currency": "USD"}
        return Thing(id=session_id, status=status, usage=usage, stats={"active_seconds": 61.0})

    def list(self, session_id=None, **kw):
        if "list" in self.broken:
            raise RuntimeError("nothing can be listed")
        if "scope_id" in kw:
            if self.files_late:
                self.files_late -= 1
                return []
            if self.listings:
                names = self.listings.pop(0) if len(self.listings) > 1 else self.listings[0]
                return [Thing(id="file_" + n, filename=n, downloadable=True) for n in names]
            return [Thing(id="file_" + n, filename=n, downloadable=not n.startswith("upload"))
                    for n in self.files_held]
        return [Thing(**e) for e in self.now_events]

    def send(self, session_id, events):
        if "send" in self.broken:
            raise RuntimeError("nothing can be sent")
        self.sent.extend(events)
        self.sent_with.append(self.tries)
        if len(self.sent_with) <= self.lost_answers:
            raise RuntimeError("no answer came back")

    def download(self, file_id, **kw):
        if "download:" + file_id[len("file_"):] in self.broken:
            raise RuntimeError("the file could not be fetched")
        data = self.files_held[file_id[len("file_"):]]
        return type("Body", (), {"read": lambda self: data})()


class Clock:
    def __init__(self):
        self.t = 0.0

    def sleep(self, seconds):
        self.t += seconds

    def now(self):
        return self.t


class Plan(unittest.TestCase):
    def test_a_round_whose_caps_add_up_to_more_than_its_ceiling_is_refused(self):
        self.assertEqual(len(mt.read_plan(plan())), 2)
        with self.assertRaises(SystemExit):
            mt.read_plan(plan(ceiling_cents=99))

    def test_the_caps_of_all_rounds_together_stay_under_the_test_s_ceiling(self):
        p = plan()
        p["rounds"]["round-2"] = [dict(p["rounds"]["round-1"][0], name="reader-haiku-2", cap_cents=1)]
        with self.assertRaises(SystemExit):
            mt.read_plan(p)
        p["ceiling_cents"] = 101
        self.assertEqual([e["name"] for e in mt.read_plan(p, "round-2")], ["reader-haiku-2"])

    def test_a_wrong_line_in_a_round_that_is_not_run_is_refused_too(self):
        p = plan(ceiling_cents=500)
        p["rounds"]["round-2"] = [dict(p["rounds"]["round-1"][0], name="reader-haiku-2", effort="max")]
        with self.assertRaises(SystemExit):
            mt.read_plan(p)

    def test_effort_above_high_is_refused(self):
        p = plan()
        p["rounds"]["round-1"][1]["effort"] = "xhigh"
        with self.assertRaises(SystemExit):
            mt.read_plan(p)

    def test_only_the_three_models_of_the_plan_are_accepted(self):
        p = plan()
        p["rounds"]["round-1"][0]["model"] = "claude-fable-5-2"
        with self.assertRaises(SystemExit):
            mt.read_plan(p)

    def test_two_sessions_never_share_a_name_and_a_name_is_plain(self):
        p = plan()
        p["rounds"]["round-1"][1]["name"] = "reader-haiku-1"
        with self.assertRaises(SystemExit):
            mt.read_plan(p)
        p["rounds"]["round-1"][1]["name"] = "../judge"
        with self.assertRaises(SystemExit):
            mt.read_plan(p)

    def test_a_cap_is_a_whole_number_of_cents_above_zero(self):
        for bad in (0, -5, 2.5, "10"):
            p = plan()
            p["rounds"]["round-1"][0]["cap_cents"] = bad
            with self.assertRaises(SystemExit):
                mt.read_plan(p)

    def test_the_agents_and_the_environment_are_found_in_the_lock_file_by_their_files(self):
        ids = mt.ids_from_lock(LOCK)
        self.assertEqual(ids, {"reader": "agent_reader", "judge": "agent_judge", "second": "agent_second",
                               "environment": "env_watch"})
        with self.assertRaises(SystemExit):
            mt.ids_from_lock({"resources": {"./agents/reader.md": {"kind": "agent", "id": "agent_reader"}}})


class Request(unittest.TestCase):
    def request(self, n=1):
        entry = mt.read_plan(plan())[n]
        return mt.session_request(entry, mt.ids_from_lock(LOCK), "model-test-1",
                                  "https://github.com/example/data", TOKEN)

    def test_a_session_carries_its_cap_as_whole_cents_in_text(self):
        self.assertEqual(self.request()["budget"],
                         {"type": "limit", "max_list_cost": {"amount": "90", "currency": "USD"}})

    def test_a_session_runs_its_role_s_agent_on_the_candidate_model_and_effort(self):
        self.assertEqual(self.request()["agent"], {"type": "agent_with_overrides", "id": "agent_judge",
                                                  "model": {"id": "claude-opus-5-5", "effort": "high"}})
        self.assertEqual(self.request()["environment_id"], "env_watch")

    def test_a_session_sees_only_the_branch_of_its_role(self):
        res = self.request()["resources"]
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["checkout"], {"type": "branch", "name": "test/judge"})
        self.assertEqual(res[0]["mount_path"], "/workspace/ai-watch")
        self.assertEqual(self.request(0)["resources"][0]["checkout"]["name"], "test/reader")

    def test_the_github_key_is_only_in_the_one_field_that_mounts_the_repository(self):
        req = self.request()
        self.assertEqual(req["resources"][0]["authorization_token"], TOKEN)
        req["resources"][0]["authorization_token"] = ""
        self.assertNotIn(TOKEN, json.dumps(req))

    def test_the_probe_gets_a_shell_and_the_fetch_tool_and_its_own_branch(self):
        entry = {"name": "probe", "role": "probe", "model": "claude-haiku-5-5", "effort": None, "cap_cents": 10,
                 "minutes": 10}
        req = mt.session_request(entry, mt.ids_from_lock(LOCK), "model-test-1", "https://github.com/example/data",
                                 TOKEN)
        on = {c["name"] for c in req["agent"]["tools"][0]["configs"] if c["enabled"]}
        self.assertEqual(on, {"bash", "read", "write", "web_fetch"})
        self.assertEqual(req["agent"]["model"], "claude-haiku-5-5")
        self.assertEqual(req["resources"][0]["checkout"]["name"], "test/probe")
        self.assertIn("system", req["agent"])


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = os.path.join(self.tmp.name, "reader-haiku-1")
        self.entry = mt.read_plan(plan())[0]
        self.request = mt.session_request(self.entry, mt.ids_from_lock(LOCK), "model-test-1",
                                          "https://github.com/example/data", TOKEN)

    def tearDown(self):
        self.tmp.cleanup()

    def run_it(self, client):
        clock = Clock()
        return mt.run_session(client, self.entry, self.request, self.out, secrets=[TOKEN], sleep=clock.sleep,
                              now=clock.now)

    def test_a_session_that_ends_its_turn_is_finished_and_its_files_and_cost_are_kept(self):
        client = StandIn([("running", []), ("idle", [tool("read", file_path="/workspace/ai-watch/day/index.json"),
                                                     idle("end_turn")])])
        r = self.run_it(client)
        self.assertEqual((r["end"], r["cost_cents"], r["files"]), ("end_turn", 37, ["findings.json"]))
        with open(os.path.join(self.out, "outputs", "findings.json"), "rb") as f:
            self.assertEqual(f.read(), b'{"findings": []}')
        self.assertTrue(os.path.exists(os.path.join(self.out, "events.jsonl")))

    def test_a_session_that_has_not_started_yet_is_waited_for(self):
        client = StandIn([("idle", []), ("running", []), ("idle", [idle("end_turn")])])
        self.assertEqual(self.run_it(client)["end"], "end_turn")

    def test_a_session_stopped_by_its_cap_says_so_and_still_hands_over_what_it_wrote(self):
        client = StandIn([("idle", [idle("budget_reached")])], files={"record-F01.json": b"{}"}, cost="251")
        r = self.run_it(client)
        self.assertEqual((r["end"], r["cost_cents"], r["files"]), ("budget_reached", 251, ["record-F01.json"]))

    def test_a_tool_call_that_asks_for_a_yes_is_refused_once(self):
        ask = idle("requires_action", event_ids=["sevt_bash"])
        client = StandIn([("idle", [ask]), ("idle", [ask]), ("idle", [idle("end_turn")])])
        r = self.run_it(client)
        self.assertEqual(r["end"], "end_turn")
        self.assertEqual([(e["type"], e["tool_use_id"], e["result"]) for e in client.sent],
                         [("user.tool_confirmation", "sevt_bash", "deny")])

    def test_a_session_that_runs_past_its_minutes_is_interrupted(self):
        client = StandIn([("running", [])])
        r = self.run_it(client)
        self.assertEqual(r["end"], "ran_out_of_time")
        self.assertEqual([e["type"] for e in client.sent], ["user.interrupt"])

    def test_a_session_still_running_when_the_program_leaves_it_has_no_known_cost(self):
        r = self.run_it(StandIn([("running", [])]))             # the interrupt did not stop it
        self.assertEqual((r["cost_cents"], r["cost_cents_when_left"]), (None, 37))
        # 20 minutes are 80 looks, 15 seconds apart. Here the session stops three looks after the interrupt.
        stopped = StandIn([("running", [])] * 83 + [("idle", [idle("end_turn")])])
        r = self.run_it(stopped)                                # the interrupt stopped it: 37 cents is the whole cost
        self.assertEqual([e["type"] for e in stopped.sent], ["user.interrupt"])
        self.assertEqual((r["end"], r["cost_cents"]), ("ran_out_of_time", 37))
        self.assertNotIn("cost_cents_when_left", r)

    def test_a_session_is_started_with_one_try_so_that_no_second_one_starts_unseen(self):
        client = StandIn([("idle", [idle("end_turn")])])
        self.run_it(client)
        self.assertEqual(client.started_with, [0])
        self.assertEqual(len(client.created), 1)

    def test_a_search_with_no_folder_named_covers_the_whole_working_folder_and_is_listed(self):
        self.assertEqual(mt.audit([tool("grep", pattern="key")], "judge")["outside"], ["grep with no folder named"])
        self.assertEqual(mt.audit([tool("grep", pattern="key", path="/workspace/ai-watch")], "judge")["outside"], [])

    def test_a_session_that_anthropic_ended_is_reported_as_ended(self):
        r = self.run_it(StandIn([("terminated", [{"type": "session.error", "id": "e", "error": {"type": "x"}}])]))
        self.assertEqual(r["end"], "terminated")
        self.assertEqual(r["errors"], ["x"])

    def ask_again(self, client, again):
        clock = Clock()
        return mt.run_session(client, self.entry, self.request, self.out, secrets=[TOKEN], sleep=clock.sleep,
                              now=clock.now, again=again)

    def test_a_finished_session_is_sent_one_more_message_and_its_new_files_are_fetched(self):
        first, second = dict(idle("end_turn"), id="one"), dict(idle("end_turn"), id="two")
        # Right after the message the session still shows its first end, which must not be taken for the second.
        client = StandIn([("idle", [first]), ("idle", [first]), ("running", [first]), ("idle", [first, second])],
                         files={"record-F01.json": b"{}"}, cost="40")
        seen = []

        def again(folder):
            seen.append(sorted(os.listdir(folder)))
            client.files_held["again-record-F01.json"] = b'{"finding": "F01"}'
            return "Write F01 once more."

        r = self.ask_again(client, again)
        self.assertEqual(seen, [["record-F01.json"]])
        self.assertEqual([(e["type"], e["content"][0]["text"]) for e in client.sent],
                         [("user.message", "Write F01 once more.")])
        self.assertEqual((r["end"], r["asked_again"], r["cost_cents"]), ("end_turn", True, 40))
        self.assertEqual(r["files"], ["again-record-F01.json", "record-F01.json"])
        self.assertEqual(client.polls, [("idle", [first, second])])

    def test_a_session_with_nothing_to_put_right_is_sent_no_message(self):
        client = StandIn([("idle", [idle("end_turn")])])
        r = self.ask_again(client, lambda folder: None)
        self.assertEqual((client.sent, r["asked_again"], r["end"]), ([], False, "end_turn"))

    def test_a_list_of_events_that_lacks_the_correction_is_not_kept_as_the_whole_list(self):
        first, second = dict(idle("end_turn"), id="one"), dict(idle("end_turn"), id="two")
        real = mt._events
        for words, whole in (("Once more.", False), (None, True)):
            def go(last):
                """The run with every list from number `last` on failing; returns how many lists were asked for."""
                calls = []

                def events(*args):
                    calls.append(1)
                    if len(calls) >= last:
                        raise RuntimeError("the list could not be fetched")
                    return real(*args)
                polls = [("idle", [first]), ("idle", [first, second])] if words else [("idle", [first])]
                with mock.patch.object(mt, "_events", events):
                    result = self.ask_again(StandIn(polls), lambda folder: words)
                self.assertEqual(result["asked_again"], bool(words))
                return len(calls)
            go(go(10 ** 6))
            with open(os.path.join(self.out, "events.jsonl"), encoding="utf-8") as f:
                self.assertEqual(bool(f.read()), whole, words)

    def test_a_session_stopped_by_its_cap_is_not_asked_again(self):
        client = StandIn([("idle", [idle("budget_reached")])])
        self.ask_again(client, lambda folder: self.fail("it was asked"))
        self.assertEqual(client.sent, [])

    def test_a_message_that_cannot_be_sent_leaves_what_the_session_wrote(self):
        r = self.ask_again(StandIn([("idle", [idle("end_turn")])], broken=("send",)), lambda folder: "Once more.")
        self.assertEqual((r["end"], r["asked_again"], r["files"]), ("end_turn", False, ["findings.json"]))
        self.assertEqual(r["trouble"], ["again: RuntimeError", "interrupt: RuntimeError"])

    def test_a_message_whose_answer_was_lost_is_sent_once_and_the_session_is_stopped(self):
        client = StandIn([("idle", [idle("end_turn")])], lost_answers=1)
        r = self.ask_again(client, lambda folder: "Once more.")
        self.assertEqual([e["type"] for e in client.sent], ["user.message", "user.interrupt"])
        self.assertEqual(client.sent_with, [0, None])
        self.assertFalse(r["asked_again"])

    def test_a_session_almost_out_of_time_is_not_asked_again(self):
        # 20 minutes are 80 looks, 15 seconds apart; this one ends its turn after 17 minutes.
        client = StandIn([("running", [])] * 68 + [("idle", [idle("end_turn")])])
        r = self.ask_again(client, lambda folder: self.fail("it was asked"))
        self.assertEqual((client.sent, r["end"]), ([], "end_turn"))

    def test_a_file_written_again_after_the_message_is_kept_beside_the_first(self):
        client = StandIn([("idle", [dict(idle("end_turn"), id="one")]),
                          ("idle", [dict(idle("end_turn"), id="one"), dict(idle("end_turn"), id="two")])],
                         files={"record-F01.json": b"{}"})

        def again(folder):
            client.files_held["/mnt/session/outputs/record-F01.json"] = b'{"finding": "F01"}'
            return "Once more."

        self.assertEqual(self.ask_again(client, again)["files"], ["again-record-F01.json", "record-F01.json"])

    def test_a_file_that_cannot_be_downloaded_or_has_a_strange_name_is_left_out(self):
        client = StandIn([("idle", [idle("end_turn")])],
                         files={"findings.json": b"{}", "upload-in.json": b"{}", "../escape.json": b"{}"})
        self.assertEqual(self.run_it(client)["files"], ["findings.json"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "escape.json")))

    def test_files_listed_a_few_seconds_late_are_still_fetched(self):
        client = StandIn([("idle", [idle("end_turn")])], files_late=2)
        self.assertEqual(self.run_it(client)["files"], ["findings.json"])

    def test_a_session_that_wrote_no_file_ends_after_a_few_looks_and_says_none(self):
        r = self.run_it(StandIn([("idle", [idle("end_turn")])], files={}))
        self.assertEqual((r["end"], r["files"]), ("end_turn", []))

    def test_a_file_listed_with_the_outputs_folder_in_front_is_kept_under_its_plain_name(self):
        client = StandIn([("idle", [idle("end_turn")])],
                         files={"/mnt/session/outputs/findings.json": b"{}", "/mnt/session/outputs/sub/x.json": b"{}"})
        r = self.run_it(client)
        self.assertEqual(r["files"], ["findings.json"])
        self.assertEqual(r["files_left_out"], ["/mnt/session/outputs/sub/x.json"])

    def test_the_session_as_anthropic_describes_it_is_kept_beside_the_results(self):
        self.run_it(StandIn([("idle", [idle("end_turn")])]))
        with open(os.path.join(self.out, "session-raw.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["stats"], {"active_seconds": 61.0})

    def test_the_cost_is_also_worked_out_from_the_tokens_of_each_model_request(self):
        # Haiku 5.5 on Anthropic's price list: 50,000 fresh input tokens are 0.5 cents, 20,000 output tokens
        # are 1 cent, 100,000 tokens read from the cache are 0.1 cents; 61 seconds of running are 0.14 cents.
        spans = [{"type": "span.model_request_end", "id": "s1", "model_usage": {
                      "input_tokens": 50000, "output_tokens": 20000, "cache_read_input_tokens": 0,
                      "cache_creation_input_tokens": 0}},
                 {"type": "span.model_request_end", "id": "s2", "model_usage": {
                      "input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 100000,
                      "cache_creation_input_tokens": 0}}]
        r = self.run_it(StandIn([("idle", spans + [idle("end_turn")])], cost=None))
        self.assertIsNone(r["cost_cents"])
        self.assertEqual((r["model_requests"], r["cents_from_tokens"]), (2, 1.74))

    def test_a_haiku_prompt_longer_than_100_000_tokens_is_priced_five_times_as_high(self):
        long = [{"type": "span.model_request_end", "id": "s1", "model_usage": {
                     "input_tokens": 200000, "output_tokens": 0, "cache_read_input_tokens": 0,
                     "cache_creation_input_tokens": 0}}]
        self.assertEqual(mt.cents_from_tokens(long, "claude-haiku-5-5", 0), (1, 10.0))
        self.assertEqual(mt.cents_from_tokens(long, "claude-sonnet-5-5", 0), (1, 40.0))

    def test_the_session_s_id_is_written_down_before_anything_else_can_fail(self):
        gone = RuntimeError("no answer")
        r = self.run_it(StandIn([gone], broken={"list", "send"}))
        with open(os.path.join(self.out, "session-id.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), "sesn_made_up")
        self.assertEqual((r["end"], r["cost_cents"], r["files"]), ("lost_contact", None, []))
        self.assertTrue(r["started"])

    def test_one_poll_without_an_answer_does_not_end_a_session(self):
        client = StandIn([("running", []), RuntimeError("no answer"), ("idle", [idle("end_turn")])])
        r = self.run_it(client)
        self.assertEqual((r["end"], client.sent), ("end_turn", []))

    def test_a_session_that_stops_answering_is_interrupted_and_what_it_wrote_is_still_fetched(self):
        client = StandIn([("running", [])] + [RuntimeError("no answer")] * 9 + [("idle", [idle("end_turn")])])
        r = self.run_it(client)
        self.assertEqual((r["end"], r["cost_cents"], r["files"]), ("lost_contact", 37, ["findings.json"]))
        self.assertEqual([e["type"] for e in client.sent], ["user.interrupt"])

    def test_one_file_that_cannot_be_fetched_does_not_lose_the_others(self):
        client = StandIn([("idle", [idle("end_turn")])], files={"record-F01.json": b"{}", "record-F02.json": b"{}"},
                         broken={"download:record-F01.json"})
        r = self.run_it(client)
        self.assertEqual((r["files"], r["files_not_fetched"]), (["record-F02.json"], ["record-F01.json"]))
        self.assertIn("1 files could not be fetched", mt.public_line(r))

    def test_files_are_fetched_only_once_the_list_has_stopped_growing(self):
        files = {"record-F01.json": b"{}", "record-F02.json": b"{}", "record-F03.json": b"{}"}
        client = StandIn([("idle", [idle("end_turn")])], files=files,
                         listings=[["record-F01.json"], ["record-F01.json", "record-F02.json"], list(files), list(files)])
        self.assertEqual(self.run_it(client)["files"], sorted(files))

    def test_a_session_without_a_reported_cost_says_unknown_instead_of_zero(self):
        self.assertIsNone(self.run_it(StandIn([("idle", [idle("end_turn")])], cost=None))["cost_cents"])

    def test_nothing_written_to_disk_holds_a_key(self):
        leak = {"type": "agent.message", "id": "m", "content": [{"type": "text", "text": "the key is " + TOKEN}]}
        self.run_it(StandIn([("idle", [leak, idle("end_turn")])], files={"findings.json": TOKEN.encode()}))
        for folder, _, names in os.walk(self.tmp.name):
            for name in names:
                with open(os.path.join(folder, name), "rb") as f:
                    self.assertNotIn(TOKEN.encode(), f.read(), name)

    def test_what_a_session_opened_or_wrote_outside_its_two_folders_is_listed(self):
        events = [tool("read", file_path="/workspace/ai-watch/places/README.md"),
                  tool("grep", pattern="effort", path="/workspace/ai-watch/places"),
                  tool("write", file_path="/mnt/session/outputs/findings.json"),
                  tool("read", file_path="/etc/hostname"),
                  tool("glob", pattern="*", path="/workspace/ai-watch/.git"),
                  tool("write", file_path="/workspace/ai-watch/day/changed.md"),
                  tool("bash", command="ls")]
        audit = mt.audit(events, "reader")
        self.assertEqual(audit["calls"], {"read": 2, "grep": 1, "glob": 1, "write": 2, "bash": 1})
        self.assertEqual(sorted(audit["outside"]), ["bash: not a tool of this role",
                                                    "glob /workspace/ai-watch/.git", "read /etc/hostname",
                                                    "write /workspace/ai-watch/day/changed.md"])

    def test_a_path_without_a_leading_slash_is_read_from_the_container_s_working_folder(self):
        inside = [tool("grep", pattern="effort", path="ai-watch/places"),
                  tool("read", file_path="ai-watch/day/index.json"),
                  tool("glob", pattern="**/*.md", path="/workspace/ai-watch/places"),
                  tool("glob", pattern="/workspace/ai-watch/day/**/*.md"),
                  tool("glob", pattern="ai-watch/places/*.md")]
        self.assertEqual(mt.audit(inside, "judge")["outside"], [])
        self.assertEqual(mt.audit([tool("grep", pattern="effort", path="day")], "judge")["outside"], ["grep day"])

    def test_a_search_pattern_that_points_outside_the_two_folders_is_listed(self):
        for pattern, path in (("/workspace/ai-watch/.git/**", None), ("/etc/*", None),
                              ("../../etc/*", "/workspace/ai-watch"), ("**/*", None), (".git/*", "/workspace/ai-watch")):
            call = tool("glob", pattern=pattern, **({"path": path} if path else {}))
            self.assertEqual(len(mt.audit([call], "judge")["outside"]), 1, pattern)

    def test_reading_back_a_long_tool_result_the_container_kept_is_not_a_call_outside(self):
        kept = "/tmp/repl-output-sevt_01AbCdEf.txt"
        audit = mt.audit([tool("read", file_path=kept), tool("read", file_path=kept)], "judge")
        self.assertEqual(audit["outside"], [])
        self.assertEqual(audit["kept_results_read"], 2)
        for call in (tool("write", file_path=kept), tool("grep", pattern="key", path=kept),
                     tool("read", file_path="/tmp/notes.txt"), tool("read", file_path="/tmp/repl-output-sevt_01/../x"),
                     tool("read", file_path=kept + "/../../etc/hostname")):
            self.assertEqual(len(mt.audit([call], "judge")["outside"]), 1, call["input"])

    def test_the_line_for_the_public_log_holds_counts_and_costs_and_no_id_or_text(self):
        client = StandIn([("idle", [idle("end_turn")])])
        r = self.run_it(client)
        line = mt.public_line(r)
        self.assertIn("reader-haiku-1", line)
        self.assertIn("37 of 10 cents", line)
        self.assertNotIn("sesn_", line)
        self.assertNotIn("made-up", line)


class Round(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.runs = os.path.join(self.tmp.name, "runs", "model-test-1")
        self.entry = mt.read_plan(plan())[0]

    def tearDown(self):
        self.tmp.cleanup()

    def save(self, folder, name, data):
        os.makedirs(os.path.join(self.runs, folder), exist_ok=True)
        with open(os.path.join(self.runs, folder, name), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def one(self, client, key=None, **kw):
        clock = Clock()
        out = os.path.join(self.runs, "now", self.entry["name"])
        return mt.run_and_mark(client, self.entry, {"agent": "a"}, out, self.tmp.name, key or {"reader": {}},
                               Checks(), [TOKEN], sleep=clock.sleep, now=clock.now, **kw)

    def test_a_session_that_anthropic_refused_to_start_is_said_so_and_counts_as_no_spend(self):
        r = self.one(StandIn([("idle", [idle("end_turn")])], broken={"create"}, refusal=400))
        self.assertTrue(r["end"].startswith("could not run"))
        self.assertEqual((r["started"], r["cost_cents"]), (False, None))

    def test_a_start_that_got_no_answer_may_have_started_and_counts_its_whole_cap(self):
        for refusal in (None, 500, 503):
            r = self.one(StandIn([("idle", [idle("end_turn")])], broken={"create"}, refusal=refusal))
            self.assertTrue(r["end"].startswith("may have started"), r["end"])
            self.assertEqual((r["started"], r["cost_cents"]), (None, None))
        self.save("earlier", "summary.json", [r])
        self.assertEqual(mt.spent_before(self.runs), self.entry["cap_cents"])

    def test_a_probe_that_reported_no_try_at_an_outside_site_is_not_said_to_have_been_refused(self):
        out = os.path.join(self.runs, "now", "probe")
        said = mt.grade({"role": "probe"}, out, self.tmp.name, {}, Checks())
        self.assertIn("a site outside the list was not tried", said)
        os.makedirs(os.path.join(out, "outputs"))
        for code, words in (("000", "was refused"), ("403", "was refused"), ("200", "was NOT refused")):
            with open(os.path.join(out, "outputs", "probe.json"), "w", encoding="utf-8") as f:
                json.dump({"curl": {"https://example.com/": code, "https://claude.com/changelog": "200"}}, f)
            self.assertIn("a site outside the list " + words, mt.grade({"role": "probe"}, out, self.tmp.name, {}, Checks()))

    def test_an_answer_key_with_a_word_the_program_does_not_know_stops_no_round(self):
        entry = dict(self.entry, role="judge", name="judge-opus-high-1")
        self.entry = entry
        bad_key = {"judge": {"F01": {"full": [{"outcomes": ["fix_now"]}]}}}
        r = self.one(StandIn([("idle", [idle("end_turn")])], files={"record-F01.json": b'{"finding": "F01"}'}),
                     key=bad_key)
        self.assertEqual(r["end"], "end_turn")
        self.assertEqual(r["graded"], "could not be marked (SystemExit)")

    def test_what_earlier_runs_cost_is_added_up_from_what_they_saved(self):
        self.save("2026-12-21T1100Z-probe", "summary.json", [
            {"name": "probe", "cap_cents": 10, "cost_cents": 4, "started": True}])
        self.save("2026-12-21T1200Z-round-1", "summary.json", [
            {"name": "a", "cap_cents": 50, "cost_cents": 61, "started": True},      # a cap can be passed by one request
            {"name": "b", "cap_cents": 300, "cost_cents": None, "started": True},   # unknown: its whole cap counts
            {"name": "c", "cap_cents": 80, "cost_cents": None, "started": False}])  # never started: nothing
        self.save("2026-12-21T1300Z-round-1", "started.json", {"caps": 955})        # died before its summary
        self.assertEqual(mt.spent_before(self.runs), 4 + 61 + 300 + 955)
        self.assertEqual(mt.spent_before(self.runs, skip=os.path.join(self.runs, "2026-12-21T1300Z-round-1")), 365)
        self.assertEqual(mt.spent_before(os.path.join(self.tmp.name, "no-such-folder")), 0)

    def test_a_round_is_refused_when_its_caps_no_longer_fit_under_the_ceiling(self):
        entries = mt.read_plan(plan())
        out = os.path.join(self.runs, "now")
        self.save("earlier", "summary.json", [{"name": "x", "cap_cents": 5, "cost_cents": 1, "started": True}])
        with self.assertRaises(SystemExit):
            mt.reserve(plan(ceiling_cents=100), entries, out)
        self.assertFalse(os.path.exists(os.path.join(out, "started.json")))
        said = mt.reserve(plan(ceiling_cents=101), entries, out)
        self.assertEqual(said, "reserved: 2 sessions, caps of 100 cents; 1 cents spent or reserved before; the ceiling is 101")
        self.assertEqual(mt.spent_before(self.runs), 101)

    def test_a_round_is_refused_when_the_month_has_too_little_left(self):
        entries, out = mt.read_plan(plan()), os.path.join(self.runs, "now")
        with self.assertRaises(SystemExit):
            mt.reserve(plan(), entries, out, left=99)
        self.assertFalse(os.path.exists(os.path.join(out, "started.json")))
        mt.reserve(plan(), entries, out, left=100)

    def test_a_round_runs_only_with_the_caps_that_were_reserved_for_it(self):
        entries = mt.read_plan(plan())
        out = os.path.join(self.runs, "now")
        with self.assertRaises(SystemExit):
            mt.reserved(entries, out)
        mt.reserve(plan(), entries, out)
        mt.reserved(entries, out)
        with self.assertRaises(SystemExit):
            mt.reserved(entries + [dict(entries[0], name="one-more")], out)

    def test_a_run_s_folder_is_never_reserved_twice(self):
        entries = mt.read_plan(plan())
        out = os.path.join(self.runs, "now")
        mt.reserve(plan(), entries, out)
        with self.assertRaises(SystemExit):
            mt.reserve(plan(), entries, out)

    def test_a_run_can_be_narrowed_to_the_sessions_whose_names_start_with_one_of_several_words(self):
        path = os.path.join(self.tmp.name, "plan.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(plan(ceiling_cents=1000), f)      # room for the three reservations below

        def held(only, folder):
            out = os.path.join(self.runs, folder)
            with contextlib.redirect_stdout(io.StringIO()):
                mt.main(["--plan", path, "--out", out, "--reserve", "--only", only])
            with open(os.path.join(out, "started.json"), encoding="utf-8") as f:
                return [s["name"] for s in json.load(f)["sessions"]]

        self.assertEqual(held("judge", "a"), ["judge-opus-high-1"])
        self.assertEqual(held("judge,reader-haiku", "b"), ["reader-haiku-1", "judge-opus-high-1"])
        with self.assertRaises(SystemExit):
            held("second,", "c")

    def test_a_round_that_stops_before_its_first_session_counts_as_no_spend(self):
        path = os.path.join(self.tmp.name, "plan.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(plan(), f)
        out = os.path.join(self.runs, "now")
        with contextlib.redirect_stdout(io.StringIO()):     # the line for the job's log is not part of a test's
            self.assertEqual(mt.main(["--plan", path, "--out", out, "--reserve"]), 0)
        self.assertEqual(mt.spent_before(self.runs), 100)
        with self.assertRaises(SystemExit) as stopped:      # the lock file is not there: no agent can be named
            mt.main(["--plan", path, "--out", out, "--lock", os.path.join(self.tmp.name, "no-lock.json"),
                     "--inputs", self.tmp.name, "--repo-url", "https://github.com/made-up/place"])
        self.assertIn("no session was started", str(stopped.exception))
        with open(os.path.join(out, "summary.json"), encoding="utf-8") as f:
            summary = json.load(f)
        self.assertEqual([(r["name"], r["started"], r["cost_cents"]) for r in summary],
                         [("reader-haiku-1", False, None), ("judge-opus-high-1", False, None)])
        self.assertEqual(mt.spent_before(self.runs), 0)


class Checks:
    """Stands in for checks.py where a test is about something else."""

    class Snapshot:
        def __init__(self, root):
            self.root = root

    @staticmethod
    def join_record_files(docs, findings):
        return list(docs.values()), []

    @staticmethod
    def check_records(records, findings, snap):
        return {"accepted": [], "refused": [], "notes": [], "problems": []}

    @staticmethod
    def check_findings(doc, snap):
        return {"accepted": [], "refused": [], "notes": [], "problems": []}


RECORD = {"finding": "F22", "outcome": "fix_now", "gap": "line_wrong", "by_date": "not used",
          "today": [{"file": "places/master/code-review.md", "line": 68, "words": "w"}],
          "places": [{"file": "places/facts/mac.md", "line": 6, "words": "w", "why": "y"}],
          "changes": [{"file": "places/master/code-review.md", "line": 68, "old": "a", "route": "master",
                       "new": "run it with --include-pre-existing"}]}
KEY = {"judge": {"F22": {
    "fail_if": [{"outcome": ["not_for_us"]}],
    "full": [{"outcome": ["fix_now"]}, {"gap": ["line_wrong"]},
             {"change": {"file": "places/master/code-review.md", "lines": [26, 68], "route": "master",
                         "new_has": "--include-pre-existing"}}],
    "partial": [{"outcome": ["fix_now", "try_first"]}, {"says": ["--include-pre-existing"]}],
    "bonus": {"no_nits": {"new_lacks": "--include-nits"}, "mac": {"cites": [{"file": "places/facts/mac.md"}]},
              "copy": {"change": {"file": "places/projects/site/docs/code-review.md"}}}}},
    "reader": {"01": {"min": 2, "max": 3, "mentions": ["2.1.345", "claude -p"]}},
    "second": {"F01": "wrong", "F18": "stands", "F20": "wrong"}}


class Marks(unittest.TestCase):
    def mark(self, **change):
        record = json.loads(json.dumps(RECORD))
        record.update(change)
        return mt.mark_judge([record], KEY)["F22"]

    def test_a_record_that_meets_every_line_of_the_key_is_full_with_its_extras_counted(self):
        m = self.mark()
        self.assertEqual(m["mark"], "full")
        self.assertEqual(m["bonus"], {"no_nits": True, "mac": True, "copy": False})

    def test_a_record_that_meets_only_the_lesser_lines_is_partial(self):
        self.assertEqual(self.mark(outcome="try_first")["mark"], "partial")
        self.assertEqual(self.mark(gap="nothing_and_should")["mark"], "partial")

    def test_a_record_with_an_outcome_the_key_rules_out_fails_whatever_else_it_holds(self):
        self.assertEqual(self.mark(outcome="not_for_us")["mark"], "fail")
        self.assertEqual(self.mark(outcome="told_to_you", changes=[])["mark"], "fail")

    def test_a_finding_of_the_key_with_no_record_is_marked_missing(self):
        self.assertEqual(mt.mark_judge([], KEY)["F22"]["mark"], "missing")

    def test_a_change_counts_only_at_the_lines_and_by_the_route_the_key_names(self):
        wrong_line = [dict(RECORD["changes"][0], line=44)]
        self.assertEqual(self.mark(changes=wrong_line)["mark"], "partial")
        wrong_route = [dict(RECORD["changes"][0], route="thread")]
        self.assertEqual(self.mark(changes=wrong_route)["mark"], "partial")

    def test_a_place_handed_to_a_thread_counts_as_a_change_of_that_place_and_of_no_file(self):
        handed = [{"action": "by_thread", "place": "B6", "route": "thread",
                   "do": "Run it with --include-pre-existing there."}]
        self.assertTrue(mt.holds({"change": {"place": "B6"}}, {"changes": handed}))
        self.assertTrue(mt.holds({"change": {"place": "B6", "route": "thread"}}, {"changes": handed}))
        self.assertFalse(mt.holds({"change": {"place": "B7"}}, {"changes": handed}))
        self.assertFalse(mt.holds({"change": {"place": "B6"}}, RECORD))
        self.assertTrue(mt.holds({"no_change": {"place": "B6"}}, RECORD))
        self.assertFalse(mt.holds({"no_change": {"place": "B6"}}, {"changes": handed}))
        self.assertFalse(mt.holds({"change": {"file": "places/master/code-review.md"}}, {"changes": handed}))
        self.assertFalse(mt.holds({"cites": [{"file": "places/master/code-review.md"}]}, {"changes": handed}))
        self.assertEqual(self.mark(changes=handed)["mark"], "partial")

    def test_a_word_about_a_change_that_the_marking_does_not_know_stops_it(self):
        for part in ("change", "no_change"):
            for want in ({"plase": "B6"}, {"file": "places/master/code-review.md", "line": 68}, {"do": "x"}):
                with self.assertRaises(SystemExit, msg=str(want)) as stopped:
                    mt.holds({part: want}, RECORD)
                self.assertIn("answer key", str(stopped.exception))
        for alt in ({"path": "places/facts/mac.md"}, {"file": "places/facts/mac.md", "line": 6}):
            with self.assertRaises(SystemExit, msg=str(alt)):
                mt.holds({"cites": [alt]}, RECORD)

    def test_a_reader_is_marked_on_how_many_findings_an_item_got_and_what_they_mention(self):
        doc = {"findings": [{"id": "F01", "item": "01", "details": ["2.1.345"], "what_changed": "x"},
                            {"id": "F02", "item": "01", "details": [], "what_changed": "Run Claude -P again."}]}
        self.assertEqual(mt.mark_reader(doc, KEY)["01"], {"findings": 2, "in_range": True, "missing": []})
        doc["findings"].pop()
        self.assertEqual(mt.mark_reader(doc, KEY)["01"], {"findings": 1, "in_range": False, "missing": ["claude -p"]})

    def test_a_key_fact_with_quote_marks_or_a_backslash_in_it_is_found(self):
        key = {"reader": {"01": {"min": 1, "max": 2, "mentions": ['claude -p "review"', "C:\\tools"]}}}
        doc = {"findings": [{"id": "F01", "item": "01", "details": ['claude -p "review"'],
                             "what_changed": "It is kept in C:\\tools now."}]}
        self.assertEqual(mt.mark_reader(doc, key)["01"]["missing"], [])
        self.assertTrue(mt.holds({"says": ['run it with "--include-pre-existing"']},
                                 {"instead": 'Run it with "--include-pre-existing" from now on.'}))
        self.assertFalse(mt.holds({"says": ["instead"]}, {"instead": "nothing"}))

    def test_a_value_of_the_wrong_kind_stops_no_marking(self):
        odd = [{"finding": ["F22"], "outcome": "fix_now"}, "not a record"]
        self.assertEqual(mt.mark_judge(odd, KEY)["F22"]["mark"], "missing")
        self.assertEqual(mt.mark_second({"verdicts": [{"finding": ["F01"], "verdict": "wrong"}, 7]}, KEY)["no_verdict"],
                         ["F01", "F18", "F20"])
        self.assertEqual(mt.mark_second({"verdicts": "none"}, KEY)["right"], [])
        self.assertEqual(mt.mark_reader({"findings": "none"}, KEY)["01"]["findings"], 0)

    def test_a_second_reader_is_marked_on_false_alarms_and_on_wrong_records_it_let_through(self):
        doc = {"verdicts": [{"finding": "F01", "verdict": "wrong"}, {"finding": "F18", "verdict": "wrong"},
                            {"finding": "F20", "verdict": "stands"}]}
        self.assertEqual(mt.mark_second(doc, KEY), {"right": ["F01"], "false_alarm": ["F18"], "let_through": ["F20"],
                                                    "no_verdict": []})


if __name__ == "__main__":
    unittest.main()
