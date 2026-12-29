"""Effect-mapping, subject-value, and wrapped-effect resolution helpers."""

from __future__ import annotations

from typing import Any, Mapping

from ..affected_permanents import KICKED_ENTRY_DESTRUCTION_FIELD
from ..cast_origin_replacement import CAST_REPLACEMENT_VERSIONS
from ..graveyard_exile_token_model import GRAVEYARD_EXILE_TOKEN_OPERATION
from ..library_bottom_result_model import LIBRARY_BOTTOM_RESULT_OPERATION
from ..rules.graveyard_exile_type_outcomes import GRAVEYARD_EXILE_TYPE_OUTCOME_OPERATION
from ..rules.revealed_library_top import REVEAL_TOP_OPERATION
from ..scalar_effect_amount_model import SCALAR_AMOUNT_KIND
from .context import SemanticNodeError
from .value_effect_handlers import (
    _bind_condition_cast_fact,
    _bind_conditional_exile_token,
    _bind_target_damage,
    _resolve_counted_source_result,
    _resolve_deferred_effect_mapping,
    _resolve_event_fact_mapping,
    _resolve_fixed_object_action,
    _resolve_kicked_entry_destruction,
    _resolve_landfall_plains_return,
    _resolve_library_bottom_result,
    _resolve_shared_entry_return,
    _resolve_stack_counter_followup,
    _resolve_token_copy_creation,
)


_UNHANDLED = object()


def _resolve_effect_mapping_head(host, value, item):
    from . import values as _values
    from ..rules.relative_exile_protection import FIELD as RELATIVE_EXILE_FIELD, bind_relative_exile_protection

    if RELATIVE_EXILE_FIELD in value:
        return bind_relative_exile_protection(host, item, value)
    from ..rules.cycling_activation_x import TOKEN_FIELD, bind_cycling_x_token

    from ..rules.depleted_pilot_tokens import FIELD as DEPLETED_PILOT_FIELD, bind_depleted_pilot_tokens

    if DEPLETED_PILOT_FIELD in value:
        try:
            return bind_depleted_pilot_tokens(host, item, value)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.replacing_linked_exile import FIELD as REPLACING_EXILE_FIELD, bind_prior_exiles

    from ..rules.linked_power_toughness_exile import FIELD as LINKED_CHARACTERISTIC_EXILE, bind_effect as bind_linked_characteristic_exile

    if LINKED_CHARACTERISTIC_EXILE in value:
        return bind_linked_characteristic_exile(host, item, value,
            resolve_target=lambda target: _values.resolve_semantic_value(host, target, item))
    if value.get(REPLACING_EXILE_FIELD) == "return_prior":
        return bind_prior_exiles(host, item, value)
    if value.get(REPLACING_EXILE_FIELD) == "retain":
        target = _values.resolve_semantic_value(host, value["card"], item)
        if target is None:
            return None
        return {**value, "card": target}
    if TOKEN_FIELD in value:
        try:
            return bind_cycling_x_token(host, item, value)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if (bound := _resolve_event_fact_mapping(host, value, item)) is not None:
        return bound
    from ..rules.controlled_return import uses_shared_entry_return
    from ..rules.landfall_plains_return import uses_landfall_return

    if uses_landfall_return(value):
        return _resolve_landfall_plains_return(host, value, item)
    if uses_shared_entry_return(value):
        return _resolve_shared_entry_return(host, value, item)
    if (bound := _resolve_counted_source_result(host, value, item)) is not None:
        return bound
    if KICKED_ENTRY_DESTRUCTION_FIELD in value:
        return _resolve_kicked_entry_destruction(host, value, item)
    if value.get("op") == LIBRARY_BOTTOM_RESULT_OPERATION:
        return _resolve_library_bottom_result(host, value, item)
    if value.get("op") == "look_top_shared_type_reveal":
        from ..rules.shared_type_library_model import SharedTypeLibraryResult
        try:
            SharedTypeLibraryResult.from_dict(value["result"])
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return {**value, "player": _values.resolve_semantic_value(host, value["player"], item)}
    from ..token_copy_recipes import ENCHANTED_ARTIFACT_COPY_VERSION

    if (value.get("op") == "create_token" and isinstance(value.get("copy_spec"), Mapping)
            and value["copy_spec"].get("schema_version") in {3, 4, 5, 7, ENCHANTED_ARTIFACT_COPY_VERSION}):
        return _resolve_token_copy_creation(host, value, item)
    from ..colored_hand_reveal_model import REVEAL_RESULT_KIND, ColoredRevealResult
    if value.get('kind')==REVEAL_RESULT_KIND:
        try:ColoredRevealResult.from_dict(value)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
        return dict(value)
    if value.get('op') == 'search' and value.get('schema_version') == 8:
        from ..library_search_model import QueryBoundLibrarySearchSpec
        try:
            retained = {key: child for key, child in value.items()
                        if key not in {"_search_completion", "_replacement_selections"}}
            QueryBoundLibrarySearchSpec.from_effect(retained, allow_resolved=True)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return dict(value)
    if value.get("op") in {"resolve_stack_counter_followup", "resolve_stack_counter_name_scan"}:
        return _resolve_stack_counter_followup(host, value, item)
    return _UNHANDLED


def _resolve_effect_mapping(host, value, item):
    handled = _resolve_effect_mapping_head(host, value, item)
    if handled is not _UNHANDLED:
        return handled
    from . import values as _values
    if value.get('op') == 'counter_unless_pay' and value.get('schema_version') == 6:
        from ..rules.stack_controller_payment_cost import bind_target_announcement_payment

        try:
            return bind_target_announcement_payment(
                host, value, item=item, resolve=lambda operand: _values.resolve_semantic_value(host, operand, item),
            )
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value.get('op') == 'counter_unless_pay' and value.get('schema_version') == 3:
        from ..rules.stack_controller_payment_cost import bind_stack_controller_quantity_payment

        try:
            return bind_stack_controller_quantity_payment(
                host, value, resolve=lambda operand: _values.resolve_semantic_value(host, operand, item),
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.optional_whole_hand_redraw import bind_target_damage_redraw, is_target_damage_redraw

    if is_target_damage_redraw(value) and "target" in value:
        try:
            return bind_target_damage_redraw(host, value, item,
                                              resolve_target=lambda operand: _values.resolve_semantic_value(host, operand, item))
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value.get('op') == 'counter_unless_pay' and value.get('schema_version') == 5:
        if _values.resolve_semantic_value(host, value['stack'], item) is None:
            return {**value, 'stack': None}
    if value.get('op') == 'resolve_fixed_object_action' and value.get('schema_version') in {3, 4}:
        return _resolve_fixed_object_action(host, value, item)
    if value.get('op') == 'reanimate' and ('attachment_return' in value or value.get('schema_version') == 7):
        from ..attachment_source_return import bind_attachment_source_return
        try:return bind_attachment_source_return(value, item)
        except (TypeError, ValueError, KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
    if value.get('op')=='schedule_fixed_object_action':
        from ..delayed_object_actions import bind_delayed_object_instruction
        try:return bind_delayed_object_instruction(host,value,item)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
    from ..rules.destroyed_creature_copy import COMMITTED_DEATH_COPY_FIELD

    if value.get("op") == "create_token" and COMMITTED_DEATH_COPY_FIELD in value:
        return dict(value)
    from ..rules.island_toughness_return import FIELD as ISLAND_TOUGHNESS, bind as bind_island_toughness

    if ISLAND_TOUGHNESS in value:
        try:
            return bind_island_toughness(host, value, item,
                                         resolve_source=lambda operand: _values.resolve_semantic_value(host, operand, item))
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.hand_size_power_exile import FIELD as HAND_SIZE_POWER_EXILE, bind as bind_hand_size_power_exile

    if HAND_SIZE_POWER_EXILE in value:
        try:
            return bind_hand_size_power_exile(host, value, item,
                                              resolve_source=lambda operand: _values.resolve_semantic_value(host, operand, item))
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    result_operations = (GRAVEYARD_EXILE_TOKEN_OPERATION, GRAVEYARD_EXILE_TYPE_OUTCOME_OPERATION)
    deferred_field = 'result' if value.get('op') in result_operations else 'followup'
    if deferred_field in value and value.get('op') in (
        'destroy', 'destroy_targets', 'destroy_all', 'mill', 'move_public_zone_set', REVEAL_TOP_OPERATION, *result_operations,
    ):
        return _resolve_deferred_effect_mapping(host, value, item, deferred_field)
    if value.get('op') == 'exile_creatures_then_power_tokens':
        from ..rules.exiled_power import validate
        validate(value)
        return {**value, 'controller': _values.resolve_semantic_value(host, value['controller'], item),
                'source': _values.resolve_semantic_value(host, value['source'], item),
                'token': _values.resolve_semantic_value(host, value['token'], item)}
    if value.get('op')=='create_token_then_counters':
        from ..created_token_counter_model import validate_created_token_counter
        try:validate_created_token_counter(value)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
        raw_amount = value['amount']
        amount = (
            _values.resolve_semantic_value(host, raw_amount, item)
            if isinstance(raw_amount, Mapping)
            and raw_amount.get('kind') == SCALAR_AMOUNT_KIND
            else raw_amount
        )
        return {**value,'controller':_values.resolve_semantic_value(host,value['controller'],item),
            'source':_values.resolve_semantic_value(host,value['source'],item),
            'token':_values.resolve_semantic_value(host,value['token'],item),
            'amount':amount}
    if value.get("op") == "apply_if_public_condition" and value.get("schema_version") in {10, 11, 73, *CAST_REPLACEMENT_VERSIONS}:
        value = _bind_condition_cast_fact(host, value, item)
        if value["schema_version"] in {10, 11}:
            return value
    return _resolve_effect_subject_values(host, value, item)


def _resolve_effect_subject_values(host, value, item):
    from . import values as _values
    from ..rules.stack_damage_sources import bind_source_relative_damage, bound_stack_damage_source
    from ..rules.damage_capability_shapes import SOURCE_RELATIVE_DAMAGE_VERSION_FIELD
    from ..rules.random_opponent_damage import RANDOM_OPPONENT_DAMAGE_FIELD, bind_random_opponent_damage
    from ..rules.combat_player_creature_damage import (
        uses_combat_player_creature_damage, validate_combat_player_creature_damage_occurrence,
    )
    from .direct_target_fields import bound_graveyard_return_target_snapshot
    try:
        if SOURCE_RELATIVE_DAMAGE_VERSION_FIELD in value:
            value = bind_source_relative_damage(host, value, item, resolve=lambda operand: _values.resolve_semantic_value(host, operand, item))
        value = _bind_target_damage(host, value, item)
        if uses_combat_player_creature_damage(value):
            validate_combat_player_creature_damage_occurrence(host, value, item)
        if RANDOM_OPPONENT_DAMAGE_FIELD in value:
            value = bind_random_opponent_damage(host, value, item)
        missing = _values.bound_mutation_target_overrides(host, value, item,
            lambda reference: _values.resolve_semantic_value(host, reference, item))
        if missing:
            return {**value, **missing}
        value = {**value, **bound_stack_damage_source(host, value, item),
            **bound_graveyard_return_target_snapshot(value, item,
                lambda reference: _values.resolve_semantic_value(host, reference, item))}
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    source_exclusion = (
        value.get("op") == "choose_cards_apnap"
        and value.get("then") in {"return_owner_hand", "sacrifice"}
        and value.get("exclude_ref") == "$source.zone_object"
    )
    if source_exclusion:
        source_id = item.source_object_id
        source_incarnation = item.context.get("source_logical_object_id")
        if (
            type(source_id) is not str
            or not source_id
            or type(source_incarnation) is not str
            or not source_incarnation
        ):
            raise SemanticNodeError("Source exclusion requires the triggering source incarnation")
    from ..fixed_dual_damage_model import FIXED_DUAL_DAMAGE_FIELD

    # _bind_target_damage has already validated and allocated these shares.
    # The damaged-object tag is part of the contract even after that creature dies.
    resolved = {
        key: child if key == FIXED_DUAL_DAMAGE_FIELD and value.get("op") == "damage_fixed_set"
        else _values.resolve_semantic_value(host, child, item)
        for key, child in value.items()
    }
    if value.get("op") == "linked_exile_return" and value.get("phase") == "exile" and isinstance(value.get("cards"), (list, tuple)):
        from ..pawprint_modes import REPEATABLE_MODE_SELECTION_FIELD

        schema = item.context.get("target_schema_override") or {}
        if schema.get(REPEATABLE_MODE_SELECTION_FIELD) is True:
            from ..native_rules import native
            from ..selection.target_query import target_identity_matches_snapshot

            try:
                resolved["cards"] = native.native_repeatable_blink_current_targets(
                    host, item.context.get("target_snapshots"), resolved["cards"], target_identity_matches_snapshot,
                )
            except (TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
    if source_exclusion and resolved["exclude_ref"] is None:
        del resolved["exclude_ref"]
    if value.get('op')=='damage':
        from ..rules.referenced_damage_shapes import referenced_damage_kind
        try:
            kind=referenced_damage_kind(value.get('target'))
            if kind is not None:
                target=resolved.get('target')
                if target is None:resolved['amount']=0
                elif kind!='controller':
                    card=next((c for c in host.state.cards.values() if c.ref==target),None)
                    if card is None:resolved['amount']=0
                    else:
                        types=host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))[0]
                        if not types.intersection({'creature','planeswalker','battle'}):resolved['amount']=0
        except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    return resolved


def _resolve_wrapped_effect(host, value, item):
    from . import values as _values
    from ..rules.cast_name_graveyard_returns import bind_cast_name_graveyard_return

    try:
        value = bind_cast_name_graveyard_return(host, value, item)
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    if value.get("op") == "place_counters":
        from ..counter_keyword_abilities import bind_scavenge_amount

        try:
            value = bind_scavenge_amount(host, item, value)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if value.get("op") == "place_counters_on_targets":
        from ..announced_counter_allocation import bind_announced_counter_allocation
        from ..rules.counter_target_set_shapes import bind_paid_white_entry_target_amount, bind_split_two_counter_allocation

        try:
            value = bind_paid_white_entry_target_amount(value, item)
            value = bind_split_two_counter_allocation(value, item)
            value = bind_announced_counter_allocation(value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.entrant_power_branch import bind_entrant_power_branch, uses_entrant_power_branch

    if uses_entrant_power_branch(value):
        try:
            return bind_entrant_power_branch(
                host, value, item, resolve=lambda operand: _values.resolve_semantic_value(host, operand, item),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.loyalty_damage import (
        LOYALTY_X_DAMAGE_FIELD,
        LOYALTY_X_DEATH_EXILE_FIELD,
        bind_loyalty_x_death_exile_damage,
        bind_loyalty_x_target_damage,
    )

    from ..rules.announced_three_target_damage import FIELD as SPELL_X_TARGET_FIELD, bind_spell_x_target_damage
    from ..rules.multikicker_target_shapes import RESULT_FIELD, bind_result as bind_multikicker_target_result

    if RESULT_FIELD in value:
        try:
            value = bind_multikicker_target_result(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if SPELL_X_TARGET_FIELD in value:
        try:
            value = bind_spell_x_target_damage(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if LOYALTY_X_DEATH_EXILE_FIELD in value:
        try:
            value = bind_loyalty_x_death_exile_damage(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if LOYALTY_X_DAMAGE_FIELD in value:
        try:
            value = bind_loyalty_x_target_damage(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.loyalty_land_animation import check_loyalty_land_animation_target, uses_loyalty_land_animation

    if uses_loyalty_land_animation(value):
        return check_loyalty_land_animation_target(host, item, value)
    token = _bind_conditional_exile_token(value, item)
    return token if token is not None else _resolve_effect_mapping(host, value, item)

