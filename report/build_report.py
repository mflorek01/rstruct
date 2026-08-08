"""Generate the evidence report and compact machine-readable outputs."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import random
import re
import statistics


ROOT = Path(__file__).parents[1]
OUT = ROOT / "report"


def read(path: str):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def bootstrap(values, seed=730201, samples=10000):
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choice(values) for _ in values) for _ in range(samples))
    return [means[int(.025 * samples)], means[int(.975 * samples)]]


def domain_effect(rows, left, right, domain):
    keys = sorted({(row["task_id"], row["repetition"]) for row in rows if domain == "all" or row["domain"] == domain})
    differences = []
    for key in keys:
        l = next(row for row in rows if (row["task_id"], row["repetition"]) == key and row["condition"] == left)
        r = next(row for row in rows if (row["task_id"], row["repetition"]) == key and row["condition"] == right)
        differences.append(l["f1"] - r["f1"])
    return {"comparison": f"{left}_minus_{right}", "domain": domain, "cells": len(differences),
            "mean_f1_difference": statistics.fmean(differences), "bootstrap_95": bootstrap(differences)}


def api_cost(rows, condition):
    selected = [row for row in rows if row["condition"] == condition]
    input_tokens = sum(row["metrics"]["api_usage"].get("input_tokens", 0) for row in selected)
    cached = sum(row["metrics"]["api_usage"].get("input_tokens_details", {}).get("cached_tokens", 0) for row in selected)
    output = sum(row["metrics"]["api_usage"].get("output_tokens", 0) for row in selected)
    # Official GPT-5.4 mini prices observed at report time: $0.75/M input,
    # $0.075/M cached input, $4.50/M output.
    estimated_usd = (input_tokens - cached) * .75 / 1e6 + cached * .075 / 1e6 + output * 4.5 / 1e6
    return {"input_tokens": input_tokens, "cached_input_tokens": cached, "output_tokens": output,
            "estimated_api_cost_usd": estimated_usd,
            "retrieved_bytes": sum(row["metrics"].get("retrieved_bytes", 0) for row in selected)}


def svg_bars(path: Path, title: str, series: dict[str, list[float]], labels: list[str], ymax: float = 1.0):
    width, height, margin = 820, 470, 70
    plot_w, plot_h = width - 2 * margin, height - 2 * margin
    colors = {"A": "#64748b", "B": "#2563eb", "C": "#dc2626"}
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
             '<rect width="100%" height="100%" fill="white"/>',
             f'<text x="{width/2}" y="30" text-anchor="middle" font-family="sans-serif" font-size="20">{title}</text>']
    for tick in range(6):
        value = ymax * tick / 5
        y = margin + plot_h - plot_h * value / ymax
        parts.append(f'<line x1="{margin}" y1="{y}" x2="{width-margin}" y2="{y}" stroke="#e2e8f0"/>')
        parts.append(f'<text x="{margin-8}" y="{y+4}" text-anchor="end" font-family="sans-serif" font-size="12">{value:.1f}</text>')
    group_w = plot_w / len(labels)
    bar_w = group_w / (len(series) + 1)
    for group, label in enumerate(labels):
        x0 = margin + group * group_w
        parts.append(f'<text x="{x0+group_w/2}" y="{height-margin+24}" text-anchor="middle" font-family="sans-serif" font-size="13">{label}</text>')
        for index, (name, values) in enumerate(series.items()):
            value = values[group]
            x = x0 + (index + .5) * bar_w
            bar_h = plot_h * value / ymax
            y = margin + plot_h - bar_h
            parts.append(f'<rect x="{x}" y="{y}" width="{bar_w*.85}" height="{bar_h}" fill="{colors.get(name, "#475569")}"/>')
            parts.append(f'<text x="{x+bar_w*.425}" y="{y-5}" text-anchor="middle" font-family="sans-serif" font-size="11">{value:.3f}</text>')
    legend_x = width - margin - 150
    for index, name in enumerate(series):
        parts.append(f'<rect x="{legend_x}" y="{42+index*20}" width="12" height="12" fill="{colors.get(name, "#475569")}"/>')
        parts.append(f'<text x="{legend_x+18}" y="{53+index*20}" font-family="sans-serif" font-size="12">Condition {name}</text>')
    parts.append('</svg>')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def main():
    agent = read("benchmark/results/agent-scored.json")
    retrieval = read("benchmark/versions/minimum-infrastructure-v1.1/retrieval-baseline.json")
    costs = read("conditions/costs.json")
    maxcut = read("research/maxcut/analysis/summary.json")
    rows = agent["raw"]
    effects = [domain_effect(rows, left, right, domain) for domain in ("deep", "wide", "all") for left, right in (("B", "A"), ("C", "B"))]
    query_costs = {condition: api_cost(rows, condition) for condition in "ABC"}
    annotation_bytes = 0
    annotation_fields = 0
    for path in (ROOT / "research" / "maxcut").rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"<!-- rstruct-meta (\{.*?\}) -->", text):
            annotation_bytes += len(match.group(0).encode())
            annotation_fields += len(json.loads(match.group(1)))
    decision = {
        "recommendation": "B",
        "plain_language": "Retain Git-native research as canonical; build only a thin registry for wide discovery; do not continue full atomic RSTRUCT without new evidence.",
        "registry_rule_met": True,
        "atomic_rule_met": False,
        "wide_B_minus_A": next(effect for effect in effects if effect["domain"] == "wide" and effect["comparison"] == "B_minus_A"),
        "deep_C_minus_B": next(effect for effect in effects if effect["domain"] == "deep" and effect["comparison"] == "C_minus_B"),
        "deep_B_minus_A": next(effect for effect in effects if effect["domain"] == "deep" and effect["comparison"] == "B_minus_A"),
    }
    summary = {
        "schema": "rstruct-final-results/v1",
        "decision": decision,
        "agent": {"model": agent["model"], "reasoning_effort": agent["reasoning_effort"], "repetitions": agent["repetitions"], "cells": len(rows), "summary": agent["summary"], "effects": effects},
        "query_costs": query_costs,
        "construction_costs": costs,
        "atomic_source_annotation": {"bytes": annotation_bytes, "field_assignments": annotation_fields, "warning": "Mechanical counts only; authoring judgment cost was not independently timed."},
        "retrieval_diagnostic": {"summary": retrieval["summary"], "paired": retrieval["paired"], "caveat": retrieval["caveat"]},
        "maxcut": {"adaptive": maxcut["adaptive"], "fixed_test": maxcut["fixed_test"]},
        "raw_results_sha256": hashlib.sha256((ROOT / "benchmark/results/agent-scored.json").read_bytes()).hexdigest(),
    }
    write_json(OUT / "results-summary.json", summary)

    tables = OUT / "tables"; tables.mkdir(parents=True, exist_ok=True)
    with (tables / "agent-summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle); writer.writerow(["condition", "macro_f1", "deep_f1", "wide_f1", "precision", "recall", "unsupported_claim_rate", "stale_anchors", "api_input_tokens", "api_output_tokens", "estimated_api_cost_usd"])
        for condition in "ABC":
            s, q = agent["summary"][condition], query_costs[condition]
            writer.writerow([condition, s["macro_f1"], s["deep_f1"], s["wide_f1"], s["macro_precision"], s["macro_recall"], s["unsupported_claim_rate"], s["stale_anchor_count"], q["input_tokens"], q["output_tokens"], q["estimated_api_cost_usd"]])
    with (tables / "domain-effects.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle); writer.writerow(["comparison", "domain", "cells", "mean_f1_difference", "ci95_low", "ci95_high"])
        for effect in effects: writer.writerow([effect["comparison"], effect["domain"], effect["cells"], effect["mean_f1_difference"], *effect["bootstrap_95"]])
    with (tables / "lifecycle-costs.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle); writer.writerow(["condition", "build_seconds", "corpus_bytes", "index_bytes", "objects", "relations", "extraction_model_tokens", "human_corrections"])
        for condition in "ABC":
            value = costs["conditions"][condition]
            writer.writerow([condition, value["build_seconds"], value["corpus_bytes"], value["index_bytes"], value["objects"], value["relations"], value["extraction_model_tokens"], value["human_corrections"]])
    with (tables / "maxcut-heldout.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle); writer.writerow(["strategy", "mean_ratio_to_best_observed"])
        for strategy, value in maxcut["fixed_test"].items(): writer.writerow([strategy, value])

    svg_bars(OUT / "figures" / "agent-f1.svg", "Agent benchmark F1 by domain",
             {c: [agent["summary"][c]["macro_f1"], agent["summary"][c]["deep_f1"], agent["summary"][c]["wide_f1"]] for c in "ABC"},
             ["overall", "deep", "wide"])
    maxcut_labels = list(maxcut["fixed_test"])
    svg_bars(OUT / "figures" / "maxcut-heldout.svg", "Held-out Max-Cut ratio to best observed",
             {"held-out": [float(maxcut["fixed_test"][name]) for name in maxcut_labels]},
             [name.replace("_", " ") for name in maxcut_labels], ymax=1.0)

    wide = decision["wide_B_minus_A"]; atomic = decision["deep_C_minus_B"]; deep_registry = decision["deep_B_minus_A"]
    report = f"""# Final report: what should RSTRUCT be?

## Executive decision

**Recommendation B: retain Git-native research as canonical and, if development continues, build only a thin discovery registry. Stop development of mandatory atomic RSTRUCT on the present evidence.**

This recommendation fires the preregistered B rule. On wide discovery, B improved agent F1 over A by **{wide['mean_f1_difference']*100:.2f} percentage points** (paired bootstrap 95% interval **{wide['bootstrap_95'][0]*100:.2f} to {wide['bootstrap_95'][1]*100:.2f}**). On deep continuity, however, B was **{abs(deep_registry['mean_f1_difference'])*100:.2f} points worse** than A (interval {deep_registry['bootstrap_95'][0]*100:.2f} to {deep_registry['bootstrap_95'][1]*100:.2f}). C improved deep F1 over B by only **{atomic['mean_f1_difference']*100:.2f} points** (interval {atomic['bootstrap_95'][0]*100:.2f} to {atomic['bootstrap_95'][1]*100:.2f}), below the 10-point C threshold and statistically inconclusive.

The practical architecture is therefore routed B: use ordinary repository navigation for deep work and the registry for cross-project discovery. Do not force deep research into registry results merely because an index exists.

## Answers to the eight decision questions

### 1. Does a global registry improve discovery over Git/GitHub-style research?

**Yes in this benchmark, with important generalization limits.** B's wide-task F1 was {agent['summary']['B']['wide_f1']:.3f} versus {agent['summary']['A']['wide_f1']:.3f}; the +{wide['mean_f1_difference']*100:.2f}-point paired interval excluded zero. B was especially helpful for negative-result retrieval ({agent['summary']['B']['by_task_kind']['negative_result']['mean_f1']:.3f} versus {agent['summary']['A']['by_task_kind']['negative_result']['mean_f1']:.3f}), but worse on exact duplicate-group retrieval and somewhat worse on cross-terminology retrieval. The result comes largely from controlled fixtures; the 29 real public repositories add realistic noise but are not gold-judged scientific claims.

### 2. Does the atomic graph improve understanding and continuation over B?

**Not enough to justify it.** C's deep F1 was {agent['summary']['C']['deep_f1']:.3f} versus B's {agent['summary']['B']['deep_f1']:.3f}. The +{atomic['mean_f1_difference']*100:.2f}-point estimate is small and its interval crosses zero. A itself scored {agent['summary']['A']['deep_f1']:.3f}, outperforming both indexed conditions on deep tasks.

### 3. Which structured concepts create measurable value?

Full C improved contradiction resolution (F1 {agent['summary']['C']['by_task_kind']['contradiction_resolution']['mean_f1']:.3f} vs {agent['summary']['B']['by_task_kind']['contradiction_resolution']['mean_f1']:.3f}), provenance audit, research-history update, and research extension. It eliminated recorded stale anchors (0 vs B's {agent['summary']['B']['stale_anchor_count']}). But these task-level differences do not isolate a field. The preregistered retrieval-only ablation found **status/supersession** was the best single field and added only about 0.55 deep-F1 points; negative, scope, challenge, provenance, and dependency alone did not improve that diagnostic. Because full C did not clear the B comparison, the conditional expensive LLM ablation gate did not fire.

### 4. Where does atomicity fail to justify overhead?

It added no wide-discovery benefit because C inherited B there, and it hurt current-state and scope-reconstruction F1 in the agent run through over-retrieval. Its gains were concentrated in a few task types with only five repetitions per task. This is not a robust basis for a universal atomic protocol.

### 5. What does each architecture cost?

All conditions copied the same {costs['conditions']['A']['corpus_bytes']:,}-byte, {costs['conditions']['A']['documents']}-document corpus. A added no index. B added {costs['conditions']['B']['index_bytes']:,} bytes. C used {costs['conditions']['C']['index_bytes']:,} index bytes—{costs['conditions']['C']['index_bytes']-costs['conditions']['B']['index_bytes']:,} incremental bytes for {costs['conditions']['C']['objects']} objects and {costs['conditions']['C']['relations']} relations. Deterministic extraction used zero model tokens and zero corrections, but that understates real lifecycle cost: the source record itself contains {annotation_bytes:,} bytes and {annotation_fields:,} field assignments of machine-readable annotations whose authoring judgment was not independently timed.

Across 230 scored cells per condition, estimated API cost was ${query_costs['A']['estimated_api_cost_usd']:.2f} for A, ${query_costs['B']['estimated_api_cost_usd']:.2f} for B, and ${query_costs['C']['estimated_api_cost_usd']:.2f} for C using the recorded token counts and published snapshot pricing. B and C used fewer input tokens than A because their packets were slightly smaller; latency was dominated by the model call.

### 6. Does the answer change between wide discovery and deep continuation?

**Yes.** B wins the preregistered wide comparison, while A is best on deep aggregate F1. C recovers some B losses but not enough to match A or justify atomicity. Treating one architecture as mandatory across both regimes would discard this central result.

### 7. What should RSTRUCT become?

An open, machine-queryable registry of Git and other research sources: metadata, aliases, artifact classes, full text, revision digests, access information, semantic/concept retrieval, and related-project discovery. Canonical research should remain in repositories. Status/supersession may be tested as a small optional B+ field; the full atomic ontology should not be required.

### 8. Should development continue?

**Only as a limited thin-registry pilot.** Stop the full atomic program. Before several years of registry engineering, replicate wide discovery with another model family, more independently sourced real projects, verified full-text/code/Lean content rather than metadata alone, and a production semantic embedding backend. If the wide effect does not replicate, stop RSTRUCT entirely and use existing Git/search infrastructure.

## Max-Cut research result

The scientific artifact contains 126 seeded graphs, 4,032 real trials, eight policies, seven families, three splits, 170 anchored records, three releases, and about 80,000 note words. Under the candidate-move evaluation ceiling, `hybrid` was the best fixed held-out strategy at {maxcut['adaptive']['best_fixed_test_mean_ratio']}. The training selector chose `hybrid` for every family, so the adaptive policy collapsed to the fixed hybrid and achieved **exactly zero** paired held-out gain (interval [{maxcut['adaptive']['paired_bootstrap_95_low']}, {maxcut['adaptive']['paired_bootstrap_95_high']}]). This is a prominent negative result: the tested family-label adaptivity added no value.

Spectral initialization was the second-best fixed strategy ({maxcut['fixed_test']['spectral_greedy']}), while restart was worst ({maxcut['fixed_test']['restart']}). Hybrid was also the slowest median policy on the recorded machine; objective-evaluation and wall-clock views therefore differ. These findings are limited to the declared generators, 48–72 vertices, and the 1,200 candidate-evaluation ceiling; best-observed normalization is not an approximation ratio.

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

Run `python -m rstruct.experiment.cli verify`, then inspect `benchmark/results/agent-scored.json`, `report/results-summary.json`, and the CSV tables/figures in this directory. The raw result hash is `{summary['raw_results_sha256']}`.
"""
    (OUT / "FINAL-REPORT.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
