#!/usr/bin/env python3
"""The AI watch's set-up check: proves that the owner's two keys work, without ever showing them.

The owner stores two keys as GitHub secrets of this repository (the owner approved the watch's plan on
21 December 2026):
  AI_WATCH_ANTHROPIC_API_KEY  a Claude key that works only in the Console workspace "AI watch"
  AI_WATCG_GITHUB_TOKEN       a GitHub key that opens only the watch's private repository, ai-watch
The second name is spelled as the owner stored it, and the owner asked to keep it (21 December 2026), so
never correct it here without renaming the secret itself.
This program asks each service a few questions that cost nothing and prints one plain sentence per check with
passed, failed or waiting (the key is not stored yet). It prints facts only: a status number, the kind of
error, a count. It never prints a key, a workspace's id or the name of a private repository, because this
repository's logs are public. The full result, with the workspace's id, is saved as setup-check.md in the
watch's private repository; saving it is also the proof that the GitHub key can write there.

Exit code: 0 when nothing that is stored failed (waiting is not a failure), 1 when a stored key failed a check.
Run by .github/workflows/ai-watch-setup-check.yml. Standard library only.
"""

import base64
import datetime
import json
import os
import sys
import urllib.error
import urllib.request

ANTHROPIC = "https://api.anthropic.com"
GITHUB = "https://api.github.com"
WATCH_REPOSITORY = "ai-watch"
RESULT_FILE = "setup-check.md"
# The models the US$5 test compares (the owner's model rule: latest generation only).
MODELS = ["claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"]
# Anthropic's documented headers for Managed Agents (platform.claude.com/docs, read 21 December 2026).
ANTHROPIC_VERSION = "2026-10-21"
MANAGED_AGENTS_BETA = "managed-agents-2026-04-01"

# The two secrets' names in the master. GITHUB_SECRET is spelled as the owner stored it (see above).
CLAUDE_SECRET = "AI_WATCH_ANTHROPIC_API_KEY"
GITHUB_SECRET = "AI_WATCG_GITHUB_TOKEN"

CLAUDE_STORED = f"The Claude key is stored in the master as {CLAUDE_SECRET}."
CLAUDE_ACCEPTED = "Anthropic accepts the Claude key."
CLAUDE_AGENTS = "The Claude key may use managed agents."
CLAUDE_MODELS = "The three models the test compares are open to the Claude key."
GITHUB_STORED = f"The GitHub key is stored in the master as {GITHUB_SECRET}."
GITHUB_OPENS = "The GitHub key opens the watch's repository, and it is private."
GITHUB_WRITES = "The GitHub key can write to the watch's repository."
GITHUB_NOT_MASTER = "The GitHub key cannot write to the master."
GITHUB_NO_OTHER = "The GitHub key opens no other private repository."


class Line:
    """One check: its sentence, passed / failed / waiting, and a fact that is safe to print."""

    def __init__(self, sentence, state, fact=""):
        self.sentence, self.state, self.fact = sentence, state, fact

    def text(self):
        return f"{self.state}: {self.sentence}" + (f" ({self.fact})" if self.fact else "")


class Result:
    def __init__(self):
        self.lines = []

    def add(self, sentence, state, fact=""):
        self.lines.append(Line(sentence, state, fact))

    @property
    def complete(self):
        return bool(self.lines) and all(line.state == "passed" for line in self.lines)

    @property
    def exit_code(self):
        return 1 if any(line.state == "failed" for line in self.lines) else 0

    def verdict(self):
        if self.complete:
            return "Set-up complete: both keys work."
        if self.exit_code:
            return "Set-up not complete: a stored key failed a check."
        return "Set-up not complete: waiting for a key to be stored."

    def report(self):
        return "\n".join([line.text() for line in self.lines] + [self.verdict()])


def real_http(method, address, headers, body=None):
    """Sends one request and returns (status, headers, parsed JSON or None). Raises OSError when unreachable."""
    if body is not None:
        headers = dict(headers, **{"Content-Type": "application/json"})
    request = urllib.request.Request(address, method=method, headers=headers,
                                     data=body.encode("utf-8") if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            status, answer_headers, raw = answer.status, answer.headers, answer.read()
    except urllib.error.HTTPError as error:
        status, answer_headers, raw = error.code, error.headers, error.read()
    try:
        parsed = json.loads(raw.decode("utf-8")) if raw else None
    except ValueError:
        parsed = None
    return status, {key.lower(): value for key, value in answer_headers.items()}, parsed


def ask(http, method, address, headers, body=None):
    """One request that never raises: an unreachable service comes back as status 0."""
    try:
        return http(method, address, headers, body)
    except OSError:
        return 0, {}, None


def fact_of(status, body):
    """What may be printed about a refusal: the status and the service's own name for the kind of error."""
    if status == 0:
        return "the service could not be reached"
    kind = ""
    if isinstance(body, dict):
        error = body.get("error")
        kind = error.get("type", "") if isinstance(error, dict) else ""
    return f"status {status}" + (f", {kind}" if kind else "")


def check_claude_key(result, key, http):
    """Returns the id of the workspace the key answers from, or an empty string."""
    if not key:
        result.add(CLAUDE_STORED, "waiting")
        return ""
    result.add(CLAUDE_STORED, "passed")
    headers = {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}

    status, answer_headers, body = ask(http, "GET", ANTHROPIC + "/v1/models?limit=1", headers)
    workspace = answer_headers.get("anthropic-workspace-id", "") if status == 200 else ""
    result.add(CLAUDE_ACCEPTED, "passed" if status == 200 else "failed", "" if status == 200 else fact_of(status, body))

    status, _, body = ask(http, "GET", ANTHROPIC + "/v1/agents?limit=1",
                          dict(headers, **{"anthropic-beta": MANAGED_AGENTS_BETA}))
    result.add(CLAUDE_AGENTS, "passed" if status == 200 else "failed", "" if status == 200 else fact_of(status, body))

    missing = []
    for model in MODELS:
        status, _, body = ask(http, "GET", f"{ANTHROPIC}/v1/models/{model}", headers)
        if status != 200:
            missing.append(f"{model}: {fact_of(status, body)}")
    result.add(CLAUDE_MODELS, "failed" if missing else "passed", "; ".join(missing))
    return workspace


def check_github_key(result, key, owner, master, http, saved_text):
    """`saved_text` builds the file to save from the result so far; saving it is the write check."""
    if not key:
        result.add(GITHUB_STORED, "waiting")
        return
    result.add(GITHUB_STORED, "passed")
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "ai-watch-setup-check"}
    repository = f"{GITHUB}/repos/{owner}/{WATCH_REPOSITORY}"

    status, _, body = ask(http, "GET", repository, headers)
    if status == 200 and isinstance(body, dict) and body.get("private") is True:
        result.add(GITHUB_OPENS, "passed")
    elif status == 200:
        result.add(GITHUB_OPENS, "failed", "the repository is not private")
    else:
        result.add(GITHUB_OPENS, "failed", fact_of(status, body))

    # The other two checks first, so the saved file can hold them; the write itself is recorded last.
    # Asking to store a loose piece of text in the master is the safest way to try a write there: a key that
    # is narrow is refused, and if a key is too wide the text it stored is attached to nothing and never shows.
    status, _, body = ask(http, "POST", f"{GITHUB}/repos/{master}/git/blobs", headers,
                          json.dumps({"content": "ai-watch set-up check", "encoding": "utf-8"}))
    if status in (403, 404):
        result.add(GITHUB_NOT_MASTER, "passed")
    elif status == 201:
        result.add(GITHUB_NOT_MASTER, "failed", "the key was allowed to write there")
    else:
        result.add(GITHUB_NOT_MASTER, "failed", fact_of(status, body))

    status, _, body = ask(http, "GET", f"{GITHUB}/user/repos?visibility=private&per_page=100", headers)
    if status == 200 and isinstance(body, list):
        names = [item.get("full_name") for item in body if isinstance(item, dict)]
        only_the_watch = names == [f"{owner}/{WATCH_REPOSITORY}"]
        result.add(GITHUB_NO_OTHER, "passed" if only_the_watch else "failed",
                   "" if only_the_watch else f"it lists {len(names)} private repositories, and 1 was expected")
    else:
        result.add(GITHUB_NO_OTHER, "failed", fact_of(status, body))

    file_address = f"{repository}/contents/{RESULT_FILE}"
    status, _, body = ask(http, "GET", file_address, headers)
    write = {"message": "Save the set-up check's result",
             "content": base64.b64encode(saved_text(result).encode("utf-8")).decode("ascii"),
             "committer": {"name": "github-actions[bot]",
                           "email": "41898282+github-actions[bot]@users.noreply.github.com"}}
    if status == 200 and isinstance(body, dict) and body.get("sha"):
        write["sha"] = body["sha"]  # the file is there from an earlier run: replace it
    status, _, body = ask(http, "PUT", file_address, headers, json.dumps(write))
    result.add(GITHUB_WRITES, "passed" if status in (200, 201) else "failed",
               "" if status in (200, 201) else fact_of(status, body))


def check(claude_key, github_key, owner, master, http, now):
    """Runs every check. `master` is owner/name of this repository; `now` is the time to write in the file."""
    result = Result()
    workspace = check_claude_key(result, claude_key, http)

    def saved_text(so_far):
        lines = ["# The AI watch's set-up check", "", f"Run on {now}.", ""]
        lines += [f"- {line.text()}" for line in so_far.lines]
        lines += [f"- passed: {GITHUB_WRITES}" + " (this file is the proof)", "",
                  f"Workspace the Claude key answers from: {workspace or 'not read'}", ""]
        return "\n".join(lines)

    check_github_key(result, github_key, owner, master, http, saved_text)
    return result


def ist_now():
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    return datetime.datetime.now(ist).strftime("%d %B %Y, %H:%M IST").lstrip("0")


def keys_from(environ):
    """The two keys as the workflow hands them over, each under its secret's own name."""
    return environ.get(CLAUDE_SECRET, "").strip(), environ.get(GITHUB_SECRET, "").strip()


def main():
    claude_key, github_key = keys_from(os.environ)
    owner = os.environ["GITHUB_REPOSITORY_OWNER"]
    master = os.environ["GITHUB_REPOSITORY"]
    result = check(claude_key, github_key, owner, master, real_http, ist_now())
    report = result.report()
    for key in (claude_key, github_key):  # a last guard: a key can never leave in the report
        if key and key in report:
            report = report.replace(key, "[key removed]")
    print(report)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write("### The AI watch's set-up check\n\n" + "\n".join(f"- {l}" for l in report.splitlines()) + "\n")
    print("Problem report: none" if result.exit_code == 0 else "Problem report: a stored key failed a check, see above")
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
