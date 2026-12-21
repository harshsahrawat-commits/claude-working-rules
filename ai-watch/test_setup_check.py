#!/usr/bin/env python3
"""Tests for the set-up check, each named by the sentence the check prints.

No test calls the network: every one hands the check a stand-in for the two services that answers what the
test typed in. The keys used here are made-up words, never anything shaped like a real key.
Run:  python3 -m unittest ai-watch/test_setup_check.py
"""

import base64
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("setup_check", os.path.join(HERE, "setup_check.py"))
setup_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup_check)

CLAUDE_KEY = "made-up-claude-key"
GITHUB_KEY = "made-up-github-key"
OWNER = "someone"
MASTER = "someone/the-master"


class Services:
    """Stands in for Anthropic and GitHub. `answers` maps (method, address) to (status, headers, body)."""

    def __init__(self, **changes):
        api = "https://api.anthropic.com"
        hub = "https://api.github.com"
        self.calls = []
        self.answers = {
            ("GET", api + "/v1/models?limit=1"): (200, {"anthropic-workspace-id": "wrkspc_made_up"}, {"data": []}),
            ("GET", api + "/v1/agents?limit=1"): (200, {}, {"data": []}),
            ("GET", api + "/v1/models/claude-haiku-5-5"): (200, {}, {"id": "claude-haiku-5-5"}),
            ("GET", api + "/v1/models/claude-sonnet-5-5"): (200, {}, {"id": "claude-sonnet-5-5"}),
            ("GET", api + "/v1/models/claude-opus-5-5"): (200, {}, {"id": "claude-opus-5-5"}),
            ("GET", hub + "/repos/someone/ai-watch"): (200, {}, {"private": True, "default_branch": "main"}),
            ("GET", hub + "/repos/someone/ai-watch/contents/setup-check.md"): (404, {}, {"message": "Not Found"}),
            ("PUT", hub + "/repos/someone/ai-watch/contents/setup-check.md"): (201, {}, {"content": {}}),
            ("POST", hub + "/repos/someone/the-master/git/blobs"):
                (403, {}, {"message": "Resource not accessible by personal access token"}),
            ("GET", hub + "/user/repos?visibility=private&per_page=100"):
                (200, {}, [{"full_name": "someone/ai-watch"}]),
        }
        for key, value in changes.items():
            method, _, address = key.partition("_")
            match = [k for k in self.answers if k[0] == method and k[1].endswith(address)]
            assert len(match) == 1, (key, match)
            self.answers[match[0]] = value

    def __call__(self, method, address, headers, body=None):
        self.calls.append((method, address, dict(headers), body))
        return self.answers[(method, address)]


def run(services, claude_key=CLAUDE_KEY, github_key=GITHUB_KEY):
    return setup_check.check(claude_key, github_key, OWNER, MASTER, services, now="21 December 2026, 15:30 IST")


def states(result):
    return {line.sentence: line.state for line in result.lines}


class EverythingInPlace(unittest.TestCase):
    def test_with_both_keys_working_every_line_passes_and_the_set_up_is_complete(self):
        result = run(Services())
        self.assertEqual(set(states(result).values()), {"passed"})
        self.assertTrue(result.complete)
        self.assertEqual(result.exit_code, 0)

    def test_the_result_is_saved_in_the_watch_s_private_repository_with_the_workspace_id(self):
        services = Services()
        run(services)
        put = [c for c in services.calls if c[0] == "PUT"][0]
        saved = base64.b64decode(json.loads(put[3])["content"]).decode("utf-8")
        self.assertIn("wrkspc_made_up", saved)
        self.assertIn("21 December 2026, 15:30 IST", saved)

    def test_neither_key_is_ever_printed_or_saved(self):
        services = Services()
        result = run(services)
        put = [c for c in services.calls if c[0] == "PUT"][0]
        saved = base64.b64decode(json.loads(put[3])["content"]).decode("utf-8")
        for text in (result.report(), saved):
            self.assertNotIn(CLAUDE_KEY, text)
            self.assertNotIn(GITHUB_KEY, text)
        self.assertNotIn("wrkspc_made_up", result.report())  # the public log does not name the workspace

    def test_each_key_goes_only_to_its_own_service(self):
        services = Services()
        run(services)
        for method, address, headers, body in services.calls:
            sent = json.dumps(headers) + (body or "")
            if address.startswith("https://api.anthropic.com/"):
                self.assertNotIn(GITHUB_KEY, sent)
            else:
                self.assertTrue(address.startswith("https://api.github.com/"))
                self.assertNotIn(CLAUDE_KEY, sent)


class NotSetUpYet(unittest.TestCase):
    def test_the_github_key_is_read_from_the_name_the_owner_stored_it_under(self):
        # The owner stored it as AI_WATCG_GITHUB_TOKEN and asked to keep that name (21 December 2026).
        claude_key, github_key = setup_check.keys_from(
            {"AI_WATCH_ANTHROPIC_API_KEY": " made-up-claude ", "AI_WATCG_GITHUB_TOKEN": "made-up-github\n"})
        self.assertEqual((claude_key, github_key), ("made-up-claude", "made-up-github"))
        self.assertEqual(setup_check.keys_from({"AI_WATCH_GITHUB_TOKEN": "made-up-github"}), ("", ""))

    def test_with_no_key_stored_both_lines_say_waiting_and_nothing_is_called(self):
        services = Services()
        result = run(services, claude_key="", github_key="")
        self.assertEqual(states(result)["The Claude key is stored in the master as AI_WATCH_ANTHROPIC_API_KEY."], "waiting")
        self.assertEqual(states(result)["The GitHub key is stored in the master as AI_WATCG_GITHUB_TOKEN."], "waiting")
        self.assertEqual(services.calls, [])
        self.assertFalse(result.complete)
        self.assertEqual(result.exit_code, 0)  # waiting is not a failure

    def test_with_only_the_claude_key_stored_its_lines_pass_and_the_github_line_waits(self):
        result = run(Services(), github_key="")
        self.assertEqual(states(result)["Anthropic accepts the Claude key."], "passed")
        self.assertEqual(states(result)["The GitHub key is stored in the master as AI_WATCG_GITHUB_TOKEN."], "waiting")
        self.assertFalse(result.complete)
        self.assertEqual(result.exit_code, 0)


class AKeyThatDoesNotWork(unittest.TestCase):
    def test_a_claude_key_anthropic_refuses_fails_with_the_status_and_the_kind_of_error(self):
        refused = (401, {}, {"type": "error", "error": {"type": "authentication_error", "message": "no"}})
        result = run(Services(**{"GET_/v1/models?limit=1": refused}))
        line = [l for l in result.lines if l.sentence == "Anthropic accepts the Claude key."][0]
        self.assertEqual(line.state, "failed")
        self.assertIn("401", line.fact)
        self.assertIn("authentication_error", line.fact)
        self.assertEqual(result.exit_code, 1)

    def test_a_missing_model_is_named(self):
        gone = (404, {}, {"type": "error", "error": {"type": "not_found_error", "message": "no"}})
        result = run(Services(**{"GET_/v1/models/claude-sonnet-5-5": gone}))
        line = [l for l in result.lines if l.sentence.startswith("The three models")][0]
        self.assertEqual(line.state, "failed")
        self.assertIn("claude-sonnet-5-5", line.fact)

    def test_a_watch_repository_that_is_public_fails(self):
        public = (200, {}, {"private": False, "default_branch": "main"})
        result = run(Services(**{"GET_/repos/someone/ai-watch": public}))
        self.assertEqual(states(result)["The GitHub key opens the watch's repository, and it is private."], "failed")
        self.assertEqual(result.exit_code, 1)

    def test_a_github_key_that_cannot_write_to_the_watch_s_repository_fails(self):
        refused = (403, {}, {"message": "Resource not accessible by personal access token"})
        result = run(Services(**{"PUT_/repos/someone/ai-watch/contents/setup-check.md": refused}))
        self.assertEqual(states(result)["The GitHub key can write to the watch's repository."], "failed")

    def test_a_github_key_that_can_write_to_the_master_fails(self):
        result = run(Services(**{"POST_/repos/someone/the-master/git/blobs": (201, {}, {"sha": "abc"})}))
        self.assertEqual(states(result)["The GitHub key cannot write to the master."], "failed")
        self.assertEqual(result.exit_code, 1)

    def test_a_github_key_that_opens_a_second_private_repository_fails_with_the_count_only(self):
        two = (200, {}, [{"full_name": "someone/ai-watch"}, {"full_name": "someone/a-private-product"}])
        result = run(Services(**{"GET_/user/repos?visibility=private&per_page=100": two}))
        line = [l for l in result.lines if l.sentence == "The GitHub key opens no other private repository."][0]
        self.assertEqual(line.state, "failed")
        self.assertIn("2", line.fact)
        self.assertNotIn("a-private-product", result.report())  # a private repository's name stays out of the log

    def test_an_existing_result_file_is_replaced_not_refused(self):
        there = (200, {}, {"sha": "old-sha"})
        services = Services(**{"GET_/repos/someone/ai-watch/contents/setup-check.md": there})
        services.answers[("PUT", "https://api.github.com/repos/someone/ai-watch/contents/setup-check.md")] = (200, {}, {})
        result = run(services)
        put = [c for c in services.calls if c[0] == "PUT"][0]
        self.assertEqual(json.loads(put[3])["sha"], "old-sha")
        self.assertTrue(result.complete)


class WhenAServiceDoesNotAnswer(unittest.TestCase):
    def test_a_service_that_cannot_be_reached_fails_that_line_and_the_run_goes_on(self):
        def services(method, address, headers, body=None):
            if "anthropic" in address:
                raise OSError("could not connect")
            return Services()(method, address, headers, body)
        result = run(services)
        self.assertEqual(states(result)["Anthropic accepts the Claude key."], "failed")
        self.assertEqual(states(result)["The GitHub key can write to the watch's repository."], "passed")
        self.assertEqual(result.exit_code, 1)


if __name__ == "__main__":
    unittest.main()
