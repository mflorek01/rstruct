# RSTRUCT: the minimum-infrastructure experiment

This repository asks a deliberately adversarial question:

> What is the minimum infrastructure required for effective large-scale AI
> research coordination?

It does **not** assume that RSTRUCT's original atomic research graph should
survive. Git already provides durable revision history, branching, publishing,
review, exact source references, releases, and a natural home for prose, code,
proofs, data, and experiment outputs. The experiment measures whether anything
else earns its lifecycle cost.

## The three conditions

All conditions expose the same source-anchored research facts and use the same
agent contract, tasks, budgets, and scorer.

| Condition | Research substrate | Additional machinery |
| --- | --- | --- |
| **A — Git/narrative** | Ordinary Markdown, code, outputs, releases, and Git history | Strong conventional file navigation and lexical search |
| **B — thin registry** | Exactly the same artifacts | Project metadata, aliases, revision-aware references, FTS/BM25-style lexical retrieval, and deterministic semantic/concept retrieval |
| **C — atomic** | Exactly the same artifacts and B index | Claims, attempts, challenges, scope, provenance, dependencies, and lifecycle/supersession objects |

Condition C is allowed to improve retrieval, but not to introduce facts absent
from the narrative source. Tests audit that invariant. The structured layer is
generated from stable source anchors and its build/update cost is recorded.

The likely answer is not constrained to A, B, or C. Ablations test B plus only
failed attempts, status/supersession, scope, challenges, provenance, or
dependencies.

## What is under test

Two complementary benchmarks are used:

1. **Deep continuity:** reconstruct, audit, reproduce, update, and extend a
   substantial Max-Cut heuristic research program without repeating known
   failures or losing scope qualifications.
2. **Wide discovery:** find obscure, cross-terminology, negative, duplicate,
   complementary, and superseded work across hundreds of independent project
   records.

Answer quality is measured together with retrieved bytes/tokens, tool calls,
latency, index construction, atomic extraction, storage, corrections, and
update effort. A small accuracy gain does not justify a large maintenance tax.

## Reproduce

Python 3.11+ and the standard library are sufficient.

```powershell
python -m pip install -e .
python -m rstruct.experiment.cli build
python -m rstruct.experiment.cli verify
python -m rstruct.experiment.cli freeze
python -m rstruct.experiment.cli run --runner retrieval
python -m unittest discover -s tests -v
```

`build` deterministically generates graph instances, runs thousands of real
Max-Cut trials, writes the Git-native research record, derives B and C from it,
and records construction costs. `freeze` refuses to overwrite a frozen design
unless `--force` is explicitly supplied. `run` verifies all frozen hashes
before scoring.

For the preregistered agent comparison, pass one command for every condition:

```powershell
python -m rstruct.experiment.cli run --runner agent --agent "YOUR_AGENT_COMMAND"
```

The command receives one isolated task as JSON on stdin and returns the common
schema documented in [docs/AGENT-INTERFACE.md](docs/AGENT-INTERFACE.md).
External-model results are never synthesized when no model is configured.

## Repository map

- `docs/ARCHITECTURES.md` — shared components and exact A/B/C differences.
- `benchmark/PREREGISTRATION.md` — frozen design, leakage controls, metrics,
  analysis, ablations, and decision rules.
- `research/maxcut/` — generated scientific record, raw runs, notes, analyses,
  and research releases.
- `discovery/` — real public-project records plus controlled discovery fixtures.
- `conditions/` — representation manifests and generated indexes.
- `src/rstruct/experiment/` — generators, solvers, retrieval, isolation, scorer,
  cost accounting, and report builder.
- `historical/` — the original protocol demo and first benchmark, unchanged as
  historical evidence.

The original canonical serialization, release, exact-pinning, lifecycle, Git,
Lean, HTTP, and MCP code remains available under `src/rstruct/`. It is reused
where it helps the comparison; it is no longer the repository's presumed
architecture.

## What would falsify each value proposition?

- **A is sufficient** if B and C fail to produce repeatable, practically
  meaningful gains after total lifecycle cost is included.
- **The registry is unnecessary** if B does not materially improve wide
  discovery, particularly cross-terminology and obscure-result recall.
- **Atomicity is unnecessary** if C does not materially improve deep
  continuity over a strong B, or if a small B+ ablation captures nearly all of
  the gain.
- **Full C is justified** only if its gains are large, repeatable, robust across
  task classes and model repetitions, and worth extraction/update/query cost.

Failure is a valid result. The final report must recommend stopping RSTRUCT if
the evidence supports that conclusion.

## Result

The frozen 690-cell agent run recommends **B for wide discovery and ordinary
Git-native navigation for deep continuity; it rejects mandatory atomic C**.

- Wide discovery: B − A = **+11.86 F1 points**, paired bootstrap 95% CI
  **+1.87 to +21.82**.
- Deep continuity: B − A = **−10.81 points**, CI **−17.55 to −4.11**.
- Atomic value on deep tasks: C − B = **+2.84 points**, CI **−2.92 to +8.75**;
  below the preregistered C threshold and inconclusive.

Read [report/FINAL-REPORT.md](report/FINAL-REPORT.md) for the decision,
limitations, lifecycle/query costs, Max-Cut findings, ablations, and exact
reproduction pointers. Raw scored responses remain in
`benchmark/results/agent-scored.json`.

## Historical benchmark

The 2026-08-06 document-versus-RSTRUCT run is preserved in
`historical/benchmark-v0.1/`. Its document corpus was only about 492 tokens,
its conditions used different answer representations and scoring rules, and it
had one sample per cell. It is evidence about a failed instrument, not evidence
that A or C wins. Its narrow observation—that typed challenges and explicit
scope may help—remains a preregistered hypothesis to retest.
