"""Publish a benchmark report as an RSTRUCT release.

The preregistration says results are published in the prototype's own format,
including failures. This turns a report JSON into a small research graph: a
question, one claim per preregistered threshold recording whether it was met,
an artifact pinning the report's digest, and a deterministic_computation
attestation per claim. Thresholds that were not met produce claims whose
attestation verdict is 'fails' - the record is meant to carry losses.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rstruct.store import Store  # noqa: E402

ACTOR = "rstruct-benchmark"


def decimalize(value):
    """The canonical profile rejects floats so no two runtimes can disagree
    about a measurement. Metrics travel as explicit decimal strings."""
    if isinstance(value, bool) or value is None or isinstance(value, (str, int)):
        return value
    if isinstance(value, float):
        return f"{value:.4f}"
    if isinstance(value, dict):
        return {key: decimalize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [decimalize(item) for item in value]
    return str(value)


def build(report_path: Path, store: Store, name: str) -> dict:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    digest = hashlib.sha256(report_path.read_bytes()).hexdigest()
    runner = report.get("runner", "unknown")
    summary = report.get("summary", {})

    artifact_id = f"rstruct:artifact:benchmark-report-{digest[:12]}"
    question_id = "rstruct:question:does-structure-beat-documents"
    bundle: list[dict] = [
        {
            "object": "node", "logical_id": question_id, "kind": "question",
            "title": "Does a structured research record outperform equivalent documents for an AI?",
            "content": {
                "statement": "Given the same facts, does an AI retrieve, audit, and extend prior work more accurately and efficiently from a structured, provenance-preserving record than from equivalent prose?",
                "success_criterion": "The preregistered thresholds in benchmark/tasks.json, fixed before the corpus was frozen.",
                "status": "open",
            },
            "tags": ["benchmark", "methodology"],
        },
        {
            "object": "node", "logical_id": artifact_id, "kind": "artifact",
            "title": f"Benchmark report ({runner}, {report.get('ran_at')})",
            "content": {
                "system": "rstruct-bench", "path": report_path.name,
                "digest": {"algorithm": "sha256", "value": digest},
                "runner": runner, "summary": decimalize(summary), "notes": decimalize(report.get("notes")),
                "verdict": decimalize(report.get("verdict")),
            },
            "tags": ["benchmark", "results"],
        },
    ]

    outcomes = report.get("outcomes", {})
    for key, outcome in sorted(outcomes.items()):
        claim_id = f"rstruct:claim:benchmark-{key.replace('_', '-')}"
        bundle.append({
            "object": "node", "logical_id": claim_id, "kind": "claim",
            "title": f"Threshold: {key}",
            "metadata": {"profile": "rstruct-math/v0.1", "generated_by": ACTOR},
            "content": {
                "statement": {"natural": outcome["statement"]},
                "status": "derived" if outcome["met"] else "refuted",
            },
            "tags": ["benchmark", "threshold", "met" if outcome["met"] else "not-met"],
        })
        bundle.append({"object": "relation", "source": claim_id, "predicate": "provides_evidence_for", "target": question_id, "metadata": {"generated_by": ACTOR}})
        bundle.append({"object": "relation", "source": artifact_id, "predicate": "provides_evidence_for", "target": claim_id, "metadata": {"generated_by": ACTOR}})

    store.ingest_bundle(bundle, actor=ACTOR)
    for key, outcome in sorted(outcomes.items()):
        claim_id = f"rstruct:claim:benchmark-{key.replace('_', '-')}"
        store.append({
            "object": "attestation", "subject": claim_id, "kind": "deterministic_computation",
            "verdict": "passes" if outcome["met"] else "fails", "actor": ACTOR, "artifact": artifact_id,
            "rationale": outcome["measured"],
            "metadata": {"runner": runner, "report_digest": digest, "threshold": key},
        }, actor=ACTOR)

    includes = [item.get("version_id", item.get("id")) for item in store.context(question_id, 3)["objects"]]
    includes.extend(item["id"] for item in store.context(question_id, 3)["relations"])
    return store.create_release(name, list(dict.fromkeys(includes)), actor=ACTOR)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="publish a benchmark report as an RSTRUCT release")
    parser.add_argument("report")
    parser.add_argument("--db", default="benchmark/results/results.db")
    parser.add_argument("--name", default="benchmark-results-v1")
    parser.add_argument("--output", default="benchmark/results/results.release.json")
    args = parser.parse_args(argv)
    with Store(args.db) as store:
        release = build(Path(args.report), store, args.name)
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(json.dumps(store.release_bundle(release["release_id"]), indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"release_id": release["release_id"], "nodes": len(release["nodes"]), "attestations": len(release["attestations"]), "bundle": args.output}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
