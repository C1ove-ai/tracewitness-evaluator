"""Replay an explicitly authored synthetic example through the normal evaluator."""
import json
from pathlib import Path
from .__main__ import execute, load_cases
from .diagnostics import token_counter
from .runtime import ROLES, read

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def run(out):
    cases = load_cases(EXAMPLES / "observable.jsonl")
    replies = read(EXAMPLES / "demo-replies.json")
    count, basis = token_counter("demo-tokenizer.json", EXAMPLES)
    config = {"models": {r: {"id": r, "base_url": "fixture", "api_key": ""} for r in ROLES},
              "decision_mode": "fine", "timeout_seconds": 1, "max_tokens": 8192, "validation_retries": 0}

    def fixture(route, body, timeout):
        key = route["id"]
        if key == "similarity":
            packet = json.loads(body["messages"][1]["content"])
            key = "semantic_XY" if packet["X"] == cases[0]["candidates"][0]["cot"] else "semantic_YX"
        return json.dumps(replies[key])

    return execute(cases, config, out, count, basis, transport=fixture, demo=True)
