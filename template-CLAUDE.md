# CLAUDE.md

@docs/working-rules.md
@docs/code-review.md

<!-- The two lines above load the owner's working rules and review standard, copies kept current by the
     master's robot; never edit them here. Below are this project's own rules only. -->

## What this project is

<!-- One paragraph: what it does, who uses it, where it runs. -->

Read `docs/PRODUCT.md` before changing what it does, `docs/DESIGN.md` before changing a screen, and `docs/SECURITY.md` before changing sign-in, who can see or do what, personal data, keys or anything reachable from outside, and before reviewing such a change.

## Commands

<!-- Exact commands to set up, run, test, lint and build. How to check a change goes in
     .claude/skills/verify/SKILL.md, not here. -->

## Production

<!-- What may be read, what needs the owner's approval, how a release happens. With a database: how to start the
     local copy, how a change reaches production, and whether production holds real people's data. -->

## The words we use

<!-- The owner's names for things in this project, exactly. -->

## Code review in this project

<!-- docs/code-review.md calls this section "This project". Fill each line from the repository, never guess;
     write "none yet" where it has nothing of that kind. -->

- **Who uses it:** <!-- the people a finding should name, in plain words -->
- **The default branch is `main`; the required checks are** <!-- names from the CI workflows and branch rules -->.
- **A change is sensitive when it touches** <!-- real paths: database and migrations, signing in and sessions, who can see what, payments, personal data, CI workflow files -->.
- **The reviewer thread runs on Sonnet 5.6 at medium, and on Opus 5.6 at high for a sensitive change.**
- **Planted faults use** <!-- which tests, and a throwaway database if the tests drop or write data -->.
- **A reviewer also checks these:** <!-- this project's own rules a reviewer can quote; carry over any older checklist here -->
