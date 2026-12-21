"""Bind stack-resolution results and check their availability before execution."""

from __future__ import annotations

from typing import Any, Mapping

from ..combat_removal import unavailable_optional_combat_removal
from ..rules.announced_x_player_rounds import is_zero_announced_x_player_round
from ..rules.counter_scaled_annihilator import bind_counter_scaled_annihilator
from ..rules.experience_results import bind_experience_graveyard_return
from ..rules.experience_scheduled_results import bind_experience_scheduled_result
from ..rules.upkeep_source_counter_sacrifice import bind_upkeep_source_counter_sacrifice
from ..rules.qualified_token_creators import bind_qualified_token_creators
from .context import SemanticNodeError


def _optional_result_scope(host, item, instruction):
    from ..variable_resolution_mana_model import is_optional_target_mana_choice

    limited_mana = is_optional_target_mana_choice(instruction)
    if not limited_mana and instruction.get("op") != "offer_optional_effect":
        return None, True
    from ..rules.trigger_limits import optional_result_usage_available, optional_result_usage_binding

    try:
        binding = optional_result_usage_binding(host, item)
        if limited_mana and binding is None:
            raise ValueError("Optional opponent mana requires its original triggered ability")
        return binding, binding is None or optional_result_usage_available(host.state, binding)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc


def _can_choose_limited_optional_result(host, item, effect: Mapping[str, Any]) -> bool:
    from ..permanent_event_state_model import optional_draw_proliferate_is_closed

    actor = effect['player']
    children = effect['effects']
    if optional_draw_proliferate_is_closed(children, player=actor):
        child = children[0]
    else:
        child, = children
    operation = child['op']
    from ..rules.combat_enchantment_copy import CHOICE as COMBAT_COPY_CHOICE, current_models
    if operation == 'choose_option' and COMBAT_COPY_CHOICE in child:
        return bool(current_models(host, actor))
    if operation == 'draw':
        from .draw_restrictions import current_draw_permission

        return current_draw_permission(host, actor).allows_complete_draw(child['count'])
    if operation == 'life' and child['delta'] > 0:
        from .life_prohibitions import collect_life_gain_permissions

        return collect_life_gain_permissions(host).allows_gain(actor)
    if operation == 'create_token':
        from ..rules.trigger_limits import uses_enchantment_entry_copy_limit
        from ..token_copy_runtime import enchantment_copy_available

        program = host.semantics.get(item.semantic_key)
        if program is not None and uses_enchantment_entry_copy_limit(program):
            return enchantment_copy_available(host, item, actor, child)
    if operation == 'offer_optional_mana_payment':
        return bool(host.state.players[actor].zones['hand'])
    return True


def _prepare_available_optional_effect(host, item, raw_effect, effect):
    """Filter impossible choices using each represented result owner."""
    from ..combat_removal import prepare_optional_blocked_attacker_return
    from ..event_card_return import unavailable_optional_event_library_move
    from ..effect_runtime.linked_library_imprint import unavailable_optional_linked_artifact_return
    from ..permanent_transform import prepare_optional_counter_source_flip, prepare_optional_source_transform
    from ..rules.attachment_actions import unavailable_optional_attachment
    from ..rules.graveyard_aura_entry import prepare_optional_graveyard_aura_entry
    from ..rules.graveyard_threshold_transform import bind_optional_transform_gate
    from ..rules.noncombat_damage_impulse import bind_noncombat_impulse

    if unavailable_optional_combat_removal(host, raw_effect, effect):
        return None
    try:
        raw_effect, effect = bind_optional_transform_gate(host, item, raw_effect, effect)
        if effect is None:
            return None
        raw_effect, effect = bind_noncombat_impulse(host, item, raw_effect, effect)
        effect = prepare_optional_counter_source_flip(host, item, raw_effect, effect)
        if effect is not None:
            effect = prepare_optional_source_transform(host, item, raw_effect, effect)
        if effect is not None:
            effect = prepare_optional_blocked_attacker_return(host, item, raw_effect, effect)
        if effect is None:
            return None
        if (unavailable_optional_attachment(host, raw_effect, effect)
            or unavailable_optional_event_library_move(host, raw_effect, effect)
            or unavailable_optional_linked_artifact_return(host, item, effect)):
            return None
        return prepare_optional_graveyard_aura_entry(host, item, raw_effect, effect)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc


def _is_zero_cast_mana_value_haste(host, effect, raw_effect, item):
    from ..fixed_token_production import CREATED_TOKEN_HASTE_FIELD

    if (effect.get("op") != "create_token" or type(effect.get("quantity")) is not int or effect["quantity"] != 0
            or raw_effect.get(CREATED_TOKEN_HASTE_FIELD) != 1):
        return False
    from ..cast_event_amounts import committed_cast_mana_value_facts
    from ..compiler.scalar_effect_amounts import _CONTROLLER_NONCREATURE_CAST, is_scoped_cast_mana_value_haste_amount
    from ..replacement.immutable import FrozenMap
    from ..rules.token_creation_capability_shapes import created_token_haste_closure
    from ..temporary_attack_requirement_model import CREATED_TOKEN_COMBAT_ATTACK_FIELD

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or (program.event, program.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(_CONTROLLER_NONCREATURE_CAST)
            or program.handlers or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or item.context.get("currently_resolving") is not True
            or len(program.effects) != 1 or raw_effect != program.effects[0]
            or type(program.provenance.get("face_id")) is not str
            or not is_scoped_cast_mana_value_haste_amount(
                raw_effect.get("quantity"), face_id=program.provenance["face_id"],
            )
            or CREATED_TOKEN_COMBAT_ATTACK_FIELD in raw_effect
            or effect.get("controller") != item.controller):
        return False
    try:
        created_token_haste_closure({**raw_effect, "quantity": 1})
        return committed_cast_mana_value_facts(item)["mana_value"] == 0
    except (TypeError, ValueError, KeyError):
        return False


def _is_zero_declared_result(host, effect, raw_effect, item):
    from ..rules.casting.mana_spend_triggers import COMMANDER_SPEND_FIELD

    if COMMANDER_SPEND_FIELD in item.context and effect.get("op") == "scry" and effect.get("count") == 0:
        return True
    from ..entry_x_amount_model import is_zero_entry_x_token_batch
    from ..rules.source_counter_attacking_tokens import uses_experience_attacking_tokens, uses_source_counter_attacking_tokens

    from ..rules.graveyard_mobilize import uses_graveyard_mobilize
    from ..rules.graveyard_attack_tokens import uses_count

    if ((uses_source_counter_attacking_tokens(raw_effect) or uses_experience_attacking_tokens(raw_effect)
         or uses_graveyard_mobilize(raw_effect) or uses_count(raw_effect))
            and type(effect.get("quantity")) is int and effect["quantity"] == 0):
        return True
    if is_zero_announced_x_player_round(raw_effect, effect) or is_zero_entry_x_token_batch(raw_effect, effect):
        return True
    if _is_zero_cast_mana_value_haste(host, effect, raw_effect, item):
        return True
    if type(effect.get("amount")) is not int or effect["amount"] != 0:
        return False
    from ..rad_counter_model import fixed_each_player_rad_batch
    from ..query_effect_amount_model import CastXAmountSpec

    if fixed_each_player_rad_batch(raw_effect) and raw_effect["amount"] == CastXAmountSpec().to_dict():
        return True
    if effect.get("op") == "amass" and isinstance(raw_effect.get("amount"), Mapping):
        return True
    if effect.get("op") in {"place_counters", "place_counters_on_set"}:
        from ..counter_placement_sets import uses_source_power_combat_counter_set
        from ..query_effect_amount_model import CAST_X_AMOUNT_KIND

        raw_amount = raw_effect.get("amount")
        return uses_source_power_combat_counter_set(raw_effect) or (
            effect["op"] == "place_counters_on_set"
            and isinstance(raw_amount, Mapping)
            and (
                raw_amount.get("kind") == CAST_X_AMOUNT_KIND
                or raw_amount.get("origin") == "public_turn_history_count"
            )
        )
    if effect.get("op") != "place_counters_on_targets":
        return False
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_KIND, ScalarAmountOrigin
    from ..rules.multikicker_target_shapes import RESULT_FIELD as MULTIKICKER_TARGET_RESULT_FIELD
    from ..source_entry_cast_information import uses_paid_white_entry_amount
    from ..split_two_counter_target_amount import is_optional_split_two_counter_amount

    raw_amount = raw_effect.get("amount")
    return (
        MULTIKICKER_TARGET_RESULT_FIELD in raw_effect
        or not item.targets and is_optional_split_two_counter_amount(raw_amount)
        or uses_paid_white_entry_amount(raw_amount)
        or isinstance(raw_amount, Mapping) and raw_amount.get("kind") == SCALAR_AMOUNT_KIND
        and raw_amount.get("origin") == ScalarAmountOrigin.CAST_SPELL_MANA_VALUE.value
    )


def _bind_original_occurrence_result(host, item, raw_effect):
    from ..rules.minus_counter_death import FIELD as MINUS_DEATH_RESULT, bind as bind_minus_death
    from ..rules.source_death_power_rad import FIELD as DEATH_POWER_RAD, bind as bind_death_power_rad
    from ..rules.cast_x_reveal_creatures import OPERATION as CAST_X_REVEAL, bind as bind_cast_x_reveal
    from ..rules.opponent_land_prefix import OPERATION as OPPONENT_LAND_PREFIX, bind_opponent_land_prefix
    from ..rules.convoked_connive import OPERATION as CONVOKED_CONNIVE, bind_convoked_connive
    from ..rules.coin_stack_control import FIELD as COIN_STACK_STEP, bind_coin_stack_control
    from ..rules.departing_attacking_token import FIELD as DEPARTING_ATTACKING_TOKEN, bind_departing_attacking_token
    from ..rules.first_tap_untap import FIELD as FIRST_TAP_UNTAP, bind_first_tap_untap
    from ..rules.end_step_draw_then_damage import FIELD as END_STEP_DRAW_DAMAGE, bind_damage as bind_end_step_draw_damage
    from ..rules.combat_recipient_goad import bind_combat_recipient_goad
    from ..rules.combat_opponent_count_draw_discard import (
        FIELD as GROUPED_COMBAT_DRAW_DISCARD, bind as bind_grouped_combat_draw_discard,
    )

    try:
        from ..rules.combat_hit_results import FIELD as HIT_FIELD, bind as bind_hit
        if HIT_FIELD in raw_effect:
            return item, bind_hit(host, item, raw_effect)
        if MINUS_DEATH_RESULT in raw_effect:
            return item, bind_minus_death(host, item, raw_effect)
        if DEATH_POWER_RAD in raw_effect:
            return item, bind_death_power_rad(host, item, raw_effect)
        from ..rules.cast_x_nonland import OPERATION as CAST_X_NONLAND
        if raw_effect.get("op") in (CAST_X_REVEAL, CAST_X_NONLAND):
            return item, bind_cast_x_reveal(host, item, raw_effect)
        if DEPARTING_ATTACKING_TOKEN in raw_effect:
            return item, bind_departing_attacking_token(host, item, raw_effect)
        if FIRST_TAP_UNTAP in raw_effect:
            return item, bind_first_tap_untap(host, item, raw_effect)
        if COIN_STACK_STEP in raw_effect:
            return item, bind_coin_stack_control(host, item, raw_effect)
        if END_STEP_DRAW_DAMAGE in raw_effect:
            return item, bind_end_step_draw_damage(host, item, raw_effect)
        predicate = raw_effect.get("predicate")
        if (raw_effect.get("op") == "goad" and isinstance(predicate, Mapping)
                and predicate.get("controller") == "$context.target"):
            return item, bind_combat_recipient_goad(host, item, raw_effect)
        if GROUPED_COMBAT_DRAW_DISCARD in raw_effect:
            return item, bind_grouped_combat_draw_discard(host, item, raw_effect)
        if raw_effect.get("op") == OPPONENT_LAND_PREFIX:
            return item, bind_opponent_land_prefix(host, item, raw_effect)
        from ..rules.spreading_plague import OPERATION as SPREADING_PLAGUE_OP, bind as bind_spreading_plague
        if raw_effect.get("op") == SPREADING_PLAGUE_OP:
            return item, bind_spreading_plague(host, item, raw_effect)
        from ..rules.indulgent_tormentor import OPERATION as INDULGENT_TORMENTOR_OP, bind as bind_indulgent_tormentor
        if raw_effect.get("op") == INDULGENT_TORMENTOR_OP:
            return item, bind_indulgent_tormentor(host, item, raw_effect)
        if raw_effect.get("op") == CONVOKED_CONNIVE:
            return item, bind_convoked_connive(host, item, raw_effect)
        from ..rules.p2_b1_w06 import (
            BRIMAZ_BLOCK_OP,
            MIRKO_END_STEP_OP,
            YAO_GUAI_ETB_OP,
            bind_brimaz_block_token,
            bind_mirko_end_step_reanimate,
            bind_yao_guai_etb_destroy,
        )
        if raw_effect.get("op") == BRIMAZ_BLOCK_OP:
            return item, bind_brimaz_block_token(host, item, raw_effect)
        from .bounce_exile_04_runtime import (
            HAKBAL_ATTACK_OP,
            HAKBAL_COMBAT_EXPLORE_OP,
            NARFI_CH1_EXILE_OP,
            NARFI_CH1_MILL_OP,
            NARFI_CH23_OP,
            NICANZIL_LAND_OP,
            NICANZIL_NONLAND_OP,
            bind_hakbal_attack_land_or_draw,
            bind_hakbal_combat_explore,
            bind_narfi_chapter_1_exile,
            bind_narfi_chapter_1_mill,
            bind_narfi_chapter_23_grant_cast,
            bind_nicanzil_explore_land,
            bind_nicanzil_explore_nonland,
        )
        if raw_effect.get("op") == HAKBAL_COMBAT_EXPLORE_OP:
            return item, bind_hakbal_combat_explore(host, item, raw_effect)
        if raw_effect.get("op") == HAKBAL_ATTACK_OP:
            return item, bind_hakbal_attack_land_or_draw(host, item, raw_effect)
        if raw_effect.get("op") == NARFI_CH1_MILL_OP:
            return item, bind_narfi_chapter_1_mill(host, item, raw_effect)
        if raw_effect.get("op") == NARFI_CH1_EXILE_OP:
            return item, bind_narfi_chapter_1_exile(host, item, raw_effect)
        if raw_effect.get("op") == NARFI_CH23_OP:
            return item, bind_narfi_chapter_23_grant_cast(host, item, raw_effect)
        if raw_effect.get("op") == NICANZIL_LAND_OP:
            return item, bind_nicanzil_explore_land(host, item, raw_effect)
        if raw_effect.get("op") == NICANZIL_NONLAND_OP:
            return item, bind_nicanzil_explore_nonland(host, item, raw_effect)
        if raw_effect.get("op") == YAO_GUAI_ETB_OP:
            return item, bind_yao_guai_etb_destroy(host, item, raw_effect)
        if raw_effect.get("op") == MIRKO_END_STEP_OP:
            return item, bind_mirko_end_step_reanimate(host, item, raw_effect)
        from .combat_triggers_11_runtime import (
            MR_HOUSE_ACTIVATE_OP,
            MR_HOUSE_TRIGGER_OP,
            TAGGERDY_BATTALION_OP,
            bind_mr_house_roll_dice,
            bind_mr_house_roll_trigger,
            bind_taggerdy_battalion,
        )
        if raw_effect.get("op") == MR_HOUSE_TRIGGER_OP:
            return item, bind_mr_house_roll_trigger(host, item, raw_effect)
        if raw_effect.get("op") == MR_HOUSE_ACTIVATE_OP:
            return item, bind_mr_house_roll_dice(host, item, raw_effect)
        if raw_effect.get("op") == TAGGERDY_BATTALION_OP:
            return item, bind_taggerdy_battalion(host, item, raw_effect)
        from .combat_triggers_12_runtime import NACATL_ATTACK_OP, bind_nacatl_attack_copies
        if raw_effect.get("op") == NACATL_ATTACK_OP:
            return item, bind_nacatl_attack_copies(host, item, raw_effect)
        from ..rules.p2_b1_w02 import (
            BREECHES_IMPULSE_OP,
            FATHOM_CAPTAIN_ATTACK_OP,
            HAVOC_EATER_ETB_OP,
            bind_breeches_pirate_impulse,
            bind_fathom_fleet_captain_attack,
            bind_havoc_eater_etb,
        )
        if raw_effect.get("op") == HAVOC_EATER_ETB_OP:
            return item, bind_havoc_eater_etb(host, item, raw_effect)
        if raw_effect.get("op") == FATHOM_CAPTAIN_ATTACK_OP:
            return item, bind_fathom_fleet_captain_attack(host, item, raw_effect)
        if raw_effect.get("op") == BREECHES_IMPULSE_OP:
            return item, bind_breeches_pirate_impulse(host, item, raw_effect)
        from .defending_hand_sneak_attack import ZARA_ATTACK_OP, bind_zara_attack_trigger
        if raw_effect.get("op") == ZARA_ATTACK_OP:
            return item, bind_zara_attack_trigger(host, item, raw_effect)
        from .tokens_counters_03_runtime import (
            BOLTBENDER_OP,
            EXPERIMENT_TWELVE_OP,
            PRINTLIFTER_OOZE_OP,
            bind_boltbender_retarget,
            bind_experiment_twelve_power_counters,
            bind_printlifter_ooze_token,
        )
        if raw_effect.get("op") == BOLTBENDER_OP:
            return item, bind_boltbender_retarget(host, item, raw_effect)
        if raw_effect.get("op") == EXPERIMENT_TWELVE_OP:
            return item, bind_experiment_twelve_power_counters(host, item, raw_effect)
        if raw_effect.get("op") == PRINTLIFTER_OOZE_OP:
            return item, bind_printlifter_ooze_token(host, item, raw_effect)
        from .tokens_counters_09_runtime import (
            NUKA_NUKE_ARM_OP,
            NUKA_NUKE_GRANT_OP,
            PRE_WAR_ETB_OP,
            T45_UPKEEP_OP,
            bind_nuka_nuke_arm,
            bind_nuka_nuke_grant,
            bind_pre_war_etb,
            bind_t45_upkeep,
        )
        if raw_effect.get("op") == NUKA_NUKE_ARM_OP:
            return item, bind_nuka_nuke_arm(host, item, raw_effect)
        if raw_effect.get("op") == NUKA_NUKE_GRANT_OP:
            return item, bind_nuka_nuke_grant(host, item, raw_effect)
        if raw_effect.get("op") == PRE_WAR_ETB_OP:
            return item, bind_pre_war_etb(host, item, raw_effect)
        if raw_effect.get("op") == T45_UPKEEP_OP:
            return item, bind_t45_upkeep(host, item, raw_effect)
        from ..rules.p2_b1_w05 import (
            ADMIRAL_BRASS_OP,
            MOTHERLODE_ATTACK_OP,
            MOTHERLODE_ETB_OP,
            MOTHERLODE_REFLEXIVE_RESOLVE_OP,
            SHAUN_ATTACK_OP,
            SHAUN_LTB_OP,
            bind_admiral_brass_reanimate,
            bind_motherlode_attack_reflexive,
            bind_motherlode_etb_energy,
            bind_motherlode_reflexive_resolve,
            bind_shaun_attack_copy,
            bind_shaun_ltb_exile_synths,
        )
        if raw_effect.get("op") == SHAUN_ATTACK_OP:
            return item, bind_shaun_attack_copy(host, item, raw_effect)
        if raw_effect.get("op") == SHAUN_LTB_OP:
            return item, bind_shaun_ltb_exile_synths(host, item, raw_effect)
        if raw_effect.get("op") == MOTHERLODE_ETB_OP:
            return item, bind_motherlode_etb_energy(host, item, raw_effect)
        if raw_effect.get("op") == MOTHERLODE_ATTACK_OP:
            return item, bind_motherlode_attack_reflexive(host, item, raw_effect)
        if raw_effect.get("op") == MOTHERLODE_REFLEXIVE_RESOLVE_OP:
            return item, bind_motherlode_reflexive_resolve(host, item, raw_effect)
        if raw_effect.get("op") == ADMIRAL_BRASS_OP:
            return item, bind_admiral_brass_reanimate(host, item, raw_effect)
        from .draw_library_06_runtime import bind_p2_b1_13_effect
        bound_b1_13 = bind_p2_b1_13_effect(host, item, raw_effect)
        if bound_b1_13 is not None:
            return item, bound_b1_13
        from .draw_library_02_runtime import P2_B1_19_OPS, bind_p2_b1_19_effect
        if raw_effect.get("op") in P2_B1_19_OPS:
            bound_b1_19 = bind_p2_b1_19_effect(host, item, raw_effect)
            if bound_b1_19 is not None:
                return item, bound_b1_19
        from .tokens_counters_08_runtime import P2_B1_15_OPS, bind_p2_b1_15_effect
        if raw_effect.get("op") in P2_B1_15_OPS:
            bound = bind_p2_b1_15_effect(host, item, raw_effect)
            if bound is not None:
                return item, bound
        from .combat_triggers_09_runtime import P2_B2_19_OPS, bind_p2_b2_19_effect
        if raw_effect.get("op") in P2_B2_19_OPS:
            bound = bind_p2_b2_19_effect(host, item, raw_effect)
        from .mana_casting_07_runtime import P2_B2_20_OPS, bind_p2_b2_20_effect
        if raw_effect.get("op") in P2_B2_20_OPS:
            bound = bind_p2_b2_20_effect(host, item, raw_effect)
            if bound is not None:
                return item, bound
        from .bounce_exile_03_runtime import (
            CYBERSHIP_OP,
            PRYDWEN_OP,
            STEAMBOAT_ATTACK_OP,
            STEAMBOAT_ETB_OP,
            bind_cybership_combat_damage,
            bind_prydwen_knight_token,
            bind_steamboat_attack_process_exiled,
            bind_steamboat_etb_exile,
        )
        if raw_effect.get("op") == PRYDWEN_OP:
            return item, bind_prydwen_knight_token(host, item, raw_effect)
        if raw_effect.get("op") == STEAMBOAT_ETB_OP:
            return item, bind_steamboat_etb_exile(host, item, raw_effect)
        if raw_effect.get("op") == STEAMBOAT_ATTACK_OP:
            return item, bind_steamboat_attack_process_exiled(host, item, raw_effect)
        if raw_effect.get("op") == CYBERSHIP_OP:
            return item, bind_cybership_combat_damage(host, item, raw_effect)
        from .mana_casting_02_runtime import P2_B1_25_OPS, bind_p2_b1_25_effect
        if raw_effect.get("op") in P2_B1_25_OPS:
            bound_b1_25 = bind_p2_b1_25_effect(host, item, raw_effect)
            if bound_b1_25 is not None:
                return item, bound_b1_25
        from .tokens_counters_04_runtime import P2_B2_03_OPS, bind_p2_b2_03_effect
        if raw_effect.get("op") in P2_B2_03_OPS:
            return item, bind_p2_b2_03_effect(host, item, raw_effect)
        from .mana_casting_obscuring_panoptic_runtime import P2_B2_06_OPS, bind_p2_b2_06_effect
        if raw_effect.get("op") in P2_B2_06_OPS:
            bound = bind_p2_b2_06_effect(host, item, raw_effect)
        from .combat_triggers_02_runtime import P2_B2_04_OPS, bind_p2_b2_04_effect
        if raw_effect.get("op") in P2_B2_04_OPS:
            bound = bind_p2_b2_04_effect(host, item, raw_effect)
            if bound is not None:
                return item, bound
        from .modal_spells_01_runtime import (
            CULT_OF_SKARO_OP,
            CYBER_CONVERSION_OP,
            DAY_OF_THE_MOON_OP,
            bind_cult_of_skaro_attack,
            bind_cyber_conversion,
            bind_day_of_the_moon_chapter,
        )
        if raw_effect.get("op") == CULT_OF_SKARO_OP:
            return item, bind_cult_of_skaro_attack(host, item, raw_effect)
        if raw_effect.get("op") == CYBER_CONVERSION_OP:
            return item, bind_cyber_conversion(host, item, raw_effect)
        if raw_effect.get("op") == DAY_OF_THE_MOON_OP:
            return item, bind_day_of_the_moon_chapter(host, item, raw_effect)
        from .mana_casting_06_runtime import (
            RASSILON_UPKEEP_OP,
            RENEGADE_SILENT_END_STEP_OP,
            bind_rassilon_upkeep,
            bind_renegade_silent_end_step,
        )
        if raw_effect.get("op") == RASSILON_UPKEEP_OP:
            return item, bind_rassilon_upkeep(host, item, raw_effect)
        if raw_effect.get("op") == RENEGADE_SILENT_END_STEP_OP:
            return item, bind_renegade_silent_end_step(host, item, raw_effect)
        from .combat_triggers_13_runtime import P2_B1_24_OPS, bind_p2_b1_24_effect
        if raw_effect.get("op") in P2_B1_24_OPS:
            bound = bind_p2_b1_24_effect(host, item, raw_effect)
        from .static_control_01_runtime import P2_B1_16_OPS, bind_p2_b1_16_effect
        if raw_effect.get("op") in P2_B1_16_OPS:
            bound = bind_p2_b1_16_effect(host, item, raw_effect)
            if bound is not None:
                return item, bound
        from .static_control_05_runtime import P2_B2_02_OPS, bind_p2_b2_02_effect
        if raw_effect.get("op") in P2_B2_02_OPS:
            bound_b2_02 = bind_p2_b2_02_effect(host, item, raw_effect)
            if bound_b2_02 is not None:
                return item, bound_b2_02
        from .draw_library_reverse_river_runtime import P2_B2_16_OPS, bind_p2_b2_16_effect
        if raw_effect.get("op") in P2_B2_16_OPS:
            bound = bind_p2_b2_16_effect(host, item, raw_effect)
        from .draw_library_04_runtime import P2_B2_05_OPS, bind_p2_b2_05_effect
        if raw_effect.get("op") in P2_B2_05_OPS:
            bound = bind_p2_b2_05_effect(host, item, raw_effect)
        from .draw_library_01_runtime import P2_B2_08_OPS, bind_p2_b2_08_effect
        if raw_effect.get("op") in P2_B2_08_OPS:
            bound = bind_p2_b2_08_effect(host, item, raw_effect)
        from .tokens_counters_01_runtime import P2_B2_17_OPS, bind_p2_b2_17_effect
        if raw_effect.get("op") in P2_B2_17_OPS:
            bound = bind_p2_b2_17_effect(host, item, raw_effect)
        from .tokens_counters_07_runtime import P2_B2_23_OPS, bind_p2_b2_23_effect
        if raw_effect.get("op") in P2_B2_23_OPS:
            bound = bind_p2_b2_23_effect(host, item, raw_effect)
        from .mana_casting_05_runtime import P2_B2_24_OPS, bind_p2_b2_24_effect
        if raw_effect.get("op") in P2_B2_24_OPS:
            bound_b2_24 = bind_p2_b2_24_effect(host, item, raw_effect)
            if bound_b2_24 is not None:
                return item, bound_b2_24
        from .tokens_counters_veronica_rose_runtime import P2_B2_49_OPS, bind_p2_b2_49_effect
        if raw_effect.get("op") in P2_B2_49_OPS:
            bound_b2_49 = bind_p2_b2_49_effect(host, item, raw_effect)
            if bound_b2_49 is not None:
                return item, bound_b2_49
        from .tokens_counters_gylwain_retether_runtime import P2_B3_07_OPS, bind_p2_b3_07_effect
        if raw_effect.get("op") in P2_B3_07_OPS:
            bound_b3_07 = bind_p2_b3_07_effect(host, item, raw_effect)
            if bound_b3_07 is not None:
                return item, bound_b3_07
        from .draw_library_05_runtime import P2_B3_14_OPS, bind_p2_b3_14_effect
        if raw_effect.get("op") in P2_B3_14_OPS:
            bound_b3_14 = bind_p2_b3_14_effect(host, item, raw_effect)
            if bound_b3_14 is not None:
                return item, bound_b3_14
        from .tokens_counters_mirror_rashmi_runtime import P2_B3_22_OPS, bind_p2_b3_22_effect
        if raw_effect.get("op") in P2_B3_22_OPS:
            bound_b3_22 = bind_p2_b3_22_effect(host, item, raw_effect)
            if bound_b3_22 is not None:
                return item, bound_b3_22
        from .mana_casting_03_runtime import P2_B2_47_OPS, bind_p2_b2_47_effect
        if raw_effect.get("op") in P2_B2_47_OPS:
            bound_b2_47 = bind_p2_b2_47_effect(host, item, raw_effect)
            if bound_b2_47 is not None:
                return item, bound_b2_47
        from .tokens_counters_02_runtime import P2_B2_10_OPS, bind_p2_b2_10_effect
        if raw_effect.get("op") in P2_B2_10_OPS:
            bound = bind_p2_b2_10_effect(host, item, raw_effect)
            if bound is not None:
                return item, bound
        from .modal_spells_death_displaced_runtime import P2_B2_12_OPS, bind_p2_b2_12_effect
        if raw_effect.get("op") in P2_B2_12_OPS:
            bound_b2_12 = bind_p2_b2_12_effect(host, item, raw_effect)
            if bound_b2_12 is not None:
                return item, bound_b2_12
        from .bounce_exile_01_runtime import P2_B2_14_OPS, bind_p2_b2_14_effect
        if raw_effect.get("op") in P2_B2_14_OPS:
            bound_b2_14 = bind_p2_b2_14_effect(host, item, raw_effect)
            if bound_b2_14 is not None:
                return item, bound_b2_14
        from .tokens_counters_girl_master_runtime import P2_B2_18_OPS, bind_p2_b2_18_effect
        if raw_effect.get("op") in P2_B2_18_OPS:
            bound_b2_18 = bind_p2_b2_18_effect(host, item, raw_effect)
            if bound_b2_18 is not None:
                return item, bound_b2_18
        from .damage_removal_01_runtime import P2_B2_13_OPS, bind_p2_b2_13_effect
        if raw_effect.get("op") in P2_B2_13_OPS:
            bound = bind_p2_b2_13_effect(host, item, raw_effect)
            if bound is not None:
                return item, bound
        from .combat_triggers_wayta_sergeant_runtime import P2_B2_25_OPS, bind_p2_b2_25_effect
        if raw_effect.get("op") in P2_B2_25_OPS:
            bound_b2_25 = bind_p2_b2_25_effect(host, item, raw_effect)
            if bound_b2_25 is not None:
                return item, bound_b2_25
        from .combat_triggers_03_runtime import P2_B2_27_OPS, bind_p2_b2_27_effect
        if raw_effect.get("op") in P2_B2_27_OPS:
            bound = bind_p2_b2_27_effect(host, item, raw_effect)
            if bound is not None:
                return item, bound
        from .draw_library_03_runtime import P2_B2_21_OPS, bind_p2_b2_21_effect
        if raw_effect.get("op") in P2_B2_21_OPS:
            bound_b2_21 = bind_p2_b2_21_effect(host, item, raw_effect)
            if bound_b2_21 is not None:
                return item, bound_b2_21
        from .tokens_counters_06_runtime import P2_B2_28_OPS, bind_p2_b2_28_effect
        if raw_effect.get("op") in P2_B2_28_OPS:
            bound = bind_p2_b2_28_effect(host, item, raw_effect)
        from .tokens_counters_13_runtime import P2_B2_30_OPS, bind_p2_b2_30_effect
        if raw_effect.get("op") in P2_B2_30_OPS:
            bound = bind_p2_b2_30_effect(host, item, raw_effect)
        from .mana_casting_02_runtime import P2_B2_34_OPS, bind_p2_b2_34_effect
        if raw_effect.get("op") in P2_B2_34_OPS:
            bound_b2_34 = bind_p2_b2_34_effect(host, item, raw_effect)
            if bound_b2_34 is not None:
                return item, bound_b2_34
        from .static_control_06_runtime import P2_B2_26_OPS, bind_p2_b2_26_effect
        if raw_effect.get("op") in P2_B2_26_OPS:
            bound = bind_p2_b2_26_effect(host, item, raw_effect)
        from .combat_triggers_04_runtime import P2_B2_31_OPS, bind_p2_b2_31_effect
        if raw_effect.get("op") in P2_B2_31_OPS:
            bound = bind_p2_b2_31_effect(host, item, raw_effect)
        from .tokens_counters_02_runtime import P2_B2_32_OPS, bind_p2_b2_32_effect
        if raw_effect.get("op") in P2_B2_32_OPS:
            bound = bind_p2_b2_32_effect(host, item, raw_effect)
        from .combat_triggers_05_runtime import P2_B2_35_OPS, bind_p2_b2_35_effect
        if raw_effect.get("op") in P2_B2_35_OPS:
            bound_b2_35 = bind_p2_b2_35_effect(host, item, raw_effect)
            if bound_b2_35 is not None:
                return item, bound_b2_35
        from .tokens_counters_05_runtime import P2_B2_29_OPS, bind_p2_b2_29_effect
        if raw_effect.get("op") in P2_B2_29_OPS:
            return item, bind_p2_b2_29_effect(host, item, raw_effect)
        from .draw_library_05_runtime import P2_B2_37_OPS, bind_p2_b2_37_effect
        if raw_effect.get("op") in P2_B2_37_OPS:
            bound_b2_37 = bind_p2_b2_37_effect(host, item, raw_effect)
            if bound_b2_37 is not None:
                return item, bound_b2_37
        from .mana_casting_bygone_adipose_runtime import P2_B2_43_OPS, bind_p2_b2_43_effect
        if raw_effect.get("op") in P2_B2_43_OPS:
            bound_b2_43 = bind_p2_b2_43_effect(host, item, raw_effect)
            if bound_b2_43 is not None:
                return item, bound_b2_43
        from .static_control_09_runtime import P2_B2_22_OPS, bind_p2_b2_22_effect
        if raw_effect.get("op") in P2_B2_22_OPS:
            bound = bind_p2_b2_22_effect(host, item, raw_effect)
        from .static_control_07_runtime import P2_B2_36_OPS, bind_p2_b2_36_effect
        if raw_effect.get("op") in P2_B2_36_OPS:
            bound = bind_p2_b2_36_effect(host, item, raw_effect)
        from .combat_triggers_otherworldly_lunar_runtime import P2_B2_41_OPS, bind_p2_b2_41_effect
        if raw_effect.get("op") in P2_B2_41_OPS:
            bound_b2_41 = bind_p2_b2_41_effect(host, item, raw_effect)
            if bound_b2_41 is not None:
                return item, bound_b2_41
        from .combat_triggers_17_runtime import P2_B3_11_OPS, bind_p2_b3_11_effect
        if raw_effect.get("op") in P2_B3_11_OPS:
            bound_b3_11 = bind_p2_b3_11_effect(host, item, raw_effect)
            if bound_b3_11 is not None:
                return item, bound_b3_11
        from .mana_casting_04_runtime import P2_B2_45_OPS, bind_p2_b2_45_effect
        if raw_effect.get("op") in P2_B2_45_OPS:
            bound = bind_p2_b2_45_effect(host, item, raw_effect)
            if bound is not None:
                return item, bound
        from .combat_triggers_bronzebeak_strax_runtime import P2_B2_39_OPS, bind_p2_b2_39_effect
        if raw_effect.get("op") in P2_B2_39_OPS:
            bound_b2_39 = bind_p2_b2_39_effect(host, item, raw_effect)
            if bound_b2_39 is not None:
                return item, bound_b2_39
        from .tokens_counters_12_runtime import P2_B2_53_OPS, bind_p2_b2_53_effect
        if raw_effect.get("op") in P2_B2_53_OPS:
            bound_b2_53 = bind_p2_b2_53_effect(host, item, raw_effect)
            if bound_b2_53 is not None:
                return item, bound_b2_53
        from .static_control_02_runtime import P2_B2_51_OPS, bind_p2_b2_51_effect
        if raw_effect.get("op") in P2_B2_51_OPS:
            bound = bind_p2_b2_51_effect(host, item, raw_effect)
        from .bounce_exile_02_runtime import P2_B2_33_OPS, bind_p2_b2_33_effect
        if raw_effect.get("op") in P2_B2_33_OPS:
            bound_b2_33 = bind_p2_b2_33_effect(host, item, raw_effect)
            if bound_b2_33 is not None:
                return item, bound_b2_33
        from .strata_scythe_runtime import STRATA_SCYTHE_OPS, bind_strata_scythe_effect
        if raw_effect.get("op") in STRATA_SCYTHE_OPS:
            bound_strata = bind_strata_scythe_effect(host, item, raw_effect)
            if bound_strata is not None:
                return item, bound_strata
        from .static_control_twelfth_valeyard_runtime import P2_B3_03_OPS, bind_p2_b3_03_effect
        if raw_effect.get("op") in P2_B3_03_OPS:
            bound_b3_03 = bind_p2_b3_03_effect(host, item, raw_effect)
            if bound_b3_03 is not None:
                return item, bound_b3_03
        from .static_control_14_runtime import P2_B3_15_OPS, bind_p2_b3_15_effect
        if raw_effect.get("op") in P2_B3_15_OPS:
            bound_b3_15 = bind_p2_b3_15_effect(host, item, raw_effect)
            if bound_b3_15 is not None:
                return item, bound_b3_15
        from .draw_library_plea_sail_runtime import P2_B3_16_OPS, bind_p2_b3_16_effect
        if raw_effect.get("op") in P2_B3_16_OPS:
            bound_b3_16 = bind_p2_b3_16_effect(host, item, raw_effect)
            if bound_b3_16 is not None:
                return item, bound_b3_16
        from .damage_removal_enter_explosion_runtime import P2_B3_27_OPS, bind_p2_b3_27_effect
        if raw_effect.get("op") in P2_B3_27_OPS:
            bound_b3_27 = bind_p2_b3_27_effect(host, item, raw_effect)
            if bound_b3_27 is not None:
                return item, bound_b3_27
        from .mana_casting_01_runtime import P2_B3_39_OPS, bind_p2_b3_39_effect
        if raw_effect.get("op") in P2_B3_39_OPS:
            bound_b3_39 = bind_p2_b3_39_effect(host, item, raw_effect)
            if bound_b3_39 is not None:
                return item, bound_b3_39
        from .bounce_exile_journey_psionic_runtime import P2_B3_41_OPS, bind_p2_b3_41_effect
        if raw_effect.get("op") in P2_B3_41_OPS:
            bound_b3_41 = bind_p2_b3_41_effect(host, item, raw_effect)
            if bound_b3_41 is not None:
                return item, bound_b3_41
        from .combat_triggers_15_runtime import P2_B3_38_OPS, bind_p2_b3_38_effect
        if raw_effect.get("op") in P2_B3_38_OPS:
            bound_b3_38 = bind_p2_b3_38_effect(host, item, raw_effect)
            if bound_b3_38 is not None:
                return item, bound_b3_38
        from .static_control_09_runtime import P2_B3_32_OPS, bind_p2_b3_32_effect
        if raw_effect.get("op") in P2_B3_32_OPS:
            bound_b3_32 = bind_p2_b3_32_effect(host, item, raw_effect)
            if bound_b3_32 is not None:
                return item, bound_b3_32
        from .mana_casting_cryptek_epistolary_runtime import P2_B3_33_OPS, bind_p2_b3_33_effect
        if raw_effect.get("op") in P2_B3_33_OPS:
            bound_b3_33 = bind_p2_b3_33_effect(host, item, raw_effect)
            if bound_b3_33 is not None:
                return item, bound_b3_33
        from .tokens_counters_denry_exotic_runtime import P2_B3_45_OPS, bind_p2_b3_45_effect
        if raw_effect.get("op") in P2_B3_45_OPS:
            bound_b3_45 = bind_p2_b3_45_effect(host, item, raw_effect)
            if bound_b3_45 is not None:
                return item, bound_b3_45
        from .damage_removal_goblin_runtime import P2_B3_54_OPS, bind_p2_b3_54_effect
        if raw_effect.get("op") in P2_B3_54_OPS:
            bound_b3_54 = bind_p2_b3_54_effect(host, item, raw_effect)
            if bound_b3_54 is not None:
                return item, bound_b3_54
        from .static_control_03_runtime import P2_B3_40_OPS, bind_p2_b3_40_effect
        if raw_effect.get("op") in P2_B3_40_OPS:
            bound_b3_40 = bind_p2_b3_40_effect(host, item, raw_effect)
            if bound_b3_40 is not None:
                return item, bound_b3_40
        from .tokens_counters_11_runtime import P2_B3_42_OPS, bind_p2_b3_42_effect
        if raw_effect.get("op") in P2_B3_42_OPS:
            bound_b3_42 = bind_p2_b3_42_effect(host, item, raw_effect)
            if bound_b3_42 is not None:
                return item, bound_b3_42
        from .tokens_counters_16_runtime import P2_B3_43_OPS, bind_p2_b3_43_effect
        if raw_effect.get("op") in P2_B3_43_OPS:
            bound_b3_43 = bind_p2_b3_43_effect(host, item, raw_effect)
            if bound_b3_43 is not None:
                return item, bound_b3_43
        from .static_control_10_runtime import P2_B3_34_OPS, bind_p2_b3_34_effect
        if raw_effect.get("op") in P2_B3_34_OPS:
            bound_b3_34 = bind_p2_b3_34_effect(host, item, raw_effect)
            if bound_b3_34 is not None:
                return item, bound_b3_34
        from .bounce_exile_ruinous_number_runtime import P2_B3_37_OPS, bind_p2_b3_37_effect
        if raw_effect.get("op") in P2_B3_37_OPS:
            bound_b3_37 = bind_p2_b3_37_effect(host, item, raw_effect)
            if bound_b3_37 is not None:
                return item, bound_b3_37
        from .draw_library_09_runtime import P2_B3_59_OPS, bind_p2_b3_59_effect
        if raw_effect.get("op") in P2_B3_59_OPS:
            bound_b3_59 = bind_p2_b3_59_effect(host, item, raw_effect)
            if bound_b3_59 is not None:
                return item, bound_b3_59
        from .tokens_counters_01_runtime import P2_B4_04_OPS, bind_p2_b4_04_effect
        if raw_effect.get("op") in P2_B4_04_OPS:
            bound_b4_04 = bind_p2_b4_04_effect(host, item, raw_effect)
            if bound_b4_04 is not None:
                return item, bound_b4_04
        from .static_control_sigardian_undead_runtime import P2_B4_10_OPS, bind_p2_b4_10_effect
        if raw_effect.get("op") in P2_B4_10_OPS:
            bound_b4_10 = bind_p2_b4_10_effect(host, item, raw_effect)
            if bound_b4_10 is not None:
                return item, bound_b4_10
        from .combat_triggers_10_runtime import P2_B4_01_OPS, bind_p2_b4_01_effect
        if raw_effect.get("op") in P2_B4_01_OPS:
            bound_b4_01 = bind_p2_b4_01_effect(host, item, raw_effect)
            if bound_b4_01 is not None:
                return item, bound_b4_01
        from .damage_removal_05_runtime import P2_B4_14_OPS, bind_p2_b4_14_effect
        if raw_effect.get("op") in P2_B4_14_OPS:
            bound_b4_14 = bind_p2_b4_14_effect(host, item, raw_effect)
            if bound_b4_14 is not None:
                return item, bound_b4_14
        from .static_control_fiery_frenetic_runtime import P2_B3_53_OPS, bind_p2_b3_53_effect
        if raw_effect.get("op") in P2_B3_53_OPS:
            bound_b3_53 = bind_p2_b3_53_effect(host, item, raw_effect)
            if bound_b3_53 is not None:
                return item, bound_b3_53
        from .static_control_11_runtime import P2_B3_56_OPS, bind_p2_b3_56_effect
        if raw_effect.get("op") in P2_B3_56_OPS:
            bound_b3_56 = bind_p2_b3_56_effect(host, item, raw_effect)
            if bound_b3_56 is not None:
                return item, bound_b3_56
        from .combat_triggers_04_runtime import P2_B3_47_OPS, bind_p2_b3_47_effect
        if raw_effect.get("op") in P2_B3_47_OPS:
            bound_b3_47 = bind_p2_b3_47_effect(host, item, raw_effect)
            if bound_b3_47 is not None:
                return item, bound_b3_47
        from .draw_library_zurzoth_crooked_runtime import P2_B3_52_OPS, bind_p2_b3_52_effect
        if raw_effect.get("op") in P2_B3_52_OPS:
            bound_b3_52 = bind_p2_b3_52_effect(host, item, raw_effect)
            if bound_b3_52 is not None:
                return item, bound_b3_52
        from .damage_removal_make_master_runtime import P2_B3_48_OPS, bind_p2_b3_48_effect
        if raw_effect.get("op") in P2_B3_48_OPS:
            bound_b3_48 = bind_p2_b3_48_effect(host, item, raw_effect)
            if bound_b3_48 is not None:
                return item, bound_b3_48
        from .combat_triggers_01_runtime import P2_B3_46_OPS, bind_p2_b3_46_effect
        if raw_effect.get("op") in P2_B3_46_OPS:
            bound_b3_46 = bind_p2_b3_46_effect(host, item, raw_effect)
            if bound_b3_46 is not None:
                return item, bound_b3_46
        from .modal_spells_01_runtime import P2_B3_49_OPS, bind_p2_b3_49_effect
        if raw_effect.get("op") in P2_B3_49_OPS:
            bound_b3_49 = bind_p2_b3_49_effect(host, item, raw_effect)
            if bound_b3_49 is not None:
                return item, bound_b3_49
        from .damage_removal_02_runtime import P2_B3_55_OPS, bind_p2_b3_55_effect
        if raw_effect.get("op") in P2_B3_55_OPS:
            bound_b3_55 = bind_p2_b3_55_effect(host, item, raw_effect)
            if bound_b3_55 is not None:
                return item, bound_b3_55
        from .static_control_risky_squee_runtime import P2_B3_58_OPS, bind_p2_b3_58_effect
        if raw_effect.get("op") in P2_B3_58_OPS:
            bound_b3_58 = bind_p2_b3_58_effect(host, item, raw_effect)
            if bound_b3_58 is not None:
                return item, bound_b3_58
        from .combat_triggers_protection_sizzling_runtime import P2_B3_50_OPS, bind_p2_b3_50_effect
        if raw_effect.get("op") in P2_B3_50_OPS:
            bound_b3_50 = bind_p2_b3_50_effect(host, item, raw_effect)
            if bound_b3_50 is not None:
                return item, bound_b3_50
        from .static_control_mogg_planar_runtime import P2_B3_57_OPS, bind_p2_b3_57_effect
        if raw_effect.get("op") in P2_B3_57_OPS:
            bound_b3_57 = bind_p2_b3_57_effect(host, item, raw_effect)
            if bound_b3_57 is not None:
                return item, bound_b3_57
        from .static_control_07_runtime import P2_B3_60_OPS, bind_p2_b3_60_effect
        if raw_effect.get("op") in P2_B3_60_OPS:
            bound_b3_60 = bind_p2_b3_60_effect(host, item, raw_effect)
            if bound_b3_60 is not None:
                return item, bound_b3_60
        from .life_of_the_party_runtime import LIFE_OF_THE_PARTY_OPS, bind_life_of_the_party_effect
        if raw_effect.get("op") in LIFE_OF_THE_PARTY_OPS:
            bound_lotp = bind_life_of_the_party_effect(host, item, raw_effect)
            if bound_lotp is not None:
                return item, bound_lotp
        from .bounce_exile_vivien_zndrsplt_runtime import P2_B3_51_OPS, bind_p2_b3_51_effect
        if raw_effect.get("op") in P2_B3_51_OPS:
            bound_b3_51 = bind_p2_b3_51_effect(host, item, raw_effect)
            if bound_b3_51 is not None:
                return item, bound_b3_51
        from .static_control_falkenrath_flood_runtime import P2_B4_02_OPS, bind_p2_b4_02_effect
        if raw_effect.get("op") in P2_B4_02_OPS:
            bound_b4_02 = bind_p2_b4_02_effect(host, item, raw_effect)
            if bound_b4_02 is not None:
                return item, bound_b4_02
        from .damage_removal_celebrate_celestial_runtime import P2_B4_07_OPS, bind_p2_b4_07_effect
        if raw_effect.get("op") in P2_B4_07_OPS:
            bound_b4_07 = bind_p2_b4_07_effect(host, item, raw_effect)
            if bound_b4_07 is not None:
                return item, bound_b4_07
        from .draw_library_arcane_bag_runtime import P2_B4_11_OPS, bind_p2_b4_11_effect
        if raw_effect.get("op") in P2_B4_11_OPS:
            bound_b4_11 = bind_p2_b4_11_effect(host, item, raw_effect)
            if bound_b4_11 is not None:
                return item, bound_b4_11
        from .reanimate_graveyard_sinister_sudden_runtime import P2_B4_05_OPS, bind_p2_b4_05_effect
        if raw_effect.get("op") in P2_B4_05_OPS:
            bound_b4_05 = bind_p2_b4_05_effect(host, item, raw_effect)
            if bound_b4_05 is not None:
                return item, bound_b4_05
        from .tokens_counters_urge_biogenic_runtime import P2_B4_06_OPS, bind_p2_b4_06_effect
        if raw_effect.get("op") in P2_B4_06_OPS:
            bound_b4_06 = bind_p2_b4_06_effect(host, item, raw_effect)
            if bound_b4_06 is not None:
                return item, bound_b4_06
        from .damage_removal_01_runtime import P2_B4_08_OPS, bind_p2_b4_08_effect
        if raw_effect.get("op") in P2_B4_08_OPS:
            bound_b4_08 = bind_p2_b4_08_effect(host, item, raw_effect)
            if bound_b4_08 is not None:
                return item, bound_b4_08
        from .draw_library_08_runtime import P2_B4_15_OPS, bind_p2_b4_15_effect
        if raw_effect.get("op") in P2_B4_15_OPS:
            bound_b4_15 = bind_p2_b4_15_effect(host, item, raw_effect)
            if bound_b4_15 is not None:
                return item, bound_b4_15
        from .static_control_14_runtime import P2_B4_16_OPS, bind_p2_b4_16_effect
        if raw_effect.get("op") in P2_B4_16_OPS:
            bound_b4_16 = bind_p2_b4_16_effect(host, item, raw_effect)
            if bound_b4_16 is not None:
                return item, bound_b4_16
        from .draw_library_03_runtime import P2_B4_03_OPS, bind_p2_b4_03_effect
        if raw_effect.get("op") in P2_B4_03_OPS:
            bound_b4_03 = bind_p2_b4_03_effect(host, item, raw_effect)
            if bound_b4_03 is not None:
                return item, bound_b4_03
        from .reanimate_graveyard_ghouls_hour_runtime import P2_B4_09_OPS, bind_p2_b4_09_effect
        if raw_effect.get("op") in P2_B4_09_OPS:
            bound_b4_09 = bind_p2_b4_09_effect(host, item, raw_effect)
            if bound_b4_09 is not None:
                return item, bound_b4_09
        from .draw_library_danse_diviner_runtime import P2_B4_13_OPS, bind_p2_b4_13_effect
        if raw_effect.get("op") in P2_B4_13_OPS:
            bound_b4_13 = bind_p2_b4_13_effect(host, item, raw_effect)
            if bound_b4_13 is not None:
                return item, bound_b4_13
        from .tokens_counters_06_runtime import P2_B4_17_OPS, bind_p2_b4_17_effect
        if raw_effect.get("op") in P2_B4_17_OPS:
            bound_b4_17 = bind_p2_b4_17_effect(host, item, raw_effect)
            if bound_b4_17 is not None:
                return item, bound_b4_17
        from .damage_removal_valiant_vrondiss_runtime import P2_B4_18_OPS, bind_p2_b4_18_effect
        if raw_effect.get("op") in P2_B4_18_OPS:
            bound_b4_18 = bind_p2_b4_18_effect(host, item, raw_effect)
            if bound_b4_18 is not None:
                return item, bound_b4_18
        from .draw_library_08_runtime import P2_B4_23_OPS, bind_p2_b4_23_effect
        if raw_effect.get("op") in P2_B4_23_OPS:
            bound_b4_23 = bind_p2_b4_23_effect(host, item, raw_effect)
            if bound_b4_23 is not None:
                return item, bound_b4_23
        from .tokens_counters_13_runtime import P2_B4_19_OPS, bind_p2_b4_19_effect
        if raw_effect.get("op") in P2_B4_19_OPS:
            bound_b4_19 = bind_p2_b4_19_effect(host, item, raw_effect)
            if bound_b4_19 is not None:
                return item, bound_b4_19
        from .combat_triggers_berserker_chaos_runtime import P2_B4_12_OPS, bind_p2_b4_12_effect
        if raw_effect.get("op") in P2_B4_12_OPS:
            bound_b4_12 = bind_p2_b4_12_effect(host, item, raw_effect)
            if bound_b4_12 is not None:
                return item, bound_b4_12
        from .bounce_exile_living_muse_runtime import P2_B4_20_OPS, bind_p2_b4_20_effect
        if raw_effect.get("op") in P2_B4_20_OPS:
            bound_b4_20 = bind_p2_b4_20_effect(host, item, raw_effect)
            if bound_b4_20 is not None:
                return item, bound_b4_20
        from .combat_triggers_14_runtime import P2_B4_25_OPS, bind_p2_b4_25_effect
        if raw_effect.get("op") in P2_B4_25_OPS:
            bound_b4_25 = bind_p2_b4_25_effect(host, item, raw_effect)
            if bound_b4_25 is not None:
                return item, bound_b4_25
        from .tokens_counters_03_runtime import P2_B4_30_OPS, bind_p2_b4_30_effect
        if raw_effect.get("op") in P2_B4_30_OPS:
            bound_b4_30 = bind_p2_b4_30_effect(host, item, raw_effect)
            if bound_b4_30 is not None:
                return item, bound_b4_30
        from .damage_removal_channeled_crystalline_runtime import P2_B4_26_OPS, bind_p2_b4_26_effect
        if raw_effect.get("op") in P2_B4_26_OPS:
            bound_b4_26 = bind_p2_b4_26_effect(host, item, raw_effect)
            if bound_b4_26 is not None:
                return item, bound_b4_26
        from .static_control_prismatic_rayami_runtime import P2_B4_33_OPS, bind_p2_b4_33_effect
        if raw_effect.get("op") in P2_B4_33_OPS:
            bound_b4_33 = bind_p2_b4_33_effect(host, item, raw_effect)
            if bound_b4_33 is not None:
                return item, bound_b4_33
        from .tokens_counters_curious_decoy_runtime import P2_B4_27_OPS, bind_p2_b4_27_effect
        if raw_effect.get("op") in P2_B4_27_OPS:
            bound_b4_27 = bind_p2_b4_27_effect(host, item, raw_effect)
            if bound_b4_27 is not None:
                return item, bound_b4_27
        from .combat_triggers_13_runtime import P2_B4_28_OPS, bind_p2_b4_28_effect
        if raw_effect.get("op") in P2_B4_28_OPS:
            bound_b4_28 = bind_p2_b4_28_effect(host, item, raw_effect)
            if bound_b4_28 is not None:
                return item, bound_b4_28
        from .bounce_exile_02_runtime import P2_B4_32_OPS, bind_p2_b4_32_effect
        if raw_effect.get("op") in P2_B4_32_OPS:
            bound_b4_32 = bind_p2_b4_32_effect(host, item, raw_effect)
            if bound_b4_32 is not None:
                return item, bound_b4_32
        from .modal_spells_road_runic_runtime import P2_B4_34_OPS, bind_p2_b4_34_effect
        if raw_effect.get("op") in P2_B4_34_OPS:
            bound_b4_34 = bind_p2_b4_34_effect(host, item, raw_effect)
            if bound_b4_34 is not None:
                return item, bound_b4_34
        from .static_control_wall_gyrus_runtime import P2_B4_35_OPS, bind_p2_b4_35_effect
        if raw_effect.get("op") in P2_B4_35_OPS:
            bound_b4_35 = bind_p2_b4_35_effect(host, item, raw_effect)
            if bound_b4_35 is not None:
                return item, bound_b4_35
        from .combat_triggers_07_runtime import P2_B4_37_OPS, bind_p2_b4_37_effect
        if raw_effect.get("op") in P2_B4_37_OPS:
            bound_b4_37 = bind_p2_b4_37_effect(host, item, raw_effect)
            if bound_b4_37 is not None:
                return item, bound_b4_37
        from .damage_removal_04_runtime import P2_B4_46_OPS, bind_p2_b4_46_effect
        if raw_effect.get("op") in P2_B4_46_OPS:
            bound_b4_46 = bind_p2_b4_46_effect(host, item, raw_effect)
            if bound_b4_46 is not None:
                return item, bound_b4_46
        from .static_control_nemesis_pollen_runtime import P2_B4_59_OPS, bind_p2_b4_59_effect
        if raw_effect.get("op") in P2_B4_59_OPS:
            bound_b4_59 = bind_p2_b4_59_effect(host, item, raw_effect)
            if bound_b4_59 is not None:
                return item, bound_b4_59
        from .damage_removal_capricious_cruel_runtime import P2_B4_49_OPS, bind_p2_b4_49_effect
        if raw_effect.get("op") in P2_B4_49_OPS:
            bound_b4_49 = bind_p2_b4_49_effect(host, item, raw_effect)
            if bound_b4_49 is not None:
                return item, bound_b4_49
        from .tokens_counters_tempt_widespread_runtime import P2_B4_56_OPS, bind_p2_b4_56_effect
        if raw_effect.get("op") in P2_B4_56_OPS:
            bound_b4_56 = bind_p2_b4_56_effect(host, item, raw_effect)
            if bound_b4_56 is not None:
                return item, bound_b4_56
        from .damage_removal_lash_martyr_runtime import P2_B4_58_OPS, bind_p2_b4_58_effect
        if raw_effect.get("op") in P2_B4_58_OPS:
            bound_b4_58 = bind_p2_b4_58_effect(host, item, raw_effect)
            if bound_b4_58 is not None:
                return item, bound_b4_58
        from .draw_library_blatant_firemind_runtime import P2_B4_45_OPS, bind_p2_b4_45_effect
        if raw_effect.get("op") in P2_B4_45_OPS:
            bound_b4_45 = bind_p2_b4_45_effect(host, item, raw_effect)
            if bound_b4_45 is not None:
                return item, bound_b4_45
        from .static_control_progenitor_read_runtime import P2_B4_42_OPS, bind_p2_b4_42_effect
        if raw_effect.get("op") in P2_B4_42_OPS:
            bound_b4_42 = bind_p2_b4_42_effect(host, item, raw_effect)
            if bound_b4_42 is not None:
                return item, bound_b4_42
        from .damage_removal_fiery_fireball_runtime import P2_B4_50_OPS, bind_p2_b4_50_effect
        if raw_effect.get("op") in P2_B4_50_OPS:
            bound_b4_50 = bind_p2_b4_50_effect(host, item, raw_effect)
            if bound_b4_50 is not None:
                return item, bound_b4_50
        from .static_control_08_runtime import P2_B4_47_OPS, bind_p2_b4_47_effect
        if raw_effect.get("op") in P2_B4_47_OPS:
            bound_b4_47 = bind_p2_b4_47_effect(host, item, raw_effect)
            if bound_b4_47 is not None:
                return item, bound_b4_47
        from .static_control_mystic_order_runtime import P2_B4_53_OPS, bind_p2_b4_53_effect
        if raw_effect.get("op") in P2_B4_53_OPS:
            bound_b4_53 = bind_p2_b4_53_effect(host, item, raw_effect)
            if bound_b4_53 is not None:
                return item, bound_b4_53
        from .reanimate_graveyard_reincarnation_serene_runtime import P2_B4_54_OPS, bind_p2_b4_54_effect
        if raw_effect.get("op") in P2_B4_54_OPS:
            bound_b4_54 = bind_p2_b4_54_effect(host, item, raw_effect)
            if bound_b4_54 is not None:
                return item, bound_b4_54
        from .damage_removal_ashes_magus_runtime import P2_B4_51_OPS, bind_p2_b4_51_effect
        if raw_effect.get("op") in P2_B4_51_OPS:
            bound_b4_51 = bind_p2_b4_51_effect(host, item, raw_effect)
            if bound_b4_51 is not None:
                return item, bound_b4_51
        from .tokens_counters_07_runtime import P2_B4_52_OPS, bind_p2_b4_52_effect
        if raw_effect.get("op") in P2_B4_52_OPS:
            bound_b4_52 = bind_p2_b4_52_effect(host, item, raw_effect)
            if bound_b4_52 is not None:
                return item, bound_b4_52
        from .static_control_04_runtime import P2_B4_60_OPS, bind_p2_b4_60_effect
        if raw_effect.get("op") in P2_B4_60_OPS:
            bound_b4_60 = bind_p2_b4_60_effect(host, item, raw_effect)
            if bound_b4_60 is not None:
                return item, bound_b4_60
        from .damage_removal_sudden_tempt_runtime import P2_B4_55_OPS, bind_p2_b4_55_effect
        if raw_effect.get("op") in P2_B4_55_OPS:
            bound_b4_55 = bind_p2_b4_55_effect(host, item, raw_effect)
            if bound_b4_55 is not None:
                return item, bound_b4_55
        from .tokens_counters_10_runtime import P2_B4_57_OPS, bind_p2_b4_57_effect
        if raw_effect.get("op") in P2_B4_57_OPS:
            bound_b4_57 = bind_p2_b4_57_effect(host, item, raw_effect)
            if bound_b4_57 is not None:
                return item, bound_b4_57
        from .combat_triggers_08_runtime import P2_B5_06_OPS, bind_p2_b5_06_effect
        if raw_effect.get("op") in P2_B5_06_OPS:
            bound_b5_06 = bind_p2_b5_06_effect(host, item, raw_effect)
            if bound_b5_06 is not None:
                return item, bound_b5_06
        from .combat_triggers_03_runtime import P2_B5_17_OPS, bind_p2_b5_17_effect
        if raw_effect.get("op") in P2_B5_17_OPS:
            bound_b5_17 = bind_p2_b5_17_effect(host, item, raw_effect)
            if bound_b5_17 is not None:
                return item, bound_b5_17
        from .bounce_exile_cruel_doomfall_runtime import P2_B5_15_OPS, bind_p2_b5_15_effect
        if raw_effect.get("op") in P2_B5_15_OPS:
            bound_b5_15 = bind_p2_b5_15_effect(host, item, raw_effect)
            if bound_b5_15 is not None:
                return item, bound_b5_15
        from .damage_removal_06_runtime import P2_B5_26_OPS, bind_p2_b5_26_effect
        if raw_effect.get("op") in P2_B5_26_OPS:
            bound_b5_26 = bind_p2_b5_26_effect(host, item, raw_effect)
            if bound_b5_26 is not None:
                return item, bound_b5_26
        from .mana_casting_requiting_magical_runtime import P2_B5_36_OPS, bind_p2_b5_36_effect
        if raw_effect.get("op") in P2_B5_36_OPS:
            bound_b5_36 = bind_p2_b5_36_effect(host, item, raw_effect)
            if bound_b5_36 is not None:
                return item, bound_b5_36
        from .draw_library_roku_stand_runtime import P2_B5_46_OPS, bind_p2_b5_46_effect
        if raw_effect.get("op") in P2_B5_46_OPS:
            bound_b5_46 = bind_p2_b5_46_effect(host, item, raw_effect)
            if bound_b5_46 is not None:
                return item, bound_b5_46
        from .combat_triggers_10_runtime import P2_B6_06_OPS, bind_p2_b6_06_effect
        if raw_effect.get("op") in P2_B6_06_OPS:
            bound_b6_06 = bind_p2_b6_06_effect(host, item, raw_effect)
            if bound_b6_06 is not None:
                return item, bound_b6_06
        from .tokens_counters_08_runtime import P2_B5_52_OPS, bind_p2_b5_52_effect
        if raw_effect.get("op") in P2_B5_52_OPS:
            bound_b5_52 = bind_p2_b5_52_effect(host, item, raw_effect)
            if bound_b5_52 is not None:
                return item, bound_b5_52
        from .draw_library_07_runtime import P2_B5_51_OPS, bind_p2_b5_51_effect
        if raw_effect.get("op") in P2_B5_51_OPS:
            bound_b5_51 = bind_p2_b5_51_effect(host, item, raw_effect)
            if bound_b5_51 is not None:
                return item, bound_b5_51
        from .combat_triggers_08_runtime import P2_B5_53_OPS, bind_p2_b5_53_effect
        if raw_effect.get("op") in P2_B5_53_OPS:
            bound_b5_53 = bind_p2_b5_53_effect(host, item, raw_effect)
            if bound_b5_53 is not None:
                return item, bound_b5_53
        from .mana_casting_06_runtime import P2_B5_54_OPS, bind_p2_b5_54_effect
        if raw_effect.get("op") in P2_B5_54_OPS:
            bound_b5_54 = bind_p2_b5_54_effect(host, item, raw_effect)
            if bound_b5_54 is not None:
                return item, bound_b5_54
        from .combat_triggers_slimy_battlefield_runtime import P2_B6_01_OPS, bind_p2_b6_01_effect
        if raw_effect.get("op") in P2_B6_01_OPS:
            bound_b6_01 = bind_p2_b6_01_effect(host, item, raw_effect)
            if bound_b6_01 is not None:
                return item, bound_b6_01
        from .combat_triggers_15_runtime import P2_B5_33_OPS, bind_p2_b5_33_effect
        if raw_effect.get("op") in P2_B5_33_OPS:
            bound_b5_33 = bind_p2_b5_33_effect(host, item, raw_effect)
            if bound_b5_33 is not None:
                return item, bound_b5_33
        from .static_control_12_runtime import P2_B5_39_OPS, bind_p2_b5_39_effect
        if raw_effect.get("op") in P2_B5_39_OPS:
            bound_b5_39 = bind_p2_b5_39_effect(host, item, raw_effect)
            if bound_b5_39 is not None:
                return item, bound_b5_39
        from .static_control_12_runtime import P2_B5_37_OPS, bind_p2_b5_37_effect
        if raw_effect.get("op") in P2_B5_37_OPS:
            bound_b5_37 = bind_p2_b5_37_effect(host, item, raw_effect)
            if bound_b5_37 is not None:
                return item, bound_b5_37
        from .damage_removal_band_time_runtime import P2_B5_60_OPS, bind_p2_b5_60_effect
        if raw_effect.get("op") in P2_B5_60_OPS:
            bound_b5_60 = bind_p2_b5_60_effect(host, item, raw_effect)
            if bound_b5_60 is not None:
                return item, bound_b5_60
        from .static_control_joraga_fiery_runtime import P2_B5_59_OPS, bind_p2_b5_59_effect
        if raw_effect.get("op") in P2_B5_59_OPS:
            bound_b5_59 = bind_p2_b5_59_effect(host, item, raw_effect)
            if bound_b5_59 is not None:
                return item, bound_b5_59
        from .tokens_counters_adventure_defend_runtime import P2_B6_08_OPS, bind_p2_b6_08_effect
        if raw_effect.get("op") in P2_B6_08_OPS:
            bound_b6_08 = bind_p2_b6_08_effect(host, item, raw_effect)
            if bound_b6_08 is not None:
                return item, bound_b6_08
        from .static_control_08_runtime import P2_B6_07_OPS, bind_p2_b6_07_effect
        if raw_effect.get("op") in P2_B6_07_OPS:
            bound_b6_07 = bind_p2_b6_07_effect(host, item, raw_effect)
            if bound_b6_07 is not None:
                return item, bound_b6_07
        from .mana_casting_09_runtime import P2_B6_12_OPS, bind_p2_b6_12_effect
        if raw_effect.get("op") in P2_B6_12_OPS:
            bound_b6_12 = bind_p2_b6_12_effect(host, item, raw_effect)
            if bound_b6_12 is not None:
                return item, bound_b6_12
        from .mana_casting_kaervek_laughing_runtime import P2_B6_19_OPS, bind_p2_b6_19_effect
        if raw_effect.get("op") in P2_B6_19_OPS:
            bound_b6_19 = bind_p2_b6_19_effect(host, item, raw_effect)
            if bound_b6_19 is not None:
                return item, bound_b6_19
        from .damage_removal_thunder_auditore_runtime import P2_B6_22_OPS, bind_p2_b6_22_effect
        if raw_effect.get("op") in P2_B6_22_OPS:
            bound_b6_22 = bind_p2_b6_22_effect(host, item, raw_effect)
            if bound_b6_22 is not None:
                return item, bound_b6_22
        from .static_control_battlefield_misthios_runtime import P2_B6_23_OPS, bind_p2_b6_23_effect
        if raw_effect.get("op") in P2_B6_23_OPS:
            bound_b6_23 = bind_p2_b6_23_effect(host, item, raw_effect)
            if bound_b6_23 is not None:
                return item, bound_b6_23
        from .tokens_counters_rooftop_afterlife_runtime import P2_B6_24_OPS, bind_p2_b6_24_effect
        if raw_effect.get("op") in P2_B6_24_OPS:
            bound_b6_24 = bind_p2_b6_24_effect(host, item, raw_effect)
            if bound_b6_24 is not None:
                return item, bound_b6_24
        from .combat_triggers_12_runtime import P2_B6_25_OPS, bind_p2_b6_25_effect
        if raw_effect.get("op") in P2_B6_25_OPS:
            bound_b6_25 = bind_p2_b6_25_effect(host, item, raw_effect)
            if bound_b6_25 is not None:
                return item, bound_b6_25
        from .damage_removal_corporeal_covetous_runtime import P2_B6_26_OPS, bind_p2_b6_26_effect
        if raw_effect.get("op") in P2_B6_26_OPS:
            bound_b6_26 = bind_p2_b6_26_effect(host, item, raw_effect)
            if bound_b6_26 is not None:
                return item, bound_b6_26
        from .static_control_elrond_fear_runtime import P2_B6_27_OPS, bind_p2_b6_27_effect
        if raw_effect.get("op") in P2_B6_27_OPS:
            bound_b6_27 = bind_p2_b6_27_effect(host, item, raw_effect)
            if bound_b6_27 is not None:
                return item, bound_b6_27
        from .combat_triggers_storm_foray_runtime import P2_B6_30_OPS, bind_p2_b6_30_effect
        if raw_effect.get("op") in P2_B6_30_OPS:
            bound_b6_30 = bind_p2_b6_30_effect(host, item, raw_effect)
            if bound_b6_30 is not None:
                return item, bound_b6_30
        from .damage_removal_witnesses_projektor_runtime import P2_B6_20_OPS, bind_p2_b6_20_effect
        if raw_effect.get("op") in P2_B6_20_OPS:
            bound_b6_20 = bind_p2_b6_20_effect(host, item, raw_effect)
            if bound_b6_20 is not None:
                return item, bound_b6_20
        from .modal_spells_glorfindel_gorbag_runtime import P2_B6_28_OPS, bind_p2_b6_28_effect
        if raw_effect.get("op") in P2_B6_28_OPS:
            bound_b6_28 = bind_p2_b6_28_effect(host, item, raw_effect)
            if bound_b6_28 is not None:
                return item, bound_b6_28
        from .tokens_counters_12_runtime import P2_B6_29_OPS, bind_p2_b6_29_effect
        if raw_effect.get("op") in P2_B6_29_OPS:
            bound_b6_29 = bind_p2_b6_29_effect(host, item, raw_effect)
            if bound_b6_29 is not None:
                return item, bound_b6_29
        from .tokens_counters_casey_donatello_runtime import P2_B5_38_OPS, bind_p2_b5_38_effect
        if raw_effect.get("op") in P2_B5_38_OPS:
            bound_b5_38 = bind_p2_b5_38_effect(host, item, raw_effect)
            if bound_b5_38 is not None:
                return item, bound_b5_38
        from .damage_removal_06_runtime import P2_B5_03_OPS, bind_p2_b5_03_effect
        if raw_effect.get("op") in P2_B5_03_OPS:
            bound_b5_03 = bind_p2_b5_03_effect(host, item, raw_effect)
            if bound_b5_03 is not None:
                return item, bound_b5_03
        from .static_control_06_runtime import P2_B5_18_OPS, bind_p2_b5_18_effect
        if raw_effect.get("op") in P2_B5_18_OPS:
            bound_b5_18 = bind_p2_b5_18_effect(host, item, raw_effect)
            if bound_b5_18 is not None:
                return item, bound_b5_18
        from .bounce_exile_whirlpool_hallow_runtime import P2_B5_02_OPS, bind_p2_b5_02_effect
        if raw_effect.get("op") in P2_B5_02_OPS:
            bound_b5_02 = bind_p2_b5_02_effect(host, item, raw_effect)
            if bound_b5_02 is not None:
                return item, bound_b5_02
        from .combat_triggers_atlantis_aunt_runtime import P2_B5_19_OPS, bind_p2_b5_19_effect
        if raw_effect.get("op") in P2_B5_19_OPS:
            bound_b5_19 = bind_p2_b5_19_effect(host, item, raw_effect)
            if bound_b5_19 is not None:
                return item, bound_b5_19
        from .static_control_good_cantankerous_runtime import P2_B5_05_OPS, bind_p2_b5_05_effect
        if raw_effect.get("op") in P2_B5_05_OPS:
            bound_b5_05 = bind_p2_b5_05_effect(host, item, raw_effect)
            if bound_b5_05 is not None:
                return item, bound_b5_05
        from .damage_removal_03_runtime import P2_B5_01_OPS, bind_p2_b5_01_effect
        if raw_effect.get("op") in P2_B5_01_OPS:
            bound_b5_01 = bind_p2_b5_01_effect(host, item, raw_effect)
            if bound_b5_01 is not None:
                return item, bound_b5_01
        from .static_control_doctor_la_runtime import P2_B5_08_OPS, bind_p2_b5_08_effect
        if raw_effect.get("op") in P2_B5_08_OPS:
            bound_b5_08 = bind_p2_b5_08_effect(host, item, raw_effect)
            if bound_b5_08 is not None:
                return item, bound_b5_08
        from .tokens_counters_14_runtime import P2_B5_09_OPS, bind_p2_b5_09_effect
        if raw_effect.get("op") in P2_B5_09_OPS:
            bound_b5_09 = bind_p2_b5_09_effect(host, item, raw_effect)
            if bound_b5_09 is not None:
                return item, bound_b5_09
        from .bounce_exile_genesis_70_runtime import P2_B5_04_OPS, bind_p2_b5_04_effect
        if raw_effect.get("op") in P2_B5_04_OPS:
            bound_b5_04 = bind_p2_b5_04_effect(host, item, raw_effect)
            if bound_b5_04 is not None:
                return item, bound_b5_04
        from .bounce_exile_gnashing_thranduil_runtime import P2_B5_12_OPS, bind_p2_b5_12_effect
        if raw_effect.get("op") in P2_B5_12_OPS:
            bound_b5_12 = bind_p2_b5_12_effect(host, item, raw_effect)
            if bound_b5_12 is not None:
                return item, bound_b5_12
        from .static_control_dominion_first_runtime import P2_B5_07_OPS, bind_p2_b5_07_effect
        if raw_effect.get("op") in P2_B5_07_OPS:
            bound_b5_07 = bind_p2_b5_07_effect(host, item, raw_effect)
            if bound_b5_07 is not None:
                return item, bound_b5_07
        from .mana_casting_03_runtime import P2_B5_11_OPS, bind_p2_b5_11_effect
        if raw_effect.get("op") in P2_B5_11_OPS:
            bound_b5_11 = bind_p2_b5_11_effect(host, item, raw_effect)
            if bound_b5_11 is not None:
                return item, bound_b5_11
        from .combat_triggers_tactical_battle_runtime import P2_B5_10_OPS, bind_p2_b5_10_effect
        if raw_effect.get("op") in P2_B5_10_OPS:
            bound_b5_10 = bind_p2_b5_10_effect(host, item, raw_effect)
            if bound_b5_10 is not None:
                return item, bound_b5_10
        from .static_control_helicarrier_mister_runtime import P2_B5_16_OPS, bind_p2_b5_16_effect
        if raw_effect.get("op") in P2_B5_16_OPS:
            bound_b5_16 = bind_p2_b5_16_effect(host, item, raw_effect)
            if bound_b5_16 is not None:
                return item, bound_b5_16
        from .static_control_vow_go_runtime import P2_B5_13_OPS, bind_p2_b5_13_effect
        if raw_effect.get("op") in P2_B5_13_OPS:
            bound_b5_13 = bind_p2_b5_13_effect(host, item, raw_effect)
            if bound_b5_13 is not None:
                return item, bound_b5_13
        from .static_control_13_runtime import P2_B5_14_OPS, bind_p2_b5_14_effect
        if raw_effect.get("op") in P2_B5_14_OPS:
            bound_b5_14 = bind_p2_b5_14_effect(host, item, raw_effect)
            if bound_b5_14 is not None:
                return item, bound_b5_14
        from .static_control_02_runtime import P2_B5_23_OPS, bind_p2_b5_23_effect
        if raw_effect.get("op") in P2_B5_23_OPS:
            bound_b5_23 = bind_p2_b5_23_effect(host, item, raw_effect)
            if bound_b5_23 is not None:
                return item, bound_b5_23
        from .static_control_04_runtime import P2_B5_22_OPS, bind_p2_b5_22_effect
        if raw_effect.get("op") in P2_B5_22_OPS:
            bound_b5_22 = bind_p2_b5_22_effect(host, item, raw_effect)
            if bound_b5_22 is not None:
                return item, bound_b5_22
        from .tokens_counters_claim_crossover_runtime import P2_B5_20_OPS, bind_p2_b5_20_effect
        if raw_effect.get("op") in P2_B5_20_OPS:
            bound_b5_20 = bind_p2_b5_20_effect(host, item, raw_effect)
            if bound_b5_20 is not None:
                return item, bound_b5_20
        from .bounce_exile_murdock_pick_runtime import P2_B5_30_OPS, bind_p2_b5_30_effect
        if raw_effect.get("op") in P2_B5_30_OPS:
            bound_b5_30 = bind_p2_b5_30_effect(host, item, raw_effect)
            if bound_b5_30 is not None:
                return item, bound_b5_30
        from .mana_casting_04_runtime import P2_B5_34_OPS, bind_p2_b5_34_effect
        if raw_effect.get("op") in P2_B5_34_OPS:
            bound_b5_34 = bind_p2_b5_34_effect(host, item, raw_effect)
            if bound_b5_34 is not None:
                return item, bound_b5_34
        from .damage_removal_08_runtime import P2_B5_44_OPS, bind_p2_b5_44_effect
        if raw_effect.get("op") in P2_B5_44_OPS:
            bound_b5_44 = bind_p2_b5_44_effect(host, item, raw_effect)
            if bound_b5_44 is not None:
                return item, bound_b5_44
        from .damage_removal_combustion_joo_runtime import P2_B5_45_OPS, bind_p2_b5_45_effect
        if raw_effect.get("op") in P2_B5_45_OPS:
            bound_b5_45 = bind_p2_b5_45_effect(host, item, raw_effect)
            if bound_b5_45 is not None:
                return item, bound_b5_45
        from .mana_casting_turtle_desperate_runtime import P2_B5_47_OPS, bind_p2_b5_47_effect
        if raw_effect.get("op") in P2_B5_47_OPS:
            bound_b5_47 = bind_p2_b5_47_effect(host, item, raw_effect)
            if bound_b5_47 is not None:
                return item, bound_b5_47
        from .tokens_counters_waterbending_sold_runtime import P2_B5_43_OPS, bind_p2_b5_43_effect
        if raw_effect.get("op") in P2_B5_43_OPS:
            bound_b5_43 = bind_p2_b5_43_effect(host, item, raw_effect)
            if bound_b5_43 is not None:
                return item, bound_b5_43
        from .combat_triggers_06_runtime import P2_B5_48_OPS, bind_p2_b5_48_effect
        if raw_effect.get("op") in P2_B5_48_OPS:
            bound_b5_48 = bind_p2_b5_48_effect(host, item, raw_effect)
            if bound_b5_48 is not None:
                return item, bound_b5_48
        from .draw_library_doomsday_doorman_runtime import P2_B5_27_OPS, bind_p2_b5_27_effect
        if raw_effect.get("op") in P2_B5_27_OPS:
            bound_b5_27 = bind_p2_b5_27_effect(host, item, raw_effect)
            if bound_b5_27 is not None:
                return item, bound_b5_27
        from .combat_triggers_11_runtime import P2_B5_24_OPS, bind_p2_b5_24_effect
        if raw_effect.get("op") in P2_B5_24_OPS:
            bound_b5_24 = bind_p2_b5_24_effect(host, item, raw_effect)
            if bound_b5_24 is not None:
                return item, bound_b5_24
        from .static_control_13_runtime import P2_B5_29_OPS, bind_p2_b5_29_effect
        if raw_effect.get("op") in P2_B5_29_OPS:
            bound_b5_29 = bind_p2_b5_29_effect(host, item, raw_effect)
            if bound_b5_29 is not None:
                return item, bound_b5_29
        from .damage_removal_05_runtime import P2_B5_25_OPS, bind_p2_b5_25_effect
        if raw_effect.get("op") in P2_B5_25_OPS:
            bound_b5_25 = bind_p2_b5_25_effect(host, item, raw_effect)
            if bound_b5_25 is not None:
                return item, bound_b5_25
        from .tokens_counters_09_runtime import P2_B5_32_OPS, bind_p2_b5_32_effect
        if raw_effect.get("op") in P2_B5_32_OPS:
            bound_b5_32 = bind_p2_b5_32_effect(host, item, raw_effect)
            if bound_b5_32 is not None:
                return item, bound_b5_32
        from .combat_triggers_02_runtime import P2_B5_35_OPS, bind_p2_b5_35_effect
        if raw_effect.get("op") in P2_B5_35_OPS:
            bound_b5_35 = bind_p2_b5_35_effect(host, item, raw_effect)
            if bound_b5_35 is not None:
                return item, bound_b5_35
        from .damage_removal_powerful_rhino_runtime import P2_B5_31_OPS, bind_p2_b5_31_effect
        if raw_effect.get("op") in P2_B5_31_OPS:
            bound_b5_31 = bind_p2_b5_31_effect(host, item, raw_effect)
            if bound_b5_31 is not None:
                return item, bound_b5_31
        from .tokens_counters_giant_heir_runtime import P2_B6_09_OPS, bind_p2_b6_09_effect
        if raw_effect.get("op") in P2_B6_09_OPS:
            bound_b6_09 = bind_p2_b6_09_effect(host, item, raw_effect)
            if bound_b6_09 is not None:
                return item, bound_b6_09
        from .damage_removal_insatiable_killing_runtime import P2_B6_10_OPS, bind_p2_b6_10_effect
        if raw_effect.get("op") in P2_B6_10_OPS:
            bound_b6_10 = bind_p2_b6_10_effect(host, item, raw_effect)
            if bound_b6_10 is not None:
                return item, bound_b6_10
        from .damage_removal_whirlwind_flame_runtime import P2_B6_11_OPS, bind_p2_b6_11_effect
        if raw_effect.get("op") in P2_B6_11_OPS:
            bound_b6_11 = bind_p2_b6_11_effect(host, item, raw_effect)
            if bound_b6_11 is not None:
                return item, bound_b6_11
        from .tokens_counters_blood_burn_runtime import P2_B6_13_OPS, bind_p2_b6_13_effect
        if raw_effect.get("op") in P2_B6_13_OPS:
            bound_b6_13 = bind_p2_b6_13_effect(host, item, raw_effect)
            if bound_b6_13 is not None:
                return item, bound_b6_13
        from .mana_casting_tenacious_brazen_runtime import P2_B6_14_OPS, bind_p2_b6_14_effect
        if raw_effect.get("op") in P2_B6_14_OPS:
            bound_b6_14 = bind_p2_b6_14_effect(host, item, raw_effect)
            if bound_b6_14 is not None:
                return item, bound_b6_14
        from .draw_library_caparocti_case_runtime import P2_B6_15_OPS, bind_p2_b6_15_effect
        if raw_effect.get("op") in P2_B6_15_OPS:
            bound_b6_15 = bind_p2_b6_15_effect(host, item, raw_effect)
            if bound_b6_15 is not None:
                return item, bound_b6_15
        from .general_effects_curator_deepfathom_runtime import P2_B6_16_OPS, bind_p2_b6_16_effect
        if raw_effect.get("op") in P2_B6_16_OPS:
            bound_b6_16 = bind_p2_b6_16_effect(host, item, raw_effect)
            if bound_b6_16 is not None:
                return item, bound_b6_16
        from .damage_removal_druidic_faerie_runtime import P2_B6_17_OPS, bind_p2_b6_17_effect
        if raw_effect.get("op") in P2_B6_17_OPS:
            bound_b6_17 = bind_p2_b6_17_effect(host, item, raw_effect)
            if bound_b6_17 is not None:
                return item, bound_b6_17
        from .damage_removal_faerie_ill_runtime import P2_B6_18_OPS, bind_p2_b6_18_effect
        if raw_effect.get("op") in P2_B6_18_OPS:
            bound_b6_18 = bind_p2_b6_18_effect(host, item, raw_effect)
            if bound_b6_18 is not None:
                return item, bound_b6_18
        from .combat_triggers_ent_gollum_runtime import P2_B6_31_OPS, bind_p2_b6_31_effect
        if raw_effect.get("op") in P2_B6_31_OPS:
            bound_b6_31 = bind_p2_b6_31_effect(host, item, raw_effect)
            if bound_b6_31 is not None:
                return item, bound_b6_31
        from .tokens_counters_nimble_pippin_runtime import P2_B6_32_OPS, bind_p2_b6_32_effect
        if raw_effect.get("op") in P2_B6_32_OPS:
            bound_b6_32 = bind_p2_b6_32_effect(host, item, raw_effect)
            if bound_b6_32 is not None:
                return item, bound_b6_32
        from .static_control_05_runtime import P2_B6_33_OPS, bind_p2_b6_33_effect
        if raw_effect.get("op") in P2_B6_33_OPS:
            bound_b6_33 = bind_p2_b6_33_effect(host, item, raw_effect)
            if bound_b6_33 is not None:
                return item, bound_b6_33
        from .damage_removal_lay_volcanic_runtime import P2_B6_34_OPS, bind_p2_b6_34_effect
        if raw_effect.get("op") in P2_B6_34_OPS:
            bound_b6_34 = bind_p2_b6_34_effect(host, item, raw_effect)
            if bound_b6_34 is not None:
                return item, bound_b6_34
        from .tokens_counters_unseal_elrond_runtime import P2_B6_35_OPS, bind_p2_b6_35_effect
        if raw_effect.get("op") in P2_B6_35_OPS:
            bound_b6_35 = bind_p2_b6_35_effect(host, item, raw_effect)
            if bound_b6_35 is not None:
                return item, bound_b6_35
        from .modal_spells_gandalf_gix_runtime import P2_B6_36_OPS, bind_p2_b6_36_effect
        if raw_effect.get("op") in P2_B6_36_OPS:
            bound_b6_36 = bind_p2_b6_36_effect(host, item, raw_effect)
            if bound_b6_36 is not None:
                return item, bound_b6_36
        from .tokens_counters_16_runtime import P2_B6_37_OPS, bind_p2_b6_37_effect
        if raw_effect.get("op") in P2_B6_37_OPS:
            bound_b6_37 = bind_p2_b6_37_effect(host, item, raw_effect)
            if bound_b6_37 is not None:
                return item, bound_b6_37
        from .damage_removal_fertilid_sunder_runtime import P2_B6_39_OPS, bind_p2_b6_39_effect
        if raw_effect.get("op") in P2_B6_39_OPS:
            bound_b6_39 = bind_p2_b6_39_effect(host, item, raw_effect)
            if bound_b6_39 is not None:
                return item, bound_b6_39
        from .static_control_tandem_porcelain_runtime import P2_B6_40_OPS, bind_p2_b6_40_effect
        if raw_effect.get("op") in P2_B6_40_OPS:
            bound_b6_40 = bind_p2_b6_40_effect(host, item, raw_effect)
            if bound_b6_40 is not None:
                return item, bound_b6_40
        from .draw_library_anoint_compleat_runtime import P2_B6_41_OPS, bind_p2_b6_41_effect
        if raw_effect.get("op") in P2_B6_41_OPS:
            bound_b6_41 = bind_p2_b6_41_effect(host, item, raw_effect)
            if bound_b6_41 is not None:
                return item, bound_b6_41
        from .tokens_counters_18_runtime import P2_B6_38_OPS, bind_p2_b6_38_effect
        if raw_effect.get("op") in P2_B6_38_OPS:
            bound_b6_38 = bind_p2_b6_38_effect(host, item, raw_effect)
            if bound_b6_38 is not None:
                return item, bound_b6_38
        from .combat_triggers_hexgold_chandra_runtime import P2_B6_42_OPS, bind_p2_b6_42_effect
        if raw_effect.get("op") in P2_B6_42_OPS:
            bound_b6_42 = bind_p2_b6_42_effect(host, item, raw_effect)
            if bound_b6_42 is not None:
                return item, bound_b6_42
        from .combat_triggers_enlarge_crypt_runtime import P2_B6_43_OPS, bind_p2_b6_43_effect
        if raw_effect.get("op") in P2_B6_43_OPS:
            bound_b6_43 = bind_p2_b6_43_effect(host, item, raw_effect)
            if bound_b6_43 is not None:
                return item, bound_b6_43
        from .damage_removal_talon_coalborn_runtime import P2_B6_44_OPS, bind_p2_b6_44_effect
        if raw_effect.get("op") in P2_B6_44_OPS:
            bound_b6_44 = bind_p2_b6_44_effect(host, item, raw_effect)
            if bound_b6_44 is not None:
                return item, bound_b6_44
        from .combat_triggers_09_runtime import P2_B6_45_OPS, bind_p2_b6_45_effect
        if raw_effect.get("op") in P2_B6_45_OPS:
            bound_b6_45 = bind_p2_b6_45_effect(host, item, raw_effect)
            if bound_b6_45 is not None:
                return item, bound_b6_45
        from .reanimate_graveyard_miraculous_ob_runtime import P2_B6_46_OPS, bind_p2_b6_46_effect
        if raw_effect.get("op") in P2_B6_46_OPS:
            bound_b6_46 = bind_p2_b6_46_effect(host, item, raw_effect)
            if bound_b6_46 is not None:
                return item, bound_b6_46
        from .combat_triggers_19_runtime import P2_B6_47_OPS, bind_p2_b6_47_effect
        if raw_effect.get("op") in P2_B6_47_OPS:
            bound_b6_47 = bind_p2_b6_47_effect(host, item, raw_effect)
            if bound_b6_47 is not None:
                return item, bound_b6_47
        from .combat_triggers_goblin_interpret_runtime import P2_B6_48_OPS, bind_p2_b6_48_effect
        if raw_effect.get("op") in P2_B6_48_OPS:
            bound_b6_48 = bind_p2_b6_48_effect(host, item, raw_effect)
            if bound_b6_48 is not None:
                return item, bound_b6_48
        from .tokens_counters_05_runtime import P2_B6_49_OPS, bind_p2_b6_49_effect
        if raw_effect.get("op") in P2_B6_49_OPS:
            bound_b6_49 = bind_p2_b6_49_effect(host, item, raw_effect)
            if bound_b6_49 is not None:
                return item, bound_b6_49
        from .reanimate_graveyard_wizard_dread_runtime import P2_B6_50_OPS, bind_p2_b6_50_effect
        if raw_effect.get("op") in P2_B6_50_OPS:
            bound_b6_50 = bind_p2_b6_50_effect(host, item, raw_effect)
            if bound_b6_50 is not None:
                return item, bound_b6_50
        from .tokens_counters_04_runtime import P2_B6_51_OPS, bind_p2_b6_51_effect
        if raw_effect.get("op") in P2_B6_51_OPS:
            bound_b6_51 = bind_p2_b6_51_effect(host, item, raw_effect)
            if bound_b6_51 is not None:
                return item, bound_b6_51
        from .static_control_moonlight_pirated_runtime import P2_B6_52_OPS, bind_p2_b6_52_effect
        if raw_effect.get("op") in P2_B6_52_OPS:
            bound_b6_52 = bind_p2_b6_52_effect(host, item, raw_effect)
            if bound_b6_52 is not None:
                return item, bound_b6_52
        from .bounce_exile_04_runtime import P2_B6_53_OPS, bind_p2_b6_53_effect
        if raw_effect.get("op") in P2_B6_53_OPS:
            bound_b6_53 = bind_p2_b6_53_effect(host, item, raw_effect)
            if bound_b6_53 is not None:
                return item, bound_b6_53
        from .static_control_01_runtime import P2_B6_54_OPS, bind_p2_b6_54_effect
        if raw_effect.get("op") in P2_B6_54_OPS:
            bound_b6_54 = bind_p2_b6_54_effect(host, item, raw_effect)
            if bound_b6_54 is not None:
                return item, bound_b6_54
        from .draw_library_04_runtime import P2_B6_55_OPS, bind_p2_b6_55_effect
        if raw_effect.get("op") in P2_B6_55_OPS:
            bound_b6_55 = bind_p2_b6_55_effect(host, item, raw_effect)
            if bound_b6_55 is not None:
                return item, bound_b6_55
        from .damage_removal_voltage_banishing_runtime import P2_B6_57_OPS, bind_p2_b6_57_effect
        if raw_effect.get("op") in P2_B6_57_OPS:
            bound_b6_57 = bind_p2_b6_57_effect(host, item, raw_effect)
            if bound_b6_57 is not None:
                return item, bound_b6_57
        from .draw_library_09_runtime import P2_B6_58_OPS, bind_p2_b6_58_effect
        if raw_effect.get("op") in P2_B6_58_OPS:
            bound_b6_58 = bind_p2_b6_58_effect(host, item, raw_effect)
            if bound_b6_58 is not None:
                return item, bound_b6_58
        from .reanimate_graveyard_scrap_soul_runtime import P2_B6_60_OPS, bind_p2_b6_60_effect
        if raw_effect.get("op") in P2_B6_60_OPS:
            bound_b6_60 = bind_p2_b6_60_effect(host, item, raw_effect)
            if bound_b6_60 is not None:
                return item, bound_b6_60
        from .combat_triggers_16_runtime import P2_B6_56_OPS, bind_p2_b6_56_effect
        if raw_effect.get("op") in P2_B6_56_OPS:
            bound_b6_56 = bind_p2_b6_56_effect(host, item, raw_effect)
            if bound_b6_56 is not None:
                return item, bound_b6_56
        from .damage_removal_09_runtime import P2_B6_59_OPS, bind_p2_b6_59_effect
        if raw_effect.get("op") in P2_B6_59_OPS:
            bound_b6_59 = bind_p2_b6_59_effect(host, item, raw_effect)
            if bound_b6_59 is not None:
                return item, bound_b6_59
        from .combat_triggers_18_runtime import P2_B7_01_OPS, bind_p2_b7_01_effect
        if raw_effect.get("op") in P2_B7_01_OPS:
            bound_b7_01 = bind_p2_b7_01_effect(host, item, raw_effect)
            if bound_b7_01 is not None:
                return item, bound_b7_01
        from .damage_removal_10_runtime import P2_B7_02_OPS, bind_p2_b7_02_effect
        if raw_effect.get("op") in P2_B7_02_OPS:
            bound_b7_02 = bind_p2_b7_02_effect(host, item, raw_effect)
            if bound_b7_02 is not None:
                return item, bound_b7_02
        from .damage_removal_consuming_burning_runtime import P2_B7_03_OPS, bind_p2_b7_03_effect
        if raw_effect.get("op") in P2_B7_03_OPS:
            bound_b7_03 = bind_p2_b7_03_effect(host, item, raw_effect)
            if bound_b7_03 is not None:
                return item, bound_b7_03
        from .tokens_counters_15_runtime import P2_B7_04_OPS, bind_p2_b7_04_effect
        if raw_effect.get("op") in P2_B7_04_OPS:
            bound_b7_04 = bind_p2_b7_04_effect(host, item, raw_effect)
            if bound_b7_04 is not None:
                return item, bound_b7_04
        from .draw_library_10_runtime import P2_B7_05_OPS, bind_p2_b7_05_effect
        if raw_effect.get("op") in P2_B7_05_OPS:
            bound_b7_05 = bind_p2_b7_05_effect(host, item, raw_effect)
            if bound_b7_05 is not None:
                return item, bound_b7_05
        from .draw_library_02_runtime import P2_B7_06_OPS, bind_p2_b7_06_effect
        if raw_effect.get("op") in P2_B7_06_OPS:
            bound_b7_06 = bind_p2_b7_06_effect(host, item, raw_effect)
            if bound_b7_06 is not None:
                return item, bound_b7_06
        from .static_control_bruenor_choose_runtime import P2_B7_07_OPS, bind_p2_b7_07_effect
        if raw_effect.get("op") in P2_B7_07_OPS:
            bound_b7_07 = bind_p2_b7_07_effect(host, item, raw_effect)
            if bound_b7_07 is not None:
                return item, bound_b7_07
        from .damage_removal_09_runtime import P2_B7_08_OPS, bind_p2_b7_08_effect
        if raw_effect.get("op") in P2_B7_08_OPS:
            bound_b7_08 = bind_p2_b7_08_effect(host, item, raw_effect)
            if bound_b7_08 is not None:
                return item, bound_b7_08
        from .mana_casting_05_runtime import P2_B7_09_OPS, bind_p2_b7_09_effect
        if raw_effect.get("op") in P2_B7_09_OPS:
            bound_b7_09 = bind_p2_b7_09_effect(host, item, raw_effect)
            if bound_b7_09 is not None:
                return item, bound_b7_09
        from .draw_library_emergent_exponential_runtime import P2_B7_10_OPS, bind_p2_b7_10_effect
        if raw_effect.get("op") in P2_B7_10_OPS:
            bound_b7_10 = bind_p2_b7_10_effect(host, item, raw_effect)
            if bound_b7_10 is not None:
                return item, bound_b7_10
        from .damage_removal_farideh_flunk_runtime import P2_B7_11_OPS, bind_p2_b7_11_effect
        if raw_effect.get("op") in P2_B7_11_OPS:
            bound_b7_11 = bind_p2_b7_11_effect(host, item, raw_effect)
            if bound_b7_11 is not None:
                return item, bound_b7_11
        from .draw_library_graven_karfell_runtime import P2_B7_12_OPS, bind_p2_b7_12_effect
        if raw_effect.get("op") in P2_B7_12_OPS:
            bound_b7_12 = bind_p2_b7_12_effect(host, item, raw_effect)
            if bound_b7_12 is not None:
                return item, bound_b7_12
        from .modal_spells_lorehold_meteor_runtime import P2_B7_13_OPS, bind_p2_b7_13_effect
        if raw_effect.get("op") in P2_B7_13_OPS:
            bound_b7_13 = bind_p2_b7_13_effect(host, item, raw_effect)
            if bound_b7_13 is not None:
                return item, bound_b7_13
        from .static_control_15_runtime import P2_B7_14_OPS, bind_p2_b7_14_effect
        if raw_effect.get("op") in P2_B7_14_OPS:
            bound_b7_14 = bind_p2_b7_14_effect(host, item, raw_effect)
            if bound_b7_14 is not None:
                return item, bound_b7_14
        from .static_control_15_runtime import P2_B7_17_OPS, bind_p2_b7_17_effect
        if raw_effect.get("op") in P2_B7_17_OPS:
            bound_b7_17 = bind_p2_b7_17_effect(host, item, raw_effect)
            if bound_b7_17 is not None:
                return item, bound_b7_17
        from .damage_removal_10_runtime import P2_B7_18_OPS, bind_p2_b7_18_effect
        if raw_effect.get("op") in P2_B7_18_OPS:
            bound_b7_18 = bind_p2_b7_18_effect(host, item, raw_effect)
            if bound_b7_18 is not None:
                return item, bound_b7_18
        from .combat_triggers_19_runtime import P2_B7_24_OPS, bind_p2_b7_24_effect
        if raw_effect.get("op") in P2_B7_24_OPS:
            bound_b7_24 = bind_p2_b7_24_effect(host, item, raw_effect)
            if bound_b7_24 is not None:
                return item, bound_b7_24
        from .tokens_counters_18_runtime import P2_B7_15_OPS, bind_p2_b7_15_effect
        if raw_effect.get("op") in P2_B7_15_OPS:
            bound_b7_15 = bind_p2_b7_15_effect(host, item, raw_effect)
            if bound_b7_15 is not None:
                return item, bound_b7_15
        from .reanimate_graveyard_03_runtime import P2_B7_16_OPS, bind_p2_b7_16_effect
        if raw_effect.get("op") in P2_B7_16_OPS:
            bound_b7_16 = bind_p2_b7_16_effect(host, item, raw_effect)
            if bound_b7_16 is not None:
                return item, bound_b7_16
        from .mana_casting_experimental_pollywog_runtime import P2_B7_19_OPS, bind_p2_b7_19_effect
        if raw_effect.get("op") in P2_B7_19_OPS:
            bound_b7_19 = bind_p2_b7_19_effect(host, item, raw_effect)
            if bound_b7_19 is not None:
                return item, bound_b7_19
        from .bounce_exile_01_runtime import P2_B7_20_OPS, bind_p2_b7_20_effect
        if raw_effect.get("op") in P2_B7_20_OPS:
            bound_b7_20 = bind_p2_b7_20_effect(host, item, raw_effect)
            if bound_b7_20 is not None:
                return item, bound_b7_20
        from .damage_removal_pestilent_redcap_runtime import P2_B7_21_OPS, bind_p2_b7_21_effect
        if raw_effect.get("op") in P2_B7_21_OPS:
            bound_b7_21 = bind_p2_b7_21_effect(host, item, raw_effect)
            if bound_b7_21 is not None:
                return item, bound_b7_21
        from .combat_triggers_19_runtime import P2_B7_22_OPS, bind_p2_b7_22_effect
        if raw_effect.get("op") in P2_B7_22_OPS:
            bound_b7_22 = bind_p2_b7_22_effect(host, item, raw_effect)
            if bound_b7_22 is not None:
                return item, bound_b7_22
        from .damage_removal_draconic_riddle_runtime import P2_B7_23_OPS, bind_p2_b7_23_effect
        if raw_effect.get("op") in P2_B7_23_OPS:
            bound_b7_23 = bind_p2_b7_23_effect(host, item, raw_effect)
            if bound_b7_23 is not None:
                return item, bound_b7_23
        from .damage_removal_flames_homing_runtime import P2_B7_25_OPS, bind_p2_b7_25_effect
        if raw_effect.get("op") in P2_B7_25_OPS:
            bound_b7_25 = bind_p2_b7_25_effect(host, item, raw_effect)
            if bound_b7_25 is not None:
                return item, bound_b7_25
        from .mana_casting_sarkhan_settle_runtime import P2_B7_26_OPS, bind_p2_b7_26_effect
        if raw_effect.get("op") in P2_B7_26_OPS:
            bound_b7_26 = bind_p2_b7_26_effect(host, item, raw_effect)
            if bound_b7_26 is not None:
                return item, bound_b7_26
        from .static_control_10_runtime import P2_B7_29_OPS, bind_p2_b7_29_effect
        if raw_effect.get("op") in P2_B7_29_OPS:
            bound_b7_29 = bind_p2_b7_29_effect(host, item, raw_effect)
            if bound_b7_29 is not None:
                return item, bound_b7_29
        from .reanimate_graveyard_thassa_growth_runtime import P2_B7_30_OPS, bind_p2_b7_30_effect
        if raw_effect.get("op") in P2_B7_30_OPS:
            bound_b7_30 = bind_p2_b7_30_effect(host, item, raw_effect)
            if bound_b7_30 is not None:
                return item, bound_b7_30
        from .tokens_counters_keral_liliana_runtime import P2_B7_27_OPS, bind_p2_b7_27_effect
        if raw_effect.get("op") in P2_B7_27_OPS:
            bound_b7_27 = bind_p2_b7_27_effect(host, item, raw_effect)
            if bound_b7_27 is not None:
                return item, bound_b7_27
        from .combat_triggers_mass_cavalcade_runtime import P2_B7_28_OPS, bind_p2_b7_28_effect
        if raw_effect.get("op") in P2_B7_28_OPS:
            bound_b7_28 = bind_p2_b7_28_effect(host, item, raw_effect)
            if bound_b7_28 is not None:
                return item, bound_b7_28
        from .static_control_15_runtime import P2_B7_31_OPS, bind_p2_b7_31_effect
        if raw_effect.get("op") in P2_B7_31_OPS:
            bound_b7_31 = bind_p2_b7_31_effect(host, item, raw_effect)
            if bound_b7_31 is not None:
                return item, bound_b7_31
        from .reanimate_graveyard_03_runtime import P2_B7_32_OPS, bind_p2_b7_32_effect
        if raw_effect.get("op") in P2_B7_32_OPS:
            bound_b7_32 = bind_p2_b7_32_effect(host, item, raw_effect)
            if bound_b7_32 is not None:
                return item, bound_b7_32
        from .tokens_counters_15_runtime import P2_B7_33_OPS, bind_p2_b7_33_effect
        if raw_effect.get("op") in P2_B7_33_OPS:
            bound_b7_33 = bind_p2_b7_33_effect(host, item, raw_effect)
            if bound_b7_33 is not None:
                return item, bound_b7_33
        from .draw_library_10_runtime import P2_B7_34_OPS, bind_p2_b7_34_effect
        if raw_effect.get("op") in P2_B7_34_OPS:
            bound_b7_34 = bind_p2_b7_34_effect(host, item, raw_effect)
            if bound_b7_34 is not None:
                return item, bound_b7_34
        from .combat_triggers_18_runtime import P2_B7_35_OPS, bind_p2_b7_35_effect
        if raw_effect.get("op") in P2_B7_35_OPS:
            bound_b7_35 = bind_p2_b7_35_effect(host, item, raw_effect)
            if bound_b7_35 is not None:
                return item, bound_b7_35
        from .damage_removal_10_runtime import P2_B7_36_OPS, bind_p2_b7_36_effect
        if raw_effect.get("op") in P2_B7_36_OPS:
            bound_b7_36 = bind_p2_b7_36_effect(host, item, raw_effect)
            if bound_b7_36 is not None:
                return item, bound_b7_36
        from .damage_removal_rakdos_dovin_runtime import P2_B7_38_OPS, bind_p2_b7_38_effect
        if raw_effect.get("op") in P2_B7_38_OPS:
            bound_b7_38 = bind_p2_b7_38_effect(host, item, raw_effect)
            if bound_b7_38 is not None:
                return item, bound_b7_38
        from .combat_triggers_vigor_agrus_runtime import P2_B7_39_OPS, bind_p2_b7_39_effect
        if raw_effect.get("op") in P2_B7_39_OPS:
            bound_b7_39 = bind_p2_b7_39_effect(host, item, raw_effect)
            if bound_b7_39 is not None:
                return item, bound_b7_39
        from .damage_removal_invoke_savra_runtime import P2_B7_40_OPS, bind_p2_b7_40_effect
        if raw_effect.get("op") in P2_B7_40_OPS:
            bound_b7_40 = bind_p2_b7_40_effect(host, item, raw_effect)
            if bound_b7_40 is not None:
                return item, bound_b7_40
        from .damage_removal_brightflame_cerebral_runtime import P2_B7_41_OPS, bind_p2_b7_41_effect
        if raw_effect.get("op") in P2_B7_41_OPS:
            bound_b7_41 = bind_p2_b7_41_effect(host, item, raw_effect)
            if bound_b7_41 is not None:
                return item, bound_b7_41
        from .modal_spells_dimir_drown_runtime import P2_B7_42_OPS, bind_p2_b7_42_effect
        if raw_effect.get("op") in P2_B7_42_OPS:
            bound_b7_42 = bind_p2_b7_42_effect(host, item, raw_effect)
            if bound_b7_42 is not None:
                return item, bound_b7_42
        from .draw_library_06_runtime import P2_B7_37_OPS, bind_p2_b7_37_effect
        if raw_effect.get("op") in P2_B7_37_OPS:
            bound_b7_37 = bind_p2_b7_37_effect(host, item, raw_effect)
            if bound_b7_37 is not None:
                return item, bound_b7_37
        from .clue_end_step_and_exile_burn import CLUE_CHEATING_AND_EXILE_BURN_OPS, bind_clue_end_step_and_exile_burn_effect
        if raw_effect.get("op") in CLUE_CHEATING_AND_EXILE_BURN_OPS:
            bound_clue_burn = bind_clue_end_step_and_exile_burn_effect(host, item, raw_effect)
            if bound_clue_burn is not None:
                return item, bound_clue_burn
        from .mass_sacrifice_and_spell_regrowth import MASS_SACRIFICE_AND_SPELL_REGROWTH_OPS, bind_mass_sacrifice_and_spell_regrowth_effect
        if raw_effect.get("op") in MASS_SACRIFICE_AND_SPELL_REGROWTH_OPS:
            bound_sac_regrow = bind_mass_sacrifice_and_spell_regrowth_effect(host, item, raw_effect)
            if bound_sac_regrow is not None:
                return item, bound_sac_regrow
        from .block_burn_and_escalate_modes import BLOCK_BURN_AND_ESCALATE_OPS, bind_block_burn_or_escalate_effect
        if raw_effect.get("op") in BLOCK_BURN_AND_ESCALATE_OPS:
            bound_block_esc = bind_block_burn_or_escalate_effect(host, item, raw_effect)
            if bound_block_esc is not None:
                return item, bound_block_esc
        from .ally_forced_attack_and_player_board_ping import ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_OPS, bind_ally_forced_attack_and_player_board_ping_effect
        if raw_effect.get("op") in ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_OPS:
            bound_ally_ping = bind_ally_forced_attack_and_player_board_ping_effect(host, item, raw_effect)
            if bound_ally_ping is not None:
                return item, bound_ally_ping
        from .greatest_toughness_draw_and_regrow_shrink import GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_OPS, bind_greatest_toughness_draw_and_regrow_shrink_effect
        if raw_effect.get("op") in GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_OPS:
            bound_tough_regrow = bind_greatest_toughness_draw_and_regrow_shrink_effect(host, item, raw_effect)
            if bound_tough_regrow is not None:
                return item, bound_tough_regrow
        from .upkeep_discard_and_cant_block_ping import UPKEEP_DISCARD_AND_CANT_BLOCK_PING_OPS, bind_upkeep_discard_and_cant_block_ping_effect
        if raw_effect.get("op") in UPKEEP_DISCARD_AND_CANT_BLOCK_PING_OPS:
            bound_upkeep_ping = bind_upkeep_discard_and_cant_block_ping_effect(host, item, raw_effect)
            if bound_upkeep_ping is not None:
                return item, bound_upkeep_ping
        from .dragon_reveal_edict_and_attack_drain import DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_OPS, bind_dragon_reveal_edict_and_attack_drain_effect
        if raw_effect.get("op") in DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_OPS:
            bound_dragon_drain = bind_dragon_reveal_edict_and_attack_drain_effect(host, item, raw_effect)
            if bound_dragon_drain is not None:
                return item, bound_dragon_drain
        from .graveyard_exile_token_and_colorless_shield import GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_OPS, bind_graveyard_exile_token_and_colorless_shield_effect
        if raw_effect.get("op") in GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_OPS:
            bound_gy_shield = bind_graveyard_exile_token_and_colorless_shield_effect(host, item, raw_effect)
            if bound_gy_shield is not None:
                return item, bound_gy_shield
        from .dragon_reveal_counter_and_scorn import DRAGON_REVEAL_COUNTER_AND_SCORN_OPS, bind_dragon_reveal_counter_and_scorn_effect
        if raw_effect.get("op") in DRAGON_REVEAL_COUNTER_AND_SCORN_OPS:
            bound_dragon_scorn = bind_dragon_reveal_counter_and_scorn_effect(host, item, raw_effect)
            if bound_dragon_scorn is not None:
                return item, bound_dragon_scorn
        from .end_step_bolster_and_toughness_fight import END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_OPS, bind_end_step_bolster_and_toughness_fight_effect
        if raw_effect.get("op") in END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_OPS:
            bound_bolster_fight = bind_end_step_bolster_and_toughness_fight_effect(host, item, raw_effect)
            if bound_bolster_fight is not None:
                return item, bound_bolster_fight
        from .warrior_hand_discard_and_attack_firebreathing import WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_OPS, bind_warrior_hand_discard_and_attack_firebreathing_effect
        if raw_effect.get("op") in WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_OPS:
            bound_warrior_fb = bind_warrior_hand_discard_and_attack_firebreathing_effect(host, item, raw_effect)
            if bound_warrior_fb is not None:
                return item, bound_warrior_fb
        from .roar_of_resistance import ROAR_OF_RESISTANCE_OPS, bind_roar_of_resistance_effect
        if raw_effect.get("op") in ROAR_OF_RESISTANCE_OPS:
            bound_roar = bind_roar_of_resistance_effect(host, item, raw_effect)
            if bound_roar is not None:
                return item, bound_roar
        from .no_regen_burn_and_unblocked_draw import NO_REGEN_BURN_AND_UNBLOCKED_DRAW_OPS, bind_no_regen_burn_and_unblocked_draw_effect
        if raw_effect.get("op") in NO_REGEN_BURN_AND_UNBLOCKED_DRAW_OPS:
            bound_nr_ud = bind_no_regen_burn_and_unblocked_draw_effect(host, item, raw_effect)
            if bound_nr_ud is not None:
                return item, bound_nr_ud
        from .forced_block_lure_and_counter_scaled_burn import FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_OPS, bind_forced_block_lure_and_counter_scaled_burn_effect
        if raw_effect.get("op") in FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_OPS:
            bound_lure_burn = bind_forced_block_lure_and_counter_scaled_burn_effect(host, item, raw_effect)
            if bound_lure_burn is not None:
                return item, bound_lure_burn
        from .modal_charm_and_graveyard_exile_growth import MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_OPS, bind_modal_charm_and_graveyard_exile_growth_effect
        if raw_effect.get("op") in MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_OPS:
            bound_charm_gy = bind_modal_charm_and_graveyard_exile_growth_effect(host, item, raw_effect)
            if bound_charm_gy is not None:
                return item, bound_charm_gy
        from .entwine_land_animation_and_goblin_death_flip import ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_OPS, bind_entwine_land_animation_and_goblin_death_flip_effect
        if raw_effect.get("op") in ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_OPS:
            bound_entwine_gob = bind_entwine_land_animation_and_goblin_death_flip_effect(host, item, raw_effect)
            if bound_entwine_gob is not None:
                return item, bound_entwine_gob
        from .nonartifact_destroy_mill_and_combat_bounce import NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_OPS, bind_nonartifact_destroy_mill_and_combat_bounce_effect
        if raw_effect.get("op") in NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_OPS:
            bound_na_cb = bind_nonartifact_destroy_mill_and_combat_bounce_effect(host, item, raw_effect)
            if bound_na_cb is not None:
                return item, bound_na_cb
        from .no_regen_scry_burn_and_aura_bounce import NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_OPS, bind_no_regen_scry_burn_and_aura_bounce_effect
        if raw_effect.get("op") in NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_OPS:
            bound_nrs_ab = bind_no_regen_scry_burn_and_aura_bounce_effect(host, item, raw_effect)
            if bound_nrs_ab is not None:
                return item, bound_nrs_ab
        from .spell_regrow_exile_and_enchantment_burn import SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_OPS, bind_spell_regrow_exile_and_enchantment_burn_effect
        if raw_effect.get("op") in SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_OPS:
            bound_sr_eb = bind_spell_regrow_exile_and_enchantment_burn_effect(host, item, raw_effect)
            if bound_sr_eb is not None:
                return item, bound_sr_eb
        from .empty_hand_draw_replace_and_delayed_reanimate import EMPTY_HAND_DRAW_REPLACE_AND_DELAYED_REANIMATE_OPS, bind_empty_hand_draw_replace_and_delayed_reanimate_effect
        if raw_effect.get("op") in EMPTY_HAND_DRAW_REPLACE_AND_DELAYED_REANIMATE_OPS:
            bound_eh_dr = bind_empty_hand_draw_replace_and_delayed_reanimate_effect(host, item, raw_effect)
            if bound_eh_dr is not None:
                return item, bound_eh_dr
        from .combat_damage_draw_and_upkeep_top_land import COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_OPS, bind_combat_damage_draw_and_upkeep_top_land_effect
        if raw_effect.get("op") in COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_OPS:
            bound_cd_utl = bind_combat_damage_draw_and_upkeep_top_land_effect(host, item, raw_effect)
            if bound_cd_utl is not None:
                return item, bound_cd_utl
        from .power_toughness_lifegain_and_monocolor_block_lock import POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_OPS, bind_power_toughness_lifegain_and_monocolor_block_lock_effect
        if raw_effect.get("op") in POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_OPS:
            bound_pt_mbl = bind_power_toughness_lifegain_and_monocolor_block_lock_effect(host, item, raw_effect)
            if bound_pt_mbl is not None:
                return item, bound_pt_mbl
        from .graveyard_regrow_power_burn_and_combat_mass_bounce import GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_OPS, bind_graveyard_regrow_power_burn_and_combat_mass_bounce_effect
        if raw_effect.get("op") in GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_OPS:
            bound_gr_cmb = bind_graveyard_regrow_power_burn_and_combat_mass_bounce_effect(host, item, raw_effect)
            if bound_gr_cmb is not None:
                return item, bound_gr_cmb
        from .player_burn_discard_and_reanimate_mana_anthem import PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_OPS, bind_player_burn_discard_and_reanimate_mana_anthem_effect
        if raw_effect.get("op") in PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_OPS:
            bound_pb_rma = bind_player_burn_discard_and_reanimate_mana_anthem_effect(host, item, raw_effect)
            if bound_pb_rma is not None:
                return item, bound_pb_rma
        from .upkeep_life_threshold_loss_and_etb_creature_fight import UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_OPS, bind_upkeep_life_threshold_loss_and_etb_creature_fight_effect
        if raw_effect.get("op") in UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_OPS:
            bound_ul_ecf = bind_upkeep_life_threshold_loss_and_etb_creature_fight_effect(host, item, raw_effect)
            if bound_ul_ecf is not None:
                return item, bound_ul_ecf
        from .plus_counter_transfer_and_mill_creature_draw import PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_OPS, bind_plus_counter_transfer_and_mill_creature_draw_effect
        if raw_effect.get("op") in PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_OPS:
            bound_pc_mcd = bind_plus_counter_transfer_and_mill_creature_draw_effect(host, item, raw_effect)
            if bound_pc_mcd is not None:
                return item, bound_pc_mcd
        from .opponent_cant_block_and_artifact_land_sacrifice_burn import OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_OPS, bind_opponent_cant_block_and_artifact_land_sacrifice_burn_effect
        if raw_effect.get("op") in OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_OPS:
            bound_ocb_als = bind_opponent_cant_block_and_artifact_land_sacrifice_burn_effect(host, item, raw_effect)
            if bound_ocb_als is not None:
                return item, bound_ocb_als
        from .shuffle_top_free_cast_and_land_destroy_mill import SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_OPS, bind_shuffle_top_free_cast_and_land_destroy_mill_effect
        if raw_effect.get("op") in SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_OPS:
            bound_st_ldm = bind_shuffle_top_free_cast_and_land_destroy_mill_effect(host, item, raw_effect)
            if bound_st_ldm is not None:
                return item, bound_st_ldm
        from .creature_counter_power_burn_and_color_pair_lifegain import CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_OPS, bind_creature_counter_power_burn_and_color_pair_lifegain_effect
        if raw_effect.get("op") in CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_OPS:
            bound_ccp_cpl = bind_creature_counter_power_burn_and_color_pair_lifegain_effect(host, item, raw_effect)
            if bound_ccp_cpl is not None:
                return item, bound_ccp_cpl
        from .upkeep_top_spell_cast_and_guildmage_spell_copy import UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_OPS, bind_upkeep_top_spell_cast_and_guildmage_spell_copy_effect
        if raw_effect.get("op") in UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_OPS:
            bound_utsc_gsc = bind_upkeep_top_spell_cast_and_guildmage_spell_copy_effect(host, item, raw_effect)
            if bound_utsc_gsc is not None:
                return item, bound_utsc_gsc
        from .charge_counter_spell_burn_and_zenith_exile_shuffle import CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_OPS, bind_charge_counter_spell_burn_and_zenith_exile_shuffle_effect
        if raw_effect.get("op") in CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_OPS:
            bound_ccs_zes = bind_charge_counter_spell_burn_and_zenith_exile_shuffle_effect(host, item, raw_effect)
            if bound_ccs_zes is not None:
                return item, bound_ccs_zes
        from .team_pump_must_block_and_destroy_shrink_others import TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_OPS, bind_team_pump_must_block_and_destroy_shrink_others_effect
        if raw_effect.get("op") in TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_OPS:
            bound_tpm_dso = bind_team_pump_must_block_and_destroy_shrink_others_effect(host, item, raw_effect)
            if bound_tpm_dso is not None:
                return item, bound_tpm_dso
        from .damage_redirect_shield_and_combat_damage_exile_mill import DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_OPS, bind_damage_redirect_shield_and_combat_damage_exile_mill_effect
        if raw_effect.get("op") in DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_OPS:
            bound_drs_cdem = bind_damage_redirect_shield_and_combat_damage_exile_mill_effect(host, item, raw_effect)
            if bound_drs_cdem is not None:
                return item, bound_drs_cdem
        from .graveyard_named_copy_exile_and_soulbond_attack_block_gate import GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_OPS, bind_graveyard_named_copy_exile_and_soulbond_attack_block_gate_effect
        if raw_effect.get("op") in GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_OPS:
            bound_gnc_sabg = bind_graveyard_named_copy_exile_and_soulbond_attack_block_gate_effect(host, item, raw_effect)
            if bound_gnc_sabg is not None:
                return item, bound_gnc_sabg
        from .regrow_creature_edict_and_paired_pump_eot import REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_OPS, bind_regrow_creature_edict_and_paired_pump_eot_effect
        if raw_effect.get("op") in REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_OPS:
            bound_rce_ppe = bind_regrow_creature_edict_and_paired_pump_eot_effect(host, item, raw_effect)
            if bound_rce_ppe is not None:
                return item, bound_rce_ppe
        from .landfall_player_creature_burn_and_fling_smaller_ally import LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_OPS, bind_landfall_player_creature_burn_and_fling_smaller_ally_effect
        if raw_effect.get("op") in LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_OPS:
            bound_lpc_fsa = bind_landfall_player_creature_burn_and_fling_smaller_ally_effect(host, item, raw_effect)
            if bound_lpc_fsa is not None:
                return item, bound_lpc_fsa
        from .unblocked_top_library_peek_and_counter_strip_pump import UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_OPS, bind_unblocked_top_library_peek_and_counter_strip_pump_effect
        if raw_effect.get("op") in UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_OPS:
            bound_utp_csp = bind_unblocked_top_library_peek_and_counter_strip_pump_effect(host, item, raw_effect)
            if bound_utp_csp is not None:
                return item, bound_utp_csp
        from .exile_gy_power_burn_and_death_slime_token import EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_OPS, bind_exile_gy_power_burn_and_death_slime_token_effect
        if raw_effect.get("op") in EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_OPS:
            bound_egpb_dst = bind_exile_gy_power_burn_and_death_slime_token_effect(host, item, raw_effect)
            if bound_egpb_dst is not None:
                return item, bound_egpb_dst
        from .named_card_hand_discard_and_self_discard_strip import NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_OPS, bind_named_card_hand_discard_and_self_discard_strip_effect
        if raw_effect.get("op") in NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_OPS:
            bound_nchd_sds = bind_named_card_hand_discard_and_self_discard_strip_effect(host, item, raw_effect)
            if bound_nchd_sds is not None:
                return item, bound_nchd_sds
        from .nonhuman_protection_and_split_bounce_regrow_discard import NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_OPS, bind_nonhuman_protection_and_split_bounce_regrow_discard_effect
        if raw_effect.get("op") in NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_OPS:
            bound_np_sbrd = bind_nonhuman_protection_and_split_bounce_regrow_discard_effect(host, item, raw_effect)
            if bound_np_sbrd is not None:
                return item, bound_np_sbrd
        from .swamp_combat_discard_and_attacker_blocker_burn_freeze import SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_OPS, bind_swamp_combat_discard_and_attacker_blocker_burn_freeze_effect
        if raw_effect.get("op") in SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_OPS:
            bound_scd_abbf = bind_swamp_combat_discard_and_attacker_blocker_burn_freeze_effect(host, item, raw_effect)
            if bound_scd_abbf is not None:
                return item, bound_scd_abbf
        from .coin_flip_burn_and_empires_tap_steal import COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_OPS, bind_coin_flip_burn_and_empires_tap_steal_effect
        if raw_effect.get("op") in COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_OPS:
            bound_cfb_ets = bind_coin_flip_burn_and_empires_tap_steal_effect(host, item, raw_effect)
            if bound_cfb_ets is not None:
                return item, bound_cfb_ets
        from .empires_scaled_burn_and_soldier_token_swarm import EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_OPS, bind_empires_scaled_burn_and_soldier_token_swarm_effect
        if raw_effect.get("op") in EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_OPS:
            bound_esb_sts = bind_empires_scaled_burn_and_soldier_token_swarm_effect(host, item, raw_effect)
            if bound_esb_sts is not None:
                return item, bound_esb_sts
        from .dispatch_extensions import bind_extension_effect
        bound_ext = bind_extension_effect(host, item, raw_effect)
        if bound_ext is not None:
            return item, bound_ext
        from .static_control_judgment_sahagin_runtime import P2_B5_58_OPS, bind_p2_b5_58_effect
        if raw_effect.get("op") in P2_B5_58_OPS:
            bound_b5_58 = bind_p2_b5_58_effect(host, item, raw_effect)
            if bound_b5_58 is not None:
                return item, bound_b5_58
        from .mana_casting_07_runtime import P2_B5_56_OPS, bind_p2_b5_56_effect
        if raw_effect.get("op") in P2_B5_56_OPS:
            bound_b5_56 = bind_p2_b5_56_effect(host, item, raw_effect)
            if bound_b5_56 is not None:
                return item, bound_b5_56
        from .mana_casting_09_runtime import P2_B5_57_OPS, bind_p2_b5_57_effect
        if raw_effect.get("op") in P2_B5_57_OPS:
            bound_b5_57 = bind_p2_b5_57_effect(host, item, raw_effect)
            if bound_b5_57 is not None:
                return item, bound_b5_57
        from .bounce_exile_03_runtime import P2_B6_02_OPS, bind_p2_b6_02_effect
        if raw_effect.get("op") in P2_B6_02_OPS:
            bound_b6_02 = bind_p2_b6_02_effect(host, item, raw_effect)
            if bound_b6_02 is not None:
                return item, bound_b6_02
        from .damage_removal_dragon_pigment_runtime import P2_B6_04_OPS, bind_p2_b6_04_effect
        if raw_effect.get("op") in P2_B6_04_OPS:
            bound_b6_04 = bind_p2_b6_04_effect(host, item, raw_effect)
            if bound_b6_04 is not None:
                return item, bound_b6_04
        from .draw_library_play_stolen_runtime import P2_B6_05_OPS, bind_p2_b6_05_effect
        if raw_effect.get("op") in P2_B6_05_OPS:
            bound_b6_05 = bind_p2_b6_05_effect(host, item, raw_effect)
            if bound_b6_05 is not None:
                return item, bound_b6_05
        from .modal_spells_splinter_study_runtime import P2_B5_41_OPS, bind_p2_b5_41_effect
        if raw_effect.get("op") in P2_B5_41_OPS:
            bound_b5_41 = bind_p2_b5_41_effect(host, item, raw_effect)
            if bound_b5_41 is not None:
                return item, bound_b5_41
        from .modal_spells_manhole_mikey_runtime import P2_B5_40_OPS, bind_p2_b5_40_effect
        if raw_effect.get("op") in P2_B5_40_OPS:
            bound_b5_40 = bind_p2_b5_40_effect(host, item, raw_effect)
            if bound_b5_40 is not None:
                return item, bound_b5_40
        from .damage_removal_08_runtime import P2_B5_42_OPS, bind_p2_b5_42_effect
        if raw_effect.get("op") in P2_B5_42_OPS:
            bound_b5_42 = bind_p2_b5_42_effect(host, item, raw_effect)
            if bound_b5_42 is not None:
                return item, bound_b5_42
        from .static_control_12_runtime import P2_B5_37_OPS, bind_p2_b5_37_effect
        if raw_effect.get("op") in P2_B5_37_OPS:
            bound_b5_37 = bind_p2_b5_37_effect(host, item, raw_effect)
            if bound_b5_37 is not None:
                return item, bound_b5_37
        from .combat_triggers_05_runtime import P2_B5_50_OPS, bind_p2_b5_50_effect
        if raw_effect.get("op") in P2_B5_50_OPS:
            bound_b5_50 = bind_p2_b5_50_effect(host, item, raw_effect)
            if bound_b5_50 is not None:
                return item, bound_b5_50
        from .tokens_counters_lost_match_runtime import P2_B5_49_OPS, bind_p2_b5_49_effect
        if raw_effect.get("op") in P2_B5_49_OPS:
            bound_b5_49 = bind_p2_b5_49_effect(host, item, raw_effect)
            if bound_b5_49 is not None:
                return item, bound_b5_49
        from .damage_removal_band_time_runtime import P2_B5_60_OPS, bind_p2_b5_60_effect
        if raw_effect.get("op") in P2_B5_60_OPS:
            bound_b5_60 = bind_p2_b5_60_effect(host, item, raw_effect)
            if bound_b5_60 is not None:
                return item, bound_b5_60
        from .static_control_joraga_fiery_runtime import P2_B5_59_OPS, bind_p2_b5_59_effect
        if raw_effect.get("op") in P2_B5_59_OPS:
            bound_b5_59 = bind_p2_b5_59_effect(host, item, raw_effect)
            if bound_b5_59 is not None:
                return item, bound_b5_59
        from .static_control_08_runtime import P2_B6_07_OPS, bind_p2_b6_07_effect
        if raw_effect.get("op") in P2_B6_07_OPS:
            bound_b6_07 = bind_p2_b6_07_effect(host, item, raw_effect)
            if bound_b6_07 is not None:
                return item, bound_b6_07
        from .mana_casting_09_runtime import P2_B6_12_OPS, bind_p2_b6_12_effect
        if raw_effect.get("op") in P2_B6_12_OPS:
            bound_b6_12 = bind_p2_b6_12_effect(host, item, raw_effect)
            if bound_b6_12 is not None:
                return item, bound_b6_12
        from .mana_casting_kaervek_laughing_runtime import P2_B6_19_OPS, bind_p2_b6_19_effect
        if raw_effect.get("op") in P2_B6_19_OPS:
            bound_b6_19 = bind_p2_b6_19_effect(host, item, raw_effect)
            if bound_b6_19 is not None:
                return item, bound_b6_19
        from .damage_removal_07_runtime import P2_B6_21_OPS, bind_p2_b6_21_effect
        if raw_effect.get("op") in P2_B6_21_OPS:
            bound_b6_21 = bind_p2_b6_21_effect(host, item, raw_effect)
            if bound_b6_21 is not None:
                return item, bound_b6_21
        from .damage_removal_thunder_auditore_runtime import P2_B6_22_OPS, bind_p2_b6_22_effect
        if raw_effect.get("op") in P2_B6_22_OPS:
            bound_b6_22 = bind_p2_b6_22_effect(host, item, raw_effect)
            if bound_b6_22 is not None:
                return item, bound_b6_22
        from .static_control_battlefield_misthios_runtime import P2_B6_23_OPS, bind_p2_b6_23_effect
        if raw_effect.get("op") in P2_B6_23_OPS:
            bound_b6_23 = bind_p2_b6_23_effect(host, item, raw_effect)
            if bound_b6_23 is not None:
                return item, bound_b6_23
        from .tokens_counters_rooftop_afterlife_runtime import P2_B6_24_OPS, bind_p2_b6_24_effect
        if raw_effect.get("op") in P2_B6_24_OPS:
            bound_b6_24 = bind_p2_b6_24_effect(host, item, raw_effect)
            if bound_b6_24 is not None:
                return item, bound_b6_24
        from .combat_triggers_12_runtime import P2_B6_25_OPS, bind_p2_b6_25_effect
        if raw_effect.get("op") in P2_B6_25_OPS:
            bound_b6_25 = bind_p2_b6_25_effect(host, item, raw_effect)
            if bound_b6_25 is not None:
                return item, bound_b6_25
        from .damage_removal_corporeal_covetous_runtime import P2_B6_26_OPS, bind_p2_b6_26_effect
        if raw_effect.get("op") in P2_B6_26_OPS:
            bound_b6_26 = bind_p2_b6_26_effect(host, item, raw_effect)
            if bound_b6_26 is not None:
                return item, bound_b6_26
        from .static_control_elrond_fear_runtime import P2_B6_27_OPS, bind_p2_b6_27_effect
        if raw_effect.get("op") in P2_B6_27_OPS:
            bound_b6_27 = bind_p2_b6_27_effect(host, item, raw_effect)
            if bound_b6_27 is not None:
                return item, bound_b6_27
        from .combat_triggers_storm_foray_runtime import P2_B6_30_OPS, bind_p2_b6_30_effect
        if raw_effect.get("op") in P2_B6_30_OPS:
            bound_b6_30 = bind_p2_b6_30_effect(host, item, raw_effect)
            if bound_b6_30 is not None:
                return item, bound_b6_30
        from .damage_removal_witnesses_projektor_runtime import P2_B6_20_OPS, bind_p2_b6_20_effect
        if raw_effect.get("op") in P2_B6_20_OPS:
            bound_b6_20 = bind_p2_b6_20_effect(host, item, raw_effect)
            if bound_b6_20 is not None:
                return item, bound_b6_20
        from .modal_spells_glorfindel_gorbag_runtime import P2_B6_28_OPS, bind_p2_b6_28_effect
        if raw_effect.get("op") in P2_B6_28_OPS:
            bound_b6_28 = bind_p2_b6_28_effect(host, item, raw_effect)
            if bound_b6_28 is not None:
                return item, bound_b6_28
        from .tokens_counters_12_runtime import P2_B6_29_OPS, bind_p2_b6_29_effect
        if raw_effect.get("op") in P2_B6_29_OPS:
            bound_b6_29 = bind_p2_b6_29_effect(host, item, raw_effect)
            if bound_b6_29 is not None:
                return item, bound_b6_29
        from .damage_removal_hulk_jessica_runtime import P2_B5_21_OPS, bind_p2_b5_21_effect
        if raw_effect.get("op") in P2_B5_21_OPS:
            bound_b5_21 = bind_p2_b5_21_effect(host, item, raw_effect)
            if bound_b5_21 is not None:
                return item, bound_b5_21
        from .reanimate_graveyard_01_runtime import P2_B5_28_OPS, bind_p2_b5_28_effect
        if raw_effect.get("op") in P2_B5_28_OPS:
            bound_b5_28 = bind_p2_b5_28_effect(host, item, raw_effect)
            if bound_b5_28 is not None:
                return item, bound_b5_28
        from .static_control_lo_pipsqueak_runtime import P2_B5_55_OPS, bind_p2_b5_55_effect
        if raw_effect.get("op") in P2_B5_55_OPS:
            bound_b5_55 = bind_p2_b5_55_effect(host, item, raw_effect)
            if bound_b5_55 is not None:
                return item, bound_b5_55
        from .damage_removal_fire_necrotic_runtime import P2_B6_03_OPS, bind_p2_b6_03_effect
        if raw_effect.get("op") in P2_B6_03_OPS:
            bound_b6_03 = bind_p2_b6_03_effect(host, item, raw_effect)
            if bound_b6_03 is not None:
                return item, bound_b6_03
        from .mana_casting_08_runtime import P2_B4_24_OPS, bind_p2_b4_24_effect
        if raw_effect.get("op") in P2_B4_24_OPS:
            bound_b4_24 = bind_p2_b4_24_effect(host, item, raw_effect)
            if bound_b4_24 is not None:
                return item, bound_b4_24
        from .reanimate_graveyard_02_runtime import P2_B4_21_OPS, bind_p2_b4_21_effect
        if raw_effect.get("op") in P2_B4_21_OPS:
            bound_b4_21 = bind_p2_b4_21_effect(host, item, raw_effect)
            if bound_b4_21 is not None:
                return item, bound_b4_21
        from .tokens_counters_netherborn_selective_runtime import P2_B4_29_OPS, bind_p2_b4_29_effect
        if raw_effect.get("op") in P2_B4_29_OPS:
            bound_b4_29 = bind_p2_b4_29_effect(host, item, raw_effect)
            if bound_b4_29 is not None:
                return item, bound_b4_29
        from .damage_removal_bane_boneyard_runtime import P2_B4_31_OPS, bind_p2_b4_31_effect
        if raw_effect.get("op") in P2_B4_31_OPS:
            bound_b4_31 = bind_p2_b4_31_effect(host, item, raw_effect)
            if bound_b4_31 is not None:
                return item, bound_b4_31
        from .combat_triggers_revival_ruxa_runtime import P2_B4_22_OPS, bind_p2_b4_22_effect
        if raw_effect.get("op") in P2_B4_22_OPS:
            bound_b4_22 = bind_p2_b4_22_effect(host, item, raw_effect)
            if bound_b4_22 is not None:
                return item, bound_b4_22
        from .damage_removal_02_runtime import P2_B4_43_OPS, bind_p2_b4_43_effect
        if raw_effect.get("op") in P2_B4_43_OPS:
            bound_b4_43 = bind_p2_b4_43_effect(host, item, raw_effect)
            if bound_b4_43 is not None:
                return item, bound_b4_43
        from .damage_removal_03_runtime import P2_B4_44_OPS, bind_p2_b4_44_effect
        if raw_effect.get("op") in P2_B4_44_OPS:
            bound_b4_44 = bind_p2_b4_44_effect(host, item, raw_effect)
            if bound_b4_44 is not None:
                return item, bound_b4_44
        from .tokens_counters_lorthos_promise_runtime import P2_B4_48_OPS, bind_p2_b4_48_effect
        if raw_effect.get("op") in P2_B4_48_OPS:
            bound_b4_48 = bind_p2_b4_48_effect(host, item, raw_effect)
            if bound_b4_48 is not None:
                return item, bound_b4_48
        from .static_control_gwafa_oath_runtime import P2_B4_41_OPS, bind_p2_b4_41_effect
        if raw_effect.get("op") in P2_B4_41_OPS:
            bound_b4_41 = bind_p2_b4_41_effect(host, item, raw_effect)
            if bound_b4_41 is not None:
                return item, bound_b4_41
        from .combat_triggers_17_runtime import P2_B4_38_OPS, bind_p2_b4_38_effect
        if raw_effect.get("op") in P2_B4_38_OPS:
            bound_b4_38 = bind_p2_b4_38_effect(host, item, raw_effect)
            if bound_b4_38 is not None:
                return item, bound_b4_38
        from .modal_spells_02_runtime import P2_B4_36_OPS, bind_p2_b4_36_effect
        if raw_effect.get("op") in P2_B4_36_OPS:
            bound_b4_36 = bind_p2_b4_36_effect(host, item, raw_effect)
            if bound_b4_36 is not None:
                return item, bound_b4_36
        from .damage_removal_leonin_magus_runtime import P2_B4_39_OPS, bind_p2_b4_39_effect
        if raw_effect.get("op") in P2_B4_39_OPS:
            bound_b4_39 = bind_p2_b4_39_effect(host, item, raw_effect)
            if bound_b4_39 is not None:
                return item, bound_b4_39
        from .modal_spells_02_runtime import P2_B4_40_OPS, bind_p2_b4_40_effect
        if raw_effect.get("op") in P2_B4_40_OPS:
            bound_b4_40 = bind_p2_b4_40_effect(host, item, raw_effect)
            if bound_b4_40 is not None:
                return item, bound_b4_40
        from .draw_library_07_runtime import P2_B3_05_OPS, bind_p2_b3_05_effect
        if raw_effect.get("op") in P2_B3_05_OPS:
            bound_b3_05 = bind_p2_b3_05_effect(host, item, raw_effect)
            if bound_b3_05 is not None:
                return item, bound_b3_05
        from .mana_casting_hatchery_repeated_runtime import P2_B3_10_OPS, bind_p2_b3_10_effect
        if raw_effect.get("op") in P2_B3_10_OPS:
            bound_b3_10 = bind_p2_b3_10_effect(host, item, raw_effect)
            if bound_b3_10 is not None:
                return item, bound_b3_10
        from .combat_triggers_16_runtime import P2_B3_12_OPS, bind_p2_b3_12_effect
        if raw_effect.get("op") in P2_B3_12_OPS:
            bound_b3_12 = bind_p2_b3_12_effect(host, item, raw_effect)
            if bound_b3_12 is not None:
                return item, bound_b3_12
        from .mana_casting_sixth_toymaker_runtime import P2_B3_02_OPS, bind_p2_b3_02_effect
        if raw_effect.get("op") in P2_B3_02_OPS:
            bound_b3_02 = bind_p2_b3_02_effect(host, item, raw_effect)
            if bound_b3_02 is not None:
                return item, bound_b3_02
        from .mana_casting_01_runtime import P2_B3_08_OPS, bind_p2_b3_08_effect
        if raw_effect.get("op") in P2_B3_08_OPS:
            bound_b3_08 = bind_p2_b3_08_effect(host, item, raw_effect)
            if bound_b3_08 is not None:
                return item, bound_b3_08
        from .damage_removal_04_runtime import P2_B3_09_OPS, bind_p2_b3_09_effect
        if raw_effect.get("op") in P2_B3_09_OPS:
            bound_b3_09 = bind_p2_b3_09_effect(host, item, raw_effect)
            if bound_b3_09 is not None:
                return item, bound_b3_09
        from .bounce_exile_war_how_runtime import P2_B3_04_OPS, bind_p2_b3_04_effect
        if raw_effect.get("op") in P2_B3_04_OPS:
            bound_b3_04 = bind_p2_b3_04_effect(host, item, raw_effect)
            if bound_b3_04 is not None:
                return item, bound_b3_04
        from .tokens_counters_17_runtime import P2_B3_06_OPS, bind_p2_b3_06_effect
        if raw_effect.get("op") in P2_B3_06_OPS:
            bound_b3_06 = bind_p2_b3_06_effect(host, item, raw_effect)
            if bound_b3_06 is not None:
                return item, bound_b3_06
        from .combat_triggers_06_runtime import P2_B3_01_OPS, bind_p2_b3_01_effect
        if raw_effect.get("op") in P2_B3_01_OPS:
            bound_b3_01 = bind_p2_b3_01_effect(host, item, raw_effect)
            if bound_b3_01 is not None:
                return item, bound_b3_01
        from .fireflux_squad import FIREFLUX_SQUAD_OPS, bind_fireflux_squad_effect
        if raw_effect.get("op") in FIREFLUX_SQUAD_OPS:
            bound_fireflux = bind_fireflux_squad_effect(host, item, raw_effect)
            if bound_fireflux is not None:
                return item, bound_fireflux
        from .draw_library_elven_erestor_runtime import P2_B3_13_OPS, bind_p2_b3_13_effect
        if raw_effect.get("op") in P2_B3_13_OPS:
            bound_b3_13 = bind_p2_b3_13_effect(host, item, raw_effect)
            if bound_b3_13 is not None:
                return item, bound_b3_13
        from .static_control_03_runtime import P2_B3_29_OPS, bind_p2_b3_29_effect
        if raw_effect.get("op") in P2_B3_29_OPS:
            bound_b3_29 = bind_p2_b3_29_effect(host, item, raw_effect)
            if bound_b3_29 is not None:
                return item, bound_b3_29
        from .static_control_11_runtime import P2_B3_31_OPS, bind_p2_b3_31_effect
        if raw_effect.get("op") in P2_B3_31_OPS:
            bound_b3_31 = bind_p2_b3_31_effect(host, item, raw_effect)
            if bound_b3_31 is not None:
                return item, bound_b3_31
        from .draw_library_travel_azor_runtime import P2_B3_19_OPS, bind_p2_b3_19_effect
        if raw_effect.get("op") in P2_B3_19_OPS:
            bound_b3_19 = bind_p2_b3_19_effect(host, item, raw_effect)
            if bound_b3_19 is not None:
                return item, bound_b3_19
        from .mana_casting_rise_saint_runtime import P2_B3_23_OPS, bind_p2_b3_23_effect
        if raw_effect.get("op") in P2_B3_23_OPS:
            bound_b3_23 = bind_p2_b3_23_effect(host, item, raw_effect)
            if bound_b3_23 is not None:
                return item, bound_b3_23
        from .draw_library_01_runtime import P2_B3_28_OPS, bind_p2_b3_28_effect
        if raw_effect.get("op") in P2_B3_28_OPS:
            bound_b3_28 = bind_p2_b3_28_effect(host, item, raw_effect)
            if bound_b3_28 is not None:
                return item, bound_b3_28
        from .bounce_exile_kayla_muzzio_runtime import P2_B3_30_OPS, bind_p2_b3_30_effect
        if raw_effect.get("op") in P2_B3_30_OPS:
            bound_b3_30 = bind_p2_b3_30_effect(host, item, raw_effect)
            if bound_b3_30 is not None:
                return item, bound_b3_30
        from .mana_casting_08_runtime import P2_B3_17_OPS, bind_p2_b3_17_effect
        if raw_effect.get("op") in P2_B3_17_OPS:
            bound_b3_17 = bind_p2_b3_17_effect(host, item, raw_effect)
            if bound_b3_17 is not None:
                return item, bound_b3_17
        from .reanimate_graveyard_01_runtime import P2_B3_18_OPS, bind_p2_b3_18_effect
        if raw_effect.get("op") in P2_B3_18_OPS:
            bound_b3_18 = bind_p2_b3_18_effect(host, item, raw_effect)
            if bound_b3_18 is not None:
                return item, bound_b3_18
        from .combat_triggers_vulpine_expand_runtime import P2_B3_24_OPS, bind_p2_b3_24_effect
        if raw_effect.get("op") in P2_B3_24_OPS:
            bound_b3_24 = bind_p2_b3_24_effect(host, item, raw_effect)
            if bound_b3_24 is not None:
                return item, bound_b3_24
        from .combat_triggers_07_runtime import P2_B3_25_OPS, bind_p2_b3_25_effect
        if raw_effect.get("op") in P2_B3_25_OPS:
            bound_b3_25 = bind_p2_b3_25_effect(host, item, raw_effect)
            if bound_b3_25 is not None:
                return item, bound_b3_25
        from .tokens_counters_10_runtime import P2_B3_21_OPS, bind_p2_b3_21_effect
        if raw_effect.get("op") in P2_B3_21_OPS:
            bound_b3_21 = bind_p2_b3_21_effect(host, item, raw_effect)
            if bound_b3_21 is not None:
                return item, bound_b3_21
        from .damage_removal_07_runtime import P2_B3_26_OPS, bind_p2_b3_26_effect
        if raw_effect.get("op") in P2_B3_26_OPS:
            bound_b3_26 = bind_p2_b3_26_effect(host, item, raw_effect)
            if bound_b3_26 is not None:
                return item, bound_b3_26
        from .modal_spells_brimaz_dromoka_runtime import P2_B3_20_OPS, bind_p2_b3_20_effect
        if raw_effect.get("op") in P2_B3_20_OPS:
            bound_b3_20 = bind_p2_b3_20_effect(host, item, raw_effect)
            if bound_b3_20 is not None:
                return item, bound_b3_20
        from .tokens_counters_17_runtime import P2_B3_44_OPS, bind_p2_b3_44_effect
        if raw_effect.get("op") in P2_B3_44_OPS:
            bound_b3_44 = bind_p2_b3_44_effect(host, item, raw_effect)
            if bound_b3_44 is not None:
                return item, bound_b3_44
        from .reanimate_graveyard_02_runtime import P2_B3_35_OPS, bind_p2_b3_35_effect
        if raw_effect.get("op") in P2_B3_35_OPS:
            bound_b3_35 = bind_p2_b3_35_effect(host, item, raw_effect)
            if bound_b3_35 is not None:
                return item, bound_b3_35
        from .tokens_counters_11_runtime import P2_B3_36_OPS, bind_p2_b3_36_effect
        if raw_effect.get("op") in P2_B3_36_OPS:
            bound_b3_36 = bind_p2_b3_36_effect(host, item, raw_effect)
            if bound_b3_36 is not None:
                return item, bound_b3_36
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return None


def _bind_event_resolution_results(host, item, raw_effect):
    if raw_effect.get("amount") == "original_attacker_power":
        from ..rules.event_damage_sources import _information, EventDamageSourceReference
        from ..rules.turn_retained_resolution_mana import ATTACKER_POWER, attacker_effect
        from ..native_rules import native

        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or ATTACKER_POWER not in program.capability_dependencies or raw_effect != attacker_effect()
                or item.context.get("original_attacker_mana") is not True):
            raise SemanticNodeError("Missing original attacking creature")
        info = _information(item.context, EventDamageSourceReference("creature.attacks"))
        snapshot = info.source_snapshot
        card = host.state.cards.get(snapshot.object_id)
        power = info.dealer_power
        if (card and card.logical_object_id == snapshot.logical_object_id and card.zone == "battlefield"
                and not card.phased_out):
            power = host._numeric_stat(card.object_id, "power")
        amount = native.retained_power_total([power])
        return item, {**raw_effect, "amount": amount} if amount else None
    if raw_effect.get("production") == "attacking_power":
        from ..native_rules import native
        from ..rules.other_attacker_token_modes import _other_attacking_creatures
        from ..resolution_mana_model import RetainedColorChoice

        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or "mana.production.retained_attacking_power" not in program.capability_dependencies
                or item.context.get("event") != "creature.attacks"
                or raw_effect != RetainedColorChoice.printed("attacking_power").effect()):
            raise SemanticNodeError("Unbound retained attack mana")
        powers = [host._numeric_stat(card.object_id, "power")
                  for card in _other_attacking_creatures(host, None)] if host.state.combat else []
        amount = native.retained_power_total(powers)
        if amount is None:
            raise SemanticNodeError("Attacking power exceeds the mana range")
        return item, {**raw_effect, "amount": amount}
    from ..rules.combat_return_search import FIELD as SEARCH_FIELD, program_dependencies as search_dependencies
    if SEARCH_FIELD in raw_effect:
        program = host.semantics.get(item.semantic_key) if item.semantic_key else None
        if (program is None or item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True
                or not host.semantic_program_is_current_trusted(program)
                or not set(search_dependencies(program)) <= set(program.capability_dependencies)
                or raw_effect != program.effects[0]):
            raise SemanticNodeError("Missing trusted combat return instruction")
        source = host.state.cards.get(item.source_object_id)
        if (source is None or source.zone != "battlefield" or source.phased_out
                or source.logical_object_id != item.context.get("source_logical_object_id")):
            return item, None
        return item, raw_effect
    from ..rules.casting.mana_spend_triggers import COMMANDER_SPEND_FIELD, bind_commander_spend_scry

    if COMMANDER_SPEND_FIELD in item.context:
        try:
            return item, bind_commander_spend_scry(host.state, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.loyalty_spell_results import VAMPIRE_COUNTER_FIELD, bind_loyalty_vampire_counter
    from ..rules.combat_artifact_counter_choice import FIELD as ARTIFACT_COUNTER_CHOICE, bind_artifact_counter_choice

    if "reselect_attack" in raw_effect:
        from ..rules.attack_reselection import bind_reselection
        try:
            return item, bind_reselection(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if "reselect_attack_batch" in raw_effect:
        from ..rules.attack_reselection_batch import bind_reselection_batch
        try:
            return item, bind_reselection_batch(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if ARTIFACT_COUNTER_CHOICE in raw_effect:
        try:
            return item, bind_artifact_counter_choice(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if VAMPIRE_COUNTER_FIELD in raw_effect:
        try:
            return item, bind_loyalty_vampire_counter(host, item, raw_effect)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.entry_explore import FIELD as ENTRY_EXPLORE_FIELD, bind_entry_explore

    if ENTRY_EXPLORE_FIELD in raw_effect:
        try:
            return item, bind_entry_explore(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.declared_attacks_damage import FIELD as ATTACK_RECIPIENT_DAMAGE_FIELD, bind_attack_recipient_damage

    if ATTACK_RECIPIENT_DAMAGE_FIELD in raw_effect:
        try:
            return item, bind_attack_recipient_damage(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if occurrence := _bind_original_occurrence_result(host, item, raw_effect):
        return occurrence
    from ..rules.cast_spell_color_counters import FIELD as CAST_COLOR_COUNTER_FIELD, bind_cast_spell_color_counters

    if CAST_COLOR_COUNTER_FIELD in raw_effect:
        try:
            return item, bind_cast_spell_color_counters(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.event_player_result_shapes import NONCOMBAT_OPPONENT_DRAW_FIELD, bind_noncombat_opponent_damage_draw

    if NONCOMBAT_OPPONENT_DRAW_FIELD in raw_effect:
        try:
            return item, bind_noncombat_opponent_damage_draw(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.ring_capability_shapes import RING_COLOR_SEARCH_FIELD, bind_ring_legendary_color_search

    if RING_COLOR_SEARCH_FIELD in raw_effect:
        try:
            return item, bind_ring_legendary_color_search(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.amass_capability_shapes import CAST_AMASS_FIELD, bind_cast_amass_amount

    if CAST_AMASS_FIELD in raw_effect:
        try:
            return item, bind_cast_amass_amount(host, item, raw_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.entry_and_death_characteristics import DEATH_ENCHANTMENT_RETURN_FIELD, verify_enchantment_return_origin
    from ..rules.emblem_cast_target_control import bind_emblem_cast_target_control
    from ..rules.grouped_controller_tap_state import bind_grouped_controlled_tap_state

    if DEATH_ENCHANTMENT_RETURN_FIELD in raw_effect:
        verify_enchantment_return_origin(host, item, raw_effect)
    from ..rules.casting.spell_text import scoped_cast_text_instruction
    from ..rules.event_player_result_shapes import bind_damaged_player_artifact_treasures, bind_event_player_count_effect
    from ..rules.combat_damaged_player_metrics import bind_combat_damaged_player_metric
    return _bind_referenced_resolution_results(host, bind_combat_damaged_player_metric, bind_damaged_player_artifact_treasures, bind_emblem_cast_target_control, bind_event_player_count_effect, bind_grouped_controlled_tap_state, item, raw_effect, scoped_cast_text_instruction)


def _bind_referenced_resolution_results(host, bind_combat_damaged_player_metric, bind_damaged_player_artifact_treasures, bind_emblem_cast_target_control, bind_event_player_count_effect, bind_grouped_controlled_tap_state, item, raw_effect, scoped_cast_text_instruction):
    from ..rules.fractional_player_result_shapes import bind_half_library_draw
    from ..rules.other_spell_history_shapes import bind_other_spell_draw
    from ..rules.scheduled_player_shapes import bind_upkeep_hand_count_mill, bind_upkeep_source_counter_draw
    from ..rules.owner_library_position_shapes import bind_draw_source_owner_top_move
    from ..rules.attack_batches import bind_attacking_opponent_draw, bind_attacking_opponent_token
    from ..rules.death_controller_opponents import bind_death_opponent_result
    from ..rules.announced_token_sweep import TOKEN_SWEEP_RESULT_FIELD, validate_token_sweep_result

    from ..rules.source_counter_mill_choice import bind_source_counter_mill
    from ..rules.repeat_top_hand_life import bind_repeat_top_hand_life
    from ..rules.recipient_counter_damage import bind_recipient_counter_damage
    from ..rules.paid_discard_damage import bind_paid_nonland_damage
    from ..rules.private_look_land_or_hand import bind_private_land_hand
    from ..rules.apnap_type_return import bind_type_return
    from ..rules.linked_landfall_play import bind_exploration_settlement
    from ..rules.prior_qualified_cast_copy import bind_prior_cast_copy
    from ..rules.impulse_spawn_settlement import RECEIPT_FIELD, bind_spawn_settlement
    from ..rules.loyalty_spell_results import (
        bind_loyalty_hand_count_counters, is_loyalty_hand_count_counters,
    )
    from ..rules.token_creation_reflexive import bind_empower_jace
    from ..rules.loyalty_spell_results import bind_loyalty_removal_impulse
    from ..rules.power_counted_impulse import bind_resolution as bind_power_counted_impulse
    from ..rules.entrant_x_reflexive import bind_paid_entrant_counters

    from ..rules.combat_receiving_life import bind_combat_receiving_life
    from ..rules.variable_private_draw import FIELD, VERSION, bind as bind_variable_draw
    try:
        if FIELD in raw_effect or (raw_effect.get("op") == "offer_optional_effect"
                                   and raw_effect.get("schema_version") == VERSION):
            return item, bind_variable_draw(host, item, raw_effect)
        if raw_effect.get("op") == "destroy_all" and "followup" in raw_effect:
            from ..rules.committed_zombie import bind_order
            raw_effect = bind_order(host, item, raw_effect)
        if TOKEN_SWEEP_RESULT_FIELD in raw_effect:
            validate_token_sweep_result(host, item, raw_effect)
        raw_effect = bind_paid_entrant_counters(host, item, raw_effect)
        if raw_effect is None:
            return item, None
        raw_effect = bind_emblem_cast_target_control(host.state, item, raw_effect)
        if raw_effect is None:
            return item, None
        if is_loyalty_hand_count_counters(raw_effect):
            hand_size = len(host.state.players[item.controller].zones["hand"])
            raw_effect = bind_loyalty_hand_count_counters(item, raw_effect, amount=hand_size)
            if raw_effect is None:
                return item, None
        from ..rules.creature_control_draw_wipe import bind_creature_control_draw

        if "controls_permanent_named" in raw_effect:
            from ..rules.named_controller_draw import bind as bind_named_draw

            raw_effect = bind_named_draw(host, item, raw_effect)
            if raw_effect is None:
                return item, None

        from ..rules.sphinx_attack_mill_cast import bind_count as bind_sphinx_mill_count
        raw_effect = bind_sphinx_mill_count(host, item, raw_effect)
        from ..rules.ertai_entry_modes import bind as bind_ertai_entry
        from ..rules.first_cast_reveal import bind as bind_first_cast_reveal
        from ..rules.florian_top_selection import bind_count as bind_florian_count
        from ..rules.level_up_granted_attack import bind_draw as bind_level_up_draw
        from ..rules.mythos_keep_types import bind as bind_mythos_keeper

        for binder in (bind_first_cast_reveal, bind_level_up_draw, bind_mythos_keeper,
                       bind_ertai_entry, bind_florian_count):
            raw_effect = binder(host, item, raw_effect)
            if raw_effect is None:
                return item, None
        from ..rules.monarch_combat_creatures import bind as bind_monarch_creature_damage

        raw_effect = bind_monarch_creature_damage(host, item, raw_effect)
        from ..rules.random_survivor import bind_random_survivor
        raw_effect = bind_random_survivor(host, item, raw_effect)
        raw_effect = bind_creature_control_draw(host, item, raw_effect)
        raw_effect = bind_grouped_controlled_tap_state(host, item, raw_effect)
        scoped_item, raw_effect = scoped_cast_text_instruction(item, raw_effect)
        raw_effect = bind_combat_damaged_player_metric(host, scoped_item, raw_effect)
        if raw_effect is None:
            return scoped_item, None
        raw_effect = bind_draw_source_owner_top_move(scoped_item, raw_effect)
        raw_effect = bind_half_library_draw(host.state, scoped_item, raw_effect)
        from ..rules.nonhand_cast_draw import bind_nonhand_cast_draw

        raw_effect = bind_nonhand_cast_draw(host.state, scoped_item, raw_effect)
        if raw_effect is None:
            return scoped_item, None
        from ..rules.paid_exile_creature_power import bind_paid_exile_power_damage

        raw_effect = bind_paid_exile_power_damage(host.state, scoped_item, raw_effect)
        if raw_effect is None:
            return scoped_item, None
        from ..hand_entry_queries import bind_cast_x_permanent_hand_query

        raw_effect = bind_cast_x_permanent_hand_query(scoped_item, raw_effect)
        raw_effect = bind_event_player_count_effect(host.state, scoped_item, raw_effect)
        raw_effect = bind_damaged_player_artifact_treasures(host, scoped_item, raw_effect)
        raw_effect = bind_upkeep_source_counter_draw(host, scoped_item, raw_effect)
        raw_effect = bind_upkeep_hand_count_mill(host, scoped_item, raw_effect)
        if raw_effect is None:
            return scoped_item, None
        from ..rules.turned_face_up_pump import bind_turned_face_up_pump

        raw_effect = bind_turned_face_up_pump(host, scoped_item, raw_effect)
        if raw_effect is None:
            return scoped_item, None
        from ..rules.paired_kicker_entry_life import bind_paired_kicker_entry_life

        raw_effect = bind_paired_kicker_entry_life(host, scoped_item, raw_effect)
        if raw_effect is None:
            return scoped_item, None
        from ..rules.library_selection_capability_shapes import (
            SADDLED_TOP_HAND_BRANCH_FIELD,
            revealed_top_hand_life_effect,
            revealed_top_hand_opponent_life_effect,
            validate_revealed_top_hand_life,
        )

        if SADDLED_TOP_HAND_BRANCH_FIELD in raw_effect:
            from ..saddle import SADDLED_ATTACK_FIELD, is_saddled

            try:
                validate_revealed_top_hand_life(raw_effect, allow_saddled_branch=True)
            except (TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            source_card = (
                host.state.cards.get(scoped_item.source_object_id)
                if scoped_item.source_object_id
                else None
            )
            if (source_card is not None
                    and source_card.zone == "battlefield"
                    and not source_card.phased_out
                    and source_card.logical_object_id == scoped_item.source_logical_object_id):
                saddled = is_saddled(source_card)
            else:
                saddled = (scoped_item.context or {}).get(SADDLED_ATTACK_FIELD) is True
            raw_effect = (
                revealed_top_hand_opponent_life_effect("lose_life_each_opponent")
                if saddled
                else revealed_top_hand_life_effect()
            )
        raw_effect = bind_experience_graveyard_return(host, scoped_item, raw_effect)
        raw_effect = bind_experience_scheduled_result(host, scoped_item, raw_effect)
        if raw_effect is None:
            return scoped_item, None
        raw_effect = bind_upkeep_source_counter_sacrifice(host, scoped_item, raw_effect)
        from ..rules.opponent_mana_tap_lands import bind_opponent_mana_tap_lands
        from ..rules.upkeep_fade_counter_tap import bind_upkeep_fade_tap

        raw_effect = bind_opponent_mana_tap_lands(host, scoped_item, raw_effect)
        if raw_effect is None:
            return scoped_item, None
        raw_effect = bind_upkeep_fade_tap(host, scoped_item, raw_effect)
        if raw_effect is None:
            return scoped_item, None
        from ..rules.source_power_firebending import bind_source_power_firebending

        raw_effect = bind_source_power_firebending(host, scoped_item, raw_effect)
        raw_effect = bind_counter_scaled_annihilator(host, scoped_item, raw_effect)
        raw_effect = bind_other_spell_draw(host.state, scoped_item, raw_effect)
        raw_effect = bind_qualified_token_creators(host, raw_effect)
        raw_effect = bind_loyalty_removal_impulse(host, scoped_item, raw_effect)
        raw_effect = bind_empower_jace(host, scoped_item, raw_effect)
        raw_effect = bind_power_counted_impulse(host, scoped_item, raw_effect)
        if raw_effect is not None:
            raw_effect = bind_death_opponent_result(host, scoped_item, raw_effect)
        if raw_effect is not None:
            raw_effect = bind_attacking_opponent_token(host, scoped_item, raw_effect)
        if raw_effect is not None:
            from ..rules.attack_discard import bind as bind_attack_discard
            raw_effect = bind_attack_discard(host, scoped_item, raw_effect)
        if raw_effect is not None:
            raw_effect = bind_attacking_opponent_draw(host, scoped_item, raw_effect)
        if raw_effect is not None:
            from ..rules.attacking_opponent_untap import bind_attacking_opponent_untap

            raw_effect = bind_attacking_opponent_untap(host, scoped_item, raw_effect)
        if raw_effect is not None:
            from ..rules.departure_counter_copy import bind_departure_counter_mutagen

            raw_effect = bind_departure_counter_mutagen(host, scoped_item, raw_effect)
        if raw_effect is not None:
            from ..rules.cast_coin_transform import bind_owner_transform_resolution

            raw_effect = bind_owner_transform_resolution(host, scoped_item, raw_effect)
            if raw_effect is not None:
                raw_effect = bind_source_counter_mill(host, scoped_item, raw_effect)
            if raw_effect is not None:
                raw_effect = bind_repeat_top_hand_life(host, scoped_item, raw_effect)
            if raw_effect is not None:
                raw_effect = bind_recipient_counter_damage(host, scoped_item, raw_effect)
            if raw_effect is not None:
                raw_effect = bind_paid_nonland_damage(host, scoped_item, raw_effect)
            if raw_effect is not None:
                raw_effect = bind_private_land_hand(host, scoped_item, raw_effect)
            if raw_effect is not None:
                raw_effect = bind_type_return(host, scoped_item, raw_effect)
            if raw_effect is not None:
                raw_effect = (bind_spawn_settlement(host, scoped_item, raw_effect) if RECEIPT_FIELD in raw_effect
                              else bind_exploration_settlement(host, scoped_item, raw_effect))
            if raw_effect is not None:
                raw_effect = bind_prior_cast_copy(host, scoped_item, raw_effect)

            if raw_effect is not None:
                raw_effect = bind_combat_receiving_life(host, scoped_item, raw_effect)
            if raw_effect is not None:
                from ..rules.defending_artifact_damage import bind_damage as bind_defending_artifact_damage

                raw_effect = bind_defending_artifact_damage(host, scoped_item, raw_effect)
            if raw_effect is not None:
                from ..rules.defending_equipped_damage import bind_damage as bind_defending_equipped_damage

                raw_effect = bind_defending_equipped_damage(host, scoped_item, raw_effect)
            if raw_effect is not None:
                from ..rules.end_step_nonattacker_damage import bind_end_step_nonattacker_damage

                raw_effect = bind_end_step_nonattacker_damage(host, scoped_item, raw_effect)
            if raw_effect is not None:
                from ..rules.spell_cast_events import bind_off_turn_cast_draw

                raw_effect = bind_off_turn_cast_draw(host, scoped_item, raw_effect)
            if raw_effect is not None:
                from ..rules.source_power_self_counters import bind as bind_source_power_self_counters

                raw_effect = bind_source_power_self_counters(host, scoped_item, raw_effect)
    except ValueError as exc:
        raise SemanticNodeError(str(exc)) from exc
    return scoped_item, raw_effect


def _bound_recipient_has_left(host, item, raw_effect, effect):
    if (effect.get("op") == "discard_whole_hands"
            and tuple(raw_effect.get("players", ())) == ("$context.target",)):
        recipient, = effect["players"]
        return recipient in host.state.players and not host.state.players[recipient].in_game
    if effect.get("op") == "draw":
        from ..rules.attacked_player_life import grouped_attack_draw_recipient_has_left

        if grouped_attack_draw_recipient_has_left(host, item, raw_effect, effect):
            return True
    if effect.get("op") == "place_player_counters":
        if raw_effect.get("target") == "$context.target" and effect.get("counter") == "poison":
            recipient = host.state.players.get(effect.get("target"))
            if recipient is not None and not recipient.in_game:
                return True
        if raw_effect.get("target") == "$context.defending_player" and effect.get("counter") == "rad":
            recipient = host.state.players.get(effect.get("target"))
            if recipient is not None and not recipient.in_game:
                return True
        from ..rules.unblocked_attackers import unblocked_poison_recipient_has_left
        if unblocked_poison_recipient_has_left(host, item, raw_effect, effect):
            return True
    if effect.get("op") == "prohibit_casting_until_end_of_turn":
        from ..rules.temporary_cast_restrictions import attacked_defender_cast_recipient_has_left

        if attacked_defender_cast_recipient_has_left(host, raw_effect, effect):
            return True
    if effect.get("op") == "choose_cards_apnap" and effect.get("then") in {"exile", "return_owner_hand", "sacrifice"}:
        from ..rules.event_player_choice_shapes import event_bound_public_choice_recipient_has_left

        if event_bound_public_choice_recipient_has_left(host, raw_effect, effect):
            return True
    if effect.get("op") == "discard_random_cards":
        from ..random_discard import blocked_defender_discard_recipient_has_left

        if blocked_defender_discard_recipient_has_left(host, raw_effect, effect):
            return True
    if effect.get("op") == "mill":
        from ..milling import event_mill_recipient_has_left
        if event_mill_recipient_has_left(host, raw_effect, effect):
            return True
    return False


def _finalize_stack_resolution_effect(host, item, scoped_item, raw_effect, effect, optional_usage):
    """Apply availability checks to a bound instruction and finish its context."""
    from ..event_card_return import prepare_event_library_order
    from ..rules.casting.spell_text import cast_text_instruction_has_no_target

    if raw_effect.get('op') == 'offer_optional_effect':
        if optional_usage is not None and not _can_choose_limited_optional_result(host, item, effect):
            return None
        effect = _prepare_available_optional_effect(host, scoped_item, raw_effect, effect)
        if effect is None:
            return None
    if raw_effect.get("players") == "$targets":
        if effect.get("players") == []:
            return None
        amount_field = {"life": "delta", "choose_cards_apnap": "count"}.get(effect.get("op"))
        amount = raw_effect.get(amount_field)
        if isinstance(amount, Mapping) and type(effect.get(amount_field)) is int and effect[amount_field] == 0:
            from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_KIND
            if amount.get("kind") == PUBLIC_QUERY_AMOUNT_KIND:
                return None
    if _is_zero_declared_result(host, effect, raw_effect, scoped_item):
        return None
    if _bound_recipient_has_left(host, item, raw_effect, effect):
        return None
    from ..turn_skip_model import TURN_SKIP_OPERATION

    # CR 701.44c: a source instructed to explore still explores using LKI if it
    # has left the battlefield or re-entered as a new object.
    if (effect.get("op") == "explore"
            and raw_effect.get("card") == "$source.zone_object"
            and raw_effect.get("player") == "$source.controller"
            and effect.get("card") is None):
        source_ref = host._stack_source_ref(scoped_item)
        if source_ref:
            effect = {**effect, "card": source_ref}

    if (any(key in effect and effect.get(key) is None for key in ('target', 'stack', 'card', 'object'))
        or (scoped_item is not item or raw_effect.get("op") in (TURN_SKIP_OPERATION, "extra_turn"))
        and cast_text_instruction_has_no_target(raw_effect, effect)):
        host._log(
            item.controller, 'effect.target.skipped',
            f'Skipped a target-dependent part of {item.ref}.',
            {'stack': item.ref, 'operation': effect.get('op'), 'reason': 'that target is illegal'},
            importance=1,
        )
        return None
    from ..discard_effect_origin import bind_discard_effect_origin
    if effect.get("op") == "discard_random_cards" and isinstance(raw_effect.get("count"), Mapping):
        from _quorune_rules_native import native_announced_random_discard_count
        from ..query_effect_amount_model import CastXAmountSpec

        announced = scoped_item.x_value
        try:
            if CastXAmountSpec.from_dict(raw_effect["count"]) != CastXAmountSpec():
                raise ValueError("Random hand selection requires unscaled X")
            positive = native_announced_random_discard_count(announced, effect.get("count"))
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if not positive:
            return None
        effect = {**effect, "_announced_x": announced}
    try:
        effect = bind_discard_effect_origin(host.state, scoped_item, effect)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return prepare_event_library_order(host, effect)
