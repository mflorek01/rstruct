# Bounded AI attempt: the Erdos-Straus conjecture

The problem asks whether every integer `n >= 2` admits positive integers
`x, y, z` with `4/n = 1/x + 1/y + 1/z`. Repeated denominators are allowed in
this formulation. The run used two algebraic approaches and no exhaustive
computation. It did not solve the conjecture.

First, if `m` divides `n` and `(x,y,z)` solves the equation for `m`, scaling all
three denominators by `n/m` solves it for `n`. It therefore suffices to consider
prime denominators. Several elementary identities cover broad congruence
classes: even `n`; `n = 2 mod 3`; `n = 3 mod 4`; and `n = 13 mod 24`. Combining
these identities leaves only primes `p = 1 mod 24`.

The second approach fixes `x > n/4`, writes `A=4x-n` and `M=n^2 x^2`, and
rearranges the remaining two-unit-fraction equation into
`(Ay-nx)(Az-nx)=M`. Thus a factor pair `d, M/d` gives positive integral `y,z`
when both factors are congruent to `-nx mod A`; specifically
`y=(d+nx)/A`, `z=(M/d+nx)/A`.

For `n=13`, choosing `x=4` gives `A=3`, `M=2704`, and the factor pair `8,338`.
This yields `(x,y,z)=(4,20,130)`. The apparent generalization does not cover the
remaining class: if `n=1 mod 24`, then `x=(n+3)/4` is odd and the successful
choice `d=2x` cannot divide the odd number `n^2 x^2`. This blocks only that
specific divisor family; it does not disprove other factorization strategies.

Next work should seek a different parametric divisor family for subclasses of
primes `1 mod 24`, study how the certificate congruences interact with factors
of `x` and `4x-p`, and formalize the reductions and certificate in Lean. Exact
finite arithmetic checks can test examples but do not prove the universal
claims. No claim of literature novelty is made.

Sources retained by the run include Elsholtz and Tao's 2011 paper
<https://arxiv.org/abs/1107.1010> and the status page
<https://www.erdosproblems.com/242>. External computational claims were not
reproduced in this prototype.
