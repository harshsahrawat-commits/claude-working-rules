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
jq = a[a.index("--jq") + 1]
body = {"node_id": "N", "mergeable_state": w["state"], "head": {"sha": "abc"}} if "/pulls/" in path \\
       else {"commit": {"committer": {"date": w["written"]}}}
import subprocess
sys.stdout.write(subprocess.run(["jq", "-r", jq], input=json.dumps(body), text=True, capture_output=True).stdout)
"""


class RobotMerge(unittest.TestCase):
    def merge(self, state, minutes=30, auto_merge=False):
        """Runs merge_or_queue against a made-up GitHub; returns the merge calls it made and what it printed."""
        with tempfile.TemporaryDirectory() as d:
            world, gh = os.path.join(d, "world"), os.path.join(d, "gh")
            written = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)
            with open(world, "w") as f:
                json.dump({"state": state, "auto_merge": auto_merge,
                           "written": written.strftime("%Y-%m-%dT%H:%M:%SZ")}, f)
            with open(gh, "w") as f:
                f.write(FAKE)
            os.chmod(gh, 0o755)
            code = "source <(sed -n '/^merge_or_queue()/,/^}/p' \"$1\"); merge_or_queue o/r 5"
            out = subprocess.run(["bash", "-c", code, "x", os.path.join(HERE, "sync.sh")], text=True,
                                 capture_output=True, env={**os.environ, "PATH": d + ":" + os.environ["PATH"], "WORLD": world})
            with open(world + ".log") as f:
                calls = [x for x in f.read().splitlines() if "/merge " in x]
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

    def test_a_copy_written_a_minute_ago_waits_because_its_checks_may_not_have_started(self):
        calls, said = self.merge("clean", minutes=1)
        self.assertEqual(calls, [])
        self.assertIn("waiting", said)

    def test_where_github_waits_for_the_checks_the_robot_does_not_merge_itself(self):
        self.assertEqual(self.merge("clean", auto_merge=True), ([], ""))


if __name__ == "__main__":
    unittest.main()
