#!/usr/bin/env python3
"""Tests for the public check. Run: python3 -m unittest scripts/test_public_check.py

Every private-looking example is glued together at run time (j(...)), so this file itself passes the
check that runs over the whole repository.
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import public_check as pc  # noqa: E402


def j(*parts):
    return "".join(parts)


PRINTS = pc.load_fingerprints([])


def check(text, prints=PRINTS):
    return pc.check_text(text, prints)


class SecretsLeaveTheWholeFileOut(unittest.TestCase):
    def assertFileOut(self, line):
        status, cleaned, findings = check("# Rules\n\nsome rule\n" + line + "\nlast line\n")
        self.assertEqual(status, "file-left-out", line)
        self.assertIsNone(cleaned)
        self.assertEqual(findings[0]["line"], 4)

    def test_an_anthropic_key_leaves_the_file_out(self):
        self.assertFileOut(j("export KEY=sk", "-ant-", "api03-", "Zx9QwErTy", "UiOpAsDfG", "hJkL12345", "67890"))

    def test_a_github_token_leaves_the_file_out(self):
        self.assertFileOut(j("token: gh", "p_", "A1b2C3d4E5f6", "G7h8I9j0K1l2", "M3n4O5p6Q7r8"))

    def test_a_private_key_block_leaves_the_file_out(self):
        self.assertFileOut(j("-----BEGIN ", "RSA PRIVATE", " KEY-----"))

    def test_a_database_address_with_a_real_password_leaves_the_file_out(self):
        self.assertFileOut(j("postgres://app:", "Tr0ub4dor", "Zq", "@", "db.host.com:5432/x"))

    def test_a_password_assigned_in_a_line_leaves_the_file_out(self):
        self.assertFileOut(j("PGPASSWORD=", "hT7", "kq92LmZpX4"))

    def test_a_long_random_token_leaves_the_file_out(self):
        self.assertFileOut(j("value ", "q8Rz", "T2vLx9", "PmW4nB7cYk3Hd", "S6fJg1QaEu5Vo"))

    def test_the_report_never_contains_the_secret(self):
        secret = j("sk", "-ant-", "api03-", "Zx9QwErTy", "UiOpAsDfG", "hJkL12345", "67890")
        with tempfile.TemporaryDirectory() as d:
            src, rep, out = os.path.join(d, "a.md"), os.path.join(d, "r.json"), os.path.join(d, "o.md")
            with open(src, "w") as f:
                f.write("line\n" + secret + "\n")
            code = pc.main([src, "--name", "projects/x/CLAUDE.md", "--report", rep, "--out", out])
            self.assertEqual(code, 2)
            self.assertFalse(os.path.exists(out))
            with open(rep) as f:
                self.assertNotIn(secret[:12], f.read())


class SafeTextStays(unittest.TestCase):
    def assertClean(self, line):
        status, cleaned, findings = check(line)
        self.assertEqual(status, "clean", "%s -> %s" % (line, findings))
        self.assertEqual(cleaned, line)

    def test_a_pinned_commit_id_stays(self):
        self.assertClean("uses: actions/checkout@fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09 # v5.1.0")

    def test_the_local_database_default_password_stays(self):
        self.assertClean("postgresql://postgres:postgres@127.0.0.1:54322/postgres")

    def test_a_placeholder_secret_stays(self):
        self.assertClean("GH_TOKEN: ${{ steps.app.outputs.token }}")
        self.assertClean("ANTHROPIC_API_KEY=<your key here>")

    def test_naming_a_secret_without_its_value_stays(self):
        self.assertClean("A command that reads `DATABASE_URL`, `PGPASSWORD` or `SUPABASE_SECRET_KEY` prints only its length.")

    def test_made_up_test_addresses_and_the_commit_trailer_stay(self):
        self.assertClean("Sign in as `principal@dev-school.test` or `someone@example.com`.")
        self.assertClean("Co-Authored-By: Claude <noreply@anthropic.com>")

    def test_the_owners_name_and_handle_stay(self):
        self.assertClean("## Check before asking (Harsh, 2 Dec 2026)")
        self.assertClean("Assign it to harshsahrawat-commits.")

    def test_a_generic_home_path_and_env_file_stay(self):
        self.assertClean("Read ~/.claude/CLAUDE.md and ~/.claude/projects/*/memory/ on the Mac.")
        self.assertClean("Create a git-ignored `.env.local` and copy ~/rahat-ci-runner.")

    def test_a_long_web_address_stays(self):
        self.assertClean("See https://example.org/web_material/CurriculumMain27/SecPart1/Art_SecP1IX_2026-27.pdf")

    def test_dates_and_migration_names_stay(self):
        self.assertClean("See `20260920120000_service_role_reads_guardian_links.sql` (7 December 2026, 07:45).")

    def test_everyday_words_about_schools_stay(self):
        self.assertClean("Each School set-up page opens for the admin; a parent sees their child's attendance.")


class PrivateLinesAreLeftOut(unittest.TestCase):
    def assertLineOut(self, line, reason):
        status, cleaned, findings = check("keep this\n" + line + "\nkeep that")
        self.assertEqual(status, "lines-left-out", line)
        self.assertEqual(findings, [{"line": 2, "reason": reason}])
        self.assertEqual(cleaned, "keep this\n<!-- line 2 left out by the public check: %s -->\nkeep that" % reason)
        self.assertNotIn(line, cleaned)

    def test_a_mac_user_folder_is_a_private_path(self):
        self.assertLineOut(j("Logs are in /Us", "ers/somebody/Library/Logs."), "private path")

    def test_a_real_email_address_is_left_out(self):
        self.assertLineOut(j("Write to someone", "@", "gmail.com for access."), "email address")

    def test_an_indian_mobile_number_is_left_out(self):
        self.assertLineOut(j("Ring 98", "765", "43210 if it fails."), "phone number")

    def test_a_named_person_is_left_out(self):
        self.assertLineOut(j("Ask M", "rs Ra", "o before changing the timetable."), "person's name")

    def test_a_named_child_is_childrens_data(self):
        self.assertLineOut(j("Aa", "rav is a student in 4-A."), "children's data")

    def test_a_date_of_birth_is_childrens_data(self):
        self.assertLineOut(j("Date of b", "irth: 12 March 2017."), "children's data")

    def test_a_named_school_is_left_out(self):
        self.assertLineOut(j("Data comes from Green", "field Public School."), "school name")

    def test_a_private_host_is_left_out(self):
        self.assertLineOut(j("The project lives at abcdefghij", "klmnopqrst.supabase.co."), "private host")

    def test_a_fingerprinted_private_word_is_left_out(self):
        word = j("Next", "Gen")
        self.assertLineOut("The %s data stays on the Mac." % word, "private word")

    def test_an_extra_private_word_from_outside_the_repository_is_left_out(self):
        prints = pc.load_fingerprints([j("Blue", "bird")])
        status, cleaned, findings = check(j("Project Blue", "bird ships in May."), prints)
        self.assertEqual(findings, [{"line": 1, "reason": "private word"}])


class CopiesGoInWhole(unittest.TestCase):
    """The owner, 7 December 2026, 20:38 UTC: a project's CLAUDE.md and the Mac's go into this public
    repository as they are, with no line left out; only something shaped like a secret holds a copy back."""

    PRIVATE = "\n".join([
        "# Rules",
        j("Logs are in /Us", "ers/somebody/Library/Logs."),
        "The %s data stays on the Mac." % j("Next", "Gen"),
        j("Ask M", "rs Ra", "o before changing the timetable."),
        "last line",
    ])

    def test_a_copy_keeps_every_line_as_the_owner_wrote_it(self):
        status, text, findings = pc.check_text(self.PRIVATE, PRINTS, whole=True)
        self.assertEqual((status, text, findings), ("clean", self.PRIVATE, []))

    def test_a_copy_that_holds_a_key_is_still_held_back(self):
        key = j("export KEY=sk", "-ant-", "api03-", "Zx9QwErTy", "UiOpAsDfG", "hJkL12345", "67890")
        status, text, findings = pc.check_text(self.PRIVATE + "\n" + key, PRINTS, whole=True)
        self.assertEqual(status, "file-left-out")
        self.assertIsNone(text)
        self.assertEqual(findings, [{"line": 6, "reason": "secret (Anthropic key)"}])

    def test_the_command_line_writes_a_whole_copy(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "a.md"), os.path.join(d, "o.md")
            with open(src, "w") as f:
                f.write(self.PRIVATE)
            self.assertEqual(pc.main([src, "--name", "projects/rahat-app/CLAUDE.md", "--whole", "--out", out]), 0)
            with open(out) as f:
                self.assertEqual(f.read(), self.PRIVATE)

    def test_only_the_copies_are_scanned_for_keys_alone(self):
        for path in ("projects/rahat-app/CLAUDE.md", "projects/the-sahrawat-portfolio/CLAUDE.md"):
            self.assertTrue(pc.is_copy(path), path)
        for path in ("working-rules.md", "project-instructions-starter.md", "projects/projects.json",
                     "projects/rahat-app/check.json", "local.md", "mac/CLAUDE.md", "watch/RUN.md", "CLAUDE.md"):
            self.assertFalse(pc.is_copy(path), path)

    def test_the_scan_lets_a_copy_through_but_not_the_masters_own_text(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory(dir=os.path.join(root, "projects")) as d:
            copy = os.path.join(d, "CLAUDE.md")
            own = os.path.join(d, "notes.md")
            for path in (copy, own):
                with open(path, "w") as f:
                    f.write(self.PRIVATE)
            self.assertEqual(pc.main(["--scan", copy]), 0)
            self.assertEqual(pc.main(["--scan", own]), 1)


class TheWatchsRecordsOfAnthropicsPages(unittest.TestCase):
    """The first watch run, 7 December 2026: the check read sha256 fingerprints as phone numbers, and the
    public titles of Anthropic's own news (its new executives, a training programme) as private names, so
    the fingerprints file could not be saved."""

    def test_a_fingerprint_is_not_a_phone_number(self):
        line = '"sha": "%s",' % j("b79cf", "98765", "43210", "ae6977640135df8a6b3f842a", "0123456789abcdef012345678")
        self.assertEqual(check(line), ("clean", line, []))

    def test_a_real_phone_number_is_still_left_out(self):
        status, _, findings = check(j("Call +91 98", "765", " 43", "210 or 98", "765", "43210 today."))
        self.assertEqual(findings, [{"line": 1, "reason": "phone number"}])

    def test_the_records_of_anthropics_pages_are_scanned_for_keys_alone(self):
        for path in ("watch/state/pages.json", "watch/state/backlog.json", "watch/notes/anthropic-news.jsonl"):
            self.assertTrue(pc.is_public_data(path), path)
        for path in ("watch/RUN.md", "watch/page-data.json", "digests/2026-12-07.md", "watch/answers.md",
                     "watch/notes/README.md", "working-rules.md"):
            self.assertFalse(pc.is_public_data(path), path)


class TheMacsOldHelper(unittest.TestCase):
    def test_the_old_helper_gets_nothing_to_push_back(self):
        with tempfile.TemporaryDirectory() as box:
            rules, out, report = (os.path.join(box, n) for n in ("CLAUDE.md", "out.md", "check.json"))
            with open(rules, "w", encoding="utf-8") as f:
                f.write("- **A rule.**\n")
            self.assertEqual(pc.main([rules, "--name", "mac/CLAUDE.md", "--whole", "--out", out, "--report", report]), 2)
            self.assertEqual(os.listdir(box), ["CLAUDE.md"])


class TheRepositoryItselfPasses(unittest.TestCase):
    def test_every_text_file_in_the_master_passes(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        found = []
        for dirpath, dirnames, files in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in (".git", "work", "__pycache__")]
            for name in files:
                if name == "public_check.py":  # the check's own patterns, not private data
                    continue
                if name.endswith((".md", ".py", ".sh", ".yml", ".json", ".txt", ".plist")):
                    path = os.path.join(dirpath, name)
                    with open(path, encoding="utf-8") as f:
                        status, _, findings = pc.check_text(f.read(), PRINTS,
                                                            whole=pc.whole_file(os.path.relpath(path, root)))
                    found += ["%s line %d: %s" % (os.path.relpath(path, root), x["line"], x["reason"]) for x in findings]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
