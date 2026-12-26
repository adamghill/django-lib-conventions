"""Open issues, PRs and unpublished security advisories across the libraries, as JSON.

    python3 triage.py                     # audit.py's lists, and triage.local.txt
    python3 triage.py adamghill/dj-mint   # the repos named

Sorts each item by whose move it is; ranking them is the reader's job (SKILL.md). Changes nothing:
it only reads, through `gh`. Standard library only.
"""

import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

# realpath: the skill is usually run through a symlink in ~/.claude/skills
ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "../../.."))
sys.path.insert(0, ROOT)

import audit  # noqa: E402 - needs ROOT on the path

# More repos to look at, one `owner/name` per line (gitignored)
LOCAL_REPOS = os.path.join(ROOT, "triage.local.txt")
GITHUB_URL = re.compile(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$")
PAGE = 100
BODY_LENGTH = 400
QUERY = """
query($owner: String!, $name: String!) {
  viewer { login }
  repository(owner: $owner, name: $name) {
    isPrivate
    issues(states: OPEN, first: 100, orderBy: {field: UPDATED_AT, direction: DESC}) {
      totalCount
      nodes {
        number title url createdAt bodyText
        author { __typename login }
        labels(first: 10) { nodes { name } }
        comments(last: 10) { nodes { createdAt author { __typename login } } }
      }
    }
    pullRequests(states: OPEN, first: 100, orderBy: {field: UPDATED_AT, direction: DESC}) {
      totalCount
      nodes {
        number title url createdAt bodyText isDraft mergeable reviewDecision additions deletions
        author { __typename login }
        labels(first: 10) { nodes { name } }
        comments(last: 10) { nodes { createdAt author { __typename login } } }
        reviews(last: 10) { nodes { createdAt author { __typename login } } }
        commits(last: 1) { nodes { commit { committedDate statusCheckRollup { state } } } }
      }
    }
  }
}
"""


def read_lines(path):
    """The lines of a list file, without comments and blanks. A missing file is an empty list."""
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        lines = [line.split("#", 1)[0].strip() for line in f]
    return [line for line in lines if line]


def github_repo(path):
    """`owner/name` from a checkout's origin, or None."""
    result = subprocess.run(
        ["git", "-C", path, "remote", "get-url", "origin"],
        check=False,
        capture_output=True,
        text=True,
    )
    match = GITHUB_URL.search(result.stdout.strip())
    return match.group(1) if match else None


def find_repos():
    """Every repo to look at, and what to say about the ones that can't be."""
    repos, errors = [], []
    for library in (*audit.LIBRARIES, *read_lines(audit.LOCAL_LIBRARIES)):
        repo = github_repo(os.path.join(os.path.dirname(ROOT), library))
        if repo:
            repos.append(repo)
        else:
            errors.append(f"{library}: no checkout with a GitHub origin")
    repos += read_lines(LOCAL_REPOS)
    return list(dict.fromkeys(repos)), errors


def gh(*args):
    result = subprocess.run(["gh", *args], check=False, capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"gh exited with {result.returncode}")
    return json.loads(result.stdout)


def is_bot(author):
    return bool(author) and author["__typename"] == "Bot"


def login(author):
    return author["login"] if author else "ghost"  # a deleted account


def last_move(item):
    """(when, who) acted last, ignoring bots. A push counts as the PR author's."""
    moves = [(item["createdAt"], login(item["author"]))]
    for kind in ("comments", "reviews"):
        moves += [
            (node["createdAt"], login(node["author"]))
            for node in item.get(kind, {}).get("nodes", [])
            if not is_bot(node["author"])
        ]
    moves += [
        (node["commit"]["committedDate"], login(item["author"]))
        for node in item.get("commits", {}).get("nodes", [])
    ]
    return max(moves)


def checks(item):
    """The last commit's combined check state, or None without checks."""
    for node in item["commits"]["nodes"]:
        if node["commit"]["statusCheckRollup"]:
            return node["commit"]["statusCheckRollup"]["state"]
    return None


def classify(item, viewer):
    """Whose move it is."""
    is_pr = "isDraft" in item
    kind = "prs" if is_pr else "issues"
    if is_bot(item["author"]):
        return f"bot_{kind}"
    if login(item["author"]) != viewer:
        who = last_move(item)[1]
        return f"waiting_on_them_{kind}" if who == viewer else f"waiting_on_you_{kind}"
    if not is_pr:
        return "your_issues"
    if item["isDraft"]:
        return "your_draft_prs"
    if (
        checks(item) in (None, "SUCCESS")
        and item["mergeable"] == "MERGEABLE"
        and item["reviewDecision"] != "CHANGES_REQUESTED"
    ):
        return "your_ready_prs"
    return "your_blocked_prs"


def summarize(repo, item, now):
    when, who = last_move(item)
    summary = {
        "repo": repo,
        "number": item["number"],
        "title": item["title"],
        "url": item["url"],
        "author": login(item["author"]),
        "opened": item["createdAt"][:10],
        "last_move": f"{who}, {when[:10]}",
        "days_quiet": (now - datetime.fromisoformat(when)).days,
        "labels": [label["name"] for label in item["labels"]["nodes"]],
        "body": " ".join(item["bodyText"].split())[:BODY_LENGTH],
    }
    if "isDraft" in item:
        summary |= {
            "draft": item["isDraft"],
            "checks": checks(item),
            "mergeable": item["mergeable"],
            "review": item["reviewDecision"],
            "size": f"+{item['additions']} -{item['deletions']}",
        }
    return summary


def fetch(repo):
    """One repo's data, open advisories, and errors."""
    owner, _, name = repo.partition("/")
    errors = []
    data = None
    advisories = []
    try:
        data = gh(
            "api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}"
        )["data"]
    except (RuntimeError, subprocess.TimeoutExpired, ValueError) as e:
        errors.append(f"{repo}: {e}")
    if data and data["repository"]["isPrivate"]:
        return repo, data, advisories, errors  # GitHub has no advisories on private repos
    try:
        advisories = [
            {
                "repo": repo,
                "id": advisory["ghsa_id"],
                "state": advisory["state"],
                "severity": advisory["severity"],
                "summary": advisory["summary"],
                "url": advisory["html_url"],
                "private_fork": (advisory.get("private_fork") or {}).get("full_name"),
            }
            for advisory in gh("api", f"repos/{repo}/security-advisories?per_page={PAGE}")
            if advisory["state"] in ("draft", "triage")
        ]
    except (RuntimeError, subprocess.TimeoutExpired, ValueError) as e:
        errors.append(f"{repo}: security advisories not checked: {e}")
    return repo, data, advisories, errors


def main(args):
    repos, errors = (args, []) if args else find_repos()
    now = datetime.now(UTC)
    advisories, groups = [], {}
    with ThreadPoolExecutor(8) as pool:
        for repo, data, found, problems in pool.map(fetch, repos):
            errors += problems
            advisories += found
            if not data:
                continue
            for kind in ("issues", "pullRequests"):
                connection = data["repository"][kind]
                if connection["totalCount"] > PAGE:
                    errors.append(f"{repo}: only {PAGE} of {connection['totalCount']} {kind} read")
                for item in connection["nodes"]:
                    group = classify(item, data["viewer"]["login"])
                    groups.setdefault(group, []).append(summarize(repo, item, now))
    print(
        json.dumps(
            {
                "repos": repos,
                "errors": errors,
                "counts": {group: len(items) for group, items in sorted(groups.items())},
                "advisories": advisories,
                **groups,
            },
            indent=1,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
