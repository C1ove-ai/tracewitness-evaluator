import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from secrets import token_hex
import tempfile
from threading import Thread
import unittest
from urllib.parse import urlunsplit
from unittest.mock import patch

from tracewitness.__main__ import load_cases, main
from tracewitness.demo import EXAMPLES
from tracewitness.diagnostics import similarity
from tracewitness.protocol import evidence, frozen, score, validate_case, validate_item
from tracewitness.runtime import ROLES, read, save
from tracewitness.pipeline import evaluate


class EvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.case = load_cases(EXAMPLES / "observable.jsonl")[0]
        self.replies = read(EXAMPLES / "demo-replies.json")
        self.items = frozen(self.replies["freeze"], self.case)

    def test_demo(self):
        out = self.root / "demo"
        self.assertEqual(main(["demo", "--out", str(out)]), 0)
        row, = read(out / "scores.json")
        self.assertEqual([row[k] for k in ("A", "E", "H", "quality_100", "length_ratio_pct", "similarity_100")],
                         [0.8, 0.5, 0, 76, 55, 78])
        audit, = read(out / "audit.json")
        self.assertEqual(audit["disputed_ids"], ["F2"])
        self.assertIsNone(row["sim_uncertainty_and_alternatives"])

    def test_fine_gate_and_partial_credit(self):
        labels = copy.deepcopy(self.replies["judge_a"])
        for name in ("evidence_to_inference", "inference_to_action"):
            labels["D1"][name] = {"points": 0, "event_ids": [], "quote": ""}
        self.assertEqual(score(self.items, labels, "observable", "fine")["A"], 0)
        labels["D1"] = {"label": "partial", "quote": "six"}
        self.assertEqual(score(self.items, labels, "observable", "coarse")["quality_100"], 62.5)
        labels["D1"] = None
        self.assertIsNone(score(self.items, labels, "observable", "coarse")["quality_100"])

    def test_native_and_qa(self):
        native, qa = load_cases(EXAMPLES / "native-and-qa.jsonl")
        selection = {"steps": [{"turn": i, "description": t, "native_quote": t}
                                for i, t in enumerate(native["native_turns"], 1)],
                     "facts": self.replies["freeze"]["facts"], "decisions": []}
        items = frozen(selection, native)
        labels = {k: {"label": v} for k, v in (("S1","present"),("S2","partial"),("F1","correct"),("F2","partial"))}
        labels["H"] = []
        self.assertEqual(score(items, labels, "native", "fine")["quality_100"], 62.5)
        labels["H"] = [{"kind": "invalid_reasoning"}]
        self.assertAlmostEqual(score({"S1":{}}, labels, qa["track"], "fine")["quality_100"], 100*40/60)
        selection["steps"][0]["native_quote"] = "wrong excerpt"
        with self.assertRaises(ValueError):
            frozen(selection, native)

    def test_source_and_critical_checks(self):
        self.assertNotIn("candidates", evidence(self.case))
        self.assertNotIn("execution_summary", evidence(self.case))
        sel = copy.deepcopy(self.replies["freeze"])
        sel["decisions"][0]["evidence_ids"] = ["e4"]
        with self.assertRaises(ValueError):
            frozen(sel, self.case)
        self.case["events"][0], self.case["events"][1] = self.case["events"][1], self.case["events"][0]
        with self.assertRaises(ValueError):
            validate_case(self.case)
        cot = self.case["candidates"][0]["cot"]
        err = {"kind": "future_information", "quote": cot, "claim_quote":"four units", "evidence_ids":["e4"],
               "as_of_event":"e3", "reason":"Later receipt", "impact":"decision", "impact_reason":"Changed action"}
        validate_item("H", [err], self.items, self.case, cot, "fine")
        for changed in ({"evidence_ids":["e2"]}, {"claim_quote":"absent phrase"}, {"as_of_event":"unknown"}):
            with self.assertRaises(ValueError):
                validate_item("H", [{**err, **changed}], self.items, self.case, cot, "fine")

    def test_semantic_binding(self):
        first = self.replies["semantic_XY"]
        first["dimensions"]["solution_strategy"]["x"]["quote"] = "wrong side"
        with self.assertRaises(ValueError):
            similarity(first, self.case["candidates"][0]["cot"], self.case["execution_summary"])

    def test_native_and_qa_end_to_end(self):
        cases = load_cases(EXAMPLES / "native-and-qa.jsonl")
        class SyntheticClient:
            config = {"decision_mode": "fine"}

            def call(self, role, slot, instruction, packet, validate):
                if role == "freeze":
                    steps = [{"turn": i, "description": t, "native_quote": t}
                             for i, t in enumerate(packet["native_turns"], 1)]
                    facts = [{"description": "Starting value", "evidence_ids": ["e2"]}] if packet["events"] else []
                    return validate({"steps": steps, "facts": facts, "decisions": []})
                if role.startswith("judge"):
                    checks = {k: {"label": "omitted", "quote": ""} for k in packet["rubric"]}
                    return validate({**checks, "H": []})
                return validate({"holistic": 30, "dimensions": {
                    k: {"x": {"status": "absent", "quote": ""}, "y": {"status": "absent", "quote": ""}, "score": None}
                    for k in packet["dimensions"]}})
        rows, audits, rubrics = evaluate(cases, SyntheticClient(), len, "test-counter")
        self.assertEqual(len(rubrics), 2)
        self.assertEqual(rows[0]["quality_100"], 25)
        self.assertAlmostEqual(rows[1]["quality_100"], 100/3)
        self.assertIsNone(rows[1]["E"])
        self.assertEqual(rows[0]["similarity_reference"], "native_cot")
        self.assertEqual(rows[1]["length_status"], "same_basis")
        self.assertEqual(rows[1]["similarity_100"], 30)
        self.assertTrue(all(not a["errors"] for a in audits))

    def test_http_cli_replay_failure_and_reuse(self):
        calls = []
        replies, case = self.replies, self.case
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                packet = json.loads(body["messages"][1]["content"])
                role = body["model"]
                calls.append((role, packet, self.path, self.headers.get("Authorization")))
                if role == "similarity":
                    role = "semantic_XY" if packet["X"] == case["candidates"][0]["cot"] else "semantic_YX"
                value = {"choices":[{"finish_reason":"stop","message":{"content":json.dumps(replies[role])}}]}
                data = json.dumps(value).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        server = ThreadingHTTPServer(("localhost", 0), Handler)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        address = urlunsplit(("http", f"{server.server_address[0]}:{server.server_port}", "/v1", "", ""))
        config = {"models":{r:{"id":r, "base_url":address} for r in ROLES},
                  "tokenizer":str(EXAMPLES / "demo-tokenizer.json"), "decision_mode":"fine",
                  "max_tokens":1024, "timeout_seconds":3, "validation_retries":0}
        save(self.root / "config.local.json", config)
        args = ["--config",str(self.root / "config.local.json"),"--input",str(EXAMPLES / "observable.jsonl"),
                "--out",str(self.root / "run")]
        ephemeral = token_hex(12)
        with patch.dict("os.environ", {"TW_API_KEY": ephemeral}):
            self.assertEqual(main(["run", *args]), 0)
            self.assertEqual(len(calls), 6)
            self.assertTrue(all(c[2:] == ("/v1/chat/completions", "Bearer " + ephemeral) for c in calls))
            self.assertNotIn("candidates", calls[0][1])
            self.assertNotIn("candidate", calls[0][1])
            self.assertEqual(calls[1][1], calls[2][1])
            self.assertNotIn("judge_a", json.dumps(calls[3][1]))
            self.assertEqual(main(["replay", *args]), 0)
            self.assertEqual(main(["run", *args]), 0)
            self.assertEqual(len(calls), 6)
            args[-1] = str(self.root / "reuse")
            replies["adjudicator"]["F2"]["ruling"] = None
            self.assertEqual(main(["run", *args, "--rubrics", str(self.root / "run" / "rubrics.json")]), 2)
            self.assertEqual(len(calls), 11)
            row, = read(self.root / "reuse" / "scores.json")
            self.assertIsNone(row["quality_100"])
            self.assertEqual(row["similarity_100"], 78)
            self.assertEqual(row["length_ratio_pct"], 55)
            self.assertEqual(row["quality_status"], "unresolved")
        for path in (self.root / "run").rglob("*.json"):
            self.assertNotIn(ephemeral, path.read_text(encoding="utf-8"))
            self.assertNotIn(address, path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
