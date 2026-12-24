import pytest

from caretaker_evals.cases import read
from caretaker_evals.from_trace import make_case
from caretaker_evals.real_bugs import CASES, affordable, table

STEPS = [{"model": "m"}, {"tool": "read_file"}, {"model": "m"}, {"tool": "finish"}]
STORY = {
    "subject": "me/lib#12",
    "alerts": [{"rule": "tool_failing", "message": "..."}],
    "wake_ups": [
        {"trace_id": "a", "trigger": "issue_opened", "outcome": "queued_investigation"},
        {"trace_id": "b", "trigger": "investigation", "outcome": "gave_up", "steps": STEPS},
        {"trace_id": "c", "trigger": "investigation_finished", "outcome": "told_maintainer"},
    ],
}
ISSUE = {"title": "Broken", "body": None}


def test_a_failed_investigation_becomes_a_case():
    case = make_case(STORY, ISSUE, "old", "new")
    assert (case["id"], case["before"], case["after"]) == ("lib-12", "old", "new")
    assert case["issue"] == "https://github.com/me/lib/issues/12"
    assert case["trace"] == {
        "id": "b",
        "agent_said": "gave_up",
        "steps": ["model", "read_file", "model", "finish"],
        "alerts": ["tool_failing"],
    }


def test_an_issue_that_was_never_investigated_is_refused():
    with pytest.raises(ValueError):
        make_case(STORY | {"wake_ups": STORY["wake_ups"][:1]}, ISSUE, "old", "new")


def test_the_table_separates_the_ways_to_fail():
    ends = [("reproduced", True), ("reproduced", False), ("not_reproduced", False)]
    rows = [
        {"id": "a", "version": "v1", "outcome": o, "correct": c, "cost_usd": 0.1, "seconds": 5}
        for o, c in [*ends, ("gave_up", False)]
    ]
    last = table([{"id": "a"}], rows).splitlines()[-1]
    assert last == "| v1 | 1 | 4 | **1 (25%)** | 1 | 1 | 1 | $0.100 | 5 s |"


def test_the_spending_limit_counts_the_worst_case():
    old = [{"cost_usd": 9}]
    assert affordable(4, 1, old) == 8
    assert affordable(4, 1, [*old, {"cost_usd": 2.6}]) == 2
    assert affordable(4, 1, [*old, {"cost_usd": 3.6}]) == 0


def test_cases_are_unique_and_hold_no_issue_text():
    cases = read(CASES)
    assert len({c["id"] for c in cases}) == len(cases)
    assert all(not {"title", "body", "report"} & c.keys() for c in cases)
