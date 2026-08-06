"""Tests for the git substrate connector and its profiles."""

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from rstruct import gitconn
from rstruct.models import ValidationError, validate
from rstruct.store import Store


def _run(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def make_repo(root: Path) -> Path:
    repo = root / "experiments"
    repo.mkdir()
    _run(repo, "init", "--quiet")
    _run(repo, "config", "user.email", "test@example.org")
    _run(repo, "config", "user.name", "Test")
    _run(repo, "config", "core.autocrlf", "false")
    # The connector hashes the committed blob, so the fixture writes exact bytes.
    (repo / "results.csv").write_bytes(b"n,solved\n5,1\n13,1\n")
    _run(repo, "add", "results.csv")
    _run(repo, "commit", "--quiet", "-m", "add results")
    return repo


class GitConnectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.repo = make_repo(Path(self.temp.name))
        self.store = Store(Path(self.temp.name) / "conn.db")

    def tearDown(self) -> None:
        self.store.close()
        self.temp.cleanup()

    def test_connect_creates_a_valid_source_descriptor(self) -> None:
        source = gitconn.connect(self.store, self.repo)
        self.assertEqual(source["metadata"]["profile"], "rstruct-source/v0.1")
        self.assertEqual(source["content"]["system"], "git")
        self.assertEqual(self.store.get(source["logical_id"])["version_id"], source["version_id"])

    def test_freeze_pins_revision_digest_and_attests(self) -> None:
        result = gitconn.freeze(self.store, self.repo, "results.csv")
        artifact, attestation = result["artifact"], result["attestation"]
        self.assertEqual(artifact["metadata"]["profile"], "rstruct-external-ref/v0.1")
        expected = hashlib.sha256((self.repo / "results.csv").read_bytes()).hexdigest()
        self.assertEqual(artifact["content"]["digest"]["value"], expected)
        self.assertEqual(len(artifact["content"]["revision"]["value"]), 40)
        self.assertEqual(attestation["subject"], artifact["version_id"], "fetch attestation must pin the exact artifact version")
        self.assertEqual(attestation["verdict"], "passes")

    def test_freeze_can_link_evidence(self) -> None:
        claim = self.store.append({"object": "node", "logical_id": "rstruct:claim:solved-cases", "kind": "claim", "title": "Cases solved", "content": {"statement": "n=5 and n=13 admit solutions."}})["payload"]
        result = gitconn.freeze(self.store, self.repo, "results.csv", evidence_for="rstruct:claim:solved-cases")
        self.assertEqual(result["relation"]["predicate"], "provides_evidence_for")
        self.assertEqual(result["relation"]["target"], claim["version_id"], "evidence relation must be pinned")

    def test_verify_passes_then_fails_on_divergence(self) -> None:
        result = gitconn.freeze(self.store, self.repo, "results.csv")
        good = gitconn.verify(self.store, result["artifact"]["version_id"], self.repo)
        self.assertEqual(good["verdict"], "passes")
        # Simulate a corrupted or wrongly-frozen reference: same revision, wrong digest.
        forged = dict(result["artifact"])
        forged.pop("version_id")
        forged["logical_id"] = "rstruct:artifact:forged-ref"
        forged["content"] = {**forged["content"], "digest": {"algorithm": "sha256", "value": "0" * 64}}
        forged_node = self.store.append(forged)["payload"]
        bad = gitconn.verify(self.store, forged_node["version_id"], self.repo)
        self.assertEqual(bad["verdict"], "fails")
        self.assertIn("does not match", bad["rationale"])

    def test_verify_rejects_non_external_artifacts(self) -> None:
        plain = self.store.append({"object": "node", "logical_id": "rstruct:artifact:plain", "kind": "artifact", "title": "Plain artifact", "content": "just text"})["payload"]
        with self.assertRaises(gitconn.ConnectorError):
            gitconn.verify(self.store, plain["version_id"], self.repo)


class ConnectorProfileTests(unittest.TestCase):
    def test_source_profile_requires_system_and_locator(self) -> None:
        with self.assertRaisesRegex(ValidationError, "locator"):
            validate({"object": "node", "logical_id": "rstruct:artifact:bad-source", "kind": "artifact", "title": "bad", "content": {"system": "git"}, "metadata": {"profile": "rstruct-source/v0.1"}})

    def test_external_ref_profile_rejects_branch_names_and_bad_digests(self) -> None:
        base = {"object": "node", "logical_id": "rstruct:artifact:bad-ref", "kind": "artifact", "title": "bad", "metadata": {"profile": "rstruct-external-ref/v0.1"}}
        with self.assertRaisesRegex(ValidationError, "revision"):
            validate({**base, "content": {"source": "rstruct:artifact:src", "revision": {"kind": "git_commit"}, "digest": {"algorithm": "sha256", "value": "a" * 64}}})
        with self.assertRaisesRegex(ValidationError, "digest"):
            validate({**base, "content": {"source": "rstruct:artifact:src", "revision": {"kind": "git_commit", "value": "abc123"}, "digest": {"algorithm": "sha256", "value": "not-hex"}}})

    def test_profiles_only_apply_to_artifacts(self) -> None:
        with self.assertRaisesRegex(ValidationError, "artifact nodes"):
            validate({"object": "node", "logical_id": "rstruct:claim:not-artifact", "kind": "claim", "title": "x", "content": {}, "metadata": {"profile": "rstruct-source/v0.1"}})


if __name__ == "__main__":
    unittest.main()
