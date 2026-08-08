# Lean adapter

Status: **implemented** (`src/rstruct/lean.py`, `rstruct lean-import`).

## What it adds to "Lean files in a Git repository"

Publishing Lean in a repository already works: the source is versioned, the
proofs are machine-checkable, and CI can run `lake build`. What it leaves
implicit is everything a reader — or an agent — has to reconstruct by hand:

| Implicit in a repository | Explicit in RSTRUCT |
| --- | --- |
| Which declarations the kernel actually accepted | a `formal_kernel` attestation per declaration, pinned to its exact version |
| Which theorems are still admitted by `sorry` | an `inconclusive` verdict whose rationale and `metadata.uses_sorry` say so |
| Which toolchain and library revisions produced the result | `lean_toolchain` and per-package revisions recorded on every attestation |
| Which file state was checked | a digest-pinned source artifact, frozen at an exact commit via the git connector |
| What a theorem depends on | typed `depends_on` / `uses_definition` / `assumes` relations |
| Which research question a theorem serves | an optional `supports` relation to a question node |
| Whether a statement means anything to a non-Lean reader | the doc comment becomes the claim's natural-language statement |

The load-bearing property is the third row of the epistemic rules below: a
theorem admitted by `sorry` is never recorded as verified, so an agent
filtering on `verification_floor: formal_kernel` cannot mistake an unfinished
proof for a checked one.

## Usage

```powershell
python -m rstruct.cli lean-import .rstruct/rstruct.db --file path/to/Proofs.lean
python -m rstruct.cli lean-import .rstruct/rstruct.db --file path/to/Proofs.lean --question rstruct:question:my-question
python -m rstruct.cli lean-import .rstruct/rstruct.db --file path/to/Proofs.lean --no-check
```

The kernel run is attempted by default: `lake env lean <file>` inside a Lake
project, otherwise `lean <file>`. `--no-check` skips it.

## What each declaration becomes

| Lean | RSTRUCT node | Notes |
| --- | --- | --- |
| `theorem`, `lemma` | `claim` (profile `rstruct-math/v0.1`) | natural statement from the doc comment; `statement.formal` carries the signature, `language: lean4`, and the source artifact |
| the proof body | `derivation` at `level: formal` | names its `kernel` and `artifact`; linked by `derives` |
| `def`, `abbrev`, `structure`, `inductive`, `instance`, `opaque` | `definition` | |
| `axiom` | `assumption` | a Lean axiom is literally an assumption, and typing it as one keeps it visible to scope queries |
| `example` | *(skipped)* | anonymous, so it has no stable identity to publish |
| the file itself | `artifact` | via `git-freeze` when committed (exact commit + digest + fetch attestation); otherwise a plain digest artifact flagged `uncommitted: true` |

## Epistemic rules

The verdict on each `formal_kernel` attestation follows exactly three rules:

1. **No toolchain, or `--no-check`** → `inconclusive`, rationale naming the
   reason. Nothing is ever assumed to have passed.
2. **Kernel ran and reported errors** → `fails`, with the first errors quoted.
3. **Proof admitted by `sorry`** → `inconclusive`, rationale *"the proof is
   admitted by 'sorry': the kernel neither established nor refuted this
   statement"*, and `metadata.uses_sorry: true`. This is deliberately not
   `fails`: the kernel did not reject the statement, it was told not to check
   it. It is deliberately not `passes` either.
4. Otherwise → `passes`, naming the command that accepted it.

The claim's own `content.status` follows: `derived` only when the kernel
verified it, `conjectured` otherwise.

`sorry` detection uses the compiler's own `declaration uses 'sorry'` warnings
when a kernel ran, since those are authoritative; a textual scan covers the
no-kernel case.

## Known limits

- **Parsing is regular-expression based**, anchored on top-level declarations
  at column zero. Conventional Lean parses correctly; exotic layout may not.
  Every node keeps the verbatim source so nothing is lost to a mis-parse.
- **Dependencies are in-file only.** Cross-module resolution needs the
  compiler's environment, so imports produce no relations rather than guessed
  ones. Relations record `metadata.basis: "in-file name reference"`.
- **The check is per-file, not per-declaration.** A file with errors marks all
  of its non-admitted declarations `fails`; per-declaration granularity needs
  the Lean language server or `#print axioms`.
- **Axiom dependencies are not yet extracted.** `#print axioms <name>` is the
  rigorous way to learn what a proof truly rests on (including
  `Classical.choice` or a stray `sorryAx`) and is the highest-value next
  addition.

## Demo

`historical/erdos-straus-demo/lean/ErdosStraus.lean` formalizes the divisor-lifting lemma from the
Erdős–Straus demo corpus, with one proof deliberately left `sorry`. Importing
it against that corpus executes the corpus's own open task
`rstruct:task:formalize-core-lemmas`:

```powershell
python -m rstruct.cli lean-import .rstruct/rstruct.db --file historical/erdos-straus-demo/lean/ErdosStraus.lean --question rstruct:question:erdos-straus
```

Without a toolchain installed, every verdict is `inconclusive` — three because
no kernel ran, one additionally flagged as admitted by `sorry`. That is the
adapter behaving correctly: it reports what was established, which in that
environment is nothing.
