# RSTRUCT

**Research Structure** — an experimental, open protocol for publishing the
evolving state of research as machine-readable, versioned objects.

RSTRUCT is a local-first prototype. It tests one proposition: an AI should be
able to retrieve the exact claims, assumptions, dependencies, failed attempts,
challenges, and attestations relevant to a research task without reconstructing
that structure from papers and chat logs.

This repository is not a journal replacement or a production service. It is a
vertical slice containing:

- the RSTRUCT v0.1 object and event model;
- deterministic canonical serialization and content-derived version IDs;
- an append-only SQLite registry with rebuildable projections;
- a CLI, HTTP API, and read-first MCP adapter;
- a human browser view of one mathematical research graph;
- an AI-generated mathematics trace used as a demo corpus; and
- a preregistered document-versus-protocol benchmark outline.

## Mental model

| Layer | Meaning | Canonical? |
| --- | --- | --- |
| Event | Something proposed, revised, challenged, checked, or published | Yes |
| Node | Current or historical semantic object reconstructed from events | Projection |
| Release | Immutable, portable snapshot of a coherent subgraph | Yes |
| View | Website, report, agent context packet, or paper | No |

The event log and published release bundles are authoritative. SQLite tables,
search results, graph views, and reports can be rebuilt.

## Quick start

RSTRUCT uses only the Python standard library and supports Python 3.11 or later.

```powershell
cd rstruct
python -m pip install -e .
python -m rstruct.cli init .rstruct/rstruct.db
python -m rstruct.cli validate demo/erdos_straus.rstruct.json
python -m rstruct.cli ingest .rstruct/rstruct.db demo/erdos_straus.rstruct.json
python -m rstruct.cli serve .rstruct/rstruct.db --port 8765
```

Then open <http://127.0.0.1:8765/>.

Useful queries:

```powershell
python -m rstruct.cli list .rstruct/rstruct.db --type claim
python -m rstruct.cli context .rstruct/rstruct.db --question "Erdos-Straus" --budget 8
python -m rstruct.cli lifecycle .rstruct/rstruct.db rstruct:claim:explicit-residue-families
python -m rstruct.cli release .rstruct/rstruct.db --root rstruct:question:erdos-straus --output demo/release.json
```

Run the tests:

```powershell
python -m unittest discover -s tests -v
```

## MCP adapter

The stdio adapter exposes read-first tools for context resolution, exact object
retrieval, dependency traversal, prior-attempt search, and frontier queries:

```powershell
python -m rstruct.mcp .rstruct/rstruct.db
```

The repository ships a [.mcp.json](.mcp.json), so Claude Code opened in this
folder can query the local store directly (approve the `rstruct` server when
prompted). For Claude Desktop, add to `claude_desktop_config.json`:

```json
{"mcpServers": {"rstruct": {"command": "python", "args": ["-m", "rstruct.mcp", "C:/projects/rstruct/.rstruct/rstruct.db"]}}}
```

MCP is an access adapter, not the durable protocol. The same operations are
available through the CLI and HTTP API.

## Connect a git repository

Any git clone (including a GitHub checkout) can join the research graph as a
described source with digest-verified, commit-exact references:

```powershell
python -m rstruct.cli git-connect .rstruct/rstruct.db --repo ..\my-experiments
python -m rstruct.cli git-freeze .rstruct/rstruct.db --repo ..\my-experiments --path results/output.csv --rev HEAD --evidence-for rstruct:claim:my-claim
python -m rstruct.cli git-verify .rstruct/rstruct.db rstruct:artifact:git-results-output.csv-<sha12> --repo ..\my-experiments
```

`git-freeze` records the exact commit, the sha256 of the committed blob, and a
fetch attestation pinned to the artifact's exact version. `git-verify`
re-fetches and appends a passing or failing attestation — divergence becomes
evidence, not an error. See [docs/CONNECTORS.md](docs/CONNECTORS.md).

## Import Lean proofs

A Lean 4 file becomes claims, formal derivations, and kernel attestations:

```powershell
python -m rstruct.cli lean-import .rstruct/rstruct.db --file demo/lean/ErdosStraus.lean --question rstruct:question:erdos-straus
```

Each theorem becomes a profiled claim whose natural-language statement comes
from its doc comment; its proof becomes a `formal` derivation; the source is
digest-pinned (through the git connector when committed); and every
declaration gets a `formal_kernel` attestation pinned to its exact version,
recording the Lean toolchain and library revisions. A proof admitted by
`sorry` is never recorded as verified — it attests `inconclusive` and stays
out of a `formal_kernel` evidence floor. Without a toolchain installed, every
verdict is `inconclusive` rather than assumed. See [docs/LEAN.md](docs/LEAN.md).

## Benchmark

The preregistered document-versus-protocol benchmark has a runnable harness:

```powershell
python -m rstruct.bench run                # mechanical baseline (harness floor)
python -m rstruct.bench run --agent "..."  # plug the same LLM agent into both conditions
python -m rstruct.bench freeze             # record corpus digests; preregistration
```

Reports land in `benchmark/results/`. Mechanical-baseline runs validate the
harness and scoring; the preregistered comparison requires the same LLM agent
in both conditions (`--agent` receives one task as JSON on stdin and must print
`{"answers": [...], "context_tokens": N}`).

`demo/erdos_straus.release.json` is a generated portable release containing the
immutable manifest and every referenced node, relation, and attestation. It can
be ingested into an empty store with the ordinary `ingest` command.

## Correctness guarantees (v0.2)

- **Exact-version pinning.** Relations and attestations may be authored with
  logical IDs, but ingestion pins them to exact versions (recording the
  logical ID in `*_logical` fields). An attestation of version 1 can never
  silently appear to verify version 2.
- **Lifecycle semantics.** `revise_node`, `supersede_node`/`supersedes`,
  `retract_node`/`retracts`, `open_challenge`, and `respond_to_challenge`
  project into a derived per-version lifecycle (`active`, `revised`,
  `superseded`, `retracted`; challenges track `open`/`responded`). Logical IDs
  resolve to the latest active version; retracted material never satisfies an
  evidence floor. Query it with `rstruct lifecycle <db> <id>` or
  `GET /api/objects/<id>/lifecycle`.
- **Atomic ingestion.** A bundle is validated, pinned, and reference-checked
  (including release closure) before any event is appended, in one
  transaction; failure leaves the store untouched.
- **Deterministic releases.** Release ID lists are deduplicated and sorted
  before hashing, so semantically identical releases share one `release_id`.
- **Schema conformance.** The published JSON Schemas, runtime validator, and
  profiles are held together by `tests/test_conformance.py`.
- **Guarded writes.** HTTP writes are off by default; `--allow-writes` enables
  them behind a bearer token, and the server sends no CORS headers.

## Domain profiles and connected substrates

- [docs/PROFILE-MATH.md](docs/PROFILE-MATH.md) — `rstruct-math/v0.1`, an
  opt-in structure for mathematical claims, derivations, and attempts, enforced
  by validation when a node declares `metadata.profile`.
- [docs/LEAN.md](docs/LEAN.md) — the Lean 4 adapter: what it adds over "Lean
  files in a Git repository", and the rule that a `sorry` is never recorded as
  verified.
- [docs/CONNECTORS.md](docs/CONNECTORS.md) — the design for bringing GitHub
  repositories, databases (Supabase/Postgres), Airtable bases, and document
  stores into the research substrate with owner-managed access grants and
  exact-revision references.

## Deliberate prototype limits

- Local trusted writes; no production authentication or moderation.
- No arbitrary artifact execution.
- No federation, signatures, or hosted registry yet.
- Search is lexical plus graph traversal; semantic retrieval is a future index.
- JSON-LD and RO-Crate mappings are specified conceptually but not fully emitted.
- Attestations record evidence; RSTRUCT does not calculate a universal truth or
  reputation score.

See [SPEC.md](SPEC.md) for protocol decisions and
[benchmark/README.md](benchmark/README.md) for the evaluation plan.
