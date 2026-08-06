# Connected substrates: external systems as first-class research material

Status: **partially implemented.** The two profiles (`rstruct-source/v0.1`,
`rstruct-external-ref/v0.1`) are enforced by validation, and the git connector
exists: `rstruct git-connect`, `rstruct git-freeze` (exact commit + sha256
digest + fetch attestation, optional `--evidence-for` link), and
`rstruct git-verify` (re-fetch and attest pass/fail). The connector hashes the
committed blob as served by `git show`, not the working-tree file, so digests
are deterministic across platforms and checkout settings. Remaining sections
are design for the next connectors.

## The idea

Research material does not live only in RSTRUCT stores. It lives in GitHub
repositories, Supabase and Postgres databases, Airtable bases, Google Drive
folders, object stores, notebooks, and lab systems. Today an AI can reach those
systems only if someone hand-builds a bespoke integration, and nothing connects
what it finds there to claims, attempts, and attestations.

The goal is a **managed-connectivity layer**: an owner grants scoped, revocable
read access in the source system itself; a connector translates that source
into RSTRUCT-shaped objects and query surfaces; and the research graph
references the external material with the same exactness guarantees as native
objects. Many registries plus many connectors plus portable releases is the
"open, decentralized, parallel internet for AI research": not a new network
protocol, but a shared semantic layer over systems that already exist —
discoverable, queryable, and auditable by agents with the owner's consent.

## Design principles

1. **Access is managed where the data lives.** RSTRUCT never holds primary
   credentials or its own permission model for external data. GitHub App
   installations, Supabase row-level-security policies and publishable keys,
   Airtable scoped personal access tokens, and Drive sharing scopes already let
   owners decide exactly how much to expose and revoke it at any time. The
   connector holds only the token the owner issued, with the scope the owner
   chose.
2. **External objects get the same exactness discipline as native ones.** A
   reference to external material must name a revision that cannot silently
   change: a commit SHA, a content digest, a snapshot timestamp plus row-hash.
   "The main branch" is a discovery-time convenience, never a citable unit —
   exactly parallel to logical IDs versus version IDs in the core.
3. **Connectors are read-first.** Like the MCP adapter, connectors expose
   queries. Writing back to a source system is out of scope; proposals flow
   through the normal RSTRUCT event path.
4. **The graph records what was observed, not what is promised.** Fetching
   external content produces an attestation (who fetched, when, which
   revision, which digest). Availability and integrity are evidence, not
   assumptions.

## Object mapping

No new node kinds are needed. A connected source and its contents map onto the
existing vocabulary via two profiles:

### `rstruct-source/v0.1` — the source descriptor

An `artifact` node describing a connected system and its access contract:

```json
{
  "object": "node",
  "logical_id": "rstruct:artifact:github-erdos-straus-repo",
  "kind": "artifact",
  "title": "erdos-straus computational experiments (GitHub)",
  "metadata": {"profile": "rstruct-source/v0.1"},
  "content": {
    "system": "github",
    "locator": "https://github.com/example/erdos-straus-experiments",
    "access": {
      "mode": "public | token | app_installation",
      "granted_scope": "contents:read on one repository",
      "managed_at": "https://github.com/settings/installations"
    },
    "query_surface": {
      "kind": "mcp",
      "endpoint": "rstruct-connector-github",
      "tools": ["get_file", "list_tree", "search_code", "get_commit"]
    }
  }
}
```

`managed_at` points at where the owner controls the grant — the connector
advertises, and the source system enforces.

### `rstruct-external-ref/v0.1` — the exact reference

An `artifact` node freezing one revision of one external object:

```json
{
  "object": "node",
  "logical_id": "rstruct:artifact:solver-results-v2",
  "kind": "artifact",
  "title": "Residue-class solver output, run 2",
  "metadata": {"profile": "rstruct-external-ref/v0.1"},
  "content": {
    "source": "rstruct:artifact:github-erdos-straus-repo",
    "path": "results/residues.csv",
    "revision": {"kind": "git_commit", "value": "9fc0e1..."},
    "digest": {"algorithm": "sha256", "value": "ab12..."},
    "media_type": "text/csv",
    "bytes": 48211
  }
}
```

Claims then use ordinary typed relations — `provides_evidence_for`,
`reuses_artifact`, `cites` — targeting these nodes, and the relations are
pinned like everything else. A `deterministic_computation` attestation records
each verification fetch: subject = the external-ref node's exact version,
verdict = whether the digest still matched.

### Per-system revision and digest conventions

| System | Revision unit | Digest strategy | Owner's access control |
| --- | --- | --- | --- |
| GitHub / Git | commit SHA (+ path) | git blob/tree hash, or sha256 of bytes | fine-grained PAT or GitHub App installation, per-repo, read-only |
| Supabase / Postgres | snapshot: query text + timestamp | sha256 over canonically serialized result rows | RLS policies + publishable/anon key, or a read-only role |
| Airtable | snapshot: base/table/view + timestamp | sha256 over canonically serialized records | scoped PAT (per-base, read-only) |
| Google Drive | file ID + revision ID | file content sha256 | share settings (viewer, per-file/folder) |
| Object stores (S3/GCS) | version ID or ETag | sha256 of object bytes | signed URLs or read-only IAM |
| Live-data caveat | A database query is not a document: the *snapshot object* (rows + query + time) is the citable unit, re-executable later as a reproduction attestation. | | |

## The connector as an MCP federation

Each connector is a small MCP (or HTTP) service with two duties:

1. **Discovery tools** — search/list/read within the granted scope, so an
   agent can explore the source *through* the research graph ("this claim's
   evidence lives in table X; query it directly").
2. **Freezing tools** — `freeze(path_or_query) -> external-ref node +
   fetch attestation`, turning something discovered into something citable.

`resolve_context` then does what it already does: return the subgraph, now
including source descriptors and frozen references, with the access mode
visible so an agent knows what it can dereference live versus what it must
take as attested evidence. An agent without a grant still sees that evidence
exists, its digests, and who attested it — access to *claims about* data is
decoupled from access to the data, which is precisely how embargoed or private
material can participate in a public graph.

## The decentralized picture

- **Registries** stay independent: any conforming node stores, validates, and
  serves releases (SPEC §10).
- **Discovery** uses a well-known endpoint (`/.well-known/rstruct.json`)
  listing served releases, query surfaces, and connector descriptors, so
  agents can walk from one registry to another the way crawlers walk links.
- **Portability** stays with release bundles: a bundle carrying external-ref
  nodes remains verifiable offline (digests travel with it) even when the
  underlying grant has expired.
- **Trust** comes from attestations and, later, signatures and namespaces —
  never from which server happened to host the bytes.

## What to build first (after the benchmark)

1. A **GitHub connector** proving the pattern end-to-end: source descriptor,
   freeze-to-external-ref, fetch attestations, MCP discovery tools. GitHub is
   the right first target because revisions and digests are native to Git and
   fine-grained read grants already exist.
2. The two profiles above added to `profiles.py` with the same validation
   treatment as `rstruct-math/v0.1`.
3. A `verify-external` CLI command that re-fetches frozen references and
   appends reproduction attestations.

Supabase/Airtable connectors follow the identical shape once snapshot
canonicalization (stable row ordering and serialization before hashing) is
specified; RSTRUCT's canonical-JSON profile already provides the byte rules.

## What this deliberately avoids

- Storing credentials in the graph or proxying owner authentication.
- Mirroring external content wholesale into registries (digests + locators
  travel; bytes stay home unless a release intentionally embeds them).
- A universal data-catalog ontology; profiles stay minimal and per-system.
- Executing fetched code or notebooks; verification workers remain isolated,
  opt-in, and out of scope for the local prototype.
