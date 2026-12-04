"""Compile the printed depletion result together with its exact activated price."""

from ..rules.depleted_pilot_tokens import (
    CAPABILITY, FIELD, MECHANIC, TEMPLATE, depleted_pilot_effects, node_capabilities, removal_cost_is_closed,
)
from .dependency_gate import DependencyGate, explicit_capabilities_gate


_TEXT = (
    'draw a card. then if there are no charge counters on this vehicle, create a treasure token and '
    'a 1/1 colorless pilot creature token with "this token crews vehicles as though its power were 2 greater."'
)


def depleted_pilot_token_result(text):
    if " ".join(text.casefold().split()) != _TEXT:
        return None
    return TEMPLATE, depleted_pilot_effects(), None, (MECHANIC, "cr-111-tokens", "cr-121-drawing-a-card")


def depleted_pilot_token_gate(*, effects, target_schema, mechanics, active_zone, cost_schema,
                              capability_registry, capability_profile, **scope):
    if not any(FIELD in effect for effect in effects):
        return None
    dependencies = node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if not dependencies or active_zone != "battlefield" or not removal_cost_is_closed(cost_schema):
        return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
    return explicit_capabilities_gate(dependencies, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
