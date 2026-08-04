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

MCP is an access adapter, not the durable protocol. The same operations are
available through the CLI and HTTP API.

`demo/erdos_straus.release.json` is a generated portable release containing the
immutable manifest and every referenced node, relation, and attestation. It can
be ingested into an empty store with the ordinary `ingest` command.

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
