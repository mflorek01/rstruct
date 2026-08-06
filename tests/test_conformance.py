"""Drift guard: the published JSON Schemas, the runtime validator, and the
profile module must describe the same protocol.

The reference implementation is stdlib-only, so this does not run a full JSON
Schema engine. It checks the parts that have actually drifted in practice:
allowed property sets, required sets, enums, identifier patterns, and that
every object the runtime emits stays inside its published schema envelope.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rstruct import canonical, models, profiles
from rstruct.store import Store

SCHEMAS = {name: json.loads((ROOT / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8"))
           for name in ("node", "relation", "attestation", "event", "release")}

ENUMS = {
    ("node", "kind"): models.NODE_KINDS,
    ("relation", "predicate"): models.PREDICATES,
    ("attestation", "kind"): models.ATTESTATION_KINDS,
    ("attestation", "verdict"): models.VERDICTS,
    ("event", "event_type"): models.EVENT_TYPES,
}


class SchemaConformanceTests(unittest.TestCase):
    def test_schema_properties_match_runtime_allowed_fields(self):
        for name, schema in SCHEMAS.items():
            with self.subTest(object=name):
                self.assertEqual(set(schema["properties"]), models.ALLOWED_FIELDS[name])
                self.assertFalse(schema.get("additionalProperties", True))

    def test_schema_required_match_runtime_required_fields(self):
        for name, schema in SCHEMAS.items():
            with self.subTest(object=name):
                self.assertEqual(set(schema["required"]), models.REQUIRED_FIELDS[name])

    def test_schema_enums_match_runtime_vocabularies(self):
        for (name, field), expected in ENUMS.items():
            with self.subTest(object=name, field=field):
                self.assertEqual(set(SCHEMAS[name]["properties"][field]["enum"]), expected)

    def test_identifier_patterns_match_runtime_regexes(self):
        logical = canonical.LOGICAL_RE.pattern
        exact = canonical.HASH_RE.pattern
        self.assertEqual(SCHEMAS["node"]["properties"]["logical_id"]["pattern"], logical)
        self.assertEqual(SCHEMAS["node"]["properties"]["version_id"]["pattern"], exact)
        self.assertEqual(SCHEMAS["relation"]["properties"]["source_logical"]["pattern"], logical)
        self.assertEqual(SCHEMAS["attestation"]["properties"]["id"]["pattern"], exact)
        self.assertEqual(SCHEMAS["release"]["properties"]["release_id"]["pattern"], exact)

    def test_attestation_is_not_a_node_kind(self):
        # Attestations are a separate object class, not nodes: the spec, the
        # validator, and the schemas must agree.
        self.assertNotIn("attestation", models.NODE_KINDS)
        self.assertNotIn("attestation", SCHEMAS["node"]["properties"]["kind"]["enum"])

    def test_runtime_output_stays_inside_the_published_envelopes(self):
        with tempfile.TemporaryDirectory() as temp:
            with Store(Path(temp) / "conformance.db") as store:
                node = store.append({
                    "logical_id": "rstruct:claim:conforms", "kind": "claim", "title": "Conforming claim",
                    "content": {"statement": "canonical output matches published schemas"},
                })["payload"]
                relation = store.append({"object": "relation", "source": "rstruct:claim:conforms", "predicate": "supports", "target": "rstruct:claim:conforms"})["payload"]
                attestation = store.append({"object": "attestation", "subject": "rstruct:claim:conforms", "kind": "schema_validation", "verdict": "passes", "actor": "conformance"})["payload"]
                release = store.create_release("conformance", [node["version_id"]])
                event = store.list("events")[0]
        for name, produced in (("node", node), ("relation", relation), ("attestation", attestation), ("release", release), ("event", event)):
            schema = SCHEMAS[name]
            with self.subTest(object=name):
                self.assertLessEqual(set(produced), set(schema["properties"]), f"{name} emits fields outside its schema")
                self.assertLessEqual(set(schema["required"]), set(produced), f"{name} output misses required fields")

    def test_profile_reference_pattern_matches_core(self):
        self.assertTrue(profiles._is_ref("rstruct:claim:x"))
        self.assertTrue(profiles._is_ref("rstruct:sha256:" + "0" * 64))
        self.assertFalse(profiles._is_ref("not-an-id"))


if __name__ == "__main__":
    unittest.main()
