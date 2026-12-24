"""Downloads public issues with their labels, who applied them, and all comments.

The text belongs to other people, so it stays in data/cache, which git ignores. The committed
datasets hold only links, labels and hashes. Needs the GitHub CLI, signed in.
"""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CACHE = Path("data/cache/issues")
SINCE = "2026-11-01"
# How each repo names the issue types the agent uses.
TYPE_LABELS = {
    "astral-sh/uv": {
        "bug": "bug",
        "enhancement": "feature",
        "question": "question",
        "documentation": "docs",
    },
    "astral-sh/ruff": {"bug": "bug", "question": "question", "documentation": "docs"},
    "marimo-team/marimo": {
        "bug": "bug",
        "enhancement": "feature",
        "question": "question",
        "documentation": "docs",
    },
    "pandas-dev/pandas": {"Bug": "bug", "Enhancement": "feature", "Docs": "docs"},
    "pydantic/pydantic": {
        "bug V2": "bug",
        "feature request": "feature",
        "question": "question",
        "documentation": "docs",
    },
    "streamlit/streamlit": {
        "type:bug": "bug",
        "type:enhancement": "feature",
        "type:docs": "docs",
    },
    # Added because their maintainers label by hand, where most repos rely on issue templates.
    "astral-sh/ty": {
        "bug": "bug",
        "feature": "feature",
        "question": "question",
        "documentation": "docs",
    },
    "cli/cli": {"bug": "bug", "enhancement": "feature", "docs": "docs"},
    "hashicorp/terraform": {"bug": "bug", "enhancement": "feature", "documentation": "docs"},
    "jj-vcs/jj": {"🐛bug": "bug", "enhancement🏗️": "feature", "documentation": "docs"},
    "numpy/numpy": {
        "00 - Bug": "bug",
        "01 - Enhancement": "feature",
        "04 - Documentation": "docs",
    },
    "plotly/dash": {"bug": "bug", "enhancement": "feature", "documentation": "docs"},
    "sqlalchemy/sqlalchemy": {
        "bug": "bug",
        "use case": "feature",
        "question": "question",
        "documentation": "docs",
    },
    "tokio-rs/tokio": {"C-bug": "bug", "C-feature-request": "feature", "T-docs": "docs"},
}
QUERY = """
query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 25, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes { ... on Issue {
      number title body url createdAt closedAt stateReason lastEditedAt
      author { login __typename } authorAssociation
      labels(first: 30) { nodes { name } }
      timelineItems(first: 60, itemTypes: [LABELED_EVENT]) { nodes { ... on LabeledEvent {
        createdAt actor { login __typename } label { name } } } }
      comments(first: 60) { totalCount nodes {
        databaseId body createdAt authorAssociation author { login __typename } } }
    } }
  }
}"""


def fetch_repo(repo: str) -> int:
    issues, after = [], None
    while True:
        args = ["-f", f"query={QUERY}", "-f", f"q=repo:{repo} is:issue created:>={SINCE}"]
        if after:
            args += ["-f", f"after={after}"]
        out = subprocess.run(["gh", "api", "graphql", *args], capture_output=True, text=True)
        if out.returncode:
            raise RuntimeError(f"{repo}: {out.stderr.strip()}")
        page = json.loads(out.stdout)["data"]["search"]
        issues += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / f"{repo.replace('/', '__')}.json").write_text(json.dumps(issues, indent=1))
    return len(issues)


def main() -> None:
    with ThreadPoolExecutor(6) as pool:
        for repo, n in zip(TYPE_LABELS, pool.map(fetch_repo, TYPE_LABELS), strict=True):
            print(f"{repo}: {n} issues")


if __name__ == "__main__":
    main()
