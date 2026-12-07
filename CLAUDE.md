# CLAUDE.md

This repository is the master of the owner's shared rules, and the one place that shows how the owner works with Claude (the owner, 7 December 2026). `working-rules.md` and `code-review.md` are the rules themselves; read them in full.

- **Push changes straight to `main`, with no pull request, and tell the owner in one line what changed** (the owner, 7 December 2026). The robot then copies the shared rules into every project within minutes.
- **Keep the rules simple and specific:** a bold one-line rule in plain words, then what it covers and the one reason it exists. Keep `working-rules.md` well under 200 lines.
- **Nothing private goes in: the repository is public.** No secrets or keys, no private paths, no personal details or children's data, no names of schools, people or customers. Every file copied in from a private place (`projects/*/CLAUDE.md`, `mac/CLAUDE.md`) passes `scripts/public_check.py` first: a line that fails is left out and marked, and a file with anything secret-shaped is not copied at all (the owner, 7 December 2026). Before every push run `python3 -m unittest scripts/test_public_check.py && python3 scripts/public_check.py --scan $(git ls-files)`; GitHub runs the same on every push (`.github/workflows/copies.yml`). Never weaken the check to let a file through.
- **Never edit a copy.** `projects/<repository>/CLAUDE.md` follows that project's own CLAUDE.md within the hour, and `mac/CLAUDE.md` follows the Mac's `~/.claude/CLAUDE.md`; change the source and the copy follows. A project joins in `projects/projects.json`.
- **The weekly Anthropic watch lives in `watch/`** (`watch/RUN.md` says what each Saturday run does, `watch/TASK.md` how it is set up). It keeps only fingerprints and its own notes here, never Anthropic's page texts, and changes no rule without the owner's yes.
- **Every `uses:` in `.github/workflows/` is pinned to a 40-character commit SHA.**
- **Test a change to `scripts/sync.sh`** with `DRY_RUN=1` before pushing it (it needs `GH_TOKEN` for the App and `MASTER_SHA`), and a change to `scripts/copy_claude_md.py` the same way (it needs `GH_TOKEN`).
