"""Compose controller-bound spell events with independently closed results."""

from dataclasses import replace

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.controlled_spell_counter import (
    CONTROLLED_SPELL_COUNTER_CAPABILITY,
    CONTROLLED_SPELL_COUNTER_EVENT,
    controlled_spell_counter_condition,
)
from . import regex_working_set as re
from .dependency_gate import dependency_gate
from .fixed_counter_trigger_nodes import (
    FixedCounterTriggerBinding, FixedCounterTriggerEvent, fixed_typed_event_effect_trigger_node,
)
from .ir_model import OracleNode
from .optional_effect_templates import fixed_optional_effect_template
from .public_event_binding_spec import public_event_all_conditions
from .spell_cast_predicates import (
    FixedSpellCastCharacteristicKind, FixedSpellCastController, FixedSpellCastQuality, FixedSpellCastSubject,
    _spell_cast_characteristic_query, _spell_cast_characteristic_term,
)
from .spell_history_transform_nodes import paid_noncreature_counter_transform_node


_TRIGGER = re.compile(
    r"Whenever a spell or ability you control counters a spell, "
    r"(?P<body>you may draw a card\. If you do, discard a card\.)",
    re.I,
)
_BOTH_COLORS = re.compile(
    r"Whenever you cast a spell that['’]s both (?P<first>[a-z]+) and (?P<second>[a-z]+), "
    r"(?P<base>this creature has base power and toughness [1-9][0-9]*/[1-9][0-9]*) until end of turn "
    r"(?P<grant>and gains (?:trample|flying|first strike) until end of turn\.)",
    re.I,
)


def _two_color_cast_binding(material_line):
    match = _BOTH_COLORS.fullmatch(material_line)
    if match is None:
        return None
    colors = tuple(_spell_cast_characteristic_term(match[key]) for key in ("first", "second"))
    if colors[0] == colors[1] or any(
        term is None or term.kind is not FixedSpellCastCharacteristicKind.COLOR for term in colors
    ):
        return None
    caster = FixedSpellCastSubject(FixedSpellCastController.SOURCE, FixedSpellCastQuality.ANY)
    # Both durations end together, so the existing base-and-keyword result owns one timestamp.
    return FixedCounterTriggerBinding(
        event=FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST, variant="controller_casts_both_colors",
        body=f"{match['base']} {match['grant']}",
        public_mechanic="trigger-event-normalized-spell-cast",
        public_template_id="fixed-counter-spell-cast-characteristic-trigger-v1",
        public_condition=public_event_all_conditions(
            caster.event_condition, *(term.event_condition for term in colors),
        ),
    )


def _opposing_cast_damage_binding(material_line):
    head, _, body = material_line.partition(", ")
    head = head.casefold()
    if not head.startswith("whenever an opponent casts "):
        return None
    caster = FixedSpellCastController.OPPONENT
    event = FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST
    if (head == "whenever an opponent casts a white or blue instant or sorcery spell"
            and body.casefold() == "this creature deals 2 damage to that player."):
        colors = _spell_cast_characteristic_query("white or blue")
        if colors is None:
            return None
        subject = FixedSpellCastSubject(caster, FixedSpellCastQuality.INSTANT_OR_SORCERY,
                                        characteristic_query=colors)
        return FixedCounterTriggerBinding(event=event, variant=subject.variant, body=body, spell_subject=subject)
    if (head == "whenever an opponent casts an instant spell other than the first instant spell "
                "that player casts each turn"
            and body.casefold() == "this creature deals 4 damage to that player."):
        instant = FixedSpellCastSubject(caster, FixedSpellCastQuality.INSTANT)
        first = replace(instant, qualified_spell_number=1).qualified_ordinal_spec
        # A nonmatching spell has ordinal zero. Require an instant independently of the exclusion.
        return FixedCounterTriggerBinding(
            event=event, variant="opponent_casts_nonfirst_instant", body=body,
            public_mechanic="trigger-event-normalized-spell-cast",
            public_template_id="fixed-counter-spell-cast-characteristic-trigger-v1",
            public_condition=public_event_all_conditions(instant.event_condition, {"not": first.to_condition()}),
            public_capabilities=first.capability_dependencies,
        )
    return None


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
    residual_ids = gate.blocked_residuals(
        residuals, text=line, span=span,
        reason="A controlled spell counter requires a committed effect occurrence and closed optional loot",
    )
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=CONTROLLED_SPELL_COUNTER_EVENT, event_condition=controlled_spell_counter_condition(),
        lowerable=True, exact=not residual_ids, template_id="fixed-controlled-spell-counter-loot-v1",
        effects=effects, mechanics=mechanics, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=residual_ids, **gate.node_capabilities(),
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
    residual_ids = gate.blocked_residuals(
        residuals, text=line, span=span,
        reason="Cast shortfall requires committed payment and a targeted intervening life loss",
    )
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=shortfall_condition(), target_schema=target,
        lowerable=True, exact=not residual_ids, template_id=SHORTFALL_TEMPLATE,
        effects=effects, mechanics=mechanics,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"),
        residual_ids=residual_ids, **gate.node_capabilities(),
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
        cast = _two_color_cast_binding(material_line) or _opposing_cast_damage_binding(material_line)
        if cast is not None:
            node = fixed_typed_event_effect_trigger_node(material_line=material_line, binding=cast, **kwargs)
            if node is None or CURRENT_ABILITY_FRAGMENT_COVERAGE in node.runtime_coverage:
                return node
            return replace(node, runtime_coverage=(*node.runtime_coverage, CURRENT_ABILITY_FRAGMENT_COVERAGE))
        if power_counter := paid_cast_power_counter_node(material_line=material_line, **kwargs):
            return power_counter
        paid_transform = paid_noncreature_counter_transform_node(material_line=material_line, **kwargs)
        if paid_transform is not None:
            return paid_transform
    return fixed_typed_event_effect_trigger_node(material_line=material_line, binding=binding, **kwargs)
