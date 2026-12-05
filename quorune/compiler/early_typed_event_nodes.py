"""Specialized native event productions checked ahead of generic typed counters."""

from __future__ import annotations

from . import regex_working_set as re


_CREATURE_GROWTH_CAST = re.compile(
    r"Whenever you cast a creature spell with power 5 or greater, "
    r"put a \+1/\+1 counter on (?P<source>.+?) and untap it\.?",
    re.IGNORECASE,
)


def _creature_growth_cast_node(*, node_id, line, material_line, span, card_name,
                               capability_registry, capability_profile, residuals):
    match = _CREATURE_GROWTH_CAST.fullmatch(material_line)
    if match is None:
        return None

    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.source_references import SourceReferenceSpec
    from ..rules.spell_cast_events import (
        CREATURE_GROWTH_CAST_CAPABILITIES, creature_growth_cast_condition, creature_growth_cast_effects,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    if not (match["source"].casefold() == "this creature" or SourceReferenceSpec(card_name).matches(match["source"])):
        return None
    gate = explicit_capabilities_gate(
        CREATURE_GROWTH_CAST_CAPABILITIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Creature spell growth requires the cast characteristic and ordered source effects",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=creature_growth_cast_condition(), lowerable=True, exact=not blocked,
        template_id="controller-creature-spell-power-source-growth-v1", effects=creature_growth_cast_effects(),
        mechanics=("cr-603-handling-triggered-abilities",),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _created_token_combat_attack_node(*, node_id, line, material_line, span,
                                      capability_registry, capability_profile, residuals):
    match = re.fullmatch(
        r"At the beginning of combat on your turn, (?P<creation>Create .+?)\. "
        r"That token gains haste until end of turn and attacks this combat if able[.]",
        material_line, re.I,
    )
    if match is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.temporary_attack_requirements import created_token_combat_attack_condition
    from ..rules.token_creation_capability_shapes import created_token_haste_closure
    from ..temporary_attack_requirement_model import CREATED_TOKEN_COMBAT_ATTACK_FIELD, CREATED_TOKEN_COMBAT_ATTACK_TEMPLATE
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual
    from .token_templates import fixed_token_creation_effect_template

    template = fixed_token_creation_effect_template(match["creation"] + ". That token gains haste until end of turn.")
    if template is None:
        return None
    effect = {**template.effect, CREATED_TOKEN_COMBAT_ATTACK_FIELD: 1}
    try:
        capabilities, _ = created_token_haste_closure(effect)
    except (ValueError, TypeError):
        return None
    gate = explicit_capabilities_gate((*capabilities, "trigger.effect.fixed_event", "trigger.placement.apnap"),
        capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Created-token attack requires fixed creation, temporary haste and current-combat declaration authority",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="step.begin", event_condition=created_token_combat_attack_condition(),
        effects=(effect,), mechanics=template.mechanics, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        template_id=CREATED_TOKEN_COMBAT_ATTACK_TEMPLATE, lowerable=True, exact=not blocked, residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _entry_number_cast_node(*, node_id, line, material_line, span,
                            capability_registry, capability_profile, residuals):
    if " ".join(material_line.casefold().split()).removesuffix(".") != (
        "whenever an opponent casts a spell with mana value, power, or toughness equal to "
        "the chosen number, that player loses 2 life and you draw a card"
    ):
        return None

    from ..rules.spell_cast_events import (
        ENTRY_NUMBER_CAST_CAPABILITIES, ENTRY_NUMBER_CAST_TEMPLATE, entry_number_cast_condition,
        entry_number_cast_effects,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    gate = explicit_capabilities_gate(
        ENTRY_NUMBER_CAST_CAPABILITIES, capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="The chosen-number cast trigger requires its exact comparison and ordered results",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=entry_number_cast_condition(), lowerable=True, exact=not blocked,
        template_id=ENTRY_NUMBER_CAST_TEMPLATE, effects=entry_number_cast_effects(),
        mechanics=("cr-603-handling-triggered-abilities",), residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def early_typed_event_node(*, node_id, line, material_line, span, card_name,
                           capability_registry, capability_profile, residuals):
    from .opposing_hand_creature_exile import opposing_hand_creature_exile_node

    if hand_exile := opposing_hand_creature_exile_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return hand_exile
    if attack := _created_token_combat_attack_node(node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals):
        return attack

    from .active_turn_ordinal_nodes import active_turn_second_action_node

    if second_action := active_turn_second_action_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return second_action
    from .counter_threshold_reset import counter_threshold_reset_node

    reset = counter_threshold_reset_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if reset is not None:
        return reset
    from .landfall_quest_counter import landfall_quest_counter_node

    if quest := landfall_quest_counter_node(node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals):
        return quest
    growth = _creature_growth_cast_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if growth is not None:
        return growth
    from .entry_death_shrink import entry_death_shrink_node

    if shrink := entry_death_shrink_node(node_id=node_id, line=line, material_line=material_line, span=span,
            card_name=card_name, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals):
        return shrink

    number = _entry_number_cast_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if number is not None:
        return number

    from .class_context_nodes import treasure_paid_cast_node

    if paid_cast := treasure_paid_cast_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return paid_cast
    from .paired_kicker_triggers import paired_kicker_trigger_node

    if paired := paired_kicker_trigger_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return paired
    from .cast_power_discover import cast_creature_discover_node

    if discover := cast_creature_discover_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return discover
    from .retained_die_roll import retained_dice_counter_node

    if die := retained_dice_counter_node(node_id=node_id, line=line, material_line=material_line, span=span,
            card_name=card_name, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals):
        return die

    from .qualified_attack_batches import source_commander_attack_node

    if grouped := source_commander_attack_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return grouped

    from .source_death_counter_shuffle import source_death_counter_shuffle_node

    departure = source_death_counter_shuffle_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if departure is not None:
        return departure
    from .token_copy_templates import source_death_copy_node

    if death_copy := source_death_copy_node(node_id=node_id, line=line, material_line=material_line, span=span,
            card_name=card_name, capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals):
        return death_copy

    from .source_sacrifice_reflexive_search import source_sacrifice_reflexive_search_node

    sacrifice = source_sacrifice_reflexive_search_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if sacrifice is not None:
        return sacrifice
    from .hand_entry_templates import source_departure_land_bounded_hand_node

    if hand_entry := source_departure_land_bounded_hand_node(node_id=node_id, line=line, material_line=material_line,
            span=span, card_name=card_name, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals):
        return hand_entry

    from .night_shift_dice import night_shift_token_node

    token = night_shift_token_node(node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if token is not None:
        return token
    from .conditional_search_templates import repeat_plains_search_entry_node

    if plains := repeat_plains_search_entry_node(node_id=node_id, line=line, material_line=material_line, span=span,
            card_name=card_name, capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals):
        return plains

    from .fixed_public_multi_event_bindings import owned_commander_page_node

    if page := owned_commander_page_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return page
    return _modified_aura_cast_node(node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)


_MODIFIED_AURA_CAST_DRAW = re.compile(
    r"Whenever you cast an Aura spell that targets a modified permanent you control, draw a card\.?"
    r"(?: \(Equipment, Auras you control, and counters are modifications\.\))?",
    re.IGNORECASE,
)


def _modified_aura_cast_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if _MODIFIED_AURA_CAST_DRAW.fullmatch(material_line) is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.modified_aura_cast import DEPENDENCIES, modified_aura_cast_condition, modified_aura_cast_effect
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    gate = explicit_capabilities_gate(DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Aura cast draw requires the committed modified target and ordinary private draw",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=modified_aura_cast_condition(), lowerable=True, exact=not blocked,
        template_id="modified-controlled-aura-cast-draw-v1", effects=(modified_aura_cast_effect(),),
        mechanics=("cr-603-handling-triggered-abilities",), runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
