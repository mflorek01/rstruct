"""Read-first git connector.

Implements the first substrate connector from docs/CONNECTORS.md: a git
repository (local clone of anything, including GitHub) becomes a described
source, and exact revisions of its files become citable, digest-verified
artifact nodes with fetch attestations. The connector never writes to the
repository and never stores credentials; for remote services, access is
whatever the owner granted to the clone.
"""

from __future__ import annotations

import hashlib
import mimetypes
import re
import subprocess
from pathlib import Path
from typing import Any

from .profiles import EXTERNAL_REF_PROFILE, SOURCE_PROFILE

ACTOR = "rstruct-git-connector"


class ConnectorError(ValueError):
    """A git connector failure the caller can act on."""


def _git(repo: str | Path, *args: str) -> bytes:
    try:
        result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=60)
    except FileNotFoundError as exc:
        raise ConnectorError("git is not installed or not on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise ConnectorError(f"git {' '.join(args)} timed out") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise ConnectorError(f"git {' '.join(args)} failed: {detail[0] if detail else 'unknown error'}")
    return result.stdout


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._~-]+", "-", text).strip("-").lower()
    return cleaned[:120] or "unnamed"


def _locator(repo: str | Path) -> str:
    try:
        remote = _git(repo, "remote", "get-url", "origin").decode("utf-8").strip()
        if remote:
            return remote
    except ConnectorError:
        pass
    return Path(repo).resolve().as_posix()


def source_logical_id(repo: str | Path, name: str | None = None) -> str:
    return f"rstruct:artifact:git-source-{_slug(name or Path(repo).resolve().name)}"


def connect(store: Any, repo: str | Path, name: str | None = None, actor: str = ACTOR) -> dict[str, Any]:
    """Describe a git repository as a connected source and ingest the node."""
    _git(repo, "rev-parse", "--git-dir")  # fail early on a non-repository
    locator = _locator(repo)
    mode = "local" if "://" not in locator and not locator.startswith("git@") else "public"
    node = {
        "object": "node",
        "logical_id": source_logical_id(repo, name),
        "kind": "artifact",
        "title": f"git repository: {name or Path(repo).resolve().name}",
        "metadata": {"profile": SOURCE_PROFILE},
        "content": {
            "system": "git",
            "locator": locator,
            "access": {"mode": mode, "granted_scope": "read of the local clone", "managed_at": locator},
            "query_surface": {"kind": "cli", "endpoint": "rstruct git-freeze / git-verify", "tools": ["freeze", "verify"]},
        },
        "tags": ["connector", "git"],
    }
    return store.append(node, actor=actor)["payload"]


def freeze(
    store: Any,
    repo: str | Path,
    path: str,
    rev: str = "HEAD",
    actor: str = ACTOR,
    evidence_for: str | None = None,
) -> dict[str, Any]:
    """Freeze one file at one commit into an external-ref artifact node,
    with a fetch attestation pinned to the exact node version.

    Returns {"source", "artifact", "attestation", "relation"?}.
    """
    commit = _git(repo, "rev-parse", "--verify", f"{rev}^{{commit}}").decode("utf-8").strip()
    clean_path = path.replace("\\", "/").lstrip("/")
    data = _git(repo, "show", f"{commit}:{clean_path}")
    digest = hashlib.sha256(data).hexdigest()
    source = connect(store, repo, actor=actor)
    media_type, _ = mimetypes.guess_type(clean_path)
    artifact = {
        "object": "node",
        "logical_id": f"rstruct:artifact:git-{_slug(clean_path)}-{commit[:12]}",
        "kind": "artifact",
        "title": f"{clean_path} @ {commit[:12]}",
        "metadata": {"profile": EXTERNAL_REF_PROFILE},
        "content": {
            "source": source["logical_id"],
            "path": clean_path,
            "revision": {"kind": "git_commit", "value": commit},
            "digest": {"algorithm": "sha256", "value": digest},
            "bytes": len(data),
            **({"media_type": media_type} if media_type else {}),
        },
        "tags": ["connector", "git", "frozen"],
    }
    attestation = {
        "object": "attestation",
        "subject": artifact["logical_id"],
        "kind": "deterministic_computation",
        "verdict": "passes",
        "actor": actor,
        "rationale": f"fetched {clean_path} at {commit} and computed sha256:{digest}",
        "metadata": {"system": "git", "locator": _locator(repo), "operation": "freeze"},
    }
    bundle: list[dict[str, Any]] = [artifact, attestation]
    if evidence_for:
        bundle.append({
            "object": "relation",
            "source": artifact["logical_id"],
            "predicate": "provides_evidence_for",
            "target": evidence_for,
            "metadata": {"generated_by": "git-connector"},
        })
    events = store.ingest_bundle(bundle, actor=actor)
    result = {"source": source, "artifact": events[0]["payload"], "attestation": events[1]["payload"]}
    if evidence_for:
        result["relation"] = events[2]["payload"]
    return result


def verify(store: Any, artifact_ref: str, repo: str | Path, actor: str = ACTOR) -> dict[str, Any]:
    """Re-fetch a frozen reference and attest whether its digest still matches.

    A mismatch appends a failing attestation rather than raising: divergence
    is evidence about the external world, and the record should show it.
    """
    node = store.get(artifact_ref)
    if not node or node.get("object") != "node":
        raise ConnectorError(f"no artifact node found for {artifact_ref}")
    if (node.get("metadata") or {}).get("profile") != EXTERNAL_REF_PROFILE:
        raise ConnectorError(f"{artifact_ref} is not an {EXTERNAL_REF_PROFILE} artifact")
    content = node["content"]
    if content["revision"]["kind"] != "git_commit":
        raise ConnectorError(f"unsupported revision kind {content['revision']['kind']!r} for the git connector")
    commit, clean_path = content["revision"]["value"], content["path"]
    expected = content["digest"]["value"]
    data = _git(repo, "show", f"{commit}:{clean_path}")
    actual = hashlib.sha256(data).hexdigest()
    verdict = "passes" if actual == expected else "fails"
    rationale = (
        f"re-fetched {clean_path} at {commit}: sha256:{actual} "
        + ("matches the frozen digest" if verdict == "passes" else f"does not match frozen sha256:{expected}")
    )
    attestation = {
        "object": "attestation",
        "subject": node["version_id"],
        "kind": "deterministic_computation",
        "verdict": verdict,
        "actor": actor,
        "rationale": rationale,
        "metadata": {"system": "git", "locator": _locator(repo), "operation": "verify"},
    }
    return store.append(attestation, actor=actor)["payload"]
