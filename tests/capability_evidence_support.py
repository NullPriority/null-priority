"""Shared capability-evidence loading and registry verification helpers for tests."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.update_capability_evidence import build_index, discover_tests

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_DOCUMENT_RELPATH = Path("quorune/rules/capability-registry.json")
DECLARATIONS_DOCUMENT_RELPATH = Path("platform/capability-evidence-declarations.json")


def load_capability_evidence_context(
    root: Path = DEFAULT_ROOT,
) -> tuple[dict[str, Any], Any, set[str]]:
    """Return ``(registry_document, declarations_document, discovered_test_ids)``."""
    raw = read_capability_registry_document(root / REGISTRY_DOCUMENT_RELPATH)
    declarations = read_evidence_document(root / DECLARATIONS_DOCUMENT_RELPATH)
    discovered_test_ids = set(discover_tests(root).values())
    return raw, declarations, discovered_test_ids


def build_verified_capability_registry(
    registry_value: dict[str, Any],
    *,
    declaration_source: Any | None = None,
    discovered_test_ids: Iterable[str] | None = None,
    root: Path = DEFAULT_ROOT,
) -> CapabilityRegistry:
    """Build a ``CapabilityRegistry`` and mark it verified against its evidence index."""
    if declaration_source is None:
        declaration_source = read_evidence_document(root / DECLARATIONS_DOCUMENT_RELPATH)
    if discovered_test_ids is None:
        test_ids: set[str] = set(discover_tests(root).values())
    else:
        test_ids = set(discovered_test_ids)
    registry = CapabilityRegistry(registry_value)
    index = build_index(
        registry_value=registry_value,
        declaration_source=declaration_source,
        discovered_test_ids=test_ids,
    )
    registry.mark_evidence_verified(
        validate_capability_evidence_index(index, registry=registry)
    )
    return registry
