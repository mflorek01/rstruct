"""Local trusted-write SQLite event log and rebuildable read projections."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from .canonical import HASH_RE, canonical_bytes
from .models import NODE_KINDS, ValidationError, now, validate, validate_event, validate_release

BARE_EVENT_TYPES = {"node": "node_created", "relation": "relation_asserted", "attestation": "attestation_made", "release": "release_created"}
INACTIVE_STATUSES = {"retracted", "superseded"}
FRONTIER_KINDS = {"question", "task", "attempt", "challenge"}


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
        CREATE TABLE IF NOT EXISTS lifecycle (
            version_id TEXT PRIMARY KEY,
            logical_id TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            challenge_state TEXT,
            reason TEXT,
            sequence INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS lifecycle_logical_idx ON lifecycle(logical_id);
        """)
        self.db.commit()

    @staticmethod
    def _dump(value: Any) -> bytes: return canonical_bytes(value)
    @staticmethod
    def _load(value: bytes | str) -> Any: return json.loads(value)

    # ------------------------------------------------------------------ writes

    def append(self, event_or_object: dict[str, Any], actor: str = "local") -> dict[str, Any]:
        """Validate, pin, and append one event. Bare objects are wrapped."""
        return self.ingest_bundle([event_or_object], actor)[0]

    def ingest_proposed_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Local proposal endpoint; public nodes will add signatures/review."""
        return self.append(event, actor=str(event.get("actor", "local-proposal")))

    def ingest_bundle(self, items: Iterable[dict[str, Any]], actor: str = "local") -> list[dict[str, Any]]:
        """Atomically ingest a bundle: validate and pin everything, verify
        references and release closure, then append in one transaction.

        A failure anywhere leaves the store byte-identical to its prior state.
        """
        events = self._prepare(list(items), actor)
        appended: list[dict[str, Any]] = []
        try:
            for event in events:
                if self.db.execute("SELECT 1 FROM events WHERE event_id = ?", (event["event_id"],)).fetchone():
                    appended.append(event)
                    continue
                cursor = self.db.execute(
                    "INSERT INTO events(event_id, occurred_at, actor, event_type, payload_json, event_json) VALUES(?,?,?,?,?,?)",
                    (event["event_id"], event["occurred_at"], event["actor"], event["event_type"], self._dump(event["payload"]), self._dump(event)),
                )
                self._project(event["event_type"], event["payload"], cursor.lastrowid)
                appended.append(event)
        except BaseException:
            self.db.rollback()
            raise
        self.db.commit()
        return appended

    def _prepare(self, items: list[Any], actor: str) -> list[dict[str, Any]]:
        """Phase one of ingestion: validation, pinning, and reference checks.

        Pre-built events pass through untouched so replicated history stays
        byte-identical. Bare authoring objects are pinned to exact versions.
        """
        events: list[dict[str, Any]] = []
        pending_versions: set[str] = set()
        pending_logical: dict[str, str] = {}
        pending_revision_sources: set[str] = set()
        revision_links: list[tuple[str, str]] = []
        for index, raw in enumerate(items):
            path = f"items[{index}]"
            if isinstance(raw, dict) and (raw.get("object") == "event" or "event_type" in raw or "operation" in raw):
                event = validate_event(raw)
            else:
                checked = validate(raw)
                checked = self._pin(checked, raw, pending_logical, pending_versions, path)
                event = validate_event({"object": "event", "event_type": BARE_EVENT_TYPES[checked["object"]], "actor": actor, "payload": checked, "occurred_at": now()})
            payload = event["payload"]
            kind = payload["object"]
            if kind == "node":
                if event["event_type"] == "revise_node":
                    previous = pending_logical.get(payload["logical_id"]) or self._current_version(payload["logical_id"])
                    if previous is None:
                        raise ValidationError(f"{path}: revise_node requires an already-ingested version of {payload['logical_id']}")
                    if previous != payload["version_id"]:
                        revision_links.append((payload["version_id"], previous))
                pending_versions.add(payload["version_id"])
                pending_logical[payload["logical_id"]] = payload["version_id"]
            elif kind == "relation":
                pending_versions.add(payload["id"])
                if payload["predicate"] == "is_revision_of":
                    pending_revision_sources.add(payload["source"])
            elif kind == "attestation":
                pending_versions.add(payload["id"])
            elif kind == "release":
                listed = [*payload["nodes"], *payload["relations"], *payload["attestations"]]
                missing = [ref for ref in listed if ref not in pending_versions and not self._exists(ref)]
                if missing:
                    raise ValidationError(f"{path}: release closure is incomplete; missing " + ", ".join(missing[:5]))
                pending_versions.add(payload["release_id"])
            events.append(event)
        # An explicit revision without an explicit parent link gets one, so the
        # version graph never depends on local ingestion order to reconstruct.
        for new_version, previous in revision_links:
            if new_version in pending_revision_sources or self._has_relation(new_version, "is_revision_of"):
                continue
            relation = validate({"object": "relation", "source": new_version, "predicate": "is_revision_of", "target": previous, "metadata": {"generated_by": "lifecycle"}})
            events.append(validate_event({"object": "event", "event_type": "assert_relation", "actor": actor, "payload": relation, "occurred_at": now()}))
        return events

    def _pin(self, checked: dict[str, Any], raw: Any, pending_logical: dict[str, str], pending_versions: set[str], path: str) -> dict[str, Any]:
        """Resolve logical references to exact versions before anything is
        hashed or stored, so attestations and relations can never silently
        drift onto a later revision of their subject."""
        if checked["object"] == "relation":
            fields, id_field = (("source", "source_logical"), ("target", "target_logical")), "id"
        elif checked["object"] == "attestation":
            fields, id_field = (("subject", "subject_logical"),), "id"
        else:
            return checked
        external = (checked.get("metadata") or {}).get("unresolved_external") is True
        mutated = False
        for field, logical_field in fields:
            ref = checked[field]
            if HASH_RE.match(ref):
                if not external and ref not in pending_versions and not self._exists(ref):
                    raise ValidationError(f"{path}.{field}: {ref} is not a known object; ingest it first or set metadata.unresolved_external")
                continue
            resolved = pending_logical.get(ref) or self._current_version(ref)
            if resolved is None:
                if external:
                    continue
                raise ValidationError(f"{path}.{field}: logical ID {ref} has no ingested version; ingest the node first or set metadata.unresolved_external")
            if checked.get(logical_field) not in (None, ref):
                raise ValidationError(f"{path}.{logical_field} conflicts with the logical ID in {field}")
            checked[field] = resolved
            checked[logical_field] = ref
            mutated = True
        if mutated:
            if isinstance(raw, dict) and raw.get(id_field):
                raise ValidationError(f"{path}.{id_field}: omit the derived ID when authoring with logical references; it is computed after pinning")
            checked.pop(id_field, None)
            checked = validate(checked)
        return checked

    def _exists(self, identifier: str) -> bool:
        return self.db.execute("SELECT 1 FROM objects WHERE id = ?", (identifier,)).fetchone() is not None

    def _has_relation(self, source: str, predicate: str) -> bool:
        return self.db.execute("SELECT 1 FROM relations WHERE source = ? AND predicate = ?", (source, predicate)).fetchone() is not None

    def _current_version(self, logical_id: str) -> str | None:
        """The preferred local version of a logical ID: latest active, else
        latest ingested. 'Latest' is a local-registry notion; federation will
        need explicit branch selection policies."""
        row = self.db.execute(
            """SELECT o.id AS id FROM objects o LEFT JOIN lifecycle l ON l.version_id = o.id
               WHERE o.logical_id = ?
               ORDER BY CASE WHEN COALESCE(l.status, 'active') = 'active' THEN 0 ELSE 1 END, o.sequence DESC
               LIMIT 1""",
            (logical_id,),
        ).fetchone()
        return row["id"] if row else None

    # ------------------------------------------------------------- projections

    def _project(self, event_type: str, payload: dict[str, Any], sequence: int) -> None:
        kind = payload["object"]
        if kind == "node":
            self.db.execute("INSERT OR IGNORE INTO objects(id, object_type, logical_id, json, sequence) VALUES(?,?,?,?,?)", (payload["version_id"], kind, payload["logical_id"], self._dump(payload), sequence))
            self.db.execute("INSERT OR IGNORE INTO lifecycle(version_id, logical_id, status, sequence) VALUES(?,?, 'active', ?)", (payload["version_id"], payload["logical_id"], sequence))
            self.db.execute(
                "UPDATE lifecycle SET status='revised', reason=? WHERE logical_id=? AND version_id != ? AND status='active'",
                (f"newer version {payload['version_id']} ingested", payload["logical_id"], payload["version_id"]),
            )
            if event_type == "retract_node":
                self.db.execute("UPDATE lifecycle SET status='retracted', reason=? WHERE logical_id=?", (f"retracted by {payload['version_id']}", payload["logical_id"]))
            elif event_type == "open_challenge":
                self.db.execute("UPDATE lifecycle SET challenge_state='open' WHERE version_id=?", (payload["version_id"],))
            elif event_type == "respond_to_challenge":
                target = (payload.get("metadata") or {}).get("responds_to")
                if isinstance(target, str):
                    column = "version_id" if HASH_RE.match(target) else "logical_id"
                    self.db.execute(f"UPDATE lifecycle SET challenge_state='responded' WHERE {column}=?", (target,))
        elif kind == "relation":
            self.db.execute("INSERT OR IGNORE INTO relations(id, source, predicate, target, json, sequence) VALUES(?,?,?,?,?,?)", (payload["id"], payload["source"], payload["predicate"], payload["target"], self._dump(payload), sequence))
            self.db.execute("INSERT OR IGNORE INTO objects(id, object_type, logical_id, json, sequence) VALUES(?,?,?,?,?)", (payload["id"], kind, None, self._dump(payload), sequence))
            if HASH_RE.match(payload["target"]):
                if payload["predicate"] == "supersedes":
                    self.db.execute("UPDATE lifecycle SET status='superseded', reason=? WHERE version_id=? AND status != 'retracted'", (f"superseded by {payload['source']}", payload["target"]))
                elif payload["predicate"] == "retracts":
                    self.db.execute("UPDATE lifecycle SET status='retracted', reason=? WHERE version_id=?", (f"retracted by {payload['source']}", payload["target"]))
                elif payload["predicate"] == "is_revision_of":
                    self.db.execute("UPDATE lifecycle SET status='revised', reason=? WHERE version_id=? AND status='active'", (f"revised by {payload['source']}", payload["target"]))
        else:
            identifier = payload["id"] if kind == "attestation" else payload["release_id"]
            self.db.execute("INSERT OR IGNORE INTO objects(id, object_type, logical_id, json, sequence) VALUES(?,?,?,?,?)", (identifier, kind, None, self._dump(payload), sequence))

    def rebuild(self) -> None:
        """Discard projections only; immutable event history remains untouched."""
        try:
            self.db.execute("DELETE FROM objects")
            self.db.execute("DELETE FROM relations")
            self.db.execute("DELETE FROM lifecycle")
            for row in self.db.execute("SELECT sequence, event_type, payload_json FROM events ORDER BY sequence").fetchall():
                self._project(row["event_type"], self._load(row["payload_json"]), row["sequence"])
        except BaseException:
            self.db.rollback()
            raise
        self.db.commit()

    # ------------------------------------------------------------------- reads

    def get(self, identifier: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT json FROM objects WHERE id = ?", (identifier,)).fetchone()
        if row: return self._load(row["json"])
        # A logical ID resolves to the preferred current version: the latest
        # version still marked active, else the latest ingested version.
        version = self._current_version(identifier)
        if version is None: return None
        row = self.db.execute("SELECT json FROM objects WHERE id = ?", (version,)).fetchone()
        return self._load(row["json"]) if row else None

    def lifecycle(self, identifier: str) -> dict[str, Any] | None:
        """The derived epistemic lifecycle of one exact version or logical ID."""
        row = self.db.execute("SELECT version_id, logical_id, status, challenge_state, reason FROM lifecycle WHERE version_id = ?", (identifier,)).fetchone()
        if row is None:
            version = self._current_version(identifier)
            if version is None: return None
            row = self.db.execute("SELECT version_id, logical_id, status, challenge_state, reason FROM lifecycle WHERE version_id = ?", (version,)).fetchone()
        return {key: row[key] for key in row.keys()} if row else None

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
            "lifecycle": self._lifecycle_map(context["objects"]),
        }

    def _lifecycle_map(self, items: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        result: dict[str, dict[str, Any]] = {}
        for item in items:
            version = item.get("version_id")
            if not version: continue
            state = self.lifecycle(version)
            if state: result[version] = state
        return result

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
        lifecycle_map = self._lifecycle_map(selected.values())
        challenges = []
        for item in selected.values():
            if item.get("kind") != "challenge":
                continue
            state = lifecycle_map.get(item.get("version_id"), {})
            if state.get("challenge_state") == "responded":
                continue
            content = item.get("content") if isinstance(item.get("content"), dict) else {}
            status = str(content.get("status", "open")).lower()
            if not status.startswith(("resolved", "closed")):
                challenges.append(item)
        floor = str(request.get("verification_floor", "unreviewed"))
        # Evidence floors count only attestations pinned to the exact version.
        # An attestation of version 1 says nothing about a later revision.
        passing_by_subject = {
            item["subject"] for item in attestations
            if item.get("verdict") == "passes" and (floor == "unreviewed" or item.get("kind") == floor)
        }
        evidence = []
        for item in selected.values():
            version = item.get("version_id")
            status = lifecycle_map.get(version, {}).get("status", "active")
            meets = status not in INACTIVE_STATUSES and (floor == "unreviewed" or version in passing_by_subject)
            evidence.append({"object": version, "floor": floor, "meets_floor": meets, "lifecycle": status})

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
            "lifecycle": lifecycle_map,
            "unresolved_challenges": challenges,
            "selection_reasons": reasons,
            "frontier": self.get_frontier(),
            "continuation": str(next_offset) if next_offset < len(scored) else None,
            "method": "exact identifiers + explainable lexical ranking + typed one-hop graph expansion",
        }

    def get_frontier(self) -> list[dict[str, Any]]:
        """Open questions, tasks, attempts, and challenges whose versions are
        still current: retracted, superseded, and revised versions drop out."""
        frontier = []
        for item in self.list("node"):
            if item.get("kind") not in FRONTIER_KINDS:
                continue
            state = self.lifecycle(item.get("version_id", "")) or {}
            if state.get("status", "active") != "active":
                continue
            frontier.append(item)
        return frontier

    def list_releases(self) -> list[dict[str, Any]]:
        return self.list("release")

    def find_prior_attempts(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        return self.list_objects(type="attempt", q=query, limit=limit)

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

    # ---------------------------------------------------------------- releases

    def create_release(self, name: str, includes: Iterable[str], actor: str = "local") -> dict[str, Any]:
        """Freeze referenced current objects into a content-addressed release."""
        groups: dict[str, list[str]] = {"nodes": [], "relations": [], "attestations": []}
        for identifier in includes:
            item = self.get(identifier)
            if not item: raise KeyError(f"release include not found: {identifier}")
            mapping = {"node": "nodes", "relation": "relations", "attestation": "attestations"}
            if item["object"] not in mapping: raise ValidationError(f"releases cannot include {item['object']} objects")
            groups[mapping[item["object"]]].append(item.get("version_id", item.get("id")))
        # Pull in attestations that target the selected exact versions (or, for
        # pre-pinning history, their stable logical IDs). This keeps a
        # root-derived release evidentially coherent without changing the
        # selected research nodes.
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
