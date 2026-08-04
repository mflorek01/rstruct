"""Read-first JSON-RPC stdio adapter for RSTRUCT.

It intentionally exposes query tools only.  Proposed event ingestion remains a
separate explicit HTTP endpoint so agents cannot silently mutate a repository.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable, Mapping

from .server import AccessError, NotFoundError, QueryService


TOOLS = [
    {"name": "resolve_context", "description": "Find structured research context for a question.", "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}, "objective": {"type": "string"}, "assumptions": {"type": "array", "items": {"type": "string"}}, "verification_floor": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, "required": ["question"]}},
    {"name": "get_object", "description": "Read a research object by immutable or logical identifier.", "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "get_dependency_closure", "description": "Read linked research objects and relationships around an object.", "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}, "depth": {"type": "integer", "minimum": 0, "maximum": 8}}, "required": ["id"]}},
    {"name": "find_prior_attempts", "description": "Find earlier attempts relevant to a query, including useful negative results.", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, "required": ["query"]}},
    {"name": "get_frontier", "description": "List unresolved questions, active attempts, and challenges.", "inputSchema": {"type": "object", "properties": {}}},
]


def tool_result(value: Any) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False, indent=2, default=str)}], "structuredContent": value}


class McpAdapter:
    def __init__(self, store: Any):
        self.service = QueryService(store)
        self.handlers: dict[str, Callable[[Mapping[str, Any]], Any]] = {
            "resolve_context": lambda p: self.service.resolve_context(p),
            "get_object": lambda p: self.service.get_object(str(p["id"])),
            "get_dependency_closure": lambda p: self.service.dependency_closure(str(p["id"]), int(p.get("depth", 2))),
            "find_prior_attempts": lambda p: {"attempts": self.service.prior_attempts(str(p["query"]), int(p.get("limit", 20)))},
            "get_frontier": lambda p: {"frontier": self.service.frontier()},
        }

    def dispatch(self, request: Mapping[str, Any]) -> dict[str, Any] | None:
        request_id = request.get("id")
        method = request.get("method")
        if method == "notifications/initialized":
            return None
        if method == "initialize":
            result = {"protocolVersion": request.get("params", {}).get("protocolVersion", "2025-03-26"), "capabilities": {"tools": {}}, "serverInfo": {"name": "rstruct", "version": "0.1"}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = request.get("params", {})
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if name not in self.handlers:
                return self._error(request_id, -32602, f"unknown RSTRUCT tool: {name}")
            if not isinstance(arguments, Mapping):
                return self._error(request_id, -32602, "tool arguments must be an object")
            try:
                result = tool_result(self.handlers[name](arguments))
            except (KeyError, AccessError, NotFoundError) as error:
                return self._error(request_id, -32602, str(error))
        else:
            return self._error(request_id, -32601, f"method not found: {method}")
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def serve_stdio(store: Any, input_stream: Any = sys.stdin, output_stream: Any = sys.stdout) -> None:
    adapter = McpAdapter(store)
    for line in input_stream:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            if not isinstance(request, Mapping):
                raise ValueError("JSON-RPC request must be an object")
            response = adapter.dispatch(request)
        except (ValueError, json.JSONDecodeError) as error:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(error)}}
        if response is not None:
            output_stream.write(json.dumps(response, ensure_ascii=False, default=str) + "\n")
            output_stream.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RSTRUCT read-first MCP server")
    parser.add_argument("repository", help="directory passed to rstruct.store.Store")
    args = parser.parse_args(argv)
    from .store import Store
    serve_stdio(Store(args.repository))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
