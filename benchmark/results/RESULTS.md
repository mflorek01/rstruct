# Document-versus-protocol benchmark: first scored run

**Date:** 2026-08-06
**Report:** [`scored-run-2026-08-06.json`](scored-run-2026-08-06.json)
**Corpus:** `erdos-straus-demo`, frozen 2026-08-06 (digests recorded in `../tasks.json`)

## Headline

**The preregistered gate was not passed: 3 of 6 thresholds met.**

| Threshold | Target | Measured | Outcome |
| --- | --- | --- | --- |
| Relative exact-retrieval gain | ≥ 30% | **+24.5%** (F1 0.686 vs 0.551) | **miss** |
| Source traceability | ≥ 95% | **87.5%** (T7 recall) | **miss** |
| Failed-attempt / challenge recovery | ≥ 80% | **100%** (T3, T4 recall) | met |
| No increase in unsupported claims | ≤ 0 pts | **−20.5 pts** (precision 0.633 vs 0.427) | met |
| Median context-token reduction | ≥ 20% | **−1221%** (6500 vs 492) | **miss** |
| Canonical release round-trip | required | verified in the test suite | met |

Per the preregistration, this result does not authorize proceeding to a hosted
registry, federation, or network build.

## How the run was produced

Fourteen independent cold agents (7 tasks × 2 conditions), no shared context
between them, same model family throughout. Each condition was given its own
directory containing only its corpus and was instructed not to read the
repository or the gold answers.

- **Document condition:** file read/grep over `document_condition.md`;
  answers are verbatim passages, scored by whether they contain the gold
  aliases.
- **RSTRUCT condition:** `rstruct` CLI queries against a SQLite store
  (`list`, `get`, `context`, `lifecycle`); answers are logical IDs, scored by
  exact match.

Two harness decisions are recorded in the report's `notes`: T2's frozen
question refers to "the previous task", so both conditions were given T1's
question as context; and T3 is scored against `answer_ids` **and**
`target_ids`, because its question asks which work each objection targets.

## Per-task results

| Task | Kind | doc F1 | rstruct F1 |
| --- | --- | --- | --- |
| T1 | strongest claim | 0.33 | **0.00** |
| T2 | dependency chain | 1.00 | 1.00 |
| T3 | unresolved challenges | 0.40 | **1.00** |
| T4 | prior-attempt avoidance | 0.67 | **0.80** |
| T5 | scope mismatch | 0.40 | **1.00** |
| T6 | grounded extension | 0.29 | 0.33 |
| T7 | source audit | **0.77** | 0.67 |
| T8 | release diff | — | skipped: corpus has only one release |

### Where the protocol won, and why it looks real

**T3 (unresolved challenges), 1.00 vs 0.40.** The document agent reported
*four* standing objections, assembled from prose about pending formalization
and unreproduced external results. The graph agent returned exactly one — the
recorded challenge — plus its exact target, and correctly observed that the
challenge's own scope field exempts the certificate claim. Typed challenge
objects with explicit targets are doing work here that prose did not.

**T5 (scope mismatch), 1.00 vs 0.40.** Both conditions reached the right
verdict, but the graph agent named the three exact statements that settle it.

**Precision overall, +20.5 points.** The structured condition returned fewer
items that were not genuine answers, on every task where it won.

### Where it lost

**T1 (strongest claim), 0.00 vs 0.33.** The graph agent chose
`explicit-residue-families` — the only claim carrying a *passing* attestation.
The gold answer is `residual-primes-1-mod-24`, the claim both others support.
The gold file anticipated this split and designated the reduction claim as
intended, with partial credit noted for the alternative; the scorer awards
exact matches only, so this is a zero. The agent followed the evidence and
still missed the intended answer. That is a genuine loss, and arguably also a
sign that "strongest" is underdetermined by the graph: attestation count and
structural support point at different claims, and nothing in the record says
which one the question means.

**T7 (source audit), 0.67 vs 0.77.** The graph agent cited 13 objects where
the gold lists 8, and missed the definition node.

**T6 (grounded extension), 0.33 vs 0.29.** Both conditions performed poorly;
both over-cited.

## What this run does not establish

These caveats are load-bearing. Read them before treating any number above as
evidence.

1. **The two conditions are scored on different scales.** Document answers are
   passages checked for alias containment; protocol answers are IDs checked
   for exact match. Document **recall was 1.00 on all seven tasks** — the
   aliases were selected *from* the document, so any agent returning relevant
   passages hits them, while its precision is structurally depressed because a
   passage may be relevant without containing a gold alias. Cross-condition F1
   is therefore not a like-for-like comparison, and the headline "+24.5%"
   should not be quoted as if it were.

2. **The corpus is far too small to test retrieval.** The entire document
   condition is **492 tokens**. Nothing needs to be retrieved when the whole
   corpus fits in half a page, and querying a database will always cost more
   than reading it. The token-efficiency threshold as written could not have
   been met by any structured system on this corpus — it tested nothing. That
   threshold needs a corpus that exceeds a context window before it means
   anything.

3. **One run per cell, seven tasks, one model family.** No variance estimate,
   no repeated sampling, no cross-model replication.

4. **The corpus was authored by the same effort that built the protocol**, and
   the gold answers were drafted from the graph representation, which may
   favour the structured condition's ontology even where scoring favours the
   document's.

5. **Isolation was enforced by instruction**, not by sandboxing. Agents were
   told not to read the repository; nothing prevented it.

## Reading the result

Two readings are available and both should be stated.

The strict reading is the preregistered one: the gate was not met, so the
object model or the value proposition needs revision before anything is built
on top of it.

The weaker but, I think, better-supported reading is that **this instrument
cannot currently answer the question it was built to answer.** Caveats 1 and 2
are not marginal — an asymmetric scoring function and a corpus that fits in
half a page between them determine most of the numbers above. The signal that
survives is narrow but not nothing: on the two tasks that turn on typed
epistemic structure (which objections stand, and what settles an apparent
contradiction), the protocol condition was exactly right and the document
condition was diffusely wrong.

The distinction matters because the first reading argues for changing the
protocol and the second argues for changing the benchmark. The evidence here
supports the second more strongly than the first — but that is also exactly
what motivated reasoning would conclude, so it should not be acted on without
the fixes below actually being made.

## What to fix before the next run

1. **Symmetric scoring.** Give the document corpus stable anchors (numbered
   statements) so both conditions answer with identifiers and are scored by
   one function.
2. **A corpus larger than a context window.** Until reading everything is
   infeasible, retrieval is not being measured.
3. **Resolve T1's ambiguity.** Either define "strongest" in the task (most
   attested? most supported? most general?) or accept both claims.
4. **Repeat runs and a second model family**, for variance and to separate
   protocol effects from model idiosyncrasy.
5. **A second release in the corpus**, so T8 becomes scoreable.
6. **A corpus authored by someone outside this project** (Gate 2 in the
   strategy doc), to test whether the ontology generalizes.

## Provenance

This report is published as an RSTRUCT release —
[`results.release.json`](results.release.json) — with one claim per threshold
and a `deterministic_computation` attestation carrying `passes` or **`fails`**
per claim. The failures are in the record, not just in this file.
