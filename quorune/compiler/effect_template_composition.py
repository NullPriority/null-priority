from __future__ import annotations

"""Reviewed composition of closed, typed effect templates."""

from typing import Any, Callable, Mapping
from functools import partial
from . import regex_working_set as re

from ..next_turn_effect import NEXT_TURN_EFFECT_FIELD, supports_next_turn_effect
from .closed_effect_programs import closed_effect_program_template
from .extra_turn_templates import fixed_end_turn_effect_template
from .bound_effect_programs import bound_effect_program_template
from .fixed_effect_clause_sequences import fixed_effect_clause_sequence_template
from .blight_templates import normalized_blight_sequence
from .public_query_effect_amounts import public_query_effect_amount_template
from .declared_effect_amounts import declared_effect_amount_template
from .scalar_effect_amounts import scalar_effect_amount_template
from .source_tap_characteristics import tapped_source_characteristics_template
from .source_tap_duration import (
    controlled_source_untap_restraint_template, match_tapped_source_duration, tapped_source_untap_restraint_template,
)
from .fixed_resolution_characteristics import fixed_resolution_characteristics_effect_template
from .fixed_effect_payment_templates import fixed_effect_payment_template,fixed_effect_payment_with_mandatory_prefix
from .reflexive_payment_templates import reflexive_payment_template
from .optional_payment_templates import fixed_optional_mana_payment_template
from .counter_templates import targeted_controller_payment_followup_template, targeted_controller_payment_template
from .whole_hand_counter_payment import targeted_whole_hand_counter_payment_template
from .token_copy_templates import token_copy_recipe_template
from .resolution_condition_templates import resolution_condition_template
from .query_counter_sequences import ordered_quantity_sequence_template
from .oracle_source_text import without_parenthetical_reminder
from .effect_template_result import CompiledEffectTemplate


EffectCompiler = Callable[[str], CompiledEffectTemplate]


_NEXT_TURN_DURATION = re.compile(r"\buntil your next turn\b", re.IGNORECASE)


_LAZY_IMPORTS_REVIEWED_EFFECT_TEMPLATE_COMPOSITION = None

def _next_turn_effect_template(
    text: str, compile_atomic: EffectCompiler, *, card_name: str, allow_source: bool,
) -> CompiledEffectTemplate | None:
    """Match the duration wording before delegating the full result grammar."""
    if "until your next turn" not in text.casefold():
        return None
    body = without_parenthetical_reminder(text)
    folded = body.casefold()
    if (not (folded.startswith("until your next turn, ") or folded.rstrip(".").endswith(" until your next turn"))
            or "until end of turn" in folded or '"' in body):
        return None
    equivalent, count = _NEXT_TURN_DURATION.subn("until end of turn", body)
    if count != 1:
        return None
    from .target_characteristic_sets import target_characteristic_set_template

    template_id, effects, schema, mechanics = (
        target_characteristic_set_template(equivalent, include_single=True) or compile_atomic(equivalent)
    )
    if template_id is None:
        from .temporary_declaration_templates import temporary_declaration_restriction_effect_template

        declaration_body = (body[len("Until your next turn, "):].rstrip(".") + " this turn."
                            if folded.startswith("until your next turn, ")
                            else _NEXT_TURN_DURATION.sub("this turn", body))
        declaration = temporary_declaration_restriction_effect_template(
            declaration_body, card_name=card_name, allow_source=allow_source,
        )
        if declaration is not None:
            template_id, effects, schema, mechanics = declaration.compiled()
    if template_id is None or len(effects) != 1 or not supports_next_turn_effect(effects[0]):
        return None
    return f"{template_id}-next-turn", ({**effects[0], NEXT_TURN_EFFECT_FIELD: True},), schema, mechanics


def _damage_life_result(body, card_name, source_context, compile_fixed):
    from .damage_templates import fixed_damage_dealt_life_template, targeted_dealt_life_gain_template, targeted_excess_trample_template

    permanent = source_context.get("source_is_permanent") is True
    fixed = fixed_damage_dealt_life_template(body, source_name=card_name, source_is_permanent=permanent)
    if fixed is not None or permanent:
        return fixed
    fixed_damage = partial(compile_fixed, card_name=card_name, **source_context)
    query_damage = partial(
        public_query_effect_amount_template, source_name=card_name,
        compile_fixed=fixed_damage,
    )
    return (targeted_dealt_life_gain_template(body, compile_damage=query_damage)
            or targeted_excess_trample_template(body, compile_damage=fixed_damage))


def _spell_only_result(text: str, compile_atomic: EffectCompiler, compile_payment: EffectCompiler):
    from .controller_graveyard_mana_templates import controller_graveyard_mana_target_template
    from .private_look_land_or_hand_templates import private_look_land_or_hand_template
    from .exile_until_same_name_templates import exile_until_same_name_template
    from .draw_templates import distinct_opponent_draw_template
    from .discard_result_templates import selected_opponent_discard_draw_template
    from .delayed_draw_templates import watched_combat_damage_draw_template
    from .token_templates import announced_token_sweep_template
    from ..rules.apnap_type_return import TYPE_RETURN_MECHANIC, type_return_effect

    if " ".join(text.split()).casefold() == (
        "each player chooses a creature type. each player returns all creature cards of a type chosen this way "
        "from their graveyard to the battlefield."
    ):
        return "apnap-chosen-creature-type-return-v1", (type_return_effect(),), None, (TYPE_RETURN_MECHANIC,)
    from .own_combat_modal_templates import conditional_own_combat_untap_template
    from .delayed_draw_templates import controlled_player_damage_token_template
    from .owned_commander_amount import owned_commander_amount_template
    from .resolution_condition_templates import other_spell_draw_template
    from .targeted_discard_spell_copy import targeted_discard_spell_copy_template, targeted_return_spell_copy_template
    from .token_creation_reflexive_templates import token_creation_reflexive_template
    from .targeted_turn_target_prohibition import targeted_turn_prohibition_template
    from .loyalty_damage_templates import turn_creature_combat_multiplier_template

    return (
        controller_graveyard_mana_target_template(text)
        or private_look_land_or_hand_template(text)
        or turn_creature_combat_multiplier_template(text)
        or exile_until_same_name_template(text)
        or distinct_opponent_draw_template(text)
        or selected_opponent_discard_draw_template(text)
        or watched_combat_damage_draw_template(text)
        or announced_token_sweep_template(text)
        or conditional_own_combat_untap_template(text)
        or controlled_player_damage_token_template(text)
        or targeted_turn_prohibition_template(text)
        or other_spell_draw_template(text, compile_component=compile_atomic)
        or owned_commander_amount_template(text)
        or token_creation_reflexive_template(text, compile_effect=compile_payment)
        or targeted_discard_spell_copy_template(text)
        or targeted_return_spell_copy_template(text)
    )


def _whole_contextual_effect_template(text, *, card_name, cast_x_available):
    from .convoked_connive import convoked_connive_template

    if payment_connive := convoked_connive_template(text):
        return payment_connive
    from ..temporary_graveyard_escape import targeted_escape_template
    from .targeted_graveyard_cast_templates import graveyard_flashback_set_template, targeted_graveyard_flashback_template
    from .opponents_graveyards_exile_cast import opponents_graveyards_exile_cast_template
    from .owned_graveyard_turn_play import owned_graveyard_turn_play_template
    from .damage_templates import excess_damage_tapped_treasure_template, fixed_excess_permanent_treasure_template

    from .reveal_until_library_selection_templates import chosen_name_reveal_template
    from .scheduled_turn_skip_templates import target_player_untap_skip_tap_template
    from .adjust_time_counters_templates import adjust_time_counters_effect_template
    from .return_nonland_or_suspended_templates import return_nonland_or_suspended_template

    result = (fixed_end_turn_effect_template(text) or targeted_escape_template(text)
            or adjust_time_counters_effect_template(text, cast_x_available=cast_x_available)
            or return_nonland_or_suspended_template(text, source_is_permanent=False)
            or chosen_name_reveal_template(text) or target_player_untap_skip_tap_template(text)
            or targeted_graveyard_flashback_template(text)
            or graveyard_flashback_set_template(text)
            or opponents_graveyards_exile_cast_template(text)
            or owned_graveyard_turn_play_template(text)
            or fixed_excess_permanent_treasure_template(text, source_name=card_name))
    if result is None and cast_x_available:
        from .discard_result_templates import discard_types_template
        return discard_types_template(text) or excess_damage_tapped_treasure_template(text, source_name=card_name)
    return result


def _contextual_library_result(
    body: str,
    *,
    card_name: str,
    source_context: Mapping[str, Any],
    cast_x_available: bool,
    forbid_public_x: bool,
) -> CompiledEffectTemplate | None:
    from .reveal_until_library_selection_templates import (
        reveal_until_library_selection_effect_template,
    )

    reveal_until = reveal_until_library_selection_effect_template(
        body, allow_reflexive=source_context.get("source_is_permanent") is False,
    )
    if reveal_until is not None:
        return reveal_until
    from .discover_templates import discover_effect_template

    discover = discover_effect_template(
        body, source_name=card_name, cast_x_available=cast_x_available,
        forbid_public_x=forbid_public_x, **source_context,
    )
    if discover is not None:
        return discover
    from .library_battlefield_templates import library_battlefield_selection_effect_template

    battlefield = library_battlefield_selection_effect_template(body)
    if battlefield is not None:
        return battlefield
    from .variable_library_selection_templates import variable_library_selection_effect_template

    return variable_library_selection_effect_template(
        body, source_name=card_name, cast_x_available=cast_x_available,
        forbid_public_x=forbid_public_x, **source_context,
    )


def _contextual_payment_result(text, *, compile_atomic, compile_payment, source_is_permanent):
    if text.casefold().startswith("choose "):
        from .fixed_effect_payment_templates import target_value_energy_template

        if resolved := target_value_energy_template(text, source_is_permanent=source_is_permanent):
            return resolved
    # Keep the certified version-one payment before the typed alternatives.
    legacy_payment = fixed_optional_mana_payment_template(text, compile_effect=compile_atomic)
    if legacy_payment is not None:
        from ..rules.fixed_effect_clause_shapes import fixed_optional_mana_payment_node_capabilities

        if fixed_optional_mana_payment_node_capabilities(
            effects=legacy_payment.effects, target_schema=legacy_payment.target_schema,
            mechanic_ids=legacy_payment.mechanics,
        ):
            return legacy_payment.compiled()
    reflexive = reflexive_payment_template(text, compile_effect=compile_payment)
    if reflexive is not None:
        return reflexive
    from .targeted_life_decline import targeted_life_decline_template

    context = {"compile_effect": compile_payment, "source_is_permanent": source_is_permanent}
    return (
        targeted_life_decline_template(text)
        or fixed_effect_payment_template(text, **context)
        or fixed_effect_payment_with_mandatory_prefix(text, **context)
    )


def _contextual_atomic_with_characteristics(
    body: str,
    *,
    card_name: str,
    compile_atomic: Callable[..., CompiledEffectTemplate],
    compile_fixed: Callable[..., CompiledEffectTemplate],
    cast_x_available: bool,
    forbid_public_x: bool,
    source_context: Mapping[str, Any],
) -> CompiledEffectTemplate:
    compile_self = partial(
        _contextual_atomic_with_characteristics,
        card_name=card_name,
        compile_atomic=compile_atomic,
        compile_fixed=compile_fixed,
        cast_x_available=cast_x_available,
        forbid_public_x=forbid_public_x,
        source_context=source_context,
    )
    from .fight_excess_mana_templates import fight_excess_mana_template

    if fight := fight_excess_mana_template(body):
        return fight
    from .experience_results import experience_pump_template

    if source_context.get("source_is_permanent") and (experience := experience_pump_template(body, card_name)):
        return experience
    if dealt_life := _damage_life_result(body, card_name, source_context, compile_fixed):
        return dealt_life
    from .mana_value_destruction import mana_value_destruction_template
    mana_value = mana_value_destruction_template(body, source_name=card_name, cast_x_available=cast_x_available)
    if mana_value is not None:
        return mana_value
    if source_context.get("source_is_permanent") and "except for " in body.casefold():
        from .destruction_templates import destruction_effect_template
        excluded = destruction_effect_template(body, source_name=card_name)
        if excluded is not None:
            return excluded.compiled()
    if controlled_restraint := controlled_source_untap_restraint_template(body, source_context=source_context, card_name=card_name):
        return controlled_restraint
    duration = match_tapped_source_duration(body, card_name=card_name, source_context=source_context)
    if duration is not None:
        tapped = tapped_source_untap_restraint_template(duration) or tapped_source_characteristics_template(
            duration, compile_atomic=compile_self,
        )
        if tapped is not None:
            return tapped
    timed = _next_turn_effect_template(
        body, compile_self, card_name=card_name,
        allow_source=source_context.get("source_is_permanent") is True,
    )
    if timed is not None:
        return timed
    library = _contextual_library_result(
        body, card_name=card_name, source_context=source_context,
        cast_x_available=cast_x_available, forbid_public_x=forbid_public_x,
    )
    if library is not None:
        return library
    from .incubate_templates import incubate_effect_template
    incubate = incubate_effect_template(body, source_name=card_name, cast_x_available=cast_x_available,
        forbid_public_x=forbid_public_x, **source_context)
    if incubate is not None:
        return incubate
    from .created_token_counters import created_token_counter_effect_template
    created = created_token_counter_effect_template(body, source_name=card_name, cast_x_available=cast_x_available,
        forbid_public_x=forbid_public_x, **source_context)
    if created is not None:
        return created
    from .temporary_keyword_removal_templates import temporary_keyword_removal_template
    removal = temporary_keyword_removal_template(body, source_name=card_name,
        source_is_permanent=source_context.get('source_is_permanent'),
        source_card_types=tuple(source_context.get('source_card_types', ())))
    if removal is not None:
        return removal
    return _contextual_atomic_followup(
        body,
        card_name=card_name,
        compile_atomic=compile_atomic,
        compile_fixed=compile_fixed,
        cast_x_available=cast_x_available,
        source_context=source_context,
    )


def _contextual_atomic_followup(
    body: str,
    *,
    card_name: str,
    compile_atomic: Callable[..., CompiledEffectTemplate],
    compile_fixed: Callable[..., CompiledEffectTemplate],
    cast_x_available: bool,
    source_context: Mapping[str, Any],
) -> CompiledEffectTemplate:
    controller_payment = targeted_controller_payment_template(
        body, cast_x_available=cast_x_available, source_name=card_name,
    )
    if controller_payment is not None:
        return controller_payment.compiled()
    followup = targeted_controller_payment_followup_template(
        body, source_name=card_name, cast_x_available=cast_x_available,
        compile_component=lambda clause: compile_fixed(clause, card_name=card_name, **source_context),
    )
    if followup is not None:
        return followup
    from ..rules.owner_cast_exile import soul_partition_result
    partition = soul_partition_result(body)
    if partition is not None:
        return partition
    from .stack_counter_followup import stack_counter_followup_template
    counter_followup = stack_counter_followup_template(
        body, source_name=card_name, compile_component=lambda clause: reviewed_effect_template_composition(
            clause, source_name=card_name,
            compile_atomic=lambda value: compile_atomic(value, card_name=card_name, **source_context),
            compile_fixed=lambda value: compile_fixed(value, card_name=card_name, **source_context),
        ),
    )
    if counter_followup is not None:
        return counter_followup
    current = compile_atomic(body, card_name=card_name, **source_context)
    if current[0] is not None:
        return current
    copy_recipe = token_copy_recipe_template(body, source_name=card_name,
        source_is_permanent=source_context.get("source_is_permanent"),
        source_attachment_relation=source_context.get("source_attachment_relation"))
    if copy_recipe is not None:
        return copy_recipe.compiled()
    return fixed_resolution_characteristics_effect_template(
        body,
        source_name=card_name,
        source_is_permanent=source_context.get("source_is_permanent"),
        source_card_types=tuple(source_context.get("source_card_types", ())),
        source_attachment_relation=source_context.get("source_attachment_relation"),
        cast_x_available=cast_x_available,
    ) or current


def reviewed_contextual_effect_template(
    text: str, *, card_name: str,
    compile_atomic: Callable[..., CompiledEffectTemplate],
    compile_fixed: Callable[..., CompiledEffectTemplate],
    cast_x_available: bool = False, forbid_public_x: bool = False,
    kicked_self_replacement_available: bool = False,
    bargain_available: bool = False,
    **source_context: Any,
) -> CompiledEffectTemplate:
    """Bind source context before composing the same closed leaf owners."""
    if source_context.get("source_is_permanent"):
        from ..rules.opponent_nonland_permission import template as opponent_nonland_template

        if scan := opponent_nonland_template(text):
            return scan
    # These instructions own the complete resolving operation.
    from .reanimation_templates import (
        reanimate_then_exile_owner_graveyard_template, returned_creature_counters_template,
    )
    from .choose_per_power_destroy_rest_templates import choose_per_power_destroy_template
    from .reanimate_each_player_decayed_zombie_templates import reanimate_each_player_decayed_zombie_template

    whole = (
        reanimate_then_exile_owner_graveyard_template(text)
        or returned_creature_counters_template(text)
        or choose_per_power_destroy_template(text, source_is_spell=source_context.get("source_is_permanent") is False)
        or reanimate_each_player_decayed_zombie_template(text, source_is_spell=source_context.get("source_is_permanent") is False)
        or _whole_contextual_effect_template(text, card_name=card_name, cast_x_available=cast_x_available and not source_context.get("source_is_permanent"))
    )
    if whole is not None:
        return whole
    if source_context.get("source_is_permanent") is False:
        from .event_optional_draw_results import tempting_draw_token_template

        if offer := tempting_draw_token_template(text):
            return offer
    if source_context.get("source_is_permanent"):
        from .experience_results import experience_draw_damage_template

        if experience := experience_draw_damage_template(text, card_name):
            return experience

    atomic_with_characteristics = partial(
        _contextual_atomic_with_characteristics,
        card_name=card_name,
        compile_atomic=compile_atomic,
        compile_fixed=compile_fixed,
        cast_x_available=cast_x_available,
        forbid_public_x=forbid_public_x,
        source_context=source_context,
    )

    if bargain_available is True:
        from .bargain_conditions import bargain_same_target_template
        declared = bargain_same_target_template(text, source_name=card_name, compile_component=atomic_with_characteristics)
        if declared is not None:return declared
    if kicked_self_replacement_available is True:
        from .kicked_self_replacement_templates import kicked_self_replacement_template
        replacement=kicked_self_replacement_template(text,source_name=card_name,compile_component=atomic_with_characteristics)
        if replacement is not None:
            return replacement

    from .source_animation_prevention import source_animation_prevention_template
    animation = source_animation_prevention_template(text, card_name=card_name,
        source_context=source_context, compile_clause=atomic_with_characteristics)
    if animation is not None:return animation
    def payment_body(body: str) -> CompiledEffectTemplate:
        return reviewed_effect_template_composition(body,source_name=card_name,
            compile_atomic=atomic_with_characteristics,
            compile_fixed=partial(compile_fixed,card_name=card_name,**source_context))
    fixed_payment = _contextual_payment_result(
        text, compile_atomic=atomic_with_characteristics, compile_payment=payment_body,
        source_is_permanent=source_context.get("source_is_permanent"),
    )
    if fixed_payment is not None:
        return fixed_payment
    def compose(body: str, *, card_name: str) -> CompiledEffectTemplate:
        return reviewed_effect_template_composition(
            body, source_name=card_name,
            cast_x_available=cast_x_available, forbid_public_x=forbid_public_x,
            compile_atomic=atomic_with_characteristics,
            compile_fixed=partial(compile_fixed, card_name=card_name, **source_context),
        )

    if source_context.get("source_is_permanent") is False:
        spell_only = targeted_whole_hand_counter_payment_template(text) or _spell_only_result(text, atomic_with_characteristics, payment_body)
        if spell_only is not None:
            return spell_only
    compiled = compose(text, card_name=card_name)
    if compiled[0] is None and source_context.get("source_is_permanent") is True:
        from .source_self_effect_templates import source_declaration_sequence
        return source_declaration_sequence(text, card_name=card_name, compile_effect=compose) or compiled
    return compiled


def reviewed_effect_template_composition(
    text: str,
    *,
    source_name: str,
    compile_atomic: EffectCompiler,
    compile_fixed: EffectCompiler,
    cast_x_available: bool = False,
    forbid_public_x: bool = False,
    allow_declarations: bool = True,
    allow_conditions: bool = True,
) -> CompiledEffectTemplate:
    """Preserve owned linked instructions before generic clause composition."""
    global _LAZY_IMPORTS_REVIEWED_EFFECT_TEMPLATE_COMPOSITION
    if _LAZY_IMPORTS_REVIEWED_EFFECT_TEMPLATE_COMPOSITION is None:
        from . import (
            mill_templates as _mill_templates,
            optional_target_result_templates as _optional_target_result_templates,
        )
        from .permanent_resolution_choices import permanent_resolution_choice_template
        from .library_search_templates import spent_colors_library_cast_template
        from .proliferate_templates import counter_snapshot_proliferate_template
        from .tempt_draw_token_templates import tempt_draw_token_template, upkeep_treasure_offer_template
        from .graveyard_exile_branch_templates import graveyard_exile_branch_template
        from .graveyard_exile_token_templates import graveyard_exile_token_template
        from .graveyard_exile_type_outcome_templates import graveyard_exile_type_outcome_template
        from .cast_spell_suspend_templates import draw_then_self_suspend_template
        from .current_life_effect_amounts import current_life_effect_amount_template
        from .turn_life_loss_recovery import turn_life_loss_recovery_template
        from .per_player_query_life import per_player_query_life_template
        from .hand_library_redraw_templates import metalcraft_redraw_damage_template
        from .per_player_query_damage import per_player_query_damage_template
        from .per_player_life_damage import per_player_life_damage_template
        from .target_player_query_amounts import target_player_query_amount_template
        from .paid_alternative_cast_results import paid_alternative_spell_result_template
        from .colored_hand_reveal_templates import colored_hand_reveal_template
        from .named_search_templates import named_zone_search_sequence_template
        from .reanimation_allocation_templates import reanimation_allocation_template
        from .creature_control_draw_wipe import creature_control_draw_wipe_template
        from .target_artifact_animation import reviewed_target_artifact_animation
        from ..rules.vehicle_dwarf_equipment import compiled_result as vehicle_dwarf_equipment_result
        from ..rules.paid_vehicle_equipment_search import compiled_search as paid_equipment_search_result
        from ..rules.linked_power_toughness_exile import compiled_result as linked_characteristic_exile_result
        _LAZY_IMPORTS_REVIEWED_EFFECT_TEMPLATE_COMPOSITION = (permanent_resolution_choice_template, _mill_templates, spent_colors_library_cast_template, counter_snapshot_proliferate_template, tempt_draw_token_template, upkeep_treasure_offer_template, graveyard_exile_branch_template, graveyard_exile_token_template, graveyard_exile_type_outcome_template, draw_then_self_suspend_template, current_life_effect_amount_template, turn_life_loss_recovery_template, per_player_query_life_template, metalcraft_redraw_damage_template, per_player_query_damage_template, per_player_life_damage_template, target_player_query_amount_template, paid_alternative_spell_result_template, colored_hand_reveal_template, named_zone_search_sequence_template, _optional_target_result_templates, reanimation_allocation_template, creature_control_draw_wipe_template, reviewed_target_artifact_animation, vehicle_dwarf_equipment_result, paid_equipment_search_result, linked_characteristic_exile_result)
    (permanent_resolution_choice_template, _mill_templates, spent_colors_library_cast_template, counter_snapshot_proliferate_template, tempt_draw_token_template, upkeep_treasure_offer_template, graveyard_exile_branch_template, graveyard_exile_token_template, graveyard_exile_type_outcome_template, draw_then_self_suspend_template, current_life_effect_amount_template, turn_life_loss_recovery_template, per_player_query_life_template, metalcraft_redraw_damage_template, per_player_query_damage_template, per_player_life_damage_template, target_player_query_amount_template, paid_alternative_spell_result_template, colored_hand_reveal_template, named_zone_search_sequence_template, _optional_target_result_templates, reanimation_allocation_template, creature_control_draw_wipe_template, reviewed_target_artifact_animation, vehicle_dwarf_equipment_result, paid_equipment_search_result, linked_characteristic_exile_result) = _LAZY_IMPORTS_REVIEWED_EFFECT_TEMPLATE_COMPOSITION
    # Access patched functions via module refs so unittest.mock.patch stays live.
    committed_mill_card_template = _mill_templates.committed_mill_card_template
    optional_target_result_template = _optional_target_result_templates.optional_target_result_template

    if paid_colors_search := spent_colors_library_cast_template(text):
        return paid_colors_search


    if snapshot := counter_snapshot_proliferate_template(text):
        return snapshot
    if " ".join(text.casefold().replace("\u2019", "'").split()) == (
        "return up to two target creatures to their owners' hands. scry 1. the ring tempts you."
    ):
        from ..ring_model import RING_MECHANIC, RING_TEMPTATION_OPERATION

        return (
            "bounce-up-to-two-scry-ring-v1",
            (
                {"op": "return_permanent_targets_to_owner_hand", "cards": "$targets", "maximum_targets": 2},
                {"op": "scry", "player": "$controller", "count": 1},
                {"op": RING_TEMPTATION_OPERATION, "player": "$controller"},
            ),
            {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "up_to": 2},
            ("return-to-owner-hand", "cr-115-targets", "fixed-homogeneous-target-set", "scry", RING_MECHANIC,
             "fixed-effect-clause-sequence"),
        )
    if " ".join(text.casefold().split()) in {
        "transform this land, then untap it.",
        "transform this creature, then untap it.",
        "transform this artifact, then untap it.",
        "transform this permanent, then untap it.",
    }:
        from .self_transform_templates import SELF_TRANSFORM_MECHANIC, _source_transform_effect

        return (
            "transform-source-then-untap-v1",
            (_source_transform_effect(), {"op": "untap", "card": "$source.zone_object"}),
            None,
            (SELF_TRANSFORM_MECHANIC, "cr-701-transform", "tap-and-untap", "fixed-effect-clause-sequence"),
        )
    from .tempt_draw_token_templates import tempt_draw_token_template, upkeep_treasure_offer_template

    if tempting := tempt_draw_token_template(text) or upkeep_treasure_offer_template(text):
        return tempting
    if chosen_permanent := permanent_resolution_choice_template(text):
        return chosen_permanent
    if committed_mill := committed_mill_card_template(text):
        return committed_mill
    if cast_x_available and text.casefold().startswith("each player mills x cards."):
        from .mill_templates import committed_milled_creature_token_template
        if milled := committed_milled_creature_token_template(text):
            return milled


    owned_exile = (graveyard_exile_branch_template(text, source_name=source_name) or graveyard_exile_token_template(text)
        or graveyard_exile_type_outcome_template(text))
    if owned_exile is not None:
        return owned_exile

    if self_suspend := draw_then_self_suspend_template(text, source_name=source_name):
        return self_suspend
    current_life=current_life_effect_amount_template(text,source_name=source_name,compile_fixed=compile_atomic)
    if current_life is not None:return current_life
    recovery=turn_life_loss_recovery_template(text,compile_fixed=compile_atomic)
    if recovery is not None:return recovery
    per_player_loss=per_player_query_life_template(text,compile_fixed=compile_atomic,source_name=source_name)
    if per_player_loss is not None:return per_player_loss

    if redraw_damage := metalcraft_redraw_damage_template(text, source_name=source_name):
        return redraw_damage
    per_player_damage=per_player_query_damage_template(text,compile_fixed=compile_atomic,source_name=source_name)
    if per_player_damage is not None:return per_player_damage
    life_damage=per_player_life_damage_template(text,compile_fixed=compile_atomic,source_name=source_name)
    if life_damage is not None:return life_damage
    target_query=target_player_query_amount_template(text,compile_fixed=compile_atomic,source_name=source_name)
    if target_query is not None:return target_query
    paid_alternative=paid_alternative_spell_result_template(text,compile_component=compile_fixed)
    if paid_alternative is not None:return paid_alternative
    colored_reveal=colored_hand_reveal_template(text,compile_fixed=compile_atomic)
    if colored_reveal is not None:return colored_reveal
    context = dict(source_name=source_name, compile_atomic=compile_atomic, compile_fixed=compile_fixed,
        cast_x_available=cast_x_available, forbid_public_x=forbid_public_x,
        allow_declarations=allow_declarations, allow_conditions=allow_conditions)
    optional_target = optional_target_result_template(text,
        compile_mandatory=partial(reviewed_effect_template_composition, **context))
    if optional_target is not None:return optional_target.compiled()
    named = named_zone_search_sequence_template(text,
        compile_prefix=partial(reviewed_effect_template_composition, **context))


    return (named or reanimation_allocation_template(text) or creature_control_draw_wipe_template(text)
            or reviewed_target_artifact_animation(text) or vehicle_dwarf_equipment_result(text)
            or paid_equipment_search_result(text) or linked_characteristic_exile_result(text)
              or _reviewed_effect_template_composition(text, **context))


def _has_committed_followup(text):
    return (
        "destroyed this way" in text or "died this way" in text or "dies this way" in text or "exiled this way" in text
        or text.startswith("destroy all creatures, then return a creature card put into a graveyard this way ")
        or "permanent put into a graveyard this way, its controller creates" in text
        or "the controller of each of those artifacts gains life" in text
        or "if that land was nonbasic, untap this creature" in text
        or text.startswith("exile all attacking creatures target player controls.")
        or text.startswith("exile up to one target non-salamander creature.")
        or text.startswith("exile up to one target creature card from an opponent")
    )


def _destruction_and_followup_composition(
    text: str,
    *,
    folded: str,
    source_name: str,
    compile_atomic: EffectCompiler,
    compile_fixed: EffectCompiler,
    cast_x_available: bool,
    forbid_public_x: bool,
    allow_declarations: bool,
    allow_conditions: bool,
) -> CompiledEffectTemplate | None:
    if folded.startswith("return target nonland permanent"):
        from ..native_rules import native

        if native.DestructionCompiler.return_controlled_permanent_draw_text(text):
            from ..rules.return_controlled_draw import return_controlled_draw_effect, return_controlled_draw_schema

            return (
                "return-controlled-nonland-draw-v1", (return_controlled_draw_effect(),),
                return_controlled_draw_schema(), ("return-to-owner-hand", "cr-115-targets", "cr-121-drawing-a-card"),
            )
    compile_literal = partial(
        reviewed_effect_template_composition, source_name=source_name,
        compile_atomic=compile_atomic, compile_fixed=compile_fixed, cast_x_available=cast_x_available,
        forbid_public_x=forbid_public_x, allow_declarations=allow_declarations, allow_conditions=allow_conditions,
    )
    if 'would die this turn, exile it instead.' in folded:
        from .damage_death_exile_templates import damage_death_exile_template

        if death_exile := damage_death_exile_template(text, compile_body=compile_literal):
            return death_exile
    if "the top card" in folded:
        from .revealed_library_top_templates import public_top_reveal_template

        if public_top_reveal := public_top_reveal_template(text, folded=folded, compile_literal=compile_atomic):
            return public_top_reveal
    if "if that land was nonbasic," in folded and "damage to the land" in folded:
        from .destruction_followup_templates import _destroy_nonbasic_land_damage

        if land_dmg := _destroy_nonbasic_land_damage(text, compile_literal=compile_literal, source_name=source_name):
            return land_dmg
    if "if another creature died this turn, draw a card" in folded:
        from .destruction_followup_templates import _destroy_other_died_draw

        if other_died := _destroy_other_died_draw(text, compile_literal=compile_literal):
            return other_died
    if "if that creature was " in folded and "gain life equal to its toughness" in folded:
        from .destruction_followup_templates import _destroy_subtype_toughness_life

        if subtype_life := _destroy_subtype_toughness_life(text, compile_literal=compile_literal):
            return subtype_life
    if "if that creature is " in folded and ", exile it instead" in folded:
        from .destruction_followup_templates import _destroy_subtype_exile

        if subtype_exile := _destroy_subtype_exile(text, compile_literal=compile_literal):
            return subtype_exile
    if "destroy all equipment attached to that creature" in folded and "damage to target creature" in folded:
        from .destruction_followup_templates import _damage_target_creature_destroy_equipment

        if equip_destroy := _damage_target_creature_destroy_equipment(text, compile_literal=compile_literal, source_name=source_name):
            return equip_destroy
    if _has_committed_followup(folded):
        from .destruction_followup_templates import destruction_followup_template
        from .public_exile_followup_templates import public_exile_followup_template
        from .targeted_exile_token_templates import targeted_exile_token_template

        committed_followup = (
            destruction_followup_template(text, compile_literal=compile_literal, source_name=source_name)
            or public_exile_followup_template(
                text, compile_literal=compile_literal, source_name=source_name, source_is_permanent=True,
            )
            or targeted_exile_token_template(text, compile_literal=compile_literal, cast_x_available=cast_x_available)
        )
        if committed_followup is not None:
            return committed_followup
    if "toughness" in folded and "exile target creature" in folded:
        from ..rules.exile_unless_subtype_life import exile_unless_subtype_life_template

        if exile_life := exile_unless_subtype_life_template(text):
            return exile_life
    if "draw a card" in folded and "from your graveyard to your hand" in folded:
        from ..rules.graveyard_return_subtype_draw import graveyard_return_subtype_draw_template

        if gy_draw := graveyard_return_subtype_draw_template(text):
            return gy_draw
    if "creates a junk token" in folded and "destroy up to one target legendary permanent" in folded:
        from .destruction_followup_templates import _optional_legendary_junk_token

        if junk := _optional_legendary_junk_token(text):
            return junk
    from .dual_opponent_offering_templates import dual_opponent_offering_template
    from .corrupted_opponent_check_templates import corrupted_opponent_check_template
    from .modal_command_leaves_templates import (
        mill_then_return_graveyard_card_template,
        noncreature_nonland_destroy_template,
        power_damage_then_sacrifice_template,
    )
    if leaf := (
        dual_opponent_offering_template(text)
        or corrupted_opponent_check_template(text, source_is_permanent=False)
        or mill_then_return_graveyard_card_template(text)
        or noncreature_nonland_destroy_template(text)
        or power_damage_then_sacrifice_template(text, card_name=source_name)
    ):
        return leaf
    return None


def _conditional_effect_composition(
    text: str,
    *,
    source_name: str,
    compile_atomic: EffectCompiler,
    compile_fixed: EffectCompiler,
    cast_x_available: bool,
    forbid_public_x: bool,
) -> CompiledEffectTemplate | None:
    compile_component = lambda body: reviewed_effect_template_composition(
        body, source_name=source_name, compile_atomic=compile_atomic, compile_fixed=compile_fixed,
        cast_x_available=cast_x_available, forbid_public_x=forbid_public_x, allow_conditions=False,
    )
    from .paid_mana_resolution_templates import paid_mana_resolution_template
    if (paid := paid_mana_resolution_template(text, source_name=source_name, compile_component=compile_component)) is not None:
        return paid
    from .kicked_spell_conditions import kicked_spell_condition_template
    if (kicked := kicked_spell_condition_template(text, source_name=source_name, compile_component=compile_component)) is not None:
        return kicked
    from ..rules.foretold_spell_conditions import foretold_spell_condition_template
    if (foretold := foretold_spell_condition_template(text, compile_component=compile_component)) is not None:
        return foretold
    if (conditional := resolution_condition_template(text, source_name=source_name, compile_component=compile_component)) is not None:
        return conditional
    from .sequential_public_conditions import sequential_public_condition_template
    return sequential_public_condition_template(text, source_name=source_name, compile_component=compile_component)


def _reviewed_effect_template_composition(
    text: str,
    *,
    source_name: str,
    compile_atomic: EffectCompiler,
    compile_fixed: EffectCompiler,
    cast_x_available: bool = False,
    forbid_public_x: bool = False,
    allow_declarations: bool = True,
    allow_conditions: bool = True,
) -> CompiledEffectTemplate:
    """Compile one reviewed effect or a closed composition of those effects."""

    from .face_up_effect_templates import targeted_face_up_template
    face_up = targeted_face_up_template(text)
    if face_up is not None:
        return face_up
    from .fixed_stack_spell_copy import fixed_stack_spell_copy_template
    spell_copy = fixed_stack_spell_copy_template(text)
    if spell_copy is not None:
        return spell_copy
    atomic = compile_atomic(text)
    if atomic[0] is not None:
        return atomic
    folded = text.casefold()
    followup = _destruction_and_followup_composition(
        text, folded=folded, source_name=source_name, compile_atomic=compile_atomic,
        compile_fixed=compile_fixed, cast_x_available=cast_x_available,
        forbid_public_x=forbid_public_x, allow_declarations=allow_declarations,
        allow_conditions=allow_conditions,
    )
    if followup is not None:
        return followup
    from .source_counter_quantity_sequences import source_counter_quantity_sequence
    if (source_quantity := source_counter_quantity_sequence(text, card_name=source_name, compile_fixed=compile_fixed)) is not None:
        return source_quantity
    from .target_player_sequences import fixed_target_player_sequence_template
    if (player_sequence := fixed_target_player_sequence_template(text)) is not None:
        return player_sequence
    from .target_set_result_sequences import target_set_result_sequence_template
    if (shared_set := target_set_result_sequence_template(text, compile_independent=compile_atomic)) is not None:
        return shared_set
    from .prepared_creature_power_damage import prepared_creature_power_damage_template
    if (prepared_damage := prepared_creature_power_damage_template(text, source_name=source_name, compile_atomic=compile_atomic)) is not None:
        return prepared_damage
    from .quantified_counter_targets import quantified_counter_target_template
    if (counters := quantified_counter_target_template(text)) is not None:
        return counters
    from .target_characteristic_sets import target_characteristic_set_template
    if (targeted_set := target_characteristic_set_template(text)) is not None:
        return targeted_set
    from .any_number_target_sets import any_number_player_result_template, any_number_target_set_template
    if (any_number := any_number_player_result_template(text, compile_independent=compile_atomic) or any_number_target_set_template(text)) is not None:
        return any_number
    if allow_conditions:
        conditional = _conditional_effect_composition(
            text, source_name=source_name, compile_atomic=compile_atomic,
            compile_fixed=compile_fixed, cast_x_available=cast_x_available,
            forbid_public_x=forbid_public_x,
        )
        if conditional is not None:
            return conditional
    query_amount = public_query_effect_amount_template(
        text, source_name=source_name, compile_fixed=compile_fixed,
    )
    if query_amount is not None:
        return query_amount
    return _compile_declared_and_fixed_effects(allow_declarations, atomic, cast_x_available, compile_atomic, compile_fixed, forbid_public_x, source_name, text)


def _compile_declared_and_fixed_effects(allow_declarations, atomic, cast_x_available, compile_atomic, compile_fixed, forbid_public_x, source_name, text):
    def compile_fixed_amount(body):
        return reviewed_effect_template_composition(
            body, source_name=source_name, compile_atomic=compile_atomic,
            compile_fixed=compile_fixed, allow_declarations=False,
        )

    if allow_declarations:
        scalar = scalar_effect_amount_template(
            text, source_name=source_name, compile_fixed=compile_fixed_amount,
        )
        if scalar is not None:
            return scalar
        compile_amount = partial(
            declared_effect_amount_template, source_name=source_name,
            cast_x_available=cast_x_available, forbid_public_x=forbid_public_x,
            compile_fixed=compile_fixed_amount,
        )
        declared = compile_amount(text)
        if declared is not None:
            return declared
    query_counters = ordered_quantity_sequence_template(text, source_name=source_name, compile_atomic=compile_atomic, compile_fixed=compile_fixed)
    if query_counters is not None:return query_counters
    from .announced_target_sets import announced_target_clause_compiler

    def compile_shared_amount_clause(body):
        return compile_amount(body) or compile_fixed_amount(body)

    sequence = fixed_effect_clause_sequence_template(
        normalized_blight_sequence(text),
        source_name=source_name,
        compile_amount_clause=compile_shared_amount_clause if allow_declarations else None,
        compile_clause=announced_target_clause_compiler(
            compile_atomic, compile_amount=compile_amount if allow_declarations else None,
        ) if cast_x_available else compile_atomic,
    )
    if sequence is not None:
        return sequence.compiled()
    bound = bound_effect_program_template(text, compile_component=compile_atomic, source_name=source_name)
    if bound is not None:
        return bound.compiled()
    program = closed_effect_program_template(
        text,
        compile_component=compile_atomic,
    )
    if program is not None:return program.compiled()
    from .multisentence_effect_components import multisentence_effect_program
    return multisentence_effect_program(text, compile_component=compile_atomic) or atomic
