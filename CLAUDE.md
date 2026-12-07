# CLAUDE.md

This repository is the master of the owner's shared rules. `working-rules.md` and `code-review.md` are the rules themselves; read them in full.

- **Push changes straight to `main`, with no pull request, and tell the owner in one line what changed** (the owner, 7 December 2026). The robot then copies the files into every project within minutes.
- **Keep the rules simple and specific:** a bold one-line rule in plain words, then what it covers and the one reason it exists. Keep `working-rules.md` well under 200 lines.
- **Never put anything private here.** The repository is public: no secrets, no names of schools, people or customers, nothing about one product's data.
- **Every `uses:` in `.github/workflows/` is pinned to a 40-character commit SHA.**
- **Test a change to `scripts/sync.sh`** with `DRY_RUN=1` before pushing it (it needs `GH_TOKEN` for the App and `MASTER_SHA`).
