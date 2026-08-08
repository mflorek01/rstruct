# Final report: what should RSTRUCT be?

## Executive decision

**Recommendation B: retain Git-native research as canonical and, if development continues, build only a thin discovery registry. Stop development of mandatory atomic RSTRUCT on the present evidence.**

This recommendation fires the preregistered B rule. On wide discovery, B improved agent F1 over A by **11.86 percentage points** (paired bootstrap 95% interval **1.87 to 21.82**). On deep continuity, however, B was **10.81 points worse** than A (interval -17.55 to -4.11). C improved deep F1 over B by only **2.84 points** (interval -2.92 to 8.75), below the 10-point C threshold and statistically inconclusive.

The practical architecture is therefore routed B: use ordinary repository navigation for deep work and the registry for cross-project discovery. Do not force deep research into registry results merely because an index exists.

## Answers to the eight decision questions

### 1. Does a global registry improve discovery over Git/GitHub-style research?

**Yes in this benchmark, with important generalization limits.** B's wide-task F1 was 0.528 versus 0.409; the +11.86-point paired interval excluded zero. B was especially helpful for negative-result retrieval (0.477 versus 0.000), but worse on exact duplicate-group retrieval and somewhat worse on cross-terminology retrieval. The result comes largely from controlled fixtures; the 29 real public repositories add realistic noise but are not gold-judged scientific claims.

### 2. Does the atomic graph improve understanding and continuation over B?

**Not enough to justify it.** C's deep F1 was 0.650 versus B's 0.621. The +2.84-point estimate is small and its interval crosses zero. A itself scored 0.729, outperforming both indexed conditions on deep tasks.

### 3. Which structured concepts create measurable value?

Full C improved contradiction resolution (F1 1.000 vs 0.828), provenance audit, research-history update, and research extension. It eliminated recorded stale anchors (0 vs B's 61). But these task-level differences do not isolate a field. The preregistered retrieval-only ablation found **status/supersession** was the best single field and added only about 0.55 deep-F1 points; negative, scope, challenge, provenance, and dependency alone did not improve that diagnostic. Because full C did not clear the B comparison, the conditional expensive LLM ablation gate did not fire.

### 4. Where does atomicity fail to justify overhead?

It added no wide-discovery benefit because C inherited B there, and it hurt current-state and scope-reconstruction F1 in the agent run through over-retrieval. Its gains were concentrated in a few task types with only five repetitions per task. This is not a robust basis for a universal atomic protocol.

### 5. What does each architecture cost?

All conditions copied the same 3,259,014-byte, 492-document corpus. A added no index. B added 4,315,674 bytes. C used 4,649,243 index bytes—333,569 incremental bytes for 170 objects and 455 relations. Deterministic extraction used zero model tokens and zero corrections, but that understates real lifecycle cost: the source record itself contains 191,977 bytes and 2,206 field assignments of machine-readable annotations whose authoring judgment was not independently timed.

Across 230 scored cells per condition, estimated API cost was $1.52 for A, $1.25 for B, and $1.28 for C using the recorded token counts and published snapshot pricing. B and C used fewer input tokens than A because their packets were slightly smaller; latency was dominated by the model call.

### 6. Does the answer change between wide discovery and deep continuation?

**Yes.** B wins the preregistered wide comparison, while A is best on deep aggregate F1. C recovers some B losses but not enough to match A or justify atomicity. Treating one architecture as mandatory across both regimes would discard this central result.

### 7. What should RSTRUCT become?

An open, machine-queryable registry of Git and other research sources: metadata, aliases, artifact classes, full text, revision digests, access information, semantic/concept retrieval, and related-project discovery. Canonical research should remain in repositories. Status/supersession may be tested as a small optional B+ field; the full atomic ontology should not be required.

### 8. Should development continue?

**Only as a limited thin-registry pilot.** Stop the full atomic program. Before several years of registry engineering, replicate wide discovery with another model family, more independently sourced real projects, verified full-text/code/Lean content rather than metadata alone, and a production semantic embedding backend. If the wide effect does not replicate, stop RSTRUCT entirely and use existing Git/search infrastructure.

## Max-Cut research result

The scientific artifact contains 126 seeded graphs, 4,032 real trials, eight policies, seven families, three splits, 170 anchored records, three releases, and about 80,000 note words. Under the candidate-move evaluation ceiling, `hybrid` was the best fixed held-out strategy at 0.99374599. The training selector chose `hybrid` for every family, so the adaptive policy collapsed to the fixed hybrid and achieved **exactly zero** paired held-out gain (interval [0.000000, 0.000000]). This is a prominent negative result: the tested family-label adaptivity added no value.

Spectral initialization was the second-best fixed strategy (0.97974478), while restart was worst (0.94476218). Hybrid was also the slowest median policy on the recorded machine; objective-evaluation and wall-clock views therefore differ. These findings are limited to the declared generators, 48–72 vertices, and the 1,200 candidate-evaluation ceiling; best-observed normalization is not an approximation ratio.

## Benchmark validity and limitations

- The corpus, tasks, gold, model snapshot, prompt, tools, limits, scorer, and randomization were frozen before the 690 scored cells.
- Five cold repetitions quantify model variance; only one model family was run.
- Every condition uses the same narrative anchors and output schema. A/B/C canonical corpora pass byte-equivalence and source-grounding audits.
- Two pre-agent diagnostic amendments are preserved. The v1→v1.1 amendment fixed C incorrectly overriding B on wide queries; v1.1→v1.2 added the executable model prompt/schema to the freeze. No LLM scores existed during either amendment.
- The scorer measures exact source-anchor selection, not full semantic truth. An extra relevant anchor can lower precision, while a cited sentence can still be wrong. The mechanically reported unsupported-claim proxy therefore should not be treated as a human factuality judgment.
- Controlled discovery fixtures provide reliable gold but limit ecological validity. Public repository records are real metadata, not reproduced research.
- Atomic annotations were generated alongside narrative notes. Exposing them to A/B makes equivalence conservative for C but shifts part of annotation cost into source preparation.
- Condition isolation uses fresh processes, condition-specific roots, and payload/tool allowlists, but it is not a hardened operating-system sandbox. The frozen agent obeyed the root contract; a malicious executable could violate it.

## Decision-rule application

The B rule fires: wide B−A is at least +10 points and its paired interval excludes zero; deep C−B is below +5 points and its interval includes zero. The C rule fails on effect size, uncertainty, and the presence of a much cheaper alternative. Recommendation: **B for discovery, Git-native A for deep continuity, no mandatory C.**

## Reproduce and inspect

Run `python -m rstruct.experiment.cli verify`, then inspect `benchmark/results/agent-scored.json`, `report/results-summary.json`, and the CSV tables/figures in this directory. The raw result hash is `56095f3a0d2288b23c41eb891fc9324cf181affc7608c62d1a52ccd5990bf215`.
