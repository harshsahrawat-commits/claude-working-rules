"""The Mac helper's checks, each named by what must be true. Run: python3 -m unittest mac/test_helper.py"""
import base64
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helper

OLD = "# Claude on this Mac\n\n- **An old rule.**\n"


class TheRuleFile(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.home, self.master = os.path.join(box.name, "home"), os.path.join(box.name, "home", ".claude-master-copy")
        os.makedirs(os.path.join(self.home, ".claude"))
        os.makedirs(self.master)
        self.put(os.path.join(self.master, "local.md"), "rules\n")
        self.path = os.path.join(self.home, ".claude", "CLAUDE.md")
        carried = mock.patch.object(helper, "CARRIED", hashlib.sha256(OLD.encode()).hexdigest())
        carried.start()
        self.addCleanup(carried.stop)

    def put(self, path, text):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def test_the_rules_already_in_local_md_become_the_one_line_and_a_copy_stays(self):
        self.put(self.path, OLD)
        self.assertEqual(helper.one_line(self.home), "switched")
        self.assertEqual(self.read(self.path), helper.ONE_LINE)
        self.assertEqual(self.read(self.path + ".before-local-md"), OLD)
        self.assertEqual(helper.one_line(self.home), "one line")

    def test_the_old_file_copied_back_by_the_owner_stays(self):
        self.put(self.path, OLD)
        helper.one_line(self.home)
        self.put(self.path, OLD)
        self.assertEqual(helper.one_line(self.home), "put back")
        self.assertEqual(self.read(self.path), OLD)

    def test_a_file_with_any_other_text_is_left_alone(self):
        self.put(self.path, OLD + "- **A rule the owner added.**\n")
        self.assertEqual(helper.one_line(self.home), "own text")
        self.assertIn("the owner added", self.read(self.path))

    def test_the_mac_is_never_pointed_at_a_missing_local_md(self):
        os.remove(os.path.join(self.master, "local.md"))
        self.put(self.path, OLD)
        self.assertEqual(helper.one_line(self.home), "no local.md")
        self.put(os.path.join(self.master, "local.md"), "")
        self.assertEqual(helper.one_line(self.home), "no local.md")
        self.assertEqual(self.read(self.path), OLD)

    def test_a_missing_rule_file_gets_the_one_line(self):
        self.assertEqual(helper.one_line(self.home), "switched")
        self.assertEqual(self.read(self.path), helper.ONE_LINE)

    def test_only_settings_that_say_model_or_effort_leave_the_mac(self):
        self.put(os.path.join(self.home, ".claude", "settings.json"), json.dumps({
            "model": "opus", "effortByModel": {"claude-x": "high", "a b": "low"}, "env": {"MODEL_KEY": "secret"},
            "apiKeyHelper": "/x", "modelNote": "words with spaces are not a setting", "permissions": {"allow": ["x"]}}))
        self.assertEqual(helper.settings(self.home), {"model": "opus", "effortByModel.claude-x": "high"})

    def test_a_broken_settings_file_gives_no_settings(self):
        self.put(os.path.join(self.home, ".claude", "settings.json"), "{")
        self.assertEqual(helper.settings(self.home), {})


class TheRun(unittest.TestCase):
    def test_a_master_that_could_not_be_updated_is_said_and_fails_the_run(self):
        for said, code in (("yes", 0), ("no", 1)):
            sent = []
            with mock.patch.object(helper, "one_line", lambda *a: "one line"), \
                    mock.patch.object(helper, "claude_code", lambda *a: "2.1.356"), \
                    mock.patch.object(helper, "send", lambda new: sent.append(new) or "the facts are sent"), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(helper.main(["--updated", said]), code)
            self.assertEqual(sent[0]["rules_updated"], said == "yes")
            self.assertEqual("could not be updated" in out.getvalue(), said == "no")


class TheFacts(unittest.TestCase):
    NEW = {"checked": "2026-12-23", "claude_code": "2.1.356"}

    def send(self, there, put="{}"):
        calls = []

        def run(*command):
            calls.append(command)
            return put if "PUT" in command else there
        with mock.patch.object(helper, "_run", run):
            return helper.send(self.NEW), calls

    def held(self, facts):
        return json.dumps({"sha": "abc", "content": base64.b64encode(json.dumps(facts).encode()).decode()})

    def test_the_same_facts_are_not_sent_twice(self):
        said, calls = self.send(self.held(self.NEW))
        self.assertEqual((said, len(calls)), ("the facts are up to date", 1))

    def test_new_facts_replace_yesterdays(self):
        said, calls = self.send(self.held({"checked": "2026-12-22"}))
        self.assertEqual(said, "the facts are sent")
        self.assertIn("sha=abc", calls[1])

    def test_a_refused_send_is_said(self):
        self.assertEqual(self.send(None, None)[0], "the facts could not be sent")

    def test_a_version_is_read_out_of_the_tools_words(self):
        self.assertEqual(helper._version("2.1.356 (Claude Code)"), "2.1.356")
        self.assertEqual(helper._version(None), "")


if __name__ == "__main__":
    unittest.main()
