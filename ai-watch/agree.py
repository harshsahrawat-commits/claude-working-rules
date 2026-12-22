"""Checks that no two places of the owner's rules contradict each other. No model is involved.

The owner's rule (18 December 2026): "any two places cannot have contradictory rules". A program cannot read
two sentences and know that they disagree, so this one checks what can be checked for certain:

  - every place that names a model names the version the shared rules name (the line of working-rules.md that
    begins "Choose the model for the job, latest generation only (...)" is the source);
  - no place still holds the words of a rule the owner took back (the list in ai-watch/agree.json);
  - after a change, the replaced line is not left standing word for word in another place.

Everything else stays with the judge, who must name every place that says the same thing. A line that tells
the history ("in place of Opus 5.5") is no contradiction, and agree.json lists the lines that may differ.

  python3 ai-watch/agree.py --places <folder> --report <file.json>

<folder> is the day's snapshot (ai-watch/snapshot.py); its facts/ describe, so they are not compared. The
report holds the lines; the public log gets counts. Tests: ai-watch/test_agree.py.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RULES = "master/working-rules.md"
NAMED = re.compile(r"latest generation only \(([^)]*)\)")
MODEL = re.compile(r"\b(Opus|Sonnet|Haiku|Fable) (\d+(?:\.\d+)?)\b|\bclaude-(opus|sonnet|haiku|fable)-(\d+)(?:-(\d)(?!\d))?")
HISTORY = re.compile(r"\b(?:in place of|instead of|moved\b[^.;]*?\bfrom|replaced|came after)\b")
LONG_ENOUGH = 40


class Broken(Exception):
    pass


def facts():
    with open(os.path.join(HERE, "agree.json"), encoding="utf-8") as f:
        return json.load(f)


def _models(line):
    """(family, version, where it stands) of every model a line names."""
    for m in MODEL.finditer(line):
        if m.group(1):
            yield m.group(1), m.group(2), m.start()
        else:
            yield m.group(3).capitalize(), m.group(4) + (f".{m.group(5)}" if m.group(5) else ""), m.start()


def named(texts):
    found = NAMED.search(texts.get(RULES, ""))
    models = {family: version for family, version, _ in _models(found.group(1))} if found else {}
    if not models:
        raise Broken("the shared rules no longer name the current models where this check reads them")
    return models


def _is_history(line, at):
    """True when words that tell what was before stand right before the model. A comma, a bracket, a colon or
    "to" ends what they speak of, so a second model later in the sentence is read as today's."""
    sentence = re.split(r"(?<=[.;])\s", line[:at])[-1]
    said = list(HISTORY.finditer(sentence))
    return bool(said) and not re.search(r"[),:]|\bto\b", sentence[said[-1].end():])


def _holds(pattern, line):
    """True when the line sets the dropped rule. A line that forbids it ("never pass --effort max") does not."""
    for m in re.finditer(pattern, line, re.I):
        clause = re.split(r"[.;:,]\s", line[:m.start()])[-1]
        if not re.search(r"\b(?:never|not|don't)\b", clause, re.I):
            return True
    return False


def contradictions(texts, table):
    """Every line that says otherwise than the rules today: file, line, its words, and what is wrong."""
    current, out = named(texts), []
    for file in sorted(texts):
        allowed = [a["contains"] for a in table["allowed"] if a["file"] == file]
        for number, line in enumerate(texts[file].split("\n"), 1):
            if any(words in line for words in allowed):
                continue
            wrong = {f"names {family} {version}, the shared rules name {family} {current[family]}"
                     for family, version, at in _models(line)
                     if family in current and version != current[family] and not _is_history(line, at)}
            wrong |= {f"still holds a rule dropped on {d['since']}: {d['what']}"
                      for d in table["dropped"] if _holds(d["pattern"], line)}
            out += [{"file": file, "line": number, "words": line.strip(), "what": what} for what in sorted(wrong)]
    return out


def introduced(before, after, replaced, table):
    """The contradictions a change brings: those not there before it, and its old lines left in other places."""
    known = {(c["file"], c["words"], c["what"]) for c in contradictions(before, table)}
    new = [c for c in contradictions(after, table) if (c["file"], c["words"], c["what"]) not in known]
    old = {line.strip() for line in replaced if len(line.strip()) >= LONG_ENOUGH}
    for file in sorted(after):
        for number, line in enumerate(after[file].split("\n"), 1):
            if line.strip() in old:
                new.append({"file": file, "line": number, "words": line.strip(), "what": "still holds the line that was replaced"})
    return new


def read(places):
    """The rule files of a snapshot: {path under places/: text}."""
    texts = {}
    for root, dirs, files in os.walk(places):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in files:
            path = os.path.relpath(os.path.join(root, name), places).replace(os.sep, "/")
            if path.startswith("facts/") or path == "README.md" or not name.endswith((".md", ".json")):
                continue
            with open(os.path.join(root, name), encoding="utf-8") as f:
                texts[path] = f.read()
    return texts


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--places", required=True)
    ap.add_argument("--report", required=True)
    args = ap.parse_args(argv)
    try:
        got = contradictions(read(args.places), facts())
    except Broken as error:
        print(f"contradictions: stopped: {error}")
        return 2
    with open(args.report, "w", encoding="utf-8") as f:
        json.dump({"contradictions": got}, f, indent=1, ensure_ascii=False)
    print(f"contradictions between places: {len(got)} in {len({c['file'] for c in got})} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
