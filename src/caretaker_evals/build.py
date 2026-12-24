"""Picks the eval cases from the downloaded issues. Same input, same cases."""

import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from .fetch import CACHE, TYPE_LABELS

SEED = 20261224
MAX_PER_TYPE = 40
MAX_PER_TYPE_AND_REPO = 12
QUIET_EVENTS = 100
MAX_QUIET_PER_REPO = 12
MAINTAINERS = ("OWNER", "MEMBER", "COLLABORATOR")


def digest(*texts: str) -> str:
    """Shows whether an issue was edited since the case was picked."""
    return hashlib.sha256("\0".join(texts).encode()).hexdigest()[:16]


def load_issues() -> dict[str, dict]:
    issues = {}
    for repo in TYPE_LABELS:
        for issue in json.loads((CACHE / f"{repo.replace('/', '__')}.json").read_text()):
            issues[issue["url"]] = issue | {"repo": repo}
    return issues


def trusted_type(issue: dict) -> str | None:
    """The issue's type, if a person other than the reporter chose it.

    Issue templates add a label in the reporter's name. That only says which form they picked.
    """
    names = TYPE_LABELS[issue["repo"]]
    current = {names[x["name"]] for x in issue["labels"]["nodes"] if x["name"] in names}
    if len(current) != 1 or not issue["author"] or issue["authorAssociation"] in MAINTAINERS:
        return None
    [kind] = current
    for e in issue["timelineItems"]["nodes"]:
        actor = e["actor"] or {}
        if (
            names.get(e["label"]["name"]) == kind
            and actor.get("__typename") == "User"
            and actor["login"] != issue["author"]["login"]
        ):
            return kind
    return None


def type_cases(issues: dict[str, dict]) -> list[dict]:
    rng = random.Random(SEED)
    found = defaultdict(list)
    for url, issue in sorted(issues.items()):
        kind = trusted_type(issue)
        if kind:
            found[kind].append(url)
    cases = []
    for kind, urls in sorted(found.items()):
        rng.shuffle(urls)
        per_repo, picked = Counter(), []
        for url in urls:
            repo = issues[url]["repo"]
            if len(picked) < MAX_PER_TYPE and per_repo[repo] < MAX_PER_TYPE_AND_REPO:
                per_repo[repo] += 1
                picked.append(url)
        for n, url in enumerate(picked):
            issue = issues[url]
            cases.append(
                {
                    "id": url,
                    "expected": kind,
                    "split": "dev" if n % 2 == 0 else "held_out",
                    "created": issue["createdAt"][:10],
                    "sha": digest(issue["title"], issue["body"]),
                }
            )
    return cases


def quiet_events(issues: dict[str, dict]) -> list[dict]:
    """Comments by people who are not maintainers: the moments the agent must decide."""
    rng = random.Random(SEED)
    pool = []
    for url, issue in sorted(issues.items()):
        comments = issue["comments"]["nodes"]
        candidates = [
            n
            for n, c in enumerate(comments)
            if c["author"]
            and c["author"]["__typename"] == "User"
            and c["authorAssociation"] not in MAINTAINERS
            and c["body"].strip()
        ]
        if issue["author"] and candidates:  # one event per issue, so no thread dominates
            pool.append((url, rng.choice(candidates)))
    rng.shuffle(pool)
    per_repo, cases = Counter(), []
    for url, n in pool:
        repo = issues[url]["repo"]
        if len(cases) == QUIET_EVENTS or per_repo[repo] == MAX_QUIET_PER_REPO:
            continue
        per_repo[repo] += 1
        issue = issues[url]
        seen = [c["body"] for c in issue["comments"]["nodes"][: n + 1]]
        cases.append(
            {
                "id": f"{url}#issuecomment-{issue['comments']['nodes'][n]['databaseId']}",
                "split": "dev" if len(cases) % 2 == 0 else "held_out",
                "created": issue["comments"]["nodes"][n]["createdAt"][:10],
                "sha": digest(issue["title"], issue["body"], *seen),
            }
        )
    return cases


def write(path: str, cases: list[dict]) -> None:
    Path(path).write_text("".join(json.dumps(c) + "\n" for c in cases))


def main() -> None:
    issues = load_issues()
    types, events = type_cases(issues), quiet_events(issues)
    write("data/issue_types.jsonl", types)
    write("data/quiet_events.jsonl", events)
    print(len(types), "issue types:", dict(Counter((c["expected"], c["split"]) for c in types)))
    print("  by repo:", dict(Counter(issues[c["id"]]["repo"] for c in types)))
    print(
        len(events),
        "quiet events:",
        dict(Counter(issues[c["id"].split("#")[0]]["repo"] for c in events)),
    )


if __name__ == "__main__":
    main()
