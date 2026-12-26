# Claude on the owner's Mac

<!-- Only the rules for this Mac. Change them here, in the master claude-working-rules: the Mac's own
     ~/.claude/CLAUDE.md is one line that loads this file from ~/.claude-master-copy, which the Mac helper
     (mac/copy.sh) brings up to date at log-in and each night. The rules for every project come from each
     repository's docs/working-rules.md. -->

## This Mac

- **A repository without `docs/working-rules.md` is not set up yet.** Before its first pull request, run the skill `project-setup` (if it is not listed, follow `project-setup.md` in the master instead), and say so in one line. Until then the shared rules are the master's `working-rules.md` (github.com/harshsahrawat-commits/claude-working-rules): read it.
- **One heavy job at a time.** A light job just runs. Only a heavy one (the full checks or a full build beside Docker, a large data load) looks at free memory first and waits while macOS reports memory pressure (the owner, 22 December 2026, because nearly everything now runs in the cloud).
- **Docker:** you may start Docker Desktop with `open -a Docker` from the home folder. Never start it from a worktree. To quit it, the owner presses Quit; never "Reset to factory defaults".
- **Never edit shell profiles** (`~/.zshrc`, `~/.zprofile`). The owner adds keys and exports themselves.
- **When auto mode refuses a step, or asks about one you cannot approve** (a secret search, a change to a shared setting, an edit to a CLAUDE.md), name the step and its target, and say how the owner allows it: from the "Blocked by auto mode" prompt if one shows; in the desktop app, by naming that step and target in their next message; in the terminal, in `/permissions` (the tab "Recently blocked" for this time, an allow rule for every time). Never write a Terminal line that goes round the block (the owner, 26 December 2026, after Boris Cherny).
- **Browser checks use Claude in Chrome on this Mac.** Say which browser you are using, and warn before anything opens a sign-in pop-up.
- **Supermemory's plugin captures this session by itself.** Never save the conversation by hand.
- **Claude's notes for each project are in `~/.claude/projects/*/memory/`.** Read them before asking the owner a question; they are part of "Check before asking".
- **Never update a command-line tool in the middle of a job.**
