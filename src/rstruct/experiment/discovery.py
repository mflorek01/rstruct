"""Wide-discovery corpus collection and controlled-fixture generation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import random
from typing import Any
from urllib.parse import quote
from urllib.request import Request, urlopen


SEARCH_QUERIES = (
    "max cut algorithm",
    "combinatorial optimization graph algorithms",
    "tabu search graph",
    "lean graph theory",
)


def collect_public_projects(output: Path, per_query: int = 25) -> list[dict[str, Any]]:
    """Freeze public GitHub repository metadata.

    Search results are realistic distractors/context, not scored scientific
    claims.  The controlled fixtures supply stable gold.  Only repositories
    reporting a license are retained, and exact API payload facts are recorded.
    """
    projects: dict[str, dict[str, Any]] = {}
    for query in SEARCH_QUERIES:
        url = f"https://api.github.com/search/repositories?q={quote(query)}&sort=updated&order=desc&per_page={per_query}"
        request = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "rstruct-experiment/1"})
        with urlopen(request, timeout=30) as response:
            payload = json.loads(response.read())
        for item in payload.get("items", []):
            license_info = item.get("license") or {}
            if not license_info.get("spdx_id") or license_info.get("spdx_id") == "NOASSERTION":
                continue
            full_name = item["full_name"]
            projects[full_name] = {
                "record_type": "public_repository_metadata",
                "full_name": full_name,
                "url": item["html_url"],
                "description": item.get("description") or "",
                "topics": item.get("topics") or [],
                "language": item.get("language"),
                "license_spdx": license_info.get("spdx_id"),
                "default_branch": item.get("default_branch"),
                "updated_at": item.get("updated_at"),
                "pushed_at": item.get("pushed_at"),
                "api_id": item.get("id"),
                "source_query": query,
                "scientific_claims_verified": False,
            }
    rows = [projects[key] for key in sorted(projects)]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"source": "GitHub Search API", "queries": SEARCH_QUERIES, "projects": rows}, indent=2) + "\n", encoding="utf-8")
    return rows


MECHANISMS = [
    ("breakout_penalty", ["breakout penalty", "dynamic edge penalties", "reactive memory"], "tabu"),
    ("eigenvector_bipartition", ["eigenvector bipartition", "Laplacian sign start", "spectral seed"], "spectral"),
    ("age_priority", ["oldest-move priority", "recency clock", "age tie rule"], "age"),
    ("strategic_oscillation", ["strategic oscillation", "controlled infeasibility", "boundary crossing"], "diversification"),
    ("multi_start", ["multi-start", "independent restarts", "random restart portfolio"], "restart"),
    ("perturb_descent", ["perturb-and-descend", "iterated local improvement", "kick search"], "iterated"),
    ("tenure_memory", ["short-term tenure memory", "move prohibition list", "tabu tenure"], "tabu"),
    ("family_selector", ["instance-family selector", "algorithm portfolio gate", "feature policy"], "adaptive"),
]
NEGATIVE_MECHANISMS = [
    ("unscaled_extra_restarts", "Apparent gains vanish when candidate-move evaluations are equalized."),
    ("dense_only_spectral_rule", "The rule reverses on sparse and geometric families; density scope is essential."),
    ("fixed_tenure_everywhere", "A single fixed tenure is neutral overall and harmful on noisy bipartite graphs."),
    ("wallclock_as_objective_budget", "Wall-clock rankings are machine-dependent and do not establish equal search effort."),
]


def controlled_projects(count: int = 280, seed: int = 2281) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    projects: list[dict[str, Any]] = []
    for index in range(count):
        mechanism, aliases, related = MECHANISMS[index % len(MECHANISMS)]
        negative_key, negative_text = NEGATIVE_MECHANISMS[index % len(NEGATIVE_MECHANISMS)]
        relevant = index < 64
        is_negative = relevant and index % 5 == 0
        is_formal = relevant and index % 11 == 0
        version = 2 if relevant and index % 7 == 0 else 1
        canonical_group = f"discovery-group-{index % 16:02d}" if relevant else f"decoy-{index:03d}"
        alias = aliases[index % len(aliases)]
        project_id = f"fixture-{index:03d}"
        if relevant:
            title = f"{alias.title()} for partition search"
            result = negative_text if is_negative else f"Tests {alias} as an implementation of the {mechanism} mechanism under controlled graph-family scope."
            domains = ["graph optimization", "maximum cut", related]
        else:
            decoy_topic = rng.choice(["image segmentation cut", "minimum cut", "circuit layout", "graph drawing", "Bayesian partition", "clustering"])
            title = f"{decoy_topic.title()} study {index:03d}"
            result = f"A controlled decoy about {decoy_topic}; terminology overlaps but the objective or mechanism differs."
            domains = [decoy_topic, "benchmark decoy"]
        anchor = f"discovery:{project_id}#result"
        projects.append({
            "record_type": "controlled_benchmark_fixture",
            "fixture_notice": "Synthetic discovery fixture; not a claim about real scientific literature.",
            "project_id": project_id,
            "title": title,
            "abstract": result,
            "result": result,
            "result_anchor": anchor,
            "mechanism": mechanism if relevant else "decoy",
            "aliases": aliases if relevant else [domains[0]],
            "domains": domains,
            "relevant": relevant,
            "negative_result": is_negative,
            "formal_artifact": is_formal,
            "artifact_style": "Lean proof" if is_formal else ("code-heavy" if index % 3 == 0 else "narrative-only"),
            "canonical_group": canonical_group,
            "revision": version,
            "current": version == 2 or not (relevant and index % 7 == 1),
            "depends_on": f"fixture-{max(0, index - 1):03d}" if relevant and index % 9 == 0 else None,
            "obscure": relevant and index >= 40,
        })
    return projects


def render_discovery(projects: list[dict[str, Any]], public_projects: list[dict[str, Any]], root: Path) -> list[Path]:
    paths: list[Path] = []
    controlled_root = root / "projects" / "controlled"
    public_root = root / "projects" / "public"
    controlled_root.mkdir(parents=True, exist_ok=True)
    public_root.mkdir(parents=True, exist_ok=True)
    for project in projects:
        path = controlled_root / f"{project['project_id']}.md"
        meta = json.dumps(project, sort_keys=True, ensure_ascii=False)
        path.write_text(
            f"# {project['title']}\n\n"
            f"> {project['fixture_notice']}\n\n"
            f"<!-- registry-meta {meta} -->\n\n"
            f"## Abstract {{#abstract}}\n\n{project['abstract']}\n\n"
            f"## Result {{#result}}\n\n{project['result']}\n\n"
            f"## Terminology {{#terminology}}\n\nAliases: {', '.join(project['aliases'])}. Mechanism: {project['mechanism']}.\n\n"
            f"## Provenance {{#provenance}}\n\nControlled fixture revision {project['revision']}; canonical group `{project['canonical_group']}`; current={str(project['current']).lower()}.\n",
            encoding="utf-8",
        )
        paths.append(path)
    for project in public_projects:
        slug = project["full_name"].replace("/", "--")
        path = public_root / f"{slug}.md"
        meta = json.dumps(project, sort_keys=True, ensure_ascii=False)
        path.write_text(
            f"# {project['full_name']}\n\n"
            f"<!-- registry-meta {meta} -->\n\n"
            f"## Repository metadata {{#metadata}}\n\n{project['description'] or 'No description supplied.'}\n\n"
            f"URL: {project['url']}  \nLicense: {project['license_spdx']}  \n"
            f"Language: {project['language']}  \nUpdated: {project['updated_at']}\n\n"
            "This record freezes public repository metadata only. It does not assert that the repository's scientific claims were reproduced or verified.\n",
            encoding="utf-8",
        )
        paths.append(path)
    manifest = {
        "schema": "discovery-corpus/v1",
        "controlled_fixture_count": len(projects),
        "public_repository_count": len(public_projects),
        "warning": "Controlled fixtures provide gold; public metadata provides realistic independent-project noise and is not treated as verified science.",
        "documents": [str(path.relative_to(root)).replace("\\", "/") for path in paths],
        "sha256": hashlib.sha256("\n".join(str(path) for path in paths).encode()).hexdigest(),
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return paths

