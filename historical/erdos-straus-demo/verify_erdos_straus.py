"""Exact, finite checks for the RSTRUCT Erdos-Straus demo.

This script deliberately emits evidence with a bounded scope. It does not claim
to prove a universal identity or resolve the conjecture.
"""

from __future__ import annotations

import json
from fractions import Fraction


def check() -> dict[str, object]:
    checked = 0

    for m in range(1, 101):
        n = 2 * m
        assert Fraction(4, n) == Fraction(1, m) + Fraction(1, m + 1) + Fraction(1, m * (m + 1))
        checked += 1

    for k in range(0, 101):
        n = 3 * k + 2
        assert Fraction(4, n) == Fraction(1, k + 1) + Fraction(1, n) + Fraction(1, n * (k + 1))
        checked += 1

    for k in range(0, 101):
        n = 4 * k + 3
        length = n * (k + 1)
        assert Fraction(4, n) == Fraction(1, k + 1) + Fraction(1, length + 1) + Fraction(1, length * (length + 1))
        checked += 1

    for t in range(0, 101):
        n = 24 * t + 13
        x = (n + 3) // 4
        y = x * (n + 2) // 3
        z = n * x * (n + 2) // 6
        assert Fraction(4, n) == Fraction(1, x) + Fraction(1, y) + Fraction(1, z)
        checked += 1

    n, x, divisor = 13, 4, 8
    a = 4 * x - n
    product = n * n * x * x
    assert product % divisor == 0
    quotient = product // divisor
    assert divisor % a == (-n * x) % a
    assert quotient % a == (-n * x) % a
    y = (divisor + n * x) // a
    z = (quotient + n * x) // a
    assert (x, y, z) == (4, 20, 130)
    assert Fraction(4, n) == Fraction(1, x) + Fraction(1, y) + Fraction(1, z)

    return {
        "object": "attestation_result",
        "kind": "deterministic_computation",
        "verdict": "passes",
        "checks": checked + 1,
        "test_surface": "m=1..100, k=0..100, t=0..100, and n=13 factorization certificate",
        "limitation": "Finite exact checks are evidence, not a universal proof.",
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, sort_keys=True))
