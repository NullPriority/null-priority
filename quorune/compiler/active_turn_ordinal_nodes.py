"""Lower source-spanned second-action triggers over the normalized draw and cast events."""

from ..rules.active_turn_second_action import ActiveTurnSecondAction, MECHANIC
from .gated_node import build_gated_triggered_node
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
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=action.dependencies,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=action.value,
        reason="The active player's exact second action requires its committed event and stock result",
        template_id=action.template, effects=(action.effect,), event_condition=action.condition,
        mechanics=(MECHANIC, "cr-603-handling-triggered-abilities", *result_mechanics),
    )
