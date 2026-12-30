from __future__ import annotations

"""Existing typed result leaves bound to one normalized trigger occurrence."""

from ..native_rules import native
from .bound_trigger_result_templates import (
    bound_trigger_effect_template as bound_trigger_effect_template,
)
from .counter_trigger_results import (
    accepts_counter_bearing_event_result as accepts_counter_bearing_event_result,
    accepts_counter_binding_result as accepts_counter_binding_result,
)
from .endure_templates import binding_endure_trigger_result
from .trigger_binding_result_fallback import _binding_result_template
from .trigger_source_event_results import (
    _bound_battlefield_source_transition,
    _bound_public_occurrence_result,
    _bound_source_zone_and_combat_result,
    _bound_step_blink_or_experience_result,
    _combat_damage_library_result,
    _counter_end_step_blink_result,
    _equipped_life_and_optional_graveyard_return,
    _source_combat_discard_cast_result as _source_combat_discard_cast_result,
)


def _bound_payment_result(binding, body, *, card_name, effect_template, source_counter_variants, allow_optional):
    if allow_optional:
        from .attached_copy_payment import attached_copy_payment_result

        if attached_copy := attached_copy_payment_result(binding, body, card_name=card_name):
            return attached_copy
        from .draw_step_drawing_settlement import draw_step_settlement_trigger_result

        if settlement := draw_step_settlement_trigger_result(binding, body):
            return settlement, False
        from .bounded_hand_cast_templates import (
            damaged_player_hand_cast_trigger_result, equipped_damage_hand_cast_trigger_result,
            hidden_hand_guess_trigger_result,
            legendary_wizard_hand_cast_trigger_result, own_combat_hand_cast_trigger_result,
        )

        hand_cast = (damaged_player_hand_cast_trigger_result(binding, body)
                     or hidden_hand_guess_trigger_result(binding, body)
                     or own_combat_hand_cast_trigger_result(binding, body)
                     or equipped_damage_hand_cast_trigger_result(binding, body)
                     or legendary_wizard_hand_cast_trigger_result(binding, body))
        if hand_cast is not None:
            return hand_cast
    if (binding.event.value == "creature.dies" and binding.variant == "equipped_creature_dies"
            and binding.active_zone == "battlefield" and body == binding.body
            and body.casefold() == "you may pay x life, where x is its power. if you do, draw x cards."):
        from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
        from ..fixed_effect_payment import equipped_death_life_draw_effect

        return ("equipped-death-life-draw-v1", (equipped_death_life_draw_effect(),), None,
                (FIXED_EFFECT_PAYMENT_MECHANIC,)), True
    from .shared_type_sacrifice import shared_type_sacrifice_binding_result
    from .optional_sacrifice_stat_results import optional_sacrifice_stat_binding_result
    from ..rules.shared_return_shapes import shared_return_binding

    if allow_optional and (shared_return := shared_return_binding(binding, body)):
        return shared_return
    if allow_optional and (shared := shared_type_sacrifice_binding_result(binding, body)):
        return shared
    paid_stat = optional_sacrifice_stat_binding_result(binding, body, compile_fixed=lambda text: effect_template(text, card_name=card_name)) if allow_optional else None
    if paid_stat is not None:return paid_stat
    if allow_optional:
        from ..rules.attack_sacrifice_combat_mana import compile_result as attack_sac_mana
        if (ozai_mana := attack_sac_mana(binding, body)) is not None:
            return ozai_mana
    from .life_gain_counted_results import (
        capped_life_gain_draw_payment, life_gain_counted_counter_payment, life_gain_life_draw_payment,
    )

    if allow_optional and (draw_payment := life_gain_life_draw_payment(body, binding=binding)
                           or capped_life_gain_draw_payment(body, binding=binding)):
        return draw_payment
    counted_payment = life_gain_counted_counter_payment(body, binding=binding, compile_result=lambda child: binding_effect_template(
        binding, child, card_name=card_name, effect_template=effect_template, _allow_payment=False,
        source_counter_variants=source_counter_variants, _allow_optional=allow_optional))
    if counted_payment is not None:return counted_payment


def _binding_early_event_result(binding, body: str, *, card_name: str, effect_template, _allow_optional: bool):
    from ..rules import opponent_death_exile_counters
    from .event_counter_results import source_counter_keyword_result

    from .directional_control import flying_attack_rotation_result

    if rotation := flying_attack_rotation_result(binding, body):
        return rotation
    from .flying_attack_dragon_transform_templates import flying_attack_dragon_result
    if dragon := flying_attack_dragon_result(binding, body):
        return dragon, False
    from .countered_creature_dies_delayed_return_templates import countered_death_return_result
    if cdr := countered_death_return_result(binding, body):
        return cdr, False
    from .opponent_turn_spell_suspend_templates import opponent_turn_spell_suspend_trigger_template
    if otss := opponent_turn_spell_suspend_trigger_template(binding, body):
        return otss
    from .external_suspend_grant_templates import external_suspend_grant_trigger_template
    if esg := external_suspend_grant_trigger_template(binding, body, card_name=card_name):
        return esg
    from .cast_coin_bounce_or_copy_templates import cast_coin_bounce_or_copy_trigger_template
    if ccbc := cast_coin_bounce_or_copy_trigger_template(binding, body):
        return ccbc
    from .cast_from_hand_attacked_rebound_templates import cast_from_hand_attacked_rebound_trigger_template
    if cfhar := cast_from_hand_attacked_rebound_trigger_template(binding, body):
        return cfhar
    from .mutate_exile_until_permanent_templates import mutate_exile_until_permanent_trigger_template
    if meup := mutate_exile_until_permanent_trigger_template(binding, body):
        return meup
    if (
        binding.event.value == "spell.cast"
        and binding.active_zone == "battlefield"
        and getattr(binding, "public_state_condition", None) is None
        and body == binding.body
    ):
        from .partner_reference_triggers_templates import partner_cast_draw_template

        if pcd := partner_cast_draw_template(f"Whenever you cast {body}"):
            return pcd, False
    from .vehicle_crew_attack_tokens_templates import vehicle_attack_crew_treasure_template
    from ..rules.vehicle_crew_attack_tokens import vehicle_attack_crew_treasure_condition
    if (
        binding.event.value == "creature.attacks"
        and binding.active_zone == "battlefield"
        and binding.variant == "public_attack_this_vehicle"
        and binding.event_condition == vehicle_attack_crew_treasure_condition()
        and getattr(binding, "public_state_condition", None) is None
        and body == binding.body
    ):
        if vact := vehicle_attack_crew_treasure_template(f"Whenever this Vehicle attacks, {body}"):
            return vact, False

    from .scheduled_turn_skip_templates import opponent_upkeep_skip_result

    if skip := opponent_upkeep_skip_result(binding, body):
        return skip
    if granted := source_counter_keyword_result(binding, body, card_name=card_name, effect_template=effect_template):
        return granted

    if ((binding.event.value, binding.active_zone) == ("creature.dies", "battlefield")
            and binding.event_condition == opponent_death_exile_counters.condition() and body == binding.body):
        GraveyardReturnChoiceCompiler = native.GraveyardReturnChoiceCompiler
        from ..creature_subtypes import canonical_creature_subtype

        raw_subtype = GraveyardReturnChoiceCompiler.opponent_death_exile_counter_subtype(body)
        subtype = canonical_creature_subtype(raw_subtype) if raw_subtype is not None else None
        if subtype is not None:
            return (opponent_death_exile_counters.TEMPLATE, opponent_death_exile_counters.instructions(subtype),
                    None, ("cr-122-counters",)), True
    from ..rules.controlled_attachment_batch import controlled_attachment_set_trigger_result

    if _allow_optional and (attachment_set := controlled_attachment_set_trigger_result(binding, body)) is not None:
        return attachment_set, True
    if counter_blink := _counter_end_step_blink_result(binding, body, card_name=card_name):
        return counter_blink
    if body == binding.body and binding.variant in {"your first main phase", "your precombat main phase"}:
        from .public_quantity_mana_effects import first_main_source_counter_mana_template

        if counter_mana := first_main_source_counter_mana_template(body, source_name=card_name):
            return counter_mana, False
    from ..rules.attacked_player_life import (
        GROUPED_OPPONENT_ATTACK_LIFE_TEMPLATE,
        GROUPED_OPPONENT_ATTACK_LIFE_VARIANT, grouped_opponent_attack_life_effects,
    )

    if binding.variant == GROUPED_OPPONENT_ATTACK_LIFE_VARIANT and body == binding.body:
        from .fixed_effect_clause_sequences import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC

        return (GROUPED_OPPONENT_ATTACK_LIFE_TEMPLATE, grouped_opponent_attack_life_effects(), None,
                (FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC,)), True
    from .fixed_control_templates import damaged_player_artifact_control_trigger_result

    if artifact_control := damaged_player_artifact_control_trigger_result(binding, body):
        return artifact_control
    from ..rules.transform_capability_shapes import counter_end_step_flip_template

    if flip := counter_end_step_flip_template(binding, body):
        return flip, True
    from ..replacement.immutable import FrozenMap
    from ..rules.sacrifice_battlefield_return import (
        EVENT, GRAVEYARD_MECHANIC, GRAVEYARD_VARIANT, MECHANIC, condition, graveyard_option, instruction,
    )

    if binding.variant == GRAVEYARD_VARIANT:
        return ("optional-opponent-committed-graveyard-return-v1", (graveyard_option(),), None, (GRAVEYARD_MECHANIC,)), True

    if (binding.event.value == EVENT and FrozenMap(binding.event_condition or {}) == FrozenMap(condition())
            and body.casefold() == "put that card onto the battlefield under your control."):
        return ("committed-opponent-sacrifice-return-v1", (instruction(),), None, (MECHANIC,)), False

    from .combat_keyword_share_templates import combat_keyword_share_template
    from .temporary_self_copy_templates import revealed_top_copy_result

    if _allow_optional and (revealed := revealed_top_copy_result(binding, body)) is not None:
        return revealed, True
    from .temp_self_copy_exception_templates import temp_self_copy_exception_result

    if _allow_optional and (copy_exc := temp_self_copy_exception_result(binding, body, card_name=card_name)) is not None:
        return copy_exc
    if share := combat_keyword_share_template(binding, body):
        return share, True
    from .magecraft_rummage_ordinal_templates import magecraft_rummage_ordinal_template

    if ordinal := magecraft_rummage_ordinal_template(binding,body,card_name=card_name):
        return ordinal, False
    if step_result := _bound_step_blink_or_experience_result(binding, body):
        return step_result
    if _allow_optional:
        equipped_return = _equipped_life_and_optional_graveyard_return(
            binding, body, compile_effect=lambda text: effect_template(text, card_name=card_name),
        )
        if equipped_return is not None:
            return equipped_return, False
    from .shared_type_library_templates import shared_type_library_result_template
    shared = shared_type_library_result_template(binding, body,
        compile_result=lambda clause: effect_template(clause, card_name=card_name))
    if shared is not None:
        return shared, False
    from .equipped_combat_subtype_deathtouch_templates import (
        equipped_combat_damage_token_result,
        equipped_subtype_deathtouch_result,
    )
    if (equipped_deathtouch := (
        equipped_subtype_deathtouch_result(binding, body)
        or equipped_combat_damage_token_result(binding, body)
    )) is not None:
        return equipped_deathtouch
    from .equipped_combat_damage_effects_templates import (
        equipped_combat_damage_connive_x_result,
        equipped_combat_damage_gy_cast_result,
    )
    if (equipped_damage_fx := (
        equipped_combat_damage_connive_x_result(binding, body)
        or equipped_combat_damage_gy_cast_result(binding, body)
    )) is not None:
        return equipped_damage_fx
    from .combat_damage_remove_time_counters_templates import (
        combat_damage_remove_time_counters_result,
    )
    if (cd_rtc := combat_damage_remove_time_counters_result(binding, body)) is not None:
        return cd_rtc, False
    window = _combat_damage_library_result(binding, body)
    if window is not None:
        return window
    return None


def binding_effect_template(
    binding, body: str, *, card_name: str, effect_template,
    _allow_payment: bool = True, source_counter_variants=(), _allow_optional: bool = True,
):
    if early := _binding_early_event_result(
        binding, body, card_name=card_name, effect_template=effect_template,
        _allow_optional=_allow_optional,
    ):
        return early
    if _allow_payment:
        paid = _bound_payment_result(
            binding, body, card_name=card_name, effect_template=effect_template,
            source_counter_variants=source_counter_variants, allow_optional=_allow_optional,
        )
        if paid is not None:
            return paid
    public_result = _bound_public_occurrence_result(
        binding, body, card_name=card_name, effect_template=effect_template, allow_optional=_allow_optional,
    )
    if public_result is not None:
        return public_result
    from .discard_result_templates import event_player_discard_result_template

    if discard_result := event_player_discard_result_template(binding, body):
        return discard_result, False
    discard_cast = _source_combat_discard_cast_result(binding, body, card_name) if _allow_optional else None
    if discard_cast is not None:
        return discard_cast, False
    source_result = _bound_source_zone_and_combat_result(
        binding, body, card_name=card_name, allow_optional=_allow_optional,
    )
    if source_result is not None:
        return source_result
    from .discover_templates import (cast_event_fixed_top_exile, damage_player_qualified_exile_cast,
                                     elected_nonland_exile_trigger_result)
    exile_cast = (damage_player_qualified_exile_cast(binding, body) or cast_event_fixed_top_exile(binding, body)
                  or elected_nonland_exile_trigger_result(binding, body))
    if exile_cast is not None:
        return exile_cast, False
    if _allow_payment and _allow_optional and body == binding.body:
        from .occurrence_object_results import entry_aura_attachment_result, entry_equipment_attachment_result, entry_permanent_result
        from .qualified_entry_effects import qualified_entry_result
        from .fixed_resolution_characteristics import entry_group_characteristics

        entry = (
            entry_group_characteristics(binding, body) or
            qualified_entry_result(binding, body, card_name=card_name) or entry_permanent_result(binding, body)
            or entry_aura_attachment_result(binding, body)
            or entry_equipment_attachment_result(binding, body, card_name=card_name, effect_template=effect_template)
        )
        if entry is not None:
            return entry
    source_transition = _bound_battlefield_source_transition(binding, body, card_name=card_name)
    if source_transition is not None:
        return source_transition
    if _allow_payment:
        from .source_sacrifice_payments import normalized_source_sacrifice_payment_text
        body=normalized_source_sacrifice_payment_text(binding,body,card_name=card_name)
    endure = binding_endure_trigger_result(binding, body, source_name=card_name, effect_template=effect_template)
    if endure is not None:
        return endure, False
    from ..source_sacrifice_model import (
        SOURCE_SACRIFICE_MECHANIC, SOURCE_UNATTACHMENT_VARIANT, former_attachment_sacrifice_effect,
    )
    if binding.variant == SOURCE_UNATTACHMENT_VARIANT and body.strip().casefold() == "sacrifice that permanent.":
        return ("fixed-former-attachment-sacrifice-v1", (former_attachment_sacrifice_effect(),),
            None, (SOURCE_SACRIFICE_MECHANIC,)), False
    from .event_player_modifiers import event_player_modifier_result
    modifier=event_player_modifier_result(binding,body)
    if modifier is not None:return modifier
    from .per_player_query_life import (
        each_end_step_opponent_turn_life_loss_result, source_attack_opponent_subtype_absence_life_result,
    )
    from .opponent_life_lost_turn_templates import opponent_life_lost_turn_result
    loss = (each_end_step_opponent_turn_life_loss_result(binding, body)
            or opponent_life_lost_turn_result(binding, body)
            or source_attack_opponent_subtype_absence_life_result(binding, body))
    if loss is not None:
        return loss if isinstance(loss, tuple) and len(loss) == 2 else (loss, False)
    from .event_player_target_results import event_player_target_result
    defending_target=event_player_target_result(binding,body,card_name=card_name,compile_result=lambda text: binding_effect_template(
        binding,text,card_name=card_name,effect_template=effect_template,_allow_payment=_allow_payment,
        source_counter_variants=source_counter_variants,_allow_optional=_allow_optional))
    if defending_target is not None:return defending_target
    if _allow_optional:
        from .combat_removal_templates import optional_blocked_combat_removal_template
        combat_removal = optional_blocked_combat_removal_template(binding, body)
        if combat_removal is not None:
            return combat_removal, True
    compiled, current = _binding_result_template(
        binding, body, card_name=card_name, effect_template=effect_template,
        _allow_payment=_allow_payment, source_counter_variants=source_counter_variants,
        _allow_optional=_allow_optional,
        compile_result=binding_effect_template,
    )
    if binding.event.value == "spell.cast" and compiled[1] == ({"op": "bounce", "card": "$source"},):
        from .source_self_effect_templates import pin_source_result_incarnation

        compiled = pin_source_result_incarnation(compiled)
    return _binding_reflexive_payment_fallback(binding, _allow_payment, body, card_name, compiled, current, effect_template, source_counter_variants)


def _binding_reflexive_payment_fallback(binding, _allow_payment, body, card_name, compiled, current, effect_template, source_counter_variants):
    result = compiled, current
    if result[0][0] is not None or not _allow_payment:
        return result
    from .reflexive_payment_templates import (
        binding_aware_reflexive_payment_template, bound_attack_count_evasion_result,
        bound_discard_defender_stat_result, bound_energy_attack_angel_result,
    )

    from .entry_opponents_destroy_reflexive import entry_opponents_destroy_result

    if entry := entry_opponents_destroy_result(binding, body):
        return entry
    if defender := bound_discard_defender_stat_result(binding, body):
        return defender, True
    if evasion := bound_attack_count_evasion_result(binding, body):
        return evasion, True
    if angel := bound_energy_attack_angel_result(binding, body):
        return angel, True
    return binding_aware_reflexive_payment_template(
        body, allow_attack_discard=binding.variant == 'controller_attack_batch',
        compile_result=lambda child: binding_effect_template(
            binding, child, card_name=card_name, effect_template=effect_template,
            source_counter_variants=source_counter_variants, _allow_payment=False,
        ),
    ) or result

# Top-level assignments preserve static AST exports for capability resolution.
from .bound_trigger_result_templates import (
    _artifact_copy_upkeep_win_result as _cap_export_artifact_copy_upkeep_win_result,
    _controller_end_step_hand_refill_result as _cap_export_controller_end_step_hand_refill_result,
    bound_trigger_effect_template as _cap_export_bound_trigger_effect_template,
    paid_attack_extra_combat_template as _cap_export_paid_attack_extra_combat_template,
)
from .trigger_binding_result_fallback import _temporary_occurrence_copy_result as _cap_export_temporary_occurrence_copy_result
from .trigger_control_and_counter_results import (
    _attacking_power_library_look_result as _cap_export_attacking_power_library_look_result,
    _entrant_power_branch_result as _cap_export_entrant_power_branch_result,
    _mana_value_revealed_cast_result as _cap_export_mana_value_revealed_cast_result,
    attack_food_stats_trigger_result as _cap_export_attack_food_stats_trigger_result,
    defending_player_top_exile_result as _cap_export_defending_player_top_exile_result,
    monarch_counter_distribution_result as _cap_export_monarch_counter_distribution_result,
    monarch_knight_entry_damage_result as _cap_export_monarch_knight_entry_damage_result,
    monarch_movement_replacement_result as _cap_export_monarch_movement_replacement_result,
    monarch_selected_player_mill_result as _cap_export_monarch_selected_player_mill_result,
    opponent_source_power_mana_result as _cap_export_opponent_source_power_mana_result,
)
from .trigger_source_event_results import (
    _bound_public_occurrence_result as _cap_export_bound_public_occurrence_result,
    _source_combat_discard_cast_result as _cap_export_source_combat_discard_cast_result,
)
_artifact_copy_upkeep_win_result = _cap_export_artifact_copy_upkeep_win_result
_attacking_power_library_look_result = _cap_export_attacking_power_library_look_result
_bound_public_occurrence_result = _cap_export_bound_public_occurrence_result
_controller_end_step_hand_refill_result = _cap_export_controller_end_step_hand_refill_result
_entrant_power_branch_result = _cap_export_entrant_power_branch_result
_mana_value_revealed_cast_result = _cap_export_mana_value_revealed_cast_result
_source_combat_discard_cast_result = _cap_export_source_combat_discard_cast_result
_temporary_occurrence_copy_result = _cap_export_temporary_occurrence_copy_result
attack_food_stats_trigger_result = _cap_export_attack_food_stats_trigger_result
bound_trigger_effect_template = _cap_export_bound_trigger_effect_template
defending_player_top_exile_result = _cap_export_defending_player_top_exile_result
monarch_counter_distribution_result = _cap_export_monarch_counter_distribution_result
monarch_knight_entry_damage_result = _cap_export_monarch_knight_entry_damage_result
monarch_movement_replacement_result = _cap_export_monarch_movement_replacement_result
monarch_selected_player_mill_result = _cap_export_monarch_selected_player_mill_result
opponent_source_power_mana_result = _cap_export_opponent_source_power_mana_result
paid_attack_extra_combat_template = _cap_export_paid_attack_extra_combat_template

