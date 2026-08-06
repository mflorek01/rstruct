"""Reference CLI. It intentionally keeps authority local: no remote writes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .canonical import canonical_bytes
from .models import NODE_KINDS, ValidationError, validate
from .store import Store


def _read(path: str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError: raise ValueError(f"file not found: {path}")
    except json.JSONDecodeError as exc: raise ValueError(f"{path}:{exc.lineno}:{exc.colno}: invalid JSON: {exc.msg}") from exc


def _print(value: Any) -> None: sys.stdout.buffer.write(canonical_bytes(value) + b"\n")


def _items(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, list): return raw
    if isinstance(raw, dict) and "events" in raw and isinstance(raw["events"], list): return raw["events"]
    if isinstance(raw, dict) and raw.get("profile") == "rstruct-release-bundle/v0.1":
        result = []
        for key in ("nodes", "relations", "attestations"):
            entries = raw.get(key, [])
            if not isinstance(entries, list): raise ValueError(f"{key} must be an array")
            result.extend(entries)
        if not isinstance(raw.get("release"), dict): raise ValueError("release bundle must contain a release object")
        result.append(raw["release"])
        return result
    if isinstance(raw, dict) and not raw.get("object"):
        result: list[dict[str, Any]] = []
        for key in ("nodes", "relations", "attestations", "releases"):
            entries = raw.get(key, [])
            if not isinstance(entries, list): raise ValueError(f"{key} must be an array")
            result.extend(entries)
        if result: return result
    return [raw]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rstruct", description="RSTRUCT v0.1 local reference implementation")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init", help="create a local append-only SQLite store"); p.add_argument("db")
    p = sub.add_parser("validate", help="validate friendly JSON without writing"); p.add_argument("input")
    p = sub.add_parser("ingest", help="validate and append trusted local objects/events"); p.add_argument("db"); p.add_argument("input"); p.add_argument("--actor", default="local")
    p = sub.add_parser("list", help="list projected objects or event history"); p.add_argument("db"); p.add_argument("--type", choices=["node", "relation", "attestation", "release", "events", *sorted(NODE_KINDS)])
    p = sub.add_parser("get", help="get by immutable or logical ID"); p.add_argument("db"); p.add_argument("id")
    p = sub.add_parser("lifecycle", help="show the derived lifecycle of an object"); p.add_argument("db"); p.add_argument("id")
    p = sub.add_parser("context", help="traverse an object or resolve lexical research context"); p.add_argument("db"); p.add_argument("id", nargs="?"); p.add_argument("--question"); p.add_argument("--depth", type=int, default=1); p.add_argument("--budget", type=int, default=12)
    p = sub.add_parser("release", help="freeze included objects into a release"); p.add_argument("db"); p.add_argument("--name"); p.add_argument("--include", action="append"); p.add_argument("--root"); p.add_argument("--actor", default="local"); p.add_argument("--output")
    p = sub.add_parser("export", help="export canonical event history"); p.add_argument("db"); p.add_argument("--output")
    p = sub.add_parser("serve", help="serve the local read/proposal HTTP adapter"); p.add_argument("db"); p.add_argument("--port", type=int, default=8787); p.add_argument("--allow-writes", action="store_true"); p.add_argument("--token")
    p = sub.add_parser("git-connect", help="describe a git repository as a connected source"); p.add_argument("db"); p.add_argument("--repo", required=True); p.add_argument("--name")
    p = sub.add_parser("git-freeze", help="freeze one file at one commit into a citable artifact"); p.add_argument("db"); p.add_argument("--repo", required=True); p.add_argument("--path", required=True); p.add_argument("--rev", default="HEAD"); p.add_argument("--evidence-for", dest="evidence_for")
    p = sub.add_parser("git-verify", help="re-fetch a frozen reference and attest the result"); p.add_argument("db"); p.add_argument("id"); p.add_argument("--repo", required=True)
    p = sub.add_parser("lean-import", help="import a Lean 4 file as claims, proofs, and kernel attestations"); p.add_argument("db"); p.add_argument("--file", required=True); p.add_argument("--question"); p.add_argument("--no-check", action="store_true", help="skip the kernel run; every attestation becomes inconclusive")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            with Store(args.db): pass
            _print({"ok": True, "db": str(Path(args.db))}); return 0
        if args.command == "validate":
            checked = [validate(item) for item in _items(_read(args.input))]
            _print({"ok": True, "objects": checked}); return 0
        if args.command == "serve":
            # The protocol owns no network authority. This merely starts the
            # bundled local read/proposal adapter over this trusted store.
            from .server import main as serve_main
            serve_args = [args.db, "--port", str(args.port)]
            if args.allow_writes: serve_args.append("--allow-writes")
            if args.token: serve_args.extend(["--token", args.token])
            return serve_main(serve_args)
        with Store(args.db) as store:
            if args.command == "ingest":
                # The whole bundle is validated, pinned, and reference-checked
                # before any event is appended; failure leaves the store as-is.
                appended = store.ingest_bundle(_items(_read(args.input)), args.actor)
                _print({"ok": True, "events": appended}); return 0
            if args.command == "list": _print(store.list(args.type)); return 0
            if args.command == "get":
                value = store.get(args.id)
                if not value: raise KeyError(f"no object found for {args.id}")
                _print(value); return 0
            if args.command == "lifecycle":
                state = store.lifecycle(args.id)
                if not state: raise KeyError(f"no lifecycle recorded for {args.id}")
                _print(state); return 0
            if args.command == "git-connect":
                from .gitconn import connect
                _print(connect(store, args.repo, args.name)); return 0
            if args.command == "git-freeze":
                from .gitconn import freeze
                _print(freeze(store, args.repo, args.path, args.rev, evidence_for=args.evidence_for)); return 0
            if args.command == "git-verify":
                from .gitconn import verify
                _print(verify(store, args.id, args.repo)); return 0
            if args.command == "lean-import":
                from .lean import import_file
                _print(import_file(store, args.file, question=args.question, check=not args.no_check)); return 0
            if args.command == "context":
                if args.question: _print(store.resolve_context({"question": args.question, "budget": args.budget})); return 0
                if not args.id: raise ValueError("context requires an ID or --question")
                _print(store.context(args.id, args.depth)); return 0
            if args.command == "release":
                includes = args.include or []
                if args.root:
                    includes.extend(item.get("version_id", item.get("id")) for item in store.context(args.root, 8)["objects"])
                    includes.extend(item["id"] for item in store.context(args.root, 8)["relations"])
                if not includes: raise ValueError("release requires --include or --root")
                release = store.create_release(args.name or (args.root or "release"), list(dict.fromkeys(includes)), args.actor)
                if args.output: Path(args.output).write_bytes(canonical_bytes(store.release_bundle(release["release_id"])) + b"\n")
                _print(release); return 0
            if args.command == "export":
                data = store.export()
                if args.output: Path(args.output).write_bytes(canonical_bytes(data) + b"\n")
                else: _print(data)
                return 0
    except (ValidationError, ValueError, KeyError) as exc:
        print("rstruct: error: " + str(exc), file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__": raise SystemExit(main())
