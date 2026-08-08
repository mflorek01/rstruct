"""Command line entry point for the reconstructed experiment."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .benchmarking import build_tasks, freeze, run_agent, run_retrieval, verify_frozen
from .corpus import build_discovery, build_maxcut
from .discovery import collect_public_projects
from .representations import audit_equivalence, build as build_representations


def repository_root() -> Path:
    return Path(__file__).resolve().parents[3]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RSTRUCT A/B/C minimum-infrastructure experiment")
    sub = parser.add_subparsers(dest="command", required=True)
    collect = sub.add_parser("collect-public", help="freeze licensed public GitHub metadata")
    collect.add_argument("--per-query", type=int, default=25)
    sub.add_parser("build", help="run research and construct all representations")
    sub.add_parser("verify", help="audit equivalence and frozen hashes")
    freeze_parser = sub.add_parser("freeze", help="freeze benchmark inputs")
    freeze_parser.add_argument("--force", action="store_true")
    run = sub.add_parser("run", help="run retrieval diagnostic or external-agent benchmark")
    run.add_argument("--runner", choices=("retrieval", "agent"), default="retrieval")
    run.add_argument("--agent")
    run.add_argument("--repetitions", type=int, default=5)
    args = parser.parse_args(argv)
    root = repository_root()

    if args.command == "collect-public":
        rows = collect_public_projects(root / "discovery" / "sources" / "public-projects.json", args.per_query)
        result = {"public_projects": len(rows)}
    elif args.command == "build":
        maxcut = build_maxcut(root)
        discovery = build_discovery(root)
        representations = build_representations(root)
        tasks = build_tasks(root)
        result = {"maxcut": maxcut, "discovery": discovery, "representations": representations, "tasks": tasks, "equivalence": audit_equivalence(root)}
    elif args.command == "verify":
        result = {"equivalence": audit_equivalence(root)}
        frozen = root / "benchmark" / "frozen-manifest.json"
        if frozen.exists():
            result["frozen"] = verify_frozen(root)
    elif args.command == "freeze":
        result = freeze(root, force=args.force)
    elif args.runner == "retrieval":
        result = run_retrieval(root)
    else:
        if not args.agent:
            parser.error("--agent is required for --runner agent")
        result = run_agent(root, args.agent, args.repetitions)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

