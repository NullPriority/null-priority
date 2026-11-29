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


def early_typed_event_node(*, node_id, line, material_line, span, card_name,
                           capability_registry, capability_profile, residuals):
    from .counter_threshold_reset import counter_threshold_reset_node

    reset = counter_threshold_reset_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if reset is not None:
        return reset
    growth = _creature_growth_cast_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if growth is not None:
        return growth
    from .retained_die_roll import retained_dice_counter_node

    if die := retained_dice_counter_node(node_id=node_id, line=line, material_line=material_line, span=span,
            card_name=card_name, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=residuals):
        return die

    from .source_death_counter_shuffle import source_death_counter_shuffle_node

    departure = source_death_counter_shuffle_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if departure is not None:
        return departure
    from .source_sacrifice_reflexive_search import source_sacrifice_reflexive_search_node

    sacrifice = source_sacrifice_reflexive_search_node(
        node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if sacrifice is not None:
        return sacrifice
    from .night_shift_dice import night_shift_token_node

    token = night_shift_token_node(node_id=node_id, line=line, material_line=material_line, span=span,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals)
    if token is not None:
        return token
    return None
