"""Compile the exact controlled spell counter with its ordinary optional result."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.controlled_spell_counter import (
    CONTROLLED_SPELL_COUNTER_CAPABILITY,
    CONTROLLED_SPELL_COUNTER_EVENT,
    controlled_spell_counter_condition,
)
from . import regex_working_set as re
from .dependency_gate import dependency_gate
from .fixed_counter_trigger_nodes import fixed_typed_event_effect_trigger_node
from .ir_model import OracleNode, append_residual
from .optional_effect_templates import fixed_optional_effect_template
from .spell_history_transform_nodes import paid_noncreature_counter_transform_node


_TRIGGER = re.compile(
    r"Whenever a spell or ability you control counters a spell, "
    r"(?P<body>you may draw a card\. If you do, discard a card\.)",
    re.I,
)


def _controlled_spell_counter_node(match, *, node_id, line, span, trusted_mechanics,
                                   capability_registry, capability_profile, residuals, **_):
    _, effects, target_schema, effect_mechanics = fixed_optional_effect_template(
        match["body"], compile_effect=lambda _: (None, (), None, ()),
    ).compiled()
    mechanics = ("cr-603-handling-triggered-abilities", "fixed-typed-event-effect-trigger", *effect_mechanics)
    gate = dependency_gate(
        mechanics=mechanics, effects=effects, target_schema=target_schema,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, explicit_capabilities=(CONTROLLED_SPELL_COUNTER_CAPABILITY,),
    )
    residual_ids = ()
    if gate.blockers:
        residual_ids = (append_residual(
            residuals, kind="dependency_contract", text=line, span=span, blockers=gate.blockers,
            reason="A controlled spell counter requires a committed effect occurrence and closed optional loot",
        ),)
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=CONTROLLED_SPELL_COUNTER_EVENT, event_condition=controlled_spell_counter_condition(),
        lowerable=True, exact=not residual_ids, template_id="fixed-controlled-spell-counter-loot-v1",
        effects=effects, mechanics=mechanics, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=residual_ids, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _shortfall_node(*, node_id, line, span, trusted_mechanics, capability_registry,
                    capability_profile, residuals, **_):
    from ..rules.spell_cast_events import (
        SHORTFALL_DEPENDENCIES, SHORTFALL_TEMPLATE, shortfall_condition, shortfall_effect,
    )
    from .life_templates import _player_target_schema

    target = _player_target_schema("opponent")
    effects = (shortfall_effect(),)
    mechanics = ("cr-603-handling-triggered-abilities", "trigger-event-normalized-spell-cast",
                 "cr-119-life", "cr-115-targets")
    gate = dependency_gate(
        mechanics=mechanics, effects=effects, target_schema=target,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, explicit_capabilities=SHORTFALL_DEPENDENCIES,
    )
    residual_ids = ()
    if gate.blockers:
        residual_ids = (append_residual(
            residuals, kind="dependency_contract", text=line, span=span, blockers=gate.blockers,
            reason="Cast shortfall requires committed payment and a targeted intervening life loss",
        ),)
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=shortfall_condition(), target_schema=target,
        lowerable=True, exact=not residual_ids, template_id=SHORTFALL_TEMPLATE,
        effects=effects, mechanics=mechanics,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"),
        residual_ids=residual_ids, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def fixed_typed_or_controlled_spell_counter_trigger_node(*, material_line, binding, **kwargs):
    if binding is None and material_line.casefold() == (
        "whenever you cast a spell, if the amount of mana spent to cast it was less than its mana value, "
        "target opponent loses life equal to the difference."
    ):
        return _shortfall_node(**kwargs)
    from .source_self_effect_templates import named_creature_trigger_material

    if binding is None and kwargs.get("card_name"):
        material_line = named_creature_trigger_material(material_line, kwargs["card_name"])
    from .increment_nodes import paid_cast_power_counter_node
    from .source_counter_cast_binding import source_threshold_cast_counter_node

    if threshold_counter := source_threshold_cast_counter_node(material_line=material_line, **kwargs):
        return threshold_counter
    match = _TRIGGER.fullmatch(material_line) if binding is None else None
    if match is not None:
        return _controlled_spell_counter_node(match, **kwargs)
    if binding is None:
        if power_counter := paid_cast_power_counter_node(material_line=material_line, **kwargs):
            return power_counter
        paid_transform = paid_noncreature_counter_transform_node(material_line=material_line, **kwargs)
        if paid_transform is not None:
            return paid_transform
    return fixed_typed_event_effect_trigger_node(material_line=material_line, binding=binding, **kwargs)
