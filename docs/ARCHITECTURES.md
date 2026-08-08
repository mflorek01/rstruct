# Experimental architecture

## Design rule

The canonical scientific record is Git-native. Every substantive fact begins
in an anchored Markdown record, code file, configuration, raw result, analysis,
or release note. B and C are derived views. This prevents the atomic condition
from receiving privileged scientific information.

## Shared pipeline

```text
seeded graph generator -> common solver implementations -> raw JSONL runs
       -> statistical summaries -> anchored narrative records and releases
       -> A manifest
       -> B hybrid index
       -> C atomic objects (plus the same B index)
       -> isolated common agent interface -> symmetric anchor scoring
```

Shared code owns corpus parsing, source anchors, task schemas, retrieval limits,
measurement, answer validation, and scoring. A condition adapter owns only the
retrieval operations that distinguish that architecture.

## A — Git/narrative

A exposes the real repository tree, file metadata, stable anchors, release
manifests, and exact revisions. Its adapter supports path listing, bounded file
reads, conventional regular-expression/lexical search, and Git-style revision
lookup. It is intentionally competent: an agent can combine search and file
navigation instead of receiving a preselected context packet.

Construction cost is the time and bytes required to prepare the ordinary
research artifact and its anchor manifest. The scientific work itself is
reported separately from representation overhead.

## B — thin registry

B indexes every A document without changing its authority. Each registry row
records project, title, abstract/summary, domains, methods, aliases,
artifact class, source path, exact digest/revision, access, and full text.

Retrieval combines:

- field-aware lexical ranking;
- inverse-document-frequency weighted term similarity;
- alias/concept normalization for cross-terminology matches;
- character n-grams for terminology and spelling variation;
- metadata and revision/status filters; and
- related-document discovery through shared concepts and citations.

The implementation is deterministic and dependency-light so a frozen result is
portable. Optional production embedding backends may be evaluated later, but a
network model is not silently used during frozen scoring.

## C — atomic RSTRUCT

C includes B and adds typed objects extracted from the same anchors: claims,
assumptions, definitions, attempts, negative results, challenges, tasks,
attestations, scope, dependencies, lifecycle state, and supersession. Every
object carries `source_anchors`; generated text must be a quote or a mechanical
normalization of those sources. The equivalence checker rejects missing anchors
and unknown substantive values.

Extraction compute, object/relation counts, storage, validation failures,
manual corrections, and incremental update time are lifecycle metrics rather
than hidden setup work.

## B+ ablations

The benchmark can expose B with one or more optional fields:

- `negative`: failed/neutral attempts and the mechanism tested;
- `status`: current, superseded, retracted, exploratory, or confirmatory;
- `scope`: graph family, density, initialization, budget, metric, and revision;
- `challenge`: open methodological or evidential objections;
- `provenance`: exact source anchors and artifact digests;
- `dependency`: typed prerequisite/source links.

Progressive and leave-one-out ablations identify whether a few fields explain
most of C's benefit.

## Isolation

Each task payload contains one condition root, a condition-specific tool
allowlist, a retrieval budget, and no paths for the other representations or
gold answers. The harness validates resolved paths, creates a fresh process per
repetition, randomizes condition order from the preregistered seed, and stores
raw transcripts. Gold scoring accepts the same stable source-anchor vocabulary
for A, B, and C.

