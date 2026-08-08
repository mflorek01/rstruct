"""Build and query equivalent A/B/C representations."""

from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import time
from typing import Any, Iterable


TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_+-]*")
META_RE = re.compile(r"<!--\s+(?:rstruct|registry)-meta\s+(\{.*?\})\s+-->")
HEADING_ANCHOR_RE = re.compile(r"\{#([a-z0-9_-]+)\}")
CONCEPTS = {
    "tabu": {"tabu", "tenure", "prohibition", "short-term", "memory"},
    "spectral": {"spectral", "eigenvector", "laplacian", "eigen", "bipartition"},
    "restart": {"restart", "multi-start", "multistart", "portfolio"},
    "iterated": {"iterated", "perturb", "kick", "descend"},
    "diversification": {"diversification", "diversify", "oscillation", "breakout", "penalty"},
    "age": {"age", "oldest", "recency", "clock"},
    "maxcut": {"max-cut", "maxcut", "maximum", "cut", "partition"},
    "negative": {"negative", "failed", "underperformed", "harmful", "neutral", "vanish"},
    "formal": {"lean", "formal", "kernel", "theorem", "proof"},
    "current": {"current", "latest", "supersedes", "revision", "held-out", "test"},
}


def tokens(text: str) -> list[str]:
    raw = TOKEN_RE.findall(text.lower())
    expanded = list(raw)
    present = set(raw)
    for concept, aliases in CONCEPTS.items():
        if present.intersection(aliases):
            expanded.extend([concept] * 2)
    return expanded


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _source_files(root: Path) -> list[Path]:
    candidates: list[Path] = []
    for base in (root / "research" / "maxcut", root / "discovery"):
        if base.exists():
            candidates.extend(path for path in base.rglob("*") if path.is_file() and "sources" not in path.parts
                              and path.name not in {"timings.jsonl", "timing-summary.json"})
    candidates.append(root / "src" / "rstruct" / "experiment" / "maxcut.py")
    return sorted({path.resolve() for path in candidates if path.exists()})


def _document(root: Path, path: Path) -> dict[str, Any]:
    relative = str(path.relative_to(root)).replace("\\", "/")
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    metadata: dict[str, Any] = {}
    match = META_RE.search(text)
    if match:
        try:
            metadata = json.loads(match.group(1))
        except json.JSONDecodeError:
            metadata = {}
    anchors: list[str] = []
    base_anchor = metadata.get("anchor") or metadata.get("result_anchor")
    if base_anchor:
        anchors.append(str(base_anchor))
        base = str(base_anchor).split("#", 1)[0]
        anchors.extend(f"{base}#{value}" for value in HEADING_ANCHOR_RE.findall(text))
    title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    return {
        "document_id": "doc:" + hashlib.sha256(relative.encode()).hexdigest()[:20],
        "path": relative,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "title": title_match.group(1).strip() if title_match else path.name,
        "artifact_type": path.suffix.lower().lstrip(".") or "file",
        "anchors": sorted(set(anchors)),
        "primary_anchor": str(base_anchor) if base_anchor else None,
        "aliases": metadata.get("aliases", []),
        "domains": metadata.get("domains", []),
        "status": metadata.get("status") or ("current" if metadata.get("current") else None),
        "revision": metadata.get("revision"),
        "metadata": metadata,
        "full_text": text,
    }


def _atomic_from_document(document: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    meta = document["metadata"]
    anchor = meta.get("anchor")
    if not anchor:
        return None, []
    content = {key: meta.get(key) for key in ("finding", "scope", "challenge") if meta.get(key) is not None}
    node = {
        "id": anchor,
        "kind": meta.get("object_kind", "artifact"),
        "status": meta.get("status", "unknown"),
        "phase": meta.get("phase"),
        "content": content,
        "failed_attempt": bool(meta.get("failed_attempt")),
        "source_anchors": meta.get("source_anchors", []),
        "source_document": document["document_id"],
        "source_sha256": document["sha256"],
    }
    relations = []
    for target in meta.get("dependencies", []):
        relations.append({"source": anchor, "predicate": "depends_on", "target": target, "source_anchors": meta.get("source_anchors", [])})
    if meta.get("supersedes"):
        relations.append({"source": anchor, "predicate": "supersedes", "target": meta["supersedes"], "source_anchors": meta.get("source_anchors", [])})
    return node, relations


def build(root: Path) -> dict[str, Any]:
    started = time.perf_counter()
    condition_root = root / "conditions"
    if condition_root.exists():
        shutil.rmtree(condition_root)
    files = _source_files(root)
    documents = [_document(root, path) for path in files]
    costs: dict[str, Any] = {"schema": "representation-costs/v1", "conditions": {}}

    for condition in ("A", "B", "C"):
        condition_started = time.perf_counter()
        target = condition_root / condition
        corpus = target / "corpus"
        corpus.mkdir(parents=True, exist_ok=True)
        copied = 0
        for path in files:
            relative = path.relative_to(root)
            destination = corpus / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            copied += destination.stat().st_size
        manifest = {
            "schema": "condition-manifest/v1",
            "condition": condition,
            "canonical_substrate": "Git-native files copied byte-for-byte",
            "documents": [{key: doc[key] for key in ("document_id", "path", "sha256", "bytes", "anchors")} for doc in documents],
            "allowed_root": "corpus",
        }
        (target / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        index_bytes = 0
        object_count = relation_count = 0
        if condition in {"B", "C"}:
            registry_path = target / "registry.jsonl"
            with registry_path.open("w", encoding="utf-8", newline="\n") as handle:
                for doc in documents:
                    handle.write(json.dumps(doc, sort_keys=True, ensure_ascii=False) + "\n")
            index_bytes += registry_path.stat().st_size
        if condition == "C":
            atomic_path = target / "atomic.jsonl"
            with atomic_path.open("w", encoding="utf-8", newline="\n") as handle:
                for doc in documents:
                    node, relations = _atomic_from_document(doc)
                    if node:
                        handle.write(json.dumps({"object": "node", **node}, sort_keys=True, ensure_ascii=False) + "\n")
                        object_count += 1
                    for relation in relations:
                        handle.write(json.dumps({"object": "relation", **relation}, sort_keys=True, ensure_ascii=False) + "\n")
                        relation_count += 1
            index_bytes += atomic_path.stat().st_size
        costs["conditions"][condition] = {
            "build_seconds": f"{time.perf_counter() - condition_started:.6f}",
            "corpus_bytes": copied,
            "index_bytes": index_bytes,
            "documents": len(documents),
            "objects": object_count,
            "relations": relation_count,
            "extraction_model_tokens": 0,
            "human_corrections": 0,
            "extraction_method": "deterministic source-anchor metadata projection" if condition == "C" else "none",
        }
    costs["total_build_seconds"] = f"{time.perf_counter() - started:.6f}"
    (condition_root / "costs.json").write_text(json.dumps(costs, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return costs


def audit_equivalence(root: Path) -> dict[str, Any]:
    manifests = [json.loads((root / "conditions" / condition / "manifest.json").read_text(encoding="utf-8")) for condition in ("A", "B", "C")]
    document_sets = [{(item["path"], item["sha256"], item["bytes"]) for item in manifest["documents"]} for manifest in manifests]
    corpus_equal = document_sets[0] == document_sets[1] == document_sets[2]
    errors: list[str] = []
    c_root = root / "conditions" / "C"
    documents = {doc["document_id"]: doc for doc in load_jsonl(c_root / "registry.jsonl")}
    for item in load_jsonl(c_root / "atomic.jsonl"):
        if item.get("object") != "node":
            continue
        source = documents.get(item.get("source_document"))
        if not source:
            errors.append(f"{item.get('id')}: missing source document")
            continue
        if item.get("source_sha256") != source.get("sha256"):
            errors.append(f"{item.get('id')}: source digest mismatch")
        for anchor in item.get("source_anchors", []):
            if anchor not in source.get("anchors", []):
                errors.append(f"{item.get('id')}: unknown source anchor {anchor}")
        for value in item.get("content", {}).values():
            if isinstance(value, str) and value not in source.get("full_text", ""):
                errors.append(f"{item.get('id')}: structured value absent from narrative source")
    return {"corpus_equal": corpus_equal, "atomic_errors": errors, "passed": corpus_equal and not errors}


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Retriever:
    """Condition adapter with common output and accounting."""

    def __init__(self, root: Path, condition: str, ablation_fields: set[str] | None = None):
        self.root = root
        self.condition = condition.upper()
        if self.condition not in {"A", "B", "C"}:
            raise ValueError(condition)
        self.ablation_fields = ablation_fields
        condition_root = root / "conditions" / self.condition
        if self.condition == "A":
            manifest = json.loads((condition_root / "manifest.json").read_text(encoding="utf-8"))
            self.documents = []
            for item in manifest["documents"]:
                path = condition_root / "corpus" / item["path"]
                self.documents.append(_document(condition_root / "corpus", path))
        else:
            self.documents = load_jsonl(condition_root / "registry.jsonl")
        self.atomic = load_jsonl(condition_root / "atomic.jsonl") if self.condition == "C" else []
        self.doc_terms = [Counter(tokens(doc["title"] + " " + " ".join(doc.get("aliases", [])) + " " + doc["full_text"])) for doc in self.documents]
        document_frequency: Counter[str] = Counter()
        for terms in self.doc_terms:
            document_frequency.update(terms.keys())
        self.idf = {term: math.log((1 + len(self.documents)) / (1 + count)) + 1 for term, count in document_frequency.items()}

    def search(self, query: str, limit: int = 10, *, task_kind: str | None = None, domain: str | None = None) -> dict[str, Any]:
        started = time.perf_counter_ns()
        query_terms = Counter(tokens(query) if self.condition != "A" else TOKEN_RE.findall(query.lower()))
        scores: list[tuple[float, int]] = []
        for index, (doc, terms) in enumerate(zip(self.documents, self.doc_terms)):
            if self.condition == "A":
                score = sum(min(count, terms.get(term, 0)) for term, count in query_terms.items())
                if all(term in doc["full_text"].lower() for term in query_terms):
                    score += 2
            else:
                norm = math.sqrt(sum((count * self.idf.get(term, 1.0)) ** 2 for term, count in terms.items())) or 1.0
                score = sum(query_count * terms.get(term, 0) * self.idf.get(term, 1.0) ** 2 for term, query_count in query_terms.items()) / norm
                if set(query_terms).intersection(set(doc.get("aliases", []))):
                    score += 2
                if any(term in doc.get("title", "").lower() for term in query_terms):
                    score += 1
            if score > 0:
                scores.append((float(score), index))
        # C is B plus an optional typed operation.  When no applicable atomic
        # collection exists (notably the wide-discovery corpus), it must inherit
        # B's ranking rather than allowing unrelated atoms to override it.
        if self.condition == "C" and domain != "wide":
            node_bonus: defaultdict[str, float] = defaultdict(float)
            for item in self.atomic:
                if item.get("object") != "node":
                    continue
                searchable = json.dumps(item, ensure_ascii=False).lower()
                match = sum(1 for term in query_terms if term in searchable)
                if match:
                    allowed = self.ablation_fields
                    if allowed is not None:
                        field_map = {
                            "negative": item.get("failed_attempt"),
                            "status": item.get("status"),
                            "scope": item.get("content", {}).get("scope"),
                            "challenge": item.get("content", {}).get("challenge"),
                            "provenance": item.get("source_anchors"),
                            "dependency": True,
                        }
                        match = sum(1 for field in allowed if field_map.get(field) and any(term in str(field_map[field]).lower() for term in query_terms))
                    typed = 0.0
                    if task_kind in {"current_state", "research_history_update"} and item.get("phase") == "confirmatory":
                        typed += 2.0
                    if task_kind == "failed_attempt_avoidance" and item.get("failed_attempt"):
                        typed += 3.0
                    if task_kind == "contradiction_resolution" and item.get("phase") in {"exploratory", "confirmatory"}:
                        typed += 1.0
                    if task_kind == "scope_reconstruction" and item.get("content", {}).get("scope"):
                        typed += 1.0
                    if task_kind == "provenance_audit" and item.get("source_anchors"):
                        typed += 1.0
                    node_bonus[item.get("source_document", "")] += 0.5 * match + typed
            scores = [(score + node_bonus[self.documents[index]["document_id"]], index) for score, index in scores]
        scores.sort(key=lambda item: (-item[0], self.documents[item[1]]["path"]))
        hits = []
        retrieved_bytes = 0
        for score, index in scores[:limit]:
            doc = self.documents[index]
            snippet = doc["full_text"][:4000]
            retrieved_bytes += len(snippet.encode("utf-8"))
            hits.append({"document_id": doc["document_id"], "path": doc["path"], "score": round(score, 6), "anchors": doc.get("anchors", []), "primary_anchor": doc.get("primary_anchor"), "snippet": snippet})
        return {
            "query": query,
            "condition": self.condition,
            "hits": hits,
            "retrieved_bytes": retrieved_bytes,
            "estimated_tokens": (retrieved_bytes + 3) // 4,
            "tool_calls": 1,
            "elapsed_ns": time.perf_counter_ns() - started,
        }
