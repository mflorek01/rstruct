"""Validation and immutable object construction for the RSTRUCT v0.1 profile."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from .canonical import HASH_RE, LOGICAL_RE, CanonicalizationError, content_id, without_ids
from .profiles import profile_errors


PROTOCOL = "rstruct/v0.1"
NODE_KINDS = {"question", "definition", "assumption", "claim", "derivation", "attempt", "artifact", "challenge", "task", "agent", "run"}
PREDICATES = {
    "depends_on", "uses_definition", "assumes", "supports", "derives",
    "provides_evidence_for", "challenges", "contradicts", "narrows",
    "invalidates", "reproduces", "replicates", "formally_verifies",
    "derived_from", "reuses_artifact", "cites", "supersedes", "retracts",
    "is_revision_of", "attempts_to_resolve", "blocks",
}
ATTESTATION_KINDS = {"schema_validation", "deterministic_computation", "formal_kernel", "structured_expert_review", "relation_assertion"}
VERDICTS = {"passes", "fails", "inconclusive"}
EVENT_TYPES = {
    "node_created", "relation_asserted", "attestation_made", "release_created",
    "propose_node", "revise_node", "assert_relation", "submit_attestation",
    "open_challenge", "respond_to_challenge", "publish_release", "supersede_node", "retract_node",
}
EVENT_PAYLOADS = {
    "node_created": "node", "propose_node": "node", "revise_node": "node",
    "open_challenge": "node", "respond_to_challenge": "node", "supersede_node": "node", "retract_node": "node",
    "relation_asserted": "relation", "assert_relation": "relation",
    "attestation_made": "attestation", "submit_attestation": "attestation",
    "release_created": "release", "publish_release": "release",
}
# The single normative field table. The runtime validators and the published
# JSON Schemas are both checked against it (see tests/test_conformance.py).
ALLOWED_FIELDS = {
    "node": {"protocol", "object", "logical_id", "kind", "title", "content", "tags", "metadata", "version_id", "created_at"},
    "relation": {"protocol", "object", "source", "predicate", "target", "source_logical", "target_logical", "metadata", "id"},
    "attestation": {"protocol", "object", "subject", "subject_logical", "kind", "verdict", "actor", "artifact", "rationale", "metadata", "id", "created_at"},
    "release": {"protocol", "object", "name", "nodes", "relations", "attestations", "metadata", "release_id", "created_at"},
    "event": {"protocol", "object", "event_type", "actor", "payload", "occurred_at", "event_id", "agent_run"},
}
REQUIRED_FIELDS = {
    "node": {"logical_id", "kind", "title"},
    "relation": {"source", "predicate", "target"},
    "attestation": {"subject", "kind", "verdict", "actor"},
    "release": {"name", "nodes", "relations", "attestations"},
    "event": {"event_type", "actor", "payload"},
}
class ValidationError(ValueError):
    """One or more human-actionable protocol errors."""

    def __init__(self, errors: list[str] | str):
        self.errors = [errors] if isinstance(errors, str) else errors
        super().__init__("; ".join(self.errors))


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _mapping(value: Any, path: str, errors: list[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        errors.append(f"{path} must be an object")
        return {}
    return value


def _unknown(obj: dict[str, Any], allowed: set[str], path: str, errors: list[str]) -> None:
    for key in obj:
        if key not in allowed:
            errors.append(f"{path}.{key} is not a v0.1 field")


def _required_string(obj: dict[str, Any], key: str, path: str, errors: list[str]) -> None:
    if not isinstance(obj.get(key), str) or not obj[key].strip():
        errors.append(f"{path}.{key} is required and must be a non-empty string")


def _logical(value: Any, path: str, errors: list[str]) -> None:
    if not isinstance(value, str) or not LOGICAL_RE.match(value):
        errors.append(f"{path} must be a stable ID like rstruct:claim:fermat-last-theorem")


def _ref(value: Any, path: str, errors: list[str]) -> None:
    if not isinstance(value, str) or not (LOGICAL_RE.match(value) or HASH_RE.match(value)):
        errors.append(f"{path} must be a logical ID or immutable rstruct:sha256:… ID")


def _array_strings(value: Any, path: str, errors: list[str]) -> None:
    if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
        errors.append(f"{path} must be an array of non-empty strings")


def validate_node(raw: Any) -> dict[str, Any]:
    errors: list[str] = []
    obj = _mapping(raw, "node", errors)
    _unknown(obj, ALLOWED_FIELDS["node"], "node", errors)
    if obj.get("protocol", PROTOCOL) != PROTOCOL:
        errors.append(f"node.protocol must be {PROTOCOL!r}")
    if obj.get("object", "node") != "node":
        errors.append("node.object must be 'node'")
    _logical(obj.get("logical_id"), "node.logical_id", errors)
    if obj.get("kind") not in NODE_KINDS:
        errors.append("node.kind must be one of: " + ", ".join(sorted(NODE_KINDS)))
    _required_string(obj, "title", "node", errors)
    if "content" in obj and not isinstance(obj["content"], (str, dict, list, type(None))):
        errors.append("node.content must be text, object, array, or null")
    if "tags" in obj:
        _array_strings(obj["tags"], "node.tags", errors)
    if "metadata" in obj and not isinstance(obj["metadata"], dict):
        errors.append("node.metadata must be an object")
    _derived_id(obj, "version_id", "node", errors)
    _canonical(obj, errors)
    if errors:
        raise ValidationError(errors)
    result = deepcopy(obj)
    result.setdefault("protocol", PROTOCOL)
    result.setdefault("object", "node")
    result.setdefault("content", "")
    result.setdefault("tags", [])
    result.setdefault("metadata", {})
    profile_problems = profile_errors(result)
    if profile_problems:
        raise ValidationError(profile_problems)
    result["version_id"] = content_id(without_ids(result))
    if obj.get("version_id") and obj["version_id"] != result["version_id"]:
        raise ValidationError("node.version_id does not match the canonical immutable node content")
    return result


def validate_relation(raw: Any) -> dict[str, Any]:
    errors: list[str] = []
    obj = _mapping(raw, "relation", errors)
    _unknown(obj, ALLOWED_FIELDS["relation"], "relation", errors)
    if obj.get("protocol", PROTOCOL) != PROTOCOL or obj.get("object", "relation") != "relation":
        errors.append(f"relation must declare protocol {PROTOCOL!r} and object 'relation'")
    _ref(obj.get("source"), "relation.source", errors)
    if obj.get("predicate") not in PREDICATES:
        errors.append("relation.predicate must be one of: " + ", ".join(sorted(PREDICATES)))
    _ref(obj.get("target"), "relation.target", errors)
    for key in ("source_logical", "target_logical"):
        if key in obj:
            _logical(obj[key], f"relation.{key}", errors)
    if "metadata" in obj and not isinstance(obj["metadata"], dict): errors.append("relation.metadata must be an object")
    _derived_id(obj, "id", "relation", errors)
    _canonical(obj, errors)
    if errors: raise ValidationError(errors)
    result = deepcopy(obj); result.setdefault("protocol", PROTOCOL); result.setdefault("object", "relation"); result.setdefault("metadata", {})
    result["id"] = content_id(without_ids(result))
    if obj.get("id") and obj["id"] != result["id"]: raise ValidationError("relation.id does not match canonical immutable relation content")
    return result


def validate_attestation(raw: Any) -> dict[str, Any]:
    errors: list[str] = []
    obj = _mapping(raw, "attestation", errors)
    _unknown(obj, ALLOWED_FIELDS["attestation"], "attestation", errors)
    if obj.get("protocol", PROTOCOL) != PROTOCOL or obj.get("object", "attestation") != "attestation": errors.append(f"attestation must declare protocol {PROTOCOL!r} and object 'attestation'")
    _ref(obj.get("subject"), "attestation.subject", errors)
    if "subject_logical" in obj:
        _logical(obj["subject_logical"], "attestation.subject_logical", errors)
    if obj.get("kind") not in ATTESTATION_KINDS: errors.append("attestation.kind must be one of: " + ", ".join(sorted(ATTESTATION_KINDS)))
    if obj.get("verdict") not in VERDICTS: errors.append("attestation.verdict must be one of: " + ", ".join(sorted(VERDICTS)))
    _required_string(obj, "actor", "attestation", errors)
    if "artifact" in obj: _ref(obj["artifact"], "attestation.artifact", errors)
    if "rationale" in obj and not isinstance(obj["rationale"], str): errors.append("attestation.rationale must be text")
    if "metadata" in obj and not isinstance(obj["metadata"], dict): errors.append("attestation.metadata must be an object")
    _derived_id(obj, "id", "attestation", errors); _canonical(obj, errors)
    if errors: raise ValidationError(errors)
    result = deepcopy(obj); result.setdefault("protocol", PROTOCOL); result.setdefault("object", "attestation"); result.setdefault("metadata", {}); result.setdefault("created_at", now())
    result["id"] = content_id(without_ids(result))
    if obj.get("id") and obj["id"] != result["id"]: raise ValidationError("attestation.id does not match canonical immutable attestation content")
    return result


def validate_release(raw: Any) -> dict[str, Any]:
    errors: list[str] = []
    obj = _mapping(raw, "release", errors)
    _unknown(obj, ALLOWED_FIELDS["release"], "release", errors)
    if obj.get("protocol", PROTOCOL) != PROTOCOL or obj.get("object", "release") != "release": errors.append(f"release must declare protocol {PROTOCOL!r} and object 'release'")
    _required_string(obj, "name", "release", errors)
    for field in ("nodes", "relations", "attestations"):
        if field not in obj: errors.append(f"release.{field} is required (use [] if empty)")
        elif not isinstance(obj[field], list): errors.append(f"release.{field} must be an array of immutable IDs")
        else:
            for index, value in enumerate(obj[field]):
                if not isinstance(value, str) or not HASH_RE.match(value): errors.append(f"release.{field}[{index}] must be an immutable rstruct:sha256:… ID")
    if "metadata" in obj and not isinstance(obj["metadata"], dict): errors.append("release.metadata must be an object")
    _derived_id(obj, "release_id", "release", errors); _canonical(obj, errors)
    if errors: raise ValidationError(errors)
    result = deepcopy(obj); result.setdefault("protocol", PROTOCOL); result.setdefault("object", "release"); result.setdefault("metadata", {}); result.setdefault("created_at", now())
    # The ID lists are semantically sets: deduplicate and sort them so two
    # releases naming the same graph in a different order share one release_id.
    for field in ("nodes", "relations", "attestations"):
        result[field] = sorted(set(result[field]))
    result["release_id"] = content_id(without_ids(result))
    if obj.get("release_id") and obj["release_id"] != result["release_id"]: raise ValidationError("release.release_id does not match canonical immutable release content")
    return result


def validate_event(raw: Any) -> dict[str, Any]:
    errors: list[str] = []
    obj = _event_aliases(_mapping(raw, "event", errors))
    _unknown(obj, ALLOWED_FIELDS["event"], "event", errors)
    if obj.get("protocol", PROTOCOL) != PROTOCOL or obj.get("object", "event") != "event": errors.append(f"event must declare protocol {PROTOCOL!r} and object 'event'")
    if obj.get("event_type") not in EVENT_TYPES: errors.append("event.event_type must be one of: " + ", ".join(sorted(EVENT_TYPES)))
    _required_string(obj, "actor", "event", errors)
    if not isinstance(obj.get("payload"), dict): errors.append("event.payload is required and must be an object")
    _derived_id(obj, "event_id", "event", errors); _canonical(obj, errors)
    if errors: raise ValidationError(errors)
    try:
        payload = validate(obj["payload"])
        expected = EVENT_PAYLOADS[obj["event_type"]]
        if payload["object"] != expected: raise ValidationError(f"event.event_type {obj['event_type']!r} requires a {expected} payload")
    except ValidationError as exc:
        raise ValidationError(["event.payload: " + item for item in exc.errors]) from exc
    result = deepcopy(obj); result.setdefault("protocol", PROTOCOL); result.setdefault("object", "event"); result.setdefault("occurred_at", now()); result["payload"] = payload
    result["event_id"] = content_id(without_ids(result))
    if obj.get("event_id") and obj["event_id"] != result["event_id"]: raise ValidationError("event.event_id does not match canonical immutable event content")
    return result


def _derived_id(obj: dict[str, Any], field: str, path: str, errors: list[str]) -> None:
    if field in obj and obj[field] is not None and (not isinstance(obj[field], str) or not HASH_RE.match(obj[field])):
        errors.append(f"{path}.{field} is derived; omit it or supply a valid rstruct:sha256:… ID")


def _canonical(obj: dict[str, Any], errors: list[str]) -> None:
    try: content_id(without_ids(obj))
    except CanonicalizationError as exc: errors.append(str(exc))


def validate(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict): raise ValidationError("top-level value must be an object with an 'object' field")
    dispatch = {"node": validate_node, "relation": validate_relation, "attestation": validate_attestation, "event": validate_event, "release": validate_release}
    object_type = raw.get("object", "node" if "kind" in raw else None)
    if object_type not in dispatch: raise ValidationError("object must be one of: " + ", ".join(sorted(dispatch)))
    return dispatch[object_type](raw)


def _event_aliases(raw: dict[str, Any]) -> dict[str, Any]:
    obj = deepcopy(raw)
    if "operation" in obj:
        if "event_type" in obj and obj["operation"] != obj["event_type"]:
            raise ValidationError("event.operation conflicts with event.event_type")
        obj.setdefault("event_type", obj["operation"])
        del obj["operation"]
    return obj
