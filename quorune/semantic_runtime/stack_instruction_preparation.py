from __future__ import annotations

"""Bind source-bound typed instructions before generic stack resolution."""

from .. import regeneration
from .context import SemanticNodeError


def _bind_opponent_draw_result(host, item, raw_effect):
    from ..drawing.transaction import begin_opponent_draw, opponent_draw_reward
    from ..rules.opponent_draw_result import is_closed_opponent_draw_program, opponent_draw_effects

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    opening, closing = opponent_draw_effects()
    if (
        program is None or program.trust_level != "trusted" or not is_closed_opponent_draw_program(program)
        or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
        or item.targets or type(raw_effect.get("schema_version")) is not int or raw_effect not in (opening, closing)
    ):
        raise ValueError("The distinct opponent draw result lost its original resolving spell")
    return begin_opponent_draw(item) if raw_effect == opening else opponent_draw_reward(item)


def _prepare_source_bound_effect(host, item, raw_effect):
    from ..rules.attack_batches import OTHER_ATTACK_DRAW_FIELD, bind_other_attack_draw
    from ..rules.per_opponent_attacking_tokens import DECLARED_DEFENDER_TOKEN_FIELD, bind_declared_defender_token
    from ..rules.qualified_library_cast import bind_spent_colors_library_cast, is_spent_colors_library_cast
    from ..rules.linked_exile_copy import bind_announced_linked_exile_copy, uses_announced_linked_exile_copy

    if is_spent_colors_library_cast(raw_effect):
        return True, bind_spent_colors_library_cast(host, item, raw_effect)
    if raw_effect.get("op") == "choose_objects" and uses_announced_linked_exile_copy(raw_effect):
        return True, bind_announced_linked_exile_copy(host, item, raw_effect)

    if DECLARED_DEFENDER_TOKEN_FIELD in raw_effect:
        try:
            return True, bind_declared_defender_token(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if OTHER_ATTACK_DRAW_FIELD in raw_effect:
        try:
            return True, bind_other_attack_draw(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    from ..rules.qualified_destruction import (
        bind_combat_damaged_controller_destruction, is_combat_damaged_controller_destruction_set,
    )

    if is_combat_damaged_controller_destruction_set(raw_effect.get("set")):
        try:
            return True, bind_combat_damaged_controller_destruction(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.commander_entry_counter_riders import FIELD as COMMANDER_COUNTER_RIDERS, bind_commander_entry_counter_riders

    if COMMANDER_COUNTER_RIDERS in raw_effect:
        try:
            return True, bind_commander_entry_counter_riders(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if regeneration.is_controlled_creature_regeneration(raw_effect):
        return True, regeneration.bind_controlled_creature_regeneration(host, item, raw_effect)
    return False, None



def _prepare_cast_and_discard_instruction(host, item, raw_effect):
    from ..rules.cast_hand_refill import FIELD as CAST_HAND_REFILL, bind_refill
    from ..rules.matching_discard_counter import FIELD as MATCHING_DISCARD_COUNTER, bind_counter
    from ..rules.controller_end_step_hand_refill import FIELD as END_STEP_REFILL, bind_refill as bind_end_step_refill

    try:
        if CAST_HAND_REFILL in raw_effect:
            return True, bind_refill(host, item, raw_effect)
        if END_STEP_REFILL in raw_effect:
            return True, bind_end_step_refill(host, item, raw_effect)
        if MATCHING_DISCARD_COUNTER in raw_effect:
            return True, bind_counter(host, item, raw_effect)
    except (ValueError, TypeError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return None


def _prepare_rolled_resolution(host, item, raw_effect, instruction_pointer):
    from ..rules.equipped_attack_die import DRAW_FIELD, ROLL_FIELD as EQUIPPED_ROLL_FIELD, bind_equipped_attack_die

    if EQUIPPED_ROLL_FIELD in raw_effect or DRAW_FIELD in raw_effect:
        try:
            return True, bind_equipped_attack_die(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.die_roll_draw import ROLL_FIELD, bind_die_draw
    from ..rules.targeted_attack_die_copy import (
        ROLL_OPERATION, bind_targeted_attack_die_copy, is_repeat_offer, is_rolled_attacking_copy,
        validate_attacking_copy,
    )

    if raw_effect.get("op") == ROLL_OPERATION:
        try:
            return True, bind_targeted_attack_die_copy(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if is_rolled_attacking_copy(raw_effect):
        try:
            validate_attacking_copy(raw_effect, item.controller)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return True, dict(raw_effect)
    if is_repeat_offer(raw_effect):
        # The repeat already carries its bound, opaque copiable values.
        return True, dict(raw_effect)

    if ROLL_FIELD in raw_effect:
        try:
            return True, bind_die_draw(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.die_roll_token_count import bind_die_token_count, uses_die_token_count

    if uses_die_token_count(raw_effect.get("quantity")):
        try:
            return True, bind_die_token_count(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.rolled_graveyard_reanimation import bind_die_graveyard_reanimation, uses_die_graveyard_reanimation

    if uses_die_graveyard_reanimation(raw_effect):
        try:
            return True, bind_die_graveyard_reanimation(host, item, raw_effect,
                                                       instruction_pointer=instruction_pointer)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    return False, None


def prepare_source_bound_resolution(host, item, raw_effect, instruction_pointer):
    """Resolve typed source-bound instructions before generic resolution binding."""
    from ..linked_exile_activation_model import LINKED_SELF_ACTIVATION_FIELD
    from ..rules.linked_exile_activations import bind_self_linked_activation_exile

    if LINKED_SELF_ACTIVATION_FIELD in raw_effect:
        try:
            return True, bind_self_linked_activation_exile(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    cast_or_discard = _prepare_cast_and_discard_instruction(host, item, raw_effect)
    if cast_or_discard is not None:
        return cast_or_discard
    from ..rules.conditional_artifact_results import uses_artifact_target_branch

    if uses_artifact_target_branch(raw_effect):
        from ..selection.target_query import target_identity_matches_snapshot

        target = host._semantic_value(raw_effect["condition_target"], item)
        snapshot = item.context.get("target_snapshots", {}).get(target, {})
        if (not isinstance(target, str) or snapshot.get("object_id") is None
                or snapshot.get("zone_change_counter") is None
                or not target_identity_matches_snapshot(host, target, snapshot)):
            return True, None
    from ..rules.die_damage_table import (
        SPARED_OUTCOME_FIELD, TABLE_FIELD, bind_die_damage_spared_outcome, bind_die_damage_table,
    )

    try:
        if TABLE_FIELD in raw_effect:
            return True, bind_die_damage_table(host, item, raw_effect, instruction_pointer=instruction_pointer)
        if SPARED_OUTCOME_FIELD in raw_effect:
            return True, bind_die_damage_spared_outcome(host, item, raw_effect)
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    from ..rules.attached_copy_payment import uses_attached_copy_payment

    if uses_attached_copy_payment(raw_effect):
        from ..token_copy_references import bind_attached_copy_payment

        try:
            return True, bind_attached_copy_payment(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.upkeep_game_win import SHARED_ARTIFACT_NAME_WIN_FIELD, bind_shared_artifact_name_win

    if SHARED_ARTIFACT_NAME_WIN_FIELD in raw_effect:
        try:
            return True, bind_shared_artifact_name_win(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.upkeep_power_counter_balance import bind_upkeep_power_counter_balance, has_upkeep_power_counter_effect

    if has_upkeep_power_counter_effect(raw_effect):
        try:
            return True, bind_upkeep_power_counter_balance(host, item, raw_effect)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rad_counters import bind_rad_instruction, is_rad_instruction
    from ..rules.controlled_creature_counter_tokens import COUNT_FIELD, bind_controlled_creature_counter_tokens

    if COUNT_FIELD in raw_effect:
        try:
            return True, bind_controlled_creature_counter_tokens(host, item, raw_effect)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc

    if is_rad_instruction(raw_effect):
        return True, bind_rad_instruction(host, item, raw_effect)
    from ..rules.opponent_draw_result import OPPONENT_DRAW_RESULT_FIELD

    if OPPONENT_DRAW_RESULT_FIELD in raw_effect:
        try:
            return True, _bind_opponent_draw_result(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.selected_discard_draw import SELECTED_DISCARD_DRAW_FIELD, bind_selected_discard_draw

    if raw_effect.get("op") == "draw" and SELECTED_DISCARD_DRAW_FIELD in raw_effect:
        try:
            return True, bind_selected_discard_draw(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    from ..rules.watched_combat_draw import WATCHED_COMBAT_DRAW_FIELD, bind_watched_combat_draw

    if WATCHED_COMBAT_DRAW_FIELD in raw_effect:
        try:
            return True, bind_watched_combat_draw(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    from ..rules.other_attacker_token_modes import bind_other_attacker_token_result, uses_other_attacker_token_result

    if uses_other_attacker_token_result(raw_effect):
        try:
            return True, bind_other_attacker_token_result(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.controlled_combat_tokens import COMBAT_TOKEN_FIELD, bind_controlled_combat_token

    if COMBAT_TOKEN_FIELD in raw_effect:
        try:
            return True, bind_controlled_combat_token(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    from ..rules.opponent_draw_followup import DISTINCT_DRAW_PHASE

    if DISTINCT_DRAW_PHASE in raw_effect:
        from ..drawing.transaction import prepare_distinct_draw_followup

        try:
            return True, prepare_distinct_draw_followup(host, item, raw_effect, instruction_pointer)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.faction_trigger_model import FACTION_RESULT_FIELD

    if FACTION_RESULT_FIELD in raw_effect:
        from ..rules.faction_trigger_results import prepare_faction_derived_effect

        try:
            return True, prepare_faction_derived_effect(host, item, raw_effect)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    prepared, result = _prepare_rolled_resolution(host, item, raw_effect, instruction_pointer)
    if prepared:
        return prepared, result
    from ..rules.black_devotion_library_search import BOUND_FIELD, bind_black_devotion_search

    if BOUND_FIELD in raw_effect:
        try:
            return True, bind_black_devotion_search(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.ordered_source_owner_hand_entry import FIELD as OWNER_DRAW_LAND_FIELD, bind_original_owner_draw_land
    from ..rules.die_roll_library_depth import FIELD as DIE_DEPTH_FIELD, bind_die_library_depth

    try:
        if OWNER_DRAW_LAND_FIELD in raw_effect:
            return True, bind_original_owner_draw_land(host, item, raw_effect)
        if DIE_DEPTH_FIELD in raw_effect:
            return True, bind_die_library_depth(host, item, raw_effect, instruction_pointer=instruction_pointer)
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    from ..stack_target_change_model import POWER_ADJUSTED_RETARGET_ROLL

    if POWER_ADJUSTED_RETARGET_ROLL in raw_effect:
        from ..rules.stack_target_change_roll import bind_power_adjusted_retarget_roll

        try:
            return True, bind_power_adjusted_retarget_roll(host, item, raw_effect, instruction_pointer=instruction_pointer)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    return _prepare_source_bound_effect(host, item, raw_effect)
