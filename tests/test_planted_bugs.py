"""Proves every planted bug is really there. Needs tinycache checked out next to this repo."""

import importlib.util
import os
from pathlib import Path

import pytest
import yaml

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
    exec(bug["setup"], scope)  # noqa: S102 - our own data file
    try:
        fixed = eval(bug["check"], scope)
    except KeyError:
        fixed = False
    assert not fixed


def test_ids_are_unique():
    assert len({b["id"] for b in BUGS}) == len(BUGS)
