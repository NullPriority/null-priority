"""Specialized native event productions checked ahead of generic typed counters."""

from __future__ import annotations

from . import regex_working_set as re


_DRAW_ORDINALS = {
    word: ordinal for ordinal, word in enumerate(
        ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"), 1,
    )
}
_DRAW_ORDINAL_STATS = re.compile(
    r"Whenever you draw your (?P<ordinal>[a-z]+) card each turn, "
    r"(?P<source>.+?) and (?P<subtype>[a-z][a-z'-]*) you control (?:each )?get "
    r"\+X/\+X until end of turn, where X is the number of cards in your hand\.",
    re.I,
)


def _draw_ordinal_stat_node(*, node_id, line, material_line, span, card_name,
                            capability_registry, capability_profile, residuals):
    match = _DRAW_ORDINAL_STATS.fullmatch(material_line)
    if match is None or (ordinal := _DRAW_ORDINALS.get(match["ordinal"].casefold())) is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..creature_subtypes import canonical_creature_subtype_surface
    from ..rules.draw_ordinal_stat_set import EVENT, REQUIREMENTS, TEMPLATE, DrawOrdinalStatSet
    from ..rules.source_references import matches_source_power_reference
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    subtype = canonical_creature_subtype_surface(match["subtype"])
    if subtype is None or not matches_source_power_reference(match["source"], card_name):
        return None
    spec = DrawOrdinalStatSet(ordinal, subtype)
    gate = explicit_capabilities_gate(
        REQUIREMENTS, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Draw-ordinal stats require their committed ordinal and locked source-plus-subtype result",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=spec.condition(), lowerable=True, exact=not blocked,
        template_id=TEMPLATE, effects=(spec.effect(),),
        mechanics=("cr-603-handling-triggered-abilities", "cr-611-continuous-effects"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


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
        r"That token (?P<haste>gains haste until end of turn and )?attacks this combat if able[.]",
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

    gains_haste = match["haste"] is not None
    suffix = ". That token gains haste until end of turn." if gains_haste else "."
    template = fixed_token_creation_effect_template(match["creation"] + suffix)
    if template is None:
        return None
    effect = {**template.effect, CREATED_TOKEN_COMBAT_ATTACK_FIELD: 1 if gains_haste else 2}
    try:
        capabilities, _ = created_token_haste_closure(effect)
    except (ValueError, TypeError):
        return None
    gate = explicit_capabilities_gate((*capabilities, "trigger.effect.fixed_event", "trigger.placement.apnap"),
        capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Created-token attack requires fixed creation and current-combat declaration authority",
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


def opponent_off_turn_cast_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual
    from ..rules.opponent_off_turn_cast import MECHANICS, TEMPLATE, off_turn_cast_condition, off_turn_cast_token_dependencies
    from .token_templates import fixed_token_creation_effect_template

    match = re.fullmatch(
        r"Whenever an opponent casts a spell, if (?:it(?:'s| is) not their turn|"
        r"that player (?:isn't|is not) the active player), (?P<body>.+)",
        " ".join(material_line.split()).replace("’", "'"), re.I,
    )
    if match is None:
        return None
    token = fixed_token_creation_effect_template(match["body"])
    if token is None:
        return None
    _, effects, targets, _ = token.compiled()
    required = off_turn_cast_token_dependencies(effects, targets)
    if not required:
        return None
    gate = explicit_capabilities_gate(required, capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="The off-turn cast trigger requires its exact committed caster and turn authority", blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=off_turn_cast_condition(), lowerable=not blocked, exact=not blocked,
        template_id=TEMPLATE, effects=effects, mechanics=MECHANICS,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"), residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)


_FIRST_CAST_OCCURRENCE = re.compile(r"Whenever (?:a|any) player casts their first spell each turn", re.I)
_FIRST_CAST_SEAT = re.compile(
    r"choose (?:another target player|a target player other than (?:that player|the caster))", re.I,
)
_FIRST_CAST_RESULT = re.compile(
    r"(?P<source>.+?) deals damage equal to (?:that spell['’]s mana value|the mana value of that spell) "
    r"to the (?:chosen|selected) player[.]", re.I,
)


def _first_cast_other_player_damage_node(*, node_id, line, material_line, span, card_name,
                                         capability_registry, capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.first_cast_other_player_damage import DEPENDENCIES, TEMPLATE, condition, effect, target_schema
    from ..rules.source_references import SourceReferenceSpec
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    header, separator, body = " ".join(material_line.split()).partition(", ")
    selection, boundary, result = body.partition(". ")
    if not separator or not boundary or not _FIRST_CAST_OCCURRENCE.fullmatch(header):
        return None
    match = _FIRST_CAST_RESULT.fullmatch(result)
    if match is None or not _FIRST_CAST_SEAT.fullmatch(selection):
        return None
    source = match["source"]
    if source.casefold() not in {"this creature", "this permanent"} and not SourceReferenceSpec(card_name).matches(source):
        return None
    gate = explicit_capabilities_gate(
        DEPENDENCIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="First-cast damage requires a committed cast and a separate target seat", blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=condition(), effects=(effect(),), target_schema=target_schema(),
        template_id=TEMPLATE, mechanics=("cr-120-damage", "cr-115-targets", "cr-603-handling-triggered-abilities"),
        lowerable=True, exact=not blocked, residual_ids=blocked,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_typed_event_effect_trigger"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None,
    )


_HISTORY_COPY_TIMING = re.compile(r"At the beginning of combat on your turn", re.I)
_HISTORY_COPY_CREATION = re.compile(
    r"create X tokens (?:that are|as) copies of (?:another target|target other) creature you control, "
    r"where X (?:is|equals) one plus the number of instant (?:and|or) sorcery spells "
    r"you(?:['’]ve| have) cast this turn", re.I,
)
_HISTORY_COPY_HASTE = re.compile(r"(?:they|those tokens) gain haste", re.I)
_HISTORY_COPY_CLEANUP = re.compile(r"exile (?:them|those tokens) at the beginning of the next end step", re.I)


def _cast_history_copy_node(*, node_id, line, material_line, span,
                            capability_registry, capability_profile, residuals):
    normalized = " ".join(material_line.split()).removesuffix(".")
    timing, comma, results = normalized.partition(", ")
    if not comma or not _HISTORY_COPY_TIMING.fullmatch(timing):
        return None
    parts = results.split(". ")
    if len(parts) != 3:
        return None
    creation, haste, cleanup = parts
    if not (
        _HISTORY_COPY_CREATION.fullmatch(creation) and _HISTORY_COPY_HASTE.fullmatch(haste)
        and _HISTORY_COPY_CLEANUP.fullmatch(cleanup)
    ):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.cast_history_token_copy import (
        MECHANICS, TEMPLATE, combat_condition, copy_history_capabilities, history_copy_effect, target_schema,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    effect, targets = history_copy_effect(), target_schema()
    required = copy_history_capabilities(effect, targets)
    if not required:
        return None
    gate = explicit_capabilities_gate(required, capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Combat history copies require authenticated original casts and the owned delayed copy recipe",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="step.begin", event_condition=combat_condition(), effects=(effect,), target_schema=targets,
        template_id=TEMPLATE, mechanics=MECHANICS, lowerable=True, exact=not blocked, residual_ids=blocked,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_typed_event_effect_trigger"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None,
    )


def early_typed_event_node(*, node_id, line, material_line, span, card_name,
                           capability_registry, capability_profile, residuals):
    if attack := _created_token_combat_attack_node(node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals):
        return attack

    if first_cast := _first_cast_other_player_damage_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return first_cast

    if history_copy := _cast_history_copy_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return history_copy

    from .active_turn_ordinal_nodes import authenticated_ordinal_result_node

    if second_action := authenticated_ordinal_result_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return second_action
    if draw_stats := _draw_ordinal_stat_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return draw_stats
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
    if off_turn := opponent_off_turn_cast_node(node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals):
        return off_turn
    from .entry_death_shrink import entry_death_shrink_node

    if shrink := entry_death_shrink_node(node_id=node_id, line=line, material_line=material_line, span=span,
            card_name=card_name, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals):
        return shrink

    from .room_bindings import entry_reclaim_or_unlock_node

    if entry_choice := entry_reclaim_or_unlock_node(node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals):
        return entry_choice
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

    from .fixed_public_multi_event_bindings import commander_occurrence_node

    if commander_occurrence := commander_occurrence_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return commander_occurrence
    if attached_mill := _enchanted_player_arrivals_mill_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    ):
        return attached_mill
    modified = _modified_aura_cast_node(node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if modified is not None:
        return modified
    return _opponent_upkeep_life_counter_node(node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)


_MODIFIED_AURA_CAST_DRAW = re.compile(
    r"Whenever you cast an Aura spell that targets a modified permanent you control, draw a card\.?"
    r"(?: \(Equipment, Auras you control, and counters are modifications\.\))?",
    re.IGNORECASE,
)


def _enchanted_player_arrivals_mill_node(*, node_id, line, material_line, span,
                                         capability_registry, capability_profile, residuals):
    trigger, separator, result = material_line.partition(", ")
    if not separator or re.fullmatch(r"At the (?:beginning|start) of (?:each|every) end step", trigger, re.I) is None:
        return None
    if re.fullmatch(
        r"(?:the )?enchanted player mills (?P<amount>[a-z]) cards, where (?P=amount) is the number of cards "
        r"(?:put into|that entered) their graveyard (?:from anywhere )?this turn\.",
        result, re.I,
    ) is None:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.enchanted_player_arrivals_mill import MECHANICS, TEMPLATE, effect, end_step_condition, payload_dependencies
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    instruction = effect()
    gate = explicit_capabilities_gate(payload_dependencies(instruction), capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Enchanted-player mill needs the public record of graveyard arrivals", blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="step.begin", event_condition=end_step_condition(), effects=(instruction,), target_schema=None,
        template_id=TEMPLATE, mechanics=MECHANICS, lowerable=True, exact=not blocked, residual_ids=blocked,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_typed_event_effect_trigger"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None,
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



def _opponent_upkeep_life_counter_node(*, node_id, line, material_line, span,
                                      capability_registry, capability_profile, residuals):
    if not material_line.casefold().startswith("at the beginning of each opponent"):
        return None
    from .scheduled_player_triggers import scheduled_player_binding_spec

    binding = scheduled_player_binding_spec(material_line)
    if binding is None or binding.variant != "each_opponent_upkeep":
        return None
    match = re.fullmatch(
        r"(?:they lose|that player loses) (?P<loss>[1-9][0-9]*) life and "
        r"(?:you )?(?P<placement>put .+) (?:they control|that player controls)[.]?",
        binding.body, re.I,
    )
    if match is None:
        return None

    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.opponent_upkeep_life_counter import (
        SCHEDULED_PLAYER_DEPARTURE_COVERAGE, TEMPLATE, effects, upkeep_counter_node_capabilities,
    )
    from .counter_placement_templates import fixed_counter_placement_target_set_effect_template
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    placement = fixed_counter_placement_target_set_effect_template(match["placement"] + " you control.")
    if placement is None:
        return None
    try:
        loss, _ = effects(int(match["loss"]))
    except ValueError:
        return None
    targets = dict(placement.target_schema)
    targets.pop("controller_relation")
    targets["controller_seat"] = "$context.player"
    body = (loss, *placement.effects)
    required = upkeep_counter_node_capabilities(body, targets)
    if not required:
        return None
    gate = explicit_capabilities_gate(required, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Opponent-upkeep life and counters need their exact current participant", blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="step.begin", event_condition=binding.condition,
        effects=body, target_schema=targets, template_id=TEMPLATE, lowerable=True, exact=not blocked,
        mechanics=("cr-119-life", "cr-122-counters", "cr-115-targets", "cr-603-handling-triggered-abilities"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, SCHEDULED_PLAYER_DEPARTURE_COVERAGE,
                          "fixed_typed_event_effect_trigger"),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
