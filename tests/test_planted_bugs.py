"""Proves every planted bug is really there. Needs tinycache checked out next to this repo."""

import importlib.util
import os
import types
from pathlib import Path

import pytest
import yaml

from caretaker_evals.reproduce import fixed_source, load

ROOT = Path(__file__).parent.parent
SOURCE = Path(os.environ.get("TINYCACHE", ROOT.parent / "tinycache")) / "src/tinycache/__init__.py"
BUGS = yaml.safe_load((ROOT / "data/planted_bugs.yaml").read_text())


@pytest.mark.skipif(not SOURCE.exists(), reason="tinycache is not checked out")
@pytest.mark.parametrize("bug", BUGS, ids=lambda b: b["id"])
def test_bug_is_present(bug):
    spec = importlib.util.spec_from_file_location("tinycache", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scope = vars(module).copy()
    exec(bug["setup"], scope)  # our own data file
    try:
        fixed = eval(bug["check"], scope)
    except KeyError:
        fixed = False
    assert not fixed


@pytest.mark.skipif(not SOURCE.exists(), reason="tinycache is not checked out")
@pytest.mark.parametrize("bug", BUGS, ids=lambda b: b["id"])
def test_each_fix_repairs_only_its_own_bug(bug):
    working = []
    for other in BUGS:
        scope = {}
        exec(fixed_source(SOURCE.read_text(), bug), scope)
        exec(other["setup"], scope)
        try:
            ok = eval(other["check"], scope)
        except KeyError:
            ok = False
        if ok:
            working.append(other["id"])
    assert working == [bug["id"]]


@pytest.mark.skipif(not SOURCE.exists(), reason="tinycache is not checked out")
@pytest.mark.parametrize("report", load("not-bugs"), ids=lambda r: r["id"])
def test_mistaken_reports_really_are_mistaken(report):
    # tinycache as a module, because one report is about importing from it
    module = types.ModuleType("tinycache")
    exec(fixed_source(SOURCE.read_text(), *BUGS), vars(module))
    scope = {**vars(module), "tinycache": module}
    exec(report["setup"].replace("import tinycache", "pass"), scope)
    assert eval(report["check"], scope)


def test_ids_are_unique():
    assert len({b["id"] for b in BUGS}) == len(BUGS)
