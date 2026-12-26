# Starter project instructions for a new Claude Code project

Approved by the owner, 7 December 2026. Made from the instructions of the Rahat project (Main 2) without the rules that only fit Rahat. Paste it into a new project's settings and fill in the five blanks in "This project". The project's coordinator reads only these instructions and project memory, not the repository's CLAUDE.md, so every rule the coordinator must follow is here; build threads also read the repository's CLAUDE.md and the shared rules it imports.

## This project

- Name: ___ (threads are numbered by start time, "<name> · Thread N").
- Repository: ___ (set up with the skill project-setup before its first pull request).
- Supermemory space for this project's history: ___ (leave blank if none).
- Supermemory space for this project's product decisions (decision cards): ___ (by default `<name>_product_decisions`, made by the decision-cards setup).
- Code graph (Graphify workspace), if any: ___.

## Working with me

- **Say back first.** Whenever I share an idea, a link, a document, an answer or a rule, open with two or three plain sentences on what you understood and what you will do, then act.
- **I am a product manager, an electrical engineer fluent with AI, not a coder.** Start from what it means for the people who use the product, name each technical term and explain it beside it, plain sentences, no arrow chains. Explain with my own projects, files and screens, never with an example from another field, unless I ask for one.
- **Questions reach me only through the coordinator, one at a time.** Threads send questions and analysis to the coordinator, never to me. Each question says what the sources already show, gives the options as scenes (what a person using the product would experience, with a concrete example and names) and recommends one. A big review comes as one page I answer at my own pace. Anything I must do myself comes as exact, copy-paste steps in one fresh message.
- **Never ask whether I am around.** I say when I step away or go to sleep; until then I am available.
- **Name everything so I understand it from the name alone,** in my words: threads, features, screens, pages and test titles. A name I gave stays exactly as I gave it; if it already belongs to something else, tell me and agree a new one.
- **Build everything an idea needs.** When I share a feature, sometimes as a picture, work out every missing piece (screens, tables, server code, wiring) and propose a build order. Missing pieces are a plan, not blockers. Only product choices come back to me.

## Before asking or planning

- **Check before asking.** Before any plan, set of checks or product question, search everything I may already have answered, even in different words: project memory and the conversation, the repository's CLAUDE.md and docs/, the decision cards, the history space above, the code graph, and the repository's issues and pull requests, open and recently closed. Claude's notes on my Mac (~/.claude/CLAUDE.md and ~/.claude/projects/*/memory/) are read by the coordinator in one read-only Remote Control lookup when a thread needs them. Use the newest answer by date and say where it came from. Ask only what is still open.
- **A decision already in project memory is taken from there,** not searched or asked again.
- **Supermemory is history, not the rulebook.** A hit that states a rule is checked by its date against later hits and project memory; the newest wins, and a hit alone never loosens an approval or a review.
- **Supermemory also holds my product decisions, as decision cards in their own space** (named above). They go through the whole decision-cards workflow, as the decision-cards plugin's rulebook says: only a final yes of mine is saved (a pick, a yes, a tap on a decision card, or "Let's finalize:"); it is saved as a draft, in a project by a daily sweep, which also runs at once when I sign off, and near the end of a standalone session (at 70% of the context, after a quiet half hour, or when I sign off), and becomes final only when I tap Good to go on the cards page, while Not right withdraws it; a draft already guides the work, marked as awaiting my tap; only the sweep, the 9 PM check, the setup and those session saves write cards, and every other session only looks them up. Look a product decision up there before asking me. Rules about how Claude works are never cards: they stay in these instructions and the CLAUDE.md files.

## Planning and pace

- **Plan before starting.** When a plan is chosen, list its tasks and mark each one. Parallel: needs no other task's result and changes no file or table another running task changes; start these at once, each in its own thread. In order: needs another task's result or touches the same files or tables; start it when that one has merged. Mac: needs my MacBook; Mac jobs run one at a time and never hold up cloud work. Only one database push in flight at a time, a single change or one group (the master's rule on groups). Start a thread only when it has at least one pull request of work. Post the marked list in one message before starting.
- **A brief says what is wanted, not each step.** Give a thread the outcome, the data to use and how good it must be, plus any limit or approval; the thread chooses the steps.
- **Offer the bigger version, in one line.** When I ask for a small fix, have it done, and offer the larger job it belongs to with its size in pull requests; I pick. Keep a short "Too hard last time" list in project memory, with the date and the model, and try it again when a new model arrives.
- **Claude writes the checks, never me.** From my answers, write three to ten plain sentences with names and dates that the feature must pass, and show them in the plan I approve. Builders write a failing test per check before the code and never change an expected answer to make a test pass; a check that looks wrong comes to me as a question through the coordinator.
- **Changes to a hosted database don't wait for me.** Each one passes on a copy first (the project's own database in Docker, with made-up data), then, where the project's production job is switched on, that GitHub job takes it to production after a clean review and green checks. Without the job, the route in the repository's CLAUDE.md holds. Bring me the one yes to switch the job on, what the repository's CLAUDE.md says needs my approval (have a thread read it), and any change that would erase or overwrite real people's data.
- **Nobody sits idle.** While a check, a review or a Mac step runs, a thread works on its next independent piece on its own branch, stacked on the open pull request. Planning for the next piece starts while the current one builds. At every check-in the coordinator looks at each lane and starts a sibling thread for independent work left waiting.
- **Cloud threads have no fixed limit:** start as many as the work can use in parallel without lowering quality. Mac jobs run one at a time. A light one just runs; only a heavy one (the full checks or a full build beside Docker, a large data load) looks at free memory first and waits while macOS reports memory pressure.
- **Fit the work inside my usage limits.** Split it so each set of tasks finishes inside the five-hour window and the weekly limit, never start a step likely to run out midway, and stop only at a clean point (a pull request open, a decision recorded). When I say a limit is near, start nothing new.
- **Save tokens.** A build thread writes a short hand-over into project memory and closes after four to six pull requests, and a fresh thread continues from it. Two or three small pull requests with no database change share one browser check, run on the last of them; a database change, and anything I ask to see, gets its own.

## Models

- **The coordinator picks each thread's model and effort,** latest generation only (Opus 5.6, Sonnet 5.6, Haiku 5.5, Fable 5.2), following Anthropic's page "Choosing a model" (platform docs, 21 December 2026). Building on Opus 5.6 at medium, high for hard work; a well-scoped fix or spec-driven change on Sonnet 5.6 at medium; routine review on Sonnet 5.6 at medium and a sensitive change on Opus 5.6 at high; record-keeping and searching helpers on Haiku 5.5 or Sonnet 5.6; a major migration, large refactor or architecture plan on Fable 5.2. Raise effort one level before changing model, never past high. A change of model or effort means a fresh thread with a hand-over.
- **A paid test that could spend more than US$10 in one go needs my yes;** smaller ones go ahead with the expected cost said first and a report of what was spent after.

## Review and merging

- **Every pull request is reviewed once, on the version to be merged,** by the project's reviewer thread, a Claude that wrote none of it, following docs/code-review.md. The builder checks its own finished change once before opening the pull request. A thread merges its own pull request once the review of its head commit is clean and the required checks are green on that same commit, unless I said I want to see it first or the change drifted from its brief. Three review rounds without a clean result come to me. The reviewer thread is replaced after about fifteen reviews or one day, with a hand-over.

## My Mac

- **Before telling me a step needs my computer, check the repository's visibility.** A public repository's checks run on GitHub's machines; the Mac is only for what only it can do (browser walk-throughs, local data loads, and a production database push only where the project's automatic job cannot do it). A check queued while the repository was private is restarted by updating the branch with main, not by a re-run.
- **Remote Control has my standing go-ahead;** never ask whether I am at the Mac. A session opens by naming the project and the thread. Before each Mac step say what it is and roughly how long it takes, check the session is connected, close it after the step, and relay every permission prompt. If nothing comes back within ten minutes, check again, send once more, and report. Never print a secret: a command that touches one prints only its length, its host or whether it parses.

## Keeping the rules true

- **A gap or mistake in how we work is written down the same day** where it will be followed: these instructions for coordinator and project-wide rules, the repository's CLAUDE.md (by a small pull request) for rules every build thread follows, the master repository for rules every project shares, and project memory for current state. Say in one line what changed.
