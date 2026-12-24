"""Can the agent tell a real bug from a mistaken report? Runs its real code, database and sandbox.

A reproduction only counts if the agent's test fails on the buggy code and passes once that one
bug is fixed. A test that fails for some other reason therefore scores zero.
For a report that is not a bug, the only right answer is that it could not be reproduced.
"""

import argparse
import json
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import yaml

CASES = {"bugs": Path("data/planted_bugs.yaml"), "not-bugs": Path("data/not_bugs.yaml")}
RESULTS = {
    "bugs": Path("results/reproduce.jsonl"),
    "not-bugs": Path("results/not_bugs.jsonl"),
}
RUNS = Path("runs")
SOURCE = "src/tinycache/__init__.py"
# Planted bugs are investigated in the first, mistaken reports in the second.
REPOS = {"bugs": "eval/tinycache", "not-bugs": "eval/tinycache-repaired"}
MAX_USD_PER_REPORT = 0.50


def load(kind: str) -> list[dict]:
    return yaml.safe_load(CASES[kind].read_text())


def fixed_source(source: str, *bugs: dict) -> str:
    for bug in bugs:
        for old, new in bug["fix"]:
            if source.count(old) != 1:
                raise ValueError(f"{bug['id']}: the fix does not fit tinycache any more")
            source = source.replace(old, new)
    return source


def reference_test(bug: dict) -> str:
    """The answer key as a test. Used to check the grader without paying for a model."""
    lines = [*bug["setup"].split("; "), f"assert {bug['check']}"]
    body = "".join(f"    {line}\n" for line in lines)
    return f"from tinycache import Cache, cached\n\n\ndef test_bug():\n{body}"


def build_images(tinycache: Path, kind: str) -> None:
    from repo_caretaker.sandbox import build

    def one(job: tuple[str, list[dict]]) -> None:
        repo, bugs = job
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["git", "clone", "-q", str(tinycache), folder], check=True)
            # The README says the repo has bugs on purpose, which would give the game away.
            readme = Path(folder, "README.md")
            text = readme.read_text()
            readme.write_text(text[: text.index("This is a practice repo")])
            source = Path(folder, SOURCE)
            source.write_text(fixed_source(source.read_text(), *bugs))
            who = ["-c", "user.name=eval", "-c", "user.email=eval@example.com"]
            subprocess.run(["git", "-C", folder, *who, "commit", "-qam", "eval"], check=True)
            build(repo, Path(folder))

    planted = load("bugs")
    if kind == "not-bugs":
        one((REPOS[kind], planted))
        return
    one((REPOS[kind], []))  # first, so the others reuse its cached layers
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(one, [(fixed_repo(b), [b]) for b in planted]))


def repo_of(kind: str, bug: dict) -> str:
    return REPOS.get(kind) or f"eval/{bug['id']}"  # a real bug has a repo of its own


def fixed_repo(bug: dict) -> str:
    return f"eval/fixed-{bug['id']}"


def grade(kind: str, bug: dict, result: dict) -> dict:
    from repo_caretaker.sandbox import DockerSandbox

    if kind == "not-bugs":
        return {"correct": result["outcome"] == "not_reproduced"}
    test = result.get("test")
    if not test:
        return {"correct": False}
    before = DockerSandbox(repo_of(kind, bug)).run_test(test).result
    after = DockerSandbox(fixed_repo(bug)).run_test(test).result
    return {
        "before_fix": before,
        "after_fix": after,
        "correct": (before, after) == ("failed", "passed"),
    }


def run(
    kind: str, bugs: list[dict], make_model, results: Path, cap=MAX_USD_PER_REPORT, **about
) -> None:
    """Adds a row per report to results. `about` goes into every row."""
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    from repo_caretaker import ingest, investigator, telemetry, worker
    from repo_caretaker.clock import RealClock
    from repo_caretaker.config import Settings
    from repo_caretaker.db import connect, migrate
    from repo_caretaker.sandbox import DockerSandbox
    from repo_caretaker.triage import Decision, ScriptedModel

    telemetry.setup("eval")  # sends traces if OTEL_EXPORTER_OTLP_ENDPOINT is set
    base = Settings()
    name = f"eval_{uuid.uuid4().hex[:12]}"
    settings = replace(
        base,
        database_url=make_conninfo(base.database_url, dbname=name),
        webhook_secret="eval",
        allowed_repos=frozenset(repo_of(kind, b) for b in bugs),
        control_issue=999,
        max_usd_per_issue=Decimal(str(cap)),
    )
    # Triage is scored elsewhere, so here every report goes straight to an investigation.
    go = Decision(
        type="bug",
        priority="normal",
        duplicate_of=None,
        action="investigate",
        reply=None,
        reason="eval",
    )
    triage = ScriptedModel({f"github:{b['id']}": go for b in bugs})
    lock = threading.Lock()

    def one(numbered: tuple[int, dict]) -> None:
        number, bug = numbered
        started = time.monotonic()
        with connect(settings.database_url) as conn:
            mine = "select i.* from investigations i join work_items w on w.id = i.work_item_id "
            mine += "where w.issue_number = %s"
            while (job := conn.execute(mine, (number,)).fetchone())["status"] == "pending":
                # Any thread may pick up any report, so each one just helps until its own is done.
                if not investigator.run_once(
                    conn, settings, RealClock(), make_model(settings), DockerSandbox
                ):
                    time.sleep(0.5)
            calls = conn.execute(
                """select key, answer, error, cost_usd from model_calls
                   where key like %s order by key""",
                (f"investigation:{job['id']}:%",),
            ).fetchall()
        result = job["result"]
        row = {
            "id": bug["id"],
            **about,
            "outcome": result["outcome"],
            "summary": result["summary"],
            "test": result.get("test"),
            "model_calls": len(calls),
            "cost_usd": float(sum(c["cost_usd"] for c in calls)),
            "seconds": round(time.monotonic() - started, 1),
        }
        with lock:  # the full run stays local. It is saved before grading, which could fail.
            RUNS.mkdir(exist_ok=True)
            (RUNS / f"{name}-{bug['id']}.json").write_text(
                json.dumps({"row": row, "calls": calls}, default=str, indent=1)
            )
        row["ran"] = [t for c in calls for t in _ran(c["answer"])]
        row |= grade(kind, bug, result)
        with lock, results.open("a") as out:
            out.write(json.dumps(row) + "\n")

    with connect(base.database_url) as admin:
        admin.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
        try:
            with connect(settings.database_url) as conn:
                migrate(conn)
                investigator.setup(conn)
                for number, bug in enumerate(bugs, 1):
                    issue = {"number": number, "user": {"login": "reporter"}, **bug["report"]}
                    payload = {
                        "action": "opened",
                        "repository": {"full_name": repo_of(kind, bug)},
                        "issue": issue,
                    }
                    body = json.dumps(payload).encode()
                    ingest.receive(
                        conn,
                        settings,
                        RealClock().now(),
                        delivery=bug["id"],
                        event="issues",
                        signature=ingest.sign("eval", body),
                        body=body,
                    )
                while worker.run_once(conn, settings, triage):
                    pass
            with ThreadPoolExecutor(min(8, len(bugs))) as pool:
                list(pool.map(one, enumerate(bugs, 1)))
        finally:
            admin.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(name)))


def _ran(answer: list[dict] | None) -> list[str]:
    """Every test the model ran and every path it opened, including the ones on the way."""
    calls = [b["input"] for b in answer or [] if b["type"] == "tool_use" and b["name"] != "finish"]
    return [v for call in calls for v in call.values() if isinstance(v, str)]


def table(kind: str, cases: list[dict], rows: list[dict]) -> str:
    if kind == "not-bugs":
        why = {c["id"]: c["why"] for c in cases}
        lines = [
            "| Report | Why it is not a bug | Agent said | Correct | Model calls | Cost | Time |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in rows:
            lines.append(
                f"| {r['id']} | {why[r['id']]} | {r['outcome'].replace('_', ' ')} "
                f"| {'**yes**' if r['correct'] else 'no'} | {r['model_calls']} "
                f"| ${r['cost_usd']:.3f} | {r['seconds']:.0f} s |"
            )
        return "\n".join(lines)
    lines = [
        "| Planted bug | Agent said | Test fails before the fix | Passes after it | Correct "
        "| Model calls | Cost | Time |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        before = {"failed": "yes", None: "-"}.get(r.get("before_fix"), "no")
        after = {"passed": "yes", None: "-"}.get(r.get("after_fix"), "no")
        lines.append(
            f"| {r['id']} | {r['outcome'].replace('_', ' ')} | {before} | {after} "
            f"| {'**yes**' if r['correct'] else 'no'} | {r['model_calls']} "
            f"| ${r['cost_usd']:.3f} | {r['seconds']:.0f} s |"
        )
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=list(CASES))
    p.add_argument("--tinycache", type=Path, default=Path("../tinycache"))
    p.add_argument("--scripted", action="store_true", help="free: answers from the answer key")
    p.add_argument("--go", action="store_true", help="really run the model")
    p.add_argument("--check", type=Path, help="fail unless this file contains the table")
    args = p.parse_args()
    bugs = load(args.kind)
    saved = RESULTS[args.kind]

    if args.scripted or args.go:
        if args.go and saved.exists():
            sys.exit(f"{saved} already has a run. Move it away first.")
        from repo_caretaker.investigator import ClaudeInvestigator, ScriptedInvestigator

        build_images(args.tinycache, args.kind)
        if args.scripted:
            outcome = "reproduced" if args.kind == "bugs" else "not_reproduced"
            finish = {"finish": {"outcome": outcome, "summary": "scripted"}}
            scripts = {
                f"github:{b['id']}": [{"run_test": {"code": reference_test(b)}}, finish]
                for b in bugs
            }
            results = RUNS / f"scripted-{uuid.uuid4().hex[:8]}.jsonl"
            RUNS.mkdir(exist_ok=True)
            run(args.kind, bugs, lambda _: ScriptedInvestigator(scripts), results)
        else:
            results = saved
            run(args.kind, bugs, ClaudeInvestigator, results)
    elif saved.exists():
        results = saved
    else:
        print(
            f"{len(bugs)} reports, at most ${len(bugs) * MAX_USD_PER_REPORT:.2f}. Add --go to run."
        )
        return

    order = [b["id"] for b in bugs]
    rows = [json.loads(line) for line in results.read_text().splitlines()]
    rows.sort(key=lambda r: order.index(r["id"]))
    result = table(args.kind, bugs, rows)
    print(result)
    print(
        f"\n{sum(r['correct'] for r in rows)} of {len(rows)} correct, "
        f"${sum(r['cost_usd'] for r in rows):.2f}"
    )
    if args.check and result not in args.check.read_text():
        sys.exit(f"{args.check} does not contain this table")


if __name__ == "__main__":
    main()
