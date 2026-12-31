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


def _opponent_event_condition(host, condition, *, source, context):
    field=condition.get('field')
    from .event_damage_sources import GOADED_ATTACK_FIELD, declared_attacker_is_goaded

    from ..source_damage_death import OPPOSING_DEATH_FIELD, previous_controller_is_opponent

    if field == OPPOSING_DEATH_FIELD:
        return True, previous_controller_is_opponent(host, source, context)
    if field == "opponent_lost_while_source_present":
        from .share_the_spoils import source_survives_opponent_loss
        return True, source_survives_opponent_loss(host, source, context)
    if field == GOADED_ATTACK_FIELD:
        try:
            return True, declared_attacker_is_goaded(host, condition, context)
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    return None


def _source_designation_condition_actual(field, condition, *, source, context):
    from .haunt import HAUNT_DEPARTURE, haunted_departure_condition, haunted_departure_holds
    from ..fixed_counter_movement_model import SOURCE_HAS_COUNTERS
    from ..permanent_designations import (
        INFINITY_SOURCE_FIELD, InfinityGrant, PermanentDesignationError, current_monstrosity_x,
    )

    if field == HAUNT_DEPARTURE:
        if condition != haunted_departure_condition() or condition["value"] is not True:
            raise GameRuleError("Haunt requires its exact linked departure predicate")
        return True, haunted_departure_holds(source, context)
    if field == "source_monstrosity_x":
        expected = condition.get("value")
        if (set(condition) != {"field", "op", "value"}
                or condition["op"] not in ("eq", "gte", "gt", "lte", "lt")
                or type(expected) is not int or expected < 0):
            raise GameRuleError("Monstrosity X requires an exact nonnegative comparison")
        try:
            return True, current_monstrosity_x(
                source, context.get("source_logical_object_id", getattr(source, "logical_object_id", None))
            )
        except PermanentDesignationError as exc:
            raise GameRuleError(str(exc)) from exc

    if field == INFINITY_SOURCE_FIELD:
        try:
            return True, InfinityGrant.condition_holds(source, condition, context=context)
        except PermanentDesignationError as exc:
            raise GameRuleError(str(exc)) from exc

    if field == SOURCE_HAS_COUNTERS:
        from ..counter_snapshot import permanent_counter_total

        return True, source.zone == "battlefield" and not source.phased_out and permanent_counter_total(source.counters) > 0
    from .planeswalker_entry_loyalty_counter import (
        SOURCE_HAS_LOYALTY_COUNTERS,
        source_has_loyalty_counters,
    )

    if field == SOURCE_HAS_LOYALTY_COUNTERS:
        return True, source_has_loyalty_counters(source, context=context)
    return None


def _extended_board_and_copy_condition_actual(host, field, condition, *, source, context):
    from ..land_entry_condition_model import (
        ENTRANT_LAND_ADVANTAGE_FIELD, OTHER_LAND_ARRIVAL_FIELD,
        entrant_land_advantage_leaf_is_closed, other_land_arrival_leaf_is_closed,
    )
    from .entrant_name_absence import ENTRANT_NAME_ABSENCE_FIELD, entrant_name_absence_actual
    from .defended_attack_draw import DEFENDED_ATTACK_DRAW_FIELD, defended_attack_count_actual
    from ..entry_designations import LINKED_OPPONENT_UPKEEP_FIELD, LINKED_PLAYER_CAST_FIELD
    from .cast_target_copy import CAST_TARGET_COPY_CONDITION_FIELD, cast_target_copy_condition_holds
    from .cast_source_spell_copy import SOURCE_CAST_COPY_CONDITION_FIELD, source_cast_copy_condition_holds
    from .event_spell_copy import ATTACK_CAST_COPY_FIELD, attacking_cast_copy_condition_holds
    from .nonmana_activation_copy import ATTACHED_ACTIVATION_COPY_FIELD, equipped_activation_condition_holds
    from .cast_creature_set_spell_copy import (
        CAST_CREATURE_SET_COPY_CONDITION, cast_creature_set_copy_condition_value,
    )
    from .event_subscriptions import LEGENDARY_LAND_PLAY_FIELD, committed_legendary_land_play
    from .monarch_capability_shapes import OPPONENT_MONARCH_UPKEEP_FIELD, opponent_monarch_condition_holds

    if field == "combat_to_owner_or_walker":
        return True, (source.zone == "graveyard" and context.get("player") == source.owner
                      and (context.get("target_kind") == "player" or "planeswalker" in context.get("target_types", ())))
    if field == "dealt_to_entry_pair":
        from .paired_damage_loss import condition as pair_condition, other_player
        if condition != pair_condition() or condition["value"] is not True:
            raise ValueError("Invalid linked damage observation")
        return True, other_player(host, source, context) is not None
    if field == LEGENDARY_LAND_PLAY_FIELD:
        return True, committed_legendary_land_play(host, condition, source, context)
    from .monarch_capability_shapes import CONTROLLER_MONARCH_UPKEEP_FIELD, controller_monarch_condition_holds
    from .monarch_conditions import ATTACK_FIELD as MONARCH_ATTACK_FIELD, EMPTY_FIELD, condition_holds as monarch_holds

    if field in (MONARCH_ATTACK_FIELD, EMPTY_FIELD):
        return True, monarch_holds(host, condition, context, source.controller)
    if field == CONTROLLER_MONARCH_UPKEEP_FIELD:
        return True, controller_monarch_condition_holds(host, condition, source.controller)
    if field == OPPONENT_MONARCH_UPKEEP_FIELD:
        return True, opponent_monarch_condition_holds(host, condition, source.controller)
    from .loyalty_permission_programs import LOYALTY_ABSENCE_FIELD, absent_planeswalker_loyalty_value

    if field == LOYALTY_ABSENCE_FIELD:
        return True, absent_planeswalker_loyalty_value(host, condition, context, source.controller)
    from .treasure_paid_cast import FIELD as TREASURE_CAST_FIELD, cast_condition_holds

    if field == TREASURE_CAST_FIELD:
        return True, cast_condition_holds(condition, context)
    from .owned_commander_occurrences import (
        ATTACK_FIELD, CONTROLLED_ATTACK_FIELD, CONTROLLED_ENTRY_FIELD, ENTRY_FIELD, owned_commander_occurrence_holds,
    )

    if field in (ATTACK_FIELD, ENTRY_FIELD, CONTROLLED_ATTACK_FIELD, CONTROLLED_ENTRY_FIELD):
        return True, owned_commander_occurrence_holds(host, source, condition, context)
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
    if field == "targets_only_single_controlled_creature":
        from .leyline_opening_hand_enter import single_controlled_creature_spell_copy_condition_holds

        return True, single_controlled_creature_spell_copy_condition_holds(host, condition, context, source)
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
    return None


def _extended_spell_and_block_condition_actual(host, field, condition, *, source, context):
    from ..block_characteristic_model import BLOCK_CHARACTERISTIC_CONDITION
    from ..spell_history_ordinal_model import QUALIFIED_SPELL_ORDINAL_FIELD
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
    from .spell_cast_events import SHORTFALL_FIELD, controlled_cast_shortfall, shortfall_condition

    if field == SHORTFALL_FIELD:
        if condition != shortfall_condition() or condition["value"] is not True:
            raise ValueError("Unexpected cast shortfall condition")
        return True, (source.zone == "battlefield" and not source.phased_out
                      and controlled_cast_shortfall(context, source.controller) is not None)
    from .increment_condition import PAID_CAST_POWER_FIELD, paid_cast_power_actual

    if field == PAID_CAST_POWER_FIELD:
        return True, paid_cast_power_actual(host, condition, context, source)
    from .source_counter_cast_value import SOURCE_THRESHOLD_CAST_FIELD, source_threshold_cast_holds

    if field == SOURCE_THRESHOLD_CAST_FIELD:
        return True, source_threshold_cast_holds(condition, source, context)
    if field == 'cast_mana_value_matches_source_counter':
        from .source_counter_cast_value import SourceCounterCastValueSpec
        return True, SourceCounterCastValueSpec.from_condition(condition).matches(source, context)
    if field == BLOCK_CHARACTERISTIC_CONDITION:
        from .block_characteristics import block_counterpart_matches
        return True, block_counterpart_matches(condition, context)
    from .modified_aura_cast import FIELD as MODIFIED_AURA_CAST_FIELD, modified_aura_cast_holds

    if field == MODIFIED_AURA_CAST_FIELD:
        return True, modified_aura_cast_holds(host, condition, context, source)
    if field == QUALIFIED_SPELL_ORDINAL_FIELD:
        from .spell_history_ordinals import qualified_spell_cast_number
        return True, qualified_spell_cast_number(host.state, condition, context)
    from ..semantic_runtime.draw_library_02_runtime import (
        CASE_VISAGE_CAN_SOLVE_FIELD,
        CASE_VISAGE_SOLVED_NONLEG_CAST_FIELD,
        case_visage_can_solve,
        case_visage_solved_nonlegendary_cast,
    )
    if field == CASE_VISAGE_CAN_SOLVE_FIELD:
        return True, case_visage_can_solve(host, source)
    if field == CASE_VISAGE_SOLVED_NONLEG_CAST_FIELD:
        return True, case_visage_solved_nonlegendary_cast(host, source, context)
    return None


def _extended_action_condition_actual(host,condition,*,source,context):
    field = condition.get("field")
    opponent = _opponent_event_condition(host, condition, source=source, context=context)
    if opponent is not None:
        return opponent
    designation = _source_designation_condition_actual(field, condition, source=source, context=context)
    if designation is not None:
        return designation
    from .attack_batches import attack_declaration_condition_actual
    try:
        board = _extended_board_and_copy_condition_actual(host, field, condition, source=source, context=context)
        if board is not None:
            return board
        spell = _extended_spell_and_block_condition_actual(host, field, condition, source=source, context=context)
        if spell is not None:
            return spell
        return attack_declaration_condition_actual(host, condition, source=source, context=context)
    except (ValueError,TypeError,KeyError) as exc:raise GameRuleError(str(exc)) from exc


def _source_attachment_condition_actual(
    host,
    field: str,
    condition: Mapping[str, Any],
    source: CardInstance,
) -> str | None:
    if field in ("source_attachment_target_ref", "source_attachment_target_logical_id"):
        from ..attachments import current_attached_object_ref

        reference = current_attached_object_ref(host.state.cards, source, players=host.state.players)
        if field == "source_attachment_target_ref" or reference is None:
            return reference
        target = host.state.cards[source.attached_to]
        return target.logical_object_id if target.zone == "battlefield" else None
    if field == "source_attached_player":
        from ..attachments import current_attached_player_seat

        return current_attached_player_seat(source, host.state.players, cards=host.state.cards)
    from ..scheduled_player import current_attachment_controller

    return current_attachment_controller(host, source, condition)


def source_controller_characteristic_count(host, source: CardInstance, characteristic: str, type_part: int) -> int:
    """Count the current type or subtype matches controlled by the source's controller."""
    return sum(
        1
        for object_id in host.state.players[source.controller].zones["battlefield"]
        if host.state.cards[object_id].controller == source.controller
        and not host.state.cards[object_id].phased_out
        and characteristic in host._type_parts(
            str(host._effective_card_data(object_id).get("type_line") or "")
        )[type_part]
    )
