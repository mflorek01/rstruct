# RSTRUCT Protocol v0.1

Status: **experimental prototype**

## 1. Design commitments

RSTRUCT v0.1 makes five commitments:

1. Research history is append-only.
2. Every semantic object has a human-stable logical ID and an immutable,
   content-derived version ID.
3. Relationships and attestations target exact versions whenever possible.
4. Epistemic state is an inspectable vector of evidence and challenges, never a
   platform-wide truth score.
5. Published releases are portable and sufficient to rebuild their graph.

## 2. Authoring and canonical forms

Authors and agents submit ordinary UTF-8 JSON. The v0.1 canonical profile is a
restricted deterministic JSON form:

- objects, arrays, strings, integers, booleans, and null are allowed;
- floating-point numbers are rejected;
- object keys are ordered deterministically;
- insignificant whitespace is removed;
- strings use JSON escaping and UTF-8 output; and
- the generated `version` or `digest` field is excluded from its own hash.

The content identifier is:

```text
rstruct:sha256:<lowercase hexadecimal SHA-256 of canonical UTF-8 bytes>
```

Rejecting floats avoids cross-runtime numeric ambiguity in the prototype.
Measurements should use explicit decimal strings with units or integer ratios.

Friendly YAML may be added later as an authoring convenience. Canonical JSON is
the interchange and hashing form. A future release profile will map packages to
JSON-LD/RO-Crate without changing the semantic IDs.

## 3. Identifiers

Logical IDs use a URI-like namespace:

```text
rstruct:<node-type>:<locally-unique-name>
```

Examples:

```text
rstruct:question:erdos-straus
rstruct:claim:residue-family-2-mod-3
rstruct:attempt:factorization-route
```

Logical IDs may acquire new versions. Exact references combine a logical ID and
version in separate fields; implementations must not silently resolve an exact
reference to a later version.

## 4. Node types

The closed v0.1 vocabulary is:

- `question`
- `definition`
- `assumption`
- `claim`
- `derivation`
- `attempt`
- `artifact`
- `challenge`
- `attestation`
- `task`
- `agent`
- `run`

Every node contains `logical_id`, `kind`, `title`, and `content`, with optional
`tags`, `metadata`, and `created_at`. Validation adds the generated `version_id`.
Type-specific structured data lives in `content`; status, scope, confidence, and
provenance live in clearly named metadata fields. This keeps the common envelope
small while allowing progressive domain profiles.

## 5. Relations

Relations are directed, typed, attributable objects embedded in event bundles.
The v0.1 vocabulary is:

```text
depends_on, uses_definition, assumes, supports, derives,
provides_evidence_for, challenges, contradicts, narrows, invalidates,
reproduces, replicates, formally_verifies, derived_from, reuses_artifact,
cites, supersedes, retracts, is_revision_of, attempts_to_resolve, blocks
```

Each relation has a `source`, `target`, `predicate`, generated `id`, and optional
metadata for provenance, exact-version qualification, and scope. A relation
assertion is evidence about scientific meaning, not an automatic declaration of
truth.

## 6. Events

An event is an immutable envelope containing one operation and its payload. The
v0.1 operations are:

```text
propose_node, revise_node, assert_relation, submit_attestation,
open_challenge, respond_to_challenge, publish_release,
supersede_node, retract_node
```

Events name the responsible agent/run and include an ISO 8601 timestamp. The
event ID is its content-derived version ID. Ingestion validates the complete
bundle before appending any event.

## 7. Attestations

The initial attestation types are deliberately limited:

- `schema_validation`
- `deterministic_computation`
- `formal_kernel`
- `structured_expert_review`
- `relation_assertion`

Every attestation targets an exact object version and records an outcome of
`passes`, `fails`, or `inconclusive`, plus method, responsible agent/run, and
supporting artifacts where applicable. Multiple attestations coexist.

## 8. Write policy

The local prototype accepts trusted event bundles after structural and
referential validation. The HTTP endpoint calls writes “proposals” to preserve
the future shared-registry model, but a local accepted proposal is appended
immediately.

A public deployment should add authentication, namespaces, review queues,
rate-limits, rights checks, and signatures without changing event semantics.

## 9. Context resolution

`resolve_context` accepts a question or objective, optional assumptions and an
evidence floor, and an item budget. It returns a provenance-preserving subgraph,
selection explanations, unresolved challenges, and continuation information.

The v0.1 resolver uses exact IDs, lexical matching, typed graph expansion, and
evidence filters. Semantic and formula indexes are explicitly derived future
components.

## 10. Federation boundary

RSTRUCT is decentralized at the protocol and data layers, not through global
consensus. Any conforming node can store, validate, export, and serve releases.
A flagship service may provide discovery, hosting, verification workers, and a
social layer, but it is not the sole source of truth. Mirrors and specialized
registries can reconstruct indexes from signed release bundles.
