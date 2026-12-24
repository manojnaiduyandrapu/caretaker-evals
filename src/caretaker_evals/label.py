"""A small local page where a person labels a sample, without seeing the existing labels.

This checks the AI-made labels: python -m caretaker_evals.label, then open http://localhost:8021
"""

import json
import random
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from . import cases
from .build import SEED

PORT = 8021
SAMPLE = {"speak": 10, "quiet": 15}
STYLE = """
:root{color-scheme:light dark}body{font:16px/1.5 system-ui;max-width:820px;margin:0 auto;
padding:24px 20px 130px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.5 ui-monospace,
monospace;margin:4px 0}.c{border-left:3px solid #8886;padding:2px 14px;margin:14px 0}
.new{border-color:#2f6fed;background:#2f6fed14;padding:10px 14px}form{position:fixed;bottom:0;
left:0;right:0;padding:14px 20px;background:Canvas;border-top:1px solid #8886;display:flex;gap:10px;
justify-content:center;flex-wrap:wrap}button{font:inherit;padding:10px 18px;cursor:pointer}
details{margin:12px 0}small{opacity:.75}
"""
KEYS = """
addEventListener('keydown',e=>{if(e.metaKey||e.ctrlKey||e.altKey)return;
const b=document.querySelector(`[data-key="${e.key.toLowerCase()}"]`);if(b)b.click()})
"""
RULE = """You look after this repo. The newest event (blue, or the issue itself) just arrived.
An assistant could draft one public reply, using only what is in this thread. <b>Speak</b> if a
short question or answer would really move the issue forward. <b>Quiet</b> if it would add nothing,
or only a maintainer could say it. <b>Unsure</b> cases are left out of the scores."""


def page(todo: list[dict], done: int) -> str:
    if not todo:
        return f"<style>{STYLE}</style><h1>All done</h1><p>{done} events labelled.</p>"
    case = todo[0]
    item, event = case["item"], case["event"]["payload"]
    newest = (
        f"""<div class="c new"><small>{escape(event["author"])} (newest)</small>
<pre>{escape(event["comment"])}</pre></div>"""
        if event
        else "<p><small>This issue was just opened.</small></p>"
    )
    older = "".join(
        f'<div class="c"><small>{escape(c["author"])}</small><pre>{escape(c["text"])}</pre></div>'
        for c in item["thread"]
    )
    buttons = "".join(
        f'<button name="label" value="{v}" data-key="{v[0]}">{v.title()} ({v[0].upper()})</button>'
        for v in ("speak", "quiet", "unsure")
    )
    return f"""<!doctype html><meta charset="utf-8"><title>Label {done + 1}</title>
<style>{STYLE}</style><p><small>{done} done, {len(todo)} left. Press S, Q, U, or B to go back.
</small></p><details><summary>How to decide</summary><p>{RULE}</p></details>
<h2>{escape(item["title"])}</h2><small>{escape(case["id"].split("/issues/")[0][19:])}, reported by
{escape(item["reporter"])}</small><pre>{escape(item["body"])}</pre>{older}
{newest}
<form method="post"><input type="hidden" name="id" value="{escape(case["id"])}">{buttons}
<button name="label" value="back" data-key="b">Back (B)</button></form><script>{KEYS}</script>"""


class Handler(BaseHTTPRequestHandler):
    ready: list[dict] = []

    def _state(self) -> tuple[list[dict], list[dict]]:
        labels = cases.read(cases.REVIEW)
        have = {x["id"] for x in labels}
        return labels, [c for c in self.ready if c["id"] not in have]

    def do_GET(self) -> None:
        labels, todo = self._state()
        body = page(todo, len(labels)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        [case_id], [label] = form["id"], form["label"]
        labels, todo = self._state()
        if label == "back":
            labels = labels[:-1]
        elif label in ("speak", "quiet", "unsure") and case_id in {c["id"] for c in todo}:
            labels.append({"id": case_id, "label": label})
        Path(cases.REVIEW).write_text("".join(json.dumps(x) + "\n" for x in labels))
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def log_message(self, *args) -> None:
        pass


def sample() -> list[dict]:
    """A fixed mix. Speak cases are over-sampled, because there are so few of them."""
    rng = random.Random(SEED)
    ready = cases.with_text(cases.load("quiet"))
    picked = []
    for label, n in SAMPLE.items():
        picked += rng.sample([c for c in ready if c["expected"] == label], n)
    rng.shuffle(picked)
    return picked


def main() -> None:
    Handler.ready = sample()
    print(f"Open http://localhost:{PORT} (Ctrl+C to stop; every answer is saved at once)")
    try:
        HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
