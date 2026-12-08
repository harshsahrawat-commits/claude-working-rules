#!/usr/bin/env python3
"""Builds the weekly page: puts watch/page-data.json into watch/page.html and writes watch/work/page.html,
the file the run publishes to the standing page named in watch/TASK.md. The page shows the data as text,
never as markup, so nothing in the data can change the page itself.

page-data.json holds: updated, next_run, sources [{group, name, url, pages, pages_label, note}] and weeks,
newest first: [{date, first_pass (one line while the first pass is open), answer_note (where to answer, when not
that Saturday's session), read {direct, firecrawl, not_read}, groups [{group, pages, changed}],
retirements [item], items [item], repeated [item with quotes [{file, line, text}]], not_read [{url, why}],
checks [{check, result, note}]}], where an item is {n, title, anthropic, link, page_date, today, change, why,
recommend, answer}.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "page-data.json"), encoding="utf-8") as f:
    data = json.load(f)
with open(os.path.join(HERE, "page.html"), encoding="utf-8") as f:
    page = f.read()
start = page.index('<script type="application/json" id="data">') + len('<script type="application/json" id="data">')
end = page.index("</script>", start)
blob = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/")
os.makedirs(os.path.join(HERE, "work"), exist_ok=True)
with open(os.path.join(HERE, "work", "page.html"), "w", encoding="utf-8") as f:
    f.write(page[:start] + "\n" + blob + "\n" + page[end:])
print("watch/work/page.html written (%d weeks)" % len(data.get("weeks", [])))
