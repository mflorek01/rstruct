"""Harness tests for the benchmark runner, using a synthetic mini-corpus."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from rstruct import bench

GRAPH = {
    "nodes": [
        {"object": "node", "logical_id": "rstruct:question:mini", "kind": "question", "title": "Mini question", "content": {"statement": "Does the widget bound hold?"}},
        {"object": "node", "logical_id": "rstruct:claim:widget-bound", "kind": "claim", "title": "Widget bound", "content": {"statement": "The widget bound holds for even n."}},
        {"object": "node", "logical_id": "rstruct:attempt:brute-force", "kind": "attempt", "title": "Brute force route", "content": {"approach": "brute force widget search", "outcome": "failed"}},
        {"object": "node", "logical_id": "rstruct:challenge:odd-gap", "kind": "challenge", "title": "Odd case gap", "content": {"objection": "The odd case is unhandled.", "status": "open"}},
    ],
    "relations": [
        {"object": "relation", "source": "rstruct:claim:widget-bound", "predicate": "attempts_to_resolve", "target": "rstruct:question:mini"},
        {"object": "relation", "source": "rstruct:challenge:odd-gap", "predicate": "challenges", "target": "rstruct:claim:widget-bound"},
        {"object": "relation", "source": "rstruct:attempt:brute-force", "predicate": "attempts_to_resolve", "target": "rstruct:question:mini"},
    ],
    "attestations": [
        {"object": "attestation", "subject": "rstruct:claim:widget-bound", "kind": "deterministic_computation", "verdict": "passes", "actor": "mini-checker"},
    ],
}

DOCUMENT = """# Mini research notes

The widget bound holds for even n, as verified computationally.

A brute force widget search was attempted and failed.

An objection remains: the odd case is unhandled.
"""

TASKS = {
    "benchmark": "mini", "corpus": "mini", "frozen": False,
    "conditions": ["document", "rstruct"],
    "tasks": [
        {"id": "T1", "kind": "strongest_claim", "max_items": 4},
        {"id": "T3", "kind": "unresolved_challenges", "max_items": 4},
    ],
    "thresholds": {},
}

GOLD = {
    "corpus": "mini",
    "id_map": {},
    "tasks": {
        "T1": {"kind": "strongest_claim", "question": "What is the strongest supported claim about the widget bound?",
               "answer_ids": ["rstruct:claim:widget-bound"], "answer_aliases": ["widget bound holds for even n"]},
        "T3": {"kind": "unresolved_challenges", "question": "What objections to the widget bound remain unresolved?",
               "answer_ids": ["rstruct:challenge:odd-gap", "rstruct:claim:widget-bound"], "answer_aliases": ["the odd case is unhandled"]},
    },
}


class BenchHarnessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.bench_dir = root / "benchmark"
        self.bench_dir.mkdir()
        self.graph = root / "graph.json"
        self.document = root / "document.md"
        self.graph.write_text(json.dumps(GRAPH), encoding="utf-8")
        self.document.write_text(DOCUMENT, encoding="utf-8")
        (self.bench_dir / "tasks.json").write_text(json.dumps(TASKS), encoding="utf-8")
        (self.bench_dir / "gold.json").write_text(json.dumps(GOLD), encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_mechanical_baselines_run_and_score_both_conditions(self) -> None:
        report = bench.run(self.bench_dir, self.graph, self.document)
        self.assertEqual(report["runner"], "mechanical-baseline")
        self.assertIsNotNone(report["caveat"])
        t1 = report["tasks"]["T1"]["conditions"]
        self.assertEqual(t1["rstruct"]["answers"], ["rstruct:claim:widget-bound"])
        self.assertEqual(t1["rstruct"]["recall"], 1.0)
        self.assertEqual(t1["document"]["recall"], 1.0, "document baseline should find the verbatim alias")
        t3 = report["tasks"]["T3"]["conditions"]
        self.assertIn("rstruct:challenge:odd-gap", t3["rstruct"]["answers"])
        for condition in ("document", "rstruct"):
            self.assertGreater(report["summary"][condition]["total_context_tokens"], 0)

    def test_freeze_records_digests_and_guards_scored_runs(self) -> None:
        config = bench.freeze(self.bench_dir, self.graph, self.document)
        self.assertTrue(config["frozen"])
        self.assertEqual(len(config["corpus_digests"]), 3)
        bench.run(self.bench_dir, self.graph, self.document)  # digests intact: runs
        self.document.write_text(DOCUMENT + "\nTampered.", encoding="utf-8")
        with self.assertRaisesRegex(bench.BenchmarkError, "digest changed"):
            bench.run(self.bench_dir, self.graph, self.document)

    def test_recorded_replies_are_scored_and_thresholds_evaluated(self) -> None:
        answers = Path(self.temp.name) / "answers"
        answers.mkdir()
        (answers / "T1.rstruct.json").write_text(json.dumps({"answers": ["rstruct:claim:widget-bound"], "context_tokens": 900}), encoding="utf-8")
        (answers / "T1.document.json").write_text(json.dumps({"answers": ["the widget bound holds for even n, as verified computationally"], "context_tokens": 300}), encoding="utf-8")
        (answers / "T3.rstruct.json").write_text(json.dumps({"answers": ["rstruct:challenge:odd-gap", "rstruct:claim:widget-bound"], "context_tokens": 900}), encoding="utf-8")
        (answers / "T3.document.json").write_text(json.dumps({"answers": ["an objection remains: the odd case is unhandled"], "context_tokens": 300}), encoding="utf-8")
        report = bench.run(self.bench_dir, self.graph, self.document, answers_dir=answers)
        self.assertEqual(report["runner"], "recorded-agent")
        self.assertEqual(report["tasks"]["T1"]["conditions"]["rstruct"]["recall"], 1.0)
        self.assertEqual(report["tasks"]["T3"]["conditions"]["rstruct"]["recall"], 1.0)
        self.assertIn("verdict", report)
        self.assertEqual(report["verdict"]["thresholds_total"], len(report["outcomes"]))

    def test_threshold_evaluation_reports_misses_honestly(self) -> None:
        summary = {"document": {"mean_f1": 0.8}, "rstruct": {"mean_f1": 0.82}}
        tasks = {
            "T7": {"status": "scored", "conditions": {"rstruct": {"recall": 0.5, "precision": 0.5, "context_tokens": 9000},
                                                      "document": {"recall": 1.0, "precision": 0.5, "context_tokens": 500}}},
        }
        outcomes = bench.evaluate(summary, tasks, {
            "relative_exact_retrieval_gain_percent": 30,
            "source_traceability_percent": 95,
            "median_input_token_reduction_percent": 20,
        })
        self.assertFalse(outcomes["relative_exact_retrieval_gain_percent"]["met"], "a 2.5% gain must not pass a 30% bar")
        self.assertFalse(outcomes["source_traceability_percent"]["met"])
        self.assertFalse(outcomes["median_input_token_reduction_percent"]["met"], "using more context must not pass a reduction target")
        for outcome in outcomes.values():
            self.assertTrue(outcome["measured"], "every outcome must say what was measured")

    def test_freeze_requires_gold_for_every_task(self) -> None:
        gold = dict(GOLD)
        gold["tasks"] = {"T1": GOLD["tasks"]["T1"]}
        (self.bench_dir / "gold.json").write_text(json.dumps(gold), encoding="utf-8")
        with self.assertRaisesRegex(bench.BenchmarkError, "lacks answers"):
            bench.freeze(self.bench_dir, self.graph, self.document)


if __name__ == "__main__":
    unittest.main()
