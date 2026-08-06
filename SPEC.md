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

Release manifests list their nodes, relations, and attestations as **sets**:
validation deduplicates and sorts the ID arrays before hashing, so two releases
naming the same graph in different enumeration orders receive the same
`release_id`. Release closure is verified at ingestion — every listed ID must
resolve in the receiving store or the same bundle.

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
- `task`
- `agent`
- `run`

Attestations are **not** nodes: they are a separate object class with their own
schema (§7), because they always target an exact version of something else.

Every node contains `logical_id`, `kind`, `title`, and `content`, with optional
`tags`, `metadata`, and `created_at`. Validation adds the generated `version_id`.
Type-specific structured data lives in `content`; status, scope, confidence, and
provenance live in clearly named metadata fields. This keeps the common envelope
small while allowing progressive domain profiles.

A node may declare `metadata.profile` to opt its `content` into a domain
profile. The first profile is `rstruct-math/v0.1`
(see [docs/PROFILE-MATH.md](docs/PROFILE-MATH.md)); declared profiles are
enforced by validation, and unprofiled nodes remain valid.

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

### 5.1 Exact-version pinning

Friendly authoring may reference logical IDs, but ingestion **pins** every
relation endpoint and attestation subject to an exact version before hashing or
storing it. The pinned object records both identities:

```json
{"source": "rstruct:sha256:…", "source_logical": "rstruct:claim:divisor-lifting"}
```

Pinning resolves a logical ID to the preferred current version at ingestion
time (latest active, else latest ingested), and fails if the reference does not
resolve — unless the object sets `metadata.unresolved_external: true`, the
explicit escape hatch for references to material outside the local store. A
derived `id` may not be supplied alongside unpinned references, because the ID
is computed from the pinned content.

Pinning is what makes attestations trustworthy across revision: an attestation
that passed for version 1 of a claim can never silently appear to verify
version 2. Evidence floors count only attestations whose subject is the exact
version under consideration.

## 6. Events

An event is an immutable envelope containing one operation and its payload. The
v0.1 operations are:

```text
propose_node, revise_node, assert_relation, submit_attestation,
open_challenge, respond_to_challenge, publish_release,
supersede_node, retract_node
```

Events name the responsible agent/run and include an ISO 8601 timestamp. The
event ID is its content-derived version ID.

### 6.1 Atomic ingestion

Bundle ingestion is two-phase: every item is validated, pinned, and
reference-checked (including release closure) before any event is appended;
the append itself is one database transaction. A failure anywhere leaves the
store byte-identical to its prior state. Pre-built events pass through
untouched so replicated history stays byte-identical across stores.

### 6.2 Lifecycle semantics

The event vocabulary carries state-transition meaning, projected into a
rebuildable lifecycle for every node version:

| Status | How it arises |
| --- | --- |
| `active` | The latest ingested version of a logical ID with no demoting event. |
| `revised` | A newer version of the same logical ID was ingested, or an `is_revision_of` relation targets this version. |
| `superseded` | A `supersedes` relation targets this exact version. |
| `retracted` | A `retract_node` event named this logical ID (all its versions are marked), or a `retracts` relation targets this version. |

Concrete rules:

- A `revise_node` event requires an already-ingested version of the same
  logical ID, and ingestion auto-asserts an explicit `is_revision_of` relation
  from the new exact version to the previous current version unless the bundle
  already carries one. Parent-version links therefore never depend on local
  ingestion order.
- Retraction marks the author's withdrawal; it never deletes content. The
  retraction event's payload node is a tombstone documenting the withdrawal.
- An `open_challenge` event marks its challenge node `open`; a
  `respond_to_challenge` event whose payload names `metadata.responds_to`
  marks the referenced challenge `responded`. "Responded" is a recorded fact,
  not a truth judgment — whether the response settles the objection remains a
  matter for attestations and human review.
- A logical ID resolves to its latest **active** version, falling back to the
  latest ingested version when none is active. "Latest" is a local-registry
  notion; federated replicas will need explicit branch-selection policies,
  which are out of scope for v0.1.

Retracted and superseded versions never satisfy an evidence floor, and only
active versions appear on the frontier.

## 7. Attestations

The initial attestation types are deliberately limited:

- `schema_validation`
- `deterministic_computation`
- `formal_kernel`
- `structured_expert_review`
- `relation_assertion`

Every attestation targets an exact object version — enforced by pinning
(§5.1), with the authored logical ID preserved in `subject_logical` — and
records an outcome of `passes`, `fails`, or `inconclusive`, plus method,
responsible agent/run, and supporting artifacts where applicable. Multiple
attestations coexist.

`inconclusive` is a first-class outcome, not a degenerate failure. A formal
kernel that was never run, and a proof the kernel was instructed to admit via
`sorry`, both establish nothing — but neither refutes the statement, and
recording either as `fails` would be as wrong as recording it as `passes`.
See [docs/LEAN.md](docs/LEAN.md) for how the Lean adapter applies this.

## 8. Write policy

The local prototype accepts trusted event bundles after structural and
referential validation. The HTTP endpoint calls writes “proposals” to preserve
the future shared-registry model, but a local accepted proposal is appended
immediately.

HTTP writes are disabled by default. Starting the server with `--allow-writes`
enables the proposed-event endpoint behind a bearer token (generated and
printed at startup, or supplied with `--token`), and the server sends no CORS
headers, so other webpages in a local browser can neither read from nor write
to a private repository.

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

External systems — Git hosting, databases, spreadsheet services, document
stores — are planned to join the substrate through read-first connectors with
owner-managed access grants and exact-revision references. The design is
specified in [docs/CONNECTORS.md](docs/CONNECTORS.md).
