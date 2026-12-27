"""The payable X values of activations with exact mana-value targets."""

from __future__ import annotations

from collections.abc import Mapping

from ...target_source import ability_targeting_source
from ...targets import target_plan
from ..announced_mana_value_target import (
    bind_announced_mana_value_limit,
    has_activation_graveyard_mana_value_limit, has_activation_mana_value_target,
    has_named_counter_creature_limit,
)
from ..announced_artifact_copy import (
    announced_artifact_copy_target_schema, is_announced_artifact_copy_program,
)
from ..announced_artifact_sacrifice_return import (
    announced_artifact_sacrifice_program_dependencies, announced_power_return_schema,
    has_announced_artifact_sacrifice,
)
from ..announced_graveyard_copy import (
    announced_graveyard_copy_target_schema, is_announced_graveyard_copy_program,
    is_announced_graveyard_token_copy_program,
)
from .x_costs import activation_requirements, validate_activation_x_payment


def has_exact_announced_activation_target(program) -> bool:
    return (
        is_announced_graveyard_copy_program(program) or is_announced_graveyard_token_copy_program(program)
        or is_announced_artifact_copy_program(program)
        or has_activation_mana_value_target(getattr(program, "target_schema", None))
    )


def bind_activation_targets(program, ability, schema, response, *, announced_x, target_limit):
    from ...activation_x import bind_activation_target_cardinality

    if has_announced_artifact_sacrifice(ability):
        if not announced_artifact_sacrifice_program_dependencies(program):
            raise ValueError("Announced artifacts require their complete owned-graveyard return")
        return announced_power_return_schema(announced_x)
    if is_announced_graveyard_copy_program(program) or is_announced_graveyard_token_copy_program(program):
        return announced_graveyard_copy_target_schema(announced_x)
    if is_announced_artifact_copy_program(program):
        return announced_artifact_copy_target_schema(announced_x)
    if has_activation_mana_value_target(schema):
        return bind_announced_mana_value_limit(schema, announced_x, activation=True)
    from ..liliana_heretical_healer import LILIANA_MINUS_X_SCHEMA_FIELD
    if isinstance(schema, Mapping) and LILIANA_MINUS_X_SCHEMA_FIELD in schema:
        bound = {k: v for k, v in schema.items() if k != LILIANA_MINUS_X_SCHEMA_FIELD}
        bound["mana_value"] = announced_x
        return bound
    return bind_activation_target_cardinality(ability, schema, response, target_limit=target_limit)


def activation_public_targets(host, seat, source, ability, program, schema):
    """Narrow public refs to choices the same paid activation can accept."""
    if has_announced_artifact_sacrifice(ability):
        if not announced_artifact_sacrifice_program_dependencies(program):
            return None
        from .announced_artifact_payment import artifact_sacrifice_x_offer

        return artifact_sacrifice_x_offer(host, seat, source, ability)
    graveyard_bound = has_activation_graveyard_mana_value_limit(schema)
    named_counter_bound = has_named_counter_creature_limit(schema)
    if has_activation_mana_value_target(schema):
        schema = bind_announced_mana_value_limit(schema, 0, activation=True)
        del schema["mana_value_max" if graveyard_bound or named_counter_bound else "mana_value"]
    from ..liliana_heretical_healer import LILIANA_MINUS_X_SCHEMA_FIELD
    if isinstance(schema, Mapping) and LILIANA_MINUS_X_SCHEMA_FIELD in schema:
        schema = {k: v for k, v in schema.items() if k != LILIANA_MINUS_X_SCHEMA_FIELD}
    acting = ability_targeting_source(host, source)
    public = host._public_target_schema(
        seat, schema, acting_source=acting, source_ref=source.ref, announcing_targets=True,
    )
    if public is None or not has_exact_announced_activation_target(program):
        return public

    group, = target_plan(schema).groups
    offered, = public["groups"]
    if offered["id"] != group.group_id:
        raise ValueError("Announced mana-value targeting requires its one target group")
    x_bounds = {}
    for ref in offered["legal_refs"]:
        mana_value = host._target_snapshot(ref)["mana_value"]
        if mana_value < 0 or not float(mana_value).is_integer():
            continue
        amount = int(mana_value)
        if not _target_x_is_payable(host, seat, source, ability, ref, amount):
            continue
        if named_counter_bound:
            from ..activation_counter_cost import named_counter_x

            maximum = named_counter_x(source, ability.source_counter_removal_cost)
        else:
            maximum = _maximum_graveyard_target_x(host, seat, source, ability, ref, amount) if graveyard_bound else amount
        x_bounds[ref] = {"minimum": amount, "maximum": maximum}
    if not x_bounds:
        return None
    refs = list(x_bounds)
    return {**public, "legal_refs": refs, "groups": [{**offered, "legal_refs": refs}],
            "x_bound_group": group.group_id, "x_bounds_by_ref": x_bounds}


def _target_x_is_payable(host, seat, source, ability, ref, value):
    try:
        requirements, announced = activation_requirements(host, seat, source, ability, {"x": value}, targets=(ref,))
        validate_activation_x_payment(host, seat, source, ability, requirements)
    except ValueError:
        return False
    if announced != value:
        raise ValueError("The target's offered price lost its announced X")
    return True


def _maximum_graveyard_target_x(host, seat, source, ability, ref, minimum):
    """Bracket the ordinary generic X price before finding the last payable value."""
    payable = minimum
    upper = minimum + 1
    while _target_x_is_payable(host, seat, source, ability, ref, upper):
        payable, upper = upper, upper * 2
    while upper - payable > 1:
        middle = (upper + payable) // 2
        if _target_x_is_payable(host, seat, source, ability, ref, middle):
            payable = middle
        else:
            upper = middle
    return payable


def announced_activation_choice(public):
    choice = {"type": "integer", "label": "X", "minimum": 0, "default": 0}
    bounds = (public or {}).get("x_bounds_by_ref")
    if bounds:
        values = {bound["minimum"] for bound in bounds.values()}
        choice.update(minimum=min(values), default=min(values), maximum=max(bound["maximum"] for bound in bounds.values()))
    return choice
