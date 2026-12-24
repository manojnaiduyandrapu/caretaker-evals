"""What gets compared: the agent, a cheaper model, a bare prompt, and two that use no model."""

import re
import time
from dataclasses import dataclass
from decimal import Decimal

SHORT_PROMPT = "Triage the newest event in this GitHub issue thread. The user message is JSON."

# The live agent only speaks through these two actions. Investigating happens silently.
SPEAKS = ("ask_reporter", "reply")


@dataclass(frozen=True)
class Variant:
    model: str
    input_usd_per_mtok: str
    output_usd_per_mtok: str
    short_prompt: bool = False


MODELS = {
    "agent": Variant("claude-opus-5-6", "4", "20"),
    "agent-haiku": Variant("claude-haiku-5-5", "0.10", "0.50"),
    "short-prompt": Variant("claude-opus-5-6", "4", "20", short_prompt=True),
}


def constant(task: str, case: dict) -> str:
    return {"types": "bug", "quiet": "quiet"}[task]


def keywords(task: str, case: dict) -> str:
    if task == "quiet":
        return "speak" if "?" in case["event"]["payload"]["comment"] else "quiet"
    title = case["item"]["title"].lower()
    if re.search(r"\bdocs?\b|documentation|typo|readme", title):
        return "docs"
    if re.search(r"^(how|why|what|is|can|does|should)\b|\?|question", title):
        return "question"
    if re.search(r"\b(add|support|allow|feature|enh|option|proposal|expose|provide)\b", title):
        return "feature"
    return "bug"


RULES = {"constant": constant, "keywords": keywords}


def prompt_for(case: dict) -> str:
    from repo_caretaker.triage import build_prompt

    return build_prompt(case["item"], case["event"], known_issues=[])


class ModelRunner:
    """Calls the agent's own triage code, so the eval measures what actually runs."""

    def __init__(self, name: str):
        from repo_caretaker.config import Settings
        from repo_caretaker.triage import SYSTEM, ClaudeModel

        v = MODELS[name]
        self.variant = v
        settings = Settings(
            model=v.model,
            input_usd_per_mtok=Decimal(v.input_usd_per_mtok),
            output_usd_per_mtok=Decimal(v.output_usd_per_mtok),
        )
        self._model = ClaudeModel(settings, SHORT_PROMPT if v.short_prompt else SYSTEM)

    def run(self, task: str, case: dict) -> dict:
        start = time.monotonic()
        answer = self._model.triage(case["id"], prompt_for(case))
        row = {
            "cost_usd": float(answer.cost_usd),
            "seconds": round(time.monotonic() - start, 2),
            "served_by": answer.served_by,
        }
        if answer.served_by != self.variant.model:
            return row | {"error": f"asked for {self.variant.model}"}
        if answer.decision is None:
            return row | {"error": answer.error}
        d = answer.decision
        speaks = d.action in SPEAKS and bool((d.reply or "").strip())
        got = d.type if task == "types" else ("speak" if speaks else "quiet")
        return row | {"got": got, "action": d.action}
