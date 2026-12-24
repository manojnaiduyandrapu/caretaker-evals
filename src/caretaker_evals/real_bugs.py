"""Can the agent reproduce bugs that real people reported in real projects?

Each case is an issue that a merged pull request fixed. The agent sees the code from just before
the fix. Its test has to fail there and pass on the code from just after.
The issue text and the code belong to other people, so only links and hashes are kept here.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .build import digest
from .cases import read
from .reproduce import MAX_USD_PER_REPORT, RUNS, fixed_repo, repo_of, run

CASES = "data/real_bugs.jsonl"
CACHE = Path("data/cache/real_bugs")
RESULTS = Path("results/real_bugs.jsonl")


def with_report(cases: list[dict]) -> list[dict]:
    """Adds the issue text. A case whose issue was edited since is left out, loudly."""
    with ThreadPoolExecutor(6) as pool:
        texts = list(pool.map(_issue, cases))
    ready = []
    for case, issue in zip(cases, texts, strict=True):
        if digest(issue["title"], issue["body"]) != case["sha"]:
            print(f"skipped, the issue was edited: {case['issue']}")
            continue
        ready.append(case | {"report": issue})
    return ready


def _issue(case: dict) -> dict:
    saved = CACHE / f"{case['id']}.json"
    if not saved.exists():
        path = case["issue"].removeprefix("https://github.com/")
        out = subprocess.run(
            ["gh", "api", f"repos/{path}", "--jq", "{title, body}"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        CACHE.mkdir(parents=True, exist_ok=True)
        issue = json.loads(out)
        saved.write_text(json.dumps(issue | {"body": issue["body"] or ""}))
    return json.loads(saved.read_text())


def build_images(cases: list[dict]) -> None:
    from repo_caretaker.sandbox import DockerSandbox, NoSandbox, build

    def one(job: tuple[str, str, str]) -> None:
        name, url, commit = job
        try:
            if DockerSandbox(name).commit == commit:
                return
        except NoSandbox:
            pass
        with tempfile.TemporaryDirectory() as folder:
            git = ["git", "-C", folder]
            subprocess.run([*git, "init", "-q"], check=True)
            subprocess.run([*git, "fetch", "-q", "--depth", "1", url, commit], check=True)
            subprocess.run([*git, "checkout", "-q", "FETCH_HEAD"], check=True)
            build(name, Path(folder))

    jobs = []
    for c in cases:
        url = c["issue"].split("/issues/")[0]
        jobs += [(repo_of("real", c), url, c["before"]), (fixed_repo(c), url, c["after"])]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(one, jobs))


def affordable(max_usd: float | None, already: int, rows: list[dict]) -> int:
    """How many reports can start now, if every one of them costs as much as it may."""
    if max_usd is None:
        return 8
    spent = sum(r["cost_usd"] for r in rows[already:])
    return min(8, int((max_usd - spent + 1e-9) / MAX_USD_PER_REPORT))


def outcome(row: dict) -> str:
    if row["correct"]:
        return "right"
    return {"reproduced": "wrong test", "not_reproduced": "not reproduced"}.get(
        row["outcome"], "gave up"
    )


def table(cases: list[dict], rows: list[dict]) -> str:
    """One line per version of the agent. Cases have equal weight, however often they ran."""
    ids = {c["id"] for c in cases}
    versions = defaultdict(list)
    for r in rows:
        if r["id"] in ids:
            versions[r["version"]].append(r)
    lines = [
        "| Agent | Bugs | Runs | Reproduced | Wrong test | Said it could not | Gave up "
        "| Cost per run | Median time |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for version, mine in versions.items():
        ends = [outcome(r) for r in mine]
        seconds = sorted(r["seconds"] for r in mine)[len(mine) // 2]
        right = ends.count("right")
        lines.append(
            f"| {version} | {len({r['id'] for r in mine})} | {len(mine)} "
            f"| **{right} ({right / len(mine):.0%})** | {ends.count('wrong test')} "
            f"| {ends.count('not reproduced')} | {ends.count('gave up')} "
            f"| ${sum(r['cost_usd'] for r in mine) / len(mine):.3f} | {seconds:.0f} s |"
        )
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--split", choices=["dev", "held_out", "from_traces"], default="dev")
    p.add_argument("--build", action="store_true", help="only build the sandbox images")
    p.add_argument("--version", help="a name for the agent as it is now. Needed to run it")
    p.add_argument("--trials", type=int, default=1)
    p.add_argument("--max-usd", type=float, help="never spend more than this")
    p.add_argument("--limit", type=int, help="only the first N cases")
    p.add_argument("--scripted", action="store_true", help="free: never finds the bug")
    p.add_argument("--go", action="store_true", help="really run the model")
    p.add_argument("--check", type=Path, help="fail unless this file contains the table")
    args = p.parse_args()
    cases = [c for c in read(CASES) if c["split"] == args.split][: args.limit]

    if args.build:
        return build_images(cases)
    if args.scripted or args.go:
        from repo_caretaker.investigator import ClaudeInvestigator, ScriptedInvestigator

        if args.go and not re.fullmatch(r"[\w.-]+", args.version or ""):
            sys.exit("Name the agent with --version")
        if args.go and args.max_usd is None:
            sys.exit("Set --max-usd")
        ready = with_report(cases)
        build_images(ready)
        results, model = RESULTS, ClaudeInvestigator
        if args.scripted:
            RUNS.mkdir(exist_ok=True)
            results = RUNS / f"scripted-{uuid.uuid4().hex[:8]}.jsonl"
            steps = [
                {"run_test": {"code": "def test_x():\n    assert False\n"}},
                {"finish": {"outcome": "reproduced", "summary": "scripted"}},
            ]
            scripts = {f"github:{c['id']}": steps for c in ready}

            def model(_):
                return ScriptedInvestigator(scripts)

        done = {(r["id"], r["version"], r["trial"]) for r in read(str(results))}
        already = len(read(str(results)))
        for trial in range(args.trials):
            version = args.version or "scripted"
            todo = [c for c in ready if (c["id"], version, trial) not in done]
            while todo:
                n = affordable(args.max_usd, already, read(str(results)))
                if not n:
                    print(f"Stopped at the spending limit. {len(todo)} runs are left.")
                    break
                run("real", todo[:n], model, results, version=version, trial=trial)
                todo = todo[n:]
        print(table(cases, read(str(results))))
        return
    rows = read(str(RESULTS))
    if not any(r["id"] in {c["id"] for c in cases} for r in rows):
        most = len(cases) * args.trials * MAX_USD_PER_REPORT
        print(f"{len(cases)} bugs, at most ${most:.2f}. Add --go to run.")
        return
    result = table(cases, rows)
    print(result)
    if args.check and result not in args.check.read_text():
        sys.exit(f"{args.check} does not contain this table")


if __name__ == "__main__":
    main()
