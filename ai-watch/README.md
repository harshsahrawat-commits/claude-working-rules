# The AI watch

The AI watch keeps Harsh's way of working with Claude current. Each morning it reads what is new under the links he gave, works out whether, where and how each new thing applies to the rules in this repository, changes a rule itself where that is right, and tells him in one line. It is run by Claude agents that Anthropic hosts (managed agents) and paid from his monthly API credit. Harsh approved its plan on 21 December 2026; it replaces the weekly watch in `watch/`, which stays as it is until this one is finished.

It is being built step by step. What is here so far:

- `setup_check.py`, with its tests in `test_setup_check.py`: proves that the two keys the watch needs work, without ever showing them. `.github/workflows/ai-watch-setup-check.yml` runs it.
- `run/setup-check.txt`: changing this file asks GitHub to run the check.

Where things are kept:

- This folder holds the watch's programs and, later, the agents' instructions. It is public, like the rest of this repository.
- The private repository `ai-watch` holds what the watch read and found: the pages' texts, its findings and its proposals. Nothing in it becomes a rule by itself.
- The two keys are this repository's secrets `AI_WATCH_ANTHROPIC_API_KEY` (a Claude key that works only in the Console workspace "AI watch", which has its own monthly spend limit) and `AI_WATCG_GITHUB_TOKEN` (a GitHub key that opens only the repository `ai-watch`). The second name is spelled as the owner stored it, and the owner asked to keep it (21 December 2026).

This repository's logs are public. A watch job prints counts, costs and passed or failed. It never prints a key, a workspace's id, the name of another private repository or the text of a page.
