import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rstruct.store import Store


class DemoTests(unittest.TestCase):
    def _ingest_demo(self, store: Store) -> None:
        bundle = json.loads((ROOT / "historical" / "erdos-straus-demo" / "erdos_straus.rstruct.json").read_text(encoding="utf-8"))
        for group in ("nodes", "relations", "attestations"):
            for item in bundle[group]:
                store.append(item, actor="demo-loader")

    def test_demo_context_is_budgeted_explained_and_evidenced(self):
        with tempfile.TemporaryDirectory() as temp:
            with Store(Path(temp) / "demo.db") as store:
                self._ingest_demo(store)
                result = store.resolve_context({
                    "question": "Which prior factorization attempt is blocked for primes 1 modulo 24?",
                    "objective": "avoid repeating a failed route",
                    "budget": 8,
                })
                self.assertLessEqual(len(result["objects"]), 8)
                self.assertTrue(result["selection_reasons"])
                self.assertTrue(any(item.get("kind") == "attempt" for item in result["objects"]))
                self.assertTrue(any(item.get("kind") == "challenge" for item in result["objects"]))
                self.assertIn("typed one-hop", result["method"])

    def test_root_release_is_portable_and_carries_attestations(self):
        with tempfile.TemporaryDirectory() as temp:
            with Store(Path(temp) / "demo.db") as store:
                self._ingest_demo(store)
                context = store.context("rstruct:question:erdos-straus", 8)
                includes = [item.get("version_id", item.get("id")) for item in context["objects"]]
                includes.extend(item["id"] for item in context["relations"])
                release = store.create_release("erdos-straus-demo-v0.1", includes, actor="demo-loader")
                bundle = store.release_bundle(release["release_id"])
                self.assertEqual(bundle["release"]["release_id"], release["release_id"])
                self.assertEqual(len(bundle["nodes"]), len(release["nodes"]))
                self.assertEqual(len(bundle["relations"]), len(release["relations"]))
                self.assertTrue(bundle["attestations"])
                self.assertTrue(all(bundle[group] for group in ("nodes", "relations", "attestations")))

                imported_path = Path(temp) / "imported.db"
                with Store(imported_path) as imported:
                    for group in ("nodes", "relations", "attestations"):
                        for item in bundle[group]:
                            imported.append(item, actor="round-trip")
                    imported.append(bundle["release"], actor="round-trip")
                    round_trip = imported.release_bundle(release["release_id"])
                    self.assertEqual(bundle, round_trip)


if __name__ == "__main__":
    unittest.main()
