"""A dependency-free HTTP access layer for a local RSTRUCT repository.

The server deliberately knows very little about persistence.  ``QueryService``
adapts the small read surface exposed by the reference store and makes the
browser and HTTP API useful for in-memory stores used in tests as well.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import mimetypes
import os
import re
import threading
from collections import deque
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qs, unquote, urlparse


API_VERSION = "0.1"
_IDENTIFIER = re.compile(r"^[A-Za-z0-9._:@/+-]+$")


class NotFoundError(KeyError):
    """Raised when a requested research object does not exist."""


class AccessError(ValueError):
    """Raised for malformed access-layer input."""


def as_json(value: Any) -> Any:
    """Convert conventional store values into JSON-safe values."""
    if dataclasses.is_dataclass(value):
        value = dataclasses.asdict(value)
    if isinstance(value, Mapping):
        return {str(key): as_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [as_json(item) for item in value]
    if hasattr(value, "model_dump"):
        return as_json(value.model_dump())
    if hasattr(value, "__dict__") and not isinstance(value, type):
        return as_json(vars(value))
    return value


def object_id(item: Mapping[str, Any]) -> str:
    for key in ("id", "object_id", "version_id", "logical_id", "identifier"):
        if item.get(key) is not None:
            return str(item[key])
    raise AccessError("research object has no identifier")


def object_type(item: Mapping[str, Any]) -> str:
    for key in ("type", "object_type", "kind", "node_type"):
        if item.get(key):
            return str(item[key]).lower()
    return "unknown"


def normalise_object(value: Any) -> dict[str, Any]:
    item = as_json(value)
    if not isinstance(item, dict):
        raise AccessError("store returned a non-object value")
    item = dict(item)
    item.setdefault("id", object_id(item))
    # Protocol nodes are stored as ``object: node`` and gain their display
    # type from the node kind; relations are graph edges, not cards.
    if item.get("object") == "node":
        item["type"] = str(item.get("kind", "unknown")).lower()
        if not item.get("summary"):
            content = item.get("content")
            if isinstance(content, Mapping):
                item["summary"] = str(content.get("summary") or content.get("text") or content.get("statement") or "")
            elif content is not None:
                item["summary"] = str(content)
    elif item.get("object") == "attestation":
        item["type"] = "attestation"
        item.setdefault("title", f"{item.get('kind', 'attestation')}: {item.get('subject', '')}".rstrip(":"))
    elif item.get("object") == "release":
        item["type"] = "release"
        item.setdefault("title", item.get("name", "release"))
    else:
        item.setdefault("type", object_type(item))
    item["id"] = str(item["id"])
    item["type"] = str(item["type"]).lower()
    return item


def object_text(item: Mapping[str, Any]) -> str:
    fields = ("title", "label", "summary", "statement", "content", "description", "body")
    return " ".join(str(item.get(field, "")) for field in fields).lower()


def relation_targets(item: Mapping[str, Any]) -> list[str]:
    """Extract IDs from the tolerant relationship shapes used by early clients."""
    found: list[str] = []
    candidate_keys = (
        "depends_on", "dependencies", "supports", "supported_by", "challenges",
        "challenged_by", "derived_from", "references", "relations", "links",
        "targets", "object_ids", "inputs", "outputs",
    )
    for key in candidate_keys:
        raw = item.get(key)
        if raw is None:
            continue
        if isinstance(raw, (str, int)):
            found.append(str(raw))
            continue
        if isinstance(raw, Mapping):
            raw = [raw]
        if isinstance(raw, Iterable):
            for value in raw:
                if isinstance(value, Mapping):
                    target = value.get("target") or value.get("to") or value.get("object_id") or value.get("id")
                    if target is not None:
                        found.append(str(target))
                elif value is not None:
                    found.append(str(value))
    return list(dict.fromkeys(found))


class QueryService:
    """Compatibility adapter over a RSTRUCT store.

    Preferred store methods are ``list_objects``, ``get_object``,
    ``get_dependency_closure``, ``resolve_context``, ``get_frontier``,
    ``list_releases``, and ``ingest_proposed_event``.  Reasonable fallbacks
    keep the explorer working with the reference JSON store and tiny demos.
    """

    def __init__(self, store: Any):
        self.store = store
        self._owner_thread = threading.get_ident()
        self._thread_stores: dict[int, Any] = {}

    def _active_store(self) -> Any:
        """Return a connection safe for the current HTTP worker.

        SQLite's default connections are thread-affine.  The reference store
        exposes its database path, so the explorer opens a short-lived
        per-worker Store projection when an application starts its server in a
        background thread (as notebooks and test harnesses commonly do).
        """
        thread_id = threading.get_ident()
        if thread_id == self._owner_thread:
            return self.store
        if thread_id not in self._thread_stores and hasattr(self.store, "path"):
            try:
                self._thread_stores[thread_id] = type(self.store)(self.store.path)
            except Exception:
                self._thread_stores[thread_id] = self.store
        return self._thread_stores.get(thread_id, self.store)

    def close(self) -> None:
        for store in self._thread_stores.values():
            close = getattr(store, "close", None)
            if callable(close) and store is not self.store:
                close()
        self._thread_stores.clear()

    def _call(self, names: Iterable[str], *args: Any, **kwargs: Any) -> Any:
        for name in names:
            fn = getattr(self._active_store(), name, None)
            if callable(fn):
                try:
                    return fn(*args, **kwargs)
                except TypeError:
                    # Early stores often only accept positional arguments.
                    if kwargs:
                        return fn(*args)
                    raise
        return None

    def list_objects(self, *, type: str | None = None, q: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        raw = self._call(("list_objects", "objects", "all_objects"), type=type, q=q, limit=limit)
        # The reference Store separates graph relations from displayed objects.
        active_store = self._active_store()
        if raw is None and callable(getattr(active_store, "list", None)):
            raw = []
            for protocol_type in ("node", "attestation", "release"):
                raw.extend(active_store.list(protocol_type))
        if raw is None:
            raw = getattr(active_store, "objects", None)
        if isinstance(raw, Mapping):
            raw = raw.values()
        raw = raw or []
        # Relations are intentionally queried through graph/context endpoints.
        # They should not appear as opaque cards in the research-object index.
        items = [normalise_object(item) for item in raw if as_json(item).get("object") != "relation"]
        if type:
            items = [item for item in items if item["type"] == type.lower()]
        if q:
            needle = q.lower().strip()
            items = [item for item in items if needle in object_text(item) or needle in item["id"].lower()]
        return items[: max(1, min(int(limit), 1000))]

    def get_object(self, identifier: str) -> dict[str, Any]:
        if not identifier or not _IDENTIFIER.match(identifier):
            raise AccessError("invalid object identifier")
        value = self._call(("get_object", "get", "read_object"), identifier)
        if value is not None:
            return normalise_object(value)
        for item in self.list_objects(limit=1000):
            if item["id"] == identifier:
                return item
        raise NotFoundError(identifier)

    def dependency_closure(self, identifier: str, depth: int = 2) -> dict[str, Any]:
        depth = max(0, min(int(depth), 8))
        direct = self._call(("get_dependency_closure", "dependency_closure", "dependencies", "context"), identifier, depth=depth)
        if direct is not None:
            payload = as_json(direct)
            if isinstance(payload, Mapping) and "objects" in payload and "relations" in payload:
                nodes = [normalise_object(item) for item in payload["objects"]]
                edges = [
                    {"id": str(rel.get("id", "")), "from": str(rel["source"]), "to": str(rel["target"]), "kind": str(rel.get("predicate", "related"))}
                    for rel in payload["relations"]
                ]
                focus = normalise_object(payload.get("focus", nodes[0] if nodes else {"id": identifier}))
                return {"root": focus["id"], "focus": focus, "nodes": nodes, "edges": edges}
            if isinstance(payload, Mapping) and "nodes" in payload:
                return dict(payload)
            nodes = [normalise_object(item) for item in (payload or [])]
            return {"root": identifier, "nodes": nodes, "edges": self._edges(nodes)}
        root = self.get_object(identifier)
        all_items = {item["id"]: item for item in self.list_objects(limit=1000)}
        nodes: dict[str, dict[str, Any]] = {root["id"]: root}
        pending = deque([(root, 0)])
        while pending:
            item, level = pending.popleft()
            if level >= depth:
                continue
            for target in relation_targets(item):
                child = all_items.get(target)
                if child and child["id"] not in nodes:
                    nodes[child["id"]] = child
                    pending.append((child, level + 1))
        result = list(nodes.values())
        return {"root": identifier, "nodes": result, "edges": self._edges(result)}

    @staticmethod
    def _edges(items: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
        ids = {str(item.get("id")) for item in items}
        edges: list[dict[str, str]] = []
        for item in items:
            for target in relation_targets(item):
                if target in ids:
                    edges.append({"from": str(item["id"]), "to": target, "kind": "related"})
        return edges

    def resolve_context(self, request: Mapping[str, Any]) -> Any:
        question = str(request.get("question") or request.get("query") or "").strip()
        if not question:
            raise AccessError("question is required")
        result = self._call(("resolve_context", "context"), request)
        if result is None:
            result = self._call(("resolve_context", "context"), question)
        if result is not None:
            payload = as_json(result)
            if isinstance(payload, Mapping):
                payload = dict(payload)
                if isinstance(payload.get("objects"), list):
                    payload["objects"] = [
                        normalise_object(item) for item in payload["objects"]
                        if isinstance(as_json(item), Mapping) and as_json(item).get("object") != "relation"
                    ]
                if isinstance(payload.get("frontier"), list):
                    payload["frontier"] = [normalise_object(item) for item in payload["frontier"]]
            return payload
        terms = [term for term in re.findall(r"[A-Za-z0-9_'-]+", question.lower()) if len(term) > 2]
        candidates = self.list_objects(limit=1000)
        scored = []
        for item in candidates:
            text = object_text(item)
            score = sum(term in text for term in terms)
            if score:
                scored.append((score, item))
        scored.sort(key=lambda entry: (-entry[0], entry[1]["id"]))
        selected = [item for _, item in scored[: int(request.get("limit", 12))]]
        return {
            "question": question,
            "objective": request.get("objective"),
            "verification_floor": request.get("verification_floor", "unreviewed"),
            "objects": selected,
            "frontier": self.frontier(),
            "method": "local lexical fallback",
        }

    def frontier(self) -> list[dict[str, Any]]:
        result = self._call(("get_frontier", "frontier", "list_frontier"))
        if result is not None:
            return [normalise_object(item) for item in result]
        return [item for item in self.list_objects(limit=1000) if item["type"] in {"question", "task", "attempt", "challenge"}]

    def releases(self) -> list[dict[str, Any]]:
        result = self._call(("list_releases", "releases"))
        if result is None:
            result = [item for item in self.list_objects(limit=1000) if item["type"] == "release"]
        return [normalise_object(item) for item in result]

    def prior_attempts(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        result = self._call(("find_prior_attempts", "prior_attempts"), query, limit=limit)
        if result is not None:
            return [normalise_object(item) for item in result]
        return self.list_objects(type="attempt", q=query, limit=limit)

    def lifecycle(self, identifier: str) -> dict[str, Any]:
        if not identifier or not _IDENTIFIER.match(identifier):
            raise AccessError("invalid object identifier")
        result = self._call(("lifecycle",), identifier)
        if result is None:
            raise NotFoundError(identifier)
        return as_json(result)

    def ingest_proposed_event(self, event: Mapping[str, Any]) -> Any:
        if not isinstance(event, Mapping):
            raise AccessError("event must be an object")
        if not event.get("object"):
            raise AccessError("a full RSTRUCT protocol object is required (object field missing)")
        result = self._call(("ingest_proposed_event", "ingest_event", "propose_event", "append_event", "append"), dict(event), actor=str(event.get("actor", "local")))
        if result is None:
            raise AccessError("this store is read-only and cannot accept proposed events")
        return as_json(result)


class RstructHandler(BaseHTTPRequestHandler):
    """HTTP JSON and static-file handler; configure with ``service`` and ``web_root``.

    The server intentionally sends no CORS headers: the bundled explorer is
    same-origin, and other webpages running in a local browser should not be
    able to read from or write to a private research repository.
    """

    service: QueryService
    web_root: Path
    write_token: str | None = None
    server_version = "RSTRUCT/0.1"

    def log_message(self, format: str, *args: Any) -> None:  # pragma: no cover - quiet library server
        return

    def _send_json(self, payload: Any, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _error(self, status: int, message: str) -> None:
        self._send_json({"error": message, "status": status}, status)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 2_000_000:
            raise AccessError("request body is too large")
        try:
            value = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError as error:
            raise AccessError("request body must be JSON") from error
        if not isinstance(value, dict):
            raise AccessError("request body must be a JSON object")
        return value

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Allow", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        try:
            parsed = urlparse(self.path)
            route = parsed.path
            query = parse_qs(parsed.query)
            if route == "/health":
                self._send_json({"ok": True, "service": "rstruct", "api_version": API_VERSION})
                return
            if route == "/api/objects":
                self._send_json({"objects": self.service.list_objects(type=_one(query, "type"), q=_one(query, "q"), limit=_number(query, "limit", 200))})
                return
            if route == "/api/frontier":
                self._send_json({"frontier": self.service.frontier()})
                return
            if route == "/api/releases":
                self._send_json({"releases": self.service.releases()})
                return
            if route == "/api/graph":
                root = _one(query, "root") or _one(query, "id")
                if not root:
                    raise AccessError("root query parameter is required")
                self._send_json(self.service.dependency_closure(root, _number(query, "depth", 2)))
                return
            match = re.fullmatch(r"/api/objects/([^/]+)(?:/(dependencies|graph|lifecycle))?", route)
            if match:
                identifier, operation = unquote(match.group(1)), match.group(2)
                if operation == "lifecycle":
                    self._send_json(self.service.lifecycle(identifier))
                elif operation:
                    self._send_json(self.service.dependency_closure(identifier, _number(query, "depth", 2)))
                else:
                    self._send_json(self.service.get_object(identifier))
                return
            self._serve_static(route)
        except NotFoundError:
            self._error(404, "research object not found")
        except AccessError as error:
            self._error(400, str(error))
        except Exception as error:  # pragma: no cover - protect an interactive explorer
            self._error(500, f"access-layer error: {error}")

    def do_POST(self) -> None:  # noqa: N802
        try:
            route = urlparse(self.path).path
            body = self._body()
            if route == "/api/context":
                self._send_json(self.service.resolve_context(body))
                return
            if route == "/api/events/proposed":
                if not self.write_token:
                    self._error(403, "writes are disabled; restart the server with --allow-writes")
                    return
                supplied = self.headers.get("Authorization", "")
                if supplied != f"Bearer {self.write_token}" and self.headers.get("X-RSTRUCT-Token") != self.write_token:
                    self._error(401, "a valid write token is required (Authorization: Bearer <token>)")
                    return
                self._send_json({"accepted": self.service.ingest_proposed_event(body)}, 202)
                return
            self._error(404, "endpoint not found")
        except AccessError as error:
            self._error(400, str(error))
        except Exception as error:  # pragma: no cover
            self._error(500, f"access-layer error: {error}")

    def _serve_static(self, route: str) -> None:
        requested = "index.html" if route in {"/", ""} else route.lstrip("/")
        path = (self.web_root / requested).resolve()
        if self.web_root.resolve() not in path.parents and path != self.web_root.resolve():
            self._error(403, "invalid asset path")
            return
        if not path.is_file():
            self._error(404, "endpoint or asset not found")
            return
        payload = path.read_bytes()
        mime, _ = mimetypes.guess_type(str(path))
        self.send_response(200)
        self.send_header("Content-Type", (mime or "application/octet-stream") + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def _one(query: Mapping[str, list[str]], key: str) -> str | None:
    return query.get(key, [None])[0]


def _number(query: Mapping[str, list[str]], key: str, default: int) -> int:
    try:
        return int(_one(query, key) or default)
    except ValueError:
        return default


class RstructHTTPServer(ThreadingHTTPServer):
    def server_close(self) -> None:
        service = getattr(self, "rstruct_service", None)
        if service:
            service.close()
        super().server_close()


def make_server(store: Any, host: str = "127.0.0.1", port: int = 8787, web_root: str | Path | None = None, write_token: str | None = None) -> RstructHTTPServer:
    root = Path(web_root) if web_root else Path(__file__).resolve().parents[2] / "web"
    service = QueryService(store)
    handler = type("ConfiguredRstructHandler", (RstructHandler,), {"service": service, "web_root": root, "write_token": write_token})
    server = RstructHTTPServer((host, port), handler)
    server.rstruct_service = service
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="serve a local RSTRUCT repository")
    parser.add_argument("repository", help="directory passed to rstruct.store.Store")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8787, type=int)
    parser.add_argument("--allow-writes", action="store_true", help="enable the proposed-event endpoint behind a bearer token")
    parser.add_argument("--token", help="write token; omit to generate a random one when --allow-writes is set")
    args = parser.parse_args(argv)
    try:
        from .store import Store  # Imported here so the access layer stays independently testable.
    except ImportError as error:  # pragma: no cover
        parser.error(f"RSTRUCT store is unavailable: {error}")
    write_token = None
    if args.allow_writes:
        import secrets
        write_token = args.token or secrets.token_urlsafe(24)
    server = make_server(Store(args.repository), args.host, args.port, write_token=write_token)
    print(f"RSTRUCT explorer: http://{args.host}:{args.port}")
    if write_token:
        print(f"Proposed-event writes enabled. Send header: Authorization: Bearer {write_token}")
    else:
        print("Proposed-event writes are disabled (start with --allow-writes to enable).")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
