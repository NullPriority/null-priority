"""Read-only crosswalk of rule conformance and profile-specific capability evidence.

Run as python -m scripts.audit_format_readiness. No row grants admission.
A citation establishes traceability only. An absent citation is a review lead.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.rule_owner_audit import owner_locations
from quorune.card_programs.trust import compute_match_trust_closure
from quorune.rule_conformance import (
    case_by_rule_id, discover_unittest_ids, validate_rule_conformance,
)
from quorune.rules_scheduler import _capability_ids_by_rule, _scheduler_context
from quorune.rules.capabilities import (
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.evidence import MINIMUM_TRUSTED_EVIDENCE
from quorune.rules.evidence_storage import read_evidence_document

ROOT = Path(__file__).resolve().parents[1]

if __package__:
    from .tooling_io import read_json
else:
    import sys as _sys
    _scripts_dir = str(Path(__file__).resolve().parent)
    if _scripts_dir not in _sys.path:
        _sys.path.insert(0, _scripts_dir)
    from tooling_io import read_json


def audit_owner_references(root, rules, capabilities):
    """Resolve navigation links independently of conformance or admission status."""
    locations = owner_locations(
        root, (),
        additional=(owner for group in (rules, capabilities)
                    for row in group.values() for owner in row["owners"]),
    )
    for group in (rules, capabilities):
        for row in group.values():
            row["unresolved_owners"] = [name for name in row["owners"] if not locations[name]]
    for row in rules.values():
        tasks = row["tasks"]
        if row["unresolved_owners"] and "verify_owner_reference" not in tasks:
            tasks.append("verify_owner_reference")
        if row["status"] == "blocked" and not row["owners"] and "locate_owner" not in tasks:
            tasks.append("locate_owner")
    return locations


def rule_rows(index, corpus, citations, known_tests):
    errors = validate_rule_conformance(corpus, index, known_test_ids=known_tests)
    if errors:
        raise ValueError("\n".join(errors[:10]))
    cases = case_by_rule_id(corpus)
    result = {}
    for rule in index["rules"]:
        key = rule["rule_id"]
        if key in result:
            raise ValueError(f"duplicate rule {key}")
        case = cases[key]
        owners = case["implementation_components"]
        links = sorted(citations.get(key, ()))
        tasks = ["review_profile_scope"]
        if not links and case["classification"] not in {"definition_only", "structural"}:
            tasks.append("check_registration" if owners else "locate_owner")
        if case["status"] == "unreviewed":
            tasks.append("review_semantics")
        elif case["status"] not in {"passing", "definition_only"}:
            tasks.append("resolve_conformance_blockers")
        if case["assertion_kind"] == "unsupported_fail_closed":
            tasks.append("verify_support_boundary")
        result[key] = {
            "section": rule["heading"], "profiles": rule["applicability_profiles"],
            "classification": case["classification"], "case": case["case_id"], "status": case["status"],
            "assertion": case["assertion_kind"], "owners": owners,
            "tests": case["executable_test_ids"], "blockers": case["blockers"],
            "dependencies": sorted(set(rule["dependency_ids"] + case["dependency_rule_ids"])),
            "missing_scenarios": sorted(set(case["required_scenarios"]) - set(case["covered_scenarios"])),
            "capabilities": links, "tasks": tasks,
        }
    unknown = set(citations) - result.keys()
    if unknown:
        raise ValueError(f"unindexed rule references {sorted(unknown)}")
    return result


def attach_profile_scope(index, rows, capabilities, profile, source, document):
    """Attach profile decisions without modifying any global evidence verdict."""
    from scripts.nightly_rules import PROFILE, applicability
    from scripts.update_rules_derived import profile_applicability

    if profile != PROFILE:
        return {"reviewed": 0, "pending": len(rows), "available": False}
    if document != profile_applicability(source, index):
        raise ValueError("Stale profile applicability metadata")
    inventory = {item["rule_id"]: item for item in index["rules"]}
    if rows.keys() != inventory.keys():
        raise ValueError("Scope audit requires the complete rule inventory")
    coverage = applicability(inventory, document, capabilities, index["source_sha256"])
    proposals = {item["rule_id"]: item for item in document["entries"]}
    for key, row in rows.items():
        proposal = proposals.get(key, {})
        issues = coverage["gaps"].get(key, [])
        row["profile_scope"] = proposal.get("scope", "unknown")
        row["profile_dependencies"] = proposal.get("dependencies", [])
        row["scope_issues"] = issues
        if not issues:
            row["tasks"].remove("review_profile_scope")
    return {
        "available": True, "reviewed": coverage["reviewed"],
        "pending": len(coverage["gaps"]), "proposed": coverage["proposed"],
        "reviewed_by_scope": dict(Counter(
            row["profile_scope"] for row in rows.values() if not row["scope_issues"]
        )),
    }


def registration_triage(row: dict) -> dict:
    owners = set(row["shared_owner_candidates"])
    tests = set(row["shared_test_candidates"])
    ancestry = set(row["related_rule_candidates"]) - owners - tests
    joint = owners & tests
    if joint:
        lead = "same_capability"
    elif owners and tests:
        lead = "disjoint"
    elif owners:
        lead = "owner_only"
    elif tests:
        lead = "test_only"
    else:
        lead = "related_only" if ancestry else "unmapped"
    return {"registration_lead": lead, "joint_candidates": sorted(joint),
            "ancestry_only_candidates": sorted(ancestry)}


def evidence_gaps(required, tests, known):
    missing = sorted(kind for kind in required if not known.intersection(tests.get(kind, ())))
    stale = sorted({test for ids in tests.values() for test in ids if test not in known})
    return missing, stale


def registration_evidence(row, capabilities, declarations, known):
    """Compare exact static IDs. A capability-wide citation never proves a test."""
    direct = set(row["capabilities"])
    candidates = set(row.get("joint_candidates", ()))
    case_tests = set(row["tests"])
    comparisons = {}
    for key in sorted(direct | candidates):
        groups = declarations.get(key, {})
        declared = {test for ids in groups.values() for test in ids}
        common = declared & case_tests & known
        comparisons[key] = {
            "relationship": "cited" if key in direct else "candidate",
            "shared_owners": sorted(set(row["owners"]) & set(capabilities[key]["owners"])),
            "shared_tests": sorted(common),
            "shared_by_class": {
                kind: sorted(common.intersection(ids)) for kind, ids in sorted(groups.items())
                if not common.isdisjoint(ids)
            },
            "case_tests_without_binding": sorted(case_tests - common),
            "other_declared_test_count": len(declared - case_tests),
            "declaration_count": sum(len(ids) for ids in groups.values()),
            "unresolved_tests": sorted((declared | case_tests) - known),
        }
    return comparisons


def audit(profile):
    def read(path):
        return read_json(ROOT / path)

    index = read("rules/rule-index.json")
    corpus = read("rules/conformance-cases.json")
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    if any(raw[k] != index[k] for k in ("effective_date", "source_sha256")):
        raise ValueError("rule and capability snapshots differ")
    registry = load_default_capability_registry()
    match = compute_match_trust_closure([], registry=registry, profile=profile)
    evidence = read_evidence_document(ROOT / "quorune/rules/capability-evidence.json")
    if not registry.evidence_fingerprint or registry.evidence_fingerprint != evidence["fingerprint"]:
        raise ValueError("evidence snapshot mismatch")
    known = discover_unittest_ids(ROOT)
    tests = defaultdict(lambda: defaultdict(set))
    for row in evidence["declarations"]:
        if profile in row["supported_profiles"]:
            tests[row["capability_id"]][row["evidence_class"]].add(row["test_id"])
    citations = defaultdict(set)
    owner_links = defaultdict(set)
    test_links = defaultdict(set)
    capabilities = {}
    for cap in registry.capabilities():
        if profile not in cap["supported_profiles"]:
            continue
        key = cap["id"]
        for rule in cap["official_rules"]:
            citations[rule].add(key)
        for owner in cap["implementation_components"]:
            owner_links[owner].add(key)
        for ids in tests[key].values():
            for test in ids:
                test_links[test].add(key)
        closure = registry.closure([key], profile=profile)
        required = sorted(set(cap["required_evidence"]) | MINIMUM_TRUSTED_EVIDENCE)
        missing, stale = evidence_gaps(required, tests[key], known)
        capabilities[key] = {
            "mutation": cap["implementation_mutation_status"],
            "withdrawal": cap["dependency_fail_closed_status"],
            "status": cap["status"], "owners": cap["implementation_components"],
            "dependencies": cap["dependencies"], "rules": cap["official_rules"],
            "reachable": sorted(closure.reachable),
            "required": required, "missing_static_witness": missing,
            "unresolved_test_ids": stale, "closure_blockers": list(closure.blockers),
            "direct_format_root": key in match["format_capabilities"],
            "witness_counts": {kind: len(ids) for kind, ids in tests[key].items()},
        }
    rules = rule_rows(index, corpus, citations, known)
    locations = audit_owner_references(ROOT, rules, capabilities)
    profile_summary = attach_profile_scope(
        index, rules, capabilities, profile,
        read("platform/profile-reviews.json"), read("rules/profile-applicability.json"),
    )
    # The scheduler owns subsystem assignment and dotted ancestry. Ancestors
    # are investigation leads only, never proof of an exact registration.
    context = _scheduler_context(index, corpus, read("platform/rules-subsystems.json"))
    related = _capability_ids_by_rule(list(rules), raw)
    for key, row in rules.items():
        section = context["rules_by_id"][key]["section"]["id"]
        row["subsystem"] = context["section_to_subsystem"][section]
        if "check_registration" in row["tasks"] or "locate_owner" in row["tasks"]:
            row["related_rule_candidates"] = sorted(set(related[key]) & capabilities.keys())
            row["shared_owner_candidates"] = sorted({
                key for owner in row["owners"] for key in owner_links[owner]
            })
            row["shared_test_candidates"] = sorted({
                key for test in row["tests"] for key in test_links[test]
            })
            row.update(registration_triage(row))
        if row["status"] == "passing":
            row["registration_evidence"] = registration_evidence(row, capabilities, tests, known)
    return {
        "profile": profile, "source_sha256": index["source_sha256"],
        "registry": registry.fingerprint, "evidence": registry.evidence_fingerprint,
        "format_blockers": match["blockers"], "format_roots": match["format_capabilities"],
        "scope": "Profile decisions and static references only. No execution credit.",
        "profile_review": profile_summary,
        "summary": {
            "rules": len(rules), "capabilities": len(capabilities),
            "unresolved_rule_owners_by_status": dict(Counter(
                r["status"] for r in rules.values() if r["unresolved_owners"]
            )),
            "blocked_without_owners": sum(
                r["status"] == "blocked" and not r["owners"] for r in rules.values()
            ),
            "uncited_behavioral_leads": dict(Counter(
                r["registration_lead"] for r in rules.values()
                if r["classification"] == "behavioral" and r["status"] == "passing"
                and not r["capabilities"]
            )),
            "passing_without_direct_citation": sum(
                r["status"] == "passing" and not r["capabilities"] for r in rules.values()
            ),
            "uncited_passing_by_type": dict(Counter(
                r["classification"] for r in rules.values()
                if r["status"] == "passing" and not r["capabilities"]
            )),
            "cited_passing_without_shared_test": sum(
                r["status"] == "passing" and bool(r["capabilities"])
                and not any(item["shared_tests"] for item in r["registration_evidence"].values()
                            if item["relationship"] == "cited")
                for r in rules.values()
            ),
            "tasks": dict(Counter(task for r in rules.values() for task in r["tasks"])),
            "status": dict(Counter(r["status"] for r in rules.values())),
            "blocked_closures": sum(bool(c["closure_blockers"]) for c in capabilities.values()),
            "capabilities_without_owners": sum(not c["owners"] for c in capabilities.values()),
            "capabilities_with_unresolved_owners": sum(
                bool(c["unresolved_owners"]) for c in capabilities.values()
            ),
            "missing_static_witness": sum(bool(c["missing_static_witness"]) for c in capabilities.values()),
            "unresolved_test_ids": len({t for c in capabilities.values() for t in c["unresolved_test_ids"]}),
        },
        "owner_locations": locations,
        "subsystems": {
            key: context["subsystem_by_id"][key]["depends_on"]
            for key in context["ordered_subsystem_ids"]
        },
        "rules": rules, "capabilities": capabilities,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="commander_review")
    args = parser.parse_args()
    print(json.dumps(audit(args.profile), sort_keys=True, separators=(",", ":")))
