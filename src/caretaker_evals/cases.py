"""Loads the committed cases and joins them with the locally downloaded issue text."""

import json
from pathlib import Path

from .build import digest, load_issues

FILES = {"types": "data/issue_types.jsonl", "quiet": "data/quiet_events.jsonl"}
LABELS = "data/quiet_labels.jsonl"
REVIEW = "data/quiet_review.jsonl"


def read(path: str) -> list[dict]:
    p = Path(path)
    return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []


def load(task: str) -> list[dict]:
    """Cases with an `expected` answer. Unlabelled quiet events have expected=None."""
    cases = read(FILES[task])
    if task == "quiet":
        labels = {x["id"]: x["label"] for x in read(LABELS)}
        cases = [c | {"expected": labels.get(c["id"])} for c in cases]
    return cases


def with_text(cases: list[dict]) -> list[dict]:
    """Adds what the agent sees. Cases whose issue changed or vanished are left out, loudly."""
    issues = load_issues()
    ready = []
    for case in cases:
        url, _, comment = case["id"].partition("#issuecomment-")
        issue = issues.get(url)
        view = _view(issue, comment) if issue else None
        if view is None or view.pop("sha") != case["sha"]:
            print(f"skipped, the issue was edited or removed: {case['id']}")
            continue
        ready.append(case | view)
    return ready


def _view(issue: dict, comment_id: str) -> dict | None:
    item = {
        "issue_number": issue["number"],
        "title": issue["title"],
        "body": issue["body"],
        "reporter": (issue["author"] or {}).get("login", "ghost"),
        "thread": [],
    }
    if not comment_id:
        event = {"kind": "issue_opened", "payload": {}}
        return {"item": item, "event": event, "sha": digest(issue["title"], issue["body"])}
    seen = []
    for c in issue["comments"]["nodes"]:
        seen.append(c["body"])
        author = c["author"] or {"login": "ghost", "__typename": "User"}
        if str(c["databaseId"]) == comment_id:
            payload = {"comment": c["body"], "author": author["login"]}
            return {
                "item": item,
                "event": {"kind": "issue_comment", "payload": payload},
                "sha": digest(issue["title"], issue["body"], *seen),
            }
        if author["__typename"] != "Bot":  # the live agent never sees bot comments either
            item["thread"].append({"author": author["login"], "text": c["body"]})
    return None
