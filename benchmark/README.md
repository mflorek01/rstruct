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

