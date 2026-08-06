# Document-condition coverage check for gold.json

Question checked: for each task T1-T8, does `demo/document_condition.md` contain
the same facts as the graph corpus (`demo/erdos_straus.rstruct.json` +
`demo/erdos_straus.release.json`), so that the two benchmark conditions are fair?

Alias note: all `answer_aliases` in `benchmark/gold.json` were programmatically
verified to be exact literal substrings of `document_condition.md` (the file uses
LF line endings; two aliases span a line break).

## Per-task coverage

| Task | Fact parity in document? | Gaps / asymmetries |
|------|--------------------------|--------------------|
| T1 strongest_claim | Partial | The reduction to primes `p = 1 mod 24` is stated. But the document omits both attestations, so the *support strength* ordering (explicit families attested "passes"; certificate review "inconclusive") is invisible in the document condition. A document agent can name the right claim but cannot ground "strongest" in attestation evidence. |
| T2 dependency_chain | Partial | All chain members are present in substance except two: (1) the definition node's polynomial form `4xyz = n(xy+xz+yz)` never appears (only the unit-fraction form does); (2) the common-denominator verification method of `rstruct:derivation:explicit-residue-identities` is absent - the four identities are not even displayed, only their congruence classes are named. The divisor-lifting proof is paraphrased ("scaling all three denominators by `n/m`"). The mod-24 residue case analysis (5,11,17,23 are 2 mod 3; 7,19,23 are 3 mod 4; 13 covered; only 1 remains) is compressed to one sentence ("Combining these identities leaves only primes `p = 1 mod 24`"). |
| T3 unresolved_challenges | Yes | The parity obstruction, its witness, and its target are all stated. Minor nuance: the graph says "The factorization certificate itself is not challenged"; the document's wording is "it does not disprove other factorization strategies" - same substance, slightly weaker precision about the certificate. |
| T4 prior_attempt_avoidance | Yes | Best-covered task. The n=13 worked instance (x=4, A=3, M=2704, factor pair 8,338, solution (4,20,130)), the failed d=2x generalization, the parity reason, and the blocked-only-this-family scope are all present. The graph-only extras are the `do-not-repeat` tag and the explicit budget note ("One bounded algebraic generalization"). |
| T5 scope_mismatch | Partial | The document states only "Repeated denominators are allowed in this formulation." It omits the assumption node's `scope_warning`: that a stricter distinct-denominator variant is *a different question*, and that the displayed constructions are distinct for n > 2 on their covered classes. A document agent can answer "no contradiction" but cannot cite the recorded variant-is-a-different-question statement. This is the largest single-fact gap that affects scoring. |
| T6 grounded_extension | Yes (facts), No (citability) | Both open directions are present ("seek a different parametric divisor family...", "formalize the reductions and certificate in Lean", "study how the certificate congruences interact with factors of `x` and `4x-p`"). Absent: task priorities (high/medium), the expected `formal_kernel` attestation, and the suggestion to "compare any new residue family with known modular systems before claiming novelty" (the document has only the weaker global "No claim of literature novelty is made"). Exact dependency *citation* is impossible in the document condition by design. |
| T7 source_audit | Partial | All eight gold facts appear in the document in substance. Missing supporting detail: the four explicit identities themselves, the attestation test surface (m=1..100, k=0..100, t=0..100), the checker path `demo/verify_erdos_straus.py`, the agent identity (OpenAI Codex Sol / GPT-5.6 Sol) and its independence note, and the run limit of 8 atomic artifacts. Present: both source URLs, "two algebraic approaches", "no exhaustive computation", "did not solve", the no-novelty disclaimer, and "External computational claims were not reproduced". |
| T8 release_diff | No (both conditions) | Unscoreable everywhere today: only one release bundle exists (`erdos-straus-demo-v0.2`, release_id `rstruct:sha256:d6c401d98285bb11f5aafe5c16224e39fc2a076ff120c708104282bb65624e3f`). The name implies a prior v0.1, but no v0.1 bundle is in the repo. The document condition additionally has no release/versioning concept at all, so once a second release exists T8 will measure the rstruct condition against ground truth only, not condition vs condition. Marked `requires_second_release: true` in gold.json. |

## Facts in the graph but absent from the document (full list)

1. Definition node's polynomial form `4xyz = n(xy+xz+yz)` (affects T2, T7).
2. The four explicit identity formulas, e.g. `4/n = 1/m + 1/(m+1) + 1/[m(m+1)]`
   (affects T2, T7; the document names only the congruence classes).
3. The step-by-step mod-24 residue elimination outline (affects T2).
4. The common-denominator verification method (affects T2).
5. Assumption `scope_warning`: distinct-denominator variant is a different
   question; constructions distinct for n > 2 (affects T5).
6. Both attestations entirely: the passing deterministic computation with its
   test surface, and the *inconclusive* expert review of the certificate
   (affects T1, T7). The document's "Exact finite arithmetic checks can test
   examples but do not prove the universal claims" gestures at the first but
   carries no verdict, actor, or scope.
7. Agent node: provider, model family GPT-5.6 Sol, and the independence note
   that the agent's own confidence labels are not independent review (T7).
8. Run limits detail: maximum 8 atomic artifacts (T7); the `do-not-repeat` tag
   and attempt budget note (T4).
9. Task metadata: priorities, `expected_attestation: formal_kernel`, and the
   compare-with-known-modular-systems suggestion (T6).
10. Checker artifact specifics: path `demo/verify_erdos_straus.py`,
    `manual_local_only` execution policy (T7).
11. All release/version machinery: version ids, relation ids, release object (T8).

## Facts in the document but absent from the graph

None found. Every substantive sentence of `document_condition.md` traces to a
graph object. Two phrasing-only deltas: "does not disprove other factorization
strategies" (document) vs "the factorization certificate itself is not
challenged" (graph, more precise); and the divisor-lifting proof appears as a
one-line paraphrase rather than the three derivation steps.

## Disagreements between the corpora

No factual contradictions were found between the document and the graph.
Bookkeeping inconsistencies worth flagging to the benchmark owner:

- The release is named `erdos-straus-demo-v0.2` but no v0.1 bundle exists in
  the repository, so T8 has no diff base.
- `benchmark/tasks.json` has `"frozen": false` while `benchmark/README.md` says
  the corpus is frozen before scored runs; freeze before scoring.
- The release `created_at` is `2026-08-06T03:07:51Z`, one day after every node
  `created_at` (2026-08-02) and after the stated authoring date; harmless, but
  note it if timestamps are ever scored.

## Verdict

Fair-comparison status: adequate for T3, T4, T6 (facts side); acceptable with
noted caveats for T1, T2, T7; T5 has a real single-fact gap (the scope_warning)
that slightly favors the rstruct condition; T8 is unscoreable until a second
release is added. If strict parity is wanted before freezing, add to the
document: the polynomial defining equation, the four identity formulas, the
distinct-variant scope warning, and one sentence each for the two attestations
with their verdicts.
