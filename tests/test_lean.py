"""Tests for the Lean 4 adapter.

The kernel is not assumed to be installed: the no-toolchain path is tested
directly, and kernel outcomes are simulated by substituting check_file, so the
epistemic rules (never record sorry as verified) are covered either way.
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from rstruct import lean
from rstruct.store import Store

SOURCE = """import Mathlib.Tactic

/-- The successor of a natural number is positive. -/
theorem succ_pos (n : Nat) : 0 < n + 1 := by
  simp

/-- Twice a natural number. -/
def double (n : Nat) : Nat := 2 * n

/-- Doubling preserves positivity. -/
theorem double_pos (n : Nat) (h : 0 < n) : 0 < double n := by
  unfold double
  omega

/-- Doubling is repeated addition. This proof is not finished. -/
theorem double_eq_add (n : Nat) : double n = n + n := by
  sorry

axiom excluded_middle : forall (P : Prop), P or not P
"""


def write_source(root: Path) -> Path:
    path = root / "Demo.lean"
    path.write_text(SOURCE, encoding="utf-8")
    return path


class ParsingTests(unittest.TestCase):
    def test_declarations_are_extracted_with_kinds_and_docs(self) -> None:
        declarations = {d.name: d for d in lean.parse_source(SOURCE)}
        self.assertEqual(set(declarations), {"succ_pos", "double", "double_pos", "double_eq_add", "excluded_middle"})
        self.assertEqual(declarations["succ_pos"].node_kind, "claim")
        self.assertEqual(declarations["double"].node_kind, "definition")
        self.assertEqual(declarations["excluded_middle"].node_kind, "assumption")
        self.assertEqual(declarations["succ_pos"].doc, "The successor of a natural number is positive.")
        self.assertIn("0 < n + 1", declarations["succ_pos"].signature)
        self.assertIn("simp", declarations["succ_pos"].body)

    def test_sorry_is_detected_and_not_confused_with_similar_names(self) -> None:
        declarations = {d.name: d for d in lean.parse_source(SOURCE)}
        self.assertTrue(declarations["double_eq_add"].uses_sorry)
        self.assertFalse(declarations["succ_pos"].uses_sorry)
        self.assertFalse(lean.parse_source("theorem t : P := by sorryish_tactic\n")[0].uses_sorry)

    def test_anonymous_declarations_are_skipped(self) -> None:
        names = [d.name for d in lean.parse_source("example : True := trivial\ntheorem named : True := trivial\n")]
        self.assertEqual(names, ["named"])

    def test_module_name_follows_the_directory_layout(self) -> None:
        self.assertEqual(lean.module_name(Path("/p/Foo/Bar.lean"), Path("/p")), "Foo.Bar")


class ImportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = write_source(self.root)
        self.store = Store(self.root / "lean.db")

    def tearDown(self) -> None:
        self.store.close()
        self.temp.cleanup()

    def test_import_without_a_kernel_marks_everything_inconclusive(self) -> None:
        result = lean.import_file(self.store, self.path, check=False)
        self.assertEqual(result["declarations"], 5)
        self.assertEqual(len(result["created"]["claims"]), 3)
        self.assertEqual(len(result["created"]["definitions"]), 1)
        self.assertEqual(len(result["created"]["assumptions"]), 1)
        self.assertEqual(result["verdicts"]["passes"], 0, "nothing may be recorded as verified without a kernel run")
        self.assertEqual(result["verdicts"]["inconclusive"], 5)
        claim = self.store.get(result["created"]["claims"][0])
        self.assertEqual(claim["content"]["status"], "conjectured")
        self.assertEqual(claim["content"]["statement"]["formal"]["language"], "lean4")

    def test_kernel_success_produces_pinned_passing_attestations(self) -> None:
        original = lean.check_file
        lean.check_file = lambda *a, **k: {"available": True, "ok": True, "command": "lake env lean Demo.lean", "tool_version": "Lean 4.9.0", "errors": [], "sorry_lines": {17}, "output": ""}
        try:
            result = lean.import_file(self.store, self.path)
        finally:
            lean.check_file = original
        by_subject = {a["subject_logical"]: a for a in result["attestations"]}
        verified = by_subject["rstruct:claim:lean-demo-succ_pos"]
        self.assertEqual(verified["verdict"], "passes")
        self.assertEqual(verified["kind"], "formal_kernel")
        claim = self.store.get("rstruct:claim:lean-demo-succ_pos")
        self.assertEqual(verified["subject"], claim["version_id"], "attestation must pin the exact claim version")
        self.assertEqual(claim["content"]["status"], "derived")

    def test_sorry_is_never_recorded_as_verified(self) -> None:
        original = lean.check_file
        lean.check_file = lambda *a, **k: {"available": True, "ok": True, "command": "lake env lean Demo.lean", "tool_version": "Lean 4.9.0", "errors": [], "sorry_lines": set(), "output": ""}
        try:
            result = lean.import_file(self.store, self.path)
        finally:
            lean.check_file = original
        admitted = {a["subject_logical"]: a for a in result["attestations"]}["rstruct:claim:lean-demo-double_eq_add"]
        self.assertEqual(admitted["verdict"], "inconclusive")
        self.assertIn("sorry", admitted["rationale"])
        self.assertTrue(admitted["metadata"]["uses_sorry"])
        self.assertEqual(self.store.get("rstruct:claim:lean-demo-double_eq_add")["content"]["status"], "conjectured")

    def test_kernel_errors_produce_failing_attestations(self) -> None:
        original = lean.check_file
        lean.check_file = lambda *a, **k: {"available": True, "ok": False, "command": "lean Demo.lean", "tool_version": "Lean 4.9.0", "errors": ["line 4: unknown tactic"], "sorry_lines": set(), "output": ""}
        try:
            result = lean.import_file(self.store, self.path)
        finally:
            lean.check_file = original
        self.assertEqual(result["verdicts"]["fails"], 4)
        self.assertEqual(result["verdicts"]["inconclusive"], 1, "the sorry declaration stays inconclusive, not failed")

    def test_proof_becomes_a_formal_derivation_linked_to_its_claim(self) -> None:
        lean.import_file(self.store, self.path, check=False)
        derivation = self.store.get("rstruct:derivation:lean-demo-succ_pos")
        self.assertEqual(derivation["content"]["level"], "formal")
        self.assertEqual(derivation["content"]["kernel"], "lean4")
        predicates = {(r["predicate"], r["target_logical"]) for r in self.store.list("relation") if r.get("source_logical") == "rstruct:derivation:lean-demo-succ_pos"}
        self.assertIn(("derives", "rstruct:claim:lean-demo-succ_pos"), predicates)

    def test_in_file_dependencies_become_typed_relations(self) -> None:
        lean.import_file(self.store, self.path, check=False)
        edges = {(r.get("source_logical"), r["predicate"], r.get("target_logical")) for r in self.store.list("relation")}
        self.assertIn(("rstruct:claim:lean-demo-double_pos", "uses_definition", "rstruct:definition:lean-demo-double"), edges)
        self.assertIn(("rstruct:claim:lean-demo-double_eq_add", "uses_definition", "rstruct:definition:lean-demo-double"), edges)

    def test_question_link_is_optional_and_pinned(self) -> None:
        question = self.store.append({"object": "node", "logical_id": "rstruct:question:doubling", "kind": "question", "title": "Doubling", "content": {"statement": "What holds of doubling?"}})["payload"]
        lean.import_file(self.store, self.path, question="rstruct:question:doubling", check=False)
        supports = [r for r in self.store.list("relation") if r["predicate"] == "supports"]
        self.assertTrue(supports)
        self.assertTrue(all(r["target"] == question["version_id"] for r in supports))

    def test_evidence_floor_excludes_unverified_lean_claims(self) -> None:
        lean.import_file(self.store, self.path, check=False)
        context = self.store.resolve_context({"question": "doubling positivity", "verification_floor": "formal_kernel", "budget": 10})
        self.assertTrue(context["evidence"])
        self.assertFalse(any(row["meets_floor"] for row in context["evidence"]), "inconclusive kernel results must not satisfy a formal_kernel floor")


class GitSourceTests(unittest.TestCase):
    def test_committed_source_is_frozen_through_the_git_connector(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "proofs"
            root.mkdir()
            run = lambda *args: subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            run("init", "--quiet")
            run("config", "user.email", "test@example.org")
            run("config", "user.name", "Test")
            run("config", "core.autocrlf", "false")
            write_source(root)
            run("add", "Demo.lean")
            run("commit", "--quiet", "-m", "add proofs")
            with Store(Path(temp) / "lean.db") as store:
                result = lean.import_file(store, root / "Demo.lean", check=False)
                artifact = result["artifact"]
                self.assertEqual(artifact["metadata"]["profile"], "rstruct-external-ref/v0.1")
                self.assertEqual(artifact["content"]["revision"]["kind"], "git_commit")
                self.assertIsNotNone(result["fetch_attestation"])

    def test_uncommitted_source_falls_back_to_a_plain_digest_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = write_source(root)
            with Store(root / "lean.db") as store:
                artifact = lean.import_file(store, path, check=False)["artifact"]
                self.assertTrue(artifact["content"]["uncommitted"])
                self.assertEqual(len(artifact["content"]["digest"]["value"]), 64)


class ToolchainTests(unittest.TestCase):
    def test_toolchain_and_dependency_revisions_are_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "lean-toolchain").write_text("leanprover/lean4:v4.9.0\n", encoding="utf-8")
            (root / "lake-manifest.json").write_text('{"packages": [{"name": "mathlib", "rev": "abc123"}]}', encoding="utf-8")
            facts = lean.toolchain(root)
            self.assertEqual(facts["lean_toolchain"], "leanprover/lean4:v4.9.0")
            self.assertEqual(facts["dependencies"], {"mathlib": "abc123"})

    def test_check_file_reports_unavailability_instead_of_guessing(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = write_source(Path(temp))
            result = lean.check_file(path)
            if not result["available"]:
                self.assertIn("reason", result)
            else:  # a real toolchain is installed on this machine
                self.assertIn("ok", result)


if __name__ == "__main__":
    unittest.main()
