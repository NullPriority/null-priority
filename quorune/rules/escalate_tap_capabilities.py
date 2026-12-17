"""One closed price contract for Escalate compilation, binding and cast offers."""

from collections.abc import Mapping

from ..escalate_mana_model import ESCALATE_MANA_CAPABILITY, ESCALATE_MANA_FIELD, EscalateManaModeSpec
from ..escalate_tap_model import (
    ESCALATE_DISCARD_CAPABILITY, ESCALATE_DISCARD_FIELD, ESCALATE_DISCARD_MECHANIC, EscalateDiscardModeSpec,
    ESCALATE_TAP_CAPABILITY, ESCALATE_TAP_FIELD, EscalateTapModeSpec,
)
from .tap_additional_cost import TAP_ADDITIONAL_COST_CAPABILITY


_POLICIES = {
    ESCALATE_MANA_FIELD: (ESCALATE_MANA_CAPABILITY, EscalateManaModeSpec),
    ESCALATE_TAP_FIELD: (ESCALATE_TAP_CAPABILITY, EscalateTapModeSpec),
    ESCALATE_DISCARD_FIELD: (ESCALATE_DISCARD_CAPABILITY, EscalateDiscardModeSpec),
}
ESCALATE_FIELDS = frozenset(_POLICIES)
_NONMANA_FIELDS = ESCALATE_FIELDS - {ESCALATE_MANA_FIELD}


def escalate_price(cost_schema, target_schema, mechanics):
    if not isinstance(cost_schema, Mapping) or len(cost_schema) != 1:
        raise ValueError("Escalate requires a single printed price")
    field, = cost_schema
    if field not in _POLICIES:
        raise ValueError("Unknown Escalate price")
    capability, model = _POLICIES[field]
    policy = model.from_dict(cost_schema[field])
    policy.validate_schema(target_schema)
    if (ESCALATE_DISCARD_MECHANIC in mechanics) != isinstance(policy, EscalateDiscardModeSpec):
        raise ValueError("Discard Escalate needs the printed payment mechanic")
    if isinstance(policy, EscalateDiscardModeSpec):
        from .casting_additional_cost_groups import fixed_zone_change_additional_cost_capability

        return policy, (fixed_zone_change_additional_cost_capability(policy.unit()), capability)
    if isinstance(policy, EscalateTapModeSpec):
        return policy, (TAP_ADDITIONAL_COST_CAPABILITY, capability)
    return policy, (capability,)


def bound_escalate_price(program, effective):
    policy, required = escalate_price(program.cost_schema, program.target_schema, program.coverage)
    declared = set(program.capability_dependencies)
    if not declared.issuperset(required) or any(
        key.startswith("casting.escalate.") and key not in required for key in declared
    ):
        raise ValueError("Missing or conflicting Escalate payment authority")
    # Reparse the effective price. Raw mapping equality equates True and 1.
    if escalate_price(effective, program.target_schema, program.coverage) != (policy, required):
        raise ValueError("Escalate price differs from the bound program")
    return policy


def escalate_capabilities(*, effects, target_schema, mechanics, cost_schema, modal_resolver):
    if effects or "fixed-nonrepeating-modal" not in mechanics:
        return ()
    try:
        _, dependencies = escalate_price(cost_schema, target_schema, mechanics)
    except (TypeError, ValueError):
        return ()
    mechanics = tuple(value for value in mechanics if value != ESCALATE_DISCARD_MECHANIC)
    owned = modal_resolver(effects=effects, target_schema=target_schema, mechanics=mechanics)
    return (*owned, *dependencies) if owned else ()


def _runtime_price(program, fields):
    schema = program.cost_schema or {}
    authorities = {_POLICIES[field][0] for field in fields}
    declared = authorities.intersection(program.capability_dependencies)
    marker = ESCALATE_DISCARD_FIELD in fields and ESCALATE_DISCARD_MECHANIC in getattr(program, "coverage", ())
    if not fields.intersection(schema) and not declared and not marker:
        return ()
    if (program.effects or program.handlers or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.event_condition is not None):
        raise ValueError("Escalate requires a complete resolving spell")
    _, dependencies = escalate_price(schema, program.target_schema, program.coverage)
    if not fields.intersection(schema) or declared.difference(dependencies):
        raise ValueError("Escalate authority disagrees with printed cost")
    return dependencies


def escalate_tap_runtime_dependencies(program):
    """Existing modal dependency hook for all fixed object selections."""
    return _runtime_price(program, _NONMANA_FIELDS)


def escalate_mana_runtime_dependencies(program):
    return _runtime_price(program, {ESCALATE_MANA_FIELD})
