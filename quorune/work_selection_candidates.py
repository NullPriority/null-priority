from __future__ import annotations

from typing import Any, Mapping, Sequence

from .work_selection_common import (
    WorkSelectionError,
    mapping as _mapping,
    nonnegative_int as _nonnegative_int,
)
from .work_selection_measurement import cohort_measurement_spec
from .work_selection_policy import (
    _STATUS_FIELD,
    _candidate,
    _debt,
    _readiness,
)


def _runtime_oracle_candidates(
    capsules: Sequence[Mapping[str, Any]], prohibited: int
) -> list[dict[str, Any]]:
    affected_capsules = [
        row
        for row in capsules
        if int(row.get("prohibited_runtime_oracle_text_accesses") or 0) > 0
    ]
    candidates = []
    attributed_accesses = 0
    for capsule in affected_capsules:
        subsystem_id = str(capsule.get("id") or "")
        count = _nonnegative_int(
            capsule.get("prohibited_runtime_oracle_text_accesses"),
            f"{subsystem_id} prohibited runtime text count",
        )
        attributed_accesses += count
        candidates.append(
            _candidate(
                candidate_id=f"architecture:runtime-oracle-text-removal:{subsystem_id}",
                candidate_class="prohibited_runtime_semantics",
                universal_subsystem=subsystem_id,
                reusable_piece_ids=capsule.get("reusable_pieces", []),
                compiler_readiness=_readiness(
                    "partial",
                    "typed compiler inputs exist but this runtime owner still inspects prose",
                ),
                runtime_readiness=_readiness(
                    "blocked",
                    f"{count} subsystem accesses from {prohibited} prohibited total",
                ),
                assurance_readiness=_readiness(
                    "required",
                    "the bounded migration needs focused replay and interaction evidence",
                ),
                estimated_effort="small" if count <= 3 else "medium",
                reranking_reason=(
                    f"{count} prohibited runtime-text accesses remain in the existing "
                    f"{subsystem_id} typed owner and outrank card expansion."
                ),
                eligible=True,
                architecture_debt_removed={
                    "prohibited_runtime_text_accesses": count
                },
                runtime_oracle_text_removal=_debt(
                    count, "generated subsystem architecture capsule"
                ),
                priority_within_class=1_000 + count,
            )
        )
    unattributed = prohibited - attributed_accesses
    if unattributed < 0:
        raise WorkSelectionError(
            "Subsystem runtime-text counts exceed the architecture total"
        )
    if unattributed:
        candidates.append(
            _candidate(
                candidate_id="architecture:runtime-oracle-text-subsystem-attribution",
                candidate_class="prohibited_runtime_semantics",
                universal_subsystem="architecture_runtime_text_inventory",
                compiler_readiness=_readiness(
                    "not_applicable", "architecture attribution"
                ),
                runtime_readiness=_readiness(
                    "blocked",
                    f"{unattributed} of {prohibited} prohibited accesses lack a bounded "
                    "subsystem capsule",
                ),
                assurance_readiness=_readiness(
                    "required",
                    "attribute each access before selecting its behavioral migration",
                ),
                estimated_effort="medium",
                reranking_reason=(
                    "Complete subsystem attribution after the already bounded runtime-text "
                    "slices; do not treat the remainder as one implementation batch."
                ),
                eligible=True,
                architecture_debt_removed={
                    "unattributed_prohibited_runtime_text_accesses": unattributed
                },
                runtime_oracle_text_removal=_debt(
                    unattributed,
                    "generated total minus subsystem-attributed accesses",
                ),
                priority_within_class=1,
            )
        )
    return candidates


def _architecture_candidates(
    architecture_report: Mapping[str, Any],
) -> list[dict[str, Any]]:
    architecture = _mapping(
        architecture_report.get("architecture"), "architecture audit"
    )
    capsules = list(architecture.get("subsystem_capsules", []))
    missing = [
        str(row.get("id") or row.get("subsystem") or "")
        for row in architecture.get("missing_dedicated_owners", [])
    ]
    missing = sorted(value for value in missing if value)
    runtime = _mapping(
        architecture.get("runtime_oracle_text_access"), "runtime text inventory"
    )
    prohibited = _nonnegative_int(
        runtime.get("prohibited_runtime_interpretation_count"),
        "prohibited runtime interpretation count",
    )
    ownership = _mapping(
        architecture.get("direct_game_state_write_ownership"),
        "direct write ownership",
    )
    engine_writes = _nonnegative_int(
        ownership.get("writes_in_commander_engine"), "engine write count"
    )
    grandfathered = _nonnegative_int(
        ownership.get("grandfathered_engine_writes"),
        "grandfathered engine write count",
    )
    card_named = architecture.get("card_named_helpers")
    card_named_count = len(card_named) if isinstance(card_named, list) else int(bool(card_named))
    card_specific = _mapping(
        architecture.get("semantic_operation_branches"),
        "semantic operation inventory",
    ).get("card_specific_operation_branch_occurrences", {})
    card_specific_count = sum(
        int(value) for value in _mapping(card_specific, "card-specific operations").values()
    )
    runtime_candidates = _runtime_oracle_candidates(capsules, prohibited)
    return [
        _candidate(
            candidate_id="architecture:dedicated-owner-extraction",
            candidate_class="architecture_owner_or_mutation_defect",
            universal_subsystem=",".join(missing) or "all_declared_subsystems",
            compiler_readiness=_readiness("not_applicable", "ownership boundary"),
            runtime_readiness=_readiness(
                "blocked" if missing else "complete",
                f"{len(missing)} missing dedicated owners",
            ),
            assurance_readiness=_readiness(
                "required" if missing else "complete",
                "owner migrations require replay, privacy, and interaction evidence",
            ),
            estimated_effort="large" if missing else "complete",
            reranking_reason=(
                "Missing authoritative owners outrank card expansion."
                if missing
                else "All declared dedicated-owner gaps are resolved."
            ),
            eligible=bool(missing),
            architecture_debt_removed={"missing_dedicated_owners": len(missing)},
            engine_extraction=_debt(
                None if missing else 0,
                "must be measured from the selected owner capsule",
            ),
        ),
        *runtime_candidates,
        _candidate(
            candidate_id="architecture:engine-mutation-and-specificity-debt",
            candidate_class="architecture_owner_or_mutation_defect",
            universal_subsystem="commander_engine_compatibility_facade",
            compiler_readiness=_readiness("not_applicable", "architecture migration"),
            runtime_readiness=_readiness(
                (
                    "rolling_nonblocking"
                    if grandfathered or card_named_count or card_specific_count
                    else "complete"
                ),
                "typed owners exist; ordinary architecture debt is a rolling ratchet",
            ),
            assurance_readiness=_readiness(
                "required",
                "migrations require exact replay and subsystem interaction evidence",
            ),
            estimated_effort="large",
            reranking_reason=(
                f"{grandfathered} grandfathered engine writes, {card_named_count} card-named "
                f"helpers, and {card_specific_count} card-specific operation branches remain, "
                "but no current correctness defect makes this foreground work."
            ),
            eligible=False,
            architecture_debt_removed={
                "grandfathered_engine_writes": grandfathered,
                "card_named_helpers": card_named_count,
                "card_specific_operation_branches": card_specific_count,
            },
            direct_write_migration=_debt(
                grandfathered, "generated direct-write ownership inventory"
            ),
            engine_extraction=_debt(
                engine_writes, "current CommanderEngine direct-write inventory"
            ),
        ),
    ]


def _system_candidates(
    compact: Mapping[str, Any],
    readiness: Mapping[str, Any],
    reusable_delta: Mapping[str, Any],
    *,
    assurance_baseline: int,
) -> list[dict[str, Any]]:
    compact_closed = compact.get("closed") is True
    validation = _mapping(readiness.get("validation"), "platform validation")
    replay = str(validation.get("replay") or "")
    privacy = str(validation.get("privacy") or "")
    replay_privacy_closed = replay.startswith("pass") and privacy.startswith("pass")
    interaction = _mapping(
        reusable_delta.get("interaction_coverage"), "interaction coverage"
    )
    applicable = _nonnegative_int(
        interaction.get("applicable_high_risk_pairs"), "applicable high-risk pairs"
    )
    covered = _nonnegative_int(
        interaction.get("covered_high_risk_pairs"), "covered high-risk pairs"
    )
    if covered > applicable:
        raise WorkSelectionError("Covered high-risk pairs exceed applicable pairs")
    uncovered = applicable - covered
    assurance_gate_open = uncovered > assurance_baseline
    return [
        _candidate(
            candidate_id="ci:compact-card-dependency-closure",
            candidate_class="ci_correctness",
            universal_subsystem="deterministic_ci_card_data",
            compiler_readiness=_readiness("not_applicable", "CI dependency closure"),
            runtime_readiness=_readiness(
                "complete" if compact_closed else "blocked",
                f"closed={compact_closed}; {compact.get('card_count', 0)} cards and "
                f"{compact.get('requirements_discovered', 0)} requirements",
            ),
            assurance_readiness=_readiness(
                "complete" if compact_closed else "blocked",
                "canonical compact dependency validator",
            ),
            estimated_effort="complete" if compact_closed else "medium",
            reranking_reason=(
                "Compact CI dependency coverage is closed."
                if compact_closed
                else "A deterministic CI omission outranks feature work."
            ),
            eligible=not compact_closed,
        ),
        _candidate(
            candidate_id="correctness:replay-privacy-recovery",
            candidate_class="replay_privacy_defect",
            universal_subsystem="replay_and_projection",
            compiler_readiness=_readiness("not_applicable", "runtime correctness"),
            runtime_readiness=_readiness(
                "complete" if replay_privacy_closed else "blocked",
                f"replay={replay}; privacy={privacy}",
            ),
            assurance_readiness=_readiness(
                "complete" if replay_privacy_closed else "blocked",
                "generated platform validation",
            ),
            estimated_effort="complete" if replay_privacy_closed else "unknown",
            reranking_reason=(
                "No current generated replay or privacy defect is recorded."
                if replay_privacy_closed
                else "Replay or hidden-information correctness outranks feature work."
            ),
            eligible=not replay_privacy_closed,
        ),
        _candidate(
            candidate_id="assurance:critical-interaction-recovery",
            candidate_class="interaction_assurance",
            universal_subsystem="cross_owner_interactions",
            compiler_readiness=_readiness("not_applicable", "behavioral assurance"),
            runtime_readiness=_readiness("implemented", "existing typed owners"),
            assurance_readiness=_readiness(
                "blocked" if assurance_gate_open else "exit_gate_satisfied",
                f"{covered}/{applicable} covered; {uncovered} uncovered; "
                f"starting baseline {assurance_baseline}",
            ),
            estimated_effort="medium" if assurance_gate_open else "ongoing",
            reranking_reason=(
                "Uncovered high-risk interactions remain above the verified "
                "stabilization baseline."
                if assurance_gate_open
                else (
                    "The stabilization exit gate is satisfied and no uncovered "
                    "high-risk interaction debt remains."
                    if uncovered == 0
                    else "The stabilization exit gate is satisfied at or below "
                    "the configured baseline, though uncovered high-risk "
                    "interaction debt remains."
                )
            ),
            eligible=assurance_gate_open,
            interaction_debt_introduced={
                "applicable_high_risk_pairs": applicable,
                "covered_high_risk_pairs": covered,
                "uncovered_high_risk_pairs": uncovered,
                "starting_uncovered_high_risk_pairs": assurance_baseline,
            },
        ),
    ]


def _rules_candidate(selected_batch: Mapping[str, Any]) -> dict[str, Any]:
    rules = list(selected_batch.get("rules", []))
    return _candidate(
        candidate_id=f"rules:{selected_batch.get('batch_id') or 'selected-batch'}",
        candidate_class="rules_foundation",
        universal_subsystem=str(selected_batch.get("subsystem_id") or "rules"),
        reusable_piece_ids=selected_batch.get("target_capability_ids", []),
        rules_dependency_ids=selected_batch.get("rule_ids", []),
        compiler_readiness=_readiness(
            "partial", "selected dependency-ready bounded rules batch"
        ),
        runtime_readiness=_readiness(
            "partial",
            f"{len(rules)} selected blocked behavioral rule records",
        ),
        assurance_readiness=_readiness(
            "measurement_required",
            f"{len(selected_batch.get('executable_test_ids', []))} existing test identities",
        ),
        affected_commander_cards=None,
        sole_blocker_cards=None,
        one_additional_blocker_cards=None,
        two_additional_blocker_cards=None,
        expected_exact_ability_gain=None,
        expected_complete_card_gain=None,
        expected_material_residual_reduction=None,
        interaction_debt_introduced={
            _STATUS_FIELD: "must_be_measured_before_implementation"
        },
        estimated_effort="medium",
        reranking_reason=(
            "The rules queue remains dependency-ready, but its complete-card gain is "
            "unknown. Measure a broad harvest or a concrete correctness defect before "
            "promoting it over the generated foreground."
        ),
        eligible=False,
    )


def _fail_closed_foundation_candidates(
    interactions: Mapping[str, Any],
) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for index, raw in enumerate(interactions.get("pairs", [])):
        pair = _mapping(raw, f"reusable-piece interaction pair {index}")
        assurance_kinds = {
            str(value) for value in pair.get("evidence_assurance_kinds", [])
        }
        if (
            pair.get("high_risk") is not True
            or pair.get("covered") is not True
            or "fail_closed_runtime_admission" not in assurance_kinds
        ):
            continue
        residuals = [
            str(value)
            for value in pair.get("piece_ids", [])
            if str(value).startswith("residual.")
        ]
        if not residuals or len(residuals) > 2:
            raise WorkSelectionError(
                "High-risk fail-closed interaction evidence must contain one or two "
                "residual families"
            )
        for residual_id in residuals:
            grouped.setdefault(residual_id, []).append(pair)

    candidates = []
    for residual_id, pairs in sorted(grouped.items()):
        neighbors = sorted(
            {
                str(piece_id)
                for pair in pairs
                for piece_id in pair.get("piece_ids", [])
                if str(piece_id) != residual_id
            }
        )
        affected_cards = max(int(pair.get("card_count") or 0) for pair in pairs)
        pair_count = len(pairs)
        residual_parts = residual_id.split(".")
        subsystem = residual_parts[1] if len(residual_parts) > 2 else "rules"
        candidates.append(
            _candidate(
                candidate_id=f"interaction-implementation:{residual_id}",
                candidate_class="rules_foundation",
                universal_subsystem=subsystem,
                reusable_piece_ids=[residual_id, *neighbors],
                compiler_readiness=_readiness(
                    "missing_typed_owner",
                    f"{residual_id} remains a material compiler residual",
                ),
                runtime_readiness=_readiness(
                    "safe_but_unimplemented",
                    f"{pair_count} high-risk pairs are rejected at runtime admission",
                ),
                assurance_readiness=_readiness(
                    "fail_closed_only",
                    "replace rejection-only evidence with behavioral composition "
                    "when the shared owner is implemented",
                ),
                affected_commander_cards=affected_cards,
                sole_blocker_cards=None,
                one_additional_blocker_cards=None,
                two_additional_blocker_cards=None,
                expected_exact_ability_gain=None,
                expected_complete_card_gain=None,
                expected_material_residual_reduction=None,
                interaction_debt_introduced={
                    _STATUS_FIELD: "safe_but_unimplemented",
                    "high_risk_fail_closed_pair_incidence": pair_count,
                    "neighbor_count": len(neighbors),
                },
                estimated_effort="large" if pair_count >= 20 else "medium",
                reranking_reason=(
                    f"{pair_count} applicable high-risk pairs touching up to "
                    f"{affected_cards} corpus cards are currently safe only because at "
                    f"least one side, including {residual_id}, is rejected. Preserve this "
                    "as implementation pressure, but covered fail-closed evidence alone "
                    "does not block a measured broad harvest."
                ),
                eligible=False,
                priority_within_class=(
                    pair_count * 1_000_000
                    + affected_cards * 1_000
                    + len(neighbors)
                ),
            )
        )
    return candidates


def _harvest_outcome_candidate(validated: Mapping[str, Any]) -> dict[str, Any]:
    pending = validated["pending_transition"]
    is_pending = validated["semantic_outcome_status"] == "pending"
    transition_id = (
        str(pending.get("transition_id") or "")
        if isinstance(pending, Mapping)
        else ""
    )
    return _candidate(
        candidate_id="ci:materialize-harvest-outcome",
        candidate_class="ci_correctness",
        universal_subsystem="generated_harvest_provenance",
        compiler_readiness=_readiness(
            "pending_outcome" if is_pending else "current",
            transition_id or "latest semantic support has an immutable outcome",
        ),
        runtime_readiness=_readiness(
            "blocked" if is_pending else "complete",
            "downstream evidence only; no gameplay authority",
        ),
        assurance_readiness=_readiness(
            "not_applicable",
            "materializing immutable corpus receipts changes no runtime behavior",
        ),
        estimated_effort="small" if is_pending else "complete",
        reranking_reason=(
            "Complete the declared semantic transition's content receipts so "
            "the current feature fixed point can materialize its outcome before "
            "another implementation cohort is selected."
            if is_pending
            else "Every current semantic support transition has a downstream outcome."
        ),
        eligible=is_pending,
    )


def _cohort_measurement_candidate(
    candidates: Sequence[Mapping[str, Any]],
    frontier: Mapping[str, Any],
) -> dict[str, Any] | None:
    spec = cohort_measurement_spec(candidates, frontier)
    return _candidate(**spec) if spec is not None else None


__all__ = [
    "_architecture_candidates",
    "_cohort_measurement_candidate",
    "_fail_closed_foundation_candidates",
    "_harvest_outcome_candidate",
    "_rules_candidate",
    "_runtime_oracle_candidates",
    "_system_candidates",
]
