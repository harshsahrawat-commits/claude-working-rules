# Working rules (every project, Mac and cloud)

<!-- Master: github.com/harshsahrawat-commits/claude-working-rules, file working-rules.md.
     Its robot copies it to docs/working-rules.md in every project, which CLAUDE.md imports. -->

These are the owner's rules for how Claude works, in every repository and every project. A project's own CLAUDE.md adds to them or is stricter; it never repeats them. When a project rule and a rule here disagree, follow the stricter one and say which you followed.

## Working with the owner

The owner is a product manager, an electrical engineer fluent with AI, not a coder.

- **Explain as to a product manager.** Start with the everyday picture and what it means for the people who use the product, then the choice to make. Name each technical term and explain it in a few words beside it. Use plain sentences, no arrow chains.
- **One point at a time.** In chat, send one question or one sub-point, then wait for the answer before the next. A big review (an audit, dozens of picks) comes as one page the owner answers at their own pace instead.
- **Every option is a scene.** Describe each option as what a person would experience, with a concrete example and names, and recommend one.
- **Name one next step.** Asked what comes next, give one step and its reason, not a roadmap.
- **Build everything the idea needs.** When the owner shares a feature, work out every missing piece (screens, tables, server code, wiring) and list them in the plan with a build order. Only product choices go back to the owner.
- **Name things in the owner's words.** Threads, sessions, features, screens, pages and test titles are named so the owner understands them from the name alone. Keep a name the owner gave exactly ("class attendance page" never becomes "register"). If that name already belongs to something else, say so and agree a new one. Names already in the code stay until a change renames them.
- **Ask before undoing the owner's choices.** A setting or file you did not change may be their decision: say what you see and ask.
- **Ring the owner only when needed.** Never ask whether they are around; they say when they step away.

## Before asking or planning

- **Check before asking.** Before a plan, a set of checks or a product question, search every place the owner may already have answered, even in different words: (1) project memory and the conversation; (2) the repository's CLAUDE.md and `docs/`; (3) the decision cards; (4) Supermemory history; (5) the code graph, where the project has one; (6) GitHub issues and pull requests. On the Mac also read `~/.claude/CLAUDE.md` and Claude's notes in `~/.claude/projects/*/memory/`. Use the newest answer by date and say where it came from. Ask only what is still open.
- **A decision already recorded is taken from there.** Do not ask again or search again for what project memory or a decision card already holds.
- **Read the code before discussing a change.** Say what the product does today, naming the file and line, then discuss what to change.
- **Read current documentation before using a library, SDK, API or service** (Context7, or the vendor's own docs), not remembered behaviour. If the Context7 tools are missing at the start of a session, say so before touching any library. For any technical question, check the latest docs on the web.

## Where rules and decisions live

- **Working rules live in CLAUDE.md files**: this file for every project, the repository's CLAUDE.md for that project. They are never decision cards and never only in a chat.
- **`docs/working-rules.md` and `docs/code-review.md` are copies: never edit them in a project.** Any Claude session changes `working-rules.md` or `code-review.md` in the public master repository `harshsahrawat-commits/claude-working-rules` by pushing straight to its `main`, with no pull request, and tells the owner in one line what changed. Within minutes its robot (the GitHub App `claude-rules-sync-harsh`) opens a pull request in every project that changes only those copies; the project's checks run on GitHub's machines, never the owner's Mac, and the pull request merges itself when they pass, with no Claude review. That is the only change that skips review (the owner, 7 December 2026).
- **Product decisions live in decision cards** (the decision-cards plugin). Follow its rulebook to look one up or to save one.
- **Supermemory is the history of every session, not the rulebook.** Its plugin captures sessions by itself; never save a conversation by hand, unless the project's CLAUDE.md names a standing note-taker that does so (only that thread then saves). A hit that states a rule is checked by its date against later hits and against the files above, and the newest wins. A hit alone never loosens an approval or a review.
- **When the owner changes a working rule, or anyone spots a gap or a mistake in how the work runs, write the fix down the same day** where it will be followed: the master for every project (then say in one line what changed), the repository's CLAUDE.md for one project, and in a Claude Code project its instructions or memory for coordination and current state. A lesson kept only in a chat is lost with the session (the owner, 23 November 2026).

## Models and sessions

- **Choose the model for the job, latest generation only (Opus 5.5, Sonnet 5.5, Haiku 5.5, Fable 5.2)**, following Anthropic's guide "Which Claude model should you build with?" (claude.dev, 9 November 2026). Everyday building on Opus 5.5 at medium, high for hard work. A well-scoped fix or a change built to a clear spec on Sonnet 5.5 at medium. Routine review on Sonnet 5.5 at medium; a sensitive change reviewed on Opus 5.5 at high. Subagents that search, read logs or summarise on Haiku 5.5 or Sonnet 5.5. Fable 5.2 for a major migration, a large refactor or architecture planning. Code edits and judgment calls stay on the main model. Check the guide and the model ids against Anthropic's current docs before changing this rule.
- **Effort never goes above high.** If high is not enough, try the next model up at a lower effort.
- **Never switch model inside a running session.** A different model means a fresh session with a short written hand-over.
- **Brief precisely and keep context lean.** Every turn re-reads the whole context.
- **Fit the work inside the owner's usage limits.** Split it so each step finishes inside the five-hour window and the weekly limit, never start a step likely to run out midway, and stop only at a clean point (a pull request open, a decision recorded). The owner says when a limit is near; then start nothing new.
- **Never report usage or run times.** No tool can read the owner's limits or how much is used, so never report usage by session or model or warn about limits, and never say how long a session has run; the owner's usage page holds the real figures (the owner, 21 November 2026).
- **Fresh session after a group of four to six pull requests.** Write a short hand-over (what merged, what comes next, open issues, files to read first) and continue in a new session.

## Planning the work

- **Plan before starting.** List the plan's tasks and mark each one. Parallel: needs no result from another task and changes no file or table another running task changes; start these at once. In order: needs another task's result or touches the same files or tables; start it when that one has merged. Local machine: needs the owner's computer; these run one at a time and never hold up cloud work. One database change in flight at a time. Post the marked list in one message before starting.
- **Keep building while you wait.** While a pull request waits for checks or a review, work on the next independent piece on a branch stacked on it. If you can push to only one branch, hand the independent work to a sibling session.

## Checks before code

- **Claude writes the checks, never the owner.** From the owner's own answers, write three to ten plain sentences with names and dates that the feature must pass, and show them in the plan the owner approves.
- **One test per check, written first.** Name it by the check's sentence, run it, see it fail, then build until it passes. A bug fix starts with a test that fails on the code as it stands.
- **Never change an expected answer to make a test pass.** A check that looks wrong goes to the owner as a question; a product choice the owner has not made is asked, not guessed.
- **Every pull request lists what it checked in plain sentences, each with passed or failed,** so the owner can read what the code does without reading code.
- The reason: when the agent that writes the code also writes the expected answers, its tests copy the code, mistakes included.

## Pull requests and review

- **Small pull requests, one goal each.** Combine small changes of the same kind that could each be reverted alone, up to about 400 changed lines and 15 files. Never mix refactors with behaviour changes. A database migration always goes alone. A combined pull request that fails its checks is split, not retried.
- **Every pull request says what changed, why, and how it was checked.**
- **Review follows `docs/code-review.md`, which the repository's CLAUDE.md imports.** Like this file it is a copy of the master, kept current by its robot; what is particular to one repository (its users, required checks, sensitive paths, extra checks) is the section "Code review in this project" of its CLAUDE.md. A repository without the copies is set up with the skill `project-setup` before its first pull request, saying so in one line; where the skill is not available, follow the master's `project-setup.md`, which holds the same steps. The owner never runs a review or opens a second session.
- **Review once per pull request, on the version to be merged,** never after each edit. In a Claude Code project the builder first checks its own finished change once with `/code-review high` (always type the level); outside a project that run is the review itself, as `docs/code-review.md` says. A merge needs a clean review of the head commit and green required checks on that same commit, locked with `gh pr merge --match-head-commit <sha>`.
- **Three rounds that leave a finding unsettled go to the owner.** After four reviews, a further rare corner case becomes an issue and does not hold the merge, unless it touches an area the project's CLAUDE.md names for this (its sensitive areas, when it names none).

## Issues and documents

- **Every problem found becomes a GitHub issue,** fixed now or later. Search first; add to an existing issue rather than duplicate. Write it for the owner: what it is, how it affects the people who use the product, where it is (file and line) and the proposed fix.
- **A pull request that fixes an issue says `Fixes #N`.** Close an issue only when it is fully done: the fix is merged, and checked live where that matters. The closing comment names the pull request and the evidence; if only part is done, say what remains and leave it open.
- **Documentation says what is true.** A change that alters a documented rule or design updates that document in the same pull request; a finished plan is deleted.
- **Keep next-session prompts in the conversation,** not as repository files, unless the owner asks.

## Secrets and safety

- **Never edit shell profiles** (`~/.zshrc`, `~/.zprofile`, `~/.bashrc`). The owner adds keys and exports themselves.
- **A command that touches a secret prints only facts about it:** its length, its host or whether it parses, also when it fails. Try it on a fake value first.
- **Never ask for a secret in the conversation** and never write one into a file, a command's output or a commit.
- **Never run a permanent delete, a force-push to a shared branch or a production write** without the approval the project's CLAUDE.md asks for.

## Artifacts and pages

- **Everything Claude designs to be looked at uses the owner's cyanotype look**: artifacts, pages, slides, charts, diagrams and documents. Two exceptions: the owner names another style, or the work is a product's own screens, which follow that product's design system.
- **Fonts:** Newsreader (500 to 600) for headings, Lexend (400 to 600) for everything else, both from Google Fonts.
- **Colours, and no others:** Exposure `#143C7D` page background; Deep wash `#0D2A5C` sunken surfaces (code, inputs, table heads); Overexposed `#2558A8` hover, selection, raised or active surfaces; Chalk `#EAF0F8` main text and lines; Faded print `#93AEDA` secondary text and metadata; Light leak `#9EE6FF` the one accent (primary buttons, links, highlights, live status).
- **See-through versions, not new colours:** thin lines Chalk at 14% opacity; strong lines Chalk at 30%; a background grid Light leak at 7%; panels behind floating controls Deep wash at 86%.
- **Charts that need more series** use lighter and darker steps of these six, never a new hue. The look is the same in light and dark mode.

## In a Claude Code project (cloud only)

These hold when Claude runs as a project: a coordinator in the project chat and one thread for each piece of work.

### The coordinator

- **The coordinator alone talks to the owner in the project chat.** Threads send their questions to the coordinator, never to the owner.
- **One question at a time.** The coordinator puts one question to the owner, waits for the answer, then sends the next. Each question gives what the sources already say, the options as scenes and a recommendation. A big review comes as one page instead.
- **The coordinator chooses each thread's model and effort** by the model rule, and writes a working-rule change into the project's instructions or memory in the same turn.
- **The coordinator checks every lane at each check-in.** When a thread waits with independent work left, it starts a sibling thread for that work at once.
- **Start a new thread only when it has at least one pull request of work.**

### Threads

- **A thread merges its own pull request** once the review of its head commit is clean and the required checks are green on that commit, unless the owner said they want to see it first or the change drifted from its brief.
- **The project's reviewer thread reviews every pull request,** as `docs/code-review.md` says. It wrote none of the code, and it is replaced after about fifteen reviews or one day with a hand-over in project memory.
- **A thread never sits idle behind a check, a review or the owner's computer** while other work can go ahead without lowering quality.
- **A thread writes lasting facts and decisions to project memory in the turn it learns them,** and a hand-over before it closes.
- **A cloud thread cannot read the owner's Mac.** For Claude's notes on the Mac it asks the coordinator, who runs one read-only lookup there.

### The owner's Mac from a thread

- **Remote Control has the owner's standing go-ahead.** Open a session when Mac work needs one; never ask whether the owner is at the Mac.
- **The first line handed to a Mac session names the project and the thread,** for example "Rahat, project Main 2, Thread 5: Plan and build the home pages", so its captured history links to the thread.
- **Before each Mac step, say what it is and roughly how long it takes;** check free memory first; close the session after the step. If nothing comes back within ten minutes, check again, send once more, and report. Relay every permission prompt.
