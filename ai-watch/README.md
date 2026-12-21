# The AI watch

The AI watch keeps the owner's way of working with Claude current. Each morning it reads what is new under the links the owner gave, works out whether, where and how each new thing applies to the rules in this repository, changes a rule itself where that is right, and tells the owner in one line. It is run by Claude agents that Anthropic hosts (managed agents) and paid from the owner's monthly API credit. The owner approved its plan on 21 December 2026; it replaces the weekly watch in `watch/`, which stays as it is until this one is finished.

It is being built step by step. What is here so far:

- `setup_check.py`, with its tests in `test_setup_check.py`: proves that the two keys the watch needs work, without ever showing them. `.github/workflows/ai-watch-setup-check.yml` runs it, and changing `run/setup-check.txt` asks GitHub to run it.
- `agents/reader.md`, `agents/judge.md`, `agents/second-reader.md`: the three agents, each a settings block and its instructions, in Anthropic's own file format. The reader says what a new page states. The judge writes one record for each finding: whether it applies, where, and how. The second reader tries to prove each record wrong. Every change to their wording is a change to these files.
- `environments/watch.yaml`: the agents' container. It can open only the sites the watch follows.
- `checks.py`, with its tests in `test_checks.py`: the program that opens every quote, file and line an agent names and refuses a finding, a record or a verdict that does not hold. No model is involved. Only a record with the outcome `fix_now` may carry a change to a shared rule file.
- `model_test.py`, with its tests in `test_model_test.py`: runs the same real material through each candidate model, every session under its own spend cap, and marks what comes back against an answer key. `run/model-test.json` names the rounds, their caps and the ceiling of the whole test, and `.github/workflows/ai-watch-model-test.yml` runs a round: when the file changes, or when a session asks for one. Before any session starts, a run sets its caps aside in the private repository; it is refused when what earlier runs cost plus those caps would pass the ceiling.
- `carry.py`, with its tests in `test_carry.py`: decides, by fixed rules and with no model, which of the day's accepted changes are made in this repository's shared rule files. A change is carried only when its record says `fix_now`, the second reader's verdict is `stands`, the old line is word for word the line the file holds today, a rule that carries the owner's date still carries it, and the day stays under its limit of changes. Everything else is listed with its reason for the owner's morning message. No job uses it yet.
- `save.sh`, with its tests in `test_save.py`: saves what a job wrote into the private repository, on top of whatever another job saved in between, and on a spare branch when the main branch refuses, so that what a paid session wrote is not lost.
- `requirements.txt`: Anthropic's library and what it needs, each pinned to its fingerprint.

Where things are kept:

- This folder holds the watch's programs and the agents' instructions. It is public, like the rest of this repository.
- The private repository `ai-watch` holds what the watch read and found: the pages' texts, its findings and its proposals. Nothing in it becomes a rule by itself. It also holds the model test's material and answer key (`tests/`), what each test session wrote and cost (`runs/`), and `control/`: the file in which Anthropic's command line tool records the agents' ids, and what the tool said the last time it ran. Those name the owner's Console workspace, so they are never kept here.
- The two keys are this repository's secrets `AI_WATCH_ANTHROPIC_API_KEY` (a Claude key that works only in the watch's own Console workspace, which has its own monthly spend limit) and `AI_WATCG_GITHUB_TOKEN` (a GitHub key that opens only the repository `ai-watch`). The second name is spelled as the owner stored it, and the owner asked to keep it (21 December 2026).

This repository's logs are public. A watch job prints counts, costs and passed or failed. It never prints a key, a workspace's id, the name of another private repository or the text of a page.
