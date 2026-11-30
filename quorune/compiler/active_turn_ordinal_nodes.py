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
