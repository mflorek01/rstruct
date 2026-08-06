"""Tests for the rstruct-math/v0.1 domain profile."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from rstruct.models import ValidationError, validate


def math_node(kind: str, content) -> dict:
    return {
        "object": "node", "logical_id": f"rstruct:{kind}:profile-example", "kind": kind,
        "title": "Profile example", "content": content, "metadata": {"profile": "rstruct-math/v0.1"},
    }


class MathProfileTests(unittest.TestCase):
    def test_unprofiled_nodes_remain_valid(self):
        validate({"object": "node", "logical_id": "rstruct:claim:free", "kind": "claim", "title": "Free-form", "content": {"anything": "goes"}})

    def test_unknown_profile_is_rejected(self):
        with self.assertRaisesRegex(ValidationError, "metadata.profile"):
            validate({"object": "node", "logical_id": "rstruct:claim:x", "kind": "claim", "title": "x", "content": {}, "metadata": {"profile": "rstruct-chemistry/v9"}})

    def test_math_claim_requires_natural_statement(self):
        with self.assertRaisesRegex(ValidationError, "statement.natural"):
            validate(math_node("claim", {"statement": "flat string is not enough"}))
        checked = validate(math_node("claim", {
            "statement": {"natural": "For every prime p > 3, p^2 - 1 is divisible by 24."},
            "scope": {"assumptions": ["rstruct:assumption:integers"], "domain": "primes greater than 3", "quantifiers": ["forall p"]},
            "status": "derived",
        }))
        self.assertEqual(checked["metadata"]["profile"], "rstruct-math/v0.1")

    def test_math_claim_formal_statement_needs_language_and_body(self):
        with self.assertRaisesRegex(ValidationError, "formal"):
            validate(math_node("claim", {"statement": {"natural": "ok", "formal": {"language": "lean4"}}}))
        validate(math_node("claim", {"statement": {"natural": "ok", "formal": {"language": "lean4", "code": "theorem t : True := trivial"}}}))

    def test_math_derivation_levels(self):
        with self.assertRaisesRegex(ValidationError, "level"):
            validate(math_node("derivation", {"argument": "unlabelled"}))
        validate(math_node("derivation", {"level": "narrative", "argument": "Combine the lemmas.", "premises": ["rstruct:claim:lemma-one"]}))
        with self.assertRaisesRegex(ValidationError, "steps"):
            validate(math_node("derivation", {"level": "structured", "steps": []}))
        validate(math_node("derivation", {"level": "structured", "steps": [{"statement": "p divides q", "from": ["rstruct:claim:lemma-one"], "rule": "definition"}]}))
        with self.assertRaisesRegex(ValidationError, "kernel"):
            validate(math_node("derivation", {"level": "formal", "artifact": "rstruct:artifact:proof"}))

    def test_math_attempt_requires_scoped_negative(self):
        with self.assertRaisesRegex(ValidationError, "negative_scope"):
            validate(math_node("attempt", {"approach": "direct factorization", "outcome": "failed"}))
        validate(math_node("attempt", {
            "approach": "direct factorization of 4xyz - n(xy+xz+yz)",
            "outcome": "failed",
            "negative_scope": "Fails only for primes congruent to 1 mod 24; establishes nothing about other classes.",
        }))


if __name__ == "__main__":
    unittest.main()
