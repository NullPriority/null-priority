from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
import marshal
from typing import Any
from ..suspect_model import SUSPECT_OPERATION
from ..permanent_designations import HARNESS_OPERATION
from ..fixed_top_exile import CHOSEN_IMPULSE_GRANT_FIELD
from ..resolution_characteristic_model import (
    CHARACTERISTIC_OPERATION, DERIVED_CHARACTERISTIC_CAPABILITY, DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION,
    INDEFINITE_SOURCE_CHARACTERISTIC_VERSIONS, TARGET_CARD_TYPE_ADDITION_VERSIONS, fixed_resolution_characteristic_instruction,
    GRANTED_LAND_ANIMATION_VERSION, INDEFINITE_TARGET_LAND_ANIMATION_VERSION,
)

def _movement_result_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    from ..rules.airbend import airbend_effect_payload_dependencies
    from ..rules.graveyard_exile_branches import graveyard_exile_branch_payload_dependencies
    from ..opponent_discard_entry_model import OPPONENT_DISCARD_ENTRY_HANDLER, OpponentDiscardEntrySpec

    if value.get("handler_id") == OPPONENT_DISCARD_ENTRY_HANDLER:
        return OpponentDiscardEntrySpec.from_descriptor(value).dependencies
    from ..rules.graveyard_exile_tokens import graveyard_exile_token_payload_dependencies
    from ..rules.graveyard_exile_type_outcomes import graveyard_exile_type_outcome_payload_dependencies
    from ..rules.targeted_graveyard_outcomes import targeted_graveyard_outcome_payload_dependencies
    from ..rules.graveyard_card_results import graveyard_card_counter_life_payload_dependencies
    from ..rules.targeted_exile_token_results import targeted_exile_token_payload_dependencies
    from ..rules.opponent_exile_draw_results import opponent_exile_draw_payload_dependencies
    from ..rules.affected_library_search_batch import exile_land_payload_dependencies

    return (airbend_effect_payload_dependencies(value)
        or graveyard_exile_branch_payload_dependencies(value)
        or graveyard_exile_token_payload_dependencies(value)
        or graveyard_exile_type_outcome_payload_dependencies(value)
        or targeted_graveyard_outcome_payload_dependencies(value)
        or graveyard_card_counter_life_payload_dependencies(value)
        or targeted_exile_token_payload_dependencies(value)
        or opponent_exile_draw_payload_dependencies(value)
        or exile_land_payload_dependencies(value))


def _temporary_play_permission_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    from ..rules.land_play_permissions import (
        TURN_LAND_PLAY_ALLOWANCE_CAPABILITY, TURN_LAND_PLAY_ALLOWANCE_FIELD, turn_land_plays_effect_amount,
    )
    from ..rules.library_top_turn_life_play import (
        LIBRARY_TOP_LIFE_PLAY_TURN_CAPABILITIES, LIBRARY_TOP_LIFE_PLAY_TURN_FIELD,
        validate_library_top_life_play_turn_effect,
    )
    from ..rules.temporary_cast_timing import TEMPORARY_CAST_TIMING_FIELD, temporary_cast_timing_payload_dependencies

    if LIBRARY_TOP_LIFE_PLAY_TURN_FIELD in value:
        validate_library_top_life_play_turn_effect(value)
        return LIBRARY_TOP_LIFE_PLAY_TURN_CAPABILITIES
    if TURN_LAND_PLAY_ALLOWANCE_FIELD in value:
        turn_land_plays_effect_amount(value)
        return (TURN_LAND_PLAY_ALLOWANCE_CAPABILITY,)
    if TEMPORARY_CAST_TIMING_FIELD in value:
        return temporary_cast_timing_payload_dependencies(value)
    return ()


def _destruction_regeneration_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    """Read typed regeneration or destruction before ordinary operations."""
    from ..regeneration import controlled_creature_regeneration_dependencies, is_controlled_creature_regeneration
    from ..rules.destruction_result_model import (
        CREATURE_TYPE_DESTRUCTION_DEPENDENCIES, CREATURE_TYPE_DESTRUCTION_FIELD,
        ChosenCreatureTypeDestruction, NEXT_END_STEP_DESTRUCTION_DEPENDENCIES,
        NEXT_END_STEP_DESTRUCTION_FIELD, validate_next_end_step_destruction,
    )
    if is_controlled_creature_regeneration(value):
        return controlled_creature_regeneration_dependencies(value)
    if CREATURE_TYPE_DESTRUCTION_FIELD in value:
        ChosenCreatureTypeDestruction.from_effect(value)
        return CREATURE_TYPE_DESTRUCTION_DEPENDENCIES
    if NEXT_END_STEP_DESTRUCTION_FIELD in value:
        validate_next_end_step_destruction(value)
        return NEXT_END_STEP_DESTRUCTION_DEPENDENCIES
    return ()


def _turn_phase_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    """Validate instructions that schedule or skip ordinary turn boundaries."""
    from ..rules.delayed_land_untap import CAPABILITY, FIELD, validate_next_end_step_land_untap
    from ..rules.main_phase_combats import main_phase_combat_payload_dependencies

    from ..rules.exile_count_reveal import FIELD as COUNTED, EFFECT, DEPS
    if COUNTED in value:
        if value != EFFECT:
            raise ValueError("Only the original exile instruction may schedule a counted reveal")
        return DEPS
    if FIELD in value:
        validate_next_end_step_land_untap(value)
        return (CAPABILITY,)
    if combats := main_phase_combat_payload_dependencies(value):
        return combats
    from ..extra_combat_model import EXTRA_COMBAT_FOLLOWUP_FIELD, extra_combat_effect_capabilities
    if EXTRA_COMBAT_FOLLOWUP_FIELD in value:
        return extra_combat_effect_capabilities(value)
    from ..additional_beginning_model import (
        ADDITIONAL_BEGINNING_CAPABILITY, ADDITIONAL_BEGINNING_OPERATION,
        decode_additional_beginning_instruction,
    )
    if value.get("op") == ADDITIONAL_BEGINNING_OPERATION:
        decode_additional_beginning_instruction(value)
        return (ADDITIONAL_BEGINNING_CAPABILITY,)
    if value.get("op") == "schedule_turn_skip":
        from ..turn_skip_model import TURN_SKIP_CAPABILITY, decode_turn_skip_instruction
        decode_turn_skip_instruction(value)
        return (TURN_SKIP_CAPABILITY,)
    return ()


def _library_placement_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    """Validate the closed fixed-library placement instruction family."""
    from ..rules.one_revealed_card_placement import (
        ENTER_REVEALED_TOP_OPERATION, OneRevealedCardPlacement, PLACE_REVEALED_TOP_OPERATION,
        REVEAL_ONE_TOP_OPERATION,
    )
    if value.get("op") == REVEAL_ONE_TOP_OPERATION:
        return OneRevealedCardPlacement.from_effect(value).capabilities
    if value.get("op") in {PLACE_REVEALED_TOP_OPERATION, ENTER_REVEALED_TOP_OPERATION}:
        raise ValueError("Top-card placement requires the committed reveal result")
    if value.get('op') == 'fixed_library_selection':
        from ..rules.library_selection_capability_shapes import fixed_library_selection_node_capabilities
        owners = fixed_library_selection_node_capabilities(effects=(value,), target_schema=None, mechanic_ids=('fixed-library-selection',))
        if not owners:raise ValueError('Fixed library selection requires its complete owned descriptor')
        return owners
    return ()


def _destruction_payload_dependencies(value):
    from ..rules.qualified_destruction import qualified_destruction_payload_dependencies
    from ..rules.controlled_destruction_source_counters import (
        controlled_destruction_source_counter_dependencies, uses_controlled_destruction_source_counters,
    )

    if uses_controlled_destruction_source_counters(value):
        return controlled_destruction_source_counter_dependencies(value)
    return qualified_destruction_payload_dependencies(value)


def _counter_recipient_choice_and_set_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    from ..counter_placement_sets import controlled_nonflying_counter_payload_dependencies
    from ..counter_placement_targets import controlled_creature_counter_choice_dependencies
    from ..rules.permanent_resolution_choices import controlled_creature_protection_dependencies

    return (controlled_creature_counter_choice_dependencies(value)
            or controlled_creature_protection_dependencies(value)
            or controlled_nonflying_counter_payload_dependencies(value))


def _delayed_cast_payload_dependencies(value):
    from ..event_spell_copy_model import (
        NEXT_CAST_COPY_FIELD, next_cast_copy_payload,
        SAME_TURN_CAST_KEYWORD_FIELD, SAME_TURN_CAST_KEYWORD_REQUIRED, validate_same_turn_cast_keyword_effect,
    )
    if NEXT_CAST_COPY_FIELD in value:
        return next_cast_copy_payload(value).capability_dependencies
    if SAME_TURN_CAST_KEYWORD_FIELD in value:
        validate_same_turn_cast_keyword_effect(value)
        return SAME_TURN_CAST_KEYWORD_REQUIRED
    return ()


def _permanent_restriction_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    from ..declaration_rule_effects import TARGET_TAP_ACTIVATION_LOCK_FIELD, target_tap_activation_lock_dependencies

    if TARGET_TAP_ACTIVATION_LOCK_FIELD in value:
        return target_tap_activation_lock_dependencies(value)
    if value.get("op") == "detain_permanents":
        from ..rules.detain import DETAIN_CAPABILITY, validate_detain_instruction
        validate_detain_instruction(value)
        return (DETAIN_CAPABILITY,)
    if value.get("op") == "restrict_permanent_actions_until_next_turn":
        from ..rules.detain import DIRECT_PROHIBITION_CAPABILITY, validate_direct_action_prohibition
        validate_direct_action_prohibition(value)
        return (DIRECT_PROHIBITION_CAPABILITY,)
    return ()


def _fixed_characteristic_payload_dependencies(value, version):
    if value.get("op") != CHARACTERISTIC_OPERATION:
        return ()
    from ..resolution_characteristic_model import (
        ALL_CREATURE_ABILITY_LOSS_VERSION, INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION, GRANTED_MATCH_PROTECTION_VERSION,
        PERMANENT_CHARACTERISTIC_MECHANIC,
    )
    if type(version) is int and version == ALL_CREATURE_ABILITY_LOSS_VERSION:
        from ..rules.resolution_characteristic_shapes import fixed_resolution_characteristic_capabilities

        owners = fixed_resolution_characteristic_capabilities(
            effects=(value,), target_schema=None,
            mechanic_ids=(PERMANENT_CHARACTERISTIC_MECHANIC, "cr-611-continuous-effects"),
        )
        if not owners:
            raise ValueError("Ability loss requires the exact public creature-set instruction")
        return owners
    if version == INDEFINITE_TARGET_CREATURE_OVERWRITE_VERSION:
        from ..rules.loyalty_creature_overwrite import DEPENDENCIES

        fixed_resolution_characteristic_instruction(value)
        return DEPENDENCIES
    if (type(version) is int
            and version in INDEFINITE_SOURCE_CHARACTERISTIC_VERSIONS | {
                *TARGET_CARD_TYPE_ADDITION_VERSIONS, INDEFINITE_TARGET_LAND_ANIMATION_VERSION,
                GRANTED_LAND_ANIMATION_VERSION, GRANTED_MATCH_PROTECTION_VERSION,
            }):
        spec, _selection = fixed_resolution_characteristic_instruction(value)
        return spec.capability_dependencies
    if version == DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION:
        fixed_resolution_characteristic_instruction(value)
        return (DERIVED_CHARACTERISTIC_CAPABILITY,)
    return ()


def _owned_operation_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    """Validate the closed payloads of independently owned instructions."""
    from ..rules.other_attacker_token_modes import other_attacker_token_payload_dependencies

    if tokens := other_attacker_token_payload_dependencies(value):
        return tokens
    if counters := _counter_recipient_choice_and_set_dependencies(value):
        return counters
    from ..rules.temporary_target_interactions import land_count_sign_payload_dependencies
    if land_count := land_count_sign_payload_dependencies(value):
        return land_count
    from ..rules.permanent_resolution_choices import permanent_type_destruction_payload_dependencies
    if destruction_choice := permanent_type_destruction_payload_dependencies(value):
        return destruction_choice
    if movement_result := _movement_result_payload_dependencies(value):return movement_result
    from ..rules.shared_type_library import shared_type_library_payload_dependencies
    if shared_type := shared_type_library_payload_dependencies(value):
        return shared_type
    from ..rules.targeted_graveyard_exile import targeted_graveyard_exile_payload_dependencies
    if graveyard_choice := targeted_graveyard_exile_payload_dependencies(value):return graveyard_choice
    from ..rules.all_player_basic_search import FIELD as collective_field, payload_dependencies as collective_dependencies
    if collective_field in value:
        return collective_dependencies(value)
    from ..rules.targeted_search_round import targeted_search_round_payload_dependencies
    if target_round := targeted_search_round_payload_dependencies(value):return target_round
    from ..rules.targeted_library_exile import targeted_library_exile_payload_dependencies
    if targeted_search := targeted_library_exile_payload_dependencies(value):return targeted_search
    from ..rules.gravestorm import gravestorm_payload_dependencies
    if gravestorm := gravestorm_payload_dependencies(value):return gravestorm
    from ..rules.demonstrate import demonstrate_payload_dependencies
    if demonstrate := demonstrate_payload_dependencies(value):return demonstrate
    from ..rules.ripple import ripple_payload_dependencies
    if ripple := ripple_payload_dependencies(value):return ripple
    from ..rules.paid_alternative_cast_facts import paid_alternative_payload_dependencies
    if paid_alternative := paid_alternative_payload_dependencies(value):return paid_alternative
    from ..rules.colored_hand_reveals import colored_hand_reveal_payload_dependencies
    if reveal := colored_hand_reveal_payload_dependencies(value):return reveal
    from ..rules.named_sacrifice_costs import qualified_sacrifice_payload_dependencies
    if qualified_price := qualified_sacrifice_payload_dependencies(value):return qualified_price
    from ..qualified_return_cost_model import qualified_return_cost_payload_dependencies
    if price := qualified_return_cost_payload_dependencies(value):return price
    from ..rules.announced_x_damage_sets import announced_x_damage_set_dependencies
    if damage_set := announced_x_damage_set_dependencies(value):return damage_set
    from ..rules.library_result_capability_shapes import library_result_payload_dependencies
    if library_required := library_result_payload_dependencies(value):
        return library_required
    if value.get('selection_kind') == 'attached_permanent_destruction':
        from ..attachment_destruction_model import AttachmentDestructionSetSpec, ATTACHED_DESTRUCTION_CAPABILITY
        AttachmentDestructionSetSpec.from_dict(value)
        return (ATTACHED_DESTRUCTION_CAPABILITY,)
    if 'event_optional_draw_version' in value:
        from ..rules.event_optional_draw_shapes import validate_event_optional_draw_payload
        return validate_event_optional_draw_payload(value)
    if value.get('op') == 'remove_all_counters' and value.get('schema_version') == 3:
        from ..rules.target_all_counter_removal import named_target_all_counter_payload_dependencies
        return named_target_all_counter_payload_dependencies(value)
    if value.get('op') == 'remove_chosen_counter':
        from ..rules.chosen_counter_removal import chosen_counter_removal_payload_dependencies
        return chosen_counter_removal_payload_dependencies(value)
    if 'optional_target_result' in value:
        from ..rules.optional_target_results import optional_target_result_payload_dependencies
        return optional_target_result_payload_dependencies(value)
    from ..rules.compound_target_sets import compound_target_payload_dependencies
    if compound := compound_target_payload_dependencies(value):return compound
    if placement := _library_placement_payload_dependencies(value):
        return placement
    if 'mana_value_filter' in value:
        from ..mana_value_filter import ManaValueFilter
        return ManaValueFilter.from_dict(value['mana_value_filter']).capability_dependencies
    from ..rules.cast_cascade_grants import CAST_CASCADE_OPERATION, cast_cascade_payload_dependencies
    from ..rules.next_cast_counter_protection import (
        is_versioned_next_cast_protection, next_cast_protection_payload_dependencies,
    )
    from ..rules.next_spell_payment import NEXT_SPELL_PAYMENT_OPERATION, next_spell_payment_payload_dependencies
    from ..rules.impulse_access_capability_shapes import declared_impulse_access_dependencies, next_end_step_impulse_dependencies
    if impulse := declared_impulse_access_dependencies(value) or next_end_step_impulse_dependencies(value):
        return impulse
    from ..rules.distinct_sacrifices import distinct_sacrifice_payload_dependencies
    from ..drawing.captured_hand import captured_draw_cast_payload_dependencies
    from ..bounded_hand_cast_model import bounded_hand_cast_payload_dependencies
    from ..dungeon_progress import venture_payload_dependencies
    from ..initiative_model import initiative_payload_dependencies
    from ..rules.manifest_shapes import manifest_result_payload_dependencies
    from ..rules.cloak_shapes import cloak_payload_dependencies
    from ..rules.event_counter_threshold import event_counter_threshold_payload_dependencies
    from ..rules.qualified_library_cast import qualified_library_cast_payload_dependencies
    if owned_choice := (bounded_hand_cast_payload_dependencies(value)
                        or distinct_sacrifice_payload_dependencies(value) or captured_draw_cast_payload_dependencies(value)
                        or venture_payload_dependencies(value) or initiative_payload_dependencies(value)
                        or manifest_result_payload_dependencies(value) or cloak_payload_dependencies(value)
                        or event_counter_threshold_payload_dependencies(value)
                        or qualified_library_cast_payload_dependencies(value)):
        return owned_choice
    if CHOSEN_IMPULSE_GRANT_FIELD in value:
        raise ValueError("Chosen impulse grants are produced only by an authoritative exile choice")
    if permission := _temporary_play_permission_payload_dependencies(value):
        return permission
    if delayed_cast := _delayed_cast_payload_dependencies(value):
        return delayed_cast
    if is_versioned_next_cast_protection(value):
        return next_cast_protection_payload_dependencies(value)
    from ..rules.target_spell_counter_protection import (
        is_target_spell_counter_protection_effect,
        target_spell_counter_protection_payload_dependencies,
    )
    if is_target_spell_counter_protection_effect(value):
        return target_spell_counter_protection_payload_dependencies(value)
    if value.get("op") == CAST_CASCADE_OPERATION:
        return cast_cascade_payload_dependencies(value)
    if value.get("op") == NEXT_SPELL_PAYMENT_OPERATION:
        return next_spell_payment_payload_dependencies(value)
    version = value.get("schema_version")
    if value.get("op") == "return_graveyard_card_to_owner_hand":
        from ..rules.graveyard_card_targets import public_graveyard_return_payload_dependencies

        return public_graveyard_return_payload_dependencies(value)
    if characteristics := _fixed_characteristic_payload_dependencies(value, version):
        return characteristics
    if restriction := _permanent_restriction_payload_dependencies(value):
        return restriction
    from ..self_zone_move_followups import self_entry_followup_payload_dependencies
    from ..source_self_entry_counter_model import source_self_entry_counter_payload_dependencies
    if owned := source_self_entry_counter_payload_dependencies(value):return owned
    if owned := self_entry_followup_payload_dependencies(value):return owned
    if phase := _turn_phase_payload_dependencies(value):
        return phase
    if value.get("op") in ("earthbend_land", "finish_earthbend_land", "return_earthbent_objects"):
        from ..rules.earthbend_shapes import earthbend_descriptor_dependencies
        return earthbend_descriptor_dependencies(value)
    if value.get("op") in {SUSPECT_OPERATION, HARNESS_OPERATION}:
        from ..rules.suspect_shapes import designation_descriptor_dependencies
        return designation_descriptor_dependencies(value)
    destruction = _destruction_payload_dependencies(value)
    if value.get("op") == "destroy_all" and "followup" in value:
        from ..rules.destruction_result_model import DestructionFollowup

        return (*destruction, *DestructionFollowup.from_destruction_effect(value).capability_dependencies)
    if destruction:
        return destruction
    if value.get("op") == "move_public_zone_set":
        from ..rules.public_zone_move_capability_shapes import public_zone_move_set_runtime_dependencies

        dependencies = public_zone_move_set_runtime_dependencies(value)
        if "followup" not in value:
            return dependencies
        from ..public_zone_moves import PublicZoneMoveSetSpec
        from ..rules.public_exile_result_model import PublicExileFollowup

        followup = PublicExileFollowup.from_dict(value["followup"])
        followup.validate_move(PublicZoneMoveSetSpec.from_dict(value["set"]))
        return (*dependencies, *followup.capability_dependencies)
    from ..rules.revealed_library_top import REVEAL_TOP_OPERATION, RevealedLibraryTopSpec
    if value.get("op") == REVEAL_TOP_OPERATION:
        return RevealedLibraryTopSpec.from_effect(value).capability_dependencies
    from ..rules.revealed_creature_statistics import REVEALED_CREATURE_OPERATION, revealed_creature_dependencies
    if value.get("op") == REVEALED_CREATURE_OPERATION:
        return revealed_creature_dependencies(value)
    return ()


def _counter_payload_dependencies(value: Mapping[str, Any], mechanics: tuple[str, ...]) -> tuple[str, ...]:
    from ..counter_placement_sets import PAIRED_PLANESWALKER_LOYALTY_FIELD, paired_planeswalker_loyalty_dependencies
    from ..counter_permission import counter_prohibition_payload_dependencies
    from ..fixed_keyword_entry_counters import (
        FIXED_KEYWORD_ENTRY_CAPABILITY, FIXED_KEYWORD_ENTRY_FRAGMENT, FixedKeywordEntryCounterSpec,
    )
    from ..zone_trigger_events import counter_destination_payload_dependencies

    if PAIRED_PLANESWALKER_LOYALTY_FIELD in value:
        return paired_planeswalker_loyalty_dependencies(value)
    if value.get("kind") == FIXED_KEYWORD_ENTRY_FRAGMENT:
        FixedKeywordEntryCounterSpec.from_dict(value.get("value"))
        return (FIXED_KEYWORD_ENTRY_CAPABILITY,)
    return (
        *counter_prohibition_payload_dependencies(value, coverage=mechanics),
        *counter_destination_payload_dependencies(value),
    )


def _damage_payload_dependencies(value, mechanics):
    from ..rules.fixed_dual_damage import fixed_dual_damage_payload_dependencies
    if 'fixed_target_controller_damage' in value:
        return fixed_dual_damage_payload_dependencies(value,mechanics=mechanics)
    from ..announced_damage import (
        ANNOUNCED_DAMAGE_CAPABILITY, ANNOUNCED_DAMAGE_EFFECT_FIELD, VariableDamageAllocationSpec,
        validate_announced_damage_effect,
    )
    from ..damage_death_exile_model import damage_death_exile_payload_dependencies
    from ..damage_prevention_permission import unpreventability_payload_dependencies

    if ANNOUNCED_DAMAGE_EFFECT_FIELD in value:
        spec = validate_announced_damage_effect(value)
        from ..rules.allocated_damage_riders import allocated_damage_rider_dependencies

        normal = spec.capability_dependencies if isinstance(spec, VariableDamageAllocationSpec) else (ANNOUNCED_DAMAGE_CAPABILITY,)
        return (*normal, *allocated_damage_rider_dependencies(value))
    return (*unpreventability_payload_dependencies(value, coverage=mechanics),
            *damage_death_exile_payload_dependencies(value, coverage=mechanics))


def _zone_choice_payload_dependencies(value):
    from ..rules.fixed_opponent_land_search import opponent_land_search_node_capabilities

    if (search := opponent_land_search_node_capabilities((value,), None, None, ())) is not None:
        if not search:
            raise ValueError("Malformed opponent land search descriptor")
        return search
    from ..rules.colored_permanent_sacrifice import all_colored_sacrifice_payload_dependencies

    if colored := all_colored_sacrifice_payload_dependencies(value):
        return colored
    from ..rules.created_token_fights import created_token_fight_payload_dependencies

    if fights := created_token_fight_payload_dependencies(value):
        return fights
    from ..rules.apnap_library_reveals import library_reveal_round_payload_dependencies

    if library_reveal := library_reveal_round_payload_dependencies(value):
        return library_reveal
    from ..rules.repeated_apnap_payment import is_payment_round, payment_round_payload_dependencies

    if is_payment_round(value):
        return payment_round_payload_dependencies(value)

    from ..rules.opponent_blight import OPPONENT_BLIGHT_CAPABILITY, uses_opponent_blight, validate_opponent_blight_effect

    if uses_opponent_blight(value):
        validate_opponent_blight_effect(value)
        return (OPPONENT_BLIGHT_CAPABILITY,)

    from ..apnap_object_payment import APNAP_OBJECT_PAYMENT_CAPABILITY, apnap_object_payment_dependencies
    from ..rules.opponent_caster_discard_payment import (
        CASTER_DISCARD_PAYMENT_CAPABILITY, uses_caster_discard_payment, validate_caster_discard_payment,
    )
    from ..library_search_model import counted_search_bound_dependencies
    from ..public_zone_moves import own_graveyard_type_return_dependencies
    from ..resolution_characteristic_model import chosen_creature_type_result_dependencies
    from ..semantic_runtime.chosen_characteristics import chosen_source_counter_anthem_dependencies
    from ..reveal_until_library_selection_model import reveal_until_selection_payload_dependencies
    from ..variable_library_selection_model import variable_library_selection_payload_dependencies

    if uses_caster_discard_payment(value):
        validate_caster_discard_payment(value)
        payment = APNAP_OBJECT_PAYMENT_CAPABILITY, CASTER_DISCARD_PAYMENT_CAPABILITY
    else:
        payment = apnap_object_payment_dependencies(value)
    return (*payment,
            *own_graveyard_type_return_dependencies(value),
            *chosen_creature_type_result_dependencies(value),
            *chosen_source_counter_anthem_dependencies(value),
            *counted_search_bound_dependencies(value),
            *variable_library_selection_payload_dependencies(value),
            *reveal_until_selection_payload_dependencies(value))


def _affected_quantity_payload_dependencies(
    value: Mapping[str, Any], *, mechanics: tuple[str, ...],
) -> tuple[str, ...] | None:
    from ..fixed_token_production import (
        INVESTIGATE_CAPABILITY_ID, SEQUENTIAL_INVESTIGATE_OPERATION, sequential_investigate_count,
    )
    if value.get("op") == SEQUENTIAL_INVESTIGATE_OPERATION:
        count = sequential_investigate_count(value)
        return (INVESTIGATE_CAPABILITY_ID, *typed_result_amount_runtime_dependencies(count, mechanics=mechanics))
    from ..rules.blight_model import BLIGHT_CAPABILITY, BLIGHT_OPERATION, fixed_blight_amount
    if value.get("op") == BLIGHT_OPERATION:
        fixed_blight_amount(value)
        return (BLIGHT_CAPABILITY,)
    from ..rules.endure_model import ENDURE_OPERATION
    if value.get("op") == ENDURE_OPERATION:
        from ..rules.endure_shapes import endure_payload_dependencies

        return endure_payload_dependencies(value)
    if value == {"op": "shuffle_graveyard_bottom_random", "players": "$targets"}:
        # The reviewed legacy graveyard shuffle already owns its optional target group.
        return ()
    if value.get("players") == "$targets":
        from ..rules.any_number_target_shapes import selected_player_payload_dependencies
        return selected_player_payload_dependencies(value)
    if (value.get("op") == "choose_cards_apnap" and value.get("zone") == "hand"
            and value.get("then") == "exile" and value.get("predicate") is not None):
        from ..rules.affected_player_discard_capability_shapes import fixed_hand_exile_payload_dependencies
        return fixed_hand_exile_payload_dependencies(value)
    from ..library_order_model import is_affected_hand_top_choice
    if is_affected_hand_top_choice(value):
        from ..rules.affected_player_discard_capability_shapes import fixed_hand_top_apnap_payload_dependencies
        return fixed_hand_top_apnap_payload_dependencies(value)
    if value.get("op") == "draw" and isinstance(value.get("count"), Mapping):
        from ..rules.fractional_player_result_shapes import half_library_draw_payload_dependencies
        from ..rules.nonhand_cast_draw import nonhand_cast_draw_payload_dependencies

        return (
            half_library_draw_payload_dependencies(value)
            or nonhand_cast_draw_payload_dependencies(value)
            or None
        )
    if value.get("op") == "mill" and isinstance(value.get("count"), Mapping):
        from ..rules.mill_capability_shapes import (
            half_mill_payload_dependencies, opponent_hand_mill_payload_dependencies,
            selected_graveyard_mill_payload_dependencies,
        )
        return (
            opponent_hand_mill_payload_dependencies(value)
            or selected_graveyard_mill_payload_dependencies(value)
            or half_mill_payload_dependencies(value)
            or None
        )
    return None


def _scalar_amount_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    from ..cast_event_amounts import CAST_MANA_VALUE_CAPABILITY
    from ..query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
    from ..reflexive_trigger_model import SELECTED_REFLEXIVE_SACRIFICE_CAPABILITY
    from ..scalar_effect_amount_model import (
        PAID_SACRIFICE_MANA_VALUE_CAPABILITY, PAID_SACRIFICE_STAT_CAPABILITY,
        SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec,
    )

    spec = ScalarEffectAmountSpec.from_dict(value)
    from ..activation_paid_characteristic_model import ACTIVATION_PAID_STAT_CAPABILITY
    origin_capabilities = {
        ScalarAmountOrigin.REFLEXIVE_PAID_CREATURE: SELECTED_REFLEXIVE_SACRIFICE_CAPABILITY,
        ScalarAmountOrigin.PAID_SACRIFICE_CREATURE: PAID_SACRIFICE_STAT_CAPABILITY,
        ScalarAmountOrigin.PAID_ACTIVATION_CREATURE: ACTIVATION_PAID_STAT_CAPABILITY,
        ScalarAmountOrigin.PAID_SACRIFICE_MANA_VALUE: PAID_SACRIFICE_MANA_VALUE_CAPABILITY,
        ScalarAmountOrigin.CAST_SPELL_MANA_VALUE: CAST_MANA_VALUE_CAPABILITY,
    }
    required = {SCALAR_AMOUNT_CAPABILITY, *spec.referenced_quantity_capabilities}
    if capability := origin_capabilities.get(spec.origin):
        required.add(capability)
    if spec.binding_id is not None:
        required.add(DECLARED_AMOUNT_CAPABILITY)
    return tuple(sorted(required))


def _token_creation_payload_dependencies(value, mechanics):

    from ..rules.token_mill_repeat import TOKEN_MILL_REPEAT_OPERATION, TokenMillRepeatSpec
    if value.get("op") == TOKEN_MILL_REPEAT_OPERATION:
        return TokenMillRepeatSpec.from_effect(value).capability_dependencies
    """Collect creation-specific counter, attachment, incubate and definition authority."""
    from ..created_token_counter_model import created_token_counter_payload_dependencies
    from ..rules.attachment_actions import created_token_attachment_payload_dependencies
    from ..incubate_model import incubate_payload_dependencies
    from ..rules.token_creation_capability_shapes import token_definition_payload_dependencies
    return tuple(sorted({cap for owners in (
        created_token_counter_payload_dependencies(value),
        created_token_attachment_payload_dependencies(value),
        incubate_payload_dependencies(value),
        token_definition_payload_dependencies(value,mechanics),
    ) for cap in owners}))


def _player_query_amount_runtime_dependencies(value):
    """Delegate closed player-bound values before walking their inner amounts."""
    from ..rules.current_life_effect_amounts import current_life_value_dependencies
    from ..rules.turn_life_loss_recovery import turn_life_loss_value_dependencies
    from ..rules.per_player_query_life import per_player_query_life_value_dependencies
    from ..rules.per_player_query_damage import per_player_query_damage_value_dependencies
    from ..rules.per_player_life_damage import per_player_life_damage_value_dependencies
    from ..rules.target_player_query_amounts import target_player_query_value_dependencies
    for resolver in (current_life_value_dependencies,turn_life_loss_value_dependencies,per_player_query_life_value_dependencies,per_player_query_damage_value_dependencies,per_player_life_damage_value_dependencies,target_player_query_value_dependencies):
        required=resolver(value)
        if required:return required
    return ()


def _fixed_alternative_price_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    from ..public_alternative_costs import (
        battlefield_creature_price_payload_dependencies,
        creature_damage_price_payload_dependencies,
        life_and_blue_hand_exile_price_payload_dependencies,
        live_attacking_price_payload_dependencies, opponent_history_price_payload_dependencies,
        white_and_four_flying_taps_payload_dependencies,
    )
    from ..rules.conditional_free_cast_shapes import conditional_free_cast_capabilities

    return (
        *conditional_free_cast_capabilities(value),
        *opponent_history_price_payload_dependencies(value),
        *live_attacking_price_payload_dependencies(value),
        *battlefield_creature_price_payload_dependencies(value),
        *creature_damage_price_payload_dependencies(value),
        *life_and_blue_hand_exile_price_payload_dependencies(value),
        *white_and_four_flying_taps_payload_dependencies(value),
    )


_descriptor_requirements: ContextVar[dict[tuple[bytes, tuple[str, ...]], tuple[str, ...]] | None] = ContextVar(
    "descriptor_requirements", default=None,
)


@contextmanager
def descriptor_requirement_snapshot():
    """Share exact successful descriptor checks during one synchronous rules load."""
    if _descriptor_requirements.get() is not None:
        yield
        return
    token = _descriptor_requirements.set({})
    try:
        yield
    finally:
        _descriptor_requirements.reset(token)


def typed_result_amount_runtime_dependencies(value: Any, *, mechanics: tuple[str, ...] = ()) -> tuple[str, ...]:
    """Decode persisted public/scalar amounts without trusting annotations."""
    cache = _descriptor_requirements.get()
    if cache is None or type(value) not in (dict, list, tuple):
        return _scan_typed_result_amount(value, mechanics=mechanics)
    try:
        key = marshal.dumps(value, 2), mechanics
        known = cache.get(key)
    except (TypeError, ValueError):
        return _scan_typed_result_amount(value, mechanics=mechanics)
    if known is not None:
        return known
    result = _scan_typed_result_amount(value, mechanics=mechanics)
    if len(cache) < 4096 and len(key[0]) <= 16 * 1024:
        cache[key] = result
    return result


def _scan_typed_result_amount(value: Any, *, mechanics: tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(value, Mapping):
        return _scan_typed_result_mapping(value, mechanics=mechanics)
    if isinstance(value, (list, tuple)):
        return tuple(sorted({cap for child in value for cap in typed_result_amount_runtime_dependencies(child,mechanics=mechanics)}))
    return ()


def _scan_typed_result_mapping(value: Mapping, *, mechanics: tuple[str, ...]) -> tuple[str, ...]:
    from ..rules.announced_x_draw_replacement import announced_x_draw_replacement_payload_dependencies
    if announced_draw := announced_x_draw_replacement_payload_dependencies(value):
        return announced_draw
    from ..rules.announced_x_token_threshold import announced_x_token_threshold_payload_dependencies
    if announced_tokens := announced_x_token_threshold_payload_dependencies(value):
        return announced_tokens
    from ..rules.optional_draw_discard import source_shared_type_draw_discard_dependencies
    if shared_source := source_shared_type_draw_discard_dependencies(value):
        return shared_source
    affected_quantity = _affected_quantity_payload_dependencies(value, mechanics=mechanics)
    if player_query := _player_query_amount_runtime_dependencies(value):return player_query
    if affected_quantity is not None:
        return affected_quantity
    from ..entry_x_amount_model import entry_x_amount_dependencies
    if value.get('kind')=='source_entry_x_amount':return entry_x_amount_dependencies(value)
    from ..rules.graveyard_self_return import graveyard_self_return_dependencies
    returned=graveyard_self_return_dependencies(value)
    if returned:return returned
    if destruction_result := _destruction_regeneration_payload_dependencies(value):
        return destruction_result
    action_result = _owned_operation_payload_dependencies(value)
    if action_result:
        return action_result
    from ..alternative_discard_model import alternative_discard_runtime_dependencies
    alternative=alternative_discard_runtime_dependencies(value)
    if alternative:return tuple(sorted({*alternative,*(cap for child in value.values()
        for cap in typed_result_amount_runtime_dependencies(child,mechanics=mechanics))}))
    if value.get('op') == 'creature_power_damage':
        from ..creature_power_damage_model import creature_power_damage_runtime_dependencies
        if power_damage := creature_power_damage_runtime_dependencies(value):
            return power_damage
    if value.get('op') == 'apply_if_public_condition' and value.get('schema_version') == 12:
        from ..declared_cost_conditions import validate_declared_cost_instruction
        from ..declared_cast_cost_model import DECLARED_CAST_COST_CAPABILITY
        validate_declared_cost_instruction(value)
        return tuple(sorted({DECLARED_CAST_COST_CAPABILITY, 'resolution.effect.public_condition',
            *(cap for child in value.values() for cap in typed_result_amount_runtime_dependencies(child, mechanics=mechanics))}))
    from ..discard_result_model import DISCARD_RESULT_OPERATION, DISCARD_RESULT_CAPABILITY, validate_discard_draw
    if value.get('op') == DISCARD_RESULT_OPERATION:
        validate_discard_draw(value)
        return (DISCARD_RESULT_CAPABILITY,)
    from ..rules.untargeted_untap_shapes import untargeted_untap_payload_dependencies
    untap = untargeted_untap_payload_dependencies(value)
    if untap:return untap
    from ..rules.library_order_shapes import library_order_payload_dependencies
    library_order=library_order_payload_dependencies(value)
    if library_order:return library_order
    from ..public_history_query_model import public_history_query_dependencies
    from ..spell_history_ordinal_model import qualified_spell_ordinal_dependencies,QUALIFIED_SPELL_ORDINAL_FIELD
    from ..public_history_query_model import TOKEN_CREATION_FACT
    history = public_history_query_dependencies(value) if (
        'history_query' in value or value.get('kind') in {'history_count_at_least', 'history_count_at_most'}
        or value.get('fact') == TOKEN_CREATION_FACT
    ) else ()
    if value.get('field')==QUALIFIED_SPELL_ORDINAL_FIELD:history=(*history,*qualified_spell_ordinal_dependencies(value))
    from ..rules.x_cost_spell_history import X_COST_SPELL_NUMBER_CONTEXT, first_x_cost_trigger_dependencies
    if value.get('field') == X_COST_SPELL_NUMBER_CONTEXT:
        history = (*history, *first_x_cost_trigger_dependencies(value))
    if history:
        return tuple(sorted({*history,*(cap for child in value.values() for cap in typed_result_amount_runtime_dependencies(child,mechanics=mechanics))}))
    from ..rules.modal_node_capabilities import modal_schema_runtime_dependencies
    from ..pawprint_modes import PAWPRINT_MECHANIC
    modal = modal_schema_runtime_dependencies(value, allow_pawprint_draw=PAWPRINT_MECHANIC in mechanics)
    if modal:
        return tuple(sorted({*modal,*(cap for child in value.values() for cap in typed_result_amount_runtime_dependencies(child,mechanics=mechanics))}))
    from ..rules.all_kind_counter_shapes import all_kind_counter_payload_dependencies
    all_kinds=all_kind_counter_payload_dependencies(value)
    if all_kinds:
        return tuple(sorted({*all_kinds,*(cap for child in value.values() for cap in typed_result_amount_runtime_dependencies(child,mechanics=mechanics))}))
    from ..rules.counter_target_set_shapes import quantified_counter_payload_dependencies
    counter_targets=quantified_counter_payload_dependencies(value)
    if counter_targets:
        return tuple(sorted({*counter_targets,*(cap for child in value.values() for cap in typed_result_amount_runtime_dependencies(child,mechanics=mechanics))}))
    from ..target_count_cost_model import TARGET_COUNT_COST_HANDLER, TARGET_COUNT_COST_CAPABILITY, FixedManaPerTargetCostSpec
    if value.get('handler_id') == TARGET_COUNT_COST_HANDLER:
        FixedManaPerTargetCostSpec.from_dict(value['target_cost'])
        return (TARGET_COUNT_COST_CAPABILITY,)
    from ..target_cardinality import SELECTED_TARGET_COUNT_KIND, ANY_NUMBER_TARGET_CAPABILITY, validate_selected_target_count
    if value.get('kind') == SELECTED_TARGET_COUNT_KIND:
        validate_selected_target_count(value)
        return (ANY_NUMBER_TARGET_CAPABILITY,)
    from ..static_player_restriction_model import static_player_restriction_capabilities
    own = static_player_restriction_capabilities(value) if 'player_restriction' in value else ()
    from ..life_gain_permission import life_gain_prohibition_payload_dependencies
    own = (*own,*life_gain_prohibition_payload_dependencies(value,coverage=mechanics))
    own = (*own, *_counter_payload_dependencies(value, mechanics))
    own = (*own, *_damage_payload_dependencies(value, mechanics))
    if value.get('kind') == 'legend_rule_exemption':
        from ..legend_rule_model import legend_rule_payload_dependencies
        own = (*own, *legend_rule_payload_dependencies(value))
    from ..rules.casting_additional_cost_groups import selected_zone_cost_payload_dependencies
    own = (*own, *selected_zone_cost_payload_dependencies(value))
    from ..fixed_effect_payment import fixed_payment_payload_dependencies
    own = (*own, *fixed_payment_payload_dependencies(value))
    from ..resolution_mana_model import resolution_mana_choice_dependencies
    own = (*own, *resolution_mana_choice_dependencies(value))
    from ..rules.commander_keyword_grants import commander_permanent_query_dependencies
    own = (*own, *commander_permanent_query_dependencies(value))
    own = (*own, *_token_creation_payload_dependencies(value,mechanics))
    from ..discover_model import discover_payload_dependencies
    own = (*own,*discover_payload_dependencies(value))
    own = (*own, *_zone_choice_payload_dependencies(value))
    from ..library_battlefield_model import library_battlefield_payload_dependencies
    own = (*own,*library_battlefield_payload_dependencies(value))
    from ..public_zone_quantity_model import public_zone_quantity_dependencies
    own = (*own, *public_zone_quantity_dependencies(value))
    from ..prevention_recipient_sets import prevention_recipient_set_dependencies
    own = (*own, *prevention_recipient_set_dependencies(value))
    from ..attached_prevention_model import attached_prevention_dependencies
    own = (*own, *attached_prevention_dependencies(value))
    from ..attachment_references import attachment_information_payload_dependencies
    own = (*own, *attachment_information_payload_dependencies(value))
    from ..ability_source_information import ability_source_filter_dependencies
    own = (*own, *ability_source_filter_dependencies(value))
    from ..designation_prevention import designation_predicate_dependencies
    own = (*own, *designation_predicate_dependencies(value))
    from ..rules.attacking_token_results import attacking_token_payload_dependencies
    own = (*own, *attacking_token_payload_dependencies(value))
    from ..rules.created_token_cleanup_shapes import created_token_cleanup_payload_dependencies
    own = (*own, *created_token_cleanup_payload_dependencies(value))
    from ..source_prevention import source_prevention_dependencies
    from ..rules.target_controller_prevention import targeted_controller_prevention_dependencies
    own=(*own,*targeted_controller_prevention_dependencies(value))
    own = (*own, *source_prevention_dependencies(value))
    from ..conditional_recipient_model import conditional_recipient_capabilities
    own = (*own, *conditional_recipient_capabilities(value))
    from ..public_zone_condition_model import public_zone_condition_capabilities
    own = (*own, *public_zone_condition_capabilities(value))
    from ..untap_step import conditional_untap_scope_dependencies
    own = (*own, *conditional_untap_scope_dependencies(value))
    own = (*own, *_fixed_alternative_price_dependencies(value))
    from ..semantic_runtime.quantified_anthems import (
        dual_zone_subtype_anthem_dependencies, recipient_attack_anthem_dependencies,
    )

    own = (*own, *recipient_attack_anthem_dependencies(value), *dual_zone_subtype_anthem_dependencies(value))
    from ..land_entry_condition_model import land_entry_condition_capabilities
    own = (*own, *land_entry_condition_capabilities(value))
    from ..nonmana_kicker import NONMANA_KICKER_HANDLER,FixedNonmanaKickerSpec,nonmana_kicker_dependencies
    if value.get('handler_id')==NONMANA_KICKER_HANDLER:
        own=(*own,*nonmana_kicker_dependencies(FixedNonmanaKickerSpec.from_dict(value['kicker'])))
    if value.get('kind') == 'public_quantity_mana':
        from ..public_quantity_mana_model import PublicQuantityManaOutput
        return PublicQuantityManaOutput.from_dict(value).capability_dependencies
    from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_KIND, public_query_amount_runtime_dependencies
    if value.get('kind') == PUBLIC_QUERY_AMOUNT_KIND:
        return tuple(sorted({*own, *public_query_amount_runtime_dependencies(value)}))
    if value.get('kind') == 'scalar_effect_amount':
        return _scalar_amount_payload_dependencies(value)
    return tuple(sorted({*own, *(cap for child in value.values() for cap in typed_result_amount_runtime_dependencies(child,mechanics=mechanics))}))
