from __future__ import annotations

"""Facade, bound-effect measurement, probe dispatcher, and compatibility re-exports for cohort measurements."""

from typing import (
    Any,
    Mapping,
    Sequence,
)

from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.compiler.bound_effect_programs import BOUND_EFFECT_PROGRAM_CAPABILITY
from quorune.compiler.qualified_zone_event_bindings import (
    COUNTER_QUALIFIED_ZONE_CAPABILITY,
    QUALIFIED_ZONE_CAPABILITY,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.work_selection_common import stable_hash
from quorune.work_selection_evidence import (
    COHORT_MEASUREMENT_ALGORITHM_VERSION,
    COHORT_MEASUREMENT_SCHEMA_VERSION,
    WorkSelectionCohortMeasurementError,
)
from scripts.cohort_compilation import (
    cohort_compilation_snapshot,
    compile_cohort_card as compile_oracle_card,
)
from scripts.work_selection_cohort_common import (
    _additional_blocker_counts,
    _cohort_measurement_row,
    _cohort_reaches_floor,
    _compile_cohort_nodes,
    _pinned_cohort_record,
    _source_line,
)
from scripts.work_selection_cohort_events import (
    _fixed_all_damage_prevention_measurement,
    _fixed_creature_power_damage_measurement,
    _fixed_public_damage_predicate_measurement,
    _fixed_public_numeric_damage_target_measurement,
    _fixed_source_pronoun_damage_trigger_measurement,
    _public_event_binding_closure_measurement,
    _public_intervening_if_trigger_closure_measurement,
    _source_combat_growth_trigger_measurement,
    _trigger_ability_word_carrier_measurement,
)
from scripts.work_selection_cohort_grants_and_permanents import (
    _attached_quoted_ability_grant_measurement,
    _dynamic_self_entry_counter_measurement,
    _fixed_token_production_measurement,
    _ordinary_class_lifecycle_measurement,
    _ordinary_saga_chapter_program_measurement,
    _partner_with_measurement,
    _typed_leveler_band_measurement,
    _typed_quoted_ability_grant_measurement,
    _typed_token_ability_program_measurement,
    _typed_ward_closure_measurement,
)
from scripts.work_selection_cohort_lifecycles import (
    _complex_activation_mana_measurement,
    _fixed_casting_surface_measurement,
    _fixed_constrained_mana_measurement,
    _fixed_entry_return_requirement_measurement,
    _fixed_face_down_lifecycle_measurement,
    _fixed_mana_madness_measurement,
    _fixed_optional_mana_payment_measurement,
    _fixed_public_alternative_cost_measurement,
    _fixed_suspend_lifecycle_measurement,
    _fixed_zone_cast_lifecycle_measurement,
    _public_cast_cost_modifier_closure_measurement,
    _self_spell_cost_reduction_measurement,
    _spell_history_transformation_measurement,
)
from scripts.work_selection_cohort_matchers import (
    _matches_probe,
    _matches_public_event_binding_closure_probe,
    _matches_query_self_characteristic_probe,
    _matches_typed_public_state_characteristic_query,
)
from scripts.work_selection_cohort_probes import (
    _PROBE_ATTACHED_CHARACTERISTIC_CLOSURE,
    _PROBE_ATTACHED_QUOTED_ABILITY_GRANT,
    _PROBE_ATTACHED_QUOTED_ABILITY_GRANT_V2,
    _PROBE_BATCHED_SUPPORT,
    _PROBE_BATCHED_SUPPORT_V2,
    _PROBE_BOUND_EFFECT_PROGRAM,
    _PROBE_CAST_CREATURE_TARGET,
    _PROBE_COMPLEX_ACTIVATION_MANA,
    _PROBE_CONTROLLER_PROGRAM,
    _PROBE_COUNTED_ACTIVATION_COST,
    _PROBE_COUNTED_LIBRARY_SEARCH,
    _PROBE_COUNTER_PLACEMENT_EVENT,
    _PROBE_COUNTER_QUALIFIED_ZONE_EVENT,
    _PROBE_DECLARED_EFFECT_AMOUNT,
    _PROBE_DYNAMIC_SELF_ENTRY_COUNTER,
    _PROBE_ENTRY_DESIGNATIONS,
    _PROBE_ENTRY_DESIGNATIONS_V2,
    _PROBE_EVENT_CARD_RETURN,
    _PROBE_FIXED_ACTIVATION_ZONE_CHANGE_PREDICATES,
    _PROBE_FIXED_ALL_DAMAGE_PREVENTION,
    _PROBE_FIXED_ANIMATION,
    _PROBE_FIXED_BATTLEFIELD_QUERY_CHARACTERISTIC,
    _PROBE_FIXED_CASTING_SURFACE,
    _PROBE_FIXED_CONSTRAINED_MANA,
    _PROBE_FIXED_CONTROLLED_CHARACTERISTIC,
    _PROBE_FIXED_CONTROL_UNTAP,
    _PROBE_FIXED_CREATURE_POWER_DAMAGE,
    _PROBE_FIXED_EFFECT_PAYMENT,
    _PROBE_FIXED_ENTRY_RETURN_REQUIREMENTS,
    _PROBE_FIXED_FACE_DOWN_LIFECYCLE,
    _PROBE_FIXED_HAND_INSPECTION,
    _PROBE_FIXED_HOMOGENEOUS_TARGET_SET,
    _PROBE_FIXED_LIBRARY_SELECTION,
    _PROBE_FIXED_MANA_MADNESS,
    _PROBE_FIXED_MULTI_EVENT_TRIGGER,
    _PROBE_FIXED_OWNER_ZONE_MOVES,
    _PROBE_FIXED_PUBLIC_ALTERNATIVE_COSTS,
    _PROBE_FIXED_PUBLIC_CHARACTERISTIC_SET,
    _PROBE_FIXED_PUBLIC_CONDITION_QUERY,
    _PROBE_FIXED_PUBLIC_DAMAGE_PREDICATES,
    _PROBE_FIXED_PUBLIC_DECLARATION_CONDITION,
    _PROBE_FIXED_PUBLIC_NUMERIC_DAMAGE_TARGET,
    _PROBE_FIXED_PUBLIC_STATE_CHARACTERISTIC,
    _PROBE_FIXED_RESTRICTIVE_LIBRARY_SEARCHES,
    _PROBE_FIXED_SINGLE_OBJECT_REANIMATION,
    _PROBE_FIXED_SOURCE_CHARACTERISTICS,
    _PROBE_FIXED_SOURCE_PRONOUN_DAMAGE_TRIGGER,
    _PROBE_FIXED_STATIC_DECLARATION_COMPOSITION,
    _PROBE_FIXED_SUSPEND_LIFECYCLE,
    _PROBE_FIXED_TARGETED_RETURN_CLOSURE,
    _PROBE_FIXED_TOKEN_PRODUCTION,
    _PROBE_FIXED_ZONE_CAST_LIFECYCLES,
    _PROBE_IDS,
    _PROBE_KICKED_ENTRY,
    _PROBE_KICKED_SPELL,
    _PROBE_LINKED_EXILE_RETURN,
    _PROBE_NAMED_COUNTER_DOUBLING,
    _PROBE_OPTIONAL_MANA_PAYMENT,
    _PROBE_ORDINARY_CLASS_LIFECYCLE,
    _PROBE_ORDINARY_SAGA_CHAPTER_PROGRAMS,
    _PROBE_PARTNER_WITH,
    _PROBE_PERMANENT_PRICE,
    _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE,
    _PROBE_PUBLIC_ACTIVATION_CONDITIONS,
    _PROBE_PUBLIC_CAST_COST_MODIFIER_CLOSURE,
    _PROBE_PUBLIC_COLLECTION_QUANTITY,
    _PROBE_PUBLIC_EVENT_BINDING_CLOSURE,
    _PROBE_PUBLIC_INTERVENING_IF_TRIGGER_CLOSURE,
    _PROBE_PUBLIC_OBJECT_MOVEMENT_CLOSURE,
    _PROBE_PUBLIC_QUANTITY_MANA,
    _PROBE_PUBLIC_QUERY_CHARACTERISTIC_MODIFIERS,
    _PROBE_PUBLIC_QUERY_EFFECT_AMOUNT,
    _PROBE_PUBLIC_STATIC_ACTION_LEGALITY,
    _PROBE_PUBLIC_STATIC_CONDITION_CLOSURE,
    _PROBE_QUALIFIED_TARGET_CHARACTERISTICS,
    _PROBE_QUALIFIED_ZONE_EVENT,
    _PROBE_QUERY_GATED_SELF_CHARACTERISTIC,
    _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION,
    _PROBE_SCALAR_EFFECT_AMOUNT,
    _PROBE_SELF_SPELL_COST_REDUCTION,
    _PROBE_SHARED_PUBLIC_BATTLEFIELD_QUERY,
    _PROBE_SOURCE_COMBAT_GROWTH_TRIGGER,
    _PROBE_SOURCE_MAINTENANCE,
    _PROBE_SOURCE_SELF_REFERENCES,
    _PROBE_SPELL_HISTORY_TRANSFORMATIONS,
    _PROBE_STACK_CONTROLLER_PAYMENT,
    _PROBE_STANDALONE_REMINDER_LINES,
    _PROBE_STATIC_CHARACTERISTIC_SETTING,
    _PROBE_TAP_STATE_EVENT,
    _PROBE_TARGET_ANNOUNCEMENT,
    _PROBE_TEMPORARY_TARGET_INTERACTION,
    _PROBE_TOKEN_COPY_RECIPE,
    _PROBE_TRIGGER_ABILITY_WORD_CARRIER,
    _PROBE_TYPED_GRANT_CARRIERS,
    _PROBE_TYPED_LEVELER_BANDS,
    _PROBE_TYPED_PUBLIC_STATE_CHARACTERISTIC_QUERY,
    _PROBE_TYPED_QUERY_SELF_CHARACTERISTIC,
    _PROBE_TYPED_QUOTED_ABILITY_GRANT,
    _PROBE_TYPED_TOKEN_ABILITY_PROGRAMS,
    _PROBE_TYPED_WARD_CLOSURE,
    _PROBE_WHOLE_HAND_DISCARD,
)
from scripts.work_selection_cohort_queries import (
    _attached_characteristic_closure_measurement,
    _characteristic_target_measurement,
    _fixed_activation_zone_change_predicate_measurement,
    _fixed_battlefield_query_characteristic_measurement,
    _fixed_controlled_characteristic_measurement,
    _fixed_public_characteristic_set_measurement,
    _fixed_public_declaration_condition_measurement,
    _fixed_public_state_characteristic_measurement,
    _fixed_source_characteristic_measurement,
    _fixed_static_declaration_composition_measurement,
    _public_activation_condition_measurement,
    _public_query_characteristic_modifier_measurement,
    _public_query_effect_amount_measurement,
    _public_static_action_legality_measurement,
    _public_static_condition_closure_measurement,
    _shared_public_battlefield_query_measurement,
    _typed_public_state_characteristic_query_measurement,
    _typed_query_self_characteristic_measurement,
)
from scripts.work_selection_cohort_zones_and_targets import (
    _fixed_hand_inspection_measurement,
    _fixed_homogeneous_target_set_measurement,
    _fixed_library_selection_measurement,
    _fixed_owner_zone_move_measurement,
    _fixed_restrictive_library_search_measurement,
    _fixed_single_object_reanimation_measurement,
    _fixed_targeted_return_closure_measurement,
    _is_fixed_owner_zone_move_candidate,
    _public_object_movement_closure_measurement,
    _temporary_target_interaction_measurement,
)


def _measurement(
    *,
    frontier: Mapping[str, Any],
    bundle: Mapping[str, Any],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprint: str,
    database: Any | None = None,
) -> dict[str, Any]:
    bundle_id = str(bundle["bundle_id"])
    probe_id = str(bundle["measurement_probe_id"])
    if probe_id not in _PROBE_IDS:
        raise WorkSelectionCohortMeasurementError(
            f"Unknown cohort measurement probe: {probe_id}"
        )
    if probe_id == _PROBE_BATCHED_SUPPORT_V2:
        from scripts.batched_support_measurement import current_census_delivery_measurement
        return current_census_delivery_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint, database=database,
        )
    if probe_id == _PROBE_TYPED_GRANT_CARRIERS:
        from scripts.typed_grant_carrier_measurement import typed_grant_carrier_measurement
        return typed_grant_carrier_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint, database=database,
        )
    if probe_id == _PROBE_COUNTED_LIBRARY_SEARCH:
        from scripts.counted_library_search_measurement import counted_library_search_measurement
        return counted_library_search_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint, database=database,
        )
    if probe_id == _PROBE_CONTROLLER_PROGRAM:
        from scripts.controller_program_measurement import controller_program_measurement
        return controller_program_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint, database=database,
        )
    if probe_id in {_PROBE_BOUND_EFFECT_PROGRAM, _PROBE_FIXED_CONTROL_UNTAP, _PROBE_ENTRY_DESIGNATIONS, _PROBE_ENTRY_DESIGNATIONS_V2, _PROBE_QUALIFIED_ZONE_EVENT, _PROBE_COUNTER_QUALIFIED_ZONE_EVENT, _PROBE_NAMED_COUNTER_DOUBLING, _PROBE_PUBLIC_QUANTITY_MANA, _PROBE_STATIC_CHARACTERISTIC_SETTING, _PROBE_WHOLE_HAND_DISCARD, _PROBE_COUNTER_PLACEMENT_EVENT,
                    _PROBE_DECLARED_EFFECT_AMOUNT, _PROBE_FIXED_ANIMATION, _PROBE_FIXED_EFFECT_PAYMENT, _PROBE_STACK_CONTROLLER_PAYMENT, _PROBE_LINKED_EXILE_RETURN, _PROBE_SCALAR_EFFECT_AMOUNT, _PROBE_TOKEN_COPY_RECIPE, _PROBE_TAP_STATE_EVENT, _PROBE_PUBLIC_COLLECTION_QUANTITY, _PROBE_SOURCE_SELF_REFERENCES, _PROBE_SOURCE_MAINTENANCE, _PROBE_COUNTED_ACTIVATION_COST, _PROBE_KICKED_ENTRY, _PROBE_TARGET_ANNOUNCEMENT, _PROBE_KICKED_SPELL, _PROBE_EVENT_CARD_RETURN, _PROBE_BATCHED_SUPPORT, _PROBE_PERMANENT_PRICE, _PROBE_CAST_CREATURE_TARGET}:
        return _bound_effect_program_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint, database=database,
        )
    if probe_id == _PROBE_TYPED_TOKEN_ABILITY_PROGRAMS:
        return _typed_token_ability_program_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_STATIC_CONDITION_CLOSURE:
        return _public_static_condition_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_INTERVENING_IF_TRIGGER_CLOSURE:
        return _public_intervening_if_trigger_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TYPED_WARD_CLOSURE:
        return _typed_ward_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_SUSPEND_LIFECYCLE:
        return _fixed_suspend_lifecycle_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_ZONE_CAST_LIFECYCLES:
        return _fixed_zone_cast_lifecycle_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_SOURCE_CHARACTERISTICS:
        return _fixed_source_characteristic_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_QUALIFIED_TARGET_CHARACTERISTICS:
        return _characteristic_target_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_OBJECT_MOVEMENT_CLOSURE:
        return _public_object_movement_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_SINGLE_OBJECT_REANIMATION:
        return _fixed_single_object_reanimation_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_CREATURE_POWER_DAMAGE:
        return _fixed_creature_power_damage_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_PUBLIC_DAMAGE_PREDICATES:
        return _fixed_public_damage_predicate_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_PUBLIC_ALTERNATIVE_COSTS:
        return _fixed_public_alternative_cost_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_RESTRICTIVE_LIBRARY_SEARCHES:
        return _fixed_restrictive_library_search_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_CONSTRAINED_MANA:
        return _fixed_constrained_mana_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_DYNAMIC_SELF_ENTRY_COUNTER:
        return _dynamic_self_entry_counter_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_PUBLIC_DECLARATION_CONDITION:
        return _fixed_public_declaration_condition_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_ALL_DAMAGE_PREVENTION:
        return _fixed_all_damage_prevention_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id in (
        _PROBE_ATTACHED_QUOTED_ABILITY_GRANT,
        _PROBE_ATTACHED_QUOTED_ABILITY_GRANT_V2,
    ):
        return _attached_quoted_ability_grant_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_SOURCE_COMBAT_GROWTH_TRIGGER:
        return _source_combat_growth_trigger_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_ENTRY_RETURN_REQUIREMENTS:
        return _fixed_entry_return_requirement_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_CASTING_SURFACE:
        return _fixed_casting_surface_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_PUBLIC_NUMERIC_DAMAGE_TARGET:
        return _fixed_public_numeric_damage_target_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TYPED_LEVELER_BANDS:
        return _typed_leveler_band_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_ORDINARY_CLASS_LIFECYCLE:
        return _ordinary_class_lifecycle_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_SPELL_HISTORY_TRANSFORMATIONS:
        return _spell_history_transformation_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_TOKEN_PRODUCTION:
        return _fixed_token_production_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TYPED_QUOTED_ABILITY_GRANT:
        return _typed_quoted_ability_grant_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PARTNER_WITH:
        return _partner_with_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_MANA_MADNESS:
        return _fixed_mana_madness_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_CAST_COST_MODIFIER_CLOSURE:
        return _public_cast_cost_modifier_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_STATIC_ACTION_LEGALITY:
        return _public_static_action_legality_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids={str(value) for value in bundle["member_family_ids"]},
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id in {
        _PROBE_PUBLIC_EVENT_BINDING_CLOSURE,
        _PROBE_PUBLIC_ACTION_EVENT_BINDING_CLOSURE,
        _PROBE_FIXED_MULTI_EVENT_TRIGGER,
    }:
        return _public_event_binding_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_SELF_SPELL_COST_REDUCTION:
        return _self_spell_cost_reduction_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    member_ids = {str(value) for value in bundle["member_family_ids"]}
    if probe_id == _PROBE_FIXED_HOMOGENEOUS_TARGET_SET:
        return _fixed_homogeneous_target_set_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_LIBRARY_SELECTION:
        return _fixed_library_selection_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_HAND_INSPECTION:
        return _fixed_hand_inspection_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TEMPORARY_TARGET_INTERACTION:
        return _temporary_target_interaction_measurement(
            frontier=frontier, bundle_id=bundle_id, probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id, coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TRIGGER_ABILITY_WORD_CARRIER:
        return _trigger_ability_word_carrier_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_BATTLEFIELD_QUERY_CHARACTERISTIC:
        return _fixed_battlefield_query_characteristic_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_ATTACHED_CHARACTERISTIC_CLOSURE:
        return _attached_characteristic_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_FACE_DOWN_LIFECYCLE:
        return _fixed_face_down_lifecycle_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_CONTROLLED_CHARACTERISTIC:
        return _fixed_controlled_characteristic_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_PUBLIC_CHARACTERISTIC_SET:
        return _fixed_public_characteristic_set_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_QUERY_EFFECT_AMOUNT:
        return _public_query_effect_amount_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_QUERY_CHARACTERISTIC_MODIFIERS:
        return _public_query_characteristic_modifier_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_PUBLIC_ACTIVATION_CONDITIONS:
        return _public_activation_condition_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_COMPLEX_ACTIVATION_MANA:
        return _complex_activation_mana_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_SHARED_PUBLIC_BATTLEFIELD_QUERY:
        return _shared_public_battlefield_query_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_STATIC_DECLARATION_COMPOSITION:
        return _fixed_static_declaration_composition_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_TARGETED_RETURN_CLOSURE:
        return _fixed_targeted_return_closure_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_OWNER_ZONE_MOVES:
        return _fixed_owner_zone_move_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id in {
        _PROBE_FIXED_PUBLIC_STATE_CHARACTERISTIC,
        _PROBE_FIXED_PUBLIC_CONDITION_QUERY,
    }:
        return _fixed_public_state_characteristic_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_TYPED_PUBLIC_STATE_CHARACTERISTIC_QUERY:
        return _typed_public_state_characteristic_query_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id in {
        _PROBE_TYPED_QUERY_SELF_CHARACTERISTIC,
        _PROBE_QUERY_GATED_SELF_CHARACTERISTIC,
        _PROBE_QUERY_POWER_TOUGHNESS_DEFINITION,
    }:
        return _typed_query_self_characteristic_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_SOURCE_PRONOUN_DAMAGE_TRIGGER:
        return _fixed_source_pronoun_damage_trigger_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_OPTIONAL_MANA_PAYMENT:
        return _fixed_optional_mana_payment_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_FIXED_ACTIVATION_ZONE_CHANGE_PREDICATES:
        return _fixed_activation_zone_change_predicate_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    if probe_id == _PROBE_ORDINARY_SAGA_CHAPTER_PROGRAMS:
        return _ordinary_saga_chapter_program_measurement(
            frontier=frontier,
            bundle_id=bundle_id,
            probe_id=probe_id,
            member_ids=member_ids,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprint,
        )
    matched_abilities = 0
    matched_cards: dict[str, int] = {}
    cards_with_unmatched_member_ability: set[str] = set()
    for card in frontier.get("cards", []):
        oracle_id = str(card.get("oracle_id") or "")
        record = _pinned_cohort_record(cards_by_oracle_id, oracle_id)
        for ability in card.get("abilities", []):
            family_ids = {
                str(value)
                for value in ability.get("blockers", {}).get(
                    "canonical_family_ids", []
                )
            }
            if (
                not family_ids.intersection(member_ids)
                or not family_ids <= member_ids
            ):
                continue
            if not _matches_probe(
                probe_id,
                _source_line(record, ability),
                card_record=record,
                ability=ability,
            ):
                cards_with_unmatched_member_ability.add(oracle_id)
                continue
            matched_abilities += 1
            matched_cards[oracle_id] = len(
                set(card.get("minimum_known_blocker_set", [])) - member_ids
            )
    complete_cards = sum(
        count == 0 and oracle_id not in cards_with_unmatched_member_ability
        for oracle_id, count in matched_cards.items()
    )
    exact_ability_gain = (
        0
        if probe_id == _PROBE_STANDALONE_REMINDER_LINES
        else matched_abilities
    )
    reaches_floor = _cohort_reaches_floor(coverage, complete_cards, matched_abilities, matched_abilities)
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(matched_cards),
        complete_gain=complete_cards,
        blocker_counts=_additional_blocker_counts(matched_cards),
        ability_gain=exact_ability_gain,
        residual_reduction=matched_abilities,
        reaches_floor=reaches_floor,
    )


def _bound_effect_program_measurement(
    *, frontier, bundle_id, probe_id, cards_by_oracle_id, coverage,
    cohort_fingerprint, database,
) -> dict[str, Any]:
    """Measure exact promotions and real whole-program capability closure."""

    if database is None:
        raise WorkSelectionCohortMeasurementError("Capability-closed harvest measurement requires the pinned database")
    registry = load_default_capability_registry()
    capability = {
        _PROBE_QUALIFIED_ZONE_EVENT: QUALIFIED_ZONE_CAPABILITY,
        _PROBE_COUNTER_QUALIFIED_ZONE_EVENT: COUNTER_QUALIFIED_ZONE_CAPABILITY,
        _PROBE_NAMED_COUNTER_DOUBLING: "counter.producer.named_doubling",
        _PROBE_PUBLIC_QUANTITY_MANA: "mana.production.public_quantity",
        _PROBE_STATIC_CHARACTERISTIC_SETTING: "continuous.characteristics.fixed_public_setting",
        _PROBE_WHOLE_HAND_DISCARD: "zone.discard.whole_hand",
        _PROBE_COUNTER_PLACEMENT_EVENT: "trigger.event.normalized_counter_placement",
        _PROBE_BOUND_EFFECT_PROGRAM: BOUND_EFFECT_PROGRAM_CAPABILITY,
        _PROBE_FIXED_CONTROL_UNTAP: "continuous.control.fixed_resolution",
        _PROBE_ENTRY_DESIGNATIONS: "zone.entry.public_designation",
        _PROBE_ENTRY_DESIGNATIONS_V2: "zone.entry.public_designation",
        _PROBE_DECLARED_EFFECT_AMOUNT: "quantity_expression.declared_effect_amount",
        _PROBE_FIXED_ANIMATION: "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
        _PROBE_FIXED_EFFECT_PAYMENT: "effect.choice.optional_fixed_mana_payment",
        _PROBE_STACK_CONTROLLER_PAYMENT: "stack.counter.controller_payment",
        _PROBE_LINKED_EXILE_RETURN: "zone.linked_exile_return.fixed",
        _PROBE_SCALAR_EFFECT_AMOUNT: "quantity_expression.scalar_effect_amount",
        _PROBE_TOKEN_COPY_RECIPE: "token.creation.fixed_copy",
        _PROBE_TAP_STATE_EVENT: "trigger.event.normalized_public_action",
        _PROBE_PUBLIC_COLLECTION_QUANTITY: None,
        _PROBE_SOURCE_SELF_REFERENCES: None,
        _PROBE_SOURCE_MAINTENANCE: 'trigger.source.fixed_maintenance',
        _PROBE_COUNTED_ACTIVATION_COST: 'activation.selected_zone_change.fixed',
        _PROBE_KICKED_ENTRY: 'trigger.entry.fixed_kicked_result',
        _PROBE_TARGET_ANNOUNCEMENT: 'trigger.event.normalized_target_announcement',
        _PROBE_KICKED_SPELL: 'resolution.effect.fixed_cast_fact',
        _PROBE_EVENT_CARD_RETURN: 'zone.return.fixed_event_card',
        _PROBE_BATCHED_SUPPORT: None,
        _PROBE_PERMANENT_PRICE: None,
        _PROBE_CAST_CREATURE_TARGET: "trigger.event.spell_cast_creature_target",
    }[probe_id]
    capabilities = {capability} if capability is not None else {
        "continuous.characteristics.query_count_modifier",
        "quantity_expression.public_query_effect_amount",
        "continuous.characteristics.query_power_toughness_definition",
    }
    if probe_id == _PROBE_PERMANENT_PRICE:
        capabilities = {
            'casting.additional_cost.fixed_counter_placement', 'casting.additional_cost.fixed_sacrifice',
            'casting.additional_cost.fixed_alternative', 'casting.additional_cost.fixed_life_payment',
            'casting.additional_cost.zone_change.fixed_discard', 'casting.additional_cost.zone_change.fixed_exile',
            'casting.additional_cost.zone_change.fixed_return_to_owner_hand',
        }
    if probe_id == _PROBE_BATCHED_SUPPORT:
        capabilities = {
            'trigger.source.fixed_maintenance', 'activation.selected_zone_change.fixed',
            'trigger.entry.fixed_kicked_result', 'trigger.event.normalized_target_announcement',
            'resolution.effect.fixed_cast_fact', 'zone.return.fixed_event_card',
            'quantity_expression.declared_effect_amount', 'quantity_expression.scalar_effect_amount',
        }
    if probe_id == _PROBE_SOURCE_SELF_REFERENCES:
        capabilities = {
            "trigger.event.normalized_self_attack", "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action", "trigger.event.normalized_damage",
            "trigger.event.normalized_zone_change", "counter.producer.fixed_event_trigger",
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
        }
    if probe_id == _PROBE_FIXED_CONTROL_UNTAP:
        capabilities.add("untap.step.optional_source")
    if probe_id in {_PROBE_ENTRY_DESIGNATIONS, _PROBE_ENTRY_DESIGNATIONS_V2}:
        capabilities.add("continuous.characteristics.chosen_designation")
    abilities = residuals = 0
    remaining: dict[str, int] = {}
    complete: set[str] = set()
    semantic_registry: SemanticRegistry | None = None
    for card in frontier.get("cards", ()):
        if card.get("oracle_ir_status") == "exact":
            continue
        oracle_id = str(card["oracle_id"])
        record = cards_by_oracle_id.get(oracle_id)
        if record is None:
            raise WorkSelectionCohortMeasurementError(f"Missing pinned card {oracle_id}")
        if not _matches_probe(probe_id, record.oracle_text, card_record=record):
            continue
        compiled = compile_oracle_card(record, capability_registry=registry,
                                       capability_profile="commander_review")
        previous = {(str(a.get("face_id") or "front"), str(a.get("ability_id") or "")): a
                    for a in card.get("abilities", ())}
        promoted = {
            (face.face_id, node.node_id) for face in compiled.faces for node in face.nodes
            if node.exact and capabilities.intersection(node.capability_dependencies)
            and previous.get((face.face_id, node.node_id), {}).get("status") != "exact"
        }
        if not promoted:
            continue
        abilities += (
            sum(node.exact for face in compiled.faces for node in face.nodes)
            - sum(ability.get("status") == "exact" for ability in previous.values())
            if probe_id in {_PROBE_LINKED_EXILE_RETURN, _PROBE_SCALAR_EFFECT_AMOUNT, _PROBE_TOKEN_COPY_RECIPE} else len(promoted)
        )
        residuals += sum(len(a.get("residuals", ())) for identity, a in previous.items() if identity in promoted)
        remaining[oracle_id] = sum(a.get("status") != "exact" and identity not in promoted
                                  for identity, a in previous.items())
        if compiled.status == "exact":
            if semantic_registry is None:
                semantic_registry = SemanticRegistry()
            program = compile_best_available_card_program(
                database, record, semantic_registry=semantic_registry,
                capability_registry=registry, capability_profile="commander_review",
            )
            if bind_card_program_runtime(program, capability_registry=registry,
                                         profile="commander_review")["strict_capability_ready"]:
                complete.add(oracle_id)
    reaches_floor = bool(complete) and (
        len(complete) >= int(coverage["minimum_complete_card_gain"])
        or abilities >= int(coverage["minimum_exact_ability_gain"])
        or residuals >= int(coverage["minimum_material_residual_reduction"])
    )
    return _cohort_measurement_row(
        bundle_id, probe_id, cohort_fingerprint,
        affected_cards=len(remaining),
        complete_gain=len(complete),
        blocker_counts=_additional_blocker_counts(remaining),
        ability_gain=abilities,
        residual_reduction=residuals,
        reaches_floor=reaches_floor,
    )


@cohort_compilation_snapshot()
def build_work_selection_cohort_measurements(
    *,
    frontier: Mapping[str, Any],
    bundle_policies: Sequence[Mapping[str, Any]],
    cards_by_oracle_id: Mapping[str, Any],
    coverage: Mapping[str, Any],
    cohort_fingerprints: Mapping[str, str],
    transition_measurements: Sequence[Mapping[str, Any]] = (),
    database: Any | None = None,
) -> dict[str, Any]:
    measurements = [
        _measurement(
            frontier=frontier,
            bundle=bundle,
            cards_by_oracle_id=cards_by_oracle_id,
            coverage=coverage,
            cohort_fingerprint=cohort_fingerprints[str(bundle["bundle_id"])],
            database=database,
        )
        for bundle in bundle_policies
        if bundle.get("measurement_probe_id") is not None
    ]
    snapshot = frontier.get("card_data_snapshot")
    oracle_source = (
        str(snapshot.get("oracle_source_sha256") or "")
        if isinstance(snapshot, Mapping)
        else ""
    )
    payload = {
        "schema_version": COHORT_MEASUREMENT_SCHEMA_VERSION,
        "algorithm_version": COHORT_MEASUREMENT_ALGORITHM_VERSION,
        "frontier_fingerprint": str(frontier.get("fingerprint") or ""),
        "oracle_source_sha256": oracle_source,
        "measurements": measurements,
        "transition_measurements": [
            dict(value) for value in transition_measurements
        ],
    }
    payload["fingerprint"] = stable_hash(payload)
    return payload


__all__ = ["build_work_selection_cohort_measurements"]
