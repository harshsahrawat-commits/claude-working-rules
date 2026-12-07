# Claude working rules

Harsh's rules for how Claude works, in every project.

- `working-rules.md`: the rules for every project, Mac and cloud.
- `code-review.md`: the review standard for every repository.
- `template-CLAUDE.md`: the starter CLAUDE.md for a new repository.
- `project-setup.md`: the steps that bring a repository into this way of working (the skill `project-setup` follows them).

A robot (the GitHub App `claude-rules-sync-harsh`, run by `.github/workflows/sync.yml`) copies the first two, within minutes of each change, into `docs/working-rules.md` and `docs/code-review.md` of every repository that already holds `docs/working-rules.md`. Each copy arrives as a pull request that changes only those files, runs the repository's checks and merges itself. A repository joins through the skill `project-setup`, or by following `project-setup.md` where the skill is missing.
