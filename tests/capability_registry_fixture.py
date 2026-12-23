"""Shared capability-registry setup for test fragments and withdrawal probes."""

from quorune.rules.capabilities import CapabilityRegistry


def promote_fragment_capabilities(
    base: CapabilityRegistry,
    raw: dict,
    frag: dict,
    *,
    registry_type=CapabilityRegistry,
) -> CapabilityRegistry:
    caps = raw["capabilities"]
    template = next(c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted")
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field] = tests
        if isinstance(caps, list):
            if promoted["id"] in existing_ids:
                caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
            else:
                caps.append(promoted)
                existing_ids.add(promoted["id"])
        else:
            caps[promoted["id"]] = promoted
    reg = registry_type(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def without_capabilities_normalizing_dependencies(
    base: CapabilityRegistry,
    raw: dict,
    removed: set[str],
    *,
    registry_type=CapabilityRegistry,
) -> CapabilityRegistry:
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    for entry in entries:
        entry["dependencies"] = [dep for dep in entry.get("dependencies", ()) if dep not in removed]
    reg = registry_type(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def without_capabilities_preserving_missing_dependencies(
    base: CapabilityRegistry,
    raw: dict,
    removed: set[str],
    *,
    registry_type=CapabilityRegistry,
) -> CapabilityRegistry:
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    for entry in entries:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = registry_type(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def wire_capability_entry(
    *,
    cap_id,
    official_rules,
    dependencies,
    implementation_components,
    summary,
    inputs,
    positive_tests,
    negative_tests,
    interaction_tests,
    multiplayer_tests,
    privacy_tests,
    replay_tests,
    dependency_fail_closed_rationale,
    status="trusted",
) -> dict:
    """Construct the shared P2 wire evidence fields without copying caller values."""
    return {
        "id": cap_id,
        "version": 1,
        "status": status,
        "official_rules": official_rules,
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "dependencies": dependencies,
        "implementation_components": implementation_components,
        "applicability": {
            "summary": summary,
            "inputs": inputs,
            "outputs": ["exact non-lowerable OracleNode gated on capability closure"],
            "exclusions": ["non-matching oracle text or untrusted capability"],
        },
        "required_evidence": [
            "positive",
            "negative",
            "interaction",
            "multiplayer",
            "privacy",
            "replay",
        ],
        "positive_tests": positive_tests,
        "negative_tests": negative_tests,
        "interaction_tests": interaction_tests,
        "multiplayer_tests": multiplayer_tests,
        "privacy_tests": privacy_tests,
        "replay_tests": replay_tests,
        "blockers": [],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": dependency_fail_closed_rationale,
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
    }
