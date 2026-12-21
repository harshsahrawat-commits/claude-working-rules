"""Tests of save.sh, which pushes a job's results into the private repository, on scratch repositories.

Nothing here reaches GitHub: "GitHub" is a bare repository in a temporary folder.
Run: python3 -m unittest ai-watch/test_save.py
"""
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "save.sh")
ME = ["-c", "user.name=made-up", "-c", "user.email=made-up@example.com"]


def git(where, *args):
    done = subprocess.run(["git", "-C", where, *ME, *args], capture_output=True, text=True)
    if done.returncode:
        raise AssertionError(f"git {' '.join(args)}: {done.stderr}")
    return done.stdout.strip()


class Save(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.remote = os.path.join(self.tmp.name, "github.git")
        subprocess.run(["git", "init", "--quiet", "--bare", "--initial-branch=main", self.remote], check=True)
        self.job = self.clone("job")
        self.write(self.job, "README.md", "the private repository")
        git(self.job, "add", "README.md")
        git(self.job, "commit", "--quiet", "-m", "first")
        git(self.job, "push", "--quiet", "origin", "HEAD:main")
        self.other = self.clone("other")

    def tearDown(self):
        self.tmp.cleanup()

    def clone(self, name):
        where = os.path.join(self.tmp.name, name)
        subprocess.run(["git", "clone", "--quiet", self.remote, where], check=True, capture_output=True)
        return where

    def write(self, where, name, text):
        os.makedirs(os.path.dirname(os.path.join(where, name)), exist_ok=True)
        with open(os.path.join(where, name), "w", encoding="utf-8") as f:
            f.write(text)

    def save(self, *more):
        done = subprocess.run(["bash", SCRIPT, self.job, "what the sessions wrote", *more], capture_output=True,
                              text=True, env=dict(os.environ, SAVE_PAUSE_SECONDS="0"))
        return done.returncode, done.stdout.strip()

    def on_github(self, branch="main"):
        return git(self.remote, "ls-tree", "-r", "--name-only", branch).split()

    def refuse_main(self):
        hook = os.path.join(self.remote, "hooks", "pre-receive")
        with open(hook, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\nwhile read old new ref; do [ "$ref" = refs/heads/main ] && exit 1; done\nexit 0\n')
        os.chmod(hook, 0o755)

    def test_with_nothing_staged_it_says_so_and_makes_no_commit(self):
        before = git(self.job, "rev-parse", "HEAD")
        self.assertEqual(self.save(), (0, "saved: nothing to save"))
        self.assertEqual(git(self.job, "rev-parse", "HEAD"), before)

    def test_staged_files_reach_main(self):
        self.write(self.job, "runs/now/summary.json", "[]")
        self.write(self.job, "runs/now/started.json", "{}")
        git(self.job, "add", "runs")
        self.assertEqual(self.save(), (0, "saved: 2 files"))
        self.assertEqual(self.on_github(), ["README.md", "runs/now/started.json", "runs/now/summary.json"])

    def test_results_are_saved_on_top_of_what_another_job_pushed_in_between(self):
        self.write(self.other, "control/claude-lock.json", "{}")
        git(self.other, "add", "control")
        git(self.other, "commit", "--quiet", "-m", "another job")
        git(self.other, "push", "--quiet", "origin", "HEAD:main")
        self.write(self.job, "runs/now/summary.json", "[]")
        git(self.job, "add", "runs")
        self.assertEqual(self.save(), (0, "saved: 1 files"))
        self.assertEqual(self.on_github(), ["README.md", "control/claude-lock.json", "runs/now/summary.json"])

    def test_files_left_unstaged_in_the_checkout_do_not_stop_the_save(self):
        self.write(self.other, "control/claude-lock.json", "{}")
        git(self.other, "add", "control")
        git(self.other, "commit", "--quiet", "-m", "another job")
        git(self.other, "push", "--quiet", "origin", "HEAD:main")
        self.write(self.job, "README.md", "changed and not staged")
        self.write(self.job, "runs/now/not-staged.txt", "left alone")
        self.write(self.job, "runs/now/summary.json", "[]")
        git(self.job, "add", "runs/now/summary.json")
        self.assertEqual(self.save(), (0, "saved: 1 files"))
        self.assertEqual(self.on_github(), ["README.md", "control/claude-lock.json", "runs/now/summary.json"])
        self.assertEqual(git(self.remote, "show", "main:README.md"), "the private repository")
        with open(os.path.join(self.job, "README.md"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "changed and not staged")

    def test_when_main_refuses_three_times_the_results_go_to_the_spare_branch(self):
        self.refuse_main()
        self.write(self.job, "runs/now/summary.json", "[]")
        git(self.job, "add", "runs")
        self.assertEqual(self.save("results/now"),
                         (0, "saved on a spare branch, because main refused it three times"))
        self.assertEqual(self.on_github("results/now"), ["README.md", "runs/now/summary.json"])
        self.assertEqual(self.on_github(), ["README.md"])

    def test_when_main_refuses_and_no_spare_branch_is_named_it_fails(self):
        self.refuse_main()
        self.write(self.job, "runs/now/started.json", "{}")
        git(self.job, "add", "runs")
        self.assertEqual(self.save(), (1, "saved: FAILED, the commit reached GitHub nowhere"))
        self.assertEqual(self.on_github(), ["README.md"])


if __name__ == "__main__":
    unittest.main()
