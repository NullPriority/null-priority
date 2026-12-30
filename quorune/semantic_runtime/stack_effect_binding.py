"""Bind stack-resolution results and check their availability before execution."""

from __future__ import annotations

from importlib import import_module
from importlib.util import resolve_name
import sys
from typing import Any, Mapping

from .optional_effect_availability import _prepare_available_optional_effect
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


_DIRECT = "direct"
_IF_NOT_NONE = "if_not_none"
_PAIR = "pair"


def _resolve_module(abs_module_name: str) -> Any:
    module = sys.modules.get(abs_module_name)
    if module is None:
        module = import_module(abs_module_name)
    return module


def _iter_spec_ops(module: Any, ops_attr: str | tuple[str, ...]) -> tuple[str, ...]:
    if isinstance(ops_attr, tuple):
        collected: list[str] = []
        for attr in ops_attr:
            value = getattr(module, attr)
            if isinstance(value, str):
                collected.append(value)
            else:
                collected.extend(value)
        return tuple(collected)
    value = getattr(module, ops_attr)
    if isinstance(value, str):
        return (value,)
    return tuple(value)


class _LazyOpDispatcher:
    """Progressive lazy op-indexed dispatcher preserving precedence and patchability."""

    __slots__ = ("_specs", "_default_mode", "_index", "_cursor")

    def __init__(
        self,
        specs: tuple[tuple[Any, ...], ...],
        *,
        default_mode: str = _IF_NOT_NONE,
    ) -> None:
        self._specs = specs
        self._default_mode = default_mode
        self._index: dict[str, list[tuple[str, str, str]]] = {}
        self._cursor = 0

    def _invoke(
        self,
        entry: tuple[str, str, str],
        host: Any,
        item: Any,
        raw_effect: Mapping[str, Any],
    ) -> tuple[bool, Any]:
        abs_module, binder_name, mode = entry
        binder = getattr(_resolve_module(abs_module), binder_name)
        result = binder(host, item, raw_effect)
        if mode == _DIRECT:
            return True, (item, result)
        if mode == _PAIR:
            if result is not None:
                return True, result
            return False, None
        if result is not None:
            return True, (item, result)
        return False, None

    def _load_next_spec(self) -> tuple[tuple[str, ...], tuple[str, str, str]]:
        spec = self._specs[self._cursor]
        self._cursor += 1
        rel_module, ops_attr, binder_name = spec[0], spec[1], spec[2]
        mode = spec[3] if len(spec) > 3 else self._default_mode
        abs_module = resolve_name(rel_module, __package__)
        module = _resolve_module(abs_module)
        ops = tuple(dict.fromkeys(_iter_spec_ops(module, ops_attr)))
        entry = (abs_module, binder_name, mode)
        for op_name in ops:
            self._index.setdefault(op_name, []).append(entry)
        return ops, entry

    def dispatch(
        self,
        host: Any,
        item: Any,
        raw_effect: Mapping[str, Any],
    ) -> Any:
        op = raw_effect.get("op")
        if op is None:
            return None
        candidates = self._index.get(op)
        if candidates:
            for entry in candidates:
                matched, value = self._invoke(entry, host, item, raw_effect)
                if matched:
                    return value
        while self._cursor < len(self._specs):
            ops, entry = self._load_next_spec()
            if op in ops:
                matched, value = self._invoke(entry, host, item, raw_effect)
                if matched:
                    return value
        return None


_COMBAT_CHAPTER_BINDER_SPECS: tuple[tuple[str, str, str], ...] = (
    ('.tokens_counters_08_runtime', 'P2_B1_15_OPS', 'bind_p2_b1_15_effect'),
    ('.combat_triggers_09_runtime', 'P2_B2_19_OPS', 'bind_p2_b2_19_effect'),
    ('.mana_casting_07_runtime', 'P2_B2_20_OPS', 'bind_p2_b2_20_effect'),
    ('.mana_casting_obscuring_panoptic_runtime', 'P2_B2_06_OPS', 'bind_p2_b2_06_effect'),
    ('.combat_triggers_02_runtime', 'P2_B2_04_OPS', 'bind_p2_b2_04_effect'),
    ('.combat_triggers_13_runtime', 'P2_B1_24_OPS', 'bind_p2_b1_24_effect'),
    ('.static_control_01_runtime', 'P2_B1_16_OPS', 'bind_p2_b1_16_effect'),
    ('.draw_library_reverse_river_runtime', 'P2_B2_16_OPS', 'bind_p2_b2_16_effect'),
    ('.draw_library_04_runtime', 'P2_B2_05_OPS', 'bind_p2_b2_05_effect'),
    ('.tokens_counters_07_runtime', 'P2_B2_23_OPS', 'bind_p2_b2_23_effect'),
    ('.tokens_counters_02_runtime', 'P2_B2_10_OPS', 'bind_p2_b2_10_effect'),
    ('.damage_removal_01_runtime', 'P2_B2_13_OPS', 'bind_p2_b2_13_effect'),
    ('.combat_triggers_03_runtime', 'P2_B2_27_OPS', 'bind_p2_b2_27_effect'),
    ('.combat_triggers_04_runtime', 'P2_B2_31_OPS', 'bind_p2_b2_31_effect'),
    ('.tokens_counters_02_runtime', 'P2_B2_32_OPS', 'bind_p2_b2_32_effect'),
    ('.static_control_07_runtime', 'P2_B2_36_OPS', 'bind_p2_b2_36_effect'),
    ('.mana_casting_04_runtime', 'P2_B2_45_OPS', 'bind_p2_b2_45_effect'),
    ('.static_control_02_runtime', 'P2_B2_51_OPS', 'bind_p2_b2_51_effect'),
    ('.draw_library_01_runtime', 'P2_B2_08_OPS', 'bind_p2_b2_08_effect'),
    ('.static_control_09_runtime', 'P2_B2_22_OPS', 'bind_p2_b2_22_effect'),
    ('.tokens_counters_01_runtime', 'P2_B2_17_OPS', 'bind_p2_b2_17_effect'),
    ('.static_control_06_runtime', 'P2_B2_26_OPS', 'bind_p2_b2_26_effect'),
    ('.tokens_counters_06_runtime', 'P2_B2_28_OPS', 'bind_p2_b2_28_effect'),
    ('.tokens_counters_13_runtime', 'P2_B2_30_OPS', 'bind_p2_b2_30_effect'),
)

_COMBAT_CHAPTER_DISPATCHER = _LazyOpDispatcher(
    _COMBAT_CHAPTER_BINDER_SPECS,
    default_mode=_DIRECT,
)

_OCCURRENCE_OP_BINDER_SPECS: tuple[tuple[Any, ...], ...] = (
    ('..rules.opponent_land_prefix', 'OPERATION', 'bind_opponent_land_prefix', _DIRECT),
    ('..rules.spreading_plague', 'OPERATION', 'bind', _DIRECT),
    ('..rules.indulgent_tormentor', 'OPERATION', 'bind', _DIRECT),
    ('..rules.convoked_connive', 'OPERATION', 'bind_convoked_connive', _DIRECT),
    ('..rules.equipped_combat_damage_effects', 'CONNIVE_X_OPERATION', 'prepare_equipped_connive_x_instruction', _DIRECT),
    ('..rules.equipped_combat_damage_effects', 'GY_CAST_OPERATION', 'prepare_equipped_gy_cast_instruction', _DIRECT),
    ('..rules.combat_damage_remove_time_counters', 'OPERATION', 'bind_combat_damage_remove_time_counters', _DIRECT),
    ('..rules.p2_b1_w06', 'BRIMAZ_BLOCK_OP', 'bind_brimaz_block_token', _DIRECT),
    ('.bounce_exile_04_runtime', 'HAKBAL_COMBAT_EXPLORE_OP', 'bind_hakbal_combat_explore', _DIRECT),
    ('.bounce_exile_04_runtime', 'HAKBAL_ATTACK_OP', 'bind_hakbal_attack_land_or_draw', _DIRECT),
    ('.bounce_exile_04_runtime', ('NARFI_CH1_MILL_OP', 'NARFI_CH1_EXILE_OP', 'NARFI_CH23_OP'), '_bind_narfi_occurrence', _PAIR),
    ('.bounce_exile_04_runtime', 'NICANZIL_LAND_OP', 'bind_nicanzil_explore_land', _DIRECT),
    ('.bounce_exile_04_runtime', 'NICANZIL_NONLAND_OP', 'bind_nicanzil_explore_nonland', _DIRECT),
    ('..rules.p2_b1_w06', 'YAO_GUAI_ETB_OP', 'bind_yao_guai_etb_destroy', _DIRECT),
    ('..rules.p2_b1_w06', 'MIRKO_END_STEP_OP', 'bind_mirko_end_step_reanimate', _DIRECT),
    ('.combat_triggers_11_runtime', 'MR_HOUSE_TRIGGER_OP', 'bind_mr_house_roll_trigger', _DIRECT),
    ('.combat_triggers_11_runtime', 'MR_HOUSE_ACTIVATE_OP', 'bind_mr_house_roll_dice', _DIRECT),
    ('.combat_triggers_11_runtime', 'TAGGERDY_BATTALION_OP', 'bind_taggerdy_battalion', _DIRECT),
    ('.combat_triggers_12_runtime', 'NACATL_ATTACK_OP', 'bind_nacatl_attack_copies', _DIRECT),
    ('..rules.p2_b1_w02', 'HAVOC_EATER_ETB_OP', 'bind_havoc_eater_etb', _DIRECT),
    ('..rules.p2_b1_w02', 'FATHOM_CAPTAIN_ATTACK_OP', 'bind_fathom_fleet_captain_attack', _DIRECT),
    ('..rules.p2_b1_w02', 'BREECHES_IMPULSE_OP', 'bind_breeches_pirate_impulse', _DIRECT),
    ('.tokens_counters_03_runtime', 'BOLTBENDER_OP', 'bind_boltbender_retarget', _DIRECT),
    ('.tokens_counters_03_runtime', 'EXPERIMENT_TWELVE_OP', 'bind_experiment_twelve_power_counters', _DIRECT),
    ('.tokens_counters_03_runtime', 'PRINTLIFTER_OOZE_OP', 'bind_printlifter_ooze_token', _DIRECT),
    ('.tokens_counters_09_runtime', 'NUKA_NUKE_ARM_OP', 'bind_nuka_nuke_arm', _DIRECT),
    ('.tokens_counters_09_runtime', 'NUKA_NUKE_GRANT_OP', 'bind_nuka_nuke_grant', _DIRECT),
    ('.tokens_counters_09_runtime', 'PRE_WAR_ETB_OP', 'bind_pre_war_etb', _DIRECT),
    ('.tokens_counters_09_runtime', 'T45_UPKEEP_OP', 'bind_t45_upkeep', _DIRECT),
    ('..rules.p2_b1_w05', 'SHAUN_ATTACK_OP', 'bind_shaun_attack_copy', _DIRECT),
    ('..rules.p2_b1_w05', 'SHAUN_LTB_OP', 'bind_shaun_ltb_exile_synths', _DIRECT),
    ('..rules.p2_b1_w05', 'MOTHERLODE_ETB_OP', 'bind_motherlode_etb_energy', _DIRECT),
    ('..rules.p2_b1_w05', 'MOTHERLODE_ATTACK_OP', 'bind_motherlode_attack_reflexive', _DIRECT),
    ('..rules.p2_b1_w05', 'MOTHERLODE_REFLEXIVE_RESOLVE_OP', 'bind_motherlode_reflexive_resolve', _DIRECT),
    ('..rules.p2_b1_w05', 'ADMIRAL_BRASS_OP', 'bind_admiral_brass_reanimate', _DIRECT),
    ('.draw_library_06_runtime', ('TANGLETROVE_KELP_OP', 'PALADIN_DANSE_OP', 'DUSK_LEGION_SERGEANT_OP'), 'bind_p2_b1_13_effect'),
    ('.draw_library_02_runtime', 'P2_B1_19_OPS', 'bind_p2_b1_19_effect'),
    ('.bounce_exile_03_runtime', 'PRYDWEN_OP', 'bind_prydwen_knight_token', _DIRECT),
    ('.bounce_exile_03_runtime', 'STEAMBOAT_ETB_OP', 'bind_steamboat_etb_exile', _DIRECT),
    ('.bounce_exile_03_runtime', 'STEAMBOAT_ATTACK_OP', 'bind_steamboat_attack_process_exiled', _DIRECT),
    ('.bounce_exile_03_runtime', 'CYBERSHIP_OP', 'bind_cybership_combat_damage', _DIRECT),
    ('.mana_casting_02_runtime', 'P2_B1_25_OPS', 'bind_p2_b1_25_effect'),
    ('.tokens_counters_04_runtime', 'P2_B2_03_OPS', 'bind_p2_b2_03_effect', _DIRECT),
    ('.modal_spells_01_runtime', 'CULT_OF_SKARO_OP', 'bind_cult_of_skaro_attack', _DIRECT),
    ('.modal_spells_01_runtime', 'CYBER_CONVERSION_OP', 'bind_cyber_conversion', _DIRECT),
    ('.modal_spells_01_runtime', 'DAY_OF_THE_MOON_OP', 'bind_day_of_the_moon_chapter', _DIRECT),
    ('.mana_casting_06_runtime', 'RASSILON_UPKEEP_OP', 'bind_rassilon_upkeep', _DIRECT),
    ('.mana_casting_06_runtime', 'RENEGADE_SILENT_END_STEP_OP', 'bind_renegade_silent_end_step', _DIRECT),
    ('.static_control_05_runtime', 'P2_B2_02_OPS', 'bind_p2_b2_02_effect'),
    ('.mana_casting_05_runtime', 'P2_B2_24_OPS', 'bind_p2_b2_24_effect'),
    ('.tokens_counters_veronica_rose_runtime', 'P2_B2_49_OPS', 'bind_p2_b2_49_effect'),
    ('.tokens_counters_gylwain_retether_runtime', 'P2_B3_07_OPS', 'bind_p2_b3_07_effect'),
    ('.draw_library_05_runtime', 'P2_B3_14_OPS', 'bind_p2_b3_14_effect'),
    ('.tokens_counters_mirror_rashmi_runtime', 'P2_B3_22_OPS', 'bind_p2_b3_22_effect'),
    ('.mana_casting_03_runtime', 'P2_B2_47_OPS', 'bind_p2_b2_47_effect'),
    ('.modal_spells_death_displaced_runtime', 'P2_B2_12_OPS', 'bind_p2_b2_12_effect'),
    ('.bounce_exile_01_runtime', 'P2_B2_14_OPS', 'bind_p2_b2_14_effect'),
    ('.tokens_counters_girl_master_runtime', 'P2_B2_18_OPS', 'bind_p2_b2_18_effect'),
    ('.combat_triggers_wayta_sergeant_runtime', 'P2_B2_25_OPS', 'bind_p2_b2_25_effect'),
    ('.draw_library_03_runtime', 'P2_B2_21_OPS', 'bind_p2_b2_21_effect'),
    ('.mana_casting_02_runtime', 'P2_B2_34_OPS', 'bind_p2_b2_34_effect'),
    ('.combat_triggers_05_runtime', 'P2_B2_35_OPS', 'bind_p2_b2_35_effect'),
    ('.tokens_counters_05_runtime', 'P2_B2_29_OPS', 'bind_p2_b2_29_effect', _DIRECT),
    ('.draw_library_05_runtime', 'P2_B2_37_OPS', 'bind_p2_b2_37_effect'),
    ('.mana_casting_bygone_adipose_runtime', 'P2_B2_43_OPS', 'bind_p2_b2_43_effect'),
    ('.combat_triggers_otherworldly_lunar_runtime', 'P2_B2_41_OPS', 'bind_p2_b2_41_effect'),
    ('.combat_triggers_17_runtime', 'P2_B3_11_OPS', 'bind_p2_b3_11_effect'),
    ('.combat_triggers_bronzebeak_strax_runtime', 'P2_B2_39_OPS', 'bind_p2_b2_39_effect'),
    ('.tokens_counters_12_runtime', 'P2_B2_53_OPS', 'bind_p2_b2_53_effect'),
    ('.bounce_exile_02_runtime', 'P2_B2_33_OPS', 'bind_p2_b2_33_effect'),
    ('.static_control_twelfth_valeyard_runtime', 'P2_B3_03_OPS', 'bind_p2_b3_03_effect'),
    ('.static_control_14_runtime', 'P2_B3_15_OPS', 'bind_p2_b3_15_effect'),
    ('.draw_library_plea_sail_runtime', 'P2_B3_16_OPS', 'bind_p2_b3_16_effect'),
    ('.damage_removal_enter_explosion_runtime', 'P2_B3_27_OPS', 'bind_p2_b3_27_effect'),
    ('.mana_casting_01_runtime', 'P2_B3_39_OPS', 'bind_p2_b3_39_effect'),
    ('.bounce_exile_journey_psionic_runtime', 'P2_B3_41_OPS', 'bind_p2_b3_41_effect'),
    ('.combat_triggers_15_runtime', 'P2_B3_38_OPS', 'bind_p2_b3_38_effect'),
    ('.static_control_09_runtime', 'P2_B3_32_OPS', 'bind_p2_b3_32_effect'),
    ('.mana_casting_cryptek_epistolary_runtime', 'P2_B3_33_OPS', 'bind_p2_b3_33_effect'),
    ('.tokens_counters_denry_exotic_runtime', 'P2_B3_45_OPS', 'bind_p2_b3_45_effect'),
    ('.damage_removal_goblin_runtime', 'P2_B3_54_OPS', 'bind_p2_b3_54_effect'),
    ('.static_control_03_runtime', 'P2_B3_40_OPS', 'bind_p2_b3_40_effect'),
    ('.tokens_counters_11_runtime', 'P2_B3_42_OPS', 'bind_p2_b3_42_effect'),
    ('.tokens_counters_16_runtime', 'P2_B3_43_OPS', 'bind_p2_b3_43_effect'),
    ('.static_control_10_runtime', 'P2_B3_34_OPS', 'bind_p2_b3_34_effect'),
    ('.bounce_exile_ruinous_number_runtime', 'P2_B3_37_OPS', 'bind_p2_b3_37_effect'),
    ('.draw_library_09_runtime', 'P2_B3_59_OPS', 'bind_p2_b3_59_effect'),
    ('.tokens_counters_01_runtime', 'P2_B4_04_OPS', 'bind_p2_b4_04_effect'),
    ('.static_control_sigardian_undead_runtime', 'P2_B4_10_OPS', 'bind_p2_b4_10_effect'),
    ('.combat_triggers_10_runtime', 'P2_B4_01_OPS', 'bind_p2_b4_01_effect'),
    ('.damage_removal_05_runtime', 'P2_B4_14_OPS', 'bind_p2_b4_14_effect'),
    ('.static_control_fiery_frenetic_runtime', 'P2_B3_53_OPS', 'bind_p2_b3_53_effect'),
    ('.static_control_11_runtime', 'P2_B3_56_OPS', 'bind_p2_b3_56_effect'),
    ('.combat_triggers_04_runtime', 'P2_B3_47_OPS', 'bind_p2_b3_47_effect'),
    ('.draw_library_zurzoth_crooked_runtime', 'P2_B3_52_OPS', 'bind_p2_b3_52_effect'),
    ('.damage_removal_make_master_runtime', 'P2_B3_48_OPS', 'bind_p2_b3_48_effect'),
    ('.combat_triggers_01_runtime', 'P2_B3_46_OPS', 'bind_p2_b3_46_effect'),
    ('.modal_spells_01_runtime', 'P2_B3_49_OPS', 'bind_p2_b3_49_effect'),
    ('.damage_removal_02_runtime', 'P2_B3_55_OPS', 'bind_p2_b3_55_effect'),
    ('.static_control_risky_squee_runtime', 'P2_B3_58_OPS', 'bind_p2_b3_58_effect'),
    ('.combat_triggers_protection_sizzling_runtime', 'P2_B3_50_OPS', 'bind_p2_b3_50_effect'),
    ('.static_control_mogg_planar_runtime', 'P2_B3_57_OPS', 'bind_p2_b3_57_effect'),
    ('.static_control_07_runtime', 'P2_B3_60_OPS', 'bind_p2_b3_60_effect'),
    ('.bounce_exile_vivien_zndrsplt_runtime', 'P2_B3_51_OPS', 'bind_p2_b3_51_effect'),
    ('.static_control_falkenrath_flood_runtime', 'P2_B4_02_OPS', 'bind_p2_b4_02_effect'),
    ('.damage_removal_celebrate_celestial_runtime', 'P2_B4_07_OPS', 'bind_p2_b4_07_effect'),
    ('.draw_library_arcane_bag_runtime', 'P2_B4_11_OPS', 'bind_p2_b4_11_effect'),
    ('.reanimate_graveyard_sinister_sudden_runtime', 'P2_B4_05_OPS', 'bind_p2_b4_05_effect'),
    ('.tokens_counters_urge_biogenic_runtime', 'P2_B4_06_OPS', 'bind_p2_b4_06_effect'),
    ('.damage_removal_01_runtime', 'P2_B4_08_OPS', 'bind_p2_b4_08_effect'),
    ('.draw_library_08_runtime', 'P2_B4_15_OPS', 'bind_p2_b4_15_effect'),
    ('.static_control_14_runtime', 'P2_B4_16_OPS', 'bind_p2_b4_16_effect'),
    ('.draw_library_03_runtime', 'P2_B4_03_OPS', 'bind_p2_b4_03_effect'),
    ('.reanimate_graveyard_ghouls_hour_runtime', 'P2_B4_09_OPS', 'bind_p2_b4_09_effect'),
    ('.draw_library_danse_diviner_runtime', 'P2_B4_13_OPS', 'bind_p2_b4_13_effect'),
    ('.tokens_counters_06_runtime', 'P2_B4_17_OPS', 'bind_p2_b4_17_effect'),
    ('.damage_removal_valiant_vrondiss_runtime', 'P2_B4_18_OPS', 'bind_p2_b4_18_effect'),
    ('.draw_library_08_runtime', 'P2_B4_23_OPS', 'bind_p2_b4_23_effect'),
    ('.tokens_counters_13_runtime', 'P2_B4_19_OPS', 'bind_p2_b4_19_effect'),
    ('.combat_triggers_berserker_chaos_runtime', 'P2_B4_12_OPS', 'bind_p2_b4_12_effect'),
    ('.bounce_exile_living_muse_runtime', 'P2_B4_20_OPS', 'bind_p2_b4_20_effect'),
    ('.combat_triggers_14_runtime', 'P2_B4_25_OPS', 'bind_p2_b4_25_effect'),
    ('.tokens_counters_03_runtime', 'P2_B4_30_OPS', 'bind_p2_b4_30_effect'),
    ('.damage_removal_channeled_crystalline_runtime', 'P2_B4_26_OPS', 'bind_p2_b4_26_effect'),
    ('.static_control_prismatic_rayami_runtime', 'P2_B4_33_OPS', 'bind_p2_b4_33_effect'),
    ('.tokens_counters_curious_decoy_runtime', 'P2_B4_27_OPS', 'bind_p2_b4_27_effect'),
    ('.combat_triggers_13_runtime', 'P2_B4_28_OPS', 'bind_p2_b4_28_effect'),
    ('.bounce_exile_02_runtime', 'P2_B4_32_OPS', 'bind_p2_b4_32_effect'),
    ('.modal_spells_road_runic_runtime', 'P2_B4_34_OPS', 'bind_p2_b4_34_effect'),
    ('.static_control_wall_gyrus_runtime', 'P2_B4_35_OPS', 'bind_p2_b4_35_effect'),
    ('.combat_triggers_07_runtime', 'P2_B4_37_OPS', 'bind_p2_b4_37_effect'),
    ('.damage_removal_04_runtime', 'P2_B4_46_OPS', 'bind_p2_b4_46_effect'),
    ('.static_control_nemesis_pollen_runtime', 'P2_B4_59_OPS', 'bind_p2_b4_59_effect'),
    ('.damage_removal_capricious_cruel_runtime', 'P2_B4_49_OPS', 'bind_p2_b4_49_effect'),
    ('.tokens_counters_tempt_widespread_runtime', 'P2_B4_56_OPS', 'bind_p2_b4_56_effect'),
    ('.damage_removal_lash_martyr_runtime', 'P2_B4_58_OPS', 'bind_p2_b4_58_effect'),
    ('.draw_library_blatant_firemind_runtime', 'P2_B4_45_OPS', 'bind_p2_b4_45_effect'),
    ('.static_control_progenitor_read_runtime', 'P2_B4_42_OPS', 'bind_p2_b4_42_effect'),
    ('.damage_removal_fiery_fireball_runtime', 'P2_B4_50_OPS', 'bind_p2_b4_50_effect'),
    ('.static_control_08_runtime', 'P2_B4_47_OPS', 'bind_p2_b4_47_effect'),
    ('.static_control_mystic_order_runtime', 'P2_B4_53_OPS', 'bind_p2_b4_53_effect'),
    ('.reanimate_graveyard_reincarnation_serene_runtime', 'P2_B4_54_OPS', 'bind_p2_b4_54_effect'),
    ('.damage_removal_ashes_magus_runtime', 'P2_B4_51_OPS', 'bind_p2_b4_51_effect'),
    ('.tokens_counters_07_runtime', 'P2_B4_52_OPS', 'bind_p2_b4_52_effect'),
    ('.static_control_04_runtime', 'P2_B4_60_OPS', 'bind_p2_b4_60_effect'),
    ('.damage_removal_sudden_tempt_runtime', 'P2_B4_55_OPS', 'bind_p2_b4_55_effect'),
    ('.tokens_counters_10_runtime', 'P2_B4_57_OPS', 'bind_p2_b4_57_effect'),
    ('.combat_triggers_08_runtime', 'P2_B5_06_OPS', 'bind_p2_b5_06_effect'),
    ('.combat_triggers_03_runtime', 'P2_B5_17_OPS', 'bind_p2_b5_17_effect'),
    ('.bounce_exile_cruel_doomfall_runtime', 'P2_B5_15_OPS', 'bind_p2_b5_15_effect'),
    ('.damage_removal_06_runtime', 'P2_B5_26_OPS', 'bind_p2_b5_26_effect'),
    ('.mana_casting_requiting_magical_runtime', 'P2_B5_36_OPS', 'bind_p2_b5_36_effect'),
    ('.draw_library_roku_stand_runtime', 'P2_B5_46_OPS', 'bind_p2_b5_46_effect'),
    ('.combat_triggers_10_runtime', 'P2_B6_06_OPS', 'bind_p2_b6_06_effect'),
    ('.tokens_counters_08_runtime', 'P2_B5_52_OPS', 'bind_p2_b5_52_effect'),
    ('.draw_library_07_runtime', 'P2_B5_51_OPS', 'bind_p2_b5_51_effect'),
    ('.combat_triggers_08_runtime', 'P2_B5_53_OPS', 'bind_p2_b5_53_effect'),
    ('.mana_casting_06_runtime', 'P2_B5_54_OPS', 'bind_p2_b5_54_effect'),
    ('.combat_triggers_slimy_battlefield_runtime', 'P2_B6_01_OPS', 'bind_p2_b6_01_effect'),
    ('.combat_triggers_15_runtime', 'P2_B5_33_OPS', 'bind_p2_b5_33_effect'),
    ('.static_control_12_runtime', 'P2_B5_39_OPS', 'bind_p2_b5_39_effect'),
    ('.static_control_12_runtime', 'P2_B5_37_OPS', 'bind_p2_b5_37_effect'),
    ('.damage_removal_band_time_runtime', 'P2_B5_60_OPS', 'bind_p2_b5_60_effect'),
    ('.static_control_joraga_fiery_runtime', 'P2_B5_59_OPS', 'bind_p2_b5_59_effect'),
    ('.tokens_counters_adventure_defend_runtime', 'P2_B6_08_OPS', 'bind_p2_b6_08_effect'),
    ('.static_control_08_runtime', 'P2_B6_07_OPS', 'bind_p2_b6_07_effect'),
    ('.mana_casting_09_runtime', 'P2_B6_12_OPS', 'bind_p2_b6_12_effect'),
    ('.mana_casting_kaervek_laughing_runtime', 'P2_B6_19_OPS', 'bind_p2_b6_19_effect'),
    ('.damage_removal_thunder_auditore_runtime', 'P2_B6_22_OPS', 'bind_p2_b6_22_effect'),
    ('.static_control_battlefield_misthios_runtime', 'P2_B6_23_OPS', 'bind_p2_b6_23_effect'),
    ('.tokens_counters_rooftop_afterlife_runtime', 'P2_B6_24_OPS', 'bind_p2_b6_24_effect'),
    ('.combat_triggers_12_runtime', 'P2_B6_25_OPS', 'bind_p2_b6_25_effect'),
    ('.damage_removal_corporeal_covetous_runtime', 'P2_B6_26_OPS', 'bind_p2_b6_26_effect'),
    ('.static_control_elrond_fear_runtime', 'P2_B6_27_OPS', 'bind_p2_b6_27_effect'),
    ('.combat_triggers_storm_foray_runtime', 'P2_B6_30_OPS', 'bind_p2_b6_30_effect'),
    ('.damage_removal_witnesses_projektor_runtime', 'P2_B6_20_OPS', 'bind_p2_b6_20_effect'),
    ('.modal_spells_glorfindel_gorbag_runtime', 'P2_B6_28_OPS', 'bind_p2_b6_28_effect'),
    ('.tokens_counters_12_runtime', 'P2_B6_29_OPS', 'bind_p2_b6_29_effect'),
    ('.tokens_counters_casey_donatello_runtime', 'P2_B5_38_OPS', 'bind_p2_b5_38_effect'),
    ('.damage_removal_06_runtime', 'P2_B5_03_OPS', 'bind_p2_b5_03_effect'),
    ('.static_control_06_runtime', 'P2_B5_18_OPS', 'bind_p2_b5_18_effect'),
    ('.bounce_exile_whirlpool_hallow_runtime', 'P2_B5_02_OPS', 'bind_p2_b5_02_effect'),
    ('.combat_triggers_atlantis_aunt_runtime', 'P2_B5_19_OPS', 'bind_p2_b5_19_effect'),
    ('.static_control_good_cantankerous_runtime', 'P2_B5_05_OPS', 'bind_p2_b5_05_effect'),
    ('.damage_removal_03_runtime', 'P2_B5_01_OPS', 'bind_p2_b5_01_effect'),
    ('.static_control_doctor_la_runtime', 'P2_B5_08_OPS', 'bind_p2_b5_08_effect'),
    ('.tokens_counters_14_runtime', 'P2_B5_09_OPS', 'bind_p2_b5_09_effect'),
    ('.bounce_exile_genesis_70_runtime', 'P2_B5_04_OPS', 'bind_p2_b5_04_effect'),
    ('.bounce_exile_gnashing_thranduil_runtime', 'P2_B5_12_OPS', 'bind_p2_b5_12_effect'),
    ('.static_control_dominion_first_runtime', 'P2_B5_07_OPS', 'bind_p2_b5_07_effect'),
    ('.mana_casting_03_runtime', 'P2_B5_11_OPS', 'bind_p2_b5_11_effect'),
    ('.combat_triggers_tactical_battle_runtime', 'P2_B5_10_OPS', 'bind_p2_b5_10_effect'),
    ('.static_control_helicarrier_mister_runtime', 'P2_B5_16_OPS', 'bind_p2_b5_16_effect'),
    ('.static_control_vow_go_runtime', 'P2_B5_13_OPS', 'bind_p2_b5_13_effect'),
    ('.static_control_13_runtime', 'P2_B5_14_OPS', 'bind_p2_b5_14_effect'),
    ('.static_control_02_runtime', 'P2_B5_23_OPS', 'bind_p2_b5_23_effect'),
    ('.static_control_04_runtime', 'P2_B5_22_OPS', 'bind_p2_b5_22_effect'),
    ('.tokens_counters_claim_crossover_runtime', 'P2_B5_20_OPS', 'bind_p2_b5_20_effect'),
    ('.bounce_exile_murdock_pick_runtime', 'P2_B5_30_OPS', 'bind_p2_b5_30_effect'),
    ('.mana_casting_04_runtime', 'P2_B5_34_OPS', 'bind_p2_b5_34_effect'),
    ('.damage_removal_08_runtime', 'P2_B5_44_OPS', 'bind_p2_b5_44_effect'),
    ('.damage_removal_combustion_joo_runtime', 'P2_B5_45_OPS', 'bind_p2_b5_45_effect'),
    ('.mana_casting_turtle_desperate_runtime', 'P2_B5_47_OPS', 'bind_p2_b5_47_effect'),
    ('.tokens_counters_waterbending_sold_runtime', 'P2_B5_43_OPS', 'bind_p2_b5_43_effect'),
    ('.combat_triggers_06_runtime', 'P2_B5_48_OPS', 'bind_p2_b5_48_effect'),
    ('.draw_library_doomsday_doorman_runtime', 'P2_B5_27_OPS', 'bind_p2_b5_27_effect'),
    ('.combat_triggers_11_runtime', 'P2_B5_24_OPS', 'bind_p2_b5_24_effect'),
    ('.static_control_13_runtime', 'P2_B5_29_OPS', 'bind_p2_b5_29_effect'),
    ('.damage_removal_05_runtime', 'P2_B5_25_OPS', 'bind_p2_b5_25_effect'),
    ('.tokens_counters_09_runtime', 'P2_B5_32_OPS', 'bind_p2_b5_32_effect'),
    ('.combat_triggers_02_runtime', 'P2_B5_35_OPS', 'bind_p2_b5_35_effect'),
    ('.damage_removal_powerful_rhino_runtime', 'P2_B5_31_OPS', 'bind_p2_b5_31_effect'),
    ('.tokens_counters_giant_heir_runtime', 'P2_B6_09_OPS', 'bind_p2_b6_09_effect'),
    ('.damage_removal_insatiable_killing_runtime', 'P2_B6_10_OPS', 'bind_p2_b6_10_effect'),
    ('.damage_removal_whirlwind_flame_runtime', 'P2_B6_11_OPS', 'bind_p2_b6_11_effect'),
    ('.tokens_counters_blood_burn_runtime', 'P2_B6_13_OPS', 'bind_p2_b6_13_effect'),
    ('.mana_casting_tenacious_brazen_runtime', 'P2_B6_14_OPS', 'bind_p2_b6_14_effect'),
    ('.draw_library_caparocti_case_runtime', 'P2_B6_15_OPS', 'bind_p2_b6_15_effect'),
    ('.general_effects_curator_deepfathom_runtime', 'P2_B6_16_OPS', 'bind_p2_b6_16_effect'),
    ('.damage_removal_druidic_faerie_runtime', 'P2_B6_17_OPS', 'bind_p2_b6_17_effect'),
    ('.damage_removal_faerie_ill_runtime', 'P2_B6_18_OPS', 'bind_p2_b6_18_effect'),
    ('.combat_triggers_ent_gollum_runtime', 'P2_B6_31_OPS', 'bind_p2_b6_31_effect'),
    ('.tokens_counters_nimble_pippin_runtime', 'P2_B6_32_OPS', 'bind_p2_b6_32_effect'),
    ('.static_control_05_runtime', 'P2_B6_33_OPS', 'bind_p2_b6_33_effect'),
    ('.damage_removal_lay_volcanic_runtime', 'P2_B6_34_OPS', 'bind_p2_b6_34_effect'),
    ('.tokens_counters_unseal_elrond_runtime', 'P2_B6_35_OPS', 'bind_p2_b6_35_effect'),
    ('.modal_spells_gandalf_gix_runtime', 'P2_B6_36_OPS', 'bind_p2_b6_36_effect'),
    ('.tokens_counters_16_runtime', 'P2_B6_37_OPS', 'bind_p2_b6_37_effect'),
    ('.damage_removal_fertilid_sunder_runtime', 'P2_B6_39_OPS', 'bind_p2_b6_39_effect'),
    ('.static_control_tandem_porcelain_runtime', 'P2_B6_40_OPS', 'bind_p2_b6_40_effect'),
    ('.draw_library_anoint_compleat_runtime', 'P2_B6_41_OPS', 'bind_p2_b6_41_effect'),
    ('.tokens_counters_18_runtime', 'P2_B6_38_OPS', 'bind_p2_b6_38_effect'),
    ('.combat_triggers_hexgold_chandra_runtime', 'P2_B6_42_OPS', 'bind_p2_b6_42_effect'),
    ('.combat_triggers_enlarge_crypt_runtime', 'P2_B6_43_OPS', 'bind_p2_b6_43_effect'),
    ('.damage_removal_talon_coalborn_runtime', 'P2_B6_44_OPS', 'bind_p2_b6_44_effect'),
    ('.combat_triggers_09_runtime', 'P2_B6_45_OPS', 'bind_p2_b6_45_effect'),
    ('.reanimate_graveyard_miraculous_ob_runtime', 'P2_B6_46_OPS', 'bind_p2_b6_46_effect'),
    ('.combat_triggers_19_runtime', 'P2_B6_47_OPS', 'bind_p2_b6_47_effect'),
    ('.combat_triggers_goblin_interpret_runtime', 'P2_B6_48_OPS', 'bind_p2_b6_48_effect'),
    ('.tokens_counters_05_runtime', 'P2_B6_49_OPS', 'bind_p2_b6_49_effect'),
    ('.reanimate_graveyard_wizard_dread_runtime', 'P2_B6_50_OPS', 'bind_p2_b6_50_effect'),
    ('.tokens_counters_04_runtime', 'P2_B6_51_OPS', 'bind_p2_b6_51_effect'),
    ('.static_control_moonlight_pirated_runtime', 'P2_B6_52_OPS', 'bind_p2_b6_52_effect'),
    ('.bounce_exile_04_runtime', 'P2_B6_53_OPS', 'bind_p2_b6_53_effect'),
    ('.static_control_01_runtime', 'P2_B6_54_OPS', 'bind_p2_b6_54_effect'),
    ('.draw_library_04_runtime', 'P2_B6_55_OPS', 'bind_p2_b6_55_effect'),
    ('.damage_removal_voltage_banishing_runtime', 'P2_B6_57_OPS', 'bind_p2_b6_57_effect'),
    ('.draw_library_09_runtime', 'P2_B6_58_OPS', 'bind_p2_b6_58_effect'),
    ('.reanimate_graveyard_scrap_soul_runtime', 'P2_B6_60_OPS', 'bind_p2_b6_60_effect'),
    ('.combat_triggers_16_runtime', 'P2_B6_56_OPS', 'bind_p2_b6_56_effect'),
    ('.damage_removal_09_runtime', 'P2_B6_59_OPS', 'bind_p2_b6_59_effect'),
    ('.combat_triggers_18_runtime', 'P2_B7_01_OPS', 'bind_p2_b7_01_effect'),
    ('.damage_removal_10_runtime', 'P2_B7_02_OPS', 'bind_p2_b7_02_effect'),
    ('.damage_removal_consuming_burning_runtime', 'P2_B7_03_OPS', 'bind_p2_b7_03_effect'),
    ('.tokens_counters_15_runtime', 'P2_B7_04_OPS', 'bind_p2_b7_04_effect'),
    ('.draw_library_10_runtime', 'P2_B7_05_OPS', 'bind_p2_b7_05_effect'),
    ('.draw_library_02_runtime', 'P2_B7_06_OPS', 'bind_p2_b7_06_effect'),
    ('.static_control_bruenor_choose_runtime', 'P2_B7_07_OPS', 'bind_p2_b7_07_effect'),
    ('.damage_removal_09_runtime', 'P2_B7_08_OPS', 'bind_p2_b7_08_effect'),
    ('.mana_casting_05_runtime', 'P2_B7_09_OPS', 'bind_p2_b7_09_effect'),
    ('.draw_library_emergent_exponential_runtime', 'P2_B7_10_OPS', 'bind_p2_b7_10_effect'),
    ('.damage_removal_farideh_flunk_runtime', 'P2_B7_11_OPS', 'bind_p2_b7_11_effect'),
    ('.draw_library_graven_karfell_runtime', 'P2_B7_12_OPS', 'bind_p2_b7_12_effect'),
    ('.modal_spells_lorehold_meteor_runtime', 'P2_B7_13_OPS', 'bind_p2_b7_13_effect'),
    ('.static_control_15_runtime', 'P2_B7_14_OPS', 'bind_p2_b7_14_effect'),
    ('.static_control_15_runtime', 'P2_B7_17_OPS', 'bind_p2_b7_17_effect'),
    ('.damage_removal_10_runtime', 'P2_B7_18_OPS', 'bind_p2_b7_18_effect'),
    ('.combat_triggers_19_runtime', 'P2_B7_24_OPS', 'bind_p2_b7_24_effect'),
    ('.tokens_counters_18_runtime', 'P2_B7_15_OPS', 'bind_p2_b7_15_effect'),
    ('.reanimate_graveyard_03_runtime', 'P2_B7_16_OPS', 'bind_p2_b7_16_effect'),
    ('.mana_casting_experimental_pollywog_runtime', 'P2_B7_19_OPS', 'bind_p2_b7_19_effect'),
    ('.bounce_exile_01_runtime', 'P2_B7_20_OPS', 'bind_p2_b7_20_effect'),
    ('.damage_removal_pestilent_redcap_runtime', 'P2_B7_21_OPS', 'bind_p2_b7_21_effect'),
    ('.combat_triggers_19_runtime', 'P2_B7_22_OPS', 'bind_p2_b7_22_effect'),
    ('.damage_removal_draconic_riddle_runtime', 'P2_B7_23_OPS', 'bind_p2_b7_23_effect'),
    ('.damage_removal_flames_homing_runtime', 'P2_B7_25_OPS', 'bind_p2_b7_25_effect'),
    ('.mana_casting_sarkhan_settle_runtime', 'P2_B7_26_OPS', 'bind_p2_b7_26_effect'),
    ('.static_control_10_runtime', 'P2_B7_29_OPS', 'bind_p2_b7_29_effect'),
    ('.reanimate_graveyard_thassa_growth_runtime', 'P2_B7_30_OPS', 'bind_p2_b7_30_effect'),
    ('.tokens_counters_keral_liliana_runtime', 'P2_B7_27_OPS', 'bind_p2_b7_27_effect'),
    ('.combat_triggers_mass_cavalcade_runtime', 'P2_B7_28_OPS', 'bind_p2_b7_28_effect'),
    ('.static_control_15_runtime', 'P2_B7_31_OPS', 'bind_p2_b7_31_effect'),
    ('.reanimate_graveyard_03_runtime', 'P2_B7_32_OPS', 'bind_p2_b7_32_effect'),
    ('.tokens_counters_15_runtime', 'P2_B7_33_OPS', 'bind_p2_b7_33_effect'),
    ('.draw_library_10_runtime', 'P2_B7_34_OPS', 'bind_p2_b7_34_effect'),
    ('.combat_triggers_18_runtime', 'P2_B7_35_OPS', 'bind_p2_b7_35_effect'),
    ('.damage_removal_10_runtime', 'P2_B7_36_OPS', 'bind_p2_b7_36_effect'),
    ('.damage_removal_rakdos_dovin_runtime', 'P2_B7_38_OPS', 'bind_p2_b7_38_effect'),
    ('.combat_triggers_vigor_agrus_runtime', 'P2_B7_39_OPS', 'bind_p2_b7_39_effect'),
    ('.damage_removal_invoke_savra_runtime', 'P2_B7_40_OPS', 'bind_p2_b7_40_effect'),
    ('.damage_removal_brightflame_cerebral_runtime', 'P2_B7_41_OPS', 'bind_p2_b7_41_effect'),
    ('.modal_spells_dimir_drown_runtime', 'P2_B7_42_OPS', 'bind_p2_b7_42_effect'),
    ('.draw_library_06_runtime', 'P2_B7_37_OPS', 'bind_p2_b7_37_effect'),
    ('.clue_end_step_and_exile_burn', 'CLUE_CHEATING_AND_EXILE_BURN_OPS', 'bind_clue_end_step_and_exile_burn_effect'),
    ('.mass_sacrifice_and_spell_regrowth', 'MASS_SACRIFICE_AND_SPELL_REGROWTH_OPS', 'bind_mass_sacrifice_and_spell_regrowth_effect'),
    ('.block_burn_and_escalate_modes', 'BLOCK_BURN_AND_ESCALATE_OPS', 'bind_block_burn_or_escalate_effect'),
    ('.ally_forced_attack_and_player_board_ping', 'ALLY_FORCED_ATTACK_AND_PLAYER_BOARD_PING_OPS', 'bind_ally_forced_attack_and_player_board_ping_effect'),
    ('.greatest_toughness_draw_and_regrow_shrink', 'GREATEST_TOUGHNESS_DRAW_AND_REGROW_SHRINK_OPS', 'bind_greatest_toughness_draw_and_regrow_shrink_effect'),
    ('.upkeep_discard_and_cant_block_ping', 'UPKEEP_DISCARD_AND_CANT_BLOCK_PING_OPS', 'bind_upkeep_discard_and_cant_block_ping_effect'),
    ('.dragon_reveal_edict_and_attack_drain', 'DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_OPS', 'bind_dragon_reveal_edict_and_attack_drain_effect'),
    ('.graveyard_exile_token_and_colorless_shield', 'GRAVEYARD_EXILE_TOKEN_AND_COLORLESS_SHIELD_OPS', 'bind_graveyard_exile_token_and_colorless_shield_effect'),
    ('.dragon_reveal_counter_and_scorn', 'DRAGON_REVEAL_COUNTER_AND_SCORN_OPS', 'bind_dragon_reveal_counter_and_scorn_effect'),
    ('.end_step_bolster_and_toughness_fight', 'END_STEP_BOLSTER_AND_TOUGHNESS_FIGHT_OPS', 'bind_end_step_bolster_and_toughness_fight_effect'),
    ('.warrior_hand_discard_and_attack_firebreathing', 'WARRIOR_HAND_DISCARD_AND_ATTACK_FIREBREATHING_OPS', 'bind_warrior_hand_discard_and_attack_firebreathing_effect'),
    ('.no_regen_burn_and_unblocked_draw', 'NO_REGEN_BURN_AND_UNBLOCKED_DRAW_OPS', 'bind_no_regen_burn_and_unblocked_draw_effect'),
    ('.forced_block_lure_and_counter_scaled_burn', 'FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_OPS', 'bind_forced_block_lure_and_counter_scaled_burn_effect'),
    ('.modal_charm_and_graveyard_exile_growth', 'MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_OPS', 'bind_modal_charm_and_graveyard_exile_growth_effect'),
    ('.entwine_land_animation_and_goblin_death_flip', 'ENTWINE_LAND_ANIMATION_AND_GOBLIN_DEATH_FLIP_OPS', 'bind_entwine_land_animation_and_goblin_death_flip_effect'),
    ('.nonartifact_destroy_mill_and_combat_bounce', 'NONARTIFACT_DESTROY_MILL_AND_COMBAT_BOUNCE_OPS', 'bind_nonartifact_destroy_mill_and_combat_bounce_effect'),
    ('.no_regen_scry_burn_and_aura_bounce', 'NO_REGEN_SCRY_BURN_AND_AURA_BOUNCE_OPS', 'bind_no_regen_scry_burn_and_aura_bounce_effect'),
    ('.spell_regrow_exile_and_enchantment_burn', 'SPELL_REGROW_EXILE_AND_ENCHANTMENT_BURN_OPS', 'bind_spell_regrow_exile_and_enchantment_burn_effect'),
    ('.empty_hand_draw_replace_and_delayed_reanimate', 'EMPTY_HAND_DRAW_REPLACE_AND_DELAYED_REANIMATE_OPS', 'bind_empty_hand_draw_replace_and_delayed_reanimate_effect'),
    ('.combat_damage_draw_and_upkeep_top_land', 'COMBAT_DAMAGE_DRAW_AND_UPKEEP_TOP_LAND_OPS', 'bind_combat_damage_draw_and_upkeep_top_land_effect'),
    ('.power_toughness_lifegain_and_monocolor_block_lock', 'POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_OPS', 'bind_power_toughness_lifegain_and_monocolor_block_lock_effect'),
    ('.graveyard_regrow_power_burn_and_combat_mass_bounce', 'GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_OPS', 'bind_graveyard_regrow_power_burn_and_combat_mass_bounce_effect'),
    ('.player_burn_discard_and_reanimate_mana_anthem', 'PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_OPS', 'bind_player_burn_discard_and_reanimate_mana_anthem_effect'),
    ('.upkeep_life_threshold_loss_and_etb_creature_fight', 'UPKEEP_LIFE_THRESHOLD_LOSS_AND_ETB_CREATURE_FIGHT_OPS', 'bind_upkeep_life_threshold_loss_and_etb_creature_fight_effect'),
    ('.plus_counter_transfer_and_mill_creature_draw', 'PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_OPS', 'bind_plus_counter_transfer_and_mill_creature_draw_effect'),
    ('.opponent_cant_block_and_artifact_land_sacrifice_burn', 'OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_OPS', 'bind_opponent_cant_block_and_artifact_land_sacrifice_burn_effect'),
    ('.shuffle_top_free_cast_and_land_destroy_mill', 'SHUFFLE_TOP_FREE_CAST_AND_LAND_DESTROY_MILL_OPS', 'bind_shuffle_top_free_cast_and_land_destroy_mill_effect'),
    ('.creature_counter_power_burn_and_color_pair_lifegain', 'CREATURE_COUNTER_POWER_BURN_AND_COLOR_PAIR_LIFEGAIN_OPS', 'bind_creature_counter_power_burn_and_color_pair_lifegain_effect'),
    ('.upkeep_top_spell_cast_and_guildmage_spell_copy', 'UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_OPS', 'bind_upkeep_top_spell_cast_and_guildmage_spell_copy_effect'),
    ('.charge_counter_spell_burn_and_zenith_exile_shuffle', 'CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_OPS', 'bind_charge_counter_spell_burn_and_zenith_exile_shuffle_effect'),
    ('.team_pump_must_block_and_destroy_shrink_others', 'TEAM_PUMP_MUST_BLOCK_AND_DESTROY_SHRINK_OTHERS_OPS', 'bind_team_pump_must_block_and_destroy_shrink_others_effect'),
    ('.damage_redirect_shield_and_combat_damage_exile_mill', 'DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_OPS', 'bind_damage_redirect_shield_and_combat_damage_exile_mill_effect'),
    ('.graveyard_named_copy_exile_and_soulbond_attack_block_gate', 'GRAVEYARD_NAMED_COPY_EXILE_AND_SOULBOND_ATTACK_BLOCK_GATE_OPS', 'bind_graveyard_named_copy_exile_and_soulbond_attack_block_gate_effect'),
    ('.regrow_creature_edict_and_paired_pump_eot', 'REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_OPS', 'bind_regrow_creature_edict_and_paired_pump_eot_effect'),
    ('.landfall_player_creature_burn_and_fling_smaller_ally', 'LANDFALL_PLAYER_CREATURE_BURN_AND_FLING_SMALLER_ALLY_OPS', 'bind_landfall_player_creature_burn_and_fling_smaller_ally_effect'),
    ('.unblocked_top_library_peek_and_counter_strip_pump', 'UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_OPS', 'bind_unblocked_top_library_peek_and_counter_strip_pump_effect'),
    ('.exile_gy_power_burn_and_death_slime_token', 'EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_OPS', 'bind_exile_gy_power_burn_and_death_slime_token_effect'),
    ('.named_card_hand_discard_and_self_discard_strip', 'NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_OPS', 'bind_named_card_hand_discard_and_self_discard_strip_effect'),
    ('.nonhuman_protection_and_split_bounce_regrow_discard', 'NONHUMAN_PROTECTION_AND_SPLIT_BOUNCE_REGROW_DISCARD_OPS', 'bind_nonhuman_protection_and_split_bounce_regrow_discard_effect'),
    ('.swamp_combat_discard_and_attacker_blocker_burn_freeze', 'SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_OPS', 'bind_swamp_combat_discard_and_attacker_blocker_burn_freeze_effect'),
    ('.coin_flip_burn_and_empires_tap_steal', 'COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_OPS', 'bind_coin_flip_burn_and_empires_tap_steal_effect'),
    ('.empires_scaled_burn_and_soldier_token_swarm', 'EMPIRES_SCALED_BURN_AND_SOLDIER_TOKEN_SWARM_OPS', 'bind_empires_scaled_burn_and_soldier_token_swarm_effect'),
    ('.static_control_judgment_sahagin_runtime', 'P2_B5_58_OPS', 'bind_p2_b5_58_effect'),
    ('.mana_casting_07_runtime', 'P2_B5_56_OPS', 'bind_p2_b5_56_effect'),
    ('.mana_casting_09_runtime', 'P2_B5_57_OPS', 'bind_p2_b5_57_effect'),
    ('.bounce_exile_03_runtime', 'P2_B6_02_OPS', 'bind_p2_b6_02_effect'),
    ('.damage_removal_dragon_pigment_runtime', 'P2_B6_04_OPS', 'bind_p2_b6_04_effect'),
    ('.draw_library_play_stolen_runtime', 'P2_B6_05_OPS', 'bind_p2_b6_05_effect'),
    ('.modal_spells_splinter_study_runtime', 'P2_B5_41_OPS', 'bind_p2_b5_41_effect'),
    ('.modal_spells_manhole_mikey_runtime', 'P2_B5_40_OPS', 'bind_p2_b5_40_effect'),
    ('.damage_removal_08_runtime', 'P2_B5_42_OPS', 'bind_p2_b5_42_effect'),
    ('.combat_triggers_05_runtime', 'P2_B5_50_OPS', 'bind_p2_b5_50_effect'),
    ('.tokens_counters_lost_match_runtime', 'P2_B5_49_OPS', 'bind_p2_b5_49_effect'),
    ('.damage_removal_07_runtime', 'P2_B6_21_OPS', 'bind_p2_b6_21_effect'),
    ('.damage_removal_hulk_jessica_runtime', 'P2_B5_21_OPS', 'bind_p2_b5_21_effect'),
    ('.reanimate_graveyard_01_runtime', 'P2_B5_28_OPS', 'bind_p2_b5_28_effect'),
    ('.static_control_lo_pipsqueak_runtime', 'P2_B5_55_OPS', 'bind_p2_b5_55_effect'),
    ('.damage_removal_fire_necrotic_runtime', 'P2_B6_03_OPS', 'bind_p2_b6_03_effect'),
    ('.mana_casting_08_runtime', 'P2_B4_24_OPS', 'bind_p2_b4_24_effect'),
    ('.reanimate_graveyard_02_runtime', 'P2_B4_21_OPS', 'bind_p2_b4_21_effect'),
    ('.tokens_counters_netherborn_selective_runtime', 'P2_B4_29_OPS', 'bind_p2_b4_29_effect'),
    ('.damage_removal_bane_boneyard_runtime', 'P2_B4_31_OPS', 'bind_p2_b4_31_effect'),
    ('.combat_triggers_revival_ruxa_runtime', 'P2_B4_22_OPS', 'bind_p2_b4_22_effect'),
    ('.damage_removal_02_runtime', 'P2_B4_43_OPS', 'bind_p2_b4_43_effect'),
    ('.damage_removal_03_runtime', 'P2_B4_44_OPS', 'bind_p2_b4_44_effect'),
    ('.tokens_counters_lorthos_promise_runtime', 'P2_B4_48_OPS', 'bind_p2_b4_48_effect'),
    ('.static_control_gwafa_oath_runtime', 'P2_B4_41_OPS', 'bind_p2_b4_41_effect'),
    ('.combat_triggers_17_runtime', 'P2_B4_38_OPS', 'bind_p2_b4_38_effect'),
    ('.modal_spells_02_runtime', 'P2_B4_36_OPS', 'bind_p2_b4_36_effect'),
    ('.damage_removal_leonin_magus_runtime', 'P2_B4_39_OPS', 'bind_p2_b4_39_effect'),
    ('.modal_spells_02_runtime', 'P2_B4_40_OPS', 'bind_p2_b4_40_effect'),
    ('.draw_library_07_runtime', 'P2_B3_05_OPS', 'bind_p2_b3_05_effect'),
    ('.mana_casting_hatchery_repeated_runtime', 'P2_B3_10_OPS', 'bind_p2_b3_10_effect'),
    ('.combat_triggers_16_runtime', 'P2_B3_12_OPS', 'bind_p2_b3_12_effect'),
    ('.mana_casting_sixth_toymaker_runtime', 'P2_B3_02_OPS', 'bind_p2_b3_02_effect'),
    ('.mana_casting_01_runtime', 'P2_B3_08_OPS', 'bind_p2_b3_08_effect'),
    ('.damage_removal_04_runtime', 'P2_B3_09_OPS', 'bind_p2_b3_09_effect'),
    ('.bounce_exile_war_how_runtime', 'P2_B3_04_OPS', 'bind_p2_b3_04_effect'),
    ('.tokens_counters_17_runtime', 'P2_B3_06_OPS', 'bind_p2_b3_06_effect'),
    ('.combat_triggers_06_runtime', 'P2_B3_01_OPS', 'bind_p2_b3_01_effect'),
    ('.draw_library_elven_erestor_runtime', 'P2_B3_13_OPS', 'bind_p2_b3_13_effect'),
    ('.static_control_03_runtime', 'P2_B3_29_OPS', 'bind_p2_b3_29_effect'),
    ('.static_control_11_runtime', 'P2_B3_31_OPS', 'bind_p2_b3_31_effect'),
    ('.draw_library_travel_azor_runtime', 'P2_B3_19_OPS', 'bind_p2_b3_19_effect'),
    ('.mana_casting_rise_saint_runtime', 'P2_B3_23_OPS', 'bind_p2_b3_23_effect'),
    ('.draw_library_01_runtime', 'P2_B3_28_OPS', 'bind_p2_b3_28_effect'),
    ('.bounce_exile_kayla_muzzio_runtime', 'P2_B3_30_OPS', 'bind_p2_b3_30_effect'),
    ('.mana_casting_08_runtime', 'P2_B3_17_OPS', 'bind_p2_b3_17_effect'),
    ('.reanimate_graveyard_01_runtime', 'P2_B3_18_OPS', 'bind_p2_b3_18_effect'),
    ('.combat_triggers_vulpine_expand_runtime', 'P2_B3_24_OPS', 'bind_p2_b3_24_effect'),
    ('.combat_triggers_07_runtime', 'P2_B3_25_OPS', 'bind_p2_b3_25_effect'),
    ('.tokens_counters_10_runtime', 'P2_B3_21_OPS', 'bind_p2_b3_21_effect'),
    ('.damage_removal_07_runtime', 'P2_B3_26_OPS', 'bind_p2_b3_26_effect'),
    ('.modal_spells_brimaz_dromoka_runtime', 'P2_B3_20_OPS', 'bind_p2_b3_20_effect'),
    ('.tokens_counters_17_runtime', 'P2_B3_44_OPS', 'bind_p2_b3_44_effect'),
    ('.reanimate_graveyard_02_runtime', 'P2_B3_35_OPS', 'bind_p2_b3_35_effect'),
    ('.tokens_counters_11_runtime', 'P2_B3_36_OPS', 'bind_p2_b3_36_effect'),
)

_OCCURRENCE_OP_DISPATCHER = _LazyOpDispatcher(_OCCURRENCE_OP_BINDER_SPECS)


def _bind_combat_and_chapter_effect(host, item, raw_effect):
    """Bind the original occurrence before any optional decision is opened."""
    matched = _COMBAT_CHAPTER_DISPATCHER.dispatch(host, item, raw_effect)
    if matched is not None:
        return matched[1]
    return None


def _bind_combat_occurrence(host, item, raw_effect):
    if "destroy_combat_damage_source" in raw_effect:
        from ..rules.combat_damage_controller_reflection import bind_damage_source_destroy
        return item, bind_damage_source_destroy(host, item, raw_effect)
    bound = _bind_combat_and_chapter_effect(host, item, raw_effect)
    if bound is not None:
        return item, bound
    from ..rules.combat_hit_results import FIELD as HIT_FIELD, bind as bind_hit
    if HIT_FIELD in raw_effect:
        return item, bind_hit(host, item, raw_effect)
    return None


def _bind_field_and_combat_occurrence(host, item, raw_effect):
    combat = _bind_combat_occurrence(host, item, raw_effect)
    if combat is not None:
        return combat
    from ..rules.minus_counter_death import FIELD as MINUS_DEATH_RESULT, bind as bind_minus_death
    from ..rules.source_death_power_rad import FIELD as DEATH_POWER_RAD, bind as bind_death_power_rad
    from ..rules.source_death_token_quantity import FIELD as DEATH_TOKENS, bind as bind_death_tokens
    from ..rules.cast_x_reveal_creatures import OPERATION as CAST_X_REVEAL, bind as bind_cast_x_reveal
    from ..rules.cast_x_nonland import OPERATION as CAST_X_NONLAND
    from ..rules.coin_stack_control import FIELD as COIN_STACK_STEP, bind_coin_stack_control
    from ..rules.departing_attacking_token import FIELD as DEPARTING_ATTACKING_TOKEN, bind_departing_attacking_token
    from ..rules.first_tap_untap import FIELD as FIRST_TAP_UNTAP, bind_first_tap_untap
    from ..rules.end_step_draw_then_damage import FIELD as END_STEP_DRAW_DAMAGE, bind_damage as bind_end_step_draw_damage
    from ..rules.combat_recipient_goad import bind_combat_recipient_goad
    from ..rules.combat_opponent_count_draw_discard import (
        FIELD as GROUPED_COMBAT_DRAW_DISCARD, bind as bind_grouped_combat_draw_discard,
    )
    from ..rules import nontoken_entry_copy, source_death_named_counters

    if source_death_named_counters.FIELD in raw_effect:
        return item, source_death_named_counters.bind(host, item, raw_effect)
    if nontoken_entry_copy.FIELD in raw_effect:
        return item, nontoken_entry_copy.bind(host, item, raw_effect)
    if MINUS_DEATH_RESULT in raw_effect:
        return item, bind_minus_death(host, item, raw_effect)
    if DEATH_POWER_RAD in raw_effect:
        return item, bind_death_power_rad(host, item, raw_effect)
    if DEATH_TOKENS in raw_effect:
        return item, bind_death_tokens(host, item, raw_effect)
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
    return None


def _bind_original_occurrence_result(host, item, raw_effect):
    try:
        special = _bind_field_and_combat_occurrence(host, item, raw_effect)
        if special is not None:
            return special
        bound = _OCCURRENCE_OP_DISPATCHER.dispatch(host, item, raw_effect)
        if bound is not None:
            return bound
        if raw_effect.get("op") is not None:
            ext_mod = _resolve_module("quorune.semantic_runtime.dispatch_extensions")
            bound_ext = ext_mod.bind_extension_effect(host, item, raw_effect)
            if bound_ext is not None:
                return item, bound_ext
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
    from ..rules.cast_spell_color_counters import (
        FIELD as CAST_COLOR_COUNTER_FIELD, LIFE_FIELD as CAST_COLOR_LIFE_FIELD,
        DAMAGE_FIELD as CAST_COLOR_DAMAGE_FIELD,
        bind_cast_spell_color_counters, bind_cast_spell_color_life, bind_cast_spell_color_damage,
    )

    if (CAST_COLOR_COUNTER_FIELD in raw_effect or CAST_COLOR_LIFE_FIELD in raw_effect
            or CAST_COLOR_DAMAGE_FIELD in raw_effect):
        try:
            if CAST_COLOR_DAMAGE_FIELD in raw_effect:
                return item, bind_cast_spell_color_damage(host, item, raw_effect)
            if CAST_COLOR_LIFE_FIELD in raw_effect:
                return item, bind_cast_spell_color_life(host, item, raw_effect)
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


def _bind_scheduled_and_attack_results(host, scoped_item, raw_effect):
    from ..rules.scheduled_player_shapes import LAND_LEAD_FIELD, bind_land_lead_tokens

    quantity = raw_effect.get("quantity")
    if isinstance(quantity, Mapping) and LAND_LEAD_FIELD in quantity:
        return bind_land_lead_tokens(host, scoped_item, raw_effect)
    raw_effect = bind_experience_graveyard_return(host, scoped_item, raw_effect)
    raw_effect = bind_experience_scheduled_result(host, scoped_item, raw_effect)
    if raw_effect is None:
        return None
    from ..rules.attacking_token_results import bind_attack_history_tokens
    return bind_attack_history_tokens(host, scoped_item, raw_effect)


def _bind_pre_scope_referenced_results(
    host,
    bind_emblem_cast_target_control,
    bind_grouped_controlled_tap_state,
    item,
    raw_effect,
):
    from ..fixed_top_exile import DISTINCT_LANDS_PREFIX, FIXED_TOP_EXILE_OPERATION

    if raw_effect.get("op") == FIXED_TOP_EXILE_OPERATION and raw_effect.get("scope") == DISTINCT_LANDS_PREFIX:
        from ..discover_casting import bind_distinct_land_prefix

        return True, (item, bind_distinct_land_prefix(host, item, raw_effect))
    from ..rules.announced_token_sweep import TOKEN_SWEEP_RESULT_FIELD, validate_token_sweep_result
    from ..rules.creature_control_draw_wipe import bind_creature_control_draw
    from ..rules.entrant_x_reflexive import bind_paid_entrant_counters
    from ..rules.ertai_entry_modes import bind as bind_ertai_entry
    from ..rules.first_cast_reveal import bind as bind_first_cast_reveal
    from ..rules.florian_top_selection import bind_count as bind_florian_count
    from ..rules.level_up_granted_attack import bind_draw as bind_level_up_draw
    from ..rules.loyalty_spell_results import (
        bind_loyalty_hand_count_counters, is_loyalty_hand_count_counters,
    )
    from ..rules.monarch_combat_creatures import bind as bind_monarch_creature_damage
    from ..rules.mythos_keep_types import bind as bind_mythos_keeper
    from ..rules.random_survivor import bind_random_survivor
    from ..rules.sphinx_attack_mill_cast import bind_count as bind_sphinx_mill_count
    from ..rules.variable_private_draw import FIELD, VERSION, bind as bind_variable_draw

    if FIELD in raw_effect or (raw_effect.get("op") == "offer_optional_effect"
                               and raw_effect.get("schema_version") == VERSION):
        return True, (item, bind_variable_draw(host, item, raw_effect))
    if raw_effect.get("op") == "destroy_all" and "followup" in raw_effect:
        from ..rules.committed_zombie import bind_order
        raw_effect = bind_order(host, item, raw_effect)
    if TOKEN_SWEEP_RESULT_FIELD in raw_effect:
        validate_token_sweep_result(host, item, raw_effect)
    if raw_effect.get("op") == "offer_optional_mana_payment":
        from ..rules.paid_attack_counter_results import bind_attack_payment
        raw_effect = bind_attack_payment(host, item, raw_effect)
    raw_effect = bind_paid_entrant_counters(host, item, raw_effect)
    if raw_effect is None:
        return True, (item, None)
    raw_effect = bind_emblem_cast_target_control(host.state, item, raw_effect)
    if raw_effect is None:
        return True, (item, None)
    if is_loyalty_hand_count_counters(raw_effect):
        hand_size = len(host.state.players[item.controller].zones["hand"])
        raw_effect = bind_loyalty_hand_count_counters(item, raw_effect, amount=hand_size)
        if raw_effect is None:
            return True, (item, None)
    if "controls_permanent_named" in raw_effect:
        from ..rules.named_controller_draw import bind as bind_named_draw

        raw_effect = bind_named_draw(host, item, raw_effect)
        if raw_effect is None:
            return True, (item, None)
    raw_effect = bind_sphinx_mill_count(host, item, raw_effect)
    for binder in (bind_first_cast_reveal, bind_level_up_draw, bind_mythos_keeper,
                   bind_ertai_entry, bind_florian_count):
        raw_effect = binder(host, item, raw_effect)
        if raw_effect is None:
            return True, (item, None)
    raw_effect = bind_monarch_creature_damage(host, item, raw_effect)
    raw_effect = bind_random_survivor(host, item, raw_effect)
    raw_effect = bind_creature_control_draw(host, item, raw_effect)
    raw_effect = bind_grouped_controlled_tap_state(host, item, raw_effect)
    return False, raw_effect


def _bind_saddled_top_hand_branch(host, scoped_item, raw_effect):
    from ..rules.library_selection_capability_shapes import (
        revealed_top_hand_life_effect,
        revealed_top_hand_opponent_life_effect,
        validate_revealed_top_hand_life,
    )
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
    return (
        revealed_top_hand_opponent_life_effect("lose_life_each_opponent")
        if saddled
        else revealed_top_hand_life_effect()
    )


def _bind_scoped_event_results(
    host,
    bind_combat_damaged_player_metric,
    bind_damaged_player_artifact_treasures,
    bind_event_player_count_effect,
    scoped_item,
    raw_effect,
):
    from ..hand_entry_queries import bind_cast_x_permanent_hand_query
    from ..rules.fractional_player_result_shapes import bind_half_library_draw
    from ..rules.library_selection_capability_shapes import SADDLED_TOP_HAND_BRANCH_FIELD
    from ..rules.nonhand_cast_draw import bind_nonhand_cast_draw
    from ..rules.owner_library_position_shapes import bind_draw_source_owner_top_move
    from ..rules.paid_exile_creature_power import bind_paid_exile_power_damage
    from ..rules.paired_kicker_entry_life import bind_paired_kicker_entry_life
    from ..rules.scheduled_player_shapes import bind_upkeep_hand_count_mill, bind_upkeep_source_counter_draw
    from ..rules.turned_face_up_pump import bind_turned_face_up_pump

    raw_effect = bind_combat_damaged_player_metric(host, scoped_item, raw_effect)
    if raw_effect is None:
        return None
    raw_effect = bind_draw_source_owner_top_move(scoped_item, raw_effect)
    raw_effect = bind_half_library_draw(host.state, scoped_item, raw_effect)
    raw_effect = bind_nonhand_cast_draw(host.state, scoped_item, raw_effect)
    if raw_effect is None:
        return None
    raw_effect = bind_paid_exile_power_damage(host.state, scoped_item, raw_effect)
    if raw_effect is None:
        return None
    raw_effect = bind_cast_x_permanent_hand_query(scoped_item, raw_effect)
    raw_effect = bind_event_player_count_effect(host.state, scoped_item, raw_effect)
    raw_effect = bind_damaged_player_artifact_treasures(host, scoped_item, raw_effect)
    raw_effect = bind_upkeep_source_counter_draw(host, scoped_item, raw_effect)
    raw_effect = bind_upkeep_hand_count_mill(host, scoped_item, raw_effect)
    if raw_effect is None:
        return None
    raw_effect = bind_turned_face_up_pump(host, scoped_item, raw_effect)
    if raw_effect is None:
        return None
    raw_effect = bind_paired_kicker_entry_life(host, scoped_item, raw_effect)
    if raw_effect is None:
        return None
    if raw_effect.get("op") == "reveal_until_match_to_hand_rest_bottom_random":
        ctx = scoped_item.context or {}
        chapter = ctx.get("chapter")
        if chapter is None:
            event_name = str(ctx.get("event") or "")
            if event_name.startswith("saga.chapter."):
                suffix = event_name.removeprefix("saga.chapter.")
                if suffix.isdigit():
                    chapter = int(suffix)
        if chapter is not None:
            raw_effect = {**raw_effect, "chapter": chapter}
        src_ref = ctx.get("source_ref") or ctx.get("card") or getattr(scoped_item, "ref", None)
        if src_ref and "source" not in raw_effect:
            raw_effect = {**raw_effect, "source": src_ref}
    if SADDLED_TOP_HAND_BRANCH_FIELD in raw_effect:
        raw_effect = _bind_saddled_top_hand_branch(host, scoped_item, raw_effect)
    if "vehicle_attack_treasure_per_crew" in raw_effect:
        src_id = (scoped_item.context or {}).get("source_logical_object_id")
        if not src_id and scoped_item.source_object_id:
            src_card = host.state.cards.get(scoped_item.source_object_id)
            src_id = getattr(src_card, "logical_object_id", "")
        raw_effect = {
            **raw_effect,
            "source_logical_object_id": str(src_id or ""),
        }
    if raw_effect.get("op") == "opponent_turn_spell_suspend":
        ctx = scoped_item.context or {}
        src_card = host.state.cards.get(scoped_item.source_object_id) if scoped_item.source_object_id else None
        raw_effect = {
            **raw_effect,
            "spell_stack_ref": ctx.get("stack") or ctx.get("spell_stack_ref"),
            "spell_object_id": ctx.get("object_id") or ctx.get("spell_object_id"),
            "spell_logical_object_id": ctx.get("logical_object_id") or ctx.get("spell_logical_object_id"),
            "source_ref": src_card.ref if src_card is not None else scoped_item.ref,
        }
    return raw_effect


def _bind_scheduled_and_impulse_results(host, scoped_item, raw_effect):
    from ..rules.loyalty_spell_results import bind_loyalty_removal_impulse
    from ..rules.opponent_mana_tap_lands import bind_opponent_mana_tap_lands
    from ..rules.other_spell_history_shapes import bind_other_spell_draw
    from ..rules.power_counted_impulse import bind_resolution as bind_power_counted_impulse
    from ..rules.source_power_firebending import bind_source_power_firebending
    from ..rules.token_creation_reflexive import bind_empower_jace
    from ..rules.upkeep_fade_counter_tap import bind_upkeep_fade_tap

    raw_effect = _bind_scheduled_and_attack_results(host, scoped_item, raw_effect)
    if raw_effect is None:
        return None
    raw_effect = bind_upkeep_source_counter_sacrifice(host, scoped_item, raw_effect)
    raw_effect = bind_opponent_mana_tap_lands(host, scoped_item, raw_effect)
    if raw_effect is None:
        return None
    raw_effect = bind_upkeep_fade_tap(host, scoped_item, raw_effect)
    if raw_effect is None:
        return None
    raw_effect = bind_source_power_firebending(host, scoped_item, raw_effect)
    raw_effect = bind_counter_scaled_annihilator(host, scoped_item, raw_effect)
    raw_effect = bind_other_spell_draw(host.state, scoped_item, raw_effect)
    raw_effect = bind_qualified_token_creators(host, raw_effect)
    raw_effect = bind_loyalty_removal_impulse(host, scoped_item, raw_effect)
    raw_effect = bind_empower_jace(host, scoped_item, raw_effect)
    return bind_power_counted_impulse(host, scoped_item, raw_effect)


def _bind_trailing_resolution_results(host, scoped_item, raw_effect):
    from ..rules.apnap_type_return import bind_type_return
    from ..rules.attack_batches import bind_attacking_opponent_draw, bind_attacking_opponent_token
    from ..rules.combat_receiving_life import bind_combat_receiving_life
    from ..rules.death_controller_opponents import bind_death_opponent_result
    from ..rules.impulse_spawn_settlement import RECEIPT_FIELD, bind_spawn_settlement
    from ..rules.linked_landfall_play import bind_exploration_settlement
    from ..rules.paid_discard_damage import bind_paid_nonland_damage
    from ..rules.prior_qualified_cast_copy import bind_prior_cast_copy
    from ..rules.private_look_land_or_hand import bind_private_land_hand
    from ..rules.recipient_counter_damage import bind_recipient_counter_damage
    from ..rules.repeat_top_hand_life import bind_repeat_top_hand_life
    from ..rules.source_counter_mill_choice import bind_source_counter_mill

    def _bind_attack_discard_lazy(h, it, eff):
        from ..rules.attack_discard import bind as bind_attack_discard
        return bind_attack_discard(h, it, eff)

    def _bind_attacking_opponent_untap_lazy(h, it, eff):
        from ..rules.attacking_opponent_untap import bind_attacking_opponent_untap
        return bind_attacking_opponent_untap(h, it, eff)

    def _bind_departure_counter_mutagen_lazy(h, it, eff):
        from ..rules.departure_counter_copy import bind_departure_counter_mutagen
        return bind_departure_counter_mutagen(h, it, eff)

    def _bind_owner_transform_lazy(h, it, eff):
        from ..rules.cast_coin_transform import bind_owner_transform_resolution
        return bind_owner_transform_resolution(h, it, eff)

    def _bind_settlement(h, it, eff):
        return (bind_spawn_settlement(h, it, eff) if RECEIPT_FIELD in eff
                else bind_exploration_settlement(h, it, eff))

    def _bind_defending_artifact_damage_lazy(h, it, eff):
        from ..rules.defending_artifact_damage import bind_damage as bind_defending_artifact_damage
        return bind_defending_artifact_damage(h, it, eff)

    def _bind_defending_equipped_damage_lazy(h, it, eff):
        from ..rules.defending_equipped_damage import bind_damage as bind_defending_equipped_damage
        return bind_defending_equipped_damage(h, it, eff)

    def _bind_end_step_nonattacker_damage_lazy(h, it, eff):
        from ..rules.end_step_nonattacker_damage import bind_end_step_nonattacker_damage
        return bind_end_step_nonattacker_damage(h, it, eff)

    def _bind_off_turn_cast_draw_lazy(h, it, eff):
        from ..rules.spell_cast_events import bind_off_turn_cast_draw
        return bind_off_turn_cast_draw(h, it, eff)

    def _bind_source_power_self_counters_lazy(h, it, eff):
        from ..rules.source_power_self_counters import bind as bind_source_power_self_counters
        return bind_source_power_self_counters(h, it, eff)

    def _bind_opponent_attack_treasure_lazy(h, it, eff):
        from ..rules.opponent_attack_treasure_trigger import (
            FIELD as OPPONENT_ATTACK_TREASURE_FIELD,
            bind_opponent_attack_treasure_token,
        )
        if OPPONENT_ATTACK_TREASURE_FIELD not in eff:
            return eff
        bound = bind_opponent_attack_treasure_token(h, it, eff)
        if bound is None:
            return None
        return {
            **bound,
            "_opponent_attack_treasure_context": {
                "trigger_controller": it.controller,
                "attacking_player": it.context["player"],
                "defender": it.context["defender"],
            },
        }

    for binder in (
        bind_death_opponent_result,
        bind_attacking_opponent_token,
        _bind_opponent_attack_treasure_lazy,
        _bind_attack_discard_lazy,
        bind_attacking_opponent_draw,
        _bind_attacking_opponent_untap_lazy,
        _bind_departure_counter_mutagen_lazy,
        _bind_owner_transform_lazy,
        bind_source_counter_mill,
        bind_repeat_top_hand_life,
        bind_recipient_counter_damage,
        bind_paid_nonland_damage,
        bind_private_land_hand,
        bind_type_return,
        _bind_settlement,
        bind_prior_cast_copy,
        bind_combat_receiving_life,
        _bind_defending_artifact_damage_lazy,
        _bind_defending_equipped_damage_lazy,
        _bind_end_step_nonattacker_damage_lazy,
        _bind_off_turn_cast_draw_lazy,
        _bind_source_power_self_counters_lazy,
    ):
        if raw_effect is None:
            return None
        raw_effect = binder(host, scoped_item, raw_effect)
    return raw_effect


def _bind_referenced_resolution_results(host, bind_combat_damaged_player_metric, bind_damaged_player_artifact_treasures, bind_emblem_cast_target_control, bind_event_player_count_effect, bind_grouped_controlled_tap_state, item, raw_effect, scoped_cast_text_instruction):
    try:
        done, value = _bind_pre_scope_referenced_results(
            host, bind_emblem_cast_target_control, bind_grouped_controlled_tap_state, item, raw_effect,
        )
        if done:
            return value
        scoped_item, raw_effect = scoped_cast_text_instruction(item, value)
        raw_effect = _bind_scoped_event_results(
            host,
            bind_combat_damaged_player_metric,
            bind_damaged_player_artifact_treasures,
            bind_event_player_count_effect,
            scoped_item,
            raw_effect,
        )
        if raw_effect is None:
            return scoped_item, None
        raw_effect = _bind_scheduled_and_impulse_results(host, scoped_item, raw_effect)
        if raw_effect is not None:
            raw_effect = _bind_trailing_resolution_results(host, scoped_item, raw_effect)
    except ValueError as exc:
        raise SemanticNodeError(str(exc)) from exc
    return scoped_item, raw_effect


def _bound_recipient_has_left(host, item, raw_effect, effect):
    if effect.get("op") == "lose_life" and raw_effect.get("player") == "$context.defender":
        from ..attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT

        recipient = host.state.players.get(effect.get("player"))
        if item.context.get("event") == DIRECT_PLAYER_ATTACK_EVENT and recipient is not None and not recipient.in_game:
            return True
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
        # Choosing zero players skips the mill, but the controller still gets the evidence offer.
        from ..semantic_choices.memory_evidence import OPERATION as EVIDENCE_AFTER_MILL
        if effect.get("players") == [] and effect.get("op") != EVIDENCE_AFTER_MILL:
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
        or (scoped_item is not item or raw_effect.get("op") in (TURN_SKIP_OPERATION, "extra_turn", "mill"))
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
        from ..native_rules import native
        from ..query_effect_amount_model import CastXAmountSpec

        announced = scoped_item.x_value
        try:
            if CastXAmountSpec.from_dict(raw_effect["count"]) != CastXAmountSpec():
                raise ValueError("Random hand selection requires unscaled X")
            positive = native.native_announced_random_discard_count(announced, effect.get("count"))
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
