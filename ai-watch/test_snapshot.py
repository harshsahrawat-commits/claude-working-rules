"""Tests of snapshot.py: the day's places/ folder is whole and says which places are files of it."""
import json
import os
import shutil
import tempfile
import unittest
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("snapshot", os.path.join(HERE, "snapshot.py"))
snapshot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snapshot)

INVENTORY = "".join(f"### {i}. A place\n\nWords.\n\n" for i in sorted(snapshot.WHOLE) + ["B7", "C3"])


def put(root, rel, text="line one\n"):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.master = os.path.join(self.tmp, "master")
        self.kept = os.path.join(self.tmp, "kept")
        self.out = os.path.join(self.tmp, "places")
        for src, _ in snapshot.FROM_MASTER:
            put(self.master, src, f"master {src}\n")
        put(self.master, "projects/rahat-app/CLAUDE.md", "rahat rules\n")
        put(self.kept, "facts/inventory.md", INVENTORY)
        put(self.kept, "facts/mac.md", "mac facts\n")
        put(self.kept, "projects/bAIyo2/CLAUDE.md", "baiyo rules\n")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def read(self, rel):
        with open(os.path.join(self.out, rel), encoding="utf-8") as f:
            return f.read()

    def test_a_whole_snapshot_holds_the_masters_files_and_the_kept_ones(self):
        snapshot.build(self.master, self.kept, self.out, "2026-12-22")
        self.assertEqual(self.read("master/working-rules.md"), "master working-rules.md\n")
        self.assertEqual(self.read("mac/CLAUDE.md"), "master mac/CLAUDE.md\n")
        self.assertEqual(self.read("projects/rahat-app/CLAUDE.md"), "rahat rules\n")
        self.assertEqual(self.read("projects/bAIyo2/CLAUDE.md"), "baiyo rules\n")
        self.assertIn("2026-12-22", self.read("README.md"))

    def test_the_read_me_shows_a_whole_path_that_is_a_file_of_the_snapshot(self):
        snapshot.build(self.master, self.kept, self.out, "2026-12-22")
        self.assertIn("`places/master/working-rules.md`", self.read("README.md"))

    def test_the_list_of_whole_files_comes_from_the_fixed_table(self):
        put(self.kept, "facts/whole-files.json", json.dumps({"Z9": ["places/x.md"]}))
        snapshot.build(self.master, self.kept, self.out, "2026-12-22")
        self.assertEqual(json.loads(self.read("facts/whole-files.json")), snapshot.WHOLE)

    def test_a_kept_file_never_replaces_the_masters_own(self):
        put(self.kept, "master/working-rules.md", "an old copy\n")
        put(self.kept, "projects/rahat-app/CLAUDE.md", "an old copy\n")
        snapshot.build(self.master, self.kept, self.out, "2026-12-22")
        self.assertEqual(self.read("master/working-rules.md"), "master working-rules.md\n")
        self.assertEqual(self.read("projects/rahat-app/CLAUDE.md"), "rahat rules\n")

    def test_a_missing_rule_file_stops_the_day(self):
        os.remove(os.path.join(self.master, "code-review.md"))
        with self.assertRaisesRegex(snapshot.Broken, "code-review.md"):
            snapshot.build(self.master, self.kept, self.out, "2026-12-22")

    def test_a_rule_file_gone_from_the_master_is_not_filled_in_from_a_kept_copy(self):
        os.remove(os.path.join(self.master, "project-setup.md"))
        put(self.kept, "master/project-setup.md", "an old copy\n")
        with self.assertRaisesRegex(snapshot.Broken, "project-setup.md"):
            snapshot.build(self.master, self.kept, self.out, "2026-12-22")

    def test_an_empty_rule_file_stops_the_day(self):
        put(self.master, "mac/CLAUDE.md", "")
        with self.assertRaisesRegex(snapshot.Broken, "mac/CLAUDE.md"):
            snapshot.build(self.master, self.kept, self.out, "2026-12-22")

    def test_an_inventory_without_a_tabled_place_stops_the_day(self):
        put(self.kept, "facts/inventory.md", INVENTORY.replace("### F1.", "### F9."))
        with self.assertRaisesRegex(snapshot.Broken, "F1"):
            snapshot.build(self.master, self.kept, self.out, "2026-12-22")

    def test_a_missing_kept_folder_stops_the_day(self):
        shutil.rmtree(self.kept)
        with self.assertRaisesRegex(snapshot.Broken, "kept folder"):
            snapshot.build(self.master, self.kept, self.out, "2026-12-22")

    def test_the_command_says_stopped_and_exits_two(self):
        shutil.rmtree(self.kept)
        self.assertEqual(snapshot.main(["--master", self.master, "--kept", self.kept, "--out", self.out]), 2)


if __name__ == "__main__":
    unittest.main()
