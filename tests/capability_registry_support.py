"""Shared capability-registry helper builders for test modules."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from quorune.rules.capabilities import (
    DEFAULT_CAPABILITY_REGISTRY,
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)

try:
    from capability_registry_fixture import promote_fragment_capabilities
except ImportError:
    from tests.capability_registry_fixture import promote_fragment_capabilities


def registry_without_cap(registry_path: Path, cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(registry_path)
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def registry_without_cap_transitive(registry_path: Path, cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(registry_path)
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in raw["capabilities"]:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] not in removed]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def registry_with_fragment_caps_from_path(
    base: CapabilityRegistry,
    raw: dict[str, Any],
    fragment_path: Path,
    *,
    registry_type=CapabilityRegistry,
) -> CapabilityRegistry:
    return promote_fragment_capabilities(
        base,
        raw,
        json.loads(fragment_path.read_text(encoding="utf-8")),
        registry_type=registry_type,
    )


def registry_downgrading(
    capability_id: str,
    *,
    registry_path: Path | str = DEFAULT_CAPABILITY_REGISTRY,
) -> CapabilityRegistry:
    raw = read_capability_registry_document(Path(registry_path))
    found = False
    for entry in raw["capabilities"]:
        if entry["id"] == capability_id:
            entry["status"] = "implemented"
            found = True
    if not found:
        raise AssertionError(f"Unknown capability {capability_id}")
    return CapabilityRegistry(raw)


def build_registry_with_caps(
    registry_path: Path,
    all_caps: Iterable[str],
    cap_entry: Callable[[str], dict[str, Any]],
    *,
    include_caps: Iterable[str] | None = None,
) -> CapabilityRegistry:
    all_cap_ids = tuple(all_caps)
    all_cap_set = set(all_cap_ids)
    keep = all_cap_set if include_caps is None else set(include_caps)
    raw = read_capability_registry_document(registry_path)
    existing = [c for c in raw["capabilities"] if c["id"] not in all_cap_set]
    added = [cap_entry(cid) for cid in all_cap_ids if cid in keep]
    raw["capabilities"] = existing + added
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified("0" * 64)
    return reg
