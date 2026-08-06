"""The deliberately small RSTRUCT canonical JSON profile.

It uses UTF-8 JSON, sorted keys, no insignificant whitespace, and permits only
JSON objects, arrays, strings, integers, booleans, and null.  Floats are
rejected rather than silently rounded: research artifacts must say what they
mean about numerical precision.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

# Identifier shapes shared by the validator, the store, and domain profiles.
LOGICAL_RE = re.compile(r"^rstruct:[a-z][a-z0-9_-]{1,63}:[A-Za-z0-9._~:-]{1,160}$")
HASH_RE = re.compile(r"^rstruct:sha256:[0-9a-f]{64}$")


class CanonicalizationError(ValueError):
    pass


def _check(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        raise CanonicalizationError(f"{path}: floating-point values are not allowed; use an integer or a decimal string")
    if isinstance(value, list):
        for index, item in enumerate(value):
            _check(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalizationError(f"{path}: object keys must be strings")
            _check(item, f"{path}.{key}")
        return
    raise CanonicalizationError(f"{path}: unsupported JSON value {type(value).__name__}")


def canonical_bytes(value: Any) -> bytes:
    """Return canonical UTF-8 JSON or raise an explicit profile error."""
    _check(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def content_id(value: Any) -> str:
    return "rstruct:sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()


def without_ids(value: dict[str, Any]) -> dict[str, Any]:
    """Copy an object excluding derived IDs before computing its version ID."""
    return {key: item for key, item in value.items() if key not in {"id", "version_id", "event_id", "release_id"}}
