from __future__ import annotations

"""Rebind the new delivery cohort selected by a verified current census."""

import gzip
import json
from pathlib import Path
from typing import Any, Mapping

from quorune.card_programs import bind_card_program_runtime
from quorune.frontier_storage import unpack_frontier_document
from quorune.card_programs.adapters import compile_best_available_card_program
from scripts.cohort_compilation import compile_cohort_card as compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.work_selection_evidence import validate_harvest_forecast_correction


ROOT = Path(__file__).resolve().parents[1]
FRONTIER = ROOT / "coverage/card-unlock-frontier.json.gz"
PROBE_ID = "batched-card-support-current-census-v2"
SIGNED_PROBE_ID = "batched-card-support-signed-cohort-v3"


def _promoted_ids(baseline, current):
    return sorted({
        str(row["oracle_id"])
        for row in current["cards"]
        if row.get("card_program_trust_basis") == "capability_closed"
        and str(row["oracle_id"]) in baseline
        and baseline[str(row["oracle_id"])].get("card_program_trust_basis") != "capability_closed"
    })


def _unique_frontier_cards(frontier):
    cards = frontier["cards"]
    by_id = {row.get("oracle_id"): row for row in cards}
    if len(by_id) != len(cards) or any(not isinstance(key, str) or not key for key in by_id):
        raise ValueError("Signed delivery measurement requires unique Oracle IDs")
    return by_id


def _node_counts(row):
    nodes = row.get("abilities", ())
    return sum(node.get("status") == "exact" for node in nodes), sum(len(node.get("residuals", ())) for node in nodes)


def signed_census_delivery_measurement(*, frontier, current, cohort_artifact, transition_receipt):
    """Measure signed changes on the fully rebound v2 promoted cohort."""
    if (
        not frontier.get("fingerprint") or not current.get("fingerprint")
        or transition_receipt.get("frontier_fingerprint") != frontier["fingerprint"]
        or cohort_artifact.get("frontier_fingerprint") != current["fingerprint"]
        or not frontier.get("card_data_snapshot")
        or frontier["card_data_snapshot"] != current.get("card_data_snapshot")
        or any(value.get("limited") or not value.get("commander_legal_only") for value in (frontier, current))
    ):
        raise ValueError("Signed delivery measurement requires its two current pinned frontiers")
    baseline = _unique_frontier_cards(frontier)
    head = _unique_frontier_cards(current)
    if baseline.keys() != head.keys():
        raise ValueError("Signed delivery measurement requires the same complete Oracle IDs")
    candidates = _promoted_ids(baseline, current)
    measurement = transition_receipt["measurement"]
    if (
        not candidates or measurement.get("probe_id") != PROBE_ID
        or measurement.get("affected_commander_cards") != len(candidates)
        or measurement.get("complete_card_gain") != len(candidates)
    ):
        raise ValueError("Signed delivery measurement requires every promoted v2 card to rebound")

    exact_changes = []
    residual_changes = []
    for oracle_id in candidates:
        old_exact, old_residuals = _node_counts(baseline[oracle_id])
        new_exact, new_residuals = _node_counts(head[oracle_id])
        exact_changes.append(new_exact - old_exact)
        residual_changes.append(old_residuals - new_residuals)
    gross_exact = sum(max(0, change) for change in exact_changes)
    gross_residuals = sum(max(0, change) for change in residual_changes)
    if (gross_exact, gross_residuals) != (measurement["exact_ability_gain"], measurement["material_residual_reduction"]):
        raise ValueError("Signed delivery measurement does not reconcile with the recorded v2 gains")
    return {
        "probe_id": SIGNED_PROBE_ID,
        "transition_id": transition_receipt["transition_id"],
        "base_frontier_fingerprint": frontier["fingerprint"],
        "current_frontier_fingerprint": current["fingerprint"],
        "primary_receipt_fingerprint": transition_receipt["receipt_fingerprint"],
        "complete_card_gain": len(candidates),
        "original_exact_ability_gain": gross_exact,
        "exact_ability_gain": sum(exact_changes),
        "material_residual_reduction": sum(residual_changes),
    }


def verify_signed_delivery_correction(correction, measured):
    """Require the declared correction to match its executable signed result."""
    correction = validate_harvest_forecast_correction(correction)
    expected = {
        "transition_id": measured["transition_id"],
        "measurement_probe_id": measured["probe_id"],
        "original_expected_complete_card_gain": measured["complete_card_gain"],
        "certified_complete_card_lower_bound": measured["complete_card_gain"],
        "certified_exact_ability_lower_bound": measured["exact_ability_gain"],
        "certified_material_residual_reduction_lower_bound": measured["material_residual_reduction"],
    }
    if any(correction[key] != value for key, value in expected.items()):
        raise ValueError("Signed delivery forecast correction differs from its verified cohort")


def current_census_delivery_measurement(
    *, frontier: Mapping[str, Any], bundle_id: str, probe_id: str,
    cards_by_oracle_id: Mapping[str, Any], coverage: Mapping[str, Any],
    cohort_fingerprint: str, database: Any,
) -> dict[str, Any]:
    if probe_id != PROBE_ID or database is None:
        raise ValueError("Delivery measurement requires its versioned probe and pinned database")
    current = unpack_frontier_document(json.loads(gzip.decompress(FRONTIER.read_bytes())))
    registry = load_default_capability_registry()
    if (current.get("capability_registry_fingerprint") != registry.fingerprint
            or current.get("capability_evidence_fingerprint") != registry.evidence_fingerprint
            or current.get("limited") or not current.get("commander_legal_only")):
        raise ValueError("Delivery measurement requires the current complete capability-bound Commander frontier")
    if current.get("card_data_snapshot") != frontier.get("card_data_snapshot"):
        raise ValueError("Delivery measurement baseline and current snapshot differ")
    baseline = {str(row["oracle_id"]): row for row in frontier["cards"]}
    candidates = _promoted_ids(baseline, current)
    semantics = SemanticRegistry()
    complete = set()
    abilities = residuals = 0
    for oracle_id in candidates:
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise ValueError("Delivery measurement is missing a pinned Commander record")
        program = compile_best_available_card_program(database, record, semantic_registry=semantics,
            capability_registry=registry, capability_profile="commander_review")
        if not bind_card_program_runtime(program, capability_registry=registry, profile="commander_review")["strict_capability_ready"]:
            continue
        complete.add(oracle_id)
        ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        old = baseline[oracle_id].get("abilities", ())
        abilities += max(0, sum(node.exact for face in ir.faces for node in face.nodes) - sum(row.get("status") == "exact" for row in old))
        residuals += max(0, sum(len(row.get("residuals", ())) for row in old) - len(ir.material_residuals))
    return {
        "measurement_id": "measurement:" + bundle_id.split(":", 1)[-1],
        "bundle_id": bundle_id, "probe_id": probe_id, "cohort_fingerprint": cohort_fingerprint,
        "affected_commander_cards": len(candidates), "complete_card_gain": len(complete),
        "one_additional_blocker_cards": 0, "two_additional_blocker_cards": 0,
        "exact_ability_gain": abilities, "material_residual_reduction": residuals,
        "decision": "bounded_executable" if len(complete) >= int(coverage["minimum_complete_card_gain"]) else "retired_below_harvest_floor",
        "grants_gameplay_trust": False,
    }
