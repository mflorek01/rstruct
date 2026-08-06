"""Optional domain profiles layered over the small RSTRUCT core.

A profile constrains the free-form ``content`` of a node without growing the
base vocabulary. A node opts in by declaring ``metadata.profile``; nodes
without a profile remain valid, so profiles are progressive rather than a
schema tax. Two agents that both emit ``rstruct-math/v0.1`` claims can rely on
one structure for statements, scope, and dependencies instead of guessing at
each other's JSON.
"""

from __future__ import annotations

from typing import Any

from .canonical import HASH_RE, LOGICAL_RE

MATH_PROFILE = "rstruct-math/v0.1"
SOURCE_PROFILE = "rstruct-source/v0.1"
EXTERNAL_REF_PROFILE = "rstruct-external-ref/v0.1"
KNOWN_PROFILES = {MATH_PROFILE, SOURCE_PROFILE, EXTERNAL_REF_PROFILE}

CLAIM_STATUSES = {"conjectured", "derived", "conditionally_derived", "challenged", "refuted", "superseded", "retracted"}
DERIVATION_LEVELS = {"narrative", "structured", "formal"}
ATTEMPT_OUTCOMES = {"failed", "partial", "abandoned", "inconclusive", "open_not_solved"}
ACCESS_MODES = {"public", "local", "token", "app_installation"}


def profile_errors(node: dict[str, Any]) -> list[str]:
    """Return human-actionable profile violations for a validated node."""
    profile = (node.get("metadata") or {}).get("profile")
    if profile is None:
        return []
    if profile == MATH_PROFILE:
        return _math_errors(node)
    if profile == SOURCE_PROFILE:
        return _source_errors(node)
    if profile == EXTERNAL_REF_PROFILE:
        return _external_ref_errors(node)
    return [f"node.metadata.profile must be one of: {', '.join(sorted(KNOWN_PROFILES))}"]


def _is_ref(value: Any) -> bool:
    return isinstance(value, str) and bool(LOGICAL_RE.match(value) or HASH_RE.match(value))


def _ref_list(value: Any, path: str, errors: list[str]) -> None:
    if not isinstance(value, list) or not all(_is_ref(item) for item in value):
        errors.append(f"{path} must be an array of rstruct logical or sha256 IDs")


def _optional_string(obj: dict[str, Any], key: str, path: str, errors: list[str]) -> None:
    if key in obj and (not isinstance(obj[key], str) or not obj[key].strip()):
        errors.append(f"{path}.{key} must be a non-empty string")


def _math_errors(node: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    kind = node.get("kind")
    content = node.get("content")
    checker = {
        "claim": _math_claim,
        "derivation": _math_derivation,
        "attempt": _math_attempt,
        "assumption": _math_statement_body,
        "definition": _math_statement_body,
    }.get(kind)
    if checker is None:
        return []  # Other kinds carry no additional mathematics structure yet.
    if not isinstance(content, dict):
        return [f"{MATH_PROFILE} {kind} content must be an object"]
    checker(content, f"{kind}.content", errors)
    return errors


def _math_statement_body(content: dict[str, Any], path: str, errors: list[str]) -> None:
    text = content.get("statement") or content.get("definition") or content.get("assumption")
    if not isinstance(text, str) or not text.strip():
        errors.append(f"{path} requires a natural-language statement/definition/assumption string")


def _math_claim(content: dict[str, Any], path: str, errors: list[str]) -> None:
    statement = content.get("statement")
    if not isinstance(statement, dict) or not isinstance(statement.get("natural"), str) or not statement["natural"].strip():
        errors.append(f"{path}.statement.natural is required: a precise natural-language proposition")
        statement = statement if isinstance(statement, dict) else {}
    formal = statement.get("formal")
    if formal is not None:
        if not isinstance(formal, dict) or not isinstance(formal.get("language"), str):
            errors.append(f"{path}.statement.formal must be an object naming its language (e.g. lean4)")
        elif not (isinstance(formal.get("code"), str) or _is_ref(formal.get("artifact"))):
            errors.append(f"{path}.statement.formal requires code text or an artifact reference")
    scope = content.get("scope")
    if scope is not None:
        if not isinstance(scope, dict):
            errors.append(f"{path}.scope must be an object")
        else:
            if "assumptions" in scope:
                _ref_list(scope["assumptions"], f"{path}.scope.assumptions", errors)
            _optional_string(scope, "domain", f"{path}.scope", errors)
            for key in ("quantifiers", "exceptions"):
                if key in scope and (not isinstance(scope[key], list) or not all(isinstance(item, str) for item in scope[key])):
                    errors.append(f"{path}.scope.{key} must be an array of strings")
    symbols = content.get("symbols")
    if symbols is not None and (not isinstance(symbols, dict) or not all(_is_ref(value) for value in symbols.values())):
        errors.append(f"{path}.symbols must map symbol names to definition references")
    if "status" in content and content["status"] not in CLAIM_STATUSES:
        errors.append(f"{path}.status must be one of: " + ", ".join(sorted(CLAIM_STATUSES)))


def _math_derivation(content: dict[str, Any], path: str, errors: list[str]) -> None:
    level = content.get("level")
    if level not in DERIVATION_LEVELS:
        errors.append(f"{path}.level must be one of: " + ", ".join(sorted(DERIVATION_LEVELS)))
        return
    if level == "narrative":
        if not isinstance(content.get("argument"), str) or not content["argument"].strip():
            errors.append(f"{path}.argument is required for a narrative derivation")
        if "premises" in content:
            _ref_list(content["premises"], f"{path}.premises", errors)
    elif level == "structured":
        steps = content.get("steps")
        if not isinstance(steps, list) or not steps:
            errors.append(f"{path}.steps must be a non-empty array for a structured derivation")
            return
        for index, step in enumerate(steps):
            if not isinstance(step, dict) or not isinstance(step.get("statement"), str):
                errors.append(f"{path}.steps[{index}] must be an object with a statement string")
                continue
            uses = step.get("from", [])
            if not isinstance(uses, list) or not all(isinstance(item, (str, int)) for item in uses):
                errors.append(f"{path}.steps[{index}].from must list premise references or earlier step indexes")
            _optional_string(step, "rule", f"{path}.steps[{index}]", errors)
    elif level == "formal":
        if not isinstance(content.get("kernel"), str) or not content["kernel"].strip():
            errors.append(f"{path}.kernel is required for a formal derivation (e.g. lean4)")
        if not _is_ref(content.get("artifact")):
            errors.append(f"{path}.artifact must reference the checked proof artifact")


def _source_errors(node: dict[str, Any]) -> list[str]:
    """A connected external system: where it lives and how access is managed.

    See docs/CONNECTORS.md. Access is granted and revoked in the source system
    itself; this node only records the observable contract.
    """
    errors: list[str] = []
    if node.get("kind") != "artifact":
        return [f"{SOURCE_PROFILE} applies only to artifact nodes"]
    content = node.get("content")
    if not isinstance(content, dict):
        return [f"{SOURCE_PROFILE} content must be an object"]
    path = "artifact.content"
    for key in ("system", "locator"):
        if not isinstance(content.get(key), str) or not content[key].strip():
            errors.append(f"{path}.{key} is required (e.g. system 'git', locator a URL or path)")
    access = content.get("access")
    if access is not None:
        if not isinstance(access, dict) or access.get("mode") not in ACCESS_MODES:
            errors.append(f"{path}.access.mode must be one of: " + ", ".join(sorted(ACCESS_MODES)))
        else:
            _optional_string(access, "granted_scope", f"{path}.access", errors)
            _optional_string(access, "managed_at", f"{path}.access", errors)
    surface = content.get("query_surface")
    if surface is not None:
        if not isinstance(surface, dict) or not isinstance(surface.get("kind"), str):
            errors.append(f"{path}.query_surface must be an object naming its kind (e.g. mcp, cli, http)")
        elif "tools" in surface and (not isinstance(surface["tools"], list) or not all(isinstance(item, str) for item in surface["tools"])):
            errors.append(f"{path}.query_surface.tools must be an array of strings")
    return errors


def _external_ref_errors(node: dict[str, Any]) -> list[str]:
    """One exact revision of one external object, frozen for citation."""
    errors: list[str] = []
    if node.get("kind") != "artifact":
        return [f"{EXTERNAL_REF_PROFILE} applies only to artifact nodes"]
    content = node.get("content")
    if not isinstance(content, dict):
        return [f"{EXTERNAL_REF_PROFILE} content must be an object"]
    path = "artifact.content"
    if not _is_ref(content.get("source")):
        errors.append(f"{path}.source must reference the source-descriptor artifact node")
    revision = content.get("revision")
    if not isinstance(revision, dict) or not isinstance(revision.get("kind"), str) or not isinstance(revision.get("value"), str) or not revision["value"].strip():
        errors.append(f"{path}.revision must be an object with kind and value (e.g. git_commit + SHA); a branch name is not a revision")
    digest = content.get("digest")
    value = digest.get("value") if isinstance(digest, dict) else None
    if not isinstance(digest, dict) or digest.get("algorithm") != "sha256" or not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        errors.append(f"{path}.digest must be {{algorithm: 'sha256', value: 64-char lowercase hex}}")
    for key in ("path", "query", "media_type"):
        _optional_string(content, key, path, errors)
    if "bytes" in content and (not isinstance(content["bytes"], int) or content["bytes"] < 0):
        errors.append(f"{path}.bytes must be a non-negative integer")
    return errors


def _math_attempt(content: dict[str, Any], path: str, errors: list[str]) -> None:
    if not isinstance(content.get("approach"), str) or not content["approach"].strip():
        errors.append(f"{path}.approach is required: what was tried, precisely")
    if content.get("outcome") not in ATTEMPT_OUTCOMES:
        errors.append(f"{path}.outcome must be one of: " + ", ".join(sorted(ATTEMPT_OUTCOMES)))
    if not isinstance(content.get("negative_scope"), str) or not content["negative_scope"].strip():
        errors.append(f"{path}.negative_scope is required: exactly what this outcome does and does not establish")
