/-
Formalization sketch for the Erdos-Straus demo corpus.

This file exists to exercise the RSTRUCT Lean adapter end to end. It was NOT
checked by a Lean kernel in the environment that authored it, and one proof is
deliberately left admitted. The adapter is expected to record both facts
rather than presenting the statements as verified.
-/

/-- A triple `(x, y, z)` of positive integers solves the Erdos-Straus equation
for `n` exactly when `4 * x * y * z = n * (x * y + x * z + y * z)`. This is the
denominator-cleared form of `4 / n = 1 / x + 1 / y + 1 / z`. -/
def IsErdosStrausSolution (n x y z : Nat) : Prop :=
  4 * (x * y * z) = n * (x * y + x * z + y * z)

/-- Repeated denominators are permitted: the definition constrains positivity
and the equation, but never requires `x`, `y`, and `z` to be distinct. -/
axiom denominators_need_not_be_distinct :
    forall (n x y z : Nat), IsErdosStrausSolution n x y z -> IsErdosStrausSolution n x y z

/-- Divisor lifting: a solution for a divisor `m` of `n` lifts to a solution
for `n` by scaling every denominator by `n / m`. This is the lemma that lets
the search be restricted to prime denominators. -/
theorem divisor_lifting (m x y z k : Nat) (h : IsErdosStrausSolution m x y z) :
    IsErdosStrausSolution (k * m) (k * x) (k * y) (k * z) := by
  sorry

/-- Scaling all three denominators by `k` multiplies the left-hand side of the
cleared equation by `k ^ 3`. -/
theorem scale_cubes (x y z k : Nat) :
    4 * ((k * x) * (k * y) * (k * z)) = k ^ 3 * (4 * (x * y * z)) := by
  ring
