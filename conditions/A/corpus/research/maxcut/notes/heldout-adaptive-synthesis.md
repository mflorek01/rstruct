# Held-out adaptive-policy synthesis

<!-- rstruct-meta {"anchor": "maxcut:note:heldout-adaptive-synthesis", "challenge": "Family labels are supplied by the generator; deployment classification error is not measured.", "dependencies": ["maxcut:note:test-erdos_sparse-hybrid", "maxcut:note:test-erdos_dense-hybrid", "maxcut:note:test-random_regular-hybrid", "maxcut:note:test-noisy_bipartite-hybrid", "maxcut:note:test-geometric-hybrid", "maxcut:note:test-barbell-hybrid", "maxcut:note:test-scale_free-hybrid"], "failed_attempt": false, "finding": "confirmatory only if the paired interval excludes zero; best-observed normalization is descriptive, not an approximation-ratio claim", "object_kind": "claim", "phase": "confirmatory", "scope": "Held-out test graphs from the seven declared generators under the candidate-move budget.", "source_anchors": ["maxcut:note:heldout-adaptive-synthesis#finding", "maxcut:note:heldout-adaptive-synthesis#scope"], "status": "current", "supersedes": null} -->

## Selection rule {#method}

The adaptive policy was fixed using training data only: choose the strategy with the best mean normalized score separately for each declared graph family. No validation or test outcome changed the mapping. The frozen mapping is:

- `erdos_sparse` → `hybrid`
- `erdos_dense` → `hybrid`
- `random_regular` → `hybrid`
- `noisy_bipartite` → `hybrid`
- `geometric` → `hybrid`
- `barbell` → `hybrid`
- `scale_free` → `hybrid`

## Finding {#finding}

The held-out adaptive mean ratio to the best observed cut was 0.99374599; the best fixed policy was `hybrid` at 0.99374599. The paired mean cut difference was 0.000000 with graph-level bootstrap interval [0.000000, 0.000000]. confirmatory only if the paired interval excludes zero; best-observed normalization is descriptive, not an approximation-ratio claim

## Scope {#scope}

Held-out test graphs from the seven declared generators under the candidate-move budget. Family labels are supplied by the generator; deployment classification error is not measured. Selection among policies already evaluated is not a new solver run and does not establish superiority to methods outside this study.
