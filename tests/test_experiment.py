"""Invariants for the reconstructed A/B/C experiment."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rstruct.experiment.benchmarking import verify_frozen
from rstruct.experiment.maxcut import FAMILIES, SPLIT_COUNTS, STRATEGIES, generate_suite, solve
from rstruct.experiment.representations import Retriever, audit_equivalence, load_jsonl


class MaxCutResearchTests(unittest.TestCase):
    def test_graph_suite_has_fixed_held_out_splits(self):
        graphs = generate_suite()
        self.assertEqual(len(graphs), len(FAMILIES) * sum(SPLIT_COUNTS.values()))
        self.assertEqual({graph.family for graph in graphs}, set(FAMILIES))
        for family in FAMILIES:
            for split, count in SPLIT_COUNTS.items():
                self.assertEqual(sum(graph.family == family and graph.split == split for graph in graphs), count)
        self.assertEqual([(g.graph_id, g.edges) for g in graphs], [(g.graph_id, g.edges) for g in generate_suite()])

    def test_solver_is_seed_reproducible_and_respects_budget(self):
        graph = generate_suite()[0]
        for strategy in STRATEGIES:
            first = solve(graph, strategy, 12345, budget=240)
            second = solve(graph, strategy, 12345, budget=240)
            for field in ("cut", "assignment_sha256", "candidate_evaluations", "moves", "restarts", "kicks"):
                self.assertEqual(first[field], second[field])
            self.assertLessEqual(first["candidate_evaluations"], 240)
            self.assertLessEqual(first["cut"], first["edge_count"])

    def test_generated_research_is_substantial_and_raw(self):
        notes = list((ROOT / "research" / "maxcut" / "notes").glob("*.md"))
        raw = (ROOT / "research" / "maxcut" / "raw" / "runs.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertGreaterEqual(len(notes), 160)
        self.assertGreaterEqual(len(raw), 4000)
        self.assertNotIn("elapsed_ns", json.loads(raw[0]), "machine timing must not contaminate canonical scientific rows")
        analysis = json.loads((ROOT / "research" / "maxcut" / "analysis" / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(analysis["adaptive"]["paired_mean_cut_difference"], "0.000000")


class RepresentationTests(unittest.TestCase):
    def test_all_conditions_have_byte_equivalent_canonical_corpora(self):
        result = audit_equivalence(ROOT)
        self.assertTrue(result["passed"], result)

    def test_atomic_values_are_grounded_in_exact_sources(self):
        documents = {item["document_id"]: item for item in load_jsonl(ROOT / "conditions" / "C" / "registry.jsonl")}
        nodes = [item for item in load_jsonl(ROOT / "conditions" / "C" / "atomic.jsonl") if item["object"] == "node"]
        self.assertGreaterEqual(len(nodes), 160)
        for node in nodes:
            source = documents[node["source_document"]]
            self.assertEqual(node["source_sha256"], source["sha256"])
            for anchor in node["source_anchors"]:
                self.assertIn(anchor, source["anchors"])
            for value in node["content"].values():
                self.assertIn(value, source["full_text"])

    def test_gold_uses_common_source_anchor_vocabulary(self):
        tasks = json.loads((ROOT / "benchmark" / "tasks.json").read_text(encoding="utf-8"))["tasks"]
        gold = json.loads((ROOT / "benchmark" / "gold.json").read_text(encoding="utf-8"))["gold"]
        self.assertEqual({task["id"] for task in tasks}, set(gold))
        for answer in gold.values():
            self.assertTrue(answer["source_anchors"])
            self.assertFalse(any(anchor.startswith("rstruct:sha256:") for anchor in answer["source_anchors"]))

    def test_condition_manifests_expose_no_gold_or_other_condition(self):
        for condition in ("A", "B", "C"):
            manifest = json.loads((ROOT / "conditions" / condition / "manifest.json").read_text(encoding="utf-8"))
            serialized = json.dumps(manifest).lower()
            self.assertNotIn("gold.json", serialized)
            self.assertEqual(manifest["condition"], condition)
            self.assertEqual(manifest["allowed_root"], "corpus")

    def test_retrievers_share_one_result_shape(self):
        for condition in ("A", "B", "C"):
            result = Retriever(ROOT, condition).search("held-out hybrid noisy bipartite", 3)
            self.assertEqual(result["condition"], condition)
            self.assertLessEqual(len(result["hits"]), 3)
            self.assertIn("retrieved_bytes", result)
            for hit in result["hits"]:
                self.assertIn("primary_anchor", hit)

    def test_frozen_hashes_verify(self):
        frozen = ROOT / "benchmark" / "frozen-manifest.json"
        if frozen.exists():
            self.assertTrue(verify_frozen(ROOT)["passed"], verify_frozen(ROOT))


if __name__ == "__main__":
    unittest.main()

