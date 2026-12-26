"""When the robot may merge a rules copy itself, where GitHub does not wait for the checks (issue 8)."""
import datetime, json, os, subprocess, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = """#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]; w = json.load(open(os.environ["WORLD"]))
open(os.environ["WORLD"] + ".log", "a").write(" ".join(a) + "\\n")
path = next(x for x in a[1:] if x.startswith("repos/") or x == "graphql")
if path == "graphql": sys.exit(0 if w["auto_merge"] else 1)
if path.endswith("/merge"): sys.exit(0)
if path.endswith("/update-branch"): sys.exit(0)
jq = a[a.index("--jq") + 1]
if "/commits/" in path and not w["written"]: sys.exit(1)
body = {"node_id": "N", "mergeable_state": w["state"], "head": {"sha": "abc"}} if "/pulls/" in path \\
       else {"commit": {"committer": {"date": w["written"]}}}
import subprocess
sys.stdout.write(subprocess.run(["jq", "-r", jq], input=json.dumps(body), text=True, capture_output=True).stdout)
"""


class RobotMerge(unittest.TestCase):
    def merge(self, state, minutes=30, auto_merge=False, first="merge_or_queue", dated=True, wanted="/merge "):
        """Runs one of the robot's functions against a made-up GitHub; returns the calls wanted and what it printed."""
        with tempfile.TemporaryDirectory() as d:
            world, gh = os.path.join(d, "world"), os.path.join(d, "gh")
            written = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)
            with open(world, "w") as f:
                json.dump({"state": state, "auto_merge": auto_merge,
                           "written": written.strftime("%Y-%m-%dT%H:%M:%SZ") if dated else ""}, f)
            with open(gh, "w") as f:
                f.write(FAKE)
            os.chmod(gh, 0o755)
            code = "eval \"$(sed -n '/^merge_or_queue()/,/^}/p;/^next_round()/,/^}/p' \"$1\")\"; " + first + " o/r 5"
            out = subprocess.run(["bash", "-c", code, "x", os.path.join(HERE, "sync.sh")], text=True,
                                 capture_output=True, env={**os.environ, "PATH": d + ":" + os.environ["PATH"], "WORLD": world})
            with open(world + ".log") as f:
                calls = [x for x in f.read().splitlines() if wanted in x + " "]
            return calls, out.stdout

    def test_a_copy_whose_checks_passed_is_merged_at_exactly_that_commit(self):
        calls, _ = self.merge("clean")
        self.assertEqual(len(calls), 1)
        self.assertIn("sha=abc", calls[0])

    def test_a_copy_whose_checks_are_running_or_failed_waits(self):
        for state in ("unstable", "blocked", "unknown", "dirty", "behind"):
            calls, said = self.merge(state)
            self.assertEqual(calls, [], state)
            self.assertIn("waiting", said)

    def test_a_copy_waits_its_first_ten_minutes_because_its_checks_may_not_have_started(self):
        for minutes in (1, 9):
            calls, said = self.merge("clean", minutes=minutes)
            self.assertEqual(calls, [], minutes)
            self.assertIn("waiting", said)
        self.assertEqual(len(self.merge("clean", minutes=11)[0]), 1)

    def test_a_copy_whose_age_cannot_be_read_waits(self):
        calls, said = self.merge("clean", dated=False)
        self.assertEqual(calls, [])
        self.assertIn("waiting", said)

    def test_a_waiting_copy_gets_no_new_commit_that_would_start_its_ten_minutes_again(self):
        for state, new_commits in (("clean", 0), ("unstable", 0), ("behind", 1)):
            calls, _ = self.merge(state, first="next_round", wanted="/update-branch ")
            self.assertEqual(len(calls), new_commits, state)
        self.assertEqual(len(self.merge("clean", first="next_round")[0]), 1)

    def test_a_copy_whose_check_failed_is_tried_again_on_the_project_as_it_is_now_after_an_hour(self):
        for state in ("unstable", "blocked"):
            for minutes, new_commits in ((59, 0), (61, 1)):
                calls, _ = self.merge(state, minutes=minutes, first="next_round", wanted="/update-branch ")
                self.assertEqual(len(calls), new_commits, (state, minutes))

    def test_where_github_merges_the_copy_it_is_kept_up_to_date_with_the_project(self):
        calls, _ = self.merge("blocked", auto_merge=True, first="next_round", wanted="/update-branch ")
        self.assertEqual(len(calls), 1)

    def test_a_dry_run_changes_nothing_on_a_waiting_copy(self):
        with open(os.path.join(HERE, "sync.sh")) as f:
            waiting = f.read().split("# This copy is already waiting", 1)[1].split("continue", 1)[0]
        self.assertIn('[ "${DRY_RUN:-}" = 1 ] || next_round "$r" "$pr"', waiting)

    def test_where_github_waits_for_the_checks_the_robot_does_not_merge_itself(self):
        self.assertEqual(self.merge("clean", auto_merge=True), ([], ""))


if __name__ == "__main__":
    unittest.main()
