"""Build the Git-native research history from measured Max-Cut trials."""

from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
import sys
import time
from typing import Any

from .discovery import controlled_projects, render_discovery
from .maxcut import FAMILIES, STRATEGIES, generate_suite, graph_manifest, run_trials, summarize


MECHANISM = {
    "random_greedy": "random initialization followed by steepest improving single-vertex moves",
    "spectral_greedy": "a Laplacian-sign spectral initialization followed by the same steepest improvement",
    "tabu": "short-term move prohibition with aspiration, allowing non-improving transitions",
    "iterated": "local improvement interleaved with random perturbation kicks",
    "restart": "independent random restarts after local optima",
    "diversify": "near-best moves prioritized by low historical use and old recency",
    "age_tiebreak": "oldest-moved vertex selected when improving gains tie",
    "hybrid": "spectral initialization combined with tabu transitions and periodic perturbations",
}


def _json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _cell_anchor(split: str, family: str, strategy: str) -> str:
    return f"maxcut:note:{split}-{family}-{strategy}"


def _render_note(cell: dict[str, Any], previous: str | None) -> tuple[str, dict[str, Any]]:
    split, family, strategy = cell["split"], cell["family"], cell["strategy"]
    anchor = _cell_anchor(split, family, strategy)
    ratio = float(cell["mean_ratio_to_best_observed"])
    low, high = float(cell["bootstrap_95_low"]), float(cell["bootstrap_95_high"])
    phase = "exploratory" if split == "train" else "confirmatory" if split == "test" else "validation"
    if ratio >= 0.995:
        finding = f"{strategy} was competitive within this experiment on {family}: mean ratio to the best observed cut was {ratio:.4f}."
        verdict = "competitive"
    elif ratio < 0.97:
        finding = f"{strategy} underperformed within this experiment on {family}: mean ratio to the best observed cut was {ratio:.4f}."
        verdict = "negative"
    else:
        finding = f"{strategy} produced mixed evidence on {family}: mean ratio to the best observed cut was {ratio:.4f}."
        verdict = "mixed"
    challenge = (
        f"The bootstrap interval [{low:.4f}, {high:.4f}] describes run-level resampling, while repetitions on the same graph are dependent; "
        "the graph instance, not an algorithm run, is the proper unit for strong confirmatory inference."
    )
    scope = (
        f"Scope is limited to the {family} generator, the {split} split, unweighted undirected graphs with 48–72 vertices, "
        f"and an at-most 1200 candidate-move evaluation budget. It is not a claim about approximation ratio or all Max-Cut instances."
    )
    metadata = {
        "anchor": anchor,
        "object_kind": "attempt" if verdict == "negative" else "claim",
        "phase": phase,
        "status": verdict,
        "scope": scope,
        "finding": finding,
        "challenge": challenge,
        "source_anchors": [f"{anchor}#finding", f"{anchor}#scope", f"{anchor}#provenance"],
        "dependencies": ["maxcut:artifact:raw-runs", "maxcut:definition:budget"],
        "supersedes": previous,
        "failed_attempt": verdict == "negative",
        "family": family,
        "strategy": strategy,
    }
    text = (
        f"# {phase.title()}: {strategy} on {family}\n\n"
        f"<!-- rstruct-meta {json.dumps(metadata, sort_keys=True, ensure_ascii=False)} -->\n\n"
        f"## Research question {{#question}}\n\n"
        f"Under the shared objective-evaluation ceiling, does {MECHANISM[strategy]} help or hurt Max-Cut performance on the `{family}` family during the `{split}` phase? This record is one cell in a factorial comparison; it is not an isolated solver demonstration.\n\n"
        f"## Method {{#method}}\n\n"
        f"The cell contains {cell['runs']} independently seeded algorithm runs across {cell['graphs']} fixed graph instances. Every policy uses the same graph files and may spend at most 1200 candidate-move gain evaluations. Initialization and control overhead remain visible in wall-clock time rather than being disguised as objective evaluations. The response variable is cut size; the descriptive normalized value divides by the best cut observed on the same graph across the fixed policies and repetitions, not by an unknown optimum.\n\n"
        f"## Finding {{#finding}}\n\n{finding} The 95% run-resampling interval was [{low:.4f}, {high:.4f}], the mean cut fraction was {float(cell['mean_cut_fraction']):.4f}, and the mean number of candidate evaluations actually used was {float(cell['mean_candidate_evaluations']):.1f}. Machine-dependent timings are retained separately and do not affect this canonical finding.\n\n"
        f"## Scope {{#scope}}\n\n{scope}\n\n"
        f"## Reviewer challenge {{#challenge}}\n\n{challenge} Wall-clock measurements are ancillary and machine-specific. A policy that terminates early may use less than the ceiling, so both achieved cut and consumed evaluations must be retained. Multiple comparisons across families and policies also make isolated interval readings unsafe.\n\n"
        f"## Research-history update {{#history}}\n\n"
        + (f"This record supersedes `{previous}` for the same family-policy pair because it uses the later `{split}` split. Earlier evidence remains available and may legitimately differ.\n\n" if previous else "This is the first recorded phase for this family-policy pair. Later validation and held-out records may revise it.\n\n")
        + f"## Provenance {{#provenance}}\n\nSource rows are selected from `research/maxcut/raw/runs.jsonl` by split=`{split}`, family=`{family}`, and strategy=`{strategy}`. Graph seeds and edge digests are in `research/maxcut/instances/manifest.json`. Algorithm seeds, assignment digests, budgets, moves, restarts, kicks, cuts, and elapsed nanoseconds are stored per run. Summary values are regenerated by `rstruct.experiment.maxcut.summarize`.\n"
    )
    return text, metadata


def build_maxcut(root: Path, repetitions: int = 4, budget: int = 1200) -> dict[str, Any]:
    started = time.perf_counter()
    research = root / "research" / "maxcut"
    raw_dir, notes_dir = research / "raw", research / "notes"
    raw_dir.mkdir(parents=True, exist_ok=True)
    notes_dir.mkdir(parents=True, exist_ok=True)
    graphs = generate_suite()
    rows = run_trials(graphs, repetitions=repetitions, budget=budget)
    analysis = summarize(rows)
    timings = [{"graph_id": row["graph_id"], "strategy": row["strategy"], "algorithm_seed": row["algorithm_seed"], "elapsed_ns": row["elapsed_ns"]} for row in rows]
    scientific_rows = [{key: value for key, value in row.items() if key != "elapsed_ns"} for row in rows]
    _json(research / "instances" / "manifest.json", {"schema": "maxcut-instances/v1", "graphs": graph_manifest(graphs)})
    with (raw_dir / "runs.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in scientific_rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
    with (raw_dir / "timings.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in timings:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
    timing_summary = {
        "schema": "maxcut-ancillary-timings/v1",
        "warning": "Machine- and load-dependent; excluded from canonical scientific hashes and selection rules.",
        "median_elapsed_ns_by_strategy": {
            strategy: int(statistics.median(row["elapsed_ns"] for row in timings if row["strategy"] == strategy))
            for strategy in STRATEGIES
        },
    }
    _json(research / "analysis" / "timing-summary.json", timing_summary)
    _json(research / "analysis" / "summary.json", analysis)
    with (research / "analysis" / "cells.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(analysis["cells"][0]))
        writer.writeheader(); writer.writerows(analysis["cells"])

    notes: list[dict[str, Any]] = []
    previous_by_pair: dict[tuple[str, str], str] = {}
    split_order = {"train": 0, "validation": 1, "test": 2}
    for cell in sorted(analysis["cells"], key=lambda c: (split_order[c["split"]], c["family"], c["strategy"])):
        key = (cell["family"], cell["strategy"])
        text, metadata = _render_note(cell, previous_by_pair.get(key))
        path = notes_dir / f"{cell['split']}-{cell['family']}-{cell['strategy']}.md"
        path.write_text(text, encoding="utf-8")
        metadata["path"] = str(path.relative_to(root)).replace("\\", "/")
        notes.append(metadata)
        previous_by_pair[key] = metadata["anchor"]

    adaptive = analysis["adaptive"]
    synthesis_anchor = "maxcut:note:heldout-adaptive-synthesis"
    adaptive_text = (
        "# Held-out adaptive-policy synthesis\n\n"
        f"<!-- rstruct-meta {json.dumps({'anchor': synthesis_anchor, 'object_kind': 'claim', 'phase': 'confirmatory', 'status': 'current', 'finding': adaptive['interpretation'], 'scope': 'Held-out test graphs from the seven declared generators under the candidate-move budget.', 'challenge': 'Family labels are supplied by the generator; deployment classification error is not measured.', 'source_anchors': [synthesis_anchor + '#finding', synthesis_anchor + '#scope'], 'dependencies': [_cell_anchor('test', f, adaptive['training_choice'][f]) for f in FAMILIES], 'supersedes': None, 'failed_attempt': False}, sort_keys=True)} -->\n\n"
        "## Selection rule {#method}\n\nThe adaptive policy was fixed using training data only: choose the strategy with the best mean normalized score separately for each declared graph family. No validation or test outcome changed the mapping. The frozen mapping is:\n\n"
        + "\n".join(f"- `{family}` → `{adaptive['training_choice'][family]}`" for family in FAMILIES)
        + f"\n\n## Finding {{#finding}}\n\nThe held-out adaptive mean ratio to the best observed cut was {adaptive['test_mean_ratio_to_best_observed']}; the best fixed policy was `{adaptive['best_fixed_strategy']}` at {adaptive['best_fixed_test_mean_ratio']}. The paired mean cut difference was {adaptive['paired_mean_cut_difference']} with graph-level bootstrap interval [{adaptive['paired_bootstrap_95_low']}, {adaptive['paired_bootstrap_95_high']}]. {adaptive['interpretation']}\n\n"
        "## Scope {#scope}\n\nHeld-out test graphs from the seven declared generators under the candidate-move budget. Family labels are supplied by the generator; deployment classification error is not measured. Selection among policies already evaluated is not a new solver run and does not establish superiority to methods outside this study.\n"
    )
    (notes_dir / "heldout-adaptive-synthesis.md").write_text(adaptive_text, encoding="utf-8")
    notes.append({"anchor": synthesis_anchor, "path": "research/maxcut/notes/heldout-adaptive-synthesis.md", "object_kind": "claim", "phase": "confirmatory", "status": "current", "source_anchors": [synthesis_anchor + "#finding", synthesis_anchor + "#scope"], "dependencies": [_cell_anchor("test", f, adaptive["training_choice"][f]) for f in FAMILIES], "failed_attempt": False})

    releases = []
    for number, split in enumerate(("train", "validation", "test"), 1):
        included = [note["anchor"] for note in notes if note.get("phase") == ("exploratory" if split == "train" else "validation" if split == "validation" else "confirmatory")]
        if split == "test": included.append(synthesis_anchor)
        release = {
            "schema": "maxcut-research-release/v1",
            "release": number,
            "phase": split,
            "included_anchors": sorted(set(included)),
            "raw_runs_sha256": hashlib.sha256((raw_dir / "runs.jsonl").read_bytes()).hexdigest(),
            "analysis_sha256": hashlib.sha256((research / "analysis" / "summary.json").read_bytes()).hexdigest(),
        }
        _json(research / "releases" / f"release-{number:02d}-{split}.json", release)
        releases.append(release)

    config = {
        "schema": "maxcut-experiment-config/v1",
        "families": FAMILIES,
        "strategies": STRATEGIES,
        "splits": {"train": 8, "validation": 4, "test": 6},
        "algorithm_repetitions": repetitions,
        "budget_type": "candidate_move_evaluations",
        "budget": budget,
        "wall_clock_role": "ancillary observed cost; not the primary fairness constraint",
        "base_graph_seed": 104729,
        "software": {"python": sys.version.split()[0], "implementation": platform.python_implementation(), "platform": platform.platform()},
    }
    _json(research / "config" / "experiment.json", config)
    methodology_meta = {
        "anchor": "maxcut:methodology:reproduction",
        "object_kind": "definition",
        "phase": "preregistered",
        "status": "current",
        "finding": "The primary compute budget is candidate single-vertex move-gain evaluations, capped at 1200 per run.",
        "scope": "All eight fixed policies and every training, validation, and held-out graph instance.",
        "challenge": "Candidate evaluations equalize a central search operation but do not equalize spectral initialization or control overhead; elapsed time is therefore also retained.",
        "source_anchors": ["maxcut:methodology:reproduction#budget", "maxcut:methodology:reproduction#seeds", "maxcut:methodology:reproduction#artifacts"],
        "dependencies": [],
        "supersedes": None,
        "failed_attempt": False,
    }
    methodology = (
        "# Methodology and exact reproduction\n\n"
        f"<!-- rstruct-meta {json.dumps(methodology_meta, sort_keys=True)} -->\n\n"
        "## Compute normalization {#budget}\n\nThe primary compute budget is candidate single-vertex move-gain evaluations, capped at 1200 per run. All eight policies receive the same ceiling. Candidate evaluations equalize a central search operation but do not equalize spectral initialization or control overhead; elapsed time is therefore also retained. Wall-clock rankings are ancillary because they vary by machine and runtime.\n\n"
        "## Splits and seeds {#seeds}\n\nGraph generation starts from base seed 104729. Each family has eight training, four validation, and six held-out test instances. Algorithm repetition seeds are deterministic functions of graph seed, strategy index, and repetition index. Test rows are not consulted by the family-based adaptive selector, whose mapping is fixed on training rows.\n\n"
        "## Required artifacts {#artifacts}\n\nReproduction requires `config/experiment.json`, `instances/manifest.json`, `raw/runs.jsonl`, `analysis/summary.json`, the exact `rstruct.experiment.maxcut` source revision, and Python 3.11 or later. The graph manifest records edge digests; every run records graph seed, algorithm seed, assignment digest, consumed evaluations, moves, restarts, kicks, cut, edge count, and elapsed nanoseconds. Run `python -m rstruct.experiment.cli build` from the repository root and compare frozen hashes with `python -m rstruct.experiment.cli verify`.\n\n"
        "## Statistical limits {#limits}\n\nBootstrap intervals in cell notes resample runs and are descriptive. Strong confirmatory comparisons use graph-level paired differences because repetitions on one graph are dependent. Best-observed normalization is not an approximation ratio, and multiple comparisons are not converted into universal solver claims.\n"
    )
    (research / "METHODOLOGY.md").write_text(methodology, encoding="utf-8")
    notes.append({**methodology_meta, "path": "research/maxcut/METHODOLOGY.md"})
    readme = (
        "# Autonomous Max-Cut heuristic research artifact\n\n"
        "This directory is generated from real solver executions. It compares eight heuristic policies on seven graph families using fixed training, validation, and held-out test instances. It is research infrastructure evidence, not a claim of state-of-the-art optimization performance.\n\n"
        f"- Graph instances: {len(graphs)} (regenerated exactly from recorded seeds)\n"
        f"- Individual runs: {len(rows)}\n"
        f"- Anchored research notes: {len(notes)}\n"
        f"- Research releases: {len(releases)}\n"
        "- Primary fairness budget: candidate single-vertex move evaluations\n"
        "- Wall-clock: recorded as ancillary machine-dependent cost\n\n"
        "The raw record preserves negative and mixed results. Training conclusions are exploratory, validation records can supersede them, and only test records are labeled confirmatory. Every note states its graph-family, split, budget, metric, provenance, and reviewer challenge.\n"
    )
    (research / "README.md").write_text(readme, encoding="utf-8")
    log_lines = ["# Research log", "", "Generated chronological index; the linked notes are the substantive record.", ""]
    for note in notes:
        log_lines.append(f"- `{note['anchor']}` — [{Path(note['path']).stem}]({Path(note['path']).relative_to('research/maxcut').as_posix()}) ({note.get('phase')}, {note.get('status')})")
    (research / "RESEARCH-LOG.md").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    return {
        "graphs": len(graphs), "runs": len(rows), "notes": len(notes), "releases": len(releases),
        "elapsed_seconds": f"{time.perf_counter() - started:.6f}",
        "raw_bytes": (raw_dir / "runs.jsonl").stat().st_size,
    }


def build_discovery(root: Path) -> dict[str, Any]:
    public_path = root / "discovery" / "sources" / "public-projects.json"
    if public_path.exists():
        public = json.loads(public_path.read_text(encoding="utf-8")).get("projects", [])
    else:
        public = []
    controlled = controlled_projects()
    paths = render_discovery(controlled, public, root / "discovery")
    readme = (
        "# Multi-project discovery corpus\n\n"
        f"This frozen corpus contains {len(controlled)} controlled benchmark projects and {len(public)} real public GitHub repository metadata records. Controlled records are explicitly labeled synthetic fixtures and provide mechanically reliable relevance, synonym, duplicate, revision, negative-result, formal-artifact, and dependency gold. Public records add realistic names, descriptions, languages, licenses, and terminology; their scientific claims are not treated as verified.\n\n"
        "Popularity is neither stored nor scored. Relevant controlled fixtures include obscure items by construction, while decoys overlap lexically with cuts, partitions, graphs, and optimization.\n"
    )
    (root / "discovery" / "README.md").write_text(readme, encoding="utf-8")
    return {"controlled": len(controlled), "public": len(public), "documents": len(paths)}


def clean_generated(root: Path) -> None:
    for relative in ("research/maxcut", "discovery/projects", "discovery/manifest.json", "conditions"):
        path = root / relative
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
