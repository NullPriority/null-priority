from __future__ import annotations

from typing import Any, Mapping, Sequence

from .work_selection_bundles import (
    atomic_frontier_bundle,
    bundle_measurement_decision,
    estimated_bundle_effort,
    prerequisite_exception_is_eligible,
    prerequisite_fanout_identity,
    validated_candidate_frontier_measurements,
    WorkSelectionBundleError,
)
from .work_selection_candidates import (
    _architecture_candidates,
    _cohort_measurement_candidate,
    _fail_closed_foundation_candidates,
    _harvest_outcome_candidate,
    _rules_candidate,
    _runtime_oracle_candidates,
    _system_candidates,
)
from .work_selection_common import (
    bundle_lowerable_abilities,
    WorkSelectionError,
    mapping as _mapping,
    nonnegative_int as _nonnegative_int,
    stable_hash as _hash,
)
from .work_selection_evidence import (
    load_work_selection_inputs,
    work_selection_source_fingerprints,
)
from .work_selection_policy import (
    WORK_SELECTION_SCHEMA_VERSION,
    _BUNDLE_OUTPUT_FIELDS,
    _CANDIDATE_CLASSES,
    _REASON_FIELD,
    _REQUIRED_CANDIDATE_FIELDS,
    _STATUS_FIELD,
    _candidate,
    _debt,
    _readiness,
    _selection_policy_payload,
    _validated_candidate_bundles,
    _validated_coverage_policy,
    _validated_policy,
    _validated_prerequisite_exceptions,
    _validated_priority_policy,
    _validated_reviewed_history,
)


def _frontier_candidate_class(family_id: str) -> str:
    if family_id.startswith(("effect_clause:", "activated_effect:")):
        return "compiler_harvest"
    if family_id.startswith("keyword_dependency:"):
        return "card_family"
    return "rules_foundation"


def _frontier_decision(
    *,
    candidate_id: str,
    complete_gain: int,
    ability_gain: int,
    residual_gain: int,
    lowerable_untrusted_abilities: int,
    sole_blockers: int,
    prerequisites: Sequence[str],
    effort: str,
    policy: Mapping[str, Any],
    prerequisite_measurement_id: str | None = None,
    prerequisite_downstream_gain: int | None = None,
) -> tuple[str, bool, str]:
    excluded = effort in policy["excluded_efforts"]
    broad = complete_gain >= int(policy["minimum_complete_card_gain"])
    major_ability_harvest = bool(
        ability_gain >= int(policy["minimum_exact_ability_gain"])
        and lowerable_untrusted_abilities
        >= int(policy["minimum_exact_ability_gain"])
    )
    major_residual_harvest = bool(
        residual_gain >= int(policy["minimum_material_residual_reduction"])
        and lowerable_untrusted_abilities
        >= int(policy["minimum_material_residual_reduction"])
    )
    structural = complete_gain == 0 and sole_blockers == 0
    exception_allowed = bool(
        prerequisite_exception_is_eligible(
            policy["approved_prerequisite_exceptions"],
            candidate_id=candidate_id,
            measurement_id=prerequisite_measurement_id,
            downstream_gain=prerequisite_downstream_gain,
            complete_gain=complete_gain,
            minimum_complete_gain=int(
                policy["minimum_prerequisite_complete_card_gain"]
            ),
            minimum_downstream_gain=int(
                policy["minimum_prerequisite_downstream_card_gain"]
            ),
            consecutive_exceptions=int(
                policy["consecutive_subthreshold_harvests"]
            ),
            maximum_consecutive_exceptions=int(
                policy["maximum_consecutive_prerequisite_exceptions"]
            ),
        )
    )
    if prerequisites:
        return (
            "blocked_by_prerequisites",
            False,
            "Blocked prerequisites keep this high-yield frontier behind ready work.",
        )
    if excluded:
        return (
            "excluded_effort",
            False,
            f"Estimated effort {effort} is excluded from a bounded foreground.",
        )
    if structural:
        return (
            "structural_nonexecuting",
            False,
            "This aggregate has no executable complete-card gain or sole blockers; "
            "classify its child grammars instead of selecting the structural carrier.",
        )
    if broad:
        return (
            "candidate",
            True,
            "Meets the normal measured complete-card harvest floor and remains "
            "behind higher-priority correctness gates.",
        )
    if major_ability_harvest:
        return (
            "major_exact_ability_harvest",
            True,
            "Meets the measured major exact-ability floor inside one reusable "
            "grammar boundary.",
        )
    if major_residual_harvest:
        return (
            "major_material_residual_harvest",
            True,
            "Meets the measured material-residual reduction floor inside one "
            "coherent reusable boundary.",
        )
    if exception_allowed:
        return (
            "approved_prerequisite_exception",
            True,
            "A reviewed prerequisite exception supplies measured downstream card "
            "gain and the consecutive-exception budget remains open.",
        )
    return (
        "requires_broader_bundle",
        False,
        "This family does not meet the card, exact-ability, or material-residual "
        "harvest floor; bundle it with coherent sibling grammar.",
    )


def _frontier_candidate(
    row: Mapping[str, Any], policy: Mapping[str, Any]
) -> dict[str, Any]:
    family_id = str(row.get("family_id") or "")
    candidate_id = f"frontier:{family_id}"
    prerequisites = [str(value) for value in row.get("prerequisites", [])]
    complete_gain = int(row.get("expected_exact_card_gain") or 0)
    ability_gain = int(row.get("expected_exact_ability_gain") or 0)
    residual_gain = int(row.get("expected_material_residual_gain") or 0)
    sole_blockers = int(row.get("sole_blocker_cards") or 0)
    effort = str(row.get("estimated_effort") or "unknown")
    readiness, eligible, reason = _frontier_decision(
        candidate_id=candidate_id,
        complete_gain=complete_gain,
        ability_gain=ability_gain,
        residual_gain=residual_gain,
        lowerable_untrusted_abilities=int(
            row.get("lowerable_untrusted_abilities") or 0
        ),
        sole_blockers=sole_blockers,
        prerequisites=prerequisites,
        effort=effort,
        policy=policy,
    )
    one_additional = int(row.get("one_additional_blocker_cards") or 0)
    two_additional = int(row.get("two_additional_blocker_cards") or 0)
    return _candidate(
        candidate_id=candidate_id,
        candidate_class=_frontier_candidate_class(family_id),
        universal_subsystem=str(row.get("base_family") or family_id),
        rules_dependency_ids=prerequisites,
        compiler_readiness=_readiness(
            str(row.get("runtime_compiler_readiness") or "unknown"),
            "generated card-unlock frontier",
        ),
        runtime_readiness=_readiness(
            readiness, f"{len(prerequisites)} recorded prerequisites"
        ),
        assurance_readiness=_readiness(
            "required_before_trust",
            f"interaction risk={row.get('interaction_risk') or 'unknown'}",
        ),
        affected_commander_cards=int(row.get("affected_cards") or 0),
        sole_blocker_cards=sole_blockers,
        one_additional_blocker_cards=one_additional,
        two_additional_blocker_cards=two_additional,
        expected_exact_ability_gain=ability_gain,
        expected_complete_card_gain=complete_gain,
        expected_material_residual_reduction=residual_gain,
        interaction_debt_introduced={
            _STATUS_FIELD: "unmeasured",
            "risk": str(row.get("interaction_risk") or "unknown"),
        },
        estimated_effort=effort,
        reranking_reason=reason,
        eligible=eligible,
        bundle=atomic_frontier_bundle(
            candidate_id=candidate_id,
            family_id=family_id,
            base_family=str(row.get("base_family") or family_id),
            effort=effort,
            complete_cards=complete_gain,
            exact_abilities=ability_gain,
            residuals=residual_gain,
            one_additional=one_additional,
            two_additional=two_additional,
            weights=policy["value_weights"],
        ),
    )


def _synthesized_frontier_candidates(
    frontier: Mapping[str, Any],
    policy: Mapping[str, Any],
    cohort_measurement_artifact: Mapping[str, Any],
    *,
    completed_bundle_ids: set[str],
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    try:
        measurements = validated_candidate_frontier_measurements(
            frontier,
            policy["candidate_bundles"],
            policy["value_weights"],
            cohort_measurement_artifact,
            policy,
            completed_bundle_ids=completed_bundle_ids,
        )
    except WorkSelectionBundleError as exc:
        raise WorkSelectionError(str(exc)) from exc
    for measurement in measurements:
        bundle_policy = measurement["policy"]
        bundle_id = str(bundle_policy["bundle_id"])
        member_ids = measurement["member_ids"]
        gains = measurement["gains"]
        prerequisites = measurement["prerequisites"]
        implementation_hours = measurement["implementation_hours"]
        effort = estimated_bundle_effort(implementation_hours)
        prerequisite_id, prerequisite_gain = prerequisite_fanout_identity(measurement["measurement_outcome"])
        lowerable_abilities = bundle_lowerable_abilities(
            measurement, gains
        )
        readiness, eligible, reason = _frontier_decision(
            candidate_id=bundle_id,
            complete_gain=gains["exact_cards"],
            ability_gain=gains["exact_abilities"],
            residual_gain=gains["material_residuals"],
            lowerable_untrusted_abilities=lowerable_abilities,
            sole_blockers=gains["exact_cards"],
            prerequisites=prerequisites,
            effort=effort,
            policy=policy,
            prerequisite_measurement_id=prerequisite_id,
            prerequisite_downstream_gain=prerequisite_gain,
        )
        effective_measurement_status, demotion_reason = bundle_measurement_decision(
            str(bundle_policy["measurement_status"]), bool(measurement["bounded_executable_verified"]),
            measurement["measurement_outcome"])
        if effective_measurement_status == "measured_nonviable":
            readiness, eligible, reason = "measured_below_harvest_floor", False, str(demotion_reason)
        elif demotion_reason is not None:
            readiness = "requires_bounded_cohort"
            eligible = False
            reason = demotion_reason
        contexts = [str(value) for value in bundle_policy["source_contexts"]]
        interaction_risks = measurement["interaction_risks"]
        result.append(
            _candidate(
                candidate_id=bundle_id,
                candidate_class="compiler_harvest",
                universal_subsystem="compiler_bundle_hypothesis",
                reusable_piece_ids=[
                    "residual." + value.replace(":", ".", 1)
                    for value in member_ids
                ],
                rules_dependency_ids=prerequisites,
                compiler_readiness=_readiness(
                    "bundle_hypothesis",
                    "Static shared-owner grammar validated against current frontier members",
                ),
                runtime_readiness=_readiness(
                    readiness, f"{len(prerequisites)} recorded prerequisites"
                ),
                assurance_readiness=_readiness(
                    "required_before_trust",
                    "interaction risks=" + ",".join(interaction_risks),
                ),
                affected_commander_cards=gains["affected_cards"],
                sole_blocker_cards=gains["exact_cards"],
                one_additional_blocker_cards=gains[
                    "one_additional_blocker_cards"
                ],
                two_additional_blocker_cards=gains[
                    "two_additional_blocker_cards"
                ],
                expected_exact_ability_gain=gains["exact_abilities"],
                expected_complete_card_gain=gains["exact_cards"],
                expected_material_residual_reduction=gains[
                    "material_residuals"
                ],
                interaction_debt_introduced={
                    _STATUS_FIELD: "unmeasured",
                    "risks": interaction_risks,
                },
                estimated_effort=effort,
                reranking_reason=(
                    f"{reason} The bundle shares {len(bundle_policy['canonical_owner_ids'])} "
                    f"canonical owners across {len(contexts)} source contexts and "
                    f"is predicted at {measurement['cards_per_hour']} complete cards "
                    "per cycle hour."
                ),
                eligible=eligible,
                bundle={
                    "bundle_id": bundle_id,
                    "member_family_ids": member_ids,
                    "canonical_owner_ids": list(
                        bundle_policy["canonical_owner_ids"]
                    ),
                    "source_contexts": contexts,
                    "normalized_literal_parameters": list(
                        bundle_policy["normalized_literal_parameters"]
                    ),
                    "shared_dependencies": list(
                        bundle_policy["shared_dependencies"]
                    ),
                    "shared_grammar": str(bundle_policy["shared_grammar"]),
                    "estimated_implementation_hours": implementation_hours,
                    "estimated_probe_hours": int(
                        bundle_policy["estimated_probe_hours"]
                    ),
                    "estimated_generation_hours": measurement["generation_hours"],
                    "estimated_cycle_hours": measurement["cycle_hours"],
                    "predicted_complete_cards_per_cycle_hour": measurement[
                        "cards_per_hour"
                    ],
                    "predicted_normalized_value_per_cycle_hour": measurement[
                        "value_per_hour"
                    ],
                    "expected_downstream_closure": {
                        "description": str(
                            bundle_policy["expected_downstream_closure"]
                        ),
                        "one_additional_blocker_cards": gains[
                            "one_additional_blocker_cards"
                        ],
                        "two_additional_blocker_cards": gains[
                            "two_additional_blocker_cards"
                        ],
                    },
                    "explicit_exclusions": list(
                        bundle_policy["explicit_exclusions"]
                    ),
                    "measurement_status": effective_measurement_status,
                    "synthesized": True,
                },
            )
        )
    return result


def _frontier_candidates(
    frontier: Mapping[str, Any], policy: Mapping[str, Any]
) -> list[dict[str, Any]]:
    retained_ids = {
        str(row["selected_over"])
        for row in policy["reviewed_rerank_history"]
        if str(row["selected_over"]).startswith("frontier:")
    }
    retained_ids.update(
        str(row["candidate_id"])
        for row in policy["approved_prerequisite_exceptions"]
    )
    candidates = []
    for row in frontier.get("family_candidates", []):
        candidate_id = f"frontier:{row.get('family_id') or ''}"
        gains = (
            int(row.get("expected_exact_card_gain") or 0),
            int(row.get("expected_exact_ability_gain") or 0),
            int(row.get("expected_material_residual_gain") or 0),
        )
        thresholds = (
            int(policy["minimum_complete_card_gain"]),
            int(policy["minimum_exact_ability_gain"]),
            int(policy["minimum_material_residual_reduction"]),
        )
        serious = any(gain >= threshold for gain, threshold in zip(gains, thresholds))
        effort = str(row.get("estimated_effort") or "unknown")
        if candidate_id not in retained_ids and (
            not serious or effort in policy["excluded_efforts"]
        ):
            continue
        candidates.append(_frontier_candidate(row, policy))
    candidates.sort(
        key=lambda row: (
            not bool(row["eligible"]),
            *(-int(row[field] or 0) for field in policy["coverage_rank_order"]),
            str(row["candidate_id"]),
        )
    )
    limited = candidates[: int(policy["candidate_limit"])]
    limited_ids = {str(row["candidate_id"]) for row in limited}
    limited.extend(
        row
        for row in candidates
        if str(row["candidate_id"]) in retained_ids
        and str(row["candidate_id"]) not in limited_ids
    )
    return limited


def _work_selection_candidates(
    *,
    selected_batch: Mapping[str, Any],
    validated: Mapping[str, Any],
    inputs: Mapping[str, Any],
) -> list[dict[str, Any]]:
    required_inputs = {
        "architecture_audit",
        "card_unlock_frontier",
        "cohort_measurements",
        "harvest_outcome_history",
        "compact_ci_dependencies",
        "platform_readiness",
        "reusable_piece_delta",
        "reusable_piece_interactions",
    }
    if set(inputs) != required_inputs:
        raise WorkSelectionError(
            "Work-selection inputs must be the canonical generated reports"
        )
    frontier = _mapping(inputs["card_unlock_frontier"], "card-unlock frontier")
    completed_bundle_ids = {str(row["bundle_id"]) for row in validated["harvest_outcome_history"]}
    candidates = [
        _harvest_outcome_candidate(validated),
        *_system_candidates(
            _mapping(inputs["compact_ci_dependencies"], "compact CI report"),
            _mapping(inputs["platform_readiness"], "platform readiness"),
            _mapping(inputs["reusable_piece_delta"], "reusable-piece delta"),
            assurance_baseline=int(validated["starting_uncovered_high_risk_pairs"]),
        ),
        *_architecture_candidates(
            _mapping(inputs["architecture_audit"], "architecture audit")
        ),
        *_fail_closed_foundation_candidates(
            _mapping(
                inputs["reusable_piece_interactions"],
                "reusable-piece interactions",
            )
        ),
        _rules_candidate(selected_batch),
        *_frontier_candidates(
            frontier,
            validated,
        ),
        *_synthesized_frontier_candidates(
            frontier,
            validated,
            _mapping(
                inputs["cohort_measurements"],
                "work-selection cohort measurements",
            ),
            completed_bundle_ids=completed_bundle_ids,
        ),
    ]
    candidates = [row for row in candidates if row["candidate_id"] not in completed_bundle_ids]
    measurement = _cohort_measurement_candidate(candidates, frontier)
    if measurement is not None:
        candidates.append(measurement)
    return candidates


def _validate_candidate_context(
    candidates: Sequence[Mapping[str, Any]], validated: Mapping[str, Any]
) -> None:
    ids = [str(row["candidate_id"]) for row in candidates]
    if len(ids) != len(set(ids)):
        raise WorkSelectionError("Work-selection candidate ids must be unique")
    candidate_ids = set(ids)
    retired_exception_ids = {
        str(row.get("bundle_id") or "")
        for row in validated["harvest_outcome_history"]
    }
    pending = validated.get("pending_transition")
    if isinstance(pending, Mapping):
        retired_exception_ids.add(str(pending.get("bundle_id") or ""))
    for row in validated["approved_prerequisite_exceptions"]:
        candidate_id = str(row["candidate_id"])
        if (
            candidate_id not in candidate_ids
            and candidate_id not in retired_exception_ids
        ):
            raise WorkSelectionError(
                "Approved prerequisite exception must reference a current serious "
                f"frontier candidate: {candidate_id}"
            )
    for row in validated["reviewed_rerank_history"]:
        selected_over = str(row["selected_over"])
        if selected_over not in candidate_ids:
            raise WorkSelectionError(
                "Reviewed rerank history selected_over must reference a "
                f"current candidate: {selected_over}"
            )
        if str(row["candidate_id"]) == selected_over:
            raise WorkSelectionError(
                "Reviewed rerank history cannot select a candidate over itself"
            )


def _rank_candidates(
    candidates: list[dict[str, Any]], validated: Mapping[str, Any]
) -> dict[str, Any] | None:
    priorities = {
        candidate_class: index
        for index, candidate_class in enumerate(validated["priority_classes"])
    }
    candidates.sort(
        key=lambda row: (
            not bool(row["eligible"]),
            bool(row["eligible"] and not row["implementation_eligible"]),
            priorities[str(row["candidate_class"])],
            -float(
                row["bundle"].get(
                    "predicted_complete_cards_per_cycle_hour"
                )
                or 0
            ),
            -len(row["bundle"].get("source_contexts") or ()),
            -int(row["one_additional_blocker_cards"] or 0),
            -int(row["two_additional_blocker_cards"] or 0),
            -float(
                row["bundle"].get(
                    "predicted_normalized_value_per_cycle_hour"
                )
                or 0
            ),
            -int(row["priority_within_class"]),
            *(
                -int(row[field] or 0)
                for field in validated["coverage_rank_order"]
            ),
            str(row["candidate_id"]),
        )
    )
    selected = next(
        (row for row in candidates if row["implementation_eligible"]), None
    )
    if selected is None:
        selected = next((row for row in candidates if row["eligible"]), None)
    for index, row in enumerate(candidates, start=1):
        row["rank"] = index
        if row is selected:
            selection_state = "selected"
        elif row["eligible"]:
            selection_state = "deferred"
        elif row["runtime_readiness"].get(_STATUS_FIELD) == "complete" or row[
            "assurance_readiness"
        ].get(_STATUS_FIELD) in {"complete", "exit_gate_satisfied"}:
            selection_state = "complete"
        else:
            selection_state = "blocked"
        row["selection_state"] = selection_state
    return selected


def selected_work_candidate(
    work_selection: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Validate and return the selected candidate, including explicit none."""

    if not isinstance(work_selection, Mapping):
        raise WorkSelectionError("Work selection must be an object")
    candidates = work_selection.get("candidates")
    if not isinstance(candidates, list) or any(
        not isinstance(candidate, Mapping) for candidate in candidates
    ):
        raise WorkSelectionError("Work-selection candidates must be objects")
    eligible = [candidate for candidate in candidates if candidate.get("eligible") is True]
    declared_count = work_selection.get("eligible_candidate_count")
    if type(declared_count) is not int or declared_count != len(eligible):
        raise WorkSelectionError(
            "Work-selection eligible candidate count does not match candidates"
        )
    implementation_eligible = [
        candidate
        for candidate in candidates
        if candidate.get("implementation_eligible") is True
    ]
    declared_implementation_count = work_selection.get(
        "implementation_eligible_candidate_count"
    )
    if (
        type(declared_implementation_count) is not int
        or declared_implementation_count != len(implementation_eligible)
    ):
        raise WorkSelectionError(
            "Work-selection implementation-eligible count does not match candidates"
        )
    selected_id = work_selection.get("selected_candidate_id")
    selected_rows = [
        candidate
        for candidate in candidates
        if candidate.get("selection_state") == "selected"
    ]
    if selected_id is None:
        if eligible or selected_rows:
            raise WorkSelectionError(
                "No selected candidate is valid only when none are eligible"
            )
        return None
    if type(selected_id) is not str or not selected_id:
        raise WorkSelectionError(
            "Selected work candidate ID must be nonempty or null"
        )
    matches = [
        candidate
        for candidate in candidates
        if candidate.get("candidate_id") == selected_id
    ]
    if (
        len(matches) != 1
        or matches[0].get("eligible") is not True
        or matches[0].get("selection_state") != "selected"
        or selected_rows != matches
    ):
        raise WorkSelectionError(
            "Selected work candidate must name one eligible selected row"
        )
    if (
        implementation_eligible
        and matches[0].get("implementation_eligible") is not True
    ):
        raise WorkSelectionError(
            "A cohort measurement cannot outrank implementation-eligible work"
        )
    return matches[0]


def build_work_selection(
    *,
    selected_batch: Mapping[str, Any],
    policy: Mapping[str, Any],
    inputs: Mapping[str, Any],
) -> dict[str, Any]:
    harvest_history = _mapping(
        inputs.get("harvest_outcome_history"), "harvest_outcome_history"
    )
    validated = _validated_policy(policy, harvest_history)
    candidates = _work_selection_candidates(
        selected_batch=selected_batch,
        validated=validated,
        inputs=inputs,
    )
    _validate_candidate_context(candidates, validated)
    selected = _rank_candidates(candidates, validated)
    payload = {
        "schema_version": WORK_SELECTION_SCHEMA_VERSION,
        "policy_version": validated["policy_version"],
        "priority_classes": validated["priority_classes"],
        "source_fingerprints": work_selection_source_fingerprints(inputs),
        "selection_policy": _selection_policy_payload(validated),
        "harvest_outcome_history": validated["harvest_outcome_history"],
        "reviewed_rerank_history": validated["reviewed_rerank_history"],
        "selected_candidate_id": (
            str(selected["candidate_id"]) if selected is not None else None
        ),
        "serious_candidate_count": len(candidates),
        "eligible_candidate_count": sum(bool(row["eligible"]) for row in candidates),
        "implementation_eligible_candidate_count": sum(
            bool(row["implementation_eligible"]) for row in candidates
        ),
        "candidates": candidates,
    }
    payload["fingerprint"] = _hash(payload)
    return payload


__all__ = [
    "WORK_SELECTION_SCHEMA_VERSION",
    "WorkSelectionError",
    "build_work_selection",
    "load_work_selection_inputs",
    "selected_work_candidate",
]
