# Set up a project the owner's way

Bring one repository in line with the owner's way of working. Each step checks first and changes only what is missing, so running it twice is safe. Do it without asking: it is the owner's standing wish. Ask the owner only what the repository cannot answer, one question at a time, in plain words, with a recommendation; take answers already in project memory or the project's instructions. Not a code repository, or no repository at all: do nothing. At the end, say in a few lines what was already in place and what you set up.

This file is the master copy of these steps. The owner's skill `project-setup` follows it; where that skill is not available (a new Mac session before the account's skills arrive, for example), follow this file directly. The master repository is `harshsahrawat-commits/claude-working-rules` (public). Read its files at `https://raw.githubusercontent.com/harshsahrawat-commits/claude-working-rules/main/<file>`.

## 1. The shared copies

- If `docs/working-rules.md` or `docs/code-review.md` is missing, or `docs/code-review.md` is an older one-file version with its own "## This project" section, write both copies exactly as the master's `scripts/sync.sh` builds them (its `build` function: header, copy notice, the master file; in `code-review.md`, `main` becomes the repository's default branch). From then on the master's robot keeps both current.
- Never edit an existing copy: a rule change goes to the master.
- If the robot (GitHub App `claude-rules-sync-harsh`) is not installed on this repository, tell the owner in one line: GitHub > Settings > Applications > claude-rules-sync-harsh > Configure > add the repository. If the repository requires checks before merging, auto-merge must be on (Settings > General > Allow auto-merge), the checks of a pull request from the branch `shared-rules-copy` should run on GitHub's machines, and a required check fails such a pull request when it is not by `claude-rules-sync-harsh[bot]` or changes any file but the two copies (Rahat's `.github/workflows/ci.yml` step "Hold the rules robot's branch to the two shared copies" is the model). Add also a required check that fails any other pull request that changes or deletes either copy (Rahat's step "Keep hand edits out of the shared copies" is the model). Add those in the same pull request where the repository has CI; say so in it.

## 2. The project's CLAUDE.md

- If there is none but there is an `AGENTS.md`, put the lines below in `AGENTS.md` instead: a new `CLAUDE.md` would stop Claude Code reading `AGENTS.md`. If there is neither, create `CLAUDE.md` from the master's `template-CLAUDE.md`.
- The file starts, after its title, with `@docs/working-rules.md` and `@docs/code-review.md`. Remove any other `@docs/code-review.md` line and any old block between `portable-workflow-rules-start` and `portable-workflow-rules-end`: the shared copies now hold those rules.
- Keep the project's own content. Remove lines that only repeat a shared rule; where the project's line is stricter than the shared rule, keep it and tell the owner what differed. Never loosen a merge rule or an approval the repository already has.
- **Code review in this project.** Fill this section (the template's last) from the repository itself, never from guesses: who uses the product, the default branch, the checks that must pass before a merge (CI workflows and branch rules), the real sensitive paths (signing in and sessions, who can see what, payments, personal data, the database and its migrations, CI workflow files), how planted faults are tested, and the extra checks. Move every line of an older "This project" section and of any review checklist (`REVIEW.md`, review rules in `CLAUDE.md` or `AGENTS.md`) here, in its own words, then delete the old checklist and repoint its mentions. Write "none yet" where the repository has nothing of that kind.

## 3. Deny rules

`working-rules.md` ("Secrets and safety") has every project deny force-pushes, reading `.env` files and its own commands that erase data or write to production, because auto mode would let them through. If `.claude/settings.json` lacks any of these, add it to `permissions.deny`, keeping every rule already there:

```json
"Bash(git push *--force*)",
"Bash(git push -f*)",
"Bash(git push * -f*)",
"Read(.env)",
"Read(.env.*)",
"Read(!.env.example)"
```

Add also the repository's own commands that erase data or write to production (its database tool's reset, push or delete against the hosted project), found from its docs; Rahat's `.claude/settings.json` is the model. Threads of a Claude Code project do not load these rules, so they guard the Mac and Terminal sessions; a rule threads must keep also needs a CI check.

## 4. A copy of the database

Only where the project has a hosted production database. `working-rules.md` ("Secrets and safety") has every change to one pass on a copy before production. An app whose database lives on the person's own computer needs only tests on a throwaway copy, and a line in its `CLAUDE.md` saying how.

- **The copy.** The repository starts its own database locally in Docker with one command, builds it from the migration files and fills it with made-up data; the tests run against it and refuse a hosted address. A required check on GitHub does the same on every pull request, so a green check proves the change passed on a copy. Add what is missing.
- **The way to production.** A GitHub job applies one reviewed migration at a time, or, once it also checks groups (`working-rules.md`, "Database changes go live in groups"), one group of up to five, every one of them reviewed and named. It checks for itself the clean review, the green required checks (and stops when the repository has none) and the exact commit; it stops when a dry run lists anything but that migration, or anything but exactly the group's. From the start it also holds a refusal of every migration that drops, deletes or overwrites data, inside a group too, whatever a comment says: a comment on GitHub cannot prove the owner's yes, because threads post from the owner's account. One setting in the workflow file turns the refusal off, only while production holds nothing but made-up data; without the setting it refuses. A refused migration goes by the route `CLAUDE.md` describes, or, where it describes none, with the project's own migration tool from that exact commit; either way only after the same clean review and green checks, and then the owner's yes in the chat to that commit. Rahat's `.github/workflows/promote-migration.yml` is the model for the rest; it does not have this refusal, so write it and test it; its condition that the repository is public is Rahat's own, so leave it out where the repository stays private.
- **Switching the job on.** It goes in a pull request of its own, reviewed as sensitive, only after the check above is required. It runs only from the default branch. The database password sits in a GitHub environment that only the default branch can open (Settings > Environments), never as an ordinary repository secret, and the owner adds it there themselves. On a private repository GitHub offers environments only on a paid plan (Pro or higher); without one, keep the present route. The owner gives one yes before the job is first switched on, because it can write to a live database. Before the first real people's data goes in, the refusal is turned on and tested, and the owner is asked whether changes still go by themselves or wait for a yes each; until that is answered, they wait. Where the data is there already, both the test and the question come before the job is switched on. Until the job is on, the project keeps the route its `CLAUDE.md` describes.
- **What stays.** Never loosen an approval the project already asks for. Write in `CLAUDE.md` (or `AGENTS.md`, as in step 2), "Production", which route the project uses, whether production holds real people's data, and, while it does not, what must happen before it does, as "Switching the job on" says.

## 5. The verify skill

If the repository has no `.claude/skills/verify/SKILL.md`, write one from the master's `templates/verify-SKILL.md`: how to start the product, the light check for every commit, the full check once before merging, and what passing looks like. A part that is checked differently (a phone app, a second website) gets its own in that folder's `.claude/skills/verify/`. Move the checking steps out of `CLAUDE.md` (or `AGENTS.md`, where step 2 used it) into it; approvals, production rules and any rule a reviewer must be able to quote stay there, and no rule is lost or loosened on the way. Run every command you write, only against a local or throwaway database, never a hosted one; one that cannot run here is marked so, with where it runs instead. The reason: Claude Code runs a repository's own verify skill before each commit (version 2.1.286 or later), and `CLAUDE.md` is read in full at the start of every session while a skill is read only when used.

## 6. The principle files

If `docs/PRODUCT.md`, `docs/DESIGN.md` or `docs/SECURITY.md` is missing, draft it from the master's `templates/`, one page each, only from what the owner already decided and what the repository shows, linking to long documents instead of copying them. In `docs/SECURITY.md` every "Not a worry" line stays marked unconfirmed, and counts for nothing, until the owner says yes to it; ask with one short list. In a public repository nothing unconfirmed goes in the file: ask first, and a line that would help an attacker stays in project memory even after the yes. Name the three files and when to read each in one line of `CLAUDE.md` (or `AGENTS.md`, as in step 2), as plain paths, never with an `@`, which would load them into every session.

## 7. The reviewer

In a Claude Code project with no reviewer thread yet, ask the coordinator to start one named "Review pull requests before merging" that follows `docs/code-review.md`, "The reviewer's steps". If the project already has a long-running reviewer thread, tell it (or ask the coordinator to tell it) that its instructions are the shared `docs/code-review.md` plus "Code review in this project", and that it hands over to a fresh thread after about fifteen reviews or one day.

## 8. Decision cards

If the decision-cards plugin is installed and the project has no decision-cards settings, run `/decision-cards:setup`. If the plugin is missing, tell the owner in one line where to add it (Project settings > Plugins in a Claude project, or Plugins > Add on the Mac).

There is no test space and no trial: cards go straight into the project's decisions space as drafts, and each becomes final when the owner taps Good to go on its cards page (the owner, 7 and 8 December 2026). A Claude Code project keeps its settings in its project files and saves cards in a daily sweep, about twenty minutes before the 9 PM check, which a session also starts at once when the owner signs off (the owner, 11 December 2026, in place of the hourly sweep, because most hourly runs found nothing). A repository also worked on in sessions outside a project gets `.claude/decision-cards.json` with `mode` standalone, so those sessions save their own drafts near their end; the setup says how.

## 9. Supermemory

Run `/supermemory:status`. If the repository has no `.claude/.supermemory-claude/config.json`, add one that pins the container tag the plugin reports (`repoContainerTag`), so every session of the project saves to the same place.

## 10. Finish

Land the repository changes, except step 4's production job, which always has its own reviewed pull request, in one pull request, reviewed under the standard it adds (this first copy is reviewed like any change; only the robot's later updates skip review). In a repository whose default branch takes direct pushes and has no history of pull requests, commit them to the default branch with the message "Set up the owner's way of working" instead. Then report in a few lines: shared copies, robot access, CLAUDE.md, deny rules, database copy and route to production (with any yes still needed), verify skill, principle files, reviewer, decision cards, Supermemory.
