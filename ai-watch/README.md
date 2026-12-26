# The check that the rules agree

What is left of the AI watch. From 21 to 26 December 2026 this folder also held a collector and three Claude agents that read what Anthropic publishes. The owner retired them on 26 December 2026 and now shares links in the AI Watch project himself; a session there reads each one and proposes what to change. The programs stay in this repository's history: commit `90f640d` is the last that holds them.

- `agree.py`, with its tests in `test_agree.py`, and `agree.json`: checks, with no model, that no two places contradict each other: every place names the models the shared rules name, and no place holds the words of a rule the owner took back (`agree.json` lists them, and the lines that may differ). It cannot see two sentences that disagree in other words.
- `snapshot.py`, with its tests in `test_snapshot.py`: gathers the places to compare: this repository's rule files and, from the private repository's `places-kept/`, the facts and the rule files kept no copy of here.
- `save.sh`, with its tests in `test_save.py`: saves the result in the private repository, also when another job saved something in between.

`.github/workflows/rules-agree.yml` runs them every three hours and keeps the list in `contradictions.json` of the private repository `ai-watch`. It turns red once when a new contradiction appears. When the owner takes back a rule, add its old words to `dropped` in `agree.json`.

The secret `AI_WATCG_GITHUB_TOKEN` (spelled as the owner stored it, and kept at the owner's request) opens only the repository `ai-watch`. This repository's logs are public, so the job prints counts and passed or failed, never a rule's words or a project's name.
