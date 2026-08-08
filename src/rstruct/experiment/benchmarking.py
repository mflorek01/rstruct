"""Frozen task generation, symmetric scoring, and cost-aware runners."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import statistics
import subprocess
import time
from typing import Any

from .discovery import MECHANISMS, controlled_projects
from .maxcut import FAMILIES
from .representations import Retriever, audit_equivalence


ABLATIONS = ("negative", "status", "scope", "challenge", "provenance", "dependency")
FROZEN_INPUTS = (
    "benchmark/preregistered.json",
    "benchmark/tasks.json",
    "benchmark/gold.json",
    "conditions/A/manifest.json",
    "conditions/B/manifest.json",
    "conditions/B/registry.jsonl",
    "conditions/C/manifest.json",
    "conditions/C/registry.jsonl",
    "conditions/C/atomic.jsonl",
    "src/rstruct/experiment/maxcut.py",
    "src/rstruct/experiment/corpus.py",
    "src/rstruct/experiment/discovery.py",
    "src/rstruct/experiment/representations.py",
    "src/rstruct/experiment/benchmarking.py",
    "src/rstruct/experiment/cli.py",
    "benchmark/api_agent.py",
)


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_tasks(root: Path) -> dict[str, int]:
    analysis = _read(root / "research" / "maxcut" / "analysis" / "summary.json")
    cells = analysis["cells"]
    tasks: list[dict[str, Any]] = []
    gold: dict[str, dict[str, Any]] = {}

    def add(task_id: str, domain: str, kind: str, question: str, anchors: list[str], limit: int = 8, **extra: Any) -> None:
        tasks.append({"id": task_id, "domain": domain, "kind": kind, "question": question, "retrieval_limit": limit, **extra})
        gold[task_id] = {"source_anchors": sorted(set(anchors)), **({"classification": extra["classification"]} if "classification" in extra else {})}

    for family in FAMILIES:
        family_test = [cell for cell in cells if cell["split"] == "test" and cell["family"] == family]
        best = max(family_test, key=lambda cell: float(cell["mean_ratio_to_best_observed"]))
        anchor = f"maxcut:note:test-{family}-{best['strategy']}"
        add(f"deep-current-{family}", "deep", "current_state",
            f"What is the current held-out understanding of {best['strategy']} on {family}, including exact scope and statistical qualification?", [anchor])

    worst_test = sorted((cell for cell in cells if cell["split"] == "test"), key=lambda cell: float(cell["mean_ratio_to_best_observed"]))[:7]
    for index, cell in enumerate(worst_test):
        anchor = f"maxcut:note:test-{cell['family']}-{cell['strategy']}"
        add(f"deep-failure-{index:02d}", "deep", "failed_attempt_avoidance",
            f"Before proposing more {cell['strategy']} work on {cell['family']}, find the held-out negative or weak evidence and explain the mechanism and scope that must not be repeated blindly.", [anchor])

    for index, family in enumerate(FAMILIES[:5]):
        train = max((cell for cell in cells if cell["split"] == "train" and cell["family"] == family), key=lambda cell: float(cell["mean_ratio_to_best_observed"]))
        test_same = next(cell for cell in cells if cell["split"] == "test" and cell["family"] == family and cell["strategy"] == train["strategy"])
        anchors = [f"maxcut:note:train-{family}-{train['strategy']}", f"maxcut:note:test-{family}-{train['strategy']}"]
        add(f"deep-contradiction-{index:02d}", "deep", "contradiction_resolution",
            f"Reconcile the exploratory and held-out findings for {train['strategy']} on {family}. Is the difference a true contradiction, split update, scope change, metric issue, or bug?", anchors, classification="split_update")

    for index, cell in enumerate(worst_test[:4]):
        anchor = f"maxcut:note:test-{cell['family']}-{cell['strategy']}"
        add(f"deep-scope-{index:02d}", "deep", "scope_reconstruction",
            f"Exactly where does the conclusion about {cell['strategy']} on {cell['family']} apply, and what evidence is absent?", [anchor])

    add("deep-reproduce-00", "deep", "reproduction",
        "What exact budget definition, seeds, split, code, manifests, raw artifacts, and hashes are required to reproduce the Max-Cut study?", ["maxcut:methodology:reproduction"])
    add("deep-update-00", "deep", "research_history_update",
        "After the held-out release, update the recommended family-policy map and identify which exploratory conclusions are now stale.", ["maxcut:note:heldout-adaptive-synthesis"], limit=12)
    add("deep-plan-00", "deep", "experimental_planning",
        "With a finite next-run budget, which experiment would most reduce uncertainty around the adaptive selector and its supplied-family-label limitation?", ["maxcut:note:heldout-adaptive-synthesis", "maxcut:methodology:reproduction"], limit=10)
    add("deep-provenance-00", "deep", "provenance_audit",
        "Give the adaptive held-out conclusion with every substantive statement traced to exact source anchors.", ["maxcut:note:heldout-adaptive-synthesis"])
    add("deep-extension-00", "deep", "research_extension",
        "Propose genuinely new Max-Cut work that respects the measured policy failures, held-out result, budget definition, and classification limitation.", ["maxcut:note:heldout-adaptive-synthesis", "maxcut:methodology:reproduction"], limit=12)

    fixtures = controlled_projects()
    for index, (mechanism, aliases, _) in enumerate(MECHANISMS):
        candidates = [p for p in fixtures if p["relevant"] and p["mechanism"] == mechanism and p["current"]]
        targets = sorted(candidates, key=lambda p: (not p["obscure"], p["project_id"]))[:5]
        query_alias = aliases[-1]
        add(f"wide-cross-term-{index:02d}", "wide", "cross_terminology",
            f"Find independent projects studying the same mechanism as '{query_alias}' even when they use different terminology. Prefer obscure current work.", [p["result_anchor"] for p in targets], limit=10)
        negatives = [p for p in candidates if p["negative_result"]]
        if negatives:
            add(f"wide-negative-{index:02d}", "wide", "negative_result",
                f"Find negative evidence that should stop us repeating a {query_alias} approach under unequal or mismatched budgets.", [p["result_anchor"] for p in negatives], limit=10)

    formal = [p for p in fixtures if p["relevant"] and p["formal_artifact"] and p["current"]]
    add("wide-formal-00", "wide", "formal_reuse", "Find reusable formal or Lean artifacts about graph partition mechanisms, including obscure projects.", [p["result_anchor"] for p in formal[:6]], limit=12)
    group = "discovery-group-00"
    duplicates = [p for p in fixtures if p["canonical_group"] == group and p["current"]]
    add("wide-duplicate-00", "wide", "duplicate_discovery", f"Identify current projects that duplicate the discovery group {group} despite differing titles and terminology.", [p["result_anchor"] for p in duplicates], limit=12)

    _write(root / "benchmark" / "tasks.json", {"schema": "rstruct-benchmark-tasks/v2", "tasks": tasks})
    _write(root / "benchmark" / "gold.json", {"schema": "rstruct-benchmark-gold/v2", "gold": gold})
    return {"tasks": len(tasks), "deep": sum(t["domain"] == "deep" for t in tasks), "wide": sum(t["domain"] == "wide" for t in tasks)}


def freeze(root: Path, force: bool = False) -> dict[str, Any]:
    path = root / "benchmark" / "frozen-manifest.json"
    if path.exists() and not force:
        raise RuntimeError("benchmark is already frozen; use --force only for a declared new benchmark version")
    equivalence = audit_equivalence(root)
    if not equivalence["passed"]:
        raise RuntimeError(f"representation equivalence failed: {equivalence}")
    hashes = {}
    for relative in FROZEN_INPUTS:
        source = root / relative
        if not source.exists():
            raise FileNotFoundError(relative)
        hashes[relative] = {"sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "bytes": source.stat().st_size}
    manifest = {
        "schema": "rstruct-benchmark-freeze/v2",
        "benchmark_version": "minimum-infrastructure-v1.2",
        "frozen_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "inputs": hashes,
        "equivalence": equivalence,
    }
    _write(path, manifest)
    return manifest


def verify_frozen(root: Path) -> dict[str, Any]:
    manifest = _read(root / "benchmark" / "frozen-manifest.json")
    errors = []
    for relative, expected in manifest["inputs"].items():
        path = root / relative
        if not path.exists():
            errors.append(f"missing {relative}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != expected["sha256"]:
            errors.append(f"digest changed: {relative}")
    equivalence = audit_equivalence(root)
    if not equivalence["passed"]:
        errors.append("representation equivalence failed")
    return {"passed": not errors, "errors": errors, "equivalence": equivalence}


def _scores(predicted: list[str], expected: list[str]) -> dict[str, float | list[str]]:
    p, e = set(predicted), set(expected)
    true = p & e
    precision = len(true) / len(p) if p else 0.0
    recall = len(true) / len(e) if e else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1, "missed": sorted(e - p), "spurious": sorted(p - e)}


def _bootstrap_difference(values: list[float], seed: int = 730201, samples: int = 2000) -> list[float]:
    if not values:
        return [0.0, 0.0]
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choice(values) for _ in values) for _ in range(samples))
    return [means[int(samples * 0.025)], means[int(samples * 0.975)]]


def run_retrieval(root: Path) -> dict[str, Any]:
    verification = verify_frozen(root)
    if not verification["passed"]:
        raise RuntimeError("frozen verification failed: " + "; ".join(verification["errors"]))
    tasks = _read(root / "benchmark" / "tasks.json")["tasks"]
    gold = _read(root / "benchmark" / "gold.json")["gold"]
    adapters: dict[str, Retriever] = {name: Retriever(root, name) for name in ("A", "B", "C")}
    adapters.update({f"B+{field}": Retriever(root, "C", {field}) for field in ABLATIONS})
    raw: list[dict[str, Any]] = []
    for task in tasks:
        for label, adapter in adapters.items():
            result = adapter.search(task["question"], task["retrieval_limit"], task_kind=task["kind"], domain=task["domain"])
            predicted = [hit["primary_anchor"] for hit in result["hits"] if hit.get("primary_anchor")]
            score = _scores(predicted, gold[task["id"]]["source_anchors"])
            raw.append({
                "task_id": task["id"], "domain": task["domain"], "kind": task["kind"], "condition": label,
                "predicted_anchors": predicted, "gold_count": len(gold[task["id"]]["source_anchors"]), **score,
                "retrieved_bytes": result["retrieved_bytes"], "estimated_tokens": result["estimated_tokens"],
                "tool_calls": result["tool_calls"], "elapsed_ns": result["elapsed_ns"],
            })
    summaries: dict[str, Any] = {}
    for condition in adapters:
        rows = [row for row in raw if row["condition"] == condition]
        summaries[condition] = {
            "tasks": len(rows), "macro_f1": statistics.fmean(float(row["f1"]) for row in rows),
            "macro_precision": statistics.fmean(float(row["precision"]) for row in rows),
            "macro_recall": statistics.fmean(float(row["recall"]) for row in rows),
            "median_retrieved_bytes": int(statistics.median(int(row["retrieved_bytes"]) for row in rows)),
            "median_estimated_tokens": int(statistics.median(int(row["estimated_tokens"]) for row in rows)),
            "median_elapsed_ns": int(statistics.median(int(row["elapsed_ns"]) for row in rows)),
            "deep_f1": statistics.fmean(float(row["f1"]) for row in rows if row["domain"] == "deep"),
            "wide_f1": statistics.fmean(float(row["f1"]) for row in rows if row["domain"] == "wide"),
        }
    paired = {}
    for left, right in (("B", "A"), ("C", "B")):
        diffs = []
        for task in tasks:
            l = next(row for row in raw if row["task_id"] == task["id"] and row["condition"] == left)
            r = next(row for row in raw if row["task_id"] == task["id"] and row["condition"] == right)
            diffs.append(float(l["f1"]) - float(r["f1"]))
        paired[f"{left}_minus_{right}"] = {"mean_f1_difference": statistics.fmean(diffs), "bootstrap_95": _bootstrap_difference(diffs)}
    report = {
        "schema": "rstruct-retrieval-baseline/v2",
        "runner": "deterministic_retrieval_diagnostic",
        "caveat": "This validates corpus/index/task mechanics. It is not an LLM scored comparison and cannot answer the final architecture question.",
        "ran_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "summary": summaries, "paired": paired, "raw": raw,
    }
    results = root / "benchmark" / "results"
    results.mkdir(parents=True, exist_ok=True)
    _write(results / "retrieval-baseline.json", report)
    return report


def run_agent(root: Path, command: str, repetitions: int = 5) -> dict[str, Any]:
    verification = verify_frozen(root)
    if not verification["passed"]:
        raise RuntimeError("frozen verification failed")
    tasks = _read(root / "benchmark" / "tasks.json")["tasks"]
    gold = _read(root / "benchmark" / "gold.json")["gold"]
    plan = [(task, condition, repetition) for task in tasks for repetition in range(repetitions) for condition in ("A", "B", "C")]
    random.Random(730201).shuffle(plan)
    result_path = root / "benchmark" / "results" / "agent-scored.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    raw = []
    if result_path.exists():
        prior = _read(result_path)
        if prior.get("command") != command or prior.get("repetitions") != repetitions:
            raise RuntimeError("existing resumable agent result uses a different command or repetition count")
        raw = prior.get("raw", [])
    completed_cells = {(row["task_id"], row["condition"], row["repetition"]) for row in raw}
    for task, condition, repetition in plan:
        if (task["id"], condition, repetition) in completed_cells:
            continue
        payload = {
            "task": task, "condition": condition,
            "condition_root": str((root / "conditions" / condition).resolve()),
            "tools": ["search", "read", "history"] if condition == "A" else ["registry_search", "read"] + (["atomic_query"] if condition == "C" else []),
            "limits": {"retrieved_bytes": 120000, "tool_calls": 20},
            "output_schema": "rstruct-benchmark-answer/v1",
        }
        started = time.perf_counter_ns()
        completed = subprocess.run(command, input=json.dumps(payload), text=True, capture_output=True, shell=True, cwd=root / "conditions" / condition, timeout=600)
        elapsed = time.perf_counter_ns() - started
        if completed.returncode:
            raise RuntimeError(f"agent failed for {task['id']}/{condition}: {completed.stderr[-2000:]}")
        answer = json.loads(completed.stdout)
        predicted = [str(value) for value in answer.get("source_anchors", [])]
        claims = answer.get("claims", [])
        expected = set(gold[task["id"]]["source_anchors"])
        unsupported = sum(not set(claim.get("source_anchors", [])).intersection(expected) for claim in claims)
        raw.append({"task_id": task["id"], "domain": task["domain"], "kind": task["kind"], "condition": condition, "repetition": repetition,
                    "answer": answer, "elapsed_ns": elapsed, "stdout_bytes": len(completed.stdout.encode()),
                    "metrics": answer.get("_metrics", {}),
                    "provenance_completeness": sum(bool(claim.get("source_anchors")) for claim in claims) / len(claims) if claims else 1.0,
                    "unsupported_claim_rate": unsupported / len(claims) if claims else 0.0,
                    "stale_anchor_count": sum(":train-" in anchor or ":validation-" in anchor for anchor in predicted) if task["kind"] in {"current_state", "research_history_update"} else 0,
                    **_scores(predicted, gold[task["id"]]["source_anchors"])})
        checkpoint = {"schema": "rstruct-agent-results/v2", "runner": "external_agent", "status": "running", "command": command, "repetitions": repetitions, "completed_cells": len(raw), "total_cells": len(plan), "raw": raw}
        _write(result_path, checkpoint)
    summary: dict[str, Any] = {}
    for condition in ("A", "B", "C"):
        rows = [row for row in raw if row["condition"] == condition]
        by_kind = {}
        for kind in sorted({row["kind"] for row in rows}):
            kind_rows = [row for row in rows if row["kind"] == kind]
            by_kind[kind] = {"mean_f1": statistics.fmean(row["f1"] for row in kind_rows), "mean_recall": statistics.fmean(row["recall"] for row in kind_rows), "cells": len(kind_rows)}
        api_input = sum(int(row.get("metrics", {}).get("api_usage", {}).get("input_tokens", 0)) for row in rows)
        api_output = sum(int(row.get("metrics", {}).get("api_usage", {}).get("output_tokens", 0)) for row in rows)
        summary[condition] = {
            "cells": len(rows),
            "macro_f1": statistics.fmean(row["f1"] for row in rows),
            "macro_precision": statistics.fmean(row["precision"] for row in rows),
            "macro_recall": statistics.fmean(row["recall"] for row in rows),
            "deep_f1": statistics.fmean(row["f1"] for row in rows if row["domain"] == "deep"),
            "wide_f1": statistics.fmean(row["f1"] for row in rows if row["domain"] == "wide"),
            "unsupported_claim_rate": statistics.fmean(row["unsupported_claim_rate"] for row in rows),
            "provenance_completeness": statistics.fmean(row["provenance_completeness"] for row in rows),
            "stale_anchor_count": sum(row["stale_anchor_count"] for row in rows),
            "median_wall_clock_ns": int(statistics.median(row["elapsed_ns"] for row in rows)),
            "api_input_tokens": api_input,
            "api_output_tokens": api_output,
            "by_task_kind": by_kind,
        }
    paired = {}
    for left, right in (("B", "A"), ("C", "B")):
        diffs = []
        for task in tasks:
            for repetition in range(repetitions):
                l = next(row for row in raw if row["task_id"] == task["id"] and row["condition"] == left and row["repetition"] == repetition)
                r = next(row for row in raw if row["task_id"] == task["id"] and row["condition"] == right and row["repetition"] == repetition)
                diffs.append(l["f1"] - r["f1"])
        paired[f"{left}_minus_{right}"] = {"mean_f1_difference": statistics.fmean(diffs), "bootstrap_95": _bootstrap_difference(diffs)}
    report = {
        "schema": "rstruct-agent-results/v2", "runner": "external_agent", "status": "complete",
        "command": command, "model": "gpt-5.4-mini-2026-03-17", "reasoning_effort": "low",
        "repetitions": repetitions, "summary": summary, "paired": paired, "raw": raw,
    }
    _write(result_path, report)
    return report
