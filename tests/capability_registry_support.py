"""Shared capability-registry helper builders for test modules."""

from __future__ import annotations

import copy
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
    from capability_registry_fixture import (
        promote_fragment_capabilities,
        wire_capability_entry,
        without_capabilities_normalizing_dependencies,
        without_capabilities_preserving_missing_dependencies,
    )
except ImportError:
    from tests.capability_registry_fixture import (
        promote_fragment_capabilities,
        wire_capability_entry,
        without_capabilities_normalizing_dependencies,
        without_capabilities_preserving_missing_dependencies,
    )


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
    verified_fingerprint: str | None = None,
) -> CapabilityRegistry:
    raw = read_capability_registry_document(Path(registry_path))
    found = False
    for entry in raw["capabilities"]:
        if entry["id"] == capability_id:
            entry["status"] = "implemented"
            found = True
    if not found:
        raise AssertionError(f"Unknown capability {capability_id}")
    registry = CapabilityRegistry(raw)
    if verified_fingerprint is not None:
        registry.mark_evidence_verified(verified_fingerprint)
    return registry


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


def integrated_registry() -> CapabilityRegistry:
    """Return the default capability registry with its real dependencies and evidence."""
    return load_default_capability_registry()


def load_trusted_registry(
    value: dict[str, Any] | None = None,
    *,
    registry_path: Path | str = DEFAULT_CAPABILITY_REGISTRY,
    owns_document: bool = False,
) -> CapabilityRegistry:
    if value:
        registry = CapabilityRegistry(value)
    elif owns_document:
        registry = CapabilityRegistry.from_path(Path(registry_path))
    else:
        registry = CapabilityRegistry(read_capability_registry_document(Path(registry_path)))
    registry.mark_evidence_verified("0" * 64)
    return registry


def registry_without_caps(
    base: CapabilityRegistry,
    *cap_ids: str,
    registry_path: Path | str = DEFAULT_CAPABILITY_REGISTRY,
    normalize_dependencies: bool = False,
) -> CapabilityRegistry:
    raw = read_capability_registry_document(Path(registry_path))
    removed = set(cap_ids)
    helper = (
        without_capabilities_normalizing_dependencies
        if normalize_dependencies
        else without_capabilities_preserving_missing_dependencies
    )
    return helper(base, raw, removed, registry_type=CapabilityRegistry)


def registry_excluding_caps(
    *cap_ids: str,
    registry_path: Path | str = DEFAULT_CAPABILITY_REGISTRY,
    use_default_fingerprint: bool = False,
    fallback_fingerprint: bool = False,
) -> CapabilityRegistry:
    excluded = set(cap_ids)
    base = load_default_capability_registry() if use_default_fingerprint else None
    raw = read_capability_registry_document(Path(registry_path))
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
    registry = CapabilityRegistry(raw)
    if base is not None:
        fp = (
            base.evidence_fingerprint or ("0" * 64)
            if fallback_fingerprint
            else base.evidence_fingerprint
        )
    else:
        fp = "0" * 64
    registry.mark_evidence_verified(fp)
    return registry


def registry_appending_fragment(
    fragment_path: Path | str,
    *,
    registry_path: Path | str = DEFAULT_CAPABILITY_REGISTRY,
    replace_existing: bool = False,
    exclude: str | None = None,
    strip_dependents: bool = False,
    mark_verified: bool = False,
    skip_missing_fragment: bool = False,
    verify_evidence: bool = True,
) -> CapabilityRegistry:
    raw_base = read_capability_registry_document(Path(registry_path))
    frag_p = Path(fragment_path)
    caps = list(raw_base["capabilities"])
    if not (skip_missing_fragment and not frag_p.exists()):
        raw_frag = json.loads(frag_p.read_text(encoding="utf-8"))
        by_id = {entry["id"]: idx for idx, entry in enumerate(caps)}
        for entry in raw_frag["capabilities"]:
            cid = entry["id"]
            if cid in by_id:
                if replace_existing:
                    caps[by_id[cid]] = entry
            else:
                caps.append(entry)
                by_id[cid] = len(caps) - 1
    if exclude is not None:
        if strip_dependents:
            caps = _strip_transitive_dependents(caps, exclude)
        else:
            caps = [entry for entry in caps if entry["id"] != exclude]
    raw_base["capabilities"] = caps
    reg = CapabilityRegistry(raw_base)
    if verify_evidence:
        fp = load_default_capability_registry().evidence_fingerprint
        if mark_verified:
            if fp is not None:
                reg.mark_evidence_verified(fp)
        else:
            reg._evidence_fingerprint = fp
    return reg


def _strip_transitive_dependents(caps: list[dict[str, Any]], excluded_id: str) -> list[dict[str, Any]]:
    dropped = {excluded_id}
    changed = True
    while changed:
        changed = False
        for entry in caps:
            cid = entry["id"]
            if cid not in dropped and dropped.intersection(entry.get("dependencies", ())):
                dropped.add(cid)
                changed = True
    return [entry for entry in caps if entry["id"] not in dropped]


def build_wired_capability_registry(
    registry_path: Path | str,
    specs: Iterable[tuple[Any, ...]],
    *,
    implementation_components: list[str],
    summary_template: str,
    inputs: list[str],
    positive_tests: list[str],
    negative_tests: list[str],
    interaction_tests: list[str],
    multiplayer_tests: list[str],
    privacy_tests: list[str],
    replay_tests: list[str],
    dependency_fail_closed_rationale: str,
    official_rules: list[str] | None = None,
    status: str = "trusted",
    update_existing_status: bool = False,
    exclude: str | None = None,
    strip_dependents: bool = False,
    strip_before_add: bool = False,
) -> CapabilityRegistry:
    """Build a verified capability registry with wired P2 fragment entries."""
    raw = read_capability_registry_document(Path(registry_path))
    if update_existing_status:
        caps = [dict(entry) for entry in raw["capabilities"]]
    else:
        caps = list(raw["capabilities"])
    if exclude is not None and strip_before_add:
        if strip_dependents:
            caps = _strip_transitive_dependents(caps, exclude)
        else:
            caps = [entry for entry in caps if entry["id"] != exclude]
    by_id = {entry["id"]: entry for entry in caps}
    for spec in specs:
        if official_rules is None:
            card_name, cap_id, deps, spec_rules = spec
            entry_rules = list(spec_rules)
        else:
            card_name, cap_id, deps = spec[:3]
            entry_rules = list(official_rules)
        if exclude is not None and cap_id == exclude:
            continue
        if cap_id in by_id:
            if update_existing_status and status != "trusted":
                by_id[cap_id]["status"] = status
            continue
        entry = wire_capability_entry(
            cap_id=cap_id,
            status=status,
            official_rules=entry_rules,
            dependencies=list(deps),
            implementation_components=list(implementation_components),
            summary=summary_template.format(card_name=card_name),
            inputs=list(inputs),
            positive_tests=list(positive_tests),
            negative_tests=list(negative_tests),
            interaction_tests=list(interaction_tests),
            multiplayer_tests=list(multiplayer_tests),
            privacy_tests=list(privacy_tests),
            replay_tests=list(replay_tests),
            dependency_fail_closed_rationale=dependency_fail_closed_rationale,
        )
        caps.append(entry)
        by_id[cap_id] = entry
    if exclude is not None and not strip_before_add:
        if strip_dependents:
            caps = _strip_transitive_dependents(caps, exclude)
        else:
            caps = [entry for entry in caps if entry["id"] != exclude]
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def promote_new_fragment_capabilities(
    base: CapabilityRegistry,
    raw: dict[str, Any],
    fragment_path: Path,
    *,
    registry_type=CapabilityRegistry,
) -> CapabilityRegistry:
    """Promote only fragment capabilities not already present in raw."""
    frag = json.loads(fragment_path.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    new_entries = [entry for entry in frag["capabilities"] if entry["id"] not in existing_ids]
    return promote_fragment_capabilities(
        base,
        raw,
        {**frag, "capabilities": new_entries},
        registry_type=registry_type,
    )


def build_cap_entry(
    *,
    cap_id: str,
    official_rules: Iterable[str],
    dependencies: Iterable[str] = (),
    implementation_components: Iterable[str],
    summary: str,
    inputs: Iterable[str],
    outputs: Iterable[str] = ("updated state",),
    exclusions: Iterable[str] = ("unsupported variants",),
    positive_tests: Iterable[str],
    negative_tests: Iterable[str],
    interaction_tests: Iterable[str],
    multiplayer_tests: Iterable[str],
    privacy_tests: Iterable[str],
    replay_tests: Iterable[str],
    dependency_fail_closed_rationale: str,
    implementation_mutation_rationale: str = "Fail-closed capability gate verified by negative tests.",
    supported_profiles: Iterable[str] = ("traditional", "commander_duel", "commander_review"),
    required_evidence: Iterable[str] = (
        "positive",
        "negative",
        "interaction",
        "multiplayer",
        "privacy",
        "replay",
    ),
    status: str = "trusted",
    version: int = 1,
) -> dict[str, Any]:
    """Build a capability registry entry preserving exact caller metadata strings."""
    return {
        "id": cap_id,
        "version": version,
        "status": status,
        "supported_profiles": list(supported_profiles),
        "official_rules": list(official_rules),
        "dependencies": list(dependencies),
        "implementation_components": list(implementation_components),
        "applicability": {
            "summary": summary,
            "inputs": list(inputs),
            "outputs": list(outputs),
            "exclusions": list(exclusions),
        },
        "required_evidence": list(required_evidence),
        "positive_tests": list(positive_tests),
        "negative_tests": list(negative_tests),
        "interaction_tests": list(interaction_tests),
        "multiplayer_tests": list(multiplayer_tests),
        "privacy_tests": list(privacy_tests),
        "replay_tests": list(replay_tests),
        "blockers": [],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": dependency_fail_closed_rationale,
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": implementation_mutation_rationale,
    }


def extend_registry_with_templates(
    registry_path: Path | str,
    specs: Iterable[tuple[str, str, dict[str, Any]]],
    *,
    evidence_fingerprint: str | None = None,
    demote: str | None = None,
    deep_copy: bool = False,
    owns_document: bool = False,
    verify_evidence: bool = True,
) -> CapabilityRegistry:
    """Clone named template capabilities with per-id overrides and verify evidence."""
    raw = read_capability_registry_document(Path(registry_path))
    orig_caps = list(raw["capabilities"])
    by_id = {entry["id"]: entry for entry in orig_caps}
    if demote is not None:
        for entry in orig_caps:
            if entry["id"] == demote:
                entry["status"] = "implemented"
    spec_list = list(specs)
    replace_ids = {cap_id for cap_id, _tpl_id, _overrides in spec_list}
    caps = [entry for entry in orig_caps if entry["id"] not in replace_ids]
    for cap_id, template_id, overrides in spec_list:
        tpl = by_id[template_id]
        row = copy.deepcopy(tpl) if deep_copy else dict(tpl)
        row["id"] = cap_id
        if demote is not None and "status" not in overrides:
            row["status"] = "implemented" if cap_id == demote else "trusted"
        row.update(overrides)
        caps.append(row)
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=owns_document)
    if verify_evidence:
        registry.mark_evidence_verified(
            evidence_fingerprint if evidence_fingerprint is not None else load_default_capability_registry()._evidence_fingerprint
        )
    return registry


_TRUSTED_TEMPLATE_METADATA: dict[str, Any] = {
    "version": 1,
    "status": "trusted",
    "blockers": [],
    "supported_profiles": ["traditional", "commander_duel", "commander_review"],
    "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
}


def extend_registry_with_trusted_templates(
    registry_path: Path | str,
    specs: Iterable[tuple[str, dict[str, Any]]],
    *,
    template_id: str = "zone.shuffle.whole_graveyard",
    evidence_fingerprint: str | None = None,
) -> CapabilityRegistry:
    """Clone template_id with standard trusted capability metadata merged into each override dict."""
    return extend_registry_with_templates(
        registry_path,
        [
            (cap_id, template_id, {**copy.deepcopy(_TRUSTED_TEMPLATE_METADATA), **overrides})
            for cap_id, overrides in specs
        ],
        evidence_fingerprint=evidence_fingerprint,
    )


def build_registry_with_cap_entries(
    registry_path: Path | str,
    cap_specs: Iterable[tuple[Any, ...]],
    cap_entry_fn: Callable[..., dict[str, Any]],
    *,
    missing_cap: str | None = None,
    owns_document: bool = True,
) -> CapabilityRegistry:
    """Build a verified registry adding cap_specs entries via cap_entry_fn, optionally omitting missing_cap."""
    raw = read_capability_registry_document(Path(registry_path))
    if missing_cap is not None:
        caps = [entry for entry in raw["capabilities"] if entry["id"] != missing_cap]
    else:
        caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for spec in cap_specs:
        cap_id = spec[1]
        if (missing_cap is not None and cap_id == missing_cap) or cap_id in existing_ids:
            continue
        caps.append(cap_entry_fn(*spec))
        existing_ids.add(cap_id)
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=owns_document)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def registry_with_promoted_fragment_without_cap(
    base: CapabilityRegistry,
    raw: dict[str, Any],
    fragment_path: Path | str,
    excluded_cap_id: str,
    *,
    transitive: bool = False,
    registry_type=CapabilityRegistry,
) -> CapabilityRegistry:
    """Promote non-existing fragment capabilities while excluding excluded_cap_id (optionally transitively)."""
    frag = json.loads(Path(fragment_path).read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    if isinstance(caps, list):
        kept_caps = [entry for entry in caps if entry["id"] != excluded_cap_id]
        raw["capabilities"] = kept_caps
        existing_ids = {entry["id"] for entry in kept_caps}
    else:
        raw["capabilities"] = {k: v for k, v in caps.items() if k != excluded_cap_id}
        kept_caps = raw["capabilities"]
        existing_ids = set(kept_caps)
    new_entries = [
        entry
        for entry in frag["capabilities"]
        if entry["id"] != excluded_cap_id and entry["id"] not in existing_ids
    ]
    reg = promote_fragment_capabilities(
        base,
        raw,
        {**frag, "capabilities": new_entries},
        registry_type=registry_type,
    )
    if not transitive:
        return reg
    entries = raw["capabilities"]
    entries_list = entries if isinstance(entries, list) else list(entries.values())
    removed = {excluded_cap_id}
    changed = True
    while changed:
        changed = False
        for entry in entries_list:
            if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                removed.add(entry["id"])
                changed = True
    if isinstance(entries, list):
        raw["capabilities"] = [entry for entry in entries if entry["id"] not in removed]
    else:
        raw["capabilities"] = {k: v for k, v in entries.items() if k not in removed}
    out = registry_type(raw)
    out.mark_evidence_verified(base.evidence_fingerprint)
    return out


def build_filtered_spec_registry(
    base_data: dict[str, Any],
    all_new_cap_ids: Iterable[str],
    specs: Iterable[dict[str, Any]],
    row_builder: Callable[[dict[str, Any]], dict[str, Any]],
    *,
    include_ids: tuple[str, ...],
    omit_id: str | None = None,
    evidence_fingerprint: str | None = None,
    strip_dependents: bool = False,
) -> CapabilityRegistry:
    """Build a registry filtering all_new_cap_ids/omit_id and appending row_builder(spec) for include_ids."""
    payload = json.loads(json.dumps(base_data))
    caps = list(payload["capabilities"])
    drop = set(all_new_cap_ids) if omit_id is None else {omit_id}
    if include_ids:
        drop = {omit_id} if omit_id is not None else set()
    if drop and strip_dependents:
        changed = True
        while changed:
            changed = False
            for row in caps:
                cid = row["id"]
                if cid not in drop and drop.intersection(row.get("dependencies", ())):
                    drop.add(cid)
                    changed = True
    caps = [row for row in caps if row["id"] not in drop]
    existing = {row["id"] for row in caps}
    for spec in specs:
        cid = str(spec["id"])
        if cid in include_ids and cid != omit_id and cid not in existing:
            caps.append(row_builder(spec))
    payload["capabilities"] = caps
    registry = CapabilityRegistry(payload)
    if evidence_fingerprint is not None:
        registry._evidence_fingerprint = evidence_fingerprint
    return registry


def promote_fragment_entries_registry(
    fragment_path: Path | str,
    entry_builder: Callable[[dict[str, Any]], dict[str, Any]],
    *,
    registry_path: Path | str = DEFAULT_CAPABILITY_REGISTRY,
    replace_existing: bool = True,
    exclude: str | None = None,
    strip_dependents: bool = False,
    verify_evidence: bool = True,
    owns_document: bool = False,
    evidence_fingerprint: str | None = None,
) -> CapabilityRegistry:
    """Build a registry by promoting fragment entries through entry_builder."""
    raw = read_capability_registry_document(Path(registry_path))
    caps = list(raw.get("capabilities", []))
    by_id = {entry["id"]: idx for idx, entry in enumerate(caps)}
    fragment = json.loads(Path(fragment_path).read_text(encoding="utf-8"))
    for entry in fragment["capabilities"]:
        cid = entry["id"]
        if exclude is not None and cid == exclude:
            continue
        if cid in by_id:
            if replace_existing:
                caps[by_id[cid]] = entry_builder(entry)
        else:
            caps.append(entry_builder(entry))
            by_id[cid] = len(caps) - 1
    if exclude is not None:
        if strip_dependents:
            caps = _strip_transitive_dependents(caps, exclude)
        else:
            caps = [entry for entry in caps if entry["id"] != exclude]
    raw["capabilities"] = caps
    reg = CapabilityRegistry(raw, _owns_document=owns_document)
    if verify_evidence:
        fp = (
            evidence_fingerprint
            if evidence_fingerprint is not None
            else load_default_capability_registry().evidence_fingerprint
        )
        if fp is not None:
            reg.mark_evidence_verified(fp)
    return reg


def build_registry_from_entries(
    entries: Iterable[dict[str, Any]],
    *,
    registry_path: Path | str = DEFAULT_CAPABILITY_REGISTRY,
    replace_existing: bool = True,
    exclude: str | None = None,
    strip_dependents: bool = False,
    sort_by_id: bool = False,
    verify_evidence: bool = True,
    evidence_fingerprint: str | None = None,
) -> CapabilityRegistry:
    """Build a registry by merging explicit capability entry dicts onto registry_path."""
    raw = read_capability_registry_document(Path(registry_path))
    caps = list(raw.get("capabilities", []))
    by_id = {entry["id"]: idx for idx, entry in enumerate(caps)}
    for entry in entries:
        cid = entry["id"]
        if exclude is not None and cid == exclude:
            continue
        if cid in by_id:
            if replace_existing:
                caps[by_id[cid]] = entry
        else:
            caps.append(entry)
            by_id[cid] = len(caps) - 1
    if exclude is not None:
        if strip_dependents:
            caps = _strip_transitive_dependents(caps, exclude)
        else:
            caps = [entry for entry in caps if entry["id"] != exclude]
    if sort_by_id:
        caps = sorted(caps, key=lambda item: item["id"])
    raw["capabilities"] = caps
    reg = CapabilityRegistry(raw)
    if verify_evidence:
        fp = (
            evidence_fingerprint
            if evidence_fingerprint is not None
            else load_default_capability_registry().evidence_fingerprint
        )
        if fp is not None:
            reg.mark_evidence_verified(fp)
    return reg


def upsert_capability_entries_registry(
    entries: Iterable[dict[str, Any]],
    *,
    registry_path: Path | str = DEFAULT_CAPABILITY_REGISTRY,
    update_fields: Iterable[str] = ("status", "blockers", "dependencies", "supported_profiles"),
    evidence_fingerprint: str | None = None,
    owns_document: bool = False,
) -> CapabilityRegistry:
    """Update specified fields on existing entries and append new capability entries."""
    raw = read_capability_registry_document(Path(registry_path))
    caps = raw["capabilities"]
    by_id = {entry["id"]: entry for entry in caps}
    fields = tuple(update_fields)
    for candidate in entries:
        cid = candidate["id"]
        if cid in by_id:
            existing = by_id[cid]
            for field in fields:
                if field in candidate:
                    existing[field] = candidate[field]
        else:
            caps.append(candidate)
            by_id[cid] = candidate
    reg = CapabilityRegistry(raw, _owns_document=owns_document)
    reg.mark_evidence_verified(
        evidence_fingerprint
        if evidence_fingerprint is not None
        else load_default_capability_registry().evidence_fingerprint
    )
    return reg


def build_trusted_spec_row(
    spec: dict[str, Any],
    *,
    summary_label: str,
) -> dict[str, Any]:
    """Build a trusted capability entry dict from a P2 wire spec mapping."""
    cap_id = str(spec["id"])
    tests = list(spec["tests"])
    return build_cap_entry(
        cap_id=cap_id,
        official_rules=spec["official_rules"],
        dependencies=spec["dependencies"],
        implementation_components=spec["implementation_components"],
        summary=f"Dedicated P2 {summary_label} capability {cap_id}.",
        inputs=("pinned catalog oracle face IR and validated helper contract",),
        outputs=("exact fail-closed OracleFaceIR lowering",),
        exclusions=("unmatched oracle text or missing trusted dependencies",),
        positive_tests=tests,
        negative_tests=(tests[0],),
        interaction_tests=tests,
        multiplayer_tests=tests,
        privacy_tests=tests,
        replay_tests=tests,
        dependency_fail_closed_rationale=f"Verified fail-closed gating in {tests[0]}.",
        implementation_mutation_rationale=f"Verified ruling invariants in {tests[1]}.",
    )


def promote_fragment_entries_trusted_registry(
    fragment_path: Path | str,
    *,
    registry_path: Path | str = DEFAULT_CAPABILITY_REGISTRY,
    summary_prefix: str,
    inputs: Iterable[str],
    outputs: Iterable[str],
    exclusions: Iterable[str],
    positive_tokens: Iterable[str],
    negative_tokens: Iterable[str],
    dependency_fail_closed_rationale: str,
    implementation_mutation_rationale: str,
) -> CapabilityRegistry:
    """Promote fragment entries as trusted capabilities classifying tests by token substrings."""
    pos_toks = tuple(positive_tokens)
    neg_toks = tuple(negative_tokens)

    def _entry(entry: dict[str, Any]) -> dict[str, Any]:
        short_tests = [t.rsplit(".", 1)[-1] for t in entry.get("tests", [])]
        pos_tests = [t for t in short_tests if any(tok in t for tok in pos_toks)] or short_tests[:1]
        neg_tests = [t for t in short_tests if any(tok in t for tok in neg_toks)] or short_tests[:1]
        return build_cap_entry(
            cap_id=entry["id"],
            version=entry.get("version", 1),
            official_rules=entry.get("official_rules", []),
            dependencies=entry.get("dependencies", []),
            implementation_components=entry.get("implementation_components", []),
            summary=f"{summary_prefix} {entry['id']}",
            inputs=inputs,
            outputs=outputs,
            exclusions=exclusions,
            positive_tests=pos_tests,
            negative_tests=neg_tests,
            interaction_tests=short_tests,
            multiplayer_tests=short_tests,
            privacy_tests=short_tests,
            replay_tests=short_tests,
            dependency_fail_closed_rationale=dependency_fail_closed_rationale,
            implementation_mutation_rationale=implementation_mutation_rationale,
            supported_profiles=entry.get("supported_profiles", ["traditional", "commander_duel", "commander_review"]),
            required_evidence=("positive", "negative", "interaction", "replay", "multiplayer", "privacy"),
        )

    return promote_fragment_entries_registry(fragment_path, _entry, registry_path=registry_path)


def upsert_card_spec_registry(
    card_specs: Iterable[tuple[Any, ...]],
    *,
    registry_path: Path | str,
    evidence_fingerprint: str | None,
    implementation_components: Iterable[str],
    main_test: str,
    multiplayer_test: str,
    profile_overrides: dict[str, list[str]] | None = None,
) -> CapabilityRegistry:
    """Upsert trusted P2 wire handler entries derived from CARD_SPECS tuples."""
    overrides = profile_overrides or {}
    default_profiles = ("traditional", "commander_duel", "commander_review")
    entries = [
        build_cap_entry(
            cap_id=cap_id,
            official_rules=("603.2",),
            dependencies=[d for d in deps if d != cap_id],
            supported_profiles=overrides.get(cap_id, default_profiles),
            summary=f"P2 wire handler for {cap_id}.",
            inputs=("pinned catalog oracle text",),
            outputs=("exact typed Oracle IR node",),
            exclusions=("unmatched face text or missing capability",),
            implementation_components=implementation_components,
            dependency_fail_closed_rationale=f"Fails closed in {main_test}.",
            implementation_mutation_rationale="Fails closed on mismatched text or missing capability.",
            positive_tests=(main_test,),
            negative_tests=(main_test,),
            interaction_tests=(main_test,),
            multiplayer_tests=(multiplayer_test,),
            privacy_tests=(main_test,),
            replay_tests=(main_test,),
        )
        for _, cap_id, _, deps, _, _, _ in card_specs
    ]
    return upsert_capability_entries_registry(
        entries,
        registry_path=registry_path,
        evidence_fingerprint=evidence_fingerprint,
    )


def add_fixture_card(
    db: Any,
    session: Any,
    caps: CapabilityRegistry,
    record: Any,
    *,
    seat: str,
    zone: str,
    ref: str,
    register_programs: Callable[..., Any],
    card_cls: Any,
) -> Any:
    """Register fixture programs for record and place a CardInstance into seat's zone."""
    engine = session.engine
    register_programs(
        db,
        engine.semantics,
        (record,),
        capability_registry=caps,
        profile=engine.state.config.review_profile,
    )
    card = card_cls(
        object_id=f"fixture:{ref}",
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        zone_timestamp=engine.state.event_sequence + 1,
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[seat].zones[zone].append(card.object_id)
    return card


def compile_pinned_card(
    registry: CapabilityRegistry,
    record: Any,
    *,
    compile_card_fn: Callable[..., Any],
    capability_profile: str = "commander_review",
) -> Any:
    """Compile a pinned oracle card record under registry."""
    return compile_card_fn(
        record,
        capability_registry=registry,
        capability_profile=capability_profile,
    )


def strict_bind_status(
    db: Any,
    caps: CapabilityRegistry,
    record: Any,
    *,
    compile_program_fn: Callable[..., Any],
    semantic_registry_cls: Any,
    bind_runtime_fn: Callable[..., Any],
    profile: str = "commander_review",
) -> tuple[bool, tuple[str, ...]]:
    """Compile and bind record under caps, returning (strict_capability_ready, blockers)."""
    program = compile_program_fn(
        db,
        record,
        semantic_registry=semantic_registry_cls(),
        capability_registry=caps,
        capability_profile=profile,
    )
    bound = bind_runtime_fn(program, capability_registry=caps, profile=profile)
    return bool(bound["strict_capability_ready"]), tuple(bound.get("blockers") or ())


def assert_card_exact_closed_bound(
    testcase: Any,
    pinned_db: Any,
    registry: CapabilityRegistry,
    record: Any,
    *,
    compile_card_fn: Callable[..., Any],
    compile_program_fn: Callable[..., Any],
    semantic_registry_cls: Any,
    bind_runtime_fn: Callable[..., Any],
    profile: str = "commander_review",
    assert_empty_residuals: bool = False,
    include_name_in_msg: bool = False,
) -> tuple[Any, Any, Any]:
    """Assert record compiles exact, closes capability trust, and binds with no blockers."""
    ir = compile_card_fn(record, capability_registry=registry, capability_profile=profile)
    msg = (record.name, ir.material_residuals) if include_name_in_msg else ir.material_residuals
    name_msg = record.name if include_name_in_msg else None
    testcase.assertEqual("exact", ir.status, msg)
    if assert_empty_residuals:
        testcase.assertEqual((), ir.material_residuals, name_msg)
    program = compile_program_fn(
        pinned_db,
        record,
        semantic_registry=semantic_registry_cls(),
        capability_registry=registry,
        capability_profile=profile,
    )
    testcase.assertEqual("capability_closed", program.trust_closure.get("trust_basis"), name_msg)
    testcase.assertEqual([], program.trust_closure.get("blockers"), name_msg)
    bound = bind_runtime_fn(program, capability_registry=registry, profile=profile)
    testcase.assertEqual([], bound.get("blockers"), name_msg)
    return record, ir, program


def setup_pinned_commander_fixture(
    cls: type,
    pinned_db: Path | str,
    deck_name: str,
    *,
    card_db_cls: Any,
    deck_cls: Any,
    entry_cls: Any,
    commander_name: str = "Isamaru, Hound of Konda",
    land_name: str = "Plains",
    land_count: int = 39,
) -> None:
    """Populate db, deck, caps, and prepared cache on a commander fixture test class."""
    cls.db = card_db_cls(pinned_db)
    cls.deck = deck_cls(
        deck_name,
        [
            entry_cls(commander_name, 1, "commander"),
            entry_cls(land_name, land_count),
        ],
        [commander_name],
    )
    cls.caps = load_default_capability_registry()
    cls.prepared = {}


def assert_fail_closed_and_altered_non_exact(
    testcase: Any,
    record: Any,
    ok: bool,
    blockers: Any,
    ok_missing: bool,
    *,
    replace_fn: Callable[..., Any],
    compile_card_fn: Callable[..., Any],
    capability_profile: str = "commander_review",
    **altered_fields: Any,
) -> None:
    """Assert precomputed strict bind passes, downgraded bind fails closed, and altered record is non-exact."""
    testcase.assertTrue(ok, blockers)
    testcase.assertFalse(ok_missing)
    altered = replace_fn(record, **altered_fields)
    ir = compile_card_fn(altered, capability_registry=testcase.caps, capability_profile=capability_profile)
    testcase.assertNotEqual("exact", ir.status)


def assert_whole_admission(
    testcase: Any,
    session: Any,
    record: Any,
    *,
    profile: str = "commander_review",
) -> None:
    """Compile and bind a caller-looked-up CardRecord and assert strict capability readiness."""
    from quorune.card_programs import bind_card_program_runtime
    from quorune.card_programs.adapters import compile_best_available_card_program

    program = compile_best_available_card_program(
        testcase.db,
        record,
        semantic_registry=session.engine.semantics,
        capability_registry=testcase.registry,
        capability_profile=profile,
    )
    binding = bind_card_program_runtime(
        program,
        capability_registry=testcase.registry,
        profile=profile,
    )
    testcase.assertTrue(binding["strict_capability_ready"], binding)


def assert_program_authority(test, registry, card, program, required, *, independent=()):
    """Check the original binding, a recomputed omission and registry withdrawal."""
    from dataclasses import replace
    from quorune.card_programs.binding import bind_semantic_program_runtime
    from quorune.oracle_ir import compile_oracle_card

    profile = "commander_review"
    options = dict(capability_registry=registry, profile=profile)
    original = bind_semantic_program_runtime(program, **options)
    test.assertTrue(original["strict"], original["blockers"])
    test.assertIn(required, original["required_registered_capabilities"])
    test.assertIn(required, program.capability_dependencies)
    test.assertFalse(set(independent).intersection(program.capability_dependencies))
    remaining = tuple(c for c in program.capability_dependencies if c != required)
    closure = registry.closure(remaining, profile=profile)
    test.assertTrue(closure.trusted, closure.blockers)
    mutant = replace(program, capability_dependencies=remaining, capability_closure=closure.to_dict())
    refused = bind_semantic_program_runtime(mutant, **options)
    test.assertFalse(refused["strict"])
    test.assertIn("capability:undeclared_runtime_dependency:" + required, refused["blockers"])
    raw = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
    next(row for row in raw["capabilities"] if row["id"] == required).update(
        status="blocked", blockers=["Withdraw one typed result"],
    )
    blocked = CapabilityRegistry(raw)
    blocked.mark_evidence_verified(registry.evidence_fingerprint)
    ir = compile_oracle_card(card, capability_registry=blocked, capability_profile=profile)
    test.assertNotEqual("exact", ir.status)
    test.assertTrue(any(required in reason for r in ir.material_residuals for reason in r.blockers))
    return ir
