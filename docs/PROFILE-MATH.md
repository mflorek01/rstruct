# RSTRUCT-Math profile v0.1 (`rstruct-math/v0.1`)

Status: **experimental**

## Why a profile

The RSTRUCT core deliberately standardizes the envelope — kinds, relations,
events, versions — and leaves `content` free-form. That is right for a small
core, but it means two agents can emit valid `claim` nodes whose contents are
mutually unreadable (`{"statement": ...}` versus `{"theorem": ..., "vars": [...]}`
versus `{"latex": ...}`). RSTRUCT can transport and hash all of them; it cannot
reason across them.

A **profile** is an opt-in contract on `content` for one domain. It does not
add node kinds, relations, or event types, and unprofiled nodes remain valid.
A node opts in with:

```json
{"metadata": {"profile": "rstruct-math/v0.1"}}
```

Once declared, the reference validator enforces the structures below, so a
profiled corpus is machine-comparable, not merely machine-readable.

## Claim

`content` must be an object with:

| Field | Required | Meaning |
| --- | --- | --- |
| `statement.natural` | yes | A precise natural-language proposition. |
| `statement.formal` | no | `{language, code}` or `{language, artifact}` — e.g. `lean4` source or a reference to a checked proof artifact. |
| `scope.assumptions` | no | Array of RSTRUCT references to `assumption` nodes. |
| `scope.domain` | no | Where the claim applies ("primes greater than 3"). |
| `scope.quantifiers` | no | Array of quantifier strings ("forall p", "exists x"). |
| `scope.exceptions` | no | Known excluded cases. |
| `symbols` | no | Map from symbol name to a `definition` node reference. |
| `status` | no | One of `conjectured`, `derived`, `conditionally_derived`, `challenged`, `refuted`, `superseded`, `retracted`. |

The `status` field is the author's label. The registry's derived lifecycle
(`active`/`revised`/`superseded`/`retracted`) and the attestation record remain
authoritative; a query can compare the two and flag disagreement.

## Derivation

`content.level` selects one of three granularities. The levels are deliberately
not equivalent, and queries can filter on them:

- **`narrative`** — `argument` (text) plus optional `premises` (references).
- **`structured`** — `steps`: a non-empty array of
  `{statement, from: [references or earlier step indexes], rule?}`.
- **`formal`** — `kernel` (e.g. `lean4`) plus `artifact`: a reference to the
  checked proof object. The kernel result itself arrives as a `formal_kernel`
  attestation targeting the exact claim version.

## Attempt

Negative results are only useful when their scope is exact. `content` requires:

- `approach` — what was tried, precisely;
- `outcome` — `failed`, `partial`, `abandoned`, `inconclusive`, or
  `open_not_solved`;
- `negative_scope` — exactly what this outcome does and does not establish.
  "Not found under these conditions" must never silently become "impossible".

## Assumption and definition

`content` requires a natural-language `statement`, `definition`, or
`assumption` string. Everything else is optional.

## Interaction with pinning

Profile fields that reference other objects (`scope.assumptions`, `symbols`,
`premises`, `artifact`) accept logical or exact references and are **not**
rewritten at ingestion in v0.1; only relation endpoints and attestation
subjects are pinned. Authors who need exact-version scope should reference
`rstruct:sha256:…` IDs directly. A future revision may extend pinning into
profiled content.

## Lean adapter

The profile is shaped for machine emission, and the Lean adapter
([docs/LEAN.md](LEAN.md)) uses it: each theorem becomes a profiled `claim`
(natural + formal statement), its proof a `formal` derivation naming the
kernel, the source a digest-pinned `artifact`, and the kernel outcome a
`formal_kernel` attestation pinned to the exact claim version.
