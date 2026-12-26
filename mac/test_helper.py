"""The Mac helper's checks, each named by what must be true. Run: python3 -m unittest mac/test_helper.py"""
import contextlib
import hashlib
import io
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

    def test_the_old_file_moved_back_by_the_owner_stays(self):
        self.put(self.path, OLD)
        helper.one_line(self.home)
        os.replace(self.path + ".before-local-md", self.path)
        self.assertEqual(helper.one_line(self.home), "put back")
        self.assertEqual(self.read(self.path), OLD)

    def test_a_switch_that_failed_halfway_is_tried_again_the_next_night(self):
        self.put(self.path, OLD)

        def refused(path, mode="r", **more):
            if path == self.path and mode == "w":
                raise PermissionError(path)
            return open(path, mode, **more)
        with mock.patch.object(helper, "open", refused, create=True), self.assertRaises(PermissionError):
            helper.one_line(self.home)
        self.assertEqual(self.read(self.path), OLD)
        self.assertEqual(helper.one_line(self.home), "switched")
        self.assertEqual(self.read(self.path + ".before-local-md"), OLD)

    def test_a_mac_that_stopped_right_after_the_switch_still_lets_the_owner_put_the_file_back(self):
        self.put(self.path, helper.ONE_LINE)
        self.assertEqual(helper.one_line(self.home), "one line")
        self.put(self.path, OLD)
        self.assertEqual(helper.one_line(self.home), "put back")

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


class TheRun(unittest.TestCase):
    def test_a_master_that_could_not_be_updated_is_said_and_fails_the_run(self):
        for said, code in (("yes", 0), ("no", 1)):
            with mock.patch.object(helper, "one_line", lambda *a: "one line"), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(helper.main(["--updated", said]), code)
            self.assertEqual("could not be updated" in out.getvalue(), said == "no")

    def test_rules_that_do_not_come_from_local_md_fail_the_run(self):
        for found, code in (("switched", 0), ("put back", 0), ("own text", 1), ("no local.md", 1)):
            with mock.patch.object(helper, "one_line", lambda *a: found), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(helper.main(["--updated", "yes"]), code, found)
            self.assertIn(found, out.getvalue())


if __name__ == "__main__":
    unittest.main()
