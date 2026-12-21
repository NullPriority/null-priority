from __future__ import annotations

"""Lower source-spanned state conditions and intervening upkeep wins."""

from dataclasses import replace
from . import regex_working_set as re
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..state_trigger_model import (
    PublicStateTriggerSpec, STATE_TRIGGER_EVENT, STATE_TRIGGER_MECHANIC,
    SOURCE_POWER_SACRIFICE_VERSION, source_power_threshold,
    SOURCE_COUNTER_EXILE_VERSION, source_incarnation_threshold,
    SOURCE_CHARGE_WIN_VERSION, source_charge_win_threshold,
)
from ..source_maintenance import SourceMaintenanceSpec
from ..rules.state_triggers import state_trigger_capabilities, source_charge_state_win_effect, source_counter_state_exile_effect
from ..characteristic_fragments import CharacteristicQuantitySpec,CharacteristicQuantityScope
from ..continuous_conditions import FixedPublicStateConditionSpec,FixedPublicStateConditionKind
from ..object_predicate import ObjectQuerySpec
from ..rules.source_references import SourceReferenceSpec
from .public_state_queries import fixed_public_state_condition
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode,append_residual
from .upkeep_game_win_nodes import upkeep_game_win_node


def _state_condition(text,source_name):
    global_empty = re.fullmatch(r'there are no (?P<subject>creatures|artifacts|enchantments|lands|planeswalkers|battles|permanents) on the battlefield',text,re.I)
    normalized = ('no ' + global_empty['subject'] + ' are on the battlefield') if global_empty is not None else text
    condition=fixed_public_state_condition(normalized,source_name=source_name)
    if condition is None and text.casefold().startswith('you control no other '):
        condition=fixed_public_state_condition(re.sub('no other ','no ',text,count=1,flags=re.I),source_name=source_name)
        if condition is not None and condition.quantity is not None:
            condition=replace(condition,quantity=replace(condition.quantity,exclude_source=True))
    if condition is None and text.casefold()=='you control no snow lands':
        condition=FixedPublicStateConditionSpec(kind=FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST,amount=0,schema_version=2,
            quantity=CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                query=ObjectQuerySpec(zones=('battlefield',),types_any=('land',),supertypes_all=('snow',))))
    return condition


def _source_power_sacrifice_threshold(text, source_name, type_line):
    if not re.search(r"\bcreature\b", type_line.split("—", 1)[0], re.I):
        return None
    match = re.fullmatch(
        r"When (?P<source>.+?)['’]s power is (?P<value>[0-9]+) or greater, sacrifice it\.",
        text, re.I,
    )
    if match is None:
        return None
    if match["source"].casefold() != "this creature" and not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    return source_power_threshold(int(match["value"]))


def public_state_trigger_node(*,node_id,line,material_line,span,card_name,type_line,
        capability_registry,capability_profile,residuals):
    if material_line.casefold().startswith(("when a creature with mana value ", "whenever a creature with mana value ")):
        from .graveyard_aura_entry_nodes import graveyard_aura_entry_node

        return graveyard_aura_entry_node(node_id=node_id, line=line, material_line=material_line, span=span,
                                        type_line=type_line, capability_registry=capability_registry,
                                        capability_profile=capability_profile, residuals=residuals)
    material = material_line.casefold()
    state_result = None
    if material.startswith("when ") and ("charge counters" in material or "incarnation counters" in material):
        from _quorune_rules_native import OutcomeTemplates

        state_result = OutcomeTemplates.source_counter_state_result(material_line, type_line)
    if (material == "when there are four or more page counters on this artifact, exile it. if you do, you gain 4 life."
            and re.search(r"\bartifact\b", type_line, re.I)):
        from ..state_trigger_model import PAGE_EXILE_VERSION, page_threshold
        from ..rules.page_counter_cost import page_exile_effect

        condition, version = page_threshold(), PAGE_EXILE_VERSION
        template = "source-page-counter-exile-life-v1"
        effect = page_exile_effect()
        mechanics = (STATE_TRIGGER_MECHANIC, "cr-603-handling-triggered-abilities")
    elif state_result == "charge-win":
        condition, version = source_charge_win_threshold(), SOURCE_CHARGE_WIN_VERSION
        template = "source-charge-counter-state-win-v1"
        effect = source_charge_state_win_effect()
        mechanics = (STATE_TRIGGER_MECHANIC, "cr-603-handling-triggered-abilities")
    elif material.rstrip(".").endswith("you win the game"):
        return upkeep_game_win_node(
            node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        )
    elif state_result == "incarnation-exile":
        condition, version = source_incarnation_threshold(), SOURCE_COUNTER_EXILE_VERSION
        template = "source-incarnation-state-exile-v1"
        effect = source_counter_state_exile_effect()
        mechanics = (STATE_TRIGGER_MECHANIC, "cr-603-handling-triggered-abilities")
    elif (condition := _source_power_sacrifice_threshold(material_line, card_name, type_line)) is not None:
        version = SOURCE_POWER_SACRIFICE_VERSION
        template = "source-power-state-sacrifice-v1"
        effect = SourceMaintenanceSpec().effect()
        mechanics = (STATE_TRIGGER_MECHANIC, "fixed-source-maintenance", "cr-603-handling-triggered-abilities")
    else:
        match = re.fullmatch(
            r"When (?P<condition>you control .+?|there are no .+? on the battlefield), sacrifice (?P<source>.+)\.",
            material_line, re.I,
        )
        if match is None or not re.search(r'\b(?:creature|artifact|enchantment|land|planeswalker|battle)\b', type_line, re.I):
            return None
        source = match["source"]
        if not re.fullmatch(r"this (?:creature|artifact|enchantment|land|permanent)",source,re.I) and not SourceReferenceSpec(card_name).matches(source):
            return None
        condition = _state_condition(match["condition"], card_name)
        if condition is None:
            return None
        version = 2 if condition.quantity is not None and condition.quantity.scope is CharacteristicQuantityScope.ALL_ZONES else 1
        template = "public-state-source-sacrifice-v1"
        effect = SourceMaintenanceSpec().effect()
        mechanics = (STATE_TRIGGER_MECHANIC, "fixed-source-maintenance", "cr-603-handling-triggered-abilities")
    try:
        spec = PublicStateTriggerSpec(condition, schema_version=version)
    except ValueError:
        return None
    gate=explicit_capabilities_gate(state_trigger_capabilities(spec),capability_registry=capability_registry,capability_profile=capability_profile)
    residual_ids=(append_residual(residuals,kind='dependency_contract',text=line,span=span,
        reason='Public-state trigger lacks its trusted observation or source result owner',blockers=gate.blockers),) if gate.blockers else ()
    return OracleNode(node_id=node_id,kind='triggered_ability',text=line,span=span,active_zone='battlefield',
        event=STATE_TRIGGER_EVENT,lowerable=True,exact=not gate.blockers,template_id=template,
        effects=(effect,),event_condition=spec.event_condition(),runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=mechanics,
        residual_ids=residual_ids,capability_dependencies=gate.capabilities,
        capability_closure=gate.closure.reachable if gate.closure else (),
        capability_profile=gate.closure.profile if gate.closure else None,capability_fingerprint=gate.closure.fingerprint if gate.closure else None)
