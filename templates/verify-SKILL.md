---
name: verify
description: Check a change in <project, or the part of it> end to end, the way a person would use it. Use before each commit and once more before merging.
---

<!-- Copy to .claude/skills/verify/SKILL.md. A part checked differently (a phone app, a second website) gets
     its own at <that folder>/.claude/skills/verify/SKILL.md. Write only commands you have run in this
     repository, and say what you could not run. Move the project's checking steps here from CLAUDE.md and
     delete them there; approvals, production rules and any rule a reviewer must be able to quote stay in
     CLAUDE.md. Aim for one page. Delete these comments. -->

# Verify a change in <project>

## Start it

<!-- Exact commands from a fresh clone to a running product: install, settings with fake values, database with
     made-up data, start, the address to open and how to sign in as each kind of user. Never a real key,
     password or person's data. Say what a cloud thread cannot do and where that part is checked instead. -->

## Before each commit (light)

<!-- Claude Code runs this skill before every commit except docs and tests, so keep this part to a few minutes:
     types, lint, the tests of what changed, one look at the screen that changed. -->

## Once, before merging (full)

<!-- The whole check: the full tests and build, then the change used in the running product as each kind of user
     it touches. Name the screens or journeys to walk and what a person should see on each. -->

## What passing looks like

<!-- What must be true, in plain sentences, and what to put in the pull request (what was done, passed or failed).
     A check that could not run is reported as not run, never as passed. -->

## Traps

<!-- What has fooled a check here before: a test that skips silently, a slow start, a page that needs a sign-in. -->
