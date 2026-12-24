import json
from pathlib import Path

import pytest

from caretaker_evals import cases, report
from caretaker_evals.build import trusted_type

TRUTH = {"a": "bug", "b": "bug", "c": "docs", "d": "question"}


def rows(answers, **extra):
    return [{"id": i, "got": g, "trial": 0} | extra for i, g in answers.items()]


def test_right_answers_score_one_and_a_constant_does_not():
    assert report.summarise("types", TRUTH, rows(TRUTH))["f1"] == 1
    constant = report.summarise("types", TRUTH, rows(dict.fromkeys(TRUTH, "bug")))
    assert constant["accuracy"] == 0.5
    assert constant["f1"] < 0.3


def test_a_failed_call_is_counted_apart_from_wrong_answers():
    failed = [{"id": "a", "trial": 1, "error": "timeout", "cost_usd": 0.0}]
    s = report.summarise("types", TRUTH, rows(TRUTH) + failed)
    assert (s["accuracy"], s["unusable"]) == (1, 1)


def test_repeated_trials_do_not_narrow_the_range():
    wrong_once = TRUTH | {"a": "docs"}
    one = report.summarise("types", TRUTH, rows(wrong_once))
    five = report.summarise("types", TRUTH, rows(wrong_once) * 5)
    assert one["f1_range"] == five["f1_range"]


def test_false_alarms_and_misses():
    pairs = [("quiet", "speak"), ("quiet", "quiet"), ("speak", "speak"), ("speak", "speak")]
    assert report.rate(pairs, "quiet", "speak") == 0.5
    assert report.rate(pairs, "speak", "quiet") == 0


@pytest.mark.parametrize(
    ("actor", "kind", "expected"),
    [("maintainer", "User", "bug"), ("reporter", "User", None), ("labeler", "Bot", None)],
)
def test_only_labels_chosen_by_someone_else_count(actor, kind, expected):
    issue = {
        "repo": "astral-sh/uv",
        "author": {"login": "reporter"},
        "authorAssociation": "NONE",
        "labels": {"nodes": [{"name": "bug"}]},
        "timelineItems": {
            "nodes": [{"label": {"name": "bug"}, "actor": {"login": actor, "__typename": kind}}]
        },
    }
    assert trusted_type(issue) == expected


@pytest.mark.parametrize("task", ["types", "quiet"])
def test_committed_cases_are_clean(task):
    loaded = [json.loads(x) for x in Path(cases.FILES[task]).read_text().splitlines()]
    assert len({c["id"] for c in loaded}) == len(loaded)
    assert all(c["created"] >= "2026-11-01" for c in loaded)
    assert not any("body" in c or "title" in c for c in loaded)
