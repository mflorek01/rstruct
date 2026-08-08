# Methodology and exact reproduction

<!-- rstruct-meta {"anchor": "maxcut:methodology:reproduction", "challenge": "Candidate evaluations equalize a central search operation but do not equalize spectral initialization or control overhead; elapsed time is therefore also retained.", "dependencies": [], "failed_attempt": false, "finding": "The primary compute budget is candidate single-vertex move-gain evaluations, capped at 1200 per run.", "object_kind": "definition", "phase": "preregistered", "scope": "All eight fixed policies and every training, validation, and held-out graph instance.", "source_anchors": ["maxcut:methodology:reproduction#budget", "maxcut:methodology:reproduction#seeds", "maxcut:methodology:reproduction#artifacts"], "status": "current", "supersedes": null} -->

## Compute normalization {#budget}

The primary compute budget is candidate single-vertex move-gain evaluations, capped at 1200 per run. All eight policies receive the same ceiling. Candidate evaluations equalize a central search operation but do not equalize spectral initialization or control overhead; elapsed time is therefore also retained. Wall-clock rankings are ancillary because they vary by machine and runtime.

## Splits and seeds {#seeds}

Graph generation starts from base seed 104729. Each family has eight training, four validation, and six held-out test instances. Algorithm repetition seeds are deterministic functions of graph seed, strategy index, and repetition index. Test rows are not consulted by the family-based adaptive selector, whose mapping is fixed on training rows.

## Required artifacts {#artifacts}

Reproduction requires `config/experiment.json`, `instances/manifest.json`, `raw/runs.jsonl`, `analysis/summary.json`, the exact `rstruct.experiment.maxcut` source revision, and Python 3.11 or later. The graph manifest records edge digests; every run records graph seed, algorithm seed, assignment digest, consumed evaluations, moves, restarts, kicks, cut, edge count, and elapsed nanoseconds. Run `python -m rstruct.experiment.cli build` from the repository root and compare frozen hashes with `python -m rstruct.experiment.cli verify`.

## Statistical limits {#limits}

Bootstrap intervals in cell notes resample runs and are descriptive. Strong confirmatory comparisons use graph-level paired differences because repetitions on one graph are dependent. Best-observed normalization is not an approximation ratio, and multiple comparisons are not converted into universal solver claims.
