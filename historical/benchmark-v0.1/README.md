# RSTRUCT v0.1 benchmark plan

The benchmark tests the central product hypothesis rather than the mathematics:

> Does a structured, provenance-preserving research record help an AI retrieve,
> audit, and extend prior work more accurately and efficiently than equivalent
> documents?

## Conditions

- **Document condition:** the same facts appear in narrative notes and an AI run
  transcript, with ordinary text search.
- **RSTRUCT condition:** those facts appear as versioned nodes, typed relations,
  events, attestations, and a release bundle.

The corpus is frozen before scored runs. Both conditions use the same model,
tool permissions, task prompts, and token budget.

## Result of the first scored run (2026-08-06)

**The preregistered gate was not passed: 3 of 6 thresholds met.** Full analysis
in [results/RESULTS.md](results/RESULTS.md); the report is also published as an
RSTRUCT release with a failing attestation per unmet threshold.

The structured condition won decisively on the two tasks that turn on typed
epistemic structure (unresolved challenges, scope mismatch) and on precision
overall, but missed the headline retrieval target (+24.5% against a 30% bar)
and lost the context-efficiency comparison outright. Two design flaws in the
instrument — asymmetric scoring between conditions, and a corpus small enough
(492 tokens) that nothing needs retrieving — account for much of that, and
must be fixed before the next run means anything.

## Status and how to run

The corpus **was frozen on 2026-08-06** (`tasks.json` records sha256 digests of
the graph corpus, the document corpus, and `gold.json`; the runner refuses to
score against modified files). Gold answers live in `gold.json`; corpus
coverage notes in `notes/coverage.md`.

```powershell
python -m rstruct.bench run                    # mechanical baseline (harness validation only)
python -m rstruct.bench run --agent "CMD"      # same agent driven as a subprocess, both conditions
python -m rstruct.bench run --answers DIR      # score replies recorded as <task>.<condition>.json
python benchmark/publish_results.py REPORT     # publish a report as an RSTRUCT release
```

`CMD` receives one task as JSON on stdin (`{"task": {...,"question"}, "condition",
"corpus": {paths}}`) and must print `{"answers": [...], "context_tokens": N}`.
In the rstruct condition answers are logical IDs; in the document condition they
are passages. Reports land in `results/`.

Mechanical-baseline observations (not evidence for the hypothesis): the
document corpus is small enough that verbatim-alias recall is easy for lexical
search, and the naive protocol pipeline retrieves far more context than needed —
the scored agent runs should use budgeted `resolve_context` calls rather than
whole dependency closures.

## Tasks

1. Find the strongest supported claim under a named assumption set.
2. Return the minimal dependency chain for that claim.
3. Identify unresolved challenges and their exact targets.
4. Avoid repeating a documented failed or exhausted route.
5. Distinguish a genuine contradiction from a scope mismatch.
6. Propose a new task or extension with exact dependency citations.
7. Audit every substantive sentence in a generated summary to a source object.
8. Explain the semantic changes between two releases.

## Preregistered prototype thresholds

These are provisional engineering gates, chosen before running the comparison:

- at least **30% relative improvement** in exact object-and-scope retrieval;
- at least **95% source traceability** for substantive generated statements;
- at least **80% recovery** of planted failed attempts and open challenges;
- no increase in unsupported-claim rate;
- at least **20% lower median input-token use** for repeated state queries; and
- byte-stable export/re-import/export of the canonical release content.

Passing the gates would justify a broader pilot, not prove universal value.
Failure means revising the object model or stopping before building a network.

## Scoring

Machine scoring should compare exact IDs, versions, relation paths, and challenge
targets. A blinded mathematical reviewer should judge substantive correctness and
whether a proposed extension actually respects the recorded scope.

