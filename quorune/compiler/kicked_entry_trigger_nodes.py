from __future__ import annotations

"""Kicked self-entry triggers over sealed zone-occurrence cast facts."""

from . import regex_working_set as re
from typing import Any

from ..rules.capabilities import CapabilityRegistry
from ..affected_permanents import KickedEntryDestructionScope, KickedEntryDestructionSpec
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from .dependency_gate import dependency_gate
from .ir_model import OracleNode, OracleResidual, SourceSpan


KICKED_ENTRY_TRIGGER_CAPABILITY = 'trigger.entry.fixed_kicked_result'
KICKED_ENTRY_TRIGGER_MECHANIC = 'fixed-kicked-entry-trigger'
_TRIGGER = re.compile(r'When (?P<source>.+?) enters, if (?:it|he|she) was kicked, (?P<body>.+)', re.I)

_KICKED_DESTRUCTION = re.compile(
    r"When (?P<source>.+?) enters, destroy all (?P<subject>lands|other creatures) you control\. "
    r"If it was kicked, destroy all (?P=subject) instead\.?",
    re.I,
)
_KICKED_ENTRY_LIFE = re.compile(
    r"When (?P<source>.+?) enters, you gain (?P<amount>[1-9][0-9]*) life for each time (?:it|he|she) was kicked\.?",
    re.I,
)


def fixed_source_entry_or_step_trigger_node(**kwargs: Any) -> OracleNode | None:
    """Route closed source entry and scheduled trigger productions."""
    from .opponent_discard_nodes import opponent_discard_node
    from ..rules.mixed_owner_library_choice import entry_trigger_node
    fixed_args = {
        name: value for name, value in kwargs.items()
        if name not in {"effect_template", "trusted_mechanics"}
    }
    from .clash import entry_clash_node
    from .owner_library_position_templates import owner_library_position_entry_node

    if (entry_clash := entry_clash_node(**fixed_args)) is not None:
        return entry_clash

    if (owner_position := owner_library_position_entry_node(**fixed_args)) is not None:
        return owner_position
    if (owner_library_choice := entry_trigger_node(**fixed_args)) is not None:
        return owner_library_choice
    from ..rules.graveyard_attached_return import attached_graveyard_return_compiler_node

    attached_graveyard = attached_graveyard_return_compiler_node(**fixed_args)
    if attached_graveyard is not None:
        return attached_graveyard
    from .scheduled_player_triggers import main_phase_opponent_mana_node

    main_phase_mana = main_phase_opponent_mana_node(**fixed_args)
    if main_phase_mana is not None:
        return main_phase_mana
    discard = opponent_discard_node(**fixed_args)
    if discard is not None:
        return discard
    from .source_maintenance_nodes import source_maintenance_node
    maintenance = source_maintenance_node(**fixed_args)
    if maintenance is not None:return maintenance
    from .end_combat_counterpart_templates import end_combat_counterpart_node
    counterparts = end_combat_counterpart_node(**fixed_args)
    if counterparts is not None:
        return counterparts
    from .paid_alternative_cast_results import paid_alternative_entry_trigger_node
    paid_alternative=paid_alternative_entry_trigger_node(**kwargs)
    if paid_alternative is not None:
        return paid_alternative
    from .variable_kicker_effects_templates import variable_kicker_effect_node
    vk_trig = variable_kicker_effect_node(
        node_id=kwargs['node_id'], line=kwargs['line'], material_line=kwargs['material_line'],
        span=kwargs['span'], card_name=kwargs.get('card_name'),
        capability_registry=kwargs['capability_registry'],
        capability_profile=kwargs['capability_profile'],
        residuals=kwargs['residuals'],
        trusted_mechanics=kwargs.get('trusted_mechanics', frozenset()),
    )
    if vk_trig is not None:
        return vk_trig
    return fixed_kicked_entry_trigger_node(**kwargs)


def fixed_kicked_entry_trigger_node(
    *, node_id: str, line: str, material_line: str, span: SourceSpan,
    card_name: str, effect_template: Any, trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None, capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode | None:
    material = material_line.strip()
    from ..rules.multikicker_entry_return import TEXT, TEMPLATE, result
    from ..multikicker_model import MULTIKICKER_CAPABILITY
    entry_return = material == TEXT
    destruction = _KICKED_DESTRUCTION.fullmatch(material)
    kicked_life = _KICKED_ENTRY_LIFE.fullmatch(material)
    match = destruction or kicked_life or _TRIGGER.fullmatch(material)
    if not entry_return and (match is None or not (
        source_self_permanent_type(match['source']) is not None
        or SourceReferenceSpec(card_name).matches(match['source'])
    )):
        return None
    if entry_return:
        effects, target_schema, result_mechanics = result()
        event_condition = None
        template_id = TEMPLATE
    elif destruction is not None:
        spec = KickedEntryDestructionSpec(KickedEntryDestructionScope(destruction["subject"].casefold()))
        effects, target_schema, result_mechanics = (spec.effect(),), None, ("destroy", "destroy-fixed-set")
        event_condition = None
        template_id = "fixed-kicked-entry-destruction-v1"
    elif kicked_life is not None:
        from ..rules.paired_kicker_entry_life import (
            PAIRED_KICKER_ENTRY_LIFE_TEMPLATE,
            paired_kicker_entry_life_effect,
        )

        effects = (paired_kicker_entry_life_effect(int(kicked_life["amount"])),)
        target_schema = None
        result_mechanics = ("kicker", "cr-119-life")
        event_condition = {'field': 'cast_option', 'op': 'eq', 'value': 'kicked'}
        template_id = PAIRED_KICKER_ENTRY_LIFE_TEMPLATE
    else:
        body = match['body']
        if re.match(r'it (?:deals|gets|gains) ', body, re.I):
            body = re.sub(r'^it ', card_name + ' ', body, flags=re.I)
        template, effects, target_schema, result_mechanics = effect_template(body, card_name=card_name)
        if template is None:
            return None
        event_condition = {'field': 'cast_option', 'op': 'eq', 'value': 'kicked'}
        template_id = "fixed-kicked-entry-trigger-v1"
    mechanics = ('cr-603-handling-triggered-abilities', KICKED_ENTRY_TRIGGER_MECHANIC,
        'fixed-typed-event-effect-trigger', *result_mechanics)
    gate = dependency_gate(
        mechanics=mechanics, effects=effects, target_schema=target_schema,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=((KICKED_ENTRY_TRIGGER_CAPABILITY, MULTIKICKER_CAPABILITY,
                                "trigger.event.normalized_zone_change", "target.revalidate_resolution")
                               if entry_return else (KICKED_ENTRY_TRIGGER_CAPABILITY,)),
    )
    residual_ids = gate.blocked_residuals(
        residuals, text=line, span=span,
        reason='Kicked entry requires sealed cast facts and independently closed result owners',
    )
    return OracleNode(
        node_id=node_id, kind='triggered_ability', text=line, span=span,
        active_zone='battlefield', event='permanent.enter.self',
        event_condition=event_condition,
        lowerable=True, exact=not residual_ids, template_id=template_id,
        effects=effects, target_schema=target_schema, mechanics=mechanics,
        residual_ids=residual_ids, **gate.node_capabilities(),
    )
