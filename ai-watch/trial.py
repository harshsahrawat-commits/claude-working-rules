"""Tries a change of the AI watch on real material before any morning's run uses it.

A trial runs the daily program's own code and the agents' instructions as they stand on a branch, so what passes
here is what the mornings get. Its material lies in the private repository, on a branch that run/trial.json names,
under `trials/<trial>/`. Each arm of a trial is one way of doing the work:

- kind `second`: records (records.json) are read a second time, and the verdicts are marked against key.json, which
  says for each record whether it is right or was made wrong on purpose. `batch` is how many records one session
  reads, `send_back` whether what the checks refuse is told once, `instructions` another text for the agent.
- kind `chain`: the reader, the judge and the second reader run on the trial's items as in the morning.

With `memory` an arm's agents get memory stores of the trial's own, written from its `answers/`, `open-list.json` and
`days/` (remember.py).

The caps are set aside under the trial's ceiling and under the month's limit before the first session. The log is
public: it gets names of arms, counts and cents. Everything else goes to the private repository, under `runs/`.

    python3 ai-watch/trial.py --plan <run/trial.json> --data <ai-watch checkout> --inputs <trials/<trial>> --out <folder>
        --master . --lock ai-watch/claude-lock.json --repo-url <address> [--reserve]

Tests: ai-watch/test_trial.py.
"""
import argparse
import concurrent.futures
import datetime
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import daily  # noqa: E402

KINDS = ("second", "chain")
AGENT_FILES = {"reader": "reader.md", "judge": "judge.md", "second": "second-reader.md"}
PLAIN = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")


def stop(sentence):
    raise SystemExit("trial: " + sentence)


def instructions(text):
    """An agent's file without the settings at its top."""
    parts = text.split("\n---\n", 1)
    if not text.startswith("---\n") or len(parts) != 2 or not parts[1].strip():
        stop("an agent's file has no instructions under its settings")
    return parts[1].strip() + "\n"


def read_plan(plan):
    """The arms, or a refusal that names the line that is wrong."""
    if not isinstance(plan, dict) or not PLAIN.fullmatch(str(plan.get("trial"))):
        stop("the trial has no plain name")
    arms = plan.get("arms")
    if not isinstance(arms, list) or not arms:
        stop("the trial names no arms")
    mt, names = daily._module("model_test"), set()
    for arm in arms:
        name = str(arm.get("name"))
        if not PLAIN.fullmatch(name) or name in names:
            stop("an arm's name is missing, not plain or used twice")
        names.add(name)
        if arm.get("kind") not in KINDS:
            stop(f"{name}: the kind is second or chain")
        roles = arm.get("roles")
        if not isinstance(roles, dict) or ("second" not in roles) or \
                (arm["kind"] == "chain" and not {"reader", "judge", "look"} <= set(roles)):
            stop(f"{name}: its roles are not named")
        for role, e in roles.items():
            if e.get("model") not in mt.MODELS or e.get("effort") not in mt.EFFORTS:
                stop(f"{name}, {role}: a model or an effort the plan may not name")
            if not daily._whole(e.get("cap_cents"), 1, 2000) or not daily._whole(e.get("minutes"), 1, 120):
                stop(f"{name}, {role}: cap_cents or minutes is out of range")
        if not daily._whole(roles["second"].get("batch"), 1, 1000):
            stop(f"{name}: the second reader's batch is a whole number")
    if not daily._whole(plan.get("ceiling_cents"), 1, 1000):
        stop("ceiling_cents is a whole number up to 1000: a dearer trial needs the owner's word")
    if caps(arms) > plan["ceiling_cents"]:
        stop("the arms' caps pass the trial's ceiling")
    return arms


def caps(arms):
    return sum(e["cap_cents"] for arm in arms for e in arm["roles"].values())


def entries_of(arm, inputs):
    """The daily program's entries for an arm, each with its agent's instructions as they stand here."""
    out = []
    for name, e in arm["roles"].items():
        role = "second" if name == "look" else name
        own = arm.get("instructions", {}).get(name)
        if own:
            with open(os.path.join(inputs, own), encoding="utf-8") as f:
                text = f.read()
        else:
            with open(os.path.join(HERE, "agents", AGENT_FILES[role]), encoding="utf-8") as f:
                text = instructions(f.read())
        out.append(dict(e, role=role, name=name, system=text))
    return out


def reserve(plan, arms, data, out, month_cap):
    mt, total = daily._module("model_test"), caps(arms)
    if os.path.exists(os.path.join(out, "started.json")):
        stop("this run's folder holds a reservation already")
    before = mt.spent_before(os.path.dirname(os.path.abspath(out)))
    if before + total > plan["ceiling_cents"]:
        stop(f"this trial's runs cost {before} cents and these caps are {total}: above its ceiling")
    month = daily.month_spent(data, os.path.basename(out)[:7])
    if month + total > month_cap:
        stop(f"this month cost {month} cents and these caps are {total}: above the month's limit")
    daily._dump(os.path.join(out, "started.json"), {"arms": [a["name"] for a in arms], "caps": total})
    return f"reserved: caps of {total} cents; this trial cost {before} before, this month {month}"


# ------------------------------------------------------------------ marking

def mark(key, verdicts):
    """What the verdicts say about each record, against the key: counts and lists of findings."""
    said = {v.get("finding"): v.get("verdict") for v in verdicts if isinstance(v, dict)}
    out = {"caught": [], "let_through": [], "right_stands": [], "false_alarm": [], "no_verdict": []}
    for fid, k in key.items():
        if said.get(fid) not in ("stands", "wrong"):
            out["no_verdict"].append(fid)
        elif k["expected"] == "wrong":
            out["caught" if said[fid] == "wrong" else "let_through"].append(fid)
        else:
            out["right_stands" if said[fid] == "stands" else "false_alarm"].append(fid)
    return out


def written(folder):
    """Every verdict the sessions wrote, a later one in place of an earlier one, whether the checks took it or not."""
    sr, by_id = daily._module("second_reading"), {}
    for home, _, files in sorted(os.walk(folder)):
        if os.path.basename(home) == "outputs":
            for name in (sr.VERDICTS, sr.CORRECTED):
                doc = daily._load(os.path.join(home, name))
                for v in (doc.get("verdicts") if isinstance(doc, dict) else None) or []:
                    if isinstance(v, dict) and isinstance(v.get("finding"), str):
                        by_id[v["finding"]] = v
    return list(by_id.values())


def run_second(arm, entries, part, out, inputs, run_role):
    checks, sr, mt = daily._module("checks"), daily._module("second_reading"), daily._module("model_test")
    records = daily._load(os.path.join(inputs, "records.json"))["records"]
    findings = daily._load(os.path.join(inputs, "findings.json"))["findings"]
    key = daily._load(os.path.join(inputs, "key.json"))
    if arm.get("only"):
        records = [r for r in records if r["finding"] in arm["only"]]
        key = {k: v for k, v in key.items() if k in arm["only"]}
    entry = next(e for e in entries if e["name"] == "second")

    def once(e, folder, home, again=None):
        return run_role(e, folder, home, again if arm.get("send_back", True) else None)

    verdicts, facts, problems = sr.read_again(part, out, records, findings, entry, once, checks.Snapshot(part),
                                              checks, entry["batch"], mt.OUTPUTS)
    daily._dump(os.path.join(out, "verdicts.json"), {"verdicts": verdicts})
    marks = {"held": mark(key, verdicts), "written": mark(key, written(os.path.join(out, "second")))}
    said = "; ".join(f"{what}: " + ", ".join(f"{k.replace('_', ' ')} {len(v)}" for k, v in m.items())
                     for what, m in marks.items())
    return {"facts": facts, "marks": marks, "problems": problems, "said": said,
            "costs": {"second": facts["cost_cents"]}, "end": facts["end"]}


def run_chain(arm, entries, part, out, master, today, run_role):
    result = daily.run_part({"part": part, "out": out, "entries": entries, "carry": daily.real_carry(master),
                             "today": today}, run_role)
    items = [i["item"] for i in (daily._load(os.path.join(part, "day", "index.json")) or {}).get("items", [])]
    said = daily.public_summary(result, {"items": items, "day": today, "links": []})
    ends = sorted(set(result["ends"].values()))
    return {"costs": result["costs"], "ends": result["ends"], "problems": result["problems"], "said": said,
            "end": "end_turn" if ends == ["end_turn"] else ", ".join(str(e) for e in ends)}


def summary_of(arm, report):
    """The arm's line for the money count: a role that started with no known cost counts its cap."""
    cost = 0
    for role, e in arm["roles"].items():
        if role in report["costs"]:
            cost += report["costs"][role]
        elif arm["kind"] == "second" or role in report.get("ends", {}):
            cost += e["cap_cents"]
    return {"name": arm["name"], "started": True, "cost_cents": cost, "cap_cents": caps([arm]), "end": report["end"],
            "said": report["said"], "problems": report["problems"]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    for name in ("--plan", "--data", "--out"):
        ap.add_argument(name, required=True)
    for name in ("--inputs", "--master", "--lock", "--repo-url"):
        ap.add_argument(name)
    ap.add_argument("--reserve", action="store_true")
    args = ap.parse_args(argv)
    plan = daily._load(args.plan)
    arms = read_plan(plan)
    if args.reserve:
        limit = daily._load(os.path.join(HERE, "run", "daily.json"))["month_cap_cents"]
        print("trial: " + reserve(plan, arms, args.data, args.out, limit), flush=True)
        return 0
    if (daily._load(os.path.join(args.out, "started.json")) or {}).get("caps") != caps(arms):
        stop("these arms' caps were not set aside")
    token, api_key = os.environ.get("AI_WATCG_GITHUB_TOKEN", ""), os.environ.get("ANTHROPIC_API_KEY", "")
    if not token or not api_key:
        stop("one of the two keys is not in the environment")
    with open(args.lock, encoding="utf-8") as f:
        ids = daily._module("model_test").ids_from_lock(json.load(f))
    import anthropic
    client = anthropic.Anthropic(max_retries=5)
    for name in ("checks", "second_reading"):
        daily._module(name)
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    memory, no_memory = {}, None
    if any(arm.get("memory") for arm in arms):       # made once, before the arms start side by side, and of this trial alone
        try:
            memory, _ = daily._module("remember").prepare(client, args.inputs, f" (trial {plan['trial']})")
        except (Exception, SystemExit) as error:     # it stops only the arms that need it, and they spend nothing
            no_memory = error

    def one(arm):
        out = os.path.join(args.out, arm["name"])
        part = os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "trial-" + arm["name"])
        shutil.rmtree(part, ignore_errors=True)
        try:
            for folder in ("day", "places"):
                shutil.copytree(os.path.join(args.inputs, folder), os.path.join(part, folder))
            entries = entries_of(arm, args.inputs)
            if arm.get("memory") and no_memory is not None:
                raise RuntimeError("the memory stores could not be written") from no_memory
            if arm.get("memory"):                    # what the trial's own answers/ and days/ say, in stores of its own
                for e in entries:
                    e["memory"] = memory.get(e["role"], [])
            run_role = daily.real_runner(client, ids, args.data, args.repo_url, token, [token, api_key],
                                         prefix=f"trial/{arm['name']}/", test=plan["trial"])

            def named(e, folder, home, again=None):
                return run_role(e, folder, home, again)
            report = run_second(arm, entries, part, out, args.inputs, named) if arm["kind"] == "second" else \
                run_chain(arm, entries, part, out, args.master, today, named)
        except (Exception, SystemExit) as error:     # one arm that breaks never stops the others or loses their count
            daily._dump(os.path.join(out, "stopped.json"), {"error": repr(error)})
            started = not (arm.get("memory") and no_memory is not None)
            report = {"costs": {}, "ends": {r: "stopped" for r in arm["roles"]} if started else {}, "end": "stopped", "problems":
                      [f"the arm stopped ({type(error).__name__})"], "said": "stopped"}
        daily._dump(os.path.join(out, "report.json"), report)
        line = summary_of(arm, report)
        print(f"arm {arm['name']}: ended {line['end']}, {line['cost_cents']} of {line['cap_cents']} cents; "
              f"{line['said']}", flush=True)
        return line

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        lines = list(pool.map(one, arms))
    daily._dump(os.path.join(args.out, "summary.json"), lines)
    problems = [f"{line['name']}: {p}" for line in lines for p in line["problems"]]
    print("Problem report: " + ("; ".join(problems) if problems else "none"), flush=True)
    return 1 if any(line["end"] == "stopped" for line in lines) else 0


if __name__ == "__main__":
    sys.exit(main())
