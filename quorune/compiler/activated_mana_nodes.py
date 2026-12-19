from __future__ import annotations

from ..rules.announced_mana_value_target import has_activation_mana_value_target

"""Closed Oracle-IR lowering for fixed-output activated mana abilities."""

from dataclasses import replace
from . import regex_working_set as re
from typing import Any, Callable, Mapping, Sequence

from ..activation_usage import ActivationLimit
from ..activation_condition_model import (
    PublicActivationTiming, public_activation_capabilities,
)
from ..activation_restriction_composition import activation_restriction_from_effect
from ..native_rules import native
from ..combat_removal import COMBAT_REMOVAL_OPERATION
from ..graveyard_exile_token_model import GRAVEYARD_EXILE_TOKEN_OPERATION
from ..abilities import (
    ActivatedAbility,
)
from ..color_set_mana_abilities import (
    COMMANDER_IDENTITY_MANA_CAPABILITY,
    color_set_mana_handler_descriptor,
    compile_color_set_activated_mana_ability,
)
from ..fixed_mana_abilities import (
    FIXED_MANA_HANDLER_CAPABILITIES,
    HAND_EXILE_MANA_CAPABILITY,
    LUCK_COUNTER_MANA_CAPABILITY,
    PAID_DISTINCT_PLANESWALKER_MANA_CAPABILITY,
    compile_fixed_activated_mana_ability,
    fixed_mana_handler_descriptor,
    supports_paid_distinct_planeswalker_mana,
)
from ..mana_spend_rules import decode_mana_spend_rule
from ..effect_contracts import REANIMATE_OPERATION
from ..fixed_top_exile import FIXED_TOP_EXILE_OPERATION
from ..preparation_model import PREPARATION_RESULT_OPERATION
from ..creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_MECHANIC,
    CREATURE_POWER_DAMAGE_OPERATION,
)
from ..graveyard_recycling_model import uses_source_graveyard_recycling
from ..intrinsic_basic_land_mana import (
    INTRINSIC_BASIC_LAND_MANA_CAPABILITY,
    expected_intrinsic_basic_land_mana_reminder,
)
from ..rules.capabilities import CapabilityRegistry
from ..target_cardinality import SELECTED_PLAYER_RESULT_MECHANIC
from ..self_zone_move import (
    compile_self_zone_move,
    self_zone_move_handler_descriptor,
)
from .activated_costs import (
    activated_ability_cost,
    activated_ability_cost_capabilities,
    parse_compiled_activation_line,
)
from .activated_zone_change_costs import fixed_activated_zone_change_cost
from .activated_tap_costs import fixed_activated_tap_cost
from .activation_mana_costs import fixed_complex_activation_mana_cost
from .announced_damage_templates import fixed_announced_damage_template
from .power_up_templates import fixed_power_up_ability
from .dependency_gate import (
    DependencyGate,
    dependency_gate,
    explicit_capabilities_gate,
)
from .whole_hand_discard_templates import ordered_opponents_whole_hand_discard_template
from .creature_power_damage_templates import (
    fixed_creature_power_damage_effect_template,
)
from .damage_templates import activated_source_damage_effect_template
from .self_transform_templates import fixed_self_transform_effect_template
from .ir_model import (
    append_residual,
    OracleNode,
    OracleResidual,
    SourceSpan,
)
from .modal_templates import FIXED_NONREPEATING_MODAL_MECHANIC
from . import temporary_declaration_templates as declaration_templates
from .public_quantity_mana_nodes import public_quantity_activated_mana_node


def _reminder_only(line: str) -> bool:
    text = line.strip()
    return text.startswith("(") and text.endswith(")")


def fixed_activated_mana_node(
    ability: Any,
    node_id: str,
    line: str,
    span: SourceSpan,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    *,
    source_name: str = "",
) -> tuple[Any, OracleNode | None]:
    ability = replace(
        ability,
        ability_id=f"ab{span.line}",
        line_index=span.line - 1,
    )
    if _reminder_only(line):
        return ability, None
    from .exile_creature_value_mana import selected_exile_mana_node

    if result := selected_exile_mana_node(ability, node_id, line, span, capability_registry, capability_profile, residuals):
        return result
    from .token_tap_mana_nodes import token_tap_mana_node
    from .activated_counter_costs import storage_node
    if storage := storage_node(ability, node_id, line, span, capability_registry, capability_profile, residuals):
        return storage
    from ..rules.paid_x_combination_mana import compile_node as paid_x_combination_node
    if paid_x := paid_x_combination_node(ability, node_id, line, span, capability_registry, capability_profile, residuals):
        return paid_x
    custom=token_tap_mana_node(ability,node_id,line,span,capability_registry,capability_profile,residuals)
    if custom is not None:return custom
    spec = compile_fixed_activated_mana_ability(ability, source_name=source_name)
    if spec is None:
        from .land_mana_potential_nodes import land_potential_mana_node

        land_potential = land_potential_mana_node(
            ability, node_id, line, span, capability_registry, capability_profile, residuals,
        )
        if land_potential is not None:
            return ability, land_potential
        return public_quantity_activated_mana_node(
            ability, node_id, line, span, capability_registry,
            capability_profile, residuals, source_name=source_name,
        )
    from ..fixed_mana_results import DISCARD_HAND_MANA_SOURCE, EXERT_MANA_SOURCE

    if spec.result is not None and spec.result.kind in {DISCARD_HAND_MANA_SOURCE, EXERT_MANA_SOURCE}:
        ability = spec.to_activated_ability()
    capabilities = list(FIXED_MANA_HANDLER_CAPABILITIES)
    from ..rules.class_level_restricted_mana import RESTRICTION as CLASS_LEVEL_RESTRICTION,CAPABILITY as CLASS_LEVEL_MANA_CAPABILITY
    if ability.mana_spend_restriction==CLASS_LEVEL_RESTRICTION:capabilities.append(CLASS_LEVEL_MANA_CAPABILITY)
    if spec.exile_source_from_hand:
        capabilities.append(HAND_EXILE_MANA_CAPABILITY)
    if spec.luck_counter_color_choice:
        capabilities.append(LUCK_COUNTER_MANA_CAPABILITY)
    if supports_paid_distinct_planeswalker_mana(spec.to_activated_ability()):
        capabilities.append(PAID_DISTINCT_PLANESWALKER_MANA_CAPABILITY)
    spend_rule = decode_mana_spend_rule(spec.spend_restriction)
    if spend_rule is not None:
        capabilities.extend(spend_rule.capability_dependencies)
    from ..rules.forage_mana import CAPABILITY as FORAGE_MANA_CAPABILITY, has_forage_mana_choice

    if has_forage_mana_choice(spec):
        capabilities.append(FORAGE_MANA_CAPABILITY)
    elif spec.choices:
        capabilities.extend(('activation.selected_zone_change.fixed','activation.selected_tap.fixed'))
    if spec.result is not None:
        capabilities.extend(spec.result.capability_dependencies)
    if ability.activation_limit is ActivationLimit.EXHAUST_ONCE:
        capabilities.append("activation.exhaust.once_per_object")
    capabilities.extend(activated_ability_cost_capabilities(ability))
    capabilities = list(dict.fromkeys(capabilities))
    gate = explicit_capabilities_gate(
        capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=line,
                span=span,
                reason=(
                    "fixed-output activated mana ability lacks a trusted "
                    "capability closure"
                ),
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    return ability, OracleNode(
        node_id=node_id,
        kind="mana_ability",
        text=line,
        span=span,
        active_zone=ability.zones[0],
        event="activate",
        lowerable=True,
        exact=not gate.blockers,
        template_id=(
            "activated-mana-hand-exile-source-v6" if spec.exile_source_from_hand else
            'activated-mana-luck-counter-color-v5' if spec.luck_counter_color_choice else
            'activated-mana-fixed-result-v2' if spec.result is not None else (
            "activated-mana-restricted-fixed-output-v1"
            if spec.spend_restriction is not None
            else "activated-mana-fixed-output-v1")
        ),
        cost=activated_ability_cost(ability),
        handlers=(fixed_mana_handler_descriptor(spec),),
        mechanics=(('mana-source-counter-depletion',) if spec.result is not None and spec.result.schema_version == 2 else ()) + (
            ("exhaust",)
            if ability.activation_limit is ActivationLimit.EXHAUST_ONCE
            else ()
        ),
        residual_ids=residual_ids,
        capability_dependencies=gate.capabilities,
        capability_closure=(
            gate.closure.reachable if gate.closure is not None else ()
        ),
        capability_profile=(
            gate.closure.profile if gate.closure is not None else None
        ),
        capability_fingerprint=(
            gate.closure.fingerprint if gate.closure is not None else None
        ),
    )


def color_set_activated_mana_node(
    ability: Any,
    node_id: str,
    line: str,
    span: SourceSpan,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode | None:
    if _reminder_only(line):
        return None
    spec = compile_color_set_activated_mana_ability(ability)
    if spec is None:
        return None
    capabilities = ["mana.activated.color_set"]
    if spec.uses_commander_identity:
        capabilities.append(COMMANDER_IDENTITY_MANA_CAPABILITY)
    if spec.commander_type_scry:
        from ..mana_spend_rules import COMMANDER_TYPE_SCRY_CAPABILITY

        capabilities.append(COMMANDER_TYPE_SCRY_CAPABILITY)
    elif spec.commander_spend_scry:
        from ..mana_spend_rules import COMMANDER_SPEND_SCRY_CAPABILITY

        capabilities.append(COMMANDER_SPEND_SCRY_CAPABILITY)
    elif spec.commander_entry_counters:
        from ..mana_spend_rules import COMMANDER_ENTRY_COUNTER_MANA_CAPABILITY

        capabilities.append(COMMANDER_ENTRY_COUNTER_MANA_CAPABILITY)
    if ability.activation_limit is ActivationLimit.EXHAUST_ONCE:
        capabilities.append("activation.exhaust.once_per_object")
    capabilities.extend(activated_ability_cost_capabilities(ability))
    capabilities = list(dict.fromkeys(capabilities))
    gate = explicit_capabilities_gate(
        capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=line,
                span=span,
                reason=(
                    "color-set activated mana ability lacks a trusted "
                    "capability closure"
                ),
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    return OracleNode(
        node_id=node_id,
        kind="mana_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="activate",
        lowerable=True,
        exact=not gate.blockers,
        template_id="activated-mana-color-set-v1",
        cost=activated_ability_cost(ability),
        handlers=(color_set_mana_handler_descriptor(spec),),
        mechanics=(
            ("exhaust",)
            if ability.activation_limit is ActivationLimit.EXHAUST_ONCE
            else ()
        ),
        residual_ids=residual_ids,
        capability_dependencies=gate.capabilities,
        capability_closure=(
            gate.closure.reachable if gate.closure is not None else ()
        ),
        capability_profile=(
            gate.closure.profile if gate.closure is not None else None
        ),
        capability_fingerprint=(
            gate.closure.fingerprint if gate.closure is not None else None
        ),
    )


def unresolved_activated_mana_residual(
    ability: Any,
    span: SourceSpan,
    residuals: list[OracleResidual],
    *,
    source_line: str | None = None,
) -> str:
    reminder_only = _reminder_only(str(source_line or ability.oracle_line))
    return append_residual(
        residuals,
        kind="mana_ability",
        text=ability.effect_text,
        span=span,
        reason=(
            "parenthesized mana reminder text requires the separate intrinsic "
            "basic-land-type ability owner"
            if reminder_only
            else "activated mana ability is outside the typed fixed-output grammar"
        ),
        blockers=(
            *(
                ("intrinsic basic-land-type mana capability",)
                if reminder_only
                else ()
            ),
            "dynamic or conditional mana output",
            "restricted mana or effect-clause side effects",
            "unrepresented activation-cost variant",
        ),
    )


def _activated_effect_residuals(
    *,
    ability: Any,
    template: str | None,
    line: str,
    span: SourceSpan,
    residuals: list[OracleResidual],
    target_schema=None,
) -> list[str]:
    residual_ids: list[str] = []
    from ..activation_target_values import TargetActivationReduction
    from ..rules.activation.targeted_costs import single_creature_target_price_plan
    if isinstance(ability.ability_local_mana_reduction, TargetActivationReduction):
        try:single_creature_target_price_plan(target_schema)
        except ValueError as exc:
            residual_ids.append(append_residual(residuals, kind='cost', text=line, span=span,
                reason=str(exc), blockers=('one required creature target for ability-local price',)))
    if not ability.compiled_cost:
        residual_ids.append(
            append_residual(
                residuals,
                kind="cost",
                text=ability.cost_text,
                span=span,
                reason="mandatory activated cost is not compiled",
                blockers=(
                    "complete alternate/additional-cost grammar",
                    "restricted payment predicates",
                ),
            )
        )
    if template is None and not ability.mana_ability:
        residual_ids.append(
            append_residual(
                residuals,
                kind="effect",
                text=ability.effect_text,
                span=span,
                reason="activated effect has no exact generic template",
            )
        )
    if ability.mana_ability:
        residual_ids.append(
            unresolved_activated_mana_residual(
                ability, span, residuals, source_line=line
            )
        )
    return residual_ids


_CAPABILITY_SHAPED_EFFECT_OPERATIONS = frozenset({
    "incubate",
    "resolve_stack_counter_followup",
    "discard_random_cards",
    "tempt_with_the_ring",
    "lose_game",
    "earthbend_land",
    "move_fixed_counter",
    "choose_target_player_graveyard_exile",
    "schedule_controller_next_draw_replacement",
    "exile_public_graveyard_card_result",
    GRAVEYARD_EXILE_TOKEN_OPERATION,
    "remove_chosen_counter",
    "place_chosen_counter",
    "choose_target_basic_land_type",
    "choose_creature_type",
    COMBAT_REMOVAL_OPERATION,
    "phase_out_permanent",
    "life_loss_then_gain_actual",
    'discover',
    FIXED_TOP_EXILE_OPERATION,
    'exile_until_nonland_then_cast',
    'exile_until_instant_or_sorcery',
    'reveal_until_library_selection',
    'choose_untap_lands',
    'order_library_top','shuffle_controller_library','inspect_target_library',
    'create_token_then_counters',
    'discard_hands_then_draw',
    'hand_library_redraw',
    'discard_draw_up_to',
    'set_day_night',
    'grant_next_spell_cost_reduction',
    'prohibit_casting_until_end_of_turn',
    'return_random_graveyard_cards',
    'recycle_graveyards_into_libraries',
    'look_random_hand_card',
    'grant_announced_unblockable_power2_eot',
    'damage_target_creature_and_controller_draw_x',
    'schedule_turn_opponent_graveyard_life_loss',
    'goad_target_draw_and_add_red',
    'roll_d4_treasures_and_pass_control_right',
    'target_creature_become_prepared',
    'create_multi_zone_artifact_token_copies',
    'exile_graveyard_card_for_ghost_vacuum',
    'return_ghost_vacuum_creatures_as_spirits',
    "copy_stack_item",
    'create_role_token',
    "gain_control",
    "gain_control_set",
    "exchange_permanent_control",
    "resolve_library_bottom_creature_result",
    "give_control",
    "give_control_set",
    "restore_owner_control",
    "choose_control_recipient",
    "amass",
    "apply_source_characteristics_until_end_of_turn",
    "copy_until_end_of_turn",
    "attach",
    "become_monarch",
    "bounce",
    "counter_stack_target",
    "counter_unless_pay",
    "create_damage_prevention_shield",
        "create_token",
        "create_token_batch",
        "create_distributed_tokens",
    "create_compiled_emblem",
    CREATURE_POWER_DAMAGE_OPERATION,
    "choose_damage_source",
    "choose_cards_apnap",
    "choose_option",
    "damage",
    "damage_fixed_set",
    "damage_each_opponent",
    "drain_each_opponent",
    "drain_opponent",
    "draw",
    "draw_each_player",
    "reveal_each_library_top",
    "draw_with_actions",
    "destroy",
    "destroy_all",
    "destroy_targets",
    "delayed_trigger",
    "exile_permanent",
    "exile_permanent_targets",
    "exile_public_graveyard_card",
    "exile_public_graveyard_targets",
    "extra_turn",
    "control_next_turn",
    "explore",
    "connive",
    "goad",
    "detain_permanents",
    "restrict_permanent_actions_until_next_turn",
    "grant_keyword_until_end_of_turn",
    "grant_next_spell_payment",
    "grant_cast_permission",
    "variable_library_selection",
    "grant_cast_cascade",
    "next_spell_uncounterable",
    "protect_stack_spell_from_counter",
    "grant_declaration_restriction_until_end_of_turn",
    "grant_opponent_block_control_this_turn",
    "offer_draw",
    "offer_optional_effect", "offer_optional_mana_payment",
    "proliferate",
    "time_travel",
    "populate",
    "regenerate",
    REANIMATE_OPERATION,
    PREPARATION_RESULT_OPERATION,
    "place_counters",
    "place_counter_batch",
    "place_counters_on_set",
    "place_counters_on_targets",
    "double_counters_on_targets",
    "double_counters_on_controller",
    "place_player_counters",
    "remove_counters",
    "remove_all_counters",
    "transform",
    'mana',
    "return_graveyard_card_to_owner_hand",
    "return_graveyard_targets_to_owner_hand",
    "return_permanent_targets_to_owner_hand",
    "fixed_self_counter_keyword_action",
    "fixed_bolster",
    "fixed_impulse_access",
    "fixed_library_selection",
    "reveal_controller_library_top_for_placement",
    "life",
    "set_life_total",
    "exchange_life_and_source_characteristic",
    "exchange_two_life_totals",
    "lose_life",
    "lose_life_each_opponent",
    "mill",
    "move_public_zone_set",
    "put_card_from_hand", "put_cards_from_hand", "move",
    "modify_all_matching_permanents_until_end_of_turn",
    "modify_stats_until_end_of_turn",
    "scry", "set_public_tap_state",
    "search",
    "surveil",
    "self_zone_move",
    "shuffle_into_library",
    "tap",
    "tap_targets",
    "untap",
    "untap_targets",
    "prohibit_next_untap",
})


_PREVENTION_EFFECT_OPERATIONS = frozenset({
    "choose_damage_source", "create_damage_prevention_shield", "life",
})


def _selected_graveyard_mill_activation_capabilities(effects, cost_schema):
    if len(effects) != 1 or cost_schema.get("activation_limit") != ActivationLimit.EXHAUST_ONCE.value:
        return ()
    from ..selected_graveyard_mill_count import SELECTED_GRAVEYARD_MILL_KIND

    effect, = effects
    count = effect.get("count")
    if (effect.get("op") == "mill" and effect.get("players") == "$targets"
            and isinstance(count, Mapping) and count.get("kind") == SELECTED_GRAVEYARD_MILL_KIND):
        return ("activation.exhaust.once_per_object",)
    return ()


def _targeted_activation_result_gate(
    *, effects, target_schema, mechanics, active_zone, cost_schema, capability_registry, capability_profile,
):
    from ..rules.matching_discard_counter import (
        CAPABILITY as MATCHING_DISCARD_CAPABILITY, MECHANIC as MATCHING_DISCARD_MECHANIC, activation_dependencies,
    )

    if MATCHING_DISCARD_MECHANIC in mechanics:
        required = activation_dependencies(effects, target_schema, active_zone, cost_schema)
        if not required:
            return DependencyGate(blockers=(f"capability:{MATCHING_DISCARD_CAPABILITY}",))
        return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
    from ..rules.repeated_apnap_payment import (
        TARGETED_MIXED_CAPABILITY, TARGETED_MIXED_MECHANIC, targeted_mixed_payment_node_capabilities,
    )

    if TARGETED_MIXED_MECHANIC in mechanics:
        required = targeted_mixed_payment_node_capabilities(effects, target_schema, active_zone, cost_schema)
        if not required:
            return DependencyGate(blockers=(f"capability:{TARGETED_MIXED_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )
    from ..rules.tyvar_elf_loyalty import CAPABILITY as ELF_PLUS_CAP, MECHANIC as ELF_PLUS_MECHANIC, dependencies as elf_plus_dependencies
    if ELF_PLUS_MECHANIC in mechanics:
        required=elf_plus_dependencies(effects,target_schema,active_zone,cost_schema)
        if not required:return DependencyGate(blockers=(f"capability:{ELF_PLUS_CAP}",))
        return explicit_capabilities_gate(required,capability_registry=capability_registry,capability_profile=capability_profile)
    from ..rules.loyalty_attachment import (
        LOYALTY_ATTACHMENT_CAPABILITY, LOYALTY_ATTACHMENT_MECHANIC, loyalty_attachment_dependencies,
    )

    if LOYALTY_ATTACHMENT_MECHANIC in mechanics:
        required = loyalty_attachment_dependencies(
            effects=effects, target_schema=target_schema, active_zone=active_zone, cost_schema=cost_schema,
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{LOYALTY_ATTACHMENT_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )
    from ..rules.linked_death_exile_life import (
        DEATH_EXILE_RETURN_CAPABILITY, DEATH_EXILE_RETURN_MECHANIC, death_exile_return_node_capabilities,
    )

    if DEATH_EXILE_RETURN_MECHANIC in mechanics:
        required = death_exile_return_node_capabilities(effects, target_schema, cost_schema)
        if not required or active_zone != "battlefield":
            return DependencyGate(blockers=(f"capability:{DEATH_EXILE_RETURN_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )
    from ..rules.source_directed_redirect_shapes import source_directed_redirect_node_capabilities
    from ..rules.source_directed_redirect_model import SOURCE_DIRECTED_REDIRECT_CAPABILITY, is_source_directed_redirect


    from ..linked_exile_return_model import LINKED_FADING_EXILE_CAPABILITY
    from ..rules.linked_exile_return_shapes import linked_fading_activation_capabilities, uses_linked_fading_exile
    from ..temporary_graveyard_escape import TEMPORARY_ESCAPE_CAPABILITY, TEMPORARY_ESCAPE_OPERATION, targeted_escape_requirements
    from ..resolution_characteristic_model import NEXT_TURN_TARGET_LAND_ANIMATION_CAPABILITY
    from ..rules.resolution_characteristic_shapes import (
        is_next_turn_target_land_animation, next_turn_land_animation_activation_capabilities,
    )

    from ..rules.loyalty_land_animation import (
        CAPABILITY as LOYALTY_LAND_ANIMATION, loyalty_land_animation_capabilities, uses_loyalty_land_animation,
    )

    from ..rules.loyalty_creature_overwrite import (
        CAPABILITY as LOYALTY_CREATURE_OVERWRITE, loyalty_creature_overwrite_capabilities, uses_loyalty_creature_overwrite,
    )

    if any(uses_loyalty_creature_overwrite(effect) for effect in effects):
        required = loyalty_creature_overwrite_capabilities(effects, target_schema, active_zone, cost_schema)
        if not required:
            return DependencyGate(blockers=(f"capability:{LOYALTY_CREATURE_OVERWRITE}",))
        return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
    if any(uses_loyalty_land_animation(effect) for effect in effects):
        required = loyalty_land_animation_capabilities(effects, target_schema, active_zone, cost_schema)
        if not required:
            return DependencyGate(blockers=(f"capability:{LOYALTY_LAND_ANIMATION}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )
    if any(is_next_turn_target_land_animation(effect) for effect in effects):
        required = next_turn_land_animation_activation_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
            active_zone=active_zone, cost_schema=cost_schema,
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{NEXT_TURN_TARGET_LAND_ANIMATION_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )
    if effects and effects[0].get("op") == TEMPORARY_ESCAPE_OPERATION:
        required = targeted_escape_requirements(effects, target_schema, mechanics)
        if not required or active_zone != "battlefield":
            return DependencyGate(blockers=(f"capability:{TEMPORARY_ESCAPE_CAPABILITY}",))
        return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
    from ..rules.linked_creature_settlement import CAPABILITY as LINKED_CREATURE_CAPABILITY, FIELD, activation_capabilities

    if any(FIELD in effect for effect in effects):
        required = activation_capabilities(effects=effects, target_schema=target_schema,
                                           active_zone=active_zone, cost_schema=cost_schema)
        if not required:
            return DependencyGate(blockers=(f"capability:{LINKED_CREATURE_CAPABILITY}",))
        return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
    from ..linked_exile_return_model import OWNER_NEXT_END_STEP_CAPABILITY
    from ..rules.linked_exile_return_shapes import (
        linked_exile_return_node_capabilities, owner_next_end_step_activation_ok, uses_owner_next_end_step_return,
    )

    if any(uses_owner_next_end_step_return(effect) for effect in effects):
        if not owner_next_end_step_activation_ok(active_zone, cost_schema):
            return DependencyGate(blockers=(f"capability:{OWNER_NEXT_END_STEP_CAPABILITY}",))
        required = linked_exile_return_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{OWNER_NEXT_END_STEP_CAPABILITY}",))
        return explicit_capabilities_gate(
            (*required, "activation.loyalty.positive_counter_cost"),
            capability_registry=capability_registry, capability_profile=capability_profile,
        )
    if any(uses_linked_fading_exile(effect) for effect in effects):
        required = linked_fading_activation_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
            active_zone=active_zone, cost_schema=cost_schema,
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{LINKED_FADING_EXILE_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )

    if any(is_source_directed_redirect(effect) for effect in effects):
        required = source_directed_redirect_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
        if not required or active_zone != "battlefield" or effects[0]["optional"]:
            return DependencyGate(blockers=(f"capability:{SOURCE_DIRECTED_REDIRECT_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )
    return None


def _battlefield_activation_result_gate(effects, active_zone):
    """Reject these closed result families outside battlefield activations."""
    from ..control_exchange_model import PERMANENT_CONTROL_EXCHANGE_OPERATION
    from ..library_bottom_result_model import LIBRARY_BOTTOM_RESULT_OPERATION
    if active_zone != "battlefield":
        if any(effect.get("op") == PERMANENT_CONTROL_EXCHANGE_OPERATION for effect in effects):
            return DependencyGate(blockers=("permanent control exchange requires a battlefield source",))
        if any(effect.get("op") == LIBRARY_BOTTOM_RESULT_OPERATION for effect in effects):
            return DependencyGate(blockers=("library-bottom result requires a battlefield source",))

    from ..rules.characteristic_life_exchange import CHARACTERISTIC_LIFE_EXCHANGE_OPERATION
    from ..rules.temporary_self_copy import is_versioned_self_copy
    if active_zone != "battlefield" and any(effect.get("op") == CHARACTERISTIC_LIFE_EXCHANGE_OPERATION for effect in effects):
        return DependencyGate(blockers=("characteristic exchange requires a battlefield source",))
    if active_zone != "battlefield" and any(is_versioned_self_copy(effect) for effect in effects):
        return DependencyGate(blockers=("temporary self-copy requires a battlefield source",))
    return None


def _has_closed_activation_result_sequence(effects, mechanics) -> bool:
    """Recognize composition branches that require closed result evidence."""
    return (
        bool(
            {
                "fixed-target-effect-sequence",
                "fixed-source-effect-sequence",
                "fixed-controller-effect-sequence",
                "fixed-target-player-effect-sequence",
                "fixed-counter-controller-effect-sequence",
                "shared-target-set-result-sequence",
                SELECTED_PLAYER_RESULT_MECHANIC,
                "fixed-resolution-control",
                "fixed-token-mill-subtype-repeat",
                "fixed-effect-clause-sequence",
                "emblem-then-tapped-land-type-search",
                "fixed-draw-then-command-emblem",
                "fixed-extra-turn-after-current",
                "fixed-scheduled-turn-skip",
                "time-travel",
                "fixed-end-turn-exile-and-cleanup",
                "fixed-resolution-public-condition",
                "closed-effect-program", "fixed-target-hand-inspection", "temporary-target-interaction", "linked-exile-return",
                "temporary-source-keyword-choice",
                "temporary-source-protection-choice",
                "fixed-target-color-scope",
                "fixed-target-library-inspection",
                "shuffle-own-graveyard-targets",
                "opposing-graveyard-return-then-targeted-result",
                "self-graveyard-entry-followup",
                "damage-mixed-target-discard-sacrifice",
            }.intersection(mechanics)
        )
        or (
            CREATURE_POWER_DAMAGE_MECHANIC in mechanics
            and 1 <= len(effects) <= 2
            and any(
                effect.get("op") == CREATURE_POWER_DAMAGE_OPERATION
                for effect in effects
            )
        )
        or (
            len(effects) >= 1
            and all(
                str(effect.get("op") or "")
                in {
                    "grant_keyword_until_end_of_turn",
                    "modify_stats_until_end_of_turn",
                }
                for effect in effects
            )
            and {
                "cr-115-targets",
                "cr-611-continuous-effects",
            }.issubset(mechanics)
        )
    )


def _harness_dependency_gate(mechanics, effects, target_schema, active_zone, cost_schema, registry, profile):
    from ..permanent_designations import HARNESS_CAPABILITY, HARNESS_MECHANIC
    from ..rules.suspect_shapes import harness_activation_capabilities

    if HARNESS_MECHANIC in mechanics:
        required = harness_activation_capabilities(effects, target_schema, active_zone, cost_schema)
        if not required:
            return DependencyGate(blockers=(f"capability:{HARNESS_CAPABILITY}",))
        return explicit_capabilities_gate(required, capability_registry=registry,
                                          capability_profile=profile)
    return None


def _graveyard_activation_gate(effects, target_schema, cost_schema, active_zone, capability_registry, capability_profile):
    from ..rules.linked_graveyard_mana import is_count_producer, linked_graveyard_count_capabilities

    if any(is_count_producer(effect) for effect in effects):
        owned = linked_graveyard_count_capabilities(effects, target_schema, cost_schema)
        if not owned or active_zone != "battlefield":
            return DependencyGate(blockers=("linked graveyard exile requires its exact tap activation",))
        return explicit_capabilities_gate(owned, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
    from ..rules.announced_artifact_copy import (
        PAID_GRAVEYARD_COPY_DEPENDENCIES, PAID_GRAVEYARD_COPY_FIELD, paid_graveyard_copy_effect,
    )

    from ..rules import artifact_model_activation as model
    if any(model.FIELD in effect for effect in effects):
        return explicit_capabilities_gate(model.REQ, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
    if any(PAID_GRAVEYARD_COPY_FIELD in effect for effect in effects):
        if active_zone != "battlefield" or target_schema is not None or effects != (paid_graveyard_copy_effect(),):
            return DependencyGate(blockers=("copy tokens require their exact battlefield activation",))
        return explicit_capabilities_gate(PAID_GRAVEYARD_COPY_DEPENDENCIES,
            capability_registry=capability_registry, capability_profile=capability_profile)


def _activated_effect_dependency_gate(
    *,
    effects: tuple[Mapping[str, Any], ...],
    target_schema: Mapping[str, Any] | None,
    mechanics: tuple[str, ...],
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    active_zone: str,
    cost_schema: Mapping[str, Any],
) -> DependencyGate:
    from ..rules import all_player_basic_search as collective

    if collective.MECHANIC in mechanics:
        if not collective.valid_shape(effects, target_schema, cost_schema, active_zone):
            return DependencyGate(blockers=(f"capability:{collective.CAPABILITY}",))
        return explicit_capabilities_gate(collective.DEPENDENCIES, capability_registry=capability_registry,
                                          capability_profile=capability_profile)

    from ..rules.revealed_library_cast import ENERGY_LOOK_DEPENDENCIES, energy_library_look_instruction, uses_energy_library_look

    if any(uses_energy_library_look(effect) for effect in effects):
        if (active_zone != "battlefield" or target_schema is not None or effects != (energy_library_look_instruction(),)
                or cost_schema.get("tap_source") is not True or cost_schema.get("energy_payment") != 6):
            return DependencyGate(blockers=("Private library casting requires its original tap and six-energy cost",))
        return explicit_capabilities_gate(ENERGY_LOOK_DEPENDENCIES, capability_registry=capability_registry,
                                          capability_profile=capability_profile)
    if (graveyard := _graveyard_activation_gate(effects, target_schema, cost_schema, active_zone,
                                                capability_registry, capability_profile)) is not None:
        return graveyard
    return _shape_based_activation_gate(effects, active_zone, capability_profile, capability_registry, cost_schema, mechanics, target_schema, trusted_mechanics)


def _shape_based_activation_gate(effects, active_zone, capability_profile, capability_registry, cost_schema, mechanics, target_schema, trusted_mechanics):
    from ..rules.crew_capability_shapes import (
        SELF_VEHICLE_ANIMATION_MECHANIC, VEHICLE_ANIMATION_CAPABILITY, VEHICLE_ANIMATION_MECHANIC,
        self_vehicle_animation_node_capabilities, vehicle_animation_node_capabilities,
    )

    if SELF_VEHICLE_ANIMATION_MECHANIC in mechanics:
        required = self_vehicle_animation_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
        if not required:
            return DependencyGate(blockers=("capability:continuous.resolution.fixed_characteristics_until_end_of_turn",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )
    if VEHICLE_ANIMATION_MECHANIC in mechanics:
        required = vehicle_animation_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{VEHICLE_ANIMATION_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )

    from ..hideaway_model import HIDEAWAY_PLAY_CAPABILITY, HIDEAWAY_PLAY_MECHANIC, HIDEAWAY_ATTACK_MECHANIC
    from ..rules.hideaway_play import hideaway_play_activation_capabilities
    from ..rules.delayed_land_untap import CAPABILITY as DELAYED_LAND_UNTAP, MECHANIC as DELAYED_UNTAP_MECHANIC
    from ..rules.delayed_land_untap import delayed_land_untap_node_dependencies

    if DELAYED_UNTAP_MECHANIC in mechanics:
        required = delayed_land_untap_node_dependencies(
            effects, target_schema=target_schema, cost_schema=cost_schema, active_zone=active_zone, mechanics=mechanics,
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{DELAYED_LAND_UNTAP}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )

    from ..rules.named_card_copy import uses_named_copy, node_capabilities as named_copy_node_capabilities

    if any(uses_named_copy(effect) for effect in effects):
        try:
            required = named_copy_node_capabilities(
                effects=effects,target_schema=target_schema,active_zone=active_zone,cost_schema=cost_schema,
            )
        except (TypeError, ValueError) as exc:
            return DependencyGate(blockers=(str(exc),))
        return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                          capability_profile=capability_profile)

    if (harness := _harness_dependency_gate(mechanics, effects, target_schema, active_zone, cost_schema, capability_registry, capability_profile)) is not None:
        return harness

    from ..hideaway_model import HIDEAWAY_DAMAGE_MECHANIC
    if {HIDEAWAY_PLAY_MECHANIC, HIDEAWAY_ATTACK_MECHANIC, HIDEAWAY_DAMAGE_MECHANIC}.intersection(mechanics):
        required = hideaway_play_activation_capabilities(
            effects=effects, target_schema=target_schema, active_zone=active_zone, cost_schema=cost_schema,
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{HIDEAWAY_PLAY_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )
    from ..colored_hand_reveal_model import COLORED_REVEAL_MECHANIC, COLORED_REVEAL_OPERATION
    from ..paid_sacrifice_conditions import is_activation_paid_creature_reference
    from ..delayed_object_model import delayed_source_owner_hand_effect, is_forced_block_status_effect
    from ..rules.qualified_library_cast import OPERATION, qualified_library_cast_node_capabilities

    if any(effect.get("op") == OPERATION for effect in effects):
        required = qualified_library_cast_node_capabilities(effects, target_schema)
        if active_zone != "battlefield" or not required:
            return DependencyGate(blockers=("qualified library cast requires one closed battlefield activation",))
        return explicit_capabilities_gate(required, capability_registry=capability_registry,
                                          capability_profile=capability_profile)

    targeted = _targeted_activation_result_gate(
        effects=effects, target_schema=target_schema, mechanics=mechanics, active_zone=active_zone,
        cost_schema=cost_schema, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    if targeted is not None:
        return targeted

    if any(effect.get("op") == COLORED_REVEAL_OPERATION for effect in effects):
        from ..rules.colored_hand_reveals import colored_hand_reveal_activation_capabilities

        required = colored_hand_reveal_activation_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
            active_zone=active_zone, cost_schema=cost_schema,
        )
        if not required:
            return DependencyGate(blockers=(f"mechanic:{COLORED_REVEAL_MECHANIC}",))
        return explicit_capabilities_gate(required, capability_registry=capability_registry,
            capability_profile=capability_profile)

    battlefield_gate = _battlefield_activation_result_gate(effects, active_zone)
    if battlefield_gate is not None:
        return battlefield_gate

    from ..rules.one_revealed_card_placement import (
        SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY, is_revealed_land_or_draw,
        scry_revealed_land_or_draw_capabilities,
    )

    if any(is_revealed_land_or_draw(effect) for effect in effects):
        required = scry_revealed_land_or_draw_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{SCRY_REVEALED_LAND_OR_DRAW_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )

    from ..phasing_model import ACTIVATED_BATTLEFIELD_PHASE_OUT_SUBJECT
    from ..rules.battlefield_phase_hold import (
        BATTLEFIELD_PHASE_HOLD_CAPABILITY, activated_battlefield_phase_hold_capabilities,
    )

    if (active_zone == "battlefield" and len(effects) == 2
            and effects[1].get("subject") == ACTIVATED_BATTLEFIELD_PHASE_OUT_SUBJECT):
        required = activated_battlefield_phase_hold_capabilities(effects, target_schema, cost_schema=cost_schema)
        if not required:
            return DependencyGate(blockers=(f"capability:{BATTLEFIELD_PHASE_HOLD_CAPABILITY}",))
        return explicit_capabilities_gate(
            required, capability_registry=capability_registry, capability_profile=capability_profile,
        )

    capability_shaped_effect = (
        (
            len(effects) == 1
            and (
                str(effects[0].get("op") or "") in _CAPABILITY_SHAPED_EFFECT_OPERATIONS
                or is_forced_block_status_effect(effects[0])
                or effects[0] == delayed_source_owner_hand_effect()
                or effects[0] == {"op": "manifest_card", "player": "$controller", "mode": "top"}
            )
        )
        or (
            len(effects) == 2
            and effects[0] == effects[1] == {"op": "copy_stack_item", "stack": "$target.0"}
        )
    )
    closed_prevention_effect = (
        "cr-615-prevention-effects" in mechanics
        and bool(effects)
        and all(
            str(effect.get("op") or "") in _PREVENTION_EFFECT_OPERATIONS
            for effect in effects
        )
    )
    closed_target_sequence = _has_closed_activation_result_sequence(effects, mechanics)
    if (
        capability_shaped_effect or has_activation_mana_value_target(target_schema)
        or closed_prevention_effect
        or closed_target_sequence
        or (target_schema is None and type(cost_schema.get("loyalty_delta")) is int
            and "fixed-resolution-mana" in mechanics)
        or (active_zone == "battlefield" and any(uses_source_graveyard_recycling(effect) for effect in effects))
        or FIXED_NONREPEATING_MODAL_MECHANIC in mechanics
    ) and capability_registry is not None:
        return dependency_gate(
            mechanics=mechanics,
            effects=effects,
            target_schema=target_schema,
            trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            cost_schema=cost_schema if has_activation_mana_value_target(target_schema) or any(
                is_activation_paid_creature_reference(effect.get("cast_fact")) for effect in effects
            ) or "damage-mixed-target-discard-sacrifice" in mechanics else None,
            explicit_capabilities=_selected_graveyard_mill_activation_capabilities(effects, cost_schema),
        )
    return DependencyGate(
        blockers=tuple(
            f"mechanic:{mechanic}"
            for mechanic in sorted(set(mechanics) - trusted_mechanics)
        )
    )


def _activated_cost_dependency_gate(
    ability: Any,
    gate: DependencyGate,
    *,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    public_timing: PublicActivationTiming | None = None,
) -> DependencyGate:
    """Add closed typed cost ownership without weakening effect blockers."""

    additional = (*activated_ability_cost_capabilities(ability), *public_activation_capabilities(public_timing))
    if not additional:
        return gate
    cost_gate = explicit_capabilities_gate(
        (*gate.capabilities, *additional),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    return DependencyGate(
        blockers=tuple(sorted(set((*gate.blockers, *cost_gate.blockers)))),
        capabilities=cost_gate.capabilities,
        closure=cost_gate.closure,
    )


def _dependency_metadata(
    gate: DependencyGate,
) -> tuple[tuple[str, ...], str | None, str | None]:
    if gate.closure is None:
        return (), None, None
    return gate.closure.reachable, gate.closure.profile, gate.closure.fingerprint


def _activated_effect_material(ability: ActivatedAbility, *, source_name=None) -> str:
    """Normalize a bound source pronoun or an already represented restriction."""

    material = ability.effect_text.strip()
    if (
        ability.zones == ("battlefield",)
        and re.search(r"\bfrom this creature\b", ability.cost_text, re.I)
        and re.fullmatch(r"It (?:gets [+-]\d+/[+-]\d+|gains [A-Za-z ]+) until end of turn\.?", material, re.I)
    ):
        material = "This creature " + material[3:]
    if ability.sacrifice_source and ability.zones == ("battlefield",):
        damage_and_removal = native.source_sacrifice_damage_and_removal_text(material)
        if damage_and_removal is not None:
            return "This permanent " + damage_and_removal
    prefix = native.compiled_activation_restriction_prefix(material)
    if prefix is None:
        return material
    represented = activation_restriction_from_effect(material, source_name=source_name)
    if represented is None:
        return material
    actual_limit = ability.activation_limit.value if ability.activation_limit is not None else None
    printed_limit = represented.activation_limit.value if represented.activation_limit is not None else None
    if not native.activation_restriction_fully_represented(
        actual_limit, printed_limit,
        ability.sorcery_speed is represented.sorcery_speed,
        ability.activation_conditions == represented.conditions,
    ):
        return material
    return prefix


def _intrinsic_basic_land_mana_reminder_node(
    *,
    node_id: str,
    line: str,
    reminder_line: str,
    type_line: str,
    span: SourceSpan,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode:
    expected_reminder = expected_intrinsic_basic_land_mana_reminder(type_line)
    if reminder_line != expected_reminder:
        residual_id = append_residual(
            residuals,
            kind="mana_ability",
            text=line,
            span=span,
            reason=(
                "parenthesized mana reminder text is nonexecuting and "
                "does not exactly match the intrinsic abilities derived "
                "from the printed land types"
            ),
            blockers=("intrinsic basic-land-type mana capability",),
        )
        return OracleNode(
            node_id=node_id,
            kind="reminder_text",
            text=line,
            span=span,
            active_zone="all",
            event="none",
            lowerable=False,
            exact=False,
            template_id="basic-land-mana-reminder-residual-v1",
            residual_ids=(residual_id,),
        )
    gate = explicit_capabilities_gate(
        (INTRINSIC_BASIC_LAND_MANA_CAPABILITY,),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=line,
                span=span,
                reason=(
                    "intrinsic basic-land-type mana reminder lacks "
                    "a trusted capability closure"
                ),
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    closure, profile, fingerprint = _dependency_metadata(gate)
    return OracleNode(
        node_id=node_id,
        kind="reminder_text",
        text=line,
        span=span,
        active_zone="all",
        event="none",
        lowerable=True,
        exact=not gate.blockers,
        template_id="intrinsic-basic-land-mana-reminder-v1",
        runtime_coverage=("intrinsic_basic_land_mana",),
        residual_ids=residual_ids,
        capability_dependencies=gate.capabilities,
        capability_closure=closure,
        capability_profile=profile,
        capability_fingerprint=fingerprint,
    )


def _fixed_activated_costs(ability: ActivatedAbility, *, source_name: str) -> ActivatedAbility:
    from .activation_x_costs import announced_x_activation_cost
    from .activated_counter_costs import (
        fixed_selected_counter_activation, fixed_any_source_counter_activation,
        fixed_blight_activation, fixed_source_counter_placement_activation,
    )
    from .activated_mill_costs import fixed_mill_activation_cost

    from .activated_costs import specialize_copy_price
    if (copy_price := specialize_copy_price(ability)) is not None:
        return copy_price
    ability = fixed_mill_activation_cost(announced_x_activation_cost(ability))
    ability = fixed_source_counter_placement_activation(fixed_any_source_counter_activation(ability, source_name=source_name))
    ability = fixed_complex_activation_mana_cost(fixed_power_up_ability(ability))
    return fixed_blight_activation(fixed_selected_counter_activation(
        fixed_activated_tap_cost(fixed_activated_zone_change_cost(ability))
    ))


def _compiled_activated_effect(
    text: str,
    *,
    card_name: str,
    effect_template: Callable[..., tuple[Any, ...]],
    source_is_creature: bool = False,
) -> tuple[Any, ...]:
    if re.fullmatch(r"Target creature['’]s owner shuffles it into their library[.]", " ".join(text.split()), re.I):
        from .fixed_owner_zone_move_templates import (
            FixedOwnerZoneMoveReference, FixedOwnerZoneMoveTemplate, _battlefield_owner_zone_target_schema,
        )
        move = FixedOwnerZoneMoveTemplate(
            reference=FixedOwnerZoneMoveReference.TARGET, destination="library", shuffle=True,
            subject_id="battlefield-creature", target_schema=_battlefield_owner_zone_target_schema("creature"),
        )
        return move.template_id, move.effects, move.target_schema, move.mechanics
    from .directional_control import directional_control_template
    from ..rules.next_turn_attack_restrictions import directional_attack_template
    from .untargeted_untap_templates import draw_then_next_end_step_untap_template
    from .suspect_templates import harness_effect_template
    from ..rules.repeated_apnap_payment import TARGETED_MIXED_MECHANIC, TARGETED_MIXED_TARGET, targeted_mixed_payment_effect
    from ..rules.source_references import SourceReferenceSpec

    if card_name and text == f"Each player who controls a permanent named {card_name} draws a card.":
        from ..rules.named_controller_draw import FIELD, TEMPLATE

        return (TEMPLATE, ({"op": "draw_each_player", "count": 1, FIELD: card_name},),
                None, ("cr-121-drawing-a-card",))

    opposed = re.fullmatch(r"Destroy target creature blocking or blocked by (.+?)[.]", text, re.I)
    if opposed and SourceReferenceSpec(card_name).matches(opposed[1]):
        return effect_template("Destroy target creature blocking or blocked by this creature.", card_name=card_name)
    mixed = re.fullmatch(r"Target player loses ([1-9][0-9]*) life unless they sacrifice a nonland permanent(?: of their choice)? or discard a card[.]", text, re.I)
    if mixed is not None:
        return ("targeted-mixed-payment-or-life-v1", (targeted_mixed_payment_effect(int(mixed[1])),),
                TARGETED_MIXED_TARGET, (TARGETED_MIXED_MECHANIC, "cr-115-targets"))
    source_untap = re.fullmatch(r"Untap (.+?)[.]", text, re.I)
    if source_untap is not None and SourceReferenceSpec(card_name).matches(source_untap[1]):
        return effect_template("Untap this permanent.", card_name=card_name)
    if text.casefold() == "untap this creature. it gains shroud until end of turn.":
        return effect_template("Untap this permanent. This creature gains shroud until end of turn.", card_name=card_name)
    if source_untap and "counter" in text.casefold():
        from .source_self_effect_templates import source_untap_counter_result

        if sequence := source_untap_counter_result(text, card_name, effect_template):
            return sequence
    if delayed_untap := draw_then_next_end_step_untap_template(text):
        return delayed_untap
    if directional_attack := directional_attack_template(text):
        return directional_attack
    if harness := harness_effect_template(text, source_name=card_name):
        return harness
    if rotation := directional_control_template(text, source_name=card_name):
        return rotation
    if re.fullmatch(
        r"Exile the top card of each opponent['’]s library\. "
        r"Until end of turn, you may play one of those cards without paying its mana cost\.?",
        " ".join(text.split()),
        re.I,
    ):
        from ..opponent_library_exile_model import FREE_ONE_TURN_PLAY_MECHANIC, free_one_turn_play_effect

        return (
            "each-opponent-top-exile-free-one-turn-play-v1",
            (free_one_turn_play_effect(),),
            None,
            (FREE_ONE_TURN_PLAY_MECHANIC,),
        )
    return _activated_search_and_sequence_effect(
        text, card_name=card_name, effect_template=effect_template,
        source_is_creature=source_is_creature,
    )


def _activated_search_and_sequence_effect(
    text: str,
    *,
    card_name: str,
    effect_template: Callable[..., tuple[Any, ...]],
    source_is_creature: bool = False,
) -> tuple[Any, ...]:
    from .token_mill_repeat_templates import fixed_token_mill_repeat_template
    from .library_bottom_result_templates import library_bottom_creature_result_template
    from .fixed_damage_life_sequences import fixed_damage_life_sequence_template
    from .finite_damage_redirection_nodes import finite_damage_redirection_template
    from ..rules.chosen_damage_redirection import (
        CONTROLLER_REDIRECTION_TEMPLATE, CONTROLLER_REDIRECTION_VERSION,
        MECHANIC as CHOSEN_REDIRECTION_MECHANIC, TEMPLATE as CHOSEN_REDIRECTION_TEMPLATE,
        chosen_damage_redirection_instruction, chosen_damage_redirection_target,
    )
    from .library_search_templates import (
        dragon_graveyard_copy_search_template, qualified_instant_library_cast_template,
        target_player_basic_land_search_template,
    )
    from .equipped_planeswalker_nodes import loyalty_attachment_template
    from .loyalty_permanent_results import loyalty_permanent_result_template

    from .temporary_self_copy_templates import temporary_self_copy_template
    from .fixed_effect_clause_sequences import fixed_proliferate_sequence_template

    if " ".join(text.split()).casefold() == (
        "search your library for a card, put it into your graveyard, then shuffle. "
        "if it's an instant or sorcery card, put a +1/+1 counter on this creature."
    ):
        from ..rules.search_source_counter import template
        return template()
    if dragon_search := dragon_graveyard_copy_search_template(text, source_name=card_name):
        return dragon_search
    if permanent_result := loyalty_permanent_result_template(text):
        return permanent_result
    from ..rules.tyvar_elf_loyalty import template as elf_plus_template
    if elf_plus := elf_plus_template(text):return elf_plus
    if attachment := loyalty_attachment_template(text, source_name=card_name):
        return attachment
    from .hideaway_nodes import hideaway_play_template

    if hideaway := hideaway_play_template(text, source_name=card_name):
        return hideaway
    if player_search := target_player_basic_land_search_template(text):
        return player_search
    if qualified_cast := qualified_instant_library_cast_template(text):
        return qualified_cast
    if proliferate := fixed_proliferate_sequence_template(text):
        return proliferate
    if redirection := finite_damage_redirection_template(text):
        return redirection
    if text.strip().removesuffix(".").casefold() == (
        "the next time a source of your choice would deal damage to target creature this turn, "
        "that damage is dealt to this creature instead"
    ):
        return (
            CHOSEN_REDIRECTION_TEMPLATE, (chosen_damage_redirection_instruction(),),
            chosen_damage_redirection_target(), (CHOSEN_REDIRECTION_MECHANIC,),
        )
    if text.strip().removesuffix(".").casefold() == (
        "the next time a source of your choice would deal damage to you this turn, "
        "that damage is dealt to target creature you control instead"
    ):
        return (
            CONTROLLER_REDIRECTION_TEMPLATE,
            (chosen_damage_redirection_instruction(version=CONTROLLER_REDIRECTION_VERSION),),
            chosen_damage_redirection_target(version=CONTROLLER_REDIRECTION_VERSION),
            (CHOSEN_REDIRECTION_MECHANIC,),
        )
    if copy := temporary_self_copy_template(text, source_name=card_name):
        return copy
    bottom = library_bottom_creature_result_template(text, card_name=card_name)
    if bottom is not None:
        return bottom
    repeat = fixed_token_mill_repeat_template(text, card_name=card_name)
    if repeat is not None:
        return repeat
    sequence = fixed_damage_life_sequence_template(text, allow_sentences=True, compile_clause=lambda clause:
        _compiled_activated_effect(clause, card_name=card_name, effect_template=effect_template))
    if sequence is not None:return sequence
    if text.casefold().startswith("add "):
        from .fixed_stack_spell_copy import next_cast_copy_template

        # This body produces mana immediately. The stack-resolution
        # composition cannot own that activation.
        if next_cast_copy_template(text.partition(". ")[2]) is not None:
            return None, (), None, ()
    from .characteristic_life_exchange import compiled_characteristic_life_exchange
    from .return_to_hand_templates import opposing_graveyard_return_sequence_template

    if exchange := compiled_characteristic_life_exchange(text, source_name=card_name):
        return exchange

    graveyard_return = opposing_graveyard_return_sequence_template(
        text, compile_result=lambda body: _compiled_activated_effect(body, card_name=card_name, effect_template=effect_template),
    )
    if graveyard_return is not None:
        return graveyard_return
    allocation = fixed_announced_damage_template(text, card_name=card_name, allow_source_pronoun=True)
    if allocation is not None:
        return allocation
    transform=fixed_self_transform_effect_template(text,card_name=card_name)
    if transform is not None:return transform
    creature_power = fixed_creature_power_damage_effect_template(
        text,
        card_name=card_name,
        allow_source_pronoun=True,
    )
    declaration = (
        declaration_templates.activated_temporary_declaration_restriction_effect_template(
            text,
            card_name=card_name,
        )
    )
    from .extra_turn_templates import fixed_next_turn_control_effect_template

    turn_control = fixed_next_turn_control_effect_template(text)
    if turn_control is not None:
        return turn_control
    shared_subject = re.fullmatch(
        r"(This creature gets [+-]\d+/[+-]\d+ until end of turn) and "
        r"(deals [1-9]\d* damage to (?:you|each opponent|target attacking creature without flying)[.])",
        text, re.I,
    )
    if shared_subject:
        return effect_template(f"{shared_subject[1]}. This creature {shared_subject[2]}", card_name=card_name)
    damage = activated_source_damage_effect_template(text)
    compiled = declaration or creature_power or damage
    if source_is_creature:
        text = re.sub(
            r"^(?:He|She) gains (?=(?:flying|first strike|double strike|deathtouch|haste|hexproof|indestructible|lifelink|menace|reach|trample|vigilance|ward|defender|shroud)\b)",
            "This creature gains ",
            text,
            flags=re.I,
        )
    return (
        compiled.compiled()
        if compiled is not None
        else ordered_opponents_whole_hand_discard_template(text) or effect_template(
            re.sub(r'^It deals (?=damage equal to )', 'This permanent deals ', text, flags=re.I),
            card_name=card_name,
        )
    )


def _compiled_activation_payload(ability, *, card_name, type_line, effect_template, public_timing, source_line):
    from .activation_paid_sacrifice_results import compile_activation_result
    from .hand_or_top_reveal_activation import hand_or_top_reveal_activation
    from .revealed_hand_land_entry import compiled_activated_self_zone_move

    source_is_land = "land" in type_line.casefold().partition("—")[0].split()
    from ..rules.all_player_basic_search import template as collective_search_template

    if ability.zones == ("battlefield",) and not ability.mana_ability and public_timing is not None and public_timing.opponents_only:
        from ..rules.opponents_only_activations import compile_result as compile_opponents_only
        if (opp_result := compile_opponents_only(ability.effect_text, public_timing=public_timing)) is not None:
            return ability, *opp_result, ()
    if source_is_land and public_timing is None and (result := collective_search_template(ability)):
        return ability, *result, ()

    self_zone_move = compile_self_zone_move(ability, source_is_land=source_is_land, source_name=card_name)
    if self_zone_move is not None:
        template, effects, mechanics = compiled_activated_self_zone_move(self_zone_move)
        return self_zone_move.ability, template, effects, None, mechanics, (self_zone_move_handler_descriptor(self_zone_move),)

    from .experience_results import experience_defined_token_activation

    printed_cost, colon, printed_result = source_line.partition(":")
    if colon and printed_cost.strip() == ability.cost_text:
        if experience_token := experience_defined_token_activation(ability, printed_result, public_timing=public_timing):
            template, effects, targets, mechanics = experience_token
            return ability, template, effects, targets, mechanics, ()

    material = _activated_effect_material(ability, source_name=card_name)
    if (ability.source_counter_removal_cost is not None
            and "from this creature" in ability.cost_text.casefold()
            and material.casefold() == "regenerate it."):
        material = "Regenerate this creature."
    from .event_optional_draw_results import activated_table_draw_life_template
    from .scheduled_turn_skip_templates import self_destroy_then_turn_skip_template
    from .token_creation_reflexive_templates import guarded_loyalty_token_damage

    if draw_life := activated_table_draw_life_template(ability, material, public_timing=public_timing):
        template, effects, targets, mechanics = draw_life
        return ability, template, effects, targets, mechanics, ()
    if (
        ability.zones == ("battlefield",)
        and not ability.mana_ability
        and (destroy_skip := self_destroy_then_turn_skip_template(material, type_line=type_line))
    ):
        template, effects, targets, mechanics = destroy_skip
        return ability, template, effects, targets, mechanics, ()
    if " ".join(material.casefold().split()) == (
        "you draw a card and lose 1 life. then if your library has no cards in it, you win the game."
    ) and ability.zones == ("battlefield",) and not ability.mana_ability and not ability.sorcery_speed and not ability.activation_conditions and public_timing is None:
        from ..rules.activated_draw_loss_empty_library_win import (
            MECHANICS as EMPTY_WIN_MECHANICS,
            TEMPLATE as EMPTY_WIN_TEMPLATE,
            draw_loss_empty_library_win_effects,
        )
        return ability, EMPTY_WIN_TEMPLATE, draw_loss_empty_library_win_effects(draw_count=1, life_loss=1), None, EMPTY_WIN_MECHANICS, ()
    guarded = guarded_loyalty_token_damage(
        material, ability, source_name=card_name,
        compile_effect=lambda body: effect_template(body, card_name=card_name),
    )
    source_is_creature = "creature" in type_line.casefold().partition("—")[0].split()
    template, effects, target_schema, mechanics = guarded or hand_or_top_reveal_activation(
        ability, material, public_timing=public_timing,
    ) or compile_activation_result(
        ability, source_name=card_name, text=material, public_timing=public_timing,
        compile_fixed=lambda text: _compiled_activated_effect(
            text, card_name=card_name, effect_template=effect_template,
            source_is_creature=source_is_creature,
        ),
    )
    return ability, template, effects, target_schema, mechanics, ()


def activated_oracle_node(
    *,
    node_id: str,
    line: str,
    span: SourceSpan,
    card_name: str,
    type_line: str,
    keywords: Sequence[str],
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    effect_template: Callable[..., tuple[
        str | None,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any] | None,
        tuple[str, ...],
    ]],
    parse_line: str | None = None,
) -> OracleNode | None:
    """Compile one complete colon-form activated-ability Oracle line."""

    reminder_line = line.strip()
    if (
        reminder_line.casefold().startswith("({t}: add ")
        and reminder_line.endswith(")")
    ):
        return _intrinsic_basic_land_mana_reminder_node(
            node_id=node_id,
            line=line,
            reminder_line=reminder_line,
            type_line=type_line,
            span=span,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
            residuals=residuals,
        )
    if _reminder_only(line):
        return None
    abilities, public_timing = parse_compiled_activation_line(
        line if parse_line is None else parse_line, card_name=card_name, keywords=keywords,
    )
    if not abilities:
        return None
    ability, fixed_mana = fixed_activated_mana_node(
        _fixed_activated_costs(abilities[0], source_name=card_name),
        node_id,
        line,
        span,
        capability_registry,
        capability_profile,
        residuals,
        source_name=card_name,
    )
    if fixed_mana is not None:
        return fixed_mana
    color_set_mana = color_set_activated_mana_node(
        ability, node_id, line, span, capability_registry,
        capability_profile, residuals,
    )
    if color_set_mana is not None:
        return color_set_mana
    ability, template, effects, target_schema, mechanics, handlers = _compiled_activation_payload(
        ability, card_name=card_name, type_line=type_line, effect_template=effect_template, public_timing=public_timing, source_line=line,
    )
    from .waterbend_costs import closed_waterbend_source_result
    template,effects,target_schema,mechanics=closed_waterbend_source_result(ability,(template,effects,target_schema,mechanics))
    if ability.activation_limit is ActivationLimit.EXHAUST_ONCE:
        mechanics = tuple(dict.fromkeys((*mechanics, "exhaust")))
    residual_ids = _activated_effect_residuals(
        ability=ability,
        template=template,
        line=line,
        span=span,
        residuals=residuals,
        target_schema=target_schema,
    )
    lowerable = not residual_ids and (
        template is not None or ability.mana_ability
    )
    cost = activated_ability_cost(ability, public_timing=public_timing)
    from .revealed_hand_land_entry import activated_result_dependency_gate

    effect_scope = dict(
        effects=effects,
        active_zone=ability.zones[0],
        cost_schema=cost,
        target_schema=target_schema,
        mechanics=mechanics if template is not None else (),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    from ..rules.opponents_only_activations import activation_gate as opponents_only_gate
    gate = (
        opponents_only_gate(**effect_scope)
        or activated_result_dependency_gate(**effect_scope)
        or _activated_effect_dependency_gate(**effect_scope, trusted_mechanics=trusted_mechanics)
    )
    gate = _activated_cost_dependency_gate(
        ability,
        gate,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        public_timing=public_timing,
    )
    if lowerable and gate.blockers:
        residual_ids.append(
            append_residual(
                residuals,
                kind="dependency_contract",
                text=line,
                span=span,
                reason=(
                    "lowerable ability depends on untrusted mechanic contracts"
                ),
                blockers=gate.blockers,
            )
        )
    closure, profile, fingerprint = _dependency_metadata(gate)
    return OracleNode(
        node_id=f"{node_id}:loot-transform" if template == "loot-graveyard-owner-transform-v1" else node_id,
        kind=(
            "mana_ability" if ability.mana_ability else "activated_ability"
        ),
        text=line,
        span=span,
        active_zone=ability.zones[0],
        event="activate",
        lowerable=lowerable,
        exact=lowerable and not gate.blockers,
        template_id=(
            "intrinsic-mana-ability-v1"
            if ability.mana_ability and template is None
            else template
        ),
        cost=cost,
        effects=effects,
        target_schema=target_schema,
        handlers=handlers,
        mechanics=mechanics,
        residual_ids=tuple(residual_ids),
        capability_dependencies=gate.capabilities,
        capability_closure=closure,
        capability_profile=profile,
        capability_fingerprint=fingerprint,
    )


__all__ = [
    "activated_oracle_node",
    "fixed_activated_mana_node",
    "unresolved_activated_mana_residual",
]
