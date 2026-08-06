"""Tests for exact-version pinning, lifecycle semantics, and atomic ingestion."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from rstruct.models import ValidationError, validate
from rstruct.store import Store


def claim(slug: str, statement: str) -> dict:
    return {"object": "node", "logical_id": f"rstruct:claim:{slug}", "kind": "claim", "title": slug, "content": {"statement": statement}}


class PinningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "pin.db")

    def tearDown(self) -> None:
        self.store.close()
        self.temp.cleanup()

    def test_logical_references_are_pinned_to_exact_versions(self) -> None:
        v1 = self.store.append(claim("pinned", "first form"))["payload"]
        attestation = self.store.append({
            "object": "attestation", "subject": "rstruct:claim:pinned",
            "kind": "schema_validation", "verdict": "passes", "actor": "checker",
        })["payload"]
        self.assertEqual(attestation["subject"], v1["version_id"])
        self.assertEqual(attestation["subject_logical"], "rstruct:claim:pinned")

    def test_attestations_do_not_drift_onto_revisions(self) -> None:
        v1 = self.store.append(claim("drift", "version one"))["payload"]
        self.store.append({"object": "attestation", "subject": "rstruct:claim:drift", "kind": "schema_validation", "verdict": "passes", "actor": "checker"})
        v2 = self.store.append(claim("drift", "version two"))["payload"]
        self.assertNotEqual(v1["version_id"], v2["version_id"])
        result = self.store.resolve_context({"question": "drift version", "verification_floor": "schema_validation", "budget": 6})
        by_object = {row["object"]: row for row in result["evidence"]}
        self.assertTrue(by_object[v1["version_id"]]["meets_floor"] is True or by_object[v1["version_id"]]["lifecycle"] == "revised")
        self.assertFalse(by_object[v2["version_id"]]["meets_floor"], "an attestation of v1 must not verify v2")

    def test_unresolvable_reference_is_rejected_unless_marked_external(self) -> None:
        with self.assertRaisesRegex(ValidationError, "no ingested version"):
            self.store.append({"object": "relation", "source": "rstruct:claim:ghost", "predicate": "supports", "target": "rstruct:claim:ghost2"})
        event = self.store.append({
            "object": "relation", "source": "rstruct:claim:ghost", "predicate": "cites",
            "target": "rstruct:claim:ghost2", "metadata": {"unresolved_external": True},
        })
        self.assertEqual(event["payload"]["source"], "rstruct:claim:ghost")

    def test_supplied_id_conflicts_with_pinning(self) -> None:
        self.store.append(claim("prepinned", "text"))
        unpinned = validate({"object": "relation", "source": "rstruct:claim:prepinned", "predicate": "supports", "target": "rstruct:claim:prepinned"})
        with self.assertRaisesRegex(ValidationError, "omit the derived ID"):
            self.store.append(unpinned)


class LifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "life.db")

    def tearDown(self) -> None:
        self.store.close()
        self.temp.cleanup()

    def test_revise_node_links_versions_and_updates_current(self) -> None:
        v1 = self.store.append(claim("revised", "first"))["payload"]
        v2_event = self.store.ingest_bundle([{
            "object": "event", "event_type": "revise_node", "actor": "author",
            "payload": claim("revised", "second"),
        }])[0]
        v2 = v2_event["payload"]
        self.assertEqual(self.store.get("rstruct:claim:revised")["version_id"], v2["version_id"])
        self.assertEqual(self.store.lifecycle(v1["version_id"])["status"], "revised")
        self.assertEqual(self.store.lifecycle(v2["version_id"])["status"], "active")
        links = [r for r in self.store.list("relation") if r["predicate"] == "is_revision_of"]
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["source"], v2["version_id"])
        self.assertEqual(links[0]["target"], v1["version_id"])

    def test_retract_node_marks_every_version_and_leaves_frontier(self) -> None:
        self.store.append({"object": "node", "logical_id": "rstruct:task:doomed", "kind": "task", "title": "Doomed task", "content": "try it"})
        self.assertTrue(any(item["logical_id"] == "rstruct:task:doomed" for item in self.store.get_frontier()))
        self.store.ingest_bundle([{
            "object": "event", "event_type": "retract_node", "actor": "author",
            "payload": {"object": "node", "logical_id": "rstruct:task:doomed", "kind": "task", "title": "Retraction of doomed task", "content": "withdrawn: duplicate"},
        }])
        self.assertEqual(self.store.lifecycle("rstruct:task:doomed")["status"], "retracted")
        self.assertFalse(any(item["logical_id"] == "rstruct:task:doomed" for item in self.store.get_frontier()))

    def test_supersedes_relation_changes_epistemic_state(self) -> None:
        old = self.store.append(claim("old-bound", "weak bound"))["payload"]
        new = self.store.append(claim("new-bound", "strong bound"))["payload"]
        self.store.append({"object": "relation", "source": new["version_id"], "predicate": "supersedes", "target": old["version_id"]})
        self.assertEqual(self.store.lifecycle(old["version_id"])["status"], "superseded")
        result = self.store.resolve_context({"question": "bound", "budget": 6})
        by_object = {row["object"]: row for row in result["evidence"]}
        self.assertFalse(by_object[old["version_id"]]["meets_floor"])

    def test_respond_to_challenge_resolves_it(self) -> None:
        target = self.store.append(claim("challenged", "contested"))["payload"]
        challenge_event = self.store.ingest_bundle([{
            "object": "event", "event_type": "open_challenge", "actor": "critic",
            "payload": {"object": "node", "logical_id": "rstruct:challenge:gap", "kind": "challenge", "title": "Gap in step 2", "content": {"objection": "step 2 divides by zero", "target": target["version_id"]}},
        }])[0]
        challenge = challenge_event["payload"]
        self.assertEqual(self.store.lifecycle(challenge["version_id"])["challenge_state"], "open")
        result = self.store.resolve_context({"question": "challenged contested gap", "budget": 8})
        self.assertTrue(any(item["logical_id"] == "rstruct:challenge:gap" for item in result["unresolved_challenges"]))
        self.store.ingest_bundle([{
            "object": "event", "event_type": "respond_to_challenge", "actor": "author",
            "payload": {"object": "node", "logical_id": "rstruct:derivation:gap-fix", "kind": "derivation", "title": "Repaired step 2", "content": "step 2 restated without the division", "metadata": {"responds_to": "rstruct:challenge:gap"}},
        }])
        self.assertEqual(self.store.lifecycle(challenge["version_id"])["challenge_state"], "responded")
        result = self.store.resolve_context({"question": "challenged contested gap", "budget": 8})
        self.assertFalse(any(item.get("logical_id") == "rstruct:challenge:gap" for item in result["unresolved_challenges"]))

    def test_lifecycle_survives_rebuild(self) -> None:
        v1 = self.store.append(claim("stable", "one"))["payload"]
        self.store.append(claim("stable", "two"))
        before = self.store.lifecycle(v1["version_id"])
        self.store.rebuild()
        self.assertEqual(before, self.store.lifecycle(v1["version_id"]))


class AtomicIngestTests(unittest.TestCase):
    def test_failed_bundle_leaves_no_partial_state(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            with Store(Path(temp) / "atomic.db") as store:
                bundle = [
                    claim("good-one", "fine"),
                    claim("good-two", "fine"),
                    {"object": "relation", "source": "rstruct:claim:good-one", "predicate": "supports", "target": "rstruct:claim:missing-entirely"},
                ]
                with self.assertRaises(ValidationError):
                    store.ingest_bundle(bundle)
                self.assertEqual(store.list("node"), [])
                self.assertEqual(store.list("events"), [])

    def test_release_closure_is_verified(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            with Store(Path(temp) / "closure.db") as store:
                with self.assertRaisesRegex(ValidationError, "closure"):
                    store.append({"object": "release", "name": "broken", "nodes": ["rstruct:sha256:" + "a" * 64], "relations": [], "attestations": []})

    def test_release_identity_ignores_enumeration_order(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            with Store(Path(temp) / "release.db") as store:
                a = store.append(claim("release-a", "alpha"))["payload"]
                b = store.append(claim("release-b", "beta"))["payload"]
                forward = validate({"object": "release", "name": "same", "nodes": [a["version_id"], b["version_id"]], "relations": [], "attestations": []})
                backward = validate({"object": "release", "name": "same", "nodes": [b["version_id"], a["version_id"], a["version_id"]], "relations": [], "attestations": []})
                forward.pop("created_at"), backward.pop("created_at")
                self.assertEqual(forward["nodes"], backward["nodes"])


if __name__ == "__main__":
    unittest.main()
