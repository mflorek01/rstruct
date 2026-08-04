"""Local trusted-write SQLite event log and rebuildable read projections."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .canonical import canonical_bytes
from .models import NODE_KINDS, ValidationError, now, validate, validate_event, validate_release


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        # The bundled local HTTP server reads from a worker thread. This is one
        # local trusted repository connection, not a multi-writer deployment.
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.initialize()

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> "Store": return self
    def __exit__(self, *_: object) -> None: self.close()

    def initialize(self) -> None:
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS events (
            sequence INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT UNIQUE NOT NULL,
            occurred_at TEXT NOT NULL,
            actor TEXT NOT NULL,
            event_type TEXT NOT NULL,
            payload_json BLOB NOT NULL,
            event_json BLOB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS objects (
            id TEXT PRIMARY KEY,
            object_type TEXT NOT NULL,
            logical_id TEXT,
            json BLOB NOT NULL,
            sequence INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS objects_logical_idx ON objects(logical_id, sequence DESC);
        CREATE TABLE IF NOT EXISTS relations (
            id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            predicate TEXT NOT NULL,
            target TEXT NOT NULL,
            json BLOB NOT NULL,
            sequence INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS relations_source_idx ON relations(source);
        CREATE INDEX IF NOT EXISTS relations_target_idx ON relations(target);
        """)
        self.db.commit()

    @staticmethod
    def _dump(value: Any) -> bytes: return canonical_bytes(value)
    @staticmethod
    def _load(value: bytes | str) -> Any: return json.loads(value)

    def append(self, event_or_object: dict[str, Any], actor: str = "local") -> dict[str, Any]:
        """Append a validated event. Bare objects are wrapped in local trusted events."""
        checked = validate(event_or_object)
        if checked["object"] != "event":
            type_to_event = {"node": "node_created", "relation": "relation_asserted", "attestation": "attestation_made", "release": "release_created"}
            checked = validate_event({"object": "event", "event_type": type_to_event[checked["object"]], "actor": actor, "payload": checked, "occurred_at": now()})
        event = checked
        with self.db:
            already = self.db.execute("SELECT sequence FROM events WHERE event_id = ?", (event["event_id"],)).fetchone()
            if already:
                return event
            cursor = self.db.execute(
                "INSERT INTO events(event_id, occurred_at, actor, event_type, payload_json, event_json) VALUES(?,?,?,?,?,?)",
                (event["event_id"], event["occurred_at"], event["actor"], event["event_type"], self._dump(event["payload"]), self._dump(event)),
            )
            self._project(event["payload"], cursor.lastrowid)
        return event

    def _project(self, payload: dict[str, Any], sequence: int) -> None:
        kind = payload["object"]
        if kind == "node":
            self.db.execute("INSERT OR IGNORE INTO objects(id, object_type, logical_id, json, sequence) VALUES(?,?,?,?,?)", (payload["version_id"], kind, payload["logical_id"], self._dump(payload), sequence))
        elif kind == "relation":
            self.db.execute("INSERT OR IGNORE INTO relations(id, source, predicate, target, json, sequence) VALUES(?,?,?,?,?,?)", (payload["id"], payload["source"], payload["predicate"], payload["target"], self._dump(payload), sequence))
            self.db.execute("INSERT OR IGNORE INTO objects(id, object_type, logical_id, json, sequence) VALUES(?,?,?,?,?)", (payload["id"], kind, None, self._dump(payload), sequence))
        else:
            identifier = payload["id"] if kind == "attestation" else payload["release_id"]
            self.db.execute("INSERT OR IGNORE INTO objects(id, object_type, logical_id, json, sequence) VALUES(?,?,?,?,?)", (identifier, kind, None, self._dump(payload), sequence))

    def rebuild(self) -> None:
        """Discard projections only; immutable event history remains untouched."""
        with self.db:
            self.db.execute("DELETE FROM objects")
            self.db.execute("DELETE FROM relations")
            for row in self.db.execute("SELECT sequence, payload_json FROM events ORDER BY sequence"):
                self._project(self._load(row["payload_json"]), row["sequence"])

    def get(self, identifier: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT json FROM objects WHERE id = ?", (identifier,)).fetchone()
        if row: return self._load(row["json"])
        # A logical ID resolves to the latest locally observed immutable version.
        row = self.db.execute("SELECT json FROM objects WHERE logical_id = ? ORDER BY sequence DESC LIMIT 1", (identifier,)).fetchone()
        return self._load(row["json"]) if row else None

    def list(self, object_type: str | None = None) -> list[dict[str, Any]]:
        if object_type == "events":
            return [self._load(row["event_json"]) for row in self.db.execute("SELECT event_json FROM events ORDER BY sequence")]
        if object_type and object_type not in {"node", "relation", "attestation", "release", *NODE_KINDS}:
            raise ValueError("type must be node, relation, attestation, release, events, or a node kind")
        if object_type == "relation":
            return [self._load(row["json"]) for row in self.db.execute("SELECT json FROM relations ORDER BY sequence")]
        query, args = "SELECT json FROM objects", ()
        if object_type in NODE_KINDS:
            query += " WHERE object_type = 'node'"
        elif object_type:
            query += " WHERE object_type = ?"; args = (object_type,)
        query += " ORDER BY sequence"
        results = [self._load(row["json"]) for row in self.db.execute(query, args)]
        return [item for item in results if item.get("kind") == object_type] if object_type in NODE_KINDS else results

    # Read surface used by the HTTP explorer and MCP adapter. These methods are
    # intentionally projections: the event log and release artifacts remain the
    # durable protocol layer.
    def list_objects(self, type: str | None = None, q: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        items = self.list(type or "node")
        if type in NODE_KINDS:
            items = [item for item in items if item.get("kind") == type]
        if q:
            needle = q.lower()
            items = [item for item in items if needle in json.dumps(item, ensure_ascii=False).lower()]
        return items[:max(1, min(int(limit), 1000))]

    def get_object(self, identifier: str) -> dict[str, Any] | None:
        return self.get(identifier)

    def get_dependency_closure(self, identifier: str, depth: int = 2) -> dict[str, Any]:
        context = self.context(identifier, depth)
        focus_id = context["focus"].get("version_id", context["focus"].get("id", context["focus"].get("release_id")))
        references = {item.get("version_id") for item in context["objects"]}
        references.update(item.get("logical_id") for item in context["objects"] if item.get("logical_id"))
        attestations = [item for item in self.list("attestation") if item.get("subject") in references]
        return {
            "root": focus_id,
            "nodes": context["objects"],
            "edges": [{"from": link["source"], "to": link["target"], "kind": link["predicate"], "id": link["id"]} for link in context["relations"]],
            "attestations": attestations,
        }

    def resolve_context(self, request: Any) -> dict[str, Any]:
        """Return a budgeted, provenance-preserving research subgraph.

        v0.1 deliberately uses explainable lexical ranking plus typed one-hop
        expansion. Formula and semantic indexes can later generate candidates,
        but cannot replace exact IDs, scope, relations, or attestations.
        """
        if isinstance(request, str): request = {"question": request}
        if not isinstance(request, dict): raise ValueError("context request must be an object")
        question = str(request.get("question") or request.get("query") or "").strip()
        if not question: raise ValueError("question is required")
        objective = str(request.get("objective") or "").strip()
        assumptions = request.get("assumptions") or []
        if not isinstance(assumptions, list) or not all(isinstance(item, str) for item in assumptions):
            raise ValueError("assumptions must be an array of strings")
        query_text = " ".join([question, objective, *assumptions]).lower()
        terms = sorted(set(term for term in re.findall(r"[a-z0-9]+", query_text) if len(term) > 2))
        scored: list[tuple[int, str, dict[str, Any], list[str]]] = []
        for item in self.list("node"):
            text = json.dumps(item, ensure_ascii=False).lower()
            matched = [term for term in terms if term in text]
            score = len(matched)
            if item.get("kind") == "question" and score:
                score += 2
            if item.get("logical_id") == question or item.get("version_id") == question:
                score += 100
                matched.append("exact identifier")
            if score:
                scored.append((score, str(item.get("logical_id", item.get("version_id", ""))), item, matched))
        scored.sort(key=lambda row: (-row[0], row[1]))
        limit = int(request.get("budget", request.get("limit", 12)))
        limit = max(1, min(limit, 100))
        offset = int(request.get("continuation", 0) or 0)
        offset = max(0, offset)

        # Start with the strongest lexical seeds, then spend remaining budget on
        # their typed neighbours. The reason map is separate so canonical nodes
        # are never mutated for a particular query.
        selected: dict[str, dict[str, Any]] = {}
        reasons: dict[str, list[str]] = {}
        seed_count = min(max(1, limit // 2), len(scored))
        for score, _, item, matched in scored[offset:offset + seed_count]:
            identifier = item["version_id"]
            selected[identifier] = item
            reasons[identifier] = [f"lexical score {score}: " + ", ".join(matched)]

        relations: dict[str, dict[str, Any]] = {}
        for item in list(selected.values()):
            if len(selected) >= limit:
                break
            context = self.context(item["version_id"], 1)
            for relation in context["relations"]:
                relations[relation["id"]] = relation
            for neighbour in context["objects"]:
                identifier = neighbour.get("version_id", neighbour.get("id"))
                if identifier in selected:
                    continue
                selected[identifier] = neighbour
                reasons[identifier] = [f"typed graph neighbour of {item['logical_id']}"]
                if len(selected) >= limit:
                    break

        selected_refs: set[str] = set(selected)
        selected_refs.update(item.get("logical_id") for item in selected.values() if item.get("logical_id"))
        attestations = [item for item in self.list("attestation") if item.get("subject") in selected_refs]
        challenges = []
        for item in selected.values():
            content = item.get("content") if isinstance(item.get("content"), dict) else {}
            status = str(content.get("status", "open")).lower()
            if item.get("kind") == "challenge" and not status.startswith(("resolved", "closed")):
                challenges.append(item)
        floor = str(request.get("verification_floor", "unreviewed"))
        passing_by_subject = {
            item["subject"] for item in attestations
            if item.get("verdict") == "passes" and (floor == "unreviewed" or item.get("kind") == floor)
        }
        evidence = []
        for item in selected.values():
            identifiers = {item.get("version_id"), item.get("logical_id")}
            evidence.append({
                "object": item.get("version_id"),
                "floor": floor,
                "meets_floor": floor == "unreviewed" or bool(identifiers & passing_by_subject),
            })

        next_offset = offset + seed_count
        return {
            "question": question,
            "objective": objective or None,
            "assumptions": assumptions,
            "verification_floor": floor,
            "objects": list(selected.values()),
            "relations": list(relations.values()),
            "attestations": attestations,
            "evidence": evidence,
            "unresolved_challenges": challenges,
            "selection_reasons": reasons,
            "frontier": self.get_frontier(),
            "continuation": str(next_offset) if next_offset < len(scored) else None,
            "method": "exact identifiers + explainable lexical ranking + typed one-hop graph expansion",
        }

    def get_frontier(self) -> list[dict[str, Any]]:
        return [item for item in self.list("node") if item.get("kind") in {"question", "task", "attempt", "challenge"}]

    def list_releases(self) -> list[dict[str, Any]]:
        return self.list("release")

    def find_prior_attempts(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        return self.list_objects(type="attempt", q=query, limit=limit)

    def ingest_proposed_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Local proposal endpoint; public nodes will add signatures/review."""
        return self.append(event, actor=str(event.get("actor", "local-proposal")))

    def context(self, identifier: str, depth: int = 1) -> dict[str, Any]:
        if depth < 0 or depth > 8: raise ValueError("depth must be between 0 and 8")
        start = self.get(identifier)
        if not start: raise KeyError(f"no object found for {identifier}")
        seen = {start.get("version_id", start.get("id", start.get("release_id")))}
        frontier = set(seen)
        links: dict[str, dict[str, Any]] = {}
        for _ in range(depth):
            next_frontier: set[str] = set()
            for current in frontier:
                current_item = self.get(current)
                references = {current}
                if current_item and current_item.get("logical_id"):
                    references.add(current_item["logical_id"])
                for reference in references:
                    for row in self.db.execute("SELECT json FROM relations WHERE source = ? OR target = ?", (reference, reference)):
                        relation = self._load(row["json"]); links[relation["id"]] = relation
                        for endpoint in (relation["source"], relation["target"]):
                            resolved = self.get(endpoint)
                            if resolved:
                                object_id = resolved.get("version_id", resolved.get("id", resolved.get("release_id")))
                                if object_id not in seen: seen.add(object_id); next_frontier.add(object_id)
            frontier = next_frontier
            if not frontier: break
        return {"focus": start, "objects": [item for item in (self.get(item) for item in sorted(seen)) if item], "relations": list(links.values())}

    def create_release(self, name: str, includes: Iterable[str], actor: str = "local") -> dict[str, Any]:
        """Freeze referenced current objects into a content-addressed release."""
        groups: dict[str, list[str]] = {"nodes": [], "relations": [], "attestations": []}
        for identifier in includes:
            item = self.get(identifier)
            if not item: raise KeyError(f"release include not found: {identifier}")
            mapping = {"node": "nodes", "relation": "relations", "attestation": "attestations"}
            if item["object"] not in mapping: raise ValidationError(f"releases cannot include {item['object']} objects")
            groups[mapping[item["object"]]].append(item.get("version_id", item.get("id")))
        # Pull in attestations that target the selected exact versions or their
        # stable logical IDs. This keeps a root-derived release evidentially
        # coherent without changing the selected research nodes.
        node_refs = set(groups["nodes"])
        for node_id in groups["nodes"]:
            node = self.get(node_id)
            if node and node.get("logical_id"):
                node_refs.add(node["logical_id"])
        for attestation in self.list("attestation"):
            if attestation.get("subject") in node_refs and attestation["id"] not in groups["attestations"]:
                groups["attestations"].append(attestation["id"])
        release = validate_release({"object": "release", "name": name, **groups})
        self.append(release, actor=actor)
        return release

    def release_bundle(self, identifier: str) -> dict[str, Any]:
        """Materialize a portable bundle from an immutable release manifest."""
        release = self.get(identifier)
        if not release or release.get("object") != "release":
            raise KeyError(f"release not found: {identifier}")
        return {
            "protocol": "rstruct/v0.1",
            "profile": "rstruct-release-bundle/v0.1",
            "release": release,
            "nodes": [self.get(item) for item in release["nodes"]],
            "relations": [self.get(item) for item in release["relations"]],
            "attestations": [self.get(item) for item in release["attestations"]],
        }

    def export(self) -> dict[str, Any]:
        return {"protocol": "rstruct/v0.1", "events": self.list("events")}
