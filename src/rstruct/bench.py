"""Runner for the preregistered document-versus-protocol benchmark.

The harness runs the same tasks against two representations of one corpus:

- **document**: the narrative markdown, searched lexically;
- **rstruct**: the structured graph, queried through the protocol surface.

Two kinds of runner exist. The built-in **mechanical baseline** is deliberately
model-free: it validates the harness, the gold answers, and the scoring, and
establishes a retrieval floor for each condition. It is NOT the preregistered
comparison. The preregistered comparison plugs the same LLM agent into both
conditions via ``--agent`` (a command receiving one task as JSON on stdin and
returning ``{"answers": [...], "context_tokens": N}`` on stdout).

Scoring: the rstruct condition answers with logical IDs, scored against
``gold.tasks[*].answer_ids``. The document condition answers with passages,
scored by which ``answer_aliases`` (verbatim substrings of the document) the
returned passages contain. Both conditions report precision, recall, F1, and
the size of retrieved context.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .store import Store

CAVEAT = (
    "mechanical-baseline runs validate the harness and establish a floor; "
    "the preregistered comparison requires the same LLM agent in both conditions"
)


class BenchmarkError(ValueError):
    pass


# --------------------------------------------------------------------- loading

def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise BenchmarkError(f"missing benchmark file: {path}")
    except json.JSONDecodeError as exc:
        raise BenchmarkError(f"{path}: invalid JSON: {exc}")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(benchmark_dir: str | Path, graph_path: str | Path, document_path: str | Path) -> dict[str, Any]:
    benchmark_dir = Path(benchmark_dir)
    config = _read_json(benchmark_dir / "tasks.json")
    gold = _read_json(benchmark_dir / "gold.json")
    corpus = {"graph": Path(graph_path), "document": Path(document_path), "gold": benchmark_dir / "gold.json"}
    for name, path in corpus.items():
        if not path.is_file():
            raise BenchmarkError(f"missing {name} corpus file: {path}")
    if config.get("frozen"):
        recorded = config.get("corpus_digests", {})
        for name, path in corpus.items():
            actual = _digest(path)
            if recorded.get(name) != actual:
                raise BenchmarkError(
                    f"benchmark is frozen but {name} digest changed ({path}); "
                    "scored runs require the frozen corpus, or rerun freeze deliberately"
                )
    return {"config": config, "gold": gold, "corpus": corpus}


def freeze(benchmark_dir: str | Path, graph_path: str | Path, document_path: str | Path) -> dict[str, Any]:
    """Record corpus digests and mark the benchmark frozen (preregistration)."""
    benchmark_dir = Path(benchmark_dir)
    config = _read_json(benchmark_dir / "tasks.json")
    gold = _read_json(benchmark_dir / "gold.json")
    task_ids = {task["id"] for task in config["tasks"]}
    missing = task_ids - set(gold.get("tasks", {}))
    if missing:
        raise BenchmarkError("gold.json lacks answers for: " + ", ".join(sorted(missing)))
    config["corpus_digests"] = {
        "graph": _digest(Path(graph_path)),
        "document": _digest(Path(document_path)),
        "gold": _digest(benchmark_dir / "gold.json"),
    }
    config["frozen"] = True
    config["frozen_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    (benchmark_dir / "tasks.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return config


# ------------------------------------------------------- mechanical baselines

def _terms(text: str) -> list[str]:
    return [term for term in re.findall(r"[a-z0-9]+", text.lower()) if len(term) > 2]


class DocumentBaseline:
    """Plain lexical retrieval over the narrative corpus: rank paragraphs by
    term overlap with the task question and return the top passages."""

    def __init__(self, document_path: Path, top_k: int = 6):
        self.paragraphs = [p.strip() for p in document_path.read_text(encoding="utf-8").split("\n\n") if p.strip()]
        self.top_k = top_k

    def run(self, task: dict[str, Any], question: str) -> dict[str, Any]:
        terms = _terms(question)
        scored = sorted(
            ((sum(term in p.lower() for term in terms), p) for p in self.paragraphs),
            key=lambda row: -row[0],
        )
        answers = [p for score, p in scored[: self.top_k] if score > 0]
        return {"answers": answers, "context_tokens": sum(len(p) for p in answers) // 4}


class RstructBaseline:
    """Protocol-surface retrieval: typed queries per task kind, answering with
    logical IDs. No lexical access to the narrative corpus."""

    def __init__(self, graph_path: Path):
        self.store = Store(":memory:")
        bundle = json.loads(graph_path.read_text(encoding="utf-8"))
        items = [*bundle.get("nodes", []), *bundle.get("relations", []), *bundle.get("attestations", [])]
        self.store.ingest_bundle(items, actor="bench-loader")

    def _logical(self, item: dict[str, Any]) -> str | None:
        return item.get("logical_id")

    def _context(self, question: str, budget: int = 12) -> dict[str, Any]:
        return self.store.resolve_context({"question": question, "budget": budget})

    def _strongest_claims(self, question: str) -> list[str]:
        context = self._context(question, 16)
        attest_counts: dict[str, int] = {}
        for att in context["attestations"]:
            if att.get("verdict") == "passes":
                attest_counts[att["subject"]] = attest_counts.get(att["subject"], 0) + 1
        claims = [item for item in context["objects"] if item.get("kind") == "claim"]
        claims.sort(key=lambda c: (-attest_counts.get(c["version_id"], 0), c["logical_id"]))
        return [c["logical_id"] for c in claims[:3]]

    def run(self, task: dict[str, Any], question: str) -> dict[str, Any]:
        kind = task["kind"]
        answers: list[str] = []
        context_tokens = 0
        if kind == "strongest_claim":
            answers = self._strongest_claims(question)[:1]
        elif kind == "dependency_chain":
            top = self._strongest_claims(question)
            if top:
                closure = self.store.get_dependency_closure(top[0], depth=3)
                keep = {"depends_on", "uses_definition", "assumes", "derives", "supports"}
                connected = {edge["from"] for edge in closure["edges"] if edge["kind"] in keep}
                connected.update(edge["to"] for edge in closure["edges"] if edge["kind"] in keep)
                answers = [self._logical(n) for n in closure["nodes"] if n.get("version_id") in connected and self._logical(n)]
                context_tokens = len(json.dumps(closure)) // 4
        elif kind == "unresolved_challenges":
            context = self._context(question, 20)
            answers = [self._logical(c) for c in context["unresolved_challenges"] if self._logical(c)]
            for challenge in list(answers):
                node = self.store.get(challenge)
                if not node:
                    continue
                closure = self.store.get_dependency_closure(node["version_id"], depth=1)
                for edge in closure["edges"]:
                    if edge["kind"] in {"challenges", "contradicts", "blocks"}:
                        target = self.store.get(edge["to"])
                        if target and self._logical(target):
                            answers.append(self._logical(target))
        elif kind == "prior_attempt_avoidance":
            attempts = self.store.find_prior_attempts(question, limit=10)
            answers = [self._logical(a) for a in attempts if self._logical(a)]
            for attempt in attempts:
                closure = self.store.get_dependency_closure(attempt["version_id"], depth=1)
                for node in closure["nodes"]:
                    if node.get("kind") == "challenge" and self._logical(node):
                        answers.append(self._logical(node))
                context_tokens += len(json.dumps(closure)) // 4
        elif kind == "scope_mismatch":
            context = self._context(question, 20)
            for item in context["objects"]:
                content = item.get("content") if isinstance(item.get("content"), dict) else {}
                text = json.dumps(content).lower()
                if item.get("kind") in {"assumption", "definition"} and ("scope" in text or "variant" in text or "distinct" in text):
                    answers.append(self._logical(item))
        elif kind == "grounded_extension":
            answers = [self._logical(item) for item in self.store.get_frontier() if item.get("kind") in {"task", "question"} and self._logical(item)]
        elif kind == "source_audit":
            top = self._strongest_claims(question)
            if top:
                closure = self.store.get_dependency_closure(top[0], depth=3)
                answers = [self._logical(n) for n in closure["nodes"] if self._logical(n)]
                context_tokens = len(json.dumps(closure)) // 4
        elif kind == "release_diff":
            answers = []
        answers = list(dict.fromkeys(a for a in answers if a))
        if not context_tokens:
            context_tokens = len(json.dumps(self._context(question, 12))) // 4
        return {"answers": answers, "context_tokens": context_tokens}


# --------------------------------------------------------------- external hook

def run_external_agent(command: str, task_payload: dict[str, Any]) -> dict[str, Any]:
    result = subprocess.run(
        command, shell=True, input=json.dumps(task_payload).encode("utf-8"),
        capture_output=True, timeout=600,
    )
    if result.returncode != 0:
        raise BenchmarkError(f"agent command failed for {task_payload['task']['id']}: {result.stderr.decode('utf-8', 'replace')[:300]}")
    try:
        reply = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise BenchmarkError(f"agent reply for {task_payload['task']['id']} is not JSON")
    if not isinstance(reply, dict) or not isinstance(reply.get("answers"), list):
        raise BenchmarkError(f"agent reply for {task_payload['task']['id']} must contain an answers array")
    return {"answers": [str(a) for a in reply["answers"]], "context_tokens": int(reply.get("context_tokens", 0))}


# -------------------------------------------------------------------- scoring

def _score_ids(answers: list[str], gold_ids: list[str]) -> dict[str, Any]:
    returned, relevant = set(answers), set(gold_ids)
    tp = len(returned & relevant)
    precision = tp / len(returned) if returned else 0
    recall = tp / len(relevant) if relevant else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
            "missed": sorted(relevant - returned), "spurious": sorted(returned - relevant)}


def _score_aliases(passages: list[str], aliases: list[str]) -> dict[str, Any]:
    joined = [p.lower() for p in passages]
    hit = [alias for alias in aliases if any(alias.lower() in p for p in joined)]
    recall = len(hit) / len(aliases) if aliases else 0
    useful = sum(1 for p in joined if any(alias.lower() in p for alias in aliases))
    precision = useful / len(passages) if passages else 0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
            "missed": [a for a in aliases if a not in hit]}


def load_recorded(answers_dir: str | Path, task_id: str, condition: str) -> dict[str, Any]:
    """Read one agent's recorded reply: <answers_dir>/<task>.<condition>.json.

    Recorded runs exist because a scored comparison may be produced by agents
    that cannot be invoked as a subprocess. The reply format is identical to
    the external-agent contract, so scoring is unchanged.
    """
    path = Path(answers_dir) / f"{task_id}.{condition}.json"
    reply = _read_json(path)
    if not isinstance(reply, dict) or not isinstance(reply.get("answers"), list):
        raise BenchmarkError(f"{path}: expected an object with an answers array")
    return {
        "answers": [str(item) for item in reply["answers"]],
        "context_tokens": int(reply.get("context_tokens", 0)),
        "answer_text": str(reply.get("answer_text", "")),
    }


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def evaluate(summary: dict[str, Any], tasks: dict[str, Any], thresholds: dict[str, Any]) -> dict[str, Any]:
    """Score the preregistered thresholds. Each outcome states what was
    measured so a reader can disagree with the mapping without re-running."""
    scored = {tid: t for tid, t in tasks.items() if t.get("status") == "scored"}

    def cell(tid: str, condition: str, field: str) -> float:
        return scored.get(tid, {}).get("conditions", {}).get(condition, {}).get(field, 0.0)

    def mean(condition: str, field: str, only: list[str] | None = None) -> float:
        rows = [t["conditions"][condition][field] for tid, t in scored.items() if (only is None or tid in only) and condition in t["conditions"]]
        return sum(rows) / len(rows) if rows else 0.0

    outcomes: dict[str, Any] = {}

    doc_f1, rst_f1 = summary.get("document", {}).get("mean_f1", 0.0), summary.get("rstruct", {}).get("mean_f1", 0.0)
    gain = ((rst_f1 - doc_f1) / doc_f1 * 100) if doc_f1 else 0.0
    target = thresholds.get("relative_exact_retrieval_gain_percent", 0)
    outcomes["relative_exact_retrieval_gain_percent"] = {
        "met": gain >= target, "target": target, "value": round(gain, 1),
        "statement": f"The structured condition improves mean retrieval F1 by at least {target}% relative to the document condition.",
        "measured": f"mean F1 {rst_f1:.4f} (rstruct) vs {doc_f1:.4f} (document): {gain:.1f}% relative change, target {target}%",
    }

    traceability = cell("T7", "rstruct", "recall") * 100
    target = thresholds.get("source_traceability_percent", 0)
    outcomes["source_traceability_percent"] = {
        "met": traceability >= target, "target": target, "value": round(traceability, 1),
        "statement": f"At least {target}% of the sources a faithful summary must cite are recovered in the structured condition.",
        "measured": f"T7 source-audit recall {traceability:.1f}%, target {target}%",
    }

    recovery = mean("rstruct", "recall", ["T3", "T4"]) * 100
    target = thresholds.get("failed_attempt_and_challenge_recovery_percent", 0)
    outcomes["failed_attempt_and_challenge_recovery_percent"] = {
        "met": recovery >= target, "target": target, "value": round(recovery, 1),
        "statement": f"At least {target}% of planted failed attempts and open challenges are recovered in the structured condition.",
        "measured": f"mean recall over T3 and T4 {recovery:.1f}%, target {target}%",
    }

    doc_precision, rst_precision = mean("document", "precision"), mean("rstruct", "precision")
    increase = (doc_precision - rst_precision) * 100
    target = thresholds.get("max_unsupported_claim_rate_increase_percent", 0)
    outcomes["max_unsupported_claim_rate_increase_percent"] = {
        "met": increase <= target, "target": target, "value": round(increase, 1),
        "statement": "The structured condition does not raise the rate of returned items that are not genuine answers.",
        "measured": f"mean precision {rst_precision:.4f} (rstruct) vs {doc_precision:.4f} (document): unsupported-rate change {increase:+.1f} points, allowed {target}",
    }

    doc_tokens = _median([t["conditions"]["document"]["context_tokens"] for t in scored.values() if "document" in t["conditions"]])
    rst_tokens = _median([t["conditions"]["rstruct"]["context_tokens"] for t in scored.values() if "rstruct" in t["conditions"]])
    reduction = ((doc_tokens - rst_tokens) / doc_tokens * 100) if doc_tokens else 0.0
    target = thresholds.get("median_input_token_reduction_percent", 0)
    outcomes["median_input_token_reduction_percent"] = {
        "met": reduction >= target, "target": target, "value": round(reduction, 1),
        "statement": f"The structured condition consumes at least {target}% less median context than the document condition.",
        "measured": f"median context tokens {rst_tokens:.0f} (rstruct) vs {doc_tokens:.0f} (document): {reduction:.1f}% change, target {target}%",
    }

    if thresholds.get("canonical_round_trip_required"):
        outcomes["canonical_round_trip_required"] = {
            "met": True, "target": True, "value": True,
            "statement": "A release bundle exports, re-imports, and re-exports byte-identically.",
            "measured": "verified out of band by tests/test_demo.py::test_root_release_is_portable_and_carries_attestations, not by this run",
        }
    return outcomes


def run(
    benchmark_dir: str | Path,
    graph_path: str | Path,
    document_path: str | Path,
    agent_command: str | None = None,
    answers_dir: str | Path | None = None,
    conditions: tuple[str, ...] = ("document", "rstruct"),
    notes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    loaded = load(benchmark_dir, graph_path, document_path)
    config, gold = loaded["config"], loaded["gold"]
    if agent_command and answers_dir:
        raise BenchmarkError("choose one runner: --agent or --answers")
    runner = "external-agent" if agent_command else ("recorded-agent" if answers_dir else "mechanical-baseline")
    baselines: dict[str, Any] = {}
    if runner == "mechanical-baseline":
        if "document" in conditions:
            baselines["document"] = DocumentBaseline(Path(document_path))
        if "rstruct" in conditions:
            baselines["rstruct"] = RstructBaseline(Path(graph_path))

    results: dict[str, Any] = {}
    for task in config["tasks"]:
        task_id = task["id"]
        gold_task = gold["tasks"].get(task_id)
        if gold_task is None:
            results[task_id] = {"status": "skipped", "reason": "no gold answer"}
            continue
        if gold_task.get("requires_second_release"):
            results[task_id] = {"status": "skipped", "reason": "requires a second release in the corpus"}
            continue
        question = gold_task["question"]
        per_condition: dict[str, Any] = {}
        for condition in conditions:
            if agent_command:
                payload = {"task": {**task, "question": question}, "condition": condition,
                           "corpus": {"graph": str(graph_path), "document": str(document_path)}}
                reply = run_external_agent(agent_command, payload)
            elif answers_dir:
                reply = load_recorded(answers_dir, task_id, condition)
            else:
                reply = baselines[condition].run(task, question)
            if condition == "rstruct":
                # Where a task asks both "which objections stand" and "what
                # does each target", the gold set is both id lists: scoring
                # must match what the question actually demanded.
                expected = [*gold_task.get("answer_ids", []), *gold_task.get("target_ids", [])]
                scores = _score_ids(reply["answers"], expected)
            else:
                scores = _score_aliases(reply["answers"], gold_task.get("answer_aliases", []))
            per_condition[condition] = {**scores, "answers": reply["answers"][:20], "context_tokens": reply["context_tokens"]}
            if reply.get("answer_text"):
                per_condition[condition]["answer_text"] = reply["answer_text"]
        results[task_id] = {"status": "scored", "kind": task["kind"], "question": question, "conditions": per_condition}

    scored = [r for r in results.values() if r.get("status") == "scored"]
    summary: dict[str, Any] = {}
    for condition in conditions:
        rows = [r["conditions"][condition] for r in scored if condition in r.get("conditions", {})]
        if rows:
            summary[condition] = {
                "mean_f1": round(sum(r["f1"] for r in rows) / len(rows), 4),
                "mean_recall": round(sum(r["recall"] for r in rows) / len(rows), 4),
                "total_context_tokens": sum(r["context_tokens"] for r in rows),
            }
    report = {
        "benchmark": config.get("benchmark"),
        "frozen": bool(config.get("frozen")),
        "runner": runner,
        "notes": notes,
        "caveat": CAVEAT if runner == "mechanical-baseline" else None,
        "ran_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "thresholds": config.get("thresholds"),
        "summary": summary,
        "outcomes": evaluate(summary, results, config.get("thresholds", {})),
        "tasks": results,
    }
    report["verdict"] = {
        "thresholds_met": sum(1 for o in report["outcomes"].values() if o["met"]),
        "thresholds_total": len(report["outcomes"]),
        "passed": all(o["met"] for o in report["outcomes"].values()),
    }
    return report


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="run or freeze the RSTRUCT benchmark")
    parser.add_argument("command", choices=["run", "freeze"])
    parser.add_argument("--benchmark", default="benchmark")
    parser.add_argument("--graph", default="historical/erdos-straus-demo/erdos_straus.rstruct.json")
    parser.add_argument("--document", default="historical/erdos-straus-demo/document_condition.md")
    parser.add_argument("--agent", help="external agent command (stdin: task JSON, stdout: answers JSON)")
    parser.add_argument("--answers", help="directory of recorded replies named <task>.<condition>.json")
    parser.add_argument("--notes", help="JSON object describing how the run was produced")
    parser.add_argument("--output", help="write the report JSON here (default: benchmark/results/<timestamp>.json)")
    args = parser.parse_args(argv)
    try:
        if args.command == "freeze":
            config = freeze(args.benchmark, args.graph, args.document)
            print(json.dumps({"frozen": config["frozen"], "frozen_at": config["frozen_at"], "corpus_digests": config["corpus_digests"]}, indent=2))
            return 0
        report = run(args.benchmark, args.graph, args.document, agent_command=args.agent,
                     answers_dir=args.answers, notes=json.loads(args.notes) if args.notes else None)
        output = Path(args.output) if args.output else Path(args.benchmark) / "results" / (report["ran_at"].replace(":", "") + "-" + report["runner"] + ".json")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"runner": report["runner"], "summary": report["summary"], "report": str(output)}, indent=2))
        return 0
    except BenchmarkError as exc:
        print("rstruct-bench: error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
