"""Turns the saved rows into tables. Needs no model, network or issue text for model rows."""

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from . import cases, variants
from .run import results_file

CLASSES = {"types": ("bug", "feature", "question", "docs"), "quiet": ("quiet", "speak")}
RESAMPLES = 2000


def macro_f1(pairs: list[tuple[str, str]], classes: tuple[str, ...]) -> float:
    scores = []
    for c in classes:
        hit = sum(e == g == c for e, g in pairs)
        total = sum(e == c for e, _ in pairs) + sum(g == c for _, g in pairs)
        if total:
            scores.append(2 * hit / total)
    return mean(scores) if scores else 0.0


def interval(by_case: dict[str, list[tuple]], score) -> tuple[float, float]:
    """95% range from resampling whole cases, since repeated trials of one case are not new data."""
    rng = random.Random(0)
    groups = [by_case[k] for k in sorted(by_case)]
    draws = sorted(
        score([p for g in rng.choices(groups, k=len(groups)) for p in g]) for _ in range(RESAMPLES)
    )
    return draws[int(0.025 * RESAMPLES)], draws[int(0.975 * RESAMPLES)]


def rate(pairs: list[tuple[str, str]], expected: str, got: str) -> float:
    relevant = [g for e, g in pairs if e == expected]
    return sum(g == got for g in relevant) / len(relevant) if relevant else float("nan")


def summarise(task: str, truth: dict[str, str], rows: list[dict]) -> dict:
    by_case = defaultdict(list)
    for r in rows:
        if "got" in r and r["id"] in truth:
            by_case[r["id"]].append((truth[r["id"]], r["got"]))
    pairs = [p for g in by_case.values() for p in g]
    if not pairs:
        return {}

    def f1(ps):
        return macro_f1(ps, CLASSES[task])

    costs = [r["cost_usd"] for r in rows if "cost_usd" in r]
    seconds = [r["seconds"] for r in rows if "seconds" in r and "got" in r]
    return {
        "cases": len(by_case),
        "accuracy": mean(e == g for e, g in pairs),
        "f1": f1(pairs),
        "f1_range": interval(by_case, f1),
        "pairs": pairs,
        "trials": max(len(v) for v in by_case.values()),
        "same_every_time": mean(len({g for _, g in v}) == 1 for v in by_case.values()),
        "cost_per_1000": 1000 * mean(costs) if costs else 0.0,
        "seconds": median(seconds) if seconds else 0.0,
        "unusable": sum("error" in r for r in rows),
    }


def table(task: str, split: str) -> str:
    chosen = [c for c in cases.load(task) if c["split"] == split and c["expected"] in CLASSES[task]]
    truth = {c["id"]: c["expected"] for c in chosen}
    rows = defaultdict(list)
    for r in cases.read(str(results_file(task))):
        if r["id"] in truth:
            rows[r["variant"]].append(r)
    repeated = any(r["trial"] > 0 for rs in rows.values() for r in rs)
    names = [n for n in (*variants.RULES, *variants.MODELS) if n in rows]
    head = ["Variant", "Cases", "Accuracy", "Macro F1 (95% range)"]
    head += ["False alarms", "Missed"] if task == "quiet" else list(CLASSES[task])
    head += ["Same answer every trial"] if repeated else []
    head += ["Cost per 1,000", "Median time", "No usable answer"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for name in names:
        s = summarise(task, truth, rows[name])
        if not s:
            continue
        low, high = s["f1_range"]
        cells = [name, s["cases"], f"{s['accuracy']:.0%}", f"{s['f1']:.2f} ({low:.2f}-{high:.2f})"]
        if task == "quiet":
            cells += [
                f"{rate(s['pairs'], 'quiet', 'speak'):.0%}",
                f"{rate(s['pairs'], 'speak', 'quiet'):.0%}",
            ]
        else:
            cells += [f"{rate(s['pairs'], c, c):.0%}" for c in CLASSES[task]]
        free = name in variants.RULES
        if repeated:
            cells.append(f"{s['same_every_time']:.0%}" if s["trials"] > 1 else "-")
        cells += [
            "$0" if free else f"${s['cost_per_1000']:.2f}",
            "-" if free else f"{s['seconds']:.1f} s",
            s["unusable"],
        ]
        lines.append("| " + " | ".join(map(str, cells)) + " |")
    return "\n".join(lines)


def save_rule_rows(task: str) -> None:
    """The no-model baselines are saved like any other rows, so CI can rebuild the tables."""
    path = results_file(task)
    kept = [r for r in cases.read(str(path)) if r["variant"] not in variants.RULES]
    ready = cases.with_text([c for c in cases.load(task) if c["expected"]])
    new = [
        {"variant": name, "id": c["id"], "trial": 0, "got": rule(task, c)}
        for name, rule in variants.RULES.items()
        for c in ready
    ]
    path.parent.mkdir(exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in new + kept))


def agreement() -> str:
    """How often a person, labelling blind, agreed with the labels used for scoring."""
    ours = {x["id"]: x["label"] for x in cases.read(cases.LABELS)}
    theirs = {x["id"]: x["label"] for x in cases.read(cases.REVIEW)}
    both = [(ours[i], label) for i, label in theirs.items() if i in ours and label != "unsure"]
    if not both:
        return "No labels have been checked by a person yet."
    parts = [f"{sum(a == b for a, b in both)} of {len(both)} agree"]
    for kind in CLASSES["quiet"]:
        group = [a == b for a, b in both if a == kind]
        parts.append(f"{kind}: {sum(group)} of {len(group)}")
    return ", ".join(parts)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("task", choices=list(cases.FILES))
    p.add_argument("--split", choices=["dev", "held_out"], default="dev")
    p.add_argument("--baselines", action="store_true", help="recompute the no-model baselines")
    p.add_argument("--check", type=Path, help="fail unless this file contains the table")
    args = p.parse_args()
    if args.baselines:
        save_rule_rows(args.task)
    result = table(args.task, args.split)
    print(result)
    if args.task == "quiet":
        print(f"\nLabel check: {agreement()}")
    if args.check and result not in args.check.read_text():
        sys.exit(f"{args.check} does not contain this table")


if __name__ == "__main__":
    main()
