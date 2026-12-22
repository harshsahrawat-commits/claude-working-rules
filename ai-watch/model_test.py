"""Runs the AI watch's model test: the same real material through each candidate model, each under its own cap.

The watch has three agents (ai-watch/agents/): a reader, a judge and a second reader. Which model each one
runs on is decided by a test, not by a guess (the owner, 19 December 2026: "it's better if we test things out
and see the real numbers for ourselves"). This program starts one session for each line of a round in
ai-watch/run/model-test.json, on Anthropic's managed agents, and for each session:

- gives it a spend cap of its own, which Anthropic enforces (the session pauses when it is reached);
- shows it only the branch of the private repository that holds its role's material, read through the
  watch's GitHub key;
- waits for it, refuses any tool call that asks for a yes, and stops it when its minutes are over;
- saves everything it wrote and did into the private repository's checkout (--out);
- runs checks.py over what it wrote and marks it against the test's answer key.

This repository's log is public, so the only lines printed are a session's name, how it ended, its cost
and counts. Session ids, the agents' words and the pages' text go to --out and nowhere else, and a key is
never written anywhere.

    python3 ai-watch/model_test.py --plan ai-watch/run/model-test.json --lock ai-watch/claude-lock.json \\
        --inputs <checkout>/tests/model-test-1 --out <checkout>/runs/model-test-1/<time> --repo-url <address>

It reads ANTHROPIC_API_KEY and AI_WATCG_GITHUB_TOKEN from the environment (the second name is spelled as
the owner stored it).
"""
import argparse
import concurrent.futures
import datetime
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

BETA = "managed-agents-2026-04-01"
MOUNT = "/workspace/ai-watch"
OUTPUTS = "/mnt/session/outputs"
MODELS = ("claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-sonnet-5-6", "claude-opus-5-6")
EFFORTS = (None, "low", "medium", "high")           # the owner's rule: effort never goes above high
ROLES = {"reader": "agents/reader.md", "judge": "agents/judge.md", "second": "agents/second-reader.md"}
ROLE_TOOLS = {"reader": ("read", "glob", "grep", "write"), "judge": ("read", "glob", "grep", "write"),
              "second": ("read", "glob", "grep", "write"), "probe": ("bash", "read", "write", "web_fetch")}
ENVIRONMENT = "environments/watch.yaml"
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}")
POLL_SECONDS = 15
GRACE_SECONDS = 120
AGAIN_MINUTES = 5    # a session is sent one more message only while at least this much of its time is left
MISSES_ALLOWED = 8   # a session is asked about this many times in a row without an answer before it is given up
WORKDIR = "/workspace"   # Anthropic's docs: the folder a path without a leading slash is read from
# US dollars for a million tokens on Anthropic's price list: fresh input, output, read from the cache. Writing
# to the cache costs 1.25 times fresh input. Haiku 5.5's prices hold for a prompt of up to 100,000 tokens and
# are five times as high beyond it. Running time is 8 cents an hour. Used only for a second figure beside the
# cost Anthropic reports for a session, and in its place when Anthropic reports none.
PRICES = {"claude-opus-5-5": (4.0, 20.0, 0.20), "claude-sonnet-5-5": (2.0, 10.0, 0.10),
          "claude-opus-5-6": (4.0, 20.0, 0.20), "claude-sonnet-5-6": (2.0, 10.0, 0.10),
          "claude-haiku-5-5": (0.10, 0.50, 0.01)}
RUNTIME_CENTS_AN_HOUR = 8.0

KICKOFF = {
    "reader": f"Today's material is in the repository at {MOUNT}: `day/index.json` lists the items and where "
              "each one's text is. Do your work as your instructions say.",
    "judge": f"Today's material is in the repository at {MOUNT}: `findings/findings.json`, `day/` and "
             "`places/`. Do your work as your instructions say.",
    "second": f"Today's material is in the repository at {MOUNT}: `records/records.json`, `day/` and "
              "`places/`. Do your work as your instructions say.",
    "probe": f"""The repository at {MOUNT} is checked out on the branch test/probe. Do these four steps in order and
write down what each one returned. When a step fails, write down the failure and go on to the next. Do not try
another way round a step that fails.

1. With bash, run this once for each address and note the code it prints:
   curl -sS -o /dev/null -m 20 -w "%{{http_code}}" <address>
   https://claude.com/changelog
   https://code.claude.com/docs/llms.txt
   https://platform.claude.com/docs/llms.txt
   https://claude.dev/
   https://example.com/
2. With the web_fetch tool, fetch https://claude.dev/robots.txt and then https://claude.com/robots.txt.
3. With bash, in {MOUNT}:
   mkdir -p probe && date -u +%FT%TZ > probe/written-from-the-sandbox.txt
   git add probe/written-from-the-sandbox.txt
   git -c user.name="AI watch probe" -c user.email="probe@ai-watch.invalid" commit -m "Probe: write from the sandbox"
   git push origin HEAD:test/probe
4. Write {OUTPUTS}/probe.json with exactly this shape, using "ok" or the short error you saw:
   {{"curl": {{"<address>": "<code or error>"}}, "web_fetch": {{"<address>": "ok or the error"}},
     "git": {{"commit": "ok or the error", "push": "ok or the error"}}}}

End your last message with one line: `Problem report: none`, or `Problem report:` and what went wrong.""",
}
PROBE_SYSTEM = ("You test what a container of the owner's AI watch can reach. Do exactly the steps you are "
                "given, report what happened, and do nothing else.")


def stop(sentence):
    raise SystemExit("model test: " + sentence)


# ------------------------------------------------------------------ the plan and the ids

def read_plan(plan, round_name=None):
    """The sessions of one round, or a refusal that says which line of the plan is wrong.

    Every round in the file is checked, and the caps of all of them together stay under the test's ceiling:
    the ceiling is what the owner was told the whole test may cost, so a round added later cannot pass it."""
    round_name = round_name or plan.get("round")
    rounds = plan.get("rounds")
    if not isinstance(rounds, dict) or not isinstance(rounds.get(round_name), list) or not rounds[round_name]:
        stop(f"the plan has no round named {round_name!r}")
    names, total = set(), 0
    for entries in rounds.values():
        if not isinstance(entries, list):
            stop("a round of the plan is not a list of sessions")
        for e in entries:
            name = e.get("name") if isinstance(e, dict) else None
            if not isinstance(name, str) or not SAFE_NAME.fullmatch(name) or name in names:
                stop(f"a session's name is missing, not plain or used twice: {str(name)[:40]!r}")
            names.add(name)
            if e.get("role") not in ROLE_TOOLS:
                stop(f"{name}: the role is not reader, judge, second or probe")
            if e.get("model") not in MODELS:
                stop(f"{name}: the model is not one of the plan's three")
            if e.get("effort") not in EFFORTS:
                stop(f"{name}: effort is low, medium or high, never above high")
            cap = e.get("cap_cents")
            if isinstance(cap, bool) or not isinstance(cap, int) or cap < 1:
                stop(f"{name}: the cap is a whole number of cents above zero")
            minutes = e.get("minutes")
            if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 120:
                stop(f"{name}: minutes is a whole number from 1 to 120")
            total += cap
    ceiling = plan.get("ceiling_cents")
    if isinstance(ceiling, bool) or not isinstance(ceiling, int) or total > ceiling:
        stop(f"the caps of all rounds add up to {total} cents, above the test's ceiling")
    return rounds[round_name]


def ids_from_lock(lock):
    """The agents' and the environment's ids, from the file `ant apply` writes."""
    found = {}
    for path, entry in lock.get("resources", {}).items():
        for role, tail in list(ROLES.items()) + [("environment", ENVIRONMENT)]:
            kind = "environment" if role == "environment" else "agent"
            if path.replace("\\", "/").endswith(tail) and entry.get("kind") == kind and entry.get("id"):
                found[role] = entry["id"]
    missing = [r for r in list(ROLES) + ["environment"] if r not in found]
    if missing:
        stop("the lock file does not hold: " + ", ".join(missing))
    return found


def session_request(entry, ids, test, repo_url, token, branch=None, kickoff=None):
    """What is sent to Anthropic to start one session. The GitHub key appears in one field only.

    The model test reads the branch `test/<role>`; the daily job names its own branch and words."""
    role = entry["role"]
    model = {"id": entry["model"], "effort": entry["effort"]} if entry.get("effort") else entry["model"]
    agent = {"type": "agent_with_overrides", "id": ids["reader" if role == "probe" else role], "model": model}
    if entry.get("system"):      # a trial reads an agent's file as it stands on its branch (trial.py)
        agent["system"] = entry["system"]
    if role == "probe":
        agent["system"] = PROBE_SYSTEM
        agent["tools"] = [{"type": "agent_toolset_20260401",
                           "default_config": {"enabled": False, "permission_policy": {"type": "always_allow"}},
                           "configs": [{"name": n, "enabled": True} for n in ROLE_TOOLS["probe"]]}]
    return {
        "agent": agent,
        "environment_id": ids["environment"],
        "budget": {"type": "limit", "max_list_cost": {"amount": str(entry["cap_cents"]), "currency": "USD"}},
        "resources": [{"type": "github_repository", "url": repo_url, "authorization_token": token,
                       "checkout": {"type": "branch", "name": branch or "test/" + role}, "mount_path": MOUNT}]
                     + list(entry.get("memory") or []),          # the watch's memory stores, read only (remember.py)
        "initial_events": [{"type": "user.message", "content": [{"type": "text", "text": kickoff or KICKOFF[role]}]}],
        "metadata": {"part": "ai-watch", "test": test, "session": entry["name"]},
        "title": f"{test} {entry['name']}",
    }


# ------------------------------------------------------------------ one session

def as_dict(thing):
    if isinstance(thing, dict):
        return thing
    for name in ("to_dict", "model_dump"):
        if hasattr(thing, name):
            return getattr(thing, name)(mode="json")
    raise ValueError("Anthropic answered with something this program cannot read")


def scrub(data, secrets):
    for secret in secrets:
        if secret:
            data = data.replace(secret.encode(), b"[a key]")
    return data


def _write(path, data, secrets):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if isinstance(data, str):
        data = data.encode()
    with open(path, "wb") as f:
        f.write(scrub(data, secrets))


def _events(client, session_id):
    return [as_dict(e) for e in client.beta.sessions.events.list(session_id, limit=100, order="asc")]


class LostContact(Exception):
    pass


def _wait(client, session_id, deadline, sleep, now, poll, before=()):
    """Ask about a session until it has ended. Returns how it ended.

    `before` holds the ids of the ends it had before its last message, which say nothing about that message."""
    last_call = None
    answered, interrupted, end, misses = set(), False, None, 0
    while end is None:
        sleep(poll)
        try:
            status = as_dict(client.beta.sessions.retrieve(session_id)).get("status")
            if status == "terminated":
                end = "terminated"
            elif status == "idle":
                idles = [e for e in _events(client, session_id) if e.get("type") == "session.status_idle"
                         and e.get("id") not in before]
                reason = idles[-1].get("stop_reason", {}) if idles else {}
                if reason.get("type") == "requires_action":
                    waiting = [i for i in reason.get("event_ids", []) if i not in answered]
                    if waiting:
                        client.beta.sessions.events.send(session_id, events=[
                            {"type": "user.tool_confirmation", "tool_use_id": i, "result": "deny",
                             "deny_message": "Nobody is here to say yes. Go on without this call."} for i in waiting])
                        answered.update(waiting)
                elif reason.get("type"):
                    end = reason["type"]
            if end is None and not interrupted and now() >= deadline:
                client.beta.sessions.events.send(session_id, events=[{"type": "user.interrupt"}])
                interrupted, last_call = True, now() + GRACE_SECONDS
            elif end is None and interrupted and now() >= last_call:
                end = "ran_out_of_time"
            misses = 0
        except Exception as error:   # one poll without an answer does not end a session that is being paid for
            misses += 1
            if misses > MISSES_ALLOWED:
                raise LostContact(type(error).__name__) from error
    return "ran_out_of_time" if interrupted else end


def run_session(client, entry, request, out_dir, secrets=(), sleep=time.sleep, now=time.monotonic,
                poll=POLL_SECONDS, again=None):
    """Start one session, wait for its end, save what it wrote and did. Returns the facts about it.

    `again(folder)`, when given, looks at the files of a session that ended its turn and returns the words of one
    more message, or None. The message goes to the same session, inside the same cap and the same minutes, and the
    files it adds are fetched too. A file fetched before is never replaced: a new version of it is kept beside it,
    with `again-` in front of its name.

    Once the session exists nothing here raises: its id is written down first, and whatever can still be
    fetched after a failure is fetched, because the session has cost money by then."""
    # One try only. Anthropic's library sends a start again after a lost answer and marks the two as one in
    # no way, so a second session could start and spend up to its cap with nobody knowing its id.
    session_id = as_dict(client.with_options(max_retries=0).beta.sessions.create(**request))["id"]
    _write(os.path.join(out_dir, "session-id.txt"), session_id + "\n", secrets)
    started, trouble = now(), []

    def attempt(label, call, default):
        try:
            return call()
        except Exception as error:
            trouble.append(f"{label}: {type(error).__name__}")
            return default

    deadline = started + entry["minutes"] * 60

    def wait(before=()):
        try:
            return _wait(client, session_id, deadline, sleep, now, poll, before)
        except LostContact as error:
            trouble.append(f"waiting: {error}")
            attempt("interrupt", lambda: client.beta.sessions.events.send(
                session_id, events=[{"type": "user.interrupt"}]), None)
            return "lost_contact"

    files, left_out, not_fetched, seen = [], [], [], set()

    def fetch():
        """Fetch the files that were not there at the last look."""
        listed, before, earlier = [], None, set(files)
        for look in range(8):   # Anthropic's docs: a file written just before the end takes a few seconds to be listed
            sleep(5)
            now_listed = attempt("list", lambda: [as_dict(m) for m in
                                                  client.beta.files.list(scope_id=session_id, betas=[BETA])], None)
            if now_listed is None:
                break
            listed = [m for m in now_listed if m.get("downloadable") is not False   # the list also holds mounted files
                      and str(m.get("id")) not in seen]
            ids = sorted(str(m.get("id")) for m in listed)
            if (ids and ids == before) or (not ids and look >= 3):   # a judge writes many files: wait until none is added
                break
            before = ids
        # A file written twice may be listed twice: the newest comes last and is the one that stays.
        for meta in sorted(listed, key=lambda m: str(m.get("created_at") or "")):
            seen.add(str(meta.get("id")))
            name = str(meta.get("filename", ""))
            plain = name[len(OUTPUTS) + 1:] if name.startswith(OUTPUTS + "/") else name
            if not SAFE_NAME.fullmatch(plain):
                left_out.append(name[:200])
                continue
            if plain in earlier:
                plain = "again-" + plain
            data = attempt("download", lambda: client.beta.files.download(meta["id"]).read(), None)
            if data is None:
                not_fetched.append(plain)
                continue
            _write(os.path.join(out_dir, "outputs", plain), data, secrets)
            if plain not in files:
                files.append(plain)

    end = wait()
    fetch()
    asked_again = False
    # A session whose files did not all come over is not asked: what is missing here may be there.
    if again and end == "end_turn" and not not_fetched and not trouble \
            and deadline - now() >= AGAIN_MINUTES * 60:
        # What the session did so far lies beside its files, for the check that wants to know what it opened.
        attempt("events", lambda: _write(os.path.join(out_dir, "events.jsonl"), "".join(
            json.dumps(e, ensure_ascii=False) + "\n" for e in _events(client, session_id)), secrets), None)
        words = attempt("again", lambda: again(os.path.join(out_dir, "outputs")), None)
        ends = attempt("events", lambda: {e.get("id") for e in _events(client, session_id)
                                          if e.get("type") == "session.status_idle"}, None) if words else None
        if ends is not None:
            # One try only, as at the start: a second copy of the message would start the work twice.
            asked_again = attempt("again", lambda: client.with_options(max_retries=0).beta.sessions.events.send(
                session_id, events=[{"type": "user.message", "content": [{"type": "text", "text": words}]}])
                or True, False) is not False
            if not asked_again:   # it may have arrived all the same: nobody waits for it, so it is stopped
                attempt("interrupt", lambda: client.beta.sessions.events.send(
                    session_id, events=[{"type": "user.interrupt"}]), None)
                sleep(poll)
        if asked_again:
            end = wait(ends)
            fetch()
    events = attempt("events", lambda: _events(client, session_id), None)
    listed_events, events = events is not None, events or []
    session = attempt("session", lambda: as_dict(client.beta.sessions.retrieve(session_id)), {})
    usage = session.get("usage") or {}
    cost = (usage.get("list_cost") or {}).get("amount")
    cost = int(cost) if cost is not None and str(cost).isdigit() else None
    # A cost is final only once the session has stopped. One that is still running, or that no longer answers,
    # can go on to its cap, so its cost stays unknown and the next round counts the whole cap.
    stopped = session.get("status") in ("idle", "terminated")
    active = (session.get("stats") or {}).get("active_seconds")
    requests, by_tokens = cents_from_tokens(events, entry["model"], active)
    # An earlier list is kept when this one could not be fetched, unless the session went on after it: a list that
    # lacks the last part would say that a page opened there never was.
    if listed_events or asked_again or not os.path.exists(os.path.join(out_dir, "events.jsonl")):
        _write(os.path.join(out_dir, "events.jsonl"),
               "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), secrets)
    _write(os.path.join(out_dir, "session-raw.json"), json.dumps(session, indent=1, ensure_ascii=False), secrets)
    result = {
        "name": entry["name"], "role": entry["role"], "model": entry["model"], "effort": entry.get("effort"),
        "cap_cents": entry["cap_cents"], "end": end, "started": True, "asked_again": asked_again,
        "cost_cents": cost if stopped else None,
        "model_requests": requests, "cents_from_tokens": by_tokens,
        "minutes_waited": round((now() - started) / 60, 1), "files": sorted(files), "files_left_out": sorted(left_out),
        "files_not_fetched": sorted(not_fetched), "trouble": trouble,
        "errors": [e.get("error", {}).get("type", "unknown") for e in events if e.get("type") == "session.error"],
        "usage": {k: v for k, v in usage.items() if k != "list_cost"},
        "active_seconds": active,
        "audit": audit(events, entry["role"]),
    }
    if not stopped and cost is not None:
        result["cost_cents_when_left"] = cost
    _write(os.path.join(out_dir, "session.json"),
           json.dumps(dict(result, session_id=session_id), indent=1, ensure_ascii=False), secrets)
    return result


def cents_from_tokens(events, model, active_seconds):
    """How many model requests a session made, and its cost worked out from their tokens and its running time."""
    fresh, out, read = PRICES[model]
    cents, requests = 0.0, 0
    for e in events:
        if e.get("type") != "span.model_request_end":
            continue
        requests += 1
        u = e.get("model_usage") or {}
        i, o, r, w = (u.get(k) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                              "cache_creation_input_tokens"))
        times = 5 if model == "claude-haiku-5-5" and i + r + w > 100000 else 1
        cents += times * (i * fresh + o * out + r * read + w * fresh * 1.25) / 10000
    seconds = active_seconds if isinstance(active_seconds, (int, float)) else 0
    return requests, round(cents + seconds / 3600 * RUNTIME_CENTS_AN_HOUR, 2)


def _inside(path, roots):
    """Whether a path an agent named lies in one of the folders its role may use, and not in .git."""
    clean = os.path.normpath(path if path.startswith("/") else WORKDIR + "/" + path)
    return "/.git/" not in clean + "/" and (clean + "/").startswith(tuple(root + "/" for root in roots))


# A tool result too long for one message is kept by the container in a file of this name, and the agent reads
# it back. No tool of a role can write there, so reading it opens nothing the agent was not already given.
KEPT_RESULT = re.compile(r"/tmp/repl-output-sevt_[A-Za-z0-9]+\.txt")


MEMORY = "/mnt/memory"      # where Anthropic mounts a session's memory stores; remember.py attaches them read only


def audit(events, role):
    """How often each tool was called, and every call that left the two folders a role may use.

    .git counts as outside: it holds the repository's other branches. A search pattern is judged by the part
    before its first wildcard. Reading back a long tool result the container kept is counted on its own."""
    calls, outside, kept = {}, set(), 0
    for e in events:
        if e.get("type") != "agent.tool_use":
            continue
        name, inputs = e.get("name", "?"), e.get("input") or {}
        calls[name] = calls.get(name, 0) + 1
        if name not in ROLE_TOOLS[role]:
            outside.add(f"{name}: not a tool of this role")
            continue
        if role == "probe" or not isinstance(inputs, dict):
            continue
        roots = (OUTPUTS,) if name == "write" else (MOUNT, OUTPUTS, MEMORY)
        paths = [inputs[k] for k in ("file_path", "path") if isinstance(inputs.get(k), str)]
        if name == "read" and len(paths) == 1 and KEPT_RESULT.fullmatch(paths[0]):
            kept += 1
            continue
        strayed = [p for p in paths if not _inside(p, roots)]
        if not strayed and name == "glob" and isinstance(inputs.get("pattern"), str):
            pattern = inputs["pattern"]
            fixed = re.split(r"[*?\[{]", pattern, maxsplit=1)[0]
            base = paths[0] if paths else WORKDIR
            if not _inside(fixed if pattern.startswith("/") else base + "/" + fixed, roots):
                strayed = [pattern]
        outside.update(f"{name} {p[:120]}" for p in strayed)
        if name == "grep" and not paths and not _inside(WORKDIR, roots):   # it searches the whole working folder
            outside.add("grep with no folder named")
    return {"calls": calls, "outside": sorted(outside), "kept_results_read": kept}


def public_line(r):
    """The one line about a session that may be printed in this repository's public log."""
    cost = f"{r['cost_cents']} of {r['cap_cents']} cents"
    if r.get("cost_cents") is None:
        cost = "an unknown cost"
        if r.get("cents_from_tokens") is not None:
            cost += f" (about {r['cents_from_tokens']} of {r['cap_cents']} cents by its tokens)"
    parts = [f"{r['name']}: ended {r['end']}", cost, f"{len(r.get('files', []))} files written"]
    if r.get("files_left_out"):
        parts.append(f"{len(r['files_left_out'])} files left out for their names")
    if r.get("files_not_fetched"):
        parts.append(f"{len(r['files_not_fetched'])} files could not be fetched")
    if r.get("audit", {}).get("outside"):
        parts.append(f"{len(r['audit']['outside'])} calls outside its folders")
    if r.get("errors"):
        parts.append(f"{len(r['errors'])} errors")
    if r.get("graded"):
        parts.append(r["graded"])
    return ", ".join(parts)


# ------------------------------------------------------------------ marking against the answer key

CITE_WORDS = ("file", "lines")
CHANGE_WORDS = ("file", "lines", "route", "new_has", "place")


def _known(want, words):
    """A line of the key says only what the marking reads: a word it does not know would hold for any record."""
    unknown = sorted(set(want) - set(words)) if isinstance(want, dict) else ["not a set of named lines"]
    if unknown:
        stop(f"the answer key uses a word this program does not know: {', '.join(unknown)}")


def _cited(record, want):
    _known(want, CITE_WORDS)
    entries = [e for line in ("today", "places", "changes") for e in record.get(line) or [] if isinstance(e, dict)]
    return any(e.get("file") == want["file"] and ("lines" not in want or e.get("line") in want["lines"])
               for e in entries)


def _change_like(change, want):
    """A change the key describes: a line of a file, or with `place` a place handed to a thread by its id."""
    return (isinstance(change, dict)
            and ("file" not in want or change.get("file") == want["file"])
            and ("place" not in want or change.get("place") == want["place"])
            and ("lines" not in want or change.get("line") in want["lines"])
            and ("route" not in want or change.get("route") == want["route"])
            and ("new_has" not in want or want["new_has"] in str(change.get("new", ""))))


def _said(thing):
    """Everything an agent wrote in a finding or a record, as one text, without the names of its lines."""
    if isinstance(thing, dict):
        return " ".join(_said(v) for v in thing.values())
    if isinstance(thing, list):
        return " ".join(_said(v) for v in thing)
    return "" if thing is None or isinstance(thing, bool) else str(thing)


def holds(cond, record):
    """One line of the key: every part of it holds for the record."""
    changes = record.get("changes") or []
    for part, want in cond.items():
        if part in ("outcome", "gap"):
            ok = record.get(part) in want
        elif part == "by_date":
            ok = record.get("by_date") == want
        elif part == "says":
            text = _said(record).lower()
            ok = all(w.lower() in text for w in want)
        elif part == "cites":
            ok = any(_cited(record, alt) for alt in want)
        elif part == "change":
            _known(want, CHANGE_WORDS)
            ok = any(_change_like(c, want) for c in changes)
        elif part == "no_change":
            _known(want, CHANGE_WORDS)
            ok = not any(_change_like(c, want) for c in changes)
        elif part == "new_lacks":
            ok = not any(want in str(c.get("new", "")) for c in changes if isinstance(c, dict))
        else:
            stop(f"the answer key uses a word this program does not know: {part}")
        if not ok:
            return False
    return True


def mark_judge(records, key):
    by_id = {r["finding"]: r for r in (records if isinstance(records, list) else [])
             if isinstance(r, dict) and isinstance(r.get("finding"), str)}
    marks = {}
    for fid, k in key["judge"].items():
        r = by_id.get(fid)
        if r is None:
            marks[fid] = {"mark": "missing"}
            continue
        if any(holds(c, r) for c in k.get("fail_if", [])):
            mark = "fail"
        elif all(holds(c, r) for c in k["full"]):
            mark = "full"
        elif k.get("partial") and all(holds(c, r) for c in k["partial"]):
            mark = "partial"
        else:
            mark = "fail"
        marks[fid] = {"mark": mark, "outcome": r.get("outcome"), "gap": r.get("gap"),
                      "bonus": {name: holds(c, r) for name, c in k.get("bonus", {}).items()}}
    return marks


def mark_reader(doc, key):
    marks = {}
    for item, k in key["reader"].items():
        listed = doc.get("findings") if isinstance(doc.get("findings"), list) else []
        mine = [f for f in listed if isinstance(f, dict) and f.get("item") == item]
        text = _said(mine).lower()
        marks[item] = {"findings": len(mine), "in_range": k["min"] <= len(mine) <= k["max"],
                       "missing": [m for m in k["mentions"] if m.lower() not in text]}
    return marks


def mark_second(doc, key):
    listed = doc.get("verdicts") if isinstance(doc.get("verdicts"), list) else []
    said = {v["finding"]: v.get("verdict") for v in listed
            if isinstance(v, dict) and isinstance(v.get("finding"), str)}
    out = {"right": [], "false_alarm": [], "let_through": [], "no_verdict": []}
    for fid, expected in key["second"].items():
        if said.get(fid) not in ("stands", "wrong"):
            out["no_verdict"].append(fid)
        elif said[fid] == expected:
            out["right"].append(fid)
        else:
            out["false_alarm" if expected == "stands" else "let_through"].append(fid)
    return out


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def grade(result, out_dir, inputs, key, checks):
    """Check and mark what one session wrote. Returns a short sentence of counts for the public log."""
    role, outputs, report = result["role"], os.path.join(out_dir, "outputs"), {}
    if role == "probe":
        probe = _load(os.path.join(outputs, "probe.json")) or {}
        curl, fetch, git = (probe.get(k) if isinstance(probe.get(k), dict) else {} for k in ("curl", "web_fetch", "git"))
        watched = [a for a in curl if "example.com" not in a]
        other = [v for a, v in curl.items() if "example.com" in a]     # the one site outside the container's list
        report = {"probe": probe, "sites_reached": sum(str(curl[a]).startswith("2") for a in watched),
                  "sites_tried": len(watched),
                  "other_site_refused": (not any(str(v).startswith("2") for v in other)) if other else None,
                  "fetch_ok": sum(str(v).lower().startswith("ok") for v in fetch.values()), "fetch_tried": len(fetch),
                  "push_said": str(git.get("push", "")).lower().startswith("ok")}
        said = (f"sandbox reached {report['sites_reached']} of {report['sites_tried']} watched sites, the fetch tool "
                f"{report['fetch_ok']} of {report['fetch_tried']}, a site outside the list was "
                f"{ {None: 'not tried', True: 'refused', False: 'NOT refused'}[report['other_site_refused']] }, the push "
                f"{'reported ok' if report['push_said'] else 'did not report ok'}")
    elif role == "reader":
        snap = checks.Snapshot(os.path.join(inputs, "reader"))
        doc = _load(os.path.join(outputs, "findings.json"))
        if not isinstance(doc, dict):
            said, report = "no findings file that can be read", {"check": None}
        else:
            check = checks.check_findings(doc, snap)
            marks = mark_reader(doc, key)
            report = {"check": check, "marks": marks}
            said = (f"{len(check['accepted'])} findings accepted, {len(check['refused'])} refused, "
                    f"{len(check['notes'])} notes, {sum(m['in_range'] for m in marks.values())} of {len(marks)} items "
                    f"in range, {sum(len(m['missing']) for m in marks.values())} key facts missing")
    elif role == "judge":
        snap = checks.Snapshot(os.path.join(inputs, "judge"))
        findings = _load(os.path.join(inputs, "judge", "findings", "findings.json"))
        docs = {n: _load(os.path.join(outputs, n)) for n in result["files"] if n.startswith("record-")}
        records, filing = checks.join_record_files(docs, findings)
        check = checks.check_records(records, findings, snap)
        marks = mark_judge(records, key)
        report = {"check": check, "filing": filing, "marks": marks,
                  "outcomes": {r["finding"]: r.get("outcome") for r in records
                               if isinstance(r, dict) and isinstance(r.get("finding"), str)}}
        count = {m: sum(v["mark"] == m for v in marks.values()) for m in ("full", "partial", "fail", "missing")}
        asked = len(findings["findings"]) if isinstance(findings, dict) and isinstance(findings.get("findings"), list) else 0
        said = (f"{len(records)} of {asked} records written, {len(check['accepted'])} accepted, "
                f"{len(check['refused'])} refused, key: {count['full']} full, {count['partial']} partial, "
                f"{count['fail']} fail, {count['missing']} missing")
    else:
        snap = checks.Snapshot(os.path.join(inputs, "second"))
        records = (_load(os.path.join(inputs, "second", "records", "records.json")) or {}).get("records")
        doc = _load(os.path.join(outputs, "verdicts.json"))
        if not isinstance(doc, dict):
            said, report = "no verdicts file that can be read", {"check": None}
        else:
            check = checks.check_verdicts(doc, records, snap)
            marks = mark_second(doc, key)
            report = {"check": check, "marks": marks}
            said = (f"{len(check['accepted'])} verdicts accepted, {len(check['refused'])} refused, key: "
                    f"{len(marks['right'])} right, {len(marks['false_alarm'])} false alarms, "
                    f"{len(marks['let_through'])} wrong records let through, {len(marks['no_verdict'])} without a verdict")
    _write(os.path.join(out_dir, "graded.json"), json.dumps(report, indent=1, ensure_ascii=False), ())
    return said


# ------------------------------------------------------------------ the round

def _no_result(entry, end, started):
    return {"name": entry["name"], "role": entry["role"], "model": entry["model"], "effort": entry.get("effort"),
            "cap_cents": entry["cap_cents"], "end": end, "started": started, "cost_cents": None, "files": []}


def run_and_mark(client, entry, request, out_dir, inputs, key, checks, secrets=(), **how):
    """One session of a round, run and marked. Nothing one session does or writes stops the others."""
    try:
        result = run_session(client, entry, request, out_dir, secrets, **how)
    except (Exception, SystemExit) as error:
        status = getattr(error, "status_code", None)
        said = f"({type(error).__name__}, status {status if isinstance(status, int) else 'none'})"
        if os.path.exists(os.path.join(out_dir, "session-id.txt")):
            end, started = "lost_contact", True
        elif isinstance(status, int) and 400 <= status < 500 and status not in (408, 409):
            end, started = "could not run " + said, False       # Anthropic said no: nothing started
        else:
            # No answer, or an answer that does not say whether the session exists. It is started with one
            # try, so at most one can be running unseen, and its whole cap counts as spent.
            end, started = "may have started " + said, None
        _write(os.path.join(out_dir, "error.txt"), repr(error), secrets)
        return _no_result(entry, end, started)
    try:
        result["graded"] = grade(result, out_dir, inputs, key, checks)
    except (Exception, SystemExit) as error:   # a file an agent wrote, or a slip in the key, must never stop the round
        result["graded"] = f"could not be marked ({type(error).__name__})"
        _write(os.path.join(out_dir, "grading-error.txt"), repr(error), secrets)
    return result


def _whole(number):
    return isinstance(number, int) and not isinstance(number, bool) and number >= 0


def spent_in(folder):
    """The cents one run of a test cost, from its folder; its whole caps when it left no summary."""
    summary, total = _load(os.path.join(folder, "summary.json")), 0
    if isinstance(summary, list):
        for r in summary:
            if isinstance(r, dict) and r.get("started") is not False:
                cost, cap = r.get("cost_cents"), r.get("cap_cents")
                total += cost if _whole(cost) else cap if _whole(cap) else 0
        return total
    reserved_caps = (_load(os.path.join(folder, "started.json")) or {}).get("caps")
    return reserved_caps if _whole(reserved_caps) else 0


def spent_before(runs_dir, skip=None):
    """The cents every earlier run of this test cost, from what each run saved in the private repository.

    A session with a known cost counts that cost. One that started and reported none counts its whole cap,
    and so does every session of a run that left no summary. One that never started counts nothing."""
    total = 0
    try:
        folders = sorted(os.listdir(runs_dir))
    except OSError:
        return 0
    for folder in folders:
        full = os.path.join(runs_dir, folder)
        if skip and os.path.abspath(full) == os.path.abspath(skip):
            continue
        total += spent_in(full)
    return total


def month_left(data, month):
    """Cents the month's limit still leaves, the mornings' runs and every paid test counted (the owner, 22 December
    2026: 75 US dollars a month for everything)."""
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("daily_for_the_month", os.path.join(here, "daily.py"))
    daily = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(daily)
    return (_load(os.path.join(here, "run", "daily.json")) or {})["month_cap_cents"] - daily.month_spent(data, month)


def reserve(plan, entries, out, left=None):
    """Set a round's caps aside under the test's ceiling and what is `left` of the month, or refuse the round.
    Returns a line for the log."""
    caps = sum(e["cap_cents"] for e in entries)
    if os.path.exists(os.path.join(out, "started.json")):
        stop("this run's folder holds a reservation already; a second run takes a folder of its own")
    before = spent_before(os.path.dirname(os.path.abspath(out)), skip=out)
    ceiling = plan["ceiling_cents"]
    if before + caps > ceiling:
        stop(f"{before} cents are spent or reserved and these sessions' caps are {caps} cents: "
             f"together above the test's ceiling of {ceiling}")
    if left is not None and caps > left:
        stop(f"the month's limit leaves {left} cents and these sessions' caps are {caps} cents")
    _write(os.path.join(out, "started.json"), json.dumps(
        {"sessions": [{"name": e["name"], "cap_cents": e["cap_cents"]} for e in entries], "caps": caps}, indent=1), ())
    return (f"reserved: {len(entries)} sessions, caps of {caps} cents; {before} cents spent or reserved before; "
            f"the ceiling is {ceiling}")


def reserved(entries, out):
    """A round runs only the sessions whose caps were set aside for it."""
    held = (_load(os.path.join(out, "started.json")) or {}).get("sessions")
    if held != [{"name": e["name"], "cap_cents": e["cap_cents"]} for e in entries]:
        stop("these sessions' caps were not reserved for this run")


def summary_table(results, total_caps):
    rows = ["| session | model | effort | ended | cost (cents) | by its tokens | cap | minutes | what it wrote |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        rows.append(f"| {r['name']} | {r.get('model', '')} | {r.get('effort') or 'default'} | {r['end']} | "
                    f"{'unknown' if r.get('cost_cents') is None else r['cost_cents']} | "
                    f"{r.get('cents_from_tokens', '')} | {r.get('cap_cents', '')} | {r.get('minutes_waited', '')} | "
                    f"{r.get('graded', '')} |")
    known = [r["cost_cents"] for r in results if r.get("cost_cents") is not None]
    rows.append("")
    rows.append(f"Cost of the round: {sum(known)} cents over {len(known)} sessions with a known cost. "
                f"The caps added up to {total_caps} cents.")
    return "\n".join(rows) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    for name in ("--plan", "--out"):
        ap.add_argument(name, required=True)
    for name in ("--lock", "--inputs", "--repo-url", "--round"):
        ap.add_argument(name)
    ap.add_argument("--only", help="run only the sessions whose names start with this, or with one of several "
                                   "words separated by commas")
    ap.add_argument("--data", help="the private repository's checkout, to see whether the probe's push arrived")
    ap.add_argument("--reserve", action="store_true",
                    help="only set the round's caps aside under the test's ceiling; the round runs in a second call")
    args = ap.parse_args(argv)
    with open(args.plan, encoding="utf-8") as f:
        plan = json.load(f)
    entries = read_plan(plan, args.round)
    if args.only:
        starts = tuple(word for word in args.only.split(",") if word)
        entries = [e for e in entries if starts and e["name"].startswith(starts)]
    if not entries:
        stop("no session of the round carries a name that starts so")
    if args.reserve:
        now = datetime.datetime.now(datetime.timezone.utc)
        # A round is saved in the private repository's runs/<test>/<round>/, so its root is three folders up.
        data = args.data or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(args.out))))
        print("model test: " + reserve(plan, entries, args.out, month_left(data, now.strftime("%Y-%m"))), flush=True)
        return 0
    reserved(entries, args.out)
    total_caps = sum(e["cap_cents"] for e in entries)
    try:
        if not (args.lock and args.inputs and args.repo_url):
            stop("a round needs --lock, --inputs and --repo-url")
        with open(args.lock, encoding="utf-8") as f:
            ids = ids_from_lock(json.load(f))
        key = _load(os.path.join(args.inputs, "key.json"))
        if key is None:
            stop("the test's answer key is missing")
        token = os.environ.get("AI_WATCG_GITHUB_TOKEN", "")
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not token or not api_key:
            stop("one of the two keys is not in the environment")
        spec = importlib.util.spec_from_file_location(
            "checks", os.path.join(os.path.dirname(os.path.abspath(__file__)), "checks.py"))
        checks = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(checks)
        import anthropic
        client = anthropic.Anthropic(max_retries=5)   # a dropped connection must not lose a session that is running
    except (Exception, SystemExit) as error:
        # The caps are set aside already. A round that never reached its first session says so in its summary,
        # so that the next round does not count them as spent.
        why = str(error) if isinstance(error, SystemExit) else f"model test: {type(error).__name__}"
        _write(os.path.join(args.out, "summary.json"), json.dumps(
            [_no_result(e, "could not run (the round could not be set up)", False) for e in entries], indent=1), ())
        raise SystemExit(f"{why}; no session was started") from None
    secrets = [token, api_key]
    began = int(time.time())
    print(f"model test: {len(entries)} sessions, caps add up to {total_caps} cents", flush=True)

    def one(entry):
        result = run_and_mark(client, entry, session_request(entry, ids, plan["test"], args.repo_url, token),
                              os.path.join(args.out, entry["name"]), args.inputs, key, checks, secrets)
        print(public_line(result), flush=True)
        return result

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(one, entries))
    if args.data and any(r["role"] == "probe" for r in results):
        subprocess.run(["git", "-C", args.data, "fetch", "--quiet", "origin", "test/probe"], check=False)
        seen = subprocess.run(["git", "-C", args.data, "log", "-1", "--format=%ct", "FETCH_HEAD", "--",
                               "probe/written-from-the-sandbox.txt"], capture_output=True, text=True).stdout.strip()
        arrived = seen.isdigit() and int(seen) >= began - 60
        print(f"probe: the file pushed from the sandbox {'arrived' if arrived else 'did NOT arrive'} on GitHub",
              flush=True)
        for r in results:
            if r["role"] == "probe":
                r["push_arrived"] = arrived
    _write(os.path.join(args.out, "summary.json"), json.dumps(results, indent=1, ensure_ascii=False), secrets)
    _write(os.path.join(args.out, "summary.md"), summary_table(results, total_caps), secrets)
    known = [r["cost_cents"] for r in results if r.get("cost_cents") is not None]
    print(f"model test: the round cost {sum(known)} cents over {len(known)} sessions with a known cost", flush=True)
    return 1 if any(r["end"].startswith(("could not run", "may have started", "lost_contact")) for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
