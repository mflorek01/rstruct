# Preregistration: minimum infrastructure for AI research coordination

Status: **design committed before any final-condition agent scores**

The machine-readable companion is `benchmark/preregistered.json`. Corpus and
gold hashes are written by `rstruct-experiment freeze`; scored runs refuse
changed inputs.

## Hypotheses

- H1: B materially improves wide discovery over A, especially for synonyms,
  obscure projects, negative results, and current-version selection.
- H2: C materially improves deep continuity over B for unresolved challenges,
  exact scope, failed-attempt avoidance, contradictions, and supersession.
- H3: B plus a subset of negative/status/scope/challenge/provenance fields
  captures at least 80% of any C-over-B quality gain at materially lower cost.
- H4: C's advantage, if any, is larger for deep continuity than wide discovery.

The earlier 492-token benchmark is not used to set effect sizes. Its observation
about challenge and scope retrieval defines H2 but receives no privileged task
weight.

## Frozen experimental factors

- Conditions: A, B, C, and preregistered B+ ablations.
- Task families: current-state reconstruction, failed-attempt avoidance,
  contradiction resolution, scope reconstruction, experimental planning,
  provenance audit, release update, reproduction, research extension, and wide
  discovery.
- Model: one identical external-agent command across conditions; exact command,
  model identifier, provider revision, and decoding settings stored with run.
- Repetitions: 5 independent cold runs per task/condition/model. A second model
  family is a labeled replication, not pooled silently.
- Condition order: randomized per task/repetition with PCG-independent Python
  RNG seed `730201` recorded in the run plan.
- Limits: 20 retrieval calls, 120,000 retrieved bytes, and 24,000 estimated
  retrieved tokens per task unless a task declares a smaller limit.
- Leakage control: new process per cell; adapter path allowlist; gold omitted;
  no other-condition roots; transcripts retained.
- Output: the single schema in `docs/AGENT-INTERFACE.md`.

## Gold and scoring

Gold facts are stable narrative source anchors. The same anchor sets and the
same matching function score A, B, C, and B+. Task authors do not use atomic IDs
as gold. Mechanically defined tasks are preferred; interpretive rubrics and
review decisions are stored before unblinding condition labels.

Primary quality is the macro-average of anchor precision, anchor recall, scope
accuracy, current-state accuracy, contradiction classification, and unsupported
claim rate. Discovery additionally measures project recall/precision,
cross-terminology and obscure-result recall, duplicate avoidance, and calls to
first useful result. Planning/extension rubrics are blinded to condition.

Query cost includes bytes, estimated/model-reported tokens, calls, and latency.
Lifecycle cost includes build/update seconds, bytes, extraction tokens/compute,
objects, relations, corrections, and equivalence errors.

## Analysis

Report every cell and repetition. Use paired task/repetition differences,
bootstrap 95% confidence intervals, medians with dispersion for costs, and
family-specific results. Do not call a single run or a confidence interval
crossing zero strong evidence. Report stale contamination and repeated failed
approaches as counts as well as rates.

Retrieval-only baselines are harness diagnostics, not LLM evidence. They may be
run before agent scoring to validate task solvability, but final prompts,
limits, gold, and indexes are not tuned against held-out condition scores.

## Decision rules

Use both statistical uncertainty and practical thresholds:

- Choose **A / stop** if neither B nor C improves its primary target domain by
  at least 10 percentage points with a paired 95% interval excluding zero, or
  if gains require more than 2x total lifecycle cost without a compensating
  reduction in repeated work.
- Choose **B** if B improves wide discovery by at least 10 points with the
  interval excluding zero, while C improves deep continuity over B by less
  than 5 points or its interval includes zero.
- Choose **B+** if C improves B by at least 5 points and an ablation retains at
  least 80% of that gain with at most 40% of C's incremental lifecycle cost.
- Choose **C** only if it improves B by at least 10 points in deep continuity,
  at least 5 points overall, both paired intervals exclude zero, no B+ variant
  retains 80% of the gain, and its lifecycle cost remains below 2x B or is
  offset by a measured reduction in duplicated research work.

If no rule fires, recommend more evidence rather than selecting the largest
point estimate. Report wide and deep recommendations separately when they
differ.

## Freeze and amendment policy

After `freeze`, any change to corpus, tasks, gold, scoring, prompts, model,
tools, limits, or randomization creates a new benchmark version. Amendments
must state the reason without viewing final-condition scores. The old frozen
manifest and raw results remain immutable.

### Pre-agent amendment v1.1

The frozen v1 retrieval-only diagnostic exposed a code-level composition error:
C applied Max-Cut atomic ranking bonuses to wide-discovery tasks even though the
atomic layer contained no discovery objects. That made C weaker than the B it
was supposed to include. No LLM/agent scores existed. The v1 freeze and raw
diagnostic are preserved under `benchmark/versions/minimum-infrastructure-v1/`.
Version 1.1 changes only adapter composition (wide C inherits B; typed ranking
is available on deep tasks) and adds the retrieval, scorer, generator, and CLI
source files to the frozen hash set. Tasks, gold, limits, and decision rules are
unchanged.

Version 1.2, still before any LLM scores, freezes the executable agent prompt,
JSON schema, and exact `gpt-5.4-mini-2026-03-17` snapshot at low reasoning
effort. The v1.1 freeze and diagnostic are preserved under
`benchmark/versions/minimum-infrastructure-v1.1/`. This final pre-agent
amendment changes no corpus, task, gold, retrieval, scoring, limit, or decision
rule.
