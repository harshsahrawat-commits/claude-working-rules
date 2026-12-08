<!-- Copy of ~/.claude/CLAUDE.md from the owner's Mac, copied whole.
     Never edit it here: change the Mac's own file, and this copy follows within a minute.
     scripts/public_check.py holds a copy back only when it holds something shaped like a key. -->

# Claude on the owner's Mac

<!-- This is ~/.claude/CLAUDE.md. It holds only the rules for this Mac. The rules for every
     project come from each repository's docs/working-rules.md, a copy of the owner's master. -->

## This Mac

- **A repository without `docs/working-rules.md` is not set up yet.** Before its first pull request, run the skill `project-setup` (if it is not listed, follow `project-setup.md` in the master instead), and say so in one line. Until then the shared rules are the master's `working-rules.md` (github.com/harshsahrawat-commits/claude-working-rules): read it.
- **Keep 15 to 20 percent of the Mac's memory free.** Check free memory before every heavy step (a build, a local stack, a browser walk-through) and never start one that would push it below 15 percent. Run heavy jobs one at a time.
- **Docker:** you may start Docker Desktop with `open -a Docker` from the home folder after checking memory. Never start it from a worktree. To quit it, the owner presses Quit; never "Reset to factory defaults".
- **Never edit shell profiles** (`~/.zshrc`, `~/.zprofile`). The owner adds keys and exports themselves.
- **When auto mode refuses a step, or asks about one you cannot approve** (a secret search, a change to a shared setting, an edit to a CLAUDE.md), write the exact Terminal line for the owner to paste, one line per step.
- **Browser checks use Claude in Chrome on this Mac.** Say which browser you are using, and warn before anything opens a sign-in pop-up.
- **Supermemory's plugin captures this session by itself.** Never save the conversation by hand.
- **Claude's notes for each project are in `~/.claude/projects/*/memory/`.** Read them before asking the owner a question; they are part of "Check before asking".
- **Never update a command-line tool in the middle of a job.**
