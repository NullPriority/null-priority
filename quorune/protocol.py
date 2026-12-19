from __future__ import annotations

import copy
from copy import deepcopy as _standard_deepcopy
import hashlib
from typing import Any, Mapping, Sequence

from .native_rules import native as _quorune_rules_native
from .util import stable_json as canonical_json
from .util import stable_json_bytes

PROTOCOL_VERSION = "3.0"


class ProtocolError(ValueError):
    """Raised when a projected-state packet cannot be applied safely."""


def view_hash(value: Any) -> str:
    """Return a short content hash suitable for projection resynchronization."""

    return hashlib.sha256(stable_json_bytes(value)).hexdigest()[:20]


def detach_projection(value: Any) -> Any:
    """Detach a projected graph with its existing Python copy protocol."""
    if copy.deepcopy is _standard_deepcopy:
        return _quorune_rules_native.copy_characteristic_snapshot(
            value, _standard_deepcopy, deepcopy_compatible=True,
        )
    return copy.deepcopy(value)


def projected_oracle_prefixes(*views: Any) -> set[str]:
    """Collect definition references from already authorized projected values."""
    prefixes = _quorune_rules_native.projected_oracle_prefixes(views)
    if prefixes is None:
        raise ProtocolError(
            "Projected oracle prefix scan requires exact dict/list/str values within depth limit"
        )
    return prefixes


def _escape_pointer(value: str) -> str:
    return _quorune_rules_native.escape_pointer(value)


def _unescape_pointer(value: str) -> str:
    return _quorune_rules_native.unescape_pointer(value)


def snapshot_json_patch(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """Create a delta between builtin trees owned by the projection producer."""
    result = _quorune_rules_native.diff_projection(old, new, "", projected_snapshot=True)
    if result is None:
        raise ProtocolError("Projection diff requires exact JSON-compatible values within depth limit")
    return result


def json_patch(old: Any, new: Any, path: str = "") -> list[dict[str, Any]]:
    """Create a compact RFC-6902-compatible add/remove/replace patch.

    Preserve card positions when their projected identities agree. Insertions
    and removals use a common-prefix/common-suffix edit.
    """
    result = _quorune_rules_native.diff_projection(old, new, path)
    if result is None:
        raise ProtocolError("Projection diff requires exact JSON-compatible values within depth limit")
    return result


def _tokens(path: str) -> list[str]:
    if path == "":
        return []
    if not path.startswith("/"):
        raise ProtocolError(f"Invalid JSON Pointer {path!r}")
    return [_unescape_pointer(token) for token in path[1:].split("/")]


def _parent(document: Any, path: str) -> tuple[Any, str]:
    tokens = _tokens(path)
    if not tokens:
        return None, ""
    target = document
    for token in tokens[:-1]:
        if isinstance(target, list):
            try:
                target = target[int(token)]
            except (ValueError, IndexError) as exc:
                raise ProtocolError(f"Invalid list path component {token!r} in {path!r}") from exc
        elif isinstance(target, dict):
            if token not in target:
                raise ProtocolError(f"Missing object path component {token!r} in {path!r}")
            target = target[token]
        else:
            raise ProtocolError(f"Cannot traverse through scalar at {path!r}")
    return target, tokens[-1]


def apply_json_patch(document: Any, operations: Sequence[Mapping[str, Any]]) -> Any:
    """Apply the supported RFC-6902 subset and return a deep-copied document."""

    if type(operations) in (list, tuple):
        result = _quorune_rules_native.patch_projection(document, operations)
        if result is not None:
            return result[0]
    return _reference_apply_json_patch(document, operations)


def _reference_apply_json_patch(document: Any, operations: Sequence[Mapping[str, Any]]) -> Any:
    result = copy.deepcopy(document)
    for raw in operations:
        operation = str(raw.get("op") or "")
        path = str(raw.get("path") or "")
        if path == "":
            if operation in {"add", "replace"}:
                result = copy.deepcopy(raw.get("value"))
                continue
            if operation == "remove":
                result = None
                continue
            raise ProtocolError(f"Unsupported patch operation {operation!r}")

        parent, token = _parent(result, path)
        if isinstance(parent, list):
            if token == "-":
                index = len(parent)
            else:
                try:
                    index = int(token)
                except ValueError as exc:
                    raise ProtocolError(f"List index must be an integer in {path!r}") from exc
            if operation == "remove":
                try:
                    parent.pop(index)
                except IndexError as exc:
                    raise ProtocolError(f"List removal out of range in {path!r}") from exc
            elif operation == "add":
                if index < 0 or index > len(parent):
                    raise ProtocolError(f"List insertion out of range in {path!r}")
                parent.insert(index, copy.deepcopy(raw.get("value")))
            elif operation == "replace":
                try:
                    parent[index] = copy.deepcopy(raw.get("value"))
                except IndexError as exc:
                    raise ProtocolError(f"List replacement out of range in {path!r}") from exc
            else:
                raise ProtocolError(f"Unsupported patch operation {operation!r}")
        elif isinstance(parent, dict):
            if operation == "remove":
                if token not in parent:
                    raise ProtocolError(f"Missing key for removal in {path!r}")
                del parent[token]
            elif operation in {"add", "replace"}:
                if operation == "replace" and token not in parent:
                    raise ProtocolError(f"Missing key for replacement in {path!r}")
                parent[token] = copy.deepcopy(raw.get("value"))
            else:
                raise ProtocolError(f"Unsupported patch operation {operation!r}")
        else:
            raise ProtocolError(f"Patch parent is not a container in {path!r}")
    return result
