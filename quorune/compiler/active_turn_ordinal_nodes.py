"""Lower source-spanned second-action triggers over the normalized draw and cast events."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.active_turn_second_action import ActiveTurnSecondAction, MECHANIC
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual
from .token_templates import fixed_token_creation_effect_template


_DRAW = "Whenever a player draws their second card during their turn, you draw a card."
_CAST_PREFIX = "Whenever a player casts their second spell during their turn, "


def _second_action(material):
    if material == _DRAW:
        return ActiveTurnSecondAction.DRAW, ("cr-121-drawing-a-card",)
    if material.startswith(_CAST_PREFIX):
        cast = ActiveTurnSecondAction.CAST
        result = fixed_token_creation_effect_template(material[len(_CAST_PREFIX):])
        if result is not None and result.effect == cast.effect and result.target_schema is None:
            return cast, result.mechanics
    return None


def active_turn_second_action_node(*, node_id, line, material_line, span,
                                   capability_registry, capability_profile, residuals):
    if (matched := _second_action(material_line)) is None:
        return None
    action, result_mechanics = matched
    gate = explicit_capabilities_gate(
        action.dependencies, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="The active player's exact second action requires its committed event and stock result",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=action.value, event_condition=action.condition, effects=(action.effect,),
        lowerable=True, exact=not blocked, template_id=action.template,
        mechanics=(MECHANIC, "cr-603-handling-triggered-abilities", *result_mechanics),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def _color_qualified_draw_node(*, node_id, line, material_line, span,
                               capability_registry, capability_profile, residuals):
    from . import regex_working_set as re
    from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
    from ..rules.color_qualified_cast_draw import (
        COLOR_QUALIFIED_CAST_DRAW_DEPENDENCIES, COLOR_QUALIFIED_CAST_DRAW_TEMPLATE, color_qualified_cast_draw_effect,
    )
    from ..spell_history_ordinal_model import ColorQualifiedSpellOrdinalSpec

    head, comma, body = material_line.partition(", ")
    cast = re.fullmatch(
        r"Whenever a player casts their (?P<ordinal>first|second|third|fourth) multicolored spell each turn",
        head, re.I,
    )
    draw = re.fullmatch(
        rf"each other player draws (?P<count>{FIXED_COUNT_PATTERN}) (?P<cards>cards?)\.", body, re.I,
    )
    if not comma or cast is None or draw is None:
        return None
    count = fixed_number(draw["count"])
    if (count == 1) != (draw["cards"].casefold() == "card"):
        return None
    try:
        effect = color_qualified_cast_draw_effect(count)
    except ValueError:
        return None
    condition = ColorQualifiedSpellOrdinalSpec(
        ("first", "second", "third", "fourth").index(cast["ordinal"].casefold()) + 1,
    ).to_condition()
    gate = explicit_capabilities_gate(
        COLOR_QUALIFIED_CAST_DRAW_DEPENDENCIES, capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Color-qualified cast draw requires its authenticated cast ordinal and private draw owner",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", event_condition=condition, effects=(effect,), lowerable=True,
        exact=not blocked, template_id=COLOR_QUALIFIED_CAST_DRAW_TEMPLATE, residual_ids=blocked,
        mechanics=("cr-603-handling-triggered-abilities", "cr-121-drawing-a-card"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,), capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (), capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )


def authenticated_ordinal_result_node(**arguments):
    return active_turn_second_action_node(**arguments) or _color_qualified_draw_node(**arguments)
