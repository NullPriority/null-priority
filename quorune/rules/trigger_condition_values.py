"""Read event-specific trigger condition values without dispatching or creating triggers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..errors import GameRuleError
from ..evolve import EVOLVE_EVENT_CONDITION_FIELD
from ..increment_model import CONDITION_FIELD as INCREMENT_CONDITION_FIELD
from ..model import CardInstance
from ..renown import RENOWN_EVENT_CONDITION_FIELD, RenownError, renown_condition_holds
from .evolve_entrant import evolve_event_condition_holds
from .increment_condition import current_increment_condition
from .opposing_end_step_advantage import OCCURRENCE_FIELDS, event_count_advantage_value


EQUIPPED_PLAYER_OR_BATTLE_COMBAT_VARIANT = "equipped_creature_combat_damage_a_player_or_battle"
_EQUIPPED_PLAYER_OR_BATTLE_COMBAT_FIELD = "equipped_combat_damage_to_player_or_battle"


def equipped_player_or_battle_combat_condition():
    return {"field": _EQUIPPED_PLAYER_OR_BATTLE_COMBAT_FIELD, "op": "eq", "value": True}


def _equipped_player_or_battle_combat_holds(host, condition, source, context):
    from ..attachments import attached_object_identity
    from ..characteristic_evaluation import type_parts

    if dict(condition) != equipped_player_or_battle_combat_condition() or condition.get("value") is not True:
        raise GameRuleError("Equipped combat damage requires its closed player-or-battle condition")
    source_types = context.get("source_types")
    amount = context.get("amount")
    if (context.get("combat") is not True or type(amount) is not int or amount <= 0
            or context.get("source_zone") != "battlefield"
            or not isinstance(source_types, (tuple, list)) or "creature" not in source_types):
        return False
    kind = context.get("target_kind")
    target_types = context.get("target_types")
    if kind != "player" and (kind != "permanent" or not isinstance(target_types, (tuple, list))
                             or "battle" not in target_types):
        return False
    dealer = attached_object_identity(host.state.cards, source)
    if (dealer is None or dealer.object_id != context.get("source_object_id")
            or dealer.logical_object_id != context.get("source_logical_object_id")
            or host.state.cards[dealer.object_id].ref != context.get("source")):
        return False
    _, subtypes, _ = type_parts(str(host._effective_card_data(source).get("type_line") or ""))
    return "equipment" in subtypes


def _keyword_intervening_condition_actual(
    host,
    field: str,
    *,
    source: CardInstance,
    context: Mapping[str, Any],
) -> bool:
    """Evaluate typed keyword conditions outside the generic dispatcher."""
    if field==INCREMENT_CONDITION_FIELD:
        try:return current_increment_condition(host,source,context)
        except ValueError as exc:raise GameRuleError(str(exc)) from exc
    from ..soulbond_model import SOULBOND_SELF_CONDITION, SOULBOND_OTHER_CONDITION
    if field in {SOULBOND_SELF_CONDITION, SOULBOND_OTHER_CONDITION}:
        from ..soulbond_state import intervening_pair_available
        return intervening_pair_available(host, source, context, other_entry=field == SOULBOND_OTHER_CONDITION)

    if field == RENOWN_EVENT_CONDITION_FIELD:
        try:
            return renown_condition_holds(source, context)
        except RenownError as exc:
            raise GameRuleError(str(exc)) from exc
    if field != EVOLVE_EVENT_CONDITION_FIELD:
        raise GameRuleError(
            f"Unsupported typed keyword condition field {field!r}"
        )
    return evolve_event_condition_holds(host, source, context)


def _extended_action_condition_actual(host,condition,*,source,context):
    field=condition.get('field')
    if field == _EQUIPPED_PLAYER_OR_BATTLE_COMBAT_FIELD:
        return True, _equipped_player_or_battle_combat_holds(host, condition, source, context)
    from .event_damage_sources import GOADED_ATTACK_FIELD, declared_attacker_is_goaded

    if field == GOADED_ATTACK_FIELD:
        try:
            return True, declared_attacker_is_goaded(host, condition, context)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    from .opponent_off_turn_cast import FIELD as OFF_TURN_CAST_FIELD, committed_off_turn_cast_holds

    if field == OFF_TURN_CAST_FIELD:
        return True, committed_off_turn_cast_holds(host.state, context)
    from ..fixed_counter_movement_model import SOURCE_HAS_COUNTERS
    from ..permanent_designations import INFINITY_SOURCE_FIELD, current_harnessed

    if field == INFINITY_SOURCE_FIELD:
        return True, current_harnessed(source)

    if field == SOURCE_HAS_COUNTERS:
        from ..counter_snapshot import permanent_counter_total

        return True, source.zone == "battlefield" and not source.phased_out and permanent_counter_total(source.counters) > 0
    from ..land_entry_condition_model import (
        ENTRANT_LAND_ADVANTAGE_FIELD, OTHER_LAND_ARRIVAL_FIELD,
        entrant_land_advantage_leaf_is_closed, other_land_arrival_leaf_is_closed,
    )
    from ..block_characteristic_model import BLOCK_CHARACTERISTIC_CONDITION
    from .attack_batches import attack_declaration_condition_actual
    from .entrant_name_absence import ENTRANT_NAME_ABSENCE_FIELD, entrant_name_absence_actual
    from .defended_attack_draw import DEFENDED_ATTACK_DRAW_FIELD, defended_attack_count_actual
    from ..spell_history_ordinal_model import QUALIFIED_SPELL_ORDINAL_FIELD
    from ..entry_designations import LINKED_OPPONENT_UPKEEP_FIELD, LINKED_PLAYER_CAST_FIELD
    from .cast_target_copy import CAST_TARGET_COPY_CONDITION_FIELD, cast_target_copy_condition_holds
    from .cast_source_spell_copy import SOURCE_CAST_COPY_CONDITION_FIELD, source_cast_copy_condition_holds
    from .event_spell_copy import ATTACK_CAST_COPY_FIELD, attacking_cast_copy_condition_holds
    from .nonmana_activation_copy import ATTACHED_ACTIVATION_COPY_FIELD, equipped_activation_condition_holds
    from .cast_creature_set_spell_copy import (
        CAST_CREATURE_SET_COPY_CONDITION, cast_creature_set_copy_condition_value,
    )
    try:
        from .loyalty_permission_programs import LOYALTY_ABSENCE_FIELD, absent_planeswalker_loyalty_value

        if field == LOYALTY_ABSENCE_FIELD:
            return True, absent_planeswalker_loyalty_value(host, condition, context, source.controller)
        from .treasure_paid_cast import FIELD as TREASURE_CAST_FIELD, cast_condition_holds

        if field == TREASURE_CAST_FIELD:
            return True, cast_condition_holds(condition, context)
        from .controlled_commander_occurrences import commander_occurrence_condition_actual

        handled, occurrence = commander_occurrence_condition_actual(host, source, condition, context)
        if handled:
            return True, occurrence
        from .grouped_graveyard_arrivals import FIRST_LAND_ARRIVAL_FIELD, first_owned_land_arrival_holds

        if field == FIRST_LAND_ARRIVAL_FIELD:
            return True, first_owned_land_arrival_holds(host.state, source.controller, condition, context)
        from .upkeep_other_subtype import FIELD as UPKEEP_SUBTYPE_FIELD, condition_value as upkeep_subtype_value

        if field == UPKEEP_SUBTYPE_FIELD:
            return True, upkeep_subtype_value(host, condition, source.controller, source.logical_object_id)
        if field in OCCURRENCE_FIELDS:
            return True, event_count_advantage_value(host, condition, context, source.controller)
        if field == ENTRANT_LAND_ADVANTAGE_FIELD:
            from .event_subscriptions import entrant_land_advantage_holds

            if not entrant_land_advantage_leaf_is_closed(condition):
                raise ValueError("Invalid entering-opponent land advantage condition")
            return True, entrant_land_advantage_holds(host, context, trigger_controller=source.controller)
        if field == OTHER_LAND_ARRIVAL_FIELD:
            from .event_subscriptions import other_land_arrival_holds

            if not other_land_arrival_leaf_is_closed(condition):
                raise ValueError("Invalid opponent land history condition")
            return True, other_land_arrival_holds(host.state, context)
        if field == ENTRANT_NAME_ABSENCE_FIELD:
            return True, entrant_name_absence_actual(host, condition, context, source.controller)
        if field == DEFENDED_ATTACK_DRAW_FIELD:
            return True, defended_attack_count_actual(condition, context, source.controller)
        from .attacked_player_life import (
            GROUPED_OPPONENT_ATTACK_LIFE_FIELD, grouped_opponent_attack_life_condition, grouped_opponent_attack_life_holds,
        )

        if field == GROUPED_OPPONENT_ATTACK_LIFE_FIELD:
            if condition != grouped_opponent_attack_life_condition() or condition["value"] is not True:
                raise ValueError("The grouped attack requires its exact life comparison")
            return True, grouped_opponent_attack_life_holds(host, context, source.controller, at_declaration=True)
        if field == CAST_CREATURE_SET_COPY_CONDITION:
            return True, cast_creature_set_copy_condition_value(host, condition, context, source)
        if field == CAST_TARGET_COPY_CONDITION_FIELD:
            return True, cast_target_copy_condition_holds(host, condition, context, source)
        if field == SOURCE_CAST_COPY_CONDITION_FIELD:
            return True, source_cast_copy_condition_holds(host, condition, context, source)
        if field == ATTACK_CAST_COPY_FIELD:
            return True, attacking_cast_copy_condition_holds(host, condition, context, source)
        if field == ATTACHED_ACTIVATION_COPY_FIELD:
            return True, equipped_activation_condition_holds(host, condition, context, source)
        if field in {LINKED_OPPONENT_UPKEEP_FIELD, LINKED_PLAYER_CAST_FIELD}:
            from .linked_entry_opponent import current_linked_entry_opponent, current_linked_entry_player

            if set(condition) != {"field", "op", "value"} or condition["op"] != "truthy" or condition["value"] is not True:
                raise ValueError("A linked entry seat condition requires its closed event comparison")
            resolve_seat = current_linked_entry_player if field == LINKED_PLAYER_CAST_FIELD else current_linked_entry_opponent
            seat = resolve_seat(host, source)
            return True, seat is not None and context.get("player") == seat
        from .spell_cast_events import (
            CONTROLLER_CREATURE_CAST_POWER_FIELD, CREATURE_GROWTH_CAST_FIELD, ENTRY_NUMBER_CAST_FIELD,
            SOURCE_POWER_CAST_FIELD, controlled_creature_spell_power, controlled_creature_spell_power_five,
            opponent_cast_matches_entry_number, opposing_noncreature_cast_below_source_power,
        )
        if field == ENTRY_NUMBER_CAST_FIELD:
            return True, opponent_cast_matches_entry_number(host, condition, context, source)
        if field == SOURCE_POWER_CAST_FIELD:
            return True, opposing_noncreature_cast_below_source_power(host, condition, context, source)
        if field == CREATURE_GROWTH_CAST_FIELD:
            return True, controlled_creature_spell_power_five(host, condition, context, source)
        if field == CONTROLLER_CREATURE_CAST_POWER_FIELD:
            from .discover_capability_shapes import cast_creature_discover_minimum

            cast_creature_discover_minimum(condition)
            return True, controlled_creature_spell_power(host, context, source)
        from .increment_condition import PAID_CAST_POWER_FIELD, paid_cast_power_actual

        if field == PAID_CAST_POWER_FIELD:
            return True, paid_cast_power_actual(host, condition, context, source)
        if field == 'cast_mana_value_matches_source_counter':
            from .source_counter_cast_value import SourceCounterCastValueSpec
            return True,SourceCounterCastValueSpec.from_condition(condition).matches(source,context)
        if field==BLOCK_CHARACTERISTIC_CONDITION:
            from .block_characteristics import block_counterpart_matches
            return True,block_counterpart_matches(condition,context)
        from .modified_aura_cast import FIELD as MODIFIED_AURA_CAST_FIELD, modified_aura_cast_holds

        if field == MODIFIED_AURA_CAST_FIELD:
            return True, modified_aura_cast_holds(host, condition, context, source)
        if field==QUALIFIED_SPELL_ORDINAL_FIELD:
            from .spell_history_ordinals import qualified_spell_cast_number
            return True,qualified_spell_cast_number(host.state,condition,context)
        return attack_declaration_condition_actual(host, condition, source=source, context=context)
    except (ValueError,TypeError,KeyError) as exc:raise GameRuleError(str(exc)) from exc


def _source_attachment_condition_actual(
    host,
    field: str,
    condition: Mapping[str, Any],
    source: CardInstance,
) -> str | None:
    if field == "source_attachment_target_ref":
        attached = host.state.cards.get(source.attached_to or "")
        return attached.ref if attached is not None else None
    if field == "source_attached_player":
        from ..attachments import current_attached_player_seat

        return current_attached_player_seat(source, host.state.players)
    from ..scheduled_player import current_attachment_controller

    return current_attachment_controller(host, source, condition)


def source_controller_characteristic_count(host, source: CardInstance, characteristic: str, type_part: int) -> int:
    """Count the current type or subtype matches controlled by the source's controller."""
    return sum(
        1
        for object_id in host.state.players[source.controller].zones["battlefield"]
        if host.state.cards[object_id].controller == source.controller
        and characteristic in host._type_parts(
            str(host._effective_card_data(object_id).get("type_line") or "")
        )[type_part]
    )
