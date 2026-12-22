"""Tests of the wait while a project has a database change ready (migration_wait.py). Nothing here reaches GitHub.
Run: python3 -m unittest ai-watch/test_migration_wait.py
"""
import contextlib
import importlib.util
import io
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("migration_wait", os.path.join(HERE, "migration_wait.py"))
mw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mw)

REPO = "owner/school"
NEW = {"filename": "supabase/migrations/20261222090000_add_house.sql", "status": "added"}
SCREEN = {"filename": "src/app/page.tsx", "status": "modified"}
BOT = {"login": "github-actions[bot]"}


def pull(number=7, draft=False, base="main", head=REPO):
    return {"number": number, "draft": draft, "base": {"ref": base}, "head": {"repo": {"full_name": head} if head else None}}


def github(pulls=(), files=None, comments=None, default="main"):
    """A stand-in for GitHub's answers, page by page as GitHub gives them."""
    def get(path):
        base, _, query = path.partition("?")
        page = int(dict(q.split("=") for q in query.split("&") if q).get("page", 1)) if query else 1
        if base == f"repos/{REPO}":
            return {"default_branch": default}
        if base == f"repos/{REPO}/pulls":
            whole = list(pulls)
        elif base.endswith("/files"):
            whole = (files or {}).get(int(base.split("/")[-2]), [])
        elif base.endswith("/comments"):
            whole = (comments or {}).get(int(base.split("/")[-2]), [])
        else:
            raise AssertionError(path)
        return whole[(page - 1) * 100:page * 100]
    return get


class Wait(unittest.TestCase):
    def waits(self, **how):
        return mw.waits(REPO, github(**how))

    def test_nothing_waits_when_no_pull_request_is_open(self):
        self.assertEqual(self.waits(), [])

    def test_a_change_to_a_screen_never_holds_the_watch(self):
        self.assertEqual(self.waits(pulls=[pull()], files={7: [SCREEN]}), [])

    def test_a_pull_request_that_adds_a_migration_holds_the_watch(self):
        self.assertEqual(self.waits(pulls=[pull()], files={7: [SCREEN, NEW]}), ["a migration is open and not a draft"])

    def test_a_draft_that_adds_a_migration_does_not_hold_it(self):
        self.assertEqual(self.waits(pulls=[pull(draft=True)], files={7: [NEW]}), [])

    def test_a_draft_whose_push_to_production_began_holds_it(self):
        for words in ("Promote migration: `20261222090000_add_house.sql` is live", "Promote migration pushed it",
                      "Promote migration failed during the push"):
            self.assertEqual(self.waits(pulls=[pull(draft=True)], files={7: [NEW]},
                                        comments={7: [{"user": BOT, "body": words}]}),
                             ["a migration's push began and its pull request has not merged"], words)

    def test_another_persons_comment_never_counts_as_a_push(self):
        said = [{"user": {"login": "stranger"}, "body": "Promote migration pushed it"}, {"user": None, "body": None}]
        self.assertEqual(self.waits(pulls=[pull(draft=True)], files={7: [NEW]}, comments={7: said}), [])

    def test_a_dry_run_or_a_stop_does_not_count_as_a_push(self):
        said = [{"user": BOT, "body": "Promote migration, dry run only"}, {"user": BOT, "body": "Promote migration stopped"}]
        self.assertEqual(self.waits(pulls=[pull(draft=True)], files={7: [NEW]}, comments={7: said}), [])

    def test_an_outsiders_copy_or_a_pull_request_into_another_branch_never_holds_it(self):
        for one in (pull(head="stranger/school"), pull(head=None), pull(base="old")):
            self.assertEqual(self.waits(pulls=[one], files={7: [NEW]}), [])

    def test_a_migration_moved_away_from_its_folder_counts(self):
        moved = {"filename": "old/x.sql", "previous_filename": NEW["filename"], "status": "renamed"}
        self.assertEqual(len(self.waits(pulls=[pull()], files={7: [moved]})), 1)

    def test_the_101st_pull_request_and_the_101st_file_are_read_too(self):
        many = [pull(n) for n in range(1, 102)]
        self.assertEqual(len(self.waits(pulls=many, files={101: [SCREEN] * 100 + [NEW]})), 1)


class Program(unittest.TestCase):
    def run_it(self, get):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = mw.main(["--repos", REPO], get=get)
        return code, out.getvalue()

    def test_clear_is_exit_0_and_waiting_is_exit_3(self):
        self.assertEqual(self.run_it(github())[0], 0)
        self.assertEqual(self.run_it(github(pulls=[pull()], files={7: [NEW]}))[0], 3)

    def test_a_project_that_cannot_be_read_holds_the_watch(self):
        def broken(path):
            raise RuntimeError("no")
        self.assertEqual(self.run_it(broken)[0], 3)
        self.assertEqual(self.run_it(lambda path: {"message": "Not Found"})[0], 3)
        self.assertEqual(self.run_it(lambda path: None)[0], 3)

    def test_the_public_log_names_no_repository_and_no_migration(self):
        said = self.run_it(github(pulls=[pull()], files={7: [NEW]}))[1]
        self.assertNotIn("school", said)
        self.assertNotIn("add_house", said)

    def test_with_no_project_named_it_looks_at_every_project_the_robot_copies_into(self):
        def get(path):
            if path.startswith("installation/repositories"):
                return {"repositories": [{"full_name": "owner/joined"}, {"full_name": "owner/not-joined"},
                                         {"full_name": "owner/put-away", "archived": True}]}
            if path == "repos/owner/joined/contents/docs/working-rules.md":
                return {"name": "working-rules.md"}
            raise mw.NotThere("no")
        repos = mw.joined(get)
        self.assertIn("owner/joined", repos)
        self.assertFalse({"owner/not-joined", "owner/put-away"} & set(repos))
        self.assertGreater(len(repos), 1)

    def test_when_the_list_of_projects_cannot_be_read_it_waits(self):
        def broken(path):
            raise RuntimeError("no")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(mw.main([], get=broken), 3)


if __name__ == "__main__":
    unittest.main()
