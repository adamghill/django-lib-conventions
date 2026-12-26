import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "triage", os.path.join(ROOT, ".claude", "skills", "triage", "triage.py")
)
triage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(triage)

ME = {"__typename": "User", "login": "me"}
THEM = {"__typename": "User", "login": "them"}
BOT = {"__typename": "Bot", "login": "dependabot"}


def by(author, day):
    return {"author": author, "createdAt": f"2026-01-{day:02}T00:00:00Z"}


def issue(author, *comments):
    return {**by(author, 1), "comments": {"nodes": list(comments)}}


def pr(author, *comments, reviews=(), pushed=1, state="SUCCESS", **extra):
    commit = {
        "committedDate": f"2026-01-{pushed:02}T00:00:00Z",
        "statusCheckRollup": {"state": state} if state else None,
    }
    return {
        **issue(author, *comments),
        "reviews": {"nodes": list(reviews)},
        "commits": {"nodes": [{"commit": commit}]},
        "isDraft": False,
        "mergeable": "MERGEABLE",
        "reviewDecision": None,
        **extra,
    }


@pytest.mark.parametrize(
    "item, group",
    [
        (issue(THEM), "waiting_on_you_issues"),
        (issue(None), "waiting_on_you_issues"),
        (issue(THEM, by(ME, 2)), "waiting_on_them_issues"),
        (issue(THEM, by(ME, 2), by(THEM, 3)), "waiting_on_you_issues"),
        (issue(THEM, by(ME, 2), by(BOT, 3)), "waiting_on_them_issues"),
        (issue(ME, by(THEM, 2)), "your_issues"),
        (pr(BOT), "bot_prs"),
        (pr(THEM), "waiting_on_you_prs"),
        (pr(THEM, reviews=[by(ME, 2)]), "waiting_on_them_prs"),
        (pr(THEM, reviews=[by(ME, 2)], pushed=3), "waiting_on_you_prs"),
        (pr(ME), "your_ready_prs"),
        (pr(ME, state=None), "your_ready_prs"),
        (pr(ME, state="FAILURE"), "your_blocked_prs"),
        (pr(ME, mergeable="CONFLICTING"), "your_blocked_prs"),
        (pr(ME, reviewDecision="CHANGES_REQUESTED"), "your_blocked_prs"),
        (pr(ME, isDraft=True), "your_draft_prs"),
    ],
)
def test_classify(item, group):
    assert triage.classify(item, "me") == group


@pytest.mark.parametrize(
    "url",
    [
        "git@github.com:owner/dj-example.git",
        "https://github.com/owner/dj-example",
        "https://github.com/owner/dj-example.git",
    ],
)
def test_github_url(url):
    assert triage.GITHUB_URL.search(url).group(1) == "owner/dj-example"


def test_read_lines_skips_comments_and_blanks(tmp_path):
    path = tmp_path / "list.txt"
    path.write_text("# a list\n\nowner/a  # why\nowner/b\n")
    assert triage.read_lines(str(path)) == ["owner/a", "owner/b"]
    assert triage.read_lines(str(tmp_path / "missing.txt")) == []
