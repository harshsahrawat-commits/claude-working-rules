# Claude working rules

Harsh's rules for how Claude works, in every project, and one place that shows how he works with Claude.

- `working-rules.md`: the rules for every project, Mac and cloud.
- `code-review.md`: the review standard for every repository.
- `local.md`: the rules for Harsh's Mac alone. The Mac's `~/.claude/CLAUDE.md` is one line that loads it, and the Mac helper (`mac/`) keeps the Mac's copy up to date at log-in and each night.
- `template-CLAUDE.md`: the starter CLAUDE.md for a new repository.
- `templates/`: the starting points for a project's verify skill and its `docs/PRODUCT.md`, `docs/DESIGN.md` and `docs/SECURITY.md`.
- `project-setup.md`: the steps that bring a repository into this way of working (the skill `project-setup` follows them).
- `project-instructions-starter.md`: the instructions to paste into a new Claude Code project's settings.
- `projects/<repository>/CLAUDE.md`: a copy of each project's own CLAUDE.md, copied whole. The public check (`scripts/public_check.py`) holds a copy back only when it holds something shaped like a key.
- `ai-watch/`: the AI watch, built from 21 December 2026: Claude agents read what is new under the links Harsh gave and judge whether, where and how it applies to these rules. Its paid jobs are switched off since 26 December 2026, when Harsh chose to retire the agents.
- `digests/`: what the weekly Anthropic watch found in December 2026, and Harsh's answers. That watch is gone.

A robot (the GitHub App `claude-rules-sync-harsh`, run by `.github/workflows/sync.yml`) copies the first two, within minutes of each change, into `docs/working-rules.md` and `docs/code-review.md` of every repository that already holds `docs/working-rules.md`. Each copy arrives as a pull request that changes only those files, runs the repository's checks and merges itself. A repository joins through the skill `project-setup`, or by following `project-setup.md` where the skill is missing. The same robot's key reads each joined project's CLAUDE.md once an hour (`.github/workflows/copies.yml`).
