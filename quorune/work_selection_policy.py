from __future__ import annotations

from typing import Any, Mapping, Sequence

from .work_selection_bundles import (
    single_candidate_bundle,
    validate_bundle_policy,
    validate_prerequisite_exceptions,
    WorkSelectionBundleError,
)
from .work_selection_common import (
    WorkSelectionError,
    mapping as _mapping,
    nonnegative_int as _nonnegative_int,
)
from .work_selection_evidence import validate_harvest_history


WORK_SELECTION_SCHEMA_VERSION = 5
_CANDIDATE_CLASSES = {
    "ci_correctness",
    "replay_privacy_defect",
    "prohibited_runtime_semantics",
    "architecture_owner_or_mutation_defect",
    "interaction_assurance",
    "rules_foundation",
    "compiler_harvest",
    "card_family",
}
_REQUIRED_CANDIDATE_FIELDS = {
    "candidate_id",
    "candidate_class",
    "universal_subsystem",
    "reusable_piece_ids",
    "rules_dependency_ids",
    "compiler_readiness",
    "runtime_readiness",
    "assurance_readiness",
    "affected_commander_cards",
    "sole_blocker_cards",
    "one_additional_blocker_cards",
    "two_additional_blocker_cards",
    "expected_exact_ability_gain",
    "expected_complete_card_gain",
    "expected_material_residual_reduction",
    "interaction_debt_introduced",
    "architecture_debt_removed",
    "direct_write_migration",
    "engine_extraction",
    "runtime_oracle_text_removal",
    "estimated_effort",
    "reranking_reason",
    "eligible",
    "implementation_eligible",
    "work_state",
    "measurement_task",
    "priority_within_class",
    "bundle",
}
_REASON_FIELD = "reason"
_STATUS_FIELD = "status"
_BUNDLE_OUTPUT_FIELDS = {
    "bundle_id",
    "member_family_ids",
    "canonical_owner_ids",
    "source_contexts",
    "normalized_literal_parameters",
    "shared_dependencies",
    "shared_grammar",
    "estimated_implementation_hours",
    "estimated_probe_hours",
    "estimated_generation_hours",
    "estimated_cycle_hours",
    "predicted_complete_cards_per_cycle_hour",
    "predicted_normalized_value_per_cycle_hour",
    "expected_downstream_closure",
    "explicit_exclusions",
    "measurement_status",
    "synthesized",
}


def _validated_priority_policy(
    policy: Mapping[str, Any],
) -> tuple[list[str], int]:
    priority_classes = [str(value) for value in policy.get("priority_classes", [])]
    if (
        not priority_classes
        or len(priority_classes) != len(set(priority_classes))
        or set(priority_classes) != _CANDIDATE_CLASSES
    ):
        raise WorkSelectionError(
            "Work-selection priority classes must name every known class once"
        )
    assurance = _mapping(
        policy.get("interaction_assurance"), "interaction_assurance"
    )
    starting_uncovered = _nonnegative_int(
        assurance.get("starting_uncovered_high_risk_pairs"),
        "starting_uncovered_high_risk_pairs",
    )
    return priority_classes, starting_uncovered


def _validated_coverage_policy(coverage: Mapping[str, Any]) -> dict[str, Any]:
    fields = {
        "minimum_pr_complete_card_gain": 500,
        "minimum_complete_card_gain": 50,
        "minimum_exact_ability_gain": 100,
        "minimum_material_residual_reduction": 100,
        "minimum_prerequisite_complete_card_gain": 1,
        "minimum_prerequisite_downstream_card_gain": 50,
        "maximum_consecutive_prerequisite_exceptions": 1,
        "candidate_limit": 1,
    }
    values = {
        field: _nonnegative_int(coverage.get(field), field) for field in fields
    }
    rank_order = [str(value) for value in coverage.get("rank_order", [])]
    expected_rank_fields = {
        "expected_exact_ability_gain",
        "expected_complete_card_gain",
        "expected_material_residual_reduction",
    }
    invalid = (
        any(values[field] < minimum for field, minimum in fields.items())
        or values["minimum_prerequisite_complete_card_gain"]
        >= values["minimum_complete_card_gain"]
        or values["minimum_prerequisite_downstream_card_gain"]
        < values["minimum_complete_card_gain"]
        or len(rank_order) != len(set(rank_order))
        or set(rank_order) != expected_rank_fields
    )
    if invalid:
        raise WorkSelectionError(
            "Coverage work must declare the card, ability, residual, ranking, and candidate thresholds"
        )
    return {
        **values,
        "coverage_rank_order": rank_order,
        "excluded_efforts": {
            str(value) for value in coverage.get("excluded_efforts", []) if value
        },
    }


def _validated_prerequisite_exceptions(
    coverage: Mapping[str, Any], *, minimum_downstream_gain: int
) -> list[Mapping[str, Any]]:
    try:
        return validate_prerequisite_exceptions(
            coverage,
            minimum_downstream_gain=minimum_downstream_gain,
        )
    except WorkSelectionBundleError as exc:
        raise WorkSelectionError(str(exc)) from exc


def _validated_candidate_bundles(
    coverage: Mapping[str, Any],
) -> tuple[list[Mapping[str, Any]], dict[str, int]]:
    try:
        return validate_bundle_policy(coverage)
    except WorkSelectionBundleError as exc:
        raise WorkSelectionError(str(exc)) from exc


def _validated_reviewed_history(
    policy: Mapping[str, Any]
) -> list[Mapping[str, Any]]:
    history = list(policy.get("reviewed_rerank_history", []))
    ids: set[str] = set()
    expected = {"candidate_id", "selected_over", _REASON_FIELD}
    for index, raw in enumerate(history):
        row = _mapping(raw, f"reviewed_rerank_history[{index}]")
        if set(row) != expected:
            raise WorkSelectionError(
                "Reviewed rerank history entries have an invalid shape"
            )
        candidate_id = str(row.get("candidate_id") or "")
        selected_over = str(row.get("selected_over") or "")
        reason = str(row.get(_REASON_FIELD) or "")
        if not candidate_id or not selected_over or not reason:
            raise WorkSelectionError(
                "Reviewed rerank history entries must be complete"
            )
        if candidate_id in ids:
            raise WorkSelectionError(
                f"Duplicate reviewed rerank history entry: {candidate_id}"
            )
        ids.add(candidate_id)
    return history


def _validated_policy(
    policy: Mapping[str, Any], harvest_history: Mapping[str, Any]
) -> dict[str, Any]:
    if int(policy.get("policy_version") or 0) != 11:
        raise WorkSelectionError("Unsupported work-selection policy")
    priority_classes, starting_uncovered = _validated_priority_policy(policy)
    coverage = _mapping(policy.get("coverage_family"), "coverage_family")
    validated_coverage = _validated_coverage_policy(coverage)
    prerequisite_exceptions = _validated_prerequisite_exceptions(
        coverage,
        minimum_downstream_gain=int(
            validated_coverage["minimum_prerequisite_downstream_card_gain"]
        ),
    )
    candidate_bundles, value_weights = _validated_candidate_bundles(coverage)
    harvest = validate_harvest_history(
        harvest_history,
        minimum_gain=int(validated_coverage["minimum_complete_card_gain"]),
    )
    return {
        "policy_version": 11,
        "priority_classes": priority_classes,
        "starting_uncovered_high_risk_pairs": starting_uncovered,
        **validated_coverage,
        **harvest,
        "candidate_bundles": candidate_bundles,
        "value_weights": value_weights,
        "approved_prerequisite_exceptions": prerequisite_exceptions,
        "reviewed_rerank_history": _validated_reviewed_history(policy),
    }


def _readiness(status: str, evidence: str) -> dict[str, str]:
    return {_STATUS_FIELD: status, "evidence": evidence}


def _debt(value: int | None, basis: str) -> dict[str, Any]:
    return {"expected_count": value, "basis": basis}


def _candidate(
    *,
    candidate_id: str,
    candidate_class: str,
    universal_subsystem: str,
    compiler_readiness: Mapping[str, str],
    runtime_readiness: Mapping[str, str],
    assurance_readiness: Mapping[str, str],
    estimated_effort: str,
    reranking_reason: str,
    eligible: bool,
    reusable_piece_ids: Sequence[str] = (),
    rules_dependency_ids: Sequence[str] = (),
    affected_commander_cards: int | None = 0,
    sole_blocker_cards: int | None = 0,
    one_additional_blocker_cards: int | None = 0,
    two_additional_blocker_cards: int | None = 0,
    expected_exact_ability_gain: int | None = 0,
    expected_complete_card_gain: int | None = 0,
    expected_material_residual_reduction: int | None = 0,
    interaction_debt_introduced: Mapping[str, Any] | None = None,
    architecture_debt_removed: Mapping[str, Any] | None = None,
    direct_write_migration: Mapping[str, Any] | None = None,
    engine_extraction: Mapping[str, Any] | None = None,
    runtime_oracle_text_removal: Mapping[str, Any] | None = None,
    priority_within_class: int = 0,
    bundle: Mapping[str, Any] | None = None,
    work_state: str = "implementation",
    implementation_eligible: bool | None = None,
    measurement_task: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if candidate_class not in _CANDIDATE_CLASSES:
        raise WorkSelectionError(f"Unknown candidate class: {candidate_class}")
    bundle_payload = dict(bundle or single_candidate_bundle(candidate_id))
    if (
        set(bundle_payload) != _BUNDLE_OUTPUT_FIELDS
        or not str(bundle_payload.get("bundle_id") or "")
        or not bundle_payload.get("member_family_ids")
        or type(bundle_payload.get("synthesized")) is not bool
    ):
        raise WorkSelectionError("Work-selection bundle output is incomplete")
    effective_implementation_eligible = (
        bool(eligible)
        if implementation_eligible is None
        else bool(implementation_eligible)
    )
    measurement_payload = (
        dict(measurement_task) if measurement_task is not None else None
    )
    measurement_filter = (
        measurement_payload.get("source_corpus_filter")
        if isinstance(measurement_payload, Mapping)
        else None
    )
    if work_state == "implementation":
        if effective_implementation_eligible != bool(eligible) or measurement_payload:
            raise WorkSelectionError(
                "Implementation candidates cannot carry measurement-only state"
            )
    elif work_state == "cohort_measurement":
        if (
            not eligible
            or effective_implementation_eligible
            or not isinstance(measurement_payload, Mapping)
            or set(measurement_payload)
            != {
                "source_corpus_filter",
                "owner_operation_hypothesis",
                "grammar_boundary",
                "explicit_exclusions",
                "cards_and_residuals_to_inspect",
                "estimated_probe_hours",
                "upgrade_evidence",
                "grants_gameplay_trust",
            }
            or measurement_payload.get("grants_gameplay_trust") is not False
            or not isinstance(measurement_filter, Mapping)
            or measurement_filter.get("ability_statuses") != ["unresolved"]
            or "lowerable_untrusted_only" in measurement_filter
        ):
            raise WorkSelectionError(
                "Cohort measurements require one complete non-authoritative task"
            )
    else:
        raise WorkSelectionError(f"Unknown work state: {work_state}")
    row = {
        "candidate_id": candidate_id,
        "candidate_class": candidate_class,
        "universal_subsystem": universal_subsystem,
        "reusable_piece_ids": sorted({str(value) for value in reusable_piece_ids}),
        "rules_dependency_ids": sorted({str(value) for value in rules_dependency_ids}),
        "compiler_readiness": dict(compiler_readiness),
        "runtime_readiness": dict(runtime_readiness),
        "assurance_readiness": dict(assurance_readiness),
        "affected_commander_cards": affected_commander_cards,
        "sole_blocker_cards": sole_blocker_cards,
        "one_additional_blocker_cards": one_additional_blocker_cards,
        "two_additional_blocker_cards": two_additional_blocker_cards,
        "expected_exact_ability_gain": expected_exact_ability_gain,
        "expected_complete_card_gain": expected_complete_card_gain,
        "expected_material_residual_reduction": expected_material_residual_reduction,
        "interaction_debt_introduced": dict(interaction_debt_introduced or {}),
        "architecture_debt_removed": dict(architecture_debt_removed or {}),
        "direct_write_migration": dict(direct_write_migration or _debt(0, "none")),
        "engine_extraction": dict(engine_extraction or _debt(0, "none")),
        "runtime_oracle_text_removal": dict(
            runtime_oracle_text_removal or _debt(0, "none")
        ),
        "estimated_effort": estimated_effort,
        "reranking_reason": reranking_reason,
        "eligible": bool(eligible),
        "implementation_eligible": effective_implementation_eligible,
        "work_state": work_state,
        "measurement_task": measurement_payload,
        "priority_within_class": _nonnegative_int(
            priority_within_class, "priority_within_class"
        ),
        "bundle": bundle_payload,
    }
    if set(row) != _REQUIRED_CANDIDATE_FIELDS:
        raise WorkSelectionError("Work-selection candidate shape is incomplete")
    return row


def _selection_policy_payload(validated: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "starting_uncovered_high_risk_pairs": validated[
            "starting_uncovered_high_risk_pairs"
        ],
        "minimum_complete_card_gain": validated["minimum_complete_card_gain"],
        "minimum_pr_complete_card_gain": validated["minimum_pr_complete_card_gain"],
        "minimum_exact_ability_gain": validated["minimum_exact_ability_gain"],
        "minimum_material_residual_reduction": validated[
            "minimum_material_residual_reduction"
        ],
        "minimum_prerequisite_complete_card_gain": validated[
            "minimum_prerequisite_complete_card_gain"
        ],
        "minimum_prerequisite_downstream_card_gain": validated[
            "minimum_prerequisite_downstream_card_gain"
        ],
        "maximum_consecutive_prerequisite_exceptions": validated[
            "maximum_consecutive_prerequisite_exceptions"
        ],
        "consecutive_subthreshold_harvests": validated[
            "consecutive_subthreshold_harvests"
        ],
        "observed_harvest_count": len(validated["harvest_outcome_history"]),
        "observed_subthreshold_harvest_count": validated[
            "subthreshold_harvests"
        ],
        "observed_card_gain_absolute_error": validated[
            "card_gain_absolute_error"
        ],
        "observed_expected_gain_count": validated["known_expected_harvests"],
        "harvest_outcome_status": validated["semantic_outcome_status"],
        "pending_harvest_transition_id": (
            str(validated["pending_transition"].get("transition_id") or "")
            if validated["pending_transition"] is not None
            else None
        ),
        "coverage_rank_order": validated["coverage_rank_order"],
        "coverage_candidate_limit": validated["candidate_limit"],
        "excluded_efforts": sorted(validated["excluded_efforts"]),
        "approved_prerequisite_exceptions": validated[
            "approved_prerequisite_exceptions"
        ],
        "candidate_bundle_ids": [
            str(row["bundle_id"]) for row in validated["candidate_bundles"]
        ],
        "value_weights": validated["value_weights"],
    }


__all__ = [
    "WORK_SELECTION_SCHEMA_VERSION",
    "_BUNDLE_OUTPUT_FIELDS",
    "_CANDIDATE_CLASSES",
    "_REASON_FIELD",
    "_REQUIRED_CANDIDATE_FIELDS",
    "_STATUS_FIELD",
    "_candidate",
    "_debt",
    "_readiness",
    "_selection_policy_payload",
    "_validated_candidate_bundles",
    "_validated_coverage_policy",
    "_validated_policy",
    "_validated_prerequisite_exceptions",
    "_validated_priority_policy",
    "_validated_reviewed_history",
]
