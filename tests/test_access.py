"""End-to-end checks for the deliberately small RSTRUCT access layer."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rstruct.mcp import McpAdapter, serve_stdio  # noqa: E402
from rstruct.server import QueryService, make_server  # noqa: E402
from rstruct.store import Store  # noqa: E402


class AccessLayerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "demo.sqlite")
        self.question = self.add_node("question", "goldbach", "Goldbach's conjecture", "Does every even integer above 2 have a two-prime decomposition?")
        self.attempt = self.add_node("attempt", "goldbach-parity", "Parity route", "A parity argument does not close the remaining gap.")
        self.claim = self.add_node("claim", "goldbach-bound", "Verified computational range", "The conjecture holds in a finite checked range.")
        self.store.append({"object": "relation", "source": self.attempt["version_id"], "predicate": "attempts_to_resolve", "target": self.question["version_id"]})
        self.store.append({"object": "relation", "source": self.claim["version_id"], "predicate": "supports", "target": self.question["version_id"]})

    def tearDown(self) -> None:
        self.store.close()
        self.temp.cleanup()

    def add_node(self, kind: str, slug: str, title: str, content: str) -> dict[str, object]:
        logical_id = f"rstruct:math:{slug}"
        self.store.append({"object": "node", "logical_id": logical_id, "kind": kind, "title": title, "content": content})
        return self.store.get(logical_id)

    def test_service_expands_protocol_nodes_and_exposes_graph_edges(self) -> None:
        service = QueryService(self.store)
        objects = service.list_objects()
        self.assertEqual({item["type"] for item in objects}, {"question", "attempt", "claim"})
        self.assertEqual(service.get_object("rstruct:math:goldbach")["id"], self.question["version_id"])
        graph = service.dependency_closure(self.question["version_id"], depth=1)
        self.assertEqual(graph["root"], self.question["version_id"])
        self.assertEqual(len(graph["nodes"]), 3)
        self.assertEqual({edge["kind"] for edge in graph["edges"]}, {"attempts_to_resolve", "supports"})

    def test_context_and_proposed_object_ingestion(self) -> None:
        service = QueryService(self.store)
        context = service.resolve_context({"question": "Goldbach parity attempt", "limit": 5})
        self.assertTrue(context["objects"])
        event = service.ingest_proposed_event({"object": "node", "logical_id": "rstruct:math:goldbach-frontier", "kind": "task", "title": "Try a sieve route"})
        self.assertEqual(event["object"], "event")
        self.assertEqual(service.get_object("rstruct:math:goldbach-frontier")["type"], "task")

    def test_http_api_serves_objects_context_static_ui_and_writes(self) -> None:
        server = make_server(self.store, port=0, web_root=ROOT / "web")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            connection = HTTPConnection("127.0.0.1", port, timeout=3)
            connection.request("GET", "/health")
            self.assertTrue(json.loads(connection.getresponse().read())["ok"])
            connection.request("GET", "/api/objects?type=attempt")
            self.assertEqual(len(json.loads(connection.getresponse().read())["objects"]), 1)
            connection.request("GET", f"/api/objects/{self.question['version_id']}/dependencies?depth=1")
            self.assertEqual(len(json.loads(connection.getresponse().read())["edges"]), 2)
            payload = json.dumps({"question": "Goldbach"})
            connection.request("POST", "/api/context", payload, {"Content-Type": "application/json"})
            self.assertTrue(json.loads(connection.getresponse().read())["objects"])
            connection.request("GET", "/")
            page = connection.getresponse().read().decode("utf-8")
            self.assertIn("RSTRUCT", page)
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)

    def test_http_writes_require_a_token(self) -> None:
        server = make_server(self.store, port=0, web_root=ROOT / "web", write_token="secret-token")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        proposal = json.dumps({"object": "node", "logical_id": "rstruct:task:tokened", "kind": "task", "title": "Token-gated write"})
        try:
            connection = HTTPConnection("127.0.0.1", port, timeout=3)
            connection.request("POST", "/api/events/proposed", proposal, {"Content-Type": "application/json"})
            self.assertEqual(connection.getresponse().status, 401)
            connection.request("POST", "/api/events/proposed", proposal, {"Content-Type": "application/json", "Authorization": "Bearer secret-token"})
            self.assertEqual(connection.getresponse().status, 202)
            connection.request("GET", "/health")
            response = connection.getresponse()
            response.read()
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)

    def test_http_writes_disabled_without_token(self) -> None:
        server = make_server(self.store, port=0, web_root=ROOT / "web")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        try:
            connection = HTTPConnection("127.0.0.1", port, timeout=3)
            proposal = json.dumps({"object": "node", "logical_id": "rstruct:task:blocked", "kind": "task", "title": "Blocked write"})
            connection.request("POST", "/api/events/proposed", proposal, {"Content-Type": "application/json"})
            self.assertEqual(connection.getresponse().status, 403)
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)

    def test_mcp_tools_are_read_first_and_stdio_json_rpc(self) -> None:
        adapter = McpAdapter(self.store)
        listed = adapter.dispatch({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual({tool["name"] for tool in listed["result"]["tools"]}, {"resolve_context", "get_object", "get_dependency_closure", "find_prior_attempts", "get_frontier"})
        reply = adapter.dispatch({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_object", "arguments": {"id": "rstruct:math:goldbach"}}})
        self.assertIn("Goldbach", reply["result"]["content"][0]["text"])
        incoming = io.StringIO('{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"get_frontier","arguments":{}}}\n')
        outgoing = io.StringIO()
        serve_stdio(self.store, incoming, outgoing)
        self.assertEqual(json.loads(outgoing.getvalue())["id"], 3)


if __name__ == "__main__":
    unittest.main()
