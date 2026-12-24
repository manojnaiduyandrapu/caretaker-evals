"""Turns a live investigation that went wrong into an eval case, once someone has fixed the bug.

    wakelog export me/lib#12 > story.json
    python -m caretaker_evals.from_trace story.json --fixed-by COMMIT

The trace says which issue it was and what the agent did. The fix says what the right answer
was: from now on, the agent's test has to fail before that commit and pass after it.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .build import digest
from .cases import read
from .real_bugs import CASES


def make_case(story: dict, issue: dict, before: str, after: str) -> dict:
    tries = [w for w in story["wake_ups"] if w["trigger"] == "investigation"]
    if not tries:
        raise ValueError("the agent never investigated this issue")
    last = tries[-1]
    repo, _, number = story["subject"].rpartition("#")
    return {
        "id": f"{repo.split('/')[1].lower()}-{number}",
        "issue": f"https://github.com/{repo}/issues/{number}",
        "before": before,
        "after": after,
        "split": "from_traces",
        "sha": digest(issue["title"], issue["body"] or ""),
        "trace": {
            "id": last["trace_id"],
            "agent_said": last["outcome"],
            "steps": [s.get("tool") or "model" for s in last["steps"]],
            "alerts": [a["rule"] for a in story["alerts"]],
        },
    }


def _gh(path: str, fields: str) -> dict:
    command = ["gh", "api", path, "--jq", fields]
    out = subprocess.run(command, capture_output=True, text=True)
    if out.returncode:
        sys.exit(f"{path}: {out.stderr.strip()}")
    return json.loads(out.stdout)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("story", type=Path, help="what `wakelog export` printed")
    p.add_argument("--fixed-by", required=True, help="the commit that fixed the bug")
    args = p.parse_args()
    story = json.loads(args.story.read_text())
    repo, _, number = story["subject"].rpartition("#")
    issue = _gh(f"repos/{repo}/issues/{number}", "{title, body}")
    fix = _gh(f"repos/{repo}/commits/{args.fixed_by}", "{sha, before: .parents[0].sha}")
    try:
        case = make_case(story, issue, fix["before"], fix["sha"])
    except ValueError as e:
        sys.exit(str(e))
    if any(c["id"] == case["id"] for c in read(CASES)):
        sys.exit(f"{case['id']} is already a case")
    with open(CASES, "a") as f:
        f.write(json.dumps(case) + "\n")
    print(f"Added {case['id']}. Run it with: real_bugs --split from_traces")


if __name__ == "__main__":
    main()
