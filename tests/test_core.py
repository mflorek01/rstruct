import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from rstruct.canonical import CanonicalizationError, canonical_bytes
from rstruct.models import ValidationError, validate
from rstruct.store import Store


NODE = {
    "logical_id": "rstruct:claim:demo-lemma",
    "kind": "claim",
    "title": "Demo lemma",
    "content": {"statement": "For all n, n = n."},
}


class CoreTests(unittest.TestCase):
    def test_canonical_json_is_order_independent_and_rejects_float(self):
        self.assertEqual(canonical_bytes({"b": 1, "a": [True]}), canonical_bytes({"a": [True], "b": 1}))
        with self.assertRaises(CanonicalizationError):
            canonical_bytes({"precision": 0.1})

    def test_node_gets_stable_logical_and_immutable_version_id(self):
        first = validate(NODE)
        second = validate(dict(NODE))
        self.assertEqual(first["version_id"], second["version_id"])
        changed = validate({**NODE, "content": "different"})
        self.assertEqual(first["logical_id"], changed["logical_id"])
        self.assertNotEqual(first["version_id"], changed["version_id"])
        with self.assertRaises(ValidationError):
            validate({**NODE, "version_id": "rstruct:sha256:" + "0" * 64})

    def test_actionable_validation_errors(self):
        with self.assertRaisesRegex(ValidationError, "node.kind"):
            validate({"logical_id": "rstruct:claim:test", "kind": "paper", "title": "x"})
        with self.assertRaisesRegex(ValidationError, "floating-point"):
            validate({**NODE, "metadata": {"score": 0.2}})

    def test_named_protocol_event_normalizes(self):
        node = validate(NODE)
        event = validate({"object": "event", "operation": "propose_node", "actor": "demo-agent", "payload": node})
        self.assertEqual(event["event_type"], "propose_node")

    def test_event_log_projection_context_release_and_rebuild(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rstruct.db"
            with Store(path) as store:
                source_event = store.append(NODE, actor="demo-agent")
                source = source_event["payload"]
                target = store.append({"logical_id": "rstruct:question:demo", "kind": "question", "title": "Does it hold?"})["payload"]
                relation = store.append({"object": "relation", "source": source["version_id"], "predicate": "attempts_to_resolve", "target": target["version_id"]})["payload"]
                attestation = store.append({"object": "attestation", "subject": source["version_id"], "kind": "schema_validation", "verdict": "passes", "actor": "validator"})["payload"]
                self.assertEqual(store.get(source["logical_id"])["version_id"], source["version_id"])
                self.assertEqual(len(store.context(source["version_id"], 1)["relations"]), 1)
                release = store.create_release("demo-v1", [source["version_id"], target["version_id"], relation["id"], attestation["id"]])
                self.assertTrue(release["release_id"].startswith("rstruct:sha256:"))
                before = store.list()
                store.rebuild()
                self.assertEqual(before, store.list())

    def test_cli_validate_ingest_and_export(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); source = root / "node.json"; db = root / "store.db"; exported = root / "events.json"
            source.write_text(json.dumps(NODE), encoding="utf-8")
            env = {**os.environ, "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
            run = lambda *arguments: subprocess.run([sys.executable, "-m", "rstruct.cli", *arguments], capture_output=True, text=True, env=env, check=True)
            self.assertIn('"ok":true', run("init", str(db)).stdout)
            self.assertIn('"objects"', run("validate", str(source)).stdout)
            self.assertIn('"events"', run("ingest", str(db), str(source)).stdout)
            run("export", str(db), "--output", str(exported))
            self.assertEqual(len(json.loads(exported.read_text())["events"]), 1)


if __name__ == "__main__":
    unittest.main()
