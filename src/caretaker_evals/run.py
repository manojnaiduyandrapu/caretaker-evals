"""Runs variants over the cases. Finished rows are kept, so a stopped run picks up again."""

import argparse
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import cases, variants

RESULTS = Path("results")
WORKERS = 12
# Assumed for the estimate only: tokens per answer, including thinking.
EXPECTED_OUTPUT_TOKENS = 500


def results_file(task: str) -> Path:
    return RESULTS / f"{task}.jsonl"


def estimate(todo: list[tuple], ready: dict[str, dict]) -> tuple[float, float]:
    """Returns (expected, worst case) in dollars."""
    from repo_caretaker.triage import MAX_TOKENS, SYSTEM

    expected = worst = 0.0
    for name, case_id, _ in todo:
        v = variants.MODELS[name]
        size = len((SYSTEM + variants.prompt_for(ready[case_id])).encode())
        price_in, price_out = float(v.input_usd_per_mtok), float(v.output_usd_per_mtok)
        expected += ((size / 3 + 500) * price_in + EXPECTED_OUTPUT_TOKENS * price_out) / 1e6
        worst += ((size + 1000) * price_in + MAX_TOKENS * price_out) / 1e6
    return expected, worst


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=list(cases.FILES))
    p.add_argument("--variants", default="agent,short-prompt")
    p.add_argument("--trials", type=int, default=3)
    p.add_argument("--split", choices=["dev", "held_out"], help="only this half of the cases")
    p.add_argument("--limit", type=int, help="only the first N cases, for a smoke test")
    p.add_argument("--max-usd", type=float, help="stop starting calls after this much is spent")
    p.add_argument("--go", action="store_true", help="really run. Without it, only the estimate")
    args = p.parse_args()

    labelled = [c for c in cases.load(args.task) if c["expected"]]
    if args.split:
        labelled = [c for c in labelled if c["split"] == args.split]
    if not labelled:
        sys.exit("No labelled cases yet. For quiet events, run: python -m caretaker_evals.label")
    ready = {c["id"]: c for c in cases.with_text(labelled)[: args.limit]}
    done = {
        (r["variant"], r["id"], r["trial"])
        for r in cases.read(str(results_file(args.task)))
        if "got" in r
    }
    todo = [
        (name, case_id, trial)
        for trial in range(args.trials)
        for case_id in ready
        for name in args.variants.split(",")
        if (name, case_id, trial) not in done
    ]
    expected, worst = estimate(todo, ready)
    print(f"{len(ready)} cases, {len(todo)} calls. About ${expected:.2f}, at most ${worst:.2f}.")
    if not args.go:
        return
    if args.max_usd is None:
        sys.exit("Set --max-usd")

    runners = {name: variants.ModelRunner(name) for name in {t[0] for t in todo}}
    lock, spent, errors = threading.Lock(), 0.0, 0
    RESULTS.mkdir(exist_ok=True)

    with results_file(args.task).open("a") as out:

        def one(job: tuple) -> None:
            nonlocal spent, errors
            name, case_id, trial = job
            if spent >= args.max_usd:
                return
            try:
                row = runners[name].run(args.task, ready[case_id])
            except Exception as e:  # a network or API failure is not a wrong answer
                row = {"cost_usd": 0.0, "error": type(e).__name__}
            with lock:
                spent += row["cost_usd"]
                errors += "error" in row
                out.write(json.dumps({"variant": name, "id": case_id, "trial": trial} | row) + "\n")
                out.flush()

        with ThreadPoolExecutor(WORKERS) as pool:
            list(pool.map(one, todo))
    print(f"Spent ${spent:.2f}. {errors} calls gave no usable answer.")


if __name__ == "__main__":
    main()
